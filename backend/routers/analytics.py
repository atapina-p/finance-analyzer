from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from backend.dependencies import get_db
from backend.schemas import AnalyticsSummaryResponse, ComparisonResponse, AnomalyResponse, DailyDetailsResponse, AvailablePeriodResponse
from backend.services.analytics_service import get_summary, get_comparison, get_anomalies, get_day_details, get_available_period

router = APIRouter(prefix="/analytics", tags=["Analytics"])

# общая финансовая статистика
@router.get("/summary", response_model=AnalyticsSummaryResponse)
def summary(date_from: date | None = None, date_to: date | None = None, db: Session = Depends(get_db)):
    try:
        return get_summary(db, date_from, date_to)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

# сравнение двух периодов
@router.get("/comparison", response_model=ComparisonResponse)
def comparison(first_start: date, first_end: date, second_start: date, second_end: date, db: Session = Depends(get_db)):
    try:
        return get_comparison(db, first_start, first_end, second_start, second_end)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

# получение необычных операций
@router.get("/anomalies", response_model=list[AnomalyResponse])
def anomalies(date_from: date | None = None, date_to: date | None = None, min_history: int = Query(default=4, ge=2), db: Session = Depends(get_db)):
    try:
        return get_anomalies(db, date_from, date_to, min_history)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

# получение расходов за конкретный день
@router.get("/day", response_model=DailyDetailsResponse)
def day_details(day: date, db: Session = Depends(get_db)):
    return get_day_details(db, day)

@router.get("/period", response_model=AvailablePeriodResponse)
def available_period(db: Session = Depends(get_db)):
    return get_available_period(db)
