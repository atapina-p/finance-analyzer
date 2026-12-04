"""Перевод данных из csv  в таблицу, с которой программа дальше и работает
"""
from pathlib import Path

import pandas as pd
from pathlib import Path

def load(file_path):
    try:
        df = pd.read_csv(file_path, sep = ';', encoding = 'utf-8-sig')
        if df.empty:
            print('В файле нет операций')
            return
        required_columns = ['date', 'description', 'category', 'amount', 'currency']
        missing_columns = set(required_columns) - set(df.columns)
        if missing_columns:
            print('Важные столбцы отсутствуют')
            return
        df_main = df[required_columns]
        if df_main['date'].isna().all():
            print('Нет дат операций в приложенном файле')
            return
        if df_main['description'].isna().all():
            print('Нет описания операций в приложенном файле')
            return
        if df_main['category'].isna().all():
            print('Нет категорий операций в приложенном файле')
            return
        if df_main['amount'].isna().all():
            print('Нет величины операций в приложенном файле')
            return
        if df_main['currency'].isna().all():
            print('Нет валюты операций в приложенном файле')
            return
        return df_main, df
    
    except FileNotFoundError:
        print('Файл по указанному пути не найден')
    except UnicodeDecodeError:
        print('Неподдерживаемая кодировка')
    except pd.errors.EmptyDataError:
        print('Файл пуст или в нём не удалось найти заголовки')
    except pd.errors.ParserError:
        print('Ошибка в структуре CSV')


if __name__ == '__main__':
    csv_path = Path(__file__).resolve().with_name('transactions.csv')
    result = load(csv_path)

    if result is not None:
        df_main, df_full = result
        print(f'Всего операций: {len(df_main)}')
        print('\nПервые 5 операций:')
        print(df_main.head().to_string(index=False))
        print('\nВсе столбцы файла:')
        print(', '.join(df_full.columns))

