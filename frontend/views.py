import pandas as pd
import streamlit as st
from datetime import date
from frontend.api_client import api_request
from frontend.charts import (
    category_chart, daily_chart, category_colors,
    monthly_chart, comparison_chart, show_chart
)
from frontend.components import metric_cards, category_list, expense_list, category_legend

# форматирование денежных сумм
def money(amount: float) -> str:
    return f"{amount:,.2f}".replace(",", " ").replace(".", ",") + " ₽"

# сброс выбранного периода
def clear_date_filter(key: str):
    st.session_state[key] = ()

# выбор периода
def date_filter(key: str, with_time: bool = False) -> dict:
    widget_key = f"{key}_range"
    col1, col2 = st.columns([3, 1.5], vertical_alignment="bottom")

    period = col1.date_input(
        "Период",
        value=[],
        format="DD.MM.YYYY",
        key=widget_key
    )
    col2.button("Весь период", key=f"{key}_reset", width="stretch",
                on_click=clear_date_filter, args=(widget_key,))

    if not period:
        return {}
    if len(period) != 2:
        st.info("Выберите конечную дату периода")
        st.stop()

    date_from, date_to = period

    return {
        "date_from": date_from.isoformat() + ("T00:00:00" if with_time else ""),
        "date_to": date_to.isoformat() + ("T23:59:59.999999" if with_time else "")
    }

# вывод таблицы статистики
def show_statistics(data: dict, column_name: str):
    if data:
        df = pd.DataFrame(list(data.items()), columns=[column_name, "Расходы, ₽"])
        st.dataframe(df, hide_index=True)
    else:
        st.info("Нет данных за выбранный период")

# страница общей финансовой статистики
def overview_page():
    st.header("Обзор финансов")
    params = date_filter("overview")
    summary = api_request("GET", "/analytics/summary", params=params)

    income = summary["income"]
    expenses = summary["expenses"]  

    metric_cards([
        ("Доходы", money(income)),
        ("Расходы", money(expenses)),
        ("Сальдо(разница)", money(income - expenses)),
        ("Средняя покупка", money(summary["average_purchase"]))
    ])

    st.caption("Статистика рассчитана без операций, распознанных как переводы")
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
    daily_details(summary, params)

# загрузка банковской выписки
def upload_page():
    st.header("Загрузка банковской выписки")
    with st.form("upload_form"):
        bank = st.text_input("Банк", placeholder="Сбербанк")
        file = st.file_uploader("Выберите банковскую выписку", type=["csv"])
        submitted = st.form_submit_button("Загрузить выписку", type="primary")

    if submitted:
        if file is None:
            st.warning("Выберите файл для загрузки")
        elif not bank.strip():
            st.warning("Укажите название банка")
        else:
            with st.spinner("Обработка и классификация транзакций..."):
                result = api_request(
                    "POST", "/upload",
                    files={"file": (file.name, file.getvalue(), "text/csv")},
                    data={"bank": bank.strip()}
                )
            st.success(result["message"])
            col1, col2, col3 = st.columns(3)
            col1.metric("Всего операций", result["total_transactions"])
            col2.metric("Сохранено", result["accepted_transactions"])
            col3.metric("Отклонено", result["rejected_transactions"])

# страница управления транзакциями
def transactions_page():
    st.header("Транзакции")

    if st.button("Повторная классификация"):
        with st.spinner("Классификация транзакций..."):
            result = api_request("POST", "/transactions/classify")
        st.success(f"Распознано: {result['classified']}, не определено: {result['unknown']}")

    with st.expander("Создать категорию"):
        with st.form("create_category"):
            name = st.text_input("Название категории")
            submitted = st.form_submit_button("Создать")
        if submitted:
            if name.strip():
                api_request("POST", "/categories", json={"name": name.strip()})
                st.success("Категория создана")
            else:
                st.warning("Введите название категории")

    categories = api_request("GET", "/categories")
    category_names = {c["id"]: c["name"] for c in categories}

    params = date_filter("transactions", with_time=True)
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

    page = st.session_state.get("transaction_page", 0)
    page_size = 20
    transactions = api_request("GET", "/transactions", params={
        **params, "offset": page * page_size, "limit": page_size + 1
    })
    has_next = len(transactions) > page_size
    transactions = transactions[:page_size]

    if not transactions and page > 0:
        st.session_state.transaction_page = page - 1
        st.rerun()
    if not transactions:
        st.info("Транзакции не найдены")
        return

    df = pd.DataFrame([{
        "ID": t["id"],
        "Дата": t["date"].replace("T", " ")[:19],
        "Описание": t["description"],
        "Категория": t["category"]["name"] if t["category"] else (t["bank_category"] or "Не определено"),
        "Сумма, ₽": t["amount"] / 100 if t["type"] == "income" else -t["amount"] / 100,
        "Тип": "Доход" if t["type"] == "income" else "Расход",
        "Банк": t["bank"]
    } for t in transactions])
    st.dataframe(df, hide_index=True, column_config={
        "Сумма, ₽": st.column_config.NumberColumn("Сумма", format="%.2f ₽"),
        "Описание": st.column_config.TextColumn("Описание", width="large"),
        "ID": st.column_config.NumberColumn("ID", format="%d")
    })

    # пагинация
    col1, col2, col3 = st.columns(3)
    if col1.button("Назад", disabled=page == 0):
        st.session_state.transaction_page = page - 1
        st.rerun()
    col2.write(f"Страница {page + 1}")
    if col3.button("Вперёд", disabled=not has_next):
        st.session_state.transaction_page = page + 1
        st.rerun()

    st.subheader("Управление операцией")
    transaction_map = {t["id"]: t for t in transactions}
    transaction_id = st.selectbox("Выберите операцию", list(transaction_map),
                                  format_func=lambda x: f"#{x} — {transaction_map[x]['description']}")
    transaction = transaction_map[transaction_id]

    if transaction["type"] == "expense" and categories:
        new_category = st.selectbox("Новая категория", list(category_names), format_func=lambda x: category_names[x])
        if st.button("Изменить категорию", type="primary"):
            api_request("PATCH", f"/transactions/{transaction_id}", json={"category_id": new_category})
            st.session_state.notice = "Категория успешно изменена"
            st.rerun()

    confirm = st.checkbox("Подтверждаю удаление операции", key=f"delete_{transaction_id}")
    if st.button("Удалить транзакцию", disabled=not confirm):
        api_request("DELETE", f"/transactions/{transaction_id}")
        st.session_state.notice = "Транзакция успешно удалена"
        st.rerun()

# сравнение финансовых периодов
def comparison_page():
    st.header("Сравнение периодов")
    with st.form("comparison_form"):
        col1, col2 = st.columns(2)
        first_period = col1.date_input("Первый период", value=[], format="DD.MM.YYYY", key="first_period")
        second_period = col2.date_input("Второй период", value=[], format="DD.MM.YYYY", key="second_period")
        submitted = st.form_submit_button("Сравнить", type="primary")

    if not submitted:
        return
    if len(first_period) != 2 or len(second_period) != 2:
        st.warning("Выберите начало и конец обоих периодов")
        return

    first_start, first_end = first_period
    second_start, second_end = second_period

    if not submitted:
        return
    if not all([first_start, first_end, second_start, second_end]):
        st.warning("Заполните все даты")
        return
    if first_start > first_end or second_start > second_end:
        st.error("Начало периода не может быть позже конца")
        return

    result = api_request("GET", "/analytics/comparison", params={
        "first_start": first_start.isoformat(),
        "first_end": first_end.isoformat(),
        "second_start": second_start.isoformat(),
        "second_end": second_end.isoformat()
    })

    first = result["first"]
    second = result["second"]
    df = pd.DataFrame({
        "Показатель": ["Доходы", "Расходы", "Средняя покупка"],
        "Первый период": [money(first["income"]), money(first["expenses"]), money(first["average_purchase"])],
        "Второй период": [money(second["income"]), money(second["expenses"]), money(second["average_purchase"])]
    })
    st.dataframe(df, hide_index=True)

    change = result["change_percent"]
    metric_cards([
        ("Разница расходов", money(result["difference"])),
        ("Изменение расходов", f"{change:.2f}%" if change is not None else "Не рассчитывается")
    ])
    with st.container(border=True):
        st.subheader("Сравнение доходов и расходов")
        show_chart(comparison_chart(result), "comparison")

# отображение обнаруженных аномалий
def anomalies_page():
    st.header("Необычные операции")

    col1, col2 = st.columns([2, 1])
    with col1:
        params = date_filter("anomalies")
    with col2:
        params["min_history"] = st.number_input(
            "Минимум операций для сравнения",
            min_value=2, value=4, step=1,
            help="Количество других расходов той же категории для поиска аномалий"
        )

    anomalies = api_request("GET", "/analytics/anomalies", params=params)
    anomalies = sorted(anomalies, key=lambda a: abs(a["amount"]), reverse=True)
    total_amount = sum(abs(a["amount"]) for a in anomalies)
    max_amount = max((abs(a["amount"]) for a in anomalies), default=0)

    metric_cards([
        ("Обнаружено операций", str(len(anomalies))),
        ("Общая сумма аномалий", money(total_amount)),
        ("Крупнейший необычный расход", money(max_amount))
    ])

    if not anomalies:
        st.info("Необычные операции не обнаружены или недостаточно данных")
        return

    anomaly_map = {a["id"]: a for a in anomalies}

    def format_anomaly(transaction_id):
        a = anomaly_map[transaction_id]
        name = a["description"].split(". Операция по карте")[0]
        day = pd.Timestamp(a["date"]).strftime("%d.%m.%Y")
        return f"{day} · {name} · {money(abs(a['amount']))}"

    with st.container(border=True):
        selected_id = st.selectbox("Выберите необычную операцию", list(anomaly_map),
                                   format_func=format_anomaly)
        anomaly = anomaly_map[selected_id]

        col1, col2 = st.columns([3, 1])
        with col1:
            st.subheader(anomaly["description"])
        with col2:
            st.caption("Сумма расхода")
            st.markdown(f"### {money(abs(anomaly['amount']))}")

        operation_date = pd.Timestamp(anomaly["date"]).strftime("%d.%m.%Y, %H:%M")
        st.caption(f"{operation_date} · {anomaly['category']} · ID {anomaly['id']}")

        st.markdown("**Причина обнаружения**")
        st.warning(anomaly["reason"])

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
            category_list(result["by_category"], result["total"])

    with col2:
        with st.container(border=True):
            st.subheader("История покупок")
            expense_list(result["transactions"])