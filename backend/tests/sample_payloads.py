"""Synthetic sample payloads for the TrustGraph test-suite.

Every company, person and tax ID in this file is fictional. The payloads are
plain bytes/strings - no database, no network - so tests are repeatable and
fully isolated. The same content is shipped as runnable sample files in
backend/sample_data/.
"""

import json

# ----------------------------------------------------------------------
# Valid CSV: 5 fictional companies plus 2 unmapped extra columns.
# Normalized expectations used by the tests:
#   row 1 company -> "acme industrial"            (Round 1 pitch narrative)
#   row 1 address -> "no 12 mg road bangalore 560001"
#   row 1 phone   -> "+919876543210"
#   row 1 tax_id  -> "29ABCDE1234F1Z5"
#   row 1 email   -> "sales@acme-industrial.com"
#   row 1 domain  -> "acme-industrial.com"
# ----------------------------------------------------------------------
VALID_CSV = b"""company_name,address,phone,tax_id,email,website,account_owner,notes
Acme Industrial Pvt Ltd,"No. 12, MG Road, Bangalore - 560001",+91 98765 43210,29ABCDE1234F1Z5,sales@acme-industrial.com,https://www.acme-industrial.com,Priya Sharma,Key account - South zone
Sundar Traders & Co,"22/4 Residency Road, Bangalore 560025",080-4123-4567,29AACCS1234K1Z2,info@sundartraders.in,sundartraders.in,Rahul Verma,Distributor
TechNova Solutions Private Limited,"Plot 42, Hitech City Road, Hyderabad 500081",+91 90000 12345,36AADCT1234M1Z8,contact@technova.io,https://technova.io/products,Priya Sharma,SaaS vendor
Metro Hardware LLP,"5th Cross, Sampige Road, Malleshwaram, Bangalore 560003",98450 12345,29AAGFM1234N1ZP,purchase@metrohardware.co.in,www.metrohardware.co.in,Aisha Khan,Retail chain
Oceanic Exports Ltd.,"Unit 7, SN Complex, Chennai - 600002",+91 44 2531 7788,33AAECO1234P1ZQ,exports@oceanic.co,oceanic.co,Rahul Verma,Export house
"""

# Same five companies as a JSON array.
_VALID_JSON_RECORDS = [
    {
        "company_name": "Acme Industrial Pvt Ltd",
        "address": "No. 12, MG Road, Bangalore - 560001",
        "phone": "+91 98765 43210",
        "tax_id": "29ABCDE1234F1Z5",
        "email": "sales@acme-industrial.com",
        "website": "https://www.acme-industrial.com",
        "account_owner": "Priya Sharma",
        "notes": "Key account - South zone",
    },
    {
        "company_name": "Sundar Traders & Co",
        "address": "22/4 Residency Road, Bangalore 560025",
        "phone": "080-4123-4567",
        "tax_id": "29AACCS1234K1Z2",
        "email": "info@sundartraders.in",
        "website": "sundartraders.in",
        "account_owner": "Rahul Verma",
        "notes": "Distributor",
    },
    {
        "company_name": "TechNova Solutions Private Limited",
        "address": "Plot 42, Hitech City Road, Hyderabad 500081",
        "phone": "+91 90000 12345",
        "tax_id": "36AADCT1234M1Z8",
        "email": "contact@technova.io",
        "website": "https://technova.io/products",
        "account_owner": "Priya Sharma",
        "notes": "SaaS vendor",
    },
    {
        "company_name": "Metro Hardware LLP",
        "address": "5th Cross, Sampige Road, Malleshwaram, Bangalore 560003",
        "phone": "98450 12345",
        "tax_id": "29AAGFM1234N1ZP",
        "email": "purchase@metrohardware.co.in",
        "website": "www.metrohardware.co.in",
        "account_owner": "Aisha Khan",
        "notes": "Retail chain",
    },
    {
        "company_name": "Oceanic Exports Ltd.",
        "address": "Unit 7, SN Complex, Chennai - 600002",
        "phone": "+91 44 2531 7788",
        "tax_id": "33AAECO1234P1ZQ",
        "email": "exports@oceanic.co",
        "website": "oceanic.co",
        "account_owner": "Rahul Verma",
        "notes": "Export house",
    },
]

VALID_JSON = json.dumps(_VALID_JSON_RECORDS, indent=2).encode("utf-8")

# ----------------------------------------------------------------------
# Column aliases: headers use less common aliases, plus one unmapped column.
# ----------------------------------------------------------------------
ALIASES_CSV = b"""organisation,registered_address,contact_number,gst_number,company_email,company_website,assigned_rep
Copperleaf Interiors,"4 Brigade Road, Bangalore 560001",98452 11111,29AABCC7777K1Z5,hello@copperleaf.in,copperleaf.in,Neha Rao
Bluepeak Logistics,"14 Nelamangala Industrial Area, Bangalore 562123",98452 22222,29AABCB8888L1Z7,ops@bluepeak.in,https://www.bluepeak.in,Karthik Iyer
"""

# Row 2 is identical in content to row 1 -> marked as duplicate.
DUPLICATE_ROWS_CSV = b"""company_name,address,phone,tax_id,email,website
Galaxy Enterprises,"12 Park Street, Mumbai 400001",98200 12345,27AABCG1234H1Z9,info@galaxyenterprises.in,galaxyenterprises.in
Galaxy Enterprises,"12 Park Street, Mumbai 400001",98200 12345,27AABCG1234H1Z9,info@galaxyenterprises.in,galaxyenterprises.in
Nimbus Supplies,"3 Linking Road, Mumbai 400050",98200 55555,27AABCN5678J1ZW,orders@nimbussupplies.in,nimbussupplies.in
"""

# Row 2 has no company name -> record-level failure, import still succeeds.
CSV_MISSING_COMPANY_VALUE = b"""company_name,address,phone,tax_id,email,website
Sunrise Foods,"9 Andheri East, Mumbai 400069",98201 44444,27AAACS9999L1ZX,hello@sunrisefoods.in,sunrisefoods.in
,"18 Silk Board, Bangalore 560068",98451 22222,29AABCU4444M1Z1,contact@unknownvendor.in,
"""

# No company-name alias at all -> batch-level failure.
CSV_MISSING_COMPANY_COLUMN = b"""firm_name,city
Skyline Motors,Mumbai
Kite Aeronautics,Bangalore
"""

# Header row but zero data rows -> batch-level failure.
CSV_HEADERS_ONLY = b"company_name,address,phone,tax_id,email,website\n"

EMPTY_CSV = b""

WHITESPACE_ONLY_CSV = b"  \n\t  "

# Valid Latin-1 bytes that are NOT valid UTF-8 -> encoding must be rejected,
# not silently mis-decoded.
LATIN1_CSV = "company_name,city\nZürich Supplies,Mumbai\n".encode("latin-1")

# JSON payloads -------------------------------------------------------
JSON_WITH_RECORD_ID = json.dumps(
    [
        {
            "record_id": "CRM-1001",
            "company_name": "Kite Aeronautics",
            "address": "Hangar 3, Jakkur Aerodrome, Bangalore 560064",
            "phone": "+91 98111 22333",
            "tax_id": "29AABCK3333R1Z4",
            "email": "fly@kiteaero.in",
            "website": "kiteaero.in",
        },
        {
            "record_id": "CRM-1002",
            "company_name": "Atlas Ceramics",
            "address": "22 Industrial Area, Morbi 363642",
            "phone": "98250 76543",
            "tax_id": "24AABCA8888D1ZK",
            "email": "sales@atlasceramics.in",
            "website": "https://atlasceramics.in",
        },
    ],
    indent=2,
).encode("utf-8")

MALFORMED_JSON = b'{"company_name": "Broken Corp", "address": "Nowhere Street"'

JSON_NOT_ARRAY = b'{"company_name": "Solo Corp", "address": "1 Single Lane"}'

JSON_RECORD_NOT_OBJECT = json.dumps([{"company_name": "Alpha Ltd"}, "beta"]).encode("utf-8")


def large_csv() -> bytes:
    """A valid CSV slightly above the 10 MB upload limit."""
    from app.config import MAX_UPLOAD_SIZE_MB

    target_bytes = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    header = b"company_name,address,phone,tax_id,email,website\n"
    row = (
        b'Filler Industries,"' + b"x" * 500 + b'",9000000000,00AAAAA0000A0A0,'
        b"filler@example.com,filler.example\n"
    )
    count = (target_bytes // len(row)) + 2
    return header + row * count
