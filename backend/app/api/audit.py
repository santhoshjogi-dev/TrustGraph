"""Audit log endpoints (Stage 5).

    GET /api/audit/events    query the append-only audit trail

Read-only: audit rows are written by the import pipeline, the matching
engine, the schema migration and the review service. Nothing here invents
events - the endpoint only exposes what the database actually contains.
"""

import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AuditEvent
from ..schemas import AuditEventOut, AuditListData, AuditListResponse

router = APIRouter(prefix="/api/audit", tags=["Audit"])


def _load_json(text: str | None, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:  # pragma: no cover - defensive branch
        return fallback


@router.get(
    "/events",
    response_model=AuditListResponse,
    summary="Query audit events (newest first) with optional filters",
)
def list_audit_events(
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    entity_type: str | None = Query(
        default=None,
        description="import_batch | match_run | match_candidate | unified_customer | schema_migration",
    ),
    action: str | None = Query(default=None, description="Exact action code, e.g. import_completed"),
    entity_id: str | None = Query(default=None, description="Exact entity identifier"),
    q: str | None = Query(
        default=None,
        description="Case-insensitive search in the event details JSON and actor name",
    ),
    session: Session = Depends(get_db),
) -> AuditListResponse:
    query = session.query(AuditEvent)
    if entity_type:
        query = query.filter(AuditEvent.entity_type == entity_type)
    if action:
        query = query.filter(AuditEvent.action == action)
    if entity_id:
        query = query.filter(AuditEvent.entity_id == entity_id)
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.filter(or_(AuditEvent.details.ilike(like), AuditEvent.actor.ilike(like)))

    query = query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
    total = query.count()
    events = query.offset(offset).limit(limit).all()

    return AuditListResponse(
        success=True,
        data=AuditListData(
            total=total,
            limit=limit,
            offset=offset,
            events=[
                AuditEventOut(
                    id=event.id,
                    entity_type=event.entity_type,
                    entity_id=event.entity_id,
                    action=event.action,
                    actor=event.actor,
                    details=_load_json(event.details, {}),
                    created_at=event.created_at,
                )
                for event in events
            ],
        ),
    )
