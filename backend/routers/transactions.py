from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.services.classification_service import classify_existing_transactions, classify_transactions as classify_new_transactions
from backend.dependencies import get_db
from backend.schemas import (
    ClassificationResponse,
    TransactionResponse,
    TransactionCategoryUpdate, BulkCategoryUpdate, BulkTransactionSelection,
    DeleteResponse, TransactionCreate, TransactionPageResponse
)
from database import crud

router = APIRouter(prefix="/transactions", tags=["Transactions"])

def validate_dates(date_from: datetime | None, date_to: datetime | None):
    # пока работаем с локальным временем выписки
    if ((date_from is not None and date_from.tzinfo is not None) or
            (date_to is not None and date_to.tzinfo is not None)):
        raise HTTPException(status_code=400, detail="Укажите даты без часового пояса")

    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(status_code=400, detail="Начальная дата позже конечной")

# получение списка транзакций
@router.get("", response_model=list[TransactionResponse])
def get_transactions(date_from: datetime | None = None,
                     date_to: datetime | None = None,
                     category_id: int | None = Query(default=None, gt=0),
                     transaction_type: Literal["income", "expense"] | None = None,
                     sort_by: Literal["date", "amount"] = "date",
                     descending: bool = True,
                     offset: int = Query(default=0, ge=0),
                     limit: int = Query(default=100, ge=1, le=1000),
                     db: Session = Depends(get_db)):
    validate_dates(date_from, date_to)

    return crud.get_transactions(
        db=db, date_from=date_from, date_to=date_to,
        category_id=category_id, transaction_type=transaction_type,
        sort_by=sort_by, descending=descending, offset=offset, limit=limit
    )

# операции и итоги с учётом всех фильтров
@router.get("/page", response_model=TransactionPageResponse)
def get_transaction_page(date_from: datetime | None = None, date_to: datetime | None = None,
                         category_id: int | None = Query(default=None, gt=0),
                         transaction_type: Literal["income", "expense"] | None = None,
                         sort_by: Literal["date", "amount"] = "date", descending: bool = True,
                         offset: int = Query(default=0, ge=0), limit: int = Query(default=20, ge=1, le=1000),
                         db: Session = Depends(get_db)):
    validate_dates(date_from, date_to)
    filters = dict(date_from=date_from, date_to=date_to, category_id=category_id, transaction_type=transaction_type)
    totals = crud.get_transaction_totals(db, **filters)
    items = crud.get_transactions(db, **filters, sort_by=sort_by, descending=descending, offset=offset, limit=limit)
    return {"items": items, **totals}

# добавление операции без выписки
@router.post("", response_model=TransactionResponse, status_code=201)
def create_transaction(data: TransactionCreate, db: Session = Depends(get_db)):
    validate_dates(data.date, None)
    description, bank = data.description.strip(), data.bank.strip()
    if not description or not bank:
        raise HTTPException(status_code=400, detail="Заполните описание и банк")
    if data.type == "income" and data.category_id is not None:
        raise HTTPException(status_code=400, detail="Для дохода укажите источник")
    if data.type == "expense" and data.income_source:
        raise HTTPException(status_code=400, detail="Источник дохода допустим только для дохода")
    if data.category_id is not None and crud.get_category(db, data.category_id) is None:
        raise HTTPException(status_code=404, detail="Категория не найдена")
    source = crud.get_manual_source(db)
    transaction = crud.create_transaction(
        db, date=data.date, amount=data.amount, description=description, type=data.type,
        bank=bank, source_file_id=source.id, category_id=data.category_id,
        bank_category=(data.income_source or "").strip() or None
    )
    if data.category_id is not None:
        transaction.is_category_manual = True
        crud.remember_category(db, transaction, crud.get_category(db, data.category_id))
    else:
        classify_new_transactions(db, [transaction])
        if data.type == "expense" and transaction.category is None:
            transaction.category = crud.create_category(db, "Другое", permanent=True)
    db.commit()
    return crud.get_transaction(db, transaction.id)

# автоматическая классификация сохранённых транзакций
@router.post("/classify", response_model=ClassificationResponse)
def classify_transactions(db: Session = Depends(get_db)):
    result = classify_existing_transactions(db)
    db.commit()
    return result

# получение одной транзакции
@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction(transaction_id: int, db: Session = Depends(get_db)):
    transaction = crud.get_transaction(db, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=404, detail="Транзакция не найдена")
    return transaction

# изменение категории нескольких расходов одной транзакцией базы данных
@router.patch("/categories/bulk")
def update_categories(data: BulkCategoryUpdate, db: Session = Depends(get_db)):
    ids = list(dict.fromkeys(data.transaction_ids))
    if any(transaction_id <= 0 for transaction_id in ids):
        raise HTTPException(status_code=422, detail="Некорректный ID операции")
    if crud.get_category(db, data.category_id) is None:
        raise HTTPException(status_code=404, detail="Категория не найдена")
    transactions = [crud.get_transaction(db, transaction_id) for transaction_id in ids]
    if any(transaction is None for transaction in transactions):
        raise HTTPException(status_code=404, detail="Одна из операций не найдена")
    if any(transaction.type != "expense" for transaction in transactions):
        raise HTTPException(status_code=400, detail="Категорию можно изменить только у расходов")
    for transaction_id in ids:
        crud.update_transaction_category(db, transaction_id, data.category_id)
    db.commit()
    return {"updated": len(ids)}


@router.post("/delete/bulk")
def delete_transactions(data: BulkTransactionSelection, db: Session = Depends(get_db)):
    ids = list(dict.fromkeys(data.transaction_ids))
    if any(transaction_id <= 0 for transaction_id in ids):
        raise HTTPException(status_code=422, detail="Некорректный ID операции")
    transactions = [crud.get_transaction(db, transaction_id) for transaction_id in ids]
    if any(transaction is None for transaction in transactions):
        raise HTTPException(status_code=404, detail="Одна из операций не найдена")
    for transaction in transactions:
        db.delete(transaction)
    db.commit()
    return {"deleted": len(ids)}

# изменение категории транзакции
@router.patch("/{transaction_id}", response_model=TransactionResponse)
def update_transaction_category(transaction_id: int, data: TransactionCategoryUpdate, db: Session = Depends(get_db)):
    transaction = crud.get_transaction(db, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=404, detail="Транзакция не найдена")
    if transaction.type != "expense":
        raise HTTPException(status_code=400, detail="Категорию можно изменить только у расхода")

    try:
        transaction = crud.update_transaction_category(db=db, transaction_id=transaction_id, category_id=data.category_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))
    if transaction is None:
        raise HTTPException(status_code=404, detail="Транзакция не найдена")
    db.commit()
    return transaction

# удаление транзакции
@router.delete("/{transaction_id}", response_model=DeleteResponse)
def delete_transaction(transaction_id: int, db: Session = Depends(get_db)):
    deleted = crud.delete_transaction(db, transaction_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Транзакция не найдена")
    db.commit()
    return DeleteResponse(message="Транзакция успешно удалена",
                          transaction_id=transaction_id)
