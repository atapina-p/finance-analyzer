"""Обработка выписки для аналитической части приложения."""

from processing.anomalies import find_anomalies
from processing.categories import categorize_transactions, set_category, transfer_mask
from processing.cleaning_data import clean_transactions
from processing.expense_analysis import analyze_expenses
from processing.loading_csv import load


def process_transactions(file_path, currency=None, model=None):
    loaded = load(file_path)
    if loaded is None:
        raise ValueError('Не удалось загрузить выписку')

    df_main, df_full = loaded
    transactions, total, accepted, rejected, rejected_rows = clean_transactions(df_main)
    transactions = categorize_transactions(transactions, model=model)

    return {
        'transactions': transactions,
        'original': df_full,
        'total': total,
        'accepted': accepted,
        'rejected': rejected,
        'rejected_rows': rejected_rows,
        'statistics': analyze_expenses(transactions, currency=currency),
        'anomalies': find_anomalies(transactions),
    }


def apply_category_corrections(result, corrections):
    transactions = result['transactions'].copy()
    transfers = transfer_mask(transactions)
    for index, category in corrections.items():
        if index not in transactions.index:
            raise KeyError(index)
        if not transactions.index.is_unique:
            raise ValueError('Для исправления категории нужен уникальный индекс строк')
        if transactions.loc[index, 'amount'] >= 0 or transfers.loc[index]:
            raise ValueError('Категорию можно изменить только у расхода')
        transactions = set_category(transactions, index, category)

    updated = result.copy()
    updated['transactions'] = transactions
    updated['statistics'] = analyze_expenses(transactions, currency=result['statistics']['currency'])
    updated['anomalies'] = find_anomalies(transactions)
    return updated
