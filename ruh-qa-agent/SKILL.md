---
name: ruh-qa-agent
description: >
  Autonomous QA Intelligence Agent — an AI-powered testing pipeline that can run full end-to-end
  QA automation or individual QA tasks for the Ruh AI platform (app-qa.ruh.ai). Unlike the
  single-ticket QA skills, this agent operates at the pipeline level: it ingests test cases
  (from CSV/Excel/JSON/YAML files, user stories, Jira, or Linear), runs them across browsers
  via Playwright, validates API endpoints, performs AI-powered root cause analysis on failures,
  auto-heals broken selectors, computes risk scores per module, generates structured bug reports,
  and pushes approved bugs to Linear with human-in-the-loop Slack approval.

  Use this skill whenever the user wants to: run the QA pipeline, execute batch tests, explore
  an app and auto-generate tests, ingest test cases from a file, generate tests from a user story,
  sync tests from Jira or Linear, validate API health, analyze test failures, compute module risk
  scores, auto-generate bugs from failures, run the QA agent, start the QA dashboard, or perform
  any autonomous/batch QA operation. Also triggers on: "run qa agent", "autonomous qa", "qa pipeline",
  "batch test", "explore the app", "generate tests from story", "ingest test cases", "api validation",
  "risk analysis", "self-healing tests", "auto-generate bugs", "qa dashboard", "run full pipeline",
  "test intelligence", "crawl and test", or any request that implies automated/batch QA beyond
  testing a single ticket.

  This skill is DIFFERENT from ruh-qa-review (single-ticket IN QA testing), ruh-pt-review-playwright
  (single-ticket PT Review testing), and ruh-bug-creator (manual bug filing). Use those skills for
  individual ticket work. Use THIS skill for pipeline-level, batch, or autonomous QA operations.
compatibility: "Atlassian (Jira) MCP, Slack MCP, bash_tool, present_files"
---

# Autonomous QA Intelligence Agent

This skill orchestrates an AI-powered QA pipeline that goes far beyond testing individual tickets. It automates the entire QA lifecycle — from test case generation through execution, failure analysis, bug creation, and team notification.

## When to Use This Skill vs Others

| Need | Skill |
|------|-------|
| Test a single Jira ticket in IN QA | `ruh-qa-review` |
| Test a single ticket in PT Review (cross-browser) | `ruh-pt-review-playwright` |
| File a bug from a test failure | `ruh-bug-creator` |
| **Run batch tests across the whole app** | **This skill** |
| **Auto-generate test cases from stories/files** | **This skill** |
| **Explore the app and discover tests** | **This skill** |
| **Analyze failures with AI (RCA, risk, healing)** | **This skill** |
| **Full autonomous QA pipeline** | **This skill** |

---

## Project Location

The QA Agent codebase lives at:
```
/sessions/sweet-laughing-turing/mnt/Autonomous QA Intelligence Agent/
```

All commands should be run from this directory. The agent uses SQLite for persistence (`data/qa_agent.db`), so results accumulate across runs.

---

## Quick Reference — Common Commands

Before diving into the full workflow, here are the most common operations:

```bash
cd "/sessions/sweet-laughing-turing/mnt/Autonomous QA Intelligence Agent"

# Full pipeline (uses existing tests in DB)
python main.py

# Ingest tests from a file, then run pipeline
python main.py --file tests/sample_tests.csv

# Generate tests from a user story
python main.py --story "As a user, I want to reset my password so I can regain access"

# Explore the app and auto-generate tests (no pre-existing tests needed)
python main.py --explore
python main.py --explore --url https://app-qa.ruh.ai

# Sync from Jira and run
python main.py --jira

# Sync from Linear and run
python main.py --linear

# Filter by module or priority
python main.py --module Auth
python main.py --priority P0

# Ingest only (no execution)
python main.py --ingest-only tests/sample_tests.csv

# Run existing tests only
python main.py --run-only

# Start the live dashboard
python main.py --serve
```

---

## Mode 1: Full Pipeline

The full pipeline executes a 10-step autonomous QA cycle. Use this when the user says things like "run the QA agent", "run full pipeline", "autonomous QA", or "batch test everything".

### Step 1: Verify Environment

Before running, check that the environment is ready:

```bash
cd "/sessions/sweet-laughing-turing/mnt/Autonomous QA Intelligence Agent"

# Check .env exists and has required vars
cat .env | grep -E "^(APP_BASE_URL|ANTHROPIC_API_KEY|APP_LOGIN)" | head -5

# Check dependencies
python -c "from core.config import config; print('Config OK:', config.runner.base_url)"
```

If `.env` is missing or incomplete, guide the user to set it up. The minimum required vars are:
- `APP_BASE_URL` — the app URL to test (default: `https://app-qa.ruh.ai`)
- `ANTHROPIC_API_KEY` — for AI-powered test generation, RCA, and bug reports
- `APP_LOGIN_EMAIL` / `APP_LOGIN_PASSWORD` — for authenticated testing

Optional but recommended:
- `LINEAR_API_KEY` / `LINEAR_TEAM_ID` — for pushing bugs to Linear
- `SLACK_BOT_TOKEN` / `SLACK_APPROVAL_CHANNEL` — for approval workflow
- `JIRA_BASE_URL` / `JIRA_EMAIL` / `JIRA_API_TOKEN` — for Jira sync

### Step 2: Choose Input Source

Ask the user how they want to feed test cases (unless already clear from their request):

1. **From a file** — CSV, Excel, JSON, or YAML with test cases
2. **From a user story** — AI generates test cases from a story description
3. **From Jira** — Sync stories/tasks from a Jira project
4. **From Linear** — Sync issues from a Linear team
5. **Exploratory** — Crawl the app and auto-discover test cases
6. **Existing DB** — Run tests already stored from previous runs

### Step 3: Execute the Pipeline

Run the appropriate command based on the input source:

```bash
cd "/sessions/sweet-laughing-turing/mnt/Autonomous QA Intelligence Agent"

# The orchestrator handles all 10 steps automatically:
# 1. Ingest → 2. Plan → 3. Execute → 4. API Validation →
# 5. RCA → 6. Self-Healing → 7. Risk Prediction →
# 8. Bug Generation → 9. Approval Workflow → 10. Ticket Comments

python main.py --file <path>       # from file
python main.py --story "<story>"   # from user story
python main.py --jira              # from Jira
python main.py --linear            # from Linear
python main.py --explore           # exploratory crawl
python main.py                     # existing DB tests
```

The pipeline will print progress for each step. Monitor the output and report the final summary to the user.

### Step 4: Present Results

After the pipeline completes, read the output summary and present it to the user:
- Total tests run, passed, failed, flaky
- API validation results
- Bugs generated and their approval status
- Risk scores per module
- Any self-healing actions taken

If the user wants to see the dashboard:
```bash
python main.py --serve --port 8765
```

---

## Mode 2: Individual Operations

The user may want to run just one part of the pipeline. Here's how to handle each:

### Ingest Test Cases

When the user provides a file or asks to "import tests", "load test cases", "ingest from CSV":

```bash
python main.py --ingest-only <file_path>
```

Supported formats: CSV, Excel (.xlsx), JSON, YAML. The parser auto-detects column names using aliases (e.g., "test_name", "name", "title" all map to the test name field).

### Generate Tests from Story

When the user provides a user story or acceptance criteria:

```bash
python main.py --story "As a user, I want to..."
```

The AI generates 5-8 test cases covering happy paths, edge cases, and negative scenarios. Each test case includes name, description, steps, expected result, module, priority, and tags.

### Exploratory Testing

When the user says "explore the app", "crawl and generate tests", "discover test cases":

```bash
python main.py --explore
python main.py --explore --url https://custom-url.com
```

This crawls the app (with authentication if credentials are in `.env`), extracts interactive elements from every page, takes screenshots, and uses AI to generate test cases based on what it finds.

For a more detailed crawl with authentication:
```bash
cd "/sessions/sweet-laughing-turing/mnt/Autonomous QA Intelligence Agent"
python core/crawl_app.py
```

### Run Tests Only

When the user says "run existing tests", "execute tests", "rerun":

```bash
python main.py --run-only
python main.py --run-only --module Auth
```

### API Validation

The pipeline includes API validation automatically, but you can also trigger it programmatically:

```python
cd "/sessions/sweet-laughing-turing/mnt/Autonomous QA Intelligence Agent"
python -c "
from core.api_validator import APIValidator, DEFAULT_ENDPOINTS
validator = APIValidator()
results = validator.run_suite(DEFAULT_ENDPOINTS)
print(validator.get_summary())
"
```

### Process Pending Bugs

When the user asks about bug approval status:

```bash
python main.py --bugs-only
```

---

## Mode 3: Hybrid Operations (Python + Native Tools)

For some tasks, combining the Python codebase with Claude's native MCP tools gives the best results.

### Sync from Jira via MCP (more flexible than CLI)

Use the Jira MCP to fetch tickets, then feed them into the agent's AI test generator:

1. **Fetch tickets** using Jira MCP:
   ```
   Atlassian:searchJiraIssuesUsingJql
     cloudId: fdaf78a6-b61c-48d7-a680-35d39c4cc9c6
     jql: project = SDR AND status = "IN QA" ORDER BY updated DESC
   ```

2. **For each ticket**, extract the acceptance criteria and description

3. **Generate tests** using the agent's AI:
   ```bash
   python main.py --story "<ticket summary + acceptance criteria>"
   ```

4. **Run the pipeline** on the generated tests:
   ```bash
   python main.py --run-only
   ```

### Notify via Slack MCP

After a pipeline run, use the Slack MCP for richer notifications:

```
Slack:slack_send_message
  channel_id: <qa-alerts channel>
  message: "QA Pipeline Complete — X passed, Y failed. See dashboard for details."
```

### Bug Filing via Jira MCP

For bugs that need more context than what the auto-generator provides, combine the agent's bug data with the Jira MCP:

1. Read pending bugs from the DB:
   ```bash
   python -c "
   from core.database import get_pending_bugs
   for b in get_pending_bugs():
       print(f'{b[\"priority\"]} | {b[\"title\"][:60]}')
   "
   ```

2. Create the bug in Jira using the MCP for better formatting:
   ```
   Atlassian:createJiraIssue
     cloudId: fdaf78a6-b61c-48d7-a680-35d39c4cc9c6
     projectKey: SDR
     issueTypeName: Bug
     summary: <bug title>
     description: <bug description with RCA>
   ```

---

## Mode 4: Dashboard

The agent includes a live dashboard for visualizing results.

### Start the Dashboard

```bash
cd "/sessions/sweet-laughing-turing/mnt/Autonomous QA Intelligence Agent"
python main.py --serve --port 8765
```

This starts a WebSocket-backed server at `http://localhost:8765` with:
- Test execution results (pass/fail/flaky trends)
- API validation status
- Risk scores per module (heatmap)
- Bug tracking (pending/approved/pushed)
- Self-healing log

### Run Pipeline + Auto-Open Dashboard

```bash
python main.py --file tests.csv --open
```

---

## Configuration Reference

All configuration is in `.env` (see `.env.example` for the template). Key settings:

| Variable | Purpose | Default |
|----------|---------|---------|
| `APP_BASE_URL` | Target app URL | `https://app-qa.ruh.ai` |
| `APP_LOGIN_EMAIL` | Auto-login email | — |
| `APP_LOGIN_PASSWORD` | Auto-login password | — |
| `ANTHROPIC_API_KEY` | Claude API for AI features | — |
| `AI_MODEL` | AI model to use | `claude-sonnet-4-6` |
| `HEADLESS` | Run browsers headless | `false` |
| `JIRA_BASE_URL` | Jira instance URL | — |
| `JIRA_PROJECT_KEY` | Default Jira project | `QA` |
| `LINEAR_API_KEY` | Linear API key | — |
| `LINEAR_TEAM_ID` | Linear team for bugs | — |
| `SLACK_BOT_TOKEN` | Slack bot token | — |
| `SLACK_APPROVAL_CHANNEL` | Slack channel for approvals | `#qa-alerts` |
| `DB_PATH` | SQLite database path | `data/qa_agent.db` |

### Workflow Flags (in `core/config.py`)

These control pipeline behavior and can be modified in the `AgentConfig` class:

- `require_human_approval` (default: `True`) — require Slack approval before pushing bugs
- `auto_push_low_priority_bugs` (default: `False`) — auto-push P2/P3 bugs without approval
- `enable_self_healing` (default: `True`) — auto-fix broken CSS selectors
- `dedup_threshold` (default: `0.85`) — similarity threshold for test case deduplication

---

## Architecture Overview

For deeper understanding of the codebase, read the reference file:
```
ruh-qa-agent/references/architecture.md
```

The 10-step pipeline:
1. **Ingest** — Parse files, generate from stories, sync from Jira/Linear
2. **Plan** — Sort by priority, filter by module
3. **Execute** — Cross-browser Playwright runs with AI step interpretation
4. **API Validation** — Status, schema, response time checks
5. **RCA** — Pattern matching + AI root cause analysis
6. **Self-Healing** — Detect and fix broken selectors
7. **Risk Prediction** — Module-level risk scoring (0.0–1.0)
8. **Bug Generation** — AI-generated structured bug reports
9. **Approval** — Slack interactive buttons → Linear push
10. **Ticket Comments** — Post results back to source tickets

---

## Troubleshooting

### "No AI provider available"
Set `ANTHROPIC_API_KEY` in `.env`, or install the Claude CLI (`claude`) for API-key-free AI calls.

### "Playwright not installed"
```bash
pip install playwright && python -m playwright install chromium
```
The agent gracefully falls back to simulated test results if Playwright isn't installed.

### "No test cases found"
Either ingest from a file (`--file`), generate from a story (`--story`), or run exploratory mode (`--explore`) to populate the database.

### Database issues
The SQLite DB is at `data/qa_agent.db`. To reset:
```bash
rm data/qa_agent.db
python -c "from core.database import init_db; init_db()"
```
