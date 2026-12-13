"""SQLAlchemy ORM models for TrustGraph.

Seven tables cover the complete product pipeline:

1. ImportBatch     - one uploaded file (one import run)
2. SourceRecord    - one raw row from that file: original values + normalized values
3. UnifiedCustomer - one deduplicated customer profile (written from Stage 4)
4. MatchCandidate  - one candidate link between a source record and a profile (Stage 3)
5. MatchEvidence   - per-field scoring evidence behind a candidate (Stage 3)
6. ReviewDecision  - human accept/reject decision for a candidate (Stage 4)
7. AuditEvent      - append-only audit trail

JSON-shaped values (original row data, error lists, batch metadata) are stored
as TEXT columns containing serialized JSON. This keeps the schema identical on
SQLite (prototype) and PostgreSQL (production target) - no engine-specific
JSON column types anywhere.

Raw values are never modified: original_data keeps exactly what the user
uploaded, and the normalized_* columns hold the cleaned values produced by
app/services/normalization.py.
"""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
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
    match_candidates: Mapped[list["MatchCandidate"]] = relationship(
        back_populates="source_record", cascade="all, delete-orphan"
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
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    match_candidates: Mapped[list["MatchCandidate"]] = relationship(
        back_populates="candidate_customer", cascade="all, delete-orphan"
    )


class MatchCandidate(Base):
    """One candidate link: a source record might be the same company as a profile."""

    __tablename__ = "match_candidates"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_record_id: Mapped[int] = mapped_column(ForeignKey("source_records.id"), index=True)
    candidate_customer_id: Mapped[int] = mapped_column(ForeignKey("unified_customers.id"), index=True)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    decision_status: Mapped[str] = mapped_column(String(20), default="pending")
    # decision_status: pending | auto_merged | review | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    source_record: Mapped["SourceRecord"] = relationship(back_populates="match_candidates")
    candidate_customer: Mapped["UnifiedCustomer"] = relationship(back_populates="match_candidates")
    evidence: Mapped[list["MatchEvidence"]] = relationship(
        back_populates="match_candidate", cascade="all, delete-orphan"
    )
    review_decision: Mapped[Optional["ReviewDecision"]] = relationship(
        back_populates="match_candidate", uselist=False, cascade="all, delete-orphan"
    )


class MatchEvidence(Base):
    """Per-field scoring evidence for one match candidate (explainability)."""

    __tablename__ = "match_evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_candidate_id: Mapped[int] = mapped_column(ForeignKey("match_candidates.id"), index=True)
    field_name: Mapped[str] = mapped_column(String(50))
    similarity_score: Mapped[float] = mapped_column(Float, default=0.0)
    weight: Mapped[float] = mapped_column(Float, default=0.0)
    contribution: Mapped[float] = mapped_column(Float, default=0.0)
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    match_candidate: Mapped["MatchCandidate"] = relationship(back_populates="evidence")


class ReviewDecision(Base):
    """Human decision on one match candidate (review queue, Stage 4)."""

    __tablename__ = "review_decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_candidate_id: Mapped[int] = mapped_column(ForeignKey("match_candidates.id"), index=True)
    decision: Mapped[str] = mapped_column(String(20))  # merged | not_same | needs_more_info
    reviewer: Mapped[str] = mapped_column(String(255))
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    match_candidate: Mapped["MatchCandidate"] = relationship(back_populates="review_decision")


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
