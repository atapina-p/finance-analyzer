import pandas as pd
import plotly.graph_objects as go
import streamlit as st

PRIMARY = "#147D70"
SECONDARY = "#5487A4"
EXPENSE_COLOR = "#E6AA61"
TEXT_COLOR = "#172B43"
GRID_COLOR = "#E5EAF0"

PALETTE = [
    "#147D70", "#5487A4", "#E6AA61", "#8F83B9",
    "#A5C9C4", "#D98C82", "#7895C1", "#B6BE93",
    "#6274C9", "#D56B55", "#B68A62", "#5AAE91",
    "#8796A8", "#C88CB4", "#D4B65F", "#93B7D0"
]

def category_colors(data: dict) -> dict:
    return {name: PALETTE[i % len(PALETTE)] for i, name in enumerate(data)}

# общий стиль графиков
def style_chart(fig: go.Figure, height: int = 340) -> go.Figure:
    fig.update_layout(
        template="plotly_white",
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TEXT_COLOR, size=13),
        margin=dict(l=15, r=15, t=20, b=20),
        separators=", ",
        dragmode=False,
        hoverlabel=dict(
            bgcolor="#FFFFFF",
            bordercolor="#CBD5E1",
            font=dict(color=TEXT_COLOR, size=13)
        )
    )
    fig.update_xaxes(gridcolor=GRID_COLOR)
    fig.update_yaxes(gridcolor=GRID_COLOR)
    return fig

# отображение графика в интерфейсе
def show_chart(fig: go.Figure | None, key: str):
    if fig is None:
        st.info("Нет данных за выбранный период")
    else:
        st.plotly_chart(fig, width="stretch", theme=None, key=key,
                       config={"displayModeBar": False, "responsive": True})

# распределение расходов по категориям
def category_chart(data: dict) -> go.Figure | None:
    if not data:
        return None

    colors = category_colors(data)
    fig = go.Figure(go.Pie(
        labels=list(data),
        values=list(data.values()),
        hole=0.6,
        sort=False,
        textinfo="percent",
        textposition="inside",
        insidetextorientation="horizontal",
        marker=dict(colors=list(colors.values()), line=dict(color="#FFFFFF", width=2)),
        hovertemplate="%{label}<br>%{value:,.2f} ₽<br>%{percent}<extra></extra>"
    ))
    fig.update_layout(
        showlegend=False,
        uniformtext_minsize=12,
        uniformtext_mode="hide"
    )
    fig = style_chart(fig, height=420)
    fig.update_layout(margin=dict(l=5, r=5, t=5, b=5))
    return fig

# ежедневная динамика расходов
def daily_chart(data: dict) -> go.Figure | None:
    if not data:
        return None

    series = pd.Series(data, dtype="float64")
    series.index = pd.to_datetime(series.index)
    series = series.sort_index().asfreq("D", fill_value=0)

    fig = go.Figure(go.Scatter(
        x=series.index,
        y=series.values,
        mode="lines+markers" if len(series) <= 60 else "lines",
        line=dict(color=PRIMARY, width=2.5),
        marker=dict(size=6),
        fill="tozeroy",
        fillcolor="rgba(20,125,112,0.12)",
        hovertemplate="%{x|%d.%m.%Y}<br>Расходы: %{y:,.2f} ₽<extra></extra>"
    ))
    fig.update_xaxes(tickformat="%d.%m")
    fig.update_yaxes(ticksuffix=" ₽", rangemode="tozero", tickformat=",.2~f")
    return style_chart(fig)

# ежемесячная динамика расходов
def monthly_chart(data: dict) -> go.Figure | None:
    if not data:
        return None

    months = pd.period_range(min(data), max(data), freq="M").astype(str)
    fig = go.Figure(go.Bar(
        x=list(months),
        y=[data.get(month, 0) for month in months],
        marker_color=SECONDARY,
        hovertemplate="%{x}<br>Расходы: %{y:,.2f} ₽<extra></extra>"
    ))
    fig.update_xaxes(type="category", showgrid=False)
    fig.update_yaxes(ticksuffix=" ₽", rangemode="tozero", tickformat=",.2~f")
    return style_chart(fig)

# сравнение доходов и расходов за два периода
def comparison_chart(result: dict) -> go.Figure:
    first = result["first"]
    second = result["second"]
    periods = ["Первый период", "Второй период"]

    fig = go.Figure([
        go.Bar(
            name="Доходы",
            x=periods,
            y=[first["income"], second["income"]],
            marker_color=PRIMARY,
            hovertemplate="Доходы: %{y:,.2f} ₽<extra></extra>"
        ),
        go.Bar(
            name="Расходы",
            x=periods,
            y=[first["expenses"], second["expenses"]],
            marker_color=EXPENSE_COLOR,
            hovertemplate="Расходы: %{y:,.2f} ₽<extra></extra>"
        )
    ])
    fig.update_layout(barmode="group", legend=dict(orientation="h", y=1.1))
    fig.update_yaxes(ticksuffix=" ₽", rangemode="tozero", tickformat=",.2~f")
    return style_chart(fig, height=380)
