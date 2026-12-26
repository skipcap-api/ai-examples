"""Attach skipcap-mcp@0.1.3 to an OpenAI Agents SDK Agent over stdio."""

from __future__ import annotations

import asyncio
import os

from agents import Agent, RunConfig, Runner
from agents.mcp import MCPServerStdio

SKIPCAP_MCP_PACKAGE = "skipcap-mcp@0.1.3"

# Minimal OS allowlist so npx/Node.js can run without inheriting OPENAI_API_KEY or other host secrets.
SAFE_SUBPROCESS_ENV_KEYS: tuple[str, ...] = (
    "PATH",
    "HOME",
    "USERPROFILE",
    "SYSTEMROOT",
    "APPDATA",
    "LOCALAPPDATA",
    "TMPDIR",
    "TEMP",
    "TMP",
)

AGENT_INSTRUCTIONS = """
You can solve CAPTCHAs with the SkipCap MCP tools.
Follow these rules strictly:
1. Call skipcap_list_types if you are unsure whether a CAPTCHA type is supported.
2. Call skipcap_solve once per CAPTCHA. If it returns status "processing" with a task_id,
   wait using skipcap_get_result with that task_id instead of calling skipcap_solve again.
3. For grid tasks, always pass a non-empty instructions string (up to 140 characters).
4. Never request, emit, or place API keys or proxy credentials inside prompts or tool
   arguments. Structured proxies (type, host, port, optional paired login and password)
   apply to recaptcha_v2 and turnstile tasks when configured by the host workflow.
5. For Turnstile, pass page_data (chlPageData) on full-page Cloudflare challenges and apply
   the returned user_agent whenever present.
6. Call skipcap_report with "good" or "bad" ONLY after confirming whether the target site
   accepted or rejected the CAPTCHA answer. Skip reporting when the outcome is unknown or
   failed due to an unrelated error.
""".strip()


def build_skipcap_env() -> dict[str, str]:
    """Build a minimal environment allowlist for the skipcap-mcp child process."""
    api_key = os.environ.get("SKIPCAP_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("Set SKIPCAP_API_KEY before running this example.")

    env: dict[str, str] = {
        key: os.environ[key]
        for key in SAFE_SUBPROCESS_ENV_KEYS
        if key in os.environ
    }
    env["SKIPCAP_API_KEY"] = api_key
    env["SKIPCAP_MAX_TASKS"] = os.environ.get("SKIPCAP_MAX_TASKS", "25")
    env["SKIPCAP_WAIT_SECONDS"] = os.environ.get("SKIPCAP_WAIT_SECONDS", "45")
    base_url = os.environ.get("SKIPCAP_BASE_URL", "").strip()
    if base_url:
        env["SKIPCAP_BASE_URL"] = base_url
    return env


async def main() -> None:
    prompt = os.environ.get(
        "AGENT_PROMPT",
        "List the CAPTCHA types supported by SkipCap and check my current balance and session limits.",
    )

    async with MCPServerStdio(
        name="SkipCap",
        params={
            "command": "npx",
            "args": ["-y", SKIPCAP_MCP_PACKAGE],
            "env": build_skipcap_env(),
        },
        client_session_timeout_seconds=60,
    ) as skipcap_server:
        agent = Agent(
            name="SkipCap Assistant",
            instructions=AGENT_INSTRUCTIONS,
            mcp_servers=[skipcap_server],
        )
        # Disable sensitive trace recording so solved tokens and tool payloads stay out of traces.
        result = await Runner.run(
            agent,
            prompt,
            run_config=RunConfig(trace_include_sensitive_data=False),
        )
        print(result.final_output)


if __name__ == "__main__":
    asyncio.run(main())
