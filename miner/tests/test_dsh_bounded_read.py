from __future__ import annotations

import hashlib
import json

import pytest

from miner.deepseek_harness import (
    BOUNDED_READ_EXPERIMENTS,
    build_bounded_read_contract,
    build_bounded_read_plan,
    parse_dsh_session,
    render_bounded_read_task,
)


CONTRACT = build_bounded_read_contract(
    source_paths=("pkg/target.py", "pkg/helper.py"),
    target_paths=("pkg/target.py",),
    target_line_counts={"pkg/target.py": 12, "pkg/helper.py": 4},
    changed_region_excerpts=(
        {"path": "pkg/target.py", "start_line": 3, "end_line": 4, "text": "def value(x):\n    return x"},
    ),
)


def test_bounded_read_ids_and_contract_are_frozen_without_live_roots():
    assert BOUNDED_READ_EXPERIMENTS == (
        "qwen38-task5-alternate-bounded-read-spec-input-v1",
        "qwen38-task5-alternate-bounded-read-3case-v1",
    )
    assert CONTRACT["target_line_counts"] == {"pkg/target.py": 12, "pkg/helper.py": 4}
    assert CONTRACT["target_paths"] == ["pkg/target.py"]
    assert hashlib.sha256(json.dumps(CONTRACT, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def test_bounded_read_prompt_seeds_targets_counts_and_only_allowed_excerpts():
    prompt = render_bounded_read_task(
        "Fix boundary handling",
        "The returned value must preserve the input for the common case.",
        CONTRACT,
    )
    assert "ACCEPTED NEW-PANEL SPECIFICATION" in prompt
    assert "pkg/target.py (12 lines)" in prompt
    assert "pkg/helper.py" not in prompt
    assert "pkg/target.py lines 3-4" in prompt
    assert "def value(x):" in prompt
    for forbidden in ("reference diff", "tests/test_", "pytest", "execution feedback", "Git history"):
        assert forbidden not in prompt.lower()
    for required in ("source_search", "source_view", "source_edit", "finish_edit", "bounded", "minimal edit"):
        assert required.lower() in prompt.lower()


def test_bounded_read_plan_freezes_runtime_and_hashes():
    plan = build_bounded_read_plan(
        "qwen38-task5-alternate-bounded-read-3case-v1",
        "synthetic-slot",
        "Fix boundary handling",
        "Return the input.",
        CONTRACT,
    )
    assert plan.max_model_steps == 16
    assert plan.max_response_tokens == 8192
    assert plan.wall_timeout_seconds == 900
    assert plan.allowed_write_paths == ("pkg/target.py",)
    assert plan.contract_sha256 == hashlib.sha256(
        json.dumps(CONTRACT, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert plan.case_id.startswith("qwen38-task5-alternate-bounded-read-3case-v1:synthetic-slot:")


def test_bounded_read_prompt_rejects_unbounded_or_forbidden_context():
    bad = dict(CONTRACT)
    bad["changed_region_excerpts"] = [{
        "path": "tests/test_x.py",
        "start_line": 1,
        "end_line": 1,
        "text": "assert True",
    }]
    with pytest.raises(ValueError, match="path"):
        render_bounded_read_task("subject", "spec", bad)


def test_dsh_telemetry_preserves_bounded_read_counters_and_assistant_chunks():
    events = [
        {"seq": 0, "type": "session_start", "session_id": "bounded-1"},
        {"seq": 1, "type": "model_request", "prompt_tokens": 10},
        {"seq": 2, "type": "assistant_chunk"},
        {"seq": 3, "type": "tool_call", "tool": "source_view"},
        {"seq": 4, "type": "tool_result", "tool_result_bytes": 123},
        {
            "seq": 5,
            "type": "turn_end",
            "finish_reason": "stop",
            "output_tokens": 5,
            "bounded_read": {
                "read_calls": 1,
                "read_lines": 4,
                "read_chars": 20,
                "edit_count": 0,
                "finish_count": 0,
                "tool_result_bytes": 123,
            },
        },
        {"seq": 6, "type": "session_end"},
    ]
    telemetry = parse_dsh_session("\n".join(json.dumps(event) for event in events) + "\n")
    assert telemetry.assistant_chunks == 1
    assert telemetry.tool_result_bytes == 123
    assert telemetry.read_calls == 1
    assert telemetry.read_lines == 4
    assert telemetry.read_chars == 20
    assert telemetry.edit_count == 0
    assert telemetry.finish_count == 0
