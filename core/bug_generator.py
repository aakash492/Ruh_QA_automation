"""
bug_generator.py — Autonomous QA Intelligence Agent
Auto-generates structured bug reports from test failures + RCA.
"""

import json
import re
import uuid
from datetime import datetime
from typing import Optional

from config import config
from database import get_connection, save_bug, get_pending_bugs


PRIORITY_MAP = {
    "P0": "Critical",
    "P1": "High",
    "P2": "Medium",
    "P3": "Low",
}


class BugGenerator:
    """
    Converts failed test runs (with RCA) into structured bug reports.
    Stores them in the DB with status 'pending_approval'.
    """

    def generate_from_run(self, run: dict, rca: str, test_case: dict) -> dict:
        """Create a bug report from a single failed test run."""
        priority = self._infer_priority(test_case, rca)
        steps = test_case.get("steps") or []
        if isinstance(steps, str):
            try:
                steps = json.loads(steps)
            except Exception:
                steps = [steps]

        title = self._generate_title(test_case, run, rca)

        # Use AI to generate proper steps, expected, and actual results
        ai_bug = self._ai_generate_bug_details(test_case, run, rca, steps)

        steps_to_reproduce = ai_bug.get("steps_to_reproduce") or (
            "\n".join(f"{i+1}. {s}" for i, s in enumerate(steps)) if steps else "See test case steps"
        )
        expected = ai_bug.get("expected") or test_case.get("expected") or "Test should pass"
        actual = ai_bug.get("actual") or run.get("error_msg") or "Test failed"

        description = self._generate_description(test_case, run, rca)

        bug = {
            "id": str(uuid.uuid4()),
            "title": title,
            "description": description,
            "steps_to_reproduce": steps_to_reproduce,
            "expected": expected,
            "actual": actual,
            "module": test_case.get("module") or "Unknown",
            "priority": priority,
            "rca": rca,
            "source_test": test_case["id"],
            "source_run": run["id"],
            "status": "pending_approval",
        }

        bug_id = save_bug(bug)
        bug["id"] = bug_id
        print(f"  🐛 Bug generated: {title[:60]} [{priority}]")

        # Send Slack notification for new bug
        try:
            from integrations.slack_integration import SlackNotifier
            notifier = SlackNotifier()
            priority_emoji = {"P0": "🔴", "P1": "🟠", "P2": "🟡", "P3": "🟢"}.get(priority, "⚪")
            notifier.send_message(
                notifier.cfg.approval_channel,
                f"{priority_emoji} *New Bug Created — {priority}*\n"
                f"*Title:* {title}\n"
                f"*Module:* {bug.get('module', 'N/A')}\n"
                f"*Browser:* {run.get('browser', 'N/A')}\n"
                f"*Error:* {(run.get('error_msg') or 'N/A')[:150]}\n"
                f"*RCA:* {(rca or 'N/A')[:150]}\n"
                f"_Pending approval in QA Dashboard_"
            )
        except Exception as e:
            print(f"  ⚠️  Slack notification failed: {e}")

        return bug

    def _ai_generate_bug_details(self, tc: dict, run: dict, rca: str, steps: list) -> dict:
        """Use AI to generate proper steps to reproduce, expected and actual results."""
        test_name = tc.get("name", "Unknown")
        module = tc.get("module", "Unknown")
        browser = run.get("browser", "Unknown")
        error_msg = run.get("error_msg", "Unknown error")
        duration = run.get("duration_ms", 0)
        raw_steps = "\n".join(f"- {s}" for s in steps) if steps else "No steps defined"
        tc_expected = tc.get("expected", "")

        prompt = (
            f"You are a QA engineer writing a bug report for a failed automated test.\n\n"
            f"Test Name: {test_name}\n"
            f"Module: {module}\n"
            f"Browser: {browser}\n"
            f"Duration: {duration}ms\n"
            f"Error Message: {error_msg}\n"
            f"Root Cause Analysis: {rca}\n"
            f"Original Test Steps:\n{raw_steps}\n"
            f"Original Expected Result: {tc_expected}\n\n"
            f"Write a bug report with these 3 sections. Be specific and detailed:\n\n"
            f"1. STEPS TO REPRODUCE: Write clear, numbered steps a human tester can follow "
            f"to reproduce this bug. Include the URL, specific inputs, buttons to click, "
            f"and what to observe. Do not use code selectors — write in plain English.\n\n"
            f"2. EXPECTED RESULT: What should happen when the steps above are followed correctly.\n\n"
            f"3. ACTUAL RESULT: What actually happened, including the error, visual behavior, "
            f"and any data shown. Reference the error message.\n\n"
            f"Reply in this exact format (no markdown headers, just plain text):\n"
            f"STEPS:\n1. ...\n2. ...\n\nEXPECTED:\n...\n\nACTUAL:\n..."
        )

        try:
            from ai_client import call_ai
            raw = call_ai(prompt)
            return self._parse_bug_details(raw)
        except Exception as e:
            print(f"  ⚠️  AI bug details failed: {e}")
            return {}

    def _parse_bug_details(self, raw: str) -> dict:
        """Parse the AI response into steps, expected, actual."""
        result = {}

        # Extract STEPS section
        steps_match = re.search(r'(?:STEPS|Steps to Reproduce)[:\s]*\n((?:\d+\..*\n?)+)', raw, re.IGNORECASE)
        if steps_match:
            result["steps_to_reproduce"] = steps_match.group(1).strip()

        # Extract EXPECTED section
        expected_match = re.search(r'(?:EXPECTED|Expected Result)[:\s]*\n(.+?)(?=\n(?:ACTUAL|Actual)|$)', raw, re.IGNORECASE | re.DOTALL)
        if expected_match:
            result["expected"] = expected_match.group(1).strip()

        # Extract ACTUAL section
        actual_match = re.search(r'(?:ACTUAL|Actual Result)[:\s]*\n(.+)', raw, re.IGNORECASE | re.DOTALL)
        if actual_match:
            result["actual"] = actual_match.group(1).strip()

        return result

    def generate_from_batch(self, failed_runs: list[dict], rca_map: dict[str, str]) -> list[dict]:
        """Generate bugs for a list of failed runs."""
        bugs = []
        with get_connection() as conn:
            for run in failed_runs:
                tc_rows = conn.execute(
                    "SELECT * FROM test_cases WHERE id=?", (run["test_case_id"],)
                ).fetchone()
                if not tc_rows:
                    continue
                tc = dict(tc_rows)
                rca = rca_map.get(run["id"], "Root cause not determined")
                bug = self.generate_from_run(run, rca, tc)
                bugs.append(bug)
        return bugs

    def _generate_title(self, tc: dict, run: dict, rca: str) -> str:
        name = tc.get("name", "Unknown Test")
        browser = run.get("browser", "")
        short_rca = rca.split(".")[0][:60] if rca else ""

        # Try AI for better title (works with Claude CLI, no API key needed)
        try:
            return self._ai_title(name, run.get("error_msg", ""), short_rca)
        except Exception:
            pass

        title = f"{name}"
        if browser:
            title += f" on {browser.capitalize()}"
        return title

    def _ai_title(self, test_name: str, error: str, rca: str) -> str:
        prompt = (
            f"Write a concise bug title (max 80 chars) for this failure:\n"
            f"Test: {test_name}\nError: {error[:200]}\nRCA: {rca}\n"
            "Reply with just the title, no quotes."
        )
        try:
            from ai_client import call_ai
            return call_ai(prompt).strip()[:80]
        except Exception:
            return test_name

    def _generate_description(self, tc: dict, run: dict, rca: str) -> str:
        return (
            f"**Automated Bug Report — QA Intelligence Agent**\n\n"
            f"**Test Case:** {tc.get('name')}\n"
            f"**Module:** {tc.get('module', 'N/A')}\n"
            f"**Browser:** {run.get('browser', 'N/A')}\n"
            f"**Duration:** {run.get('duration_ms', 0)}ms\n"
            f"**Run Batch:** {run.get('run_batch', 'N/A')[:8]}\n\n"
            f"**Error:**\n```\n{run.get('error_msg', 'N/A')}\n```\n\n"
            f"**Root Cause Analysis:**\n{rca}\n\n"
            f"**Screenshot:** {run.get('screenshot') or 'N/A'}\n"
        )

    def _infer_priority(self, tc: dict, rca: str) -> str:
        base = tc.get("priority", "P2")
        # Escalate P2→P1 if RCA indicates critical issue
        if base == "P2" and any(kw in rca.lower() for kw in ["payment", "auth", "crash", "data loss", "security"]):
            return "P1"
        return base


# ── Approval Workflow ─────────────────────────────────────────────────────────

class ApprovalWorkflow:
    """
    Manages the human-in-the-loop approval flow:
    1. Notify Slack channel with bug details + Approve/Reject buttons
    2. Wait for response (webhook or polling)
    3. On approval → push to Jira/Linear
    4. On rejection → mark as rejected
    """

    def request_approval(self, bugs: list[dict]) -> None:
        """Send pending bugs to Slack for approval."""
        if not bugs:
            print("[Approval] No bugs pending approval.")
            return

        print(f"[Approval] Requesting approval for {len(bugs)} bug(s) via Slack...")
        for bug in bugs:
            self._notify_slack(bug)

    def _notify_slack(self, bug: dict):
        from integrations.slack_integration import SlackNotifier
        notifier = SlackNotifier()
        message = self._format_slack_message(bug)
        notifier.send_approval_request(message, bug["id"])

    def _format_slack_message(self, bug: dict) -> str:
        priority_emoji = {"P0": "🔴", "P1": "🟠", "P2": "🟡", "P3": "🟢"}.get(bug.get("priority","P2"), "⚪")
        return (
            f"{priority_emoji} *New Bug — {bug.get('priority')} — Approval Required*\n"
            f"*Title:* {bug.get('title')}\n"
            f"*Module:* {bug.get('module')}\n"
            f"*RCA:* {bug.get('rca','N/A')[:200]}\n"
            f"*Bug ID:* `{bug['id'][:8]}`"
        )

    def auto_process(self) -> dict:
        """
        For bugs where auto_push_low_priority is enabled (P2/P3),
        push directly without waiting for approval.
        """
        from database import update_bug_status, get_pending_bugs
        from integrations.linear_integration import LinearIntegration

        pending = get_pending_bugs()
        pushed = []
        waiting = []

        for bug in pending:
            if not config.require_human_approval or (
                config.auto_push_low_priority_bugs and bug["priority"] in ("P2", "P3")
            ):
                # Auto-push to Linear
                try:
                    linear = LinearIntegration()
                    ext_id, url = linear.create_bug(bug)
                    update_bug_status(bug["id"], "pushed_to_linear", ext_id, url)
                    pushed.append(bug)
                    print(f"  ✅ Auto-pushed: {bug['title'][:50]} → {ext_id}")
                except Exception as e:
                    print(f"  ⚠️  Failed to push {bug['id'][:8]}: {e}")
            else:
                waiting.append(bug)

        if waiting:
            self.request_approval(waiting)

        return {"auto_pushed": len(pushed), "awaiting_approval": len(waiting)}
