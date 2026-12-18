from sqlalchemy.orm import Session
from sqlalchemy import text
from app.database.session import Base, engine, init_db
from app.models.user import User, Role
from app.models.other import DataSource
from app.models.api_key import UserAPIKey
import bcrypt

def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def seed_db(db: Session):
    # 1. Create schemas and all tables
    init_db()
    Base.metadata.create_all(bind=engine)

    # 2. Seed Roles
    roles = [
        {"id": 1, "name": "ADMIN", "description": "Administrator with full system control"},
        {"id": 2, "name": "REGISTERED", "description": "Registered user with upload and analysis capabilities"},
        {"id": 3, "name": "GUEST", "description": "Guest user with view-only public access"}
    ]
    for r in roles:
        existing_role = db.query(Role).filter(Role.id == r["id"]).first()
        if not existing_role:
            role_obj = Role(id=r["id"], name=r["name"], description=r["description"])
            db.add(role_obj)
    db.commit()

    # 3. Seed Default Admin User
    admin_email = "admin@opendatahub.ai"
    existing_admin = db.query(User).filter(User.email == admin_email).first()
    if not existing_admin:
        admin_user = User(
            name="Platform Admin",
            email=admin_email,
            password_hash=get_password_hash("admin123"),
            role_id=1,  # ADMIN
            is_active=True
        )
        db.add(admin_user)
        db.commit()

    # 4. Seed Data Sources (10 verified public sources)
    sources = [
        {"name": "World Bank", "source_type": "WORLD_BANK", "website_url": "https://data.worldbank.org", "api_url": "https://api.worldbank.org/v2", "description": "Global development indicators, financial data, and economic research."},
        {"name": "Kaggle", "source_type": "KAGGLE", "website_url": "https://www.kaggle.com", "api_url": "https://www.kaggle.com/api/v1", "description": "Data science platform featuring user-contributed and official public datasets."},
        {"name": "Hugging Face", "source_type": "HUGGING_FACE", "website_url": "https://huggingface.co/datasets", "api_url": "https://datasets-server.huggingface.co", "description": "Machine learning datasets repo covering text, audio, and visual data."},
        {"name": "Data.gov", "source_type": "DATA_GOV", "website_url": "https://www.data.gov", "api_url": "https://catalog.data.gov/api/3/action", "description": "The home of the U.S. Government's open data."},
        {"name": "Data.gov.in", "source_type": "DATA_GOV_IN", "website_url": "https://data.gov.in", "api_url": "https://api.data.gov.in", "description": "Open government data portal of India."},
        {"name": "Wikimedia", "source_type": "WIKIMEDIA", "website_url": "https://dumps.wikimedia.org", "api_url": "https://en.wikipedia.org/api/rest_v1", "description": "Wikipedia dumps and structural knowledge data."},
        {"name": "WHO", "source_type": "WHO", "website_url": "https://www.who.int/data", "api_url": "https://ghoapi.azureedge.net/api", "description": "World Health Organization datasets and health statistics."},
        {"name": "UCI Machine Learning Repository", "source_type": "UCI_ML", "website_url": "https://archive.ics.uci.edu", "api_url": "https://archive.ics.uci.edu/api", "description": "Standard repository for machine learning datasets."},
        {"name": "NASA", "source_type": "NASA", "website_url": "https://api.nasa.gov", "api_url": "https://api.nasa.gov", "description": "NASA open data APIs for astronomy, Earth science, Mars rovers, and space weather."},
        {"name": "NOAA", "source_type": "NOAA", "website_url": "https://www.ncei.noaa.gov", "api_url": "https://www.ncei.noaa.gov/cdo-web/api/v2", "description": "NOAA Climate Data Online — historical weather observations and climate statistics."}
    ]
    for s in sources:
        existing_src = db.query(DataSource).filter(DataSource.name == s["name"]).first()
        if not existing_src:
            src_obj = DataSource(
                name=s["name"],
                source_type=s["source_type"],
                website_url=s["website_url"],
                api_url=s.get("api_url"),
                authentication_required=s["source_type"] in ["KAGGLE", "DATA_GOV_IN", "NASA", "NOAA"],
                enabled=True,
                description=s["description"]
            )
            db.add(src_obj)
    db.commit()
