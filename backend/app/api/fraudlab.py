from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db_session
from app.models.entities import FraudLabRun, new_id
from app.services.fraudlab import run_fraud_lab

router = APIRouter(prefix="/fraudlab", tags=["fraud-lab"])
DbSession = Annotated[Session, Depends(get_db_session)]


@router.post("/run")
def run_lab(session: DbSession) -> dict[str, Any]:
    result = run_fraud_lab()
    record = FraudLabRun(id=new_id(), created_at=datetime.now(UTC), result=result)
    session.add(record)
    session.commit()
    return {"run_id": record.id, "created_at": record.created_at.isoformat(), **result}


@router.get("/results")
def latest_results(session: DbSession) -> dict[str, Any]:
    record = session.scalar(
        select(FraudLabRun).order_by(FraudLabRun.created_at.desc(), FraudLabRun.id.desc()).limit(1)
    )
    if record is None:
        return {"has_results": False, "label": "Synthetic set"}
    return {
        "has_results": True,
        "run_id": record.id,
        "created_at": record.created_at.isoformat(),
        **record.result,
    }
