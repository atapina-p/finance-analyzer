"""Расчёт доходов и расходов по очищенным транзакциям."""

import pandas as pd

from processing.categories import income_category, transfer_mask


def select_currency(df, currency=None):
    currencies = df['currency'].dropna().astype(str).str.strip().str.upper().unique()
    if currency is None:
        if len(currencies) > 1:
            raise ValueError('Укажите валюту: нельзя складывать разные валюты')
        currency = currencies[0] if len(currencies) else None
    else:
        currency = currency.strip().upper()
    return df[df['currency'].astype('string').str.strip().str.upper().eq(currency).fillna(False)].copy(), currency


def analyze_expenses(df, currency=None):
    data, currency = select_currency(df, currency)
    data = data.loc[~(data['amount'].lt(0) & transfer_mask(data))].copy()
    income = data.loc[data['amount'] > 0].copy()
    income['category'] = income['category'].fillna('Не определено').replace('', 'Не определено')
    income['category'] = income['category'].map(income_category)
    income_by_category = income.groupby('category')['amount'].sum().sort_values(ascending=False)
    income_by_source = income.groupby('description')['amount'].sum().sort_values(ascending=False)
    expenses = data.loc[data['amount'] < 0].copy()
    expenses['expense'] = -expenses['amount']
    expenses['category'] = expenses['category'].fillna('Не определено').replace('', 'Не определено')
    by_category = expenses.groupby('category')['expense'].sum().sort_values(ascending=False)
    by_day = expenses.groupby(expenses['date'].dt.strftime('%Y-%m-%d'))['expense'].sum().sort_index()
    by_month = expenses.groupby(expenses['date'].dt.strftime('%Y-%m'))['expense'].sum().sort_index()
    return {
        'currency': currency,
        'income': float(data.loc[data['amount'] > 0, 'amount'].sum()),
        'expenses': float(expenses['expense'].sum()),
        'average_purchase': float(expenses['expense'].mean()) if not expenses.empty else 0.0,
        'by_category': by_category.to_dict(),
        'income_by_category': income_by_category.to_dict(),
        'income_by_source': income_by_source.to_dict(),
        'by_day': by_day.to_dict(),
        'by_month': by_month.to_dict(),
        'largest_categories': by_category.head(3).to_dict(),
    }


def compare_periods(df, first_start, first_end, second_start, second_end, currency=None):
    data, currency = select_currency(df, currency)
    first_start, first_end, second_start, second_end = map(pd.Timestamp, (first_start, first_end, second_start, second_end))
    if first_start > first_end or second_start > second_end:
        raise ValueError('Начало периода должно быть не позже конца')
    dates = data['date'].dt.normalize()
    first = analyze_expenses(data.loc[dates.between(first_start.normalize(), first_end.normalize())], currency)
    second = analyze_expenses(data.loc[dates.between(second_start.normalize(), second_end.normalize())], currency)
    difference = second['expenses'] - first['expenses']
    income_difference = second['income'] - first['income']
    return {
        'first': first,
        'second': second,
        'difference': difference,
        'change_percent': difference / first['expenses'] * 100 if first['expenses'] else None,
        'income_difference': income_difference,
        'income_change_percent': income_difference / first['income'] * 100 if first['income'] else None,
    }
