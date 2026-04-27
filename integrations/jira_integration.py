"""
jira_integration.py — Autonomous QA Intelligence Agent
Creates, updates, and syncs Jira issues.
"""

import json
import requests
from requests.auth import HTTPBasicAuth
from typing import Optional, Tuple

from core.config import config


class JiraIntegration:
    """
    Full Jira REST API v3 integration.
    - Create bug issues
    - Add comments
    - Transition issue status
    - Fetch issues for test sync
    """

    def __init__(self):
        self.cfg = config.jira
        self.auth = HTTPBasicAuth(self.cfg.email, self.cfg.api_token)
        self.base = self.cfg.base_url.rstrip("/")
        self.headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    # ── Bug Creation ──────────────────────────────────────────────────────────

    def create_bug(self, bug: dict) -> Tuple[str, str]:
        """
        Create a Jira bug issue from a bug dict.
        Returns (issue_key, issue_url).
        """
        priority_map = {
            "P0": "Highest", "P1": "High", "P2": "Medium", "P3": "Low"
        }
        payload = {
            "fields": {
                "project": {"key": self.cfg.project_key},
                "summary": bug["title"],
                "description": self._to_adf(bug.get("description", "")),
                "issuetype": {"name": self.cfg.bug_issue_type},
                "priority": {"name": priority_map.get(bug.get("priority", "P2"), "Medium")},
                "labels": ["auto-generated", "qa-agent"],
                "components": [{"name": bug.get("module", "General")}] if bug.get("module") else [],
            }
        }

        # Add Steps to Reproduce as a separate field if available
        if bug.get("steps_to_reproduce"):
            payload["fields"]["description"] = self._to_adf(
                bug.get("description", "") +
                "\n\n*Steps to Reproduce:*\n" + bug["steps_to_reproduce"] +
                "\n\n*Expected:*\n" + (bug.get("expected") or "") +
                "\n\n*Actual:*\n" + (bug.get("actual") or "") +
                "\n\n*Root Cause Analysis:*\n" + (bug.get("rca") or "")
            )

        resp = self._post("/rest/api/3/issue", payload)
        key = resp["key"]
        url = f"{self.base}/browse/{key}"
        print(f"  🎟️  Jira issue created: {key} → {url}")
        return key, url

    def add_comment(self, issue_key: str, comment: str):
        self._post(f"/rest/api/3/issue/{issue_key}/comment", {
            "body": self._to_adf(comment)
        })

    def transition_issue(self, issue_key: str, target_status: str):
        transitions = self._get(f"/rest/api/3/issue/{issue_key}/transitions")
        t_id = next(
            (t["id"] for t in transitions["transitions"] if target_status.lower() in t["name"].lower()),
            None
        )
        if t_id:
            self._post(f"/rest/api/3/issue/{issue_key}/transitions", {"transition": {"id": t_id}})

    def get_issue(self, issue_key: str) -> dict:
        return self._get(f"/rest/api/3/issue/{issue_key}")

    # ── Sync / Fetch ──────────────────────────────────────────────────────────

    def fetch_project_issues(self, max_results: int = 50, issue_type: str = None) -> list[dict]:
        """
        Fetch issues from the configured Jira project.
        Returns a list of simplified issue dicts suitable for test-case import.
        """
        jql = f"project={self.cfg.project_key} ORDER BY updated DESC"
        if issue_type:
            jql = f"project={self.cfg.project_key} AND issuetype='{issue_type}' ORDER BY updated DESC"

        payload = {
            "jql": jql,
            "maxResults": max_results,
            "fields": ["summary", "description", "priority", "status", "issuetype", "labels", "components", "updated"]
        }
        data = self._post("/rest/api/3/search/jql", payload)

        results = []
        for issue in data.get("issues", []):
            fields = issue["fields"]
            desc = self._extract_text(fields.get("description")) if fields.get("description") else ""
            results.append({
                "key": issue["key"],
                "summary": fields.get("summary", ""),
                "description": desc,
                "priority": self._map_priority(fields.get("priority", {}).get("name", "")),
                "status": fields.get("status", {}).get("name", ""),
                "issue_type": fields.get("issuetype", {}).get("name", ""),
                "labels": fields.get("labels", []),
                "components": [c["name"] for c in fields.get("components", [])],
                "updated": fields.get("updated", ""),
                "url": f"{self.base}/browse/{issue['key']}",
            })
        return results

    def _extract_text(self, adf: dict) -> str:
        """Extract plain text from Atlassian Document Format."""
        if isinstance(adf, str):
            return adf
        texts = []
        for block in adf.get("content", []):
            for inline in block.get("content", []):
                if inline.get("type") == "text":
                    texts.append(inline.get("text", ""))
        return "\n".join(texts)

    def _map_priority(self, jira_priority: str) -> str:
        """Map Jira priority names to P0-P3."""
        mapping = {
            "highest": "P0", "high": "P1", "medium": "P2", "low": "P3", "lowest": "P3"
        }
        return mapping.get(jira_priority.lower(), "P2")

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _to_adf(self, text: str) -> dict:
        """Convert plain text/markdown to Atlassian Document Format."""
        paragraphs = []
        for line in text.split("\n"):
            if line.strip():
                paragraphs.append({
                    "type": "paragraph",
                    "content": [{"type": "text", "text": line}]
                })
        return {
            "type": "doc",
            "version": 1,
            "content": paragraphs or [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]
        }

    def _get(self, path: str) -> dict:
        resp = requests.get(
            self.base + path, auth=self.auth, headers=self.headers, timeout=30
        )
        resp.raise_for_status()
        return resp.json()

    def _post(self, path: str, payload: dict) -> dict:
        resp = requests.post(
            self.base + path, auth=self.auth,
            headers=self.headers, json=payload, timeout=30
        )
        resp.raise_for_status()
        return resp.json() if resp.content else {}
