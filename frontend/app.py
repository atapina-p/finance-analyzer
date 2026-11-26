import streamlit as st

st.set_page_config(
    page_title="Finance Analyzer",
    page_icon="💰",
    layout="wide"
)

st.title("💰 Finance Analyzer")

st.write("Приложение для анализа личных финансов")

st.subheader("Загрузка банковской выписки")

uploaded_file = st.file_uploader(
    "Загрузите выписку в формате CSV или Excel",
    type=["csv", "xlsx"]
)

if uploaded_file is not None:
    st.success("Файл успешно загружен!")