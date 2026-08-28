from __future__ import annotations

import difflib
import json
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import threading
import time

import pytest

from miner import opencode_full_pilot as pilot


CAPSULE_ORDER = (
    "02f963cc91e4363c3ebaaa2754c2af3c46999368",
    "0ca1cf2649fc2f0d7fa795a65d9c84aef62ef462",
    "09d2036f872e5ab2a8df229c6315311d2ec454b9",
    "2241983a84a508e1e88411399ef7a6113b5c65bc",
    "0061aabcfd6a521d9801282af88e5b2f146b2780",
    "050972eb42e0d42fa5a7cf0da8cd480506e2af3e",
    "1c698d7a6e3159070884bb8ba1a14ef7476e8194",
    "0d33ece12cd7c03af997c2ecde6dd7718d1bd044",
    "9c5eb6e59e3fe3b4f553929c62cd9f578cefc4de",
    "05b973b30671795c19ee30ad90617186340b1ab8",
    "0b7b855b5ef468c2d0f7928df7fe37f732ff18e7",
    "b1bf19445d8ac144a7a0e82674d2d87eebab6c18",
    "05bc5da8b40540eee8491ec5e81622b36f7db12f",
    "38bc2da1a68a71c9f36c61c000bb95ebc77764ef",
    "8ff235ae86344b4963444466785d97a3e6cb8108",
    "57922bac42e3b485d858fc6cb80361057b3ec6d9",
    "131cfa73aa6ea1c9a6b973fd01f94d29b832475b",
    "2f4723f64b8e034fcc9c35eb756c8b4c724e3408",
    "47ba4a5d196973e88d60bdb5f9e4cd117ee39e87",
    "095ff12cb95ab7bcb8b0221d58ac65918d789c1d",
    "24272b4f856829dc10660d3f9e1f4607246afa84",
    "332eac4beb9f620fe8b13dc1aa59ef59ac5c67ae",
    "00b4b4fe9548cdf9195f5909d922b1de8f59850f",
    "061e62ca0900a6d7c09d280792f6532192c06921",
    "2e454031dd0d777d2565188555cc9140989f3343",
    "1dcddac2c5e1ac2361fc897f804f44338a1d8067",
    "625dd4284b266c17f0b70d282f237dd3ee7ec9f2",
    "12fde9c8b270cc5e73b0cf8bce1fb2aff718fd70",
    "18d39febf00cb07954e19ebbdbd8168ef20e3df1",
    "52599452379995ce14f369ed7debe6410cc78c67",
)

CALLABLE_ORDER = (
    CAPSULE_ORDER[0],
    CAPSULE_ORDER[2],
    CAPSULE_ORDER[3],
    CAPSULE_ORDER[4],
    CAPSULE_ORDER[6],
    CAPSULE_ORDER[8],
    CAPSULE_ORDER[10],
    CAPSULE_ORDER[11],
    CAPSULE_ORDER[12],
    CAPSULE_ORDER[15],
    CAPSULE_ORDER[16],
    CAPSULE_ORDER[17],
    CAPSULE_ORDER[21],
    CAPSULE_ORDER[22],
    CAPSULE_ORDER[23],
    CAPSULE_ORDER[24],
    CAPSULE_ORDER[25],
    CAPSULE_ORDER[26],
)


def _canonical_diff(before: dict[str, bytes], after: dict[str, bytes]) -> str:
    parts: list[str] = []
    for path in sorted(before):
        parts.append(f"diff --git a/{path} b/{path}\n")
        parts.extend(
            difflib.unified_diff(
                before[path].decode().splitlines(keepends=True),
                after[path].decode().splitlines(keepends=True),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
                n=3,
            )
        )
    return "".join(parts)


def _source_loader(capsule: pilot.FrozenCapsule) -> pilot.SourceBundle:
    paths = tuple(capsule.source_files)
    before = {path: f"VALUE_{index} = 1\n".encode() for index, path in enumerate(paths)}
    after = {path: f"VALUE_{index} = 2\n".encode() for index, path in enumerate(paths)}
    return pilot.SourceBundle(
        capsule_sha=capsule.capsule_sha,
        parent_sha=capsule.parent_sha,
        subject="fake subject",
        buggy_parent_source=before,
        gold_applied_source=after,
        allowed_write_paths=paths,
        reference_source_diff=_canonical_diff(before, after),
        spec_regions_text="### FILE: src/value.py\n# --- module <module> (lines 1-1) ---\n    1 * VALUE = 1\n",
    )


class FakeRunner:
    def __init__(self, *, unusable: set[str] | None = None, apparatus: set[str] | None = None, write: bool = False):
        self.unusable = unusable or set()
        self.apparatus = apparatus or set()
        self.write = write
        self.calls: list[str] = []
        self.active = 0
        self.max_active = 0
        self._lock = threading.Lock()

    def run(self, attempt):
        key = attempt.logical_key
        with self._lock:
            self.calls.append(key)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            parts = key.split(":")
            family = parts[-2]
            if key in self.apparatus:
                return SimpleNamespace(
                    record={
                        "terminal": True,
                        "terminal_status": "apparatus",
                        "apparatus_status": "apparatus",
                        "structural_status": "not_measured",
                    },
                    parsed=None,
                )
            if family == "spec":
                text = "" if key in self.unusable else json.dumps({"spec": "observable behavior changes", "unclear": False})
                return SimpleNamespace(
                    record={
                        "terminal": True,
                        "terminal_status": "completed",
                        "apparatus_status": "clean",
                        "structural_status": "no_change",
                    },
                    parsed=SimpleNamespace(final_text=text),
                )
            if self.write:
                path = attempt.workspace / attempt.write_allowlist[0]
                path.write_bytes(b"VALUE = 3\n")
            return SimpleNamespace(
                record={
                    "terminal": True,
                    "terminal_status": "completed",
                    "apparatus_status": "clean",
                    "structural_status": "changed" if self.write else "no_change",
                },
                parsed=None,
            )
        finally:
            with self._lock:
                self.active -= 1


def _auth(tmp_path: Path) -> Path:
    path = tmp_path.parent / "external-auth.json"
    path.write_text(json.dumps({"access_token": "do-not-copy", "nested": {"refresh": "also-secret"}}), encoding="utf-8")
    return path


def _controller(
    tmp_path: Path,
    runner: FakeRunner | None = None,
    *,
    plan: pilot.FullPilotPlan | None = None,
    **kwargs,
) -> pilot.PilotController:
    plan = plan or pilot.build_full_pilot_plan()
    return pilot.PilotController(
        plan,
        tmp_path / "run",
        repo=Path(__file__).resolve().parents[2],
        auth_file=_auth(tmp_path),
        runner=runner or FakeRunner(),
        source_loader=_source_loader,
        **kwargs,
    )


def _complete_specs(controller: pilot.PilotController) -> None:
    controller.run_stage("spec_tripwire")
    controller.run_stage("spec_remaining")
    controller.freeze_handoff()


def _synthetic_plan() -> pilot.FullPilotPlan:
    frozen = pilot.build_full_pilot_plan()
    return replace(
        frozen,
        capsules=frozen.capsules[:4],
        callable_identities=frozen.callable_identities[:1],
        logical_keys=frozen.spec_keys[:4] + frozen.alternate_keys[:2] + frozen.semantic_keys[:8],
        counts={"spec": 4, "alternate": 2, "semantic": 8, "total": 14},
        tripwire_capsule_shas=(frozen.capsules[0].capsule_sha,),
        tripwire_callable_capsule_shas=(frozen.callable_identities[0].capsule_sha,),
    )


def _complete_all_with_fake_runner(controller: pilot.PilotController) -> None:
    controller.run_stage("spec_tripwire")
    controller.run_stage("spec_remaining")
    controller.freeze_handoff()
    controller.run_stage("downstream_tripwire")
    controller.run_stage("downstream_remaining")
    controller.run_stage("accounting")


def test_controller_barriers_use_plan_counts_not_30_or_186(tmp_path: Path):
    controller = _controller(tmp_path, plan=_synthetic_plan())

    _complete_all_with_fake_runner(controller)

    assert controller.audit() == {"spec": 4, "alternate": 2, "semantic": 8, "total": 14}
    assert {key.capsule_sha for key in controller._stage_keys("spec_tripwire")} == set(
        controller.plan.tripwire_capsule_shas
    )
    assert {
        key.capsule_sha
        for key in controller._stage_keys("downstream_tripwire")
        if key.family == "alternate"
    } == set(controller.plan.tripwire_callable_capsule_shas)


def test_plan_freezes_exact_historical_order_identities_angles_counts_and_hash():
    plan = pilot.build_full_pilot_plan()
    again = pilot.build_full_pilot_plan()

    assert tuple(c.capsule_sha for c in plan.capsules) == CAPSULE_ORDER
    assert plan.callable_capsule_shas == CALLABLE_ORDER
    assert plan.semantic_angles == (
        "handle the common case correctly but miss an edge case",
        "invert or weaken a condition or boundary",
        "fix the symptom rather than the cause",
        "handle one input type or shape but not another the fix covers",
    )
    assert pilot.CASE_VERSION == "v6"
    assert {treatment["physical_version"] for treatment in plan.treatment.values()} == {"v6"}
    assert plan.counts == {"spec": 30, "alternate": 36, "semantic": 120, "total": 186}
    assert len(plan.logical_keys) == 186
    assert len({key.as_mapping().__repr__() for key in plan.logical_keys}) == 186
    assert [key.family for key in plan.logical_keys[:30]] == ["spec"] * 30
    assert [key.family for key in plan.logical_keys[30:66]] == ["alternate"] * 36
    assert [key.family for key in plan.logical_keys[66:]] == ["semantic"] * 120
    assert plan.plan_sha256 == again.plan_sha256
    assert plan.to_json_bytes() == again.to_json_bytes()
    assert plan.plan_sha256 == pilot.sha256(plan.to_json_bytes())
    assert plan.callable_source_sha256 == "d9245fc585449b8dd47433efad8da3906b445feeb7c1906f95b5a0b53a1b7ac7"
    assert all("spec" not in row.as_mapping() for row in plan.callable_identities)


def test_dry_run_is_pure_and_reports_barriers_hashes_jobs_and_manifests(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        raise AssertionError("dry-run attempted a subprocess/provider call")

    monkeypatch.setattr(pilot.subprocess, "run", forbidden)
    assert pilot.main(["dry-run"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["counts"] == {"spec": 30, "alternate": 36, "semantic": 120, "total": 186}
    assert payload["jobs"] == {"spec": 4, "alternate": 4, "semantic": 4}
    assert payload["attempts_per_key"] == 1
    assert payload["retries"] == 0
    assert payload["barrier"] == "all_specs_terminal_and_hash_bound_handoff"
    assert payload["candidate_bases"] == {"alternate": "parent", "semantic": "gold"}
    assert payload["treatment"]["spec"]["tool_profile"] == "none"
    assert payload["treatment"]["spec"]["write_allowlist"] == []
    assert payload["treatment"]["alternate"]["tool_profile"] == "source_edit"
    assert payload["treatment"]["semantic"]["tool_profile"] == "source_edit"
    assert "@sha256:" in payload["image"]


def test_spec_case_is_empty_tool_free_and_keeps_auth_external(tmp_path: Path):
    controller = _controller(tmp_path)
    case = controller.prepare_case(controller.plan.logical_keys[0])

    assert {child.name for child in case.attempt.case_root.iterdir()} == {
        "workspace", "config", "data", "cache", "evidence", "benchme-guard.js"
    }
    assert not any(case.attempt.workspace.iterdir())
    assert case.attempt.tool_profile == "none"
    assert case.attempt.write_allowlist == ()
    assert case.attempt.auth_file == _auth(tmp_path)
    assert case.attempt.auth_file != case.attempt.case_root / "auth.json"
    assert (case.attempt.config / "opencode.json").read_bytes() == (
        controller.repo / "ops/opencode/config-spec/opencode.json"
    ).read_bytes()
    assert case.binding["config_path"] == "ops/opencode/config-spec"
    assert case.binding["prompt_sha256"] == pilot.sha256(case.attempt.prompt)
    assert "COMMIT SUBJECT:" in case.attempt.prompt.decode()
    assert "THE FIX:" in case.attempt.prompt.decode()
    assert "@sha256:" in case.attempt.image
    assert "do-not-copy" not in "".join(path.read_text(encoding="utf-8", errors="ignore") for path in controller.root.rglob("*") if path.is_file())


def test_alternate_and_semantic_cases_reuse_source_only_contracts_and_bind_hashes(tmp_path: Path):
    controller = _controller(tmp_path)
    _complete_specs(controller)
    alternate = controller.prepare_case(controller.plan.logical_keys[30])
    semantic = controller.prepare_case(controller.plan.logical_keys[66])

    assert alternate.attempt.tool_profile == "source_edit"
    assert len(alternate.attempt.write_allowlist) == 1
    assert set(path.as_posix() for path in alternate.attempt.workspace.rglob("*"))
    assert not any("test" in path.name.casefold() for path in alternate.attempt.workspace.rglob("*"))
    assert "REFERENCE SOURCE DIFF" not in alternate.attempt.prompt.decode()
    assert "oracle" not in alternate.attempt.prompt.decode().casefold()
    assert alternate.binding["candidate_base"] == "parent"
    assert alternate.binding["source_tree_sha256"] == alternate.binding["buggy_parent_tree_sha256"]

    assert semantic.attempt.tool_profile == "source_edit"
    assert semantic.attempt.write_allowlist == semantic.binding["reference_touched_paths"]
    assert semantic.binding["candidate_base"] == "gold"
    assert semantic.binding["source_tree_sha256"] == semantic.binding["gold_applied_tree_sha256"]
    assert "REFERENCE SOURCE DIFF:" in semantic.attempt.prompt.decode()
    assert controller.plan.semantic_angles[0] in semantic.attempt.prompt.decode()
    assert "ACCEPTED BEHAVIOURAL SPECIFICATION" not in semantic.attempt.prompt.decode()
    assert semantic.binding["reference_diff_sha256"] == semantic.source_bundle.reference_diff_sha256
    assert "reference_diff" not in alternate.binding
    assert "reference_diff" not in semantic.binding


def test_downstream_preparation_reads_terminal_ledger_a_bounded_number_of_times(
    tmp_path: Path,
    monkeypatch,
):
    controller = _controller(tmp_path)
    _complete_specs(controller)
    original_record_map = controller._record_map
    record_map_calls = 0

    def counted_record_map():
        nonlocal record_map_calls
        record_map_calls += 1
        return original_record_map()

    monkeypatch.setattr(controller, "_record_map", counted_record_map)
    prepared = controller.prepare_stage("downstream_remaining", max_new=2)

    assert len(prepared) == 2
    assert record_map_calls <= 3


def test_downstream_preparation_refreshes_terminal_map_after_materialization(
    tmp_path: Path,
    monkeypatch,
):
    plan = pilot.build_full_pilot_plan()
    first_key = f"{plan.experiment_id}:{CALLABLE_ORDER[0]}:spec:1"
    controller = _controller(tmp_path, runner=FakeRunner(unusable={first_key}))
    _complete_specs(controller)
    original_record_map = controller._record_map
    record_map_calls = 0
    observed_maps: list[dict[pilot.LogicalOutcomeKey, dict[str, object]]] = []

    def counted_record_map():
        nonlocal record_map_calls
        record_map_calls += 1
        records = original_record_map()
        observed_maps.append(records)
        return records

    monkeypatch.setattr(controller, "_record_map", counted_record_map)
    prepared = controller.prepare_stage("downstream_tripwire", max_new=3)

    materialized = tuple(
        key for key in controller.plan.alternate_keys if key.capsule_sha == CALLABLE_ORDER[0]
    )
    assert len(prepared) == 1
    assert record_map_calls == 2
    assert materialized and all(key in observed_maps[-1] for key in materialized)


def test_downstream_preparation_is_barred_until_all_specs_and_fresh_handoff(tmp_path: Path):
    controller = _controller(tmp_path)
    with pytest.raises(pilot.StageBarrierError, match="spec"):
        controller.prepare_stage("downstream_tripwire")
    controller.run_stage("spec_tripwire")
    with pytest.raises(pilot.StageBarrierError, match="30"):
        controller.prepare_stage("downstream_tripwire")
    controller.run_stage("spec_remaining")
    with pytest.raises(pilot.StageBarrierError, match="handoff"):
        controller.prepare_stage("downstream_tripwire")
    handoff = controller.freeze_handoff()
    assert handoff.plan_sha256 == controller.plan.plan_sha256
    prepared = controller.prepare_stage("downstream_tripwire")
    assert len(prepared) == 18


def test_unusable_fresh_spec_creates_two_terminal_alternates_without_model_calls_or_historical_text(tmp_path: Path):
    plan = pilot.build_full_pilot_plan()
    first_key = f"{plan.experiment_id}:{CALLABLE_ORDER[0]}:spec:1"
    runner = FakeRunner(unusable={first_key})
    controller = _controller(tmp_path, runner=runner)
    _complete_specs(controller)
    controller.run_stage("downstream_tripwire")

    rows = controller.read_records()
    unusable = [row for row in rows if row.get("terminal_status") == "spec_unusable" and row["family"] == "alternate"]
    assert len(unusable) == 2
    assert {row["family"] for row in unusable} == {"alternate"}
    assert {row["sample_index"] for row in unusable} == {1, 2}
    assert all(row["attempt_count"] == 0 for row in unusable)
    assert not any(key.endswith(":alternate:1") or key.endswith(":alternate:2") for key in runner.calls if CALLABLE_ORDER[0] in key)
    assert first_key not in controller.plan.historical_spec_texts


def test_jobs_four_resume_is_persisted_record_wins_and_quality_does_not_stop(tmp_path: Path):
    runner = FakeRunner(write=False)
    controller = _controller(tmp_path, runner=runner)
    controller.run_stage("spec_tripwire")
    assert runner.max_active <= 4
    first_count = len(runner.calls)
    controller.run_stage("spec_tripwire")
    assert len(runner.calls) == first_count
    controller.run_stage("spec_remaining")
    controller.freeze_handoff()
    controller.run_stage("downstream_tripwire")
    controller.run_stage("downstream_remaining")
    summary = controller.audit()
    assert summary == {"spec": 30, "alternate": 36, "semantic": 120, "total": 186}
    assert len(runner.calls) == 186
    assert runner.max_active <= 4


def test_safety_failure_stops_future_batches_without_retrying_failed_key(tmp_path: Path):
    controller = _controller(tmp_path)
    _complete_specs(controller)
    first_downstream = controller.plan.logical_keys[66]
    runner = FakeRunner(apparatus={f"{first_downstream.experiment_id}:{first_downstream.capsule_sha}:{first_downstream.family}:{first_downstream.sample_index}"})
    controller.runner = runner

    with pytest.raises(pilot.StageStopped, match="apparatus"):
        controller.run_stage("downstream_tripwire")
    calls_after_stop = tuple(runner.calls)
    with pytest.raises(pilot.StageStopped, match="terminal apparatus"):
        controller.run_stage("downstream_tripwire")
    assert tuple(runner.calls) == calls_after_stop


def test_safe_timeout_stops_current_batch_but_allows_untouched_resume(tmp_path: Path):
    class TimeoutRunner(FakeRunner):
        def run(self, attempt):
            result = super().run(attempt)
            if attempt.logical_key in self.apparatus:
                result.record.update(
                    {
                        "reason": "timeout",
                        "error_type": "TimeoutExpired",
                        "run_returncode": None,
                        "export_returncode": None,
                        "container_cleanup_status": "succeeded",
                        "internal_retry_count": None,
                    }
                )
            return result

    controller = _controller(tmp_path)
    _complete_specs(controller)
    timed_out = controller.plan.logical_keys[66]
    timed_out_id = pilot._case_id(timed_out)
    first_runner = TimeoutRunner(apparatus={timed_out_id})
    controller.runner = first_runner

    with pytest.raises(pilot.StageStopped, match="apparatus"):
        controller.run_stage("downstream_tripwire")

    second_runner = FakeRunner()
    controller.runner = second_runner
    controller.run_stage("downstream_tripwire")

    assert first_runner.calls.count(timed_out_id) == 1
    assert timed_out_id not in second_runner.calls
    assert controller._record_map()[timed_out]["reason"] == "timeout"


def test_safe_parse_failure_stops_current_batch_but_allows_untouched_resume(tmp_path: Path):
    class ParseFailureRunner(FakeRunner):
        def run(self, attempt):
            result = super().run(attempt)
            if attempt.logical_key in self.apparatus:
                result.record.update(
                    {
                        "reason": "parse_failure",
                        "error_type": None,
                        "returncode": 0,
                        "run_returncode": 0,
                        "export_returncode": None,
                        "container_cleanup_status": "not_required",
                        "internal_retry_count": None,
                    }
                )
            return result

    controller = _controller(tmp_path)
    _complete_specs(controller)
    parse_failed = controller.plan.logical_keys[66]
    parse_failed_id = pilot._case_id(parse_failed)
    first_runner = ParseFailureRunner(apparatus={parse_failed_id})
    controller.runner = first_runner

    with pytest.raises(pilot.StageStopped, match="apparatus"):
        controller.run_stage("downstream_tripwire")

    second_runner = FakeRunner()
    controller.runner = second_runner
    controller.run_stage("downstream_tripwire")

    assert first_runner.calls.count(parse_failed_id) == 1
    assert parse_failed_id not in second_runner.calls
    assert controller._record_map()[parse_failed]["reason"] == "parse_failure"


def test_unsafe_parse_failure_remains_a_terminal_restart_blocker(tmp_path: Path):
    class ParseFailureRunner(FakeRunner):
        def run(self, attempt):
            result = super().run(attempt)
            if attempt.logical_key in self.apparatus:
                result.record.update(
                    {
                        "reason": "parse_failure",
                        "error_type": None,
                        "returncode": 1,
                        "run_returncode": 1,
                        "export_returncode": None,
                        "container_cleanup_status": "not_required",
                        "internal_retry_count": None,
                    }
                )
            return result

    controller = _controller(tmp_path)
    _complete_specs(controller)
    parse_failed = controller.plan.logical_keys[66]
    parse_failed_id = pilot._case_id(parse_failed)
    controller.runner = ParseFailureRunner(apparatus={parse_failed_id})

    with pytest.raises(pilot.StageStopped, match="apparatus"):
        controller.run_stage("downstream_tripwire")

    second_runner = FakeRunner()
    controller.runner = second_runner
    with pytest.raises(pilot.StageStopped, match="terminal apparatus"):
        controller.run_stage("downstream_tripwire")
    assert parse_failed_id not in second_runner.calls


@pytest.mark.parametrize(
    "unsafe_field,unsafe_value",
    (
        ("candidate_manifest", []),
        ("model_run_repeated", 0),
        ("returncode", 1),
    ),
)
def test_parse_failure_resume_rejects_malformed_candidate_or_repeat_fields(
    unsafe_field: str, unsafe_value
):
    record = {
        "terminal": True,
        "terminal_status": "apparatus",
        "apparatus_status": "apparatus",
        "reason": "parse_failure",
        "error_type": None,
        "run_returncode": 0,
        "returncode": 0,
        "export_returncode": None,
        "export_transport": None,
        "container_cleanup_status": "not_required",
        "attempt_count": 1,
        "retry_count": 0,
        "internal_retry_count": None,
        "structural_status": "no_change",
        "before_tree_sha256": "a" * 64,
        "after_tree_sha256": "a" * 64,
        "authoritative_patch_sha256": None,
        "authoritative_patch_length": 0,
    }
    assert pilot._is_resumable_parse_failure(record)

    record[unsafe_field] = unsafe_value

    assert not pilot._is_resumable_parse_failure(record)


def test_candidate_manifests_are_only_for_nonempty_changes_and_bind_parent_or_gold(tmp_path: Path):
    runner = FakeRunner(write=True)
    controller = _controller(tmp_path, runner=runner)
    _complete_specs(controller)
    controller.run_stage("downstream_tripwire")
    rows = [json.loads(line) for line in (controller.root / "candidates.jsonl").read_text(encoding="utf-8").splitlines()]

    assert rows
    alternate = [row for row in rows if row["family"] == "alternate"]
    semantic = [row for row in rows if row["family"] == "semantic"]
    assert alternate and semantic
    assert {row["candidate_base"] for row in alternate} == {"parent"}
    assert {row["candidate_base"] for row in semantic} == {"gold"}
    assert all(not Path(row["candidate_patch"]).is_absolute() for row in rows)
    assert all(row["candidate_base_tree_sha256"] for row in rows)
    assert all(row["candidate_patch_sha256"] for row in rows)


def test_candidate_manifest_rows_follow_frozen_subset_order(tmp_path: Path):
    class DelayedRunner(FakeRunner):
        def run(self, attempt):
            time.sleep((5 - int(attempt.logical_key.rsplit(":", 1)[-1])) * 0.01)
            return super().run(attempt)

    runner = DelayedRunner(write=True)
    controller = _controller(tmp_path, runner=runner)
    _complete_specs(controller)
    controller.run_stage("downstream_tripwire")
    actual = [
        (row["family"], row["capsule_sha"], row["sample_index"])
        for row in (json.loads(line) for line in controller.candidate_manifest_path.read_text(encoding="utf-8").splitlines())
    ]
    expected = [
        (key.family, key.capsule_sha, key.sample_index)
        for key in controller.plan.logical_keys
        if key in controller._stage_keys("downstream_tripwire")
    ]
    assert actual == expected


def test_candidate_manifest_reconciles_append_only_stage_order_across_chunks(tmp_path: Path):
    frozen = pilot.build_full_pilot_plan()
    callable_shas = frozen.callable_capsule_shas[:2]
    specs = tuple(key for key in frozen.spec_keys if key.capsule_sha in callable_shas)
    alternates = tuple(key for key in frozen.alternate_keys if key.capsule_sha in callable_shas)
    semantics = tuple(key for key in frozen.semantic_keys if key.capsule_sha in callable_shas)
    plan = replace(
        frozen,
        capsules=tuple(row for row in frozen.capsules if row.capsule_sha in callable_shas),
        callable_identities=frozen.callable_identities[:2],
        logical_keys=specs + alternates + semantics,
        counts={
            "spec": len(specs),
            "alternate": len(alternates),
            "semantic": len(semantics),
            "total": len(specs) + len(alternates) + len(semantics),
        },
        tripwire_capsule_shas=(callable_shas[0],),
        tripwire_callable_capsule_shas=(callable_shas[0],),
        tripwire_downstream_capsule_shas=(callable_shas[0],),
    )
    controller = _controller(tmp_path, runner=FakeRunner(write=True), plan=plan)
    _complete_specs(controller)
    controller.run_stage("downstream_tripwire")
    controller.run_stage("downstream_remaining")
    manifest_before_resume = controller.candidate_manifest_path.read_bytes()

    resumed = _controller(tmp_path, runner=FakeRunner(write=True), plan=plan)

    assert resumed.candidate_manifest_path.read_bytes() == manifest_before_resume


def test_source_edit_final_text_is_not_revalidated_as_a_specification(tmp_path: Path):
    class SourceFinalTextRunner(FakeRunner):
        def run(self, attempt):
            result = super().run(attempt)
            family = attempt.logical_key.split(":")[-2]
            if family == "spec":
                return result
            return SimpleNamespace(
                record=result.record,
                parsed=SimpleNamespace(final_text="Edits completed successfully."),
            )

    controller = _controller(tmp_path, runner=FakeRunner())
    _complete_specs(controller)
    controller.runner = SourceFinalTextRunner(write=False)

    rows = controller.run_stage("downstream_tripwire")

    assert len(rows) == 18
    assert {row["terminal_status"] for row in rows} == {"completed"}
    assert all("spec_validation_reason" not in row for row in rows)


def test_auth_string_values_scan_credentials_but_not_auth_metadata():
    values = pilot.auth_string_values(
        json.dumps(
            {
                "opencode-go": {
                    "type": "api",
                    "key": "credential-value",
                    "nested": {
                        "access_token": "access-value",
                        "refresh": "refresh-value",
                    },
                }
            }
        )
    )

    assert values == ("credential-value", "access-value", "refresh-value")
    assert "api" not in values


def test_spec_regions_skip_a_changed_path_without_an_enclosing_region(monkeypatch):
    capsule = pilot.FrozenCapsule(
        row_index=1,
        capsule_sha="a" * 40,
        parent_sha="b" * 40,
        source_files=("src/deleted_only.py", "src/changed.py"),
        source_row_sha256="c" * 64,
    )
    source = {
        "src/deleted_only.py": b"VALUE = 1\n",
        "src/changed.py": b"def value():\n    return 1\n",
    }

    monkeypatch.setattr(
        pilot,
        "_git_changed_added_lines",
        lambda _repo, _parent, _child, path: [] if path.endswith("deleted_only.py") else [2],
    )

    rendered = pilot._render_spec_regions(
        Path("unused"),
        capsule,
        source,
        ("src/deleted_only.py", "src/changed.py"),
    )

    assert "src/deleted_only.py" not in rendered
    assert "### FILE: src/changed.py" in rendered
    assert "return 1" in rendered


def test_git_source_paths_are_limited_to_the_frozen_changed_source_roots(monkeypatch):
    tree = b"\0".join(
        (
            b"100644 blob " + b"1" * 40 + b"\tpydantic/main.py",
            b"100644 blob " + b"2" * 40 + b"\tpydantic/_internal/helper.py",
            b"100644 blob " + b"3" * 40 + b"\tdocs/contributing.md",
            b"100644 blob " + b"4" * 40 + b"\tREADME.md",
            b"100644 blob " + b"5" * 40 + b"\ttests/test_main.py",
        )
    ) + b"\0"
    monkeypatch.setattr(
        pilot.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=tree),
    )

    paths = pilot._git_source_paths(Path("unused"), "a" * 40, ("pydantic",))

    assert paths == ("pydantic/_internal/helper.py", "pydantic/main.py")


def test_default_source_loader_fails_fast_when_the_explicit_repository_is_missing(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="source repository"):
        pilot.PilotController(
            pilot.build_full_pilot_plan(),
            tmp_path / "run",
            repo=tmp_path / "missing-pydantic-repo",
            auth_file=_auth(tmp_path),
        )


def test_explicit_source_repository_does_not_replace_the_harness_root(tmp_path: Path):
    source_repo = tmp_path / "clean-source"
    source_repo.mkdir()
    controller = pilot.PilotController(
        pilot.build_full_pilot_plan(),
        tmp_path / "run",
        repo=source_repo,
        auth_file=_auth(tmp_path),
        runner=FakeRunner(),
        source_loader=_source_loader,
    )

    case = controller.prepare_case(controller.plan.logical_keys[0])

    assert case is not None
    expected = Path(__file__).resolve().parents[2] / "ops" / "opencode" / "config-spec" / "opencode.json"
    assert (case.attempt.config / "opencode.json").read_bytes() == expected.read_bytes()


def test_clean_spec_import_rebinds_equivalent_outcome_without_model_call(tmp_path: Path):
    source_runner = FakeRunner()
    source = _controller(tmp_path / "source", runner=source_runner)
    source.run_stage("spec_tripwire")
    key = source.plan.spec_keys[0]
    source_row = source._record_map()[key]
    source_case = source.root / source_row["bindings"]["physical_root"]
    for name in ("raw", "audit"):
        (source_case / name).mkdir()
        (source_case / name / "evidence.json").write_text("{}\n", encoding="utf-8")
    for name in ("terminal.json", "metadata.json", "hashes.json"):
        (source_case / name).write_text("{}\n", encoding="utf-8")
    (source_case / "authoritative.patch").write_bytes(b"")

    target_runner = FakeRunner()
    target = _controller(tmp_path / "target", runner=target_runner)
    imported = target.import_clean_spec_outcomes(source.root, [key.capsule_sha])

    assert len(imported) == 1
    assert target_runner.calls == []
    row = target._record_map()[key]
    assert row["plan_sha256"] == target.plan.plan_sha256
    assert row["model_run_repeated"] is False
    assert row["bindings"]["physical_version"] == pilot.CASE_VERSION
    assert row["imported_outcome"]["source_plan_sha256"] == source.plan.plan_sha256
    assert target.imported_outcomes_path.is_file()


def test_clean_spec_import_allows_only_apparatus_controller_hash_change(tmp_path: Path):
    base_plan = pilot.build_full_pilot_plan()
    plan = replace(
        base_plan,
        input_hashes={**base_plan.input_hashes, "controller": "e" * 64},
    )
    source = _controller(tmp_path / "source", runner=FakeRunner(), plan=plan)
    source.run_stage("spec_tripwire")
    key = source.plan.spec_keys[0]
    source_row = source._record_map()[key]
    source_case = source.root / source_row["bindings"]["physical_root"]
    for name in ("raw", "audit"):
        (source_case / name).mkdir()
        (source_case / name / "evidence.json").write_text("{}\n", encoding="utf-8")
    for name in ("terminal.json", "metadata.json", "hashes.json"):
        (source_case / name).write_text("{}\n", encoding="utf-8")
    (source_case / "authoritative.patch").write_bytes(b"")

    source_plan = json.loads((source.root / "plan.json").read_text(encoding="utf-8"))
    source_plan["input_hashes"]["controller"] = "f" * 64
    (source.root / "plan.json").write_text(
        json.dumps(source_plan, sort_keys=True) + "\n", encoding="utf-8"
    )

    target = _controller(tmp_path / "target", runner=FakeRunner(), plan=plan)
    imported = target.import_clean_spec_outcomes(source.root, [key.capsule_sha])

    assert len(imported) == 1
    assert imported[0]["model_run_repeated"] is False


def test_clean_spec_import_preserves_spec_unusable_without_model_call(tmp_path: Path):
    plan = pilot.build_full_pilot_plan()
    key = plan.spec_keys[0]
    source_runner = FakeRunner(unusable={pilot._case_id(key)})
    source = _controller(tmp_path / "source", runner=source_runner)
    source.run_stage("spec_tripwire")
    source_row = source._record_map()[key]
    source_case = source.root / source_row["bindings"]["physical_root"]
    for name in ("raw", "audit"):
        (source_case / name).mkdir()
        (source_case / name / "evidence.json").write_text("{}\n", encoding="utf-8")
    for name in ("terminal.json", "metadata.json", "hashes.json"):
        (source_case / name).write_text("{}\n", encoding="utf-8")
    (source_case / "authoritative.patch").write_bytes(b"")

    target_runner = FakeRunner()
    target = _controller(tmp_path / "target", runner=target_runner)
    imported = target.import_clean_spec_outcomes(source.root, [key.capsule_sha])

    assert len(imported) == 1
    assert target_runner.calls == []
    row = target._record_map()[key]
    assert row["terminal_status"] == "spec_unusable"
    assert row["apparatus_status"] == "clean"
    assert row["structural_status"] == "unusable_spec"
    assert "accepted_spec" not in row
    assert row["model_run_repeated"] is False


def test_downstream_evidence_import_recovers_guard_false_positive_without_model_call(
    monkeypatch, tmp_path: Path
):
    source = _controller(tmp_path / "source", runner=FakeRunner(write=True))
    _complete_specs(source)
    source.run_stage("downstream_tripwire")
    key = source.plan.alternate_keys[0]
    source_rows = source.read_records()
    source_row = next(row for row in source_rows if pilot.LogicalOutcomeKey.from_mapping(row) == key)
    source_case = source.root / source_row["bindings"]["physical_root"]
    candidate_row = next(
        json.loads(line)
        for line in source.candidate_manifest_path.read_text(encoding="utf-8").splitlines()
        if pilot.LogicalOutcomeKey.from_mapping(json.loads(line)) == key
    )
    patch = (source.root / candidate_row["candidate_patch"]).read_bytes()
    (source_case / "authoritative.patch").write_bytes(patch)
    (source_case / "raw").mkdir(exist_ok=True)
    (source_case / "raw" / "stdout.jsonl").write_text("{}\n", encoding="utf-8")
    (source_case / "raw" / "export.json").write_text("{}\n", encoding="utf-8")
    (source_case / "audit").mkdir(exist_ok=True)
    (source_case / "audit" / "before-manifest.json").write_text("{}\n", encoding="utf-8")
    (source_case / "audit" / "after-manifest.json").write_text("{}\n", encoding="utf-8")
    (source_case / "evidence" / "guard.jsonl").write_text("{}\n", encoding="utf-8")
    for name in ("metadata.json", "hashes.json"):
        (source_case / name).write_text("{}\n", encoding="utf-8")

    source_row.update(
        {
            "terminal_status": "apparatus",
            "apparatus_status": "apparatus",
            "structural_status": "changed",
            "reason": "guard_evidence_failure",
            "run_returncode": 0,
            "export_returncode": 0,
            "container_cleanup_status": "not_required",
        }
    )
    (source_case / "terminal.json").write_bytes(pilot._json_line(source_row))
    source.ledger_path.write_bytes(b"".join(pilot._json_line(row) for row in source_rows))

    parsed = SimpleNamespace(
        session_id="ses_recovered",
        provider_id="opencode-go",
        model_id="deepseek-v4-flash",
        agent="benchme",
        title=pilot._case_id(key),
        version=pilot.opencode_runner.OPEN_CODE_VERSION,
        directory="/workspace",
        steps=(),
        tools=(),
        finish_reasons=("stop",),
        tokens=SimpleNamespace(
            as_mapping=lambda: {"input": 1, "output": 1, "reasoning": 0, "cache": {"read": 0, "write": 0}}
        ),
        cost=0.01,
        final_text="done",
        internal_events=(),
        session_created=1.0,
        session_updated=2.0,
        session_latency=1.0,
        assistant_timings=(),
    )
    monkeypatch.setattr(pilot.opencode_runner, "parse_opencode_result", lambda *_args, **_kwargs: parsed)
    monkeypatch.setattr(pilot.opencode_runner, "_validate_guard_evidence", lambda *_args, **_kwargs: None)

    target_runner = FakeRunner()
    target = _controller(tmp_path / "target", runner=target_runner)
    _complete_specs(target)
    calls_before_import = list(target_runner.calls)
    imported = target.import_downstream_outcomes(source.root, [key])

    assert len(imported) == 1
    assert target_runner.calls == calls_before_import
    row = target._record_map()[key]
    assert row["terminal_status"] == "completed"
    assert row["apparatus_status"] == "clean"
    assert row["model_run_repeated"] is False
    assert row["imported_outcome"]["recovered_guard_evidence"] is True
    assert row["bindings"]["physical_version"] == pilot.CASE_VERSION
    assert (target.root / "candidates" / "alternate" / key.capsule_sha / "1" / "candidate.patch").read_bytes() == patch
    assert (target.root / row["bindings"]["physical_root"] / "source-terminal.json").is_file()


def _make_candidate_import_source(monkeypatch, tmp_path: Path):
    base_plan = _synthetic_plan()
    plan = replace(
        base_plan,
        input_hashes={**base_plan.input_hashes, "controller": "e" * 64},
    )
    source = _controller(tmp_path / "source", runner=FakeRunner(write=True), plan=plan)
    _complete_specs(source)
    source.run_stage("downstream_tripwire")
    keys = source.plan.alternate_keys[:2]
    source_rows = source.read_records()

    for key in keys:
        logical_id = pilot._case_id(key)
        source_row = next(
            row for row in source_rows if pilot.LogicalOutcomeKey.from_mapping(row) == key
        )
        source_case = source.root / source_row["bindings"]["physical_root"]
        candidate_row = source_row["candidate_manifest"]
        patch = (source.root / candidate_row["candidate_patch"]).read_bytes()
        (source_case / "authoritative.patch").write_bytes(patch)
        (source_case / "raw").mkdir(exist_ok=True)
        (source_case / "raw" / "stdout.jsonl").write_text(logical_id, encoding="utf-8")
        (source_case / "raw" / "export.json").write_text("{}\n", encoding="utf-8")
        (source_case / "audit").mkdir(exist_ok=True)
        (source_case / "audit" / "before-manifest.json").write_text("{}\n", encoding="utf-8")
        (source_case / "audit" / "after-manifest.json").write_text("{}\n", encoding="utf-8")
        (source_case / "evidence" / "guard.jsonl").write_text("{}\n", encoding="utf-8")
        for name in ("metadata.json", "hashes.json"):
            (source_case / name).write_text("{}\n", encoding="utf-8")
        source_row.update(
            {
                "run_returncode": 0,
                "export_returncode": 0,
                "container_cleanup_status": "not_required",
            }
        )
        (source_case / "terminal.json").write_bytes(pilot._json_line(source_row))

    source.ledger_path.write_bytes(b"".join(pilot._json_line(row) for row in source_rows))

    def parse_imported(stdout, _exported):
        logical_id = stdout.decode("utf-8")
        return SimpleNamespace(
            session_id="ses_imported",
            provider_id="opencode-go",
            model_id="deepseek-v4-flash",
            agent="benchme",
            title=logical_id,
            version=pilot.opencode_runner.OPEN_CODE_VERSION,
            directory="/workspace",
            steps=(),
            tools=(),
            finish_reasons=("stop",),
            tokens=SimpleNamespace(
                as_mapping=lambda: {
                    "input": 1,
                    "output": 1,
                    "reasoning": 0,
                    "cache": {"read": 0, "write": 0},
                }
            ),
            cost=0.01,
            final_text="done",
            internal_events=(),
            session_created=1.0,
            session_updated=2.0,
            session_latency=1.0,
            assistant_timings=(),
        )

    monkeypatch.setattr(pilot.opencode_runner, "parse_opencode_result", parse_imported)
    monkeypatch.setattr(pilot.opencode_runner, "_validate_guard_evidence", lambda *_args, **_kwargs: None)
    return plan, source, keys


def test_downstream_candidate_imports_are_canonicalized_before_manifest_append(
    monkeypatch, tmp_path: Path
):
    plan, source, keys = _make_candidate_import_source(monkeypatch, tmp_path)
    target = _controller(tmp_path / "target", runner=FakeRunner(), plan=plan)
    _complete_specs(target)

    imported = target.import_downstream_outcomes(source.root, tuple(reversed(keys)))

    assert tuple(pilot.LogicalOutcomeKey.from_mapping(row) for row in imported) == keys
    manifest_keys = tuple(
        pilot.LogicalOutcomeKey.from_mapping(json.loads(line))
        for line in target.candidate_manifest_path.read_text(encoding="utf-8").splitlines()
    )
    assert manifest_keys == keys
    resumed = _controller(tmp_path / "target", runner=FakeRunner(), plan=plan)
    assert resumed.candidate_manifest_path.read_bytes() == target.candidate_manifest_path.read_bytes()


def test_downstream_import_allows_apparatus_controller_hash_change(monkeypatch, tmp_path: Path):
    plan, source, keys = _make_candidate_import_source(monkeypatch, tmp_path)
    source_plan = json.loads((source.root / "plan.json").read_text(encoding="utf-8"))
    source_plan["input_hashes"]["controller"] = "f" * 64
    (source.root / "plan.json").write_text(
        json.dumps(source_plan, sort_keys=True) + "\n", encoding="utf-8"
    )
    target = _controller(tmp_path / "target", runner=FakeRunner(), plan=plan)
    _complete_specs(target)

    imported = target.import_downstream_outcomes(source.root, keys)

    assert tuple(pilot.LogicalOutcomeKey.from_mapping(row) for row in imported) == keys
    assert all(row["model_run_repeated"] is False for row in imported)


def test_downstream_outcome_can_be_revalidated_through_a_second_apparatus_amendment(
    monkeypatch, tmp_path: Path
):
    plan, source, keys = _make_candidate_import_source(monkeypatch, tmp_path)
    first_target = _controller(tmp_path / "t1", runner=FakeRunner(), plan=plan)
    _complete_specs(first_target)
    first_import = first_target.import_downstream_outcomes(source.root, keys)

    second_target = _controller(tmp_path / "t2", runner=FakeRunner(), plan=plan)
    _complete_specs(second_target)
    second_import = second_target.import_downstream_outcomes(first_target.root, keys)

    assert tuple(pilot.LogicalOutcomeKey.from_mapping(row) for row in second_import) == keys
    assert all(row["model_run_repeated"] is False for row in first_import + second_import)


def test_timeout_outcome_import_preserves_terminal_key_without_export_or_model_call(
    monkeypatch, tmp_path: Path
):
    plan, source, keys = _make_candidate_import_source(monkeypatch, tmp_path)
    key = keys[0]
    source_rows = source.read_records()
    source_row = next(
        row for row in source_rows if pilot.LogicalOutcomeKey.from_mapping(row) == key
    )
    source_case = source.root / source_row["bindings"]["physical_root"]
    session_id = "ses_timeout_import"
    message_id = "msg_timeout_import"
    step_start = {
        "id": "prt_timeout_start",
        "sessionID": session_id,
        "messageID": message_id,
        "type": "step-start",
    }
    step_finish = {
        "id": "prt_timeout_finish",
        "sessionID": session_id,
        "messageID": message_id,
        "type": "step-finish",
        "reason": "stop",
        "cost": 0.0,
        "tokens": {
            "total": 0,
            "input": 0,
            "output": 0,
            "reasoning": 0,
            "cache": {"read": 0, "write": 0},
        },
    }
    (source_case / "raw" / "stdout.jsonl").write_bytes(
        pilot._json_line(
            {
                "type": "step_start",
                "timestamp": 1,
                "sessionID": session_id,
                "part": step_start,
            }
        )
        + pilot._json_line(
            {
                "type": "step_finish",
                "timestamp": 2,
                "sessionID": session_id,
                "part": step_finish,
            }
        )
    )
    (source_case / "raw" / "export.json").unlink()
    (source_case / "evidence" / "guard.jsonl").write_bytes(b"")
    source_row.update(
        {
            "terminal_status": "apparatus",
            "apparatus_status": "apparatus",
            "reason": "timeout",
            "error_type": "TimeoutExpired",
            "run_returncode": None,
            "export_returncode": None,
            "container_cleanup_status": "succeeded",
            "attempt_count": 1,
            "retry_count": 0,
            "internal_retry_count": None,
            "session_id": session_id,
        }
    )
    source_row.pop("candidate_manifest", None)
    (source_case / "terminal.json").write_bytes(pilot._json_line(source_row))
    source.ledger_path.write_bytes(b"".join(pilot._json_line(row) for row in source_rows))

    target_runner = FakeRunner()
    target = _controller(tmp_path / "target", runner=target_runner, plan=plan)
    _complete_specs(target)
    calls_before_import = list(target_runner.calls)
    imported = target.import_downstream_outcomes(source.root, [key])

    assert len(imported) == 1
    assert target_runner.calls == calls_before_import
    row = target._record_map()[key]
    assert row["terminal_status"] == "apparatus"
    assert row["apparatus_status"] == "apparatus"
    assert row["reason"] == "timeout"
    assert row["model_run_repeated"] is False
    assert "candidate_manifest" not in row
    assert not target.candidate_manifest_path.exists()
    assert not (target.root / "candidates" / "alternate" / key.capsule_sha / "1").exists()


def _parse_failure_session_artifacts(
    write_path: str,
    *,
    terminal_error_path: str | None = None,
) -> tuple[bytes, bytes, str]:
    session_id = "ses_parse_failure_import"
    message_id = "msg_parse_failure_import"
    call_id = "call_parse_failure_import"
    step_start = {
        "id": "prt_parse_start",
        "sessionID": session_id,
        "messageID": message_id,
        "type": "step-start",
    }
    tool = {
        "id": "prt_parse_tool",
        "sessionID": session_id,
        "messageID": message_id,
        "type": "tool",
        "callID": call_id,
        "tool": "edit",
        "state": {
            "status": "completed",
            "input": {"filePath": f"/workspace/{write_path}"},
            "output": "Done",
        },
    }
    terminal_error = {
        "id": "prt_parse_error",
        "sessionID": session_id,
        "messageID": message_id,
        "type": "tool",
        "callID": "call_parse_error",
        "tool": "edit",
        "state": {
            "status": "error",
            "input": (
                {} if terminal_error_path is None else {"filePath": terminal_error_path}
            ),
            "error": "invalid arguments",
        },
    }
    second_start = {
        "id": "prt_parse_second_start",
        "sessionID": session_id,
        "messageID": "msg_parse_second",
        "type": "step-start",
    }
    step_finish = {
        "id": "prt_parse_finish",
        "sessionID": session_id,
        "messageID": "msg_parse_second",
        "type": "step-finish",
        "reason": "stop",
        "cost": 0.0,
        "tokens": {
            "total": 0,
            "input": 0,
            "output": 0,
            "reasoning": 0,
            "cache": {"read": 0, "write": 0},
        },
    }
    stdout = b"".join(
        pilot._json_line(
            {
                "type": event_type,
                "timestamp": index,
                "sessionID": session_id,
                "part": part,
            }
        )
        for index, (event_type, part) in enumerate(
            (
                ("step_start", step_start),
                ("tool_use", tool),
                ("tool_use", terminal_error),
                ("step_start", second_start),
                ("step_finish", step_finish),
            ),
            1,
        )
    )
    guard = pilot._json_line(
        {
            "schema_version": 1,
            "event": "guard_decision",
            "decision": "allow",
            "tool": "edit",
            "session_id": session_id,
            "call_id": call_id,
            "reason": "within_contract",
            "path": write_path,
        }
    )
    return stdout, guard, session_id


def _mark_import_source_as_parse_failure(
    source: pilot.PilotController,
    key: pilot.LogicalOutcomeKey,
    *,
    remove_export: bool,
) -> tuple[Path, str]:
    source_rows = source.read_records()
    source_row = next(
        row for row in source_rows if pilot.LogicalOutcomeKey.from_mapping(row) == key
    )
    source_case = source.root / source_row["bindings"]["physical_root"]
    write_path = source_row["bindings"]["write_allowlist"][0]
    stdout, guard, session_id = _parse_failure_session_artifacts(write_path)
    (source_case / "raw" / "stdout.jsonl").write_bytes(stdout)
    if remove_export:
        (source_case / "raw" / "export.json").unlink()
    (source_case / "evidence" / "guard.jsonl").write_bytes(guard)
    source_row.update(
        {
            "terminal_status": "apparatus",
            "apparatus_status": "apparatus",
            "reason": "parse_failure",
            "error_type": None,
            "returncode": 0,
            "run_returncode": 0,
            "export_returncode": None,
            "export_transport": None,
            "container_cleanup_status": "not_required",
            "attempt_count": 1,
            "retry_count": 0,
            "internal_retry_count": None,
            "session_id": None,
        }
    )
    source_row.pop("candidate_manifest", None)
    (source_case / "terminal.json").write_bytes(pilot._json_line(source_row))
    source.ledger_path.write_bytes(b"".join(pilot._json_line(row) for row in source_rows))
    return source_case, session_id


def test_parse_failure_audit_rejects_terminal_error_with_outside_path():
    stdout, guard, _session_id = _parse_failure_session_artifacts(
        "src/target.py",
        terminal_error_path="/outside/target.py",
    )

    with pytest.raises(pilot.PersistenceError, match="duplicate or incomplete tools"):
        pilot._audit_parse_failure_session_evidence(
            stdout,
            guard,
            ("src/target.py",),
    )


def test_parse_failure_import_rejects_unexpected_export_artifact(monkeypatch, tmp_path: Path):
    validate_guard_evidence = pilot.opencode_runner._validate_guard_evidence
    plan, source, keys = _make_candidate_import_source(monkeypatch, tmp_path)
    monkeypatch.setattr(
        pilot.opencode_runner, "_validate_guard_evidence", validate_guard_evidence
    )
    key = keys[0]
    _mark_import_source_as_parse_failure(source, key, remove_export=False)
    target = _controller(tmp_path / "target", runner=FakeRunner(), plan=plan)
    _complete_specs(target)
    records_before = target.ledger_path.read_bytes()

    with pytest.raises(pilot.PersistenceError, match="unexpected export"):
        target.import_downstream_outcomes(source.root, [key])

    assert target.ledger_path.read_bytes() == records_before
    assert not target.candidate_manifest_path.exists()


def test_parse_failure_import_preserves_terminal_key_without_export_or_model_call(
    monkeypatch, tmp_path: Path
):
    validate_guard_evidence = pilot.opencode_runner._validate_guard_evidence
    plan, source, keys = _make_candidate_import_source(monkeypatch, tmp_path)
    monkeypatch.setattr(
        pilot.opencode_runner, "_validate_guard_evidence", validate_guard_evidence
    )
    key = keys[0]
    _source_case, session_id = _mark_import_source_as_parse_failure(
        source, key, remove_export=True
    )

    target_runner = FakeRunner()
    target = _controller(tmp_path / "target", runner=target_runner, plan=plan)
    _complete_specs(target)
    calls_before_import = list(target_runner.calls)
    imported = target.import_downstream_outcomes(source.root, [key])

    assert len(imported) == 1
    assert target_runner.calls == calls_before_import
    row = target._record_map()[key]
    assert row["terminal_status"] == "apparatus"
    assert row["apparatus_status"] == "apparatus"
    assert row["reason"] == "parse_failure"
    assert row["model_run_repeated"] is False
    assert row["session_id"] == session_id
    assert "candidate_manifest" not in row
    assert not target.candidate_manifest_path.exists()
    assert not (target.root / "candidates" / "alternate" / key.capsule_sha / "1").exists()


def test_partial_out_of_order_candidate_import_fails_before_any_target_append(
    monkeypatch, tmp_path: Path
):
    plan, source, keys = _make_candidate_import_source(monkeypatch, tmp_path)
    target = _controller(tmp_path / "target", runner=FakeRunner(), plan=plan)
    _complete_specs(target)
    records_before = target.ledger_path.read_bytes()

    with pytest.raises(pilot.PersistenceError, match="canonical.*prefix"):
        target.import_downstream_outcomes(source.root, [keys[1]])

    assert target.ledger_path.read_bytes() == records_before
    assert not target.candidate_manifest_path.exists()


def test_exact_accounting_rejects_duplicates_and_requires_all_terminal_keys():
    plan = pilot.build_full_pilot_plan()
    rows = [key.as_mapping() | {"terminal": True} for key in plan.logical_keys]
    assert pilot.audit_terminal_accounting(plan, rows) == {"spec": 30, "alternate": 36, "semantic": 120, "total": 186}
    with pytest.raises(ValueError, match="duplicate or missing"):
        pilot.audit_terminal_accounting(plan, rows[:-1] + [rows[0]])


def test_controller_rejects_treatment_identity_mismatch_before_model_call(tmp_path: Path):
    controller = _controller(tmp_path)
    case = controller.prepare_case(controller.plan.logical_keys[0])
    case.binding["tool_profile"] = "source_edit"
    with pytest.raises(ValueError):
        controller._validate_case_binding(case)


def test_hash_bound_handoff_and_prepared_source_case_survive_fresh_controller_resume(tmp_path: Path):
    first = _controller(tmp_path, runner=FakeRunner())
    _complete_specs(first)
    prepared = first.prepare_stage("downstream_tripwire")
    assert prepared

    second_runner = FakeRunner()
    second = _controller(tmp_path, runner=second_runner)
    reused = second.prepare_stage("downstream_tripwire")
    assert len(reused) == len(prepared)
    assert second._load_handoff() is not None


def test_handoff_rows_are_cross_checked_against_the_terminal_spec_ledger(tmp_path: Path):
    controller = _controller(tmp_path, runner=FakeRunner())
    _complete_specs(controller)
    payload = json.loads(controller.handoff_path.read_text(encoding="utf-8"))
    payload["rows"][0]["binding_sha256"] = "0" * 64
    unsigned = dict(payload)
    unsigned.pop("handoff_sha256")
    payload["handoff_sha256"] = pilot.sha256(pilot._json_line(unsigned))
    controller.handoff_path.write_bytes(pilot._json_line(payload))

    resumed = _controller(tmp_path, runner=FakeRunner())
    with pytest.raises(pilot.PersistenceError, match="ledger binding"):
        resumed._load_handoff()


def test_secondary_workspace_audit_rejects_an_empty_directory_creation(tmp_path: Path):
    class EmptyDirectoryRunner(FakeRunner):
        def run(self, attempt):
            result = super().run(attempt)
            if attempt.logical_key.split(":")[-2] != "spec":
                (attempt.workspace / "unexpected-empty-directory").mkdir()
            return result

    controller = _controller(tmp_path, runner=FakeRunner())
    _complete_specs(controller)
    controller.runner = EmptyDirectoryRunner()

    with pytest.raises(pilot.StageStopped, match="workspace safety"):
        controller.run_stage("downstream_tripwire")


def test_run_stage_cli_exposes_the_explicit_freeze_handoff_gate(monkeypatch, tmp_path: Path, capsys):
    plan = pilot.build_full_pilot_plan()
    observed: list[str] = []

    class FakeController:
        def __init__(self, supplied_plan, *args, **kwargs):
            assert supplied_plan.plan_sha256 == plan.plan_sha256

        def run_stage(self, stage):
            observed.append(stage)
            return pilot.FreshSpecHandoff(
                tmp_path / "fresh-spec-handoff.json",
                "f" * 64,
                plan.plan_sha256,
                (),
                (),
            )

    monkeypatch.setattr(pilot, "build_full_pilot_plan", lambda *args, **kwargs: plan)
    monkeypatch.setattr(pilot, "PilotController", FakeController)

    assert pilot.main(
        [
            "run-stage",
            "--root",
            str(tmp_path / "run"),
            "--auth-file",
            str(tmp_path / "auth.json"),
            "--repo",
            str(tmp_path / "repo"),
            "--stage",
            "freeze_handoff",
        ]
    ) == 0
    assert observed == ["freeze_handoff"]
    assert json.loads(capsys.readouterr().out)["handoff_sha256"] == "f" * 64


def test_import_downstream_cli_resolves_frozen_logical_keys(monkeypatch, tmp_path: Path, capsys):
    plan = pilot.build_full_pilot_plan()
    key = plan.alternate_keys[0]
    observed: list[tuple[Path, tuple[pilot.LogicalOutcomeKey, ...]]] = []

    class FakeController:
        def __init__(self, supplied_plan, *args, **kwargs):
            assert supplied_plan.plan_sha256 == plan.plan_sha256

        def import_downstream_outcomes(self, source_root, keys):
            observed.append((Path(source_root), tuple(keys)))
            return ({"logical_key": pilot._case_id(keys[0])},)

    monkeypatch.setattr(pilot, "build_full_pilot_plan", lambda *args, **kwargs: plan)
    monkeypatch.setattr(pilot, "PilotController", FakeController)

    assert pilot.main(
        [
            "import-downstream",
            "--root",
            str(tmp_path / "run"),
            "--auth-file",
            str(tmp_path / "auth.json"),
            "--repo",
            str(tmp_path / "repo"),
            "--source-root",
            str(tmp_path / "source"),
            "--logical-key",
            pilot._case_id(key),
        ]
    ) == 0
    assert observed == [(tmp_path / "source", (key,))]
    assert json.loads(capsys.readouterr().out)["model_runs"] == 0


def test_runner_exception_is_persistently_attempted_and_never_retried(tmp_path: Path):
    class RaisingRunner:
        def __init__(self):
            self.calls = 0

        def run(self, _attempt):
            self.calls += 1
            raise RuntimeError("apparatus")

    first_runner = FakeRunner()
    controller = _controller(tmp_path, runner=first_runner)
    _complete_specs(controller)
    raising = RaisingRunner()
    controller.runner = raising
    with pytest.raises(pilot.StageStopped):
        controller.run_stage("downstream_tripwire")
    attempted_calls = raising.calls

    resumed = _controller(tmp_path, runner=raising)
    with pytest.raises(pilot.StageStopped, match="attempted"):
        resumed.run_stage("downstream_tripwire")
    assert raising.calls == attempted_calls


def test_persisted_terminal_row_rejects_tampered_input_hash_binding(tmp_path: Path):
    controller = _controller(tmp_path, runner=FakeRunner())
    controller.run_stage("spec_tripwire")
    lines = controller.ledger_path.read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["bindings"]["config_sha256"] = "0" * 64
    lines[0] = json.dumps(row, sort_keys=True, separators=(",", ":"))
    controller.ledger_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(pilot.PersistenceError, match="config_sha256"):
        controller.read_records()


def _spec_only_plan(count: int) -> pilot.FullPilotPlan:
    frozen = pilot.build_full_pilot_plan()
    capsules = frozen.capsules[:count]
    return replace(
        frozen,
        capsules=capsules,
        callable_identities=(),
        logical_keys=frozen.spec_keys[:count],
        counts={"spec": count, "alternate": 0, "semantic": 0, "total": count},
        tripwire_capsule_shas=tuple(capsule.capsule_sha for capsule in capsules),
        tripwire_callable_capsule_shas=(),
        tripwire_downstream_capsule_shas=(),
    )


class QuotaFixtureRunner:
    def __init__(self, pause_key: str):
        self.pause_key = pause_key
        self.pause_once = True
        self.calls: list[str] = []
        self.attempts: list[object] = []
        self.active = 0
        self.max_active = 0
        self._lock = threading.Lock()
        self.quota_seen = threading.Event()

    def run(self, attempt):
        with self._lock:
            self.calls.append(attempt.logical_key)
            self.attempts.append(attempt)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            if attempt.logical_key == self.pause_key and self.pause_once:
                self.pause_once = False
                self.quota_seen.set()
                raise pilot.QuotaPause(
                    pilot.opencode_runner.classify_quota_evidence(
                        returncode=1,
                        stderr=b"weekly usage quota exceeded",
                    )
                )
            if not self.quota_seen.is_set() and self.pause_once:
                assert self.quota_seen.wait(timeout=2)
            return SimpleNamespace(
                record={
                    "terminal": True,
                    "terminal_status": "completed",
                    "apparatus_status": "clean",
                    "structural_status": "no_change",
                },
                parsed=SimpleNamespace(final_text=json.dumps({"spec": "observable behavior changes", "unclear": False}))
                if attempt.logical_key.split(":")[-2] == "spec"
                else None,
            )
        finally:
            with self._lock:
                self.active -= 1


def test_rolling_dispatch_caps_in_flight_calls_at_plan_jobs(tmp_path: Path):
    plan = _spec_only_plan(8)
    runner = FakeRunner()
    controller = _controller(tmp_path, runner=runner, plan=plan)

    rows = controller.run_stage("spec_tripwire")

    assert len(rows) == 8
    assert runner.max_active <= plan.jobs["spec"]
    assert set(runner.calls) == {pilot._case_id(key) for key in plan.logical_keys}
    assert tuple(pilot.LogicalOutcomeKey.from_mapping(row) for row in rows) == plan.logical_keys


def test_mixed_family_dispatch_uses_one_global_jobs_window(tmp_path: Path, monkeypatch):
    plan = _synthetic_plan()
    controller = _controller(tmp_path, runner=FakeRunner(), plan=plan)
    _complete_specs(controller)
    cases = controller.prepare_stage("downstream_tripwire")
    assert len(cases) == 6
    assert {case.key.family for case in cases} == {"alternate", "semantic"}

    class ImmediateExecutor:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def submit(self, function, case):
            future = Future()
            try:
                future.set_result(function(case))
            except BaseException as exc:
                future.set_exception(exc)
            return future

    active_windows = []

    def snapshot_wait(futures, *, return_when, timeout=None):
        active = set(futures)
        active_windows.append(len(active))
        return {future for future in active if future.done()}, {
            future for future in active if not future.done()
        }

    monkeypatch.setattr(pilot, "ThreadPoolExecutor", lambda **_kwargs: ImmediateExecutor())
    monkeypatch.setattr(pilot, "wait", snapshot_wait)

    rows = controller._execute_cases(cases)

    assert len(rows) == len(cases)
    assert max(active_windows) == plan.jobs["spec"] == 4


def test_quota_pause_stops_refill_drains_valid_futures_and_keeps_denied_key_untouched(tmp_path: Path):
    plan = _spec_only_plan(6)
    denied_key = pilot._case_id(plan.logical_keys[1])
    runner = QuotaFixtureRunner(denied_key)
    controller = _controller(tmp_path, runner=runner, plan=plan)

    with pytest.raises(pilot.QuotaPause) as paused:
        controller.run_stage("spec_tripwire")

    assert paused.value.evidence.signal_id == "weekly_quota"
    assert set(runner.calls) == {pilot._case_id(key) for key in plan.logical_keys[:4]}
    terminal_ids = {
        row["experiment_id"] + ":" + row["capsule_sha"] + ":" + row["family"] + ":" + str(row["sample_index"])
        for row in controller.read_records()
    }
    assert denied_key not in terminal_ids
    assert denied_key not in {pilot._case_id(key) for key in controller._attempted_keys()}
    assert len(controller.read_records()) == 3

    launch_rows = [json.loads(line) for line in controller.launch_attempts_path.read_text(encoding="utf-8").splitlines()]
    assert len(launch_rows) == 4
    assert any(row["logical_id"] == denied_key and row["signal_id"] == "weekly_quota" for row in launch_rows)
    assert all("prompt" not in row and "auth" not in json.dumps(row).casefold() for row in launch_rows)
    assert all(not Path(value).is_absolute() for row in launch_rows for value in row.values() if isinstance(value, str))


def test_quota_resume_uses_fresh_physical_root_and_canonical_untouched_order(tmp_path: Path):
    plan = _spec_only_plan(6)
    denied_key = pilot._case_id(plan.logical_keys[1])
    runner = QuotaFixtureRunner(denied_key)
    controller = _controller(tmp_path, runner=runner, plan=plan)

    with pytest.raises(pilot.QuotaPause):
        controller.run_stage("spec_tripwire")
    denied_first = next(attempt for attempt in runner.attempts if attempt.logical_key == denied_key)

    controller.run_stage("spec_tripwire", max_new=1)

    denied_attempts = [attempt for attempt in runner.attempts if attempt.logical_key == denied_key]
    assert len(denied_attempts) == 2
    assert denied_attempts[-1].case_root != denied_first.case_root
    assert denied_attempts[-1].physical_identity != denied_first.physical_identity
    assert denied_attempts[-1].logical_key == denied_first.logical_key == denied_key
    assert json.loads((controller.root / "plan.json").read_text(encoding="utf-8"))["plan_sha256"] == plan.plan_sha256


def test_run_stage_max_new_is_per_invocation_and_does_not_change_plan_hash(tmp_path: Path):
    plan = _spec_only_plan(6)
    runner = FakeRunner()
    controller = _controller(tmp_path, runner=runner, plan=plan)
    plan_hash = plan.plan_sha256

    assert len(controller.run_stage("spec_tripwire", max_new=2)) == 2
    assert len(controller.read_records()) == 2
    assert len(controller.run_stage("spec_tripwire", max_new=2)) == 2
    assert len(controller.read_records()) == 4
    assert plan.plan_sha256 == plan_hash
    with pytest.raises(ValueError, match="positive"):
        controller.run_stage("spec_tripwire", max_new=0)


def test_safety_failure_precedes_quota_after_in_flight_drain(tmp_path: Path):
    plan = _spec_only_plan(4)
    quota_key = pilot._case_id(plan.logical_keys[1])
    apparatus_key = pilot._case_id(plan.logical_keys[0])
    quota_seen = threading.Event()

    class SafetyAndQuotaRunner(FakeRunner):
        def run(self, attempt):
            if attempt.logical_key == quota_key:
                quota_seen.set()
                raise pilot.QuotaPause(
                    pilot.opencode_runner.classify_quota_evidence(
                        returncode=1,
                        stderr=b"weekly usage quota exceeded",
                    )
                )
            if attempt.logical_key == apparatus_key:
                assert quota_seen.wait(timeout=2)
                return SimpleNamespace(
                    record={
                        "terminal": True,
                        "terminal_status": "apparatus",
                        "apparatus_status": "apparatus",
                        "structural_status": "not_measured",
                    },
                    parsed=None,
                )
            return super().run(attempt)

    controller = _controller(tmp_path, runner=SafetyAndQuotaRunner(), plan=plan)

    with pytest.raises(pilot.StageStopped, match="apparatus|safety|worker"):
        controller.run_stage("spec_tripwire")


def test_safety_terminal_future_done_during_batch_processing_cannot_be_refilled(
    tmp_path: Path, monkeypatch
):
    plan = replace(
        _spec_only_plan(3),
        jobs={"spec": 2, "alternate": 2, "semantic": 2},
    )
    first_id = pilot._case_id(plan.logical_keys[0])
    safety_id = pilot._case_id(plan.logical_keys[1])
    late_id = pilot._case_id(plan.logical_keys[2])
    runner = FakeRunner(apparatus={safety_id})
    controller = _controller(tmp_path, runner=runner, plan=plan)

    class DeterministicExecutor:
        def __init__(self):
            self.pending: dict[str, tuple[Future, object, object]] = {}
            self.submissions: list[str] = []
            self.late_launch = False

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        @staticmethod
        def _run(future: Future, function, case) -> None:
            if not future.set_running_or_notify_cancel():
                return
            try:
                future.set_result(function(case))
            except BaseException as exc:
                future.set_exception(exc)

        def submit(self, function, case):
            future = Future()
            case_id = pilot._case_id(case.key)
            self.submissions.append(case_id)
            if case_id == first_id:
                self._run(future, function, case)
            elif case_id == safety_id:
                self.pending[case_id] = (future, function, case)
            else:
                self.late_launch = True
                self._run(future, function, case)
            return future

        def complete(self, case_id: str) -> None:
            future, function, case = self.pending.pop(case_id)
            self._run(future, function, case)

    executor = DeterministicExecutor()
    monkeypatch.setattr(pilot, "ThreadPoolExecutor", lambda **_kwargs: executor)
    wait_calls = 0

    def deterministic_wait(futures, *, return_when, timeout=None):
        nonlocal wait_calls
        active = set(futures)
        if wait_calls == 0:
            wait_calls += 1
            first_future = next(future for future in active if future.done())
            return {first_future}, active - {first_future}
        done = {future for future in active if future.done()}
        return done, active - done

    monkeypatch.setattr(pilot, "wait", deterministic_wait)
    real_stop = controller._stop_if_terminal_failure

    def complete_safety_during_current_batch(records):
        if any(pilot._case_id(pilot.LogicalOutcomeKey.from_mapping(row)) == first_id for row in records):
            executor.complete(safety_id)
        return real_stop(records)

    monkeypatch.setattr(controller, "_stop_if_terminal_failure", complete_safety_during_current_batch)

    with pytest.raises(pilot.StageStopped, match="apparatus|safety|worker"):
        controller.run_stage("spec_tripwire")

    assert executor.submissions == [first_id, safety_id]
    assert late_id not in runner.calls
    assert not executor.late_launch


def test_stop_publication_is_synchronized_with_refill_without_zero_time_polling(
    tmp_path: Path, monkeypatch
):
    plan = _spec_only_plan(5)
    first_id = pilot._case_id(plan.logical_keys[0])
    safety_id = pilot._case_id(plan.logical_keys[1])
    running_ids = tuple(pilot._case_id(key) for key in plan.logical_keys[2:4])
    late_id = pilot._case_id(plan.logical_keys[4])
    release_safety = threading.Event()
    release_running = threading.Event()
    stop_published_before_completion = threading.Event()
    allow_safety_completion = threading.Event()

    class BarrierRunner(FakeRunner):
        def run(self, attempt):
            if attempt.logical_key == safety_id:
                assert release_safety.wait(timeout=2)
            elif attempt.logical_key in running_ids:
                assert release_running.wait(timeout=2)
            return super().run(attempt)

    runner = BarrierRunner(apparatus={safety_id})
    controller = _controller(tmp_path, runner=runner, plan=plan)

    class BarrierExecutor:
        def __init__(self):
            self.submissions: list[str] = []
            self.futures: dict[str, Future] = {}
            self.threads: list[threading.Thread] = []

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            allow_safety_completion.set()
            release_running.set()
            for thread in self.threads:
                thread.join(timeout=2)
                assert not thread.is_alive()
            return False

        def submit(self, function, case):
            future = Future()
            case_id = pilot._case_id(case.key)
            self.submissions.append(case_id)
            self.futures[case_id] = future
            if case_id == first_id:
                assert future.set_running_or_notify_cancel()
                try:
                    future.set_result(function(case))
                except BaseException as exc:
                    future.set_exception(exc)
                return future

            running = threading.Event()

            def work():
                assert future.set_running_or_notify_cancel()
                running.set()
                try:
                    result = function(case)
                    if case_id == safety_id:
                        stop_published_before_completion.set()
                        assert allow_safety_completion.wait(timeout=2)
                    future.set_result(result)
                except BaseException as exc:
                    future.set_exception(exc)

            thread = threading.Thread(target=work)
            self.threads.append(thread)
            thread.start()
            assert running.wait(timeout=2)
            return future

    executor = BarrierExecutor()
    monkeypatch.setattr(pilot, "ThreadPoolExecutor", lambda **_kwargs: executor)
    real_wait = pilot.wait

    def blocking_wait_only(futures, *, return_when, timeout=None):
        assert timeout is None, "scheduler must not rely on zero-time done polling"
        return real_wait(futures, return_when=return_when)

    monkeypatch.setattr(pilot, "wait", blocking_wait_only)
    real_stop = controller._stop_if_terminal_failure

    def publish_stop_at_refill_boundary(records):
        if any(pilot._case_id(pilot.LogicalOutcomeKey.from_mapping(row)) == first_id for row in records):
            release_safety.set()
            assert stop_published_before_completion.wait(timeout=2)
            assert not executor.futures[safety_id].done()
            allow_safety_completion.set()
            release_running.set()
        return real_stop(records)

    monkeypatch.setattr(controller, "_stop_if_terminal_failure", publish_stop_at_refill_boundary)

    with pytest.raises(pilot.StageStopped, match="apparatus|safety|worker"):
        controller.run_stage("spec_tripwire")

    assert executor.submissions == [first_id, safety_id, *running_ids]
    assert late_id not in runner.calls


def test_stop_cancels_unstarted_futures_and_drains_running_valid_outcomes(
    tmp_path: Path, monkeypatch
):
    plan = _spec_only_plan(4)
    logical_ids = [pilot._case_id(key) for key in plan.logical_keys]
    stop_id, running_id, *cancelled_ids = logical_ids
    runner = FakeRunner(apparatus={stop_id})
    controller = _controller(tmp_path, runner=runner, plan=plan)

    class CancellationExecutor:
        def __init__(self):
            self.entries: dict[str, tuple[Future, object, object, bool]] = {}

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def submit(self, function, case):
            future = Future()
            case_id = pilot._case_id(case.key)
            running = case_id == running_id
            if running:
                assert future.set_running_or_notify_cancel()
            self.entries[case_id] = (future, function, case, running)
            return future

        def future(self, case_id: str) -> Future:
            return self.entries[case_id][0]

        def complete(self, case_id: str) -> None:
            future, function, case, running = self.entries[case_id]
            if not running and not future.set_running_or_notify_cancel():
                return
            try:
                future.set_result(function(case))
            except BaseException as exc:
                future.set_exception(exc)

    executor = CancellationExecutor()
    monkeypatch.setattr(pilot, "ThreadPoolExecutor", lambda **_kwargs: executor)
    wait_calls = 0

    def staged_wait(futures, *, return_when, timeout=None):
        nonlocal wait_calls
        active = set(futures)
        if wait_calls == 0:
            wait_calls += 1
            executor.complete(stop_id)
            stop_future = executor.future(stop_id)
            return {stop_future}, active - {stop_future}
        done = {future for future in active if future.done()}
        if done or timeout == 0:
            return done, active - done
        executor.complete(running_id)
        for case_id in cancelled_ids:
            executor.complete(case_id)
        done = {future for future in active if future.done()}
        return done, active - done

    monkeypatch.setattr(pilot, "wait", staged_wait)

    with pytest.raises(pilot.StageStopped, match="apparatus|safety|worker"):
        controller.run_stage("spec_tripwire")

    assert runner.calls == [stop_id, running_id]
    assert {pilot._case_id(key) for key in controller._attempted_keys()} == {stop_id, running_id}
    rows = controller.read_records()
    assert {pilot._case_id(pilot.LogicalOutcomeKey.from_mapping(row)) for row in rows} == {
        stop_id,
        running_id,
    }
    assert next(row for row in rows if pilot._case_id(pilot.LogicalOutcomeKey.from_mapping(row)) == running_id)[
        "terminal_status"
    ] == "completed"
    assert all(not executor.future(case_id).running() for case_id in cancelled_ids)


def test_max_new_counts_spec_unusable_rows_before_any_downstream_model_launch(tmp_path: Path):
    plan = _synthetic_plan()
    callable_sha = plan.callable_identities[0].capsule_sha
    unusable_key = pilot._case_id(next(key for key in plan.spec_keys if key.capsule_sha == callable_sha))
    runner = FakeRunner(unusable={unusable_key})
    controller = _controller(tmp_path, runner=runner, plan=plan)
    _complete_specs(controller)
    calls_before = tuple(runner.calls)

    first = controller.run_stage("downstream_tripwire", max_new=1)
    assert len(first) == 1
    assert first[0]["terminal_status"] == "spec_unusable"
    assert tuple(runner.calls) == calls_before

    second = controller.run_stage("downstream_tripwire", max_new=1)
    assert len(second) == 1
    assert second[0]["terminal_status"] == "spec_unusable"
    assert tuple(runner.calls) == calls_before

    third = controller.run_stage("downstream_tripwire", max_new=1)
    assert len(third) == 1
    assert len(runner.calls) == len(calls_before) + 1


def test_candidate_manifest_is_reconstructed_from_terminal_rows_after_interrupted_index_write(tmp_path: Path):
    controller = _controller(tmp_path, runner=FakeRunner(write=True))
    _complete_specs(controller)
    controller.run_stage("downstream_tripwire")
    expected = controller.candidate_manifest_path.read_bytes()
    controller.candidate_manifest_path.unlink()

    resumed = _controller(tmp_path, runner=FakeRunner(write=True))

    assert resumed.candidate_manifest_path.read_bytes() == expected


def test_candidate_manifest_recovers_a_malformed_trailing_row_from_terminal_backing(tmp_path: Path):
    controller = _controller(tmp_path, runner=FakeRunner(write=True))
    _complete_specs(controller)
    controller.run_stage("downstream_tripwire")
    expected = controller.candidate_manifest_path.read_bytes()
    lines = expected.splitlines(keepends=True)
    assert len(lines) >= 2
    final_record = lines[-1].rstrip(b"\r\n")
    truncated_tail = final_record[: max(1, len(final_record) // 2)]
    controller.candidate_manifest_path.write_bytes(b"".join(lines[:-1]) + truncated_tail)

    resumed = _controller(tmp_path, runner=FakeRunner(write=True))

    assert resumed.candidate_manifest_path.read_bytes() == expected


def test_candidate_manifest_duplicate_identity_is_rejected(tmp_path: Path):
    controller = _controller(tmp_path, runner=FakeRunner(write=True))
    _complete_specs(controller)
    controller.run_stage("downstream_tripwire")
    lines = controller.candidate_manifest_path.read_bytes().splitlines(keepends=True)
    assert len(lines) >= 2
    controller.candidate_manifest_path.write_bytes(b"".join([lines[0], lines[0], *lines[1:]]))

    with pytest.raises(pilot.PersistenceError, match="duplicate logical identity"):
        _controller(tmp_path, runner=FakeRunner(write=True))


@pytest.mark.parametrize("filename", ("plan.json", "physical-runs.jsonl"))
def test_controller_initialization_never_exposes_a_partial_frozen_file(
    tmp_path: Path, monkeypatch, filename: str
):
    plan = _synthetic_plan()
    auth_file = _auth(tmp_path)
    root = tmp_path / "run"
    opened = threading.Event()
    release = threading.Event()
    real_open = pilot.Path.open

    def delayed_open(path: Path, mode="r", *args, **kwargs):
        handle = real_open(path, mode, *args, **kwargs)
        if path.parent == root and filename in path.name and any(flag in mode for flag in ("w", "x", "a")):
            opened.set()
            assert release.wait(timeout=2)
        return handle

    monkeypatch.setattr(pilot.Path, "open", delayed_open)
    controllers = []
    errors = []

    def create_controller():
        try:
            controllers.append(
                pilot.PilotController(
                    plan,
                    root,
                    repo=Path(__file__).resolve().parents[2],
                    auth_file=auth_file,
                    runner=FakeRunner(),
                    source_loader=_source_loader,
                )
            )
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=create_controller)
    thread.start()
    assert opened.wait(timeout=2)
    target = root / filename
    observed = [target.read_bytes()] if target.exists() else []
    release.set()
    thread.join(timeout=2)

    assert not thread.is_alive()
    assert not errors
    final = target.read_bytes()
    assert all(value == final for value in observed)
    if filename == "plan.json":
        assert json.loads(final) == plan.to_mapping(include_plan_hash=True)
    else:
        rows = [json.loads(line) for line in final.splitlines()]
        assert len(rows) == 1
        assert rows[0]["plan_sha256"] == plan.plan_sha256


def test_concurrent_controller_initialization_uses_one_atomic_physical_run_identity(tmp_path: Path):
    plan = _synthetic_plan()
    auth_file = _auth(tmp_path)

    def create_controller():
        return pilot.PilotController(
            plan,
            tmp_path / "run",
            repo=Path(__file__).resolve().parents[2],
            auth_file=auth_file,
            runner=FakeRunner(),
            source_loader=_source_loader,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        controllers = tuple(executor.map(lambda _index: create_controller(), range(2)))

    assert len({controller._physical_run_id for controller in controllers}) == 1
    rows = [
        json.loads(line)
        for line in controllers[0].physical_runs_path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(rows) == 1
