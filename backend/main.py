from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from backend.dependencies import get_db
from backend.routers import categories, transactions, upload, analytics
from database.init_db import init_db

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(
    title="Finance Analyzer API",
    description="API приложения для анализа личных финансов",
    version="0.1.0",
    lifespan=lifespan
)
app.include_router(categories.router)
app.include_router(transactions.router)
app.include_router(upload.router)
app.include_router(analytics.router)

# главная страница API
@app.get("/", tags=["General"])
def home():
    return {"message": "Finance Analyzer API is running"}

# проверка состояния приложения и базы данных
@app.get("/health", tags=["General"])
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="База данных недоступна")