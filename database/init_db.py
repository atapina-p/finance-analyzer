from database.connection import Base, engine, DB_PATH
from database import models


def init_db():
    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    init_db()
    print("База данных успешно создана")
    print(f"Путь к базе данных: {DB_PATH}")