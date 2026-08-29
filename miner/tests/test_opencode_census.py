from __future__ import annotations

from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from miner import opencode_full_pilot as pilot
from miner import opencode_census as census
from miner import opencode_census_schedule as schedule_contract
from miner.opencode_census_schedule import derive_schedule


REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEDULE = REPO_ROOT / "docs" / "miner" / "2026-08-26-opencode-go-census-schedule.json"
CAPSULES = REPO_ROOT / "docs" / "miner" / "2026-08-20-census-capsules.json"


def _plan() -> pilot.FullPilotPlan:
    return census.build_census_plan(SCHEDULE, CAPSULES)


def _small_plan() -> pilot.FullPilotPlan:
    full = _plan()
    selected = set(full.tripwire_downstream_capsule_shas)
    capsules = tuple(capsule for capsule in full.capsules if capsule.capsule_sha in selected)
    callable_identities = tuple(
        identity for identity in full.callable_identities if identity.capsule_sha in selected
    )
    logical_keys = (
        tuple(key for key in full.spec_keys if key.capsule_sha in selected)
        + tuple(key for key in full.alternate_keys if key.capsule_sha in selected)
        + tuple(key for key in full.semantic_keys if key.capsule_sha in selected)
    )
    return replace(
        full,
        capsules=capsules,
        callable_identities=callable_identities,
        logical_keys=logical_keys,
        counts={"spec": 3, "alternate": 6, "semantic": 12, "total": 21},
        tripwire_capsule_shas=tuple(capsule.capsule_sha for capsule in capsules),
        tripwire_callable_capsule_shas=tuple(capsule.capsule_sha for capsule in capsules),
        tripwire_downstream_capsule_shas=tuple(capsule.capsule_sha for capsule in capsules),
    )


def _source_loader(capsule: pilot.FrozenCapsule) -> pilot.SourceBundle:
    before = {path: b"VALUE = 1\n" for path in capsule.source_files}
    after = {path: b"VALUE = 2\n" for path in capsule.source_files}
    reference_diff = "".join(
        f"diff --git a/{path} b/{path}\n"
        f"--- a/{path}\n"
        f"+++ b/{path}\n"
        "@@ -1 +1 @@\n"
        "-VALUE = 1\n"
        "+VALUE = 2\n"
        for path in capsule.source_files
    )
    return pilot.SourceBundle(
        capsule_sha=capsule.capsule_sha,
        parent_sha=capsule.parent_sha,
        subject="fake census subject",
        buggy_parent_source=before,
        gold_applied_source=after,
        allowed_write_paths=tuple(capsule.source_files),
        reference_source_diff=reference_diff,
        spec_regions_text="\n".join(
            f"### FILE: {path}\n# frozen parent region" for path in capsule.source_files
        ),
    )


class FakeRunner:
    def __init__(self, *, unusable: set[str] | None = None):
        self.unusable = unusable or set()
        self.calls: list[str] = []

    def run(self, attempt):
        self.calls.append(attempt.logical_key)
        family = attempt.logical_key.split(":")[-2]
        if family == "spec":
            final_text = "" if attempt.logical_key in self.unusable else json.dumps(
                {"spec": "observable behavior changes", "unclear": False}
            )
            return SimpleNamespace(
                record={
                    "terminal": True,
                    "terminal_status": "completed",
                    "apparatus_status": "clean",
                    "structural_status": "no_change",
                },
                parsed=SimpleNamespace(final_text=final_text),
            )
        return SimpleNamespace(
            record={
                "terminal": True,
                "terminal_status": "completed",
                "apparatus_status": "clean",
                "structural_status": "no_change",
            },
            parsed=None,
        )


def _auth(tmp_path: Path) -> Path:
    path = tmp_path.parent / f"{tmp_path.name}-external-auth.json"
    path.write_text(json.dumps({"access_token": "outside-run-root"}), encoding="utf-8")
    return path


def _controller(tmp_path: Path, *, runner: FakeRunner | None = None, plan=None) -> pilot.PilotController:
    return pilot.PilotController(
        plan or _small_plan(),
        tmp_path / "run",
        repo=REPO_ROOT,
        project_root=REPO_ROOT,
        auth_file=_auth(tmp_path),
        runner=runner or FakeRunner(),
        source_loader=_source_loader,
    )


def test_census_plan_preserves_exact_schedule_order_counts_hashes_and_profiles():
    schedule = census.load_schedule(SCHEDULE)
    plan = _plan()
    again = census.build_census_plan(SCHEDULE, CAPSULES)

    assert plan.experiment_id == "opencode-go-census-v1"
    assert plan.counts == {"spec": 322, "alternate": 264, "semantic": 1266, "total": 1852}
    assert len(plan.logical_keys) == 1852
    assert len(set(plan.logical_keys)) == 1852
    assert tuple(
        (key.family, key.capsule_sha, key.sample_index)
        for key in plan.logical_keys
    ) == tuple(
        (key.family, key.capsule_sha, key.sample_index)
        for key in schedule.logical_keys
    )
    assert plan.input_hashes["schedule"] == schedule.schedule_sha256
    assert plan.capsule_source_sha256 == schedule.capsule_source_sha256
    assert plan.callable_source_sha256 == schedule.claude_manifest_sha256
    assert plan.jobs == {"spec": 4, "alternate": 4, "semantic": 4}
    assert plan.plan_sha256 == again.plan_sha256
    assert plan.to_json_bytes() == again.to_json_bytes()

    assert plan.treatment["spec"]["tool_profile"] == "none"
    assert plan.treatment["spec"]["write_allowlist"] == []
    assert plan.treatment["alternate"]["tool_profile"] == "source_edit"
    assert plan.treatment["semantic"]["tool_profile"] == "source_edit"
    assert plan.treatment["alternate"]["candidate_bases"] == {"alternate": "parent", "semantic": "gold"}
    assert plan.treatment["semantic"]["candidate_bases"] == {"alternate": "parent", "semantic": "gold"}
    assert plan.historical_spec_texts == {}


def test_census_plan_freezes_three_spec_and_three_capsule_downstream_tripwires_before_outcomes(tmp_path: Path):
    schedule = census.load_schedule(SCHEDULE)
    plan = _plan()
    alternate_capsules = {key.capsule_sha for key in schedule.alternate_keys}
    semantic_capsules = {key.capsule_sha for key in schedule.semantic_keys}
    expected_downstream = tuple(
        capsule.capsule_sha
        for capsule in schedule.capsules
        if capsule.capsule_sha in alternate_capsules and capsule.capsule_sha in semantic_capsules
    )[:3]

    assert plan.tripwire_capsule_shas == tuple(capsule.capsule_sha for capsule in schedule.capsules[:3])
    assert plan.tripwire_downstream_capsule_shas == expected_downstream
    assert plan.tripwire_callable_capsule_shas == expected_downstream
    controller = _controller(tmp_path, plan=plan)
    keys = controller._stage_keys("downstream_tripwire")
    assert len(keys) == 18
    assert {key.capsule_sha for key in keys} == set(expected_downstream)
    assert {key.family for key in keys} == {"alternate", "semantic"}


def test_census_controller_stages_spec_empty_and_downstream_source_only_contexts(tmp_path: Path):
    controller = _controller(tmp_path)
    first_spec = controller.prepare_case(controller.plan.spec_keys[0])
    assert first_spec is not None
    assert first_spec.attempt.tool_profile == "none"
    assert first_spec.attempt.write_allowlist == ()
    assert not any(first_spec.attempt.workspace.iterdir())

    controller.run_stage("spec_tripwire")
    controller.freeze_handoff()
    alternate = controller.prepare_case(controller.plan.alternate_keys[0])
    semantic = controller.prepare_case(controller.plan.semantic_keys[0])
    assert alternate is not None and semantic is not None
    assert alternate.binding["candidate_base"] == "parent"
    assert semantic.binding["candidate_base"] == "gold"
    assert alternate.attempt.tool_profile == semantic.attempt.tool_profile == "source_edit"
    assert {
        path.relative_to(alternate.attempt.workspace).as_posix()
        for path in alternate.attempt.workspace.rglob("*")
        if path.is_file()
    } == set(alternate.attempt.write_allowlist)
    assert {
        path.relative_to(semantic.attempt.workspace).as_posix()
        for path in semantic.attempt.workspace.rglob("*")
        if path.is_file()
    } == set(semantic.attempt.write_allowlist)
    assert "REFERENCE SOURCE DIFF" not in alternate.attempt.prompt.decode()
    assert "REFERENCE SOURCE DIFF:" in semantic.attempt.prompt.decode()


def test_census_resume_uses_persisted_rows_and_continues_only_untouched_keys(tmp_path: Path):
    runner = FakeRunner()
    controller = _controller(tmp_path, runner=runner)
    controller.run_stage("spec_tripwire")
    calls_after_first_stage = tuple(runner.calls)
    controller.run_stage("spec_tripwire")
    assert tuple(runner.calls) == calls_after_first_stage

    controller.run_stage("spec_remaining")
    controller.freeze_handoff()
    controller.run_stage("downstream_tripwire")
    assert controller.audit() == {"spec": 3, "alternate": 6, "semantic": 12, "total": 21}
    rows = controller.read_records()
    assert len(rows) == len({
        (row["experiment_id"], row["capsule_sha"], row["family"], row["sample_index"])
        for row in rows
    }) == 21


def test_unusable_census_spec_materializes_only_scheduled_alternates_without_model_calls(tmp_path: Path):
    plan = _small_plan()
    bad_key = f"{plan.experiment_id}:{plan.spec_keys[0].capsule_sha}:spec:1"
    runner = FakeRunner(unusable={bad_key})
    controller = _controller(tmp_path, runner=runner, plan=plan)
    controller.run_stage("spec_tripwire")
    controller.freeze_handoff()
    calls_before_prepare = tuple(runner.calls)

    prepared = controller.prepare_stage("downstream_tripwire")
    rows = controller.read_records()
    unusable = [
        row for row in rows
        if row.get("terminal_status") == "spec_unusable" and row.get("family") == "alternate"
    ]
    assert len(unusable) == 2
    assert {row["sample_index"] for row in unusable} == {1, 2}
    assert all(row["experiment_id"] == plan.experiment_id for row in unusable)
    assert all(row["attempt_count"] == 0 for row in unusable)
    assert len(prepared) == 16
    assert tuple(runner.calls) == calls_before_prepare


def test_census_plan_cli_is_pure_and_reports_exact_frozen_gates(monkeypatch, capsys):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("plan CLI attempted an external or runtime call")

    monkeypatch.setattr(pilot.subprocess, "run", forbidden)
    monkeypatch.setattr(census.opencode_runner, "OpenCodeRunner", forbidden)
    assert census.main(["plan", "--schedule", str(SCHEDULE), "--capsules", str(CAPSULES)]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["dry_run"] is True
    assert payload["model_runs"] == 0
    assert payload["evidence_mutations"] == 0
    assert payload["quota_dispatch"] is False
    assert payload["adjudication"] is False
    assert payload["counts"] == {"spec": 322, "alternate": 264, "semantic": 1266, "total": 1852}
    assert payload["input_hashes"]["schedule"] == "b8ca0b500fb868de9b9b896a9a8c0a83d38def38989bce3e78a535f06db673bc"
    assert payload["barrier"] == "all_specs_terminal_and_hash_bound_handoff"
    assert payload["candidate_bases"] == {"alternate": "parent", "semantic": "gold"}
    assert payload["continuation_policy"] == "persisted terminal rows win; only untouched logical keys continue"


def test_operator_wrapper_runs_the_pure_plan_command(tmp_path: Path):
    import subprocess
    import sys

    script = REPO_ROOT / "ops" / "opencode" / "run_census.py"
    completed = subprocess.run(
        [
            sys.executable,
            str(script),
            "plan",
            "--schedule",
            str(SCHEDULE),
            "--capsules",
            str(CAPSULES),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["counts"]["total"] == 1852


def test_census_runtime_cli_exposes_prepare_run_handoff_and_audit(monkeypatch, tmp_path: Path, capsys):
    plan = _small_plan()
    observed: list[tuple[str, str | None]] = []

    class FakeController:
        def __init__(self, supplied_plan, *args, **kwargs):
            assert supplied_plan.plan_sha256 == plan.plan_sha256

        def prepare_stage(self, stage):
            observed.append(("prepare", stage))
            return (object(), object())

        def run_stage(self, stage):
            observed.append(("run", stage))
            return ({"terminal": True},)

        def freeze_handoff(self):
            observed.append(("freeze", None))
            return pilot.FreshSpecHandoff(
                tmp_path / "handoff.json",
                "f" * 64,
                plan.plan_sha256,
                (),
                (),
            )

        def audit(self):
            observed.append(("audit", None))
            return dict(plan.counts)

    monkeypatch.setattr(census, "build_census_plan", lambda *args, **kwargs: plan)
    monkeypatch.setattr(pilot, "PilotController", FakeController)
    runtime = [
        "--root",
        str(tmp_path / "run"),
        "--repo",
        str(REPO_ROOT),
        "--auth-file",
        str(tmp_path / "auth.json"),
    ]

    assert census.main(["prepare", *runtime, "--stage", "spec_tripwire"]) == 0
    assert json.loads(capsys.readouterr().out)["prepared"] == 2
    assert census.main(["run-stage", *runtime, "--stage", "spec_tripwire"]) == 0
    assert json.loads(capsys.readouterr().out)["terminal_rows"] == 1
    assert census.main(["freeze-handoff", *runtime]) == 0
    assert json.loads(capsys.readouterr().out)["handoff_sha256"] == "f" * 64
    audit_runtime = [
        "--root",
        str(tmp_path / "run"),
        "--repo",
        str(REPO_ROOT),
    ]
    assert census.main(["audit", *audit_runtime]) == 0
    assert json.loads(capsys.readouterr().out)["accounting"] == dict(plan.counts)
    assert observed == [
        ("prepare", "spec_tripwire"),
        ("run", "spec_tripwire"),
        ("freeze", None),
        ("audit", None),
    ]


def test_schedule_loader_rejects_a_changed_self_hash(tmp_path: Path):
    payload = json.loads(SCHEDULE.read_text(encoding="utf-8"))
    payload["counts"]["total"] = 1851
    changed = tmp_path / "schedule.json"
    changed.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="schedule hash"):
        census.load_schedule(changed)


def _write_rehashed_schedule(tmp_path: Path, payload: dict) -> Path:
    unsigned = dict(payload)
    unsigned.pop("schedule_sha256", None)
    payload["schedule_sha256"] = schedule_contract.sha256(census._canonical_json_bytes(unsigned))
    changed = tmp_path / "rehashed-schedule.json"
    changed.write_text(json.dumps(payload), encoding="utf-8")
    return changed


def test_schedule_loader_rejects_a_rehashed_reordered_schedule(tmp_path: Path):
    payload = json.loads(SCHEDULE.read_text(encoding="utf-8"))
    payload["logical_keys"][0], payload["logical_keys"][1] = (
        payload["logical_keys"][1],
        payload["logical_keys"][0],
    )

    with pytest.raises(ValueError, match="frozen schedule hash"):
        census.load_schedule(_write_rehashed_schedule(tmp_path, payload))


def test_schedule_loader_rejects_a_rehashed_unknown_capsule_identity(tmp_path: Path):
    payload = json.loads(SCHEDULE.read_text(encoding="utf-8"))
    payload["logical_keys"][0]["capsule_sha"] = "f" * 40
    payload["logical_keys"][0]["parent_sha"] = "e" * 40

    with pytest.raises(ValueError, match="frozen schedule hash"):
        census.load_schedule(_write_rehashed_schedule(tmp_path, payload))


def test_census_plan_binds_schedule_contract_and_semantic_transport_modules():
    plan = _plan()

    modules = {
        "schedule_contract": "opencode_census_schedule.py",
        "dsh_pipeline": "dsh_pipeline.py",
        "regions": "regions.py",
        "validate": "validate.py",
        "validate_response": "validate_response.py",
        "qwen_spec_context": "qwen_spec_context.py",
        "pipeline_records": "pipeline_records.py",
    }
    assert {
        name: plan.input_hashes[name] for name in modules
    } == {
        name: pilot.sha256((REPO_ROOT / "miner" / filename).read_bytes())
        for name, filename in modules.items()
    }


def test_census_plan_rejects_a_count_preserving_noncanonical_tripwire(monkeypatch):
    schedule = census.load_schedule(SCHEDULE)
    alternate_counts = Counter(key.capsule_sha for key in schedule.alternate_keys)
    first_tripwire = next(
        capsule.capsule_sha
        for capsule in schedule.capsules
        if alternate_counts[capsule.capsule_sha] and any(
            key.capsule_sha == capsule.capsule_sha for key in schedule.semantic_keys
        )
    )
    replacement_capsule = next(
        capsule for capsule in schedule.capsules if alternate_counts[capsule.capsule_sha] == 1
    )
    changed_keys = [
        key
        for key in schedule.logical_keys
        if not (key.family == "alternate" and key.capsule_sha == first_tripwire and key.sample_index == 2)
    ]
    replacement_index = next(
        index
        for index, key in enumerate(changed_keys)
        if key.family == "alternate"
        and key.capsule_sha == replacement_capsule.capsule_sha
        and key.sample_index == 1
    )
    changed_keys.insert(replacement_index + 1, schedule_contract.CensusLogicalKey(
        family="alternate",
        capsule_sha=replacement_capsule.capsule_sha,
        sample_index=2,
        parent_sha=replacement_capsule.parent_sha,
    ))
    changed = replace(schedule, logical_keys=tuple(changed_keys))
    monkeypatch.setattr(census, "load_schedule", lambda _path: changed)

    with pytest.raises(ValueError, match="18-row downstream tripwire"):
        census.build_census_plan(SCHEDULE, CAPSULES)


def test_census_cli_delegates_max_new_without_changing_the_frozen_plan(monkeypatch, tmp_path: Path, capsys):
    plan = _small_plan()
    observed: list[tuple[str, int | None]] = []

    class FakeController:
        def __init__(self, supplied_plan, *args, **kwargs):
            assert supplied_plan.plan_sha256 == plan.plan_sha256

        def run_stage(self, stage, *, max_new=None):
            observed.append((stage, max_new))
            return ({"terminal": True},)

    monkeypatch.setattr(census, "build_census_plan", lambda *args, **kwargs: plan)
    monkeypatch.setattr(pilot, "PilotController", FakeController)
    runtime = [
        "--root", str(tmp_path / "run"),
        "--repo", str(REPO_ROOT),
        "--auth-file", str(tmp_path / "auth.json"),
        "--stage", "spec_tripwire",
        "--max-new", "32",
    ]

    assert census.main(["run-stage", *runtime]) == 0
    assert observed == [("spec_tripwire", 32)]
    assert json.loads(capsys.readouterr().out)["terminal_rows"] == 1


def test_census_cli_returns_redacted_machine_readable_quota_pause(monkeypatch, tmp_path: Path, capsys):
    plan = _small_plan()
    evidence = pilot.opencode_runner.classify_quota_evidence(
        returncode=1,
        stderr=b"monthly usage limit reached; raw provider detail must not escape",
    )
    assert evidence is not None

    class FakeController:
        def __init__(self, supplied_plan, *args, **kwargs):
            assert supplied_plan.plan_sha256 == plan.plan_sha256

        def run_stage(self, stage, *, max_new=None):
            raise pilot.QuotaPause(evidence)

    monkeypatch.setattr(census, "build_census_plan", lambda *args, **kwargs: plan)
    monkeypatch.setattr(pilot, "PilotController", FakeController)
    runtime = [
        "--root", str(tmp_path / "run"),
        "--repo", str(REPO_ROOT),
        "--auth-file", str(tmp_path / "auth.json"),
        "--stage", "spec_tripwire",
    ]

    status = census.main(["run-stage", *runtime])
    payload = json.loads(capsys.readouterr().out)

    assert status == census.QUOTA_PAUSE_EXIT_STATUS
    assert payload["status"] == "quota_pause"
    assert payload["signal_id"] == "monthly_quota"
    assert payload["plan_sha256"] == plan.plan_sha256
    assert "raw provider detail" not in json.dumps(payload)


def test_census_cli_rejects_nonpositive_max_new(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(census, "build_census_plan", lambda *args, **kwargs: _small_plan())
    with pytest.raises(SystemExit):
        census.main(
            [
                "run-stage",
                "--root", str(tmp_path / "run"),
                "--repo", str(REPO_ROOT),
                "--auth-file", str(tmp_path / "auth.json"),
                "--stage", "spec_tripwire",
                "--max-new", "0",
            ]
        )
