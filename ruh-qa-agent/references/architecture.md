# QA Agent Architecture Reference

## Table of Contents
1. [File Structure](#file-structure)
2. [Pipeline Flow](#pipeline-flow)
3. [Module Details](#module-details)
4. [Database Schema](#database-schema)
5. [AI Prompts](#ai-prompts)
6. [Integration Points](#integration-points)

---

## File Structure

```
Autonomous QA Intelligence Agent/
├── main.py                    # CLI entry point (argparse)
├── server.py                  # Live dashboard WebSocket server
├── .env                       # Environment variables
├── .env.example               # Template for .env
├── requirements.txt           # Python dependencies
├── core/
│   ├── config.py              # AgentConfig dataclass (all settings)
│   ├── database.py            # SQLite init + CRUD for all tables
│   ├── ai_client.py           # Unified AI: Claude CLI → Anthropic API → OpenAI API
│   ├── test_ingestion.py      # FileParser, AITestGenerator, JiraSync, LinearSync, TestDeduplicator
│   ├── test_runner.py         # PlaywrightTestRunner (cross-browser, AI step interpretation)
│   ├── api_validator.py       # APIValidator (status, schema, response time)
│   ├── intelligence_layer.py  # RCAEngine, SelfHealingEngine, RiskPredictor
│   ├── bug_generator.py       # BugGenerator + ApprovalWorkflow
│   ├── orchestrator.py        # OrchestratorAgent (full 10-step pipeline)
│   ├── exploratory_engine.py  # Autonomous app crawler + AI test generator
│   ├── script_generator.py    # Playwright pytest script generator
│   ├── ticket_commenter.py    # Posts results back to Jira/Linear tickets
│   ├── crawl_app.py           # Standalone full-app crawl script
│   ├── test_signin.py         # 8-test sign-in E2E suite
│   └── test_signup.py         # 10-test sign-up E2E suite
├── integrations/
│   ├── slack_integration.py   # SlackNotifier (Block Kit messages + interactive buttons)
│   ├── linear_integration.py  # LinearIntegration (GraphQL issue creation + comments)
│   └── jira_integration.py    # JiraIntegration (REST API v3)
├── dashboard/
│   └── index.html             # Dark-theme SPA dashboard
├── data/
│   ├── qa_agent.db            # SQLite database
│   ├── screenshots/           # Test failure screenshots
│   ├── videos/                # Test execution videos
│   └── explore/               # Exploratory crawl screenshots + data
└── tests/
    └── sample_tests.csv       # 12 sample test cases
```

---

## Pipeline Flow

```
[Input Source] → Ingest → Plan → Execute → API Validate →
    RCA → Self-Heal → Risk Predict → Bug Generate →
    Approval → Ticket Comments → [Dashboard]
```

### Step 1: Ingest
- **File**: CSV/Excel/JSON/YAML parsed by `FileParser` with flexible column aliases
- **Story**: AI generates 5-8 test cases via `AITestGenerator`
- **Jira**: `JiraSync` pulls stories/tasks via REST API, converts to test cases
- **Linear**: `LinearSync` pulls issues via GraphQL, filters QA-state tickets
- **Explore**: `ExploratoryEngine` crawls the app, extracts elements, AI generates tests
- All inputs pass through `TestDeduplicator` before storage

### Step 2: Plan
- Sort by priority (P0 → P3)
- Filter by module/priority if specified
- Display top planned tests

### Step 3: Execute
- `PlaywrightTestRunner` runs each test across configured browsers (chromium, firefox, webkit)
- 3-tier step interpretation:
  1. **Direct pattern matching** — navigate, click, fill, assert, scroll, wait
  2. **Text-based element finding** — find buttons/links by visible text
  3. **AI-generated commands** — Claude generates Playwright code from page context
- Auto-login via APP_LOGIN_EMAIL/PASSWORD
- Per-step screenshots and video recording
- Falls back to simulated results if Playwright not installed

### Step 4: API Validation
- `APIValidator` checks 7 default endpoints (health, users, products, orders, auth, cart, search)
- Validates: status code, response schema, response time (<2000ms)
- Custom endpoints can be added to `DEFAULT_ENDPOINTS` list

### Step 5: Root Cause Analysis
- `RCAEngine` matches 11 known error patterns (timeout, selector not found, auth errors, etc.)
- If AI key is available, enriches with Claude-generated RCA (1-2 sentence diagnosis + fix)

### Step 6: Self-Healing
- `SelfHealingEngine` detects selector failures via regex patterns
- Suggests healed selectors: `#id` → `.class`, `[data-testid]`, `button:has-text()`
- Logs healing events with confidence scores

### Step 7: Risk Prediction
- `RiskPredictor` computes per-module risk score (0.0–1.0)
- Factors: failure rate (50%), healing events in 7 days (30%), open bugs (20%)
- Levels: HIGH (≥0.6), MEDIUM (≥0.3), LOW (<0.3)

### Step 8: Bug Generation
- `BugGenerator` creates structured bug reports from failed runs + RCA
- AI generates: title, steps to reproduce, expected/actual results
- Priority escalation: P2 → P1 if RCA mentions payment/auth/crash/security
- Sends Slack notification for each new bug

### Step 9: Approval Workflow
- `ApprovalWorkflow` sends interactive Slack messages (Approve/Reject/View buttons)
- If `auto_push_low_priority_bugs=True`, P2/P3 bugs push directly to Linear
- Approved bugs create Linear issues via GraphQL

### Step 10: Ticket Comments
- `ticket_commenter` posts formatted test results back to source Jira/Linear tickets
- Includes pass rate, failed test details, and overall verdict

---

## Database Schema

### test_cases
Core test case repository. Fields: id, name, description, steps (JSON), expected, module, priority, tags (JSON), source, source_ref, status, timestamps.

### test_runs
Execution results. Fields: id, run_batch, test_case_id, browser, status (passed/failed/flaky/skipped), duration_ms, error_msg, screenshot, video, timestamps.

### bugs
Auto-generated bug reports. Fields: id, title, description, steps_to_reproduce, expected, actual, module, priority, rca, source_test, source_run, status (pending_approval/pushed_to_linear/rejected), external_id, external_url, timestamps.

### healing_log
Self-healing events. Fields: id, test_case_id, old_selector, new_selector, healed_at, confidence.

### risk_scores
Module risk snapshots. Fields: id, module, score (0.0–1.0), factors (JSON), computed_at.

### stories
Synced stories from Jira/Linear. Fields: id, title, description, source, source_ref, source_url, module, priority, status, labels (JSON), issue_type, tests_count, timestamps.

### test_scripts
Generated Playwright scripts. Fields: id, story_id, test_case_id, name, language, script, framework, status, timestamps.

---

## AI Prompts

The agent uses AI in five places:

1. **Test Generation** (`test_ingestion.py`) — "You are an expert QA engineer. Generate comprehensive test cases covering happy paths, edge cases, and negative scenarios."

2. **Step Execution** (`test_runner.py`) — "You are controlling a browser with Playwright. Reply with EXACTLY ONE Playwright Python command."

3. **Root Cause Analysis** (`intelligence_layer.py`) — "Provide a concise root cause and recommended fix."

4. **Bug Reports** (`bug_generator.py`) — "Write STEPS TO REPRODUCE, EXPECTED RESULT, ACTUAL RESULT."

5. **Script Generation** (`script_generator.py`) — "Write a Playwright Python test script using pytest."

All AI calls go through `ai_client.py` which tries: Claude CLI → Anthropic API → OpenAI API, with graceful fallback to mock responses.

---

## Integration Points

### Jira (REST API v3)
- Sync stories/tasks from a project
- Post test result comments on tickets
- Uses HTTPBasicAuth with email + API token

### Linear (GraphQL)
- Create bug issues with priority mapping (P0→1, P1→2, P2→3, P3→4)
- Add comments to existing issues
- Sync issues from QA-state workflows

### Slack (Block Kit)
- Run summary notifications to #engineering
- Bug approval requests with interactive buttons to #qa-alerts
- Risk alerts for high-risk modules
- Handles button callbacks (approve → push to Linear, reject → archive)

### Dashboard (WebSocket)
- `server.py` serves the SPA at localhost:8765
- Real-time data via WebSocket from SQLite
- Shows: test results, API health, risk heatmap, bug tracker, healing log
