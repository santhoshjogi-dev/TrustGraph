/**
 * Module 2 — Data Sources & Import.
 * Full wizard: choose file -> preview (detected mapping, normalized rows,
 * warnings) -> confirm import -> result. History table with record/error
 * viewers. All backed by the real /api/imports endpoints; upload limits come
 * from GET /api/config.
 */

import { Fragment, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  getBatchErrors,
  getBatchRecords,
  getConfig,
  listBatches,
  previewImport,
  uploadImport,
} from "../api/services";
import { ApiError } from "../api/client";
import { useApi } from "../hooks/useApi";
import { toast } from "../hooks/toast";
import type { BatchSummary, ErrorsData, PreviewData, RecordsData } from "../types/api";
import {
  Badge,
  Card,
  CardHead,
  EmptyState,
  ErrorState,
  InfoBanner,
  LoadingBlock,
  Skeleton,
  TablePager,
  formatDateTime,
} from "../components/ui/primitives";
import { IconArrowRight, IconDatabase, IconFile, IconPlay, IconRotate, IconUpload } from "../components/layout/icons";

type WizardStep = "choose" | "preview" | "done";

const FIELD_LABELS: Record<string, string> = {
  company_name: "Company name",
  address: "Address",
  phone: "Phone",
  tax_id: "Tax ID",
  email: "Email",
  website: "Website / domain",
};

export function DataSourcesPage() {
  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Data Sources &amp; Import</h1>
          <div className="page-subtitle">
            Upload CSV or JSON customer files. The backend validates, normalizes and stores every
            row; byte-identical re-uploads are rejected to protect data quality.
          </div>
        </div>
        <div className="page-actions">
          <span className="badge badge-info">
            <IconDatabase size={12} /> SQLite · validated on ingest
          </span>
        </div>
      </div>
      <ImportWizard />
      <ImportHistory />
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Wizard                                                              */
/* ------------------------------------------------------------------ */
function ImportWizard() {
  const [step, setStep] = useState<WizardStep>("choose");
  const [file, setFile] = useState<File | null>(null);
  const [sourceName, setSourceName] = useState("");
  const [preview, setPreview] = useState<PreviewData | null>(null);
  const [result, setResult] = useState<{ message: string; batchId: string; failed: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  // Monotonic sequence number: only the most recent preview request may
  // apply its result, so picking file B then A cannot leave A's data
  // displayed under B's chip (out-of-order responses).
  const previewSeq = useRef(0);
  const config = useApi(getConfig, []);

  const history = useApi(() => listBatches(50), []);

  const stepIndex = step === "choose" ? 0 : step === "preview" ? 1 : 2;

  function pickFile(next: File | null) {
    setError(null);
    setFile(next);
    setPreview(null);
    setResult(null);
    setStep(next ? "preview" : "choose");
    if (next) void runPreview(next);
  }

  async function runPreview(target: File) {
    const seq = ++previewSeq.current;
    setBusy(true);
    setError(null);
    try {
      const data = await previewImport(target);
      if (seq !== previewSeq.current) return; // a newer pick superseded this request
      setPreview(data);
    } catch (err) {
      if (seq !== previewSeq.current) return;
      setError(err instanceof ApiError ? err : new ApiError(0, "UNKNOWN_ERROR", String(err), {}));
      setStep("choose");
    } finally {
      if (seq === previewSeq.current) setBusy(false);
    }
  }

  async function confirmImport() {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const batch = await uploadImport(file, sourceName || undefined);
      setResult({
        message: `Imported ${batch.successful_records} record(s) successfully${
          batch.failed_records ? `, ${batch.failed_records} failed validation` : ""
        }.`,
        batchId: batch.batch_identifier,
        failed: batch.failed_records,
      });
      setStep("done");
      toast.success(`Import ${batch.batch_identifier} completed`);
      history.reload();
    } catch (err) {
      const apiError = err instanceof ApiError ? err : new ApiError(0, "UNKNOWN_ERROR", String(err), {});
      if (apiError.code === "DUPLICATE_BATCH") {
        toast.error("This exact file was already imported (duplicate protection).");
      }
      setError(apiError);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card style={{ marginBottom: 18 }}>
      <div className="stepper">
        {["Choose file", "Review & map", "Import result"].map((label, index) => {
          const done = index < stepIndex;
          const active = index === stepIndex;
          return (
            <span key={label} style={{ display: "inline-flex", alignItems: "center" }}>
              {index > 0 ? <span className={`step-line${done ? " done" : ""}`} /> : null}
              <span className={`step${active ? " active" : ""}${done ? " done" : ""}`}>
                <span className="step-dot">{done ? <IconRotateGlyph /> : index + 1}</span>
                <span className="step-label">{label}</span>
              </span>
            </span>
          );
        })}
        {config.data ? (
          <span className="badge badge-muted" style={{ marginLeft: "auto" }}>
            max {config.data.max_upload_size_mb} MB · {config.data.allowed_upload_extensions.join(", ")}
          </span>
        ) : null}
      </div>

      <div className="card-pad">
        {error ? (
          <div className="state-error" role="alert">
            <strong>{error.code}</strong> — {error.message}
            {error.code === "MISSING_REQUIRED_COLUMN" ? (
              <div style={{ marginTop: 4 }}>
                The backend requires a recognizable company-name column (aliases: company_name,
                company, organization, business_name, account_name).
              </div>
            ) : null}
          </div>
        ) : null}

        {step === "choose" ? (
          <div
            className={`dropzone${dragOver ? " dragover" : ""}`}
            onClick={() => inputRef.current?.click()}
            onDragOver={(event) => {
              event.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragOver(false);
              const dropped = event.dataTransfer.files?.[0];
              if (dropped) pickFile(dropped);
            }}
            role="button"
            tabIndex={0}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") inputRef.current?.click();
            }}
            aria-label="Upload a customer file"
          >
            <div className="dropzone-icon">
              <IconUpload size={22} />
            </div>
            <div className="dropzone-title">Drop a .csv or .json file here, or click to browse</div>
            <div className="dropzone-hint">
              Nothing is saved until you confirm the import — the file is fully validated and mapped
              first.
              {config.data ? ` Uploads up to ${config.data.max_upload_size_mb} MB (${config.data.allowed_upload_extensions.join(", ")}).` : ""}
            </div>
            <input
              ref={inputRef}
              type="file"
              accept=".csv,.json"
              style={{ display: "none" }}
              onChange={(event) => pickFile(event.target.files?.[0] ?? null)}
            />
          </div>
        ) : null}

        {busy && step === "choose" ? (
          <div style={{ marginTop: 14 }}>
            <LoadingBlock label="Validating file against the backend…" />
          </div>
        ) : null}

        {step !== "choose" && file ? (
          <>
            <div className="file-chip" style={{ marginBottom: 14 }}>
              <span className="file-chip-icon">
                <IconFile size={18} />
              </span>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div className="file-chip-name">{file.name}</div>
                <div className="file-chip-meta num">{(file.size / 1024).toFixed(1)} KB</div>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button className="btn btn-ghost btn-sm" onClick={() => pickFile(null)} disabled={busy}>
                  Choose another file
                </button>
                {step === "preview" ? (
                  <button className="btn btn-primary btn-sm" onClick={confirmImport} disabled={busy || !preview}>
                    {busy ? "Importing…" : "Confirm import"}
                  </button>
                ) : null}
              </div>
            </div>

            {preview ? (
              <div>
                <div className="filter-bar">
                  <Badge kind="success">{preview.total_records} records parsed</Badge>
                  <Badge kind={preview.failed_records ? "warning" : "muted"}>
                    {preview.valid_records} valid · {preview.failed_records} with row errors
                  </Badge>
                  <Badge kind="info">{preview.file_type.toUpperCase()}</Badge>
                  {preview.unmapped_columns.length ? (
                    <Badge kind="warning">{preview.unmapped_columns.length} unmapped column(s) preserved as-is</Badge>
                  ) : null}
                </div>
                {preview.warnings.map((warning, index) => (
                  <InfoBanner key={index} kind="warning">
                    {warning}
                  </InfoBanner>
                ))}

                <div className="detail-grid-2" style={{ marginBottom: 14 }}>
                  <div className="provenance-card">
                    <div className="card-title" style={{ marginBottom: 12 }}>
                      Detected column mapping
                    </div>
                    <div className="kv-grid">
                      {Object.entries(preview.column_mapping).map(([field, column]) => (
                        <div key={field}>
                          <div className="kv-label">{FIELD_LABELS[field] ?? field}</div>
                          <div className="kv-value mono">{column}</div>
                        </div>
                      ))}
                    </div>
                    <hr className="divider" />
                    <label className="label" htmlFor="source-name">
                      Source system name (optional)
                    </label>
                    <input
                      id="source-name"
                      className="input"
                      style={{ width: "100%" }}
                      placeholder="e.g. CRM export Q3"
                      value={sourceName}
                      onChange={(event) => setSourceName(event.target.value)}
                    />
                    <div className="card-hint" style={{ marginTop: 8 }}>
                      Shown as the batch source in the import history and audit trail.
                    </div>
                  </div>

                  <div className="provenance-card" style={{ padding: 0, overflow: "hidden" }}>
                    <div className="card-title" style={{ padding: "14px 16px 10px" }}>
                      Normalized preview (first rows)
                    </div>
                    <div className="table-wrap" style={{ maxHeight: 320 }}>
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Row</th>
                            <th>Company</th>
                            <th>Phone</th>
                            <th>Tax ID</th>
                            <th>Row errors</th>
                          </tr>
                        </thead>
                        <tbody>
                          {preview.records.slice(0, 8).map((record) => (
                            <tr key={record.row_number}>
                              <td className="num">{record.row_number}</td>
                              <td>{record.normalized.company_name ?? "—"}</td>
                              <td>{record.normalized.phone ?? "—"}</td>
                              <td className="mono">{record.normalized.tax_id ?? "—"}</td>
                              <td>
                                {record.validation_errors.length ? (
                                  <Badge kind="danger">{record.validation_errors[0]}</Badge>
                                ) : (
                                  <Badge kind="success">OK</Badge>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>

                <button className="btn btn-primary" onClick={confirmImport} disabled={busy}>
                  {busy ? "Importing…" : "Confirm import"}
                </button>
              </div>
            ) : null}
          </>
        ) : null}

        {step === "done" && result ? (
          <div>
            <InfoBanner kind="success">
              <strong>{result.batchId}</strong> — {result.message}
            </InfoBanner>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              <button
                className="btn btn-secondary"
                onClick={() => {
                  setStep("choose");
                  setFile(null);
                  setPreview(null);
                  setResult(null);
                  setSourceName("");
                }}
              >
                <IconRotate size={14} /> Import another file
              </button>
              <Link className="btn btn-primary" to="/matching">
                <IconPlay size={13} /> Run matching
              </Link>
              <Link className="btn btn-ghost" to="/reviews">
                Go to review queue <IconArrowRight size={13} />
              </Link>
            </div>
          </div>
        ) : null}
      </div>
    </Card>
  );
}

function IconRotateGlyph() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="m5 12.5 4.5 4.5L19 7" />
    </svg>
  );
}

/* ------------------------------------------------------------------ */
/* History                                                             */
/* ------------------------------------------------------------------ */
const PAGE_SIZE = 10;

function ImportHistory() {
  const [offset, setOffset] = useState(0);
  const batches = useApi(() => listBatches(PAGE_SIZE, offset), [offset]);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [records, setRecords] = useState<RecordsData | null>(null);
  const [errors, setErrors] = useState<ErrorsData | null>(null);
  const [detailBusy, setDetailBusy] = useState(false);
  // Mirrors `expanded` so the async toggleRow can verify, after its awaits,
  // that the row it loaded is still the one the user has open. Without this
  // guard, a slow response for row A can land after row B was opened and
  // overwrite B's records/errors.
  const expandedRef = useRef<string | null>(null);

  async function toggleRow(batch: BatchSummary) {
    if (expandedRef.current === batch.batch_identifier) {
      expandedRef.current = null;
      setExpanded(null);
      return;
    }
    expandedRef.current = batch.batch_identifier;
    setExpanded(batch.batch_identifier);
    setRecords(null);
    setErrors(null);
    setDetailBusy(true);
    try {
      const [rec, err] = await Promise.all([
        getBatchRecords(batch.batch_identifier, 20),
        getBatchErrors(batch.batch_identifier, 20),
      ]);
      if (expandedRef.current !== batch.batch_identifier) return; // user moved on
      setRecords(rec);
      setErrors(err);
    } catch (err) {
      if (expandedRef.current !== batch.batch_identifier) return;
      toast.error(err instanceof Error ? err.message : "Failed to load batch details");
    } finally {
      if (expandedRef.current === batch.batch_identifier) setDetailBusy(false);
    }
  }

  return (
    <Card>
      <CardHead title="Import history" hint="Newest first — click a row to inspect stored records and failed rows" />
      {batches.loading && !batches.data ? (
        <div className="card-pad">
          <Skeleton height={200} style={{ borderRadius: 10 }} />
        </div>
      ) : batches.error ? (
        <div className="card-pad">
          <ErrorState error={batches.error} onRetry={batches.reload} />
        </div>
      ) : batches.data && batches.data.batches.length === 0 ? (
        <EmptyState title="No imports yet" hint="Completed imports appear here with full statistics." />
      ) : batches.data ? (
        <>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Batch</th>
                  <th>File</th>
                  <th>Source</th>
                  <th>Records</th>
                  <th>Status</th>
                  <th>Imported at</th>
                </tr>
              </thead>
              <tbody>
                {batches.data.batches.map((batch) => (
                  <Fragment key={batch.batch_identifier}>
                    <tr className="clickable" onClick={() => toggleRow(batch)}>
                      <td>
                        <div className="mono">{batch.batch_identifier}</div>
                        <div className="cell-sub">{batch.file_type.toUpperCase()}</div>
                      </td>
                      <td>
                        <div className="cell-main">{batch.filename}</div>
                      </td>
                      <td>{batch.source_name ?? "—"}</td>
                      <td>
                        <span className="num" style={{ fontWeight: 600 }}>
                          {batch.successful_records}
                        </span>{" "}
                        <span className="text-muted">ok</span>
                        {batch.failed_records ? (
                          <span style={{ color: "var(--danger)" }} className="num">
                            {" "}
                            · {batch.failed_records} failed
                          </span>
                        ) : null}
                      </td>
                      <td>
                        <Badge kind={batch.status === "completed" ? "success" : "warning"}>{batch.status}</Badge>
                      </td>
                      <td style={{ whiteSpace: "nowrap" }}>{formatDateTime(batch.created_at)}</td>
                    </tr>
                    {expanded === batch.batch_identifier ? (
                      <tr>
                        <td colSpan={6} style={{ background: "var(--surface-inset)" }}>
                          {detailBusy ? (
                            <LoadingBlock label="Loading batch details…" />
                          ) : (
                            <div style={{ padding: "8px 4px" }}>
                              <div className="two-col-detail">
                                <div>
                                  <div className="card-title" style={{ marginBottom: 8 }}>
                                    Stored records {records ? `(${records.total})` : ""}
                                  </div>
                                  <div className="table-wrap" style={{ maxHeight: 260 }}>
                                    <table className="data-table">
                                      <thead>
                                        <tr>
                                          <th>ID</th>
                                          <th>Company (normalized)</th>
                                          <th>Status</th>
                                        </tr>
                                      </thead>
                                      <tbody>
                                        {(records?.records ?? []).map((record) => (
                                          <tr key={record.id}>
                                            <td className="mono">{record.source_record_identifier}</td>
                                            <td>{record.normalized.company_name ?? "—"}</td>
                                            <td>
                                              <Badge kind={record.validation_status === "valid" ? "success" : "danger"}>
                                                {record.validation_status}
                                              </Badge>
                                            </td>
                                          </tr>
                                        ))}
                                      </tbody>
                                    </table>
                                  </div>
                                </div>
                                <div>
                                  <div className="card-title" style={{ marginBottom: 8 }}>
                                    Failed rows {errors ? `(${errors.total})` : ""}
                                  </div>
                                  {errors && errors.errors.length === 0 ? (
                                    <InfoBanner kind="success">Every row in this batch passed validation.</InfoBanner>
                                  ) : (
                                    <div className="table-wrap" style={{ maxHeight: 260 }}>
                                      <table className="data-table">
                                        <thead>
                                          <tr>
                                            <th>Row</th>
                                            <th>Errors</th>
                                          </tr>
                                        </thead>
                                        <tbody>
                                          {(errors?.errors ?? []).map((item) => (
                                            <tr key={item.source_record_identifier}>
                                              <td className="num">{item.row_number ?? "—"}</td>
                                              <td>
                                                {item.validation_errors.map((text, index) => (
                                                  <div key={index} style={{ marginBottom: 4 }}>
                                                    <Badge kind="danger">{text}</Badge>
                                                  </div>
                                                ))}
                                              </td>
                                            </tr>
                                          ))}
                                        </tbody>
                                      </table>
                                    </div>
                                  )}
                                </div>
                              </div>
                            </div>
                          )}
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          <TablePager total={batches.data.total} limit={PAGE_SIZE} offset={offset} onPage={setOffset} />
        </>
      ) : null}
    </Card>
  );
}
