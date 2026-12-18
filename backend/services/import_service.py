from decimal import InvalidOperation
from typing import BinaryIO
from pathlib import Path
from datetime import date
import pandas as pd
import fitz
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
from processing.sber_pdf_to_csv import parse_pdf
from processing.banks import PDF_BANK

# ошибка повторной загрузки файла
class DuplicateFileError(Exception):
    pass

# импорт банковской выписки
def import_statement(db: Session, file: BinaryIO, filename: str, bank: str) -> dict:
    file_hash = calculate_file_hash(file)
    if crud.is_file_uploaded(db, file_hash):
        raise DuplicateFileError("Этот файл уже был загружен")
    file.seek(0)
    is_pdf = Path(filename).suffix.lower() == ".pdf"
    if is_pdf:
        if bank.casefold() not in (PDF_BANK.casefold(), "sber", "сбер"):
            raise ValueError("PDF пока поддерживается только для выписок Сбербанка")
        bank = PDF_BANK
        try:
            df_full = pd.DataFrame(parse_pdf(file.read()))
        except (fitz.FileDataError, InvalidOperation, RuntimeError) as error:
            raise ValueError("Не удалось прочитать PDF-выписку") from error
        df_main = df_full[["date", "description", "category", "amount", "currency"]]
    else:
        result = load(file)
        if result is None:
            raise ValueError("Не удалось прочитать банковскую выписку")
        df_main, df_full = result
    cleaned_df, total, accepted, rejected, rejected_rows = (clean_transactions(df_main))
    transactions_data = []
    for index, row in cleaned_df.iterrows():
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
        if is_pdf:
            raw = df_full.loc[index]
            transactions_data[-1].update(
                processing_date=date.fromisoformat(raw["processing_date"]),
                auth_code=raw["auth_code"],
                balance_after=rubles_to_kopecks(raw["balance_after"])
            )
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
