"""Claude Code subprocess client for LLM generation.

Invokes claude.exe in stream-json mode with tools disabled and safe-mode on.
Enforces the trace gate: any tool_use, tool_result, MCP, or filesystem event
in the stream-json output rejects the generation as apparatus failure.

Extracts JSON payload from response text (stripping markdown fences if present).
If JSON parsing fails, marks as invalid failure while preserving raw text.
"""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Any, Dict, List, Optional

from validate_response import strip_fence

EXE = r"C:\Users\Srijan\AppData\Local\Microsoft\WinGet\Packages\Anthropic.ClaudeCode_Microsoft.Winget.Source_8wekyb3d8bbwe\claude.exe"


@dataclass
class LLMResult:
    text: str
    tool_events: int
    cost_usd: float
    elapsed_ms: float
    num_turns: int
    rc: int
    ok: bool
    failure: Optional[str]  # None | "apparatus" | "invalid"
    reason: Optional[str] = None  # exception type+message when call() failed to launch/run
    parsed_json: Optional[Any] = None


def parse_trace(stdout: str, rc: int = 0, elapsed_fallback_ms: float = 0.0) -> LLMResult:
    """Parse stream-json output lines from claude.exe.

    Counts tool_use, tool_result, MCP, and filesystem events.
    Extracts text, cost_usd, elapsed_ms, and num_turns.
    Strips markdown fence and parses JSON.
    """
    lines = stdout.splitlines()
    tool_events = 0
    cost_usd = 0.0
    elapsed_ms = elapsed_fallback_ms
    num_turns = 1
    extracted_text: Optional[str] = None
    assistant_texts: List[str] = []

    def _is_tool_or_mcp_type(t: Any) -> bool:
        if not isinstance(t, str):
            return False
        t_lower = t.lower()
        return (
            t_lower in ("tool_use", "tool_result", "mcp_event", "mcp_call", "mcp_response")
            or t_lower.startswith("tool_")
            or t_lower.startswith("mcp_")
            or "mcp" in t_lower
            or "filesystem" in t_lower
        )

    def _inspect_content_items(items: Any) -> None:
        nonlocal tool_events
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    if _is_tool_or_mcp_type(item.get("type")):
                        tool_events += 1

    for line in lines:
        line_str = line.strip()
        if not line_str:
            continue
        try:
            data = json.loads(line_str)
        except Exception:
            continue

        if not isinstance(data, dict):
            continue

        # Check top-level event type
        event_type = data.get("type")
        if _is_tool_or_mcp_type(event_type):
            tool_events += 1

        # Check message content for tool events or assistant text
        msg = data.get("message")
        if isinstance(msg, dict):
            content = msg.get("content")
            _inspect_content_items(content)
            if data.get("type") == "assistant" and isinstance(content, list):
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "text":
                        t_val = item.get("text")
                        if isinstance(t_val, str):
                            assistant_texts.append(t_val)

        # Check top-level content list
        _inspect_content_items(data.get("content"))

        # Extract result event fields
        if event_type == "result":
            if "total_cost_usd" in data:
                try:
                    cost_usd = float(data["total_cost_usd"])
                except (ValueError, TypeError):
                    pass
            if "duration_ms" in data:
                try:
                    elapsed_ms = float(data["duration_ms"])
                except (ValueError, TypeError):
                    pass
            elif "duration_api_ms" in data:
                try:
                    elapsed_ms = float(data["duration_api_ms"])
                except (ValueError, TypeError):
                    pass
            if "num_turns" in data:
                try:
                    num_turns = int(data["num_turns"])
                except (ValueError, TypeError):
                    pass
            if "result" in data and isinstance(data["result"], str):
                extracted_text = data["result"]

    # Determine raw response text
    if extracted_text is not None:
        raw_text = extracted_text
    elif assistant_texts:
        raw_text = "".join(assistant_texts)
    else:
        raw_text = stdout

    # Trace gate check. rc != 0 or any tool event is apparatus, always --
    # this is non-negotiable and must not be weakened.
    if rc != 0 or tool_events > 0:
        return LLMResult(
            text=raw_text,
            tool_events=tool_events,
            cost_usd=cost_usd,
            elapsed_ms=elapsed_ms,
            num_turns=num_turns,
            rc=rc,
            ok=False,
            failure="apparatus",
            reason=None,
            parsed_json=None
        )

    # JSON extraction -- single shared extractor (validate_response.strip_fence),
    # which is brace-balanced and quote-aware so triple backticks inside string
    # values do not truncate the payload.
    parsed = None
    try:
        parsed = json.loads(strip_fence(raw_text))
    except Exception:
        parsed = None

    if parsed is None:
        return LLMResult(
            text=raw_text,
            tool_events=tool_events,
            cost_usd=cost_usd,
            elapsed_ms=elapsed_ms,
            num_turns=num_turns,
            rc=rc,
            ok=False,
            failure="invalid",
            reason=None,
            parsed_json=None
        )

    return LLMResult(
        text=raw_text,
        tool_events=tool_events,
        cost_usd=cost_usd,
        elapsed_ms=elapsed_ms,
        num_turns=num_turns,
        rc=rc,
        ok=True,
        failure=None,
        reason=None,
        parsed_json=parsed
    )


def call(
    prompt: str,
    model: str = "sonnet",
    timeout: int = 300,
    exe: Optional[str] = None
) -> LLMResult:
    """Call Claude Code with flags to generate response.

    The prompt is delivered on STDIN as utf-8 BYTES, never on the command
    line: Windows caps a command line at ~32,767 chars, and a prompt that
    long used to raise FileNotFoundError [WinError 206] before the process
    ever started -- then the bare except Exception below swallowed it as
    anonymous 'apparatus'. Claude Code reads a prompt from stdin when -p
    is the last argument (no value), so there is no length limit here.

    Uses an empty temporary directory per call.
    """
    executable = exe or EXE
    cmd = [
        executable,
        "-p",
        "--model", model,
        "--tools", "",
        "--disallowedTools", "*",
        "--safe-mode",
        "--no-session-persistence",
        "--output-format", "stream-json",
        "--verbose"
    ]
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            res = subprocess.run(
                cmd,
                cwd=tmpdir,
                input=prompt.encode("utf-8"),
                capture_output=True,
                # text=True is deliberately OFF for the stdin path: Windows
                # newline translation would corrupt the payload. stdout is
                # decoded as utf-8 below.
                text=False,
                timeout=timeout,
            )
            stdout = res.stdout.decode("utf-8", errors="replace")
            return parse_trace(stdout, rc=res.returncode)
        except subprocess.TimeoutExpired as e:
            stdout = e.stdout.decode("utf-8", errors="replace") if e.stdout else ""
            result = parse_trace(stdout, rc=124, elapsed_fallback_ms=float(timeout * 1000))
            return LLMResult(
                text=result.text,
                tool_events=result.tool_events,
                cost_usd=result.cost_usd,
                elapsed_ms=float(timeout * 1000),
                num_turns=result.num_turns,
                rc=124,
                ok=False,
                failure="apparatus",
                reason=f"{type(e).__name__}: {e}",
                parsed_json=None
            )
        except Exception as e:
            # Never swallow an exception into an anonymous apparatus again:
            # the type and message go on the result so the next person can
            # see WHY (e.g. 'FileNotFoundError: [WinError 206] The filename
            # or extension is too long').
            return LLMResult(
                text="",
                tool_events=0,
                cost_usd=0.0,
                elapsed_ms=0.0,
                num_turns=0,
                rc=-1,
                ok=False,
                failure="apparatus",
                reason=f"{type(e).__name__}: {e}",
                parsed_json=None
            )
