"""Service-level tests for the ingestion pipeline (database included).

These tests call app/services/ingestion.py directly and assert both the
validation behaviour and the real persistence behaviour against the isolated
test database (see conftest.py).
"""

import hashlib
import json

import pytest
from sqlalchemy import inspect

from app.database import engine
from app.models import (
    AuditEvent,
    ImportBatch,
    MatchCandidate,
    MatchEvidence,
    ReviewDecision,
    SourceRecord,
    UnifiedCustomer,
)
from app.services import ingestion
from app.services.ingestion import (
    UploadValidationError,
    generate_batch_identifier,
    parse_upload,
    preview_import,
    process_import,
)
from tests import sample_payloads as payloads


def _count(session, model) -> int:
    return session.query(model).count()


# ----------------------------------------------------------------------
# parse_upload: file-level validation and column mapping
# ----------------------------------------------------------------------
class TestParseUpload:
    def test_valid_csv_parses_and_maps_columns(self):
        parsed = parse_upload("customers.csv", payloads.VALID_CSV)

        assert parsed.file_type == "csv"
        assert len(parsed.rows) == 5
        assert parsed.column_mapping == {
            "company_name": "company_name",
            "address": "address",
            "phone": "phone",
            "tax_id": "tax_id",
            "email": "email",
            "website": "website",
        }
        assert parsed.unmapped_columns == ["account_owner", "notes"]

    def test_column_aliases_are_resolved(self):
        parsed = parse_upload("crm-export.csv", payloads.ALIASES_CSV)

        assert parsed.column_mapping == {
            "company_name": "organisation",
            "address": "registered_address",
            "phone": "contact_number",
            "tax_id": "gst_number",
            "email": "company_email",
            "website": "company_website",
        }
        assert parsed.unmapped_columns == ["assigned_rep"]

    def test_case_insensitive_headers_with_spaces(self):
        content = b"Company Name,Registered Address,Phone,GSTIN\nAcme Ltd,MG Road,+91 90000 00000,29ABCDE1234F1Z5\n"
        parsed = parse_upload("headers.csv", content)
        assert parsed.column_mapping["company_name"] == "Company Name"
        assert parsed.column_mapping["tax_id"] == "GSTIN"

    def test_valid_json_parses(self):
        parsed = parse_upload("customers.json", payloads.VALID_JSON)
        assert parsed.file_type == "json"
        assert len(parsed.rows) == 5

    def test_invalid_extension_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("customers.txt", payloads.VALID_CSV)
        assert exc_info.value.code == "INVALID_FILE_TYPE"

    def test_no_extension_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("customers", payloads.VALID_CSV)
        assert exc_info.value.code == "INVALID_FILE_TYPE"

    def test_empty_file_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("customers.csv", payloads.EMPTY_CSV)
        assert exc_info.value.code == "EMPTY_FILE"

    def test_whitespace_only_file_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("customers.csv", payloads.WHITESPACE_ONLY_CSV)
        assert exc_info.value.code == "EMPTY_FILE"

    def test_headers_only_csv_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("customers.csv", payloads.CSV_HEADERS_ONLY)
        assert exc_info.value.code == "NO_RECORDS"

    def test_missing_required_column_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("broken.csv", payloads.CSV_MISSING_COMPANY_COLUMN)
        assert exc_info.value.code == "MISSING_REQUIRED_COLUMN"
        assert "company_name" in exc_info.value.message

    def test_invalid_encoding_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("latin1.csv", payloads.LATIN1_CSV)
        assert exc_info.value.code == "INVALID_ENCODING"

    def test_malformed_json_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("broken.json", payloads.MALFORMED_JSON)
        assert exc_info.value.code == "MALFORMED_JSON"

    def test_json_not_array_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("single.json", payloads.JSON_NOT_ARRAY)
        assert exc_info.value.code == "INVALID_JSON_STRUCTURE"

    def test_json_record_not_object_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("mixed.json", payloads.JSON_RECORD_NOT_OBJECT)
        assert exc_info.value.code == "INVALID_JSON_STRUCTURE"

    def test_file_too_large_raises(self):
        with pytest.raises(UploadValidationError) as exc_info:
            parse_upload("huge.csv", payloads.large_csv())
        assert exc_info.value.code == "FILE_TOO_LARGE"


# ----------------------------------------------------------------------
# preview_import: full pipeline except persistence
# ----------------------------------------------------------------------
class TestPreviewImport:
    def test_preview_returns_full_report(self):
        report = preview_import("customers.csv", payloads.VALID_CSV)

        assert report["total_records"] == 5
        assert report["valid_records"] == 5
        assert report["failed_records"] == 0
        assert report["file_type"] == "csv"
        first = report["records"][0]
        assert first["row_number"] == 1
        assert first["normalized"]["company_name"] == "acme industrial"
        assert first["validation_errors"] == []

    def test_preview_reports_record_level_errors(self):
        report = preview_import("duplicates.csv", payloads.DUPLICATE_ROWS_CSV)

        assert report["valid_records"] == 2
        assert report["failed_records"] == 1
        failed = [record for record in report["records"] if record["validation_errors"]]
        assert "Duplicate row" in failed[0]["validation_errors"][0]

    def test_preview_warns_about_unmapped_columns(self):
        report = preview_import("customers.csv", payloads.VALID_CSV)
        assert any("account_owner" in warning for warning in report["warnings"])

    def test_preview_does_not_write_to_database(self, db_session):
        preview_import("customers.csv", payloads.VALID_CSV)

        assert _count(db_session, ImportBatch) == 0
        assert _count(db_session, SourceRecord) == 0
        assert _count(db_session, AuditEvent) == 0


# ----------------------------------------------------------------------
# process_import: persistence
# ----------------------------------------------------------------------
class TestProcessImportPersists:
    def test_happy_path_persists_batch_and_records(self, db_session):
        batch = process_import(
            db_session, filename="customers.csv", content=payloads.VALID_CSV, source_name="CRM Export"
        )

        assert batch.batch_identifier.startswith("IMP-")
        assert (batch.total_records, batch.successful_records, batch.failed_records) == (5, 5, 0)
        assert batch.status == "completed"
        assert batch.completed_at is not None
        assert batch.source_name == "CRM Export"

        records = (
            db_session.query(SourceRecord)
            .filter_by(import_batch_id=batch.id)
            .order_by(SourceRecord.id)
            .all()
        )
        assert len(records) == 5
        assert all(record.validation_status == "valid" for record in records)

    def test_generated_identifiers_are_deterministic(self, db_session):
        batch = process_import(db_session, filename="customers.csv", content=payloads.VALID_CSV)
        records = (
            db_session.query(SourceRecord)
            .filter_by(import_batch_id=batch.id)
            .order_by(SourceRecord.id)
            .all()
        )
        assert records[0].source_record_identifier == f"{batch.batch_identifier}-R00001"
        assert records[4].source_record_identifier == f"{batch.batch_identifier}-R00005"

    def test_source_record_id_column_is_honored(self, db_session):
        batch = process_import(db_session, filename="crm.json", content=payloads.JSON_WITH_RECORD_ID)
        records = (
            db_session.query(SourceRecord)
            .filter_by(import_batch_id=batch.id)
            .order_by(SourceRecord.id)
            .all()
        )
        assert [record.source_record_identifier for record in records] == ["CRM-1001", "CRM-1002"]

    def test_normalized_values_are_stored(self, db_session):
        batch = process_import(db_session, filename="customers.csv", content=payloads.VALID_CSV)
        record = (
            db_session.query(SourceRecord)
            .filter_by(import_batch_id=batch.id)
            .order_by(SourceRecord.id)
            .first()
        )

        assert record.normalized_company_name == "acme industrial"
        assert record.normalized_address == "no 12 mg road bangalore 560001"
        assert record.normalized_phone == "+919876543210"
        assert record.normalized_tax_id == "29ABCDE1234F1Z5"
        assert record.normalized_email == "sales@acme-industrial.com"
        assert record.normalized_domain == "acme-industrial.com"

    def test_original_data_preserved_verbatim(self, db_session):
        batch = process_import(db_session, filename="customers.csv", content=payloads.VALID_CSV)
        record = (
            db_session.query(SourceRecord)
            .filter_by(import_batch_id=batch.id)
            .order_by(SourceRecord.id)
            .first()
        )

        original = json.loads(record.original_data)
        assert original["company_name"] == "Acme Industrial Pvt Ltd"
        assert original["address"] == "No. 12, MG Road, Bangalore - 560001"
        assert original["account_owner"] == "Priya Sharma"
        assert original["notes"] == "Key account - South zone"
        assert record.normalized_company_name == "acme industrial"

    def test_duplicate_upload_is_blocked(self, db_session):
        process_import(db_session, filename="customers.csv", content=payloads.VALID_CSV)

        with pytest.raises(UploadValidationError) as exc_info:
            process_import(db_session, filename="customers.csv", content=payloads.VALID_CSV)

        assert exc_info.value.code == "DUPLICATE_BATCH"
        assert _count(db_session, ImportBatch) == 1
        assert _count(db_session, SourceRecord) == 5

    def test_same_content_under_different_filename_is_still_blocked(self, db_session):
        process_import(db_session, filename="crm-june.csv", content=payloads.VALID_CSV)

        with pytest.raises(UploadValidationError) as exc_info:
            process_import(db_session, filename="crm-july.csv", content=payloads.VALID_CSV)

        assert exc_info.value.code == "DUPLICATE_BATCH"

    def test_duplicate_rows_marked_failed(self, db_session):
        batch = process_import(db_session, filename="dupes.csv", content=payloads.DUPLICATE_ROWS_CSV)

        assert (batch.successful_records, batch.failed_records) == (2, 1)
        failed = (
            db_session.query(SourceRecord)
            .filter_by(import_batch_id=batch.id, validation_status="failed")
            .one()
        )
        assert failed.source_record_identifier.endswith("-R00002")
        assert "Duplicate row" in json.loads(failed.validation_errors)[0]

    def test_row_missing_company_name_is_marked_failed(self, db_session):
        batch = process_import(
            db_session, filename="partial.csv", content=payloads.CSV_MISSING_COMPANY_VALUE
        )

        assert batch.status == "completed"
        assert (batch.total_records, batch.successful_records, batch.failed_records) == (2, 1, 1)

        failed = (
            db_session.query(SourceRecord)
            .filter_by(import_batch_id=batch.id, validation_status="failed")
            .one()
        )
        assert "Missing required field: company_name" in json.loads(failed.validation_errors)
        # The raw row is still kept - nothing is silently dropped.
        assert json.loads(failed.original_data)["address"] == "18 Silk Board, Bangalore 560068"

    def test_audit_event_written(self, db_session):
        batch = process_import(db_session, filename="customers.csv", content=payloads.VALID_CSV)

        events = (
            db_session.query(AuditEvent)
            .filter_by(entity_type="import_batch", entity_id=batch.batch_identifier)
            .all()
        )
        assert len(events) == 1
        assert events[0].action == "import_completed"
        details = json.loads(events[0].details)
        assert details["successful_records"] == 5
        assert details["failed_records"] == 0

    def test_metadata_contains_content_hash_and_mapping(self, db_session):
        batch = process_import(db_session, filename="customers.csv", content=payloads.VALID_CSV)
        metadata = json.loads(batch.metadata_json)

        assert metadata["content_hash"] == hashlib.sha256(payloads.VALID_CSV).hexdigest()
        assert metadata["column_mapping"]["company_name"] == "company_name"
        assert set(metadata["unmapped_columns"]) == {"account_owner", "notes"}


# ----------------------------------------------------------------------
# Batch identifiers and schema integrity
# ----------------------------------------------------------------------
class TestBatchIdentifier:
    def test_identifier_is_content_based_and_stable(self):
        first = generate_batch_identifier(payloads.VALID_CSV)
        second = generate_batch_identifier(payloads.VALID_CSV)
        assert first == second
        assert first.startswith("IMP-")
        assert len(first) == len("IMP-") + 12

    def test_different_content_gives_different_identifier(self):
        assert generate_batch_identifier(payloads.VALID_CSV) != generate_batch_identifier(
            payloads.VALID_JSON
        )


class TestSchemaIntegrity:
    def test_all_seven_stage2_tables_exist(self):
        table_names = set(inspect(engine).get_table_names())
        expected = {
            "import_batches",
            "source_records",
            "unified_customers",
            "match_candidates",
            "match_evidence",
            "review_decisions",
            "audit_events",
        }
        assert expected.issubset(table_names)

    def test_unused_stage3_and_4_tables_start_empty(self, db_session):
        assert _count(db_session, UnifiedCustomer) == 0
        assert _count(db_session, MatchCandidate) == 0
        assert _count(db_session, MatchEvidence) == 0
        assert _count(db_session, ReviewDecision) == 0


# ----------------------------------------------------------------------
# Transaction safety
# ----------------------------------------------------------------------
class TestTransactionRollback:
    def test_unexpected_error_leaves_no_partial_data(self, db_session, monkeypatch):
        def _bomb(_raw):
            raise RuntimeError("simulated crash")

        # Break normalization mid-import, after the batch row is flushed.
        monkeypatch.setitem(ingestion.NORMALIZERS, "company_name", _bomb)

        with pytest.raises(RuntimeError):
            process_import(db_session, filename="customers.csv", content=payloads.VALID_CSV)

        assert _count(db_session, ImportBatch) == 0
        assert _count(db_session, SourceRecord) == 0
        assert _count(db_session, AuditEvent) == 0

    def test_failed_batch_upload_writes_nothing(self, db_session):
        with pytest.raises(UploadValidationError):
            process_import(db_session, filename="broken.csv", content=payloads.CSV_MISSING_COMPANY_COLUMN)

        assert _count(db_session, ImportBatch) == 0
        assert _count(db_session, SourceRecord) == 0
        assert _count(db_session, AuditEvent) == 0
