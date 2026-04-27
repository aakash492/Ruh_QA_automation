"""
config.py — Autonomous QA Intelligence Agent
Central configuration for all agent modules.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Load .env from project root
load_dotenv(Path(__file__).parent.parent / ".env")


@dataclass
class JiraConfig:
    base_url: str = os.getenv("JIRA_BASE_URL", "https://your-org.atlassian.net")
    email: str = os.getenv("JIRA_EMAIL", "")
    api_token: str = os.getenv("JIRA_API_TOKEN", "")
    project_key: str = os.getenv("JIRA_PROJECT_KEY", "QA")
    bug_issue_type: str = "Bug"


@dataclass
class LinearConfig:
    api_key: str = os.getenv("LINEAR_API_KEY", "")
    team_id: str = os.getenv("LINEAR_TEAM_ID", "")
    project_id: str = os.getenv("LINEAR_PROJECT_ID", "")


@dataclass
class SlackConfig:
    bot_token: str = os.getenv("SLACK_BOT_TOKEN", "")
    approval_channel: str = os.getenv("SLACK_APPROVAL_CHANNEL", "#qa-alerts")
    notification_channel: str = os.getenv("SLACK_NOTIFICATION_CHANNEL", "#engineering")


@dataclass
class AIConfig:
    provider: str = os.getenv("AI_PROVIDER", "anthropic")  # anthropic | openai
    model: str = os.getenv("AI_MODEL", "claude-sonnet-4-6")
    api_key: str = os.getenv("ANTHROPIC_API_KEY", os.getenv("OPENAI_API_KEY", ""))
    max_tokens: int = 4096
    temperature: float = 0.2


@dataclass
class TestRunnerConfig:
    browsers: list = field(default_factory=lambda: ["chromium", "firefox", "webkit"])
    base_url: str = os.getenv("APP_BASE_URL", "https://app-qa.ruh.ai")
    headless: bool = os.getenv("HEADLESS", "false").lower() in ("true", "1", "yes")
    timeout_ms: int = 30_000
    screenshot_on_failure: bool = True
    video_on_failure: bool = False
    parallel_workers: int = 4
    retry_count: int = 2


@dataclass
class DatabaseConfig:
    path: str = os.getenv(
        "DB_PATH",
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "qa_agent.db")
    )


@dataclass
class AgentConfig:
    jira: JiraConfig = field(default_factory=JiraConfig)
    linear: LinearConfig = field(default_factory=LinearConfig)
    slack: SlackConfig = field(default_factory=SlackConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    runner: TestRunnerConfig = field(default_factory=TestRunnerConfig)
    db: DatabaseConfig = field(default_factory=DatabaseConfig)

    # Workflow flags
    auto_generate_bugs: bool = True
    require_human_approval: bool = True
    auto_push_low_priority_bugs: bool = False  # auto-push P2/P3 without approval
    enable_self_healing: bool = True
    enable_visual_regression: bool = True
    enable_performance_testing: bool = False
    dedup_threshold: float = 0.85  # cosine similarity threshold for dedup


# Singleton
config = AgentConfig()
