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