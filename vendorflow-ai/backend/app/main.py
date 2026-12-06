from pathlib import Path
from contextlib import asynccontextmanager
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.db.database import Base, engine
from sqlalchemy.orm import Session
from app.db import models  # noqa: F401 - register ORM models
from app.db.migrations import migrate_supplier_profiles
from app.services.authentication import initialize_bootstrap_admin
from app.api.routes import router

Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
alembic_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
command.upgrade(alembic_config, "head")
Base.metadata.create_all(bind=engine)
migrate_supplier_profiles()


@asynccontextmanager
async def lifespan(_: FastAPI):
    with Session(engine) as session:
        initialize_bootstrap_admin(session)
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Human-approved AI-assisted procurement workflow MVP",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(router, prefix=settings.api_v1_prefix)


@app.get("/")
def root():
    return {"name": settings.app_name, "docs": "/docs", "health": f"{settings.api_v1_prefix}/health"}
