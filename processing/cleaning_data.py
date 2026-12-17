"""Очистка и проверка загруженных транзакций."""

from pathlib import Path

import pandas as pd

from processing.loading_csv import load


def clean_transactions(df_main):
    df_copy = df_main.copy()

    df_copy['description'] = df_copy['description'].astype('string')
    df_copy['description'] = df_copy['description'].str.strip()
    df_copy['description'] = df_copy['description'].str.replace(r'\s+', ' ', regex=True)
    df_copy['description'] = df_copy['description'].replace('', pd.NA)
    df_copy['description'] = df_copy['description'].fillna('Нет описания')

    df_copy['category'] = df_copy['category'].astype('string').str.strip()
    df_copy['category'] = df_copy['category'].str.replace(r'\s+', ' ', regex=True)
    df_copy['category'] = df_copy['category'].replace('', pd.NA)
    df_copy['category'] = df_copy['category'].fillna('Не определено')

    df_copy['currency'] = df_copy['currency'].astype('string').str.strip().str.upper()
    df_copy['currency'] = df_copy['currency'].replace('', pd.NA)

    df_copy['date'] = pd.to_datetime(df_copy['date'], format='%Y-%m-%d %H:%M:%S', errors='coerce')
    df_copy['amount'] = pd.to_numeric(df_copy['amount'], errors='coerce').astype('float64')

    invalid_date = df_copy['date'].isna()
    invalid_amount = df_copy['amount'].isna() | df_copy['amount'].isin([float('inf'), float('-inf')])
    invalid_currency = df_copy['currency'].isna()

    df_copy['reason'] = ''
    df_copy.loc[invalid_date, 'reason'] += 'Нет или неверная дата; '
    df_copy.loc[invalid_amount, 'reason'] += 'Нет или неверная сумма; '
    df_copy.loc[invalid_currency, 'reason'] += 'Нет валюты; '

    invalid_rows = invalid_date | invalid_amount | invalid_currency
    rejected_rows = df_main.loc[invalid_rows].copy()
    rejected_rows['reason'] = df_copy.loc[invalid_rows, 'reason'].str.strip()

    cleaned_df = df_copy.loc[~invalid_rows].drop(columns='reason').copy()

    total = len(df_main)
    accepted = len(cleaned_df)
    rejected = len(rejected_rows)

    return cleaned_df, total, accepted, rejected, rejected_rows


if __name__ == '__main__':
    csv_path = Path(__file__).resolve().with_name('transactions.csv')
    result = load(csv_path)

    if result is not None:
        df_main, df_full = result
        cleaned_df, total, accepted, rejected, rejected_rows = clean_transactions(df_main)

        print(f'Всего операций: {total}')
        print(f'Принято операций: {accepted}')
        print(f'Отклонено операций: {rejected}')
        print('\nПервые 5 очищенных операций:')
        print(cleaned_df.head().to_string(index=False))

        if not rejected_rows.empty:
            print('\nОтклонённые операции:')
            print(rejected_rows.to_string())
