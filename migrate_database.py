"""
migrate_database.py
───────────────────
Adds Foundation Donor Management tables to the existing SQLite database
WITHOUT deleting or modifying any existing data.

Run:  python migrate_database.py
"""

import sqlite3
import os
from datetime import datetime

DB_PATH = "revenue_tracker.db"


def log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")


def column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    cursor = conn.execute(f"PRAGMA table_info({table})")
    return any(row[1] == column for row in cursor.fetchall())


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
    )
    return cursor.fetchone() is not None


def migrate(db_path: str = DB_PATH):
    if not os.path.exists(db_path):
        log(f"⚠️  Database not found at '{db_path}'. Creating a fresh one.")

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL;")   # safe concurrent reads
    conn.execute("PRAGMA foreign_keys=ON;")

    log("Starting Foundation migration…")

    # ── 1. foundation_donors ─────────────────────────────────────────────────
    if not table_exists(conn, "foundation_donors"):
        log("Creating table: foundation_donors")
        conn.execute("""
            CREATE TABLE foundation_donors (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                name             TEXT    NOT NULL,
                email_enc        TEXT,
                phone_enc        TEXT,
                donor_type       TEXT    DEFAULT 'individual',
                recurring        INTEGER DEFAULT 0,
                recurring_amount REAL    DEFAULT 0,
                recurring_day    INTEGER DEFAULT 1,
                notes            TEXT,
                created_at       TEXT    DEFAULT (datetime('now'))
            )
        """)
    else:
        log("Table foundation_donors already exists — skipping CREATE.")
        # Add any missing columns gracefully
        new_columns = {
            "donor_type":       "TEXT DEFAULT 'individual'",
            "recurring":        "INTEGER DEFAULT 0",
            "recurring_amount": "REAL DEFAULT 0",
            "recurring_day":    "INTEGER DEFAULT 1",
            "notes":            "TEXT",
        }
        for col, definition in new_columns.items():
            if not column_exists(conn, "foundation_donors", col):
                log(f"  Adding missing column: foundation_donors.{col}")
                conn.execute(
                    f"ALTER TABLE foundation_donors ADD COLUMN {col} {definition}"
                )

    # ── 2. foundation_donations ───────────────────────────────────────────────
    if not table_exists(conn, "foundation_donations"):
        log("Creating table: foundation_donations")
        conn.execute("""
            CREATE TABLE foundation_donations (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                donor_id      INTEGER NOT NULL
                              REFERENCES foundation_donors(id) ON DELETE RESTRICT,
                amount        REAL    NOT NULL,
                currency      TEXT    DEFAULT 'USD',
                donation_date TEXT    NOT NULL,
                method        TEXT    DEFAULT 'bank_transfer',
                campaign      TEXT,
                notes         TEXT,
                receipt_no    TEXT,
                created_at    TEXT    DEFAULT (datetime('now'))
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_donations_donor "
            "ON foundation_donations(donor_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_donations_date "
            "ON foundation_donations(donation_date)"
        )
    else:
        log("Table foundation_donations already exists — skipping CREATE.")

    # ── 3. foundation_sponsorships ────────────────────────────────────────────
    if not table_exists(conn, "foundation_sponsorships"):
        log("Creating table: foundation_sponsorships")
        conn.execute("""
            CREATE TABLE foundation_sponsorships (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                sponsor_name  TEXT    NOT NULL,
                contact_name  TEXT,
                amount        REAL    NOT NULL,
                start_date    TEXT    NOT NULL,
                end_date      TEXT,
                tier          TEXT    DEFAULT 'Silver',
                deliverables  TEXT,
                notes         TEXT,
                created_at    TEXT    DEFAULT (datetime('now'))
            )
        """)
    else:
        log("Table foundation_sponsorships already exists — skipping CREATE.")

    # ── 4. foundation_grants ──────────────────────────────────────────────────
    if not table_exists(conn, "foundation_grants"):
        log("Creating table: foundation_grants")
        conn.execute("""
            CREATE TABLE foundation_grants (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                grantor       TEXT    NOT NULL,
                total_amount  REAL    NOT NULL,
                start_date    TEXT    NOT NULL,
                end_date      TEXT    NOT NULL,
                disbursement  TEXT    DEFAULT 'monthly',
                purpose       TEXT,
                notes         TEXT,
                created_at    TEXT    DEFAULT (datetime('now'))
            )
        """)
    else:
        log("Table foundation_grants already exists — skipping CREATE.")

    # ── 5. Ensure revenue_by_company exists (used by update_foundation_revenue)
    if not table_exists(conn, "revenue_by_company"):
        log("Creating table: revenue_by_company (not previously found)")
        conn.execute("""
            CREATE TABLE revenue_by_company (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT    NOT NULL,
                amount  REAL    NOT NULL,
                date    TEXT    NOT NULL
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_rev_company_date "
            "ON revenue_by_company(company, date)"
        )
    else:
        log("Table revenue_by_company already exists — skipping CREATE.")

    conn.commit()
    conn.close()
    log("✅ Migration complete. All existing data preserved.")


if __name__ == "__main__":
    migrate()
