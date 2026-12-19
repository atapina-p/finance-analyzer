import tempfile
import unittest
from pathlib import Path

import joblib
import pandas as pd

from processing.anomalies import find_anomalies
from processing.categories import UNKNOWN, categorize_transactions, category_by_keywords, set_category
from processing.cleaning_data import clean_transactions
from processing.expense_analysis import analyze_expenses, compare_periods
from processing.loading_csv import load
from processing.ml_classification import DATA_PATH, MODEL_PATH, evaluate, make_model, predict_category, split_data
from processing.transaction_processing import apply_category_corrections, process_transactions


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame([
            ['2026-01-01 10:00:00', '  Пятёрочка  магазин ', None, '-100', 'rub'],
            ['2026-01-02 10:00:00', 'Кафе', None, '-200', 'rub'],
            ['2026-01-03 10:00:00', 'Зарплата', None, '1000', 'rub'],
            ['2026-01-04 10:00:00', 'Перевод между счетами', None, '-500', 'rub'],
            ['ошибка', 'Кафе', None, '100', 'rub'],
        ], columns=['date', 'description', 'category', 'amount', 'currency'])

    def test_load_clean_and_process(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'transactions.csv'
            self.data.to_csv(path, sep=';', index=False, encoding='utf-8-sig')
            loaded, original = load(path)
            cleaned, total, accepted, rejected, rejected_rows = clean_transactions(loaded)
            self.assertEqual((len(original), total, accepted, rejected), (5, 5, 4, 1))
            self.assertEqual(cleaned.iloc[0]['description'], 'Пятёрочка магазин')
            self.assertEqual(cleaned.iloc[0]['currency'], 'RUB')
            self.assertIn('дата', rejected_rows.iloc[0]['reason'])
            result = process_transactions(path)
            self.assertEqual(result['statistics']['income'], 1000)
            self.assertEqual(result['statistics']['expenses'], 300)
            self.assertEqual(result['statistics']['by_category'], {'Кафе и рестораны': 200, 'Продукты': 100})

    def test_invalid_files_and_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'empty.csv'
            path.write_text('', encoding='utf-8')
            self.assertIsNone(load(path))
            with self.assertRaises(ValueError):
                process_transactions(path)
            path.write_text('date;amount\n2026-01-01;10\n', encoding='utf-8')
            self.assertIsNone(load(path))
        invalid = self.data.iloc[[4]].copy()
        invalid['amount'] = 'не число'
        invalid['currency'] = None
        cleaned, _, _, rejected, rows = clean_transactions(invalid)
        self.assertTrue(cleaned.empty)
        self.assertEqual(rejected, 1)
        self.assertIn('сумма', rows.iloc[0]['reason'])
        self.assertIn('валюты', rows.iloc[0]['reason'])

    def test_empty_transactions(self):
        cleaned = clean_transactions(self.data.iloc[:0])[0]
        categorized = categorize_transactions(cleaned)
        self.assertEqual(analyze_expenses(categorized)['expenses'], 0)
        self.assertEqual(find_anomalies(categorized), [])

    def test_categories_and_manual_correction(self):
        cleaned = clean_transactions(self.data)[0]
        result = categorize_transactions(cleaned)
        self.assertEqual(result.iloc[0]['category'], 'Продукты')
        self.assertEqual(category_by_keywords('НЕИЗВЕСТНЫЙ МАГАЗИН'), UNKNOWN)
        corrected = set_category(result, 0, 'Путешествия')
        self.assertEqual(categorize_transactions(corrected).loc[0, 'category'], 'Путешествия')
        self.assertEqual(result.loc[0, 'category'], 'Продукты')
        with self.assertRaises(ValueError):
            set_category(result, 0, 'неверная категория')

    def test_review_categories(self):
        data = self.data.copy()
        data.loc[4] = ['2026-01-05 10:00:00', 'Неизвестный магазин', None, '-50', 'rub']
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'transactions.csv'
            data.to_csv(path, sep=';', index=False, encoding='utf-8-sig')
            result = process_transactions(path)

        self.assertEqual(result['transactions'].loc[4, 'category'], UNKNOWN)
        unchanged = apply_category_corrections(result, {})
        self.assertEqual(unchanged['statistics'], result['statistics'])
        corrected = apply_category_corrections(result, {0: 'Путешествия', 4: 'Здоровье и красота'})
        self.assertEqual(corrected['transactions'].loc[0, 'category'], 'Путешествия')
        self.assertEqual(corrected['transactions'].loc[4, 'category'], 'Здоровье и красота')
        self.assertEqual(corrected['statistics']['by_category'], {'Кафе и рестораны': 200, 'Путешествия': 100, 'Здоровье и красота': 50})
        self.assertEqual(corrected['statistics']['expenses'], 350)
        self.assertEqual(result['transactions'].loc[0, 'category'], 'Продукты')
        self.assertEqual(result['transactions'].loc[4, 'category'], UNKNOWN)
        unknown = apply_category_corrections(corrected, {0: UNKNOWN})
        self.assertEqual(unknown['transactions'].loc[0, 'category'], UNKNOWN)
        self.assertEqual(unknown['statistics']['by_category'][UNKNOWN], 100)
        self.assertEqual(apply_category_corrections(unknown, {})['transactions'].loc[0, 'category'], UNKNOWN)
        with self.assertRaises(ValueError):
            apply_category_corrections(result, {0: 'Кафе', 2: 'Продукты'})
        with self.assertRaises(ValueError):
            apply_category_corrections(result, {3: 'Продукты'})
        with self.assertRaises(ValueError):
            apply_category_corrections(result, {0: 'неверная категория'})
        with self.assertRaises(KeyError):
            apply_category_corrections(result, {999: 'Кафе'})
        self.assertEqual(result['transactions'].loc[0, 'category'], 'Продукты')

    def test_sample_statement(self):
        path = Path(__file__).resolve().with_name('transactions.csv')
        result = process_transactions(path, currency='RUB')
        self.assertEqual((result['total'], result['accepted'], result['rejected']), (51, 51, 0))
        self.assertAlmostEqual(result['statistics']['income'], 42000)
        self.assertAlmostEqual(result['statistics']['expenses'], 31018.81)
        self.assertAlmostEqual(result['statistics']['by_category']['Супермаркеты'], 8708.15)
        self.assertEqual(result['anomalies'], [])
        comparison = compare_periods(result['transactions'], '2026-10-01', '2026-10-15',
                                     '2026-10-16', '2026-10-31')
        self.assertAlmostEqual(comparison['first']['expenses'], 17385.77)
        self.assertAlmostEqual(comparison['second']['expenses'], 13633.04)

        without_categories = result['transactions'].copy()
        without_categories['category'] = UNKNOWN
        classified = categorize_transactions(without_categories)
        self.assertTrue(classified.loc[classified['description'].str.contains('MAGAZIN ODEZHDY'), 'category'].eq('Другое').all())
        self.assertTrue(classified.loc[classified['description'].str.contains('MOBILE OPERATOR'), 'category'].eq('Коммунальные услуги, связь и интернет').all())
        self.assertTrue(classified.loc[classified['description'].str.contains('QR-коду'), 'category'].eq(UNKNOWN).all())

    def test_statistics_and_period_comparison(self):
        data = categorize_transactions(clean_transactions(self.data)[0])
        stats = analyze_expenses(data)
        self.assertEqual(stats['average_purchase'], 150)
        self.assertEqual(stats['by_day'], {'2026-01-01': 100, '2026-01-02': 200})
        comparison = compare_periods(data, '2026-01-01', '2026-01-01', '2026-01-02', '2026-01-04')
        self.assertEqual(comparison['difference'], 100)
        self.assertEqual(comparison['change_percent'], 100)
        data.loc[0, 'currency'] = 'USD'
        with self.assertRaises(ValueError):
            analyze_expenses(data)

    def test_anomalies_ignore_transfers_and_income(self):
        amounts = [-100, -110, -90, -100, -1500, 10000, -9000]
        data = pd.DataFrame({
            'date': pd.to_datetime(['2026-01-01'] * len(amounts)),
            'description': ['Магазин'] * 6 + ['Перевод'],
            'category': ['Продукты'] * len(amounts),
            'amount': amounts,
            'currency': ['RUB'] * len(amounts),
        })
        anomalies = find_anomalies(data)
        self.assertEqual(len(anomalies), 1)
        self.assertEqual(anomalies[0]['amount'], -1500)
        self.assertIn('медиана', anomalies[0]['reason'])
        result = {'transactions': data, 'statistics': analyze_expenses(data), 'anomalies': anomalies}
        corrected = apply_category_corrections(result, {4: 'Путешествия'})
        self.assertEqual(corrected['anomalies'], [])
        self.assertEqual(len(result['anomalies']), 1)

    def test_anomaly_quartile_fence_and_small_samples(self):
        data = pd.DataFrame({
            'description': ['Магазин'] * 6,
            'category': ['Продукты'] * 6,
            'amount': [-100, -200, -300, -400, -700, -701],
            'currency': ['RUB'] * 6,
        })
        # Для 701: 25-й и 75-й процентили остальных расходов — 200 и 400.
        # Граница 400 + 1,5 × (400 − 200) = 700; равная ей сумма не превышает её.
        anomaly = next(a for a in find_anomalies(data) if a['amount'] == -701)
        self.assertEqual((anomaly['q1'], anomaly['q3'], anomaly['threshold']), (200, 400, 700))
        equal_boundary = data.copy()
        equal_boundary.loc[5, 'amount'] = -700
        self.assertEqual(find_anomalies(equal_boundary), [])
        self.assertEqual(find_anomalies(data.iloc[:4]), [])

        identical = data.iloc[:5].copy()
        identical['amount'] = [-100, -100, -100, -100, -101]
        anomaly = find_anomalies(identical)[0]
        self.assertEqual((anomaly['q1'], anomaly['q3'], anomaly['threshold']), (100, 100, 100))

    def test_model_and_group_split(self):
        data = pd.read_csv(DATA_PATH, sep=';', encoding='utf-8-sig')
        train, test = split_data(data)
        self.assertFalse(set(train['text']) & set(test['text']))
        self.assertFalse(set(train['group']) & set(test['group']))
        model = make_model().fit(train['text'], train['category'])
        report = evaluate(test, model)
        self.assertEqual(report['test_size'], len(test))
        self.assertIn(predict_category(test.iloc[0]['description'], model), list(model.classes_) + [UNKNOWN])
        self.assertEqual(predict_category('Супермаркет продукты', model), 'Продукты')
        self.assertEqual(predict_category('несуществующееописание', model), UNKNOWN)
        self.assertEqual(predict_category('', model), UNKNOWN)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'model.joblib'
            joblib.dump(model, path)
            self.assertEqual(predict_category('Супермаркет продукты', joblib.load(path)), 'Продукты')
        saved_model = joblib.load(MODEL_PATH)
        self.assertEqual(predict_category('Супермаркет продукты', saved_model), 'Продукты')


if __name__ == '__main__':
    unittest.main()
