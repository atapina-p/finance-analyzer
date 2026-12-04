from typing import Generator
from sqlalchemy.orm import Session
from database.connection import SessionLocal

# получение сессии базы данных
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()