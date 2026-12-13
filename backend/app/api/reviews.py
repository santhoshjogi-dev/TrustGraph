"""Review queue endpoints (Stage 5).

    GET  /api/reviews/queue                        candidate pairs for human review
    POST /api/reviews/candidates/{id}/decision     record accept/reject/keep-separate

Business logic lives in app/services/review.py (decisions, duplicate
protection) and app/services/profiles.py (merges). Errors reuse the shared
envelope via the handlers in app/main.py.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, aliased, joinedload

from ..database import get_db
from ..models import ImportBatch, MatchCandidate, SourceRecord
from ..schemas import (
    DECISION_VALUES,
    MatchedRecordSummary,
    ProfileLinkInfo,
    ReviewDecisionData,
    ReviewDecisionOut,
    ReviewDecisionRequest,
    ReviewDecisionResponse,
    ReviewQueueData,
    ReviewQueueItem,
    ReviewQueueResponse,
)
from ..services.review import (
    DuplicateDecisionError,
    ReviewServiceError,
    record_decision,
)

router = APIRouter(prefix="/api/reviews", tags=["Review"])

# Decision values may be grouped for queue counts: pending vs resolved.
RESOLVED_STATUSES = ("auto_merged", "rejected", "review")


def _load_json_list(text: str | None) -> list[Any]:
    if not text:
        return []
    import json

    try:
        return json.loads(text)
    except json.JSONDecodeError:  # pragma: no cover - defensive branch
        return []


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


def _queue_item(candidate: MatchCandidate) -> ReviewQueueItem:
    decision = candidate.review_decision
    return ReviewQueueItem(
        id=candidate.id,
        pair_key=candidate.pair_key or "",
        confidence_score=candidate.confidence_score,
        band=candidate.band,
        recommended_action=candidate.recommended_action,
        decision_status=candidate.decision_status,
        safety_flags=_load_json_list(candidate.safety_flags),
        record_a=_record_summary(candidate.source_record),
        record_b=_record_summary(candidate.candidate_record),
        review_decision=(
            ReviewDecisionOut(
                decision=decision.decision,
                reviewer=decision.reviewer,
                reason=decision.reason,
                created_at=decision.created_at,
            )
            if decision is not None
            else None
        ),
        created_at=candidate.created_at,
    )


def _base_query(session: Session):
    return (
        session.query(MatchCandidate)
        .options(
            joinedload(MatchCandidate.source_record).joinedload(SourceRecord.import_batch),
            joinedload(MatchCandidate.candidate_record).joinedload(SourceRecord.import_batch),
            joinedload(MatchCandidate.review_decision),
        )
        .filter(MatchCandidate.candidate_record_id.isnot(None))
    )


@router.get(
    "/queue",
    response_model=ReviewQueueResponse,
    summary="Candidate pairs for the review queue (default: pending pairs, any band)",
)
def review_queue(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    decision_status: str | None = Query(
        default="pending",
        description="pending (default) | auto_merged | rejected | review | all",
    ),
    band: str | None = Query(
        default=None,
        description="Optional band filter: auto_match | review",
    ),
    batch_identifier: str | None = Query(
        default=None,
        description="Only candidates with at least one record from this import batch.",
    ),
    session: Session = Depends(get_db),
) -> ReviewQueueResponse:
    record_a = aliased(SourceRecord)
    record_b = aliased(SourceRecord)
    batch_a = aliased(ImportBatch)
    batch_b = aliased(ImportBatch)

    query = _base_query(session)
    if decision_status and decision_status != "all":
        query = query.filter(MatchCandidate.decision_status == decision_status)
    if band:
        query = query.filter(MatchCandidate.band == band)

    if batch_identifier:
        query = (
            query.join(record_a, MatchCandidate.source_record_id == record_a.id)
            .join(record_b, MatchCandidate.candidate_record_id == record_b.id)
            .join(batch_a, record_a.import_batch_id == batch_a.id)
            .join(batch_b, record_b.import_batch_id == batch_b.id)
            .filter(or_(batch_a.batch_identifier == batch_identifier,
                        batch_b.batch_identifier == batch_identifier))
        )

    query = query.order_by(MatchCandidate.confidence_score.desc(), MatchCandidate.id.asc())
    total = query.count()
    items = query.offset(offset).limit(limit).all()

    status_counts: dict[str, int] = {}
    for status, count in (
        session.query(MatchCandidate.decision_status, func.count(MatchCandidate.id))
        .filter(MatchCandidate.candidate_record_id.isnot(None))
        .group_by(MatchCandidate.decision_status)
        .all()
    ):
        status_counts[str(status)] = count

    return ReviewQueueResponse(
        success=True,
        data=ReviewQueueData(
            total=total,
            limit=limit,
            offset=offset,
            counts=status_counts,
            items=[_queue_item(candidate) for candidate in items],
        ),
    )


@router.post(
    "/candidates/{candidate_id}/decision",
    status_code=201,
    response_model=ReviewDecisionResponse,
    summary="Record one review decision (accept match / reject match / keep separate)",
    description=(
        "decision: merged (accept match) | not_same (reject match) | "
        "needs_more_info (keep separate). Accepted matches merge the two "
        "records into a unified customer profile. One decision per candidate "
        "is final; repeats are rejected with 409. Re-running matching never "
        "erases recorded decisions."
    ),
    responses={
        404: {"model": dict, "description": "Unknown candidate id"},
        409: {"model": dict, "description": "DECISION_ALREADY_RECORDED"},
    },
)
def decide_candidate(
    candidate_id: int,
    request: ReviewDecisionRequest,
    session: Session = Depends(get_db),
) -> ReviewDecisionResponse:
    candidate = (
        session.query(MatchCandidate)
        .options(
            joinedload(MatchCandidate.source_record),
            joinedload(MatchCandidate.candidate_record),
            joinedload(MatchCandidate.review_decision),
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

    try:
        decision_row, merge_result = record_decision(
            session,
            candidate,
            decision=request.decision,
            reviewer=request.reviewer,
            reason=request.reason,
        )
    except DuplicateDecisionError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": exc.code, "message": exc.message, "details": exc.details},
        ) from None
    except ReviewServiceError as exc:
        status_code = 404 if exc.code == "NOT_FOUND" else 400
        raise HTTPException(
            status_code=status_code,
            detail={"code": exc.code, "message": exc.message, "details": exc.details},
        ) from None

    profile_info = None
    message = f"Decision '{decision_row.decision}' recorded by {decision_row.reviewer}."
    if merge_result is not None:
        _, _, profile, action = merge_result
        profile_info = ProfileLinkInfo(
            unified_customer_id=profile.id,
            canonical_name=profile.canonical_name,
            action=action,
            member_record_ids=[member.source_record_id for member in profile.members],
        )
        message = (
            f"Decision '{decision_row.decision}' recorded; profile action: {action} "
            f"(unified customer #{profile.id} '{profile.canonical_name}')."
        )

    return ReviewDecisionResponse(
        success=True,
        message=message,
        data=ReviewDecisionData(
            candidate_id=candidate.id,
            decision_status=candidate.decision_status,
            decision=ReviewDecisionOut(
                decision=decision_row.decision,
                reviewer=decision_row.reviewer,
                reason=decision_row.reason,
                created_at=decision_row.created_at,
            ),
            profile=profile_info,
        ),
    )
