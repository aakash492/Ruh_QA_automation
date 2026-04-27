"""
ai_client.py — Autonomous QA Intelligence Agent
Unified AI client: uses Claude CLI (claude command line) for all AI calls.
Falls back to Anthropic/OpenAI API if CLI is not available.
"""

import subprocess
import shutil

from config import config


def call_ai(prompt: str, system_prompt: str = None) -> str:
    """
    Call AI using Claude CLI first, falling back to API if CLI unavailable.
    Returns the AI response text.
    """
    # Try Claude CLI first
    cli_path = shutil.which("claude")
    if cli_path:
        return _call_claude_cli(prompt, system_prompt)

    # Fallback to API
    if config.ai.api_key:
        if config.ai.provider == "anthropic":
            return _call_anthropic_api(prompt, system_prompt)
        elif config.ai.provider == "openai":
            return _call_openai_api(prompt, system_prompt)

    raise RuntimeError("No AI provider available. Install Claude CLI or set an API key in .env")


def _call_claude_cli(prompt: str, system_prompt: str = None) -> str:
    """Call Claude via the claude CLI command."""
    full_prompt = prompt
    if system_prompt:
        full_prompt = f"{system_prompt}\n\n{prompt}"

    # Remove ANTHROPIC_API_KEY from env so claude CLI uses its own auth
    import os
    env = os.environ.copy()
    env.pop("ANTHROPIC_API_KEY", None)

    result = subprocess.run(
        ["claude", "--print", "-p", full_prompt],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )

    if result.returncode != 0:
        error = result.stderr.strip() or "Claude CLI returned non-zero exit code"
        raise RuntimeError(f"Claude CLI error: {error}")

    return result.stdout.strip()


def _call_anthropic_api(prompt: str, system_prompt: str = None) -> str:
    """Call Anthropic API directly."""
    import anthropic
    client = anthropic.Anthropic(api_key=config.ai.api_key)
    kwargs = {
        "model": config.ai.model,
        "max_tokens": config.ai.max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system_prompt:
        kwargs["system"] = system_prompt
    msg = client.messages.create(**kwargs)
    return msg.content[0].text


def _call_openai_api(prompt: str, system_prompt: str = None) -> str:
    """Call OpenAI API directly."""
    import openai
    client = openai.OpenAI(api_key=config.ai.api_key)
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})
    resp = client.chat.completions.create(
        model=config.ai.model or "gpt-4o",
        messages=messages,
        max_tokens=config.ai.max_tokens,
    )
    return resp.choices[0].message.content
