from functools import lru_cache
import joblib
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session
from database import crud
from database.models import Transaction, Category, CategoryRule
from database.category_names import canonical_category
from processing.categories import categorize_transactions, transfer_mask, normalize_description, UNKNOWN
from processing.ml_classification import MODEL_PATH

# загрузка обученной модели
@lru_cache(maxsize=1)
def get_model():
    return joblib.load(MODEL_PATH)

# классификация финансовых операций
def classify_transactions(db: Session, transactions: list[Transaction]) -> dict:
    candidates = [
        t for t in transactions
        if t.type == "expense" and not t.is_category_manual
    ]
    result = {"classified": 0, "unknown": 0, "skipped_transfers": 0}
    if not candidates:
        return result

    # преобразование транзакций в формат processing
    df = pd.DataFrame([{
        "description": t.description,
        "category": t.bank_category or UNKNOWN,
        "amount": -t.amount / 100,
        "currency": t.currency
    } for t in candidates])

    transfers = transfer_mask(df)
    result["skipped_transfers"] = int(transfers.sum())
    df = df.loc[~transfers]
    if df.empty:
        return result

    classified_df = categorize_transactions(df, model=get_model())
    rules = dict(db.execute(select(CategoryRule.description_key, Category.name).join(Category, Category.id == CategoryRule.category_id)).all())
    categories = {}
    for index, row in classified_df.iterrows():
        description_key = normalize_description(row["description"])
        category_name = rules.get(description_key, row["category"])
        is_unknown = category_name == UNKNOWN
        category_name = canonical_category(category_name)
        if category_name not in categories:
            categories[category_name] = crud.create_category(db, category_name)

        candidates[index].category = categories[category_name]
        if is_unknown:
            result["unknown"] += 1
        else:
            result["classified"] += 1

    return result

# классификация уже сохранённых операций
def classify_existing_transactions(db: Session) -> dict:
    statement = select(Transaction).where(
        Transaction.type == "expense",
        Transaction.is_category_manual.is_(False)
    )
    transactions = list(db.scalars(statement).all())
    return classify_transactions(db, transactions)
