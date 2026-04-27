"""
ticket_commenter.py — Autonomous QA Intelligence Agent
Posts test execution results back to Jira/Linear tickets as comments.
"""

import sys
import os
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from config import config
from database import get_connection


def comment_test_results_on_tickets(run_batch: str):
    """
    After a test run, find all stories that have test cases in this batch,
    and post a comment with the test results back to the source ticket.
    """
    with get_connection() as conn:
        # Get all test runs in this batch with their test case info
        runs = conn.execute("""
            SELECT tr.status, tr.browser, tr.duration_ms, tr.error_msg,
                   tc.name, tc.source, tc.source_ref, tc.module
            FROM test_runs tr
            JOIN test_cases tc ON tr.test_case_id = tc.id
            WHERE tr.run_batch = ?
        """, (run_batch,)).fetchall()

    if not runs:
        return

    # Group results by source_ref (the ticket ID)
    ticket_results = {}
    for run in runs:
        run = dict(run)
        source_ref = run.get("source_ref")
        source = run.get("source")
        if not source_ref:
            continue

        # Look up the story to find the original ticket ref
        stories = []
        with get_connection() as conn:
            stories = conn.execute(
                "SELECT source, source_ref FROM stories WHERE source_ref = ?",
                (source_ref,)
            ).fetchall()

        # Also check if source_ref matches a story source_ref directly
        if not stories:
            with get_connection() as conn:
                # source_ref on test_case might be the story source_ref
                stories = conn.execute(
                    "SELECT source, source_ref FROM stories WHERE source_ref = ?",
                    (source_ref,)
                ).fetchall()

        if not stories:
            continue

        story = dict(stories[0])
        key = (story["source"], story["source_ref"])

        if key not in ticket_results:
            ticket_results[key] = {"passed": 0, "failed": 0, "flaky": 0, "total": 0, "tests": []}

        ticket_results[key]["total"] += 1
        ticket_results[key][run["status"]] = ticket_results[key].get(run["status"], 0) + 1
        ticket_results[key]["tests"].append(run)

    # Post comments to each ticket
    commented = 0
    for (source, source_ref), results in ticket_results.items():
        comment = _build_comment(results, run_batch)
        try:
            if source == "jira":
                _comment_jira(source_ref, comment)
                commented += 1
            elif source == "linear":
                _comment_linear(source_ref, comment)
                commented += 1
        except Exception as e:
            print(f"  ⚠️  Failed to comment on {source}/{source_ref}: {e}")

    if commented:
        print(f"[Commenter] Posted test results to {commented} ticket(s)")

    return commented


def comment_on_story_tickets(story_id: str, test_results: list):
    """
    Post test results as a comment on the source ticket for a specific story.
    Called after generating and running tests from a story.
    """
    with get_connection() as conn:
        story = conn.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()

    if not story:
        return

    story = dict(story)
    source = story.get("source")
    source_ref = story.get("source_ref")

    if not source or not source_ref:
        return

    # Build results summary
    passed = sum(1 for t in test_results if t.get("status") == "passed")
    failed = sum(1 for t in test_results if t.get("status") == "failed")
    total = len(test_results)

    comment = _build_comment_from_tests(test_results, story.get("title", ""))

    try:
        if source == "jira":
            _comment_jira(source_ref, comment)
        elif source == "linear":
            _comment_linear(source_ref, comment)
        print(f"  💬 Posted results to {source}/{source_ref}")
    except Exception as e:
        print(f"  ⚠️  Failed to comment on {source}/{source_ref}: {e}")


def _build_comment(results: dict, run_batch: str) -> str:
    """Build a formatted test results comment."""
    total = results["total"]
    passed = results.get("passed", 0)
    failed = results.get("failed", 0)
    flaky = results.get("flaky", 0)
    pass_rate = round(passed / total * 100, 1) if total else 0

    icon = "✅" if failed == 0 else "❌"
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        f"{icon} **QA Agent — Automated Test Results**",
        f"",
        f"**Run:** {run_batch[:8]} | **Date:** {now}",
        f"**Total:** {total} | **Passed:** {passed} ✅ | **Failed:** {failed} ❌ | **Flaky:** {flaky} ⚠️",
        f"**Pass Rate:** {pass_rate}%",
        f"",
    ]

    # Add failed test details
    failed_tests = [t for t in results["tests"] if t["status"] in ("failed", "flaky")]
    if failed_tests:
        lines.append("**Failed Tests:**")
        for t in failed_tests[:5]:
            error = (t.get("error_msg") or "Unknown error")[:150]
            lines.append(f"- ❌ {t['name']} ({t.get('browser', '?')}) — {error}")
        if len(failed_tests) > 5:
            lines.append(f"- ...and {len(failed_tests) - 5} more")
        lines.append("")

    lines.append("_Auto-generated by QA Intelligence Agent_")

    return "\n".join(lines)


def _build_comment_from_tests(test_results: list, story_title: str) -> str:
    """Build comment from a list of test run dicts."""
    total = len(test_results)
    passed = sum(1 for t in test_results if t.get("status") == "passed")
    failed = sum(1 for t in test_results if t.get("status") == "failed")
    flaky = sum(1 for t in test_results if t.get("status") == "flaky")
    pass_rate = round(passed / total * 100, 1) if total else 0

    icon = "✅" if failed == 0 else "❌"
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        f"{icon} **QA Agent — Automated Test Results**",
        f"",
        f"**Story:** {story_title}",
        f"**Date:** {now}",
        f"**Total:** {total} | **Passed:** {passed} ✅ | **Failed:** {failed} ❌ | **Flaky:** {flaky} ⚠️",
        f"**Pass Rate:** {pass_rate}%",
        f"",
    ]

    for t in test_results:
        status_icon = {"passed": "✅", "failed": "❌", "flaky": "⚠️"}.get(t.get("status"), "•")
        name = t.get("name", "?")
        browser = t.get("browser", "?")
        duration = t.get("duration_ms", 0)
        lines.append(f"- {status_icon} {name} ({browser}, {duration}ms)")
        if t.get("status") == "failed" and t.get("error_msg"):
            lines.append(f"  Error: {t['error_msg'][:100]}")

    lines.append("")
    lines.append("_Auto-generated by QA Intelligence Agent_")

    return "\n".join(lines)


def _comment_jira(issue_key: str, comment: str):
    """Post comment to Jira ticket."""
    from integrations.jira_integration import JiraIntegration
    jira = JiraIntegration()
    jira.add_comment(issue_key, comment)


def _comment_linear(issue_id: str, comment: str):
    """Post comment to Linear issue."""
    from integrations.linear_integration import LinearIntegration
    linear = LinearIntegration()
    linear.add_comment(issue_id, comment)
