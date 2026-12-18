from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database.session import Base

class DataSource(Base):
    __tablename__ = "data_sources"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    source_type = Column(String(50), nullable=False)  # 'KAGGLE', 'WORLD_BANK', 'HUGGING_FACE', etc.
    website_url = Column(String(255), nullable=True)
    api_url = Column(String(255), nullable=True)
    authentication_required = Column(Boolean, default=False)
    enabled = Column(Boolean, default=True)
    license_url = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    datasets = relationship("Dataset", back_populates="source")
    ingestion_jobs = relationship("IngestionJob", back_populates="source")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(String(100), nullable=False)  # 'LOGIN', 'UPLOAD_DATASET', 'DELETE_DATASET', etc.
    details = Column(Text, nullable=True)
    ip_address = Column(String(50), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="audit_logs")
