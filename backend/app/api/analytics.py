from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.database.session import get_db, engine
from app.models.user import User
from app.models.dataset import Dataset, DatasetColumn, CleaningReport
from app.schemas.dataset import ColumnResponse, CleaningReportResponse
from app.security.auth import get_current_user

router = APIRouter(prefix="/api/datasets/{dataset_id}", tags=["analytics"])

def check_dataset_access(dataset_id: int, db: Session, user: User) -> Dataset:
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

    if dataset.status != "SUCCESS":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Dataset is currently in status: {dataset.status}. It cannot be analyzed yet."
        )

    # Permission check
    if dataset.visibility == "PRIVATE" and dataset.owner_id != user.id and user.role.name != "ADMIN":
        raise HTTPException(status_code=403, detail="Access denied")

    return dataset

@router.get("/columns", response_model=List[ColumnResponse])
def get_dataset_columns(
    dataset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_dataset_access(dataset_id, db, current_user)
    columns = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == dataset_id).all()
    return columns

@router.get("/quality", response_model=CleaningReportResponse)
def get_dataset_quality_report(
    dataset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_dataset_access(dataset_id, db, current_user)
    report = db.query(CleaningReport).filter(CleaningReport.dataset_id == dataset_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Cleaning report not found for this dataset")
    return report

@router.get("/records")
def get_dataset_records(
    dataset_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    sort_by: Optional[str] = Query(None),
    sort_order: str = Query("asc", regex="^(asc|desc)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    dataset = check_dataset_access(dataset_id, db, current_user)
    table_name = f"dataset_{dataset_id}"

    # 1. Fetch column names to verify sort_by to prevent SQL injection
    cols = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == dataset_id).all()
    valid_cols = {c.column_name for c in cols}
    valid_cols.add("id") # Index column

    # 2. Build SQL parameters
    limit = page_size
    offset = (page - 1) * page_size

    order_clause = ""
    if sort_by:
        if sort_by not in valid_cols:
            raise HTTPException(status_code=400, detail=f"Invalid sorting column '{sort_by}'")
        order_clause = f'ORDER BY "{sort_by}" {sort_order.upper()}'
    else:
        order_clause = 'ORDER BY "id" ASC'

    # 3. Query records count and records content
    try:
        with engine.connect() as conn:
            # Get total count
            count_res = conn.execute(text(f"SELECT COUNT(*) FROM data.{table_name};"))
            total_records = count_res.scalar() or 0

            # Get paginated data
            query = f'SELECT * FROM data.{table_name} {order_clause} LIMIT :limit OFFSET :offset;'
            data_res = conn.execute(text(query), {"limit": limit, "offset": offset})

            # Fetch column headers from result keys
            headers = list(data_res.keys())

            # Convert row list into list of dicts
            records = []
            for row in data_res:
                records.append(dict(zip(headers, row)))

            return {
                "success": True,
                "dataset_id": dataset_id,
                "total_records": total_records,
                "page": page,
                "page_size": page_size,
                "headers": headers,
                "records": records
            }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to fetch records from dataset table: {str(e)}"
        )
