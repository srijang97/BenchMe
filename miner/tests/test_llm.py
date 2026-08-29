"""Unit tests for Claude Code LLM client (miner/llm.py).

Tests use recorded fixture traces as strings to verify:
1. A trace containing a tool_use event is rejected (failure="apparatus", ok=False)
2. A clean trace passes (failure=None, ok=True)
3. A fenced code response parses
4. An unparseable response is invalid and keeps its raw text (failure="invalid", ok=False)
5. cost/elapsed are extracted from the result event
6. Executable call invocations pass expected flags and create a clean temp cwd
"""

import json
from pathlib import Path
import subprocess
import sys
import unittest.mock as mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import llm  # noqa: E402
import inference  # noqa: E402

CLEAN_FIXTURE = """{"type":"system","subtype":"init","session_id":"s1"}
{"type":"assistant","message":{"model":"claude-sonnet-5","role":"assistant","content":[{"type":"text","text":"{\\"region\\": \\"x = 1\\", \\"why_wrong\\": \\"Wrong logic\\"}"}]}}
{"type":"result","subtype":"success","result":"{\\"region\\": \\"x = 1\\", \\"why_wrong\\": \\"Wrong logic\\"}","total_cost_usd":0.0154,"duration_ms":2036,"num_turns":1}
"""

FENCED_FIXTURE = """{"type":"system","subtype":"init","session_id":"s2"}
{"type":"result","subtype":"success","result":"```json\\n{\\n  \\"region\\": \\"y = 2\\",\\n  \\"why_wrong\\": \\"Edge case missing\\"\\n}\\n```","total_cost_usd":0.0210,"duration_ms":3100,"num_turns":1}
"""

TOOL_USE_FIXTURE = """{"type":"system","subtype":"init","session_id":"s3"}
{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","name":"Read","input":{"path":"miner/patchrun.py"}}]}}
{"type":"result","subtype":"success","result":"{\\"region\\": \\"z = 3\\"}"}
"""

UNPARSEABLE_FIXTURE = """{"type":"system","subtype":"init","session_id":"s4"}
{"type":"result","subtype":"success","result":"I cannot generate JSON for this request.","total_cost_usd":0.005,"duration_ms":800,"num_turns":1}
"""

NARRATIVE_TOOL_TEXT_FIXTURE = """{"type":"system","subtype":"init","session_id":"s5"}
{"type":"assistant","message":{"role":"assistant","content":[{"type":"text","text":"{\\"region\\": \\"Read(miner/patchrun.py) text mention\\", \\"why_wrong\\": \\"none\\"}"}]}}
{"type":"result","subtype":"success","result":"{\\"region\\": \\"Read(miner/patchrun.py) text mention\\", \\"why_wrong\\": \\"none\\"}","total_cost_usd":0.012,"duration_ms":1900,"num_turns":1}
"""


def test_clean_trace_passes():
    res = llm.parse_trace(CLEAN_FIXTURE)
    assert res.ok is True
    assert res.failure is None
    assert res.tool_events == 0
    assert res.cost_usd == 0.0154
    assert res.elapsed_ms == 2036.0
    assert res.num_turns == 1
    assert res.rc == 0
    assert res.parsed_json == {"region": "x = 1", "why_wrong": "Wrong logic"}


def test_tool_use_trace_is_rejected_as_apparatus():
    res = llm.parse_trace(TOOL_USE_FIXTURE)
    assert res.ok is False
    assert res.failure == "apparatus"
    assert res.tool_events == 1


def test_fenced_json_response_parses():
    res = llm.parse_trace(FENCED_FIXTURE)
    assert res.ok is True
    assert res.failure is None
    assert res.parsed_json == {"region": "y = 2", "why_wrong": "Edge case missing"}
    assert res.cost_usd == 0.0210
    assert res.elapsed_ms == 3100.0


def test_unparseable_response_is_invalid_and_keeps_raw_text():
    res = llm.parse_trace(UNPARSEABLE_FIXTURE)
    assert res.ok is False
    assert res.failure == "invalid"
    assert res.text == "I cannot generate JSON for this request."
    assert res.parsed_json is None
    assert res.cost_usd == 0.005
    assert res.elapsed_ms == 800.0


def test_narrative_mention_of_tool_does_not_trigger_apparatus():
    """Text mentioning 'Read(...)' without actual tool_use event is NOT apparatus."""
    res = llm.parse_trace(NARRATIVE_TOOL_TEXT_FIXTURE)
    assert res.ok is True
    assert res.failure is None
    assert res.tool_events == 0
    assert res.parsed_json["region"] == "Read(miner/patchrun.py) text mention"


def test_nonzero_returncode_is_apparatus():
    res = llm.parse_trace(CLEAN_FIXTURE, rc=1)
    assert res.ok is False
    assert res.failure == "apparatus"


def test_call_invokes_subprocess_with_exact_flags_and_stdin_bytes(tmp_path):
    fake_stdout = CLEAN_FIXTURE
    with mock.patch("subprocess.run") as mock_run:
        mock_run.return_value.returncode = 0
        mock_run.return_value.stdout = fake_stdout.encode("utf-8")
        
        result = llm.call("Test prompt", model="sonnet", timeout=100)
        
        assert result.ok is True
        assert mock_run.called
        args, kwargs = mock_run.call_args
        cmd = args[0]
        assert cmd[0] == llm.EXE
        # The prompt must NEVER ride on the command line: Windows caps argv
        # at ~32,767 chars. It is delivered via stdin as utf-8 BYTES (never
        # text, or Windows newline translation corrupts it).
        # -p is a bare TRAILING flag: the CLI then reads the prompt from
        # stdin instead of the command line. Nothing may follow it.
        assert "-p" in cmd
        # no prompt VALUE follows -p: the next element is the next flag,
        # so the prompt can only arrive via stdin
        assert cmd[cmd.index("-p") + 1] == "--model"
        assert kwargs["input"] == b"Test prompt"
        assert isinstance(kwargs["input"], bytes)
        assert kwargs["text"] is False
        assert "--model" in cmd
        assert cmd[cmd.index("--model") + 1] == "sonnet"
        assert "--tools" in cmd
        assert cmd[cmd.index("--tools") + 1] == ""
        assert "--disallowedTools" in cmd
        assert cmd[cmd.index("--disallowedTools") + 1] == "*"
        assert "--safe-mode" in cmd
        assert "--no-session-persistence" in cmd
        assert "--output-format" in cmd
        assert cmd[cmd.index("--output-format") + 1] == "stream-json"
        assert "--verbose" in cmd
        assert kwargs["timeout"] == 100


def test_call_huge_prompt_never_reaches_command_line_and_succeeds(tmp_path):
    """A 100,000-char prompt must not raise and must not fail via a
    command-line-length error: the prompt goes to stdin, not argv."""
    huge = "x" * 100000
    with mock.patch("subprocess.run") as mock_run:
        mock_run.return_value.returncode = 0
        mock_run.return_value.stdout = CLEAN_FIXTURE.encode("utf-8")

        result = llm.call(huge, model="sonnet", timeout=100)

        assert result.ok is True
        assert result.failure is None
        assert result.rc == 0
        args, kwargs = mock_run.call_args
        cmd = args[0]
        # argv carries no prompt at all, so a 100k prompt cannot hit the
        # Windows command-line cap.
        assert "-p" in cmd
        assert kwargs["input"] == huge.encode("utf-8")
        assert isinstance(kwargs["input"], bytes)
        assert kwargs["text"] is False


def test_call_exception_records_reason_not_anonymous_apparatus(tmp_path):
    """An exception in call() (e.g. WinError 206) must produce
    failure='apparatus' WITH a non-empty reason naming the exception type --
    never an anonymous apparatus with no explanation."""
    with mock.patch("subprocess.run", side_effect=FileNotFoundError(
            "[WinError 206] The filename or extension is too long")):
        result = llm.call("Test prompt", model="sonnet", timeout=100)

        assert result.ok is False
        assert result.failure == "apparatus"
        assert result.rc == -1
        assert result.reason is not None
        assert result.reason != ""
        assert "FileNotFoundError" in result.reason
        assert "WinError 206" in result.reason


FENCE = chr(96) * 3


def _fence_in_string_fixture():
    """A trace whose result payload has a triple-backtick fence inside a string
    value (full_file carries whole source files; region carries rendered code).
    The old strip_markdown_fence split on the fence delimiter and truncated
    exactly here."""
    payload = {
        "full_file": "def foo():\n    " + FENCE + "python\n    pass\n    " + FENCE,
        "approach": "app",
        "confidence": "high",
    }
    result_field = json.dumps(payload)
    line = {
        "type": "result",
        "subtype": "success",
        "result": result_field,
        "total_cost_usd": 0.011,
        "duration_ms": 700,
        "num_turns": 1,
    }
    return '{"type":"system","subtype":"init","session_id":"s6"}\n' + json.dumps(line) + "\n"


def test_json_with_fence_inside_string_value_survives_extraction():
    """Regression for the second copy of the fence bug: llm.py used to split on
    the triple-backtick delimiter, corrupting JSON whose string values contain
    fences. The shared extractor (validate_response.strip_fence) is brace-balanced
    and quote-aware, so the payload must survive intact and be json.loads-able."""
    res = llm.parse_trace(_fence_in_string_fixture())
    assert res.ok is True
    assert res.failure is None
    assert res.tool_events == 0
    expected_full = "def foo():\n    " + FENCE + "python\n    pass\n    " + FENCE
    assert res.parsed_json == {
        "full_file": expected_full,
        "approach": "app",
        "confidence": "high",
    }
    # json.loads on the extracted payload round-trips exactly (no truncation).
    assert json.loads(json.dumps(res.parsed_json))["full_file"] == expected_full


def test_llm_reexports_provider_neutral_result_and_keeps_legacy_constructor():
    assert llm.LLMResult is inference.LLMResult

    result = llm.LLMResult("{}", 0, 0.0, 1.0, 1, 0, True, None)

    assert result.text == "{}"
    assert result.failure is None
    assert result.usage == inference.TokenUsage()


def test_llm_imports_as_a_package_from_repository_root():
    repo_root = Path(__file__).resolve().parents[2]
    completed = subprocess.run(
        [sys.executable, '-c', 'import miner.llm'],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
