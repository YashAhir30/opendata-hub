from sqlalchemy import Column, Integer, String, Text, ForeignKey, DateTime, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database.session import Base

class QueryHistory(Base):
    __tablename__ = "query_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False)
    natural_language_query = Column(Text, nullable=False)
    generated_query = Column(Text, nullable=True)
    execution_status = Column(String(50), default="SUCCESS")  # 'SUCCESS', 'FAILED'
    result_summary = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="queries")
    dataset = relationship("Dataset", back_populates="queries")
    ai_responses = relationship("AIResponse", back_populates="query", cascade="all, delete-orphan")


class AIResponse(Base):
    __tablename__ = "ai_responses"

    id = Column(Integer, primary_key=True, index=True)
    query_id = Column(Integer, ForeignKey("query_history.id"), nullable=False)
    response_text = Column(Text, nullable=False)
    response_metadata = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    query = relationship("QueryHistory", back_populates="ai_responses")


class Insight(Base):
    __tablename__ = "insights"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False)
    insight_type = Column(String(100), nullable=False)  # 'TREND', 'ANOMALY', 'SUMMARY', 'CORRELATION'
    insight_text = Column(Text, nullable=False)
    supporting_data = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    dataset = relationship("Dataset", back_populates="insights")


class Export(Base):
    __tablename__ = "exports"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False)
    export_type = Column(String(50), nullable=False)  # 'PDF', 'XLSX', 'ZIP'
    storage_path = Column(String(512), nullable=False)
    status = Column(String(50), default="PENDING")  # 'PENDING', 'SUCCESS', 'FAILED'
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="exports")
    dataset = relationship("Dataset", back_populates="exports")
