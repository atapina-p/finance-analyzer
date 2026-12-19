"""Определение категорий расходов по описанию операции."""

import re
import unicodedata

import pandas as pd
from database.category_names import canonical_category


UNKNOWN = 'Не определено'
CATEGORIES = ['Продукты', 'Транспорт', 'Кафе и рестораны', 'Здоровье и красота', 'Развлечения', 'Коммунальные услуги, связь и интернет', 'Другое', 'Путешествия', 'Оплата по QR–коду СБП']

KEYWORDS = {
    'Продукты': ['пятёрочка', 'пятерочка', 'pyaterochka', 'магнит', 'magnit', 'лента', 'lenta', 'перекрёсток', 'перекресток', 'вкусвилл', 'супермаркет', 'продукты', 'продуктовый'],
    'Транспорт': ['такси', 'taxi', 'транспорт', 'transport', 'метро', 'автобус', 'трамвай', 'электричка', 'парковка', 'паркинг', 'азс', 'бензин'],
    'Кафе и рестораны': ['кафе', 'cafe', 'coffee', 'кофе', 'кофейня', 'ресторан', 'restaurant', 'пиццерия', 'столовая', 'пекарня'],
    'Другое': ['wildberries', 'вайлдберриз', 'ozon', 'озон', 'marketplace', 'маркетплейс', 'одежда', 'одежды', 'обувь', 'электроника', 'магазин одежды', 'magazin odezhdy', 'почтовые услуги'],
    'Здоровье и красота': ['аптека', 'apteka', 'pharmacy', 'клиника', 'стоматология', 'больница', 'медцентр', 'лаборатория', 'лекарства'],
    'Развлечения': ['кино', 'кинотеатр', 'театр', 'концерт', 'музей', 'зоопарк', 'аттракцион', 'боулинг', 'стриминг', 'подписка на фильмы'],
    'Коммунальные услуги, связь и интернет': ['коммунальные услуги', 'жкх', 'связь', 'мобильный оператор', 'mobile operator', 'интернет провайдер'],
}


def normalize_description(description):
    if pd.isna(description):
        return ''
    text = unicodedata.normalize('NFKC', str(description)).casefold().replace('ё', 'е')
    return re.sub(r'\s+', ' ', text).strip()


def income_category(name):
    """Общее название для входящих переводов, исходное название остаётся в выписке."""
    if pd.isna(name):
        return name
    if normalize_description(name) in {'перевод сбп', 'перевод на карту'}:
        return 'Переводы'
    return name


def category_by_keywords(description):
    text = normalize_description(description)
    if not text or text == 'нет описания':
        return UNKNOWN
    for category, keywords in KEYWORDS.items():
        for keyword in keywords:
            pattern = r'(?<!\w)' + re.escape(normalize_description(keyword)) + r'(?!\w)'
            if re.search(pattern, text):
                return category
    return UNKNOWN


def categorize_transactions(df, model=None):
    result = df.copy()
    if 'category' not in result:
        result['category'] = UNKNOWN
    missing = result['category'].isna() | result['category'].astype('string').str.strip().isin(['', UNKNOWN])
    missing &= result['amount'].lt(0) & ~transfer_mask(result)
    def classify(description):
        category = category_by_keywords(description)
        if category == UNKNOWN and model is not None:
            from processing.ml_classification import predict_category
            category = canonical_category(predict_category(description, model))
        return category

    result.loc[missing, 'category'] = result.loc[missing, 'description'].map(classify).to_numpy()
    return result


def set_category(df, index, category):
    if category not in CATEGORIES + [UNKNOWN]:
        raise ValueError('Неизвестная категория')
    if index not in df.index:
        raise KeyError(index)
    if not df.index.is_unique:
        raise ValueError('Для исправления категории нужен уникальный индекс строк')
    result = df.copy()
    result.loc[index, 'category'] = category
    return result


def transfer_mask(df):
    category = df['category'].fillna('').astype(str).str.casefold() if 'category' in df else pd.Series('', index=df.index)
    description = df['description'].fillna('').astype(str).str.casefold()
    transfers = category.map(lambda text: bool(re.search(r'перевод|transfer', text))).astype(bool) | description.map(
        lambda text: bool(re.search(r'\bперевод\w*\b|\btransfer\b', text))
    ).astype(bool)
    if 'is_category_manual' in df:
        transfers &= ~df['is_category_manual'].fillna(False).astype(bool)
    return transfers
