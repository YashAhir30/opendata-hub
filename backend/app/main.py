from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.database.session import SessionLocal
from app.database.seeding import seed_db
from app.api import auth, datasets, uploads, analytics, visualizations, ai, exports, ingestion, settings

app = FastAPI(
    title="OpenData Hub API",
    description="Backend REST API for AI-Based Public Data Analytics Platform",
    version="1.0"
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Startup DB initialization & seeding
@app.on_event("startup")
def startup_db_setup():
    db = SessionLocal()
    try:
        print("Initializing database tables and seeding defaults...")
        seed_db(db)
        print("Database initialization complete.")
    except Exception as e:
        print(f"Error during database initialization: {e}")
    finally:
        db.close()

# Mount API Routers
app.include_router(auth.router)
app.include_router(datasets.router)
app.include_router(uploads.router)
app.include_router(analytics.router)
app.include_router(visualizations.router)
app.include_router(ai.router)
app.include_router(exports.router)
app.include_router(ingestion.router)
app.include_router(settings.router)

@app.get("/")
def read_root():
    return {
        "success": True,
        "message": "Welcome to OpenData Hub API! Access API docs at /docs"
    }
