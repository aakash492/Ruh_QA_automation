"""
database.py — Autonomous QA Intelligence Agent
SQLite-backed test case repository and result storage.
"""

import sqlite3
import json
import uuid
from datetime import datetime
from pathlib import Path
from contextlib import contextmanager
from typing import Optional

from config import config


def get_db_path() -> str:
    path = Path(config.db.path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


@contextmanager
def get_connection():
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    """Create all tables if they don't exist."""
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS test_cases (
                id          TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                description TEXT,
                steps       TEXT,        -- JSON array of step strings
                expected    TEXT,
                module      TEXT,
                priority    TEXT DEFAULT 'P2',
                tags        TEXT,        -- JSON array
                source      TEXT,        -- 'upload' | 'ai_gen' | 'jira' | 'linear' | 'story'
                source_ref  TEXT,        -- external ID if from Jira/Linear
                status      TEXT DEFAULT 'active',
                created_at  TEXT,
                updated_at  TEXT
            );

            CREATE TABLE IF NOT EXISTS test_runs (
                id          TEXT PRIMARY KEY,
                run_batch   TEXT,        -- groups tests from same execution
                test_case_id TEXT REFERENCES test_cases(id),
                browser     TEXT,
                status      TEXT,        -- 'passed' | 'failed' | 'flaky' | 'skipped'
                duration_ms INTEGER,
                error_msg   TEXT,
                screenshot  TEXT,        -- file path
                video       TEXT,        -- video file path
                started_at  TEXT,
                finished_at TEXT
            );

            CREATE TABLE IF NOT EXISTS bugs (
                id          TEXT PRIMARY KEY,
                title       TEXT NOT NULL,
                description TEXT,
                steps_to_reproduce TEXT,
                expected    TEXT,
                actual      TEXT,
                module      TEXT,
                priority    TEXT DEFAULT 'P1',
                rca         TEXT,        -- root cause analysis text
                source_test TEXT REFERENCES test_cases(id),
                source_run  TEXT REFERENCES test_runs(id),
                status      TEXT DEFAULT 'pending_approval',
                external_id TEXT,        -- Jira/Linear ID after push
                external_url TEXT,
                created_at  TEXT,
                updated_at  TEXT
            );

            CREATE TABLE IF NOT EXISTS healing_log (
                id          TEXT PRIMARY KEY,
                test_case_id TEXT REFERENCES test_cases(id),
                old_selector TEXT,
                new_selector TEXT,
                healed_at   TEXT,
                confidence  REAL
            );

            CREATE TABLE IF NOT EXISTS risk_scores (
                id          TEXT PRIMARY KEY,
                module      TEXT,
                score       REAL,        -- 0.0 – 1.0
                factors     TEXT,        -- JSON object
                computed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS stories (
                id          TEXT PRIMARY KEY,
                title       TEXT NOT NULL,
                description TEXT,
                source      TEXT,        -- 'jira' | 'linear'
                source_ref  TEXT,        -- external key (e.g. RP-123, linear UUID)
                source_url  TEXT,        -- link to Jira/Linear
                module      TEXT,
                priority    TEXT DEFAULT 'P2',
                status      TEXT DEFAULT 'open',  -- open | tests_generated
                labels      TEXT,        -- JSON array
                issue_type  TEXT,        -- Bug, Story, Task, etc.
                tests_count INTEGER DEFAULT 0,
                synced_at   TEXT,
                updated_at  TEXT
            );

            CREATE TABLE IF NOT EXISTS test_scripts (
                id          TEXT PRIMARY KEY,
                story_id    TEXT,
                test_case_id TEXT,
                name        TEXT NOT NULL,
                language    TEXT DEFAULT 'playwright',  -- playwright | cypress | selenium
                script      TEXT,        -- the actual code
                framework   TEXT DEFAULT 'pytest',
                status      TEXT DEFAULT 'generated',   -- generated | reviewed | approved
                created_at  TEXT,
                updated_at  TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_scripts_story ON test_scripts(story_id);
            CREATE INDEX IF NOT EXISTS idx_stories_source ON stories(source);
            CREATE INDEX IF NOT EXISTS idx_stories_ref    ON stories(source_ref);

            CREATE INDEX IF NOT EXISTS idx_tc_module   ON test_cases(module);
            CREATE INDEX IF NOT EXISTS idx_tc_priority ON test_cases(priority);
            CREATE INDEX IF NOT EXISTS idx_tr_batch    ON test_runs(run_batch);
            CREATE INDEX IF NOT EXISTS idx_bugs_status ON bugs(status);
        """)
    # Migration: add video column if it doesn't exist yet
    with get_connection() as conn:
        try:
            conn.execute("ALTER TABLE test_runs ADD COLUMN video TEXT")
        except Exception:
            pass  # column already exists
    print("[DB] Initialized database at", get_db_path())


# ── Test Case CRUD ────────────────────────────────────────────────────────────

def upsert_test_case(tc: dict) -> str:
    now = datetime.utcnow().isoformat()
    tc_id = tc.get("id") or str(uuid.uuid4())
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM test_cases WHERE id=?", (tc_id,)).fetchone()
        if existing:
            conn.execute("""
                UPDATE test_cases SET name=?, description=?, steps=?, expected=?,
                module=?, priority=?, tags=?, source=?, source_ref=?, updated_at=?
                WHERE id=?
            """, (
                tc["name"], tc.get("description"), json.dumps(tc.get("steps", [])),
                tc.get("expected"), tc.get("module"), tc.get("priority", "P2"),
                json.dumps(tc.get("tags", [])), tc.get("source"), tc.get("source_ref"),
                now, tc_id
            ))
        else:
            conn.execute("""
                INSERT INTO test_cases (id, name, description, steps, expected,
                module, priority, tags, source, source_ref, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                tc_id, tc["name"], tc.get("description"), json.dumps(tc.get("steps", [])),
                tc.get("expected"), tc.get("module"), tc.get("priority", "P2"),
                json.dumps(tc.get("tags", [])), tc.get("source"), tc.get("source_ref"),
                now, now
            ))
    return tc_id


def update_test_case_status(tc_id: str, status: str):
    now = datetime.utcnow().isoformat()
    with get_connection() as conn:
        conn.execute(
            "UPDATE test_cases SET status=?, updated_at=? WHERE id=?",
            (status, now, tc_id),
        )


def update_test_case_fields(tc_id: str, name: Optional[str] = None,
                            steps: Optional[list] = None,
                            expected: Optional[str] = None) -> bool:
    """Patch a test case's editable fields. Returns True if a row was updated."""
    assignments = []
    params = []
    if name is not None:
        assignments.append("name=?")
        params.append(name)
    if steps is not None:
        assignments.append("steps=?")
        params.append(json.dumps(steps))
    if expected is not None:
        assignments.append("expected=?")
        params.append(expected)
    if not assignments:
        return False
    assignments.append("updated_at=?")
    params.append(datetime.utcnow().isoformat())
    params.append(tc_id)
    with get_connection() as conn:
        cur = conn.execute(
            f"UPDATE test_cases SET {', '.join(assignments)} WHERE id=?",
            tuple(params),
        )
        return cur.rowcount > 0


def get_test_case(tc_id: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM test_cases WHERE id=?", (tc_id,)).fetchone()
    return dict(row) if row else None


def get_all_test_cases(module: Optional[str] = None, priority: Optional[str] = None) -> list:
    query = "SELECT * FROM test_cases WHERE status='active'"
    params = []
    if module:
        query += " AND module=?"
        params.append(module)
    if priority:
        query += " AND priority=?"
        params.append(priority)
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


# ── Test Run CRUD ─────────────────────────────────────────────────────────────

def save_test_run(run: dict) -> str:
    run_id = run.get("id") or str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    with get_connection() as conn:
        conn.execute("""
            INSERT OR REPLACE INTO test_runs
            (id, run_batch, test_case_id, browser, status, duration_ms,
             error_msg, screenshot, video, started_at, finished_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, (
            run_id, run.get("run_batch"), run["test_case_id"],
            run.get("browser", "chromium"), run["status"],
            run.get("duration_ms"), run.get("error_msg"),
            run.get("screenshot"), run.get("video"),
            run.get("started_at", now), run.get("finished_at", now)
        ))
    return run_id


def get_failed_runs(run_batch: Optional[str] = None) -> list:
    query = "SELECT tr.*, tc.name, tc.module FROM test_runs tr JOIN test_cases tc ON tr.test_case_id=tc.id WHERE tr.status IN ('failed','flaky')"
    params = []
    if run_batch:
        query += " AND tr.run_batch=?"
        params.append(run_batch)
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


# ── Bug CRUD ──────────────────────────────────────────────────────────────────

def save_bug(bug: dict) -> str:
    bug_id = bug.get("id") or str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    with get_connection() as conn:
        conn.execute("""
            INSERT OR REPLACE INTO bugs
            (id, title, description, steps_to_reproduce, expected, actual,
             module, priority, rca, source_test, source_run, status, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            bug_id, bug["title"], bug.get("description"),
            bug.get("steps_to_reproduce"), bug.get("expected"), bug.get("actual"),
            bug.get("module"), bug.get("priority", "P1"), bug.get("rca"),
            bug.get("source_test"), bug.get("source_run"),
            bug.get("status", "pending_approval"), now, now
        ))
    return bug_id


def update_bug_status(bug_id: str, status: str, external_id: str = None, external_url: str = None):
    now = datetime.utcnow().isoformat()
    with get_connection() as conn:
        conn.execute("""
            UPDATE bugs SET status=?, external_id=?, external_url=?, updated_at=?
            WHERE id=?
        """, (status, external_id, external_url, now, bug_id))


def get_pending_bugs() -> list:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM bugs WHERE status='pending_approval'").fetchall()
    return [dict(r) for r in rows]
