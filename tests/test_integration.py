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
from database.init_db import init_category_catalog
from processing.categories import CATEGORIES, UNKNOWN

ROOT = Path(__file__).resolve().parents[1]

# отдельная база в памяти, не затрагивающая пользовательские данные
@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    init_category_catalog(engine)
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
    assert summary["income"] == 42000
    assert summary["expenses"] == 31018.81
    assert sum(summary["income_by_category"].values()) == pytest.approx(summary["income"])
    assert sum(summary["income_by_source"].values()) == pytest.approx(summary["income"])
    result = client.get("/analytics/comparison", params={
        "first_start": "2026-10-01", "first_end": "2026-10-15",
        "second_start": "2026-10-16", "second_end": "2026-10-31"
    }).json()
    assert result["income_difference"] == pytest.approx(result["second"]["income"] - result["first"]["income"])
    anomalies = client.get("/analytics/anomalies").json()
    assert anomalies == []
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

def make_pdf(title="Выписка по счёту дебетовой карты"):
    # синтетический PDF с координатами строк, соответствующими парсеру Сбера
    with fitz.open() as pdf:
        page = pdf.new_page(width=595, height=842)
        page.insert_font(fontname="fixture", fontbuffer=fitz.Font("cjk").buffer)

        def put(x, y, text):
            page.insert_text((x, y), text, fontname="fixture", fontsize=9)

        put(35, 40, title)
        for y, day, category, amount, balance, description in [
            (100, "02.12.2026", "Кафе", "100,00", "900,00", "Кофейня"),
            (150, "01.12.2026", "Доходы", "+1000,00", "1000,00", "Зарплата")
        ]:
            for x, text in [(40, day), (100, "12:00"), (150, category), (415, amount), (515, balance)]:
                put(x, y, text)
            for x, text in [(40, day), (100, "123456"), (150, description)]:
                put(x, y + 12, text)
        return pdf.tobytes(garbage=4, deflate=True)

@pytest.mark.parametrize("title", ["Выписка по счёту дебетовой карты", "Выписка по платёжному счёту"])
def test_pdf_upload(client, title):
    data = make_pdf(title)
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
    unsupported = make_pdf("Другая выписка")
    assert client.post("/upload", files={"file": ("other.pdf", unsupported, "application/pdf")}, data={"bank": "Сбербанк"}).status_code == 400


def test_categories_are_reused_across_statements_and_manual_creation(client):
    header = "date;description;category;amount;currency\n"
    first = header + (
        "2026-12-01 10:00:00;Магазин;Оплата по QR-коду СБП;-100;RUB\n"
        "2026-12-01 11:00:00;Магазин;ОПЛАТА  ПО QR–КОДУ СБП;-200;RUB\n"
        "2026-12-01 12:00:00;Кафе;Кафе;-50;RUB\n"
    )
    second = header + "2026-12-02 10:00:00;Магазин;Оплата по QR‑коду СБП;-300;RUB\n"
    for filename, data in [("first.csv", first), ("second.csv", second)]:
        response = client.post("/upload", files={"file": (filename, data.encode("utf-8"), "text/csv")}, data={"bank": "Сбербанк"})
        assert response.status_code == 201, response.text
    response = client.post("/upload", files={"file": ("statement.pdf", make_pdf(), "application/pdf")}, data={"bank": "Сбербанк"})
    assert response.status_code == 201, response.text

    categories = client.get("/categories").json()
    assert {c["name"] for c in categories} == set(CATEGORIES)
    transactions = client.get("/transactions").json()
    qr_rows = [t for t in transactions if t["description"] == "Магазин"]
    assert len({t["category_id"] for t in qr_rows}) == 1
    assert len({t["bank_category"] for t in qr_rows}) == 3
    assert len({t["category_id"] for t in transactions if t["bank_category"] == "Кафе"}) == 1
    summary = client.get("/analytics/summary").json()
    assert summary["by_category"]["Оплата по QR–коду СБП"] == 600
    response = client.post("/categories", json={"name": "оплата по qr—коду сбп"})
    assert response.status_code == 409
    assert client.post("/transactions/classify").status_code == 200
    assert len(client.get("/categories").json()) == len(CATEGORIES)


def test_statement_categories_and_learned_manual_choice(client):
    base = {c['name'] for c in client.get('/categories').json()}
    assert base == set(CATEGORIES)
    custom = client.post('/categories', json={'name': 'Домашние животные'}).json()
    header = 'date;description;category;amount;currency\n'
    first = header + ('2026-10-01 12:00:00;Зоомагазин;Прочие операции;-100;RUB\n'
                      '2026-10-01 13:00:00;Покупка;Общая категория;-100;RUB\n'
                      '2026-10-01 14:00:00;Другое место;Только первая;-100;RUB\n')
    second = header + ('2026-10-02 12:00:00;Зоомагазин;Прочие расходы;-200;RUB\n'
                       '2026-10-02 12:30:00;Магазин без правила;Прочие расходы;-150;RUB\n'
                       '2026-10-02 13:00:00;Покупка;Общая категория;-200;RUB\n')
    def upload(name, content):
        response = client.post('/upload', files={'file': (name, content.encode('utf-8'), 'text/csv')}, data={'bank': 'Сбербанк'})
        assert response.status_code == 201, response.text
        return response.json()['file_id']

    first_id = upload('one.csv', first)
    first_rows = client.get('/transactions').json()
    zoo = next(t for t in first_rows if t['description'] == 'Зоомагазин')
    assert zoo['category']['name'] == 'Другое'
    assert client.patch(f"/transactions/{zoo['id']}", json={'category_id': custom['id']}).status_code == 200
    second_id = upload('two.csv', second)
    zoo_rows = [t for t in client.get('/transactions').json() if t['description'] == 'Зоомагазин']
    assert len(zoo_rows) == 2 and all(t['category_id'] == custom['id'] for t in zoo_rows)
    assert next(t for t in client.get('/transactions').json() if t['description'] == 'Магазин без правила')['category']['name'] == 'Другое'
    assert client.post('/transactions/classify').status_code == 200
    assert client.delete(f'/upload/{first_id}').status_code == 200
    names = {c['name'] for c in client.get('/categories').json()}
    assert 'Только первая' not in names and 'Общая категория' in names
    assert 'Прочие операции' not in names and 'Прочие расходы' not in names
    assert client.delete(f'/upload/{second_id}').status_code == 200
    names = {c['name'] for c in client.get('/categories').json()}
    assert names == base | {'Домашние животные'}
    third_id = upload('three.csv', header + '2026-10-03 12:00:00;Зоомагазин;Прочие расходы;-300;RUB\n')
    assert client.get('/transactions').json()[0]['category_id'] == custom['id']
    assert client.delete(f'/upload/{third_id}').status_code == 200


def test_manual_category_for_transfer_is_included_in_analytics(client):
    data = ('date;description;category;amount;currency\n'
            '2026-10-01 12:00:00;Перевод в магазин;Перевод;-500;RUB\n'
            '2026-10-01 13:00:00;Другой перевод;Перевод;-200;RUB\n')
    response = client.post('/upload', files={'file': ('transfers.csv', data.encode('utf-8'), 'text/csv')}, data={'bank': 'Сбербанк'})
    assert response.status_code == 201, response.text
    rows = client.get('/transactions').json()
    selected = next(t for t in rows if t['description'] == 'Перевод в магазин')
    category = next(c for c in client.get('/categories').json() if c['name'] == 'Развлечения')
    assert client.get('/analytics/summary').json()['expenses'] == 0
    response = client.patch(f"/transactions/{selected['id']}", json={'category_id': category['id']})
    assert response.status_code == 200, response.text
    assert response.json()['is_category_manual'] is True
    summary = client.get('/analytics/summary').json()
    assert summary['expenses'] == 500 and summary['by_category'] == {'Развлечения': 500}
    assert client.get('/analytics/day', params={'day': '2026-10-01'}).json()['total'] == 500
    assert client.post('/transactions/classify').status_code == 200
    assert client.get('/analytics/summary').json()['expenses'] == 500


def test_incoming_transfers_count_as_income_and_share_display_category(client, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from frontend import api_client, views

    data = ('date;description;category;amount;currency\n'
            '2026-10-01 10:00:00;Перевод от друга;Перевод СБП;100;RUB\n'
            '2026-10-02 10:00:00;Перевод от семьи;Перевод на карту;200;RUB\n'
            '2026-10-02 11:00:00;Возврат покупки;Возврат покупки по QR-коду;40;RUB\n'
            '2026-10-02 12:00:00;Зарплата;Зарплата;400;RUB\n'
            '2026-10-02 13:00:00;Перевод в банк;Перевод СБП;-50;RUB\n'
            '2026-10-02 14:00:00;Кофейня;Кафе;-25;RUB\n')
    response = client.post('/upload', files={'file': ('transfers.csv', data.encode('utf-8'), 'text/csv')}, data={'bank': 'Сбербанк'})
    assert response.status_code == 201, response.text
    summary = client.get('/analytics/summary').json()
    assert summary['income'] == 740
    assert summary['expenses'] == 25
    assert summary['income_by_category'] == {'Переводы': 300, 'Зарплата': 400, 'Возврат покупки по QR-коду': 40}
    assert summary['income_by_source']['Перевод от друга'] == 100
    comparison = client.get('/analytics/comparison', params={
        'first_start': '2026-10-01', 'first_end': '2026-10-01',
        'second_start': '2026-10-02', 'second_end': '2026-10-02',
    }).json()
    assert comparison['first']['income'] == 100 and comparison['second']['income'] == 640
    rows = client.get('/transactions').json()
    assert {t['bank_category'] for t in rows if t['type'] == 'income'} >= {'Перевод СБП', 'Перевод на карту'}

    def request(method, endpoint, **kwargs):
        response = client.request(method, endpoint, **kwargs)
        if not response.is_success:
            raise api_client.APIError(str(response.json()))
        return response.json()
    monkeypatch.setattr(api_client, 'api_request', request)
    monkeypatch.setattr(views, 'api_request', request)
    at = AppTest.from_file(str(ROOT / 'frontend' / 'app.py'), default_timeout=20).run()
    assert any('Входящие переводы учитываются как доходы' in info.value for info in at.info)
    at.button(key='nav_Транзакции').click().run()
    assert not at.exception and not at.error
    table = at.dataframe[0].value.set_index('Описание')
    assert table.loc['Перевод от друга', 'Категория'] == 'Переводы'
    assert table.loc['Перевод от семьи', 'Категория'] == 'Переводы'
    assert table.loc['Перевод в банк', 'Категория'] == 'Перевод СБП'

    expense = next(t for t in rows if t['description'] == 'Перевод в банк')
    category = next(c for c in client.get('/categories').json() if c['name'] == 'Развлечения')
    assert client.patch(f"/transactions/{expense['id']}", json={'category_id': category['id']}).status_code == 200
    summary = client.get('/analytics/summary').json()
    assert summary['income'] == 740 and summary['expenses'] == 75


def test_bulk_category_change_is_atomic_and_preserves_manual_choice(client):
    data = ('date;description;category;amount;currency\n'
            '2026-10-01 12:00:00;Перевод в магазин;Перевод;-500;RUB\n'
            '2026-10-01 13:00:00;Магазин;Супермаркеты;-200;RUB\n'
            '2026-10-01 14:00:00;Магазин;Супермаркеты;-300;RUB\n'
            '2026-10-01 15:00:00;Зарплата;Доходы;1000;RUB\n')
    response = client.post('/upload', files={'file': ('bulk.csv', data.encode('utf-8'), 'text/csv')}, data={'bank': 'Сбербанк'})
    assert response.status_code == 201, response.text
    rows = client.get('/transactions').json()
    expense_ids = [t['id'] for t in rows if t['type'] == 'expense']
    income_id = next(t['id'] for t in rows if t['type'] == 'income')
    category_id = next(c['id'] for c in client.get('/categories').json() if c['name'] == 'Путешествия')
    original = {t['id']: (t['category_id'], t['is_category_manual']) for t in rows}
    for bad_ids, status in [(expense_ids + [income_id], 400), (expense_ids + [999999], 404)]:
        result = client.patch('/transactions/categories/bulk', json={'transaction_ids': bad_ids, 'category_id': category_id})
        assert result.status_code == status
        assert {t['id']: (t['category_id'], t['is_category_manual']) for t in client.get('/transactions').json()} == original
    result = client.patch('/transactions/categories/bulk', json={'transaction_ids': expense_ids + expense_ids[:1], 'category_id': category_id})
    assert result.status_code == 200 and result.json()['updated'] == 3
    assert all(t['category_id'] == category_id and t['is_category_manual'] for t in client.get('/transactions').json() if t['type'] == 'expense')
    assert client.get('/analytics/summary').json()['by_category']['Путешествия'] == 1000
    assert client.post('/transactions/classify').status_code == 200
    assert client.get('/analytics/summary').json()['by_category']['Путешествия'] == 1000
    assert client.patch('/transactions/categories/bulk', json={'transaction_ids': [], 'category_id': category_id}).status_code == 422


def test_bulk_deletion_is_atomic_and_allows_income_and_expense(client):
    upload_csv(client)
    rows = client.get('/transactions', params={'limit': 100}).json()
    expense = next(t for t in rows if t['type'] == 'expense')
    income = next(t for t in rows if t['type'] == 'income')
    ids = [expense['id'], income['id']]
    response = client.post('/transactions/delete/bulk', json={'transaction_ids': ids + [999999]})
    assert response.status_code == 404
    assert all(client.get(f'/transactions/{i}').status_code == 200 for i in ids)
    response = client.post('/transactions/delete/bulk', json={'transaction_ids': ids + ids[:1]})
    assert response.status_code == 200 and response.json()['deleted'] == 2
    assert all(client.get(f'/transactions/{i}').status_code == 404 for i in ids)
    assert client.post('/transactions/delete/bulk', json={'transaction_ids': []}).status_code == 422


def test_unknown_expense_is_assigned_to_other(client):
    data = 'date;description;category;amount;currency\n2026-10-01 12:00:00;Нет описания;;-100;RUB\n'
    response = client.post('/upload', files={'file': ('unknown.csv', data.encode('utf-8'), 'text/csv')}, data={'bank': 'Сбербанк'})
    assert response.status_code == 201, response.text
    assert client.get('/transactions').json()[0]['category']['name'] == 'Другое'
    assert 'Не определено' not in [c['name'] for c in client.get('/categories').json()]


def test_delete_category_moves_transactions_and_allows_restore(client):
    categories = client.get('/categories').json()
    products_id = next(c['id'] for c in categories if c['name'] == 'Продукты')
    other_id = next(c['id'] for c in categories if c['name'] == 'Другое')
    data = {'date': '2026-10-01T12:00:00', 'description': 'Пятёрочка', 'amount': 10000,
            'type': 'expense', 'bank': 'Наличные', 'category_id': products_id}
    created = client.post('/transactions', json=data)
    assert created.status_code == 201, created.text
    transaction_id = created.json()['id']
    assert client.delete(f'/categories/{other_id}').status_code == 400
    result = client.delete(f'/categories/{products_id}')
    assert result.status_code == 200 and result.json()['moved_transactions'] == 1
    moved = client.get(f'/transactions/{transaction_id}').json()
    assert moved['category_id'] == other_id and moved['is_category_manual']
    assert client.get('/analytics/summary').json()['by_category'] == {'Другое': 100}
    assert client.post('/transactions/classify').status_code == 200
    new = client.post('/transactions', json={**data, 'category_id': None})
    assert new.status_code == 201 and new.json()['category_id'] == other_id
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        init_category_catalog(db.get_bind())
    finally:
        generator.close()
    assert 'Продукты' not in [c['name'] for c in client.get('/categories').json()]
    restored = client.post('/categories', json={'name': 'Продукты'})
    assert restored.status_code == 201, restored.text
    new = client.post('/transactions', json={**data, 'category_id': None})
    assert new.status_code == 201 and new.json()['category_id'] == restored.json()['id']
    assert client.get(f'/transactions/{transaction_id}').json()['category_id'] == other_id


def test_manual_expense_without_a_recognized_category_uses_other(client):
    data = {'date': '2026-10-01T12:00:00', 'description': 'Нет описания', 'amount': 10000,
            'type': 'expense', 'bank': 'Наличные'}
    for description in ['Нет описания', 'Перевод в банк']:
        response = client.post('/transactions', json={**data, 'description': description})
        assert response.status_code == 201, response.text
        assert response.json()['category']['name'] == 'Другое'
        assert response.json()['is_category_manual'] is False
    assert client.get('/analytics/summary').json()['expenses'] == 100


def test_bank_category_aliases_use_approved_categories(client):
    aliases = [
        ('Супермаркеты', 'Продукты'), ('Кафе', 'Кафе и рестораны'),
        ('Рестораны и кафе', 'Кафе и рестораны'), ('Здоровье', 'Здоровье и красота'),
        ('Связь и интернет', 'Коммунальные услуги, связь и интернет'),
        ('Коммунальные платежи, связь, интернет.', 'Коммунальные услуги, связь и интернет'),
        ('Покупки', 'Другое'), ('Прочие расходы', 'Другое'),
        ('Оплата по QR-коду СБП', 'Оплата по QR–коду СБП'),
    ]
    header = 'date;description;category;amount;currency\n'
    rows = [f'2026-10-01 12:00:00;Операция {i};{bank};-100;RUB\n' for i, (bank, _) in enumerate(aliases)]
    response = client.post('/upload', files={'file': ('aliases.csv', (header + ''.join(rows)).encode('utf-8'), 'text/csv')}, data={'bank': 'Сбербанк'})
    assert response.status_code == 201, response.text
    by_bank = {t['bank_category']: t['category']['name'] for t in client.get('/transactions').json()}
    assert by_bank == dict(aliases)
    assert {c['name'] for c in client.get('/categories').json()} == set(CATEGORIES)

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
    header = "date;description;category;amount;currency\n"
    rows = [f"2026-10-10 12:00:00;Тест {i};Категория {i};-{amount};RUB\n"
            for i in range(4) for amount in (100, 100, 100, 100, 1000)]
    response = client.post("/upload", files={"file": ("anomalies.csv", (header + ''.join(rows)).encode('utf-8'), "text/csv")}, data={"bank": "Сбербанк"})
    assert response.status_code == 201, response.text
    extra_file_id = response.json()["file_id"]
    detected = client.get("/analytics/anomalies").json()
    assert len(detected) == 4
    assert all((a['q1'], a['q3'], a['threshold']) == (100, 100, 100) for a in detected)
    at.run()
    assert not at.exception and not at.error
    assert at.date_input[0].value[0].isoformat() == "2026-10-01"
    next(b for b in at.button if b.label == "Посмотреть необычные операции").click().run()
    assert not at.exception and not at.error
    assert at.header[0].value == "Необычные операции"
    assert any("Расход выше границы" in m.value and "той же категории" in m.value for m in at.markdown)
    assert not any("NIST" in m.value or "Граница =" in m.value for m in at.markdown)
    next(b for b in at.button if b.label.startswith("Показать ещё")).click().run()
    assert not at.exception and not at.error
    assert not any(b.label.startswith("Показать ещё") for b in at.button)
    next(n for n in at.number_input if n.label == "Сумма расхода от, ₽").set_value(100000.0).run()
    assert not at.exception and not at.error
    assert any("Нет необычных операций" in info.value for info in at.info)

    assert client.delete(f"/upload/{extra_file_id}").status_code == 200
    at.button(key="nav_Транзакции").click().run()
    assert not at.exception and not at.error
    assert any("Страница 1 из 3" in m.value for m in at.markdown)
    name_input = next(i for i in at.text_input if i.label == 'Название категории')
    name_input.set_value('Продукты')
    next(b for b in at.button if b.label == 'Создать').click().run()
    assert not at.exception and any('уже существует' in w.value for w in at.warning)
    assert any(s.value == 'Управление операциями' for s in at.subheader)
    next(i for i in at.text_input if i.label == 'Название категории').set_value('Тестовая категория')
    next(b for b in at.button if b.label == 'Создать').click().run()
    assert not at.exception and next(i for i in at.text_input if i.label == 'Название категории').value == ''
    assert any(message.value == 'Категория создана' for message in at.success)
    added = next(c for c in client.get('/categories').json() if c['name'] == 'Тестовая категория')
    next(s for s in at.selectbox if s.label == 'Категория для удаления').set_value(added['id']).run()
    next(c for c in at.checkbox if c.label == 'Подтверждаю удаление категории').check().run()
    next(b for b in at.button if b.label == 'Удалить категорию').click().run()
    assert not at.exception and 'Тестовая категория' not in [c['name'] for c in client.get('/categories').json()]
    first_page = client.get('/transactions/page', params={'limit': 20}).json()['items']
    first_id = next(t['id'] for t in first_page if t['type'] == 'expense')
    assert any(label.startswith(f'#{first_id} — ') for label in at.multiselect[0].options)
    at.multiselect[0].set_value([first_id]).run()
    assert not at.exception and any('Выбрано операций: 1' in c.value for c in at.caption)
    next(b for b in at.button if b.label == "Вперёд").click().run()
    assert any("Страница 2 из 3" in m.value for m in at.markdown)
    assert not at.exception and not at.error
    second_page = client.get('/transactions/page', params={'limit': 20, 'offset': 20}).json()['items']
    second_id = next(t['id'] for t in second_page if t['type'] == 'expense')
    at.multiselect[0].set_value([second_id]).run()
    assert not at.exception and any('Выбрано операций: 2' in c.value for c in at.caption)
    next(b for b in at.button if b.label == "Назад").click().run()
    assert at.multiselect[0].value == [first_id]
    category_id = next(c['id'] for c in client.get('/categories').json() if c['name'] == 'Путешествия')
    next(s for s in at.selectbox if s.label == 'Новая категория').set_value(category_id).run()
    next(b for b in at.button if b.label == 'Изменить категорию').click().run()
    assert not at.exception and not at.error
    assert all(client.get(f'/transactions/{i}').json()['category_id'] == category_id for i in [first_id, second_id])
    assert any('Выбрано операций: 0' in c.value for c in at.caption)
    assert any(s.value == 'Управление операциями' for s in at.subheader)
    assert not any(e.label == 'Изменить категорию нескольких расходов' for e in at.expander)
    at.multiselect[0].set_value([first_id]).run()
    assert next(b for b in at.button if b.label == 'Удалить выбранные операции').disabled
    next(c for c in at.checkbox if c.label == 'Подтверждаю удаление выбранных операций').check().run()
    assert not next(b for b in at.button if b.label == 'Удалить выбранные операции').disabled
    next(b for b in at.button if b.label == 'Удалить выбранные операции').click().run()
    assert not at.exception and client.get(f'/transactions/{first_id}').status_code == 404

    at.button(key="nav_Сравнение периодов").click().run()
    assert not at.exception and not at.error
    assert len(at.date_input) == 2
    next(b for b in at.button if b.label == "Сравнить").click().run()
    assert not at.exception and not at.error

    at.button(key="nav_Загрузка выписки").click().run()
    assert not at.exception and not at.error
    assert any(b.label == "Удалить" and b.disabled for b in at.button)
