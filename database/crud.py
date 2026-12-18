from datetime import datetime, date
from typing import Literal
from sqlalchemy import select, func, case, delete, update
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.exc import IntegrityError
from database.models import Transaction, Category, CategoryRule, DeletedCategory, UploadedFile
from database.category_names import category_key, canonical_category
from processing.categories import normalize_description

# получение категории по ID
def get_category(db: Session, category_id: int) -> Category | None:
    return db.get(Category, category_id)

# получение категории по названию
def get_category_by_name(db: Session, name: str) -> Category | None:
    key = category_key(canonical_category(name))
    statement = select(Category).where(Category.name_key == key)
    return db.scalar(statement)

# получение всех категорий
def get_categories(db: Session) -> list[Category]:
    statement = select(Category).order_by(Category.name)
    return list(db.scalars(statement).all())

# создание категории
def create_category(db: Session, name: str, *, permanent: bool = False) -> Category:
    name = canonical_category(name.strip())
    if not name or len(name) > 100:
        raise ValueError("Некорректное название категории")
    removed = db.get(DeletedCategory, category_key(name))
    if removed is not None:
        if permanent:
            db.delete(removed)
            db.flush()
        else:
            return get_category_by_name(db, "Другое")
    category = get_category_by_name(db, name)
    if category is not None:
        if permanent:
            category.is_permanent = True
        return category
    try:
        with db.begin_nested():
            category = Category(name=name, name_key=category_key(name), is_permanent=permanent)
            db.add(category)
            db.flush()
    except IntegrityError:
        # Другая сессия могла создать категорию после первоначальной проверки.
        category = get_category_by_name(db, name)
        if category is None:
            raise
        if permanent:
            category.is_permanent = True
    return category


def delete_category(db: Session, category_id: int) -> int | None:
    category = get_category(db, category_id)
    if category is None:
        return None
    other = get_category_by_name(db, "Другое")
    if category.id == other.id:
        raise ValueError("Категорию «Другое» удалить нельзя")
    if db.get(DeletedCategory, category.name_key) is None:
        db.add(DeletedCategory(name_key=category.name_key))
    result = db.execute(update(Transaction).where(Transaction.category_id == category_id).values(category_id=other.id))
    db.execute(delete(CategoryRule).where(CategoryRule.category_id == category_id))
    db.execute(delete(Category).where(Category.id == category_id))
    db.flush()
    return result.rowcount


def remember_category(db: Session, transaction: Transaction, category: Category):
    key = normalize_description(transaction.description)
    if not key or key == "нет описания":
        return
    category.is_permanent = True
    rule = db.get(CategoryRule, key)
    if rule is None:
        db.add(CategoryRule(description_key=key, category_id=category.id))
    else:
        rule.category_id = category.id

# поиск загруженного файла по хешу
def get_uploaded_file_by_hash(db: Session, file_hash: str) -> UploadedFile | None:
    statement = select(UploadedFile).where(UploadedFile.file_hash == file_hash)
    return db.scalar(statement)

# проверка повторной загрузки
def is_file_uploaded(db: Session, file_hash: str) -> bool:
    return get_uploaded_file_by_hash(db, file_hash) is not None

# добавление информации о файле
def create_uploaded_file(db: Session, filename: str, file_hash: str) -> UploadedFile:
    if is_file_uploaded(db, file_hash):
        raise ValueError("Этот файл уже был загружен")
    uploaded_file = UploadedFile(filename=filename, file_hash=file_hash)
    db.add(uploaded_file)
    db.flush()
    return uploaded_file

# добавление одной финансовой операции
def create_transaction(db: Session, *, date: datetime, amount: int,
                       description: str, type: Literal["income", "expense"],
                       source_file_id: int, bank: str, currency: str = "RUB",
                       category_id: int | None = None,
                       processing_date: date | None = None,
                       auth_code: str | None = None,
                       bank_category: str | None = None,
                       balance_after: int | None = None) -> Transaction:
    transaction = Transaction(
        date=date, amount=amount, description=description,
        type=type, source_file_id=source_file_id, bank=bank,
        currency=currency, category_id=category_id,
        processing_date=processing_date, auth_code=auth_code,
        bank_category=bank_category, balance_after=balance_after,
        is_category_manual=False
    )
    db.add(transaction)
    db.flush()
    return transaction

# добавление нескольких финансовых операций
def create_transactions(db: Session, transactions: list[Transaction]) -> list[Transaction]:
    db.add_all(transactions)
    db.flush()
    return transactions

# получение одной транзакции по ID
def get_transaction(db: Session, transaction_id: int) -> Transaction | None:
    statement = (
        select(Transaction)
        .options(selectinload(Transaction.category))
        .where(Transaction.id == transaction_id)
    )
    return db.scalar(statement)

# общие условия фильтрации для списка и итоговой статистики
def transaction_filters(date_from=None, date_to=None, category_id=None, transaction_type=None):
    conditions = []
    if date_from is not None:
        conditions.append(Transaction.date >= date_from)
    if date_to is not None:
        conditions.append(Transaction.date <= date_to)
    if category_id is not None:
        conditions.append(Transaction.category_id == category_id)
    if transaction_type is not None:
        conditions.append(Transaction.type == transaction_type)
    return conditions

# получение списка транзакций
def get_transactions(db: Session, date_from: datetime | None = None,
                     date_to: datetime | None = None, category_id: int | None = None,
                     transaction_type: Literal["income", "expense"] | None = None,
                     sort_by: Literal["date", "amount"] = "date",
                     descending: bool = True, offset: int = 0, limit: int = 100) -> list[Transaction]:
    conditions = transaction_filters(date_from, date_to, category_id, transaction_type)
    statement = select(Transaction).options(selectinload(Transaction.category)).where(*conditions)
    sort_column = Transaction.amount if sort_by == "amount" else Transaction.date
    if descending:
        statement = statement.order_by(sort_column.desc(), Transaction.id.desc())
    else:
        statement = statement.order_by(sort_column.asc(), Transaction.id.asc())
    return list(db.scalars(statement.offset(offset).limit(limit)).all())

# итоги по всем операциям, соответствующим фильтрам
def get_transaction_totals(db: Session, date_from=None, date_to=None, category_id=None, transaction_type=None):
    conditions = transaction_filters(date_from, date_to, category_id, transaction_type)
    statement = select(
        func.count(Transaction.id),
        func.coalesce(func.sum(case((Transaction.type == "income", Transaction.amount), else_=0)), 0),
        func.coalesce(func.sum(case((Transaction.type == "expense", Transaction.amount), else_=0)), 0)
    ).where(*conditions)
    total, income, expenses = db.execute(statement).one()
    return {"total": total, "income": income, "expenses": expenses}

# ручное изменение категории операции
def update_transaction_category(db: Session, transaction_id: int,
                                category_id: int) -> Transaction | None:
    transaction = get_transaction(db, transaction_id)
    if transaction is None:
        return None
    category = get_category(db, category_id)
    if category is None:
        raise ValueError("Категория не найдена")
    transaction.category = category
    transaction.is_category_manual = True
    remember_category(db, transaction, category)
    db.flush()
    return transaction


# удаление финансовой операции
def delete_transaction(db: Session, transaction_id: int) -> bool:
    transaction = get_transaction(db, transaction_id)
    if transaction is None:
        return False
    db.delete(transaction)
    db.flush()
    return True

# служебная запись для ручных операций; не является банковской выпиской
MANUAL_FILE_HASH = "manual"

def get_manual_source(db: Session) -> UploadedFile:
    source = get_uploaded_file_by_hash(db, MANUAL_FILE_HASH)
    if source is None:
        source = create_uploaded_file(db, "Ручной ввод", MANUAL_FILE_HASH)
    return source

# список загруженных выписок с числом оставшихся операций
def get_uploaded_files(db: Session) -> list[dict]:
    statement = select(
        UploadedFile.id, UploadedFile.filename, UploadedFile.uploaded_at,
        func.count(Transaction.id).label("transaction_count"),
        func.min(Transaction.date).label("date_from"),
        func.max(Transaction.date).label("date_to"),
        func.min(Transaction.bank).label("bank")
    ).outerjoin(Transaction, Transaction.source_file_id == UploadedFile.id)
    statement = statement.where(UploadedFile.file_hash != MANUAL_FILE_HASH)
    statement = statement.group_by(UploadedFile.id).order_by(UploadedFile.uploaded_at.desc(), UploadedFile.id.desc())
    return [dict(row) for row in db.execute(statement).mappings()]

# удаление выписки и принадлежащих ей операций
def delete_uploaded_file(db: Session, file_id: int) -> int | None:
    source = db.get(UploadedFile, file_id)
    if source is None or source.file_hash == MANUAL_FILE_HASH:
        return None
    affected = select(Transaction.category_id).where(Transaction.source_file_id == file_id, Transaction.category_id.is_not(None))
    category_ids = list(db.scalars(affected).all())
    result = db.execute(delete(Transaction).where(Transaction.source_file_id == file_id))
    db.execute(delete(UploadedFile).where(UploadedFile.id == file_id))
    if category_ids:
        db.execute(delete(Category).where(
            Category.id.in_(category_ids), Category.is_permanent.is_(False),
            ~Category.transactions.any(),
        ))
    return result.rowcount
