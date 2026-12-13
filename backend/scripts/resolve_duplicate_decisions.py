r"""Inspect review_decisions for duplicates and archive them safely.

Stage 4 safeguard 2: the unique index uq_review_decisions_candidate (one
decision per candidate) is only created when no duplicate rows exist. This
script is the DOCUMENTED resolution path - it never silently deletes or
overwrites anything:

  Read-only report (default):
      python scripts\resolve_duplicate_decisions.py

  Archive duplicates (explicit action):
      python scripts\resolve_duplicate_decisions.py --archive

What --archive does - ALL of it inside ONE atomic transaction:
1. Finds every candidate with more than one decision row (read-only).
2. KEEPS the earliest decision per candidate (lowest id - the first decision
   a reviewer made) and copies every LATER duplicate row into the
   review_decisions_archived table.
3. Creates the archive table if it does not exist (DDL, inside the same
   transaction - SQLite supports transactional DDL).
4. Verifies EVERY copied row column by column against the original.
5. Removes only those copied rows from review_decisions.
6. Creates the unique index uq_review_decisions_candidate (DDL).
7. Writes one audit event per run.

If ANY step fails, the transaction is rolled back COMPLETELY: no row is
left archived or deleted, and even the archive table and the unique index
created inside the transaction are removed again. The database is left
exactly as it was, and the script exits non-zero with a clear message.
Because pysqlite's legacy transaction control autocommits DDL statements,
the engine created here uses the SQLAlchemy-documented SQLite recipe
(isolation_level=None + an explicit BEGIN on the engine's "begin" event)
so that DDL genuinely participates in the transaction.

Non-duplicate rows are never touched. After a successful --archive run,
restarting the app is no longer required (the index exists).
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import (  # noqa: E402
    Column,
    DateTime,
    MetaData,
    Table,
    create_engine,
    delete,
    event,
    func,
    insert,
    inspect,
    select,
    text,
)
from sqlalchemy.engine import Engine  # noqa: E402

from app.config import DATABASE_URL  # noqa: E402

DECISIONS_TABLE = "review_decisions"
ARCHIVE_TABLE = "review_decisions_archived"
UNIQUE_INDEX = "uq_review_decisions_candidate"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def create_transactional_engine(database_url: str) -> Engine:
    """Engine whose transactions include DDL (transactional DDL on SQLite).

    pysqlite's legacy transaction control only opens a transaction before
    DML statements, so CREATE TABLE / CREATE INDEX would AUTOCOMMIT even
    inside engine.begin() and could not be rolled back. This factory applies
    the SQLAlchemy-documented SQLite recipe: the DBAPI connection is put in
    isolation_level=None (autocommit) mode and SQLAlchemy's "begin" event
    emits an explicit BEGIN, so EVERY statement - DDL included - runs inside
    the transaction and is rolled back on failure.
    Reference: SQLAlchemy docs, dialects/sqlite.html,
    "Serializable isolation / Savepoints / Transactional DDL".
    """
    engine = create_engine(database_url)

    @event.listens_for(engine, "connect")
    def _disable_pysqlite_implicit_transactions(dbapi_connection, connection_record):
        # Stop pysqlite from managing transactions implicitly; the BEGIN is
        # emitted explicitly by the listener below, and COMMIT/ROLLBACK are
        # issued by SQLAlchemy at the end of each engine.begin() block.
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _emit_explicit_begin(conn):
        conn.exec_driver_sql("BEGIN")

    return engine


def get_decisions_table(engine):
    """Reflected review_decisions table, or None if the table is missing."""
    # NOTE: MetaData.reflect(only=[...]) RAISES InvalidRequestError when the
    # requested table does not exist, so the existence is checked first. This
    # keeps the friendly "nothing to do" branch reachable (bug fix, Part 1b).
    if DECISIONS_TABLE not in inspect(engine).get_table_names():
        return None
    metadata = MetaData()
    metadata.reflect(bind=engine, only=[DECISIONS_TABLE])
    return metadata.tables.get(DECISIONS_TABLE)


def find_duplicate_rows(connection, decisions_table) -> list[dict]:
    """All decision rows belonging to candidates with more than one row."""
    duplicate_ids = [
        row[0]
        for row in connection.execute(
            select(decisions_table.c.match_candidate_id)
            .group_by(decisions_table.c.match_candidate_id)
            .having(func.count(decisions_table.c.id) > 1)
        )
    ]
    if not duplicate_ids:
        return []
    rows = connection.execute(
        select(decisions_table)
        .where(decisions_table.c.match_candidate_id.in_(duplicate_ids))
        .order_by(decisions_table.c.match_candidate_id, decisions_table.c.id)
    ).all()
    return [dict(row._mapping) for row in rows]


def print_report(duplicate_rows: list[dict]) -> None:
    if not duplicate_rows:
        print("No duplicate review decisions found. The unique index can be created.")
        return
    print(f"{len(duplicate_rows)} duplicate decision row(s) detected:\n")
    for row in duplicate_rows:
        print(
            f"  decision_id={row['id']}  candidate={row['match_candidate_id']}  "
            f"decision={row['decision']!r}  reviewer={row['reviewer']!r}  "
            f"created={row['created_at']}"
        )
    print(
        "\nThe earliest row per candidate is the KEEPER. "
        "Run with --archive to move the later duplicates to "
        f"{ARCHIVE_TABLE} (copied first, never silently deleted)."
    )


def build_archive_table(decisions_table) -> Table:
    """Archive table definition: identical columns plus archived_at.

    The table is NOT created here - creation happens inside the archival
    transaction so that it rolls back together with everything else.
    """
    archive_columns = [
        Column(column.name, column.type, nullable=column.nullable,
               primary_key=column.primary_key)
        for column in decisions_table.columns
    ]
    archive_columns.append(Column("archived_at", DateTime, nullable=True))
    return Table(ARCHIVE_TABLE, MetaData(), *archive_columns)


def get_existing_archive_table(connection):
    """Reflected archive table, or None if it does not exist yet."""
    if ARCHIVE_TABLE not in inspect(connection).get_table_names():
        return None
    metadata = MetaData()
    metadata.reflect(bind=connection, only=[ARCHIVE_TABLE])
    return metadata.tables.get(ARCHIVE_TABLE)


def verify_archived_copies(connection, archive, to_archive: list[dict]) -> None:
    """Every copied row must exist and match the original column by column.

    Runs INSIDE the transaction, before any original row is removed. Any
    mismatch raises and the caller's transaction rolls back completely.
    """
    archived_ids = [row["id"] for row in to_archive]
    copied_rows = connection.execute(
        select(archive).where(archive.c.id.in_(archived_ids))
    ).all()
    copies_by_id = {row._mapping["id"]: dict(row._mapping) for row in copied_rows}

    for original in to_archive:
        copy = copies_by_id.get(original["id"])
        if copy is None:
            raise RuntimeError(
                f"Archive verification failed: decision row {original['id']} "
                f"was not found in {ARCHIVE_TABLE}."
            )
        for column_name, value in original.items():
            if copy.get(column_name) != value:
                raise RuntimeError(
                    f"Archive verification failed for decision row {original['id']}: "
                    f"column {column_name!r} is {copy.get(column_name)!r} in "
                    f"{ARCHIVE_TABLE} but {value!r} in the original row."
                )
        if copy.get("archived_at") is None:
            raise RuntimeError(
                f"Archive verification failed: decision row {original['id']} "
                f"has no archived_at timestamp in {ARCHIVE_TABLE}."
            )


def archive_duplicates(engine, decisions_table) -> int:
    """Archive all later duplicates ATOMICALLY and create the unique index.

    One engine.begin() transaction covers: archive-table creation (DDL),
    copying every later duplicate, full verification of every copied row,
    deletion of the archived originals, unique-index creation (DDL) and the
    audit event. Any failure rolls the ENTIRE operation back - the database
    is left exactly as it was (including DDL made inside the transaction).
    """
    # Phase 1 - read-only inspection and planning (no writes yet).
    with engine.connect() as connection:
        duplicate_rows = find_duplicate_rows(connection, decisions_table)
    if not duplicate_rows:
        print("Nothing to archive: no duplicate review decisions exist.")
        return 0

    keepers: dict[int, int] = {}
    for row in duplicate_rows:
        candidate = row["match_candidate_id"]
        if candidate not in keepers or row["id"] < keepers[candidate]:
            keepers[candidate] = row["id"]

    to_archive = [row for row in duplicate_rows if row["id"] != keepers[row["match_candidate_id"]]]
    archived_ids = [row["id"] for row in to_archive]

    with engine.connect() as connection:
        archive = get_existing_archive_table(connection)
    archive_table_created = False
    if archive is None:
        archive = build_archive_table(decisions_table)
        archive_table_created = True

    # Phase 2 - the complete archival operation in ONE atomic transaction.
    try:
        with engine.begin() as connection:
            # 1. Archive-table creation (DDL) - inside the transaction.
            if archive_table_created:
                archive.create(connection)

            # 2. Copy every later duplicate (never silently deleted).
            for row in to_archive:
                payload = dict(row)
                payload["archived_at"] = utcnow()
                connection.execute(insert(archive).values(**payload))

            # 3. Verify EVERY copied row, column by column.
            verify_archived_copies(connection, archive, to_archive)

            # 4. Remove only the verified archived originals.
            connection.execute(
                delete(decisions_table).where(decisions_table.c.id.in_(archived_ids))
            )
            still_there = connection.execute(
                select(func.count()).select_from(decisions_table).where(
                    decisions_table.c.id.in_(archived_ids)
                )
            ).scalar()
            if still_there:
                raise RuntimeError(
                    f"{still_there} archived row(s) were not removed from {DECISIONS_TABLE}."
                )
            if find_duplicate_rows(connection, decisions_table):
                raise RuntimeError(
                    f"Unexpected duplicates remain in {DECISIONS_TABLE} after deletion."
                )

            # 5. Unique-index creation (DDL) - inside the same transaction.
            connection.execute(
                text(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS {UNIQUE_INDEX} "
                    f"ON {DECISIONS_TABLE} (match_candidate_id)"
                )
            )

            # 6. Audit event - inside the same transaction.
            connection.execute(
                text(
                    "INSERT INTO audit_events "
                    "(entity_type, entity_id, action, actor, details, created_at) VALUES "
                    "('schema_migration', 'review_decisions', 'duplicate_decisions_archived', "
                    "'system:migration', :details, :created_at)"
                ),
                {
                    "details": json.dumps(
                        {
                            "archived_rows": [
                                {"decision_id": row["id"], "match_candidate_id": row["match_candidate_id"]}
                                for row in to_archive
                            ],
                            "kept_rows": keepers,
                            "index_created": UNIQUE_INDEX,
                        },
                        ensure_ascii=False,
                    ),
                    "created_at": utcnow(),
                },
            )
    except Exception:
        print(
            f"\nArchival FAILED - the transaction was rolled back completely; "
            f"the database is unchanged (no rows archived or deleted, "
            f"no index created, no audit event written).",
            file=sys.stderr,
        )
        raise

    # Success messages only AFTER the transaction has committed.
    if archive_table_created:
        print(f"Created archive table {ARCHIVE_TABLE} (inside the archival transaction).")
    for row in to_archive:
        print(
            f"Archived decision row id={row['id']} (candidate "
            f"{row['match_candidate_id']}, {row['decision']!r} by {row['reviewer']!r}); "
            f"kept id={keepers[row['match_candidate_id']]}."
        )

    print(
        f"\n{len(to_archive)} row(s) archived, unique index ensured, audit event written "
        f"in ONE atomic transaction (all-or-nothing)."
    )
    print("Restarting the app is not required: the unique index already exists.")
    return len(to_archive)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--archive",
        action="store_true",
        help="archive later duplicates to review_decisions_archived and create the unique index",
    )
    args = parser.parse_args()

    engine = create_transactional_engine(DATABASE_URL)
    decisions_table = get_decisions_table(engine)
    if decisions_table is None:
        print("No review_decisions table found at this database - nothing to do.")
        return 0

    with engine.connect() as connection:
        duplicate_rows = find_duplicate_rows(connection, decisions_table)
    print_report(duplicate_rows)

    if args.archive:
        if not duplicate_rows:
            # Explicit action with nothing to do (safe to rerun after a
            # previous archival): report it, then still ensure the index.
            print("Nothing to archive: no duplicate review decisions exist.")
            with engine.begin() as connection:
                connection.execute(
                    text(
                        f"CREATE UNIQUE INDEX IF NOT EXISTS {UNIQUE_INDEX} "
                        f"ON {DECISIONS_TABLE} (match_candidate_id)"
                    )
                )
            print(f"Unique index {UNIQUE_INDEX} ensured.")
        else:
            try:
                archive_duplicates(engine, decisions_table)
            except Exception as exc:  # noqa: BLE001 - report and exit non-zero
                print(
                    f"\nERROR: archival aborted and rolled back completely: {exc}",
                    file=sys.stderr,
                )
                print(
                    "The database was left exactly as it was. "
                    "Resolve the issue and re-run --archive.",
                    file=sys.stderr,
                )
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
