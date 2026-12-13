"""Matching endpoints (Stage 3).

    POST /api/matching/run                    execute the deterministic engine
    GET  /api/matching/candidates             list saved candidate pairs
    GET  /api/matching/candidates/{id}        full pair detail + evidence
    GET  /api/matching/summary                counts by band / action + last run

All business logic lives in app/services/matching.py; this router only
validates input, runs queries and shapes responses. Errors reuse the shared
envelope ({"success": false, "error": {"code", "message", "details"}}) via the
handlers in app/main.py.
"""

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, aliased, joinedload

from ..config import AUTO_MERGE_THRESHOLD, MATCH_WEIGHTS, REVIEW_THRESHOLD
from ..database import get_db
from ..models import ImportBatch, MatchCandidate, MatchRun, ReviewDecision, SourceRecord
from ..schemas import (
    CandidateDetailData,
    CandidateListData,
    CandidateRecordDetail,
    CandidateTotals,
    EvidenceItemOut,
    MatchCandidateDetailResponse,
    MatchCandidateItem,
    MatchCandidateListResponse,
    MatchedRecordSummary,
    MatchRunRequest,
    MatchRunOut,
    MatchRunResponse,
    MatchSummaryData,
    MatchSummaryResponse,
    RuleResultOut,
)
from ..services.matching import (
    RULE_CONFLICTING_TAX_ID,
    RULE_SINGLE_FIELD_EVIDENCE,
    run_matching,
)

router = APIRouter(prefix="/api/matching", tags=["Matching"])

# Documented repeat-run policy, echoed in run/summary responses.
REFRESH_POLICY = (
    "Matching is deterministic and safe to re-run: pending candidates are "
    "refreshed in place with the latest score and evidence, candidates that "
    "already carry a human review decision are never modified, and no candidate "
    "is ever deleted by a re-run. Duplicate pairs are prevented by a canonical "
    "pair key plus a unique database index."
)

_RULE_DETAILS = {
    RULE_CONFLICTING_TAX_ID: (
        "Both records carry a tax ID but they differ; automatic merging is "
        "forbidden regardless of the overall score."
    ),
    RULE_SINGLE_FIELD_EVIDENCE: (
        "The score rests on fewer than two compared fields; automatic merging "
        "requires at least two independent fields."
    ),
}


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _load_json(text: str | None, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:  # pragma: no cover - defensive branch
        return fallback


def _run_to_out(run: MatchRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "run_identifier": run.run_identifier,
        "status": run.status,
        "records_compared": run.records_compared,
        "blocking_keys": run.blocking_keys,
        "pairs_evaluated": run.pairs_evaluated,
        "auto_match_count": run.auto_match_count,
        "review_count": run.review_count,
        "keep_separate_count": run.keep_separate_count,
        "safety_block_count": run.safety_block_count,
        "candidates_created": run.candidates_created,
        "candidates_refreshed": run.candidates_refreshed,
        "candidates_preserved": run.candidates_preserved,
        "duration_ms": run.duration_ms,
        "batch_identifiers": _load_json(run.batch_identifiers_json, []),
        "created_at": run.created_at,
    }


def _record_summary(record: SourceRecord | None) -> MatchedRecordSummary:
    if record is None:  # pragma: no cover - defensive branch
        return MatchedRecordSummary(
            id=0, source_record_identifier="", batch_identifier=None,
            normalized_company_name=None,
        )
    return MatchedRecordSummary(
        id=record.id,
        source_record_identifier=record.source_record_identifier,
        batch_identifier=record.import_batch.batch_identifier if record.import_batch else None,
        normalized_company_name=record.normalized_company_name,
    )


def _candidate_item(candidate: MatchCandidate) -> MatchCandidateItem:
    return MatchCandidateItem(
        id=candidate.id,
        pair_key=candidate.pair_key or "",
        confidence_score=candidate.confidence_score,
        band=candidate.band,
        recommended_action=candidate.recommended_action,
        decision_status=candidate.decision_status,
        safety_flags=_load_json(candidate.safety_flags, []),
        record_a=_record_summary(candidate.source_record),
        record_b=_record_summary(candidate.candidate_record),
        created_at=candidate.created_at,
    )


def _normalized_fields(record: SourceRecord) -> dict[str, Any]:
    return {
        "company_name": record.normalized_company_name,
        "address": record.normalized_address,
        "phone": record.normalized_phone,
        "tax_id": record.normalized_tax_id,
        "email": record.normalized_email,
        "domain": record.normalized_domain,
    }


def _record_detail(record: SourceRecord) -> CandidateRecordDetail:
    return CandidateRecordDetail(
        id=record.id,
        source_record_identifier=record.source_record_identifier,
        batch_identifier=record.import_batch.batch_identifier if record.import_batch else None,
        original_data=_load_json(record.original_data, {}),
        normalized=_normalized_fields(record),
        validation_status=record.validation_status,
    )


def _rule_results_from_flags(safety_flags: list[str]) -> list[RuleResultOut]:
    """Reconstruct the two safety-rule outcomes from the stored flags.

    The engine stores triggered flag codes; rule semantics are static, so the
    full results are rebuilt deterministically for the detail response.
    """
    return [
        RuleResultOut(
            rule=RULE_CONFLICTING_TAX_ID,
            triggered=RULE_CONFLICTING_TAX_ID in safety_flags,
            detail=_RULE_DETAILS[RULE_CONFLICTING_TAX_ID],
        ),
        RuleResultOut(
            rule=RULE_SINGLE_FIELD_EVIDENCE,
            triggered=RULE_SINGLE_FIELD_EVIDENCE in safety_flags,
            detail=_RULE_DETAILS[RULE_SINGLE_FIELD_EVIDENCE],
        ),
    ]


def _get_candidate_or_404(session: Session, candidate_id: int) -> MatchCandidate:
    candidate = (
        session.query(MatchCandidate)
        .options(
            joinedload(MatchCandidate.source_record).joinedload(SourceRecord.import_batch),
            joinedload(MatchCandidate.candidate_record).joinedload(SourceRecord.import_batch),
            joinedload(MatchCandidate.evidence),
            joinedload(MatchCandidate.review_decision),
            joinedload(MatchCandidate.last_run),
        )
        .filter(MatchCandidate.id == candidate_id)
        .first()
    )
    if candidate is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "NOT_FOUND",
                "message": f"No match candidate found with id {candidate_id}.",
                "details": {"candidate_id": candidate_id},
            },
        )
    return candidate


# ----------------------------------------------------------------------
# POST /api/matching/run
# ----------------------------------------------------------------------
@router.post(
    "/run",
    response_model=MatchRunResponse,
    summary="Run the deterministic entity-resolution engine over stored records",
    description=(
        "Loads every valid stored record (optionally restricted to the given "
        "import batches), generates candidate pairs with blocking, scores them "
        "with the weighted model (name 0.30, address 0.25, phone 0.25, tax_id "
        "0.20, renormalized when fields are missing), applies the safety rules "
        "and persists candidates with full explainability evidence. Safe to "
        "re-run: pending candidates are refreshed, human decisions are "
        "preserved, nothing is deleted, duplicates are impossible."
    ),
    responses={404: {"model": dict, "description": "Unknown batch identifier in the filter"}},
)
def run_matching_endpoint(
    request: MatchRunRequest | None = None,
    session: Session = Depends(get_db),
) -> MatchRunResponse:
    batch_identifiers = request.batch_identifiers if request else None

    if batch_identifiers:
        found = {
            row[0]
            for row in session.query(ImportBatch.batch_identifier)
            .filter(ImportBatch.batch_identifier.in_(batch_identifiers))
            .all()
        }
        missing = [identifier for identifier in batch_identifiers if identifier not in found]
        if missing:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "BATCH_NOT_FOUND",
                    "message": "Unknown import batch identifier(s) in the filter.",
                    "details": {"unknown_batch_identifiers": missing},
                },
            )

    run = run_matching(session, batch_identifiers=batch_identifiers, actor="system")

    saved = run.auto_match_count + run.review_count
    return MatchRunResponse(
        success=True,
        message=(
            f"Matching completed: {run.pairs_evaluated} pair(s) evaluated, "
            f"{saved} candidate(s) saved "
            f"({run.auto_match_count} auto_match, {run.review_count} review), "
            f"{run.keep_separate_count} pair(s) kept separate. {REFRESH_POLICY}"
        ),
        data=MatchRunOut(**_run_to_out(run)),
    )


# ----------------------------------------------------------------------
# GET /api/matching/candidates
# ----------------------------------------------------------------------
@router.get(
    "/candidates",
    response_model=MatchCandidateListResponse,
    summary="List saved candidate pairs (paginated, filterable)",
)
def list_candidates(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    band: str | None = Query(default=None, description="auto_match | review"),
    recommended_action: str | None = Query(default=None, description="auto_merge | human_review"),
    decision_status: str | None = Query(default=None, description="pending | auto_merged | review | rejected"),
    batch_identifier: str | None = Query(
        default=None,
        description="Only candidates with at least one record from this import batch.",
    ),
    session: Session = Depends(get_db),
) -> MatchCandidateListResponse:
    record_a = aliased(SourceRecord)
    record_b = aliased(SourceRecord)
    batch_a = aliased(ImportBatch)
    batch_b = aliased(ImportBatch)

    query = (
        session.query(MatchCandidate)
        .join(record_a, MatchCandidate.source_record_id == record_a.id)
        .join(record_b, MatchCandidate.candidate_record_id == record_b.id)
        .join(batch_a, record_a.import_batch_id == batch_a.id)
        .join(batch_b, record_b.import_batch_id == batch_b.id)
        .options(
            joinedload(MatchCandidate.source_record).joinedload(SourceRecord.import_batch),
            joinedload(MatchCandidate.candidate_record).joinedload(SourceRecord.import_batch),
        )
    )
    if band is not None:
        query = query.filter(MatchCandidate.band == band)
    if recommended_action is not None:
        query = query.filter(MatchCandidate.recommended_action == recommended_action)
    if decision_status is not None:
        query = query.filter(MatchCandidate.decision_status == decision_status)
    if batch_identifier is not None:
        query = query.filter(
            or_(
                batch_a.batch_identifier == batch_identifier,
                batch_b.batch_identifier == batch_identifier,
            )
        )

    query = query.order_by(MatchCandidate.confidence_score.desc(), MatchCandidate.id.asc())
    total = query.count()
    candidates = query.offset(offset).limit(limit).all()

    return MatchCandidateListResponse(
        success=True,
        data=CandidateListData(
            total=total,
            limit=limit,
            offset=offset,
            candidates=[_candidate_item(candidate) for candidate in candidates],
        ),
    )


# ----------------------------------------------------------------------
# GET /api/matching/candidates/{candidate_id}
# ----------------------------------------------------------------------
@router.get(
    "/candidates/{candidate_id}",
    response_model=MatchCandidateDetailResponse,
    summary="Full candidate detail with per-field evidence and explanation",
    responses={404: {"model": dict, "description": "Unknown candidate id"}},
)
def get_candidate_detail(
    candidate_id: int,
    session: Session = Depends(get_db),
) -> MatchCandidateDetailResponse:
    candidate = _get_candidate_or_404(session, candidate_id)

    if candidate.candidate_record_id is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "NOT_A_RECORD_PAIR",
                "message": (
                    "This candidate links a record to a unified profile "
                    "(Stage 4) and has no record-to-record detail."
                ),
                "details": {"candidate_id": candidate_id},
            },
        )

    review_decision = None
    decision: ReviewDecision | None = candidate.review_decision
    if decision is not None:
        review_decision = {
            "decision": decision.decision,
            "reviewer": decision.reviewer,
            "reason": decision.reason,
            "created_at": decision.created_at,
        }

    data = CandidateDetailData(
        id=candidate.id,
        pair_key=candidate.pair_key or "",
        confidence_score=candidate.confidence_score,
        band=candidate.band,
        recommended_action=candidate.recommended_action,
        decision_status=candidate.decision_status,
        missing_fields=_load_json(candidate.missing_fields, []),
        conflicting_fields=_load_json(candidate.conflicting_fields, []),
        safety_flags=_load_json(candidate.safety_flags, []),
        rule_results=_rule_results_from_flags(_load_json(candidate.safety_flags, [])),
        explanation=candidate.explanation,
        record_a=_record_detail(candidate.source_record),
        record_b=_record_detail(candidate.candidate_record),
        evidence=[
            EvidenceItemOut(
                field_name=item.field_name,
                similarity_score=item.similarity_score,
                weight=item.weight,
                contribution=item.contribution,
                method=item.method,
                explanation=item.explanation,
            )
            for item in candidate.evidence
        ],
        last_run_identifier=candidate.last_run.run_identifier if candidate.last_run else None,
        review_decision=review_decision,
        created_at=candidate.created_at,
        updated_at=candidate.updated_at,
    )

    return MatchCandidateDetailResponse(
        success=True,
        message=(
            "Every number behind the score is below: similarity x weight = "
            "contribution per field, plus missing fields, conflicts and safety rules."
        ),
        data=data,
    )


# ----------------------------------------------------------------------
# GET /api/matching/summary
# ----------------------------------------------------------------------
@router.get(
    "/summary",
    response_model=MatchSummaryResponse,
    summary="Counts by confidence band and recommended action, plus the last run",
)
def matching_summary(session: Session = Depends(get_db)) -> MatchSummaryResponse:
    last_run = (
        session.query(MatchRun)
        .order_by(MatchRun.created_at.desc(), MatchRun.id.desc())
        .first()
    )

    def _counts(column) -> dict[str, int]:
        rows = (
            session.query(column, func.count(MatchCandidate.id))
            .group_by(column)
            .all()
        )
        return {str(key): count for key, count in rows if key is not None}

    total = session.query(MatchCandidate).count()

    return MatchSummaryResponse(
        success=True,
        data=MatchSummaryData(
            last_run=MatchRunOut(**_run_to_out(last_run)) if last_run is not None else None,
            saved_candidates=CandidateTotals(
                total=total,
                by_band=_counts(MatchCandidate.band),
                by_recommended_action=_counts(MatchCandidate.recommended_action),
                by_decision_status=_counts(MatchCandidate.decision_status),
            ),
            weights=dict(MATCH_WEIGHTS),
            thresholds={
                "auto_merge": AUTO_MERGE_THRESHOLD,
                "review": REVIEW_THRESHOLD,
            },
            refresh_policy=REFRESH_POLICY,
        ),
    )
