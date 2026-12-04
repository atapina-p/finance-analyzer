from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "finance.db"
DATABASE_URL = URL.create("sqlite", database=str(DB_PATH))

# объект для подключения к базе данных
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False}, echo=False)

@event.listens_for(engine, "connect")
def enable_foreign_keys(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

# фабрика сессий
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

# базовый класс для всех моделей базы данных
class Base(DeclarativeBase):
    pass