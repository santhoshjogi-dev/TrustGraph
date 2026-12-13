/** Typed service functions per backend domain — one place per API group. */

import { get, post, postForm, toQuery } from "./client";
import type {
  AppConfig,
  AuditListData,
  BatchDetail,
  BatchListData,
  CandidateDetail,
  CandidateListData,
  DecisionValue,
  ErrorsData,
  GraphData,
  HealthInfo,
  MatchRun,
  MatchSummary,
  PreviewData,
  ProfileDetail,
  ProfileListData,
  RecordsData,
  ReviewDecisionResult,
  ReviewQueueData,
  StatsOverview,
} from "../types/api";

/* ---------------------------- system ---------------------------- */
export const getHealth = () => get<HealthInfo>("/api/health");
export const getConfig = () => get<AppConfig>("/api/config");

/* ---------------------------- imports --------------------------- */
export const previewImport = (file: File, sourceName?: string) => {
  const form = new FormData();
  form.append("file", file);
  if (sourceName) form.append("source_name", sourceName);
  return postForm<PreviewData>("/api/imports/preview", form);
};

export const uploadImport = (file: File, sourceName?: string) => {
  const form = new FormData();
  form.append("file", file);
  if (sourceName) form.append("source_name", sourceName);
  return postForm<BatchDetail>("/api/imports/upload", form);
};

export const listBatches = (limit = 50, offset = 0) =>
  get<BatchListData>(`/api/imports${toQuery({ limit, offset })}`);

export const getBatch = (identifier: string) => get<BatchDetail>(`/api/imports/${identifier}`);

export const getBatchRecords = (identifier: string, limit = 50, offset = 0) =>
  get<RecordsData>(`/api/imports/${identifier}/records${toQuery({ limit, offset })}`);

export const getBatchErrors = (identifier: string, limit = 50, offset = 0) =>
  get<ErrorsData>(`/api/imports/${identifier}/errors${toQuery({ limit, offset })}`);

/* ---------------------------- matching -------------------------- */
export const runMatching = (batchIdentifiers?: string[]) =>
  post<MatchRun>("/api/matching/run", batchIdentifiers ? { batch_identifiers: batchIdentifiers } : {});

export const listCandidates = (params: {
  limit?: number;
  offset?: number;
  band?: string;
  recommended_action?: string;
  decision_status?: string;
  batch_identifier?: string;
}) => get<CandidateListData>(`/api/matching/candidates${toQuery(params)}`);

export const getCandidateDetail = (id: number) => get<CandidateDetail>(`/api/matching/candidates/${id}`);

export const getMatchingSummary = () => get<MatchSummary>("/api/matching/summary");

/* ---------------------------- reviews --------------------------- */
export const getReviewQueue = (params: {
  limit?: number;
  offset?: number;
  decision_status?: string;
  band?: string;
  batch_identifier?: string;
}) => get<ReviewQueueData>(`/api/reviews/queue${toQuery(params)}`);

export const recordDecision = (candidateId: number, decision: DecisionValue, reviewer: string, reason?: string) =>
  post<ReviewDecisionResult>(`/api/reviews/candidates/${candidateId}/decision`, {
    decision,
    reviewer,
    reason: reason || null,
  });

/* ---------------------------- profiles -------------------------- */
export const listProfiles = (params: { limit?: number; offset?: number; status?: string; q?: string }) =>
  get<ProfileListData>(`/api/profiles${toQuery(params)}`);

export const getProfile = (id: number) => get<ProfileDetail>(`/api/profiles/${id}`);

/* ----------------------------- audit ---------------------------- */
export const listAuditEvents = (params: {
  limit?: number;
  offset?: number;
  entity_type?: string;
  action?: string;
  entity_id?: string;
  q?: string;
}) => get<AuditListData>(`/api/audit/events${toQuery(params)}`);

/* ----------------------------- graph ---------------------------- */
export const getGraph = (params: { include_records?: boolean; customer_id?: number }) =>
  get<GraphData>(`/api/graph${toQuery(params)}`);

/* ----------------------------- stats ---------------------------- */
export const getStatsOverview = () => get<StatsOverview>("/api/stats/overview");
