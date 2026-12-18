from datetime import date
import streamlit as st
from frontend.api_client import APIError, api_request
from frontend.views import overview_page, upload_page, transactions_page, comparison_page, anomalies_page

st.set_page_config(page_title="Finance Analyzer", page_icon="💰", layout="wide", initial_sidebar_state="expanded")

pages = {
    "Обзор": (overview_page, ":material/dashboard:"),
    "Необычные операции": (anomalies_page, ":material/monitoring:"),
    "Сравнение периодов": (comparison_page, ":material/bar_chart:"),
    "Транзакции": (transactions_page, ":material/receipt_long:"),
    "Загрузка выписки": (upload_page, ":material/upload_file:")
}

if st.session_state.get("active_page") not in pages:
    st.session_state.active_page = "Обзор"

def select_page(page: str):
    st.session_state.active_page = page

st.sidebar.title("Finance Analyzer")
st.sidebar.divider()

for label, (view, icon) in pages.items():
    st.sidebar.button(
        label,
        icon=icon,
        width="stretch",
        type="primary" if st.session_state.active_page == label else "secondary",
        key=f"nav_{label}",
        on_click=select_page,
        args=(label,)
    )

if "notice" in st.session_state:
    st.success(st.session_state.pop("notice"))

try:
    period = api_request("GET", "/analytics/period")
    available = None
    if period["date_from"] and period["date_to"]:
        available = (date.fromisoformat(period["date_from"]), date.fromisoformat(period["date_to"]))
        st.sidebar.divider()
        st.sidebar.caption("Доступный период")
        st.sidebar.write(f"{available[0]:%d.%m.%Y} — {available[1]:%d.%m.%Y}")
    else:
        st.sidebar.caption("Нет загруженных операций")
    pages[st.session_state.active_page][0](available)
except APIError as error:
    st.error(str(error))