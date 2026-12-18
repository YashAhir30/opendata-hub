from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime

class AIQueryRequest(BaseModel):
    dataset_id: int
    question: str

class AIQueryResponse(BaseModel):
    query_id: int
    natural_language_query: str
    generated_query: Optional[str] = None
    execution_status: str
    result: Optional[List[Dict[str, Any]]] = None
    explanation: str

class InsightResponse(BaseModel):
    id: int
    insight_type: str
    insight_text: str
    supporting_data: Optional[Dict[str, Any]] = None
    created_at: datetime

    class Config:
        from_attributes = True

class ExportResponse(BaseModel):
    id: int
    export_type: str
    storage_path: str
    status: str
    download_url: str
    created_at: datetime

    class Config:
        from_attributes = True
