from typing import List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from pydantic import BaseModel
from app.database.session import get_db
from app.models.user import User
from app.models.query import Export
from app.models.other import AuditLog
from app.schemas.query import ExportResponse
from app.security.auth import get_current_user
from app.services.exports import ExportService
from app.services.storage import StorageService
from app.api.analytics import check_dataset_access

router = APIRouter(prefix="/api/exports", tags=["exports"])

class ExportRequest(BaseModel):
    dataset_id: int

@router.post("/pdf", response_model=ExportResponse)
def export_dataset_pdf(
    payload: ExportRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    dataset_id = payload.dataset_id
    # Check accessibility
    check_dataset_access(dataset_id, db, current_user)

    # Save record in PENDING
    new_export = Export(
        user_id=current_user.id,
        dataset_id=dataset_id,
        export_type="PDF",
        storage_path="pending",
        status="PENDING"
    )
    db.add(new_export)
    db.commit()
    db.refresh(new_export)

    # Run async PDF compiler job
    background_tasks.add_task(
        run_pdf_export_job,
        new_export.id,
        dataset_id,
        current_user.id
    )

    # Return immediately
    return ExportResponse(
        id=new_export.id,
        export_type="PDF",
        storage_path="pending",
        status="PENDING",
        download_url=f"/api/exports/{new_export.id}/download",
        created_at=new_export.created_at
    )

@router.post("/excel", response_model=ExportResponse)
def export_dataset_excel(
    payload: ExportRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    dataset_id = payload.dataset_id
    check_dataset_access(dataset_id, db, current_user)

    new_export = Export(
        user_id=current_user.id,
        dataset_id=dataset_id,
        export_type="XLSX",
        storage_path="pending",
        status="PENDING"
    )
    db.add(new_export)
    db.commit()
    db.refresh(new_export)

    background_tasks.add_task(
        run_excel_export_job,
        new_export.id,
        dataset_id,
        current_user.id
    )

    return ExportResponse(
        id=new_export.id,
        export_type="XLSX",
        storage_path="pending",
        status="PENDING",
        download_url=f"/api/exports/{new_export.id}/download",
        created_at=new_export.created_at
    )

@router.post("/zip", response_model=ExportResponse)
def export_dataset_zip(
    payload: ExportRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    dataset_id = payload.dataset_id
    check_dataset_access(dataset_id, db, current_user)

    new_export = Export(
        user_id=current_user.id,
        dataset_id=dataset_id,
        export_type="ZIP",
        storage_path="pending",
        status="PENDING"
    )
    db.add(new_export)
    db.commit()
    db.refresh(new_export)

    background_tasks.add_task(
        run_zip_export_job,
        new_export.id,
        dataset_id,
        current_user.id
    )

    return ExportResponse(
        id=new_export.id,
        export_type="ZIP",
        storage_path="pending",
        status="PENDING",
        download_url=f"/api/exports/{new_export.id}/download",
        created_at=new_export.created_at
    )

@router.get("", response_model=List[ExportResponse])
def list_exports(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    exports = db.query(Export).filter(Export.user_id == current_user.id).order_by(Export.id.desc()).all()
    results = []
    for exp in exports:
        results.append(ExportResponse(
            id=exp.id,
            export_type=exp.export_type,
            storage_path=exp.storage_path,
            status=exp.status,
            download_url=StorageService.get_download_url(exp.storage_path) if exp.status == "SUCCESS" else "",
            created_at=exp.created_at
        ))
    return results

@router.get("/{export_id}", response_model=ExportResponse)
def get_export_status(
    export_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    exp = db.query(Export).filter(Export.id == export_id).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Export not found")

    if exp.user_id != current_user.id and current_user.role.name != "ADMIN":
        raise HTTPException(status_code=403, detail="Access denied")

    return ExportResponse(
        id=exp.id,
        export_type=exp.export_type,
        storage_path=exp.storage_path,
        status=exp.status,
        download_url=StorageService.get_download_url(exp.storage_path) if exp.status == "SUCCESS" else "",
        created_at=exp.created_at
    )

# Background workers
def run_pdf_export_job(export_id: int, dataset_id: int, user_id: int):
    from app.database.session import SessionLocal
    db = SessionLocal()
    export = db.query(Export).filter(Export.id == export_id).first()
    try:
        path = ExportService.generate_pdf(db, dataset_id, user_id)
        if export:
            export.storage_path = path
            export.status = "SUCCESS"

            # Log audit
            audit = AuditLog(user_id=user_id, action="EXPORT_PDF", details=f"PDF report generated (Export ID: {export_id})")
            db.add(audit)
            db.add(export)
            db.commit()
    except Exception as e:
        if export:
            export.status = "FAILED"
            db.add(export)
            db.commit()
        print(f"PDF Export Job Failed: {e}")
    finally:
        db.close()

def run_excel_export_job(export_id: int, dataset_id: int, user_id: int):
    from app.database.session import SessionLocal
    db = SessionLocal()
    export = db.query(Export).filter(Export.id == export_id).first()
    try:
        path = ExportService.generate_excel(db, dataset_id, user_id)
        if export:
            export.storage_path = path
            export.status = "SUCCESS"

            # Log audit
            audit = AuditLog(user_id=user_id, action="EXPORT_EXCEL", details=f"Excel workbook generated (Export ID: {export_id})")
            db.add(audit)
            db.add(export)
            db.commit()
    except Exception as e:
        if export:
            export.status = "FAILED"
            db.add(export)
            db.commit()
        print(f"Excel Export Job Failed: {e}")
    finally:
        db.close()

def run_zip_export_job(export_id: int, dataset_id: int, user_id: int):
    from app.database.session import SessionLocal
    db = SessionLocal()
    export = db.query(Export).filter(Export.id == export_id).first()
    try:
        path = ExportService.generate_zip_package(db, dataset_id, user_id)
        if export:
            export.storage_path = path
            export.status = "SUCCESS"

            # Log audit
            audit = AuditLog(user_id=user_id, action="EXPORT_ZIP", details=f"ZIP archive generated (Export ID: {export_id})")
            db.add(audit)
            db.add(export)
            db.commit()
    except Exception as e:
        if export:
            export.status = "FAILED"
            db.add(export)
            db.commit()
        print(f"ZIP Export Job Failed: {e}")
    finally:
        db.close()
