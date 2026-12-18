import os
import io
import hashlib
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, status, BackgroundTasks
from fastapi.responses import StreamingResponse, FileResponse
from sqlalchemy.orm import Session
from app.database.session import get_db, settings
from app.models.user import User
from app.models.dataset import Dataset, DatasetFile, IngestionJob
from app.models.other import AuditLog
from app.schemas.dataset import DatasetResponse
from app.security.auth import get_current_user
from app.services.storage import StorageService, LOCAL_STORAGE_DIR
from app.services.cleaning import CleaningService

router = APIRouter(prefix="/api/uploads", tags=["uploads"])

def get_checksum(file_bytes: bytes) -> str:
    return hashlib.sha256(file_bytes).hexdigest()

@router.post("", response_model=Dict[str, Any])
async def upload_dataset(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: str = Form(...),
    description: Optional[str] = Form(None),
    visibility: str = Form("PRIVATE"),  # 'PRIVATE', 'PUBLIC'
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # 1. Size Validation
    file_bytes = await file.read()
    file_size_mb = len(file_bytes) / (1024 * 1024)
    if file_size_mb > settings.MAX_UPLOAD_SIZE_MB:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File exceeds maximum upload size of {settings.MAX_UPLOAD_SIZE_MB}MB"
        )

    # 2. Format validation
    filename = file.filename or ""
    ext = os.path.splitext(filename)[1].lower()

    if ext == '.csv':
        file_type = 'CSV'
    elif ext in ['.xlsx', '.xls']:
        file_type = 'XLSX'
    elif ext == '.pdf':
        file_type = 'PDF'
    elif ext == '.zip':
        file_type = 'ZIP'
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file extension. Supported formats: CSV, XLSX, PDF, ZIP"
        )

    # 3. Duplicate Dataset Check (Checksum)
    file_checksum = get_checksum(file_bytes)
    existing_file = db.query(DatasetFile).filter(DatasetFile.checksum == file_checksum).first()

    # We return a message if duplicate detected, but let them choose to proceed in UI
    # For now, we will save it and return duplicate warning if they want to override.
    # In this endpoint, we proceed with upload but flag it.
    duplicate_warning = False
    if existing_file:
        duplicate_warning = True

    # 4. Save to database in PENDING status
    new_dataset = Dataset(
        name=name,
        description=description,
        source_type="USER_UPLOAD",
        owner_id=current_user.id,
        visibility=visibility,
        status="PENDING",
        license="Proprietary / User Provided"
    )
    db.add(new_dataset)
    db.flush()

    # 5. Upload original to Storage (Supabase/Local)
    storage_path = f"uploads/{current_user.id}/{new_dataset.id}/original/{new_dataset.id}{ext}"
    final_path = StorageService.upload_file(file_bytes, storage_path)

    # Save dataset file record
    dataset_file = DatasetFile(
        dataset_id=new_dataset.id,
        original_filename=filename,
        stored_filename=f"{new_dataset.id}{ext}",
        file_type=file_type,
        file_size=len(file_bytes),
        checksum=file_checksum,
        storage_provider="SUPABASE" if final_path.startswith("supabase://") else "LOCAL",
        storage_path=final_path
    )
    db.add(dataset_file)
    db.commit()

    # Log audit event
    audit = AuditLog(
        user_id=current_user.id,
        action="UPLOAD_DATASET",
        details=f"Uploaded dataset '{name}' (ID: {new_dataset.id}, Type: {file_type})"
    )
    db.add(audit)
    db.commit()

    # 6. Trigger Processing
    if file_type == 'ZIP':
        # For ZIP, extract contents list and return
        try:
            zip_contents = CleaningService.list_zip_contents(file_bytes)
            return {
                "dataset_id": new_dataset.id,
                "status": "ZIP_UPLOADED",
                "message": "ZIP file uploaded. Please select a file from the archive to process.",
                "files": zip_contents,
                "duplicate_warning": duplicate_warning
            }
        except Exception as e:
            new_dataset.status = "FAILED"
            db.commit()
            raise HTTPException(status_code=400, detail=f"Failed to parse ZIP archive: {e}")
    else:
        # For CSV or Excel, start background cleaning task
        new_dataset.status = "PROCESSING"
        db.commit()

        # Ingestion Job tracking
        job = IngestionJob(
            dataset_id=new_dataset.id,
            job_type="PROCESS",
            status="RUNNING"
        )
        db.add(job)
        db.commit()

        # Run background load task
        background_tasks.add_task(
            run_processing_job,
            new_dataset.id,
            file_bytes,
            file_type,
            job.id
        )

        return {
            "dataset_id": new_dataset.id,
            "status": "PROCESSING",
            "message": "Upload successful. Cleaning and analysis started in the background.",
            "duplicate_warning": duplicate_warning
        }

@router.post("/{dataset_id}/select-file", response_model=Dict[str, Any])
def select_zip_file(
    dataset_id: int,
    background_tasks: BackgroundTasks,
    payload: Dict[str, str], # {"file_path": "data/sales.csv"}
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id, Dataset.owner_id == current_user.id).first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

    file_record = db.query(DatasetFile).filter(DatasetFile.dataset_id == dataset.id).first()
    if not file_record or file_record.file_type != 'ZIP':
        raise HTTPException(status_code=400, detail="Dataset is not a ZIP archive")

    target_file_path = payload.get("file_path")
    if not target_file_path:
        raise HTTPException(status_code=400, detail="Missing 'file_path' in request body")

    try:
        # Load ZIP file bytes from storage
        zip_bytes = StorageService.download_file(file_record.storage_path)
        # Extract target file as bytes
        target_bytes = CleaningService.extract_file_from_zip(zip_bytes, target_file_path)

        # Determine nested file type
        ext = os.path.splitext(target_file_path)[1].lower()
        if ext == '.csv':
            nested_file_type = 'CSV'
        elif ext in ['.xlsx', '.xls']:
            nested_file_type = 'XLSX'
        elif ext == '.pdf':
            nested_file_type = 'PDF'
        else:
            raise HTTPException(status_code=400, detail="Selected file is not a supported format (CSV/XLSX/PDF)")

        dataset.status = "PROCESSING"
        db.commit()

        # Ingestion Job tracking
        job = IngestionJob(
            dataset_id=dataset.id,
            job_type="PROCESS",
            status="RUNNING"
        )
        db.add(job)
        db.commit()

        # Run background cleaning task
        background_tasks.add_task(
            run_processing_job,
            dataset.id,
            target_bytes,
            nested_file_type,
            job.id
        )

        return {
            "dataset_id": dataset.id,
            "status": "PROCESSING",
            "message": f"Processing selected file '{target_file_path}' in the background."
        }
    except Exception as e:
        dataset.status = "FAILED"
        db.commit()
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/{dataset_id}/status")
def get_dataset_status(
    dataset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

    # Check permissions
    if dataset.visibility == "PRIVATE" and dataset.owner_id != current_user.id and current_user.role.name != "ADMIN":
        raise HTTPException(status_code=403, detail="Access denied")

    # Get last ingestion job details
    last_job = db.query(IngestionJob).filter(IngestionJob.dataset_id == dataset_id).order_by(IngestionJob.id.desc()).first()

    return {
        "dataset_id": dataset.id,
        "status": dataset.status,
        "row_count": dataset.row_count,
        "column_count": dataset.column_count,
        "quality_score": dataset.data_quality_score,
        "error_message": last_job.error_message if last_job else None
    }

@router.get("/download")
def download_file(
    path: str,
    current_user: User = Depends(get_current_user)
):
    # Security check: verify path starts with uploads/ or exports/ and has user_id or is approved public path
    # If path contains '..', prevent traversal
    if '..' in path:
        raise HTTPException(status_code=400, detail="Security violation: path traversal blocked.")

    # Check if file exists locally or supabase
    try:
        if path.startswith("local://"):
            cleaned_path = path.replace("local://", "")
            local_path = os.path.join(LOCAL_STORAGE_DIR, cleaned_path)
            if not os.path.exists(local_path):
                raise HTTPException(status_code=404, detail="File not found")
            return FileResponse(local_path)
        else:
            # Try direct download from storage service
            file_bytes = StorageService.download_file(path)
            # Find extension for MIME
            ext = os.path.splitext(path)[1].lower()
            mime = "application/octet-stream"
            if ext == '.csv':
                mime = "text/csv"
            elif ext == '.pdf':
                mime = "application/pdf"
            elif ext in ['.xlsx', '.xls']:
                mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            elif ext == '.zip':
                mime = "application/zip"

            return StreamingResponse(
                io.BytesIO(file_bytes),
                media_type=mime,
                headers={"Content-Disposition": f"attachment; filename=download{ext}"}
            )
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"File could not be retrieved: {str(e)}")

# Background task function
def run_processing_job(dataset_id: int, file_bytes: bytes, file_type: str, job_id: int):
    # Create fresh DB session for the background thread
    from app.database.session import SessionLocal
    db = SessionLocal()
    job = db.query(IngestionJob).filter(IngestionJob.id == job_id).first()

    try:
        result = CleaningService.process_and_load_file(db, dataset_id, file_bytes, file_type)
        if job:
            job.status = "SUCCESS"
            job.records_processed = result.get("rows", 0)
            db.add(job)
            db.commit()
    except Exception as e:
        if job:
            job.status = "FAILED"
            job.error_message = str(e)
            db.add(job)
            db.commit()
        print(f"Background Ingestion Error: {e}")
    finally:
        db.close()
