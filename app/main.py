"""FastAPI application entrypoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes_ai import router as ai_router
from app.api.routes_audit import router as audit_router
from app.api.routes_auth import router as auth_router
from app.api.routes_confirm import router as confirm_router
from app.api.routes_demo import router as demo_router
from app.api.routes_documents import router as documents_router
from app.api.routes_fraudlab import router as fraudlab_router
from app.api.routes_health import router as health_router
from app.api.routes_invoices import router as invoices_router
from app.api.routes_registry import router as registry_router
from app.api.routes_ui import router as ui_router
from app.core.config import get_settings
from app.core.database import init_db
from app.core.errors import register_exception_handlers
from app.core.rate_limit import RateLimitMiddleware


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize local database tables and storage directory on startup."""
    settings = get_settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    yield


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "InvoiceShield backend prototype: invoice financing with cross-lender "
            "double-financing prevention and tamper-evident hybrid audit trail."
        ),
        lifespan=lifespan,
    )
    register_exception_handlers(application)
    application.add_middleware(RateLimitMiddleware)
    application.include_router(ui_router)
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(invoices_router)
    application.include_router(confirm_router)
    application.include_router(registry_router)
    application.include_router(audit_router)
    application.include_router(documents_router)
    application.include_router(fraudlab_router)
    application.include_router(ai_router)
    application.include_router(demo_router)
    return application


app = create_app()
