"""Простой парсер PDF-выписки Сбера в CSV для проекта.
Установка: python -m pip install PyMuPDF
Запуск:    python sber_pdf_to_csv.py statement.pdf transactions.csv
"""
import argparse
import csv
import re
from datetime import datetime
from decimal import Decimal
import fitz

COLUMNS = [
    "date", "processing_date", "auth_code", "description", "category",
    "amount", "currency", "balance_after", "bank",
]

DATE = re.compile(r"\d{2}\.\d{2}\.\d{4}")
TIME = re.compile(r"\d{2}:\d{2}")

def as_number(text):
    """'1 234,50' -> Decimal('1234.50')"""
    return Decimal(text.replace(" ", "").replace("\xa0", "").replace(",", "."))

def words_on_line(words, y, left, right):
    """Все слова в заданной части строки, слева направо."""
    selected = [
        w for w in words
        if left <= w[0] < right and abs(w[1] - y) <= 2.5
        and w[4] not in ("ТЕСТОВЫЕ", "ДАННЫЕ")
    ]
    return " ".join(w[4] for w in sorted(selected, key=lambda w: w[0]))

def parse_pdf(pdf_path):
    """Возвращает список операций из PDF-выписки Сбера."""
    operations = []

    with (fitz.open(stream=pdf_path, filetype="pdf") if isinstance(pdf_path, bytes) else fitz.open(pdf_path)) as pdf:
        if pdf.needs_pass:
            raise ValueError("PDF защищён паролем")
        titles = ("Выписка по счёту дебетовой карты", "Выписка по платёжному счёту")
        if not pdf or not any(title in pdf[0].get_text() for title in titles):
            raise ValueError("Это не поддерживаемая выписка")

        for page_num, page in enumerate(pdf, start=1):
            words = page.get_text("words")
            starts = []

            # Первая строка каждой операции: слева дата и время.
            for word in words:
                if not (35 <= word[0] < 95 and DATE.fullmatch(word[4])):
                    continue
                times = [
                    w for w in words
                    if 90 <= w[0] < 145 and abs(w[1] - word[1]) <= 2.5
                    and TIME.fullmatch(w[4])
                ]
                if len(times) == 1:
                    starts.append((word, times[0]))

            starts.sort(key=lambda pair: pair[0][1])

            for i, (date_word, time_word) in enumerate(starts):
                y = date_word[1]
                next_y = starts[i + 1][0][1] if i + 1 < len(starts) else page.rect.height

                # Правая часть строки: сумма операции и остаток.
                category = words_on_line(words, y, 145, 410)
                amount_text = words_on_line(words, y, 410, 510)
                balance_text = words_on_line(words, y, 510, 595)
                if not (category and amount_text and balance_text):
                    raise ValueError(f"Не удалось прочитать строку {i + 1} на странице {page_num}")

                # В этом шаблоне приход помечен '+', расход указан без знака.
                amount = as_number(amount_text)
                if not amount_text.startswith("+"):
                    amount = -abs(amount)

                # Вторая строка: дата обработки, код и описание операции.
                process_dates = [
                    w for w in words
                    if 35 <= w[0] < 95 and DATE.fullmatch(w[4])
                    and y + 7 <= w[1] < min(next_y, y + 30)
                ]
                if len(process_dates) != 1:
                    raise ValueError(f"Не найдена дата обработки: страница {page_num}, строка {i + 1}")

                detail_y = process_dates[0][1]
                auth_code = words_on_line(words, detail_y, 98, 145)

                # Описание иногда переносится на несколько строк.
                details = [
                    w for w in words
                    if 145 <= w[0] < 410
                    and detail_y - 2.5 <= w[1] < min(next_y, y + 30)
                    and w[4] not in ("ТЕСТОВЫЕ", "ДАННЫЕ")
                ]
                details.sort(key=lambda w: (round(w[1] / 3), w[0]))
                description = " ".join(w[4] for w in details)
                if not auth_code or not description:
                    raise ValueError(f"Нет деталей операции: страница {page_num}, строка {i + 1}")

                date = datetime.strptime(f"{date_word[4]} {time_word[4]}", "%d.%m.%Y %H:%M")
                processed = datetime.strptime(process_dates[0][4], "%d.%m.%Y")
                operations.append({
                    "date": date.strftime("%Y-%m-%d %H:%M:%S"),
                    "processing_date": processed.strftime("%Y-%m-%d"),
                    "auth_code": auth_code,
                    "description": description,
                    "category": category,
                    "amount": str(amount),
                    "currency": "RUB",
                    "balance_after": str(as_number(balance_text)),
                    "bank": "sber",
                })

    if not operations:
        raise ValueError("Операции в PDF не найдены")

    # Выписка идёт от новых операций к старым.
    # Разница соседних остатков должна равняться сумме новой операции.
    for newer, older in zip(operations, operations[1:]):
        delta = as_number(newer["balance_after"]) - as_number(older["balance_after"])
        if delta != as_number(newer["amount"]):
            raise ValueError("Проверка остатков не прошла — CSV не создан")

    return operations

def save_csv(operations, csv_path):
    # utf-8-sig и ';' нужны для удобного открытия русских данных в Excel.
    # Режим 'x' запрещает случайно перезаписать существующий файл.
    with open(csv_path, "x", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS, delimiter=";")
        writer.writeheader()
        writer.writerows(operations)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PDF Сбера -> CSV MoneyLens")
    parser.add_argument("pdf", help="Путь к PDF-выписке")
    parser.add_argument("csv", help="Имя нового CSV-файла")
    args = parser.parse_args()

    rows = parse_pdf(args.pdf)
    save_csv(rows, args.csv)
    print(f"Готово: {len(rows)} операций сохранено в {args.csv}")
