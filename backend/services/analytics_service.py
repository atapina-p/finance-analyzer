from datetime import date, datetime, time
import pandas as pd
from sqlalchemy import select, func
from sqlalchemy.orm import Session, selectinload
from database.models import Transaction
from processing.categories import UNKNOWN, transfer_mask
from processing.expense_analysis import analyze_expenses, compare_periods
from processing.anomalies import find_anomalies

# получение транзакций в формате DataFrame
def get_analytics_data(db: Session, date_from: date | None = None, date_to: date | None = None) -> pd.DataFrame:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise ValueError("Начальная дата позже конечной")

    statement = select(Transaction).options(selectinload(Transaction.category))
    statement = statement.where(Transaction.currency == "RUB")
    if date_from is not None:
        statement = statement.where(Transaction.date >= datetime.combine(date_from, time.min))
    if date_to is not None:
        statement = statement.where(Transaction.date <= datetime.combine(date_to, time.max))
    transactions = db.scalars(statement).all()

    columns = ["id", "date", "description", "category", "bank_category", "amount", "currency", "is_category_manual"]
    df = pd.DataFrame([{
        "id": t.id,
        "date": t.date,
        "description": t.description,
        "category": t.category.name if t.category else (t.bank_category or UNKNOWN),
        "bank_category": t.bank_category,
        "amount": t.amount / 100 if t.type == "income" else -t.amount / 100,
        "currency": t.currency,
        "is_category_manual": t.is_category_manual
    } for t in transactions], columns=columns)

    df["date"] = pd.to_datetime(df["date"])

    # Входящие переводы учитываются как доход; исходящие — по прежнему правилу.
    transfers = df['amount'].lt(0) & transfer_mask(df.assign(category=df["bank_category"]))
    return df.loc[~transfers].drop(columns="bank_category")

# округление результатов денежных расчётов
def round_summary(summary: dict) -> dict:
    for key in ("income", "expenses", "average_purchase"):
        summary[key] = round(summary[key], 2)
    for key in ("by_category", "by_day", "by_month", "largest_categories", "income_by_category", "income_by_source"):
        summary[key] = {name: round(value, 2) for name, value in summary[key].items()}
    return summary

# получение общей статистики
def get_summary(db: Session, date_from: date | None = None, date_to: date | None = None) -> dict:
    df = get_analytics_data(db, date_from, date_to)
    return round_summary(analyze_expenses(df, currency="RUB"))

# сравнение расходов за два периода
def get_comparison(db: Session, first_start: date, first_end: date, second_start: date, second_end: date) -> dict:
    if first_start > first_end or second_start > second_end:
        raise ValueError("Начало периода должно быть не позже конца")
    df = get_analytics_data(db, min(first_start, second_start), max(first_end, second_end))
    result = compare_periods(df, first_start, first_end, second_start, second_end, currency="RUB")
    result["first"] = round_summary(result["first"])
    result["second"] = round_summary(result["second"])
    result["difference"] = round(result["difference"], 2)
    result["income_difference"] = round(result["income_difference"], 2)
    for key in ("change_percent", "income_change_percent"):
        if result[key] is not None:
            result[key] = round(result[key], 2)
    return result

# обнаружение необычных расходов
def get_anomalies(db: Session, date_from: date | None = None, date_to: date | None = None, min_history: int = 4) -> list:
    df = get_analytics_data(db, date_from, date_to)
    return find_anomalies(df, min_history=min_history)

# детализация расходов за день
def get_day_details(db: Session, day: date) -> dict:
    df = get_analytics_data(db, day, day)
    summary = round_summary(analyze_expenses(df, currency="RUB"))
    expenses = df.loc[(df["amount"] < 0) & ~transfer_mask(df)]
    expenses = expenses.sort_values(["date", "id"], ascending=False)

    transactions = [{
        "id": row.id,
        "date": row.date,
        "description": row.description,
        "category": row.category or UNKNOWN,
        "amount": round(-float(row.amount), 2)
    } for row in expenses.itertuples(index=False)]

    return {
        "day": day,
        "currency": "RUB",
        "total": summary["expenses"],
        "count": len(transactions),
        "by_category": summary["by_category"],
        "transactions": transactions
    }

# фактические границы доступных операций
def get_available_period(db: Session) -> dict:
    first, last = db.execute(select(func.min(Transaction.date), func.max(Transaction.date))).one()
    return {"date_from": first.date() if first else None, "date_to": last.date() if last else None}
