from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from app.database.session import get_db
from app.models.user import User
from app.models.api_key import UserAPIKey
from app.security.auth import get_current_user

router = APIRouter(prefix="/api/settings", tags=["settings"])


class APIKeyCreate(BaseModel):
    source_type: str
    api_key: str
    label: Optional[str] = None


class APIKeyResponse(BaseModel):
    id: int
    source_type: str
    masked_key: str
    label: Optional[str]

    class Config:
        from_attributes = True


@router.get("/api-keys", response_model=List[APIKeyResponse])
def list_user_api_keys(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """List all API keys for the current user (masked)."""
    keys = db.query(UserAPIKey).filter(UserAPIKey.user_id == current_user.id).all()
    return [
        APIKeyResponse(
            id=k.id,
            source_type=k.source_type,
            masked_key=k.get_masked_key(),
            label=k.label
        )
        for k in keys
    ]


@router.post("/api-keys", response_model=APIKeyResponse)
def save_api_key(
    payload: APIKeyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Save or update an API key for a specific source."""
    valid_sources = ["KAGGLE", "DATA_GOV_IN", "NASA", "NOAA", "HUGGING_FACE"]
    if payload.source_type not in valid_sources:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid source_type. Must be one of: {', '.join(valid_sources)}"
        )

    # Check if key already exists for this user+source
    existing = db.query(UserAPIKey).filter(
        UserAPIKey.user_id == current_user.id,
        UserAPIKey.source_type == payload.source_type
    ).first()

    if existing:
        existing.set_key(payload.api_key)
        existing.label = payload.label or existing.label
        db.commit()
        db.refresh(existing)
        return APIKeyResponse(
            id=existing.id,
            source_type=existing.source_type,
            masked_key=existing.get_masked_key(),
            label=existing.label
        )
    else:
        new_key = UserAPIKey(
            user_id=current_user.id,
            source_type=payload.source_type,
            label=payload.label or payload.source_type
        )
        new_key.set_key(payload.api_key)
        db.add(new_key)
        db.commit()
        db.refresh(new_key)
        return APIKeyResponse(
            id=new_key.id,
            source_type=new_key.source_type,
            masked_key=new_key.get_masked_key(),
            label=new_key.label
        )


@router.delete("/api-keys/{source_type}")
def delete_api_key(
    source_type: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Remove a stored API key."""
    existing = db.query(UserAPIKey).filter(
        UserAPIKey.user_id == current_user.id,
        UserAPIKey.source_type == source_type
    ).first()

    if not existing:
        raise HTTPException(status_code=404, detail="API key not found for this source.")

    db.delete(existing)
    db.commit()
    return {"success": True, "message": f"API key for {source_type} removed."}


def get_user_api_key(db: Session, user_id: int, source_type: str) -> Optional[str]:
    """Utility: retrieve the raw API key for a given user and source. Used by collectors."""
    key_record = db.query(UserAPIKey).filter(
        UserAPIKey.user_id == user_id,
        UserAPIKey.source_type == source_type
    ).first()
    if key_record:
        return key_record.get_key()
    return None
