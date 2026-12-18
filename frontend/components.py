from html import escape
import streamlit as st

# адаптивные карточки показателей
def metric_cards(metrics: list[tuple[str, str]]):
    cards = "".join(
        f'<div class="finance-metric">'
        f'<div class="finance-metric-label">{escape(label)}</div>'
        f'<div class="finance-metric-value">{escape(value)}</div>'
        f'</div>'
        for label, value in metrics
    )

    st.html("""
        <style>
            .finance-metrics {
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(min(100%, 14rem), 1fr));
                gap: 14px;
                margin: 8px 0 16px;
            }
            .finance-metric {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
                padding: 20px;
                min-width: 0;
            }
            .finance-metric-label {
                font-size: 15px;
                color: #64748B;
                margin-bottom: 12px;
            }
            .finance-metric-value {
                font-size: clamp(1.2rem, 1.8vw, 1.65rem);
                font-weight: 600;
                color: #172B43;
                font-variant-numeric: tabular-nums;
                white-space: normal;
                overflow-wrap: anywhere;
                line-height: 1.3;
            }
        </style>
    """ + f'<div class="finance-metrics">{cards}</div>')

# отображение расходов по категориям
def category_list(data: dict, total: float, show_percent: bool = True, share_label: str = "от расходов"):
    if not data:
        st.info("Нет данных за выбранный период")
        return

    rows = ""
    for name, amount in sorted(data.items(), key=lambda item: item[1], reverse=True):
        percent = min(amount / total * 100, 100) if total > 0 else 0
        value = f"{amount:,.2f}".replace(",", " ").replace(".", ",")

        percent_text = f'<div class="finance-category-percent">{percent:.1f}% {escape(share_label)}</div>' if show_percent else ""
        rows += f"""
            <div class="finance-category">
                <div class="finance-category-header">
                    <span>{escape(str(name))}</span>
                    <strong>{value} ₽</strong>
                </div>
                <div class="finance-progress">
                    <div style="width: {percent:.2f}%"></div>
                </div>
                {percent_text}
            </div>
        """

    st.html("""
        <style>
            .finance-category {
                margin: 18px 0 24px;
            }
            .finance-category-header {
                display: flex;
                justify-content: space-between;
                flex-wrap: wrap;
                gap: 8px;
                color: #172B43;
                font-size: 15px;
                margin-bottom: 10px;
            }
            .finance-progress {
                background: #EDF2F6;
                height: 10px;
                border-radius: 10px;
                overflow: hidden;
            }
            .finance-progress div {
                background: #147D70;
                height: 100%;
                border-radius: 10px;
            }
            .finance-category-percent {
                color: #64748B;
                font-size: 13px;
                margin-top: 6px;
            }
        </style>
    """ + rows)

# отображение списка покупок
def expense_list(transactions: list[dict]):
    rows = ""
    for t in transactions:
        description = escape(t["description"])
        category = escape(t["category"])
        time = escape(t["date"][11:16])
        amount = f"{t['amount']:,.2f}".replace(",", " ").replace(".", ",")

        rows += f"""
            <div class="finance-expense">
                <div class="finance-expense-info">
                    <div class="finance-expense-name">{description}</div>
                    <div class="finance-expense-meta">{time} · {category}</div>
                </div>
                <div class="finance-expense-amount">−{amount} ₽</div>
            </div>
        """

    st.html("""
        <style>
            .finance-expense {
                display: flex;
                align-items: center;
                justify-content: space-between;
                flex-wrap: wrap;
                gap: 12px;
                padding: 16px 0;
                border-bottom: 1px solid #E2E8F0;
            }
            .finance-expense:last-child {
                border-bottom: none;
            }
            .finance-expense-info {
                flex: 1;
                min-width: 150px;
                overflow-wrap: anywhere;
            }
            .finance-expense-name {
                color: #172B43;
                font-size: 15px;
                font-weight: 500;
            }
            .finance-expense-meta {
                color: #64748B;
                font-size: 13px;
                margin-top: 5px;
            }
            .finance-expense-amount {
                color: #172B43;
                font-size: 16px;
                font-weight: 600;
            }
        </style>
    """ + rows)

# расшифровка кольцевой диаграммы
def category_legend(data: dict, colors: dict):
    total = sum(data.values())
    rows = ""

    for name, amount in data.items():
        percent = amount / total * 100 if total else 0
        value = f"{amount:,.2f}".replace(",", " ").replace(".", ",")

        rows += f"""
            <div class="finance-legend-row">
                <div class="finance-legend-name">
                    <span class="finance-legend-color"
                          style="background: {colors[name]}"></span>
                    <span>{escape(str(name))}</span>
                </div>
                <div class="finance-legend-value">
                    <strong>{value} ₽</strong>
                    <small>{percent:.1f}%</small>
                </div>
            </div>
        """

    st.html("""
        <style>
            .finance-legend-row {
                display: flex;
                justify-content: space-between;
                align-items: center;
                gap: 12px;
                padding: 10px 0;
                border-bottom: 1px solid #EDF2F6;
            }
            .finance-legend-row:last-child {
                border-bottom: none;
            }
            .finance-legend-name {
                display: flex;
                align-items: center;
                gap: 10px;
                min-width: 0;
                overflow-wrap: anywhere;
                font-size: 15px;
                color: #172B43;
            }
            .finance-legend-color {
                width: 12px;
                height: 12px;
                border-radius: 3px;
                flex-shrink: 0;
            }
            .finance-legend-value {
                text-align: right;
                font-size: 15px;
                color: #172B43;
                flex-shrink: 0;
            }
            .finance-legend-value small {
                display: block;
                color: #64748B;
                font-size: 13px;
            }
        </style>
    """ + rows)