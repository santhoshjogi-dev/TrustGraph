"""Stage 4 Part 1 tests: models and database migration.

Covers:
1. Fresh-database shape: new tables, unique indexes, ORM defaults, cascades.
2. Database-level guarantees (unique indexes actually enforced):
   - one profile per source record,
   - one provenance row per (profile, field),
   - one review decision per candidate.
3. Simulated Stage 3 database upgrade: additive columns, data preservation,
   duplicate-decision inspection (report + skip + audit event + documented
   resolution, never silent deletion), and successful index creation after
   an explicit resolution.
4. init_db() idempotence.
5. scripts/resolve_duplicate_decisions.py end-to-end, run as a REAL
   subprocess against a simulated Stage 3 database (report mode is
   read-only, --archive resolves duplicates and creates the index, and a
   database without the table is reported instead of crashing).

Every company, reviewer and identifier here is fictional/synthetic.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.database import (
    Base,
    _ensure_stage4_schema,
    _find_duplicate_review_decisions,
    init_db,
)
from app.models import (
    AuditEvent,
    ImportBatch,
    MatchCandidate,
    ProfileFieldProvenance,
    ProfileMember,
    ReviewDecision,
    SourceRecord,
    UnifiedCustomer,
)

_BATCH_SEQ = iter(range(1, 10_000))


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _make_batch(session) -> ImportBatch:
    batch = ImportBatch(
        batch_identifier=f"IMP-S4P1{next(_BATCH_SEQ):05d}",
        filename="stage4_part1.csv",
        file_type="csv",
        status="completed",
    )
    session.add(batch)
    session.flush()
    return batch


def _make_record(session, identifier: str) -> SourceRecord:
    record = SourceRecord(
        import_batch_id=_make_batch(session).id,
        source_record_identifier=identifier,
        original_data=json.dumps({"company_name": identifier}),
        validation_status="valid",
    )
    session.add(record)
    session.flush()
    return record


def _make_candidate(session) -> MatchCandidate:
    record_a = _make_record(session, f"S4P1-A-{next(_BATCH_SEQ):05d}")
    record_b = _make_record(session, f"S4P1-B-{next(_BATCH_SEQ):05d}")
    candidate = MatchCandidate(
        source_record_id=record_a.id,
        candidate_record_id=record_b.id,
        pair_key=f"{record_a.id}:{record_b.id}",
        confidence_score=0.92,
        band="auto_match",
        recommended_action="auto_merge",
    )
    session.add(candidate)
    session.flush()
    return candidate


def _make_customer(session, name: str) -> UnifiedCustomer:
    customer = UnifiedCustomer(canonical_name=name, normalized_name=name.lower())
    session.add(customer)
    session.flush()
    return customer


# ----------------------------------------------------------------------
# 1. Fresh database shape
# ----------------------------------------------------------------------
class TestFreshDatabaseShape:
    def test_stage4_tables_exist(self, db_session):
        inspector = inspect(db_session.connection())
        tables = set(inspector.get_table_names())
        assert {"profile_members", "profile_field_provenance", "unified_customers"} <= tables

    def test_stage4_unique_indexes_exist(self, db_session):
        inspector = inspect(db_session.connection())

        def index_names(table: str) -> set[str]:
            return {index["name"] for index in inspector.get_indexes(table)}

        # The models declare the three unique guarantees as UniqueConstraint
        # objects, so a fresh create_all() database enforces them as unique
        # CONSTRAINTS (init_db additionally creates them as unique INDEXES on
        # migrated databases). Either reflection counts as the guarantee.
        def unique_guarantee_names(table: str) -> set[str]:
            constraints = {
                constraint["name"] for constraint in inspector.get_unique_constraints(table)
            }
            return constraints | index_names(table)

        assert "uq_profile_members_record" in unique_guarantee_names("profile_members")
        assert "uq_profile_field_provenance" in unique_guarantee_names(
            "profile_field_provenance"
        )
        assert "uq_review_decisions_candidate" in unique_guarantee_names("review_decisions")
        # Plain indexes declared via index=True on the ORM model.
        assert {"ix_unified_customers_status", "ix_unified_customers_anchor_record_id"} <= (
            index_names("unified_customers")
        )

    def test_unified_customer_defaults_to_active(self, db_session):
        customer = _make_customer(db_session, "Nimbus Supplies")
        assert customer.status == "active"
        assert customer.anchor_record_id is None

    def test_provenance_defaults(self, db_session):
        record = _make_record(db_session, "S4P1-PROV-1")
        customer = _make_customer(db_session, "Halcyon Labs")
        provenance = ProfileFieldProvenance(
            unified_customer_id=customer.id,
            field_name="company_name",
            selected_value="Halcyon Labs",
            selected_record_id=record.id,
            selection_reason="anchor record value",
            all_values_json="[]",
        )
        db_session.add(provenance)
        db_session.flush()
        assert provenance.is_conflicted is False
        assert provenance.conflict_note is None

    def test_relationships_roundtrip_and_cascade(self, db_session):
        customer = _make_customer(db_session, "Acme Industrial")
        record = _make_record(db_session, "S4P1-CASCADE-1")
        member = ProfileMember(
            unified_customer_id=customer.id,
            source_record_id=record.id,
            link_type="anchor",
            added_by="tester",
        )
        provenance = ProfileFieldProvenance(
            unified_customer_id=customer.id,
            field_name="phone",
            selected_value="+91 98765 43210",
            selected_record_id=record.id,
            selection_reason="anchor record value",
            all_values_json="[]",
        )
        customer.members.append(member)
        customer.field_provenance.append(provenance)
        db_session.flush()

        assert customer.members[0].source_record.source_record_identifier == "S4P1-CASCADE-1"
        assert customer.field_provenance[0].selected_record.source_record_identifier == (
            "S4P1-CASCADE-1"
        )

        db_session.delete(customer)
        db_session.flush()
        assert db_session.query(ProfileMember).count() == 0
        assert db_session.query(ProfileFieldProvenance).count() == 0


# ----------------------------------------------------------------------
# 2. Database-level guarantees
# ----------------------------------------------------------------------
class TestDatabaseLevelGuarantees:
    def test_record_can_join_only_one_profile(self, db_session):
        record = _make_record(db_session, "S4P1-UNIQ-1")
        customer_a = _make_customer(db_session, "Company A")
        customer_b = _make_customer(db_session, "Company B")

        db_session.add(
            ProfileMember(
                unified_customer_id=customer_a.id,
                source_record_id=record.id,
                link_type="anchor",
            )
        )
        db_session.commit()  # commit the valid membership before the negative test

        with pytest.raises(IntegrityError):
            db_session.add(
                ProfileMember(
                    unified_customer_id=customer_b.id,
                    source_record_id=record.id,  # same record, second profile
                    link_type="approved",
                )
            )
            db_session.flush()
        db_session.rollback()
        assert db_session.query(ProfileMember).count() == 1

    def test_one_provenance_row_per_field(self, db_session):
        customer = _make_customer(db_session, "Zenith Metals")
        first = ProfileFieldProvenance(
            unified_customer_id=customer.id,
            field_name="tax_id",
            selected_value="29AACZM1234P1Z9",
            selection_reason="anchor record value",
            all_values_json="[]",
        )
        db_session.add(first)
        db_session.commit()  # commit the valid row before the negative test

        with pytest.raises(IntegrityError):
            db_session.add(
                ProfileFieldProvenance(
                    unified_customer_id=customer.id,  # same profile
                    field_name="tax_id",  # same field
                    selected_value="29AACZN7777P1ZB",
                    selection_reason="another value",
                    all_values_json="[]",
                )
            )
            db_session.flush()
        db_session.rollback()
        assert db_session.query(ProfileFieldProvenance).count() == 1

    def test_one_review_decision_per_candidate(self, db_session):
        candidate = _make_candidate(db_session)
        db_session.add(
            ReviewDecision(
                match_candidate_id=candidate.id,
                decision="merged",
                reviewer="priya.sharma",
                reason="Confirmed same customer",
            )
        )
        db_session.commit()  # commit the valid decision before the negative test

        with pytest.raises(IntegrityError):
            db_session.add(
                ReviewDecision(
                    match_candidate_id=candidate.id,  # same candidate again
                    decision="not_same",
                    reviewer="rahul.verma",
                    reason="Contradictory second decision",
                )
            )
            db_session.flush()
        db_session.rollback()
        assert db_session.query(ReviewDecision).count() == 1


# ----------------------------------------------------------------------
# 3. Simulated Stage 3 database upgrade
# ----------------------------------------------------------------------
_OLD_UNIFIED_CUSTOMERS_DDL = """
CREATE TABLE unified_customers (
    id INTEGER PRIMARY KEY,
    canonical_name VARCHAR(255) NOT NULL,
    normalized_name VARCHAR(255) NOT NULL,
    primary_address TEXT,
    primary_phone VARCHAR(50),
    primary_tax_id VARCHAR(64),
    primary_email VARCHAR(255),
    primary_domain VARCHAR(255),
    created_at DATETIME,
    updated_at DATETIME
)
"""

_OLD_REVIEW_DECISIONS_DDL = """
CREATE TABLE review_decisions (
    id INTEGER PRIMARY KEY,
    match_candidate_id INTEGER,
    decision VARCHAR(20),
    reviewer VARCHAR(255),
    reason TEXT,
    created_at DATETIME
)
"""


def _build_stage3_database(tmp_path: Path, duplicate_decision_rows: int):
    """Create a database that looks like it came from Stage 3:
    old-shape unified_customers and review_decisions (no Stage 4 columns,
    no unique decision index), plus optionally duplicate decision rows.
    """
    engine = create_engine(f"sqlite:///{Path(tmp_path) / 'stage3-simulated.db'}")
    with engine.begin() as connection:
        connection.execute(text(_OLD_UNIFIED_CUSTOMERS_DDL))
        connection.execute(text(_OLD_REVIEW_DECISIONS_DDL))
        connection.execute(
            text(
                "INSERT INTO unified_customers "
                "(id, canonical_name, normalized_name, created_at) "
                "VALUES (1, 'Acme Industrial', 'acme industrial', '2026-01-01 00:00:00')"
            )
        )
        for row_index in range(duplicate_decision_rows):
            connection.execute(
                text(
                    "INSERT INTO review_decisions "
                    "(id, match_candidate_id, decision, reviewer, reason, created_at) "
                    "VALUES (:id, 77, :decision, :reviewer, 'legacy reason', '2026-01-01 00:00:00')"
                ),
                {
                    "id": row_index + 1,
                    "decision": "merged" if row_index == 0 else "not_same",
                    "reviewer": "priya.sharma" if row_index == 0 else "rahul.verma",
                },
            )
    # Add every table the old database is missing (Stage 4 tables, audit
    # events, ...). Existing old-shape tables are left untouched by
    # create_all - exactly like upgrading a real Stage 3 database.
    Base.metadata.create_all(bind=engine)
    return engine


class TestStage3DatabaseUpgrade:
    def test_upgrade_adds_columns_and_preserves_data(self, tmp_path):
        engine = _build_stage3_database(tmp_path, duplicate_decision_rows=0)
        with engine.begin() as connection:
            notes = _ensure_stage4_schema(connection)

        inspector = inspect(engine)
        column_names = {column["name"] for column in inspector.get_columns("unified_customers")}
        assert {"anchor_record_id", "status"} <= column_names
        assert any("added column status" in note for note in notes)
        assert any("added column anchor_record_id" in note for note in notes)

        with engine.connect() as connection:
            legacy = connection.execute(
                text("SELECT canonical_name, status FROM unified_customers WHERE id = 1")
            ).one()
        assert legacy[0] == "Acme Industrial"  # data preserved
        assert legacy[1] == "active"  # DEFAULT applied to the legacy row

        review_indexes = {index["name"] for index in inspector.get_indexes("review_decisions")}
        assert "uq_review_decisions_candidate" in review_indexes
        assert "uq_profile_members_record" in {
            index["name"] for index in inspector.get_indexes("profile_members")
        }
        # Parity with fresh databases: the plain model indexes exist after a
        # migration, too (bug fix - they were missing on migrated databases).
        unified_indexes = {index["name"] for index in inspector.get_indexes("unified_customers")}
        assert {"ix_unified_customers_status", "ix_unified_customers_anchor_record_id"} <= (
            unified_indexes
        )

    def test_duplicate_decisions_reported_and_preserved(self, tmp_path):
        engine = _build_stage3_database(tmp_path, duplicate_decision_rows=2)
        with engine.begin() as connection:
            notes = _ensure_stage4_schema(connection)

        skip_notes = [note for note in notes if note.startswith("SKIPPED unique index")]
        assert len(skip_notes) == 1
        assert "2 duplicate review-decision row(s)" in skip_notes[0]
        assert "resolve_duplicate_decisions.py" in skip_notes[0]

        inspector = inspect(engine)
        review_indexes = {index["name"] for index in inspector.get_indexes("review_decisions")}
        assert "uq_review_decisions_candidate" not in review_indexes  # index skipped

        with engine.connect() as connection:
            count = connection.execute(
                text("SELECT COUNT(*) FROM review_decisions")
            ).scalar()
            assert count == 2  # nothing deleted, nothing overwritten

            event_details = connection.execute(
                select(AuditEvent.details).where(
                    AuditEvent.action == "duplicate_review_decisions_detected"
                )
            ).all()
        assert len(event_details) == 1  # durable report in the audit trail
        details = json.loads(event_details[0][0])
        assert details["index_skipped"] == "uq_review_decisions_candidate"
        assert len(details["duplicate_rows"]) == 2
        assert details["duplicate_rows"][0]["match_candidate_id"] == 77
        assert details["duplicate_rows"][0]["reviewer"] == "priya.sharma"

        with engine.connect() as connection:
            duplicates = _find_duplicate_review_decisions(connection)
        assert len(duplicates) == 2
        assert {duplicate["decision"] for duplicate in duplicates} == {"merged", "not_same"}

    def test_index_created_after_explicit_resolution(self, tmp_path):
        engine = _build_stage3_database(tmp_path, duplicate_decision_rows=2)

        with engine.begin() as connection:
            _ensure_stage4_schema(connection)  # first run: skipped + reported

        # Explicit, documented resolution (what the archive script does):
        # keep the earliest decision, remove the duplicate AFTER copying it
        # out - never a silent deletion.
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM review_decisions WHERE id = 2"))

        with engine.begin() as connection:
            notes = _ensure_stage4_schema(connection)  # second run: index created

        assert not [note for note in notes if note.startswith("SKIPPED")]
        inspector = inspect(engine)
        review_indexes = {index["name"] for index in inspector.get_indexes("review_decisions")}
        assert "uq_review_decisions_candidate" in review_indexes

        with engine.connect() as connection:
            remaining = connection.execute(
                text("SELECT id, decision, reviewer FROM review_decisions")
            ).all()
            detections = connection.execute(
                text(
                    "SELECT COUNT(*) FROM audit_events "
                    "WHERE action = 'duplicate_review_decisions_detected'"
                )
            ).scalar()
        assert [(row[0], row[1], row[2]) for row in remaining] == [
            (1, "merged", "priya.sharma")
        ]
        assert detections == 1  # the historical report remains in the audit trail

    def test_migration_is_idempotent(self, tmp_path):
        engine = _build_stage3_database(tmp_path, duplicate_decision_rows=0)
        with engine.begin() as connection:
            first_notes = _ensure_stage4_schema(connection)
            second_notes = _ensure_stage4_schema(connection)
        assert not [note for note in second_notes if note.startswith("SKIPPED")]
        # No ALTER statements the second time (columns already present).
        assert not any("added column" in note for note in second_notes)
        assert first_notes  # first run did something


# ----------------------------------------------------------------------
# 4. init_db idempotence
# ----------------------------------------------------------------------
def test_init_db_is_idempotent():
    """Running init_db() twice must never fail (fresh or migrated database)."""
    init_db()
    init_db()


# ----------------------------------------------------------------------
# 5. resolve_duplicate_decisions.py end-to-end (real subprocess)
# ----------------------------------------------------------------------
SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "resolve_duplicate_decisions.py"


class TestResolveScriptEndToEnd:
    """Run the actual script the documented resolution tells users to run."""

    def _run_script(self, tmp_path: Path, duplicate_decision_rows: int, *args: str):
        engine = _build_stage3_database(tmp_path, duplicate_decision_rows)
        engine.dispose()  # release the file lock before the subprocess opens the database
        db_path = Path(tmp_path) / "stage3-simulated.db"
        env = os.environ.copy()
        env["TRUSTGRAPH_DATABASE_URL"] = f"sqlite:///{db_path}"
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), *args],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )
        return db_path, result

    def test_report_mode_is_read_only(self, tmp_path):
        db_path, result = self._run_script(tmp_path, 0)
        assert result.returncode == 0, result.stderr
        assert "No duplicate review decisions found" in result.stdout
        # Read-only: the report never creates the index by itself.
        inspector = inspect(create_engine(f"sqlite:///{db_path}"))
        index_names = {index["name"] for index in inspector.get_indexes("review_decisions")}
        assert "uq_review_decisions_candidate" not in index_names

    def test_archive_mode_moves_duplicates_and_creates_index(self, tmp_path):
        db_path, result = self._run_script(tmp_path, 2, "--archive")
        assert result.returncode == 0, result.stderr
        assert "Archived decision row id=2" in result.stdout
        assert "audit event written" in result.stdout

        inspector = inspect(create_engine(f"sqlite:///{db_path}"))
        assert "uq_review_decisions_candidate" in {
            index["name"] for index in inspector.get_indexes("review_decisions")
        }
        assert "review_decisions_archived" in inspector.get_table_names()

        with create_engine(f"sqlite:///{db_path}").connect() as connection:
            kept = connection.execute(
                text("SELECT id, decision, reviewer FROM review_decisions ORDER BY id")
            ).all()
            archived = connection.execute(
                text("SELECT id, decision, reviewer, archived_at FROM review_decisions_archived")
            ).all()
            audit_count = connection.execute(
                text(
                    "SELECT COUNT(*) FROM audit_events "
                    "WHERE action = 'duplicate_decisions_archived'"
                )
            ).scalar()

        # The earliest decision survived untouched; the later duplicate was
        # preserved in the archive table - nothing was silently deleted.
        assert [(row[0], row[1], row[2]) for row in kept] == [(1, "merged", "priya.sharma")]
        assert [(row[0], row[1], row[2]) for row in archived] == [(2, "not_same", "rahul.verma")]
        assert archived[0][3] is not None  # archived_at was stamped
        assert audit_count == 1

    def test_missing_review_decisions_table_is_reported(self, tmp_path):
        """A database without the table gets a friendly report, not a crash."""
        db_path = Path(tmp_path) / "empty-database.db"
        env = os.environ.copy()
        env["TRUSTGRAPH_DATABASE_URL"] = f"sqlite:///{db_path}"
        result = subprocess.run(
            [sys.executable, str(SCRIPT_PATH)],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )
        assert result.returncode == 0, result.stderr
        assert "No review_decisions table found" in result.stdout
