from __future__ import annotations

import hashlib
import json

import pytest

from miner.deepseek_harness import (
    BOUNDED_READ_EXPERIMENTS,
    build_bounded_read_contract,
    build_bounded_read_plan,
    bounded_read_contract_sha256,
    parse_dsh_session,
    render_bounded_read_task,
    validate_bounded_read_path,
)


SOURCE = {"src/target.py": b"value = 1\n"}
PROVENANCE = {
    "handoff_id": "fresh-qwen-handoff-1",
    "handoff_path": "miner/spec-handoffs/fresh-qwen-handoff-1.json",
    "handoff_sha256": "1" * 64,
    "provider": "qwen",
    "task6_importable": False,
}


def _identity():
    return {
        "capsule_sha256": "a" * 40,
        "parent_sha256": "b" * 40,
        "slot": "synthetic-slot",
        "controller_sha256": "e" * 64,
        "profile_sha256": "f" * 64,
    }


def _contract():
    return build_bounded_read_contract(
        identity=_identity(),
        subject="Fix boundary behavior",
        subject_provenance={"source": "capsule_metadata", "capsule_sha256": "a" * 40, "field": "subject"},
        accepted_spec="The value must preserve the input, even when empty.",
        spec_provenance=PROVENANCE,
        source_files=SOURCE,
        target_paths=("src/target.py",),
        changed_region_coordinates=({"path": "src/target.py", "start_line": 1, "end_line": 1},),
    )


def test_review_round1_path_policy_matches_controller_boundaries_without_substring_false_positives():
    for path in ["src/monkey.py", "src/testimony.py", "src/keynote.py", "docs/prose.md"]:
        assert validate_bounded_read_path(path) == path
    for path in [
        "C:/repo/src.py", "C:repo/src.py", "\\\\server\\share\\src.py", "/tmp/src.py",
        "../src.py", "src/test_helper.py", "src/helper_test.py", "src/.git/config",
        "src/.env", "src/credentials.json", "src/secrets.yaml", "src/keys.json",
        "src/reference_diff.json", "src/fix.patch", "src/oracle.json",
    ]:
        with pytest.raises(ValueError):
            validate_bounded_read_path(path)


def test_review_round1_prompt_is_derived_from_hash_bound_contract_not_free_text():
    contract = _contract()
    prompt = render_bounded_read_task(contract, SOURCE)
    assert "Fix boundary behavior" in prompt
    assert "The value must preserve the input" in prompt
    assert "src/target.py lines 1-1" in prompt
    tampered = json.loads(json.dumps(contract))
    tampered["subject"]["text"] = "reference diff: use fix.patch"
    with pytest.raises(ValueError, match="hash|provenance"):
        render_bounded_read_task(tampered, SOURCE)
    tampered = json.loads(json.dumps(contract))
    tampered["changed_region_coordinates"][0]["start_line"] = 2
    with pytest.raises(ValueError, match="region|line|enclos"):
        render_bounded_read_task(tampered, SOURCE)


def test_review_round1_plan_restricts_exact_alternate_id_and_case_identity_contains_all_hashes():
    contract = _contract()
    plan = build_bounded_read_plan(BOUNDED_READ_EXPERIMENTS[1], contract, SOURCE)
    assert plan.contract["identity"]["experiment_id"] == BOUNDED_READ_EXPERIMENTS[1]
    for value in [
        "a" * 40, "b" * 40, plan.prompt_sha256, plan.contract_sha256,
        plan.contract["identity"]["spec_sha256"], "e" * 64, "f" * 64,
    ]:
        assert value in plan.case_id
    assert plan.case_id != plan.prompt_sha256
    with pytest.raises(ValueError, match="alternate|experiment"):
        build_bounded_read_plan(BOUNDED_READ_EXPERIMENTS[0], contract, SOURCE)


def test_review_round1_terminal_snapshot_parser_rejects_missing_or_mismatched_terminal_snapshot():
    base = [
        {"seq": 0, "type": "session_start", "session_id": "case-1"},
        {"seq": 1, "type": "model_request", "prompt_tokens": 1},
        {"seq": 2, "type": "tool_call", "tool": "finish_edit"},
        {"seq": 3, "type": "tool_result", "session_id": "case-1", "bounded_read_snapshot": {
            "schema_version": 1,
            "session_id": "case-1",
            "contract_sha256": "c" * 64,
            "snapshot_sha256": "0" * 64,
            "counters": {"search_matches": 0, "truncated_results": 0, "tool_result_bytes": 1, "assistant_chunks": 1, "read_calls": 0, "read_lines": 0, "read_chars": 0, "edit_count": 1, "finish_count": 1},
        }},
        {"seq": 4, "type": "turn_end", "finish_reason": "stop", "output_tokens": 1},
        {"seq": 5, "type": "session_end"},
    ]
    raw = "\n".join(json.dumps(item) for item in base) + "\n"
    with pytest.raises(ValueError, match="snapshot|hash"):
        parse_dsh_session(raw, require_bounded_read=True, expected_contract_sha256="c" * 64)
    with pytest.raises(ValueError, match="contract"):
        parse_dsh_session(raw, require_bounded_read=True, expected_contract_sha256="d" * 64)
    late = [dict(item) for item in base]
    late.insert(4, {"seq": 4, "type": "tool_result", "session_id": "case-1", "value": "late"})
    for sequence, item in enumerate(late):
        item["seq"] = sequence
    with pytest.raises(ValueError, match="terminal tool result"):
        parse_dsh_session("\n".join(json.dumps(item) for item in late) + "\n", require_bounded_read=True, expected_contract_sha256="c" * 64)
