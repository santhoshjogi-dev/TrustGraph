"""End-to-end API tests for /api/matching/* (Stage 3).

Every request goes through the real FastAPI app with the real database
(isolated test database from conftest.py) - no mocks anywhere.
"""

import json

from app.models import MatchCandidate
from tests import matching_fixtures as fixture
from tests import sample_payloads as payloads


def _upload(client, content, filename, source_name=None):
    data = {"source_name": source_name} if source_name else {}
    return client.post(
        "/api/imports/upload",
        files={"file": (filename, content, "text/csv")},
        data=data,
    )


def _upload_dataset(client) -> dict[str, str]:
    """Upload both fictional exports and return {label: batch_identifier}."""
    identifiers = {}
    for label, filename, content in fixture.BOTH_FILES:
        response = _upload(client, content, filename, source_name=label)
        assert response.status_code == 201, response.text
        identifiers[label] = response.json()["data"]["batch_identifier"]
    return identifiers


def _run_matching(client, body=None):
    return client.post("/api/matching/run", json=body if body is not None else {})


# ----------------------------------------------------------------------
# POST /api/matching/run
# ----------------------------------------------------------------------
class TestRunEndpoint:
    def test_run_on_empty_database(self, client):
        response = _run_matching(client)

        assert response.status_code == 200
        body = response.json()
        assert body["success"] is True
        data = body["data"]
        assert data["run_identifier"].startswith("RUN-")
        assert data["records_compared"] == 0
        assert data["pairs_evaluated"] == 0
        assert data["candidates_created"] == 0
        assert data["status"] == "completed"
        assert "never modified" in body["message"]  # refresh policy is documented

    def test_run_matches_the_expected_dataset_outcomes(self, client):
        _upload_dataset(client)
        response = _run_matching(client)

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["records_compared"] == 18
        assert data["pairs_evaluated"] == fixture.EXPECTED_RUN["pairs_evaluated"]
        assert data["auto_match_count"] == fixture.EXPECTED_RUN["auto_match_count"]
        assert data["review_count"] == fixture.EXPECTED_RUN["review_count"]
        assert data["keep_separate_count"] == fixture.EXPECTED_RUN["keep_separate_count"]
        assert data["safety_block_count"] == fixture.EXPECTED_RUN["safety_block_count"]
        assert data["candidates_created"] == fixture.EXPECTED_RUN["saved_candidates"]
        assert data["duration_ms"] >= 0

    def test_run_with_unknown_batch_returns_404(self, client):
        response = _run_matching(client, {"batch_identifiers": ["IMP-DOESNOTEXIST"]})

        assert response.status_code == 404
        error = response.json()["error"]
        assert error["code"] == "BATCH_NOT_FOUND"
        assert error["details"]["unknown_batch_identifiers"] == ["IMP-DOESNOTEXIST"]

    def test_run_with_batch_filter(self, client):
        identifiers = _upload_dataset(client)

        response = _run_matching(client, {"batch_identifiers": [identifiers[fixture.CRM_LABEL]]})
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["records_compared"] == 9
        assert data["pairs_evaluated"] == 0  # every expected pair is cross-batch
        assert data["candidates_created"] == 0

        # Then the full run finds all of them.
        full = _run_matching(client)
        assert full.json()["data"]["pairs_evaluated"] == fixture.EXPECTED_RUN["pairs_evaluated"]

    def test_repeated_run_is_safe_and_does_not_duplicate(self, client):
        _upload_dataset(client)
        first = _run_matching(client)
        second = _run_matching(client)

        first_data = first.json()["data"]
        second_data = second.json()["data"]
        assert first_data["candidates_created"] == fixture.EXPECTED_RUN["saved_candidates"]
        assert second_data["candidates_created"] == 0
        assert second_data["candidates_refreshed"] == fixture.EXPECTED_RUN["saved_candidates"]
        assert second_data["candidates_preserved"] == 0
        assert second_data["run_identifier"] != first_data["run_identifier"]

        listing = client.get("/api/matching/candidates").json()["data"]
        assert listing["total"] == fixture.EXPECTED_RUN["saved_candidates"]

    def test_run_without_body_and_with_null_body(self, client):
        _upload_dataset(client)
        no_body = client.post("/api/matching/run")
        empty_body = _run_matching(client, None)
        assert no_body.status_code == 200
        assert empty_body.status_code == 200


# ----------------------------------------------------------------------
# GET /api/matching/candidates
# ----------------------------------------------------------------------
class TestCandidatesEndpoint:
    def test_list_after_run(self, client):
        _upload_dataset(client)
        _run_matching(client)

        response = client.get("/api/matching/candidates")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["total"] == fixture.EXPECTED_RUN["saved_candidates"]
        assert len(data["candidates"]) == data["total"]

        first = data["candidates"][0]
        assert first["pair_key"]
        assert first["band"] in ("auto_match", "review")
        assert first["decision_status"] == "pending"
        assert first["record_a"]["source_record_identifier"]
        assert first["record_b"]["source_record_identifier"]
        # Sorted by score descending - the top pair is a perfect match.
        assert first["confidence_score"] >= data["candidates"][-1]["confidence_score"]

    def test_filter_by_band(self, client):
        _upload_dataset(client)
        _run_matching(client)

        review = client.get("/api/matching/candidates", params={"band": "review"}).json()["data"]
        auto = client.get("/api/matching/candidates", params={"band": "auto_match"}).json()["data"]
        assert review["total"] == fixture.EXPECTED_RUN["review_count"]
        assert auto["total"] == fixture.EXPECTED_RUN["auto_match_count"]
        assert all(item["band"] == "review" for item in review["candidates"])

    def test_filter_by_recommended_action(self, client):
        _upload_dataset(client)
        _run_matching(client)

        response = client.get(
            "/api/matching/candidates", params={"recommended_action": "auto_merge"}
        )
        data = response.json()["data"]
        assert data["total"] == fixture.EXPECTED_RUN["auto_match_count"]

    def test_filter_by_batch_identifier(self, client):
        identifiers = _upload_dataset(client)
        _run_matching(client)
        other_upload = _upload(client, payloads.VALID_CSV, "other.csv")
        other_batch = other_upload.json()["data"]["batch_identifier"]

        response = client.get(
            "/api/matching/candidates", params={"batch_identifier": other_batch}
        )
        assert response.json()["data"]["total"] == 0

        crm = client.get(
            "/api/matching/candidates", params={"batch_identifier": identifiers[fixture.CRM_LABEL]}
        ).json()["data"]
        assert crm["total"] == fixture.EXPECTED_RUN["saved_candidates"]

    def test_pagination(self, client):
        _upload_dataset(client)
        _run_matching(client)

        response = client.get("/api/matching/candidates", params={"limit": 2, "offset": 1})
        data = response.json()["data"]
        assert data["total"] == fixture.EXPECTED_RUN["saved_candidates"]
        assert len(data["candidates"]) == 2

    def test_empty_database(self, client):
        response = client.get("/api/matching/candidates")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["total"] == 0
        assert data["candidates"] == []


# ----------------------------------------------------------------------
# GET /api/matching/candidates/{candidate_id}
# ----------------------------------------------------------------------
class TestCandidateDetailEndpoint:
    def _detail_of(self, client, crm_row: int, erp_row: int) -> dict:
        """Fetch the detail payload for the (crm row) x (erp row) pair."""
        batch_ids = _batch_ids(client)
        row_to_id: dict[tuple[str, int], int] = {}
        for label, batch in batch_ids.items():
            rows = client.get(f"/api/imports/{batch}/records", params={"limit": 100}).json()["data"]
            for record in rows["records"]:
                row_to_id[(label, record["row_number"])] = record["id"]

        target_a = row_to_id[(fixture.CRM_LABEL, crm_row)]
        target_b = row_to_id[(fixture.ERP_LABEL, erp_row)]

        listing = client.get("/api/matching/candidates", params={"limit": 100}).json()["data"]
        for item in listing["candidates"]:
            if {item["record_a"]["id"], item["record_b"]["id"]} == {target_a, target_b}:
                response = client.get(f"/api/matching/candidates/{item['id']}")
                assert response.status_code == 200
                return response.json()["data"]
        raise AssertionError(f"no candidate found for crm row {crm_row} x erp row {erp_row}")

    def test_conflict_pair_detail_is_fully_explainable(self, client):
        _upload_dataset(client)
        _run_matching(client)
        detail = self._detail_of(client, 4, 5)  # Zenith Metals pair

        assert detail["band"] == "review"
        assert detail["recommended_action"] == "human_review"
        assert detail["decision_status"] == "pending"
        assert detail["confidence_score"] == 0.80
        assert detail["conflicting_fields"] == ["tax_id"]
        assert detail["missing_fields"] == []
        assert "CONFLICTING_TAX_ID" in detail["safety_flags"]
        rules = {rule["rule"]: rule for rule in detail["rule_results"]}
        assert rules["CONFLICTING_TAX_ID"]["triggered"] is True
        assert rules["SINGLE_FIELD_EVIDENCE"]["triggered"] is False
        assert "CONFLICTING_TAX_ID" in detail["explanation"]

        assert len(detail["evidence"]) == 4
        by_field = {item["field_name"]: item for item in detail["evidence"]}
        assert by_field["tax_id"]["similarity_score"] == 0.0
        assert by_field["tax_id"]["contribution"] == 0.0
        assert by_field["company_name"]["similarity_score"] == 1.0
        assert by_field["company_name"]["weight"] == 0.30

        assert detail["record_a"]["original_data"]["company_name"] == "Zenith Metals Pvt Ltd"
        assert detail["record_b"]["original_data"]["tax_id"] == "29AACZN7777P1ZB"
        assert detail["record_a"]["normalized"]["tax_id"] == "29AACZM1234P1Z9"
        assert detail["last_run_identifier"].startswith("RUN-")
        assert detail["review_decision"] is None

    def test_renormalization_pair_detail(self, client):
        _upload_dataset(client)
        _run_matching(client)
        detail = self._detail_of(client, 7, 7)  # Sunrise Foods pair

        assert detail["missing_fields"] == ["address", "phone", "tax_id"]
        assert detail["confidence_score"] == 0.7223
        assert len(detail["evidence"]) == 1
        assert detail["evidence"][0]["field_name"] == "company_name"
        assert "Renormalized" in detail["explanation"]
        assert detail["record_a"]["original_data"]["company_name"] == "Sunrise Foods"

    def test_detail_unknown_candidate_returns_404(self, client):
        response = client.get("/api/matching/candidates/99999")
        assert response.status_code == 404
        error = response.json()["error"]
        assert error["code"] == "NOT_FOUND"
        assert error["details"]["candidate_id"] == 99999

    def test_detail_returns_the_higher_scoring_auto_pair(self, client):
        _upload_dataset(client)
        _run_matching(client)
        detail = self._detail_of(client, 2, 1)  # Nimbus exact duplicate

        assert detail["band"] == "auto_match"
        assert detail["recommended_action"] == "auto_merge"
        assert detail["confidence_score"] == 1.0
        assert detail["missing_fields"] == []
        assert detail["conflicting_fields"] == []
        assert detail["safety_flags"] == []
        assert len(detail["evidence"]) == 4
        assert all(item["similarity_score"] == 1.0 for item in detail["evidence"])


def _batch_ids(client) -> dict[str, str]:
    batches = client.get("/api/imports", params={"limit": 100}).json()["data"]["batches"]
    result = {}
    for batch in batches:
        if batch["filename"] == fixture.CRM_FILENAME:
            result[fixture.CRM_LABEL] = batch["batch_identifier"]
        elif batch["filename"] == fixture.ERP_FILENAME:
            result[fixture.ERP_LABEL] = batch["batch_identifier"]
    assert len(result) == 2
    return result


# ----------------------------------------------------------------------
# GET /api/matching/summary
# ----------------------------------------------------------------------
class TestSummaryEndpoint:
    def test_summary_before_any_run(self, client):
        response = client.get("/api/matching/summary")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["last_run"] is None
        assert data["saved_candidates"]["total"] == 0
        assert data["weights"] == {"company_name": 0.30, "address": 0.25, "phone": 0.25, "tax_id": 0.20}
        assert data["thresholds"] == {"auto_merge": 0.90, "review": 0.65}
        assert "refreshed in place" in data["refresh_policy"]

    def test_summary_after_run(self, client):
        _upload_dataset(client)
        _run_matching(client)

        data = client.get("/api/matching/summary").json()["data"]
        assert data["last_run"] is not None
        assert data["last_run"]["pairs_evaluated"] == fixture.EXPECTED_RUN["pairs_evaluated"]
        assert data["saved_candidates"]["total"] == fixture.EXPECTED_RUN["saved_candidates"]
        assert data["saved_candidates"]["by_band"] == {
            "auto_match": fixture.EXPECTED_RUN["auto_match_count"],
            "review": fixture.EXPECTED_RUN["review_count"],
        }
        assert data["saved_candidates"]["by_recommended_action"] == {
            "auto_merge": fixture.EXPECTED_RUN["auto_match_count"],
            "human_review": fixture.EXPECTED_RUN["review_count"],
        }
        assert data["saved_candidates"]["by_decision_status"] == {"pending": 7}

    def test_summary_keeps_last_run_after_filter(self, client):
        identifiers = _upload_dataset(client)
        _run_matching(client)
        _run_matching(client, {"batch_identifiers": [identifiers[fixture.CRM_LABEL]]})

        data = client.get("/api/matching/summary").json()["data"]
        assert data["last_run"]["records_compared"] == 9
        # Persisted candidates from the full run are still counted.
        assert data["saved_candidates"]["total"] == fixture.EXPECTED_RUN["saved_candidates"]


# ----------------------------------------------------------------------
# Stage 2 must keep working alongside Stage 3
# ----------------------------------------------------------------------
class TestStage2Untouched:
    def test_imports_and_matching_coexist(self, client):
        upload = _upload(client, payloads.VALID_CSV, "customers.csv")
        assert upload.status_code == 201
        assert client.get("/api/health").status_code == 200

        run = _run_matching(client)
        assert run.status_code == 200
        assert run.json()["data"]["records_compared"] == 5
        assert run.json()["data"]["pairs_evaluated"] == 0  # five unrelated companies

    def test_health_endpoint_unchanged(self, client):
        response = client.get("/api/health")
        assert response.json() == {
            "status": "ok",
            "service": "TrustGraph API",
            "version": "0.1.0",
            "database": "connected",
        }
