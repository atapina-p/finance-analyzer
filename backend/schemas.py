from datetime import datetime, date as DateType
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

# схема создания категории
class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)

# схема ответа с категорией
class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str

# схема изменения категории транзакции
class TransactionCategoryUpdate(BaseModel):
    category_id: int = Field(gt=0)


class BulkTransactionSelection(BaseModel):
    transaction_ids: list[int] = Field(min_length=1, max_length=1000)


class BulkCategoryUpdate(TransactionCategoryUpdate, BulkTransactionSelection):
    pass

# схема ответа с финансовой операцией
class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    date: datetime
    processing_date: DateType | None
    auth_code: str | None
    description: str
    bank_category: str | None
    amount: int
    currency: str
    balance_after: int | None
    bank: str
    type: Literal["income", "expense"]
    category_id: int | None
    source_file_id: int
    is_category_manual: bool
    category: CategoryResponse | None

# схема ответа при удалении операции
class DeleteResponse(BaseModel):
    message: str
    transaction_id: int

# схема ответа при загрузке банковской выписки
class UploadResponse(BaseModel):
    message: str
    file_id: int
    filename: str
    total_transactions: int
    accepted_transactions: int
    rejected_transactions: int

# схема ответа при классификации транзакций
class ClassificationResponse(BaseModel):
    classified: int
    unknown: int
    skipped_transfers: int

# схема общей финансовой статистики
class AnalyticsSummaryResponse(BaseModel):
    currency: str
    income: float
    expenses: float
    average_purchase: float
    by_category: dict[str, float]
    income_by_category: dict[str, float]
    income_by_source: dict[str, float]
    by_day: dict[str, float]
    by_month: dict[str, float]
    largest_categories: dict[str, float]

# схема сравнения двух периодов
class ComparisonResponse(BaseModel):
    first: AnalyticsSummaryResponse
    second: AnalyticsSummaryResponse
    difference: float
    change_percent: float | None
    income_difference: float
    income_change_percent: float | None

# схема необычной операции
class AnomalyResponse(BaseModel):
    id: int
    date: datetime
    description: str
    category: str
    amount: float
    currency: str
    reason: str
    median: float
    q1: float
    q3: float
    threshold: float
    history_count: int

# отдельный расход за день
class DailyExpenseResponse(BaseModel):
    id: int
    date: datetime
    description: str
    category: str
    amount: float

# детализация ежедневных расходов
class DailyDetailsResponse(BaseModel):
    day: DateType
    currency: str
    total: float
    count: int
    by_category: dict[str, float]
    transactions: list[DailyExpenseResponse]

# ручное добавление операции (сумма в копейках)
class TransactionCreate(BaseModel):
    date: datetime
    description: str = Field(min_length=1, max_length=500)
    amount: int = Field(gt=0, le=100_000_000_000_000)
    bank: str = Field(min_length=1, max_length=50)
    type: Literal["income", "expense"]
    category_id: int | None = Field(default=None, gt=0)
    income_source: str | None = Field(default=None, max_length=100)

class TransactionPageResponse(BaseModel):
    items: list[TransactionResponse]
    total: int
    income: int
    expenses: int

class AvailablePeriodResponse(BaseModel):
    date_from: DateType | None
    date_to: DateType | None

class UploadedFileResponse(BaseModel):
    id: int
    filename: str
    uploaded_at: datetime
    transaction_count: int
    date_from: datetime | None
    date_to: datetime | None
    bank: str | None

class DeleteFileResponse(BaseModel):
    message: str
    file_id: int
    deleted_transactions: int
