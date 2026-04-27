"""
script_generator.py — Autonomous QA Intelligence Agent
Generates Playwright automation scripts from test cases using AI (Claude CLI).
"""

import json
import uuid
import sys
import os
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from config import config
from database import get_connection


def generate_scripts_for_story(story: dict, test_cases: list, test_runs: list = None) -> list[dict]:
    """
    Generate Playwright test scripts for all test cases of a story.
    Uses AI to write proper executable code based on test steps and run results.
    """
    scripts = []
    base_url = config.runner.base_url

    for tc in test_cases:
        steps = tc.get("steps", "[]")
        if isinstance(steps, str):
            try:
                steps = json.loads(steps)
            except Exception:
                steps = [steps] if steps else []

        # Find matching run result for context
        run = None
        if test_runs:
            run = next((r for r in test_runs if r.get("test_case_id") == tc["id"]), None)

        script_code = _generate_playwright_script(
            test_name=tc.get("name", ""),
            description=tc.get("description", ""),
            steps=steps,
            expected=tc.get("expected", ""),
            module=tc.get("module", ""),
            base_url=base_url,
            run_result=run,
        )

        script = {
            "id": str(uuid.uuid4()),
            "story_id": story.get("id", ""),
            "test_case_id": tc["id"],
            "name": tc.get("name", "Unnamed Test"),
            "language": "playwright",
            "script": script_code,
            "framework": "pytest",
            "status": "generated",
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat(),
        }
        scripts.append(script)

    # Save to DB
    _save_scripts(scripts)
    print(f"[ScriptGen] Generated {len(scripts)} Playwright scripts for story: {story.get('title', '?')[:50]}")
    return scripts


def _generate_playwright_script(test_name, description, steps, expected, module, base_url, run_result=None):
    """Use AI to generate a proper Playwright Python test script."""
    steps_text = "\n".join(f"  {i+1}. {s}" for i, s in enumerate(steps)) if steps else "  No steps defined"
    error_context = ""
    if run_result and run_result.get("error_msg"):
        error_context = f"\nPrevious run error: {run_result['error_msg'][:200]}"

    prompt = f"""Write a Playwright Python test script for this test case.

Test Name: {test_name}
Description: {description}
Module: {module}
Base URL: {base_url}
Steps:
{steps_text}
Expected Result: {expected}{error_context}

Requirements:
- Use pytest with Playwright (pytest-playwright)
- Use `page` fixture from pytest-playwright
- Write clean, runnable Python code
- Use proper selectors (prefer text=, [name=], [placeholder=] over fragile CSS)
- Add assertions using `expect()` from playwright
- Handle waits properly (wait_for_load_state, wait_for_selector)
- Add docstring with test description
- The function name should be descriptive using snake_case

Return ONLY the Python code, no markdown fences, no explanation. Start with imports."""

    try:
        from ai_client import call_ai
        code = call_ai(prompt)
        # Clean up markdown fences if AI added them
        if "```" in code:
            import re
            match = re.search(r'```(?:python)?\s*([\s\S]+?)\s*```', code)
            if match:
                code = match.group(1)
        return code.strip()
    except Exception as e:
        print(f"  ⚠️  AI script generation failed: {e}, using template")
        return _template_script(test_name, description, steps, expected, base_url)


def _template_script(test_name, description, steps, expected, base_url):
    """Fallback template when AI is unavailable."""
    func_name = "test_" + test_name.lower().replace(" ", "_").replace("-", "_")[:50]
    func_name = "".join(c for c in func_name if c.isalnum() or c == "_")

    steps_code = []
    for step in steps:
        step_lower = step.lower()
        if "navigate" in step_lower or "go to" in step_lower:
            steps_code.append(f'    page.goto("{base_url}")')
            steps_code.append('    page.wait_for_load_state("networkidle")')
        elif "click" in step_lower:
            steps_code.append(f'    # {step}')
            steps_code.append('    # page.click("selector")')
        elif "fill" in step_lower or "type" in step_lower or "enter" in step_lower:
            steps_code.append(f'    # {step}')
            steps_code.append('    # page.fill("selector", "value")')
        elif "assert" in step_lower or "verify" in step_lower:
            steps_code.append(f'    # {step}')
            steps_code.append('    # expect(page.locator("selector")).to_be_visible()')
        else:
            steps_code.append(f'    # {step}')

    steps_str = "\n".join(steps_code) if steps_code else '    page.goto("/")\n    page.wait_for_load_state("networkidle")'

    return f'''import pytest
from playwright.sync_api import Page, expect


def {func_name}(page: Page):
    """{description or test_name}

    Expected: {expected}
    """
{steps_str}
'''


def _save_scripts(scripts: list):
    """Save generated scripts to the database."""
    with get_connection() as conn:
        for s in scripts:
            conn.execute("""
                INSERT OR REPLACE INTO test_scripts
                (id, story_id, test_case_id, name, language, script, framework, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                s["id"], s["story_id"], s["test_case_id"], s["name"],
                s["language"], s["script"], s["framework"], s["status"],
                s["created_at"], s["updated_at"]
            ))


def get_scripts_for_story(story_id: str) -> list[dict]:
    """Get all scripts for a story."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM test_scripts WHERE story_id=? ORDER BY name", (story_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_all_scripts() -> list[dict]:
    """Get all generated scripts."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT ts.*, s.title as story_title, s.source as story_source, s.source_ref as story_ref FROM test_scripts ts LEFT JOIN stories s ON ts.story_id = s.id ORDER BY ts.created_at DESC LIMIT 500"
        ).fetchall()
    return [dict(r) for r in rows]
