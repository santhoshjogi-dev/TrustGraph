"""Ingestion pipeline for customer source files (Stage 2).

Pipeline: validate file -> decode -> parse -> map columns -> normalize -> persist.

Guarantees:
- Batch-level problems (wrong file type, too large, empty, unreadable encoding,
  malformed JSON, missing required column, no records) raise UploadValidationError
  before any database write happens. Nothing is ever half-saved.
- Record-level problems (missing company name, malformed row, duplicate row)
  never abort the import: the record is stored with validation_status="failed"
  and the error text, so nothing is silently dropped or overwritten.
- One import = one transaction: the batch row, all record rows and the audit
  event are committed together, or nothing is committed at all.
- Raw values are never modified: original_data keeps exactly what was uploaded;
  normalized_* columns hold the cleaned values from app/services/normalization.py.
- Duplicate upload protection: the batch identifier is derived from the file's
  SHA-256 hash, so uploading the exact same file twice is detected and rejected
  with 409 instead of silently creating a second copy of the same customers.
"""

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import ALLOWED_UPLOAD_EXTENSIONS, MAX_UPLOAD_SIZE_MB
from ..models import AuditEvent, ImportBatch, SourceRecord, utcnow
from . import normalization

# ----------------------------------------------------------------------
# Column aliases
# ----------------------------------------------------------------------
# Canonical field -> accepted column names, checked in priority order.
# Headers are canonicalized before comparison ("GSTIN " -> "gstin",
# "Tax ID" -> "tax_id", "Contact Number" -> "contact_number").
COLUMN_ALIASES: dict[str, list[str]] = {
    "company_name": [
        "company_name",
        "company",
        "organization",
        "organisation",
        "business_name",
        "account_name",
    ],
    "address": ["address", "registered_address", "location", "company_address"],
    "phone": ["phone", "telephone", "contact_number", "mobile"],
    "tax_id": ["tax_id", "gstin", "gst_number", "tax_identifier"],
    "email": ["email", "company_email", "contact_email"],
    "website": ["website", "domain", "company_website"],
}

# Columns that may carry the customer's own identifier from the source system.
# When present, its value becomes SourceRecord.source_record_identifier so
# downstream stages can trace every match back to the original system.
SOURCE_ID_ALIASES: list[str] = ["record_id", "source_id", "customer_id", "account_id", "id"]

REQUIRED_FIELDS: list[str] = ["company_name"]

# Stable order used for duplicate detection and evidence output.
FIELD_ORDER: list[str] = ["company_name", "address", "phone", "tax_id", "email", "website"]

NORMALIZERS: dict[str, Callable[[str], str | None]] = {
    "company_name": normalization.normalize_company_name,
    "address": normalization.normalize_address,
    "phone": normalization.normalize_phone,
    "tax_id": normalization.normalize_tax_id,
    "email": normalization.normalize_email,
    "website": normalization.normalize_domain,
}


class UploadValidationError(Exception):
    """Batch-level upload problem. Mapped to a 4xx API response in api/imports.py."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


# ----------------------------------------------------------------------
# Result containers
# ----------------------------------------------------------------------
@dataclass
class ParsedUpload:
    """A validated, decoded, parsed file plus the detected column mapping."""

    file_type: str
    headers: list[str]
    rows: list[dict[str, Any]]
    column_mapping: dict[str, str]
    unmapped_columns: list[str]
    source_id_column: str | None
    warnings: list[str] = field(default_factory=list)


@dataclass
class RecordAnalysis:
    """Per-row analysis result: raw values, normalized values, errors."""

    row_number: int
    source_record_identifier: str | None
    original_data: dict[str, Any]
    normalized: dict[str, str | None]
    errors: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not self.errors


# ----------------------------------------------------------------------
# Step 1-3: file validation, decoding and parsing
# ----------------------------------------------------------------------
def validate_file_type(filename: str) -> str:
    """Return "csv" or "json"; raise on anything else."""
    name = (filename or "").lower()
    extension = re.findall(r"\.[a-z0-9]+$", name)
    ext = extension[0] if extension else ""
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_UPLOAD_EXTENSIONS))
        raise UploadValidationError(
            "INVALID_FILE_TYPE",
            f"Unsupported file type '{ext or '(none)'}'. Allowed types: {allowed}.",
            {"filename": filename},
        )
    return "csv" if ext == ".csv" else "json"


def validate_size(content: bytes) -> None:
    """Reject empty files and files above MAX_UPLOAD_SIZE_MB."""
    max_bytes = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(content) == 0:
        raise UploadValidationError(
            "EMPTY_FILE",
            "The uploaded file is empty.",
            {"filename_size_bytes": 0},
        )
    if len(content) > max_bytes:
        raise UploadValidationError(
            "FILE_TOO_LARGE",
            f"File is {len(content)} bytes; the maximum allowed size is "
            f"{MAX_UPLOAD_SIZE_MB} MB ({max_bytes} bytes).",
            {"size_bytes": len(content), "max_bytes": max_bytes},
        )


def decode_content(content: bytes) -> str:
    """Decode as UTF-8 (tolerating a BOM). Anything else is rejected loudly
    instead of being silently mojibake'd into the database."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UploadValidationError(
            "INVALID_ENCODING",
            "File is not valid UTF-8. Re-export the file with UTF-8 encoding and try again.",
            {"reason": str(exc.reason), "position": exc.start},
        ) from None
    if not text.strip():
        raise UploadValidationError("EMPTY_FILE", "The uploaded file contains no readable content.")
    return text


def _parse_csv(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    reader = csv.DictReader(io.StringIO(text))
    headers = list(reader.fieldnames or [])
    rows: list[dict[str, Any]] = []
    try:
        for row in reader:
            rows.append(dict(row))
    except csv.Error as exc:
        raise UploadValidationError("MALFORMED_CSV", f"Could not parse CSV file: {exc}") from None
    return rows, headers


def _parse_json(text: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise UploadValidationError(
            "MALFORMED_JSON",
            f"Invalid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno}).",
        ) from None
    if not isinstance(data, list):
        raise UploadValidationError(
            "INVALID_JSON_STRUCTURE",
            'JSON file must be an array of record objects, e.g. [{"company_name": ...}, ...].',
            {"top_level_type": type(data).__name__},
        )
    for index, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            raise UploadValidationError(
                "INVALID_JSON_STRUCTURE",
                f"Record {index} is not a JSON object.",
                {"record_index": index, "record_type": type(item).__name__},
            )
    return data


def _union_headers(rows: list[dict[str, Any]]) -> list[str]:
    """All keys seen across JSON records, in first-seen order."""
    seen: dict[str, None] = {}
    for row in rows:
        for key in row.keys():
            seen.setdefault(str(key), None)
    return list(seen.keys())


# ----------------------------------------------------------------------
# Step 4: column mapping
# ----------------------------------------------------------------------
def _canonical_header(header: str) -> str:
    """'GSTIN ' -> 'gstin', 'Tax ID' -> 'tax_id', 'Contact-Number' -> 'contact_number'."""
    text = str(header).strip().lower()
    text = re.sub(r"[\s\-]+", "_", text)
    return text.strip("_")


def _first_header_for(canonical_names: list[str], headers: list[str]) -> str | None:
    canonical_to_original: dict[str, str] = {}
    for header in headers:
        canonical = _canonical_header(header)
        if canonical and canonical not in canonical_to_original:
            canonical_to_original[canonical] = header
    for canonical in canonical_names:
        if canonical in canonical_to_original:
            return canonical_to_original[canonical]
    return None


def detect_column_mapping(headers: list[str]) -> tuple[dict[str, str], list[str]]:
    """Map canonical fields to actual columns via COLUMN_ALIASES (priority order)."""
    mapping: dict[str, str] = {}
    for field_name, aliases in COLUMN_ALIASES.items():
        matched = _first_header_for(aliases, headers)
        if matched is not None:
            mapping[field_name] = matched

    missing = [field_name for field_name in REQUIRED_FIELDS if field_name not in mapping]
    if missing:
        raise UploadValidationError(
            "MISSING_REQUIRED_COLUMN",
            f"Could not find a column for required field '{missing[0]}'. "
            f"Looked for aliases: {', '.join(COLUMN_ALIASES[missing[0]])}.",
            {"missing_field": missing[0], "available_columns": headers},
        )

    mapped_originals = set(mapping.values())
    unmapped = [header for header in headers if header not in mapped_originals]
    return mapping, unmapped


def detect_source_id_column(headers: list[str]) -> str | None:
    return _first_header_for(SOURCE_ID_ALIASES, headers)


# ----------------------------------------------------------------------
# Step 5: row analysis (normalization + record-level validation)
# ----------------------------------------------------------------------
def parse_upload(filename: str, content: bytes) -> ParsedUpload:
    """Validate and parse a file without touching the database."""
    file_type = validate_file_type(filename)
    validate_size(content)
    text = decode_content(content)

    if file_type == "csv":
        rows, headers = _parse_csv(text)
    else:
        rows = _parse_json(text)
        headers = _union_headers(rows)

    if not rows:
        raise UploadValidationError(
            "NO_RECORDS",
            "No records found in the file.",
            {"filename": filename, "file_type": file_type},
        )

    mapping, unmapped = detect_column_mapping(headers)
    source_id_column = detect_source_id_column(headers)

    warnings: list[str] = []
    if unmapped:
        warnings.append(
            f"{len(unmapped)} column(s) were not recognized and will be preserved "
            f"as-is in the record's original data: {', '.join(map(str, unmapped))}."
        )

    return ParsedUpload(
        file_type=file_type,
        headers=headers,
        rows=rows,
        column_mapping=mapping,
        unmapped_columns=unmapped,
        source_id_column=source_id_column,
        warnings=warnings,
    )


def _extract_source_id(row: dict[str, Any], source_id_column: str | None) -> str | None:
    if source_id_column is None:
        return None
    raw = row.get(source_id_column)
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def analyze_rows(parsed: ParsedUpload) -> list[RecordAnalysis]:
    """Normalize every row and attach record-level validation errors.

    Never raises for data problems: bad rows get errors, good rows pass, and
    exact duplicates (same normalized values) are marked after the first one.
    """
    analyses: list[RecordAnalysis] = []

    for row_number, row in enumerate(parsed.rows, start=1):
        original = {key: value for key, value in row.items() if key is not None}
        errors: list[str] = []

        # csv.DictReader puts extra values under the None key when a row has
        # more fields than the header - that row would be silently corrupted,
        # so we flag it instead of trusting it.
        if row.get(None) is not None:
            errors.append("Row has more fields than the header row")

        normalized: dict[str, str | None] = {}
        for field_name, column in parsed.column_mapping.items():
            raw = row.get(column)
            raw_text = "" if raw is None else str(raw).strip()
            normalized[field_name] = NORMALIZERS[field_name](raw_text) if raw_text else None

        if not normalized.get("company_name"):
            errors.append("Missing required field: company_name")

        analyses.append(
            RecordAnalysis(
                row_number=row_number,
                source_record_identifier=_extract_source_id(row, parsed.source_id_column),
                original_data=original,
                normalized=normalized,
                errors=errors,
            )
        )

    _mark_duplicates(analyses)
    return analyses


def _mark_duplicates(analyses: list[RecordAnalysis]) -> None:
    """Rows whose six normalized values are identical to an earlier row are
    marked failed - the first occurrence is kept as the authoritative one."""
    seen: dict[tuple, int] = {}
    for analysis in analyses:
        if not analysis.normalized.get("company_name"):
            continue  # rows without a company name are already failed
        key = tuple(analysis.normalized.get(field_name) for field_name in FIELD_ORDER)
        if key in seen:
            analysis.errors.append(
                f"Duplicate row: identical normalized values as row {seen[key]}"
            )
        else:
            seen[key] = analysis.row_number


# ----------------------------------------------------------------------
# Step 6: preview (no persistence)
# ----------------------------------------------------------------------
def preview_import(filename: str, content: bytes) -> dict[str, Any]:
    """Full pipeline except persistence: what WOULD be imported, and how."""
    parsed = parse_upload(filename, content)
    analyses = analyze_rows(parsed)
    valid_count = sum(1 for analysis in analyses if analysis.is_valid)

    return {
        "filename": filename,
        "file_type": parsed.file_type,
        "total_records": len(analyses),
        "valid_records": valid_count,
        "failed_records": len(analyses) - valid_count,
        "column_mapping": parsed.column_mapping,
        "unmapped_columns": parsed.unmapped_columns,
        "warnings": parsed.warnings,
        "records": [
            {
                "row_number": analysis.row_number,
                "source_record_identifier": analysis.source_record_identifier,
                "original_data": analysis.original_data,
                "normalized": analysis.normalized,
                "validation_errors": analysis.errors,
            }
            for analysis in analyses
        ],
    }


# ----------------------------------------------------------------------
# Step 7: persistence (one transaction per import)
# ----------------------------------------------------------------------
def generate_batch_identifier(content: bytes) -> str:
    """Content-based, deterministic batch identifier (SHA-256, first 12 hex
    characters). Same file -> same identifier -> duplicate upload protection."""
    digest = hashlib.sha256(content).hexdigest().upper()
    return f"IMP-{digest[:12]}"


def process_import(
    session: Session,
    filename: str,
    content: bytes,
    source_name: str | None = None,
) -> ImportBatch:
    """Validate, normalize and persist a whole file as one transaction.

    Raises UploadValidationError for batch-level problems (nothing written).
    Record-level problems are persisted as failed records.
    """
    parsed = parse_upload(filename, content)
    batch_identifier = generate_batch_identifier(content)

    existing = (
        session.query(ImportBatch)
        .filter(ImportBatch.batch_identifier == batch_identifier)
        .first()
    )
    if existing is not None:
        raise UploadValidationError(
            "DUPLICATE_BATCH",
            "This exact file was already imported as batch "
            f"{batch_identifier}. Re-uploading the same content is blocked to "
            "keep customer data trustworthy.",
            {"batch_identifier": batch_identifier, "existing_filename": existing.filename},
        )

    try:
        batch = ImportBatch(
            batch_identifier=batch_identifier,
            filename=filename,
            file_type=parsed.file_type,
            source_name=source_name,
            total_records=0,
            successful_records=0,
            failed_records=0,
            status="processing",
            metadata_json=json.dumps(
                {
                    "content_hash": hashlib.sha256(content).hexdigest(),
                    "column_mapping": parsed.column_mapping,
                    "unmapped_columns": parsed.unmapped_columns,
                    "source_id_column": parsed.source_id_column,
                    "warnings": parsed.warnings,
                    "source_name": source_name,
                },
                ensure_ascii=False,
            ),
            created_at=utcnow(),
        )
        session.add(batch)
        session.flush()

        analyses = analyze_rows(parsed)

        used_identifiers: set[str] = set()
        for analysis in analyses:
            identifier = analysis.source_record_identifier
            if not identifier or identifier in used_identifiers:
                identifier = f"{batch_identifier}-R{analysis.row_number:05d}"
            used_identifiers.add(identifier)

            session.add(
                SourceRecord(
                    import_batch_id=batch.id,
                    source_record_identifier=identifier,
                    original_data=json.dumps(
                        analysis.original_data, ensure_ascii=False, default=str
                    ),
                    normalized_company_name=analysis.normalized.get("company_name"),
                    normalized_address=analysis.normalized.get("address"),
                    normalized_phone=analysis.normalized.get("phone"),
                    normalized_tax_id=analysis.normalized.get("tax_id"),
                    normalized_email=analysis.normalized.get("email"),
                    normalized_domain=analysis.normalized.get("website"),
                    validation_status="valid" if analysis.is_valid else "failed",
                    validation_errors=(
                        json.dumps(analysis.errors, ensure_ascii=False)
                        if analysis.errors
                        else None
                    ),
                    created_at=utcnow(),
                )
            )

        batch.total_records = len(analyses)
        batch.successful_records = sum(1 for analysis in analyses if analysis.is_valid)
        batch.failed_records = batch.total_records - batch.successful_records
        batch.status = "completed"
        batch.completed_at = utcnow()

        session.add(
            AuditEvent(
                entity_type="import_batch",
                entity_id=batch.batch_identifier,
                action="import_completed",
                actor="system",
                details=json.dumps(
                    {
                        "filename": filename,
                        "file_type": parsed.file_type,
                        "source_name": source_name,
                        "total_records": batch.total_records,
                        "successful_records": batch.successful_records,
                        "failed_records": batch.failed_records,
                    },
                    ensure_ascii=False,
                ),
                created_at=utcnow(),
            )
        )

        session.commit()
        return batch

    except IntegrityError:
        # Defense in depth for the unique batch_identifier constraint.
        session.rollback()
        raise UploadValidationError(
            "DUPLICATE_BATCH",
            "This exact file was already imported (batch identifier conflict).",
            {"batch_identifier": batch_identifier},
        ) from None
    except Exception:
        # Unexpected error mid-import: roll back batch row, record rows and
        # audit event together. No partial imports are ever possible.
        session.rollback()
        raise
