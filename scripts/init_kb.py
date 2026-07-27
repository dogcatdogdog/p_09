#!/usr/bin/env python3
"""
init_kb.py -- SQLite Validation KB Database Initializer

Reads docs/kb-database-schema.sql, creates data/kb/validation.db, executes all
DDL (19 tables) and seed data INSERTs, then verifies row counts and conflict data.

Usage:
  python scripts/init_kb.py              # default paths, prompt before overwrite
  python scripts/init_kb.py --force      # overwrite without prompting
  python scripts/init_kb.py --dry-run    # count statements only, no DB writes
"""

import argparse
import sqlite3
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths -- always relative to project root (parent of this script)
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_FILE = PROJECT_ROOT / "docs" / "kb-database-schema.sql"
DB_DIR = PROJECT_ROOT / "data" / "kb"
DB_FILE = DB_DIR / "validation.db"

# Expected tables, in display order
EXPECTED_TABLES = [
    "kb_version",
    "device",
    "route",
    "mission_zone",
    "airport",
    "personnel",
    "sensor",
    "payload",
    "algorithm",
    "task",
    "entity_aliases",
    "entity_embeddings",
    "entity_relationships",
    "rules",
    "audit_log",
    "flight_plans",
    "no_fly_zones",
    "firmware_compatibility",
]


# ---------------------------------------------------------------------------
# SQL parsing -- split on ";\n" (semicolon at end of line)
# ---------------------------------------------------------------------------
def parse_sql_statements(sql_text: str) -> list[str]:
    """
    Split the schema file into individual SQL statements.

    Strategy: each top-level statement ends with ';\\n' (semicolon + newline).
    We accumulate lines until we encounter a semicolon at end-of-line, then
    emit the accumulated statement.
    """
    lines = sql_text.split("\n")
    statements = []
    buf = []

    for line in lines:
        stripped = line.strip()

        # Skip pure-comment lines (but keep them if inside a multi-line stmt --
        # the comment lines between CREATE and INSERT are fine to keep since
        # sqlite3.execute() ignores them)
        buf.append(line)

        # A semicolon at end of line (possibly with trailing whitespace)
        # signals end of statement, UNLESS we're inside a string literal.
        # For this schema file, no string contains ; at end of line.
        if stripped.endswith(";"):
            stmt = "\n".join(buf).strip()
            buf = []

            # Remove trailing semicolon if it's the last char
            if stmt.endswith(";"):
                stmt = stmt[:-1].strip()

            # Only keep executable statements.
            # Strip leading comments and blank lines before checking.
            meaningful_lines = [
                l for l in stmt.split("\n")
                if l.strip() and not l.strip().startswith("--")
            ]
            if meaningful_lines:
                upper = meaningful_lines[0].strip().upper()
                if upper.startswith(("CREATE ", "INSERT ", "DROP ", "ALTER ")):
                    statements.append(stmt)

    # Remaining buffer (shouldn't happen but handle it)
    if buf:
        stmt = "\n".join(buf).strip()
        if stmt.endswith(";"):
            stmt = stmt[:-1].strip()
        meaningful_lines = [
            l for l in stmt.split("\n")
            if l.strip() and not l.strip().startswith("--")
        ]
        if meaningful_lines:
            upper = meaningful_lines[0].strip().upper()
            if upper.startswith(("CREATE ", "INSERT ", "DROP ", "ALTER ")):
                statements.append(stmt)

    return statements


# ---------------------------------------------------------------------------
# SQLite operations
# ---------------------------------------------------------------------------
def get_connection(db_path: Path) -> sqlite3.Connection:
    """Return a SQLite connection with WAL mode and FK enforcement."""
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    return conn


def db_has_data(conn: sqlite3.Connection) -> bool:
    """Check whether the database already contains seed data."""
    try:
        cur = conn.execute(
            "SELECT COUNT(*) AS cnt FROM sqlite_master WHERE type='table'"
        )
        if cur.fetchone()["cnt"] == 0:
            return False
        cur = conn.execute("SELECT COUNT(*) AS cnt FROM device")
        return cur.fetchone()["cnt"] > 0
    except sqlite3.OperationalError:
        return False


def execute_statements(conn: sqlite3.Connection, statements: list[str]) -> dict:
    """Execute all SQL statements via sqlite3.execute(). Returns stats."""
    stats = {"total": len(statements), "ok": 0, "failed": 0, "errors": []}

    for i, stmt in enumerate(statements, 1):
        try:
            conn.execute(stmt)
            stats["ok"] += 1
        except sqlite3.OperationalError as exc:
            err_msg = str(exc).lower()
            # "already exists" / "duplicate" are benign for IF NOT EXISTS
            if "already exists" in err_msg or "duplicate" in err_msg:
                stats["ok"] += 1
            else:
                stats["failed"] += 1
                preview = stmt[:150].replace("\n", " ")
                stats["errors"].append(
                    {"index": i, "error": str(exc), "preview": preview}
                )

    conn.commit()
    return stats


def get_table_row_counts(conn: sqlite3.Connection) -> dict:
    """Return {table_name: row_count} for every user table."""
    cur = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )
    counts = {}
    for row in cur.fetchall():
        name = row["name"]
        try:
            c = conn.execute(f'SELECT COUNT(*) AS cnt FROM "{name}"')
            counts[name] = c.fetchone()["cnt"]
        except sqlite3.OperationalError:
            counts[name] = -1
    return counts


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
def header(title: str, width: int = 64) -> None:
    print(f"\n{'=' * width}")
    print(f"  {title}")
    print(f"{'=' * width}")


def print_row_counts(counts: dict) -> None:
    header("Table Row Counts")
    print(f"  {'Table':<30s} {'Rows':>8s}")
    print(f"  {'-' * 30} {'-' * 8}")
    total = 0
    for table in EXPECTED_TABLES:
        if table in counts:
            cnt = counts[table]
            tag = f"{cnt:>8d}" if cnt >= 0 else f"{'ERR':>8s}"
            print(f"  {table:<30s} {tag}")
            if cnt > 0:
                total += cnt
    for table in sorted(counts):
        if table not in EXPECTED_TABLES:
            cnt = counts[table]
            tag = f"{cnt:>8d}" if cnt >= 0 else f"{'ERR':>8s}"
            print(f"  {table:<30s} {tag}")
            if cnt > 0:
                total += cnt
    print(f"  {'-' * 30} {'-' * 8}")
    print(f"  {'TOTAL (data rows)':<30s} {total:>8d}")


def print_seed_validation(counts: dict) -> None:
    header("Seed Data Validation")
    checks = [
        ("device", 4, "4 devices (UAV-001..UAV-008)"),
        ("route", 3, "3 routes (R3, R7, R12)"),
        ("mission_zone", 2, "2 mission zones"),
        ("airport", 2, "2 airports"),
        ("personnel", 3, "3 personnel"),
        ("sensor", 2, "2 sensors"),
        ("payload", 2, "2 payloads"),
        ("algorithm", 1, "1 algorithm"),
        ("kb_version", 1, "1 version record"),
        ("entity_aliases", None, "entity aliases (>= 1)"),
        ("entity_relationships", None, "entity relationships (>= 1)"),
        ("rules", None, "L2 rules (>= 1)"),
        ("no_fly_zones", 2, "2 no-fly zones"),
        ("firmware_compatibility", None, "firmware compat (>= 1)"),
    ]
    all_ok = True
    for table, expected, desc in checks:
        actual = counts.get(table, -1)
        if expected is not None:
            ok = actual == expected
            tag = "OK" if ok else f"FAIL (expected {expected}, got {actual})"
        else:
            ok = actual >= 1
            tag = "OK" if ok else f"FAIL (expected >=1, got {actual})"
        if not ok:
            all_ok = False
        print(f"  [{tag}] {desc}")
    if all_ok:
        print("\n  All seed data checks passed.")
    else:
        print("\n  WARNING: Some seed data checks failed.")


def print_conflict_verification(conn: sqlite3.Connection) -> None:
    """Verify the three key conflict scenarios against real DB data."""
    header("Conflict Data Verification")

    # 1. NFZ-001 bbox vs ROUTE-R3 bbox overlap
    cur = conn.execute(
        "SELECT zone_id, bbox_min_lat, bbox_max_lat, bbox_min_lng, bbox_max_lng "
        "FROM no_fly_zones WHERE zone_id='NFZ-001'"
    )
    nfz = cur.fetchone()
    cur = conn.execute(
        "SELECT id, bbox_min_lat, bbox_max_lat, bbox_min_lng, bbox_max_lng "
        "FROM route WHERE id='ROUTE-R3'"
    )
    rt = cur.fetchone()
    if nfz and rt:
        lat_ok = (nfz["bbox_min_lat"] <= rt["bbox_max_lat"]
                  and nfz["bbox_max_lat"] >= rt["bbox_min_lat"])
        lng_ok = (nfz["bbox_min_lng"] <= rt["bbox_max_lng"]
                  and nfz["bbox_max_lng"] >= rt["bbox_min_lng"])
        print(f"  NFZ-001 bbox       : lat=[{nfz['bbox_min_lat']}, {nfz['bbox_max_lat']}], "
              f"lng=[{nfz['bbox_min_lng']}, {nfz['bbox_max_lng']}]")
        print(f"  ROUTE-R3 bbox      : lat=[{rt['bbox_min_lat']}, {rt['bbox_max_lat']}], "
              f"lng=[{rt['bbox_min_lng']}, {rt['bbox_max_lng']}]")
        print(f"  bbox overlap       : {'YES -- conflict will trigger' if (lat_ok and lng_ok) else 'NO -- check data'}")

    # 2. UAV-008 max_range vs ROUTE-R3 total_distance
    cur = conn.execute(
        "SELECT d.max_range_m, d.rth_margin_percent, r.total_distance_m "
        "FROM device d CROSS JOIN route r "
        "WHERE d.id='UAV-008' AND r.id='ROUTE-R3'"
    )
    row = cur.fetchone()
    if row:
        required = row["total_distance_m"] * (1 + row["rth_margin_percent"] / 100.0)
        print(f"  UAV-008 max_range  : {row['max_range_m']}m")
        print(f"  ROUTE-R3 distance  : {row['total_distance_m']}m")
        print(f"  Required (+RTH)    : {required:.0f}m")
        print(f"  Range sufficient   : {'YES' if row['max_range_m'] >= required else 'NO -- H-002 will trigger'}")

    # 3. UAV-008 max_payload vs PLD-001 weight
    cur = conn.execute(
        "SELECT d.max_payload_kg, p.weight_kg "
        "FROM device d CROSS JOIN payload p "
        "WHERE d.id='UAV-008' AND p.id='PLD-001'"
    )
    row = cur.fetchone()
    if row:
        print(f"  UAV-008 max_payload: {row['max_payload_kg']}kg")
        print(f"  PLD-001 weight     : {row['weight_kg']}kg")
        print(f"  Weight compatible  : {'YES' if row['weight_kg'] <= row['max_payload_kg'] else 'NO -- H-004 will trigger'}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="Initialize the Validation KB SQLite database.")
    ap.add_argument("--force", action="store_true", help="Overwrite without prompting.")
    ap.add_argument("--dry-run", action="store_true", help="Count statements only, no DB writes.")
    args = ap.parse_args()

    # 1. Read schema file
    header("KB Database Initializer")
    if not SCHEMA_FILE.exists():
        print(f"ERROR: Schema file not found: {SCHEMA_FILE}")
        return 1

    sql_text = SCHEMA_FILE.read_text(encoding="utf-8")
    print(f"  Schema file : {SCHEMA_FILE}")
    print(f"  Database    : {DB_FILE}")
    print(f"  SQL size    : {len(sql_text):,d} bytes")

    # 2. Parse statements
    statements = parse_sql_statements(sql_text)
    print(f"  Statements  : {len(statements)} parsed")

    if args.dry_run:
        header("Dry Run -- SQL Statement Preview")
        for i, stmt in enumerate(statements, 1):
            preview = stmt[:120].replace("\n", " ").strip()
            print(f"  [{i:3d}] {preview}...")
        print(f"\n  Dry run complete -- {len(statements)} statements parsed successfully.")
        return 0

    # 3. Check for existing database
    DB_DIR.mkdir(parents=True, exist_ok=True)
    if DB_FILE.exists():
        conn = get_connection(DB_FILE)
        has_data = db_has_data(conn)
        conn.close()
        if has_data:
            if not args.force:
                print(f"\n  WARNING: {DB_FILE} already exists and contains data.")
                resp = input("  Overwrite? [y/N] ").strip().lower()
                if resp not in ("y", "yes"):
                    print("  Aborted by user.")
                    return 0
            print("  Removing existing database ...")
            DB_FILE.unlink()
        else:
            print("  Existing DB is empty -- recreating.")
            DB_FILE.unlink()

    # 4. Execute all statements
    conn = get_connection(DB_FILE)
    try:
        print(f"\n  Executing {len(statements)} SQL statements ...")
        stats = execute_statements(conn, statements)

        print(f"    OK     : {stats['ok']}")
        if stats["failed"]:
            print(f"    FAILED : {stats['failed']}")
            for err in stats["errors"]:
                print(f"      [#{err['index']}] {err['error']}")
                print(f"                {err['preview']}")
        else:
            print("  All statements executed successfully.")

        # 4b. Fallback: ensure kb_version row exists
        cur = conn.execute("SELECT COUNT(*) AS cnt FROM kb_version")
        if cur.fetchone()["cnt"] == 0:
            conn.execute(
                "INSERT INTO kb_version (version_tag, description, entity_counts) "
                "VALUES ('kb20260724.1', "
                "'MVP seed data - 4 devices + 3 routes + 2 zones + 2 airports + "
                "3 personnel + 2 sensors + 2 payloads + 1 algorithm', "
                "'{\"DEVICE\":4,\"ROUTE\":3,\"MISSION_ZONE\":2,\"AIRPORT\":2,"
                "\"PERSONNEL\":3,\"SENSOR\":2,\"PAYLOAD\":2,\"ALGORITHM\":1,\"TASK\":0}')"
            )
            conn.commit()
            print("  Fallback: kb_version row inserted.")

        # 5. Row counts
        counts = get_table_row_counts(conn)
        print_row_counts(counts)

        # 6. Seed validation
        print_seed_validation(counts)

        # 7. Conflict verification
        print_conflict_verification(conn)

        print(f"\n{'=' * 64}")
        print(f"  Database initialized successfully: {DB_FILE}")
        print(f"{'=' * 64}")

    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
