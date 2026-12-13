"""Unified customer profile builder and merge service (Stage 5).

This service turns accepted review decisions into unified customer profiles
("golden records") with full, per-field provenance. It is the only writer of
unified_customers / profile_members / profile_field_provenance rows.

Design rules:
- Deterministic: the same members always produce the same golden record.
- Traceable: every profile field carries provenance - which value was selected,
  from which record, why, and ALL original values seen (conflicts flagged,
  never silently resolved).
- Never destructive: superseded profiles keep all their rows with
  status="superseded" so history stays auditable; nothing is deleted.
- One merge = one transaction: the caller (app/services/review.py) commits
  the decision and every profile change together, or nothing at all.

Field selection policy (documented, in priority order):
1. The anchor record's value (the profile's first member) - "anchor record value".
2. Otherwise the most frequent normalized value across members - "most frequent".
3. Otherwise the only available value - "only available value".

A field is CONFLICTED when members disagree on the normalized value (more than
one distinct non-null value). The conflict is flagged with a note explaining it;
for tax_id the note also states that conflicting tax IDs block automatic merging.
"""

import json
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..models import (
    AuditEvent,
    ProfileFieldProvenance,
    ProfileMember,
    SourceRecord,
    UnifiedCustomer,
    utcnow,
)

# Canonical profile fields -> SourceRecord normalized column names.
PROFILE_FIELDS: dict[str, str] = {
    "company_name": "normalized_company_name",
    "address": "normalized_address",
    "phone": "normalized_phone",
    "tax_id": "normalized_tax_id",
    "email": "normalized_email",
    "domain": "normalized_domain",
}

# UnifiedCustomer columns that mirror the canonical fields.
_PROFILE_COLUMN_BY_FIELD = {
    "company_name": None,  # handled via canonical_name / normalized_name
    "address": "primary_address",
    "phone": "primary_phone",
    "tax_id": "primary_tax_id",
    "email": "primary_email",
    "domain": "primary_domain",
}


class ProfileError(Exception):
    """Raised when a merge request cannot be executed (mapped to 4xx by routers)."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


def _load_json(text: str | None, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:  # pragma: no cover - defensive branch
        return fallback


def original_field_value(record: SourceRecord, field_name: str) -> Optional[str]:
    """The human-readable original value of one canonical field on a record.

    Uses the import batch's stored column mapping (canonical field -> original
    column name) to read the raw value out of original_data. Falls back to the
    normalized value when no mapping or raw value exists.
    """
    original = _load_json(record.original_data, {})
    column = None
    if record.import_batch is not None:
        mapping = _load_json(record.import_batch.metadata_json, {}).get("column_mapping", {})
        mapped = mapping.get(field_name)
        if isinstance(mapped, str):
            column = mapped
    if column is not None:
        raw = original.get(column)
        if raw is not None and str(raw).strip():
            return str(raw)
    # Fallbacks: the canonical key itself, then the normalized value.
    raw = original.get(field_name)
    if raw is not None and str(raw).strip():
        return str(raw)
    normalized = getattr(record, PROFILE_FIELDS[field_name])
    return normalized


def profile_of_record(session: Session, record_id: int) -> Optional[UnifiedCustomer]:
    """The active profile a record belongs to, or None."""
    member = (
        session.query(ProfileMember)
        .join(UnifiedCustomer, ProfileMember.unified_customer_id == UnifiedCustomer.id)
        .filter(ProfileMember.source_record_id == record_id, UnifiedCustomer.status == "active")
        .first()
    )
    return member.unified_customer if member is not None else None


def member_records(session: Session, profile: UnifiedCustomer) -> list[SourceRecord]:
    """All source records of a profile, ordered by record id (stable).

    Deliberately a QUERY rather than profile.members navigation: it returns
    correct results for freshly created members that are still pending in the
    session as well as for committed rows.
    """
    return (
        session.query(SourceRecord)
        .join(ProfileMember, ProfileMember.source_record_id == SourceRecord.id)
        .filter(ProfileMember.unified_customer_id == profile.id)
        .order_by(SourceRecord.id)
        .all()
    )


# ----------------------------------------------------------------------
# Golden-record rebuild
# ----------------------------------------------------------------------
def _select_field_value(
    anchor_record_id: Optional[int],
    members: list[SourceRecord],
    field_name: str,
) -> dict[str, Any]:
    """Deterministic value selection for one profile field.

    Returns a dict with: selected_value (normalized), selected_record_id,
    selection_reason, all_values, is_conflicted, conflict_note.
    """
    column = PROFILE_FIELDS[field_name]
    entries: list[dict[str, Any]] = []
    for record in members:
        normalized = getattr(record, column)
        if normalized is None:
            continue
        entries.append(
            {
                "record_id": record.id,
                "identifier": record.source_record_identifier,
                "value": original_field_value(record, field_name),
                "normalized": normalized,
            }
        )

    result: dict[str, Any] = {
        "selected_value": None,
        "selected_record_id": None,
        "selection_reason": None,
        "all_values": entries,
        "is_conflicted": False,
        "conflict_note": None,
    }
    if not entries:
        return result

    distinct = {entry["normalized"] for entry in entries}
    result["is_conflicted"] = len(distinct) > 1
    if result["is_conflicted"]:
        note = (
            f"{len(distinct)} distinct value(s) across {len(entries)} record(s); "
            "the profile keeps one value and the full list below."
        )
        if field_name == "tax_id":
            note += " Conflicting tax IDs block automatic merging in the matching engine."
        result["conflict_note"] = note

    anchor_entry = next(
        (entry for entry in entries if entry["record_id"] == anchor_record_id), None
    )
    if anchor_entry is not None:
        result["selected_value"] = anchor_entry["normalized"]
        result["selected_record_id"] = anchor_entry["record_id"]
        result["selection_reason"] = "anchor record value"
        return result

    if len(entries) == 1:
        result["selected_value"] = entries[0]["normalized"]
        result["selected_record_id"] = entries[0]["record_id"]
        result["selection_reason"] = "only available value"
        return result

    # Most frequent normalized value; ties resolved by earliest record id.
    counts: dict[str, int] = {}
    first_seen: dict[str, int] = {}
    for entry in entries:
        counts[entry["normalized"]] = counts.get(entry["normalized"], 0) + 1
        first_seen.setdefault(entry["normalized"], entry["record_id"])
    best_value = sorted(counts.items(), key=lambda item: (-item[1], first_seen[item[0]]))[0][0]
    winner = next(entry for entry in entries if entry["normalized"] == best_value)
    result["selected_value"] = winner["normalized"]
    result["selected_record_id"] = winner["record_id"]
    result["selection_reason"] = (
        f"most frequent value ({counts[best_value]} of {len(entries)} records)"
    )
    return result


def rebuild_profile_fields(session: Session, profile: UnifiedCustomer) -> None:
    """Recompute the golden record columns and provenance rows from members.

    Deletes the profile's existing provenance rows and rebuilds them from the
    CURRENT member list, so provenance is always consistent with membership.
    The profile row itself and its members are never deleted here.
    """
    # Membership changes (new members, moved members) may still be pending in
    # the session; flush them so the member query below sees them within the
    # same transaction.
    session.flush()
    members = member_records(session, profile)
    if not members:  # pragma: no cover - defensive branch, callers prevent this
        return

    anchor_record_id = profile.anchor_record_id
    if anchor_record_id not in {record.id for record in members}:
        # The anchor record is not (or no longer) a member: fall back to the
        # lowest record id so selection stays deterministic.
        anchor_record_id = members[0].id

    # Reuse existing provenance rows in place (update values) instead of
    # delete + re-insert: SQLAlchemy executes INSERTs before DELETEs within
    # one flush, so clearing and re-appending rows for the same
    # (profile, field) unique key would violate uq_profile_field_provenance.
    existing_rows = {row.field_name: row for row in profile.field_provenance}

    for field_name in PROFILE_FIELDS:
        selection = _select_field_value(anchor_record_id, members, field_name)
        row = existing_rows.get(field_name)
        if row is None:
            row = ProfileFieldProvenance(
                unified_customer_id=profile.id,
                field_name=field_name,
                created_at=utcnow(),
            )
            profile.field_provenance.append(row)
        row.selected_value = selection["selected_value"]
        row.selected_record_id = selection["selected_record_id"]
        row.selection_reason = selection["selection_reason"]
        row.all_values_json = json.dumps(selection["all_values"], ensure_ascii=False)
        row.is_conflicted = bool(selection["is_conflicted"])
        row.conflict_note = selection["conflict_note"]
        if field_name == "company_name":
            if selection["selected_value"] is not None:
                profile.normalized_name = selection["selected_value"]
                selected_entry = next(
                    (
                        entry
                        for entry in selection["all_values"]
                        if entry["record_id"] == selection["selected_record_id"]
                    ),
                    None,
                )
                profile.canonical_name = (
                    selected_entry["value"] or selection["selected_value"]
                )
        else:
            column = _PROFILE_COLUMN_BY_FIELD[field_name]
            setattr(profile, column, selection["selected_value"])

    # Defensive cleanup: provenance rows for fields that are no longer
    # canonical (should not exist, but never leave orphans behind).
    canonical_fields = set(PROFILE_FIELDS)
    for field_name, row in existing_rows.items():
        if field_name not in canonical_fields:
            session.delete(row)

    profile.updated_at = utcnow()
    session.add(profile)


def _audit_profile_event(
    profile: UnifiedCustomer,
    action: str,
    actor: str,
    details: dict[str, Any],
) -> AuditEvent:
    return AuditEvent(
        entity_type="unified_customer",
        entity_id=str(profile.id),
        action=action,
        actor=actor,
        details=json.dumps(details, ensure_ascii=False, default=str),
        created_at=utcnow(),
    )


# ----------------------------------------------------------------------
# Merge operations (called by the review service for "merged" decisions)
# ----------------------------------------------------------------------
def merge_records_into_profile(
    session: Session,
    record_a: SourceRecord,
    record_b: SourceRecord,
    reviewer: str,
    candidate_id: int,
) -> tuple[UnifiedCustomer, str]:
    """Merge two records into (possibly an existing) unified profile.

    Cases (in order):
    - neither record has a profile      -> new profile with A as anchor ("profile_created")
    - exactly one has a profile         -> the other joins it ("record_merged")
    - both in the same profile          -> no structural change ("already_merged")
    - two different profiles            -> profiles merged, older one survives,
      the other is marked superseded ("profiles_merged")

    Returns (profile, action). Writes its own audit events; the caller commits.
    """
    profile_a = profile_of_record(session, record_a.id)
    profile_b = profile_of_record(session, record_b.id)

    if profile_a is None and profile_b is None:
        profile = UnifiedCustomer(
            canonical_name=original_field_value(record_a, "company_name")
            or record_a.normalized_company_name
            or record_a.source_record_identifier,
            normalized_name=record_a.normalized_company_name or record_a.source_record_identifier,
            anchor_record_id=record_a.id,
            status="active",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        session.add(profile)
        session.flush()  # assign profile.id before adding members
        session.add(
            ProfileMember(
                unified_customer=profile,  # relationship assignment keeps
                source_record_id=record_a.id,  # profile.members in sync
                link_type="anchor",
                added_by=reviewer,
                created_at=utcnow(),
            )
        )
        session.add(
            ProfileMember(
                unified_customer=profile,
                source_record_id=record_b.id,
                link_type="approved",
                added_by=reviewer,
                created_at=utcnow(),
            )
        )
        rebuild_profile_fields(session, profile)
        session.add(
            _audit_profile_event(
                profile,
                "profile_created",
                reviewer,
                {
                    "candidate_id": candidate_id,
                    "anchor_record_id": record_a.id,
                    "member_record_ids": [record_a.id, record_b.id],
                },
            )
        )
        return profile, "profile_created"

    if profile_a is not None and profile_b is None:
        session.add(
            ProfileMember(
                unified_customer=profile_a,
                source_record_id=record_b.id,
                link_type="approved",
                added_by=reviewer,
                created_at=utcnow(),
            )
        )
        rebuild_profile_fields(session, profile_a)
        session.add(
            _audit_profile_event(
                profile_a,
                "record_merged",
                reviewer,
                {
                    "candidate_id": candidate_id,
                    "joined_record_id": record_b.id,
                    "member_record_ids": [
                        member.source_record_id for member in profile_a.members
                    ],
                },
            )
        )
        return profile_a, "record_merged"

    if profile_b is not None and profile_a is None:
        session.add(
            ProfileMember(
                unified_customer=profile_b,
                source_record_id=record_a.id,
                link_type="approved",
                added_by=reviewer,
                created_at=utcnow(),
            )
        )
        rebuild_profile_fields(session, profile_b)
        session.add(
            _audit_profile_event(
                profile_b,
                "record_merged",
                reviewer,
                {
                    "candidate_id": candidate_id,
                    "joined_record_id": record_a.id,
                    "member_record_ids": [
                        member.source_record_id for member in profile_b.members
                    ],
                },
            )
        )
        return profile_b, "record_merged"

    if profile_a.id == profile_b.id:
        session.add(
            _audit_profile_event(
                profile_a,
                "already_merged",
                reviewer,
                {
                    "candidate_id": candidate_id,
                    "member_record_ids": [
                        member.source_record_id for member in profile_a.members
                    ],
                },
            )
        )
        return profile_a, "already_merged"

    # Two different profiles: the older profile (lower id) survives, the
    # newer one is marked superseded - never deleted.
    survivor, absorbed = sorted((profile_a, profile_b), key=lambda profile: profile.id)
    for member in list(absorbed.members):
        member.unified_customer = survivor  # relationship assignment moves the member
        session.add(member)
    absorbed.status = "superseded"
    absorbed.updated_at = utcnow()
    session.add(absorbed)
    rebuild_profile_fields(session, survivor)
    session.add(
        _audit_profile_event(
            survivor,
            "profiles_merged",
            reviewer,
            {
                "candidate_id": candidate_id,
                "absorbed_profile_id": absorbed.id,
                "absorbed_profile_name": absorbed.canonical_name,
                "member_record_ids": [
                    member.source_record_id for member in survivor.members
                ],
            },
        )
    )
    session.add(
        _audit_profile_event(
            absorbed,
            "profile_superseded",
            reviewer,
            {
                "candidate_id": candidate_id,
                "survivor_profile_id": survivor.id,
            },
        )
    )
    return survivor, "profiles_merged"
