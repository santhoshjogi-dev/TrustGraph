"""Regression test for the Stage 2 verification issue:

    "the preview endpoint returned null for the normalized domain field,
     while the persisted records correctly contained extracted domains."

Root cause: ingestion groups website columns under the canonical key
"website", while the public API schema (NormalizedFields) exposes the same
value as "domain" - matching the persisted normalized_domain column. The
preview endpoint passed the ingestion dict straight through, so the "website"
key was dropped and "domain" stayed null.

Fix: app/api/imports.py maps the key at the API boundary for previews, so the
preview and the persisted records always speak the same field names.
"""

from tests import sample_payloads as payloads


def test_preview_domain_is_populated(client):
    """The exact reported bug: preview must show the extracted domain."""
    response = client.post(
        "/api/imports/preview",
        files={"file": ("customers.csv", payloads.VALID_CSV, "text/csv")},
    )
    assert response.status_code == 200

    first = response.json()["data"]["records"][0]
    assert first["normalized"]["domain"] == "acme-industrial.com"
    assert first["normalized"]["company_name"] == "acme industrial"


def test_preview_uses_the_same_field_names_as_persisted_records(client):
    """Preview normalized values must be identical to what upload stores."""
    preview = client.post(
        "/api/imports/preview",
        files={"file": ("customers.csv", payloads.VALID_CSV, "text/csv")},
    )
    upload = client.post(
        "/api/imports/upload",
        files={"file": ("customers.csv", payloads.VALID_CSV, "text/csv")},
    )
    assert upload.status_code == 201
    batch_identifier = upload.json()["data"]["batch_identifier"]

    persisted = client.get(f"/api/imports/{batch_identifier}/records").json()["data"]

    preview_rows = preview.json()["data"]["records"]
    assert len(preview_rows) == persisted["total"] == 5

    for preview_row, persisted_row in zip(preview_rows, persisted["records"]):
        assert preview_row["normalized"] == persisted_row["normalized"], (
            f"row {preview_row['row_number']}: preview and persisted "
            "normalization must agree"
        )
        assert "website" not in preview_row["normalized"]  # public name is "domain"


def test_preview_domain_is_none_when_website_missing_or_invalid(client):
    content = (
        b"company_name,website\n"
        b"Alpha Ltd,\n"            # empty website -> None
        b"Beta Ltd,localhost\n"    # no dot -> normalize_domain yields None
    )
    response = client.post(
        "/api/imports/preview",
        files={"file": ("websites.csv", content, "text/csv")},
    )
    assert response.status_code == 200
    records = response.json()["data"]["records"]
    assert records[0]["normalized"]["domain"] is None
    assert records[1]["normalized"]["domain"] is None
