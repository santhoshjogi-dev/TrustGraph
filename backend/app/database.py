"""SQLAlchemy engine, session factory and declarative base.

The whole application talks to the database only through this module, so
switching from SQLite to PostgreSQL later is a configuration change in
config.py (DATABASE_URL), not a code rewrite.

Schema migrations (Stage 3 and Stage 4)
---------------------------------------
SQLAlchemy's create_all() creates MISSING tables but never alters existing
ones. Later stages add columns and indexes, so init_db() runs a small,
idempotent migration after create_all() that keeps development databases
from earlier stages working without a manual reset:

Stage 3: adds missing match_candidates columns and creates the unique pair
         index uq_match_candidates_pair (prevents duplicate candidate pairs).

Stage 4: adds unified_customers.anchor_record_id / .status and enforces three
         one-row-per-X guarantees with unique indexes:

             uq_review_decisions_candidate  (one decision per candidate)
             uq_profile_members_record      (one profile per source record)
             uq_profile_field_provenance    (one provenance row per field)

Duplicate decisions are NEVER silently deleted or overwritten (Stage 4
safeguard 2): before creating uq_review_decisions_candidate, the migration
inspects the existing rows. If duplicates are found, the index creation is
SKIPPED, every duplicate row is reported in an audit event and in the
startup log, and the documented safe resolution is
scripts/resolve_duplicate_decisions.py, which archives (never silently
deletes) all but the earliest decision per candidate and creates the index
in ONE atomic transaction (all-or-nothing rollback on any failure). A
restart after a resolved run is optional (init_db will find no duplicates).

On a fresh database every column and index already exists (created by
create_all), so the migration detects nothing to do and every step is a
no-op.
"""
import json
import logging
import sqlite3
from datetime import datetime, timezone

from sqlalchemy import create_engine, event, insert, select, text
from sqlalchemy import func
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

logger = logging.getLogger("trustgraph.database")

# check_same_thread=False is required for SQLite because FastAPI may call
# the ORM from different threads. When moving to PostgreSQL later, remove
# the connect_args entry (it is SQLite-specific).
#
# SQLite concurrency hardening (prototype-safe, no schema change):
# - busy_timeout makes a write wait for a competing writer instead of failing
#   immediately with "database is locked" (the dashboard endpoint, matching
#   runs and review decisions can overlap under real usage).
# - journal_mode WAL lets readers proceed while a write transaction is open.
# Both are no-ops for non-SQLite DATABASE_URLs and idempotent per connection.
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)

_SQLITE_BUSY_TIMEOUT_MS = 5000


@event.listens_for(engine, "connect")
def _configure_sqlite(dbapi_connection, _record) -> None:
    """Apply SQLite pragmas on every new connection (skipped for other engines)."""
    if DATABASE_URL.startswith("sqlite") and isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute(f"PRAGMA busy_timeout = {_SQLITE_BUSY_TIMEOUT_MS}")
            cursor.execute("PRAGMA journal_mode = WAL")
        finally:
            cursor.close()

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """Declarative base class for every ORM model."""


def get_db():
    """FastAPI dependency that yields one database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def utcnow() -> datetime:
    """Naive UTC timestamp (consistent behaviour on SQLite and PostgreSQL)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ----------------------------------------------------------------------
# Stage 3 migration data
# ----------------------------------------------------------------------
# Columns added to match_candidates in Stage 3. (column name, column DDL)
_STAGE3_MATCH_CANDIDATE_COLUMNS: list[tuple[str, str]] = [
    ("candidate_record_id", "INTEGER REFERENCES source_records (id)"),
    ("pair_key", "VARCHAR(64)"),
    ("band", "VARCHAR(20)"),
    ("recommended_action", "VARCHAR(30)"),
    ("missing_fields", "TEXT"),
    ("conflicting_fields", "TEXT"),
    ("safety_flags", "TEXT"),
    ("explanation", "TEXT"),
    ("last_run_id", "INTEGER REFERENCES match_runs (id)"),
    ("updated_at", "DATETIME"),
]

# Unique index that guarantees one row per canonical record pair
# (record A = lower id, record B = higher id), no matter how many
# times matching is re-run.
_PAIR_UNIQUE_INDEX = "uq_match_candidates_pair"

# ----------------------------------------------------------------------
# Stage 4 migration data
# ----------------------------------------------------------------------
# Columns added to unified_customers in Stage 4. (column name, column DDL)
_STAGE4_UNIFIED_CUSTOMER_COLUMNS: list[tuple[str, str]] = [
    ("anchor_record_id", "INTEGER REFERENCES source_records (id)"),
    # NOT NULL matches the ORM model (Mapped[str] -> NOT NULL) so migrated
    # databases have exactly the same shape as fresh create_all() databases.
    # SQLite allows ADD COLUMN ... NOT NULL when a non-NULL DEFAULT is given;
    # existing rows are backfilled with 'active'.
    ("status", "VARCHAR(20) NOT NULL DEFAULT 'active'"),
]

# One review decision per candidate. Created ONLY after the existing rows
# have been inspected for duplicates (see _find_duplicate_review_decisions).
_REVIEW_DECISION_UNIQUE_INDEX = "uq_review_decisions_candidate"

# Plain (non-unique) indexes the ORM model declares via index=True. create_all
# makes them on fresh databases; the statements below add them to databases
# whose unified_customers table predates Stage 4, so both shapes stay identical.
_STAGE4_UNIFIED_CUSTOMER_INDEXES: list[tuple[str, str]] = [
    ("ix_unified_customers_status", "unified_customers (status)"),
    ("ix_unified_customers_anchor_record_id", "unified_customers (anchor_record_id)"),
]

# One profile per source record / one provenance row per (profile, field).
# Both tables are new in Stage 4 (create_all makes them with their indexes),
# but the IF NOT EXISTS statements below also cover exotic pre-existing
# databases, keeping the guarantee engine-agnostic.
_PROFILE_MEMBER_UNIQUE_INDEX = (
    "uq_profile_members_record",
    "profile_members (source_record_id)",
)
_PROVENANCE_UNIQUE_INDEX = (
    "uq_profile_field_provenance",
    "profile_field_provenance (unified_customer_id, field_name)",
)


def _existing_columns(connection, table_name: str) -> set[str]:
    """Column names of a table (empty set if the table does not exist)."""
    from sqlalchemy import inspect

    inspector = inspect(connection)
    if table_name not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def _table_exists(connection, table_name: str) -> bool:
    from sqlalchemy import inspect

    return table_name in inspect(connection).get_table_names()


def _index_exists(connection, table_name: str, index_name: str) -> bool:
    from sqlalchemy import inspect

    inspector = inspect(connection)
    if table_name not in inspector.get_table_names():
        return False
    return any(index["name"] == index_name for index in inspector.get_indexes(table_name))


# ----------------------------------------------------------------------
# Stage 3 migration
# ----------------------------------------------------------------------
def _ensure_matching_schema(connection) -> list[str]:
    """Idempotent Stage 3 migration: add missing columns + unique pair index.

    Called by init_db() AFTER Base.metadata.create_all(), so the match_runs
    table referenced by the added foreign keys always exists by this point.
    """
    notes: list[str] = []
    columns = _existing_columns(connection, "match_candidates")
    if columns:  # table exists (create_all made it or a Stage 2 DB has it)
        for column_name, column_ddl in _STAGE3_MATCH_CANDIDATE_COLUMNS:
            if column_name not in columns:
                connection.execute(
                    text(f"ALTER TABLE match_candidates ADD COLUMN {column_name} {column_ddl}")
                )
                notes.append(f"match_candidates: added column {column_name}")
    if not _index_exists(connection, "match_candidates", _PAIR_UNIQUE_INDEX):
        connection.execute(
            text(
                f"CREATE UNIQUE INDEX {_PAIR_UNIQUE_INDEX} "
                "ON match_candidates (source_record_id, candidate_record_id)"
            )
        )
        notes.append(f"match_candidates: created unique index {_PAIR_UNIQUE_INDEX}")
    else:
        notes.append(f"match_candidates: unique index {_PAIR_UNIQUE_INDEX} already present")
    return notes


# ----------------------------------------------------------------------
# Stage 4 migration
# ----------------------------------------------------------------------
def _find_duplicate_review_decisions(connection) -> list[dict]:
    """Review-decision rows that violate the one-decision-per-candidate rule.

    Read-only inspection. The rows are NEVER modified here - the caller
    reports them and skips the unique index instead (Stage 4 safeguard 2).
    """
    from .models import ReviewDecision

    if not _table_exists(connection, "review_decisions"):
        return []

    duplicate_ids = [
        row[0]
        for row in connection.execute(
            select(ReviewDecision.match_candidate_id)
            .group_by(ReviewDecision.match_candidate_id)
            .having(func.count(ReviewDecision.id) > 1)
        )
    ]
    if not duplicate_ids:
        return []

    # NOTE: against a plain Connection this returns core Row objects (not
    # ORM entities), so the rows are read via row._mapping, which works in
    # every execution context.
    rows = connection.execute(
        select(ReviewDecision)
        .where(ReviewDecision.match_candidate_id.in_(duplicate_ids))
        .order_by(ReviewDecision.match_candidate_id, ReviewDecision.id)
    ).all()

    duplicates: list[dict] = []
    for row in rows:
        mapping = row._mapping
        created = mapping["created_at"]
        duplicates.append(
            {
                "decision_id": mapping["id"],
                "match_candidate_id": mapping["match_candidate_id"],
                "decision": mapping["decision"],
                "reviewer": mapping["reviewer"],
                "reason": mapping["reason"],
                "created_at": created.isoformat() if hasattr(created, "isoformat") else str(created),
            }
        )
    return duplicates


def _ensure_stage4_schema(connection) -> list[str]:
    """Idempotent Stage 4 migration. Returns human-readable notes.

    Guarantees (all additive - existing rows are never modified or deleted):
    1. unified_customers gains anchor_record_id and status (existing rows
       get status='active' via the column DEFAULT).
    2. uq_review_decisions_candidate is created ONLY IF the existing
       decisions contain no duplicates. Duplicates are reported (audit event
       + notes + log warning) and preserved untouched; the documented
       resolution is scripts/resolve_duplicate_decisions.py.
    3. The profile-membership and provenance unique indexes are ensured.
    """
    from .models import AuditEvent, utcnow

    notes: list[str] = []

    # 1. Additive unified_customers columns (no-op on fresh databases).
    columns = _existing_columns(connection, "unified_customers")
    if columns:
        for column_name, column_ddl in _STAGE4_UNIFIED_CUSTOMER_COLUMNS:
            if column_name not in columns:
                connection.execute(
                    text(f"ALTER TABLE unified_customers ADD COLUMN {column_name} {column_ddl}")
                )
                notes.append(f"unified_customers: added column {column_name}")

        # 1b. Plain indexes matching the ORM model's index=True declarations
        # (no-op on fresh databases, where create_all already made them).
        for index_name, index_ddl in _STAGE4_UNIFIED_CUSTOMER_INDEXES:
            connection.execute(text(f"CREATE INDEX IF NOT EXISTS {index_name} ON {index_ddl}"))
            notes.append(f"unified_customers: index {index_name} ensured")

    # 2. One decision per candidate - inspect BEFORE creating the index.
    duplicates = _find_duplicate_review_decisions(connection)
    if duplicates:
        resolution = (
            "Run scripts/resolve_duplicate_decisions.py (backend directory) to review "
            "and archive the duplicates (the earliest decision per candidate is kept, "
            "all others are copied to review_decisions_archived, and the unique index "
            "is created - all in ONE atomic transaction that rolls back completely "
            "on any failure)."
        )
        # Durable report in the append-only audit trail (never silent).
        if _table_exists(connection, "audit_events"):
            connection.execute(
                insert(AuditEvent).values(
                    entity_type="schema_migration",
                    entity_id="review_decisions",
                    action="duplicate_review_decisions_detected",
                    actor="system:migration",
                    details=json.dumps(
                        {
                            "duplicate_rows": duplicates,
                            "index_skipped": _REVIEW_DECISION_UNIQUE_INDEX,
                            "resolution": resolution,
                        },
                        ensure_ascii=False,
                    ),
                    created_at=utcnow(),
                )
            )
        notes.append(
            f"SKIPPED unique index {_REVIEW_DECISION_UNIQUE_INDEX}: {len(duplicates)} "
            f"duplicate review-decision row(s) detected ({len({d['match_candidate_id'] for d in duplicates})} "
            f"candidate(s) affected); existing rows preserved untouched. {resolution}"
        )
    else:
        connection.execute(
            text(
                f"CREATE UNIQUE INDEX IF NOT EXISTS {_REVIEW_DECISION_UNIQUE_INDEX} "
                "ON review_decisions (match_candidate_id)"
            )
        )
        notes.append(f"review_decisions: unique index {_REVIEW_DECISION_UNIQUE_INDEX} ensured")

    # 3. Profile guarantees (no-op when create_all already made them).
    for index_name, index_ddl in (_PROFILE_MEMBER_UNIQUE_INDEX, _PROVENANCE_UNIQUE_INDEX):
        table_name = index_ddl.split(" (")[0]
        if _table_exists(connection, table_name):
            connection.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} ON {index_ddl}"))
            notes.append(f"{table_name}: unique index {index_name} ensured")

    return notes


def init_db() -> None:
    """Create all tables on application startup, then apply the idempotent
    Stage 3 + Stage 4 migrations for databases created before those stages.

    Models are imported inside the function so that importing database.py
    alone never fails, even before models.py defines any tables (Stage 1).
    """
    from . import models  # noqa: F401  (import registers model classes)

    Base.metadata.create_all(bind=engine)

    with engine.begin() as connection:
        notes = _ensure_matching_schema(connection) + _ensure_stage4_schema(connection)

    for note in notes:
        if note.startswith("SKIPPED"):
            logger.warning("schema migration: %s", note)
        else:
            logger.info("schema migration: %s", note)
