# Browser Use + SkipCap Python SDK

Register `solve_turnstile`, `solve_recaptcha_v2`, and `report_captcha_outcome` as custom actions on a Browser Use `Controller` backed by SkipCap's `AsyncSkipCap` client (`v0.1.1`).

## Install

```sh
pip install browser-use skipcap
```

Requires Python 3.11 or newer.

## Configure

`https://example.com/protected-form` is a **placeholder URL** and does not serve a live CAPTCHA. To test end-to-end, export your SkipCap API key, your Browser Use chat model credentials, and `TARGET_URL` pointing to your own authorized page containing a Turnstile or reCAPTCHA v2 widget:

```sh
export SKIPCAP_API_KEY="YOUR_API_KEY"
export TARGET_URL="https://example.com/protected-form"
```

## Run

```sh
python solve_with_skipcap.py
```

## Key details

- **Turnstile `user_agent`:** `solve_turnstile` passes the browser's `user_agent` (and optional `page_data` / `action` / `data`) to SkipCap and returns `solution.user_agent` when provided so the browser session can apply a matching User-Agent.
- **Host-side `TaskProxy`:** configure optional `TaskProxy(type, host, port, login, password)` in trusted host Python code via `create_skipcap_controller(client, task_proxy=...)` for `recaptcha_v2` and `turnstile` tasks — keeping proxy credentials out of agent prompts and tool arguments.
- **Strict form scoping & single submit:** action instructions require matching the widget's enclosing `<form>` unambiguously (aborting rather than falling back to `document`) and avoiding double-submission when a callback already submits the form.
- **3-outcome reporting:** `report_captcha_outcome` accepts `"accepted"`, `"rejected"`, or `"unknown"`. It calls `client.report(task_id, "good" | "bad")` only when the target site's verdict is confirmed and skips reporting when the outcome is `"unknown"` or caused by an unrelated form/network failure.
- **Agent context & logging:** solved tokens and `task_id` are returned to the Browser Use agent loop so the agent can inject them into the page; review your Browser Use and model provider logging/tracing settings before running in production.

## References

- SkipCap Python SDK: https://github.com/skipcap-api/skipcap-python
- Getting started: https://skipcap.io/en/docs/getting-started
