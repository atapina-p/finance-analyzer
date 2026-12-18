import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError

from database.init_db import migrate_category_names, init_category_catalog


def test_migration_merges_existing_duplicates_and_keeps_transaction_metadata(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.exec_driver_sql("CREATE TABLE categories (id INTEGER PRIMARY KEY, name VARCHAR(100) NOT NULL UNIQUE)")
        connection.exec_driver_sql("CREATE TABLE transactions (id INTEGER PRIMARY KEY, category_id INTEGER REFERENCES categories(id), is_category_manual BOOLEAN, bank_category TEXT)")
        connection.exec_driver_sql("INSERT INTO categories VALUES (1, ?), (2, ?), (3, ?)",
                                   ("Оплата по QR-коду СБП", "ОПЛАТА ПО QR–КОДУ СБП", "Кафе"))
        connection.exec_driver_sql("INSERT INTO transactions VALUES (1, 1, 0, ?), (2, 2, 1, ?), (3, 3, 0, ?)",
                                   ("Оплата по QR-коду СБП", "ОПЛАТА ПО QR–КОДУ СБП", "Кафе"))

    migrate_category_names(engine)
    migrate_category_names(engine)

    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT id, name FROM categories ORDER BY id").fetchall() == [
            (1, "Оплата по QR-коду СБП"), (3, "Кафе")
        ]
        assert connection.exec_driver_sql("SELECT category_id, is_category_manual, bank_category FROM transactions ORDER BY id").fetchall() == [
            (1, 0, "Оплата по QR-коду СБП"), (1, 1, "ОПЛАТА ПО QR–КОДУ СБП"), (3, 0, "Кафе")
        ]
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall() == []
    engine.dispose()


def test_existing_catalog_migration_preserves_user_choices_and_merges_imported_aliases(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy_catalog.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.exec_driver_sql("CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, name_key TEXT NOT NULL UNIQUE)")
        connection.exec_driver_sql("CREATE TABLE transactions (id INTEGER PRIMARY KEY, category_id INTEGER REFERENCES categories(id), is_category_manual BOOLEAN NOT NULL, bank_category TEXT)")
        for i, name in enumerate(['Прочие операции', 'Прочие расходы', 'Моя категория', 'Сохранить без операций'], 1):
            connection.exec_driver_sql("INSERT INTO categories VALUES (?, ?, ?)", (i, name, name.casefold()))
        connection.exec_driver_sql("INSERT INTO transactions VALUES (1, 1, 0, ?), (2, 2, 0, ?), (3, 3, 1, ?)", ('Прочие операции', 'Прочие расходы', 'Банк'))
    init_category_catalog(engine)
    init_category_catalog(engine)
    with engine.connect() as connection:
        categories = connection.exec_driver_sql("SELECT name, is_permanent FROM categories").fetchall()
        assert ('Моя категория', 1) in categories
        assert ('Сохранить без операций', 1) in categories
        assert not any(name in ('Прочие операции', 'Прочие расходы') for name, _ in categories)
        rows = connection.exec_driver_sql("SELECT c.name, t.is_category_manual, t.bank_category FROM transactions t JOIN categories c ON c.id = t.category_id ORDER BY t.id").fetchall()
        assert rows == [('Другое', 0, 'Прочие операции'), ('Другое', 0, 'Прочие расходы'), ('Моя категория', 1, 'Банк')]
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall() == []
    engine.dispose()


def test_migration_rolls_back_if_a_duplicate_cannot_be_removed(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)")
        connection.exec_driver_sql("CREATE TABLE transactions (id INTEGER PRIMARY KEY, category_id INTEGER)")
        connection.exec_driver_sql("INSERT INTO categories VALUES (1, 'Cafe'), (2, 'CAFE')")
        connection.exec_driver_sql("INSERT INTO transactions VALUES (1, 2)")
        connection.exec_driver_sql("CREATE TRIGGER prevent_delete BEFORE DELETE ON categories BEGIN SELECT RAISE(ABORT, 'blocked'); END")
    with pytest.raises(IntegrityError):
        migrate_category_names(engine)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT category_id FROM transactions").scalar_one() == 2
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM categories").scalar_one() == 2
        assert "name_key" not in [row[1] for row in connection.exec_driver_sql("PRAGMA table_info(categories)")]
    engine.dispose()


def test_catalog_merges_bank_aliases_without_losing_manual_assignments(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'aliases.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.exec_driver_sql("CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, name_key TEXT NOT NULL UNIQUE, is_permanent BOOLEAN NOT NULL)")
        connection.exec_driver_sql("CREATE TABLE transactions (id INTEGER PRIMARY KEY, category_id INTEGER REFERENCES categories(id), is_category_manual BOOLEAN, bank_category TEXT)")
        connection.exec_driver_sql("CREATE TABLE category_rules (description_key TEXT PRIMARY KEY, category_id INTEGER NOT NULL REFERENCES categories(id))")
        names = ['Кафе', 'Рестораны и кафе', 'Здоровье', 'Здоровье и красота', 'Супермаркеты', 'Покупки', 'Своя категория']
        for i, name in enumerate(names, 1):
            connection.exec_driver_sql("INSERT INTO categories VALUES (?, ?, ?, ?)", (i, name, name.casefold(), i in (1, 7)))
            connection.exec_driver_sql("INSERT INTO transactions VALUES (?, ?, ?, ?)", (i, i, i == 1, name))
        connection.exec_driver_sql("INSERT INTO category_rules VALUES ('coffee', 1)")
    init_category_catalog(engine)
    init_category_catalog(engine)
    with engine.connect() as connection:
        rows = connection.exec_driver_sql("SELECT c.name, t.is_category_manual, t.bank_category FROM transactions t JOIN categories c ON c.id=t.category_id ORDER BY t.id").fetchall()
        assert rows == [('Кафе и рестораны', 1, 'Кафе'), ('Кафе и рестораны', 0, 'Рестораны и кафе'),
                        ('Здоровье и красота', 0, 'Здоровье'), ('Здоровье и красота', 0, 'Здоровье и красота'),
                        ('Продукты', 0, 'Супермаркеты'), ('Другое', 0, 'Покупки'), ('Своя категория', 0, 'Своя категория')]
        assert connection.exec_driver_sql("SELECT c.name FROM category_rules r JOIN categories c ON c.id=r.category_id").scalar_one() == 'Кафе и рестораны'
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall() == []
    engine.dispose()
