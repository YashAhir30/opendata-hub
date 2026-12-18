from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime

class DatasetFileResponse(BaseModel):
    id: int
    original_filename: str
    file_type: str
    file_size: int
    storage_path: str
    created_at: datetime

    class Config:
        from_attributes = True

class DatasetResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    source_type: str
    owner_id: Optional[int] = None
    visibility: str
    status: str
    license: Optional[str] = None
    row_count: int
    column_count: int
    data_quality_score: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

class ColumnResponse(BaseModel):
    id: int
    column_name: str
    original_column_name: str
    data_type: str
    nullable: bool
    unique_count: int
    missing_count: int
    min_value: Optional[str] = None
    max_value: Optional[str] = None
    mean_value: Optional[float] = None
    std_value: Optional[float] = None

    class Config:
        from_attributes = True

class CleaningReportResponse(BaseModel):
    id: int
    original_rows: int
    duplicate_rows: int
    missing_values: int
    invalid_records: int
    final_rows: int
    report_json: Optional[Dict[str, Any]] = None
    created_at: datetime

    class Config:
        from_attributes = True

class IngestionJobResponse(BaseModel):
    id: int
    job_type: str
    status: str
    started_at: datetime
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    records_processed: int

    class Config:
        from_attributes = True
