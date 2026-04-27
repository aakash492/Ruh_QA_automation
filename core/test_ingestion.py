"""
test_ingestion.py — Autonomous QA Intelligence Agent
Test Ingestion Layer: parses files, generates tests with AI, syncs from Jira/Linear.
"""

import csv
import json
import re
import io
import uuid
from pathlib import Path
from typing import Optional

try:
    import openpyxl
    XLSX_AVAILABLE = True
except ImportError:
    XLSX_AVAILABLE = False

try:
    import yaml
    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False

from config import config
from database import upsert_test_case, get_all_test_cases


# ── File Parser ───────────────────────────────────────────────────────────────

class FileParser:
    """Parse CSV, Excel, JSON, YAML files into normalized test case dicts."""

    COLUMN_ALIASES = {
        "test_name": ["test_name", "name", "title", "test case", "test"],
        "description": ["description", "desc", "summary", "details"],
        "steps": ["steps", "step", "test steps", "actions", "procedure"],
        "expected": ["expected_result", "expected", "expected result", "acceptance criteria"],
        "module": ["module", "feature", "area", "component", "category"],
        "priority": ["priority", "severity", "level"],
        "tags": ["tags", "labels", "keywords"],
    }

    def parse(self, file_path: str) -> list[dict]:
        path = Path(file_path)
        ext = path.suffix.lower()
        if ext == ".csv":
            return self._parse_csv(path)
        elif ext in (".xlsx", ".xls"):
            return self._parse_excel(path)
        elif ext == ".json":
            return self._parse_json(path)
        elif ext in (".yaml", ".yml"):
            return self._parse_yaml(path)
        else:
            raise ValueError(f"Unsupported file format: {ext}")

    def _normalize_header(self, header: str) -> Optional[str]:
        """Map a raw column header to our canonical field name."""
        h = header.strip().lower().replace(" ", "_")
        for canon, aliases in self.COLUMN_ALIASES.items():
            if h in [a.replace(" ", "_") for a in aliases]:
                return canon
        return None

    def _rows_to_tests(self, headers: list, rows: list) -> list[dict]:
        mapping = {}
        for i, h in enumerate(headers):
            canon = self._normalize_header(h)
            if canon:
                mapping[canon] = i

        tests = []
        for row in rows:
            if not any(str(c).strip() for c in row):
                continue
            def val(field):
                idx = mapping.get(field)
                return str(row[idx]).strip() if idx is not None and idx < len(row) else None

            steps_raw = val("steps")
            steps = [s.strip() for s in re.split(r'\n|;|\d+\.', steps_raw) if s.strip()] if steps_raw else []
            tags_raw = val("tags")
            tags = [t.strip() for t in tags_raw.split(",")] if tags_raw else []

            name = val("test_name")
            if not name:
                continue

            tests.append({
                "id": str(uuid.uuid4()),
                "name": name,
                "description": val("description"),
                "steps": steps,
                "expected": val("expected"),
                "module": val("module"),
                "priority": (val("priority") or "P2").upper(),
                "tags": tags,
                "source": "upload",
            })
        return tests

    def _parse_csv(self, path: Path) -> list[dict]:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            rows = list(reader)
        if not rows:
            return []
        return self._rows_to_tests(rows[0], rows[1:])

    def _parse_excel(self, path: Path) -> list[dict]:
        if not XLSX_AVAILABLE:
            raise ImportError("openpyxl is required for Excel parsing. Run: pip install openpyxl")
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        ws = wb.active
        rows = [[cell.value for cell in row] for row in ws.iter_rows()]
        wb.close()
        if not rows:
            return []
        return self._rows_to_tests([str(h or "") for h in rows[0]], rows[1:])

    def _parse_json(self, path: Path) -> list[dict]:
        with open(path) as f:
            data = json.load(f)
        if isinstance(data, list):
            return [self._normalize_json_item(item) for item in data if isinstance(item, dict)]
        elif isinstance(data, dict) and "tests" in data:
            return [self._normalize_json_item(item) for item in data["tests"]]
        return []

    def _normalize_json_item(self, item: dict) -> dict:
        item.setdefault("id", str(uuid.uuid4()))
        item.setdefault("source", "upload")
        item.setdefault("priority", "P2")
        if isinstance(item.get("steps"), str):
            item["steps"] = [s.strip() for s in item["steps"].split("\n") if s.strip()]
        if isinstance(item.get("tags"), str):
            item["tags"] = [t.strip() for t in item["tags"].split(",")]
        return item

    def _parse_yaml(self, path: Path) -> list[dict]:
        if not YAML_AVAILABLE:
            raise ImportError("PyYAML is required. Run: pip install pyyaml")
        with open(path) as f:
            data = yaml.safe_load(f)
        if isinstance(data, list):
            return [self._normalize_json_item(item) for item in data]
        elif isinstance(data, dict) and "tests" in data:
            return [self._normalize_json_item(item) for item in data["tests"]]
        return []


# ── AI Test Generator ─────────────────────────────────────────────────────────

class AITestGenerator:
    """Generate test cases from a user story or acceptance criteria using Claude/GPT."""

    SYSTEM_PROMPT = """You are an expert QA engineer. Given a user story or acceptance criteria,
generate comprehensive, actionable test cases. Cover happy paths, edge cases, and negative scenarios.

Return a JSON array of test case objects with these fields:
- name: concise test case title
- description: what is being tested and why
- steps: array of step-by-step user actions
- expected: clear expected result
- module: feature area (e.g. Auth, Cart, Checkout)
- priority: P0 (critical), P1 (high), P2 (medium), P3 (low)
- tags: array of relevant tags

Be thorough. Generate at least 5-8 test cases per story."""

    def generate(self, story: str, module: Optional[str] = None) -> list[dict]:
        prompt = f"Generate test cases for this user story:\n\n{story}"
        if module:
            prompt += f"\n\nModule/Feature area: {module}"

        response_text = self._call_ai(prompt)
        tests = self._parse_ai_response(response_text)
        for t in tests:
            t["id"] = str(uuid.uuid4())
            t["source"] = "ai_gen"
            if module and not t.get("module"):
                t["module"] = module
        return tests

    def _call_ai(self, prompt: str) -> str:
        """Call AI via Claude CLI or API. Falls back to mock if unavailable."""
        try:
            from ai_client import call_ai
            return call_ai(prompt, system_prompt=self.SYSTEM_PROMPT)
        except Exception as e:
            print(f"[AITestGen] AI call failed: {e}, using mock response")
            return self._mock_response()

    def _parse_ai_response(self, text: str) -> list[dict]:
        """Extract JSON array from AI response (may have markdown fences)."""
        match = re.search(r'```(?:json)?\s*([\s\S]+?)\s*```', text)
        if match:
            text = match.group(1)
        text = text.strip()
        try:
            data = json.loads(text)
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and "tests" in data:
                return data["tests"]
        except json.JSONDecodeError:
            pass
        return []

    def _mock_response(self) -> str:
        """Fallback mock for when no AI key is configured."""
        return json.dumps([
            {
                "name": "Login with valid credentials",
                "description": "Verify user can log in with correct email and password",
                "steps": ["Navigate to login page", "Enter valid email", "Enter valid password", "Click Login"],
                "expected": "User is redirected to dashboard",
                "module": "Auth", "priority": "P0", "tags": ["login", "auth", "smoke"]
            },
            {
                "name": "Login with invalid password",
                "description": "Verify error shown for wrong password",
                "steps": ["Navigate to login page", "Enter valid email", "Enter wrong password", "Click Login"],
                "expected": "Error message 'Invalid credentials' is displayed",
                "module": "Auth", "priority": "P0", "tags": ["login", "negative"]
            },
        ])


# ── Jira Sync ─────────────────────────────────────────────────────────────────

class JiraSync:
    """Pull test cases or stories from Jira and convert to test cases."""

    def __init__(self):
        self.cfg = config.jira

    def sync_project(self, project_key: Optional[str] = None) -> list[dict]:
        key = project_key or self.cfg.project_key
        issues = self._fetch_issues(key)
        tests = []
        for issue in issues:
            tc = self._issue_to_test_case(issue)
            if tc:
                tests.append(tc)
        return tests

    def _fetch_issues(self, project_key: str) -> list[dict]:
        import requests
        from requests.auth import HTTPBasicAuth
        url = f"{self.cfg.base_url}/rest/api/3/search"
        auth = HTTPBasicAuth(self.cfg.email, self.cfg.api_token)
        params = {
            "jql": f"project={project_key} AND issuetype in (Story, Task) ORDER BY created DESC",
            "fields": "summary,description,priority,labels,components,acceptance_criteria",
            "maxResults": 100
        }
        resp = requests.get(url, auth=auth, params=params, timeout=30)
        resp.raise_for_status()
        return resp.json().get("issues", [])

    def _issue_to_test_case(self, issue: dict) -> Optional[dict]:
        fields = issue.get("fields", {})
        name = fields.get("summary", "")
        if not name:
            return None
        desc = fields.get("description", {})
        desc_text = self._extract_adf_text(desc) if isinstance(desc, dict) else str(desc or "")
        priority_map = {"Highest": "P0", "High": "P1", "Medium": "P2", "Low": "P3", "Lowest": "P3"}
        priority_name = (fields.get("priority") or {}).get("name", "Medium")
        return {
            "id": str(uuid.uuid4()),
            "name": f"[Jira] {name}",
            "description": desc_text,
            "steps": [],
            "expected": "",
            "module": self._extract_module(fields),
            "priority": priority_map.get(priority_name, "P2"),
            "tags": fields.get("labels", []),
            "source": "jira",
            "source_ref": issue.get("key"),
        }

    def _extract_adf_text(self, adf: dict) -> str:
        """Extract plain text from Atlassian Document Format."""
        if not adf or not isinstance(adf, dict):
            return ""
        texts = []
        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "text":
                    texts.append(node.get("text", ""))
                for child in node.get("content", []):
                    walk(child)
        walk(adf)
        return " ".join(texts)

    def _extract_module(self, fields: dict) -> str:
        components = fields.get("components", [])
        if components:
            return components[0].get("name", "General")
        return "General"


# ── Linear Sync ───────────────────────────────────────────────────────────────

class LinearSync:
    """Pull issues from Linear and convert to test cases."""

    LINEAR_API = "https://api.linear.app/graphql"

    def __init__(self):
        self.cfg = config.linear

    def sync_project(self) -> list[dict]:
        issues = self._fetch_issues()
        return [self._issue_to_test_case(i) for i in issues if i]

    def _fetch_issues(self, qa_only: bool = True) -> list[dict]:
        import requests

        if qa_only:
            # First fetch QA-related workflow state IDs for this team
            states_query = """
            query {
              workflowStates(filter: { team: { id: { eq: "%s" } } }, first: 50) {
                nodes { id name }
              }
            }
            """ % self.cfg.team_id
            states_resp = requests.post(
                self.LINEAR_API,
                headers={"Authorization": self.cfg.api_key, "Content-Type": "application/json"},
                json={"query": states_query},
                timeout=15
            )
            states_resp.raise_for_status()
            all_states = states_resp.json().get("data", {}).get("workflowStates", {}).get("nodes", [])
            qa_state_ids = [s["id"] for s in all_states if "qa" in s["name"].lower()]

            if qa_state_ids:
                # Fetch issues in QA states only
                ids_str = ", ".join(f'"{sid}"' for sid in qa_state_ids)
                query = """
                query {
                  issues(filter: { team: { id: { eq: "%s" } }, state: { id: { in: [%s] } } }, first: 200) {
                    nodes {
                      id title description priority
                      state { name }
                      labels { nodes { name } }
                      team { name }
                    }
                  }
                }
                """ % (self.cfg.team_id, ids_str)
            else:
                # No QA states found for this team — fall back to all issues
                print(f"[Linear] No QA workflow states found for team {self.cfg.team_id}, fetching all issues")
                query = """
                query {
                  issues(filter: { team: { id: { eq: "%s" } } }, first: 100) {
                    nodes {
                      id title description priority
                      state { name }
                      labels { nodes { name } }
                      team { name }
                    }
                  }
                }
                """ % self.cfg.team_id
        else:
            query = """
            query {
              issues(filter: { team: { id: { eq: "%s" } } }, first: 100) {
                nodes {
                  id title description priority
                  state { name }
                  labels { nodes { name } }
                  team { name }
                }
              }
            }
            """ % self.cfg.team_id

        resp = requests.post(
            self.LINEAR_API,
            headers={"Authorization": self.cfg.api_key, "Content-Type": "application/json"},
            json={"query": query},
            timeout=30
        )
        resp.raise_for_status()
        return resp.json().get("data", {}).get("issues", {}).get("nodes", [])

    def _issue_to_test_case(self, issue: dict) -> dict:
        priority_map = {0: "P0", 1: "P1", 2: "P2", 3: "P3", 4: "P3"}
        labels = [l["name"] for l in issue.get("labels", {}).get("nodes", [])]
        state_name = issue.get("state", {}).get("name", "")
        return {
            "id": str(uuid.uuid4()),
            "name": f"[Linear] {issue.get('title', '')}",
            "description": issue.get("description", ""),
            "steps": [],
            "expected": "",
            "module": issue.get("team", {}).get("name", "General"),
            "priority": priority_map.get(issue.get("priority", 2), "P2"),
            "tags": labels + ([state_name] if state_name else []),
            "source": "linear",
            "source_ref": issue.get("id"),
        }


# ── Test Deduplicator ─────────────────────────────────────────────────────────

class TestDeduplicator:
    """Remove duplicate test cases based on name/description similarity."""

    def deduplicate(self, new_tests: list[dict]) -> list[dict]:
        existing = get_all_test_cases()
        existing_names = {tc["name"].lower().strip() for tc in existing}
        seen = set()
        unique = []
        for t in new_tests:
            key = t["name"].lower().strip()
            if key not in existing_names and key not in seen:
                unique.append(t)
                seen.add(key)
        removed = len(new_tests) - len(unique)
        if removed:
            print(f"[Dedup] Removed {removed} duplicate(s).")
        return unique


# ── Ingestion Pipeline ────────────────────────────────────────────────────────

class IngestionPipeline:
    """Orchestrates parsing, generation, dedup, and storage of test cases."""

    def __init__(self):
        self.parser = FileParser()
        self.ai_gen = AITestGenerator()
        self.jira = JiraSync()
        self.linear = LinearSync()
        self.dedup = TestDeduplicator()

    def ingest_file(self, file_path: str) -> list[str]:
        """Parse a file, deduplicate, and save to DB. Returns list of saved IDs."""
        print(f"[Ingest] Parsing file: {file_path}")
        tests = self.parser.parse(file_path)
        print(f"[Ingest] Parsed {len(tests)} test cases")
        tests = self.dedup.deduplicate(tests)
        ids = [upsert_test_case(t) for t in tests]
        print(f"[Ingest] Saved {len(ids)} test cases to repository")
        return ids

    def ingest_story(self, story: str, module: Optional[str] = None) -> list[str]:
        """Generate tests from a story and save to DB."""
        print(f"[Ingest] Generating tests from story...")
        tests = self.ai_gen.generate(story, module)
        print(f"[Ingest] AI generated {len(tests)} test cases")
        tests = self.dedup.deduplicate(tests)
        ids = [upsert_test_case(t) for t in tests]
        print(f"[Ingest] Saved {len(ids)} test cases to repository")
        return ids

    def sync_jira(self, project_key: Optional[str] = None) -> list[str]:
        print(f"[Ingest] Syncing from Jira...")
        tests = self.jira.sync_project(project_key)
        tests = self.dedup.deduplicate(tests)
        ids = [upsert_test_case(t) for t in tests]
        print(f"[Ingest] Synced {len(ids)} from Jira")
        return ids

    def sync_linear(self) -> list[str]:
        print(f"[Ingest] Syncing from Linear...")
        tests = self.linear.sync_project()
        tests = self.dedup.deduplicate(tests)
        ids = [upsert_test_case(t) for t in tests]
        print(f"[Ingest] Synced {len(ids)} from Linear")
        return ids
