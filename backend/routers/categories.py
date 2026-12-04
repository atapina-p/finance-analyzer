from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from backend.dependencies import get_db
from backend.schemas import CategoryCreate, CategoryResponse
from database import crud

router = APIRouter(prefix="/categories", tags=["Categories"])

# получение списка категорий
@router.get("", response_model=list[CategoryResponse])
def get_categories(db: Session = Depends(get_db)):
    return crud.get_categories(db)

# создание новой категории
@router.post("", response_model=CategoryResponse,
             status_code=status.HTTP_201_CREATED)
def create_category(data: CategoryCreate, db: Session = Depends(get_db)):
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=400,
                            detail="Название категории не может быть пустым")
    if crud.get_category_by_name(db, name):
        raise HTTPException(status_code=409, detail="Такая категория уже существует")
    try:
        category = crud.create_category(db, name)
        db.commit()
        return category
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Не удалось создать категорию")