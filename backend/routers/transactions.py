from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.dependencies import get_db
from backend.schemas import (
    TransactionResponse,
    TransactionCategoryUpdate,
    DeleteResponse
)
from database import crud

router = APIRouter(prefix="/transactions", tags=["Transactions"])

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
    # пока работаем с локальным временем выписки
    if ((date_from is not None and date_from.tzinfo is not None) or
            (date_to is not None and date_to.tzinfo is not None)):
        raise HTTPException(status_code=400, detail="Укажите даты без часового пояса")

    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(status_code=400, detail="Начальная дата позже конечной")

    return crud.get_transactions(
        db=db, date_from=date_from, date_to=date_to,
        category_id=category_id, transaction_type=transaction_type,
        sort_by=sort_by, descending=descending, offset=offset, limit=limit
    )

# получение одной транзакции
@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction(transaction_id: int, db: Session = Depends(get_db)):
    transaction = crud.get_transaction(db, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=404, detail="Транзакция не найдена")
    return transaction

# изменение категории транзакции
@router.patch("/{transaction_id}", response_model=TransactionResponse)
def update_transaction_category(transaction_id: int, data: TransactionCategoryUpdate,
                                db: Session = Depends(get_db)):
    try:
        transaction = crud.update_transaction_category(
            db=db, transaction_id=transaction_id, category_id=data.category_id
        )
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