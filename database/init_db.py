from database.connection import Base, engine, DB_PATH
from database import models
from database.category_names import category_key, canonical_category
from processing.categories import CATEGORIES, UNKNOWN


def migrate_category_names(db_engine):
    """Объединяет совпадающие категории в существующей SQLite-базе."""
    with db_engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        indexes = connection.exec_driver_sql("PRAGMA index_list(categories)").fetchall()
        if any(index[1] == "ix_categories_name_key" for index in indexes):
            return
        columns = connection.exec_driver_sql("PRAGMA table_info(categories)").fetchall()
        if not any(column[1] == "name_key" for column in columns):
            connection.exec_driver_sql("ALTER TABLE categories ADD COLUMN name_key VARCHAR")

        canonical = {}
        rows = connection.exec_driver_sql("SELECT id, name FROM categories ORDER BY id").fetchall()
        for category_id, name in rows:
            key = category_key(name)
            if key in canonical:
                connection.exec_driver_sql(
                    "UPDATE transactions SET category_id = ? WHERE category_id = ?",
                    (canonical[key], category_id),
                )
                connection.exec_driver_sql("DELETE FROM categories WHERE id = ?", (category_id,))
            else:
                canonical[key] = category_id
                connection.exec_driver_sql(
                    "UPDATE categories SET name_key = ? WHERE id = ?", (key, category_id)
                )
        connection.exec_driver_sql("CREATE UNIQUE INDEX ix_categories_name_key ON categories (name_key)")


def init_category_catalog(db_engine):
    with db_engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        connection.exec_driver_sql("CREATE TABLE IF NOT EXISTS deleted_categories (name_key VARCHAR PRIMARY KEY)")
        columns = connection.exec_driver_sql("PRAGMA table_info(categories)").fetchall()
        if not any(column[1] == "is_permanent" for column in columns):
            connection.exec_driver_sql("ALTER TABLE categories ADD COLUMN is_permanent BOOLEAN NOT NULL DEFAULT 1")
            # Старые категории без операций или с ручными назначениями сохраняем.
            connection.exec_driver_sql("""
                UPDATE categories SET is_permanent = 0
                WHERE EXISTS (SELECT 1 FROM transactions WHERE category_id = categories.id)
                  AND NOT EXISTS (SELECT 1 FROM transactions WHERE category_id = categories.id AND is_category_manual = 1)
            """)
        for name in CATEGORIES:
            key = category_key(name)
            if connection.exec_driver_sql("SELECT 1 FROM deleted_categories WHERE name_key = ?", (key,)).first():
                continue
            connection.exec_driver_sql(
                "INSERT OR IGNORE INTO categories (name, name_key, is_permanent) VALUES (?, ?, 1)", (name, key)
            )
            connection.exec_driver_sql("UPDATE categories SET is_permanent = 1 WHERE name_key = ?", (key,))

        rules_table = connection.exec_driver_sql("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'category_rules'").first()
        rows = connection.exec_driver_sql("SELECT id, name, name_key, is_permanent FROM categories").fetchall()
        for category_id, name, key, permanent in rows:
            canonical = canonical_category(name)
            if category_key(canonical) == key:
                continue
            target = connection.exec_driver_sql("SELECT id FROM categories WHERE name_key = ?", (category_key(canonical),)).scalar_one_or_none()
            if target is None:
                target = connection.exec_driver_sql("SELECT id FROM categories WHERE name_key = ?", (category_key("Другое"),)).scalar_one()
            connection.exec_driver_sql("UPDATE transactions SET category_id = ? WHERE category_id = ?", (target, category_id))
            if rules_table:
                connection.exec_driver_sql("UPDATE category_rules SET category_id = ? WHERE category_id = ?", (target, category_id))
            connection.exec_driver_sql("DELETE FROM categories WHERE id = ?", (category_id,))


def init_db():
    Base.metadata.create_all(bind=engine)
    migrate_category_names(engine)
    init_category_catalog(engine)


if __name__ == "__main__":
    init_db()
    print("База данных успешно создана")
    print(f"Путь к базе данных: {DB_PATH}")
