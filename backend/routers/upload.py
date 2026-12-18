from pathlib import Path
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    UploadFile,
    File,
    Form,
    status
)
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from backend.dependencies import get_db
from backend.schemas import UploadResponse, UploadedFileResponse, DeleteFileResponse
from backend.services.import_service import (
    import_statement,
    DuplicateFileError
)
from database import crud
from database.utils import calculate_file_hash

router = APIRouter(tags=["Upload"])

@router.post(
    "/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED
)
def upload_statement(
    file: UploadFile = File(...),
    bank: str = Form(...),
    db: Session = Depends(get_db)
):
    filename = file.filename or ""
    if Path(filename).suffix.lower() not in (".csv", ".pdf"):
        raise HTTPException(status_code=415, detail="Поддерживаются PDF и CSV")
    bank = bank.strip()
    if not bank or len(bank) > 50:
        raise HTTPException(status_code=400, detail="Некорректное название банка")
    if file.size is not None and file.size > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Размер файла превышает 10 МБ")
    try:
        return import_statement(
            db=db,
            file=file.file,
            filename=filename,
            bank=bank
        )
    except DuplicateFileError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(error))
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error))
    except IntegrityError:
        db.rollback()
        file_hash = calculate_file_hash(file.file)
        if crud.is_file_uploaded(db, file_hash):
            raise HTTPException(status_code=409, detail="Этот файл уже был загружен")
        raise HTTPException(status_code=500, detail="Ошибка целостности данных")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Ошибка сохранения данных")


# просмотр загруженных выписок
@router.get("/upload", response_model=list[UploadedFileResponse])
def list_uploaded_files(db: Session = Depends(get_db)):
    return crud.get_uploaded_files(db)

# удаление выписки вместе с её операциями
@router.delete("/upload/{file_id}", response_model=DeleteFileResponse)
def delete_uploaded_file(file_id: int, db: Session = Depends(get_db)):
    count = crud.delete_uploaded_file(db, file_id)
    if count is None:
        raise HTTPException(status_code=404, detail="Выписка не найдена")
    db.commit()
    return {"message": "Выписка удалена", "file_id": file_id, "deleted_transactions": count}
