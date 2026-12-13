"""SQLAlchemy ORM models for TrustGraph.

Ten tables cover the complete product pipeline:

1. ImportBatch     - one uploaded file (one import run)
2. SourceRecord    - one raw row from that file: original values + normalized values
3. UnifiedCustomer - one deduplicated customer profile (written from Stage 4)
4. MatchCandidate  - one candidate link between two source records (Stage 3);
                     from Stage 4 onwards also used for record-to-profile links
5. MatchEvidence   - per-field scoring evidence behind a candidate (Stage 3)
6. MatchRun        - one execution of the matching engine (Stage 3)
7. ReviewDecision  - human accept/reject decision for a candidate (Stage 4)
8. AuditEvent      - append-only audit trail
9. ProfileMember   - membership of a source record in a profile (Stage 4)
10. ProfileFieldProvenance - per-field value selection + provenance (Stage 4)

JSON-shaped values (original row data, error lists, batch metadata, run
statistics) are stored as TEXT columns containing serialized JSON. This keeps
the schema identical on SQLite (prototype) and PostgreSQL (production target)
- no engine-specific JSON column types anywhere.

Raw values are never modified: original_data keeps exactly what the user
uploaded, and the normalized_* columns hold the cleaned values produced by
app/services/normalization.py.

Stage 3 note on MatchCandidate
------------------------------
In Stage 3 the matching engine compares SOURCE RECORDS with each other, so a
candidate stores a canonical pair (source_record_id = record A = the lower id,
candidate_record_id = record B = the higher id). candidate_customer_id stays
nullable and is only filled from Stage 4, when candidates are linked to
UnifiedCustomer profiles. Uniqueness of a pair is enforced by the
uq_match_candidates_pair unique index, created by database.init_db() on every
database (fresh or migrated) - see database.py.
"""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    """Naive UTC timestamp (consistent behaviour on SQLite and PostgreSQL)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ImportBatch(Base):
    """One uploaded file = one import run."""

    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_identifier: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(10))  # "csv" | "json"
    source_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    total_records: Mapped[int] = mapped_column(default=0)
    successful_records: Mapped[int] = mapped_column(default=0)
    failed_records: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(20), default="processing")  # processing | completed | failed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    records: Mapped[list["SourceRecord"]] = relationship(
        back_populates="import_batch", cascade="all, delete-orphan"
    )


class SourceRecord(Base):
    """One raw row from an uploaded file, kept verbatim plus normalized values."""

    __tablename__ = "source_records"
    __table_args__ = (
        UniqueConstraint(
            "import_batch_id",
            "source_record_identifier",
            name="uq_source_record_identifier_per_batch",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"), index=True)
    source_record_identifier: Mapped[str] = mapped_column(String(128), index=True)
    original_data: Mapped[str] = mapped_column(Text)  # raw row, serialized JSON
    normalized_company_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    normalized_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    normalized_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    normalized_tax_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    normalized_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    normalized_domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    validation_status: Mapped[str] = mapped_column(String(20), default="valid")  # valid | failed
    validation_errors: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON list of strings
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    import_batch: Mapped["ImportBatch"] = relationship(back_populates="records")
    # Candidates where this record is record A (the lower id of the pair).
    # foreign_keys is explicit because MatchCandidate has two foreign keys
    # pointing at source_records (as record A and as record B).
    match_candidates: Mapped[list["MatchCandidate"]] = relationship(
        back_populates="source_record",
        cascade="all, delete-orphan",
        foreign_keys="MatchCandidate.source_record_id",
    )
    # Candidates where this record is record B (the higher id of the pair).
    candidate_matches: Mapped[list["MatchCandidate"]] = relationship(
        back_populates="candidate_record",
        cascade="all, delete-orphan",
        foreign_keys="MatchCandidate.candidate_record_id",
    )


class UnifiedCustomer(Base):
    """One deduplicated customer profile (the 'golden record')."""

    __tablename__ = "unified_customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    canonical_name: Mapped[str] = mapped_column(String(255))
    normalized_name: Mapped[str] = mapped_column(String(255), index=True)
    primary_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    primary_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    primary_tax_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    primary_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    primary_domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # Stage 4: the profile's anchor record (its first member; the anchor's
    # values are the defaults when building the golden record).
    anchor_record_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("source_records.id"), nullable=True, index=True
    )
    # Stage 4 lifecycle: active | superseded. Superseded profiles are never
    # deleted - they remain retrievable for audit and history purposes.
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    match_candidates: Mapped[list["MatchCandidate"]] = relationship(
        back_populates="candidate_customer", cascade="all, delete-orphan"
    )
    # Stage 4: profile membership and per-field provenance. One profile row
    # per source record / per field is enforced by database-level unique
    # indexes declared on the ProfileMember / ProfileFieldProvenance models.
    members: Mapped[list["ProfileMember"]] = relationship(
        back_populates="unified_customer", cascade="all, delete-orphan"
    )
    field_provenance: Mapped[list["ProfileFieldProvenance"]] = relationship(
        back_populates="unified_customer", cascade="all, delete-orphan"
    )


class MatchRun(Base):
    """One execution of the matching engine (Stage 3).

    A run row records exactly what happened: how many records were compared,
    how many pairs blocking produced, how the confidence bands were
    distributed, how many safety rules fired and what the upsert did with
    existing candidates (created / refreshed / preserved). Re-running matching
    never deletes candidates; see app/services/matching.py for the policy.
    """

    __tablename__ = "match_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_identifier: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="completed")  # completed | failed
    records_compared: Mapped[int] = mapped_column(default=0)
    blocking_keys: Mapped[int] = mapped_column(default=0)
    pairs_evaluated: Mapped[int] = mapped_column(default=0)
    auto_match_count: Mapped[int] = mapped_column(default=0)
    review_count: Mapped[int] = mapped_column(default=0)
    keep_separate_count: Mapped[int] = mapped_column(default=0)
    safety_block_count: Mapped[int] = mapped_column(default=0)
    candidates_created: Mapped[int] = mapped_column(default=0)
    candidates_refreshed: Mapped[int] = mapped_column(default=0)
    candidates_preserved: Mapped[int] = mapped_column(default=0)
    weights_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    thresholds_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    batch_identifiers_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int] = mapped_column(default=0)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class MatchCandidate(Base):
    """One candidate link produced by the matching engine.

    Stage 3: record-to-record pairs (source_record_id = A, candidate_record_id = B).
    Stage 4: review decisions and record-to-profile links (candidate_customer_id).
    """

    __tablename__ = "match_candidates"
    __table_args__ = (
        # One row per canonical record pair, across repeated matching runs.
        # Declared here so create_all() builds it on every fresh database;
        # database.init_db() additionally creates it on databases migrated
        # from Stage 2 (CREATE UNIQUE INDEX IF NOT EXISTS).
        Index(
            "uq_match_candidates_pair",
            "source_record_id",
            "candidate_record_id",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Record A of the canonical pair (always the lower source_records.id).
    source_record_id: Mapped[int] = mapped_column(ForeignKey("source_records.id"), index=True)
    # Record B of the canonical pair (always the higher source_records.id).
    # Nullable only for Stage 4 record-to-profile candidates.
    candidate_record_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("source_records.id"), nullable=True, index=True
    )
    # Filled from Stage 4 when a candidate is linked to a unified profile.
    candidate_customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("unified_customers.id"), nullable=True, index=True
    )
    # Canonical pair key "A:B" - protects against duplicate candidates across
    # repeated runs. Uniqueness is enforced by the uq_match_candidates_pair
    # unique index created in database.init_db().
    pair_key: Mapped[Optional[str]] = mapped_column(String(64), index=True)

    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    # Confidence band assigned by the engine: auto_match | review | keep_separate.
    # Pairs in the keep_separate band are counted but not stored (they are not
    # candidates for anything), so stored rows carry auto_match or review.
    band: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    # What the engine recommends: auto_merge | human_review | keep_separate.
    recommended_action: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    decision_status: Mapped[str] = mapped_column(String(20), default="pending")
    # decision_status: pending | auto_merged | review | rejected
    # Stage 3 stores every candidate as "pending"; actual merging happens in
    # Stage 4 when a human confirms auto-merge candidates or resolves reviews.

    # Explainability snapshots (serialized JSON lists).
    missing_fields: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    conflicting_fields: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    safety_flags: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Human-readable, multi-line explanation of the score and the decision.
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    last_run_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("match_runs.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    last_run: Mapped[Optional["MatchRun"]] = relationship()

    source_record: Mapped["SourceRecord"] = relationship(
        back_populates="match_candidates",
        foreign_keys="MatchCandidate.source_record_id",
    )
    candidate_record: Mapped[Optional["SourceRecord"]] = relationship(
        back_populates="candidate_matches",
        foreign_keys="MatchCandidate.candidate_record_id",
    )
    candidate_customer: Mapped[Optional["UnifiedCustomer"]] = relationship(
        back_populates="match_candidates"
    )
    evidence: Mapped[list["MatchEvidence"]] = relationship(
        back_populates="match_candidate", cascade="all, delete-orphan"
    )
    review_decision: Mapped[Optional["ReviewDecision"]] = relationship(
        back_populates="match_candidate", uselist=False, cascade="all, delete-orphan"
    )


class MatchEvidence(Base):
    """Per-field scoring evidence for one match candidate (explainability).

    One row per SCORED field (present on both sides of the pair). Fields that
    are missing on either side are never scored and never stored as evidence -
    they are listed on the candidate's missing_fields snapshot instead, because
    a missing value must never look like a match.
    """

    __tablename__ = "match_evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_candidate_id: Mapped[int] = mapped_column(ForeignKey("match_candidates.id"), index=True)
    field_name: Mapped[str] = mapped_column(String(50))
    similarity_score: Mapped[float] = mapped_column(Float, default=0.0)
    weight: Mapped[float] = mapped_column(Float, default=0.0)
    contribution: Mapped[float] = mapped_column(Float, default=0.0)
    # How the similarity was computed: "exact_match" | "token_sort_ratio".
    method: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    match_candidate: Mapped["MatchCandidate"] = relationship(back_populates="evidence")


class ReviewDecision(Base):
    """Human decision on one match candidate (review queue, Stage 4)."""

    __tablename__ = "review_decisions"
    __table_args__ = (
        # Database-level guarantee: ONE decision per match candidate, on every
        # database (fresh via create_all; migrated via database.init_db()'s
        # CREATE UNIQUE INDEX IF NOT EXISTS). Two contradictory decisions for
        # the same pair can never coexist; duplicate legacy rows are resolved
        # explicitly with scripts/resolve_duplicate_decisions.py, never
        # silently deleted.
        UniqueConstraint("match_candidate_id", name="uq_review_decisions_candidate"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    match_candidate_id: Mapped[int] = mapped_column(ForeignKey("match_candidates.id"), index=True)
    decision: Mapped[str] = mapped_column(String(20))  # merged | not_same | needs_more_info
    reviewer: Mapped[str] = mapped_column(String(255))
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    match_candidate: Mapped["MatchCandidate"] = relationship(back_populates="review_decision")


class ProfileMember(Base):
    """Membership of one source record in one unified customer profile (Stage 4).

    The database-level unique index uq_profile_members_record guarantees that
    a source record belongs to AT MOST ONE profile at any time, on every
    database (fresh via create_all; migrated via database.init_db()'s
    CREATE UNIQUE INDEX IF NOT EXISTS).
    """

    __tablename__ = "profile_members"
    __table_args__ = (
        UniqueConstraint("source_record_id", name="uq_profile_members_record"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    unified_customer_id: Mapped[int] = mapped_column(
        ForeignKey("unified_customers.id"), index=True
    )
    source_record_id: Mapped[int] = mapped_column(ForeignKey("source_records.id"), index=True)
    # How the record joined the profile: anchor | auto_merged | approved | manual.
    link_type: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    # Who added the record: "system:auto_merge", or the reviewer name for
    # approved links. Kept for the audit trail.
    added_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    unified_customer: Mapped["UnifiedCustomer"] = relationship(back_populates="members")
    # Plain many-to-one, deliberately WITHOUT a backref on SourceRecord:
    # SourceRecord already carries two relationships towards MatchCandidate
    # (explicit foreign_keys), and one-directional navigation from a member
    # to its record is all the profile builder needs. Keeping SourceRecord
    # untouched preserves Stage 1-3 behavior exactly.
    source_record: Mapped["SourceRecord"] = relationship()


class ProfileFieldProvenance(Base):
    """Per-field provenance for one unified customer profile (Stage 4).

    One row per (profile, field): which value was selected for the golden
    record, from which source record, WHY it was selected, and ALL original
    values seen for that field (all_values_json, serialized JSON list of
    {record_id, value} objects) - so every profile value can be traced back
    to the records it came from. is_conflicted / conflict_note flag fields
    where the profile's records disagreed (for example different tax IDs);
    the conflict is flagged and kept, never silently resolved or deleted.
    The database-level unique index uq_profile_field_provenance enforces
    exactly one row per (profile, field) on every database.
    """

    __tablename__ = "profile_field_provenance"
    __table_args__ = (
        UniqueConstraint(
            "unified_customer_id", "field_name", name="uq_profile_field_provenance"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    unified_customer_id: Mapped[int] = mapped_column(
        ForeignKey("unified_customers.id"), index=True
    )
    # Canonical field name: company_name | address | phone | tax_id | email | website.
    field_name: Mapped[str] = mapped_column(String(100))
    # The value selected for the golden record (the normalized form stored on
    # the profile).
    selected_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # The record the selected value came from. Nullable only while the field
    # has no value yet; set whenever a value is selected.
    selected_record_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("source_records.id"), nullable=True, index=True
    )
    # Why this value was selected: "anchor record value", "most frequent",
    # "reviewer choice", ...
    selection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # ALL original values seen for this field across the profile's records
    # (serialized JSON list of {record_id, value} objects).
    all_values_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # True when the profile's records disagreed on this field.
    is_conflicted: Mapped[bool] = mapped_column(Boolean, default=False)
    conflict_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    unified_customer: Mapped["UnifiedCustomer"] = relationship(
        back_populates="field_provenance"
    )
    # Plain many-to-one without a backref on SourceRecord (same reasoning as
    # ProfileMember.source_record above).
    selected_record: Mapped[Optional["SourceRecord"]] = relationship()


class AuditEvent(Base):
    """Append-only audit trail: who did what to which entity, and when."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(50), index=True)
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(50))
    actor: Mapped[str] = mapped_column(String(255), default="system")
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # serialized JSON
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
