# Crawl4AI + SkipCap Python SDK

Combine Crawl4AI's `AsyncWebCrawler` with SkipCap's `AsyncSkipCap` (`v0.1.1`) using a Playwright `before_retrieve_html` hook to detect an unambiguous Cloudflare Turnstile or reCAPTCHA v2 form widget, solve it, inject the token strictly inside the widget's form, and report only application-confirmed outcomes.

## Install

```sh
pip install crawl4ai skipcap
crawl4ai-setup
```

Requires Python 3.11 or newer.

## Configure

`https://example.com/protected-form` is a **placeholder URL** and does not serve a live CAPTCHA. To test end-to-end, set `TARGET_URL` to your own authorized page containing a Turnstile or reCAPTCHA v2 form:

```sh
export SKIPCAP_API_KEY="YOUR_API_KEY"
export TARGET_URL="https://example.com/protected-form"
```

## Run

```sh
python crawl_with_skipcap.py
```

## How it works

1. **Strict widget and form scoping (no `document` fallback):** `before_retrieve_html` inspects the live Playwright page for `.cf-turnstile[data-sitekey]` or `.g-recaptcha[data-sitekey]`. If multiple widgets exist, the widget has no enclosing `<form>`, or the response field cannot be matched unambiguously inside that form, the hook aborts with an error instead of mutating unrelated inputs on the page.
2. **Solve and User-Agent check:** when a single form widget is found, the hook calls `await skipcap.turnstile(...)` (passing `navigator.userAgent`, `data-action`, and `data-cdata` when present) or `await skipcap.recaptcha_v2(...)`. If Turnstile returns a different `solution.user_agent`, it logs a warning so you can align the browser User-Agent or pass a matching `TaskProxy`.
3. **Opt-in submission (`auto_submit=False` by default):** the hook injects the token, dispatches `input`/`change`, and invokes `data-callback` when present, tracking form submission before events fire so `change` handlers or callbacks never cause a double submit. Automatic clicking of the form's single submit button is disabled by default (`auto_submit=False`); enable `auto_submit=True` only when your target form requires a click and you have verified it has a single unambiguous submit button.
4. **Fail-closed 3-outcome reporting:** Crawl4AI's `result.status_code` reflects the initial navigation rather than an in-hook form submission, so generic HTML/status heuristics are unreliable. By default, `confirm_outcome(result)` returns `"unknown"` and **skips `skipcap.report()`**. Pass your own application-level `confirm_outcome` callback that returns `"good"` or `"bad"` only when your target application explicitly confirms acceptance or CAPTCHA rejection:

```python
import asyncio
from typing import Literal
from crawl_with_skipcap import crawl_with_skipcap


def confirm_my_form(result: object) -> Literal["good", "bad", "unknown"]:
    html = getattr(result, "html", "") or ""
    if "Your submission was received" in html:
        return "good"
    if "CAPTCHA verification failed" in html:
        return "bad"
    return "unknown"


async def main() -> None:
    await crawl_with_skipcap(
        "https://example.com/protected-form",
        auto_submit=True,
        confirm_outcome=confirm_my_form,
    )


if __name__ == "__main__":
    asyncio.run(main())
```

## References

- SkipCap Python SDK: https://github.com/skipcap-api/skipcap-python
- Playwright CAPTCHA guide: https://skipcap.io/en/docs/captcha-playwright
