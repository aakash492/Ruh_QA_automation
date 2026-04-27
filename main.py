#!/usr/bin/env python3
"""
main.py — Autonomous QA Intelligence Agent
Entry point: CLI interface for running the agent.

Usage:
  python main.py                               # Run full pipeline (uses existing tests in DB)
  python main.py --file tests.csv              # Ingest file, then run full pipeline
  python main.py --story "As a user..."        # AI generates tests from story, then runs
  python main.py --explore                     # Crawl APP_BASE_URL and auto-generate tests
  python main.py --explore --url https://...   # Explore a custom URL
  python main.py --jira                        # Sync stories from Jira, generate & run tests
  python main.py --linear                      # Sync from Linear, generate & run tests
  python main.py --module Auth                 # Run only Auth module tests
  python main.py --ingest-only tests.csv       # Ingest without running
  python main.py --run-only                    # Run existing tests (no ingest)
  python main.py --bugs-only                   # Process pending bug approvals only
  python main.py --serve                       # Start live dashboard at localhost:8765
  python main.py --file tests.csv --open       # Run then open dashboard automatically
"""

import argparse
import sys
import os
import webbrowser
from pathlib import Path

# Ensure core/ and integrations/ are importable
sys.path.insert(0, str(Path(__file__).parent / "core"))
sys.path.insert(0, str(Path(__file__).parent))

from core.orchestrator import OrchestratorAgent


def main():
    parser = argparse.ArgumentParser(
        description="🤖 Autonomous QA Intelligence Agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )

    # Input sources
    source_group = parser.add_mutually_exclusive_group()
    source_group.add_argument("--file",    metavar="PATH", help="Ingest test cases from CSV/Excel/JSON/YAML file")
    source_group.add_argument("--story",   metavar="TEXT", help="Generate tests from a user story using AI")
    source_group.add_argument("--explore", action="store_true", help="Crawl the app URL and auto-generate tests (no test cases needed)")
    source_group.add_argument("--jira",    action="store_true", help="Sync test cases from Jira")
    source_group.add_argument("--linear",  action="store_true", help="Sync test cases from Linear")
    parser.add_argument("--url", metavar="URL", help="Target URL for --explore (defaults to APP_BASE_URL in config)")

    # Filters
    parser.add_argument("--module",   metavar="NAME",  help="Filter tests by module name")
    parser.add_argument("--priority", metavar="P0-P3", help="Filter tests by priority (P0, P1, P2, P3)")

    # Modes
    parser.add_argument("--ingest-only", metavar="PATH", help="Only ingest from file, no test run")
    parser.add_argument("--run-only",    action="store_true", help="Run existing tests without ingest")
    parser.add_argument("--bugs-only",   action="store_true", help="Process pending bug approvals only")
    parser.add_argument("--bugs-for-batch", metavar="BATCH_ID", help="Backfill bugs for failed runs in a completed batch (idempotent)")
    parser.add_argument("--no-api",      action="store_true", help="Skip API validation")
    parser.add_argument("--dashboard",   action="store_true", help="Open the static dashboard in a browser (no live data)")
    parser.add_argument("--serve",       action="store_true", help="Start the live dashboard server at localhost:8765")
    parser.add_argument("--port",        type=int, default=8765, help="Port for --serve (default: 8765)")
    parser.add_argument("--open",        action="store_true", help="After a run, open the dashboard automatically")

    args = parser.parse_args()

    # Start live dashboard server
    if args.serve:
        from server import start_server
        start_server(port=args.port, open_browser=True)
        return

    # Open static dashboard (no server needed, but no live data)
    if args.dashboard:
        dashboard_path = Path(__file__).parent / "dashboard" / "index.html"
        webbrowser.open(f"file://{dashboard_path.resolve()}")
        print(f"[Dashboard] Opened (static): {dashboard_path}")
        print(f"[Tip] Run 'python server.py' in another terminal for live data.")
        return

    agent = OrchestratorAgent()

    # Ingest only
    if args.ingest_only:
        ids = agent.ingest_file(args.ingest_only)
        print(f"[Done] Ingested {len(ids)} test cases.")
        return

    # Run only (no ingest)
    if args.run_only:
        runs = agent.run_tests_only(module=args.module)
        print(f"[Done] {len(runs)} test runs completed.")
        return

    # Process pending bugs only
    if args.bugs_only:
        result = agent.process_pending_bugs()
        print(f"[Done] {result}")
        return

    # Backfill bugs for a completed batch
    if args.bugs_for_batch:
        result = agent.generate_bugs_for_batch(args.bugs_for_batch)
        print(f"[Done] {result}")
        return

    # ── Exploratory mode: crawl URL, auto-generate tests, then run pipeline ──
    if args.explore:
        from core.exploratory_engine import ExploratoryEngine
        explorer = ExploratoryEngine()
        target_url = getattr(args, 'url', None)
        tests = explorer.explore_and_generate(url=target_url)
        ids = explorer.save_to_db(tests)
        print(f"\n[Explore] ✅ {len(ids)} test cases generated and saved.")
        if not ids:
            print("[Explore] No new tests found — running with existing tests in DB.")

    # Determine source for full pipeline
    source = None
    story = None
    if args.file:
        source = args.file
    elif args.story:
        story = args.story
        source = None
    elif args.jira:
        source = "jira"
    elif args.linear:
        source = "linear"
    elif args.explore:
        source = "none"  # already ingested above, just run

    # Full pipeline
    result = agent.run_full_pipeline(
        ingest_source=source,
        story=story,
        module_filter=args.module,
        priority_filter=args.priority,
        validate_apis=not args.no_api,
    )

    # Auto-open dashboard if requested
    if args.open:
        import threading
        from server import start_server
        print("\n[Dashboard] Starting server at http://localhost:8765 ...")
        t = threading.Thread(target=start_server, kwargs={"port": args.port, "open_browser": True}, daemon=True)
        t.start()
        import time; time.sleep(60)  # keep alive for a minute then exit

    sys.exit(0 if result["steps"].get("execution", {}).get("failed", 0) == 0 else 1)


if __name__ == "__main__":
    main()
