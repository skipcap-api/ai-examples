# LangChain + SkipCap

Two thin patterns for wiring SkipCap into LangChain agents:

1. **Direct Python SDK (`AsyncSkipCap` `v0.1.1`)** — typed Pydantic `StructuredTool`s for Turnstile, reCAPTCHA v2, reCAPTCHA v3, Grid (`instructions` required), and 3-outcome reporting.
2. **Persistent MCP session (`skipcap-mcp@0.1.3`)** — run `npx -y skipcap-mcp@0.1.3` inside an open `MultiServerMCPClient.session("skipcap")` via `langchain-mcp-adapters` (`load_mcp_tools`) for all 6 SkipCap types (including Normal Image and Text).

## Install

```sh
pip install skipcap langchain-core langchain-mcp-adapters pydantic
```

Requires Python 3.11+ (and Node.js 18+ if using the `MultiServerMCPClient` option).

## Configure

```sh
export SKIPCAP_API_KEY="YOUR_API_KEY"
```

## Usage

Inspect the registered Pydantic tools and verify the persistent MCP session:

```sh
python skipcap_tools.py
```

Attach the direct SDK tools to any LangChain tool-calling agent (passing optional `TaskProxy` from trusted host code):

```python
import asyncio
from skipcap import AsyncSkipCap, TaskProxy
from skipcap_tools import build_skipcap_tools


async def main() -> None:
    async with AsyncSkipCap() as client:
        # Optional: configure TaskProxy in host code for Turnstile and reCAPTCHA v2.
        # task_proxy = TaskProxy(type="http", host="proxy.example.com", port=8080)
        tools = build_skipcap_tools(client)
        print([tool.name for tool in tools])
        # Pass `tools` to your LangChain agent or bind_tools(tools).


if __name__ == "__main__":
    asyncio.run(main())
```

Or run your agent inside a **persistent** `skipcap-mcp` session so task counters, `SKIPCAP_MAX_TASKS`, and duplicate-solve safeguards persist across sequential tool calls (do not use one-shot `get_tools()`):

```python
import asyncio
from skipcap_tools import skipcap_mcp_tools


async def main() -> None:
    async with skipcap_mcp_tools(max_tasks=25) as mcp_tools:
        print([tool.name for tool in mcp_tools])
        # Run your LangChain agent inside this `async with` block.


if __name__ == "__main__":
    asyncio.run(main())
```

## Contract & security safeguards built in

- **Persistent MCP lifecycle:** `skipcap_mcp_tools(...)` keeps a single `skipcap-mcp@0.1.3` stdio session open for the agent run via `mcp_client.session("skipcap")` + `load_mcp_tools(session)`.
- **Minimal subprocess env allowlist:** the MCP child process receives only essential OS runtime variables (`PATH`, `HOME`, temp dirs) plus `SKIPCAP_API_KEY`, `SKIPCAP_MAX_TASKS`, `SKIPCAP_WAIT_SECONDS`, and optional `SKIPCAP_BASE_URL` — never unrelated host secrets.
- **No local file reads from tool arguments:** `GridInput` accepts validated base64-encoded PNG/JPEG/GIF/WebP data prepared by the host application (up to 5 MiB) and requires a non-empty `instructions` string (1–140 characters). In the persistent MCP wrapper (`skipcap_mcp_tools`), `allow_local_file_paths=False` (default) also strips and rejects `image_path` on `skipcap_solve`, keeping arbitrary disk paths out of model-callable arguments.
- **Host-side `TaskProxy`:** structured proxy credentials stay in host application configuration (`build_skipcap_tools(client, task_proxy=...)`) and apply to Turnstile and reCAPTCHA v2 tasks — keeping proxy credentials out of model prompts and tool arguments.
- **Turnstile `user_agent` & `page_data`:** `skipcap_solve_turnstile` surfaces `solution.user_agent` when present and supports `page_data` (`chlPageData`) for full-page Cloudflare challenges.
- **3-outcome reporting:** `skipcap_report_outcome` enforces `"accepted"` -> `"good"`, `"rejected"` -> `"bad"`, and `"unknown"` -> skip reporting.

## References

- SkipCap Python SDK: https://github.com/skipcap-api/skipcap-python
- MCP server guide: https://skipcap.io/en/docs/mcp
