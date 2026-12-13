"""Unified customer profile endpoints (Stage 5, Customer 360).

    GET /api/profiles               list unified customers (active by default)
    GET /api/profiles/{id}          full profile: fields, members, provenance, history

Read-only: profiles are created and changed exclusively through accepted
review decisions (app/services/review.py -> app/services/profiles.py).
"""

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import (
    AuditEvent,
    ProfileFieldProvenance,
    ProfileMember,
    SourceRecord,
    UnifiedCustomer,
)
from ..schemas import (
    AuditEventOut,
    ProfileDetailData,
    ProfileListItem,
    ProfileListData,
    ProfileListResponse,
    ProfileDetailResponse,
    ProfileMemberOut,
    ProvenanceItemOut,
    ProvenanceValueItem,
)
from ..services.profiles import original_field_value, PROFILE_FIELDS

router = APIRouter(prefix="/api/profiles", tags=["Profiles"])


def _load_json(text: str | None, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:  # pragma: no cover - defensive branch
        return fallback


@router.get(
    "",
    response_model=ProfileListResponse,
    summary="List unified customer profiles (newest activity first)",
)
def list_profiles(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: str = Query(
        default="active",
        description="active (default) | superseded | all",
    ),
    q: str | None = Query(default=None, description="Search in profile names"),
    session: Session = Depends(get_db),
) -> ProfileListResponse:
    query = session.query(UnifiedCustomer).options(joinedload(UnifiedCustomer.members))
    if status != "all":
        query = query.filter(UnifiedCustomer.status == status)
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.filter(
            or_(
                UnifiedCustomer.canonical_name.ilike(like),
                UnifiedCustomer.normalized_name.ilike(like),
            )
        )
    query = query.order_by(
        UnifiedCustomer.updated_at.desc(), UnifiedCustomer.id.desc()
    )

    total = query.count()
    profiles = query.offset(offset).limit(limit).all()

    items = []
    for profile in profiles:
        anchor_identifier = None
        if profile.anchor_record_id is not None:
            anchor = (
                session.query(SourceRecord)
                .filter(SourceRecord.id == profile.anchor_record_id)
                .first()
            )
            anchor_identifier = anchor.source_record_identifier if anchor else None
        items.append(
            ProfileListItem(
                id=profile.id,
                canonical_name=profile.canonical_name,
                status=profile.status,
                member_count=len(profile.members),
                anchor_identifier=anchor_identifier,
                created_at=profile.created_at,
                updated_at=profile.updated_at,
            )
        )

    return ProfileListResponse(
        success=True,
        data=ProfileListData(total=total, limit=limit, offset=offset, profiles=items),
    )


@router.get(
    "/{profile_id}",
    response_model=ProfileDetailResponse,
    summary="One unified profile: fields, contributing records, provenance, history",
    responses={404: {"model": dict, "description": "Unknown profile id"}},
)
def get_profile(
    profile_id: int,
    session: Session = Depends(get_db),
) -> ProfileDetailResponse:
    profile = (
        session.query(UnifiedCustomer)
        .options(
            joinedload(UnifiedCustomer.members).joinedload(ProfileMember.source_record),
            joinedload(UnifiedCustomer.field_provenance).joinedload(
                ProfileFieldProvenance.selected_record
            ),
        )
        .filter(UnifiedCustomer.id == profile_id)
        .first()
    )
    if profile is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "NOT_FOUND",
                "message": f"No unified customer profile found with id {profile_id}.",
                "details": {"profile_id": profile_id},
            },
        )

    members_out: list[ProfileMemberOut] = []
    for member in sorted(profile.members, key=lambda member: member.source_record_id):
        record = member.source_record
        members_out.append(
            ProfileMemberOut(
                record_id=record.id,
                source_record_identifier=record.source_record_identifier,
                batch_identifier=(
                    record.import_batch.batch_identifier if record.import_batch else None
                ),
                link_type=member.link_type,
                added_by=member.added_by,
                joined_at=member.created_at,
                company_name=record.normalized_company_name,
                original_data=_load_json(record.original_data, {}),
            )
        )

    provenance_out = []
    provenance_rows = sorted(
        profile.field_provenance,
        key=lambda row: list(PROFILE_FIELDS).index(row.field_name)
        if row.field_name in PROFILE_FIELDS
        else 99,
    )
    for row in provenance_rows:
        selected_identifier = None
        if row.selected_record_id is not None:
            selected = (
                session.query(SourceRecord)
                .filter(SourceRecord.id == row.selected_record_id)
                .first()
            )
            selected_identifier = selected.source_record_identifier if selected else None
        all_values = [
            ProvenanceValueItem(
                record_id=entry.get("record_id", 0),
                identifier=entry.get("identifier"),
                value=entry.get("value"),
                normalized=entry.get("normalized"),
            )
            for entry in _load_json(row.all_values_json, [])
            if isinstance(entry, dict)
        ]
        provenance_out.append(
            ProvenanceItemOut(
                field_name=row.field_name,
                selected_value=row.selected_value,
                selected_record_id=row.selected_record_id,
                selected_identifier=selected_identifier,
                selection_reason=row.selection_reason,
                all_values=all_values,
                is_conflicted=bool(row.is_conflicted),
                conflict_note=row.conflict_note,
            )
        )

    history_rows = (
        session.query(AuditEvent)
        .filter(
            AuditEvent.entity_type == "unified_customer",
            AuditEvent.entity_id == str(profile.id),
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(20)
        .all()
    )
    history = [
        AuditEventOut(
            id=event.id,
            entity_type=event.entity_type,
            entity_id=event.entity_id,
            action=event.action,
            actor=event.actor,
            details=_load_json(event.details, {}),
            created_at=event.created_at,
        )
        for event in history_rows
    ]

    # Display values: the canonical (original) form of every selected field.
    display: dict[str, str | None] = {}
    for row in provenance_rows:
        if row.selected_record_id is None or row.selected_value is None:
            display[row.field_name] = None
            continue
        selected = (
            session.query(SourceRecord)
            .filter(SourceRecord.id == row.selected_record_id)
            .first()
        )
        display[row.field_name] = (
            original_field_value(selected, row.field_name)
            if selected is not None
            else row.selected_value
        )

    return ProfileDetailResponse(
        success=True,
        data=ProfileDetailData(
            id=profile.id,
            canonical_name=profile.canonical_name,
            status=profile.status,
            anchor_record_id=profile.anchor_record_id,
            company_name=display.get("company_name") or profile.canonical_name,
            address=display.get("address"),
            phone=display.get("phone"),
            tax_id=display.get("tax_id"),
            email=display.get("email"),
            domain=display.get("domain"),
            members=members_out,
            provenance=provenance_out,
            history=history,
            created_at=profile.created_at,
            updated_at=profile.updated_at,
        ),
    )

