"""Application configuration.

Every value has a sensible default so the prototype runs with zero
configuration. Environment variables can override defaults without
touching code (for example, set TRUSTGRAPH_DATABASE_URL when you later
move from SQLite to PostgreSQL).
"""
import os
from pathlib import Path

# backend/ directory (parent of the app package)
BASE_DIR = Path(__file__).resolve().parent.parent

# Project root (parent of backend/)
PROJECT_ROOT = BASE_DIR.parent

# SQLite database file location. The folder is created automatically.
DATA_DIR = Path(os.getenv("TRUSTGRAPH_DATA_DIR", str(BASE_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv(
    "TRUSTGRAPH_DATABASE_URL",
    f"sqlite:///{DATA_DIR / 'trustgraph.db'}",
)

# CORS: restricted to the local Vite dev server during development.
CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

# ------------------------------------------------------------------
# Matching engine configuration (used from Stage 3 onwards).
# These are prototype starting values, not scientifically validated
# thresholds. They are centralised here so they can be tuned in one place.
# ------------------------------------------------------------------
MATCH_WEIGHTS = {
    "company_name": 0.30,
    "address": 0.25,
    "phone": 0.25,
    "tax_id": 0.20,
}

AUTO_MERGE_THRESHOLD = 0.90   # score >= 0.90 and all safety checks pass
REVIEW_THRESHOLD = 0.65       # 0.65 <= score < 0.90 goes to human review

# Upload limits (used from Stage 2)
MAX_UPLOAD_SIZE_MB = 10
ALLOWED_UPLOAD_EXTENSIONS = {".csv", ".json"}

API_TITLE = "TrustGraph API"
API_VERSION = "0.1.0"
