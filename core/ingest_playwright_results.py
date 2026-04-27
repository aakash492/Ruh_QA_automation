"""
ingest_playwright_results.py

Ingest the JSON report produced by the native Playwright TS suite
(tests/playwright.config.ts → data/playwright-results.json) into the agent DB.

Creates or updates test_cases by (name, module) and inserts one test_run
per (spec × browser project) with a shared new batch_id.
"""

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

sys.path.insert(0, os.path.dirname(__file__))

from database import init_db, get_connection, upsert_test_case, save_test_run


MODULE_BY_FILE = {
    "login.spec.ts": "Authentication",
    "signup.spec.ts": "Registration",
    "forgot-password.spec.ts": "Password Recovery",
    "admin-settings.spec.ts": "Admin",
    "chat-history.spec.ts": "Chat History",
    "employees.spec.ts": "Employees",
    "navigation.spec.ts": "Navigation",
    "new-chat.spec.ts": "Chat",
    "notifications.spec.ts": "Notifications",
    "user-settings.spec.ts": "User Settings",
}

BROWSER_BY_PROJECT = {
    "chromium": "chromium",
    "firefox": "firefox",
    "webkit": "webkit",
    "chromium-noauth": "chromium",
    "firefox-noauth": "firefox",
    "webkit-noauth": "webkit",
}

STATUS_MAP = {
    "expected": "passed",
    "unexpected": "failed",
    "flaky": "flaky",
    "skipped": "skipped",
}


def _iso_to_iso(ts: str) -> str:
    if not ts:
        return datetime.now(timezone.utc).isoformat()
    return ts.replace("Z", "+00:00")


def _errors_to_text(errors) -> Optional[str]:
    if not errors:
        return None
    parts = []
    for e in errors:
        if isinstance(e, dict):
            parts.append(e.get("message") or str(e))
        else:
            parts.append(str(e))
    text = "\n---\n".join(parts).strip()
    return text or None


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _rel(p: str) -> str:
    """Convert absolute path to project-relative so the dashboard server can serve it."""
    if not p:
        return p
    try:
        return str(Path(p).resolve().relative_to(PROJECT_ROOT))
    except ValueError:
        return p


def _screenshot_path(attachments) -> Optional[str]:
    if not attachments:
        return None
    for a in attachments:
        if a.get("contentType") == "image/png" and a.get("path"):
            return _rel(a["path"])
    return None


def _video_path(attachments) -> Optional[str]:
    if not attachments:
        return None
    for a in attachments:
        ct = a.get("contentType", "")
        if ct.startswith("video/") and a.get("path"):
            return _rel(a["path"])
    return None


def _walk_specs(suites, file_hint=""):
    """Yield (spec, file_hint) leaves; recurses into nested suites."""
    for s in suites:
        current_file = s.get("file") or file_hint
        for sp in s.get("specs", []):
            yield sp, current_file
        yield from _walk_specs(s.get("suites", []), current_file)


def ingest(json_path: str) -> dict:
    init_db()

    with open(json_path) as f:
        data = json.load(f)

    batch_id = str(uuid.uuid4())
    runs_inserted = 0
    cases_touched = set()
    skipped_setup = 0

    # test_case id cache: (name, module) -> id
    with get_connection() as conn:
        existing_rows = conn.execute(
            "SELECT id, name, module FROM test_cases"
        ).fetchall()
    tc_cache = {(r["name"], r["module"]): r["id"] for r in existing_rows}

    for spec, source_file in _walk_specs(data.get("suites", [])):
        module = MODULE_BY_FILE.get(source_file, source_file.replace(".spec.ts", "").replace(".ts", "").title())
        spec_title = spec.get("title", "Unknown")

        # Find-or-create test_case keyed on (name, module)
        tc_id = tc_cache.get((spec_title, module))
        if not tc_id:
            tc_id = upsert_test_case({
                "name": spec_title,
                "module": module,
                "description": f"Imported from {source_file}:{spec.get('line', '?')}",
                "source": "playwright_ts",
                "source_ref": spec.get("id"),
            })
            tc_cache[(spec_title, module)] = tc_id

        cases_touched.add(tc_id)

        for test in spec.get("tests", []):
            project = test.get("projectName", "")
            if project == "setup":
                skipped_setup += 1
                continue
            browser = BROWSER_BY_PROJECT.get(project, project)

            # Aggregate result: last retry wins for status, but playwright already sets
            # test.status to 'flaky' when a retry recovered a failure.
            results = test.get("results") or []
            if not results:
                continue
            last = results[-1]
            status = STATUS_MAP.get(test.get("status", "expected"), "passed")
            # If unexpected but any retry passed, mark flaky
            if test.get("status") == "unexpected" and any(r.get("status") == "passed" for r in results):
                status = "flaky"

            run_id = str(uuid.uuid4())
            started = _iso_to_iso(last.get("startTime"))
            duration_ms = int(last.get("duration") or 0)

            # Compute finished = started + duration
            try:
                from datetime import timedelta
                started_dt = datetime.fromisoformat(started)
                finished = (started_dt + timedelta(milliseconds=duration_ms)).isoformat()
            except Exception:
                finished = started

            error_msg = _errors_to_text(last.get("errors"))
            screenshot = _screenshot_path(last.get("attachments"))
            video = _video_path(last.get("attachments"))

            save_test_run({
                "id": run_id,
                "run_batch": batch_id,
                "test_case_id": tc_id,
                "browser": browser,
                "status": status,
                "duration_ms": duration_ms,
                "error_msg": error_msg,
                "screenshot": screenshot,
                "video": video,
                "started_at": started,
                "finished_at": finished,
            })
            runs_inserted += 1

    summary = {
        "batch_id": batch_id,
        "runs_inserted": runs_inserted,
        "test_cases_touched": len(cases_touched),
        "skipped_setup": skipped_setup,
        "source_file": str(Path(json_path).resolve()),
        "source_start": data.get("stats", {}).get("startTime"),
        "source_duration_ms": data.get("stats", {}).get("duration"),
    }
    print(f"[Ingest] batch={batch_id[:8]} runs={runs_inserted} cases={len(cases_touched)} skipped_setup={skipped_setup}")
    return summary


if __name__ == "__main__":
    default_path = str(Path(__file__).resolve().parent.parent / "data" / "playwright-results.json")
    path = sys.argv[1] if len(sys.argv) > 1 else default_path
    result = ingest(path)
    print(json.dumps(result, indent=2))
