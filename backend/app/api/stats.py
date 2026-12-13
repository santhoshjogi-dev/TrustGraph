"""Dashboard statistics endpoint (Stage 5).

    GET /api/stats/overview    every number the executive dashboard shows

Every value is computed from real database rows - there are no synthetic or
hardcoded figures here. An empty database produces honest zeros and empty
lists; the frontend renders those as empty states.
"""

import json
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import AUTO_MERGE_THRESHOLD, REVIEW_THRESHOLD
from ..database import get_db
from ..models import (
    AuditEvent,
    ImportBatch,
    MatchCandidate,
    MatchRun,
    ReviewDecision,
    SourceRecord,
    UnifiedCustomer,
)
from ..schemas import (
    AuditEventOut,
    ImportActivityItem,
    MatchingActivityItem,
    MatchRunOut,
    StatsOverviewData,
    StatsOverviewResponse,
)

router = APIRouter(prefix="/api/stats", tags=["Statistics"])


def _load_json(text: str | None, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:  # pragma: no cover - defensive branch
        return fallback


def _run_to_out(run: MatchRun) -> MatchRunOut:
    """Serialize a MatchRun row (same field mapping as the matching router)."""
    return MatchRunOut(
        id=run.id,
        run_identifier=run.run_identifier,
        status=run.status,
        records_compared=run.records_compared,
        blocking_keys=run.blocking_keys,
        pairs_evaluated=run.pairs_evaluated,
        auto_match_count=run.auto_match_count,
        review_count=run.review_count,
        keep_separate_count=run.keep_separate_count,
        safety_block_count=run.safety_block_count,
        candidates_created=run.candidates_created,
        candidates_refreshed=run.candidates_refreshed,
        candidates_preserved=run.candidates_preserved,
        duration_ms=run.duration_ms,
        batch_identifiers=_load_json(run.batch_identifiers_json, []),
        created_at=run.created_at,
    )


@router.get(
    "/overview",
    response_model=StatsOverviewResponse,
    summary="Executive dashboard aggregates computed from real database rows",
)
def stats_overview(session: Session = Depends(get_db)) -> StatsOverviewResponse:
    import_batches = session.query(ImportBatch).count()
    source_records = session.query(SourceRecord).count()
    valid_records = (
        session.query(SourceRecord)
        .filter(SourceRecord.validation_status == "valid")
        .count()
    )
    failed_records = source_records - valid_records
    unified_customers = (
        session.query(UnifiedCustomer)
        .filter(UnifiedCustomer.status == "active")
        .count()
    )

    candidates_by_band: dict[str, int] = {}
    for band, count in (
        session.query(MatchCandidate.band, func.count(MatchCandidate.id))
        .group_by(MatchCandidate.band)
        .all()
    ):
        if band is not None:
            candidates_by_band[str(band)] = count
    candidates_by_decision_status: dict[str, int] = {}
    for status, count in (
        session.query(MatchCandidate.decision_status, func.count(MatchCandidate.id))
        .group_by(MatchCandidate.decision_status)
        .all()
    ):
        candidates_by_decision_status[str(status)] = count

    candidates_total = session.query(MatchCandidate).count()
    candidates_pending = candidates_by_decision_status.get("pending", 0)
    pending_reviews = (
        session.query(MatchCandidate)
        .filter(MatchCandidate.decision_status == "pending")
        .filter(MatchCandidate.band == "review")
        .count()
    )
    auto_match_candidates = candidates_by_band.get("auto_match", 0)
    review_candidates = candidates_by_band.get("review", 0)

    decisions: dict[str, int] = {}
    decisions_total = 0
    for decision, count in (
        session.query(ReviewDecision.decision, func.count(ReviewDecision.id))
        .group_by(ReviewDecision.decision)
        .all()
    ):
        decisions[str(decision)] = count
        decisions_total += count

    import_activity_rows = (
        session.query(ImportBatch)
        .order_by(ImportBatch.created_at.desc(), ImportBatch.id.desc())
        .limit(10)
        .all()
    )
    import_activity = [
        ImportActivityItem(
            batch_identifier=batch.batch_identifier,
            filename=batch.filename,
            source_name=batch.source_name,
            successful_records=batch.successful_records,
            failed_records=batch.failed_records,
            created_at=batch.created_at,
        )
        for batch in reversed(import_activity_rows)
    ]

    matching_rows = (
        session.query(MatchRun)
        .order_by(MatchRun.created_at.desc(), MatchRun.id.desc())
        .limit(5)
        .all()
    )
    matching_activity = [
        MatchingActivityItem(
            run_identifier=run.run_identifier,
            auto_match_count=run.auto_match_count,
            review_count=run.review_count,
            keep_separate_count=run.keep_separate_count,
            safety_block_count=run.safety_block_count,
            candidates_created=run.candidates_created,
            candidates_refreshed=run.candidates_refreshed,
            candidates_preserved=run.candidates_preserved,
            created_at=run.created_at,
        )
        for run in matching_rows
    ]
    last_run = matching_rows[0] if matching_rows else None

    # Growth series: valid records added per import batch over time (real
    # timestamps from the batches themselves), with a running total.
    growth_rows = (
        session.query(ImportBatch)
        .order_by(ImportBatch.created_at.asc(), ImportBatch.id.asc())
        .all()
    )
    cumulative = 0
    growth_series: list[dict[str, Any]] = []
    for batch in growth_rows:
        cumulative += batch.successful_records
        growth_series.append(
            {
                "batch_identifier": batch.batch_identifier,
                "created_at": batch.created_at.isoformat(),
                "records": batch.successful_records,
                "cumulative_records": cumulative,
            }
        )

    audit_rows = (
        session.query(AuditEvent)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(6)
        .all()
    )
    recent_audit = [
        AuditEventOut(
            id=event.id,
            entity_type=event.entity_type,
            entity_id=event.entity_id,
            action=event.action,
            actor=event.actor,
            details=_load_json(event.details, {}),
            created_at=event.created_at,
        )
        for event in audit_rows
    ]

    return StatsOverviewResponse(
        success=True,
        data=StatsOverviewData(
            import_batches=import_batches,
            source_records=source_records,
            valid_records=valid_records,
            failed_records=failed_records,
            unified_customers=unified_customers,
            candidates_total=candidates_total,
            candidates_pending=candidates_pending,
            pending_reviews=pending_reviews,
            completed_reviews=decisions_total,
            auto_match_candidates=auto_match_candidates,
            review_candidates=review_candidates,
            candidates_by_band=candidates_by_band,
            candidates_by_decision_status=candidates_by_decision_status,
            decisions=decisions,
            import_activity=import_activity,
            matching_activity=matching_activity,
            growth_series=growth_series,
            recent_audit=recent_audit,
            last_run=_run_to_out(last_run) if last_run is not None else None,
        ),
    )
