"""Обучение и оценка классификатора описаний транзакций."""

import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline

from processing.categories import CATEGORIES, UNKNOWN, category_by_keywords, normalize_description
from database.category_names import canonical_category


DATA_PATH = Path(__file__).resolve().with_name('training_transactions.csv')
MODEL_PATH = Path(__file__).resolve().with_name('transaction_model.joblib')
REPORT_PATH = Path(__file__).resolve().with_name('classification_report.json')


def split_data(data):
    data = data.copy()
    data['text'] = data['description'].map(normalize_description)
    if data['text'].eq('').any() or data['category'].isna().any() or data['group'].isna().any():
        raise ValueError('В обучающих данных есть пустые описания, категории или группы')
    if data.groupby('text')['category'].nunique().gt(1).any():
        raise ValueError('Одинаковые описания имеют разные категории')
    if data.groupby('text')['group'].nunique().gt(1).any():
        raise ValueError('Одинаковые описания относятся к разным группам')
    if data.groupby('group')['category'].nunique().gt(1).any():
        raise ValueError('Одна группа содержит разные категории')
    groups = data[['group', 'category']].drop_duplicates()
    train_groups, test_groups = train_test_split(
        groups['group'], test_size=0.25, random_state=42, stratify=groups['category']
    )
    train = data[data['group'].isin(train_groups)].copy()
    test = data[data['group'].isin(test_groups)].copy()
    return train, test


def make_model():
    return make_pipeline(TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True), LogisticRegression(max_iter=1000, random_state=42))


def predict_category(description, model, min_confidence=0.45):
    text = normalize_description(description)
    if not text or text == 'нет описания':
        return UNKNOWN
    vectorizer = model.named_steps['tfidfvectorizer']
    if vectorizer.transform([text]).nnz == 0:
        return UNKNOWN
    probabilities = model.predict_proba([text])[0]
    if probabilities.max() < min_confidence:
        return UNKNOWN
    return str(model.classes_[probabilities.argmax()])


def evaluate(test, model):
    actual = [canonical_category(value) for value in test['category']]
    predictions = {
        'keywords': [category_by_keywords(text) for text in test['text']],
        'ml': [canonical_category(predict_category(text, model)) for text in test['text']],
    }
    labels = CATEGORIES + [UNKNOWN]
    results = {}
    for name, predicted in predictions.items():
        results[name] = {
            'metrics': classification_report(actual, predicted, labels=labels, zero_division=0, output_dict=True),
            'confusion_matrix': confusion_matrix(actual, predicted, labels=labels).tolist(),
            'macro_f1': f1_score(actual, predicted, labels=CATEGORIES, average='macro', zero_division=0),
            'errors': [
                {'description': description, 'actual': expected, 'predicted': result}
                for description, expected, result in zip(test['description'], actual, predicted)
                if expected != result
            ],
        }
    return {'labels': labels, 'test_size': len(test), 'results': results,
            'recommended': max(results, key=lambda name: results[name]['macro_f1'])}


def train_and_evaluate(data_path=DATA_PATH, model_path=MODEL_PATH, report_path=REPORT_PATH):
    data = pd.read_csv(data_path, sep=';', encoding='utf-8-sig')
    train, test = split_data(data)
    model = make_model()
    model.fit(train['text'], train['category'])
    report = evaluate(test, model)
    report['train_size'] = len(train)
    report['train_groups'] = train['group'].nunique()
    report['test_groups'] = test['group'].nunique()
    final_model = make_model()
    final_model.fit(data['description'].map(normalize_description), data['category'])
    joblib.dump(final_model, model_path)
    Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


if __name__ == '__main__':
    report = train_and_evaluate()
    for name, result in report['results'].items():
        print(f"{name}: macro F1 = {result['macro_f1']:.3f}")
    print(f"Рекомендуемый подход: {report['recommended']}")
    print(f'Отчёт: {REPORT_PATH}')
