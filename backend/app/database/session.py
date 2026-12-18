import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql://postgres:postgres@db:5432/opendata_hub"
    JWT_SECRET: str = "super-secret-key-change-in-prod"
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_KEY: str = ""
    AI_PROVIDER: str = "mock"
    AI_API_KEY: str = ""
    AI_MODEL: str = "gemini-flash-lite-latest"  # overridable via env (older 2.5-flash is retired)
    MAX_UPLOAD_SIZE_MB: int = 100

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()

# Create SQLAlchemy engine.
# Force the psycopg2 driver explicitly: SQLAlchemy 2.1 changed the default DBAPI
# for the bare "postgresql://" URL from psycopg2 to psycopg (v3), which is not
# installed here. Pinning the driver keeps this working across SQLAlchemy versions.
_db_url = settings.DATABASE_URL
if _db_url.startswith("postgresql://"):
    _db_url = "postgresql+psycopg2://" + _db_url[len("postgresql://"):]

engine = create_engine(
    _db_url,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    # Make sure 'data' schema exists in PostgreSQL for dynamic dataset tables
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS data;"))
