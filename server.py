#!/usr/bin/env python3
"""
server.py — Autonomous QA Intelligence Agent
Local dashboard server: serves the HTML dashboard + a JSON API backed by SQLite.

Usage:
  python server.py             # starts on http://localhost:8765
  python server.py --port 9000 # custom port
"""

import argparse
import json
import os
import sqlite3
import sys
import tempfile
import threading
import uuid
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# Ensure core/ and integrations/ are importable
sys.path.insert(0, str(Path(__file__).parent / "core"))
sys.path.insert(0, str(Path(__file__).parent))
from config import config

DASHBOARD_DIR = Path(__file__).parent / "dashboard"
PROJECT_DIR = Path(__file__).parent


def query_db(sql: str, params=()) -> list[dict]:
    db_path = config.db.path
    if not Path(db_path).exists():
        return []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        conn.close()


# ── API handlers ──────────────────────────────────────────────────────────────

def api_stats(_qs):
    """Top-level summary stats for the dashboard cards."""
    total_tc   = query_db("SELECT COUNT(*) as c FROM test_cases WHERE status='active'")
    total_runs = query_db("SELECT COUNT(*) as c FROM test_runs")
    passed     = query_db("SELECT COUNT(*) as c FROM test_runs WHERE status='passed'")
    failed     = query_db("SELECT COUNT(*) as c FROM test_runs WHERE status='failed'")
    flaky      = query_db("SELECT COUNT(*) as c FROM test_runs WHERE status='flaky'")
    open_bugs  = query_db("SELECT COUNT(*) as c FROM bugs WHERE status NOT IN ('rejected','closed')")
    last_batch = query_db("SELECT run_batch, started_at FROM test_runs ORDER BY started_at DESC LIMIT 1")

    total_r = total_runs[0]["c"] if total_runs else 0
    pass_c  = passed[0]["c"] if passed else 0
    fail_c  = failed[0]["c"] if failed else 0
    flaky_c = flaky[0]["c"] if flaky else 0

    return {
        "test_cases":   total_tc[0]["c"] if total_tc else 0,
        "total_runs":   total_r,
        "passed":       pass_c,
        "failed":       fail_c,
        "flaky":        flaky_c,
        "pass_rate":    round(pass_c / total_r * 100, 1) if total_r else 0,
        "open_bugs":    open_bugs[0]["c"] if open_bugs else 0,
        "last_batch":   last_batch[0]["run_batch"][:8] if last_batch else "—",
        "last_run_at":  last_batch[0]["started_at"] if last_batch else "—",
    }


def api_runs(_qs):
    """Recent test runs joined with test case name and module."""
    limit = int(_qs.get("limit", ["50"])[0])
    batch = _qs.get("batch", [None])[0]
    sql = """
        SELECT tr.id, tr.run_batch, tr.browser, tr.status,
               tr.duration_ms, tr.error_msg, tr.started_at,
               tr.screenshot, tr.video,
               tc.name, tc.module, tc.priority
        FROM test_runs tr
        JOIN test_cases tc ON tr.test_case_id = tc.id
        {}
        ORDER BY tr.started_at DESC
        LIMIT ?
    """.format("WHERE tr.run_batch=?" if batch else "")
    params = (batch, limit) if batch else (limit,)
    return query_db(sql, params)


def api_bugs(_qs):
    status = _qs.get("status", [None])[0]
    sql = """SELECT b.*, tr.screenshot as run_screenshot, tr.video as run_video, tr.browser as run_browser
             FROM bugs b LEFT JOIN test_runs tr ON b.source_run = tr.id"""
    params = ()
    if status:
        sql += " WHERE b.status=?"
        params = (status,)
    sql += " ORDER BY b.created_at DESC LIMIT 100"
    return query_db(sql, params)


def api_daywise_report(_qs):
    """Feed for the Day-wise Execution and Cross-Browser views. One row per (test × browser × run)."""
    sql = """
        SELECT
            substr(tr.started_at, 1, 10) as run_date,
            tr.run_batch,
            tc.name as test_name,
            tc.module,
            tc.priority,
            tr.browser,
            tr.status,
            tr.duration_ms,
            tr.video,
            tr.screenshot,
            substr(coalesce(tr.error_msg, ''), 1, 300) as error_short
        FROM test_runs tr
        JOIN test_cases tc ON tr.test_case_id = tc.id
        ORDER BY tr.started_at DESC
    """
    return query_db(sql, ())


def api_test_cases(_qs):
    module   = _qs.get("module", [None])[0]
    priority = _qs.get("priority", [None])[0]
    sql = """SELECT tc.*,
             lr.status as last_run_status,
             lr.browser as last_run_browser,
             lr.duration_ms as last_run_duration,
             lr.started_at as last_run_at
             FROM test_cases tc
             LEFT JOIN (
                 SELECT test_case_id, status, browser, duration_ms, started_at,
                        ROW_NUMBER() OVER (PARTITION BY test_case_id ORDER BY started_at DESC) as rn
                 FROM test_runs
             ) lr ON lr.test_case_id = tc.id AND lr.rn = 1
             WHERE tc.status='active'"""
    params = []
    if module:
        sql += " AND tc.module=?"; params.append(module)
    if priority:
        sql += " AND tc.priority=?"; params.append(priority)
    sql += " ORDER BY tc.priority, tc.name LIMIT 500"
    return query_db(sql, params)


def api_risk(_qs):
    return query_db("""
        SELECT rs.*,
               (SELECT COUNT(*) FROM test_cases WHERE module=rs.module AND status='active') as test_count
        FROM risk_scores rs
        WHERE rs.computed_at = (
            SELECT MAX(computed_at) FROM risk_scores r2 WHERE r2.module = rs.module
        )
        ORDER BY rs.score DESC
    """)


def api_healing(_qs):
    return query_db("""
        SELECT hl.*, tc.name, tc.module
        FROM healing_log hl
        JOIN test_cases tc ON hl.test_case_id = tc.id
        ORDER BY hl.healed_at DESC LIMIT 50
    """)


def api_batches(_qs):
    """List distinct run batches with summary stats."""
    return query_db("""
        SELECT run_batch,
               MIN(started_at) as started_at,
               COUNT(*) as total,
               SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END) as passed,
               SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) as failed,
               SUM(CASE WHEN status='flaky'  THEN 1 ELSE 0 END) as flaky
        FROM test_runs
        GROUP BY run_batch
        ORDER BY started_at DESC
        LIMIT 20
    """)


def api_modules(_qs):
    return query_db("SELECT DISTINCT module FROM test_cases WHERE module IS NOT NULL ORDER BY module")


def api_run_artifacts(_qs):
    """Get screenshots and video for a specific test run."""
    run_id = _qs.get("run_id", [None])[0]
    if not run_id:
        return {"error": "run_id parameter required"}

    run = query_db("SELECT * FROM test_runs WHERE id=?", (run_id,))
    if not run:
        return {"error": "Run not found"}
    run = run[0]

    # Find step screenshots
    screenshots_dir = Path(f"data/screenshots/{run.get('run_batch', '')}/{run_id}")
    step_screenshots = []
    if screenshots_dir.exists():
        for f in sorted(screenshots_dir.glob("step_*.png")):
            step_screenshots.append(f"/data/screenshots/{run.get('run_batch', '')}/{run_id}/{f.name}")

    # Get video path
    video_url = None
    if run.get("video") and Path(run["video"]).exists():
        video_url = "/" + run["video"].lstrip("./")

    # Failure screenshot
    screenshot_url = None
    if run.get("screenshot") and Path(run["screenshot"]).exists():
        screenshot_url = "/" + run["screenshot"].lstrip("./")

    return {
        "run_id": run_id,
        "video": video_url,
        "screenshot": screenshot_url,
        "step_screenshots": step_screenshots,
    }


# ── Background job tracking for long-running test runs ───────────────────────

_run_jobs = {}  # job_id -> {status, result, log, ...}
_run_jobs_lock = threading.Lock()


class _LogCapture:
    """Captures all writes to stdout and stores them for polling."""
    def __init__(self, job_id):
        self.job_id = job_id
        self._original = sys.stdout

    def write(self, text):
        if text.strip():
            with _run_jobs_lock:
                _run_jobs[self.job_id]["log"] += text
        if self._original:
            self._original.write(text)

    def flush(self):
        if self._original:
            self._original.flush()


def _run_pipeline_background(job_id, body):
    """Execute the pipeline in a background thread, updating job status."""
    from core.orchestrator import OrchestratorAgent

    module_filter = body.get("module")
    priority_filter = body.get("priority")
    validate_apis = body.get("validate_apis", False)

    with _run_jobs_lock:
        _run_jobs[job_id]["status"] = "running"
        _run_jobs[job_id]["log"] = "🤖 Pipeline started...\n"

    # Replace sys.stdout to capture ALL print output from all modules
    old_stdout = sys.stdout
    sys.stdout = _LogCapture(job_id)

    try:
        agent = OrchestratorAgent()
        result = agent.run_full_pipeline(
            ingest_source="none",
            module_filter=module_filter,
            priority_filter=priority_filter,
            validate_apis=validate_apis,
        )

        with _run_jobs_lock:
            _run_jobs[job_id]["status"] = "completed"
            _run_jobs[job_id]["result"] = {
                "success": True,
                "run_id": result.get("run_id"),
                "started_at": result.get("started_at"),
                "finished_at": result.get("finished_at"),
                "steps": result.get("steps", {}),
            }
    except Exception as e:
        import traceback as tb
        with _run_jobs_lock:
            _run_jobs[job_id]["status"] = "failed"
            _run_jobs[job_id]["log"] += f"\n\n❌ ERROR: {e}\n{tb.format_exc()}"
            _run_jobs[job_id]["result"] = {"error": str(e)}
    finally:
        sys.stdout = old_stdout


def api_run_tests(_body):
    """Start the test pipeline in background. Returns job_id to poll status."""
    job_id = str(uuid.uuid4())[:8]

    with _run_jobs_lock:
        # Only allow one run at a time
        for jid, job in _run_jobs.items():
            if job["status"] == "running":
                return {"error": "A test run is already in progress", "job_id": jid}

        _run_jobs[job_id] = {
            "status": "starting",
            "started_at": datetime.utcnow().isoformat(),
            "log": "⏳ Initializing pipeline...\n",
            "result": None,
        }

    t = threading.Thread(target=_run_pipeline_background, args=(job_id, _body), daemon=True)
    t.start()

    return {"success": True, "job_id": job_id, "message": "Pipeline started in background. Poll /api/run/status for progress."}


def api_run_status(_body):
    """Get status of a running/completed test job."""
    job_id = _body.get("job_id")

    if not job_id:
        # Return latest job
        with _run_jobs_lock:
            if not _run_jobs:
                return {"status": "no_runs"}
            job_id = list(_run_jobs.keys())[-1]

    with _run_jobs_lock:
        job = _run_jobs.get(job_id)
        if not job:
            return {"error": f"Job {job_id} not found"}
        return {
            "job_id": job_id,
            "status": job["status"],
            "log": job.get("log", ""),
            "result": job.get("result"),
        }


def api_save_config(_body):
    """Save dashboard configuration to the server — updates config and .env file."""
    env_path = Path(__file__).parent / ".env"

    # Read current .env
    env_lines = []
    if env_path.exists():
        env_lines = env_path.read_text().splitlines()

    def set_env(key, value):
        """Update or add a key in the env_lines list."""
        if value is None:
            return
        found = False
        for i, line in enumerate(env_lines):
            stripped = line.split("#")[0].strip()
            if stripped.startswith(key + "="):
                # Preserve inline comment
                comment = ""
                if "#" in line and not line.strip().startswith("#"):
                    comment = "  " + "#" + "#".join(line.split("#")[1:])
                env_lines[i] = f"{key}={value}{comment}"
                found = True
                break
        if not found:
            env_lines.append(f"{key}={value}")

    # Map dashboard fields to .env keys
    mapping = {
        "appUrl": "APP_BASE_URL",
        "browser": "BROWSER",
        "mode": "HEADLESS",
        "timeout": "TIMEOUT_MS",
        "workers": "PARALLEL_WORKERS",
    }

    for field, env_key in mapping.items():
        if field in _body:
            val = _body[field]
            if field == "mode":
                val = "true" if val == "headless" else "false"
            if field == "timeout":
                try:
                    val = str(int(float(val) * 1000))  # seconds to ms
                except (ValueError, TypeError):
                    continue
            set_env(env_key, str(val))

    # Write .env back
    env_path.write_text("\n".join(env_lines) + "\n")

    # Update the live config object so changes take effect immediately
    if "browser" in _body:
        config.runner.browsers = [_body["browser"]]
    if "mode" in _body:
        config.runner.headless = (_body["mode"] == "headless")
    if "timeout" in _body:
        try:
            config.runner.timeout_ms = int(float(_body["timeout"]) * 1000)
        except (ValueError, TypeError):
            pass
    if "workers" in _body:
        try:
            config.runner.parallel_workers = int(_body["workers"])
        except (ValueError, TypeError):
            pass
    if "appUrl" in _body and _body["appUrl"]:
        config.runner.base_url = _body["appUrl"]

    return {
        "success": True,
        "applied": {
            "browsers": config.runner.browsers,
            "headless": config.runner.headless,
            "timeout_ms": config.runner.timeout_ms,
            "base_url": config.runner.base_url,
        }
    }


def api_get_config(_qs):
    """Return current server-side config values."""
    return {
        "browsers": config.runner.browsers,
        "headless": config.runner.headless,
        "timeout_ms": config.runner.timeout_ms,
        "base_url": config.runner.base_url,
        "parallel_workers": config.runner.parallel_workers,
    }


def api_explore(_body):
    """Autonomously explore a URL and generate test cases."""
    from core.exploratory_engine import ExploratoryEngine
    from core.database import init_db

    init_db()
    url = _body.get("url") or config.runner.base_url
    depth = _body.get("depth", 2)
    login_email = _body.get("email") or os.getenv("APP_LOGIN_EMAIL", "")
    login_password = _body.get("password") or os.getenv("APP_LOGIN_PASSWORD", "")

    try:
        engine = ExploratoryEngine()
        tests = engine.explore_and_generate(
            url=url, depth=depth,
            login_email=login_email or None,
            login_password=login_password or None,
        )
        ids = engine.save_to_db(tests)
        csv_path = engine.export_to_csv(tests)

        return {
            "success": True,
            "url": url,
            "pages_explored": depth,
            "tests_generated": len(tests),
            "new_saved": len(ids),
            "csv_path": csv_path,
            "tests": [
                {
                    "name": t.get("name"),
                    "description": t.get("description"),
                    "steps": t.get("steps", []),
                    "expected": t.get("expected"),
                    "module": t.get("module"),
                    "priority": t.get("priority"),
                    "tags": t.get("tags", []),
                }
                for t in tests
            ],
        }
    except Exception as e:
        import traceback
        return {"error": str(e), "traceback": traceback.format_exc()}


def api_upload(handler):
    """Handle CSV file upload via multipart/form-data and ingest using IngestionPipeline."""
    from core.test_ingestion import IngestionPipeline
    from core.database import init_db

    init_db()

    content_type = handler.headers.get("Content-Type", "")
    if "multipart/form-data" not in content_type:
        return {"error": "Expected multipart/form-data"}

    # Parse boundary from Content-Type
    boundary = None
    for part in content_type.split(";"):
        part = part.strip()
        if part.startswith("boundary="):
            boundary = part.split("=", 1)[1].strip('"')
    if not boundary:
        return {"error": "No boundary in multipart/form-data"}

    content_len = int(handler.headers.get("Content-Length", 0))
    raw_body = handler.rfile.read(content_len)

    # Find the file part between boundaries
    boundary_bytes = ("--" + boundary).encode()
    parts = raw_body.split(boundary_bytes)

    filename = None
    file_data = None
    for part in parts:
        if b"Content-Disposition" not in part:
            continue
        # Split headers from body at double newline
        header_end = part.find(b"\r\n\r\n")
        if header_end < 0:
            continue
        header_section = part[:header_end].decode("utf-8", errors="replace")
        body_section = part[header_end + 4:]
        # Strip trailing \r\n--
        if body_section.endswith(b"\r\n"):
            body_section = body_section[:-2]
        if body_section.endswith(b"--"):
            body_section = body_section[:-2]
        if body_section.endswith(b"\r\n"):
            body_section = body_section[:-2]

        # Extract filename from Content-Disposition
        import re as _re
        fn_match = _re.search(r'filename="([^"]+)"', header_section)
        if fn_match:
            filename = fn_match.group(1)
            file_data = body_section

    if not filename or file_data is None:
        return {"error": "No file uploaded"}

    suffix = Path(filename).suffix.lower()
    if suffix not in (".csv", ".json", ".yaml", ".yml", ".xlsx"):
        return {"error": f"Unsupported file format: {suffix}. Use CSV, JSON, YAML, or Excel."}

    # Write to a temp file so IngestionPipeline.ingest_file can parse it
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix, prefix="qa_upload_")
    try:
        tmp.write(file_data)
        tmp.close()

        pipeline = IngestionPipeline()
        ids = pipeline.ingest_file(tmp.name)

        return {
            "success": True,
            "filename": filename,
            "tests_ingested": len(ids),
            "test_ids": ids,
        }
    except Exception as e:
        import traceback
        return {"error": str(e), "traceback": traceback.format_exc()}
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


def api_generate(_body):
    """Generate test cases from a user story using AITestGenerator."""
    from core.test_ingestion import IngestionPipeline
    from core.database import init_db

    init_db()

    story = _body.get("story", "").strip()
    if not story:
        return {"error": "No story text provided"}

    module = _body.get("module") or None
    # Treat "Auto-detect module" as None
    if module and module.lower().startswith("auto"):
        module = None

    try:
        from core.database import update_test_case_status

        pipeline = IngestionPipeline()
        # Use ingest_story which generates, deduplicates, and saves to DB
        ids = pipeline.ingest_story(story, module)

        # Mark newly-generated tests as pending human approval so they don't
        # enter the active test library until a reviewer signs off.
        for tid in ids:
            update_test_case_status(tid, "pending_approval")

        # Fetch the saved tests from DB so we can return them to the UI
        if ids:
            placeholders = ",".join("?" for _ in ids)
            tests = query_db(
                f"SELECT id, name, description, steps, expected, module, priority, tags FROM test_cases WHERE id IN ({placeholders})",
                tuple(ids),
            )
        else:
            tests = []

        return {
            "success": True,
            "tests_generated": len(tests),
            "test_ids": ids,
            "tests": tests,
        }
    except Exception as e:
        import traceback
        return {"error": str(e), "traceback": traceback.format_exc()}


def api_test_case_update(_body):
    """Patch name/steps/expected on a pending (or active) test case."""
    from core.database import update_test_case_fields, get_test_case, init_db

    init_db()
    tc_id = (_body.get("id") or "").strip()
    if not tc_id:
        return {"error": "id is required"}
    steps = _body.get("steps")
    if steps is not None and not isinstance(steps, list):
        return {"error": "steps must be an array of strings"}
    ok = update_test_case_fields(
        tc_id,
        name=_body.get("name"),
        steps=steps,
        expected=_body.get("expected"),
    )
    if not ok:
        return {"error": f"Test case {tc_id} not found or no fields changed"}
    return {"success": True, "test_case": get_test_case(tc_id)}


def api_test_case_approve(_body):
    """Flip a pending_approval test case to active so it joins the test library."""
    from core.database import update_test_case_status, get_test_case, init_db

    init_db()
    tc_id = (_body.get("id") or "").strip()
    if not tc_id:
        return {"error": "id is required"}
    current = get_test_case(tc_id)
    if not current:
        return {"error": f"Test case {tc_id} not found"}
    update_test_case_status(tc_id, "active")
    return {"success": True, "test_case": get_test_case(tc_id)}


def api_test_case_reject(_body):
    """Reject a pending test case: mark status=rejected (kept for audit trail)."""
    from core.database import update_test_case_status, get_test_case, init_db

    init_db()
    tc_id = (_body.get("id") or "").strip()
    if not tc_id:
        return {"error": "id is required"}
    current = get_test_case(tc_id)
    if not current:
        return {"error": f"Test case {tc_id} not found"}
    update_test_case_status(tc_id, "rejected")
    return {"success": True, "id": tc_id}


def api_approve_bug(_body):
    """Approve a bug: update status and push to Jira."""
    from core.database import update_bug_status

    bug_id = _body.get("bug_id")
    if not bug_id:
        return {"error": "bug_id is required"}

    db_path = config.db.path
    if not Path(db_path).exists():
        return {"error": "Database not initialized."}

    # Fetch the bug details
    rows = query_db("SELECT * FROM bugs WHERE id=?", (bug_id,))
    if not rows:
        return {"error": f"Bug {bug_id} not found"}
    bug = rows[0]

    # Push to Linear
    linear_key = None
    linear_url = None
    try:
        from integrations.linear_integration import LinearIntegration
        linear = LinearIntegration()
        linear_key, linear_url = linear.create_bug(bug)
    except Exception as e:
        print(f"  ⚠️  Linear push failed: {e}")

    update_bug_status(bug_id, "pushed_to_linear", linear_key, linear_url)

    return {
        "success": True,
        "bug_id": bug_id,
        "status": "pushed_to_linear",
        "linear_key": linear_key,
        "linear_url": linear_url,
    }


def api_edit_bug(_body):
    """Edit a bug's title, module, priority, or RCA."""
    bug_id = _body.get("bug_id")
    if not bug_id:
        return {"error": "bug_id is required"}

    db_path = config.db.path
    if not Path(db_path).exists():
        return {"error": "Database not initialized."}

    rows = query_db("SELECT id FROM bugs WHERE id=?", (bug_id,))
    if not rows:
        return {"error": f"Bug {bug_id} not found"}

    # Build dynamic UPDATE — sanitize strings to remove surrogate characters
    def sanitize(val):
        if isinstance(val, str):
            return val.encode("utf-8", errors="replace").decode("utf-8")
        return val

    fields = []
    params = []
    for field in ["title", "module", "priority", "rca", "steps_to_reproduce", "expected", "actual"]:
        if field in _body and _body[field] is not None:
            fields.append(f"{field}=?")
            params.append(sanitize(_body[field]))

    if not fields:
        return {"error": "No fields to update"}

    fields.append("updated_at=?")
    params.append(datetime.utcnow().isoformat())
    params.append(bug_id)

    conn = sqlite3.connect(db_path)
    try:
        conn.execute(f"UPDATE bugs SET {', '.join(fields)} WHERE id=?", params)
        conn.commit()
    finally:
        conn.close()

    return {"success": True, "bug_id": bug_id, "updated_fields": [f.split("=")[0] for f in fields[:-1]]}


def api_reject_bug(_body):
    """Reject a bug: update status to rejected."""
    from core.database import update_bug_status

    bug_id = _body.get("bug_id")
    if not bug_id:
        return {"error": "bug_id is required"}

    db_path = config.db.path
    if not Path(db_path).exists():
        return {"error": "Database not initialized."}

    rows = query_db("SELECT id FROM bugs WHERE id=?", (bug_id,))
    if not rows:
        return {"error": f"Bug {bug_id} not found"}

    update_bug_status(bug_id, "rejected")

    return {"success": True, "bug_id": bug_id, "status": "rejected"}


def api_test_connection(_body):
    """Test connectivity for AI, Jira, Slack, or Linear using server-side .env config."""
    conn_type = _body.get("type", "")

    try:
        if conn_type == "ai":
            # Test Claude CLI first
            import subprocess, shutil
            cli_path = shutil.which("claude")
            if cli_path:
                env = os.environ.copy()
                env.pop("ANTHROPIC_API_KEY", None)
                result = subprocess.run(
                    ["claude", "--print", "-p", "Reply with just the word OK"],
                    capture_output=True, text=True, timeout=30, env=env,
                )
                if result.returncode == 0 and "OK" in result.stdout:
                    return {"success": True, "message": f"Claude CLI connected ({cli_path})"}
                else:
                    return {"success": False, "message": f"Claude CLI failed: {result.stderr[:200] or result.stdout[:200]}"}

            # Fallback to API key
            import requests as _req
            if config.ai.provider == "anthropic":
                key = config.ai.api_key
                if not key:
                    return {"success": False, "message": "No Claude CLI or ANTHROPIC_API_KEY available"}
                resp = _req.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": key,
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": config.ai.model,
                        "max_tokens": 16,
                        "messages": [{"role": "user", "content": "ping"}],
                    },
                    timeout=15,
                )
                if resp.status_code == 200:
                    return {"success": True, "message": f"Anthropic API connected (model: {config.ai.model})"}
                else:
                    err = resp.json().get("error", {}).get("message", resp.text[:200])
                    return {"success": False, "message": f"Anthropic API error ({resp.status_code}): {err}"}
            else:
                key = config.ai.api_key
                if not key:
                    return {"success": False, "message": "No OPENAI_API_KEY set in .env"}
                resp = _req.get(
                    "https://api.openai.com/v1/models",
                    headers={"Authorization": f"Bearer {key}"},
                    timeout=15,
                )
                if resp.status_code == 200:
                    return {"success": True, "message": "OpenAI API connected"}
                else:
                    return {"success": False, "message": f"OpenAI API error ({resp.status_code}): {resp.text[:200]}"}

        elif conn_type == "jira":
            from integrations.jira_integration import JiraIntegration
            jira = JiraIntegration()
            if not jira.base or not jira.cfg.api_token:
                return {"success": False, "message": "Jira URL or API token not configured in .env"}
            data = jira._get(f"/rest/api/3/project/{jira.cfg.project_key}")
            return {"success": True, "message": f"Jira connected \u2014 project: {data.get('name', jira.cfg.project_key)}"}

        elif conn_type == "slack":
            import requests as _req
            token = config.slack.bot_token
            if not token:
                return {"success": False, "message": "No SLACK_BOT_TOKEN set in .env"}
            resp = _req.post(
                "https://slack.com/api/auth.test",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                timeout=15,
            )
            data = resp.json()
            if data.get("ok"):
                return {"success": True, "message": f"Slack connected \u2014 team: {data.get('team', '?')}, user: {data.get('user', '?')}"}
            else:
                return {"success": False, "message": f"Slack auth failed: {data.get('error', 'unknown')}"}

        elif conn_type == "linear":
            import requests as _req
            key = config.linear.api_key
            if not key:
                return {"success": False, "message": "No LINEAR_API_KEY set in .env"}
            resp = _req.post(
                "https://api.linear.app/graphql",
                headers={"Authorization": key, "Content-Type": "application/json"},
                json={"query": "{ viewer { id name email } }"},
                timeout=15,
            )
            data = resp.json()
            viewer = (data.get("data") or {}).get("viewer")
            if viewer:
                return {"success": True, "message": f"Linear connected \u2014 user: {viewer.get('name', '?')} ({viewer.get('email', '?')})"}
            else:
                errors = data.get("errors", [{}])
                return {"success": False, "message": f"Linear API error: {errors[0].get('message', 'unknown')}"}

        else:
            return {"success": False, "message": f"Unknown connection type: {conn_type}"}

    except Exception as e:
        return {"success": False, "message": f"Connection failed: {str(e)}"}


def api_linear_teams(_qs):
    """Fetch all Linear teams accessible by the API key."""
    import requests as _req
    key = config.linear.api_key
    if not key or key.startswith("lin_api_your"):
        return {"error": "Linear API key not configured"}

    try:
        resp = _req.post(
            "https://api.linear.app/graphql",
            headers={"Authorization": key, "Content-Type": "application/json"},
            json={"query": "{ teams { nodes { id name key issueCount } } }"},
            timeout=15,
        )
        data = resp.json()
        teams = data.get("data", {}).get("teams", {}).get("nodes", [])
        return {"success": True, "teams": teams}
    except Exception as e:
        return {"error": str(e)}


def _upsert_story(conn, title, description, source, source_ref, source_url, module, priority, labels, issue_type):
    """Insert or update a story in the stories table. Returns (story_id, is_new)."""
    now = datetime.utcnow().isoformat()
    existing = conn.execute("SELECT id FROM stories WHERE source_ref=? AND source=?", (source_ref, source)).fetchone()
    if existing:
        conn.execute("""
            UPDATE stories SET title=?, description=?, module=?, priority=?,
            labels=?, issue_type=?, source_url=?, updated_at=? WHERE source_ref=? AND source=?
        """, (title, description, module, priority, json.dumps(labels or []),
              issue_type, source_url, now, source_ref, source))
        return existing[0], False
    else:
        story_id = str(uuid.uuid4())
        conn.execute("""
            INSERT INTO stories (id, title, description, source, source_ref, source_url,
            module, priority, labels, issue_type, synced_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (story_id, title, description, source, source_ref, source_url,
              module, priority, json.dumps(labels or []), issue_type, now, now))
        return story_id, True


def api_sync_linear(_body):
    """Fetch issues from Linear and save as stories (not test cases)."""
    from core.test_ingestion import LinearSync
    from core.database import init_db

    init_db()
    team_id = _body.get("team_id") or None

    try:
        linear = LinearSync()
        if team_id:
            linear.cfg = type(linear.cfg)(
                api_key=linear.cfg.api_key,
                team_id=team_id,
                project_id=linear.cfg.project_id,
            )
        issues = linear.sync_project()

        db_path = config.db.path
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        new_count = 0
        updated_count = 0
        synced_ids = []

        try:
            for issue in issues:
                story_id, is_new = _upsert_story(
                    conn,
                    title=issue.get("name", "").replace("[Linear] ", ""),
                    description=issue.get("description", ""),
                    source="linear",
                    source_ref=issue.get("source_ref", ""),
                    source_url="",
                    module=issue.get("module", ""),
                    priority=issue.get("priority", "P2"),
                    labels=issue.get("tags", []),
                    issue_type="Issue",
                )
                synced_ids.append(story_id)
                if is_new:
                    new_count += 1
                else:
                    updated_count += 1
            conn.commit()
        finally:
            conn.close()

        # Return only the stories from THIS sync
        if synced_ids:
            placeholders = ",".join("?" for _ in synced_ids)
            synced_stories = query_db(
                f"SELECT * FROM stories WHERE id IN ({placeholders}) ORDER BY updated_at DESC",
                tuple(synced_ids)
            )
        else:
            synced_stories = []

        return {
            "success": True,
            "total_fetched": len(issues),
            "new": new_count,
            "updated": updated_count,
            "total_in_db": len(synced_stories),
            "issues": synced_stories,
        }
    except Exception as e:
        import traceback
        return {"error": str(e), "traceback": traceback.format_exc()}


def api_sync_jira(_body):
    """Fetch issues from Jira and save as stories (not test cases)."""
    from integrations.jira_integration import JiraIntegration
    from core.database import init_db

    init_db()
    jira = JiraIntegration()

    project_key = _body.get("project_key")
    if project_key:
        jira.cfg = type(jira.cfg)(
            base_url=jira.cfg.base_url, email=jira.cfg.email,
            api_token=jira.cfg.api_token, project_key=project_key,
            bug_issue_type=jira.cfg.bug_issue_type,
        )

    issue_type = _body.get("issue_type") or None
    issues = jira.fetch_project_issues(max_results=50, issue_type=issue_type)

    db_path = config.db.path
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    new_count = 0
    updated_count = 0

    synced_ids = []
    try:
        for issue in issues:
            story_id, is_new = _upsert_story(
                conn,
                title=issue["summary"],
                description=issue.get("description", ""),
                source="jira",
                source_ref=issue["key"],
                source_url=issue.get("url", ""),
                module=issue["components"][0] if issue.get("components") else None,
                priority=issue.get("priority", "P2"),
                labels=issue.get("labels", []),
                issue_type=issue.get("issue_type", ""),
            )
            synced_ids.append(story_id)
            if is_new:
                new_count += 1
            else:
                updated_count += 1
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"error": str(e)}
    finally:
        conn.close()

    # Return only stories from THIS sync
    if synced_ids:
        placeholders = ",".join("?" for _ in synced_ids)
        synced_stories = query_db(
            f"SELECT * FROM stories WHERE id IN ({placeholders}) ORDER BY updated_at DESC",
            tuple(synced_ids)
        )
    else:
        synced_stories = []

    return {
        "success": True,
        "total_fetched": len(issues),
        "new": new_count,
        "updated": updated_count,
        "total_in_db": len(synced_stories),
        "issues": synced_stories,
    }


def api_comment_ticket(_body):
    """Post test results as a comment back to the source Jira/Linear ticket."""
    from core.ticket_commenter import comment_on_story_tickets
    from core.database import init_db

    init_db()
    story_id = _body.get("story_id")
    if not story_id:
        return {"error": "story_id is required"}

    # Get test results for this story's test cases
    story = query_db("SELECT * FROM stories WHERE id=?", (story_id,))
    if not story:
        return {"error": "Story not found"}
    story = story[0]

    # Find test cases generated from this story
    test_cases = query_db(
        "SELECT id FROM test_cases WHERE source_ref=?",
        (story.get("source_ref", story_id),)
    )
    if not test_cases:
        return {"error": "No test cases found for this story. Generate tests first."}

    # Find the latest test runs for these test cases
    tc_ids = [tc["id"] for tc in test_cases]
    placeholders = ",".join("?" for _ in tc_ids)
    runs = query_db(
        f"SELECT tr.*, tc.name FROM test_runs tr JOIN test_cases tc ON tr.test_case_id = tc.id WHERE tr.test_case_id IN ({placeholders}) ORDER BY tr.started_at DESC",
        tuple(tc_ids)
    )

    if not runs:
        return {"error": "No test runs found. Run the tests first."}

    try:
        comment_on_story_tickets(story_id, runs)
        return {
            "success": True,
            "story_id": story_id,
            "source": story.get("source"),
            "source_ref": story.get("source_ref"),
            "runs_reported": len(runs),
        }
    except Exception as e:
        import traceback
        return {"error": str(e), "traceback": traceback.format_exc()}


def api_stories_with_tests(_qs):
    """Get stories with their generated test cases and latest run status."""
    stories = query_db("SELECT * FROM stories ORDER BY updated_at DESC LIMIT 100")
    result = []
    for s in stories:
        # Get test cases for this story
        tests = query_db("""
            SELECT tc.id, tc.name, tc.description, tc.steps, tc.expected, tc.module, tc.priority,
                   lr.status as last_run_status, lr.browser as last_run_browser,
                   lr.duration_ms as last_run_duration, lr.error_msg as last_run_error,
                   lr.screenshot as last_run_screenshot, lr.video as last_run_video,
                   lr.id as last_run_id, lr.started_at as last_run_at
            FROM test_cases tc
            LEFT JOIN (
                SELECT test_case_id, status, browser, duration_ms, error_msg, screenshot, video, id, started_at,
                       ROW_NUMBER() OVER (PARTITION BY test_case_id ORDER BY started_at DESC) as rn
                FROM test_runs
            ) lr ON lr.test_case_id = tc.id AND lr.rn = 1
            WHERE tc.source_ref = ?
            ORDER BY tc.priority, tc.name
        """, (s.get("source_ref", s["id"]),))
        s["test_cases"] = tests
        result.append(s)
    return result


def api_run_story_tests(_body):
    """Run all test cases for a specific story, then post results + video to ticket."""
    from core.test_runner import PlaywrightTestRunner
    from core.database import init_db, get_all_test_cases

    init_db()

    story_id = _body.get("story_id")
    if not story_id:
        return {"error": "story_id is required"}

    story = query_db("SELECT * FROM stories WHERE id=?", (story_id,))
    if not story:
        return {"error": "Story not found"}
    story = story[0]

    # Get test cases for this story
    test_cases = query_db(
        "SELECT * FROM test_cases WHERE source_ref=? AND status='active'",
        (story.get("source_ref", story_id),)
    )
    if not test_cases:
        return {"error": "No test cases found for this story. Generate tests first."}

    # Run tests
    runner = PlaywrightTestRunner()
    runs = []
    for tc in test_cases:
        for browser_name in config.runner.browsers:
            run = runner.run_test_case(tc, browser_name)
            runs.append(run)

    passed = sum(1 for r in runs if r["status"] == "passed")
    failed = sum(1 for r in runs if r["status"] == "failed")
    flaky = sum(1 for r in runs if r["status"] == "flaky")

    # Generate Playwright automation scripts
    scripts_generated = 0
    try:
        from core.script_generator import generate_scripts_for_story
        scripts = generate_scripts_for_story(story, test_cases, runs)
        scripts_generated = len(scripts)
    except Exception as e:
        print(f"  ⚠️  Script generation failed: {e}")

    # Build comment with results + video/screenshot links
    comment_posted = None
    try:
        if story.get("source") and story.get("source_ref"):
            comment = _build_run_results_comment(story, test_cases, runs)
            if story["source"] == "jira":
                from integrations.jira_integration import JiraIntegration
                jira = JiraIntegration()
                jira.add_comment(story["source_ref"], comment)
                comment_posted = "jira"
            elif story["source"] == "linear":
                from integrations.linear_integration import LinearIntegration
                linear = LinearIntegration()
                linear.add_comment(story["source_ref"], comment)
                comment_posted = "linear"
    except Exception as e:
        comment_posted = f"failed: {e}"

    return {
        "success": True,
        "story_id": story_id,
        "total": len(runs),
        "passed": passed,
        "failed": failed,
        "flaky": flaky,
        "batch_id": runner.batch_id,
        "comment_posted": comment_posted,
        "scripts_generated": scripts_generated,
        "runs": [{"name": r.get("test_case_id"), "status": r["status"], "browser": r["browser"],
                  "duration_ms": r["duration_ms"], "error_msg": r.get("error_msg"),
                  "screenshot": r.get("screenshot"), "video": r.get("video")} for r in runs],
    }


def _build_run_results_comment(story, test_cases, runs):
    """Build a comment with test results, video links, and screenshots."""
    passed = sum(1 for r in runs if r["status"] == "passed")
    failed = sum(1 for r in runs if r["status"] == "failed")
    total = len(runs)
    pass_rate = round(passed / total * 100, 1) if total else 0
    icon = "✅" if failed == 0 else "❌"
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

    # Map test_case_id to name
    tc_names = {tc["id"]: tc.get("name", "?") for tc in test_cases}

    lines = [
        f"{icon} **QA Agent — Test Execution Results**",
        f"",
        f"**Story:** {story.get('title', '?')}",
        f"**Date:** {now}",
        f"**Total:** {total} | **Passed:** {passed} ✅ | **Failed:** {failed} ❌",
        f"**Pass Rate:** {pass_rate}%",
        f"",
    ]

    for r in runs:
        status_icon = {"passed": "✅", "failed": "❌", "flaky": "⚠️"}.get(r["status"], "•")
        name = tc_names.get(r.get("test_case_id"), "?")
        browser = r.get("browser", "?")
        duration = r.get("duration_ms", 0)
        lines.append(f"- {status_icon} **{name}** ({browser}, {duration}ms)")

        if r["status"] == "failed" and r.get("error_msg"):
            lines.append(f"  Error: `{r['error_msg'][:120]}`")

        # Add video link if available
        if r.get("video"):
            lines.append(f"  🎥 Video: {r['video']}")
        # Add screenshot link if available
        if r.get("screenshot"):
            lines.append(f"  📸 Screenshot: {r['screenshot']}")

    lines.append(f"")
    lines.append(f"_Auto-generated by QA Intelligence Agent_")
    return "\n".join(lines)


def api_stories(_qs):
    """Get all synced stories."""
    source = _qs.get("source", [None])[0]
    sql = "SELECT * FROM stories"
    params = ()
    if source:
        sql += " WHERE source=?"
        params = (source,)
    sql += " ORDER BY updated_at DESC LIMIT 200"
    return query_db(sql, params)


def api_scripts(_qs):
    """Get all generated test scripts, optionally filtered by story_id."""
    from core.script_generator import get_all_scripts, get_scripts_for_story
    story_id = _qs.get("story_id", [None])[0]
    if story_id:
        return get_scripts_for_story(story_id)
    return get_all_scripts()


def api_update_script(_body):
    """Update a script's code or status."""
    script_id = _body.get("script_id")
    if not script_id:
        return {"error": "script_id is required"}

    db_path = config.db.path
    conn = sqlite3.connect(db_path)
    fields = []
    params = []
    for field in ["script", "status", "name"]:
        if field in _body and _body[field] is not None:
            fields.append(f"{field}=?")
            params.append(_body[field])
    if not fields:
        conn.close()
        return {"error": "No fields to update"}

    fields.append("updated_at=?")
    params.append(datetime.utcnow().isoformat())
    params.append(script_id)
    conn.execute(f"UPDATE test_scripts SET {', '.join(fields)} WHERE id=?", params)
    conn.commit()
    conn.close()
    return {"success": True, "script_id": script_id}


def _build_test_cases_comment(story: dict, tests: list) -> str:
    """Build a formatted comment with all generated test cases for posting to tickets."""
    lines = [
        f"🤖 **QA Agent — Test Cases Generated**",
        f"",
        f"**Story:** {story.get('title', '?')}",
        f"**Total Test Cases:** {len(tests)}",
        f"**Generated:** {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"",
        f"---",
        f"",
    ]

    for i, tc in enumerate(tests, 1):
        name = tc.get("name", "?")
        priority = tc.get("priority", "P2")
        module = tc.get("module", "?")
        desc = tc.get("description", "")
        expected = tc.get("expected", "")

        # Parse steps from JSON string
        steps_raw = tc.get("steps", "[]")
        if isinstance(steps_raw, str):
            try:
                import json as _json
                steps = _json.loads(steps_raw)
            except Exception:
                steps = [steps_raw] if steps_raw else []
        else:
            steps = steps_raw or []

        lines.append(f"**TC-{i:03d}: {name}** [{priority}]")
        if desc:
            lines.append(f"*{desc}*")
        lines.append(f"")

        if steps:
            lines.append(f"**Steps to Reproduce:**")
            for j, step in enumerate(steps, 1):
                lines.append(f"{j}. {step}")
            lines.append(f"")

        if expected:
            lines.append(f"**Expected Result:** {expected}")
            lines.append(f"")

        lines.append(f"---")
        lines.append(f"")

    lines.append(f"_Auto-generated by QA Intelligence Agent_")
    return "\n".join(lines)


def api_generate_from_story(_body):
    """Generate test cases from a story using AI, save to test_cases table."""
    from core.database import init_db, upsert_test_case
    from core.test_ingestion import AITestGenerator

    init_db()

    story_id = _body.get("story_id")
    if not story_id:
        return {"error": "story_id is required"}

    rows = query_db("SELECT * FROM stories WHERE id=?", (story_id,))
    if not rows:
        return {"error": f"Story {story_id} not found"}
    story = rows[0]

    story_text = f"{story['title']}\n\n{story.get('description', '')}"
    module = story.get("module") or None

    try:
        gen = AITestGenerator()
        tests = gen.generate(story_text, module)

        ids = []
        for t in tests:
            t["source"] = "story"
            t["source_ref"] = story.get("source_ref", story_id)
            tc_id = upsert_test_case(t)
            ids.append(tc_id)

        # Update story status
        db_path = config.db.path
        conn = sqlite3.connect(db_path)
        conn.execute("UPDATE stories SET status='tests_generated', tests_count=?, updated_at=? WHERE id=?",
                      (len(ids), datetime.utcnow().isoformat(), story_id))
        conn.commit()
        conn.close()

        # Fetch generated tests
        if ids:
            placeholders = ",".join("?" for _ in ids)
            saved_tests = query_db(
                f"SELECT id, name, description, steps, expected, module, priority FROM test_cases WHERE id IN ({placeholders})",
                tuple(ids),
            )
        else:
            saved_tests = []

        # Auto-post generated test cases as a comment to the source ticket
        comment_status = None
        try:
            if saved_tests and story.get("source") and story.get("source_ref"):
                comment_text = _build_test_cases_comment(story, saved_tests)
                if story["source"] == "jira":
                    from integrations.jira_integration import JiraIntegration
                    jira = JiraIntegration()
                    jira.add_comment(story["source_ref"], comment_text)
                    comment_status = "posted_to_jira"
                elif story["source"] == "linear":
                    from integrations.linear_integration import LinearIntegration
                    linear = LinearIntegration()
                    linear.add_comment(story["source_ref"], comment_text)
                    comment_status = "posted_to_linear"
        except Exception as ce:
            comment_status = f"comment_failed: {ce}"

        return {
            "success": True,
            "story_id": story_id,
            "tests_generated": len(saved_tests),
            "tests": saved_tests,
            "comment_status": comment_status,
        }
    except Exception as e:
        import traceback
        return {"error": str(e), "traceback": traceback.format_exc()}


# Route table (GET)
ROUTES = {
    "/api/stats":       api_stats,
    "/api/runs":        api_runs,
    "/api/bugs":        api_bugs,
    "/api/test_cases":  api_test_cases,
    "/api/daywise-report": api_daywise_report,
    "/api/risk":        api_risk,
    "/api/healing":     api_healing,
    "/api/batches":     api_batches,
    "/api/modules":     api_modules,
    "/api/run/artifacts": api_run_artifacts,
    "/api/config":      api_get_config,
    "/api/linear/teams": api_linear_teams,
    "/api/stories":     api_stories,
    "/api/stories/with-tests": api_stories_with_tests,
    "/api/scripts":     api_scripts,
}


# ── HTTP Handler ──────────────────────────────────────────────────────────────

class DashboardHandler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        pass  # suppress default access log

    # POST routes
    POST_ROUTES = {
        "/api/sync/jira": api_sync_jira,
        "/api/sync/linear": api_sync_linear,
        "/api/stories/generate": api_generate_from_story,
        "/api/stories/comment": api_comment_ticket,
        "/api/stories/run": api_run_story_tests,
        "/api/scripts/update": api_update_script,
        "/api/explore": api_explore,
        "/api/run": api_run_tests,
        "/api/run/status": api_run_status,
        "/api/generate": api_generate,
        "/api/bugs/approve": api_approve_bug,
        "/api/test_cases/update": api_test_case_update,
        "/api/test_cases/approve": api_test_case_approve,
        "/api/test_cases/reject": api_test_case_reject,
        "/api/bugs/edit": api_edit_bug,
        "/api/bugs/reject": api_reject_bug,
        "/api/test-connection": api_test_connection,
        "/api/config": api_save_config,
    }

    # Routes that receive the raw handler instead of a parsed JSON body
    MULTIPART_ROUTES = {
        "/api/upload": api_upload,
    }

    def do_OPTIONS(self):
        """Handle CORS preflight."""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        # Handle multipart/form-data routes (e.g. file upload)
        if path in self.MULTIPART_ROUTES:
            try:
                data = self.MULTIPART_ROUTES[path](self)
                resp_body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", len(resp_body))
                self.end_headers()
                self.wfile.write(resp_body)
            except Exception as e:
                self._error(500, str(e))
        elif path in self.POST_ROUTES:
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_bytes = self.rfile.read(content_len) if content_len else b'{}'
                body = json.loads(raw_bytes.decode("utf-8", errors="replace"))
                data = self.POST_ROUTES[path](body)
                resp_body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", len(resp_body))
                self.end_headers()
                self.wfile.write(resp_body)
            except Exception as e:
                self._error(500, str(e))
        else:
            self._error(404, f"Not found: {path}")

    def do_GET(self):
        parsed = urlparse(self.path)
        path   = parsed.path
        qs     = parse_qs(parsed.query)

        # API routes
        if path in ROUTES:
            try:
                data = ROUTES[path](qs)
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", len(body))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                self._error(500, str(e))
            return

        # Serve static files from dashboard/ (and data/ for screenshots)
        if path == "/" or path == "/index.html":
            file_path = DASHBOARD_DIR / "index.html"
        elif path.startswith("/data/") or path.startswith("/tests/"):
            file_path = PROJECT_DIR / path.lstrip("/")
        else:
            file_path = DASHBOARD_DIR / path.lstrip("/")

        if file_path.exists() and file_path.is_file():
            suffix = file_path.suffix.lower()
            mime = {".html": "text/html", ".css": "text/css",
                    ".js": "application/javascript", ".png": "image/png",
                    ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                    ".svg": "image/svg+xml", ".json": "application/json",
                    ".webm": "video/webm", ".mp4": "video/mp4"}.get(suffix, "application/octet-stream")
            body = file_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", len(body))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._error(404, f"Not found: {path}")

    def _error(self, code, msg):
        body = json.dumps({"error": msg}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)


# ── Entry point ───────────────────────────────────────────────────────────────

class ThreadedHTTPServer(HTTPServer):
    """Handle each request in a separate thread so long-running APIs don't block."""
    allow_reuse_address = True

    def process_request(self, request, client_address):
        t = threading.Thread(target=self.process_request_thread, args=(request, client_address))
        t.daemon = True
        t.start()

    def process_request_thread(self, request, client_address):
        try:
            self.finish_request(request, client_address)
        except Exception:
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(request)


def start_server(port: int = 8765, open_browser: bool = True):
    server = ThreadedHTTPServer(("localhost", port), DashboardHandler)
    url = f"http://localhost:{port}"
    print(f"\n{'='*50}")
    print(f"  🌐 QA Agent Dashboard")
    print(f"  {url}")
    print(f"  DB: {config.db.path}")
    print(f"  Press Ctrl+C to stop")
    print(f"{'='*50}\n")

    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[Server] Stopped.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="QA Agent Dashboard Server")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    start_server(args.port, open_browser=not args.no_browser)
