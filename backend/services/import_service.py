from decimal import InvalidOperation
from typing import BinaryIO
from sqlalchemy.orm import Session
from database import crud
from database.models import Transaction
from database.utils import (
    calculate_file_hash,
    rubles_to_kopecks
)
from backend.services.classification_service import classify_transactions
from processing.loading_csv import load
from processing.cleaning_data import clean_transactions

# ошибка повторной загрузки файла
class DuplicateFileError(Exception):
    pass

# импорт банковской выписки
def import_statement(db: Session, file: BinaryIO, filename: str, bank: str) -> dict:
    file_hash = calculate_file_hash(file)
    if crud.is_file_uploaded(db, file_hash):
        raise DuplicateFileError("Этот файл уже был загружен")
    file.seek(0)
    result = load(file)
    if result is None:
        raise ValueError("Не удалось прочитать банковскую выписку")
    df_main, df_full = result
    cleaned_df, total, accepted, rejected, rejected_rows = (clean_transactions(df_main))
    transactions_data = []
    for _, row in cleaned_df.iterrows():
        if row["currency"] != "RUB":
            rejected += 1
            continue
        try:
            amount = rubles_to_kopecks(str(row["amount"]))
        except (ValueError, InvalidOperation):
            rejected += 1
            continue
        if amount == 0:
            rejected += 1
            continue
        transaction_type = ("income" if amount > 0 else "expense")
        transactions_data.append({
            "date": row["date"].to_pydatetime(),
            "description": row["description"],
            "bank_category": row["category"],
            "amount": abs(amount),
            "currency": row["currency"],
            "bank": bank,
            "type": transaction_type
        })
    if not transactions_data:
        raise ValueError("В выписке нет корректных операций")
    uploaded_file = crud.create_uploaded_file(
        db=db,
        filename=filename,
        file_hash=file_hash
    )
    file_id = uploaded_file.id
    transactions = [
        Transaction(
            **data,
            source_file_id=file_id,
            is_category_manual=False
        )
        for data in transactions_data
    ]
    crud.create_transactions(db, transactions)
    classify_transactions(db, transactions)
    db.commit()
    return {
        "message": "Выписка успешно загружена",
        "file_id": file_id,
        "filename": filename,
        "total_transactions": total,
        "accepted_transactions": len(transactions),
        "rejected_transactions": rejected
    }
