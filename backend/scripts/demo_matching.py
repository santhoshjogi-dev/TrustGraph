r"""Judge demonstration script for Stage 3: deterministic entity resolution.

Run this WHILE the API server is up:

    PowerShell:  python scripts\demo_matching.py
    (server:     python -m uvicorn app.main:app --reload --port 8000)

What it shows, against the REAL running API:
1. Uploads the two fictional source exports (CRM + ERP) - 18 records total.
   Re-uploads are rejected with 409 by duplicate protection and are skipped,
   so the script is safe to run again and again.
2. Runs the deterministic matching engine (no AI, no randomness).
3. Prints the run statistics: blocking keys, pairs evaluated, confidence
   bands, safety-rule blocks, created/refreshed/preserved candidates.
4. Prints the saved candidates grouped by confidence band with their scores.
5. Prints the FULL explanation of one auto-match pair and one conflict pair,
   so a judge can see exactly why TrustGraph decided what it decided.
6. Re-runs matching to demonstrate idempotence: 0 created, N refreshed.

Every company in the demo data is fictional.
"""

import json
import sys
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:8000"
CRM_FILE = "sample_data/matching_crm_export.csv"
ERP_FILE = "sample_data/matching_erp_export.csv"


def call(method: str, path: str):
    request = urllib.request.Request(BASE + path, method=method)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.status, json.loads(response.read().decode())


def post_multipart(path: str, file_path: str, filename: str, source_name: str):
    boundary = uuid.uuid4().hex
    with open(file_path, "rb") as handle:
        file_bytes = handle.read()
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="source_name"\r\n\r\n{source_name}\r\n'.encode(),
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: text/csv\r\n\r\n"
        ).encode()
        + file_bytes
        + b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ]
    request = urllib.request.Request(
        BASE + path,
        data=b"".join(parts),
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def post_json(path: str, payload: dict):
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.status, json.loads(response.read().decode())


def section(title: str) -> None:
    print(f"\n{'=' * 74}\n  {title}\n{'=' * 74}")


def main() -> int:
    status, health = call("GET", "/api/health")
    print(f"server: {BASE}  health: {status} {health['status']}")

    section("1. Upload the two fictional source exports")
    batches: dict[str, str] = {}
    for label, path, name in (("CRM", CRM_FILE, "matching_crm_export.csv"), ("ERP", ERP_FILE, "matching_erp_export.csv")):
        status, body = post_multipart("/api/imports/upload", path, name, f"Demo {label}")
        if status == 201:
            batches[label] = body["data"]["batch_identifier"]
            print(f"  {label}: {status} batch={batches[label]} records={body['data']['successful_records']}")
        elif status == 409 and body["error"]["code"] == "DUPLICATE_BATCH":
            batches[label] = body["error"]["details"]["batch_identifier"]
            print(f"  {label}: already imported (409 duplicate protection) -> {batches[label]}")
        else:
            print(f"  {label}: upload failed: {status} {body}")
            return 1

    section("2. Run the deterministic matching engine")
    status, body = post_json("/api/matching/run", {})
    run = body["data"]
    print(f"  run {run['run_identifier']} in {run['duration_ms']} ms")
    print(f"  records compared : {run['records_compared']}")
    print(f"  blocking keys    : {run['blocking_keys']}")
    print(f"  pairs evaluated  : {run['pairs_evaluated']}")
    print(f"  auto_match (>=0.90): {run['auto_match_count']}")
    print(f"  review    (0.65-0.90): {run['review_count']}")
    print(f"  keep_separate (<0.65): {run['keep_separate_count']}")
    print(f"  safety-rule blocks  : {run['safety_block_count']}")
    print(f"  candidates created  : {run['candidates_created']}")
    print(f"  candidates refreshed: {run['candidates_refreshed']}")

    section("3. Saved candidates by confidence band")
    status, body = call("GET", "/api/matching/candidates?limit=100")
    candidates = body["data"]["candidates"]
    for band in ("auto_match", "review"):
        print(f"\n  [{band}]")
        for item in candidates:
            if item["band"] == band:
                name_a = item["record_a"]["normalized_company_name"]
                name_b = item["record_b"]["normalized_company_name"]
                flags = ",".join(item["safety_flags"]) or "no safety flags"
                print(f"    {item['confidence_score']:.4f}  {name_a!r} x {name_b!r}  ({flags})")

    section("4. Why? - one auto-match explanation (full text)")
    auto = next(item for item in candidates if item["band"] == "auto_match")
    status, body = call("GET", f"/api/matching/candidates/{auto['id']}")
    detail = body["data"]
    print(f"  pair {detail['record_a']['source_record_identifier']} x {detail['record_b']['source_record_identifier']}")
    print("  " + detail["explanation"].replace("\n", "\n  "))

    section("5. Why? - a conflicting tax id forces human review")
    conflict = next(
        (item for item in candidates if "CONFLICTING_TAX_ID" in item["safety_flags"]),
        None,
    )
    if conflict is not None:
        status, body = call("GET", f"/api/matching/candidates/{conflict['id']}")
        detail = body["data"]
        print(f"  pair {detail['record_a']['source_record_identifier']} x {detail['record_b']['source_record_identifier']}")
        print("  " + detail["explanation"].replace("\n", "\n  "))

    section("6. Re-run: deterministic, idempotent, decision-preserving")
    status, body = post_json("/api/matching/run", {})
    rerun = body["data"]
    print(f"  created={rerun['candidates_created']} refreshed={rerun['candidates_refreshed']} "
          f"preserved={rerun['candidates_preserved']} -> identical results, no duplicates")

    print("\nDEMO COMPLETE - every number above came from the running API.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
