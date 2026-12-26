# SkipCap AI & Browser Automation Examples

Thin, runnable examples integrating [SkipCap](https://skipcap.io) (`skipcap-mcp@0.1.3` and the official `skipcap` Python SDK `v0.1.1`) into five popular AI agent and web scraping frameworks.

## Examples matrix

| Framework | Folder | Integration | Direct SDK tools | MCP tools (`skipcap-mcp@0.1.3`) | Key files |
|---|---|---|---|---|---|
| **Playwright MCP** | [`playwright-mcp/`](./playwright-mcp/) | `skipcap-mcp@0.1.3` + `@playwright/mcp@0.0.88` | — | All 6 SkipCap types (`image`, `text`, `grid`, `recaptcha_v2`, `recaptcha_v3`, `turnstile`) via stdio MCP | `mcp-config.json`, `claude-code-setup.sh` |
| **Browser Use** | [`browser-use/`](./browser-use/) | `skipcap` Python SDK (`AsyncSkipCap`) | Turnstile, Cloudflare Challenge Page, reCAPTCHA v2 | — | `solve_with_skipcap.py` |
| **LangChain** | [`langchain/`](./langchain/) | `AsyncSkipCap` `StructuredTool`s + persistent `MultiServerMCPClient` session | Turnstile, reCAPTCHA v2, reCAPTCHA v3, Grid (`instructions` required, base64 input) | All 6 SkipCap types (including Normal Image & Text) inside a persistent stdio MCP session | `skipcap_tools.py` |
| **OpenAI Agents SDK** | [`openai-agents/`](./openai-agents/) | `agents.mcp.MCPServerStdio` + `skipcap-mcp@0.1.3` | — | All 6 SkipCap types (`image`, `text`, `grid`, `recaptcha_v2`, `recaptcha_v3`, `turnstile`) via stdio MCP | `agent_with_skipcap.py` |
| **Crawl4AI** | [`crawl4ai/`](./crawl4ai/) | `AsyncWebCrawler` Playwright hook + `AsyncSkipCap` | Turnstile, reCAPTCHA v2 (strict form scoping, opt-in submit, fail-closed reporting) | — | `crawl_with_skipcap.py` |

## Prerequisites

1. Create an API key in the [SkipCap dashboard](https://skipcap.io/en/dashboard).
2. Export `SKIPCAP_API_KEY` in your shell — never hardcode it in source files or pass it in agent prompts or tool arguments:

```sh
export SKIPCAP_API_KEY="YOUR_API_KEY"
```

Optional environment variables supported by `skipcap-mcp@0.1.3`:

| Variable | Default | Purpose |
|---|---|---|
| `SKIPCAP_MAX_TASKS` | `100` | Maximum tasks one MCP process may create (`25` recommended for interactive runs; `0` disables the cap) |
| `SKIPCAP_WAIT_SECONDS` | `45` | Per-call wait window in seconds (`10` to `280`; `45` fits 60 s MCP client timeouts) |
| `SKIPCAP_BASE_URL` | `https://api.skipcap.io` | API base URL override (HTTPS required except localhost) |

## Shared conventions across all examples

- **Pinned MCP package & minimal subprocess env:** examples pin `npx -y skipcap-mcp@0.1.3` and forward only a minimal OS allowlist (`PATH`, `HOME`, temp dirs) plus SkipCap variables to stdio child processes — never unrelated host secrets.
- **Persistent MCP sessions:** keep a single `skipcap-mcp` stdio session open across an agent run so session task counters, `SKIPCAP_MAX_TASKS`, and duplicate-solve safeguards persist.
- **3-outcome reporting (`/api/report`):** call `report(task_id, "good")` only after confirming the target site accepted the answer, `"bad"` only after confirming the site rejected the CAPTCHA answer, and **skip reporting** on `"unknown"` outcomes or unrelated form/network failures.
- **Strict form scoping:** inject tokens strictly into the widget's enclosing `<form>` (abort if missing or ambiguous — never fall back to `document`) and avoid double-submitting.
- **Turnstile `user_agent`:** apply `solution.user_agent` when the API returns one, and pass `page_data` (`chlPageData`) for full-page Cloudflare challenges.
- **Structured host-side proxies:** configure `TaskProxy` (`type`, `host`, `port`, optional paired `login` + `password`) in trusted host code for `recaptcha_v2` and `turnstile` tasks — never pass proxy credentials or API keys inside model prompts or tool arguments.
- **Grid tasks:** always provide a non-empty `instructions` string (up to 140 characters) and pass pre-encoded image data from the host application rather than arbitrary local file paths.
- **Placeholder URLs:** `https://example.com/protected-form` in runnable scripts is a placeholder that does not serve a live CAPTCHA; supply your own authorized target URL via `TARGET_URL` to test end-to-end.

## Documentation

- MCP Server guide: https://skipcap.io/en/docs/mcp
- Getting started: https://skipcap.io/en/docs/getting-started
- Agent index: https://skipcap.io/llms.txt
- Official Agent Skills: https://github.com/skipcap-api/skipcap-skills

## License

MIT — Copyright (c) 2026 SkipCap (`support@skipcap.io`).
