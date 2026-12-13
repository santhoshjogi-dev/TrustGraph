"""Pydantic response schemas for the import endpoints (Stage 2).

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
