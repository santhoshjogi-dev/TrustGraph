"""Deterministic customer entity-resolution engine (Stage 3).

This module compares imported source records and decides, for every
candidate pair, whether the two rows are likely the same customer:

    auto_match    score >= AUTO_MERGE_THRESHOLD (0.90) and all safety rules pass
    review        score >= REVIEW_THRESHOLD (0.65) or a safety rule blocked an
                  automatic merge
    keep_separate score <  REVIEW_THRESHOLD (0.65)

Everything here is deterministic: no LLM, no external API, no randomness.
The same database content always produces the same pairs, the same scores and
the same explanations, so results are repeatable and auditable.

Pipeline (all stages are separate, testable functions):

    1. load_comparable_records   valid records from the database
    2. generate_blocks           blocking keys (tax id / phone / name tokens)
    3. generate_candidate_pairs  canonical record pairs, no self-pairs,
                                 no duplicates (scalable - not all-pairs)
    4. score_pair                weighted field similarity with missing-field
                                 renormalization
    5. assign_band               confidence band + safety rules
    6. build_explanation         human-readable score breakdown
    7. run_matching              persist candidates + evidence + run stats in
                                 ONE transaction, write an audit event

Scoring rules (documented contract):
- Weights come from config.MATCH_WEIGHTS: company_name 0.30, address 0.25,
  phone 0.25, tax_id 0.20.
- A field missing on EITHER side is excluded from scoring and its weight is
  removed from the denominator; the remaining contributions are renormalized.
  Two missing values are never treated as a match, and a missing tax ID can
  never count as a positive signal.
- company_name and address similarity = RapidFuzz token_sort_ratio on the
  NORMALIZED values (0..1). phone and tax_id are identifiers: exact equality
  after normalization scores 1.0, anything else 0.0 - partial similarity on
  identifiers would be meaningless and dangerous.
- The final score is rounded to 4 decimals; bands are assigned from the
  rounded score, so the displayed number and the band always agree.

Safety rules (a high score NEVER overrides them):
- CONFLICTING_TAX_ID: both tax IDs present but different. Automatic merging is
  forbidden regardless of the overall score; the pair goes to human review.
  With the initial weights a conflicting tax ID also caps the score at 0.80
  (the 0.20 tax weight scores 0), so this rule is defense in depth: it keeps
  guaranteeing the behaviour even if the weights are tuned later.
- SINGLE_FIELD_EVIDENCE: a pair whose evidence rests on fewer than two
  compared fields (for example identical names with every other field
  missing) may never be auto-merged. Company-name similarity alone must never
  trigger an automatic merge.

Repeat-run policy (documented, safe, idempotent):
- Matching is deterministic, so re-running with unchanged data reproduces the
  same pairs and scores.
- Existing PENDING candidates are refreshed in place (score, band, evidence,
  explanation, last_run_id updated).
- Candidates that already carry a human review decision are NEVER modified.
- No candidate is ever deleted by a re-run.
- Duplicate candidate rows are impossible: pairs are canonicalized (record A
  = lower id) and the uq_match_candidates_pair unique index backs the upsert.
"""

import json
import time
import uuid
from dataclasses import dataclass, field as dataclass_field
from typing import Optional

from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from ..config import AUTO_MERGE_THRESHOLD, MATCH_WEIGHTS, REVIEW_THRESHOLD
from ..models import (
    AuditEvent,
    ImportBatch,
    MatchCandidate,
    MatchEvidence,
    MatchRun,
    SourceRecord,
    utcnow,
)

# ----------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------
SCORABLE_FIELDS: tuple[str, ...] = ("company_name", "address", "phone", "tax_id")

BAND_AUTO_MATCH = "auto_match"
BAND_REVIEW = "review"
BAND_KEEP_SEPARATE = "keep_separate"

ACTION_AUTO_MERGE = "auto_merge"
ACTION_HUMAN_REVIEW = "human_review"
ACTION_KEEP_SEPARATE = "keep_separate"

RULE_CONFLICTING_TAX_ID = "CONFLICTING_TAX_ID"
RULE_SINGLE_FIELD_EVIDENCE = "SINGLE_FIELD_EVIDENCE"

# Blocking: candidate pairs are only generated for records that share at
# least one blocking key. A block that grows beyond MAX_BLOCK_SIZE records is
# skipped (deterministically) - a block that large would create a quadratic
# number of pairs without adding real candidates. Records whose only shared
# key is an oversized block are simply never compared; that is the documented
# recall/efficiency trade-off of blocking.
MAX_BLOCK_SIZE = 50
# Additional name blocking key: first characters of the normalized name, so
# "sunrise foods" and "sunrize foods" still meet even without a shared token.
NAME_PREFIX_LENGTH = 4

_METHOD_EXACT = "exact_match"
_METHOD_TOKEN_SORT = "token_sort_ratio"


# ----------------------------------------------------------------------
# Data containers
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class ComparableRecord:
    """The normalized comparison view of one SourceRecord (immutable)."""

    record_id: int
    source_record_identifier: str
    import_batch_id: int
    company_name: Optional[str]
    address: Optional[str]
    phone: Optional[str]
    tax_id: Optional[str]

    def value(self, field_name: str) -> Optional[str]:
        """Normalized value for one of the SCORABLE_FIELDS."""
        if field_name == "company_name":
            return self.company_name
        if field_name == "address":
            return self.address
        if field_name == "phone":
            return self.phone
        if field_name == "tax_id":
            return self.tax_id
        raise ValueError(f"Unknown scorable field: {field_name}")


@dataclass
class FieldEvidence:
    """Similarity of one field that is present on both sides of a pair."""

    field_name: str
    similarity: float
    weight: float
    contribution: float
    method: str
    detail: str


@dataclass
class PairScore:
    """Weighted score of one candidate pair, with full breakdown."""

    record_a_id: int
    record_b_id: int
    field_evidence: list[FieldEvidence]
    missing_fields: list[str]
    conflicting_fields: list[str]
    available_weight: float
    total_weight: float
    raw_score: float
    score: float
    renormalized: bool


@dataclass
class RuleResult:
    """Outcome of one safety rule for one pair."""

    rule: str
    triggered: bool
    detail: str


@dataclass
class PairDecision:
    """Everything the engine knows and recommends about one pair."""

    pair_score: PairScore
    band: str
    recommended_action: str
    safety_flags: list[str] = dataclass_field(default_factory=list)
    rule_results: list[RuleResult] = dataclass_field(default_factory=list)
    downgraded_by: list[str] = dataclass_field(default_factory=list)
    explanation: str = ""


# ----------------------------------------------------------------------
# Stage 1: load records
# ----------------------------------------------------------------------
def load_comparable_records(
    session: Session,
    batch_identifiers: Optional[list[str]] = None,
) -> list[ComparableRecord]:
    """Load validation-passing source records, ordered by id (stable).

    Failed records (for example rows without a company name) and duplicate
    rows are excluded - they never enter matching. If batch_identifiers is
    given, only records from those batches are loaded.
    """
    query = (
        session.query(SourceRecord)
        .join(ImportBatch, SourceRecord.import_batch_id == ImportBatch.id)
        .filter(SourceRecord.validation_status == "valid")
    )
    if batch_identifiers:
        query = query.filter(ImportBatch.batch_identifier.in_(batch_identifiers))
    query = query.order_by(SourceRecord.id)

    return [
        ComparableRecord(
            record_id=record.id,
            source_record_identifier=record.source_record_identifier,
            import_batch_id=record.import_batch_id,
            company_name=record.normalized_company_name,
            address=record.normalized_address,
            phone=record.normalized_phone,
            tax_id=record.normalized_tax_id,
        )
        for record in query.all()
    ]


# ----------------------------------------------------------------------
# Stage 2+3: blocking and candidate pair generation
# ----------------------------------------------------------------------
def _blocking_keys(record: ComparableRecord) -> set[str]:
    """Deterministic blocking keys for one record.

    - exact normalized tax id (the strongest identity signal)
    - exact normalized phone
    - every token of the normalized company name
    - the first characters of the normalized company name (catches spelling
      variants like sunrise/sunrize that share no complete token)
    """
    keys: set[str] = set()
    if record.tax_id:
        keys.add(f"tax:{record.tax_id}")
    if record.phone:
        keys.add(f"phone:{record.phone}")
    if record.company_name:
        for token in set(record.company_name.split()):
            keys.add(f"name:{token}")
        keys.add(f"npfx:{record.company_name[:NAME_PREFIX_LENGTH]}")
    return keys


def generate_blocks(records: list[ComparableRecord]) -> dict[str, list[int]]:
    """Group record ids by blocking key; skip oversized blocks deterministically.

    Returns a dict of key -> ascending record-id list, keys in sorted order.
    """
    raw_blocks: dict[str, list[int]] = {}
    for record in records:
        for key in _blocking_keys(record):
            raw_blocks.setdefault(key, []).append(record.record_id)

    blocks: dict[str, list[int]] = {}
    for key in sorted(raw_blocks):
        ids = sorted(raw_blocks[key])
        if len(ids) > MAX_BLOCK_SIZE:
            continue  # oversized block skipped - see MAX_BLOCK_SIZE docstring
        blocks[key] = ids
    return blocks


def generate_candidate_pairs(records: list[ComparableRecord]) -> list[tuple[int, int]]:
    """Canonical candidate pairs from blocking: (lower id, higher id), sorted,
    deduplicated, never a record with itself.
    """
    pairs: set[tuple[int, int]] = set()
    for ids in generate_blocks(records).values():
        for index_left in range(len(ids)):
            for index_right in range(index_left + 1, len(ids)):
                left, right = ids[index_left], ids[index_right]
                # ids are ascending within a block, so left < right already;
                # the min/max keeps the canonical order regardless.
                pairs.add((min(left, right), max(left, right)))
    return sorted(pairs)


# ----------------------------------------------------------------------
# Stage 4: weighted scoring with missing-field renormalization
# ----------------------------------------------------------------------
def _field_similarity(value_a: str, value_b: str, field_name: str) -> tuple[float, str, str]:
    """Deterministic similarity for one field (both values present).

    Returns (similarity in [0, 1], method name, human-readable detail).
    """
    if field_name in ("phone", "tax_id"):
        # Identifiers: after normalization they either match exactly or they
        # do not. Partial digit similarity would be misleading.
        if value_a == value_b:
            return 1.0, _METHOD_EXACT, f'normalized values identical ("{value_a}")'
        return 0.0, _METHOD_EXACT, f'normalized values differ ("{value_a}" vs "{value_b}")'

    ratio = fuzz.token_sort_ratio(value_a, value_b) / 100.0
    similarity = round(ratio, 4)
    return (
        similarity,
        _METHOD_TOKEN_SORT,
        f'token_sort_ratio of normalized values "{value_a}" and "{value_b}"',
    )


def score_pair(
    record_a: ComparableRecord,
    record_b: ComparableRecord,
    weights: Optional[dict[str, float]] = None,
) -> PairScore:
    """Weighted similarity for one pair.

    - Fields present on BOTH sides are scored and contribute (similarity x weight).
    - Fields missing on either side are excluded and their weight removed from
      the denominator (renormalization). Two missing values never match.
    - A tax ID present on both sides but different is flagged as a conflict
      (it scores 0.0 and trips the CONFLICTING_TAX_ID safety rule).
    """
    active_weights = dict(weights) if weights is not None else dict(MATCH_WEIGHTS)

    field_evidence: list[FieldEvidence] = []
    missing_fields: list[str] = []
    conflicting_fields: list[str] = []
    available_weight = 0.0

    for field_name in SCORABLE_FIELDS:
        weight = float(active_weights.get(field_name, 0.0))
        value_a = record_a.value(field_name)
        value_b = record_b.value(field_name)

        if value_a is None or value_b is None:
            missing_fields.append(field_name)
            continue

        available_weight += weight
        similarity, method, detail = _field_similarity(value_a, value_b, field_name)
        if field_name == "tax_id" and similarity == 0.0:
            conflicting_fields.append(field_name)
        field_evidence.append(
            FieldEvidence(
                field_name=field_name,
                similarity=similarity,
                weight=weight,
                contribution=round(similarity * weight, 4),
                method=method,
                detail=detail,
            )
        )

    raw_score = round(sum(item.contribution for item in field_evidence), 4)
    final_score = round(raw_score / available_weight, 4) if available_weight > 0 else 0.0

    return PairScore(
        record_a_id=min(record_a.record_id, record_b.record_id),
        record_b_id=max(record_a.record_id, record_b.record_id),
        field_evidence=field_evidence,
        missing_fields=missing_fields,
        conflicting_fields=conflicting_fields,
        available_weight=round(available_weight, 4),
        total_weight=round(sum(active_weights.values()), 4),
        raw_score=raw_score,
        score=final_score,
        renormalized=bool(missing_fields),
    )


# ----------------------------------------------------------------------
# Stage 5+6: confidence band, safety rules, explanation
# ----------------------------------------------------------------------
def assign_band(
    score: float,
    scored_field_names: list[str],
    conflicting_fields: list[str],
) -> tuple[str, str, list[str], list[RuleResult], list[str]]:
    """Assign the confidence band and apply the safety rules.

    Returns (band, recommended_action, safety_flags, rule_results, downgraded_by).

    Band thresholds (prototype values, not statistically calibrated):
        score >= AUTO_MERGE_THRESHOLD (0.90) -> auto_match
        score >= REVIEW_THRESHOLD   (0.65)  -> review
        otherwise                            -> keep_separate

    Safety rules can only ever DOWNGRADE a band (auto_match -> review), never
    upgrade one, and they always win over the numeric score. That is the
    core TrustGraph guarantee: a high score never overrides safety.
    """
    if score >= AUTO_MERGE_THRESHOLD:
        band = BAND_AUTO_MATCH
    elif score >= REVIEW_THRESHOLD:
        band = BAND_REVIEW
    else:
        band = BAND_KEEP_SEPARATE

    flags: list[str] = []
    downgraded_by: list[str] = []
    rule_results: list[RuleResult] = []

    # Rule 1: conflicting non-empty tax IDs are a strong negative signal.
    tax_conflict = "tax_id" in conflicting_fields
    rule_results.append(
        RuleResult(
            rule=RULE_CONFLICTING_TAX_ID,
            triggered=tax_conflict,
            detail=(
                "Both records carry a tax ID but they differ; automatic merging "
                "is forbidden regardless of the overall score."
                if tax_conflict
                else "No conflicting tax IDs on this pair."
            ),
        )
    )
    if tax_conflict:
        flags.append(RULE_CONFLICTING_TAX_ID)
        if band == BAND_AUTO_MATCH:
            band = BAND_REVIEW
            downgraded_by.append(RULE_CONFLICTING_TAX_ID)

    # Rule 2: evidence from a single field alone must never auto-merge
    # (company-name similarity alone is the motivating example).
    single_field = len(scored_field_names) < 2
    rule_results.append(
        RuleResult(
            rule=RULE_SINGLE_FIELD_EVIDENCE,
            triggered=single_field,
            detail=(
                f"Only {len(scored_field_names)} field(s) could be compared "
                f"({', '.join(scored_field_names) or 'none'}); automatic merging "
                "requires at least two independent fields."
                if single_field
                else f"{len(scored_field_names)} fields compared - enough for an automatic merge."
            ),
        )
    )
    if single_field and band in (BAND_AUTO_MATCH, BAND_REVIEW):
        flags.append(RULE_SINGLE_FIELD_EVIDENCE)
        if band == BAND_AUTO_MATCH:
            band = BAND_REVIEW
            downgraded_by.append(RULE_SINGLE_FIELD_EVIDENCE)

    if band == BAND_AUTO_MATCH:
        action = ACTION_AUTO_MERGE
    elif band == BAND_REVIEW:
        action = ACTION_HUMAN_REVIEW
    else:
        action = ACTION_KEEP_SEPARATE

    return band, action, flags, rule_results, downgraded_by


def build_explanation(
    pair_score: PairScore,
    band: str,
    action: str,
    rule_results: list[RuleResult],
    downgraded_by: list[str],
) -> str:
    """Human-readable, line-by-line score breakdown (stored on the candidate)."""
    lines: list[str] = []
    lines.append(
        f"Score {pair_score.score:.4f} from {len(pair_score.field_evidence)} compared "
        f"field(s) -> band '{band}', recommended action '{action}'."
    )

    if pair_score.renormalized:
        lines.append(
            f"Renormalized: {', '.join(pair_score.missing_fields)} missing on one side, "
            f"so only {pair_score.available_weight:.2f} of {pair_score.total_weight:.2f} "
            f"total weight was comparable: {pair_score.raw_score:.4f} / "
            f"{pair_score.available_weight:.2f} = {pair_score.score:.4f}. "
            "Missing values never count as matches."
        )
    else:
        lines.append(
            f"All fields comparable (available weight {pair_score.available_weight:.2f}): "
            f"weighted sum {pair_score.raw_score:.4f} = score {pair_score.score:.4f}."
        )

    for item in pair_score.field_evidence:
        lines.append(
            f"{item.field_name}: {item.similarity:.4f} x {item.weight:.2f} = "
            f"{item.contribution:.4f} ({item.method}; {item.detail})"
        )
    for missing in pair_score.missing_fields:
        lines.append(f"{missing}: missing on one side -> excluded from scoring entirely.")
    for conflict in pair_score.conflicting_fields:
        lines.append(
            f"{conflict}: present on both sides but different -> scored 0 and flagged "
            "as a conflict (see safety rules)."
        )

    if downgraded_by:
        lines.append(
            f"Safety downgrade: automatic merge blocked by {', '.join(downgraded_by)} - "
            "a high score never overrides safety rules."
        )
    for result in rule_results:
        lines.append(
            f"Rule {result.rule}: {'TRIGGERED - ' + result.detail if result.triggered else 'passed'}"
        )

    lines.append(
        f"Band thresholds: auto_match >= {AUTO_MERGE_THRESHOLD:.2f}, "
        f"review >= {REVIEW_THRESHOLD:.2f}, keep_separate below. "
        "Prototype thresholds, not statistically calibrated."
    )
    return "\n".join(lines)


def decide_pair(record_a: ComparableRecord, record_b: ComparableRecord) -> PairDecision:
    """Score one pair, assign the band, apply safety rules and explain it."""
    pair_score = score_pair(record_a, record_b)
    scored_field_names = [item.field_name for item in pair_score.field_evidence]
    band, action, flags, rule_results, downgraded_by = assign_band(
        score=pair_score.score,
        scored_field_names=scored_field_names,
        conflicting_fields=pair_score.conflicting_fields,
    )
    explanation = build_explanation(pair_score, band, action, rule_results, downgraded_by)
    return PairDecision(
        pair_score=pair_score,
        band=band,
        recommended_action=action,
        safety_flags=flags,
        rule_results=rule_results,
        downgraded_by=downgraded_by,
        explanation=explanation,
    )


# ----------------------------------------------------------------------
# Stage 7: persistence - one matching run = one transaction
# ----------------------------------------------------------------------
def _candidate_snapshot_fields(decision: PairDecision) -> dict:
    """Column values derived from a decision (shared by insert and refresh)."""
    pair_score = decision.pair_score
    return {
        "confidence_score": pair_score.score,
        "band": decision.band,
        "recommended_action": decision.recommended_action,
        "missing_fields": json.dumps(pair_score.missing_fields),
        "conflicting_fields": json.dumps(pair_score.conflicting_fields),
        "safety_flags": json.dumps(decision.safety_flags),
        "explanation": decision.explanation,
    }


def _evidence_rows(candidate: MatchCandidate, decision: PairDecision) -> list[MatchEvidence]:
    return [
        MatchEvidence(
            field_name=item.field_name,
            similarity_score=item.similarity,
            weight=item.weight,
            contribution=item.contribution,
            method=item.method,
            explanation=item.detail,
        )
        for item in decision.pair_score.field_evidence
    ]


def run_matching(
    session: Session,
    batch_identifiers: Optional[list[str]] = None,
    actor: str = "system",
) -> MatchRun:
    """Execute the full matching pipeline and persist everything in ONE transaction.

    Repeat-run policy (see module docstring): pending candidates are refreshed
    in place, decided candidates are preserved untouched, nothing is deleted,
    and duplicate pairs are impossible (canonical pair key + unique index).
    """
    started = time.perf_counter()

    records = load_comparable_records(session, batch_identifiers)
    blocks = generate_blocks(records) if len(records) >= 2 else {}
    pair_ids = generate_candidate_pairs(records) if len(records) >= 2 else []

    record_by_id = {record.record_id: record for record in records}
    decisions = [
        decide_pair(record_by_id[id_a], record_by_id[id_b]) for id_a, id_b in pair_ids
    ]

    band_counts = {
        BAND_AUTO_MATCH: 0,
        BAND_REVIEW: 0,
        BAND_KEEP_SEPARATE: 0,
    }
    safety_block_count = 0
    for decision in decisions:
        band_counts[decision.band] += 1
        if decision.downgraded_by:
            safety_block_count += 1

    run = MatchRun(
        run_identifier=f"RUN-{uuid.uuid4().hex[:12].upper()}",
        status="completed",
        records_compared=len(records),
        blocking_keys=len(blocks),
        pairs_evaluated=len(decisions),
        weights_json=json.dumps(MATCH_WEIGHTS, sort_keys=True),
        thresholds_json=json.dumps(
            {"auto_merge": AUTO_MERGE_THRESHOLD, "review": REVIEW_THRESHOLD}
        ),
        batch_identifiers_json=json.dumps(batch_identifiers or []),
        created_at=utcnow(),
    )
    session.add(run)
    session.flush()  # assign run.id for the candidate last_run_id references

    # Existing candidates by canonical pair key + which ones a human decided.
    existing_by_pair: dict[str, MatchCandidate] = {
        candidate.pair_key: candidate
        for candidate in session.query(MatchCandidate).filter(
            MatchCandidate.pair_key.isnot(None)
        )
    }
    decided_candidate_ids = {
        row[0] for row in session.query(MatchCandidate.id).join(
            MatchCandidate.review_decision
        ).all()
    }

    created = refreshed = preserved = 0

    for decision in decisions:
        if decision.band == BAND_KEEP_SEPARATE:
            # Not a candidate for anything: counted in the run stats, never stored.
            continue

        pair_key = f"{decision.pair_score.record_a_id}:{decision.pair_score.record_b_id}"
        existing = existing_by_pair.get(pair_key)

        if existing is not None and existing.id in decided_candidate_ids:
            # A human already decided this pair - never overwrite their work.
            preserved += 1
            continue

        if existing is None:
            candidate = MatchCandidate(
                source_record_id=decision.pair_score.record_a_id,
                candidate_record_id=decision.pair_score.record_b_id,
                candidate_customer_id=None,
                pair_key=pair_key,
                decision_status="pending",
                last_run_id=run.id,
                created_at=utcnow(),
                **_candidate_snapshot_fields(decision),
            )
            session.add(candidate)
            created += 1
        else:
            candidate = existing
            for column_name, value in _candidate_snapshot_fields(decision).items():
                setattr(candidate, column_name, value)
            candidate.decision_status = "pending"
            candidate.last_run_id = run.id
            candidate.updated_at = utcnow()
            candidate.evidence.clear()  # delete-orphan cascade removes old rows
            refreshed += 1

        candidate.evidence.extend(_evidence_rows(candidate, decision))

    run.auto_match_count = band_counts[BAND_AUTO_MATCH]
    run.review_count = band_counts[BAND_REVIEW]
    run.keep_separate_count = band_counts[BAND_KEEP_SEPARATE]
    run.safety_block_count = safety_block_count
    run.candidates_created = created
    run.candidates_refreshed = refreshed
    run.candidates_preserved = preserved
    run.duration_ms = int((time.perf_counter() - started) * 1000)

    session.add(
        AuditEvent(
            entity_type="match_run",
            entity_id=run.run_identifier,
            action="matching_executed",
            actor=actor,
            details=json.dumps(
                {
                    "records_compared": run.records_compared,
                    "pairs_evaluated": run.pairs_evaluated,
                    "auto_match": run.auto_match_count,
                    "review": run.review_count,
                    "keep_separate": run.keep_separate_count,
                    "safety_blocks": run.safety_block_count,
                    "candidates_created": created,
                    "candidates_refreshed": refreshed,
                    "candidates_preserved": preserved,
                    "batch_filter": batch_identifiers or "all",
                    "duration_ms": run.duration_ms,
                },
                ensure_ascii=False,
            ),
            created_at=utcnow(),
        )
    )

    session.commit()
    return run
