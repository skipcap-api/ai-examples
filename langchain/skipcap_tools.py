"""LangChain typed StructuredTools (AsyncSkipCap) + persistent MultiServerMCPClient session."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from langchain_core.tools import BaseTool, StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from pydantic import BaseModel, Field, model_validator
from skipcap import AsyncSkipCap, TaskProxy

SKIPCAP_MCP_PACKAGE = "skipcap-mcp@0.1.3"
MAX_IMAGE_BYTES = 5 * 1024 * 1024

# Minimal OS allowlist so npx/Node.js can resolve binaries without inheriting unrelated secrets.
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


def _is_supported_image_bytes(raw: bytes) -> bool:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if raw.startswith(b"\xff\xd8\xff"):
        return True
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return True
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return True
    return False


class TurnstileInput(BaseModel):
    site_key: str = Field(min_length=3, description="Cloudflare Turnstile site key (0x...)")
    page_url: str = Field(min_length=8, description="Full http(s) URL of the page")
    action: str | None = Field(default=None, description="Optional data-action value")
    data: str | None = Field(default=None, description="Optional data-cdata / cData value")
    page_data: str | None = Field(
        default=None,
        description="Required chlPageData value for a full-page Cloudflare challenge",
    )
    user_agent: str | None = Field(default=None, description="Optional browser User-Agent")


class RecaptchaV2Input(BaseModel):
    site_key: str = Field(min_length=3, description="reCAPTCHA v2 site key (6L...)")
    page_url: str = Field(min_length=8, description="Full http(s) URL of the page")


class RecaptchaV3Input(BaseModel):
    site_key: str = Field(min_length=3, description="reCAPTCHA v3 site key (6L...)")
    page_url: str = Field(min_length=8, description="Full http(s) URL of the page")
    action: str = Field(min_length=1, description="Exact action passed to grecaptcha.execute")


class GridInput(BaseModel):
    # Accept pre-encoded image data only; never expose local filesystem paths to model tool arguments.
    image_base64: str = Field(
        min_length=16,
        description="Base64-encoded PNG, JPEG, GIF, or WebP grid image prepared by the host application",
    )
    instructions: str = Field(
        min_length=1,
        max_length=140,
        description="Required non-empty selection prompt, e.g. 'Select all images with buses'",
    )
    rows: int | None = Field(default=None, ge=1)
    cols: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_inputs(self) -> GridInput:
        if not self.instructions.strip():
            raise ValueError("grid tasks require a non-empty instructions string")

        cleaned = "".join(self.image_base64.split())
        try:
            decoded = base64.b64decode(cleaned, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("image_base64 must be valid base64-encoded image data") from exc

        if not decoded or len(decoded) > MAX_IMAGE_BYTES:
            raise ValueError(f"decoded image size must be between 1 and {MAX_IMAGE_BYTES} bytes")
        if not _is_supported_image_bytes(decoded):
            raise ValueError("image_base64 must decode to a PNG, JPEG, GIF, or WebP image")

        self.image_base64 = cleaned
        return self


class ReportInput(BaseModel):
    task_id: str = Field(min_length=1, description="task_id returned by a SkipCap solve tool")
    outcome: Literal["accepted", "rejected", "unknown"] = Field(
        description=(
            "Use 'accepted' only after confirming the target site accepted the answer, "
            "'rejected' only after confirming the target site rejected the CAPTCHA answer, "
            "or 'unknown' to skip reporting on ambiguous or unrelated errors."
        )
    )


def build_skipcap_tools(
    client: AsyncSkipCap,
    *,
    task_proxy: TaskProxy | None = None,
) -> list[StructuredTool]:
    """Wrap an AsyncSkipCap client as typed LangChain StructuredTools.

    Pass optional ``task_proxy`` from trusted host application config so proxy
    credentials stay outside model prompts and tool arguments. The structured
    proxy is applied to Turnstile and reCAPTCHA v2 tasks.
    """

    async def solve_turnstile(
        site_key: str,
        page_url: str,
        action: str | None = None,
        data: str | None = None,
        page_data: str | None = None,
        user_agent: str | None = None,
    ) -> str:
        solution = await client.turnstile(
            site_key=site_key,
            page_url=page_url,
            action=action,
            data=data,
            page_data=page_data,
            user_agent=user_agent,
            task_proxy=task_proxy,
        )
        return json.dumps(
            {
                "task_id": solution.task_id,
                "answer": solution.answer,
                "user_agent": solution.user_agent,
                "solve_time_ms": solution.solve_time_ms,
            }
        )

    async def solve_recaptcha_v2(
        site_key: str,
        page_url: str,
    ) -> str:
        solution = await client.recaptcha_v2(
            site_key=site_key,
            page_url=page_url,
            task_proxy=task_proxy,
        )
        return json.dumps(
            {
                "task_id": solution.task_id,
                "answer": solution.answer,
                "solve_time_ms": solution.solve_time_ms,
            }
        )

    async def solve_recaptcha_v3(
        site_key: str,
        page_url: str,
        action: str,
    ) -> str:
        solution = await client.recaptcha_v3(
            site_key=site_key,
            page_url=page_url,
            action=action,
        )
        return json.dumps(
            {
                "task_id": solution.task_id,
                "answer": solution.answer,
                "solve_time_ms": solution.solve_time_ms,
            }
        )

    async def solve_grid(
        image_base64: str,
        instructions: str,
        rows: int | None = None,
        cols: int | None = None,
    ) -> str:
        solution = await client.grid(
            image_base64=image_base64,
            instructions=instructions,
            rows=rows,
            cols=cols,
        )
        return json.dumps(
            {
                "task_id": solution.task_id,
                "answer": solution.answer,
                "solve_time_ms": solution.solve_time_ms,
            }
        )

    async def report_outcome(
        task_id: str,
        outcome: Literal["accepted", "rejected", "unknown"],
    ) -> str:
        if outcome == "unknown":
            return json.dumps({"task_id": task_id, "reported": False, "reason": "outcome_unknown"})
        verdict: Literal["good", "bad"] = "good" if outcome == "accepted" else "bad"
        await client.report(task_id, verdict)
        return json.dumps({"task_id": task_id, "reported": True, "result": verdict})

    return [
        StructuredTool.from_function(
            coroutine=solve_turnstile,
            name="skipcap_solve_turnstile",
            description=(
                "Solve Cloudflare Turnstile or a full-page Cloudflare challenge (with page_data). "
                "Apply returned user_agent when present."
            ),
            args_schema=TurnstileInput,
        ),
        StructuredTool.from_function(
            coroutine=solve_recaptcha_v2,
            name="skipcap_solve_recaptcha_v2",
            description="Solve a reCAPTCHA v2 or Enterprise checkbox widget.",
            args_schema=RecaptchaV2Input,
        ),
        StructuredTool.from_function(
            coroutine=solve_recaptcha_v3,
            name="skipcap_solve_recaptcha_v3",
            description="Solve a reCAPTCHA v3 or Enterprise score challenge using site key, page URL, and action.",
            args_schema=RecaptchaV3Input,
        ),
        StructuredTool.from_function(
            coroutine=solve_grid,
            name="skipcap_solve_grid",
            description=(
                "Solve a tile-selection grid CAPTCHA from base64-encoded image data; "
                "non-empty instructions are required."
            ),
            args_schema=GridInput,
        ),
        StructuredTool.from_function(
            coroutine=report_outcome,
            name="skipcap_report_outcome",
            description=(
                "Report a confirmed target site CAPTCHA outcome ('accepted' or 'rejected') within "
                "5 minutes; pass 'unknown' to skip reporting on ambiguous or unrelated errors."
            ),
            args_schema=ReportInput,
        ),
    ]


def build_skipcap_mcp_env(
    *,
    max_tasks: int = 25,
    wait_seconds: int = 45,
) -> dict[str, str]:
    """Build a minimal subprocess environment allowlist for skipcap-mcp."""
    api_key = os.environ.get("SKIPCAP_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("SKIPCAP_API_KEY must be set in the environment")

    env: dict[str, str] = {
        key: os.environ[key]
        for key in SAFE_SUBPROCESS_ENV_KEYS
        if key in os.environ
    }
    env["SKIPCAP_API_KEY"] = api_key
    env["SKIPCAP_MAX_TASKS"] = str(max_tasks)
    env["SKIPCAP_WAIT_SECONDS"] = str(wait_seconds)
    base_url = os.environ.get("SKIPCAP_BASE_URL", "").strip()
    if base_url:
        env["SKIPCAP_BASE_URL"] = base_url
    return env


def _strip_local_file_path_arg(tool: BaseTool) -> BaseTool:
    """Remove ``image_path`` from ``skipcap_solve`` so an untrusted prompt cannot read local files."""
    if tool.name != "skipcap_solve":
        return tool

    raw_schema = getattr(tool, "args_schema", None)
    if isinstance(raw_schema, dict):
        sanitized_schema = dict(raw_schema)
        props = raw_schema.get("properties")
        if isinstance(props, dict) and "image_path" in props:
            sanitized_props = {k: v for k, v in props.items() if k != "image_path"}
            sanitized_schema["properties"] = sanitized_props
        required = raw_schema.get("required")
        if isinstance(required, list):
            sanitized_schema["required"] = [k for k in required if k != "image_path"]
    else:
        sanitized_schema = raw_schema

    async def _safe_invoke(**kwargs: object) -> object:
        if "image_path" in kwargs and kwargs["image_path"] not in (None, ""):
            raise ValueError(
                "image_path is disabled in this agent session; pass image_base64 prepared by host code."
            )
        kwargs.pop("image_path", None)
        return await tool.ainvoke(kwargs)

    return StructuredTool.from_function(
        coroutine=_safe_invoke,
        name=tool.name,
        description=tool.description,
        args_schema=sanitized_schema,
    )


@asynccontextmanager
async def skipcap_mcp_tools(
    max_tasks: int = 25,
    wait_seconds: int = 45,
    *,
    allow_local_file_paths: bool = False,
) -> AsyncIterator[list[BaseTool]]:
    """Open a persistent skipcap-mcp stdio session and yield bound LangChain tools.

    Run your agent inside this ``async with`` block so ``skipcap-mcp`` retains
    session task counters, ``SKIPCAP_MAX_TASKS`` limits, and duplicate-solve
    safeguards across sequential tool calls.

    By default ``allow_local_file_paths=False`` strips the ``image_path``
    parameter from ``skipcap_solve`` so prompt-injected tool calls cannot ask
    the MCP server to read arbitrary files from disk; pass ``image_base64``
    prepared by trusted host code instead.
    """
    mcp_client = MultiServerMCPClient(
        {
            "skipcap": {
                "transport": "stdio",
                "command": "npx",
                "args": ["-y", SKIPCAP_MCP_PACKAGE],
                "env": build_skipcap_mcp_env(
                    max_tasks=max_tasks,
                    wait_seconds=wait_seconds,
                ),
            }
        }
    )
    async with mcp_client.session("skipcap") as session:
        tools = await load_mcp_tools(session)
        if not allow_local_file_paths:
            tools = [_strip_local_file_path_arg(t) for t in tools]
        yield tools


async def main() -> None:
    if not os.environ.get("SKIPCAP_API_KEY"):
        raise SystemExit("Set SKIPCAP_API_KEY before running this example.")

    async with AsyncSkipCap() as client:
        tools = build_skipcap_tools(client)
        print("Built SDK tools:", [tool.name for tool in tools])

    async with skipcap_mcp_tools(max_tasks=25) as mcp_tools:
        print("Loaded persistent MCP tools:", [tool.name for tool in mcp_tools])


if __name__ == "__main__":
    asyncio.run(main())
