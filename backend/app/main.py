from fastapi import APIRouter, FastAPI

from app.core import health
from app.core.config import get_settings
from app.tenancy import scoping as _tenant_scoping  # noqa: F401

# Importing `scoping` above registers the tenant-isolation session events.


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    application.include_router(api)
    return application


app = create_app()
