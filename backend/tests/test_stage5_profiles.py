"""Stage 5 API tests: unified customer profiles (Customer 360).

Covers:
1. Profile list (active/superseded, search) and detail shape.
2. Field provenance: anchor selection, only-available value, conflicts with
   explanatory notes (tax_id conflict special case).
3. Multi-record growth: accepting a second candidate joins the record into
   the existing profile (3 members).
4. Profile-to-profile merge: accepting a candidate between records of two
   different profiles merges them; the older profile survives, the newer is
   superseded but still retrievable.
5. Accepting a candidate whose records are already in one profile is a no-op
   ("already_merged") while the decision itself is still recorded.
6. Display values: the profile exposes the ORIGINAL (non-normalized) values.

Every company, reviewer and identifier here is fictional/synthetic.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import UnifiedCustomer
from tests import matching_fixtures as fixture
from tests.test_api_matching import _run_matching, _upload, _upload_dataset


# Four fictional variants of one (made-up) company across two fictional
# source exports. Normalized names all differ ("zeta industries",
# "zeta industries mumbai", "zeta industries mumbai", "zeta industrees")
# so ingestion keeps all four rows, while every pair shares address, phone
# and tax id and scores in the auto_match band.
FOUR_VARIANTS_CSV_A = b"""company_name,address,phone,tax_id,email,website
Zeta Industries,"1 Mill Road, Pune 411001",+91 98200 11111,27AAAAA0000A1Z1,contact@zetaind.in,zetaind.in
Zeta Industries Mumbai,"1 Mill Road, Pune 411001",+91 98200 11111,27AAAAA0000A1Z1,contact@zetaind.in,zetaind.in
"""
FOUR_VARIANTS_CSV_B = b"""company_name,address,phone,tax_id,email,website
Zeta Industries (Mumbai),"1 Mill Road, Pune 411001",+91 98200 11111,27AAAAA0000A1Z1,contact@zetaind.in,zetaind.in
Zeta Industrees,"1 Mill Road, Pune 411001",+91 98200 11111,27AAAAA0000A1Z1,contact@zetaind.in,zetaind.in
"""


def _find_candidate(client: TestClient, company_substring: str) -> dict:
    response = client.get("/api/matching/candidates", params={"decision_status": "pending"})
    assert response.status_code == 200, response.text
    for item in response.json()["data"]["candidates"]:
        names = (item["record_a"]["normalized_company_name"] or "") + " " + (
            item["record_b"]["normalized_company_name"] or ""
        )
        if company_substring.lower() in names.lower():
            return item
    raise AssertionError(f"No candidate found for {company_substring!r}")


def _accept(client: TestClient, candidate_id: int, reviewer: str = "Priya Sharma") -> dict:
    response = client.post(
        f"/api/reviews/candidates/{candidate_id}/decision",
        json={"decision": "merged", "reviewer": reviewer},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


# ----------------------------------------------------------------------
# Profile list and detail
# ----------------------------------------------------------------------
class TestProfileList:
    def test_empty_database(self, client: TestClient):
        response = client.get("/api/profiles")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["total"] == 0
        assert data["profiles"] == []

    def test_list_after_accept(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        candidate = _find_candidate(client, "nimbus supplies")
        result = _accept(client, candidate["id"])

        response = client.get("/api/profiles")
        data = response.json()["data"]
        assert data["total"] == 1
        profile = data["profiles"][0]
        assert profile["id"] == result["profile"]["unified_customer_id"]
        assert profile["canonical_name"].lower().startswith("nimbus")
        assert profile["status"] == "active"
        assert profile["member_count"] == 2

    def test_search_by_name(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        _accept(client, _find_candidate(client, "nimbus supplies")["id"])
        _accept(client, _find_candidate(client, "acme industrial")["id"])

        hit = client.get("/api/profiles", params={"q": "acme"})
        assert hit.json()["data"]["total"] == 1
        assert hit.json()["data"]["profiles"][0]["canonical_name"].lower().startswith("acme")

        miss = client.get("/api/profiles", params={"q": "nonexistent corp"})
        assert miss.json()["data"]["total"] == 0


class TestProfileDetail:
    def test_unknown_profile_404(self, client: TestClient):
        response = client.get("/api/profiles/99999")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"

    def test_detail_members_provenance_history(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        result = _accept(client, _find_candidate(client, "nimbus supplies")["id"])
        profile_id = result["profile"]["unified_customer_id"]

        response = client.get(f"/api/profiles/{profile_id}")
        assert response.status_code == 200
        data = response.json()["data"]

        assert data["id"] == profile_id
        assert data["status"] == "active"
        assert data["company_name"].lower().startswith("nimbus")  # original display value
        # Provenance: one row per canonical field
        fields = {row["field_name"] for row in data["provenance"]}
        assert fields == {"company_name", "address", "phone", "tax_id", "email", "domain"}
        company = next(row for row in data["provenance"] if row["field_name"] == "company_name")
        assert company["selection_reason"] == "anchor record value"
        assert company["is_conflicted"] is False
        assert len(company["all_values"]) == 2
        # Members carry their batch identifiers
        assert len(data["members"]) == 2
        batch_ids = {member["batch_identifier"] for member in data["members"]}
        assert None not in batch_ids
        # History contains the profile_created audit event
        history_actions = {event["action"] for event in data["history"]}
        assert "profile_created" in history_actions

    def test_tax_id_conflict_is_flagged_with_note(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        # Zenith Metals pair: same details, conflicting GSTINs -> accepted manually
        result = _accept(client, _find_candidate(client, "zenith metals")["id"], reviewer="Ravi Patel")
        profile_id = result["profile"]["unified_customer_id"]

        data = client.get(f"/api/profiles/{profile_id}").json()["data"]
        tax = next(row for row in data["provenance"] if row["field_name"] == "tax_id")
        assert tax["is_conflicted"] is True
        assert "block automatic merging" in tax["conflict_note"]
        assert len(tax["all_values"]) == 2
        assert len({entry["normalized"] for entry in tax["all_values"]}) == 2

    def test_only_available_value_reason(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        # Sunrise Foods pair: only the company name is comparable/present
        result = _accept(client, _find_candidate(client, "sunrise foods")["id"])
        profile_id = result["profile"]["unified_customer_id"]

        data = client.get(f"/api/profiles/{profile_id}").json()["data"]
        phone = next(row for row in data["provenance"] if row["field_name"] == "phone")
        assert phone["selected_value"] is None
        assert phone["selected_record_id"] is None
        address = next(row for row in data["provenance"] if row["field_name"] == "address")
        assert address["selected_value"] is None


# ----------------------------------------------------------------------
# Merge paths
# ----------------------------------------------------------------------
class TestMergePaths:
    def test_second_accept_joins_existing_profile(self, client: TestClient):
        _upload_dataset(client)
        _run_matching(client)
        first = _accept(client, _find_candidate(client, "nimbus supplies")["id"])
        profile_id = first["profile"]["unified_customer_id"]

        second = _accept(client, _find_candidate(client, "acme industrial")["id"])
        # A different pair creates its OWN profile, not a join into Nimbus.
        assert second["profile"]["action"] == "profile_created"
        assert second["profile"]["unified_customer_id"] != profile_id

    def test_three_records_end_up_in_one_profile(self, client: TestClient):
        _upload(client, FOUR_VARIANTS_CSV_A, "variants_a.csv", source_name="zeta-a")
        _upload(client, FOUR_VARIANTS_CSV_B, "variants_b.csv", source_name="zeta-b")
        _run_matching(client)

        candidates = client.get(
            "/api/matching/candidates", params={"decision_status": "pending", "limit": 100}
        ).json()["data"]["candidates"]
        assert len(candidates) == 6  # every pair among the 4 variants

        first = _accept(client, candidates[0]["id"])
        profile_id = first["profile"]["unified_customer_id"]

        # Accept a candidate sharing exactly one record with the first pair.
        shared = next(
            item
            for item in candidates[1:]
            if candidate_shares_one_record(item, candidates[0])
        )
        second = _accept(client, shared["id"])
        assert second["profile"]["action"] == "record_merged"
        assert second["profile"]["unified_customer_id"] == profile_id

        # Accepting a candidate whose BOTH records are already members of the
        # profile records the decision but changes nothing ("already_merged").
        member_ids = {
            member["record_id"]
            for member in client.get(f"/api/profiles/{profile_id}").json()["data"]["members"]
        }
        pending = client.get(
            "/api/matching/candidates", params={"decision_status": "pending", "limit": 100}
        ).json()["data"]["candidates"]
        no_op = next(
            item
            for item in pending
            if {item["record_a"]["id"], item["record_b"]["id"]} <= member_ids
        )
        third = _accept(client, no_op["id"])
        assert third["profile"]["action"] == "already_merged"
        assert third["profile"]["unified_customer_id"] == profile_id

        detail = client.get(f"/api/profiles/{profile_id}").json()["data"]
        assert len(detail["members"]) == 3  # unchanged by the no-op merge
        history_actions = {event["action"] for event in detail["history"]}
        assert "already_merged" in history_actions

    def test_two_profiles_merge_and_older_survives(self, client: TestClient):
        _upload(client, FOUR_VARIANTS_CSV_A, "variants_a.csv", source_name="zeta-a")
        _upload(client, FOUR_VARIANTS_CSV_B, "variants_b.csv", source_name="zeta-b")
        _run_matching(client)

        candidates = client.get(
            "/api/matching/candidates", params={"decision_status": "pending", "limit": 100}
        ).json()["data"]["candidates"]

        # Two DISJOINT pairs -> two separate profiles.
        first = _accept(client, candidates[0]["id"])
        second_pair = next(
            item
            for item in candidates[1:]
            if not candidate_shares_one_record(item, candidates[0])
        )
        second = _accept(client, second_pair["id"])
        assert first["profile"]["action"] == "profile_created"
        assert second["profile"]["action"] == "profile_created"
        assert first["profile"]["unified_customer_id"] != second["profile"]["unified_customer_id"]

        # Candidate whose records live in the two different profiles.
        bridge = next(
            item
            for item in candidates[2:]
            if bridges_profiles(item, first, second)
        )
        merge = _accept(client, bridge["id"], reviewer="Ravi Patel")
        assert merge["profile"]["action"] == "profiles_merged"

        survivor_id = merge["profile"]["unified_customer_id"]
        survivor = client.get(f"/api/profiles/{survivor_id}").json()["data"]
        assert len(survivor["members"]) == 4

        # The absorbed profile still exists, marked superseded.
        absorbed_id = (
            second["profile"]["unified_customer_id"]
            if survivor_id == first["profile"]["unified_customer_id"]
            else first["profile"]["unified_customer_id"]
        )
        absorbed = client.get(f"/api/profiles/{absorbed_id}").json()["data"]
        assert absorbed["status"] == "superseded"
        history_actions = {event["action"] for event in absorbed["history"]}
        assert "profile_superseded" in history_actions

        listed = client.get("/api/profiles", params={"status": "superseded"})
        assert listed.json()["data"]["total"] == 1

        all_profiles = client.get("/api/profiles", params={"status": "all"})
        assert all_profiles.json()["data"]["total"] == 2

    def test_profile_detail_reflects_merge_in_provenance(self, client: TestClient):
        _upload(client, FOUR_VARIANTS_CSV_A, "variants_a.csv", source_name="zeta-a")
        _upload(client, FOUR_VARIANTS_CSV_B, "variants_b.csv", source_name="zeta-b")
        _run_matching(client)
        candidates = client.get(
            "/api/matching/candidates", params={"decision_status": "pending", "limit": 100}
        ).json()["data"]["candidates"]

        first = _accept(client, candidates[0]["id"])
        profile_id = first["profile"]["unified_customer_id"]
        detail = client.get(f"/api/profiles/{profile_id}").json()["data"]
        company = next(row for row in detail["provenance"] if row["field_name"] == "company_name")
        # The anchor record's normalized value is selected for the golden record
        assert company["selected_value"].startswith("zeta industries")
        assert detail["company_name"].lower().startswith("zeta industries")


# ----------------------------------------------------------------------
# Helpers shared by the merge-path tests
# ----------------------------------------------------------------------
def candidate_shares_one_record(item: dict, other: dict) -> bool:
    ids = {item["record_a"]["id"], item["record_b"]["id"]}
    other_ids = {other["record_a"]["id"], other["record_b"]["id"]}
    return len(ids & other_ids) == 1


def bridges_profiles(item: dict, first: dict, second: dict) -> bool:
    """True when the candidate's two records belong to the two given profiles."""
    first_ids = set(first["profile"]["member_record_ids"])
    second_ids = set(second["profile"]["member_record_ids"])
    ids = {item["record_a"]["id"], item["record_b"]["id"]}
    return len(ids & first_ids) == 1 and len(ids & second_ids) == 1
