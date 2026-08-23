from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from miner import deepseek_harness, prompts
from miner import generate, inference
from miner.deepseek_harness import bounded_read_snapshot_sha256, parse_dsh_session
from miner.qwen_spec_context import (
    ALTERNATE_EXPERIMENT_ID,
    CONTEXT_LIMITS,
    CONTEXT_VERSION,
    LINT_V2_VERSION,
    TOKENIZER_ARTIFACT_SHA256,
    TOKENIZER_IDENTITY,
    TOKENIZER_SHA256,
    PINNED_RECIPE_CANONICAL_SHA256,
    PINNED_RECIPE_PATH,
    PINNED_RECIPE_RAW_SHA256,
    GitBoundSourceBundle,
    PRIOR_VALID_CAPSULES,
    PRIOR_VALID_EXPERIMENTS,
    current_v4_apparatus_hashes,
    load_verified_v4_freeze,
    persist_v4_freeze,
    verify_source_diff_replay,
)


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _multi_hunk_bundle() -> GitBoundSourceBundle:
    parent_lines = [f"line {index}\n" for index in range(1, 16)]
    child_lines = list(parent_lines)
    child_lines[1] = "line two changed\n"
    child_lines[11] = "line twelve changed\n"
    diff = "".join(
        [
            "--- a/pkg/target.py\n",
            "+++ b/pkg/target.py\n",
            "@@ -1,5 +1,5 @@\n",
            " line 1\n",
            "-line 2\n",
            "+line two changed\n",
            " line 3\n",
            " line 4\n",
            " line 5\n",
            "@@ -9,7 +9,7 @@\n",
            " line 9\n",
            " line 10\n",
            " line 11\n",
            "-line 12\n",
            "+line twelve changed\n",
            " line 13\n",
            " line 14\n",
            " line 15\n",
        ]
    )
    parent = "".join(parent_lines).encode("utf-8")
    child = "".join(child_lines).encode("utf-8")
    return GitBoundSourceBundle(
        capsule_sha256="a" * 40,
        parent_sha256="b" * 40,
        child_sha256="a" * 40,
        subject="Distant source changes",
        source_paths=("pkg/target.py",),
        parent_sources={"pkg/target.py": parent},
        child_sources={"pkg/target.py": child},
        parent_file_sha256={"pkg/target.py": hashlib.sha256(parent).hexdigest()},
        child_file_sha256={"pkg/target.py": hashlib.sha256(child).hexdigest()},
        source_diff=diff,
        source_diff_sha256=hashlib.sha256(diff.encode("utf-8")).hexdigest(),
    )


def test_strict_unified_three_replays_distant_hunks_and_rejects_unified_zero():
    bundle = _multi_hunk_bundle()
    assert verify_source_diff_replay(bundle) is True
    bad = bundle.source_diff.replace("@@ -1,5 +1,5 @@", "@@ -2 +2 @@", 1)
    with pytest.raises(ValueError, match="context|unified|hunk"):
        verify_source_diff_replay(bundle, diff_override=bad)
    insufficient = "".join([
        "--- a/pkg/target.py\n", "+++ b/pkg/target.py\n",
        "@@ -7,3 +7,3 @@\n", " line 7\n", "-line 8\n", "+line eight changed\n", " line 9\n",
    ])
    with pytest.raises(ValueError, match="context|unified"):
        verify_source_diff_replay(bundle, diff_override=insufficient)


def _v4_handoff(spec_prompt_sha: str) -> dict[str, object]:
    spec = "The observable value is preserved."
    return {
        "provider": "qwen",
        "task6_importable": False,
        "spec": spec,
        "unclear": False,
        "leaked": False,
        "leak_lint_version": LINT_V2_VERSION,
        "leak_lint_sha256": prompts.SPEC_LEAK_LINT_V2_SHA256,
        "context_version": CONTEXT_VERSION,
        "context_sha256": "2" * 64,
        "spec_prompt_sha256": spec_prompt_sha,
        "dsh_task_prompt_sha256": "0" * 64,
        "spec_sha256": _sha(spec),
        "source_diff_sha256": "3" * 64,
        "freeze_sha256": "4" * 64,
        "provenance_sha256": "5" * 64,
        "capsule_sha256": "a" * 40,
        "parent_sha256": "b" * 40,
        "child_sha256": "a" * 40,
        "source_paths": ["pkg/target.py"],
        "parent_file_sha256": {"pkg/target.py": _sha("value = 1\n")},
        "child_file_sha256": {"pkg/target.py": _sha("value = 2\n")},
        "terminal": True,
        "attempt_count": 1,
        "retry_count": 0,
        "raw_attempt_sha256": "6" * 64,
    }


def _v4_contract() -> dict:
    spec_prompt_sha = "7" * 64
    handoff = _v4_handoff(spec_prompt_sha)
    return deepseek_harness.build_bounded_read_contract(
        identity={
            "capsule_sha256": "a" * 40,
            "parent_sha256": "b" * 40,
            "slot": "small_single",
            "controller_sha256": "8" * 64,
            "profile_sha256": "9" * 64,
        },
        subject="Distant source changes",
        subject_provenance={"source": "capsule_metadata", "capsule_sha256": "a" * 40, "field": "subject"},
        accepted_spec=handoff["spec"],
        spec_provenance={
            "handoff_id": "fresh-v4-handoff",
            "handoff_path": "miner/spec-handoffs/fresh-v4-handoff.json",
            "handoff_sha256": handoff["raw_attempt_sha256"],
            "provider": "qwen",
            "task6_importable": False,
        },
        source_files={"pkg/target.py": b"value = 1\n"},
        target_paths=("pkg/target.py",),
        changed_region_coordinates=({"path": "pkg/target.py", "start_line": 1, "end_line": 1},),
        v4_spec_handoff=handoff,
    )


def test_v4_plan_separates_spec_prompt_and_dsh_task_prompt_hashes_and_dispatches_schema():
    contract = _v4_contract()
    plan = deepseek_harness.build_bounded_read_plan(
        ALTERNATE_EXPERIMENT_ID,
        contract,
        {"pkg/target.py": b"value = 1\n"},
    )
    assert plan.spec_prompt_sha256 == contract["v4_spec_context"]["handoff"]["spec_prompt_sha256"]
    assert plan.dsh_task_prompt_sha256 == _sha(plan.dsh_task_prompt)
    assert plan.spec_prompt_sha256 != plan.dsh_task_prompt_sha256
    assert plan.contract["identity"]["spec_prompt_sha256"] == plan.spec_prompt_sha256
    assert plan.contract["identity"]["dsh_task_prompt_sha256"] == plan.dsh_task_prompt_sha256
    assert plan.contract["schema_version"] == 3

    historical_shape = json.loads(json.dumps(contract))
    historical_shape["schema_version"] = 2
    with pytest.raises(ValueError, match="schema|v4"):
        deepseek_harness.render_bounded_read_task(historical_shape, {"pkg/target.py": b"value = 1\n"})


@pytest.mark.parametrize(
    "field",
    [
        "spec_prompt_sha256",
        "dsh_task_prompt_sha256",
        "context_sha256",
        "source_diff_sha256",
        "freeze_sha256",
        "provenance_sha256",
        "child_sha256",
    ],
)
def test_v4_cross_binding_rejects_each_identity_tamper(field):
    contract = _v4_contract()
    tampered = json.loads(json.dumps(contract))
    tampered["identity"][field] = "f" * (40 if field == "child_sha256" else 64)
    with pytest.raises(ValueError, match="identity|hash|context|v4|schema"):
        deepseek_harness.validate_bounded_read_contract(tampered)


@pytest.mark.parametrize("field", ["capsule_sha256", "parent_sha256", "child_sha256"])
def test_v4_cross_binding_rejects_handoff_source_identity_tamper(field):
    contract = _v4_contract()
    contract["v4_spec_context"]["handoff"][field] = "c" * 40
    with pytest.raises(ValueError, match="identity|capsule|parent|child|v4"):
        deepseek_harness.validate_bounded_read_contract(contract)


def test_v4_cross_binding_rejects_non_active_context_lint_hash():
    contract = _v4_contract()
    contract["v4_spec_context"]["lint_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="lint|identity|hash|v4"):
        deepseek_harness.validate_bounded_read_contract(contract)


def _minimal_freeze() -> dict:
    apparatus, image_digest = current_v4_apparatus_hashes()
    cases = []
    for index, slot in enumerate(("small_single", "large_single", "multi"), 1):
        prompt = f"prompt {index}"
        context = f"context {index}"
        diff = f"--- a/pkg/{index}.py\n+++ b/pkg/{index}.py\n@@ -1,1 +1,1 @@\n-value = 1\n+value = {index}\n"
        cases.append(
            {
                "capsule_sha": f"{index:040x}",
                "parent_sha": f"{index + 3:040x}",
                "child_sha": f"{index:040x}",
                "slot": slot,
                "source_paths": [f"pkg/{index}.py"],
                "represented_paths": [f"pkg/{index}.py"],
                "subject_sha256": "a" * 64,
                "parent_file_sha256": {f"pkg/{index}.py": "b" * 64},
                "child_file_sha256": {f"pkg/{index}.py": "c" * 64},
                "source_diff_sha256": _sha(diff),
                "canonical_reference_diff": diff,
                "context_text": context,
                "spec_prompt": prompt,
                "spec_prompt_sha256": _sha(prompt),
                "dsh_task_prompt_sha256": "0" * 64,
                "context_sha256": _sha(context),
                "tokenizer_sha256": TOKENIZER_SHA256,
                "token_ids_sha256": _sha(json.dumps([11, 22, 33], separators=(",", ":"))),
                "token_ids_count": 3,
                "token_ids": [11, 22, 33],
                "exact_messages_sha256": "e" * 64,
                "chat_template_sha256": "f" * 64,
                "provenance_sha256": "0" * 64,
                "lint_version": LINT_V2_VERSION,
                "lint_sha256": "1" * 64,
                "prompt_tokens": 3,
                "source_lines": 1,
                "source_bytes": len(context),
                "selected_regions": [[f"pkg/{index}.py", 1, 1, "hunk", "<test>"]],
                "truncated": False,
            }
        )
    record = {
        "schema_version": 2,
        "context_version": CONTEXT_VERSION,
        "spec_input_experiment_id": "qwen38-task5-alternate-bounded-read-spec-input-v4",
        "alternate_experiment_id": ALTERNATE_EXPERIMENT_ID,
        "controller_sha256": apparatus["generation_controller"],
        "profile_sha256": apparatus["profile"],
        "tokenizer_identity": dict(TOKENIZER_IDENTITY),
        "tokenizer_sha256": TOKENIZER_SHA256,
        "tokenizer_artifact_sha256": TOKENIZER_ARTIFACT_SHA256,
        "caps": dict(CONTEXT_LIMITS),
        "apparatus_hashes": apparatus,
        "image_digest": image_digest,
        "fresh_selection": {"excluded_capsules": sorted(PRIOR_VALID_CAPSULES), "excluded_experiments": sorted(PRIOR_VALID_EXPERIMENTS), "prior_outcome_identities": []},
        "cases": cases,
    }
    record["freeze_sha256"] = _sha(json.dumps(record, sort_keys=True, separators=(",", ":")))
    return record


def test_freeze_loader_rejects_schema1_and_stale_apparatus_before_provider(tmp_path):
    record = _minimal_freeze()
    record["schema_version"] = 1
    record["freeze_sha256"] = _sha(json.dumps({k: v for k, v in record.items() if k != "freeze_sha256"}, sort_keys=True, separators=(",", ":")))
    path = tmp_path / "freeze.json"
    persist_v4_freeze(path, record)
    with pytest.raises(ValueError, match="schema|active|freeze"):
        load_verified_v4_freeze(path, experiment_id=ALTERNATE_EXPERIMENT_ID)
    stale = json.loads(json.dumps(record))
    stale["schema_version"] = 2
    stale["apparatus_hashes"] = {"miner/generate.py": "0" * 64}
    stale["freeze_sha256"] = _sha(json.dumps({k: v for k, v in stale.items() if k != "freeze_sha256"}, sort_keys=True, separators=(",", ":")))
    path2 = tmp_path / "stale.json"
    path2.write_text(json.dumps(stale), encoding="utf-8")
    with pytest.raises(ValueError, match="apparatus|hash|prereg"):
        load_verified_v4_freeze(path2, experiment_id=ALTERNATE_EXPERIMENT_ID)


def test_terminal_snapshot_binds_both_prompt_hashes():
    snapshot = {
        "schema_version": 1,
        "session_id": "case-v4",
        "contract_sha256": "c" * 64,
        "spec_prompt_sha256": "7" * 64,
        "dsh_task_prompt_sha256": "8" * 64,
        "counters": {"search_matches": 0, "truncated_results": 0, "tool_result_bytes": 1, "assistant_chunks": 1, "read_calls": 0, "read_lines": 0, "read_chars": 0, "edit_count": 1, "finish_count": 1},
        "snapshot_sha256": "",
    }
    snapshot["snapshot_sha256"] = bounded_read_snapshot_sha256(snapshot)
    events = [
        {"seq": 0, "type": "session_start", "session_id": "case-v4"},
        {"seq": 1, "type": "model_request", "prompt_tokens": 1},
        {"seq": 2, "type": "tool_call", "tool": "finish_edit"},
        {"seq": 3, "type": "tool_result", "session_id": "case-v4", "bounded_read_snapshot": snapshot},
        {"seq": 4, "type": "turn_end", "finish_reason": "stop", "output_tokens": 1},
        {"seq": 5, "type": "session_end"},
    ]
    raw = "\n".join(json.dumps(item) for item in events) + "\n"
    telemetry = parse_dsh_session(raw, require_bounded_read=True, expected_contract_sha256="c" * 64, expected_case_id="case-v4", expected_spec_prompt_sha256="7" * 64, expected_dsh_task_prompt_sha256="8" * 64)
    assert telemetry.bounded_read_snapshot == snapshot
    with pytest.raises(ValueError, match="prompt"):
        parse_dsh_session(raw, require_bounded_read=True, expected_contract_sha256="c" * 64, expected_spec_prompt_sha256="f" * 64, expected_dsh_task_prompt_sha256="8" * 64)


def _rehash_freeze(record):
    record["freeze_sha256"] = _sha(
        json.dumps(
            {key: value for key, value in record.items() if key != "freeze_sha256"},
            sort_keys=True,
            separators=(",", ":"),
        )
    )
    return record


@pytest.mark.parametrize("field", ["spec_input_experiment_id", "alternate_experiment_id"])
def test_freeze_loader_requires_both_active_v4_experiment_ids(field, tmp_path):
    record = _minimal_freeze()
    record[field] = "qwen38-task5-alternate-bounded-read-3case-v3"
    _rehash_freeze(record)
    path = tmp_path / f"missing-{field}.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    requested = ALTERNATE_EXPERIMENT_ID if field == "spec_input_experiment_id" else "qwen38-task5-alternate-bounded-read-spec-input-v4"
    with pytest.raises(ValueError, match="experiment|active|freeze"):
        load_verified_v4_freeze(path, experiment_id=requested)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("prompt_tokens", -1),
        ("prompt_tokens", True),
        ("token_ids_count", -1),
        ("token_ids_count", False),
        ("prompt_tokens", 2),
        ("token_ids_count", 2),
        ("token_ids", None),
        ("token_ids", [11, True, 33]),
        ("token_ids", [11, 22]),
        ("token_ids_sha256", "0" * 64),
    ],
)
def test_freeze_loader_rejects_invalid_prompt_and_token_id_bindings(field, value, tmp_path):
    record = _minimal_freeze()
    record["cases"][0][field] = value
    _rehash_freeze(record)
    path = tmp_path / f"invalid-{field}-{str(value).replace(' ', '_')}.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="token|prompt|count|freeze"):
        load_verified_v4_freeze(path, experiment_id=ALTERNATE_EXPERIMENT_ID)


def test_v4_recipe_canonical_mismatch_fails_before_chat_template():
    recipe = inference.load_recipe(
        Path(generate.ROOT) / "recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json"
    )
    wrong_recipe = replace(
        recipe,
        recipe_hash="5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80",
    )

    class CountingTokenizer:
        benchme_tokenizer_identity = dict(TOKENIZER_IDENTITY)
        benchme_tokenizer_artifact_sha256 = TOKENIZER_ARTIFACT_SHA256
        chat_template = "<template>"

        def __init__(self):
            self.calls = 0

        def apply_chat_template(self, *args, **kwargs):
            self.calls += 1
            return [11, 22, 33]

    tokenizer = CountingTokenizer()
    attestation = {
        "identity": dict(TOKENIZER_IDENTITY),
        "artifact_sha256": TOKENIZER_ARTIFACT_SHA256,
        "revision": TOKENIZER_IDENTITY["model_revision"],
        "chat_template_sha256": _sha(tokenizer.chat_template),
    }
    with pytest.raises(ValueError, match="recipe"):
        from miner.qwen_spec_context import count_pinned_qwen_tokens, TokenizerMismatch
        count_pinned_qwen_tokens(
            tokenizer,
            wrong_recipe,
            "Describe the behavior.",
            tokenizer_attestation=attestation,
        )
    assert tokenizer.calls == 0


def test_v4_provider_rejects_wrong_recipe_before_client_construction(monkeypatch):
    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "http://internal.invalid")
    client_calls = []

    def forbidden_client(*args, **kwargs):
        client_calls.append((args, kwargs))
        raise AssertionError("Qwen client must not be constructed")

    monkeypatch.setattr(generate.qwen, "QwenClient", forbidden_client)
    wrong_path = Path(generate.ROOT) / "recipes/qwen3.8-27b-bf16-nonthinking-v2.json"
    with pytest.raises(ValueError, match="recipe"):
        generate._start_qwen_run(
            str(wrong_path),
            ALTERNATE_EXPERIMENT_ID,
            jobs=1,
        )
    assert client_calls == []


def test_active_v4_recipe_identity_and_raw_hash_are_preregistered():
    assert TOKENIZER_IDENTITY["recipe_canonical_sha256_nonthinking"] == PINNED_RECIPE_CANONICAL_SHA256
    assert hashlib.sha256(PINNED_RECIPE_PATH.read_bytes()).hexdigest() == PINNED_RECIPE_RAW_SHA256
