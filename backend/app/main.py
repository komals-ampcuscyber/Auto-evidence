"""GRACE Backend API entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.platform import router as platform_router
from app.api.dashboard_views import router as dashboard_views_router
from app.api.integrations import router as integrations_router
from app.api.routes import router
from app.api.scheduler import router as scheduler_router
from app.api.scf import router as scf_router
from app.config import get_settings
from app.db.session import init_db
from app.services.credentials.sanitizer import install_secret_log_filter


@asynccontextmanager
async def lifespan(app: FastAPI):
    install_secret_log_filter()
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="GRACE - Compliance Evidence Automation Platform",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(platform_router, prefix="/api/v1")
    app.include_router(router, prefix="/api/v1")
    app.include_router(dashboard_views_router, prefix="/api/v1")
    app.include_router(integrations_router, prefix="/api/v1")
    app.include_router(scheduler_router, prefix="/api/v1")
    app.include_router(scf_router, prefix="/api/v1")
    return app


app = create_app()
