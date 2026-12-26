# OpenAI Agents SDK + SkipCap MCP

Attach `skipcap-mcp@0.1.3` to an OpenAI Agents SDK `Agent` using `agents.mcp.MCPServerStdio`. The agent discovers all five SkipCap tools (`skipcap_solve`, `skipcap_get_result`, `skipcap_report`, `skipcap_balance`, `skipcap_list_types`) and enforces session task limits via environment variables.

## Install

```sh
pip install openai-agents
```

Requires Python 3.11+ and Node.js 18+ (for `npx -y skipcap-mcp@0.1.3`).

## Configure

```sh
export OPENAI_API_KEY="YOUR_OPENAI_API_KEY"
export SKIPCAP_API_KEY="YOUR_SKIPCAP_API_KEY"
export SKIPCAP_MAX_TASKS="25"
```

## Run

```sh
python agent_with_skipcap.py
```

`SKIPCAP_API_KEY` is required for solving tasks and checking balance (`skipcap_balance`), while read-only tool schema and type inspection (`skipcap_list_types`) is available via MCP without spending SkipCap balance. By default, this script requires `SKIPCAP_API_KEY` and runs a read-only discovery prompt (`skipcap_list_types` and `skipcap_balance`) that creates no paid SkipCap task (note that your configured chat model provider may still bill for the agent turn). Pass a custom prompt via `AGENT_PROMPT` to run a live solve workflow.

## Security & operational notes

- **Minimal subprocess env allowlist:** `build_skipcap_env()` forwards only essential OS variables (`PATH`, `HOME`, temp dirs) plus `SKIPCAP_API_KEY`, `SKIPCAP_MAX_TASKS`, `SKIPCAP_WAIT_SECONDS`, and optional `SKIPCAP_BASE_URL` to the `skipcap-mcp@0.1.3` child process — `OPENAI_API_KEY` and unrelated host secrets are never passed to the subprocess.
- **No sensitive trace capture:** `Runner.run(...)` uses `RunConfig(trace_include_sensitive_data=False)` so solved tokens and tool payloads are excluded from agent traces. Keep in mind that tool outputs are still returned to the model driving the agent.
- **No secrets in prompts or tool arguments:** keep `SKIPCAP_API_KEY` and any proxy credentials out of agent prompts and tool arguments.
- **Browser pairing & version pinning:** pair `skipcap_server` with a browser `MCPServerStdio` (such as `@playwright/mcp@0.0.88`) inside `mcp_servers=[...]` for full browser automation.
- **Timeout alignment:** keep `SKIPCAP_WAIT_SECONDS` at `45` (default) and `client_session_timeout_seconds` above it (for example, `60`) so `skipcap_solve` can return `status: "processing"` cleanly before the client times out.

## References

- MCP server guide: https://skipcap.io/en/docs/mcp
- SkipCap MCP repository: https://github.com/skipcap-api/skipcap-mcp
