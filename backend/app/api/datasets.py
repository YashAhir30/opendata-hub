from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import text, or_
from app.database.session import get_db, engine
from app.models.user import User
from app.models.dataset import Dataset, DatasetFile, DatasetColumn, CleaningReport
from app.models.other import AuditLog
from app.schemas.dataset import DatasetResponse
from app.security.auth import get_current_user
from app.services.storage import StorageService

router = APIRouter(prefix="/api/datasets", tags=["datasets"])

@router.get("", response_model=List[DatasetResponse])
def list_datasets(
    search: Optional[str] = Query(None, description="Search by name or description"),
    source_type: Optional[str] = Query(None, description="Filter by source: PUBLIC_SOURCE or USER_UPLOAD"),
    visibility: Optional[str] = Query(None, description="Filter by visibility: PUBLIC or PRIVATE"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = db.query(Dataset)

    # Permission logic:
    # A user can see:
    # 1. Any PUBLIC dataset.
    # 2. PRIVATE datasets owned by themselves.
    # 3. Admins can see everything.
    if current_user.role.name != "ADMIN":
        query = query.filter(
            or_(
                Dataset.visibility == "PUBLIC",
                Dataset.owner_id == current_user.id
            )
        )

    # Apply filters
    if search:
        query = query.filter(
            or_(
                Dataset.name.ilike(f"%{search}%"),
                Dataset.description.ilike(f"%{search}%")
            )
        )
    if source_type:
        query = query.filter(Dataset.source_type == source_type)
    if visibility:
        # If user explicitly asks for PRIVATE but is not admin, filter to their own private files
        if visibility == "PRIVATE" and current_user.role.name != "ADMIN":
            query = query.filter(Dataset.visibility == "PRIVATE", Dataset.owner_id == current_user.id)
        else:
            query = query.filter(Dataset.visibility == visibility)

    return query.order_by(Dataset.id.desc()).all()

@router.get("/{dataset_id}", response_model=DatasetResponse)
def get_dataset_details(
    dataset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

    # Authorization checks
    if dataset.visibility == "PRIVATE" and dataset.owner_id != current_user.id and current_user.role.name != "ADMIN":
        raise HTTPException(status_code=403, detail="Access denied")

    return dataset

@router.delete("/{dataset_id}", status_code=status.HTTP_200_OK)
def delete_dataset(
    dataset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

    # Authorization checks (Only owner or Admin can delete)
    if dataset.owner_id != current_user.id and current_user.role.name != "ADMIN":
        raise HTTPException(status_code=403, detail="Only dataset owners or admins can delete this dataset")

    # 1. Delete associated physical files from Storage (Supabase/Local)
    files = db.query(DatasetFile).filter(DatasetFile.dataset_id == dataset_id).all()
    for f in files:
        StorageService.delete_file(f.storage_path)

    # 2. Drop dynamic database table 'data.dataset_<id>'
    try:
        with engine.begin() as conn:
            conn.execute(text(f"DROP TABLE IF EXISTS data.dataset_{dataset_id};"))
    except Exception as e:
        print(f"Failed to drop dynamic table data.dataset_{dataset_id}: {e}")

    # 3. Cascading delete from PostgreSQL (handled by SQLAlchemy cascade constraints)
    db.delete(dataset)

    # 4. Log audit event
    audit = AuditLog(
        user_id=current_user.id,
        action="DELETE_DATASET",
        details=f"Deleted dataset '{dataset.name}' (ID: {dataset_id})"
    )
    db.add(audit)
    db.commit()

    return {"success": True, "message": "Dataset and all associated records deleted successfully"}
