"""Stage 5 API tests: review queue and review decisions.

Covers:
1. Review queue listing (default pending, band filter, counts, decided items).
2. Accept Match (merged): profile creation with 2 members + provenance +
   audit events; candidate status becomes auto_merged.
3. Reject Match (not_same) and Keep Separate (needs_more_info): statuses,
   no profile change.
4. Duplicate decision protection (409), invalid decision (400), unknown
   candidate (404), missing reviewer (400).
5. Re-running matching preserves recorded decisions (candidates_preserved).

Every company, reviewer and identifier here is fictional/synthetic.
"""

import json

from app.models import (
    AuditEvent,
    MatchCandidate,
    ProfileFieldProvenance,
    ProfileMember,
    ReviewDecision,
    UnifiedCustomer,
)
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests import matching_fixtures as fixture
from tests.test_api_matching import _run_matching, _upload, _upload_dataset


def _find_candidate(client: TestClient, company_substring: str, band: str | None = None) -> dict:
    """Find one candidate whose record A or B company name matches."""
    params = {"decision_status": "pending"}
    if band:
        params["band"] = band
    response = client.get("/api/matching/candidates", params=params)
    assert response.status_code == 200, response.text
    for item in response.json()["data"]["candidates"]:
        names = (item["record_a"]["normalized_company_name"] or "") + " " + (
            item["record_b"]["normalized_company_name"] or ""
        )
        if company_substring.lower() in names.lower():
            return item
    raise AssertionError(f"No candidate found for {company_substring!r}")


# ----------------------------------------------------------------------
# GET /api/reviews/queue
# ----------------------------------------------------------------------
class TestReviewQueue:
    def test_queue_on_empty_database(self, client: TestClient):
        response = client.get("/api/reviews/queue")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["total"] == 0
        assert data["items"] == []
        assert data["counts"] == {}

    def test_queue_defaults_to_pending_pairs(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        response = client.get("/api/reviews/queue")

        assert response.status_code == 200
        data = response.json()["data"]
        # 7 stored candidates (4 auto_match + 3 review), all pending
        assert data["total"] == 7
        assert len(data["items"]) == 7
        assert data["counts"].get("pending") == 7
        for item in data["items"]:
            assert item["decision_status"] == "pending"
            assert item["review_decision"] is None

    def test_queue_band_filter_and_counts(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        response = client.get("/api/reviews/queue", params={"band": "review"})

        data = response.json()["data"]
        assert data["total"] == 3  # Zenith, Sunrise, Halcyon pairs
        for item in data["items"]:
            assert item["band"] == "review"

    def test_queue_shows_decided_items_when_asked(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        candidate = _find_candidate(client, "nimbus")
        decision = client.post(
            f"/api/reviews/candidates/{candidate['id']}/decision",
            json={"decision": "merged", "reviewer": "Priya Sharma"},
        )
        assert decision.status_code == 201, decision.text

        decided = client.get("/api/reviews/queue", params={"decision_status": "auto_merged"})
        assert decided.json()["data"]["total"] == 1
        item = decided.json()["data"]["items"][0]
        assert item["review_decision"]["decision"] == "merged"
        assert item["review_decision"]["reviewer"] == "Priya Sharma"

        pending = client.get("/api/reviews/queue", params={"decision_status": "pending"})
        assert pending.json()["data"]["total"] == 6


# ----------------------------------------------------------------------
# POST /api/reviews/candidates/{id}/decision
# ----------------------------------------------------------------------
class TestRecordDecision:
    def test_accept_match_creates_profile(self, client: TestClient, db_session: Session):
        _upload_dataset(client)
        _run_matching(client)
        candidate = _find_candidate(client, "nimbus supplies")

        response = client.post(
            f"/api/reviews/candidates/{candidate['id']}/decision",
            json={"decision": "merged", "reviewer": "Priya Sharma", "reason": "Same GSTIN and address"},
        )

        assert response.status_code == 201, response.text
        data = response.json()["data"]
        assert data["decision_status"] == "auto_merged"
        assert data["decision"]["decision"] == "merged"
        assert data["decision"]["reviewer"] == "Priya Sharma"
        assert data["decision"]["reason"] == "Same GSTIN and address"
        assert data["profile"] is not None
        assert data["profile"]["action"] == "profile_created"
        assert len(data["profile"]["member_record_ids"]) == 2

        profile_id = data["profile"]["unified_customer_id"]
        profile = db_session.query(UnifiedCustomer).filter_by(id=profile_id).one()
        assert profile.status == "active"
        assert profile.anchor_record_id == min(data["profile"]["member_record_ids"])

        members = db_session.query(ProfileMember).filter_by(unified_customer_id=profile_id).all()
        assert len(members) == 2
        link_types = {member.link_type for member in members}
        assert link_types == {"anchor", "approved"}

        provenance = (
            db_session.query(ProfileFieldProvenance)
            .filter_by(unified_customer_id=profile_id)
            .all()
        )
        assert len(provenance) == 6  # six canonical fields

        decision_row = (
            db_session.query(ReviewDecision)
            .filter_by(match_candidate_id=candidate["id"])
            .one()
        )
        assert decision_row.decision == "merged"

        actions = {
            row.action
            for row in db_session.query(AuditEvent)
            .filter(AuditEvent.entity_id == str(candidate["id"])).all()
        }
        assert "review_decision_recorded" in actions
        profile_actions = {
            row.action
            for row in db_session.query(AuditEvent)
            .filter(
                AuditEvent.entity_type == "unified_customer",
                AuditEvent.entity_id == str(profile_id),
            ).all()
        }
        assert "profile_created" in profile_actions

    def test_accept_match_is_idempotent_blocked_by_409(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        candidate = _find_candidate(client, "nimbus supplies")
        first = client.post(
            f"/api/reviews/candidates/{candidate['id']}/decision",
            json={"decision": "merged", "reviewer": "Priya Sharma"},
        )
        assert first.status_code == 201

        second = client.post(
            f"/api/reviews/candidates/{candidate['id']}/decision",
            json={"decision": "not_same", "reviewer": "Other Reviewer"},
        )
        assert second.status_code == 409
        error = second.json()["error"]
        assert error["code"] == "DECISION_ALREADY_RECORDED"
        assert error["details"]["existing_decision"]["decision"] == "merged"

    def test_invalid_decision_value_rejected(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        candidate = _find_candidate(client, "nimbus supplies")
        response = client.post(
            f"/api/reviews/candidates/{candidate['id']}/decision",
            json={"decision": "auto_merge_now", "reviewer": "Priya Sharma"},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INVALID_DECISION"

    def test_unknown_candidate_404(self, client: TestClient):
        response = client.post(
            "/api/reviews/candidates/99999/decision",
            json={"decision": "merged", "reviewer": "Priya Sharma"},
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"

    def test_blank_reviewer_rejected(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        candidate = _find_candidate(client, "nimbus supplies")
        response = client.post(
            f"/api/reviews/candidates/{candidate['id']}/decision",
            json={"decision": "merged", "reviewer": "   "},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "REVIEWER_REQUIRED"

    def test_reject_match_records_no_profile(self, client: TestClient, db_session: Session):
        _upload_dataset(client)
        _run_matching(client)
        candidate = _find_candidate(client, "zenith metals")  # conflicting tax IDs

        response = client.post(
            f"/api/reviews/candidates/{candidate['id']}/decision",
            json={"decision": "not_same", "reviewer": "Ravi Patel", "reason": "Different GSTIN"},
        )

        assert response.status_code == 201
        data = response.json()["data"]
        assert data["decision_status"] == "rejected"
        assert data["profile"] is None
        assert db_session.query(UnifiedCustomer).count() == 0

    def test_keep_separate_returns_candidate_to_review(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        candidate = _find_candidate(client, "sunrise foods")

        response = client.post(
            f"/api/reviews/candidates/{candidate['id']}/decision",
            json={"decision": "needs_more_info", "reviewer": "Ravi Patel"},
        )

        assert response.status_code == 201
        assert response.json()["data"]["decision_status"] == "review"

    def test_auto_match_candidate_can_be_confirmed(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        candidate = _find_candidate(client, "acme industrial", band="auto_match")
        response = client.post(
            f"/api/reviews/candidates/{candidate['id']}/decision",
            json={"decision": "merged", "reviewer": "Priya Sharma"},
        )
        assert response.status_code == 201
        assert response.json()["data"]["profile"]["action"] == "profile_created"

    def test_rerun_matching_preserves_decisions(self, client: TestClient, db_session: Session):
        _upload_dataset(client)
        _run_matching(client)
        candidate = _find_candidate(client, "nimbus supplies")
        decision = client.post(
            f"/api/reviews/candidates/{candidate['id']}/decision",
            json={"decision": "merged", "reviewer": "Priya Sharma"},
        )
        assert decision.status_code == 201
        profile_id = decision.json()["data"]["profile"]["unified_customer_id"]

        rerun = _run_matching(client)
        assert rerun.status_code == 200
        assert rerun.json()["data"]["candidates_preserved"] >= 1

        candidate_row = db_session.query(MatchCandidate).filter_by(
            id=candidate["id"]
        ).one()
        assert candidate_row.decision_status == "auto_merged"
        assert candidate_row.review_decision is not None
        profile = db_session.query(UnifiedCustomer).filter_by(id=profile_id).one()
        assert profile.status == "active"
