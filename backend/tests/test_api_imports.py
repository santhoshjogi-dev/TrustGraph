"""End-to-end API tests for /api/imports/* (Stage 2).

Every request goes through the real FastAPI app with the real database
(isolated test database from conftest.py) - no mocks anywhere.
"""

import hashlib

from tests import sample_payloads as payloads


def _post_file(client, path, content, filename="customers.csv", source_name=None, mime="text/csv"):
    data = {"source_name": source_name} if source_name is not None else {}
    return client.post(path, files={"file": (filename, content, mime)}, data=data)


# ----------------------------------------------------------------------
# POST /api/imports/preview
# ----------------------------------------------------------------------
class TestPreviewEndpoint:
    def test_preview_returns_normalized_preview(self, client):
        response = _post_file(client, "/api/imports/preview", payloads.VALID_CSV, source_name="CRM Export")

        assert response.status_code == 200
        body = response.json()
        assert body["success"] is True
        assert body["message"] is not None

        data = body["data"]
        assert data["filename"] == "customers.csv"
        assert data["file_type"] == "csv"
        assert data["total_records"] == 5
        assert data["valid_records"] == 5
        assert data["failed_records"] == 0
        assert data["column_mapping"]["tax_id"] == "tax_id"

        first = data["records"][0]
        assert first["row_number"] == 1
        assert first["normalized"]["company_name"] == "acme industrial"
        assert first["validation_errors"] == []

    def test_preview_does_not_persist(self, client):
        _post_file(client, "/api/imports/preview", payloads.VALID_CSV)
        listing = client.get("/api/imports").json()
        assert listing["data"]["total"] == 0

    def test_preview_invalid_file_type(self, client):
        response = _post_file(client, "/api/imports/preview", payloads.VALID_CSV, filename="customers.txt")

        assert response.status_code == 400
        error = response.json()["error"]
        assert response.json()["success"] is False
        assert error["code"] == "INVALID_FILE_TYPE"
        assert error["message"]

    def test_preview_missing_required_column(self, client):
        response = _post_file(client, "/api/imports/preview", payloads.CSV_MISSING_COMPANY_COLUMN)

        assert response.status_code == 400
        assert response.json()["error"]["code"] == "MISSING_REQUIRED_COLUMN"

    def test_preview_empty_file(self, client):
        response = _post_file(client, "/api/imports/preview", payloads.EMPTY_CSV)

        assert response.status_code == 400
        assert response.json()["error"]["code"] == "EMPTY_FILE"

    def test_preview_malformed_json(self, client):
        response = _post_file(
            client, "/api/imports/preview", payloads.MALFORMED_JSON, filename="broken.json", mime="application/json"
        )

        assert response.status_code == 400
        assert response.json()["error"]["code"] == "MALFORMED_JSON"


# ----------------------------------------------------------------------
# POST /api/imports/upload
# ----------------------------------------------------------------------
class TestUploadEndpoint:
    def test_upload_csv_returns_201_with_batch(self, client):
        response = _post_file(client, "/api/imports/upload", payloads.VALID_CSV, source_name="CRM Export")

        assert response.status_code == 201
        body = response.json()
        assert body["success"] is True

        data = body["data"]
        assert data["batch_identifier"].startswith("IMP-")
        assert data["filename"] == "customers.csv"
        assert data["source_name"] == "CRM Export"
        assert data["total_records"] == 5
        assert data["successful_records"] == 5
        assert data["failed_records"] == 0
        assert data["status"] == "completed"
        assert data["completed_at"] is not None

    def test_upload_json_returns_201(self, client):
        response = _post_file(
            client, "/api/imports/upload", payloads.VALID_JSON, filename="customers.json", mime="application/json"
        )

        assert response.status_code == 201
        data = response.json()["data"]
        assert data["file_type"] == "json"
        assert (data["total_records"], data["successful_records"], data["failed_records"]) == (5, 5, 0)

    def test_upload_persists_everything(self, client, db_session):
        from app.models import AuditEvent, ImportBatch, SourceRecord

        response = _post_file(client, "/api/imports/upload", payloads.VALID_CSV)
        assert response.status_code == 201

        assert db_session.query(ImportBatch).count() == 1
        assert db_session.query(SourceRecord).count() == 5
        assert db_session.query(AuditEvent).count() == 1

    def test_duplicate_upload_is_rejected_with_409(self, client):
        first = _post_file(client, "/api/imports/upload", payloads.VALID_CSV)
        assert first.status_code == 201

        second = _post_file(client, "/api/imports/upload", payloads.VALID_CSV)
        assert second.status_code == 409
        error = second.json()["error"]
        assert error["code"] == "DUPLICATE_BATCH"
        assert "already imported" in error["message"].lower()

    def test_upload_too_large_rejected(self, client):
        response = _post_file(client, "/api/imports/upload", payloads.large_csv())

        assert response.status_code == 400
        assert response.json()["error"]["code"] == "FILE_TOO_LARGE"

    def test_upload_with_record_level_error_still_succeeds(self, client):
        response = _post_file(client, "/api/imports/upload", payloads.CSV_MISSING_COMPANY_VALUE)

        assert response.status_code == 201
        data = response.json()["data"]
        assert (data["successful_records"], data["failed_records"]) == (1, 1)


# ----------------------------------------------------------------------
# GET /api/imports and GET /api/imports/{batch_identifier}
# ----------------------------------------------------------------------
class TestHistoryAndDetail:
    def test_empty_history(self, client):
        response = client.get("/api/imports")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["total"] == 0
        assert data["batches"] == []

    def test_history_after_upload(self, client):
        upload = _post_file(client, "/api/imports/upload", payloads.VALID_CSV)
        identifier = upload.json()["data"]["batch_identifier"]

        response = client.get("/api/imports")
        assert response.status_code == 200

        data = response.json()["data"]
        assert data["total"] == 1
        assert data["batches"][0]["batch_identifier"] == identifier
        assert data["batches"][0]["filename"] == "customers.csv"
        assert data["batches"][0]["status"] == "completed"

    def test_detail_returns_metadata(self, client):
        upload = _post_file(client, "/api/imports/upload", payloads.VALID_CSV)
        identifier = upload.json()["data"]["batch_identifier"]

        response = client.get(f"/api/imports/{identifier}")
        assert response.status_code == 200

        data = response.json()["data"]
        assert data["batch_identifier"] == identifier
        assert data["total_records"] == 5
        metadata = data["metadata"]
        assert metadata["content_hash"] == hashlib.sha256(payloads.VALID_CSV).hexdigest()
        assert metadata["column_mapping"]["company_name"] == "company_name"

    def test_detail_unknown_batch_returns_404(self, client):
        response = client.get("/api/imports/IMP-DOESNOTEXIST")

        assert response.status_code == 404
        error = response.json()["error"]
        assert error["code"] == "NOT_FOUND"
        assert error["details"]["batch_identifier"] == "IMP-DOESNOTEXIST"


# ----------------------------------------------------------------------
# GET /api/imports/{batch_identifier}/records
# ----------------------------------------------------------------------
class TestRecordsEndpoint:
    def test_records_after_upload(self, client):
        upload = _post_file(client, "/api/imports/upload", payloads.VALID_CSV)
        identifier = upload.json()["data"]["batch_identifier"]

        response = client.get(f"/api/imports/{identifier}/records")
        assert response.status_code == 200

        data = response.json()["data"]
        assert data["total"] == 5
        assert data["batch_identifier"] == identifier

        first = data["records"][0]
        assert first["row_number"] == 1
        assert first["validation_status"] == "valid"
        assert first["validation_errors"] == []
        assert first["original_data"]["account_owner"] == "Priya Sharma"
        assert first["normalized"]["company_name"] == "acme industrial"
        assert first["normalized"]["tax_id"] == "29ABCDE1234F1Z5"

    def test_records_pagination(self, client):
        upload = _post_file(client, "/api/imports/upload", payloads.VALID_CSV)
        identifier = upload.json()["data"]["batch_identifier"]

        response = client.get(f"/api/imports/{identifier}/records", params={"limit": 2, "offset": 1})
        assert response.status_code == 200

        data = response.json()["data"]
        assert data["total"] == 5
        assert [record["row_number"] for record in data["records"]] == [2, 3]

    def test_records_unknown_batch_returns_404(self, client):
        response = client.get("/api/imports/IMP-MISSING/records")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


# ----------------------------------------------------------------------
# GET /api/imports/{batch_identifier}/errors
# ----------------------------------------------------------------------
class TestErrorsEndpoint:
    def test_errors_after_upload_with_duplicates(self, client):
        upload = _post_file(client, "/api/imports/upload", payloads.DUPLICATE_ROWS_CSV)
        identifier = upload.json()["data"]["batch_identifier"]

        response = client.get(f"/api/imports/{identifier}/errors")
        assert response.status_code == 200

        data = response.json()["data"]
        assert data["total"] == 1

        item = data["errors"][0]
        assert item["row_number"] == 2
        assert item["validation_errors"][0].startswith("Duplicate row")
        assert item["original_data"]["company_name"] == "Galaxy Enterprises"

    def test_errors_empty_for_clean_file(self, client):
        upload = _post_file(client, "/api/imports/upload", payloads.VALID_CSV)
        identifier = upload.json()["data"]["batch_identifier"]

        response = client.get(f"/api/imports/{identifier}/errors")
        assert response.status_code == 200
        assert response.json()["data"]["total"] == 0

    def test_errors_unknown_batch_returns_404(self, client):
        response = client.get("/api/imports/IMP-MISSING/errors")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


# ----------------------------------------------------------------------
# Stage 1 regression: /api/health must be untouched
# ----------------------------------------------------------------------
class TestHealthStillWorks:
    def test_health_endpoint_unchanged(self, client):
        response = client.get("/api/health")

        assert response.status_code == 200
        assert response.json() == {
            "status": "ok",
            "service": "TrustGraph API",
            "version": "0.1.0",
            "database": "connected",
        }
