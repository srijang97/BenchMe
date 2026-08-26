from __future__ import annotations

import difflib
import json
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
