from typing import Annotated

import redis
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def live() -> dict[str, str]:
    """Liveness: the process is up."""
    return {"status": "ok"}


@router.get("/ready")
def ready(session: Annotated[Session, Depends(get_session)]) -> dict[str, str]:
    """Readiness: the database answers, and Redis where it is used."""
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable"
        ) from exc
    answer = {"status": "ok", "database": "ok"}
    settings = get_settings()
    if settings.rate_limit_backend == "redis":
        # Sign-in limits and the worker's queue both need it.
        try:
            client = redis.Redis.from_url(settings.redis_url, socket_timeout=2)
            client.ping()
        except redis.RedisError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Redis unavailable"
            ) from exc
        answer["redis"] = "ok"
    return answer
