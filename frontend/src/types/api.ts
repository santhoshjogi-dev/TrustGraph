/**
 * TypeScript mirrors of the backend Pydantic schemas (app/schemas.py).
 * Every response is wrapped in the ApiEnvelope produced by the backend.
 */

export interface ApiEnvelope<T> {
  success: boolean;
  message: string | null;
  data: T;
}

export interface ApiErrorBody {
  success: false;
  error: { code: string; message: string; details: Record<string, unknown> };
}

/* ------------------------------------------------------------------ */
/* Shared                                                              */
/* ------------------------------------------------------------------ */
export interface NormalizedFields {
  company_name: string | null;
  address: string | null;
  phone: string | null;
  tax_id: string | null;
  email: string | null;
  domain: string | null;
}

/* ------------------------------------------------------------------ */
/* Imports (Stage 2)                                                   */
/* ------------------------------------------------------------------ */
export interface PreviewRecord {
  row_number: number;
  source_record_identifier: string | null;
  original_data: Record<string, unknown>;
  normalized: NormalizedFields;
  validation_errors: string[];
}

export interface PreviewData {
  filename: string;
  file_type: string;
  total_records: number;
  valid_records: number;
  failed_records: number;
  column_mapping: Record<string, string>;
  unmapped_columns: string[];
  warnings: string[];
  records: PreviewRecord[];
}

export interface BatchSummary {
  id: number;
  batch_identifier: string;
  filename: string;
  file_type: string;
  source_name: string | null;
  total_records: number;
  successful_records: number;
  failed_records: number;
  status: string;
  created_at: string;
  completed_at: string | null;
}

export interface BatchDetail extends BatchSummary {
  metadata: Record<string, unknown>;
}

export interface BatchListData {
  total: number;
  limit: number;
  offset: number;
  batches: BatchSummary[];
}

export interface SourceRecordOut {
  id: number;
  source_record_identifier: string;
  row_number: number | null;
  original_data: Record<string, unknown>;
  normalized: NormalizedFields;
  validation_status: string;
  validation_errors: string[];
  created_at: string;
}

export interface RecordsData {
  batch_identifier: string;
  total: number;
  limit: number;
  offset: number;
  records: SourceRecordOut[];
}

export interface ErrorItem {
  source_record_identifier: string;
  row_number: number | null;
  validation_errors: string[];
  original_data: Record<string, unknown>;
}

export interface ErrorsData {
  batch_identifier: string;
  total: number;
  limit: number;
  offset: number;
  errors: ErrorItem[];
}

/* ------------------------------------------------------------------ */
/* Matching (Stage 3)                                                  */
/* ------------------------------------------------------------------ */
export interface MatchRun {
  id: number;
  run_identifier: string;
  status: string;
  records_compared: number;
  blocking_keys: number;
  pairs_evaluated: number;
  auto_match_count: number;
  review_count: number;
  keep_separate_count: number;
  safety_block_count: number;
  candidates_created: number;
  candidates_refreshed: number;
  candidates_preserved: number;
  duration_ms: number;
  batch_identifiers: string[];
  created_at: string;
}

export interface MatchedRecordSummary {
  id: number;
  source_record_identifier: string;
  batch_identifier: string | null;
  normalized_company_name: string | null;
}

export interface MatchCandidateItem {
  id: number;
  pair_key: string;
  confidence_score: number;
  band: string | null;
  recommended_action: string | null;
  decision_status: string;
  safety_flags: string[];
  record_a: MatchedRecordSummary;
  record_b: MatchedRecordSummary;
  created_at: string;
}

export interface CandidateListData {
  total: number;
  limit: number;
  offset: number;
  candidates: MatchCandidateItem[];
}

export interface EvidenceItem {
  field_name: string;
  similarity_score: number;
  weight: number;
  contribution: number;
  method: string | null;
  explanation: string | null;
}

export interface RuleResult {
  rule: string;
  triggered: boolean;
  detail: string;
}

export interface CandidateRecordDetail {
  id: number;
  source_record_identifier: string;
  batch_identifier: string | null;
  original_data: Record<string, unknown>;
  normalized: NormalizedFields;
  validation_status: string;
}

export interface CandidateDetail {
  id: number;
  pair_key: string;
  confidence_score: number;
  band: string | null;
  recommended_action: string | null;
  decision_status: string;
  missing_fields: string[];
  conflicting_fields: string[];
  safety_flags: string[];
  rule_results: RuleResult[];
  explanation: string | null;
  record_a: CandidateRecordDetail;
  record_b: CandidateRecordDetail;
  evidence: EvidenceItem[];
  last_run_identifier: string | null;
  review_decision: {
    decision: string;
    reviewer: string;
    reason: string | null;
    created_at: string;
  } | null;
  created_at: string;
  updated_at: string | null;
}

export interface MatchSummary {
  last_run: MatchRun | null;
  saved_candidates: {
    total: number;
    by_band: Record<string, number>;
    by_recommended_action: Record<string, number>;
    by_decision_status: Record<string, number>;
  };
  weights: Record<string, number>;
  thresholds: Record<string, number>;
  refresh_policy: string;
}

/* ------------------------------------------------------------------ */
/* Reviews (Stage 5)                                                   */
/* ------------------------------------------------------------------ */
export type DecisionValue = "merged" | "not_same" | "needs_more_info";

export interface ReviewDecisionInfo {
  decision: DecisionValue;
  reviewer: string;
  reason: string | null;
  created_at: string;
}

export interface ReviewQueueItem extends MatchCandidateItem {
  review_decision: ReviewDecisionInfo | null;
}

export interface ReviewQueueData {
  total: number;
  limit: number;
  offset: number;
  counts: Record<string, number>;
  items: ReviewQueueItem[];
}

export interface ProfileLinkInfo {
  unified_customer_id: number | null;
  canonical_name: string | null;
  action: string;
  member_record_ids: number[];
}

export interface ReviewDecisionResult {
  candidate_id: number;
  decision_status: string;
  decision: ReviewDecisionInfo;
  profile: ProfileLinkInfo | null;
}

/* ------------------------------------------------------------------ */
/* Profiles (Stage 5)                                                  */
/* ------------------------------------------------------------------ */
export interface ProfileListItem {
  id: number;
  canonical_name: string;
  status: string;
  member_count: number;
  anchor_identifier: string | null;
  created_at: string;
  updated_at: string | null;
}

export interface ProfileListData {
  total: number;
  limit: number;
  offset: number;
  profiles: ProfileListItem[];
}

export interface ProvenanceValue {
  record_id: number;
  identifier: string | null;
  value: string | null;
  normalized: string | null;
}

export interface ProvenanceItem {
  field_name: string;
  selected_value: string | null;
  selected_record_id: number | null;
  selected_identifier: string | null;
  selection_reason: string | null;
  all_values: ProvenanceValue[];
  is_conflicted: boolean;
  conflict_note: string | null;
}

export interface ProfileMember {
  record_id: number;
  source_record_identifier: string;
  batch_identifier: string | null;
  link_type: string | null;
  added_by: string | null;
  joined_at: string;
  company_name: string | null;
  original_data: Record<string, unknown>;
}

export interface AuditEvent {
  id: number;
  entity_type: string;
  entity_id: string;
  action: string;
  actor: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface ProfileDetail {
  id: number;
  canonical_name: string;
  status: string;
  anchor_record_id: number | null;
  company_name: string | null;
  address: string | null;
  phone: string | null;
  tax_id: string | null;
  email: string | null;
  domain: string | null;
  members: ProfileMember[];
  provenance: ProvenanceItem[];
  history: AuditEvent[];
  created_at: string;
  updated_at: string | null;
}

/* ------------------------------------------------------------------ */
/* Audit (Stage 5)                                                     */
/* ------------------------------------------------------------------ */
export interface AuditListData {
  total: number;
  limit: number;
  offset: number;
  events: AuditEvent[];
}

/* ------------------------------------------------------------------ */
/* Graph (Stage 5)                                                     */
/* ------------------------------------------------------------------ */
export interface GraphNode {
  id: string;
  kind: "customer" | "record";
  label: string;
  customer_id: number | null;
  record_id: number | null;
  status: string | null;
  member_count: number | null;
  batch_identifier: string | null;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  kind: "member" | "candidate";
  score: number | null;
  band: string | null;
  decision_status: string | null;
}

export interface GraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

/* ------------------------------------------------------------------ */
/* Stats (Stage 5)                                                     */
/* ------------------------------------------------------------------ */
export interface ImportActivityItem {
  batch_identifier: string;
  filename: string;
  source_name: string | null;
  successful_records: number;
  failed_records: number;
  created_at: string;
}

export interface MatchingActivityItem {
  run_identifier: string;
  auto_match_count: number;
  review_count: number;
  keep_separate_count: number;
  safety_block_count: number;
  candidates_created: number;
  candidates_refreshed: number;
  candidates_preserved: number;
  created_at: string;
}

export interface StatsOverview {
  import_batches: number;
  source_records: number;
  valid_records: number;
  failed_records: number;
  unified_customers: number;
  candidates_total: number;
  candidates_pending: number;
  pending_reviews: number;
  completed_reviews: number;
  auto_match_candidates: number;
  review_candidates: number;
  candidates_by_band: Record<string, number>;
  candidates_by_decision_status: Record<string, number>;
  decisions: Record<string, number>;
  import_activity: ImportActivityItem[];
  matching_activity: MatchingActivityItem[];
  growth_series: { batch_identifier: string; created_at: string; records: number; cumulative_records: number }[];
  recent_audit: AuditEvent[];
  last_run: MatchRun | null;
}

/* ------------------------------------------------------------------ */
/* Config (Stage 5)                                                    */
/* ------------------------------------------------------------------ */
export interface AppConfig {
  api_title: string;
  api_version: string;
  database_engine: string;
  match_weights: Record<string, number>;
  thresholds: Record<string, number>;
  max_upload_size_mb: number;
  allowed_upload_extensions: string[];
  max_block_size: number;
  name_prefix_length: number;
  decision_values: string[];
}

export interface HealthInfo {
  status: string;
  service: string;
  version: string;
  database: string;
}
