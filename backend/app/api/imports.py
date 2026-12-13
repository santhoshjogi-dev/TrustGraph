"""Import endpoints (Stage 2).

    POST /api/imports/preview                      validate + preview, nothing saved
    POST /api/imports/upload                       validate + normalize + persist
    GET  /api/imports                              import history (newest first)
    GET  /api/imports/{batch_identifier}           one batch's stats + metadata
    GET  /api/imports/{batch_identifier}/records   stored rows (raw + normalized)
    GET  /api/imports/{batch_identifier}/errors    failed rows with reasons

Routers never talk to the ORM directly beyond simple queries; business rules
live in app/services/ingestion.py. All errors share one envelope shape
({"success": false, "error": {...}}) via the handlers in app/main.py.
"""

import json
import re
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from sqlalchemy.orm import Session

from ..config import MAX_UPLOAD_SIZE_MB
from ..database import get_db
from ..models import ImportBatch, SourceRecord
from ..schemas import (
    BatchDetailData,
    BatchDetailResponse,
    BatchListData,
    BatchListResponse,
    ErrorItemOut,
    ErrorsData,
    ErrorsResponse,
    ImportPreviewResponse,
    PreviewData,
    RecordsData,
    RecordsResponse,
    SourceRecordOut,
    UploadResponse,
)
from ..services.ingestion import (
    UploadValidationError,
    preview_import,
    process_import,
)

router = APIRouter(prefix="/api/imports", tags=["Imports"])

_MAX_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024
_ROW_NUMBER_RE = re.compile(r"R(\d+)$")

# Error codes that map to a non-400 status.
_STATUS_BY_CODE = {"DUPLICATE_BATCH": 409}


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
async def _read_upload(file: UploadFile) -> tuple[str, bytes]:
    """Read at most MAX_UPLOAD_SIZE_MB + 1 byte so oversized uploads are
    rejected without loading unbounded data into memory."""
    filename = (file.filename or "").strip()
    content = await file.read(_MAX_BYTES + 1)
    if len(content) > _MAX_BYTES:
        raise UploadValidationError(
            "FILE_TOO_LARGE",
            f"File is larger than the maximum allowed size of {MAX_UPLOAD_SIZE_MB} MB.",
            {"max_bytes": _MAX_BYTES},
        )
    return filename, content


def _to_http_error(exc: UploadValidationError) -> HTTPException:
    status_code = _STATUS_BY_CODE.get(exc.code, 400)
    return HTTPException(
        status_code=status_code,
        detail={"code": exc.code, "message": exc.message, "details": exc.details},
    )


def _get_batch_or_404(session: Session, batch_identifier: str) -> ImportBatch:
    batch = (
        session.query(ImportBatch)
        .filter(ImportBatch.batch_identifier == batch_identifier)
        .first()
    )
    if batch is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "NOT_FOUND",
                "message": f"No import batch found with identifier '{batch_identifier}'.",
                "details": {"batch_identifier": batch_identifier},
            },
        )
    return batch


def _row_number(identifier: str | None) -> int | None:
    """'IMP-3F2A...-R00007' -> 7. None for source-provided identifiers."""
    match = _ROW_NUMBER_RE.search(identifier or "")
    return int(match.group(1)) if match else None


def _normalized_fields(record: SourceRecord) -> dict[str, Any]:
    return {
        "company_name": record.normalized_company_name,
        "address": record.normalized_address,
        "phone": record.normalized_phone,
        "tax_id": record.normalized_tax_id,
        "email": record.normalized_email,
        "domain": record.normalized_domain,
    }


def _load_json(text: str | None, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:  # pragma: no cover - defensive branch
        return fallback


# Stage 2 regression fix: ingestion groups website columns under the canonical
# key "website", while the public API schema (NormalizedFields) exposes the
# same value as "domain" - matching the persisted normalized_domain column.
# Without this mapping the preview endpoint returned null domains while the
# persisted records correctly contained them.
_PREVIEW_FIELD_ALIASES = {"website": "domain"}


def _normalized_for_api(normalized: dict[str, Any]) -> dict[str, Any]:
    """Rename ingestion canonical keys to the public API field names."""
    return {
        _PREVIEW_FIELD_ALIASES.get(key, key): value for key, value in normalized.items()
    }


def _record_to_out(record: SourceRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "source_record_identifier": record.source_record_identifier,
        "row_number": _row_number(record.source_record_identifier),
        "original_data": _load_json(record.original_data, {}),
        "normalized": _normalized_fields(record),
        "validation_status": record.validation_status,
        "validation_errors": _load_json(record.validation_errors, []),
        "created_at": record.created_at,
    }


def _batch_summary(batch: ImportBatch) -> dict[str, Any]:
    return {
        "id": batch.id,
        "batch_identifier": batch.batch_identifier,
        "filename": batch.filename,
        "file_type": batch.file_type,
        "source_name": batch.source_name,
        "total_records": batch.total_records,
        "successful_records": batch.successful_records,
        "failed_records": batch.failed_records,
        "status": batch.status,
        "created_at": batch.created_at,
        "completed_at": batch.completed_at,
    }


def _batch_detail(batch: ImportBatch) -> dict[str, Any]:
    detail = _batch_summary(batch)
    detail["metadata"] = _load_json(batch.metadata_json, {})
    return detail


# ----------------------------------------------------------------------
# Endpoints
# ----------------------------------------------------------------------
@router.post(
    "/preview",
    response_model=ImportPreviewResponse,
    summary="Validate a customer file and preview normalization without saving anything",
    description=(
        "Upload a CSV or JSON file, see exactly how TrustGraph would map the "
        "columns, normalize the values and validate each row. Nothing is "
        "written to the database. Responds 400 with a stable error code for "
        "invalid files; responds 201-equivalent data for valid files."
    ),
    responses={400: {"model": dict, "description": "Invalid file (see error.code)"}},
)
async def preview_import_file(
    file: UploadFile = File(...),
    source_name: str | None = Form(default=None),
) -> ImportPreviewResponse:
    try:
        filename, content = await _read_upload(file)
        data = preview_import(filename, content)
    except UploadValidationError as exc:
        raise _to_http_error(exc) from None

    # Expose normalized values under the same public field names the persisted
    # records endpoint uses, so preview and database always agree
    # (regression-tested in tests/test_preview_regression.py).
    for record in data["records"]:
        record["normalized"] = _normalized_for_api(record["normalized"])

    return ImportPreviewResponse(
        success=True,
        message="Preview generated successfully. Nothing has been saved to the database.",
        data=PreviewData(**data),
    )


@router.post(
    "/upload",
    status_code=201,
    response_model=UploadResponse,
    summary="Validate, normalize and persist a customer file as one import batch",
    description=(
        "Runs the full ingestion pipeline and stores every row (valid rows and "
        "failed rows) together with per-row errors and an audit event. "
        "Re-uploading byte-identical content is rejected with 409."
    ),
    responses={
        400: {"model": dict, "description": "Invalid file (see error.code)"},
        409: {"model": dict, "description": "DUPLICATE_BATCH - same file already imported"},
    },
)
async def upload_import_file(
    file: UploadFile = File(...),
    source_name: str | None = Form(default=None),
    session: Session = Depends(get_db),
) -> UploadResponse:
    try:
        filename, content = await _read_upload(file)
        batch = process_import(session, filename=filename, content=content, source_name=source_name)
    except UploadValidationError as exc:
        raise _to_http_error(exc) from None

    return UploadResponse(
        success=True,
        message=(
            f"Import completed: {batch.successful_records} record(s) succeeded, "
            f"{batch.failed_records} failed. Use the errors endpoint for details."
        ),
        data=BatchDetailData(**_batch_detail(batch)),
    )


@router.get(
    "",
    response_model=BatchListResponse,
    summary="List import batches (newest first)",
)
def list_imports(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> BatchListResponse:
    query = session.query(ImportBatch).order_by(
        ImportBatch.created_at.desc(), ImportBatch.id.desc()
    )
    total = query.count()
    batches = query.offset(offset).limit(limit).all()

    return BatchListResponse(
        success=True,
        data=BatchListData(
            total=total,
            limit=limit,
            offset=offset,
            batches=[_batch_summary(batch) for batch in batches],
        ),
    )


@router.get(
    "/{batch_identifier}",
    response_model=BatchDetailResponse,
    summary="Get one import batch: stats, timing and metadata",
    responses={404: {"model": dict, "description": "Unknown batch identifier"}},
)
def get_import_batch(
    batch_identifier: str,
    session: Session = Depends(get_db),
) -> BatchDetailResponse:
    batch = _get_batch_or_404(session, batch_identifier)
    return BatchDetailResponse(
        success=True,
        data=BatchDetailData(**_batch_detail(batch)),
    )


@router.get(
    "/{batch_identifier}/records",
    response_model=RecordsResponse,
    summary="List the stored records of one batch (raw + normalized side by side)",
    responses={404: {"model": dict, "description": "Unknown batch identifier"}},
)
def list_batch_records(
    batch_identifier: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> RecordsResponse:
    batch = _get_batch_or_404(session, batch_identifier)
    query = (
        session.query(SourceRecord)
        .filter(SourceRecord.import_batch_id == batch.id)
        .order_by(SourceRecord.id)
    )
    total = query.count()
    records = query.offset(offset).limit(limit).all()

    return RecordsResponse(
        success=True,
        data=RecordsData(
            batch_identifier=batch.batch_identifier,
            total=total,
            limit=limit,
            offset=offset,
            records=[SourceRecordOut(**_record_to_out(record)) for record in records],
        ),
    )


@router.get(
    "/{batch_identifier}/errors",
    response_model=ErrorsResponse,
    summary="List the failed records of one batch with their validation errors",
    responses={404: {"model": dict, "description": "Unknown batch identifier"}},
)
def list_batch_errors(
    batch_identifier: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> ErrorsResponse:
    batch = _get_batch_or_404(session, batch_identifier)
    query = (
        session.query(SourceRecord)
        .filter(
            SourceRecord.import_batch_id == batch.id,
            SourceRecord.validation_status == "failed",
        )
        .order_by(SourceRecord.id)
    )
    total = query.count()
    records = query.offset(offset).limit(limit).all()

    errors = [
        ErrorItemOut(
            source_record_identifier=record.source_record_identifier,
            row_number=_row_number(record.source_record_identifier),
            validation_errors=_load_json(record.validation_errors, []),
            original_data=_load_json(record.original_data, {}),
        )
        for record in records
    ]

    return ErrorsResponse(
        success=True,
        data=ErrorsData(
            batch_identifier=batch.batch_identifier,
            total=total,
            limit=limit,
            offset=offset,
            errors=errors,
        ),
    )
