"""Tests for the deterministic entity-resolution engine (Stage 3).

Layers covered:
1. Blocking (pure functions on ComparableRecord - no database).
2. Scoring (pure functions - hand-computed expected values).
3. Confidence bands + safety rules (pure functions, boundary values).
4. Dataset outcomes (the synthetic 18-record dataset through real ingestion
   + real matching against the isolated test database, asserted against the
   EXPECTED outcomes in matching_fixtures.py).
5. Repeat runs (idempotence, refresh policy, decision preservation).
6. Persistence details (candidates, evidence, run rows, audit events).

The expectations in matching_fixtures.py were derived from the dataset design
and independently verified; the engine itself contains no dataset knowledge.
"""

import json

import pytest
from rapidfuzz import fuzz

from app.config import AUTO_MERGE_THRESHOLD, MATCH_WEIGHTS, REVIEW_THRESHOLD
from app.models import AuditEvent, MatchCandidate, MatchEvidence, MatchRun, ReviewDecision
from app.services import matching
from app.services.matching import (
    BAND_AUTO_MATCH,
    BAND_KEEP_SEPARATE,
    BAND_REVIEW,
    MAX_BLOCK_SIZE,
    RULE_CONFLICTING_TAX_ID,
    RULE_SINGLE_FIELD_EVIDENCE,
    assign_band,
    decide_pair,
    generate_blocks,
    generate_candidate_pairs,
    load_comparable_records,
    run_matching,
    score_pair,
)
from tests import matching_fixtures as fixture
from tests import sample_payloads as payloads

# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
_NEXT_ID = iter(range(1, 10_000))


def _rec(
    company_name=None,
    address=None,
    phone=None,
    tax_id=None,
    record_id=None,
) -> matching.ComparableRecord:
    """Build a synthetic ComparableRecord without touching the database."""
    if record_id is None:
        record_id = next(_NEXT_ID)
    return matching.ComparableRecord(
        record_id=record_id,
        source_record_identifier=f"TEST-{record_id:05d}",
        import_batch_id=1,
        company_name=company_name,
        address=address,
        phone=phone,
        tax_id=tax_id,
    )


def _import_dataset(session) -> dict[str, int]:
    """Import both fictional exports through the real ingestion pipeline."""
    batch_ids: dict[str, int] = {}
    for label, filename, content in fixture.BOTH_FILES:
        batch = session_import(session, filename, content, label)
        batch_ids[label] = batch.id
    return batch_ids


def session_import(session, filename: str, content: bytes, source_name: str):
    from app.services.ingestion import process_import

    return process_import(session, filename=filename, content=content, source_name=source_name)


def _record_id_at(session, batch_id: int, row_number: int) -> int:
    """SourceRecord id for the 1-based data row of a batch."""
    from app.models import SourceRecord

    record = (
        session.query(SourceRecord)
        .filter(
            SourceRecord.import_batch_id == batch_id,
            SourceRecord.source_record_identifier.like(f"%-R{row_number:05d}"),
        )
        .one()
    )
    return record.id


def _candidate_for_pair(session, id_a: int, id_b: int) -> MatchCandidate | None:
    low, high = min(id_a, id_b), max(id_a, id_b)
    return (
        session.query(MatchCandidate)
        .filter_by(source_record_id=low, candidate_record_id=high)
        .one_or_none()
    )


# ----------------------------------------------------------------------
# Blocking
# ----------------------------------------------------------------------
class TestBlocking:
    def test_shared_tax_id_creates_pair(self):
        records = [_rec(company_name="Alpha Ltd", tax_id="29AAAAA0000A0A0"),
                   _rec(company_name="Bravo Ltd", tax_id="29AAAAA0000A0A0")]
        assert generate_candidate_pairs(records) != []

    def test_different_tax_id_alone_creates_no_pair(self):
        # Company names share no token, phones absent, tax ids differ.
        records = [_rec(company_name="alpha ltd", tax_id="29AAAAA0000A0A0"),
                   _rec(company_name="bravo gmbh", tax_id="29BBBBB0000B0B0")]
        assert generate_candidate_pairs(records) == []

    def test_shared_phone_creates_pair(self):
        # Same normalized phone, no shared company-name token.
        records = [_rec(company_name="alpha ltd", phone="+919876543210"),
                   _rec(company_name="bravo gmbh", phone="+919876543210")]
        assert generate_candidate_pairs(records) != []

    def test_shared_name_token_creates_pair(self):
        records = [_rec(company_name="galaxy enterprises"),
                   _rec(company_name="galaxy entertainment")]
        assert generate_candidate_pairs(records) != []

    def test_name_prefix_key_catches_spelling_variants(self):
        # No shared complete token, but the 4-character prefix matches.
        records = [_rec(company_name="sunrise foods"),
                   _rec(company_name="sunrize foods")]
        assert generate_candidate_pairs(records) != []

    def test_completely_unrelated_records_never_compared(self):
        records = [
            _rec(company_name="kite aeronautics", phone="+919811122333", tax_id="29AABCK3333R1Z4"),
            _rec(company_name="atlas ceramics", phone="9825076543", tax_id="24AABCA8888D1ZK"),
        ]
        assert generate_candidate_pairs(records) == []

    def test_pairs_are_canonical_unique_and_never_self_pairs(self, db_session):
        _import_dataset(db_session)
        records = load_comparable_records(db_session)
        pairs = generate_candidate_pairs(records)

        assert len(pairs) == len(set(pairs)), "duplicate pairs must never be generated"
        assert all(low < high for low, high in pairs), "pairs must be canonical (A < B)"
        for low, high in pairs:
            assert low != high
        # Eight cross-batch pairs are expected for this dataset.
        assert len(pairs) == fixture.EXPECTED_RUN["pairs_evaluated"]

    def test_oversized_blocks_are_skipped(self):
        big = [_rec(company_name=f"global dynamics {index}") for index in range(MAX_BLOCK_SIZE + 1)]
        assert generate_candidate_pairs(big) == []
        # A small block elsewhere still produces pairs.
        extra = big + [_rec(company_name="zenith metals"), _rec(company_name="zenith alloys")]
        pairs = generate_candidate_pairs(extra)
        assert len(pairs) == 1

    def test_blocks_are_deterministic(self):
        records = [_rec(company_name="acme industrial", tax_id="29ABCDE1234F1Z5"),
                   _rec(company_name="acme industrials", tax_id="29ABCDE1234F1Z5")]
        first = generate_blocks(records)
        second = generate_blocks(list(reversed(records)))
        assert first == second


# ----------------------------------------------------------------------
# Scoring
# ----------------------------------------------------------------------
class TestScoring:
    def test_identical_records_score_one(self):
        score = score_pair(
            _rec(company_name="acme industrial", address="no 12 mg road bangalore 560001",
                 phone="+919876543210", tax_id="29ABCDE1234F1Z5"),
            _rec(company_name="acme industrial", address="no 12 mg road bangalore 560001",
                 phone="+919876543210", tax_id="29ABCDE1234F1Z5"),
        )
        assert score.score == 1.0
        assert score.raw_score == pytest.approx(1.0)
        assert score.available_weight == pytest.approx(1.0)
        assert score.missing_fields == []
        assert score.renormalized is False

    def test_name_similarity_uses_token_sort_ratio(self):
        left = _rec(company_name="acme industrial")
        right = _rec(company_name="acme industrials")
        score = score_pair(left, right)
        name = score.field_evidence[0]
        assert name.field_name == "company_name"
        assert name.similarity == round(fuzz.token_sort_ratio("acme industrial", "acme industrials") / 100.0, 4)
        assert name.method == "token_sort_ratio"
        assert 0.9 < name.similarity < 1.0

    def test_word_order_does_not_matter_for_names(self):
        score = score_pair(_rec(company_name="industrial acme"), _rec(company_name="acme industrial"))
        assert score.field_evidence[0].similarity == 1.0

    def test_identifiers_are_exact_match_or_zero(self):
        # ComparableRecord values are already normalized (normalization happens
        # at import time), so formatting variants never reach the engine.
        left = _rec(company_name="alpha", phone="+919876543210", tax_id="29AAAAA0000A0A0")
        same = _rec(company_name="alpha", phone="+919876543210", tax_id="29AAAAA0000A0A0")
        score = score_pair(left, same)
        phone = next(item for item in score.field_evidence if item.field_name == "phone")
        tax = next(item for item in score.field_evidence if item.field_name == "tax_id")
        assert phone.similarity == 1.0 and phone.method == "exact_match"
        assert tax.similarity == 1.0 and tax.method == "exact_match"

        other = _rec(company_name="alpha", phone="+919876543211", tax_id="29AAAAA0000A0A1")
        score = score_pair(left, other)
        phone = next(item for item in score.field_evidence if item.field_name == "phone")
        tax = next(item for item in score.field_evidence if item.field_name == "tax_id")
        assert phone.similarity == 0.0
        assert tax.similarity == 0.0
        assert score.conflicting_fields == ["tax_id"]

    def test_missing_tax_id_renormalizes_exactly(self):
        # name 1.0 + address 1.0 + phone 1.0, tax missing:
        # raw = 0.30 + 0.25 + 0.25 = 0.80; available = 0.80 -> score 1.0
        left = _rec(company_name="nova labs", address="no 12 mg road bangalore 560001", phone="+919876543210")
        right = _rec(company_name="nova labs", address="no 12 mg road bangalore 560001", phone="+919876543210")
        score = score_pair(left, right)
        assert score.missing_fields == ["tax_id"]
        assert score.available_weight == pytest.approx(0.80)
        assert score.total_weight == pytest.approx(1.0)
        assert score.raw_score == pytest.approx(0.80)
        assert score.score == pytest.approx(1.0)
        assert score.renormalized is True

    def test_renormalization_matches_hand_computed_value(self):
        # name 1.0, address 1.0, phone 0.0 (differs), tax missing:
        # raw = 0.30 + 0.25 + 0.00 = 0.55; score = 0.55 / 0.80 = 0.6875
        left = _rec(company_name="nova labs", address="no 12 mg road bangalore 560001", phone="+919876543210")
        right = _rec(company_name="nova labs", address="no 12 mg road bangalore 560001", phone="+919876543211")
        score = score_pair(left, right)
        assert score.score == pytest.approx(0.6875)

    def test_two_missing_values_never_match(self):
        left = _rec(company_name="alpha ltd")
        right = _rec(company_name="alpha ltd")
        score = score_pair(left, right)
        scored = [item.field_name for item in score.field_evidence]
        assert scored == ["company_name"]
        assert set(score.missing_fields) == {"address", "phone", "tax_id"}
        assert score.available_weight == pytest.approx(0.30)
        assert score.score == pytest.approx(1.0)  # name-only -> 1.0, band rules handle the rest

    def test_missing_tax_id_is_never_a_positive_signal(self):
        left = _rec(company_name="alpha ltd")
        right = _rec(company_name="bravo llc")
        score = score_pair(left, right)
        assert "tax_id" in score.missing_fields
        assert all(item.field_name != "tax_id" for item in score.field_evidence)

    def test_conflicting_tax_id_scores_zero_and_is_flagged(self):
        left = _rec(company_name="alpha ltd", tax_id="29AAAAA0000A0A0")
        right = _rec(company_name="alpha ltd", tax_id="29BBBBB0000B0B0")
        score = score_pair(left, right)
        tax = next(item for item in score.field_evidence if item.field_name == "tax_id")
        assert tax.similarity == 0.0
        assert tax.contribution == 0.0
        assert score.conflicting_fields == ["tax_id"]

    def test_weights_come_from_config(self):
        left = _rec(company_name="alpha", address="x", phone="+911234567890", tax_id="29AAAAA0000A0A0")
        right = _rec(company_name="alpha", address="x", phone="+911234567890", tax_id="29AAAAA0000A0A0")
        score = score_pair(left, right)
        assert {item.field_name: item.weight for item in score.field_evidence} == MATCH_WEIGHTS

    def test_pair_ids_are_canonical(self):
        high = _rec(company_name="alpha", record_id=42)
        low = _rec(company_name="alpha", record_id=7)
        score = score_pair(high, low)
        assert (score.record_a_id, score.record_b_id) == (7, 42)


# ----------------------------------------------------------------------
# Confidence bands + safety rules
# ----------------------------------------------------------------------
class TestConfidenceBandsAndSafetyRules:
    def test_band_boundaries(self):
        two_fields = ["company_name", "address"]
        assert assign_band(0.90, two_fields, [])[0] == BAND_AUTO_MATCH
        assert assign_band(0.8999, two_fields, [])[0] == BAND_REVIEW
        assert assign_band(0.65, two_fields, [])[0] == BAND_REVIEW
        assert assign_band(0.6499, two_fields, [])[0] == BAND_KEEP_SEPARATE
        assert assign_band(1.0, two_fields, [])[0] == BAND_AUTO_MATCH

    def test_thresholds_match_config(self):
        assert AUTO_MERGE_THRESHOLD == 0.90
        assert REVIEW_THRESHOLD == 0.65

    def test_high_score_never_overrides_conflicting_tax_id(self):
        band, action, flags, results, downgraded = assign_band(
            0.99, ["company_name", "address", "phone", "tax_id"], ["tax_id"]
        )
        assert band == BAND_REVIEW
        assert action == "human_review"
        assert RULE_CONFLICTING_TAX_ID in flags
        assert RULE_CONFLICTING_TAX_ID in downgraded
        assert any(result.rule == RULE_CONFLICTING_TAX_ID and result.triggered for result in results)

    def test_conflicting_tax_id_in_review_band_stays_review(self):
        band, _, flags, _, downgraded = assign_band(0.75, ["company_name", "address", "phone", "tax_id"], ["tax_id"])
        assert band == BAND_REVIEW
        assert RULE_CONFLICTING_TAX_ID in flags
        assert downgraded == []  # no downgrade needed - already review

    def test_name_similarity_alone_can_never_auto_merge(self):
        band, action, flags, _, downgraded = assign_band(1.0, ["company_name"], [])
        assert band == BAND_REVIEW
        assert action == "human_review"
        assert RULE_SINGLE_FIELD_EVIDENCE in flags
        assert RULE_SINGLE_FIELD_EVIDENCE in downgraded

    def test_two_independent_fields_allow_auto_merge(self):
        band, action, flags, _, _ = assign_band(0.95, ["company_name", "phone"], [])
        assert band == BAND_AUTO_MATCH
        assert action == "auto_merge"
        assert flags == []

    def test_single_field_rule_flags_review_band_pairs_too(self):
        # Informative flag even when no downgrade was needed.
        _, _, flags, _, downgraded = assign_band(0.70, ["company_name"], [])
        assert RULE_SINGLE_FIELD_EVIDENCE in flags
        assert downgraded == []

    def test_keep_separate_pairs_carry_no_single_field_flag(self):
        _, _, flags, _, _ = assign_band(0.10, ["company_name"], [])
        assert flags == []


# ----------------------------------------------------------------------
# Full dataset through real ingestion + real matching
# ----------------------------------------------------------------------
class TestDatasetOutcomes:
    def test_all_expected_pairs_match_design(self, db_session):
        batch_ids = _import_dataset(db_session)
        run_matching(db_session)

        for expected in fixture.EXPECTED_PAIRS:
            id_a = _record_id_at(db_session, batch_ids[expected["a"][0]], expected["a"][1])
            id_b = _record_id_at(db_session, batch_ids[expected["b"][0]], expected["b"][1])
            candidate = _candidate_for_pair(db_session, id_a, id_b)

            if expected["band"] == BAND_KEEP_SEPARATE:
                # keep_separate pairs are counted by the run, never stored.
                assert candidate is None, expected["story"]
                continue

            assert candidate is not None, expected["story"]
            assert candidate.band == expected["band"], expected["story"]
            assert candidate.recommended_action == (
                "auto_merge" if expected["band"] == BAND_AUTO_MATCH else "human_review"
            ), expected["story"]
            assert json.loads(candidate.safety_flags) == expected["flags"], expected["story"]

    def test_run_stats_match_expected(self, db_session):
        _import_dataset(db_session)
        run = run_matching(db_session)

        assert run.pairs_evaluated == fixture.EXPECTED_RUN["pairs_evaluated"]
        assert run.auto_match_count == fixture.EXPECTED_RUN["auto_match_count"]
        assert run.review_count == fixture.EXPECTED_RUN["review_count"]
        assert run.keep_separate_count == fixture.EXPECTED_RUN["keep_separate_count"]
        assert run.safety_block_count == fixture.EXPECTED_RUN["safety_block_count"]
        assert run.candidates_created == fixture.EXPECTED_RUN["saved_candidates"]
        assert run.candidates_refreshed == 0
        assert run.candidates_preserved == 0
        assert run.records_compared == 18
        assert run.status == "completed"

        saved = db_session.query(MatchCandidate).count()
        assert saved == fixture.EXPECTED_RUN["saved_candidates"]

    def test_unrelated_records_are_never_compared(self, db_session):
        batch_ids = _import_dataset(db_session)
        records = load_comparable_records(db_session)
        pairs = generate_candidate_pairs(records)

        kite = _record_id_at(db_session, batch_ids[fixture.CRM_LABEL], 6)
        atlas = _record_id_at(db_session, batch_ids[fixture.ERP_LABEL], 8)
        for low, high in pairs:
            assert (low, high) != (min(kite, atlas), max(kite, atlas))

        run_matching(db_session)
        assert _candidate_for_pair(db_session, kite, atlas) is None

    def test_exact_duplicate_scores_one(self, db_session):
        batch_ids = _import_dataset(db_session)
        run_matching(db_session)
        id_a = _record_id_at(db_session, batch_ids[fixture.CRM_LABEL], 2)
        id_b = _record_id_at(db_session, batch_ids[fixture.ERP_LABEL], 1)
        candidate = _candidate_for_pair(db_session, id_a, id_b)
        assert candidate.confidence_score == pytest.approx(1.0)
        assert candidate.band == BAND_AUTO_MATCH

    def test_conflicting_tax_candidate_never_auto_merges(self, db_session):
        batch_ids = _import_dataset(db_session)
        run_matching(db_session)
        id_a = _record_id_at(db_session, batch_ids[fixture.CRM_LABEL], 4)
        id_b = _record_id_at(db_session, batch_ids[fixture.ERP_LABEL], 5)
        candidate = _candidate_for_pair(db_session, id_a, id_b)

        assert candidate.band == BAND_REVIEW
        assert candidate.recommended_action == "human_review"
        assert json.loads(candidate.safety_flags) == [RULE_CONFLICTING_TAX_ID]
        assert json.loads(candidate.conflicting_fields) == ["tax_id"]
        assert candidate.confidence_score == pytest.approx(0.80)
        # The rule result is recorded in the explanation (no downgrade needed:
        # the conflicting tax id already caps the score at 0.80 < 0.90).
        assert "Rule CONFLICTING_TAX_ID: TRIGGERED" in candidate.explanation

    def test_missing_field_renormalization_candidate(self, db_session):
        batch_ids = _import_dataset(db_session)
        run_matching(db_session)
        id_a = _record_id_at(db_session, batch_ids[fixture.CRM_LABEL], 7)
        id_b = _record_id_at(db_session, batch_ids[fixture.ERP_LABEL], 7)
        candidate = _candidate_for_pair(db_session, id_a, id_b)

        assert candidate.band == BAND_REVIEW
        assert json.loads(candidate.missing_fields) == ["address", "phone", "tax_id"]
        assert json.loads(candidate.safety_flags) == [RULE_SINGLE_FIELD_EVIDENCE]
        assert "Renormalized" in candidate.explanation
        assert "0.30 of 1.00" in candidate.explanation
        evidence = db_session.query(MatchEvidence).filter_by(match_candidate_id=candidate.id).all()
        assert [item.field_name for item in evidence] == ["company_name"]

    def test_name_only_pair_is_downgraded_from_auto_match(self, db_session):
        batch_ids = _import_dataset(db_session)
        run = run_matching(db_session)
        id_a = _record_id_at(db_session, batch_ids[fixture.CRM_LABEL], 9)
        id_b = _record_id_at(db_session, batch_ids[fixture.ERP_LABEL], 9)
        candidate = _candidate_for_pair(db_session, id_a, id_b)

        # Score is a perfect 1.0 but name-only evidence can never auto-merge.
        assert candidate.confidence_score == pytest.approx(1.0)
        assert candidate.band == BAND_REVIEW
        assert candidate.recommended_action == "human_review"
        assert RULE_SINGLE_FIELD_EVIDENCE in json.loads(candidate.safety_flags)
        assert "SINGLE_FIELD_EVIDENCE" in candidate.explanation
        assert run.safety_block_count == 1

    def test_explanation_shows_the_full_arithmetic(self, db_session):
        batch_ids = _import_dataset(db_session)
        run_matching(db_session)
        id_a = _record_id_at(db_session, batch_ids[fixture.CRM_LABEL], 1)
        id_b = _record_id_at(db_session, batch_ids[fixture.ERP_LABEL], 2)
        candidate = _candidate_for_pair(db_session, id_a, id_b)

        lines = candidate.explanation.splitlines()
        assert any(line.startswith("company_name: 0.9677 x 0.30 = 0.2903") for line in lines)
        assert any(line.startswith("phone: 1.0000 x 0.25 = 0.2500") for line in lines)
        assert any("token_sort_ratio" in line for line in lines)
        assert any(line.startswith("Score 0.978") for line in lines)
        assert any("auto_match" in line for line in lines)

    def test_audit_event_written_per_run(self, db_session):
        _import_dataset(db_session)
        run = run_matching(db_session)

        events = (
            db_session.query(AuditEvent)
            .filter_by(entity_type="match_run", entity_id=run.run_identifier)
            .all()
        )
        assert len(events) == 1
        assert events[0].action == "matching_executed"
        details = json.loads(events[0].details)
        assert details["pairs_evaluated"] == fixture.EXPECTED_RUN["pairs_evaluated"]
        assert details["candidates_created"] == fixture.EXPECTED_RUN["saved_candidates"]

    def test_original_data_untouched_by_matching(self, db_session):
        batch_ids = _import_dataset(db_session)
        run_matching(db_session)

        from app.models import SourceRecord

        for record in db_session.query(SourceRecord).all():
            original = json.loads(record.original_data)
            assert original["company_name"] in (
                "Acme Industrial Pvt Ltd", "Nimbus Supplies",
                "TechNova Solutions Private Limited", "Zenith Metals Pvt Ltd",
                "Galaxy Enterprises", "Kite Aeronautics", "Sunrise Foods",
                "Bluepeak Logistics", "Halcyon Labs",
                "ACME Industrials Private Limited", "Bluepeak Logistics LLP",
                "TechNova Solutions Pvt Ltd", "Zenith Metals",
                "Galaxy Entertainment", "Sunrise Foods & Beverages",
                "Atlas Ceramics",
            ) or original["company_name"] == "Halcyon Labs"


# ----------------------------------------------------------------------
# Repeat runs: safe, idempotent, decision-preserving
# ----------------------------------------------------------------------
class TestRepeatRuns:
    def test_second_run_creates_no_duplicates(self, db_session):
        _import_dataset(db_session)
        first = run_matching(db_session)
        second = run_matching(db_session)

        assert first.candidates_created == fixture.EXPECTED_RUN["saved_candidates"]
        assert second.candidates_created == 0
        assert second.candidates_refreshed == first.candidates_created
        assert second.candidates_preserved == 0
        assert db_session.query(MatchCandidate).count() == fixture.EXPECTED_RUN["saved_candidates"]

    def test_matching_is_deterministic_across_runs(self, db_session):
        _import_dataset(db_session)
        run_matching(db_session)
        first_scores = sorted(
            (candidate.pair_key, candidate.confidence_score, candidate.band)
            for candidate in db_session.query(MatchCandidate).all()
        )

        run_matching(db_session)
        second_scores = sorted(
            (candidate.pair_key, candidate.confidence_score, candidate.band)
            for candidate in db_session.query(MatchCandidate).all()
        )
        assert first_scores == second_scores

    def test_evidence_is_refreshed_not_duplicated(self, db_session):
        _import_dataset(db_session)
        run_matching(db_session)
        # Five 4-field candidates + two name-only candidates = 22 evidence rows.
        evidence_count = db_session.query(MatchEvidence).count()
        assert evidence_count == 5 * 4 + 2

        run_matching(db_session)
        assert db_session.query(MatchEvidence).count() == evidence_count

    def test_decided_candidates_are_preserved_untouched(self, db_session):
        _import_dataset(db_session)
        run_matching(db_session)

        target = db_session.query(MatchCandidate).first()
        decided_score = target.confidence_score
        decided_evidence = db_session.query(MatchEvidence).filter_by(match_candidate_id=target.id).count()
        db_session.add(
            ReviewDecision(
                match_candidate_id=target.id,
                decision="merged",
                reviewer="priya.sharma",
                reason="Confirmed same customer",
            )
        )
        target.decision_status = "auto_merged"
        db_session.commit()

        second = run_matching(db_session)
        assert second.candidates_preserved == 1

        db_session.expire_all()
        assert target.decision_status == "auto_merged"  # human decision kept
        assert target.confidence_score == decided_score
        assert target.updated_at is None  # never refreshed
        assert target.last_run_id != second.id  # not touched by the new run
        assert (
            db_session.query(MatchEvidence).filter_by(match_candidate_id=target.id).count()
            == decided_evidence
        )

    def test_run_identifier_is_unique(self, db_session):
        _import_dataset(db_session)
        first = run_matching(db_session)
        second = run_matching(db_session)
        assert first.run_identifier != second.run_identifier
        assert first.run_identifier.startswith("RUN-")

    def test_matchrun_row_records_weights_and_thresholds(self, db_session):
        _import_dataset(db_session)
        run = run_matching(db_session)

        assert json.loads(run.weights_json) == MATCH_WEIGHTS
        assert json.loads(run.thresholds_json) == {
            "auto_merge": AUTO_MERGE_THRESHOLD,
            "review": REVIEW_THRESHOLD,
        }
        assert json.loads(run.batch_identifiers_json) == []
        assert run.duration_ms >= 0


# ----------------------------------------------------------------------
# Batch filtering + edge cases
# ----------------------------------------------------------------------
class TestBatchFilterAndEdges:
    def test_batch_filter_restricts_the_compared_universe(self, db_session):
        batch_ids = _import_dataset(db_session)

        # Every expected pair is cross-batch, so a CRM-only run finds nothing.
        run = run_matching(db_session, batch_identifiers=[_batch_identifier(db_session, batch_ids[fixture.CRM_LABEL])])
        assert run.records_compared == 9
        assert run.pairs_evaluated == 0
        assert db_session.query(MatchCandidate).count() == 0

    def test_filtered_run_never_deletes_existing_candidates(self, db_session):
        batch_ids = _import_dataset(db_session)
        run_matching(db_session)
        assert db_session.query(MatchCandidate).count() == 7

        run_matching(db_session, batch_identifiers=[_batch_identifier(db_session, batch_ids[fixture.CRM_LABEL])])
        assert db_session.query(MatchCandidate).count() == 7  # untouched

    def test_unknown_batch_filter_compares_nothing(self, db_session):
        _import_dataset(db_session)
        run = run_matching(db_session, batch_identifiers=["IMP-DOESNOTEXIST"])
        assert run.records_compared == 0
        assert run.pairs_evaluated == 0

    def test_run_on_empty_database(self, db_session):
        run = run_matching(db_session)
        assert run.records_compared == 0
        assert run.pairs_evaluated == 0
        assert run.auto_match_count == 0
        assert db_session.query(MatchRun).count() == 1
        assert db_session.query(AuditEvent).filter_by(entity_type="match_run").count() == 1

    def test_run_with_single_record(self, db_session):
        single_csv = b"company_name,address,phone,tax_id,email,website\nSolo Trading Co,1 Road,9820012345,27AABCS1234H1Z9,hi@solo.in,solo.in\n"
        session_import(db_session, "solo.csv", single_csv, "single")
        run = run_matching(db_session)
        assert run.records_compared == 1
        assert run.pairs_evaluated == 0

    def test_failed_records_never_enter_matching(self, db_session):
        # DUPLICATE_ROWS_CSV: 2 valid + 1 failed (duplicate row) record.
        session_import(db_session, "dupes.csv", payloads.DUPLICATE_ROWS_CSV, "with-failures")
        run = run_matching(db_session)
        assert run.records_compared == 2  # the failed duplicate row is excluded

    def test_cascade_delete_removes_candidates_of_deleted_records(self, db_session):
        # Defense in depth: the candidate relationships are wired with
        # all, delete-orphan on both sides of the pair.
        batch_ids = _import_dataset(db_session)
        run_matching(db_session)
        from app.models import ImportBatch, SourceRecord

        batch = db_session.get(ImportBatch, batch_ids[fixture.ERP_LABEL])
        db_session.delete(batch)
        db_session.commit()
        remaining_candidates = db_session.query(MatchCandidate).count()
        assert remaining_candidates == 0


def _batch_identifier(session, batch_id: int) -> str:
    from app.models import ImportBatch

    return session.get(ImportBatch, batch_id).batch_identifier
