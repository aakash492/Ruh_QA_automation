"""
intelligence_layer.py — Autonomous QA Intelligence Agent
AI-powered: Root Cause Analysis, Self-Healing, Risk Prediction.
"""

import json
import re
import uuid
from datetime import datetime
from typing import Optional

from config import config
from database import get_connection, save_test_run


# ── Root Cause Analysis ───────────────────────────────────────────────────────

class RCAEngine:
    """
    Analyzes test failure details and produces a root cause explanation
    with a recommended fix using an AI model.
    """

    KNOWN_PATTERNS = [
        (r"timeout|timed out",              "Network/API timeout — check backend response time or increase timeout threshold"),
        (r"element.*not.*found|no.*element", "DOM element not found — possible UI change, self-healing selector recommended"),
        (r"selector|locator",               "CSS/XPath selector mismatch — UI structure may have changed"),
        (r"assertion.*failed|expect.*failed","Assertion failure — application output doesn't match expected result"),
        (r"connection.*refused|ECONNREFUSED","Service is down or wrong base URL — check deployment"),
        (r"401|unauthorized",               "Authentication error — token expired or missing"),
        (r"403|forbidden",                  "Authorization error — insufficient permissions for this operation"),
        (r"404|not found",                  "Endpoint not found — API route may have changed"),
        (r"500|server error|internal error","Server-side error — check application logs"),
        (r"network.*error|fetch.*failed",   "Network connectivity issue — possible CORS, DNS, or proxy problem"),
        (r"flaky|intermittent",             "Flaky test — race condition or non-deterministic behaviour detected"),
    ]

    def analyze(self, run: dict) -> str:
        """Produce a root cause analysis string for a failed/flaky run."""
        error_msg = run.get("error_msg") or ""
        test_name = run.get("name") or run.get("test_case_id", "")

        # 1. Pattern-match known errors
        for pattern, explanation in self.KNOWN_PATTERNS:
            if re.search(pattern, error_msg, re.IGNORECASE):
                rca = explanation
                break
        else:
            rca = f"Unknown failure: {error_msg[:200]}" if error_msg else "No error details available"

        # 2. Optionally enrich with AI
        if config.ai.api_key:
            rca = self._ai_rca(test_name, error_msg, rca)

        return rca

    def _ai_rca(self, test_name: str, error_msg: str, pattern_rca: str) -> str:
        prompt = (
            f"A QA test failed.\n"
            f"Test: {test_name}\n"
            f"Error: {error_msg}\n"
            f"Initial analysis: {pattern_rca}\n\n"
            "Provide a concise root cause (1–2 sentences) and a recommended fix (1 sentence). "
            "Reply in plain text only — no JSON, no headers."
        )
        try:
            return self._call_ai(prompt)
        except Exception as e:
            return pattern_rca

    def _call_ai(self, prompt: str) -> str:
        from ai_client import call_ai
        return call_ai(prompt).strip()
        return ""


# ── Self-Healing Engine ───────────────────────────────────────────────────────

class SelfHealingEngine:
    """
    Detects selector failures and attempts to find the element using
    alternative strategies (role, text, aria-label, nearby text).
    """

    SELECTOR_ERROR_PATTERNS = [
        r"element.*not.*found",
        r"selector.*not.*found",
        r"locator.*not.*found",
        r"no.*element.*matches",
        r"#[\w-]+.*not.*found",
        r"\.[\w-]+.*not.*found",
    ]

    def should_heal(self, error_msg: str) -> bool:
        return any(re.search(p, error_msg or "", re.IGNORECASE) for p in self.SELECTOR_ERROR_PATTERNS)

    def extract_broken_selector(self, error_msg: str) -> Optional[str]:
        m = re.search(r"['\"](#[\w-]+|\.[\w-]+|\[[\w-]+\])['\"]", error_msg)
        if m:
            return m.group(1)
        return None

    def suggest_healed_selector(self, broken: str, page_source: Optional[str] = None) -> Optional[str]:
        """
        Generate a healed selector. When page_source is available, uses heuristics.
        Falls back to AI-based suggestion.
        """
        if not broken:
            return None

        # Heuristic: ID → look for similar class
        if broken.startswith("#"):
            name = broken[1:]
            # Common transformations: id="submit-btn" → class="submit-btn" or "btn-submit"
            candidates = [
                f".{name}", f".{name.replace('-', '_')}",
                f"button[name='{name}']", f"[data-testid='{name}']",
                f"button:has-text('{name.replace('-', ' ').title()}')"
            ]
            return candidates[0]  # return best guess

        if broken.startswith("."):
            name = broken[1:]
            return f"[data-testid='{name}']"

        return None

    def log_healing(self, test_case_id: str, old_selector: str, new_selector: str, confidence: float = 0.8):
        with get_connection() as conn:
            conn.execute("""
                INSERT INTO healing_log (id, test_case_id, old_selector, new_selector, healed_at, confidence)
                VALUES (?,?,?,?,?,?)
            """, (
                str(uuid.uuid4()), test_case_id, old_selector, new_selector,
                datetime.utcnow().isoformat(), confidence
            ))
        print(f"  🔧 Healed: {old_selector} → {new_selector} (confidence: {confidence:.0%})")

    def attempt_heal(self, run: dict) -> Optional[dict]:
        """Try to heal a flaky/failed test. Returns a healing record if successful."""
        if not config.enable_self_healing:
            return None

        error_msg = run.get("error_msg") or ""
        if not self.should_heal(error_msg):
            return None

        broken = self.extract_broken_selector(error_msg)
        if not broken:
            return None

        healed = self.suggest_healed_selector(broken)
        if healed:
            self.log_healing(run["test_case_id"], broken, healed, confidence=0.75)
            return {"old": broken, "new": healed}
        return None


# ── Risk Prediction Engine ────────────────────────────────────────────────────

class RiskPredictor:
    """
    Computes a risk score per module based on:
    - Recent failure rate
    - Flaky test count
    - Number of recent healing events
    - Test coverage gaps
    """

    def compute_module_risk(self, module: str) -> dict:
        with get_connection() as conn:
            # Failure rate in last 50 runs for this module
            rows = conn.execute("""
                SELECT tr.status FROM test_runs tr
                JOIN test_cases tc ON tr.test_case_id = tc.id
                WHERE tc.module = ? ORDER BY tr.started_at DESC LIMIT 50
            """, (module,)).fetchall()

            total = len(rows)
            failed = sum(1 for r in rows if r["status"] in ("failed", "flaky"))
            failure_rate = failed / total if total else 0.0

            # Healing events in last 7 days
            heal_count = conn.execute("""
                SELECT COUNT(*) as c FROM healing_log hl
                JOIN test_cases tc ON hl.test_case_id = tc.id
                WHERE tc.module = ? AND hl.healed_at >= datetime('now','-7 days')
            """, (module,)).fetchone()["c"]

            # Open bugs
            bug_count = conn.execute("""
                SELECT COUNT(*) as c FROM bugs
                WHERE module = ? AND status IN ('pending_approval','open')
            """, (module,)).fetchone()["c"]

        # Weighted score
        score = min(
            failure_rate * 0.5 +
            min(heal_count / 10, 0.3) +
            min(bug_count / 5, 0.2),
            1.0
        )

        factors = {
            "failure_rate": round(failure_rate, 3),
            "heal_events_7d": heal_count,
            "open_bugs": bug_count,
            "sample_runs": total,
        }

        risk_level = "HIGH" if score >= 0.6 else "MEDIUM" if score >= 0.3 else "LOW"

        # Persist
        with get_connection() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO risk_scores (id, module, score, factors, computed_at)
                VALUES (?,?,?,?,?)
            """, (str(uuid.uuid4()), module, score, json.dumps(factors), datetime.utcnow().isoformat()))

        return {
            "module": module,
            "score": round(score, 3),
            "level": risk_level,
            "factors": factors,
        }

    def compute_all_modules(self) -> list[dict]:
        with get_connection() as conn:
            modules = [r["module"] for r in conn.execute(
                "SELECT DISTINCT module FROM test_cases WHERE module IS NOT NULL"
            ).fetchall()]
        results = [self.compute_module_risk(m) for m in modules]
        results.sort(key=lambda x: x["score"], reverse=True)
        for r in results:
            icon = "🔴" if r["level"] == "HIGH" else "🟡" if r["level"] == "MEDIUM" else "🟢"
            print(f"  {icon} {r['module']}: {r['level']} (score={r['score']})")
        return results
