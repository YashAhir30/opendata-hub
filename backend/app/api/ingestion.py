import asyncio
import time
import httpx
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from pydantic import BaseModel
from app.database.session import get_db
from app.models.user import User
from app.models.other import DataSource, AuditLog
from app.models.api_key import UserAPIKey
from app.security.auth import get_current_user, get_current_admin
from app.services.collectors import (
    WorldBankCollector, KaggleCollector, HuggingFaceCollector,
    WHOCollector, DataGovUSCollector, WikipediaCollector, UCIMLCollector,
    DataGovINCollector, NASACollector, NOAACollector
)

router = APIRouter(prefix="/api/ingestion", tags=["ingestion"])

class TriggerIngestionRequest(BaseModel):
    source_id: Optional[int] = None
    source_type: Optional[str] = None  # Allow triggering by source_type directly
    dataset_name: str
    options: Dict[str, Any] = {}

@router.get("/sources")
def list_sources(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return db.query(DataSource).order_by(DataSource.id.asc()).all()


# Lightweight, real reachability probes for each verified source. A source is
# reported "up" (green) only if its live API actually answers with a success
# status; "down" (red) on timeout/refusal/5xx; "auth_error" (amber) on 401/403;
# "no_key" (grey) when the source needs a key the user hasn't connected yet.
HEALTH_CHECKS: Dict[str, Dict[str, Any]] = {
    "WORLD_BANK":   {"name": "World Bank",        "url": "https://api.worldbank.org/v2/country/WLD/indicator/SP.POP.TOTL?format=json&per_page=1&date=2022", "needs_key": False},
    "WHO":          {"name": "WHO",               "url": "https://ghoapi.azureedge.net/api/Dimension", "needs_key": False},
    "DATA_GOV":     {"name": "Data.gov (US)",     "url": "https://catalog.data.gov/api/3/action/package_search?rows=1&q=population", "needs_key": False},
    "WIKIMEDIA":    {"name": "Wikipedia",         "url": "https://en.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json", "needs_key": False},
    "UCI_ML":       {"name": "UCI ML Repository", "url": "https://archive.ics.uci.edu/", "needs_key": False},
    "HUGGING_FACE": {"name": "Hugging Face",      "url": "https://huggingface.co/api/datasets?limit=1", "needs_key": False, "auth": "bearer"},
    "DATA_GOV_IN":  {"name": "Data.gov.in",       "url": "https://api.data.gov.in/lists?format=json&limit=1&api-key={key}", "needs_key": True},
    "NASA":         {"name": "NASA",              "url": "https://api.nasa.gov/planetary/apod?api_key={key}", "needs_key": True, "demo_key": "DEMO_KEY"},
    "NOAA":         {"name": "NOAA Climate",      "url": "https://www.ncei.noaa.gov/cdo-web/api/v2/datasets?limit=1", "needs_key": True, "auth": "noaa_token"},
    "KAGGLE":       {"name": "Kaggle",            "url": "https://www.kaggle.com/api/v1/datasets/list?page=1", "needs_key": True, "auth": "basic"},
}


@router.get("/health")
async def check_sources_health(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Ping every verified data source concurrently and report live status."""
    # Load the user's stored keys once (avoid sharing the DB session across tasks)
    keys = {
        k.source_type: k.get_key()
        for k in db.query(UserAPIKey).filter(UserAPIKey.user_id == current_user.id).all()
    }

    async def probe(source_type: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
        result = {"source_type": source_type, "name": cfg["name"], "status": "down",
                  "http_status": None, "latency_ms": None, "detail": None}
        key = keys.get(source_type)
        url = cfg["url"]
        headers: Dict[str, str] = {"User-Agent": "OpenDataHub/1.0"}

        # Resolve authentication / key requirements
        if cfg.get("needs_key") and not key:
            if cfg.get("demo_key"):
                key = cfg["demo_key"]  # NASA works with DEMO_KEY for a health probe
            else:
                result["status"] = "no_key"
                result["detail"] = "No API key connected"
                return result

        if "{key}" in url:
            url = url.replace("{key}", key or "")
        auth_mode = cfg.get("auth")
        if auth_mode == "bearer" and key:
            headers["Authorization"] = f"Bearer {key}"
        elif auth_mode == "noaa_token" and key:
            headers["token"] = key
        auth = None
        if auth_mode == "basic" and key and ":" in key:
            user, _, pwd = key.partition(":")
            auth = (user, pwd)

        started = time.time()
        try:
            async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
                resp = await client.get(url, headers=headers, auth=auth)
            result["http_status"] = resp.status_code
            result["latency_ms"] = int((time.time() - started) * 1000)
            if resp.status_code < 400:
                result["status"] = "up"
            elif resp.status_code in (401, 403):
                result["status"] = "auth_error"
                result["detail"] = "Reachable, but the API key was rejected"
            else:
                result["status"] = "down"
                result["detail"] = f"HTTP {resp.status_code}"
        except Exception as e:
            result["latency_ms"] = int((time.time() - started) * 1000)
            result["status"] = "down"
            result["detail"] = type(e).__name__
        return result

    results = await asyncio.gather(*(probe(s, c) for s, c in HEALTH_CHECKS.items()))
    return {"success": True, "sources": list(results)}

@router.post("/sources/{source_id}/toggle")
def toggle_source(
    source_id: int,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    source = db.query(DataSource).filter(DataSource.id == source_id).first()
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")

    source.enabled = not source.enabled
    db.commit()

    # Audit log
    audit = AuditLog(
        user_id=current_admin.id,
        action="TOGGLE_SOURCE",
        details=f"Toggled DataSource '{source.name}' (ID: {source_id}) to Enabled={source.enabled}"
    )
    db.add(audit)
    db.commit()

    return {"success": True, "name": source.name, "enabled": source.enabled}

@router.post("/trigger")
def trigger_public_ingestion(
    payload: TriggerIngestionRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Resolve source: by source_id or by source_type
    source = None
    if payload.source_id:
        source = db.query(DataSource).filter(DataSource.id == payload.source_id).first()
    elif payload.source_type:
        source = db.query(DataSource).filter(DataSource.source_type == payload.source_type).first()

    if not source:
        raise HTTPException(status_code=404, detail="Data source not found")

    if not source.enabled:
        raise HTTPException(status_code=400, detail=f"Source '{source.name}' is currently disabled by administrator")

    # Audit log
    audit = AuditLog(
        user_id=current_user.id,
        action="TRIGGER_INGESTION",
        details=f"Triggered ingestion for '{source.name}' with dataset name '{payload.dataset_name}'"
    )
    db.add(audit)
    db.commit()

    # Trigger background task based on source type
    background_tasks.add_task(
        run_collector_job,
        source.source_type,
        payload.dataset_name,
        payload.options,
        current_user.id
    )

    return {
        "success": True,
        "message": f"Data collection from '{source.name}' started in the background."
    }

# Collector registry - maps source_type to collector class
COLLECTOR_REGISTRY = {
    "WORLD_BANK": WorldBankCollector,
    "KAGGLE": KaggleCollector,
    "HUGGING_FACE": HuggingFaceCollector,
    "WHO": WHOCollector,
    "DATA_GOV": DataGovUSCollector,
    "WIKIMEDIA": WikipediaCollector,
    "UCI_ML": UCIMLCollector,
    "DATA_GOV_IN": DataGovINCollector,
    "NASA": NASACollector,
    "NOAA": NOAACollector,
}
# Sources that need a user-provided API key
KEY_REQUIRED_SOURCES = {"DATA_GOV_IN", "NASA", "NOAA", "KAGGLE"}

# Background thread runner
def run_collector_job(source_type: str, dataset_name: str, options: dict, user_id: int):
    from app.database.session import SessionLocal
    from app.api.settings import get_user_api_key
    db = SessionLocal()
    try:
        # Inject user's stored API key for key-required sources
        if source_type in KEY_REQUIRED_SOURCES and "api_key" not in options:
            stored_key = get_user_api_key(db, user_id, source_type)
            if stored_key:
                options["api_key"] = stored_key

        collector_class = COLLECTOR_REGISTRY.get(source_type)
        if collector_class:
            collector_class.collect(db, dataset_name, options, user_id)
        else:
            print(f"No collector class registered for type {source_type}")
    except Exception as e:
        print(f"Background Collector Ingestion Error for {source_type}: {e}")
    finally:
        db.close()
