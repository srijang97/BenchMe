from __future__ import annotations

import copy
import hashlib
import importlib
import importlib.util
import json
from typing import Any

import pytest


EXPERIMENT = "opencode-go-census-v1"
PLAN_SHA = "d" * 64
EMPTY_SHA = hashlib.sha256(b"").hexdigest()
FAMILIES = ("spec", "alternate", "semantic")
NATIVE_TOOLS = frozenset({"read", "glob", "grep", "edit"})


def _key(capsule: str, family: str, sample: int = 1) -> dict[str, Any]:
    return {
        "experiment_id": EXPERIMENT,
        "capsule_sha": capsule * 40,
        "family": family,
        "sample_index": sample,
    }


SCHEDULE = (
    _key("a", "spec"),
    _key("b", "spec"),
    _key("a", "alternate", 1),
    _key("a", "alternate", 2),
    _key("a", "semantic", 1),
    _key("a", "semantic", 2),
)


def _logical_id(key: dict[str, Any]) -> str:
    return ":".join(
        (
            key["experiment_id"],
            key["capsule_sha"],
            key["family"],
            str(key["sample_index"]),
        )
    )


def _terminal(
    key: dict[str, Any],
    *,
    terminal_status: str = "completed",
    structural_status: str = "changed",
    session_id: str,
    accepted_spec: str | None = None,
    spec_validation_reason: str | None = None,
    spec_leaks: list[str] | None = None,
    steps: int | None = 2,
    tool_calls: int | None = 1,
    session_latency: float | None = 1.5,
    controller_wall: float | None = 2.0,
    internal_retries: int | None = 0,
    cost: float | None = 0.25,
) -> dict[str, Any]:
    return {
        **key,
        "terminal": True,
        "terminal_status": terminal_status,
        "apparatus_status": "clean",
        "structural_status": structural_status,
        "substantive_status": "not_run",
        "hidden_status": "not_run",
        "plan_sha256": PLAN_SHA,
        "attempt_count": 1,
        "retry_count": 0,
        "session_id": session_id,
        "steps": steps,
        "tool_calls": tool_calls,
        "tokens": {
            "input": 10,
            "output": 20,
            "reasoning": 0,
            "cache": {"read": 30, "write": 0},
        },
        "session_latency": session_latency,
        "controller_run_wall_seconds": controller_wall,
        "internal_retry_count": internal_retries,
        "request_ids": None,
        "provider_revision": None,
        "sampling_parameters": None,
        "seed": None,
        "cost": cost,
        "accepted_spec": accepted_spec,
        "spec_validation_reason": spec_validation_reason,
        "spec_leaks": [] if spec_leaks is None else spec_leaks,
    }


def _launch(key: dict[str, Any], signal_id: str, physical: str) -> dict[str, Any]:
    quota = signal_id != "assistant_result"
    return {
        "signal_id": signal_id,
        "returncode": 429 if quota else 0,
        "stdout_length": 0,
        "stdout_sha256": EMPTY_SHA,
        "stderr_length": 0,
        "stderr_sha256": EMPTY_SHA,
        "export_length": 0,
        "export_sha256": EMPTY_SHA,
        "patch_length": 0,
        "patch_sha256": EMPTY_SHA,
        "assistant_valid": not quota,
        "session_patch_valid": False,
        "logical_id": _logical_id(key),
        "plan_sha256": PLAN_SHA,
        "stage": key["family"],
        "physical_identity": physical,
    }


def _session(key: dict[str, Any], session_id: str, *, missing: bool = False) -> dict[str, Any]:
    row = {
        **key,
        "session_id": session_id,
        "steps": None if missing else 2,
        "tool_calls": None if missing else 1,
        "tokens": None if missing else {
            "input": 10,
            "output": 20,
            "reasoning": 0,
            "cache": {"read": 30, "write": 0},
        },
        "session_created": None if missing else 100.0,
        "session_updated": None if missing else 101.5,
        "session_latency": None if missing else 1.5,
        "controller_run_wall_seconds": None if missing else 2.0,
        "internal_retry_count": None if missing else 0,
        "request_ids": None,
        "provider_revision": None,
        "sampling_parameters": None,
        "seed": None,
    }
    return row


def _candidate(key: dict[str, Any], base: str, physical: str) -> dict[str, Any]:
    return {
        **key,
        "candidate_base": base,
        "candidate_base_revision": key["capsule_sha"],
        "candidate_base_tree_sha256": "t" * 64,
        "candidate_patch": f"candidates/{key['family']}/{key['capsule_sha']}/{key['sample_index']}/candidate.patch",
        "candidate_patch_sha256": "c" * 64,
        "candidate_source_paths": ["src/value.py"],
        "physical_identity": physical,
        "plan_sha256": PLAN_SHA,
    }


def _guard(key: dict[str, Any], session_id: str, call_id: str, decision: str, tool: str) -> dict[str, Any]:
    row = {
        "schema_version": 1,
        "event": "guard_decision",
        "decision": decision,
        "tool": tool if decision == "allow" or tool in NATIVE_TOOLS else "<unknown>",
        "session_id": session_id,
        "call_id": call_id,
        "reason": "fixture",
        "logical_key": _logical_id(key),
    }
    if decision == "allow":
        row["path"] = "src/value.py"
    else:
        row["path_sha256"] = None
    return row


def _fixture_inputs() -> dict[str, Any]:
    spec_a, spec_b, alt_1, alt_2, sem_1, _sem_2 = SCHEDULE
    terminals = [
        _terminal(
            spec_a,
            structural_status="valid",
            session_id="session-spec-a",
            accepted_spec="behavioural specification",
            spec_validation_reason="valid",
            steps=1,
            tool_calls=0,
            cost=0.1,
        ),
        _terminal(
            spec_b,
            terminal_status="spec_unusable",
            structural_status="unusable_spec",
            session_id="session-spec-b",
            accepted_spec=None,
            spec_validation_reason="leakage",
            spec_leaks=["reference_diff"],
            steps=1,
            tool_calls=0,
            cost=0.1,
        ),
        _terminal(
            alt_1,
            structural_status="changed",
            session_id="session-alt-1",
            steps=3,
            tool_calls=4,
            cost=0.3,
        ),
        _terminal(
            alt_2,
            structural_status="no_change",
            session_id="session-alt-2",
            session_latency=None,
            controller_wall=None,
            internal_retries=None,
            cost=None,
        ),
        _terminal(
            sem_1,
            structural_status="changed",
            session_id="session-sem-1",
            steps=4,
            tool_calls=5,
            cost=0.4,
        ),
    ]
    physical = [
        {"physical_run_id": "run-" + "1" * 32, "plan_sha256": PLAN_SHA},
        {"physical_run_id": "run-" + "2" * 32, "plan_sha256": PLAN_SHA},
    ]
    launches = [
        _launch(spec_a, "assistant_result", "physical-spec-a"),
        _launch(spec_b, "assistant_result", "physical-spec-b"),
        _launch(alt_1, "assistant_result", "physical-alt-1"),
        _launch(alt_2, "assistant_result", "physical-alt-2"),
        _launch(sem_1, "assistant_result", "physical-sem-1"),
        _launch(SCHEDULE[-1], "weekly_quota", "physical-sem-2-quota"),
    ]
    accepted_attempts = [
        {**key, "plan_sha256": PLAN_SHA, "attempt_count": 1, "retry_count": 0, "physical_identity": physical}
        for key, physical in (
            (spec_a, "physical-spec-a"),
            (spec_b, "physical-spec-b"),
            (alt_1, "physical-alt-1"),
            (alt_2, "physical-alt-2"),
            (sem_1, "physical-sem-1"),
        )
    ]
    sessions = [
        _session(spec_a, "session-spec-a"),
        _session(spec_b, "session-spec-b"),
        _session(alt_1, "session-alt-1"),
        _session(alt_2, "session-alt-2", missing=True),
        _session(sem_1, "session-sem-1"),
    ]
    candidates = [
        _candidate(alt_1, "parent", "physical-alt-1"),
        _candidate(sem_1, "gold", "physical-sem-1"),
    ]
    guards = [
        _guard(alt_1, "session-alt-1", "call-1", "allow", "read"),
        _guard(alt_1, "session-alt-1", "call-2", "allow", "edit"),
        _guard(alt_1, "session-alt-1", "call-3", "deny", "bash"),
        _guard(sem_1, "session-sem-1", "call-4", "allow", "read"),
    ]
    validations = [
        {**alt_1, "status": "survived", "validator_run_id": "validation-1"},
        {**sem_1, "status": "killed:regression", "validator_run_id": "validation-1"},
    ]
    controls = [
        {"capsule_sha": alt_1["capsule_sha"], "control": "NULL", "observation": 1, "status": "killed"},
        {"capsule_sha": alt_1["capsule_sha"], "control": "GOLD", "observation": 1, "status": "survived"},
        {
            "capsule_sha": sem_1["capsule_sha"],
            "control": "GOLD",
            "observation": 2,
            "status": "apparatus:unstable_test_identity",
        },
    ]
    costs = [
        {**spec_a, "exported_cost": 0.1, "currency": "USD"},
        {**alt_1, "exported_cost": 0.3, "currency": "USD"},
        {**sem_1, "exported_cost": 0.4, "currency": "USD"},
    ]
    archive = [
        {"path": "records.jsonl", "size": 120, "sha256": "e" * 64, "evidence_class": "terminal"},
        {"path": "launch-attempts.jsonl", "size": 240, "sha256": "f" * 64, "evidence_class": "launch"},
        {"path": "physical-runs.jsonl", "size": 80, "sha256": "0" * 64, "evidence_class": "physical-run"},
    ]
    matched = [
        {
            "arm": "claude",
            "logical_key": _logical_id(alt_1),
            "harness": "claude-direct",
            "denominator_basis": "historical alternate schedule",
        },
        {
            "arm": "claude",
            "logical_key": _logical_id(sem_1),
            "harness": "claude-direct",
            "denominator_basis": "historical semantic schedule",
        },
        {
            "arm": "opencode_30",
            "logical_key": _logical_id(alt_1),
            "harness": "opencode-go-full30",
            "denominator_basis": "30-capsule pilot schedule",
        },
        {
            "arm": "opencode_30",
            "logical_key": _logical_id(sem_1),
            "harness": "opencode-go-full30",
            "denominator_basis": "30-capsule pilot schedule",
        },
    ]
    return {
        "scheduled_rows": copy.deepcopy(SCHEDULE),
        "terminal_rows": terminals,
        "launch_attempt_rows": launches,
        "accepted_attempt_rows": accepted_attempts,
        "physical_run_rows": physical,
        "guard_rows": guards,
        "session_rows": sessions,
        "candidate_rows": candidates,
        "validation_rows": validations,
        "control_rows": controls,
        "cost_rows": costs,
        "archive_rows": archive,
        "matched_baseline_rows": matched,
    }


def _report_module():
    module_spec = importlib.util.find_spec("miner.opencode_census_report")
    assert module_spec is not None, "report implementation module is not present"
    return importlib.import_module("miner.opencode_census_report")


def _make_report():
    module = _report_module()
    return module, module.build_report(**_fixture_inputs())


def test_report_separates_itt_structural_quota_safety_spec_and_generation_denominators():
    _module, report = _make_report()

    assert report["itt"] == {
        "denominator": {"spec": 2, "alternate": 2, "semantic": 2, "total": 6},
        "terminal": {"spec": 2, "alternate": 2, "semantic": 1, "total": 5},
        "untouched": {"spec": 0, "alternate": 0, "semantic": 1, "total": 1},
    }
    assert report["structural"]["denominator"] == {
        "spec": 2,
        "alternate": 2,
        "semantic": 1,
        "total": 5,
    }
    assert report["structural"]["measured"] == {
        "spec": 2,
        "alternate": 2,
        "semantic": 1,
        "total": 5,
    }
    assert report["quota"]["denominator"]["launch_attempts"] == 6
    assert report["quota"]["signals"]["http_429"] == 0
    assert report["quota"]["signals"]["weekly_quota"] == 1
    assert report["quota"]["pauses"] == {"spec": 0, "alternate": 0, "semantic": 1, "total": 1}
    assert report["quota"]["untouched"] == {"spec": 0, "alternate": 0, "semantic": 1, "total": 1}
    assert report["safety"]["denominator"]["terminal_rows"] == 5
    assert report["safety"]["denied_attempts"] == 1
    assert report["spec"]["denominator"] == {"spec": 2, "total": 2}
    assert report["spec"]["usable"] == {"spec": 1, "total": 1}
    assert report["spec"]["unusable"] == {"spec": 1, "total": 1}
    assert report["spec"]["leakage"] == {"spec": 1, "total": 1}
    assert report["generation"]["denominator"] == {
        "alternate": 2,
        "semantic": 2,
        "total": 4,
    }
    assert report["generation"]["non_empty"] == {"alternate": 1, "semantic": 1, "total": 2}
    assert report["generation"]["no_change"] == {"alternate": 1, "semantic": 0, "total": 1}
    assert report["generation"]["missing"] == {"alternate": 0, "semantic": 1, "total": 1}
    assert report["attempts"] == {
        "denominator": {"spec": 2, "alternate": 2, "semantic": 1, "total": 5},
        "missing": {"spec": 0, "alternate": 0, "semantic": 1, "total": 1},
        "retry_count": 0,
    }


def test_report_preserves_tool_telemetry_cost_validation_controls_matched_and_archive_data():
    module, report = _make_report()

    assert report["tool"] == {
        "denominator": {"guard_decisions": 4, "sessions": 5},
        "allowed": 3,
        "denied": 1,
        "disallowed_attempts": 1,
        "tool_calls": {"spec": 0, "alternate": 5, "semantic": 5, "total": 10},
    }
    assert report["telemetry"]["unavailable"] == {
        "provider_revision": None,
        "sampling_parameters": None,
        "seed": None,
        "request_ids": None,
    }
    assert report["telemetry"]["steps"]["sum"] == 11
    assert report["telemetry"]["steps"]["missing"] == 0
    assert report["telemetry"]["latency_seconds"]["missing"] == 1
    assert report["cost"]["denominator"]["cost_rows"] == 3
    assert report["cost"]["total_exported"] == pytest.approx(0.8)
    assert report["cost"]["missing"] == {"spec": 1, "alternate": 1, "semantic": 1, "total": 3}
    assert report["validation"]["denominator"] == {"alternate": 2, "semantic": 2, "total": 4}
    assert report["validation"]["observed"] == {"alternate": 1, "semantic": 1, "total": 2}
    assert report["validation"]["status_counts"] == {"killed:regression": 1, "survived": 1}
    assert report["validation"]["controls"]["denominator"] == 3
    assert report["validation"]["controls"]["unstable_identities"] == 1
    assert report["matched"]["denominator"] == {"claude": 2, "opencode_30": 2}
    assert report["matched"]["shared_keys"] == 2
    assert report["matched"]["arms"]["claude"]["harness"] == "claude-direct"
    assert report["matched"]["arms"]["opencode_30"]["denominator_basis"] == "30-capsule pilot schedule"
    assert [entry["path"] for entry in report["archive_inventory"]] == [
        "launch-attempts.jsonl",
        "physical-runs.jsonl",
        "records.jsonl",
    ]
    assert all(set(entry) == {"path", "size", "sha256", "evidence_class"} for entry in report["archive_inventory"])
    assert module.to_json_bytes(report) == module.to_json_bytes(report)


@pytest.mark.parametrize(
    ("collection", "mutation", "message"),
    [
        ("terminal_rows", "duplicate", "duplicate"),
        ("archive_rows", "secret", "secret"),
        ("validation_rows", "claim", "adjudication"),
        ("validation_rows", "status_claim", "claim"),
        ("validation_rows", "unknown_status", "unknown"),
        ("terminal_rows", "malformed", "malformed"),
        ("terminal_rows", "missing_plan", "plan"),
        ("accepted_attempt_rows", "missing_plan", "plan"),
        ("launch_attempt_rows", "missing_plan", "plan"),
        ("physical_run_rows", "missing_plan", "plan"),
    ],
)
def test_report_rejects_duplicate_order_malformed_secret_and_adjudication_input(
    collection: str, mutation: str, message: str
):
    module = _report_module()
    inputs = _fixture_inputs()
    changed = copy.deepcopy(inputs[collection])
    if mutation == "duplicate":
        changed.append(copy.deepcopy(changed[0]))
    elif mutation == "reordered":
        changed[0], changed[1] = changed[1], changed[0]
    elif mutation == "secret":
        changed[0]["api_key"] = "must-not-be-serialized"
    elif mutation == "claim":
        changed[0]["correct_alternate"] = True
    elif mutation == "status_claim":
        changed[0]["status"] = "correct"
    elif mutation == "unknown_status":
        changed[0]["status"] = "mystery"
    elif mutation == "missing_plan":
        changed[0].pop("plan_sha256")
    else:
        changed[0]["sample_index"] = "one"
    inputs[collection] = changed

    with pytest.raises(ValueError, match=message):
        module.build_report(**inputs)


def test_report_allows_survived_only_as_unchanged_validator_status_and_never_emits_claims():
    module, report = _make_report()

    assert report["validation"]["status_counts"] == {"killed:regression": 1, "survived": 1}
    assert "survived" not in report["generation"]["status_counts"]
    encoded = module.to_json_bytes(report).decode("utf-8").casefold()
    for forbidden in ("correct_alternate", "meaningful_mutant", "quality_pass", "correctness", "meaningfulness"):
        assert forbidden not in encoded
    assert "behavioural specification" not in encoded


def test_report_is_deterministic_and_rejects_unknown_identity_and_archive_hash_drift():
    module = _report_module()
    first_inputs = _fixture_inputs()
    second_inputs = copy.deepcopy(first_inputs)
    for rows in second_inputs.values():
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    row_copy = dict(reversed(list(row.items())))
                    row.clear()
                    row.update(row_copy)
    first = module.build_report(**first_inputs)
    second = module.build_report(**second_inputs)
    assert module.to_json_bytes(first) == module.to_json_bytes(second)

    unknown = _fixture_inputs()
    unknown["terminal_rows"][0]["capsule_sha"] = "z" * 40
    with pytest.raises(ValueError, match="unknown"):
        module.build_report(**unknown)

    bad_archive = _fixture_inputs()
    bad_archive["archive_rows"][0]["sha256"] = "not-a-sha"
    with pytest.raises(ValueError, match="archive"):
        module.build_report(**bad_archive)


def test_report_rejects_survived_outside_validator_status_and_unknown_control_capsule():
    module = _report_module()

    nonvalidator = _fixture_inputs()
    nonvalidator["terminal_rows"][0]["substantive_status"] = "survived"
    with pytest.raises(ValueError, match="survived"):
        module.build_report(**nonvalidator)

    unknown_control = _fixture_inputs()
    unknown_control["control_rows"][0]["capsule_sha"] = "z" * 40
    with pytest.raises(ValueError, match="unknown"):
        module.build_report(**unknown_control)


def test_report_preserves_supplied_cost_currency_and_rejects_mixed_currencies():
    module = _report_module()
    euros = _fixture_inputs()
    for row in euros["cost_rows"]:
        row["currency"] = "EUR"
    assert module.build_report(**euros)["cost"]["currency"] == "EUR"

    mixed = _fixture_inputs()
    mixed["cost_rows"][1]["currency"] = "EUR"
    with pytest.raises(ValueError, match="currency"):
        module.build_report(**mixed)


def test_report_normalizes_runner_empty_unavailable_request_ids_to_explicit_null():
    module = _report_module()
    inputs = _fixture_inputs()
    for row in inputs["terminal_rows"]:
        row["request_ids"] = []
        row["request_id_source"] = "not_exposed_by_opencode_1.18.15"
    for row in inputs["session_rows"]:
        row["request_ids"] = []
        row["request_id_source"] = "not_exposed_by_opencode_1.18.15"

    assert module.build_report(**inputs)["telemetry"]["unavailable"]["request_ids"] is None


def test_report_rejects_raw_model_text_even_when_it_contains_no_credential():
    module = _report_module()
    inputs = _fixture_inputs()
    inputs["terminal_rows"][0]["final_text"] = "raw model response"

    with pytest.raises(ValueError, match="raw"):
        module.build_report(**inputs)


def test_report_rejects_credential_metadata_fields_with_suffixes():
    module = _report_module()
    inputs = _fixture_inputs()
    inputs["archive_rows"][0]["credential_value"] = "must-not-escape"

    with pytest.raises(ValueError, match="secret"):
        module.build_report(**inputs)


def test_report_rejects_mixed_experiment_identities_in_the_schedule():
    module = _report_module()
    schedule = list(SCHEDULE)
    schedule[1] = {**schedule[1], "experiment_id": "other-experiment"}

    with pytest.raises(ValueError, match="experiment"):
        module.build_report(scheduled_rows=schedule)


def test_report_accepts_legacy_patchrunner_control_sha_and_provenance_fields():
    module = _report_module()
    inputs = _fixture_inputs()
    for row in inputs["control_rows"]:
        row["sha"] = row.pop("capsule_sha")
        row["provenance"] = row.pop("control")

    assert module.build_report(**inputs)["validation"]["controls"]["denominator"] == 3


def test_report_maps_guard_sessions_from_terminal_rows_when_session_rows_are_absent():
    module = _report_module()
    inputs = _fixture_inputs()
    for row in inputs["guard_rows"]:
        row.pop("logical_key")
    inputs["session_rows"] = []

    result = module.build_report(**inputs)
    assert result["tool"]["denominator"] == {"guard_decisions": 4, "sessions": 5}


def test_report_joins_legacy_validation_rows_to_exact_candidate_patch_paths():
    module = _report_module()
    inputs = _fixture_inputs()
    candidate_by_key = {row["family"]: row for row in inputs["candidate_rows"]}
    for row in inputs["validation_rows"]:
        candidate = candidate_by_key[row["family"]]
        for name in ("experiment_id", "capsule_sha", "family", "sample_index", "logical_key"):
            row.pop(name, None)
        row["patch_path"] = candidate["candidate_patch"]
        row["sha"] = candidate["candidate_base_revision"]
        row["provenance"] = "opencode-census"

    assert module.build_report(**inputs)["validation"]["observed"] == {
        "alternate": 1,
        "semantic": 1,
        "total": 2,
    }


def test_report_keeps_baseline_plan_hashes_arm_local():
    module = _report_module()
    inputs = _fixture_inputs()
    for index, row in enumerate(inputs["matched_baseline_rows"]):
        row["plan_sha256"] = ("a" if index < 2 else "b") * 64

    result = module.build_report(**inputs)
    assert result["matched"]["shared_keys"] == 2
    assert result["matched"]["arms"]["claude"]["plan_hashes"] == ["a" * 64]
    assert result["matched"]["arms"]["opencode_30"]["plan_hashes"] == ["b" * 64]


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("schema_version", "schema"),
        ("extra_field", "field"),
        ("missing_reason", "field"),
        ("noncanonical_path", "path"),
    ],
)
def test_report_rejects_guard_schema_drift_and_noncanonical_fields(mutation: str, message: str):
    module = _report_module()
    inputs = _fixture_inputs()
    row = inputs["guard_rows"][0]
    if mutation == "schema_version":
        row["schema_version"] = 2
    elif mutation == "extra_field":
        row["unexpected"] = "not part of guard evidence"
    elif mutation == "missing_reason":
        row.pop("reason")
    else:
        row["path"] = "./src/value.py"

    with pytest.raises(ValueError, match=message):
        module.build_report(**inputs)


@pytest.mark.parametrize("path", ["../value.py", "/workspace/src/value.py", r"src\value.py", "src//value.py"])
def test_report_rejects_guard_paths_outside_the_canonical_in_repo_boundary(path: str):
    module = _report_module()
    inputs = _fixture_inputs()
    inputs["guard_rows"][0]["path"] = path

    with pytest.raises(ValueError, match="path"):
        module.build_report(**inputs)


def test_report_rejects_a_disallowed_tool_in_an_allow_guard_decision():
    module = _report_module()
    inputs = _fixture_inputs()
    inputs["guard_rows"][0]["tool"] = "bash"

    with pytest.raises(ValueError, match="tool|allow"):
        module.build_report(**inputs)


def test_report_rejects_guard_identity_disagreement_with_its_session():
    module = _report_module()
    inputs = _fixture_inputs()
    inputs["guard_rows"][0]["logical_key"] = _logical_id(SCHEDULE[3])

    with pytest.raises(ValueError, match="identit"):
        module.build_report(**inputs)


@pytest.mark.parametrize("field", ["returncode", "assistant_valid", "session_patch_valid"])
def test_report_requires_quota_launches_to_have_nonzero_return_and_invalid_flags(field: str):
    module = _report_module()
    inputs = _fixture_inputs()
    quota = inputs["launch_attempt_rows"][-1]
    quota[field] = 0 if field == "returncode" else True

    with pytest.raises(ValueError, match="quota"):
        module.build_report(**inputs)


def test_report_allows_multiple_quota_pauses_but_only_one_assistant_result_per_key():
    module = _report_module()
    inputs = _fixture_inputs()
    inputs["launch_attempt_rows"].append(
        _launch(SCHEDULE[-1], "monthly_quota", "physical-sem-2-quota-2")
    )

    result = module.build_report(**inputs)
    assert result["quota"]["denominator"]["launch_attempts"] == 7
    assert result["quota"]["pauses"] == {"spec": 0, "alternate": 0, "semantic": 2, "total": 2}
    assert result["quota"]["accepted"]["semantic"] == 1

    duplicate = copy.deepcopy(inputs)
    duplicate["launch_attempt_rows"].append(
        _launch(SCHEDULE[2], "assistant_result", "physical-alt-1-duplicate")
    )
    with pytest.raises(ValueError, match="assistant_result|logical"):
        module.build_report(**duplicate)


def test_report_requires_the_frozen_schedule_and_checks_schedule_plan_binding():
    module = _report_module()

    missing = _fixture_inputs()
    missing.pop("scheduled_rows")
    with pytest.raises(ValueError, match="scheduled_rows"):
        module.build_report(**missing)

    mismatched = _fixture_inputs()
    mismatched["scheduled_rows"][0]["plan_sha256"] = "e" * 64
    with pytest.raises(ValueError, match="plan"):
        module.build_report(**mismatched)


def test_report_canonicalizes_completion_order_by_the_frozen_schedule():
    module = _report_module()
    expected_inputs = _fixture_inputs()
    completed_inputs = copy.deepcopy(expected_inputs)
    for field in (
        "terminal_rows",
        "accepted_attempt_rows",
        "launch_attempt_rows",
        "guard_rows",
        "session_rows",
        "candidate_rows",
        "validation_rows",
        "cost_rows",
        "matched_baseline_rows",
    ):
        completed_inputs[field] = list(reversed(completed_inputs[field]))

    expected = module.build_report(**expected_inputs)
    observed = module.build_report(**completed_inputs)
    assert module.to_json_bytes(observed) == module.to_json_bytes(expected)


def test_report_exposes_separate_model_output_and_applicability_denominators():
    _module, report = _make_report()

    assert report["model_output"] == {
        "denominator": {"spec": 2, "alternate": 2, "semantic": 2, "total": 6},
        "observed": {"spec": 2, "alternate": 2, "semantic": 1, "total": 5},
        "missing": {"spec": 0, "alternate": 0, "semantic": 1, "total": 1},
    }
    assert report["applicability"] == {
        "denominator": {"alternate": 2, "semantic": 1, "total": 3},
        "applicable": {"alternate": 1, "semantic": 1, "total": 2},
        "not_applicable": {"alternate": 1, "semantic": 0, "total": 1},
        "missing_model_output": {"alternate": 0, "semantic": 1, "total": 1},
    }


@pytest.mark.parametrize(
    "claim_key",
    ["equivalent", "valid_mutant", "valid_alternate", "VALID-MUTANT", "valid mutant", "valid_mutant_result"],
)
def test_report_rejects_normalized_adjudication_claims_recursively_and_on_serialization(claim_key: str):
    module = _report_module()
    inputs = _fixture_inputs()
    inputs["validation_rows"][0]["nested"] = [{claim_key: False}]

    with pytest.raises(ValueError, match="adjudication"):
        module.build_report(**inputs)
    with pytest.raises(ValueError, match="adjudication"):
        module.to_json_bytes({"nested": [{claim_key: True}]})


def test_report_rejects_adjudication_claim_words_in_nested_values():
    module = _report_module()
    inputs = _fixture_inputs()
    inputs["validation_rows"][0]["nested"] = {"note": "equivalent"}

    with pytest.raises(ValueError, match="adjudication"):
        module.build_report(**inputs)
    with pytest.raises(ValueError, match="adjudication"):
        module.to_json_bytes({"nested": ["valid_mutant"]})


def test_report_rejects_raw_output_under_the_metric_namespace():
    module = _report_module()

    with pytest.raises(ValueError, match="raw"):
        module.to_json_bytes({"model_output": "raw model response"})


def test_report_marks_one_arm_baselines_not_comparable_and_keeps_shared_keys_zero():
    module = _report_module()
    inputs = _fixture_inputs()
    inputs["matched_baseline_rows"] = [
        row for row in inputs["matched_baseline_rows"] if row["arm"] == "claude"
    ]

    result = module.build_report(**inputs)
    assert result["matched"]["status"] == "not_comparable"
    assert result["matched"]["shared_keys"] == 0
    assert result["matched"]["shared_key_identities"] == []


@pytest.mark.parametrize(
    ("collection", "mutation"),
    [
        ("terminal_rows", "negative_steps"),
        ("terminal_rows", "fractional_steps"),
        ("terminal_rows", "fractional_tokens"),
        ("terminal_rows", "fractional_retries"),
        ("terminal_rows", "negative_latency"),
        ("terminal_rows", "fractional_attempt_count"),
        ("terminal_rows", "negative_retry_count"),
        ("cost_rows", "negative_cost"),
    ],
)
def test_report_rejects_negative_or_fractional_numeric_evidence(collection: str, mutation: str):
    module = _report_module()
    inputs = _fixture_inputs()
    changed = copy.deepcopy(inputs[collection])
    row = changed[0]
    if mutation == "negative_steps":
        row["steps"] = -1
    elif mutation == "fractional_steps":
        row["steps"] = 1.5
    elif mutation == "fractional_tokens":
        row["tokens"]["input"] = 1.5
    elif mutation == "fractional_retries":
        row["internal_retry_count"] = 1.5
    elif mutation == "negative_latency":
        row["session_latency"] = -0.1
    elif mutation == "fractional_attempt_count":
        row["attempt_count"] = 1.5
    elif mutation == "negative_retry_count":
        row["retry_count"] = -1
    else:
        row["exported_cost"] = -0.1
    inputs[collection] = changed

    with pytest.raises(ValueError, match="malformed"):
        module.build_report(**inputs)


def test_report_rejects_bool_for_an_integer_telemetry_field():
    module = _report_module()
    inputs = _fixture_inputs()
    inputs["terminal_rows"][0]["steps"] = True

    with pytest.raises(ValueError, match="malformed"):
        module.build_report(**inputs)
