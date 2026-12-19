import pandas as pd
import streamlit as st
from datetime import date, datetime, timedelta
from decimal import Decimal
from math import ceil
from pathlib import Path
from processing.banks import BANKS, PDF_BANK, MANUAL_BANKS
from processing.categories import income_category
from frontend.api_client import APIError, api_request
from frontend.charts import (
    category_chart, daily_chart, category_colors,
    monthly_chart, comparison_chart, show_chart
)
from frontend.components import metric_cards, category_list, expense_list, category_legend

# форматирование денежных сумм
def money(amount: float) -> str:
    return f"{amount:,.2f}".replace(",", " ").replace(".", ",") + " ₽"

# сброс периода на весь доступный диапазон
def clear_date_filter(key: str, available: tuple):
    st.session_state[key] = available

def date_filter(key: str, available: tuple | None, with_time: bool = False) -> dict:
    if available is None:
        st.caption("Период появится после добавления операций")
        return {}
    start, end = available
    widget_key = f"{key}_range_{start}_{end}"
    initial = available
    if key == "anomalies":
        requested = st.session_state.pop("anomaly_period", None)
        if requested and start <= requested[0] <= requested[1] <= end:
            initial = requested
            st.session_state.pop(widget_key, None)
    col1, col2 = st.columns([3, 1.5], vertical_alignment="bottom")
    period = col1.date_input("Период", value=initial, min_value=start, max_value=end,
                             format="DD.MM.YYYY", key=widget_key)
    col2.button("Весь период", key=f"{key}_reset", width="stretch",
                on_click=clear_date_filter, args=(widget_key, available))
    if len(period) != 2:
        st.info("Выберите начальную и конечную дату периода")
        st.stop()
    date_from, date_to = period
    return {
        "date_from": date_from.isoformat() + ("T00:00:00" if with_time else ""),
        "date_to": date_to.isoformat() + ("T23:59:59.999999" if with_time else "")
    }

def open_anomalies(params: dict):
    if params:
        st.session_state.anomaly_period = (date.fromisoformat(params["date_from"]), date.fromisoformat(params["date_to"]))
    st.session_state.active_page = "Необычные операции"

# страница общей финансовой статистики
def overview_page(available: tuple | None):
    st.header("Обзор финансов")
    params = date_filter("overview", available)
    summary = api_request("GET", "/analytics/summary", params=params)

    income = summary["income"]
    expenses = summary["expenses"]  

    anomalies = api_request("GET", "/analytics/anomalies", params=params)
    with st.container(border=True):
        st.subheader("Необычные операции")
        metric_cards([
            ("Обнаружено операций", str(len(anomalies))),
            ("Общая сумма", money(sum(abs(a["amount"]) for a in anomalies)))
        ])
        st.caption("Расходы, которые заметно отличаются от обычных трат в той же категории")
        st.button("Посмотреть необычные операции", type="primary", width="stretch",
                  on_click=open_anomalies, args=(params,))

    metric_cards([
        ("Доходы", money(income)),
        ("Расходы", money(expenses)),
        ("Доходы − расходы", money(income - expenses)),
        ("Средняя покупка", money(summary["average_purchase"]))
    ])

    st.info("Входящие переводы учитываются как доходы. Чтобы учесть исходящий перевод как расход, назначьте ему категорию на странице «Транзакции».", icon="ℹ️")
    with st.container(border=True):
        st.subheader("Структура расходов")
        st.markdown(f"**Всего: {money(expenses)}**")

        if summary["by_category"]:
            col1, col2 = st.columns([1, 1.15], vertical_alignment="center")
            with col1:
                show_chart(category_chart(summary["by_category"]), "categories")
            with col2:
                category_legend(summary["by_category"], category_colors(summary["by_category"]))
        else:
            st.info("Нет расходов за выбранный период")

    with st.container(border=True):
        st.subheader("Крупнейшие категории")
        top = summary["largest_categories"]

        if top:
            for col, (name, amount) in zip(st.columns(len(top)), top.items()):
                with col:
                    category_list({name: amount}, expenses)
        else:
            st.info("Нет данных")
    with st.container(border=True):
        st.subheader("Структура доходов")
        st.markdown(f"**Всего: {money(income)}**")
        if summary["income_by_category"]:
            col1, col2 = st.columns([1, 1.15], vertical_alignment="center")
            with col1:
                show_chart(category_chart(summary["income_by_category"]), "income_categories")
            with col2:
                category_legend(summary["income_by_category"], category_colors(summary["income_by_category"]))
            with st.expander("Откуда поступили деньги"):
                category_list(summary["income_by_source"], income, show_percent=False)
        else:
            st.info("Нет доходов за выбранный период")

    with st.container(border=True):
        st.subheader("Динамика расходов")
        daily_tab, monthly_tab = st.tabs(["По дням", "По месяцам"])
        with daily_tab:
            show_chart(daily_chart(summary["by_day"]), "daily_chart")
        with monthly_tab:
            show_chart(monthly_chart(summary["by_month"]), "monthly_chart")
    if available is not None:
        daily_details(summary, params)

# загрузка банковской выписки и управление файлами
def upload_page(available: tuple | None):
    st.header("Загрузка банковской выписки")
    st.caption("PDF — выписки по дебетовой карте Сбербанка; CSV — подготовленные выписки в формате проекта.")
    uploader_version = st.session_state.get("uploader_version", 0)
    file = st.file_uploader("Выберите банковскую выписку", type=["pdf", "csv"], key=f"statement_{uploader_version}")
    is_pdf = file is not None and Path(file.name).suffix.lower() == ".pdf"
    banks = [PDF_BANK] if is_pdf else BANKS
    bank = st.selectbox("Банк", banks, key="pdf_bank" if is_pdf else "csv_bank")
    if st.button("Загрузить выписку", type="primary", disabled=file is None):
        with st.spinner("Обработка и классификация транзакций..."):
            result = api_request("POST", "/upload",
                files={"file": (file.name, file.getvalue(), "application/pdf" if is_pdf else "text/csv")},
                data={"bank": bank})
        st.session_state.notice = result["message"]
        st.session_state.upload_result = result
        st.session_state.uploader_version = uploader_version + 1
        st.rerun()

    if result := st.session_state.get("upload_result"):
        metric_cards([
            ("Всего операций", str(result["total_transactions"])),
            ("Сохранено", str(result["accepted_transactions"])),
            ("Отклонено", str(result["rejected_transactions"]))
        ])

    st.divider()
    st.subheader("Загруженные выписки")
    files = api_request("GET", "/upload")
    if not files:
        st.info("Нет загруженных выписок")
        return
    for statement in files:
        with st.container(border=True):
            st.text(statement["filename"])
            uploaded = pd.Timestamp(statement["uploaded_at"]).strftime("%d.%m.%Y")
            st.caption(f"{statement['bank'] or 'Банк не определён'} · Загружено {uploaded} · Операций: {statement['transaction_count']}")
            if statement["date_from"]:
                start = pd.Timestamp(statement["date_from"]).strftime("%d.%m.%Y")
                end = pd.Timestamp(statement["date_to"]).strftime("%d.%m.%Y")
                st.caption(f"Период: {start} — {end}")
            with st.expander("Удалить выписку"):
                st.warning("Все операции этой выписки будут удалены без возможности восстановления.")
                confirm = st.checkbox("Подтверждаю удаление", key=f"confirm_file_{statement['id']}")
                if st.button("Удалить", key=f"delete_file_{statement['id']}", disabled=not confirm):
                    result = api_request("DELETE", f"/upload/{statement['id']}")
                    st.session_state.notice = f"Выписка удалена. Удалено операций: {result['deleted_transactions']}"
                    st.session_state.pop("upload_result", None)
                    st.rerun()

# ручной ввод
def manual_transaction_form(category_names: dict):
    with st.expander("Добавить операцию вручную"):
        operation_type = st.selectbox("Тип новой операции", ["Расход", "Доход"], key="manual_type")
        with st.form("manual_transaction"):
            col1, col2 = st.columns(2)
            operation_date = col1.date_input("Дата операции", value=date.today(), format="DD.MM.YYYY")
            operation_time = col2.time_input("Время", value=datetime.now().time().replace(second=0, microsecond=0))
            description = st.text_input("Описание", max_chars=500)
            amount = st.number_input("Сумма, ₽", min_value=0.01, max_value=1_000_000_000.0, value=100.0, step=0.01, format="%.2f")
            bank = st.selectbox("Банк или способ оплаты", MANUAL_BANKS)
            category_id, source = None, None
            if operation_type == "Расход":
                category_id = st.selectbox("Категория расхода", [None] + list(category_names),
                                           format_func=lambda x: category_names.get(x, "Определить автоматически"))
            else:
                source = st.text_input("Источник дохода", placeholder="Например, зарплата", max_chars=100)
            submitted = st.form_submit_button("Добавить", type="primary")
        if submitted:
            if not description.strip():
                st.warning("Введите описание операции")
                return
            kopecks = Decimal(str(amount)) * 100
            if kopecks != kopecks.to_integral_value():
                st.warning("Укажите сумму с точностью до копеек")
                return
            api_request("POST", "/transactions", json={
                "date": datetime.combine(operation_date, operation_time).isoformat(),
                "description": description.strip(), "amount": int(kopecks), "bank": bank,
                "type": "expense" if operation_type == "Расход" else "income",
                "category_id": category_id, "income_source": source
            })
            st.session_state.notice = "Операция добавлена"
            st.rerun()

# страница управления транзакциями
def transactions_page(available: tuple | None):
    st.header("Транзакции")

    if st.button("Повторная классификация"):
        with st.spinner("Классификация транзакций..."):
            result = api_request("POST", "/transactions/classify")
        st.success(f"Распознано: {result['classified']}, не определено: {result['unknown']}")

    with st.expander("Создать категорию"):
        st.caption("После создания назначьте категорию операции: приложение запомнит выбор для следующих операций с таким же описанием.")
        form_version = st.session_state.get("category_form_version", 0)
        with st.form(f"create_category_{form_version}"):
            name = st.text_input("Название категории")
            submitted = st.form_submit_button("Создать")
        if submitted:
            if name.strip():
                try:
                    api_request("POST", "/categories", json={"name": name.strip()})
                except APIError as error:
                    st.warning(str(error).removeprefix("Ошибка 409: "))
                else:
                    st.session_state.category_form_version = form_version + 1
                    st.session_state.category_notice = "Категория создана"
                    st.rerun()
            else:
                st.warning("Введите название категории")

    if notice := st.session_state.pop("category_notice", None):
        st.success(notice)

    categories = api_request("GET", "/categories")
    category_names = {c["id"]: c["name"] for c in categories}

    with st.expander("Удалить категорию"):
        removable = {category_id: name for category_id, name in category_names.items() if name.casefold() != "другое"}
        if removable:
            remove_id = st.selectbox("Категория для удаления", list(removable), format_func=lambda x: removable[x])
            st.caption("Операции этой категории перейдут в «Другое»; сама категория не появится снова автоматически.")
            confirmed = st.checkbox("Подтверждаю удаление категории", key=f"confirm_category_delete_{remove_id}")
            if st.button("Удалить категорию", disabled=not confirmed):
                result = api_request("DELETE", f"/categories/{remove_id}")
                st.session_state.notice = f"Категория удалена. Операций перенесено в «Другое»: {result['moved_transactions']}"
                st.rerun()
        else:
            st.caption("Нет категорий для удаления")

    manual_transaction_form(category_names)

    params = date_filter("transactions", available, with_time=True)
    col1, col2, col3, col4 = st.columns(4)
    transaction_type = col1.selectbox("Тип операции", ["Все", "Доходы", "Расходы"])
    category_id = col2.selectbox("Категория", [None] + list(category_names), format_func=lambda x: category_names.get(x, "Все"))
    sort_by = col3.selectbox("Сортировка", ["По дате", "По сумме"])
    descending = col4.selectbox("Порядок", ["По убыванию", "По возрастанию"])

    params["sort_by"] = "date" if sort_by == "По дате" else "amount"
    params["descending"] = descending == "По убыванию"
    if transaction_type != "Все":
        params["transaction_type"] = "income" if transaction_type == "Доходы" else "expense"
    if category_id is not None:
        params["category_id"] = category_id

    # сброс страницы при изменении фильтров
    if st.session_state.get("transaction_filters") != params:
        st.session_state.transaction_filters = params.copy()
        st.session_state.transaction_page = 0
        st.session_state.batch_selected = {}
        st.session_state.batch_selection_version = st.session_state.get("batch_selection_version", 0) + 1

    page = st.session_state.get("transaction_page", 0)
    page_size = 20
    result = api_request("GET", "/transactions/page", params={
        **params, "offset": page * page_size, "limit": page_size
    })
    transactions = result["items"]
    page_count = ceil(result["total"] / page_size)
    if page >= page_count and page > 0:
        st.session_state.transaction_page = max(page_count - 1, 0)
        st.rerun()
    if not transactions:
        st.info("Транзакции не найдены")
        return

    df = pd.DataFrame([{
        "ID": t["id"],
        "Дата": t["date"].replace("T", " ")[:19],
        "Описание": t["description"],
        "Категория": (income_category(t["bank_category"] or "Не определено") if t["type"] == "income" else
                      (t["category"]["name"] if t["category"] else (t["bank_category"] or "Не определено"))),
        "Сумма, ₽": t["amount"] / 100 if t["type"] == "income" else -t["amount"] / 100,
        "Тип": "Доход" if t["type"] == "income" else "Расход",
        "Банк": t["bank"]
    } for t in transactions])
    st.dataframe(df, hide_index=True, column_config={
        "Сумма, ₽": st.column_config.NumberColumn("Сумма", format="%.2f ₽"),
        "Описание": st.column_config.TextColumn("Описание", width="large"),
        "ID": st.column_config.NumberColumn("ID", format="%d")
    })

    metric_cards([
        ("Операций по фильтрам", str(result["total"])),
        ("Доходы", money(result["income"] / 100)),
        ("Расходы", money(result["expenses"] / 100))
    ])
    st.caption("Итоги по всем найденным операциям, включая переводы")

    # пагинация
    col1, col2, col3 = st.columns(3)
    if col1.button("Назад", disabled=page == 0):
        st.session_state.transaction_page = page - 1
        st.rerun()
    col2.write(f"Страница {page + 1} из {page_count}")
    if col3.button("Вперёд", disabled=page + 1 >= page_count):
        st.session_state.transaction_page = page + 1
        st.rerun()

    st.subheader("Управление операциями")
    transaction_map = {t["id"]: t for t in transactions}
    previous_selection = st.session_state.get('batch_selected', {})
    selected = dict(previous_selection) if isinstance(previous_selection, dict) else {}
    version = st.session_state.get('batch_selection_version', 0)
    current = st.multiselect(
        "Выберите операции на этой странице", list(transaction_map),
        default=[transaction_id for transaction_id in transaction_map if transaction_id in selected],
        format_func=lambda transaction_id: (
            f"#{transaction_id} — {transaction_map[transaction_id]['description']} · {transaction_map[transaction_id]['date'][:10]} · "
            f"{'Доход' if transaction_map[transaction_id]['type'] == 'income' else 'Расход'} "
            f"{money(transaction_map[transaction_id]['amount'] / 100)}"
        ),
        key=f"batch_selection_{version}_{page}"
    )
    for transaction_id in transaction_map:
        selected.pop(transaction_id, None)
    selected.update({transaction_id: transaction_map[transaction_id]['type'] for transaction_id in current})
    st.session_state.batch_selected = selected
    selected_ids = sorted(selected)
    st.caption(f"Выбрано операций: {len(selected_ids)}. Можно выбирать на разных страницах; при изменении фильтров выбор сбросится.")
    too_many = len(selected_ids) > 1000
    if too_many:
        st.warning("За один раз можно выбрать не больше 1000 операций.")
    has_income = 'income' in selected.values()
    if has_income:
        st.caption("Категорию можно изменить только у расходов. Для этого уберите доходы из выбора.")
    if categories:
        new_category = st.selectbox("Новая категория", list(category_names), format_func=lambda x: category_names[x])
        if st.button("Изменить категорию", type="primary", disabled=not selected_ids or has_income or too_many):
            result = api_request("PATCH", "/transactions/categories/bulk", json={
                "transaction_ids": selected_ids, "category_id": new_category
            })
            st.session_state.notice = f"Категория изменена для операций: {result['updated']}"
            st.session_state.batch_selected = {}
            st.session_state.batch_selection_version = version + 1
            st.rerun()

    confirmation_key = f"confirm_batch_delete_{version}_{'_'.join(map(str, selected_ids))}"
    confirm = st.checkbox("Подтверждаю удаление выбранных операций", key=confirmation_key, disabled=not selected_ids)
    if st.button("Удалить выбранные операции", disabled=not selected_ids or not confirm or too_many):
        result = api_request("POST", "/transactions/delete/bulk", json={"transaction_ids": selected_ids})
        st.session_state.notice = f"Удалено операций: {result['deleted']}"
        st.session_state.batch_selected = {}
        st.session_state.batch_selection_version = version + 1
        st.rerun()

# сравнение финансовых периодов
def comparison_page(available: tuple | None):
    st.header("Сравнение периодов")
    if available is None:
        st.info("Добавьте операции, чтобы сравнить периоды")
        return
    start, end = available
    st.caption(f"Доступные данные: {start:%d.%m.%Y} — {end:%d.%m.%Y}")
    if start == end:
        st.info("Для сравнения разных периодов нужны данные за несколько дней")
        return
    midpoint = start + (end - start) // 2
    with st.form("comparison_form"):
        col1, col2 = st.columns(2)
        first_period = col1.date_input("Первый период", value=(start, midpoint),
            min_value=start, max_value=end, format="DD.MM.YYYY", key=f"first_period_{start}_{end}")
        second_period = col2.date_input("Второй период", value=(midpoint + timedelta(days=1), end),
            min_value=start, max_value=end, format="DD.MM.YYYY", key=f"second_period_{start}_{end}")
        submitted = st.form_submit_button("Сравнить", type="primary")

    if not submitted:
        return
    if len(first_period) != 2 or len(second_period) != 2:
        st.warning("Выберите начало и конец обоих периодов")
        return
    first_start, first_end = first_period
    second_start, second_end = second_period
    result = api_request("GET", "/analytics/comparison", params={
        "first_start": first_start.isoformat(), "first_end": first_end.isoformat(),
        "second_start": second_start.isoformat(), "second_end": second_end.isoformat()
    })
    first, second = result["first"], result["second"]
    df = pd.DataFrame({
        "Показатель": ["Доходы", "Расходы", "Средняя покупка"],
        "Первый период": [money(first["income"]), money(first["expenses"]), money(first["average_purchase"])],
        "Второй период": [money(second["income"]), money(second["expenses"]), money(second["average_purchase"])]
    })
    st.dataframe(df, hide_index=True)

    def format_change(value):
        return f"{value:+.2f}%".replace(".", ",") if value is not None else "Нет базы сравнения"

    metric_cards([
        ("Разница доходов", money(result["income_difference"])),
        ("Изменение доходов", format_change(result["income_change_percent"])),
        ("Разница расходов", money(result["difference"])),
        ("Изменение расходов", format_change(result["change_percent"]))
    ])
    st.caption("Изменения рассчитаны относительно первого периода")
    with st.container(border=True):
        st.subheader("Сравнение доходов и расходов")
        show_chart(comparison_chart(result), "comparison")

# отображение обнаруженных необычных расходов
def anomalies_page(available: tuple | None):
    st.header("Необычные операции")
    params = date_filter("anomalies", available)
    anomalies = api_request("GET", "/analytics/anomalies", params=params)
    anomalies = sorted(anomalies, key=lambda a: (abs(a["amount"]), a["id"]), reverse=True)
    if not anomalies:
        metric_cards([("Обнаружено операций", "0"), ("Общая сумма", money(0))])
        st.info("Необычные операции не обнаружены или недостаточно данных для сравнения")
        return

    categories = sorted({a["category"] for a in anomalies})
    col1, col2 = st.columns(2)
    category = col1.selectbox("Категория", [None] + categories, format_func=lambda x: x or "Все")
    min_amount = col2.number_input("Сумма расхода от, ₽", min_value=0.0, value=0.0, step=100.0, format="%.2f")
    selected = [a for a in anomalies if (category is None or a["category"] == category) and abs(a["amount"]) >= min_amount]
    metric_cards([
        ("Обнаружено операций", str(len(selected))),
        ("Общая сумма", money(sum(abs(a["amount"]) for a in selected))),
        ("Крупнейший необычный расход", money(max((abs(a["amount"]) for a in selected), default=0)))
    ])

    filters = (params, category, min_amount, [a["id"] for a in selected])
    if st.session_state.get("anomaly_filters") != filters:
        st.session_state.anomaly_filters = filters
        st.session_state.anomaly_limit = 3

    if not selected:
        st.info("Нет необычных операций по выбранным фильтрам")
        return
    limit = st.session_state.get("anomaly_limit", 3)
    for anomaly in selected[:limit]:
        with st.container(border=True):
            col1, col2 = st.columns([3, 1], vertical_alignment="center")
            name = anomaly["description"].split(". Операция по карте")[0]
            col1.text(name)
            col2.markdown(f"**{money(abs(anomaly['amount']))}**")
            operation_date = pd.Timestamp(anomaly["date"]).strftime("%d.%m.%Y, %H:%M")
            st.caption(f"{operation_date} · {anomaly['category']}")
            st.write(
                f"Расход выше границы {money(anomaly['threshold'])}, рассчитанной по "
                f"{anomaly['history_count']} другим расходам той же категории за выбранный период."
            )

    if limit < len(selected):
        if st.button(f"Показать ещё {min(3, len(selected) - limit)}", width="stretch"):
            st.session_state.anomaly_limit = limit + 3
            st.rerun()
    st.caption("Необычный расход — не обязательно ошибочная или мошенническая операция")

# детализация ежедневных расходов
def daily_details(summary: dict, params: dict):
    st.subheader("Расходы за день")

    date_from = date.fromisoformat(params["date_from"]) if "date_from" in params else None
    date_to = date.fromisoformat(params["date_to"]) if "date_to" in params else None

    default_day = date.fromisoformat(max(summary["by_day"])) if summary["by_day"] else date.today()
    if date_from and default_day < date_from:
        default_day = date_from
    if date_to and default_day > date_to:
        default_day = date_to

    selected_day = st.date_input(
        "Выберите день",
        value=default_day,
        min_value=date_from,
        max_value=date_to,
        format="DD.MM.YYYY",
        key=f"daily_date_{date_from}_{date_to}"
    )

    if selected_day is None:
        return

    result = api_request("GET", "/analytics/day", params={"day": selected_day.isoformat()})

    metric_cards([
        ("Всего потрачено", money(result["total"])),
        ("Количество расходов", str(result["count"]))
    ])

    if not result["transactions"]:
        st.info("За выбранный день расходов не зарегистрировано")
        return

    col1, col2 = st.columns([1, 1.4])
    with col1:
        with st.container(border=True):
            st.subheader("На что потрачены деньги")
            category_list(result["by_category"], result["total"], show_percent=False)

    with col2:
        with st.container(border=True):
            st.subheader("История покупок")
            expense_list(result["transactions"])
