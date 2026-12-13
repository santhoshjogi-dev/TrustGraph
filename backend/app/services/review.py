"""Human review decision service (Stage 5).

Records one human decision per match candidate and, for accepted matches,
triggers the profile merge in app/services/profiles.py.

Guarantees:
- ONE decision per candidate is enforced by the database-level unique index
  uq_review_decisions_candidate; this service checks first and maps a repeat
  decision to DuplicateDecisionError (409 in the router), never overwrites.
- Decision vocabulary (ReviewDecision.decision), mapped to the candidate's
  public decision_status:
      merged          ("Accept Match")  -> auto_merged
      not_same        ("Reject Match")  -> rejected
      needs_more_info ("Keep Separate") -> review
- One decision = one transaction: the decision row, the candidate status
  update, any profile merge and all audit events commit together.
- The matching engine's repeat-run policy already preserves decided
  candidates (candidates_preserved), so decisions can never be erased or
  reset by re-running matching.
"""

import json
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import AuditEvent, MatchCandidate, ReviewDecision, SourceRecord, utcnow
from .profiles import merge_records_into_profile

VALID_DECISIONS: tuple[str, ...] = ("merged", "not_same", "needs_more_info")

# Public decision_status shown on the candidate after each decision value.
STATUS_BY_DECISION: dict[str, str] = {
    "merged": "auto_merged",
    "not_same": "rejected",
    "needs_more_info": "review",
}


class ReviewServiceError(Exception):
    """Base class for review service errors mapped to 4xx responses."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


class DuplicateDecisionError(ReviewServiceError):
    """The candidate already carries a review decision."""


def _audit_candidate_event(
    candidate: MatchCandidate,
    action: str,
    actor: str,
    details: dict[str, Any],
) -> AuditEvent:
    return AuditEvent(
        entity_type="match_candidate",
        entity_id=str(candidate.id),
        action=action,
        actor=actor,
        details=json.dumps(details, ensure_ascii=False, default=str),
        created_at=utcnow(),
    )


def record_decision(
    session: Session,
    candidate: MatchCandidate,
    decision: str,
    reviewer: str,
    reason: Optional[str] = None,
) -> tuple[ReviewDecision, Optional[tuple["SourceRecord", "SourceRecord", Any, str]]]:
    """Persist one decision (and any merge) in ONE transaction.

    Returns (decision_row, merge_result) where merge_result is None for
    non-merge decisions and a tuple (record_a, record_b, profile, action)
    for accepted matches.
    """
    if decision not in VALID_DECISIONS:
        raise ReviewServiceError(
            "INVALID_DECISION",
            f"Unknown decision '{decision}'. Valid values: {', '.join(VALID_DECISIONS)}.",
            {"decision": decision, "valid_decisions": list(VALID_DECISIONS)},
        )
    if candidate.review_decision is not None:
        raise DuplicateDecisionError(
            "DECISION_ALREADY_RECORDED",
            "This candidate pair already has a recorded review decision. "
            "Recorded decisions are final and cannot be changed through this endpoint.",
            {
                "candidate_id": candidate.id,
                "existing_decision": {
                    "decision": candidate.review_decision.decision,
                    "reviewer": candidate.review_decision.reviewer,
                    "created_at": candidate.review_decision.created_at.isoformat(),
                },
            },
        )
    if candidate.candidate_record_id is None:
        raise ReviewServiceError(
            "NOT_A_RECORD_PAIR",
            "This candidate links a record to a unified profile and cannot be decided here.",
            {"candidate_id": candidate.id},
        )

    reviewer = reviewer.strip()
    if not reviewer:
        raise ReviewServiceError(
            "REVIEWER_REQUIRED",
            "A reviewer name is required to record a decision.",
        )

    merge_result: Optional[tuple[SourceRecord, SourceRecord, Any, str]] = None
    try:
        decision_row = ReviewDecision(
            match_candidate_id=candidate.id,
            decision=decision,
            reviewer=reviewer,
            reason=(reason.strip() or None) if reason else None,
            created_at=utcnow(),
        )
        session.add(decision_row)

        candidate.decision_status = STATUS_BY_DECISION[decision]
        candidate.updated_at = utcnow()
        session.add(candidate)

        if decision == "merged":
            record_a = candidate.source_record
            record_b = candidate.candidate_record
            profile, action = merge_records_into_profile(
                session,
                record_a,
                record_b,
                reviewer=reviewer,
                candidate_id=candidate.id,
            )
            merge_result = (record_a, record_b, profile, action)

        session.add(
            _audit_candidate_event(
                candidate,
                "review_decision_recorded",
                reviewer,
                {
                    "decision": decision,
                    "decision_status": candidate.decision_status,
                    "reason": decision_row.reason,
                    "confidence_score": candidate.confidence_score,
                    "band": candidate.band,
                    "record_a_id": candidate.source_record_id,
                    "record_b_id": candidate.candidate_record_id,
                },
            )
        )

        session.commit()
        return decision_row, merge_result

    except DuplicateDecisionError:
        session.rollback()
        raise
    except IntegrityError as exc:
        # Defense in depth: the unique index uq_review_decisions_candidate
        # makes a second decision impossible even under a concurrent race.
        # Any OTHER constraint violation is surfaced honestly instead of
        # being misreported as a duplicate decision.
        session.rollback()
        message = str(exc.orig) if exc.orig is not None else str(exc)
        if "review_decisions" in message:
            raise DuplicateDecisionError(
                "DECISION_ALREADY_RECORDED",
                "This candidate pair already has a recorded review decision.",
                {"candidate_id": candidate.id},
            ) from None
        raise ReviewServiceError(
            "PERSISTENCE_CONFLICT",
            "The decision could not be persisted because of a database "
            "constraint conflict. No changes were saved.",
            {"candidate_id": candidate.id, "reason": message[:500]},
        ) from None
    except ReviewServiceError:
        session.rollback()
        raise
    except Exception:
        # Anything unexpected rolls the whole decision back - no partial writes.
        session.rollback()
        raise
