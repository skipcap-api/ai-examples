"""Browser Use custom actions backed by SkipCap AsyncSkipCap (v0.1.1)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Literal

from browser_use import ActionResult, Agent, Controller
from pydantic import BaseModel, Field
from skipcap import AsyncSkipCap, SkipCapError, TaskProxy

logger = logging.getLogger(__name__)

DEFAULT_PLACEHOLDER_URL = "https://example.com/protected-form"


class SolveTurnstileParams(BaseModel):
    """Parameters for solving a Cloudflare Turnstile widget or challenge page."""

    site_key: str = Field(min_length=3, description="Turnstile data-sitekey value (0x...)")
    page_url: str = Field(min_length=8, description="Full http(s) URL of the page")
    action: str | None = Field(default=None, description="Optional data-action / turnstile.render action")
    data: str | None = Field(default=None, description="Optional data-cdata / cData value")
    page_data: str | None = Field(
        default=None,
        description="Required chlPageData value for a full-page Cloudflare challenge",
    )
    user_agent: str | None = Field(
        default=None,
        description="Optional browser navigator.userAgent",
    )


class SolveRecaptchaV2Params(BaseModel):
    """Parameters for solving a reCAPTCHA v2 or Enterprise checkbox widget."""

    site_key: str = Field(min_length=3, description="reCAPTCHA data-sitekey value (6L...)")
    page_url: str = Field(min_length=8, description="Full http(s) URL of the page")


class ReportOutcomeParams(BaseModel):
    """Target site outcome for a completed SkipCap task."""

    task_id: str = Field(min_length=1, description="task_id returned by solve_turnstile or solve_recaptcha_v2")
    outcome: Literal["accepted", "rejected", "unknown"] = Field(
        description=(
            "Use 'accepted' only after confirming the site accepted the CAPTCHA token, "
            "'rejected' only after confirming the site rejected the CAPTCHA token, "
            "or 'unknown' to skip reporting on ambiguous/unrelated errors."
        )
    )


def create_skipcap_controller(
    client: AsyncSkipCap,
    *,
    task_proxy: TaskProxy | None = None,
) -> Controller:
    """Create a Browser Use Controller with SkipCap solving and reporting actions.

    Configure optional ``task_proxy`` in host application code so proxy
    credentials stay outside agent prompts and tool arguments.
    """
    controller = Controller()

    @controller.action(
        "Solve a Cloudflare Turnstile widget or full-page challenge with SkipCap.",
        param_model=SolveTurnstileParams,
    )
    async def solve_turnstile(params: SolveTurnstileParams) -> ActionResult:
        try:
            solution = await client.turnstile(
                site_key=params.site_key,
                page_url=params.page_url,
                action=params.action,
                data=params.data,
                page_data=params.page_data,
                user_agent=params.user_agent,
                task_proxy=task_proxy,
            )
        except SkipCapError as exc:
            return ActionResult(error=f"SkipCap Turnstile solve failed: {exc}")

        payload: dict[str, str | bool | None] = {
            "task_id": solution.task_id,
            "token": solution.answer,
            "user_agent": solution.user_agent,
            "user_agent_mismatch": bool(
                params.user_agent and solution.user_agent and solution.user_agent != params.user_agent
            ),
            "next_step": (
                "Locate the widget's enclosing <form> unambiguously (abort instead of falling back "
                "to document if missing or ambiguous), apply the token to cf-turnstile-response "
                "inside that form or invoke the captured turnstile.render callback on a challenge "
                "page without double-submitting. If user_agent is present, apply the token with "
                "that User-Agent. Call report_captcha_outcome only after confirming the target "
                "site's CAPTCHA verdict."
            ),
        }
        return ActionResult(extracted_content=json.dumps(payload))

    @controller.action(
        "Solve a reCAPTCHA v2 or Enterprise checkbox widget with SkipCap.",
        param_model=SolveRecaptchaV2Params,
    )
    async def solve_recaptcha_v2(params: SolveRecaptchaV2Params) -> ActionResult:
        try:
            solution = await client.recaptcha_v2(
                site_key=params.site_key,
                page_url=params.page_url,
                task_proxy=task_proxy,
            )
        except SkipCapError as exc:
            return ActionResult(error=f"SkipCap reCAPTCHA v2 solve failed: {exc}")

        payload: dict[str, str] = {
            "task_id": solution.task_id,
            "token": solution.answer,
            "next_step": (
                "Locate the widget's enclosing <form> unambiguously (abort instead of falling back "
                "to document if missing or ambiguous), write the token into g-recaptcha-response "
                "inside that form, invoke data-callback if present without double-submitting, and "
                "call report_captcha_outcome only after confirming whether the site accepted or "
                "rejected the token."
            ),
        }
        return ActionResult(extracted_content=json.dumps(payload))

    @controller.action(
        "Report whether the target site accepted or rejected a SkipCap CAPTCHA token.",
        param_model=ReportOutcomeParams,
    )
    async def report_captcha_outcome(params: ReportOutcomeParams) -> ActionResult:
        # 3-outcome discipline: skip reporting when the target verdict is unknown or unrelated.
        if params.outcome == "unknown":
            return ActionResult(
                extracted_content=(
                    f"Skipped report for {params.task_id}: target site CAPTCHA outcome is unknown."
                )
            )

        verdict: Literal["good", "bad"] = "good" if params.outcome == "accepted" else "bad"
        try:
            await client.report(params.task_id, verdict)
        except SkipCapError as exc:
            return ActionResult(error=f"SkipCap report failed: {exc}")

        return ActionResult(
            extracted_content=f"Reported '{verdict}' for task {params.task_id}."
        )

    return controller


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

    task = (
        f"Open {target_url}. If you encounter a Cloudflare Turnstile or reCAPTCHA v2 widget, "
        "extract its site key and page URL, call solve_turnstile or solve_recaptcha_v2, inject "
        "the returned token strictly inside the widget's enclosing <form> (aborting instead of "
        "falling back to document if missing or ambiguous, and applying solution.user_agent when "
        "returned for Turnstile), submit at most once (avoiding double-submit when a callback "
        "submits the form), and call report_captcha_outcome only after confirming the target "
        "site's CAPTCHA verdict."
    )

    async with AsyncSkipCap() as skipcap_client:
        # Optional: configure TaskProxy in host code (never inside agent prompts or tool args).
        controller = create_skipcap_controller(skipcap_client)
        # Pass your configured chat model via Browser Use defaults or Agent options.
        agent = Agent(task=task, controller=controller)
        history = await agent.run()
        print(history.final_result())


if __name__ == "__main__":
    asyncio.run(main())
