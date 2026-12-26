"""Crawl4AI AsyncWebCrawler hook solving Turnstile and reCAPTCHA v2 with SkipCap."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
from skipcap import AsyncSkipCap, Solution

try:
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError
except ImportError:
    PlaywrightTimeoutError = TimeoutError

logger = logging.getLogger(__name__)

DEFAULT_PLACEHOLDER_URL = "https://example.com/protected-form"

OutcomeVerdict = Literal["good", "bad", "unknown"]
OutcomeVerifier = Callable[[object], OutcomeVerdict]


class PlaywrightPage(Protocol):
    """Minimal Playwright page protocol used inside the Crawl4AI hook."""

    @property
    def url(self) -> str: ...

    async def evaluate(self, expression: str, arg: object = None) -> object: ...

    async def wait_for_load_state(self, state: str = "load", *, timeout: float | None = None) -> None: ...


INSPECT_WIDGET_JS = """
() => {
  const turnstiles = document.querySelectorAll(".cf-turnstile[data-sitekey]");
  const recaptchas = document.querySelectorAll(".g-recaptcha[data-sitekey]");

  if (turnstiles.length + recaptchas.length === 0) {
    return null;
  }
  if (turnstiles.length + recaptchas.length > 1) {
    return { status: "ambiguous", reason: "multiple_widgets" };
  }

  const isTurnstile = turnstiles.length === 1;
  const widget = isTurnstile ? turnstiles[0] : recaptchas[0];
  const form = widget.closest("form");
  if (!form) {
    return { status: "ambiguous", reason: "form_not_found" };
  }

  // Stamp the exact inspected widget & form so injection aborts if the DOM re-renders.
  const targetId =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `skipcap-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  widget.setAttribute("data-skipcap-widget-id", targetId);
  form.setAttribute("data-skipcap-form-id", targetId);

  if (isTurnstile) {
    return {
      status: "ok",
      kind: "turnstile",
      target_id: targetId,
      field: "cf-turnstile-response",
      site_key: widget.getAttribute("data-sitekey"),
      action: widget.getAttribute("data-action") || null,
      data: widget.getAttribute("data-cdata") || null,
      callback: widget.getAttribute("data-callback") || null,
      user_agent: navigator.userAgent,
    };
  }

  return {
    status: "ok",
    kind: "recaptcha_v2",
    target_id: targetId,
    field: "g-recaptcha-response",
    site_key: widget.getAttribute("data-sitekey"),
    callback: widget.getAttribute("data-callback") || null,
    user_agent: navigator.userAgent,
  };
}
"""

INJECT_TOKEN_JS = """
([targetId, fieldName, token, callbackName, autoSubmit]) => {
  if (typeof targetId !== "string" || !targetId) {
    return {
      ok: false,
      reason: "missing_target_id",
      filledCount: 0,
      callbackCalled: false,
      submittedByCallback: false,
      clickedSubmit: false,
    };
  }

  const widgets = document.querySelectorAll(`[data-skipcap-widget-id="${targetId}"]`);
  const forms = document.querySelectorAll(`form[data-skipcap-form-id="${targetId}"]`);
  if (widgets.length !== 1 || forms.length !== 1) {
    return {
      ok: false,
      reason: widgets.length === 0 || forms.length === 0 ? "target_replaced" : "ambiguous_target",
      filledCount: 0,
      callbackCalled: false,
      submittedByCallback: false,
      clickedSubmit: false,
    };
  }

  const widget = widgets[0];
  const form = forms[0];
  if (!widget.isConnected || !form.isConnected || widget.closest("form") !== form) {
    return {
      ok: false,
      reason: "form_mismatch",
      filledCount: 0,
      callbackCalled: false,
      submittedByCallback: false,
      clickedSubmit: false,
    };
  }

  const fieldSelector = `textarea[name="${fieldName}"], input[name="${fieldName}"]`;
  let fields = widget.querySelectorAll(fieldSelector);
  if (fields.length === 0) {
    fields = form.querySelectorAll(fieldSelector);
  }
  if (fields.length !== 1) {
    return {
      ok: false,
      reason: fields.length === 0 ? "response_field_not_found" : "ambiguous_response_fields",
      filledCount: 0,
      callbackCalled: false,
      submittedByCallback: false,
      clickedSubmit: false,
    };
  }

  const field = fields[0];
  if (field.closest("form") !== form) {
    return {
      ok: false,
      reason: "field_form_mismatch",
      filledCount: 0,
      callbackCalled: false,
      submittedByCallback: false,
      clickedSubmit: false,
    };
  }

  let submitted = false;
  const onSubmit = () => {
    submitted = true;
  };
  // Track submission before dispatching input/change or callbacks to prevent double-submit.
  form.addEventListener("submit", onSubmit, { once: true });
  const originalSubmit = form.submit;
  const originalRequestSubmit = typeof form.requestSubmit === "function" ? form.requestSubmit : null;
  form.submit = function (...args) {
    submitted = true;
    return originalSubmit.apply(this, args);
  };
  if (originalRequestSubmit) {
    form.requestSubmit = function (...args) {
      submitted = true;
      return originalRequestSubmit.apply(this, args);
    };
  }

  try {
    field.value = token;
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(new Event("change", { bubbles: true }));

    let owner = window;
    let handler = window;
    if (callbackName && !submitted) {
      for (const part of callbackName.split(".")) {
        owner = handler;
        handler = handler == null ? undefined : handler[part];
      }
    }

    let callbackCalled = false;
    // Never invoke data-callback if input/change handlers already submitted the form.
    if (!submitted && callbackName && typeof handler === "function") {
      handler.call(owner, token);
      callbackCalled = true;
    }

    let clickedSubmit = false;
    if (autoSubmit === true && !submitted && !callbackCalled) {
      const submitButtons = form.querySelectorAll('button[type="submit"], input[type="submit"]');
      if (submitButtons.length === 1) {
        submitButtons[0].click();
        clickedSubmit = true;
      }
    }

    return {
      ok: true,
      reason: null,
      filledCount: 1,
      callbackCalled,
      submittedByCallback: submitted,
      clickedSubmit,
    };
  } finally {
    form.removeEventListener("submit", onSubmit);
    form.submit = originalSubmit;
    if (originalRequestSubmit) {
      form.requestSubmit = originalRequestSubmit;
    }
    widget.removeAttribute("data-skipcap-widget-id");
    form.removeAttribute("data-skipcap-form-id");
  }
}
"""


@dataclass
class SolveRecord:
    task_id: str
    kind: Literal["turnstile", "recaptcha_v2"]
    returned_user_agent: str | None = None


def default_confirm_outcome(result: object) -> OutcomeVerdict:
    """Fail-closed default verifier: never infer CAPTCHA verdicts from generic HTML."""
    del result
    return "unknown"


async def crawl_with_skipcap(
    url: str,
    *,
    auto_submit: bool = False,
    confirm_outcome: OutcomeVerifier = default_confirm_outcome,
) -> None:
    """Crawl a page, solve an unambiguous form widget, and report only confirmed verdicts."""
    solved: list[SolveRecord] = []

    async with AsyncSkipCap() as skipcap:

        async def before_retrieve_html(
            page: PlaywrightPage,
            context: object,
            **kwargs: object,
        ) -> PlaywrightPage:
            del context, kwargs
            raw_widget = await page.evaluate(INSPECT_WIDGET_JS)
            if not isinstance(raw_widget, dict):
                return page

            if raw_widget.get("status") != "ok":
                reason = raw_widget.get("reason", "unknown_widget_state")
                raise RuntimeError(f"Aborted CAPTCHA handling: {reason}")

            kind = raw_widget.get("kind")
            site_key = raw_widget.get("site_key")
            target_id = raw_widget.get("target_id")
            field = raw_widget.get("field")
            callback = raw_widget.get("callback")
            browser_ua = raw_widget.get("user_agent")

            if not (isinstance(site_key, str) and isinstance(target_id, str) and isinstance(field, str)):
                raise RuntimeError("Aborted CAPTCHA handling: incomplete widget metadata")

            solution: Solution
            if kind == "turnstile":
                solution = await skipcap.turnstile(
                    site_key=site_key,
                    page_url=page.url,
                    action=raw_widget.get("action") if isinstance(raw_widget.get("action"), str) else None,
                    data=raw_widget.get("data") if isinstance(raw_widget.get("data"), str) else None,
                    user_agent=browser_ua if isinstance(browser_ua, str) else None,
                )
                if solution.user_agent and browser_ua and solution.user_agent != browser_ua:
                    logger.warning(
                        "Turnstile returned a different User-Agent. Apply the token with: %s",
                        solution.user_agent,
                    )
                solved.append(
                    SolveRecord(
                        task_id=solution.task_id,
                        kind="turnstile",
                        returned_user_agent=solution.user_agent,
                    )
                )
            elif kind == "recaptcha_v2":
                solution = await skipcap.recaptcha_v2(
                    site_key=site_key,
                    page_url=page.url,
                )
                solved.append(SolveRecord(task_id=solution.task_id, kind="recaptcha_v2"))
            else:
                return page

            injection = await page.evaluate(
                INJECT_TOKEN_JS,
                [
                    target_id,
                    field,
                    solution.answer,
                    callback if isinstance(callback, str) else None,
                    auto_submit,
                ],
            )
            if not isinstance(injection, dict) or injection.get("ok") is not True:
                reason = injection.get("reason") if isinstance(injection, dict) else "invalid_result"
                raise RuntimeError(f"Aborted token injection for task {solution.task_id}: {reason}")

            if (
                injection.get("submittedByCallback")
                or injection.get("clickedSubmit")
                or injection.get("callbackCalled")
            ):
                try:
                    await page.wait_for_load_state("networkidle", timeout=15_000)
                except (TimeoutError, PlaywrightTimeoutError):
                    logger.info(
                        "Page did not reach networkidle within 15s after token injection; continuing."
                    )
            return page

        browser_config = BrowserConfig(headless=True)
        run_config = CrawlerRunConfig(cache_mode=CacheMode.DISABLED)

        async with AsyncWebCrawler(config=browser_config) as crawler:
            crawler.crawler_strategy.set_hook("before_retrieve_html", before_retrieve_html)
            result = await crawler.arun(url=url, config=run_config)

        if solved:
            verdict = confirm_outcome(result)
            latest = solved[-1]
            if verdict in ("good", "bad"):
                await skipcap.report(latest.task_id, verdict)
                print(f"Reported '{verdict}' for task {latest.task_id}")
            else:
                print(
                    f"Skipped report for task {latest.task_id}: "
                    "outcome is 'unknown' until confirmed by confirm_outcome()."
                )

        print(f"Crawled {result.url} (status={result.status_code}, success={result.success})")


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    if not os.environ.get("SKIPCAP_API_KEY"):
        raise SystemExit("Set SKIPCAP_API_KEY before running this example.")

    target_url = os.environ.get("TARGET_URL", DEFAULT_PLACEHOLDER_URL)
    if target_url == DEFAULT_PLACEHOLDER_URL:
        logger.info(
            "Using placeholder URL %s (does not host a live CAPTCHA). "
            "Set TARGET_URL to your own authorized page to test end-to-end.",
            DEFAULT_PLACEHOLDER_URL,
        )

    await crawl_with_skipcap(target_url, auto_submit=False)


if __name__ == "__main__":
    asyncio.run(main())
