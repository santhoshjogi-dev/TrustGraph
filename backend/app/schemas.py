"""Pydantic response schemas for the import and matching endpoints.

Every endpoint answers with the same envelope:

    {"success": true|false, "message": str | null, "data": {...}}

Error responses additionally carry an "error" object
({"code", "message", "details"}); that shape is produced by the exception
handlers in app/main.py and is documented here via ErrorResponse so it shows
up correctly in Swagger.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ----------------------------------------------------------------------
# Shared building blocks
# ----------------------------------------------------------------------
class NormalizedFields(BaseModel):
    """The six normalized business fields extracted from one source row."""

    company_name: str | None = None
    address: str | None = None
    phone: str | None = None
    tax_id: str | None = None
    email: str | None = None
    domain: str | None = None


class ErrorBody(BaseModel):
    """Stable, machine-readable error shape returned by every 4xx response."""

    code: str = Field(..., description="Stable error code, e.g. INVALID_FILE_TYPE.")
    message: str = Field(..., description="Human-readable explanation.")
    details: dict[str, Any] = Field(default_factory=dict, description="Optional structured context.")


class ErrorResponse(BaseModel):
    """Documented shape of 4xx/5xx responses (produced by app/main.py handlers)."""

    success: bool = False
    error: ErrorBody


# ----------------------------------------------------------------------
# POST /api/imports/preview
# ----------------------------------------------------------------------
class PreviewRecordOut(BaseModel):
    row_number: int
    source_record_identifier: str | None = None
    original_data: dict[str, Any]
    normalized: NormalizedFields
    validation_errors: list[str] = []


class PreviewData(BaseModel):
    filename: str
    file_type: str
    total_records: int
    valid_records: int
    failed_records: int
    column_mapping: dict[str, str]
    unmapped_columns: list[str] = []
    warnings: list[str] = []
    records: list[PreviewRecordOut] = []


class ImportPreviewResponse(BaseModel):
    success: bool
    message: str | None = None
    data: PreviewData


# ----------------------------------------------------------------------
# POST /api/imports/upload
# ----------------------------------------------------------------------
class BatchSummary(BaseModel):
    id: int
    batch_identifier: str
    filename: str
    file_type: str
    source_name: str | None = None
    total_records: int
    successful_records: int
    failed_records: int
    status: str
    created_at: datetime
    completed_at: datetime | None = None


class BatchDetailData(BatchSummary):
    metadata: dict[str, Any] = {}


class UploadResponse(BaseModel):
    success: bool
    message: str | None = None
    data: BatchDetailData


# ----------------------------------------------------------------------
# GET /api/imports and GET /api/imports/{batch_identifier}
# ----------------------------------------------------------------------
class BatchListData(BaseModel):
    total: int
    limit: int
    offset: int
    batches: list[BatchSummary] = []


class BatchListResponse(BaseModel):
    success: bool
    message: str | None = None
    data: BatchListData


class BatchDetailResponse(BaseModel):
    success: bool
    message: str | None = None
    data: BatchDetailData


# ----------------------------------------------------------------------
# GET /api/imports/{batch_identifier}/records
# ----------------------------------------------------------------------
class SourceRecordOut(BaseModel):
    id: int
    source_record_identifier: str
    row_number: int | None = None
    original_data: dict[str, Any]
    normalized: NormalizedFields
    validation_status: str
    validation_errors: list[str] = []
    created_at: datetime


class RecordsData(BaseModel):
    batch_identifier: str
    total: int
    limit: int
    offset: int
    records: list[SourceRecordOut] = []


class RecordsResponse(BaseModel):
    success: bool
    message: str | None = None
    data: RecordsData


# ----------------------------------------------------------------------
# GET /api/imports/{batch_identifier}/errors
# ----------------------------------------------------------------------
class ErrorItemOut(BaseModel):
    source_record_identifier: str
    row_number: int | None = None
    validation_errors: list[str] = []
    original_data: dict[str, Any]


class ErrorsData(BaseModel):
    batch_identifier: str
    total: int
    limit: int
    offset: int
    errors: list[ErrorItemOut] = []


class ErrorsResponse(BaseModel):
    success: bool
    message: str | None = None
    data: ErrorsData


# ----------------------------------------------------------------------
# POST /api/matching/run
# ----------------------------------------------------------------------
class MatchRunRequest(BaseModel):
    """Optional request body for running matching. Omit it (or send an empty
    object) to match against ALL valid stored records."""

    batch_identifiers: list[str] | None = Field(
        default=None,
        description="Optional list of import batch identifiers (e.g. IMP-C9FC493F9F0B). "
        "When given, only records from these batches are matched.",
    )


class MatchRunOut(BaseModel):
    """Statistics of one matching execution."""

    id: int
    run_identifier: str
    status: str
    records_compared: int
    blocking_keys: int
    pairs_evaluated: int
    auto_match_count: int
    review_count: int
    keep_separate_count: int
    safety_block_count: int
    candidates_created: int
    candidates_refreshed: int
    candidates_preserved: int
    duration_ms: int
    batch_identifiers: list[str] = []
    created_at: datetime


class MatchRunResponse(BaseModel):
    success: bool
    message: str | None = None
    data: MatchRunOut


# ----------------------------------------------------------------------
# GET /api/matching/candidates and /{candidate_id}
# ----------------------------------------------------------------------
class MatchedRecordSummary(BaseModel):
    """Compact view of one side of a candidate pair (list endpoint)."""

    id: int
    source_record_identifier: str
    batch_identifier: str | None = None
    normalized_company_name: str | None = None


class MatchCandidateItem(BaseModel):
    id: int
    pair_key: str
    confidence_score: float
    band: str | None = None
    recommended_action: str | None = None
    decision_status: str
    safety_flags: list[str] = []
    record_a: MatchedRecordSummary
    record_b: MatchedRecordSummary
    created_at: datetime


class CandidateListData(BaseModel):
    total: int
    limit: int
    offset: int
    candidates: list[MatchCandidateItem] = []


class MatchCandidateListResponse(BaseModel):
    success: bool
    message: str | None = None
    data: CandidateListData


class EvidenceItemOut(BaseModel):
    """One scored field behind a candidate (per-field explainability)."""

    field_name: str
    similarity_score: float
    weight: float
    contribution: float
    method: str | None = None
    explanation: str | None = None


class RuleResultOut(BaseModel):
    rule: str
    triggered: bool
    detail: str


class CandidateRecordDetail(BaseModel):
    """One side of a candidate pair in full (detail endpoint)."""

    id: int
    source_record_identifier: str
    batch_identifier: str | None = None
    original_data: dict[str, Any]
    normalized: NormalizedFields
    validation_status: str


class CandidateDetailData(BaseModel):
    id: int
    pair_key: str
    confidence_score: float
    band: str | None = None
    recommended_action: str | None = None
    decision_status: str
    missing_fields: list[str] = []
    conflicting_fields: list[str] = []
    safety_flags: list[str] = []
    rule_results: list[RuleResultOut] = []
    explanation: str | None = None
    record_a: CandidateRecordDetail
    record_b: CandidateRecordDetail
    evidence: list[EvidenceItemOut] = []
    last_run_identifier: str | None = None
    review_decision: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime | None = None


class MatchCandidateDetailResponse(BaseModel):
    success: bool
    message: str | None = None
    data: CandidateDetailData


# ----------------------------------------------------------------------
# GET /api/matching/summary
# ----------------------------------------------------------------------
class CandidateTotals(BaseModel):
    """Counts of PERSISTED candidates by band / action / decision status."""

    total: int
    by_band: dict[str, int] = {}
    by_recommended_action: dict[str, int] = {}
    by_decision_status: dict[str, int] = {}


class MatchSummaryData(BaseModel):
    last_run: MatchRunOut | None = None
    saved_candidates: CandidateTotals
    weights: dict[str, float]
    thresholds: dict[str, float]
    refresh_policy: str


class MatchSummaryResponse(BaseModel):
    success: bool
    message: str | None = None
    data: MatchSummaryData


# ----------------------------------------------------------------------
# POST /api/reviews/candidates/{candidate_id}/decision  (Stage 5)
# ----------------------------------------------------------------------
# Decision vocabulary (stored on ReviewDecision.decision):
#   merged          = "Accept Match"     -> candidate.decision_status "auto_merged"
#   not_same        = "Reject Match"     -> candidate.decision_status "rejected"
#   needs_more_info = "Keep Separate"    -> candidate.decision_status "review"
DECISION_VALUES = ("merged", "not_same", "needs_more_info")


class ReviewDecisionRequest(BaseModel):
    """Body for recording one human review decision."""

    decision: str = Field(..., description="One of: merged | not_same | needs_more_info")
    reviewer: str = Field(..., min_length=1, max_length=255, description="Display name of the reviewer")
    reason: str | None = Field(default=None, max_length=2000, description="Optional reviewer notes")


class ReviewDecisionOut(BaseModel):
    decision: str
    reviewer: str
    reason: str | None = None
    created_at: datetime


class ProfileLinkInfo(BaseModel):
    """The profile change caused (or not caused) by an accepted match."""

    unified_customer_id: int | None = None
    canonical_name: str | None = None
    action: str  # profile_created | record_merged | profiles_merged | already_merged
    member_record_ids: list[int] = []


class ReviewDecisionData(BaseModel):
    candidate_id: int
    decision_status: str
    decision: ReviewDecisionOut
    profile: ProfileLinkInfo | None = None


class ReviewDecisionResponse(BaseModel):
    success: bool
    message: str | None = None
    data: ReviewDecisionData


# ----------------------------------------------------------------------
# GET /api/reviews/queue  (Stage 5)
# ----------------------------------------------------------------------
class ReviewQueueItem(BaseModel):
    """One candidate pair in the review queue (compact side-by-side view)."""

    id: int
    pair_key: str
    confidence_score: float
    band: str | None = None
    recommended_action: str | None = None
    decision_status: str
    safety_flags: list[str] = []
    record_a: MatchedRecordSummary
    record_b: MatchedRecordSummary
    review_decision: ReviewDecisionOut | None = None
    created_at: datetime


class ReviewQueueData(BaseModel):
    total: int
    limit: int
    offset: int
    counts: dict[str, int] = {}
    items: list[ReviewQueueItem] = []


class ReviewQueueResponse(BaseModel):
    success: bool
    message: str | None = None
    data: ReviewQueueData


# ----------------------------------------------------------------------
# GET /api/profiles, GET /api/profiles/{profile_id}  (Stage 5)
# ----------------------------------------------------------------------
class ProfileListItem(BaseModel):
    id: int
    canonical_name: str
    status: str
    member_count: int
    anchor_identifier: str | None = None
    created_at: datetime
    updated_at: datetime | None = None


class ProfileListData(BaseModel):
    total: int
    limit: int
    offset: int
    profiles: list[ProfileListItem] = []


class ProfileListResponse(BaseModel):
    success: bool
    message: str | None = None
    data: ProfileListData


class ProvenanceValueItem(BaseModel):
    record_id: int
    identifier: str | None = None
    value: str | None = None
    normalized: str | None = None


class ProvenanceItemOut(BaseModel):
    """Per-field provenance for one profile field (Customer 360)."""

    field_name: str
    selected_value: str | None = None
    selected_record_id: int | None = None
    selected_identifier: str | None = None
    selection_reason: str | None = None
    all_values: list[ProvenanceValueItem] = []
    is_conflicted: bool = False
    conflict_note: str | None = None


class ProfileMemberOut(BaseModel):
    """One contributing source record of a profile."""

    record_id: int
    source_record_identifier: str
    batch_identifier: str | None = None
    link_type: str | None = None
    added_by: str | None = None
    joined_at: datetime
    company_name: str | None = None
    original_data: dict[str, Any] = {}


class AuditEventOut(BaseModel):
    id: int
    entity_type: str
    entity_id: str
    action: str
    actor: str
    details: dict[str, Any] = {}
    created_at: datetime


class ProfileDetailData(BaseModel):
    id: int
    canonical_name: str
    status: str
    anchor_record_id: int | None = None
    company_name: str | None = None
    address: str | None = None
    phone: str | None = None
    tax_id: str | None = None
    email: str | None = None
    domain: str | None = None
    members: list[ProfileMemberOut] = []
    provenance: list[ProvenanceItemOut] = []
    history: list[AuditEventOut] = []
    created_at: datetime
    updated_at: datetime | None = None


class ProfileDetailResponse(BaseModel):
    success: bool
    message: str | None = None
    data: ProfileDetailData


# ----------------------------------------------------------------------
# GET /api/audit/events  (Stage 5)
# ----------------------------------------------------------------------
class AuditListData(BaseModel):
    total: int
    limit: int
    offset: int
    events: list[AuditEventOut] = []


class AuditListResponse(BaseModel):
    success: bool
    message: str | None = None
    data: AuditListData


# ----------------------------------------------------------------------
# GET /api/graph  (Stage 5)
# ----------------------------------------------------------------------
class GraphNode(BaseModel):
    id: str
    kind: str  # customer | record
    label: str
    customer_id: int | None = None
    record_id: int | None = None
    status: str | None = None
    member_count: int | None = None
    batch_identifier: str | None = None


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    kind: str  # member | candidate
    score: float | None = None
    band: str | None = None
    decision_status: str | None = None


class GraphData(BaseModel):
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []


class GraphResponse(BaseModel):
    success: bool
    message: str | None = None
    data: GraphData


# ----------------------------------------------------------------------
# GET /api/stats/overview  (Stage 5)
# ----------------------------------------------------------------------
class ImportActivityItem(BaseModel):
    batch_identifier: str
    filename: str
    source_name: str | None = None
    successful_records: int
    failed_records: int
    created_at: datetime


class MatchingActivityItem(BaseModel):
    run_identifier: str
    auto_match_count: int
    review_count: int
    keep_separate_count: int
    safety_block_count: int
    candidates_created: int
    candidates_refreshed: int
    candidates_preserved: int
    created_at: datetime


class StatsOverviewData(BaseModel):
    import_batches: int
    source_records: int
    valid_records: int
    failed_records: int
    unified_customers: int
    candidates_total: int
    candidates_pending: int
    pending_reviews: int
    completed_reviews: int
    auto_match_candidates: int
    review_candidates: int
    candidates_by_band: dict[str, int] = {}
    candidates_by_decision_status: dict[str, int] = {}
    decisions: dict[str, int] = {}
    import_activity: list[ImportActivityItem] = []
    matching_activity: list[MatchingActivityItem] = []
    growth_series: list[dict[str, Any]] = []
    recent_audit: list[AuditEventOut] = []
    last_run: MatchRunOut | None = None


class StatsOverviewResponse(BaseModel):
    success: bool
    message: str | None = None
    data: StatsOverviewData


# ----------------------------------------------------------------------
# GET /api/config  (Stage 5, read-only)
# ----------------------------------------------------------------------
class ConfigData(BaseModel):
    api_title: str
    api_version: str
    database_engine: str
    match_weights: dict[str, float]
    thresholds: dict[str, float]
    max_upload_size_mb: int
    allowed_upload_extensions: list[str]
    max_block_size: int
    name_prefix_length: int
    decision_values: list[str]


class ConfigResponse(BaseModel):
    success: bool
    message: str | None = None
    data: ConfigData
