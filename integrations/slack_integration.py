"""
slack_integration.py — Autonomous QA Intelligence Agent
Sends notifications and approval requests via Slack.
"""

import json
import requests
from typing import Optional

from core.config import config


class SlackNotifier:
    """
    Slack Block Kit messenger for:
    - Test run summaries
    - Bug approval requests (with Approve/Reject buttons)
    - Risk alerts
    - Pipeline completion notifications
    """

    def __init__(self):
        self.cfg = config.slack
        self.token = self.cfg.bot_token

    def send_message(self, channel: str, text: str, blocks: Optional[list] = None):
        if not self.token:
            print(f"[Slack] (no token) → {channel}: {text[:80]}")
            return
        # Fallback to approval channel if notification channel is empty
        if not channel:
            channel = self.cfg.approval_channel
        if not channel:
            print(f"[Slack] No channel configured")
            return

        payload = {"channel": channel, "text": text}
        if blocks:
            payload["blocks"] = blocks

        resp = requests.post(
            "https://slack.com/api/chat.postMessage",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=15,
        )
        data = resp.json()
        if not data.get("ok"):
            print(f"[Slack] Error: {data.get('error')}")
        else:
            print(f"[Slack] Message sent to {channel}")

    def send_run_summary(self, summary: dict):
        passed = summary.get("passed", 0)
        failed = summary.get("failed", 0)
        total  = summary.get("total", 0)
        rate   = round(passed / total * 100, 1) if total else 0

        blocks = [
            {"type": "header", "text": {"type": "plain_text", "text": "🤖 QA Agent — Test Run Complete"}},
            {"type": "section", "fields": [
                {"type": "mrkdwn", "text": f"*Total Tests:*\n{total}"},
                {"type": "mrkdwn", "text": f"*Pass Rate:*\n{rate}%"},
                {"type": "mrkdwn", "text": f"*✅ Passed:*\n{passed}"},
                {"type": "mrkdwn", "text": f"*❌ Failed:*\n{failed}"},
            ]},
        ]
        if failed > 0:
            blocks.append({"type": "section", "text": {"type": "mrkdwn",
                "text": f"⚠️ {failed} test(s) failed — bugs auto-generated and pending approval"}})

        self.send_message(self.cfg.notification_channel, f"QA Run: {passed}/{total} passed ({rate}%)", blocks)

    def send_approval_request(self, message: str, bug_id: str):
        """Send an interactive approval request with Approve/Reject buttons."""
        blocks = [
            {"type": "section", "text": {"type": "mrkdwn", "text": message}},
            {"type": "actions", "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "✅ Approve → Linear"},
                    "style": "primary",
                    "action_id": "approve_bug",
                    "value": bug_id,
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "❌ Reject"},
                    "style": "danger",
                    "action_id": "reject_bug",
                    "value": bug_id,
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "📋 View Details"},
                    "action_id": "view_bug",
                    "value": bug_id,
                },
            ]},
        ]
        self.send_message(self.cfg.approval_channel, message, blocks)

    def send_risk_alert(self, risk_results: list[dict]):
        high_risk = [r for r in risk_results if r["level"] == "HIGH"]
        if not high_risk:
            return

        lines = "\n".join(
            f"🔴 *{r['module']}* — score {r['score']} (failures: {r['factors'].get('failure_rate',0):.0%})"
            for r in high_risk
        )
        self.send_message(
            self.cfg.notification_channel,
            f"⚠️ Risk Alert: {len(high_risk)} high-risk module(s)",
            [{"type": "section", "text": {"type": "mrkdwn",
                "text": f"*⚠️ High-Risk Modules Detected:*\n{lines}"}}]
        )

    def handle_interaction(self, payload: dict):
        """Handle Slack interactive button callbacks (approval/rejection)."""
        from core.database import update_bug_status, get_connection
        from integrations.jira_integration import JiraIntegration

        action = payload.get("actions", [{}])[0]
        action_id = action.get("action_id")
        bug_id = action.get("value")
        user = payload.get("user", {}).get("name", "unknown")

        if action_id == "approve_bug":
            with get_connection() as conn:
                bug_row = conn.execute("SELECT * FROM bugs WHERE id=?", (bug_id,)).fetchone()
            if bug_row:
                bug = dict(bug_row)
                from integrations.linear_integration import LinearIntegration
                linear = LinearIntegration()
                ext_id, url = linear.create_bug(bug)
                update_bug_status(bug_id, "pushed_to_linear", ext_id, url)
                self.send_message(self.cfg.approval_channel,
                    f"✅ {user} approved bug `{bug_id[:8]}` → {ext_id}: {url}")

        elif action_id == "reject_bug":
            update_bug_status(bug_id, "rejected")
            self.send_message(self.cfg.approval_channel,
                f"❌ {user} rejected bug `{bug_id[:8]}`")
