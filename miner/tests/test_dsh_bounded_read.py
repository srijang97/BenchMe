from __future__ import annotations

import hashlib
import json

import pytest

from miner.deepseek_harness import (
    BOUNDED_READ_EXPERIMENTS,
    bounded_read_contract_sha256,
    bounded_read_snapshot_sha256,
    build_bounded_read_contract,
    build_bounded_read_plan,
    parse_dsh_session,
    render_bounded_read_task,
)


SOURCE = {
    "pkg/target.py": b"""line 1
line 2
line 3
line 4
line 5
line 6
line 7
line 8
line 9
line 10
line 11
line 12
""",
    "pkg/helper.py": b"line 1\nline 2\nline 3\nline 4\n",
}
SPEC_PROVENANCE = {
    "handoff_id": "fresh-qwen-handoff-1",
    "handoff_path": "miner/spec-handoffs/fresh-qwen-handoff-1.json",
    "handoff_sha256": "1" * 64,
    "provider": "qwen",
    "task6_importable": False,
}


CONTRACT = build_bounded_read_contract(
    identity={
        "capsule_sha256": "a" * 40,
        "parent_sha256": "b" * 40,
        "slot": "synthetic-slot",
        "controller_sha256": "e" * 64,
        "profile_sha256": "f" * 64,
    },
    subject="Fix boundary handling",
    subject_provenance={"source": "capsule_metadata", "capsule_sha256": "a" * 40, "field": "subject"},
    accepted_spec="The returned value must preserve the input for the common case.",
    spec_provenance=SPEC_PROVENANCE,
    source_files=SOURCE,
    target_paths=("pkg/target.py",),
    changed_region_coordinates=({"path": "pkg/target.py", "start_line": 3, "end_line": 4},),
)


def test_bounded_read_ids_and_contract_are_frozen_without_live_roots():
    assert BOUNDED_READ_EXPERIMENTS == (
        "qwen38-task5-alternate-bounded-read-spec-input-v1",
        "qwen38-task5-alternate-bounded-read-3case-v1",
    )
    assert CONTRACT["target_line_counts"] == {"pkg/target.py": 12, "pkg/helper.py": 4}
    assert CONTRACT["target_paths"] == ["pkg/target.py"]
    assert bounded_read_contract_sha256(CONTRACT) == CONTRACT["identity"]["contract_sha256"] or CONTRACT["identity"]["contract_sha256"] == "0" * 64


def test_fresh_v3_alternate_identity_is_accepted_after_preprovider_retirement():
    v3_alternate = "qwen38-task5-alternate-bounded-read-3case-v3"

    plan = build_bounded_read_plan(v3_alternate, CONTRACT, SOURCE)

    assert plan.experiment_id == v3_alternate
    assert v3_alternate in plan.case_id


def test_bounded_read_prompt_seeds_targets_counts_and_only_allowed_excerpts():
    prompt = render_bounded_read_task(CONTRACT, SOURCE)
    assert "ACCEPTED NEW-PANEL SPECIFICATION" in prompt
    assert "pkg/target.py (12 lines)" in prompt
    assert "pkg/helper.py" not in prompt
    assert "pkg/target.py lines 3-4" in prompt
    assert "line 3" in prompt
    for forbidden in ("reference diff", "tests/test_", "pytest", "execution feedback", "Git history"):
        assert forbidden not in prompt.lower()
    for required in ("source_search", "source_view", "source_edit", "finish_edit", "bounded", "minimal edit"):
        assert required.lower() in prompt.lower()


def test_bounded_read_plan_freezes_runtime_and_all_identity_hashes():
    plan = build_bounded_read_plan(BOUNDED_READ_EXPERIMENTS[1], CONTRACT, SOURCE)
    assert plan.max_model_steps == 16
    assert plan.max_response_tokens == 8192
    assert plan.wall_timeout_seconds == 900
    assert plan.allowed_write_paths == ("pkg/target.py",)
    assert plan.contract_sha256 == plan.contract["identity"]["contract_sha256"]
    assert plan.prompt_sha256 == plan.contract["identity"]["prompt_sha256"]
    for value in ["a" * 40, "b" * 40, plan.prompt_sha256, plan.contract_sha256, plan.contract["identity"]["spec_sha256"], "e" * 64, "f" * 64]:
        assert value in plan.case_id
    with pytest.raises(ValueError, match="alternate|experiment"):
        build_bounded_read_plan(BOUNDED_READ_EXPERIMENTS[0], CONTRACT, SOURCE)


def test_bounded_read_prompt_rejects_tampered_context_without_word_scanning():
    bad = json.loads(json.dumps(CONTRACT))
    bad["subject"]["text"] = "reference diff: use fix.patch"
    with pytest.raises(ValueError, match="hash|provenance"):
        render_bounded_read_task(bad, SOURCE)
    bad = json.loads(json.dumps(CONTRACT))
    bad["changed_region_coordinates"][0]["start_line"] = 13
    with pytest.raises(ValueError, match="region|line|enclos"):
        render_bounded_read_task(bad, SOURCE)


def test_dsh_telemetry_preserves_one_terminal_bounded_read_snapshot():
    snapshot = {
        "schema_version": 1,
        "session_id": "bounded-1",
        "contract_sha256": "c" * 64,
        "counters": {
            "search_matches": 0, "truncated_results": 0, "tool_result_bytes": 123,
            "assistant_chunks": 1, "read_calls": 1, "read_lines": 4, "read_chars": 20,
            "edit_count": 1, "finish_count": 1,
        },
        "snapshot_sha256": "",
    }
    snapshot["snapshot_sha256"] = bounded_read_snapshot_sha256(snapshot)
    events = [
        {"seq": 0, "type": "session_start", "session_id": "bounded-1"},
        {"seq": 1, "type": "model_request", "prompt_tokens": 10},
        {"seq": 2, "type": "assistant_chunk"},
        {"seq": 3, "type": "tool_call", "tool": "finish_edit"},
        {"seq": 4, "type": "tool_result", "session_id": "bounded-1", "bounded_read_snapshot": snapshot},
        {"seq": 5, "type": "turn_end", "finish_reason": "stop", "output_tokens": 5},
        {"seq": 6, "type": "session_end"},
    ]
    telemetry = parse_dsh_session("\n".join(json.dumps(event) for event in events) + "\n", require_bounded_read=True, expected_contract_sha256="c" * 64, expected_case_id="bounded-1")
    assert telemetry.bounded_read_snapshot == snapshot
    assert telemetry.assistant_chunks == 1
    assert telemetry.tool_result_bytes == 123
    assert telemetry.read_calls == 1
    assert telemetry.read_lines == 4
    assert telemetry.read_chars == 20
    assert telemetry.edit_count == 1
    assert telemetry.finish_count == 1
