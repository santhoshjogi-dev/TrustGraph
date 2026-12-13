"""Read-only application configuration endpoint (Stage 5).

    GET /api/config    the matching weights, thresholds and limits in effect

This endpoint only EXPOSES configuration values; nothing here can change
them. The Settings page renders these values as read-only facts.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import (
    ALLOWED_UPLOAD_EXTENSIONS,
    AUTO_MERGE_THRESHOLD,
    API_TITLE,
    API_VERSION,
    DATABASE_URL,
    MATCH_WEIGHTS,
    MAX_UPLOAD_SIZE_MB,
    REVIEW_THRESHOLD,
)
from ..database import engine, get_db
from ..schemas import ConfigData, ConfigResponse
from ..services.matching import MAX_BLOCK_SIZE, NAME_PREFIX_LENGTH
from ..services.review import VALID_DECISIONS

router = APIRouter(prefix="/api/config", tags=["Configuration"])


@router.get(
    "",
    response_model=ConfigResponse,
    summary="Read-only configuration: weights, thresholds, upload limits",
)
def get_config(session: Session = Depends(get_db)) -> ConfigResponse:
    del session  # endpoint is read-only over configuration constants

    database_engine = DATABASE_URL.split(":", 1)[0] if ":" in DATABASE_URL else "unknown"
    # Confirm the database is actually reachable (renders as a status pill).
    database_connected = True
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:  # pragma: no cover - defensive branch
        database_connected = False

    data = ConfigData(
        api_title=API_TITLE,
        api_version=API_VERSION,
        database_engine=database_engine if database_connected else f"{database_engine} (unreachable)",
        match_weights=dict(MATCH_WEIGHTS),
        thresholds={"auto_merge": AUTO_MERGE_THRESHOLD, "review": REVIEW_THRESHOLD},
        max_upload_size_mb=MAX_UPLOAD_SIZE_MB,
        allowed_upload_extensions=sorted(ALLOWED_UPLOAD_EXTENSIONS),
        max_block_size=MAX_BLOCK_SIZE,
        name_prefix_length=NAME_PREFIX_LENGTH,
        decision_values=list(VALID_DECISIONS),
    )
    return ConfigResponse(
        success=True,
        message="Configuration values are read-only in this release.",
        data=data,
    )
