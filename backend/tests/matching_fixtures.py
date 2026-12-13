"""Synthetic matching dataset and EXPECTED outcomes (Stage 3).

Every company, address, phone number and tax ID here is fictional. The
dataset is split across TWO fictional source exports (a CRM file and an ERP
file) because real duplicates arrive from different systems, and TrustGraph's
duplicate-upload protection correctly rejects identical content inside one
file - cross-batch duplicates are exactly what the match engine is for.

This file is the ONLY place where expected matching outcomes are written
down. The engine (app/services/matching.py) contains no reference to this
dataset and no hardcoded results; these expectations exist so the tests can
prove the engine behaves correctly on known inputs.

The same two datasets ship as runnable files in backend/sample_data/:
    matching_crm_export.csv  (9 fictional records)
    matching_erp_export.csv  (9 fictional records)
The bytes below are identical to those files.

Coverage of the 18 records (9 CRM + 9 ERP):
- exact duplicate across batches ......... Nimbus Supplies
- company-name spelling variation ........ Acme Industrial / ACME Industrials
- legal suffix variation ................. Bluepeak Logistics / Bluepeak Logistics LLP
- address formatting difference .......... TechNova (Rd vs Road, hyphen vs space)
- phone formatting difference ............ +91 98765 43210 vs +919876543210 (Acme)
- missing fields ......................... Sunrise Foods (no address/phone/tax),
                                           Halcyon Labs (name only)
- conflicting tax IDs .................... Zenith Metals (same everything, different GST)
- similar names, different companies ..... Galaxy Enterprises / Galaxy Entertainment
- completely unrelated companies ......... Kite Aeronautics vs Atlas Ceramics
"""

# ----------------------------------------------------------------------
# File A: fictional CRM export - 9 records
# ----------------------------------------------------------------------
CRM_LABEL = "crm"
CRM_FILENAME = "matching_crm_export.csv"
MATCHING_CRM_CSV = b"""company_name,address,phone,tax_id,email,website
Acme Industrial Pvt Ltd,"No. 12, MG Road, Bangalore - 560001",+91 98765 43210,29ABCDE1234F1Z5,sales@acme-industrial.com,https://www.acme-industrial.com
Nimbus Supplies,"3 Linking Road, Mumbai 400050",98200 55555,27AABCN5678J1ZW,orders@nimbussupplies.in,nimbussupplies.in
TechNova Solutions Private Limited,"Plot 42, Hitech City Road, Hyderabad 500081",+91 90000 12345,36AADCT1234M1Z8,contact@technova.io,https://technova.io
Zenith Metals Pvt Ltd,"8 Peenya Industrial Area, Bangalore 560058",+91 80 2839 4410,29AACZM1234P1Z9,sales@zenithmetals.in,zenithmetals.in
Galaxy Enterprises,"12 Park Street, Mumbai 400001",98200 12345,27AABCG1234H1Z9,info@galaxyenterprises.in,galaxyenterprises.in
Kite Aeronautics,"Hangar 3, Jakkur Aerodrome, Bangalore 560064",+91 98111 22333,29AABCK3333R1Z4,fly@kiteaero.in,kiteaero.in
Sunrise Foods,,,,hello@sunrisefoods.in,
Bluepeak Logistics,"14 Nelamangala Industrial Area, Bangalore 562123",+91 98452 22222,29AABCB8888L1Z7,ops@bluepeak.in,https://www.bluepeak.in
Halcyon Labs,,,,,
"""

# ----------------------------------------------------------------------
# File B: fictional ERP export - 9 records
# ----------------------------------------------------------------------
ERP_LABEL = "erp"
ERP_FILENAME = "matching_erp_export.csv"
MATCHING_ERP_CSV = b"""company_name,address,phone,tax_id,email,website
Nimbus Supplies,"3 Linking Road, Mumbai 400050",98200 55555,27AABCN5678J1ZW,orders@nimbussupplies.in,nimbussupplies.in
ACME Industrials Private Limited,"No. 12, M.G. Road, Bangalore - 560001",+919876543210,29ABCDE1234F1Z5,sales@acme-industrial.com,https://www.acme-industrial.com
Bluepeak Logistics LLP,"14 Nelamangala Industrial Area, Bangalore 562123",+91 98452 22222,29AABCB8888L1Z7,ops@bluepeak.in,bluepeak.in
TechNova Solutions Pvt Ltd,"Plot 42 Hitech City Rd, Hyderabad-500081",+91 90000 12345,36AADCT1234M1Z8,contact@technova.io,https://technova.io/products
Zenith Metals,"8 Peenya Industrial Area, Bangalore 560058",+91 80 2839 4410,29AACZN7777P1ZB,sales@zenithmetals.in,zenithmetals.in
Galaxy Entertainment,"34 Marine Drive, Mumbai 400020",98200 99999,27AABCG9999H1Z1,bookings@galaxyentertainment.in,galaxyentertainment.in
Sunrise Foods & Beverages,,,,,
Atlas Ceramics,"22 Industrial Area, Morbi 363642",98250 76543,24AABCA8888D1ZK,sales@atlasceramics.in,atlasceramics.in
Halcyon Labs,,,,,
"""

BOTH_FILES: list[tuple[str, str, bytes]] = [
    (CRM_LABEL, CRM_FILENAME, MATCHING_CRM_CSV),
    (ERP_LABEL, ERP_FILENAME, MATCHING_ERP_CSV),
]

# ----------------------------------------------------------------------
# Expected outcomes - pure test fixture data, never read by the engine.
#
# Each expected pair is identified by (source_label, row_number) where
# row_number is the 1-based data row inside that CSV. "band" is the expected
# confidence band and "flags" the expected safety-rule flag codes.
# ----------------------------------------------------------------------
EXPECTED_PAIRS: list[dict] = [
    {
        "a": (CRM_LABEL, 2),  # Nimbus Supplies (CRM)
        "b": (ERP_LABEL, 1),  # Nimbus Supplies (ERP)
        "band": "auto_match",
        "flags": [],
        "story": "exact duplicate of the same fictional company in two systems -> score 1.0",
    },
    {
        "a": (CRM_LABEL, 1),  # Acme Industrial Pvt Ltd
        "b": (ERP_LABEL, 2),  # ACME Industrials Private Limited
        "band": "auto_match",
        "flags": [],
        "story": "spelling variation + phone/website formatting differences, same tax id",
    },
    {
        "a": (CRM_LABEL, 8),  # Bluepeak Logistics
        "b": (ERP_LABEL, 3),  # Bluepeak Logistics LLP
        "band": "auto_match",
        "flags": [],
        "story": "legal-suffix variation only -> identical normalized values",
    },
    {
        "a": (CRM_LABEL, 3),  # TechNova Solutions Private Limited
        "b": (ERP_LABEL, 4),  # TechNova Solutions Pvt Ltd
        "band": "auto_match",
        "flags": [],
        "story": "address formatting differences (Rd vs Road, hyphen), same phone/tax",
    },
    {
        "a": (CRM_LABEL, 4),  # Zenith Metals Pvt Ltd
        "b": (ERP_LABEL, 5),  # Zenith Metals
        "band": "review",
        "flags": ["CONFLICTING_TAX_ID"],
        "story": "same company details but CONFLICTING tax ids -> never auto-merged",
    },
    {
        "a": (CRM_LABEL, 7),  # Sunrise Foods (address/phone/tax missing)
        "b": (ERP_LABEL, 7),  # Sunrise Foods & Beverages (everything else missing)
        "band": "review",
        "flags": ["SINGLE_FIELD_EVIDENCE"],
        "story": "missing-field renormalization: only the name is comparable",
    },
    {
        "a": (CRM_LABEL, 9),  # Halcyon Labs (name only)
        "b": (ERP_LABEL, 9),  # Halcyon Labs (name only)
        "band": "review",
        "flags": ["SINGLE_FIELD_EVIDENCE"],
        "story": "identical names with every other field missing - name similarity "
        "alone must never auto-merge (safety-rule downgrade)",
    },
    {
        "a": (CRM_LABEL, 5),  # Galaxy Enterprises
        "b": (ERP_LABEL, 6),  # Galaxy Entertainment
        "band": "keep_separate",
        "flags": [],
        "story": "similar names but different street, phone and tax id -> below review cutoff",
    },
]

# Records that must NEVER be compared (no shared blocking key at all):
# Kite Aeronautics (CRM row 6) and Atlas Ceramics (ERP row 8).
EXPECTED_NOT_COMPARED: list[tuple] = [
    (CRM_LABEL, 6),
    (ERP_LABEL, 8),
]

# Aggregated expectations for one matching run over the full dataset.
EXPECTED_RUN = {
    "pairs_evaluated": 8,
    "auto_match_count": 4,
    "review_count": 3,
    "keep_separate_count": 1,
    "safety_block_count": 1,  # Halcyon: auto downgraded by SINGLE_FIELD_EVIDENCE
    "saved_candidates": 7,    # keep_separate pairs are counted, not stored
}
