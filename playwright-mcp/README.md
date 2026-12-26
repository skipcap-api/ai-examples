# Playwright MCP + SkipCap MCP

Run `@playwright/mcp` alongside `skipcap-mcp@0.1.3` over stdio so your coding or browser agent can inspect pages in Playwright, solve CAPTCHAs with SkipCap, inject tokens strictly inside the widget's form, and report confirmed outcomes.

## Requirements

- Node.js 18 or newer (`npx` available on `PATH`; Node.js 20+ recommended for `@playwright/mcp`)
- A SkipCap API key exported in `SKIPCAP_API_KEY`

Verify the pinned `skipcap-mcp@0.1.3` starts cleanly without exposing your API key:

```sh
env -u SKIPCAP_API_KEY npx -y skipcap-mcp@0.1.3 --version
```

## Option 1: Claude Code setup

Keep `--env` **before** `--transport stdio --scope user` so the CLI does not parse the server name as an environment variable:

```sh
claude mcp add --env SKIPCAP_API_KEY=YOUR_API_KEY --transport stdio --scope user skipcap -- npx -y skipcap-mcp@0.1.3
claude mcp add --transport stdio --scope user playwright -- npx -y @playwright/mcp@0.0.88
```

> **Version pinning:** Both `skipcap-mcp@0.1.3` and `@playwright/mcp@0.0.88` are pinned to verified releases. Override `PLAYWRIGHT_MCP_PACKAGE` if you intentionally upgrade Playwright MCP.

Or run the bundled script after exporting `SKIPCAP_API_KEY` (also sets `SKIPCAP_MAX_TASKS=25` and `SKIPCAP_WAIT_SECONDS=45`):

```sh
export SKIPCAP_API_KEY="YOUR_API_KEY"
# Optional: override the pinned Playwright MCP version
# export PLAYWRIGHT_MCP_PACKAGE="@playwright/mcp@0.0.88"
bash ./claude-code-setup.sh
```

## Option 2: Cursor / Claude Desktop / generic MCP host

Copy [`mcp-config.json`](./mcp-config.json) into your MCP client configuration (for example, `~/.cursor/mcp.json` or `claude_desktop_config.json`), replace `YOUR_API_KEY` with your dashboard key, and optionally pin `@playwright/mcp` to a verified version:

```json
{
  "mcpServers": {
    "playwright": {
      "command": "npx",
      "args": ["-y", "@playwright/mcp@0.0.88"]
    },
    "skipcap": {
      "command": "npx",
      "args": ["-y", "skipcap-mcp@0.1.3"],
      "env": {
        "SKIPCAP_API_KEY": "YOUR_API_KEY",
        "SKIPCAP_MAX_TASKS": "25",
        "SKIPCAP_WAIT_SECONDS": "45"
      }
    }
  }
}
```

## Example agent prompt

Replace the placeholder URL `https://example.com/protected-form` with your own authorized target page:

```text
Open https://example.com/protected-form in Playwright.
If you see a Cloudflare Turnstile or reCAPTCHA v2 widget:
1. Read data-sitekey (and data-action / data-cdata plus navigator.userAgent for Turnstile).
2. Call skipcap_solve once; if status is "processing", poll with skipcap_get_result using the returned task_id.
3. Locate the widget's enclosing <form> unambiguously (abort instead of falling back to document if missing or ambiguous), inject the token into the hidden field inside that form, invoke data-callback if present, and avoid double-submitting if the callback already submits the form.
4. If Turnstile returns user_agent, apply that User-Agent.
5. After confirming whether the site accepted or rejected the CAPTCHA token, call skipcap_report with "good" or "bad". Skip skipcap_report if the outcome is unknown or failed due to an unrelated form error.
```

## References

- MCP server guide: https://skipcap.io/en/docs/mcp
- Playwright CAPTCHA guide: https://skipcap.io/en/docs/captcha-playwright
