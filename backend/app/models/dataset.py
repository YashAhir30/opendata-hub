from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey, Float, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database.session import Base

class Dataset(Base):
    __tablename__ = "datasets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    source_type = Column(String(50), nullable=False)  # 'PUBLIC_SOURCE', 'USER_UPLOAD'
    source_id = Column(Integer, ForeignKey("data_sources.id"), nullable=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    visibility = Column(String(50), default="PRIVATE")  # 'PRIVATE', 'PUBLIC'
    status = Column(String(50), default="PENDING")  # 'PENDING', 'PROCESSING', 'SUCCESS', 'FAILED'
    license = Column(String(100), nullable=True)
    row_count = Column(Integer, default=0)
    column_count = Column(Integer, default=0)
    data_quality_score = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    owner = relationship("User", back_populates="datasets")
    source = relationship("DataSource", back_populates="datasets")
    files = relationship("DatasetFile", back_populates="dataset", cascade="all, delete-orphan")
    columns = relationship("DatasetColumn", back_populates="dataset", cascade="all, delete-orphan")
    ingestion_jobs = relationship("IngestionJob", back_populates="dataset", cascade="all, delete-orphan")
    cleaning_reports = relationship("CleaningReport", back_populates="dataset", cascade="all, delete-orphan")
    queries = relationship("QueryHistory", back_populates="dataset", cascade="all, delete-orphan")
    insights = relationship("Insight", back_populates="dataset", cascade="all, delete-orphan")
    exports = relationship("Export", back_populates="dataset", cascade="all, delete-orphan")


class DatasetFile(Base):
    __tablename__ = "dataset_files"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False)
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    file_type = Column(String(50), nullable=False)  # 'CSV', 'XLSX', 'ZIP'
    file_size = Column(Integer, nullable=False)  # bytes
    checksum = Column(String(64), nullable=True)
    storage_provider = Column(String(50), default="SUPABASE")  # 'SUPABASE', 'LOCAL'
    storage_path = Column(String(512), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    dataset = relationship("Dataset", back_populates="files")


class DatasetColumn(Base):
    __tablename__ = "dataset_columns"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False)
    column_name = Column(String(255), nullable=False)
    original_column_name = Column(String(255), nullable=False)
    data_type = Column(String(100), nullable=False)  # 'NUMERIC', 'CATEGORICAL', 'DATETIME', 'TEXT'
    nullable = Column(Boolean, default=True)
    unique_count = Column(Integer, default=0)
    missing_count = Column(Integer, default=0)
    min_value = Column(String(255), nullable=True)
    max_value = Column(String(255), nullable=True)
    mean_value = Column(Float, nullable=True)
    std_value = Column(Float, nullable=True)

    dataset = relationship("Dataset", back_populates="columns")


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=True)
    source_id = Column(Integer, ForeignKey("data_sources.id"), nullable=True)
    job_type = Column(String(50), nullable=False)  # 'COLLECT', 'PROCESS'
    status = Column(String(50), default="PENDING")  # 'PENDING', 'RUNNING', 'SUCCESS', 'FAILED', 'CANCELLED'
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)
    error_message = Column(Text, nullable=True)
    records_processed = Column(Integer, default=0)

    dataset = relationship("Dataset", back_populates="ingestion_jobs")
    source = relationship("DataSource", back_populates="ingestion_jobs")


class CleaningReport(Base):
    __tablename__ = "cleaning_reports"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False)
    original_rows = Column(Integer, default=0)
    duplicate_rows = Column(Integer, default=0)
    missing_values = Column(Integer, default=0)
    invalid_records = Column(Integer, default=0)
    final_rows = Column(Integer, default=0)
    report_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    dataset = relationship("Dataset", back_populates="cleaning_reports")
