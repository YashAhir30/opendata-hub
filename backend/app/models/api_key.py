import base64
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database.session import Base


class UserAPIKey(Base):
    __tablename__ = "user_api_keys"
    __table_args__ = (
        UniqueConstraint("user_id", "source_type", name="uq_user_source_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    source_type = Column(String(50), nullable=False)  # 'KAGGLE', 'DATA_GOV_IN', 'NASA', 'NOAA'
    api_key_encoded = Column(String(512), nullable=False)  # base64-encoded
    label = Column(String(100), nullable=True)  # user-friendly label
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="api_keys")

    def set_key(self, raw_key: str):
        """Encode and store the API key."""
        self.api_key_encoded = base64.b64encode(raw_key.encode("utf-8")).decode("utf-8")

    def get_key(self) -> str:
        """Decode and return the raw API key."""
        return base64.b64decode(self.api_key_encoded.encode("utf-8")).decode("utf-8")

    def get_masked_key(self) -> str:
        """Return a masked version for display (e.g., ****abcd)."""
        raw = self.get_key()
        if len(raw) <= 4:
            return "****"
        return "****" + raw[-4:]
