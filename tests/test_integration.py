from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.dependencies import get_db
from backend.main import app
from database.connection import Base

ROOT = Path(__file__).resolve().parents[1]

# отдельная база в памяти, не затрагивающая пользовательские данные
@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def test_db():
        with session_factory() as db:
            try:
                yield db
            except Exception:
                db.rollback()
                raise

    app.dependency_overrides[get_db] = test_db
    try:
        # таблицы уже созданы в отдельной БД, запуск lifespan не требуется
        test_client = TestClient(app)
        try:
            yield test_client
        finally:
            test_client.close()
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

def upload_csv(client, filename="transactions.csv"):
    data = (ROOT / "processing" / "transactions.csv").read_bytes()
    response = client.post("/upload", files={"file": (filename, data, "text/csv")}, data={"bank": "Сбербанк"})
    assert response.status_code == 201, response.text
    return response.json()

def test_empty_state(client):
    assert client.get("/analytics/period").json() == {"date_from": None, "date_to": None}
    assert client.get("/transactions/page").json() == {"items": [], "total": 0, "income": 0, "expenses": 0}
    assert client.get("/analytics/summary").json()["income_by_source"] == {}
    assert client.get("/upload").json() == []

def test_csv_pagination_and_filter_totals(client):
    uploaded = upload_csv(client)
    assert uploaded["accepted_transactions"] == 51
    page1 = client.get("/transactions/page", params={"limit": 20}).json()
    page2 = client.get("/transactions/page", params={"limit": 20, "offset": 20}).json()
    assert page1["total"] == page2["total"] == 51
    assert len(page1["items"]) == len(page2["items"]) == 20
    assert {t["id"] for t in page1["items"]}.isdisjoint(t["id"] for t in page2["items"])
    filtered = client.get("/transactions/page", params={"transaction_type": "expense", "limit": 1}).json()
    expenses = client.get("/transactions", params={"transaction_type": "expense"}).json()
    assert filtered["total"] == len(expenses)
    assert filtered["income"] == 0
    assert filtered["expenses"] == sum(t["amount"] for t in expenses)
    expense = expenses[0]
    if expense["category_id"]:
        params = {"category_id": expense["category_id"], "date_from": expense["date"], "date_to": expense["date"]}
        filtered = client.get("/transactions/page", params=params).json()
        expected = client.get("/transactions", params=params).json()
        assert filtered["total"] == len(expected)
        assert filtered["expenses"] == sum(t["amount"] for t in expected if t["type"] == "expense")
    duplicate = client.post("/upload", files={"file": ("another.csv", (ROOT / "processing" / "transactions.csv").read_bytes())}, data={"bank": "Сбербанк"})
    assert duplicate.status_code == 409

def test_income_period_and_anomalies(client):
    upload_csv(client)
    period = client.get("/analytics/period").json()
    assert period["date_from"] == "2026-10-01"
    assert period["date_to"] >= period["date_from"]
    summary = client.get("/analytics/summary", params=period).json()
    assert summary["income"] == 34500
    assert summary["expenses"] == 31018.81
    assert sum(summary["income_by_category"].values()) == pytest.approx(summary["income"])
    assert sum(summary["income_by_source"].values()) == pytest.approx(summary["income"])
    result = client.get("/analytics/comparison", params={
        "first_start": "2026-10-01", "first_end": "2026-10-15",
        "second_start": "2026-10-16", "second_end": "2026-10-31"
    }).json()
    assert result["income_difference"] == pytest.approx(result["second"]["income"] - result["first"]["income"])
    anomalies = client.get("/analytics/anomalies").json()
    assert len(anomalies) == 4
    for operation in anomalies:
        assert abs(operation["amount"]) > operation["threshold"]
        assert operation["median"] > 0 and operation["history_count"] >= 4
    daily = client.get("/analytics/day", params={"day": "2026-10-01"}).json()
    assert daily["total"] == pytest.approx(sum(t["amount"] for t in daily["transactions"]))

def test_manual_transaction_and_statement_deletion(client):
    uploaded = upload_csv(client)
    manual_data = {"date": "2026-12-15T12:00:00", "description": "Стипендия", "amount": 125000,
                   "type": "income", "bank": "Наличные", "income_source": "Стипендия"}
    manual = client.post("/transactions", json=manual_data)
    assert manual.status_code == 201, manual.text
    manual = manual.json()
    expense = client.post("/transactions", json={**manual_data, "description": "Пятёрочка",
        "type": "expense", "income_source": None, "amount": 10000})
    assert expense.status_code == 201, expense.text
    assert expense.json()["category"]["name"] == "Продукты"
    assert client.get("/analytics/period").json()["date_to"] == "2026-12-15"
    files = client.get("/upload").json()
    assert len(files) == 1 and files[0]["transaction_count"] == 51
    assert client.delete(f"/upload/{manual['source_file_id']}").status_code == 404
    deleted = client.delete(f"/upload/{uploaded['file_id']}")
    assert deleted.status_code == 200 and deleted.json()["deleted_transactions"] == 51
    assert client.get("/transactions/page").json()["total"] == 2
    assert client.get("/upload").json() == []
    assert client.get("/analytics/period").json() == {"date_from": "2026-12-15", "date_to": "2026-12-15"}
    assert client.get("/analytics/summary").json()["income_by_source"] == {"Стипендия": 1250.0}
    assert client.delete(f"/transactions/{manual['id']}").status_code == 200
    assert client.get("/transactions/page").json()["total"] == 1
    # удалённую выписку можно импортировать снова
    upload_csv(client)

def make_pdf():
    # синтетический PDF с координатами строк, соответствующими парсеру Сбера
    with fitz.open() as pdf:
        page = pdf.new_page(width=595, height=842)
        page.insert_font(fontname="fixture", fontbuffer=fitz.Font("cjk").buffer)

        def put(x, y, text):
            page.insert_text((x, y), text, fontname="fixture", fontsize=9)

        put(35, 40, "Выписка по счёту дебетовой карты")
        for y, day, category, amount, balance, description in [
            (100, "02.12.2026", "Кафе", "100,00", "900,00", "Кофейня"),
            (150, "01.12.2026", "Доходы", "+1000,00", "1000,00", "Зарплата")
        ]:
            for x, text in [(40, day), (100, "12:00"), (150, category), (415, amount), (515, balance)]:
                put(x, y, text)
            for x, text in [(40, day), (100, "123456"), (150, description)]:
                put(x, y + 12, text)
        return pdf.tobytes(garbage=4, deflate=True)

def test_pdf_upload(client):
    data = make_pdf()
    invalid_bank = client.post("/upload", files={"file": ("statement.pdf", data, "application/pdf")}, data={"bank": "ВТБ"})
    assert invalid_bank.status_code == 400
    result = client.post("/upload", files={"file": ("statement.pdf", data, "application/pdf")}, data={"bank": "Сбербанк"})
    assert result.status_code == 201, result.text
    assert result.json()["accepted_transactions"] == 2
    rows = client.get("/transactions").json()
    assert rows[0]["amount"] == 10000 and rows[0]["type"] == "expense"
    assert rows[0]["balance_after"] == 90000 and rows[0]["processing_date"] == "2026-12-02"
    assert rows[1]["amount"] == 100000 and rows[1]["type"] == "income"
    assert client.post("/upload", files={"file": ("copy.pdf", data, "application/pdf")}, data={"bank": "Сбербанк"}).status_code == 409
    assert client.post("/upload", files={"file": ("invalid.pdf", b"not a pdf", "application/pdf")}, data={"bank": "Сбербанк"}).status_code == 400

def test_streamlit_navigation_and_filters(client, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from frontend import api_client, views

    def request(method, endpoint, **kwargs):
        response = client.request(method, endpoint, **kwargs)
        if not response.is_success:
            raise api_client.APIError(str(response.json()))
        return response.json()

    monkeypatch.setattr(api_client, "api_request", request)
    monkeypatch.setattr(views, "api_request", request)
    at = AppTest.from_file(str(ROOT / "frontend" / "app.py"), default_timeout=20).run()
    assert not at.exception and not at.error

    upload_csv(client)
    at.run()
    assert not at.exception and not at.error
    assert at.date_input[0].value[0].isoformat() == "2026-10-01"
    next(b for b in at.button if b.label == "Посмотреть необычные операции").click().run()
    assert not at.exception and not at.error
    assert at.header[0].value == "Необычные операции"
    next(b for b in at.button if b.label.startswith("Показать ещё")).click().run()
    assert not at.exception and not at.error
    assert not any(b.label.startswith("Показать ещё") for b in at.button)
    next(n for n in at.number_input if n.label == "Сумма расхода от, ₽").set_value(100000.0).run()
    assert not at.exception and not at.error
    assert any("Нет необычных операций" in info.value for info in at.info)

    at.button(key="nav_Транзакции").click().run()
    assert not at.exception and not at.error
    assert any("Страница 1 из 3" in m.value for m in at.markdown)
    next(b for b in at.button if b.label == "Вперёд").click().run()
    assert any("Страница 2 из 3" in m.value for m in at.markdown)
    assert not at.exception and not at.error

    at.button(key="nav_Сравнение периодов").click().run()
    assert not at.exception and not at.error
    assert len(at.date_input) == 2
    next(b for b in at.button if b.label == "Сравнить").click().run()
    assert not at.exception and not at.error

    at.button(key="nav_Загрузка выписки").click().run()
    assert not at.exception and not at.error
    assert any(b.label == "Удалить" and b.disabled for b in at.button)
