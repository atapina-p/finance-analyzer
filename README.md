# Finance Analyzer

Приложение для анализа личных финансов на Python.

## Возможности

- Загрузка банковских выписок CSV и Excel
- Автоматическая классификация расходов
- Визуализация доходов и расходов
- Анализ финансовых привычек
- Обнаружение необычных операций

## Технологии

- Python
- FastAPI
- Streamlit
- Pandas
- Scikit-learn
- Plotly

## Установка

1. Клонировать репозиторий.
2. Создать виртуальное окружение.
3. Установить зависимости:

```bash
python -m pip install -r requirements.txt
```

## Запуск

Backend:

```bash
python -m uvicorn backend.main:app --reload
```

Frontend (в другом терминале):

```bash
python -m streamlit run frontend/app.py
```