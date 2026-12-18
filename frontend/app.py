import streamlit as st
from frontend.api_client import APIError
from frontend.views import overview_page, upload_page, transactions_page, comparison_page, anomalies_page

st.set_page_config(page_title="Finance Analyzer", page_icon="💰", layout="wide", initial_sidebar_state="expanded")

pages = {
    "Обзор": (overview_page, ":material/dashboard:"),
    "Загрузка выписки": (upload_page, ":material/upload_file:"),
    "Транзакции": (transactions_page, ":material/receipt_long:"),
    "Сравнение периодов": (comparison_page, ":material/bar_chart:"),
    "Аномалии": (anomalies_page, ":material/monitoring:")
}

if "active_page" not in st.session_state:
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
    pages[st.session_state.active_page][0]()
except APIError as error:
    st.error(str(error))