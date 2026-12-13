"""Stage 5 API tests: dashboard stats, knowledge graph, audit trail, config.

Covers:
1. GET /api/stats/overview: honest zeros on an empty database, real
   aggregates after import + matching + review, growth series, activity
   lists, last run.
2. GET /api/graph: nodes and edges derived only from real rows (customers,
   member records, membership edges, stored candidate edges), record
   inclusion toggle, focus by customer, unknown customer -> empty graph.
3. GET /api/audit/events: newest first, filters (entity_type, action,
   entity_id, q search), envelope shape.
4. GET /api/config: real configuration values (weights, thresholds, limits,
   decision vocabulary) - read-only facts, not invented.

Every company, reviewer and identifier here is fictional/synthetic.
"""

import json

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import config as app_config
from tests import matching_fixtures as fixture
from tests.test_api_matching import _run_matching, _upload_dataset


def _setup_dataset(client: TestClient) -> None:
    _upload_dataset(client)
    _run_matching(client)


# ----------------------------------------------------------------------
# GET /api/stats/overview
# ----------------------------------------------------------------------
class TestStatsOverview:
    def test_empty_database_reports_honest_zeros(self, client: TestClient):
        response = client.get("/api/stats/overview")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["import_batches"] == 0
        assert data["source_records"] == 0
        assert data["valid_records"] == 0
        assert data["failed_records"] == 0
        assert data["unified_customers"] == 0
        assert data["candidates_total"] == 0
        assert data["candidates_pending"] == 0
        assert data["pending_reviews"] == 0
        assert data["completed_reviews"] == 0
        assert data["import_activity"] == []
        assert data["matching_activity"] == []
        assert data["growth_series"] == []
        assert data["recent_audit"] == []
        assert data["last_run"] is None

    def test_aggregates_after_import_and_matching(self, client: TestClient):
        _setup_dataset(client)
        response = client.get("/api/stats/overview")

        data = response.json()["data"]
        assert data["import_batches"] == 2
        assert data["source_records"] == 18
        assert data["valid_records"] == 18
        assert data["failed_records"] == 0
        assert data["candidates_total"] == 7  # keep_separate pairs are not stored
        assert data["candidates_pending"] == 7
        assert data["auto_match_candidates"] == 4
        assert data["review_candidates"] == 3
        assert data["pending_reviews"] == 3  # review-band pending pairs
        assert data["completed_reviews"] == 0
        assert data["candidates_by_band"] == {"auto_match": 4, "review": 3}
        assert data["last_run"]["records_compared"] == 18

        # Growth series: cumulative valid records per import batch
        assert len(data["growth_series"]) == 2
        assert data["growth_series"][-1]["cumulative_records"] == 18
        assert data["growth_series"][-1]["records"] == 9

        assert len(data["import_activity"]) == 2
        assert len(data["matching_activity"]) == 1
        assert len(data["recent_audit"]) >= 2

    def test_stats_reflect_review_decisions(self, client: TestClient):
        _setup_dataset(client)
        candidates = client.get(
            "/api/matching/candidates", params={"decision_status": "pending", "limit": 100}
        ).json()["data"]["candidates"]
        nimbus = next(
            item
            for item in candidates
            if "nimbus" in ((item["record_a"]["normalized_company_name"] or "") + (item["record_b"]["normalized_company_name"] or "")).lower()
        )
        accepted = client.post(
            f"/api/reviews/candidates/{nimbus['id']}/decision",
            json={"decision": "merged", "reviewer": "Priya Sharma"},
        )
        assert accepted.status_code == 201
        zenith = next(
            item
            for item in candidates
            if "zenith" in ((item["record_a"]["normalized_company_name"] or "") + (item["record_b"]["normalized_company_name"] or "")).lower()
        )
        rejected = client.post(
            f"/api/reviews/candidates/{zenith['id']}/decision",
            json={"decision": "not_same", "reviewer": "Ravi Patel"},
        )
        assert rejected.status_code == 201

        data = client.get("/api/stats/overview").json()["data"]
        assert data["unified_customers"] == 1
        assert data["completed_reviews"] == 2
        assert data["decisions"] == {"merged": 1, "not_same": 1}
        assert data["candidates_pending"] == 5
        assert data["pending_reviews"] == 2  # one review-band pair decided, two left

    def test_growth_series_reflects_failed_records(self, client: TestClient):
        # One valid row + one failed row (missing company name)
        csv_content = (
            b"company_name,address,phone\n"
            b"Valida Industries,10 Park Road,9820011111\n"
            b",,9820022222\n"
        )
        upload = client.post(
            "/api/imports/upload",
            files={"file": ("mixed.csv", csv_content, "text/csv")},
            data={"source_name": "mixed-source"},
        )
        assert upload.status_code == 201
        data = client.get("/api/stats/overview").json()["data"]
        assert data["source_records"] == 2
        assert data["valid_records"] == 1
        assert data["failed_records"] == 1
        assert data["growth_series"][-1]["records"] == 1


# ----------------------------------------------------------------------
# GET /api/graph
# ----------------------------------------------------------------------
class TestKnowledgeGraph:
    def test_empty_database(self, client: TestClient):
        response = client.get("/api/graph")
        assert response.status_code == 200
        assert response.json()["data"]["nodes"] == []
        assert response.json()["data"]["edges"] == []

    def test_graph_after_import_and_match(self, client: TestClient):
        _setup_dataset(client)
        response = client.get("/api/graph")

        data = response.json()["data"]
        # No profiles yet: only record nodes exist? No - records appear only
        # as profile members; with zero profiles the graph is empty.
        assert data["nodes"] == []
        assert data["edges"] == []

    def test_graph_contains_customer_members_and_candidate_edge(self, client: TestClient):
        _setup_dataset(client)
        candidates = client.get(
            "/api/matching/candidates", params={"decision_status": "pending", "limit": 100}
        ).json()["data"]["candidates"]
        nimbus = next(
            item
            for item in candidates
            if "nimbus" in ((item["record_a"]["normalized_company_name"] or "") + (item["record_b"]["normalized_company_name"] or "")).lower()
        )
        accepted = client.post(
            f"/api/reviews/candidates/{nimbus['id']}/decision",
            json={"decision": "merged", "reviewer": "Priya Sharma"},
        )
        profile_id = accepted.json()["data"]["profile"]["unified_customer_id"]

        data = client.get("/api/graph").json()["data"]
        kinds = {node["kind"] for node in data["nodes"]}
        assert kinds == {"customer", "record"}
        customers = [node for node in data["nodes"] if node["kind"] == "customer"]
        records = [node for node in data["nodes"] if node["kind"] == "record"]
        assert len(customers) == 1
        assert customers[0]["customer_id"] == profile_id
        assert customers[0]["member_count"] == 2
        assert len(records) == 2

        edge_kinds = {edge["kind"] for edge in data["edges"]}
        assert edge_kinds == {"member", "candidate"}
        member_edges = [edge for edge in data["edges"] if edge["kind"] == "member"]
        assert len(member_edges) == 2
        candidate_edges = [edge for edge in data["edges"] if edge["kind"] == "candidate"]
        assert len(candidate_edges) == 1
        assert candidate_edges[0]["band"] == "auto_match"
        assert candidate_edges[0]["decision_status"] == "auto_merged"
        assert candidate_edges[0]["score"] == nimbus["confidence_score"]

    def test_graph_without_record_nodes(self, client: TestClient):
        _setup_dataset(client)
        candidates = client.get(
            "/api/matching/candidates", params={"decision_status": "pending", "limit": 100}
        ).json()["data"]["candidates"]
        nimbus = next(
            item
            for item in candidates
            if "nimbus" in ((item["record_a"]["normalized_company_name"] or "") + (item["record_b"]["normalized_company_name"] or "")).lower()
        )
        accepted = client.post(
            f"/api/reviews/candidates/{nimbus['id']}/decision",
            json={"decision": "merged", "reviewer": "Priya Sharma"},
        )
        profile_id = accepted.json()["data"]["profile"]["unified_customer_id"]

        data = client.get("/api/graph", params={"include_records": False}).json()["data"]
        kinds = {node["kind"] for node in data["nodes"]}
        assert kinds == {"customer"}
        # The Nimbus record pair belongs to ONE profile -> no customer-to-customer edge.
        assert data["edges"] == []

    def test_graph_focus_on_unknown_customer_is_empty(self, client: TestClient):
        _setup_dataset(client)
        data = client.get("/api/graph", params={"customer_id": 99999}).json()["data"]
        assert data["nodes"] == []
        assert data["edges"] == []


# ----------------------------------------------------------------------
# GET /api/audit/events
# ----------------------------------------------------------------------
class TestAuditEvents:
    def test_empty_database(self, client: TestClient):
        response = client.get("/api/audit/events")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["total"] == 0
        assert data["events"] == []

    def test_real_operations_are_audited_and_filterable(self, client: TestClient):
        _setup_dataset(client)
        candidates = client.get(
            "/api/matching/candidates", params={"decision_status": "pending", "limit": 100}
        ).json()["data"]["candidates"]
        nimbus = next(
            item
            for item in candidates
            if "nimbus" in ((item["record_a"]["normalized_company_name"] or "") + (item["record_b"]["normalized_company_name"] or "")).lower()
        )
        accepted = client.post(
            f"/api/reviews/candidates/{nimbus['id']}/decision",
            json={"decision": "merged", "reviewer": "Priya Sharma"},
        )
        profile_id = accepted.json()["data"]["profile"]["unified_customer_id"]

        all_events = client.get("/api/audit/events", params={"limit": 100}).json()["data"]
        actions = {event["action"] for event in all_events["events"]}
        assert {"import_completed", "matching_executed", "review_decision_recorded"} <= actions

        # Filter by entity_type
        imports = client.get("/api/audit/events", params={"entity_type": "import_batch"}).json()["data"]
        assert imports["total"] == 2
        assert all(event["entity_type"] == "import_batch" for event in imports["events"])

        # Filter by action
        decisions = client.get(
            "/api/audit/events", params={"entity_type": "match_candidate", "action": "review_decision_recorded"}
        ).json()["data"]
        assert decisions["total"] == 1
        assert decisions["events"][0]["actor"] == "Priya Sharma"
        assert decisions["events"][0]["details"]["decision"] == "merged"

        # Filter by entity_id (the profile events)
        profile_events = client.get(
            "/api/audit/events",
            params={"entity_type": "unified_customer", "entity_id": str(profile_id)},
        ).json()["data"]
        assert profile_events["total"] >= 1
        assert {event["action"] for event in profile_events["events"]} == {"profile_created"}

        # Free-text search over details JSON (import events carry the filename)
        by_name = client.get("/api/audit/events", params={"q": "crm"}).json()["data"]
        assert by_name["total"] >= 1

        # Newest first
        created = [event["created_at"] for event in all_events["events"]]
        assert created == sorted(created, reverse=True)


# ----------------------------------------------------------------------
# GET /api/config
# ----------------------------------------------------------------------
class TestConfigEndpoint:
    def test_returns_real_configuration_values(self, client: TestClient):
        response = client.get("/api/config")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["match_weights"] == app_config.MATCH_WEIGHTS
        assert data["thresholds"] == {
            "auto_merge": app_config.AUTO_MERGE_THRESHOLD,
            "review": app_config.REVIEW_THRESHOLD,
        }
        assert data["max_upload_size_mb"] == app_config.MAX_UPLOAD_SIZE_MB
        assert data["allowed_upload_extensions"] == sorted(app_config.ALLOWED_UPLOAD_EXTENSIONS)
        assert data["database_engine"] == "sqlite"
        assert data["api_version"] == app_config.API_VERSION
        assert data["decision_values"] == ["merged", "not_same", "needs_more_info"]
        assert data["max_block_size"] == 50

    def test_weights_sum_to_one(self, client: TestClient):
        data = client.get("/api/config").json()["data"]
        assert abs(sum(data["match_weights"].values()) - 1.0) < 1e-9
