"""Поиск крупных расходов относительно операций той же категории."""

import pandas as pd

from processing.categories import transfer_mask


def find_anomalies(df, min_history=4):
    if min_history < 2:
        raise ValueError('Для сравнения нужны хотя бы две операции')
    expenses = df.loc[(df['amount'] < 0) & ~transfer_mask(df)].copy()
    expenses['category'] = expenses['category'].fillna('Не определено').replace('', 'Не определено')
    expenses['expense'] = -expenses['amount']
    records = []
    for (_, _), group in expenses.groupby(['currency', 'category'], dropna=False):
        if len(group) <= min_history:
            continue
        for position in range(len(group)):
            row = group.iloc[position]
            history = group['expense'].iloc[[i for i in range(len(group)) if i != position]]
            median = history.median()
            mad = (history - median).abs().median()
            threshold = max(3 * median, median + 3 * 1.4826 * mad)
            if row['expense'] > threshold:
                record = row.drop(labels='expense').to_dict()
                record['reason'] = (f"Расход {row['expense']:.2f} {row['currency']} превышает "
                                    f"порог {threshold:.2f}; медиана категории {median:.2f} "
                                    f"по {len(history)} другим операциям")
                record['median'] = float(median)
                record['threshold'] = float(threshold)
                record['history_count'] = len(history)
                records.append(record)
    return records
