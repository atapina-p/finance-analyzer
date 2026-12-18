from datetime import date as DateType, datetime
from typing import Optional

from sqlalchemy import (
    Integer,
    String,
    Date,
    DateTime,
    Boolean,
    ForeignKey,
    CheckConstraint,
    Index,
    func
)

from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.connection import Base

# таблица категорий
class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (Index("ix_categories_name_key", "name_key", unique=True),)
    id: Mapped[int] = mapped_column(Integer,primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    name_key: Mapped[str] = mapped_column(String, nullable=False)
    is_permanent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="category")


class CategoryRule(Base):
    __tablename__ = "category_rules"
    description_key: Mapped[str] = mapped_column(String, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)


class DeletedCategory(Base):
    __tablename__ = "deleted_categories"
    name_key: Mapped[str] = mapped_column(String, primary_key=True)

# таблица загруженных файлов
class UploadedFile(Base):
    __tablename__ = "uploaded_files"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="source_file")

# таблица финансовых операций
class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="check_positive_amount"
        ),
        CheckConstraint(
            "type IN ('income', 'expense')",
            name="check_transaction_type"
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    processing_date: Mapped[Optional[DateType]] = mapped_column(Date, nullable=True)
    auth_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    description: Mapped[str] = mapped_column(String, nullable=False)
    bank_category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="RUB", nullable=False)
    balance_after: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    bank: Mapped[str] = mapped_column(String(50), nullable=False)
    type: Mapped[str] = mapped_column(String(10), nullable=False)
    category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("categories.id"), 
                                                       nullable=True, index=True)
    source_file_id: Mapped[int] = mapped_column(ForeignKey("uploaded_files.id"), 
                                                nullable=False, index=True)
    is_category_manual: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    category: Mapped[Optional["Category"]] = relationship(back_populates="transactions")
    source_file: Mapped["UploadedFile"] = relationship(back_populates="transactions")
