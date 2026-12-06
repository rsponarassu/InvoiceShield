import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker

from app.api.audit import router as audit_router
from app.api.confirmations import router as confirmations_router
from app.api.demo import router as demo_router
from app.api.finance import router as finance_router
from app.api.fraudlab import router as fraudlab_router
from app.api.health import router as health_router
from app.api.invoices import router as invoices_router
from app.core.config import get_settings
from app.core.database import get_engine, init_database
from app.services.audit import anchor_pending


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_database()

    async def batch_loop() -> None:
        while True:
            await asyncio.sleep(settings.audit_batch_interval_seconds)
            factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
            with factory() as session:
                if anchor_pending(session) is not None:
                    session.commit()

    task = asyncio.create_task(batch_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)

origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
if origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=origins != ["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(health_router, prefix="/api")
app.include_router(audit_router, prefix="/api")
app.include_router(demo_router, prefix="/api")
app.include_router(invoices_router, prefix="/api")
app.include_router(confirmations_router, prefix="/api")
app.include_router(finance_router, prefix="/api")
app.include_router(fraudlab_router, prefix="/api")


def _resolve_frontend_dist() -> Path | None:
    if settings.frontend_dist_dir is not None:
        candidate = settings.frontend_dist_dir
    else:
        candidate = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (candidate / "index.html").is_file():
        return candidate
    return None


_frontend_dist = _resolve_frontend_dist()
if _frontend_dist is not None:
    if (_frontend_dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=_frontend_dist / "assets"), name="assets")
    if (_frontend_dist / "media").is_dir():
        app.mount("/media", StaticFiles(directory=_frontend_dist / "media"), name="media")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        dist_root = _frontend_dist.resolve()
        candidate = (dist_root / full_path).resolve()
        if full_path and str(candidate).startswith(str(dist_root)) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(dist_root / "index.html")
