"""
api_validator.py — Autonomous QA Intelligence Agent
Validates REST API endpoints: status codes, schema, response times.
"""

import json
import time
import uuid
from datetime import datetime
from typing import Optional


class APIValidator:
    """
    Sends HTTP requests to configured API endpoints and validates:
    - HTTP status codes
    - Response schema (JSON keys/types)
    - Response time thresholds
    - Authentication flows
    """

    def __init__(self, base_url: str = None):
        try:
            from config import config
        except ImportError:
            from .config import config
        self.base_url = base_url or config.runner.base_url
        self.results = []

    def validate_endpoint(
        self,
        method: str,
        path: str,
        expected_status: int = 200,
        payload: dict = None,
        headers: dict = None,
        schema: dict = None,
        timeout_s: float = 10.0,
        max_response_ms: int = 2000,
    ) -> dict:
        import requests

        url = path if path.startswith("http") else f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"
        h = {"Content-Type": "application/json", "Accept": "application/json"}
        if headers:
            h.update(headers)

        t0 = time.time()
        result = {
            "id": str(uuid.uuid4()),
            "method": method.upper(),
            "url": url,
            "expected_status": expected_status,
            "status": "unknown",
            "actual_status": None,
            "response_ms": None,
            "errors": [],
            "tested_at": datetime.utcnow().isoformat(),
        }

        try:
            resp = requests.request(
                method.upper(), url,
                json=payload, headers=h, timeout=timeout_s
            )
            result["actual_status"] = resp.status_code
            result["response_ms"] = int((time.time() - t0) * 1000)

            errors = []

            # Status code check
            if resp.status_code != expected_status:
                errors.append(f"Status: expected {expected_status}, got {resp.status_code}")

            # Response time check
            if result["response_ms"] > max_response_ms:
                errors.append(f"Slow response: {result['response_ms']}ms > {max_response_ms}ms threshold")

            # Schema validation
            if schema and resp.status_code < 400:
                try:
                    body = resp.json()
                    schema_errors = self._validate_schema(body, schema)
                    errors.extend(schema_errors)
                except json.JSONDecodeError:
                    errors.append("Response is not valid JSON")

            result["errors"] = errors
            result["status"] = "passed" if not errors else "failed"

        except requests.Timeout:
            result["status"] = "failed"
            result["errors"] = [f"Request timed out after {timeout_s}s"]
        except requests.ConnectionError as e:
            result["status"] = "failed"
            result["errors"] = [f"Connection error: {e}"]
        except Exception as e:
            result["status"] = "failed"
            result["errors"] = [f"Unexpected error: {e}"]

        icon = "✅" if result["status"] == "passed" else "❌"
        ms = result["response_ms"] or "—"
        print(f"  {icon} {method.upper()} {path} → {result.get('actual_status','?')} ({ms}ms)")
        if result["errors"]:
            for err in result["errors"]:
                print(f"     ⚠️  {err}")

        self.results.append(result)
        return result

    def _validate_schema(self, body, schema: dict) -> list[str]:
        """Simple schema validation: check required keys and types."""
        errors = []
        if not isinstance(body, dict):
            return ["Expected JSON object at root"]
        for key, expected_type in schema.items():
            if key not in body:
                errors.append(f"Missing required key: '{key}'")
            elif not isinstance(body[key], expected_type):
                errors.append(f"Key '{key}': expected {expected_type.__name__}, got {type(body[key]).__name__}")
        return errors

    def run_suite(self, endpoints: list[dict]) -> list[dict]:
        """Run a list of endpoint definitions."""
        print(f"[API] Validating {len(endpoints)} endpoint(s)...")
        for ep in endpoints:
            self.validate_endpoint(**ep)
        passed = sum(1 for r in self.results if r["status"] == "passed")
        print(f"[API] Complete — {passed}/{len(self.results)} endpoints healthy")
        return self.results

    def get_summary(self) -> dict:
        total = len(self.results)
        passed = sum(1 for r in self.results if r["status"] == "passed")
        return {
            "total": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate": round(passed / total * 100, 1) if total else 0,
        }


# ── Default endpoint suite ────────────────────────────────────────────────────

DEFAULT_ENDPOINTS = [
    # Auth app (Next.js) — public page routes
    {"method": "GET",  "path": "https://ruh-auth-qa.ruh.ai/login",           "expected_status": 200},
    {"method": "GET",  "path": "https://ruh-auth-qa.ruh.ai/signup",          "expected_status": 200},
    {"method": "GET",  "path": "https://ruh-auth-qa.ruh.ai/forgot-password", "expected_status": 200},
    # Main app — unauthenticated redirects to auth
    {"method": "GET",  "path": "/",                                          "expected_status": 200},
]
