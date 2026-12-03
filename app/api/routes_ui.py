"""Interactive InvoiceShield Command Center web UI route."""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

router = APIRouter(tags=["ui"])
_TEMPLATES = Jinja2Templates(
    directory=str(Path(__file__).resolve().parent.parent / "templates")
)


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
@router.get("/ui", response_class=HTMLResponse, summary="Interactive InvoiceShield UI")
def render_dashboard(request: Request) -> HTMLResponse:
    """Serve the interactive InvoiceShield Command Center with VFX, SFX, and AI Copilot."""
    return _TEMPLATES.TemplateResponse(request, "dashboard.html", {})
