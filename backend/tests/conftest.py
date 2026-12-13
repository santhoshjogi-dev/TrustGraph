"""Shared pytest fixtures for the TrustGraph backend test-suite.

Isolation strategy
------------------
- TRUSTGRAPH_DATA_DIR is redirected to backend/data-test BEFORE any app module
  is imported, so the development database (backend/data/trustgraph.db) is
  never touched by tests. Tests get their own database file instead.
- That file is deleted at the start of a test session, and every table is
  dropped and recreated before EACH test, so the suite is order-independent
  and repeatable.
- All payloads live in sample_payloads.py: 100% synthetic, fictional data.
"""

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Redirect the whole data directory for this process BEFORE app imports.
TEST_DATA_DIR = BACKEND_DIR / "data-test"
os.environ["TRUSTGRAPH_DATA_DIR"] = str(TEST_DATA_DIR)

TEST_DB_PATH = TEST_DATA_DIR / "trustgraph.db"
TEST_DATA_DIR.mkdir(parents=True, exist_ok=True)
# Remove the database file plus any WAL/SHM sidecar files left by a previous
# run (the engine enables WAL journal mode on every connection).
for suffix in ("", "-wal", "-shm"):
    sidecar = Path(str(TEST_DB_PATH) + suffix)
    if sidecar.exists():
        try:
            sidecar.unlink()
        except PermissionError:  # pragma: no cover - Windows file-lock edge case
            pass

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _create_schema_once():
    """Create all tables once per test session."""
    init_db()
    yield


@pytest.fixture(autouse=True)
def _fresh_tables():
    """Empty database before every test: drop + recreate all tables."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture
def db_session():
    """Direct database session for asserting persistence."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client():
    """FastAPI TestClient with lifespan (startup table creation) active."""
    with TestClient(app) as test_client:
        yield test_client
