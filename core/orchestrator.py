"""
orchestrator.py — Autonomous QA Intelligence Agent
The AI Brain: coordinates all modules end-to-end.
"""

import sys
import os
import uuid
from datetime import datetime
from typing import Optional

# Ensure core/ is on path when run directly
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from config import config
from database import init_db, get_failed_runs, get_pending_bugs
from test_ingestion import IngestionPipeline
from test_runner import PlaywrightTestRunner
from api_validator import APIValidator, DEFAULT_ENDPOINTS
from intelligence_layer import RCAEngine, SelfHealingEngine, RiskPredictor
from bug_generator import BugGenerator, ApprovalWorkflow


class OrchestratorAgent:
    """
    The central AI brain that drives the full QA pipeline:

        Ingest → Normalize → Store → Plan → Execute →
        Validate API → Analyze (RCA + Healing + Risk) →
        Generate Bugs → Approval Workflow → Push to Linear

    Can be run in full mode (all steps) or targeted modes.
    """

    def __init__(self):
        init_db()
        self.ingestion    = IngestionPipeline()
        self.runner       = PlaywrightTestRunner()
        self.api_validator = APIValidator()
        self.rca_engine   = RCAEngine()
        self.healer       = SelfHealingEngine()
        self.risk         = RiskPredictor()
        self.bug_gen      = BugGenerator()
        self.approval     = ApprovalWorkflow()
        self.run_id       = str(uuid.uuid4())

    # ── Full Pipeline ─────────────────────────────────────────────────────────

    def run_full_pipeline(
        self,
        ingest_source: Optional[str] = None,  # file path, 'jira', 'linear', or None
        story: Optional[str] = None,
        module_filter: Optional[str] = None,
        priority_filter: Optional[str] = None,
        validate_apis: bool = True,
    ) -> dict:
        """Execute the complete autonomous QA pipeline."""

        banner = f"\n{'='*60}\n🤖 ORCHESTRATOR — Run {self.run_id[:8]}\n{'='*60}"
        print(banner)

        result = {
            "run_id": self.run_id,
            "started_at": datetime.utcnow().isoformat(),
            "steps": {},
        }

        # ── STEP 1: Ingest ───────────────────────────────────────────────────
        print("\n[1/9] 📥 Test Ingestion")
        ingested_ids = self._step_ingest(ingest_source, story)
        result["steps"]["ingest"] = {"test_cases_loaded": len(ingested_ids)}

        # ── STEP 2: Plan ─────────────────────────────────────────────────────
        print("\n[2/9] 🧠 Test Planning")
        planned = self._step_plan(module_filter, priority_filter)
        result["steps"]["plan"] = {"tests_planned": planned}

        # ── STEP 3: Execute ──────────────────────────────────────────────────
        print("\n[3/9] ▶️  Test Execution")
        runs = self.runner.run_all(module=module_filter, priority=priority_filter)
        passed  = sum(1 for r in runs if r["status"] == "passed")
        failed  = sum(1 for r in runs if r["status"] == "failed")
        flaky   = sum(1 for r in runs if r["status"] == "flaky")
        result["steps"]["execution"] = {
            "total": len(runs), "passed": passed, "failed": failed, "flaky": flaky
        }

        # ── STEP 4: API Validation ───────────────────────────────────────────
        if validate_apis:
            print("\n[4/9] 🔌 API Validation")
            api_results = self.api_validator.run_suite(DEFAULT_ENDPOINTS)
            result["steps"]["api_validation"] = self.api_validator.get_summary()
        else:
            result["steps"]["api_validation"] = {"skipped": True}

        # ── STEP 5: Intelligence — RCA ───────────────────────────────────────
        print("\n[5/9] 🔍 Root Cause Analysis")
        failed_runs = get_failed_runs(self.runner.batch_id)
        rca_map = {}
        for run in failed_runs:
            rca = self.rca_engine.analyze(run)
            rca_map[run["id"]] = rca
            print(f"  → [{run.get('name','?')[:40]}] {rca[:80]}")
        result["steps"]["rca"] = {"analyzed": len(rca_map)}

        # ── STEP 6: Self-Healing ─────────────────────────────────────────────
        print("\n[6/9] 🔧 Self-Healing")
        healed = []
        for run in failed_runs:
            h = self.healer.attempt_heal(run)
            if h:
                healed.append(h)
        result["steps"]["healing"] = {"healed": len(healed)}

        # ── STEP 7: Risk Prediction ──────────────────────────────────────────
        print("\n[7/9] ⚠️  Risk Prediction")
        risk_results = self.risk.compute_all_modules()
        result["steps"]["risk"] = risk_results

        # ── STEP 8: Bug Generation ───────────────────────────────────────────
        print("\n[8/9] 🐛 Bug Generation")
        if failed_runs:
            bugs = self.bug_gen.generate_from_batch(failed_runs, rca_map)
            result["steps"]["bugs"] = {"generated": len(bugs)}
        else:
            print("  ✅ No failures — no bugs to generate")
            result["steps"]["bugs"] = {"generated": 0}

        # ── STEP 9: Approval & Push ──────────────────────────────────────────
        print("\n[9/9] ✅ Approval Workflow & Push")
        approval_summary = self.approval.auto_process()
        result["steps"]["approval"] = approval_summary

        # ── STEP 10: Comment results back to tickets ───────────────────────
        print("\n[10] 💬 Posting results to tickets")
        try:
            from ticket_commenter import comment_test_results_on_tickets
            commented = comment_test_results_on_tickets(self.runner.batch_id)
            result["steps"]["comments"] = {"tickets_commented": commented or 0}
        except Exception as e:
            print(f"  ⚠️  Ticket commenting failed: {e}")
            result["steps"]["comments"] = {"error": str(e)}

        # ── Summary ──────────────────────────────────────────────────────────
        result["finished_at"] = datetime.utcnow().isoformat()
        self._print_summary(result)
        self._notify_slack(result)

        return result

    # ── Targeted Runners ─────────────────────────────────────────────────────

    def ingest_file(self, file_path: str) -> list[str]:
        """Ingest test cases from a file only."""
        init_db()
        return self.ingestion.ingest_file(file_path)

    def ingest_story(self, story: str, module: Optional[str] = None) -> list[str]:
        """Generate and ingest test cases from a story."""
        init_db()
        return self.ingestion.ingest_story(story, module)

    def run_tests_only(self, module: Optional[str] = None) -> list[dict]:
        """Run tests without full pipeline."""
        init_db()
        return self.runner.run_all(module=module)

    def process_pending_bugs(self):
        """Re-process and push any pending bugs through approval."""
        init_db()
        return self.approval.auto_process()

    def generate_bugs_for_batch(self, batch_id: str) -> dict:
        """Backfill bugs for failed/flaky runs in a completed batch.

        Skips runs that already have a bug linked via source_run so re-runs are idempotent.
        """
        init_db()
        from database import get_connection

        failed_runs = get_failed_runs(batch_id)
        if not failed_runs:
            print(f"[Backfill] No failed/flaky runs for batch {batch_id[:8]}")
            return {"batch_id": batch_id, "failed_found": 0, "bugs_generated": 0, "skipped_existing": 0}

        with get_connection() as conn:
            existing = {
                row["source_run"]
                for row in conn.execute(
                    "SELECT source_run FROM bugs WHERE source_run IS NOT NULL"
                ).fetchall()
            }

        to_process = [r for r in failed_runs if r["id"] not in existing]
        skipped = len(failed_runs) - len(to_process)
        print(
            f"[Backfill] Batch {batch_id[:8]}: {len(failed_runs)} failed run(s), "
            f"{skipped} already have bugs, generating {len(to_process)}"
        )

        rca_map = {run["id"]: self.rca_engine.analyze(run) for run in to_process}
        bugs = self.bug_gen.generate_from_batch(to_process, rca_map)

        return {
            "batch_id": batch_id,
            "failed_found": len(failed_runs),
            "bugs_generated": len(bugs),
            "skipped_existing": skipped,
        }

    # ── Internal Helpers ─────────────────────────────────────────────────────

    def _step_ingest(self, source: Optional[str], story: Optional[str]) -> list:
        if story:
            return self.ingestion.ingest_story(story)
        elif source == "jira":
            return self.ingestion.sync_jira()
        elif source == "linear":
            return self.ingestion.sync_linear()
        elif source and source != "none":
            return self.ingestion.ingest_file(source)
        else:
            from database import get_all_test_cases
            existing = get_all_test_cases()
            print(f"  Using {len(existing)} existing test cases from repository")
            return [tc["id"] for tc in existing]

    def _step_plan(self, module: Optional[str], priority: Optional[str]) -> int:
        from database import get_all_test_cases
        tests = get_all_test_cases(module=module, priority=priority)
        # Sort by priority
        priority_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
        tests.sort(key=lambda t: priority_order.get(t.get("priority", "P2"), 2))
        print(f"  📋 Planned {len(tests)} tests")
        if tests:
            top = tests[:3]
            for t in top:
                print(f"  → [{t.get('priority','?')}] {t.get('name','')[:60]}")
        return len(tests)

    def _print_summary(self, result: dict):
        s = result["steps"]
        print(f"\n{'='*60}")
        print(f"🏁 Pipeline complete — Run {result['run_id'][:8]}")
        print(f"{'='*60}")
        exec_s = s.get("execution", {})
        api_s  = s.get("api_validation", {})
        print(f"  Tests    : {exec_s.get('total',0)} total | {exec_s.get('passed',0)} ✅ | {exec_s.get('failed',0)} ❌ | {exec_s.get('flaky',0)} ⚠️")
        print(f"  APIs     : {api_s.get('passed',0)}/{api_s.get('total',0)} healthy ({api_s.get('pass_rate',0)}%)")
        print(f"  Bugs     : {s.get('bugs',{}).get('generated',0)} generated")
        print(f"  Healed   : {s.get('healing',{}).get('healed',0)} test(s)")
        approval = s.get("approval", {})
        print(f"  Pushed   : {approval.get('auto_pushed',0)} | Pending: {approval.get('awaiting_approval',0)}")
        print(f"{'='*60}\n")

    def _notify_slack(self, result: dict):
        try:
            from integrations.slack_integration import SlackNotifier
            notifier = SlackNotifier()
            exec_s = result["steps"].get("execution", {})
            notifier.send_run_summary({
                "total": exec_s.get("total", 0),
                "passed": exec_s.get("passed", 0),
                "failed": exec_s.get("failed", 0),
            })
            risk = result["steps"].get("risk", [])
            if risk:
                notifier.send_risk_alert(risk)
        except Exception as e:
            print(f"[Slack] Notification failed: {e}")
