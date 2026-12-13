"""TrustGraph API entry point.

Run from the backend/ directory with:
    python -m uvicorn app.main:app --reload --port 8000

Stage 1: app shell, database bootstrap, /api/health.
Stage 2: /api/imports/* (preview, upload, history, detail, records, errors)
         with one consistent error envelope for every 4xx response.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .api.imports import router as imports_router
from .config import API_TITLE, API_VERSION, CORS_ORIGINS, DATABASE_URL
from .database import engine, init_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("trustgraph")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create database tables when the server starts."""
    init_db()
    logger.info("Database ready: %s", DATABASE_URL)
    yield


app = FastAPI(
    title=API_TITLE,
    description=(
        "Explainable customer knowledge graph for trustworthy, high-velocity "
        "hybrid B2B sales. CODERED'26 - Track PS01 (Customer Knowledge Graph)."
    ),
    version=API_VERSION,
    lifespan=lifespan,
)

# CORS is restricted to the local Vite dev server (used from Stage 5).
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ----------------------------------------------------------------------
# Consistent error envelope for every non-2xx response:
#   {"success": false, "error": {"code", "message", "details"}}
# ----------------------------------------------------------------------
@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail:
        error = {
            "code": str(detail["code"]),
            "message": str(detail.get("message", "")),
            "details": detail.get("details") or {},
        }
    else:
        error = {"code": "HTTP_ERROR", "message": str(detail), "details": {}}
    return JSONResponse(status_code=exc.status_code, content={"success": False, "error": error})


@app.exception_handler(RequestValidationError)
async def request_validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    problems = []
    for item in exc.errors():
        location = ".".join(str(part) for part in item.get("loc", []))
        problems.append(f"{location}: {item.get('msg', 'invalid value')}")
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request validation failed.",
                "details": {"problems": problems},
            },
        },
    )


app.include_router(imports_router)


@app.get("/api/health", tags=["system"])
def health_check() -> dict:
    """Liveness probe: confirms the API and the database are reachable."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "service": API_TITLE,
            "version": API_VERSION,
            "database": "connected",
        }
    except Exception as exc:  # pragma: no cover - defensive branch
        return {
            "status": "degraded",
            "service": API_TITLE,
            "version": API_VERSION,
            "database": f"error: {exc}",
        }
