"""Identity-bound planner and operator for the guarded OpenCode census.

The census reuses :mod:`miner.opencode_full_pilot` for all preparation,
execution, persistence, and safety behavior.  This module only validates the
committed identity schedule, projects it into a ``FullPilotPlan``, and exposes
the small census-specific CLI.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

try:  # pragma: no cover - supports package and direct script imports
    from . import opencode_census_schedule as schedule_contract
    from . import opencode_full_pilot as pilot
    from . import opencode_runner
except ImportError:  # pragma: no cover
    import opencode_census_schedule as schedule_contract  # type: ignore
    import opencode_full_pilot as pilot  # type: ignore
    import opencode_runner  # type: ignore


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEDULE_PATH = PROJECT_ROOT / "docs" / "miner" / "2026-08-26-opencode-go-census-schedule.json"
CAPSULE_SOURCE_PATH = PROJECT_ROOT / "docs" / "miner" / "2026-08-20-census-capsules.json"
DEFAULT_IMAGE = pilot.DEFAULT_IMAGE
FROZEN_SCHEDULE_SHA256 = "b8ca0b500fb868de9b9b896a9a8c0a83d38def38989bce3e78a535f06db673bc"
QUOTA_PAUSE_EXIT_STATUS = 75
RUNTIME_STAGES = (
    "spec_tripwire",
    "spec_remaining",
    "downstream_tripwire",
    "downstream_remaining",
)


def _canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        + b"\n"
    )


def load_schedule(path: str | Path = SCHEDULE_PATH) -> schedule_contract.CensusSchedule:
    """Load the committed identity-only schedule and verify its self-hash."""

    source = Path(path)
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"census schedule is not valid UTF-8 JSON: {source}") from exc
    if not isinstance(payload, dict):
        raise ValueError("census schedule must be a JSON object")

    claimed_hash = payload.get("schedule_sha256")
    unsigned = dict(payload)
    unsigned.pop("schedule_sha256", None)
    actual_hash = schedule_contract.sha256(_canonical_json_bytes(unsigned))
    if not isinstance(claimed_hash, str) or claimed_hash != actual_hash:
        raise ValueError("census schedule hash does not match its canonical contents")
    if claimed_hash != FROZEN_SCHEDULE_SHA256:
        raise ValueError("census frozen schedule hash does not match the committed identity schedule")
    if payload.get("schema_version") != schedule_contract.SCHEMA_VERSION:
        raise ValueError("census schedule schema version is not frozen")
    if payload.get("derivation_version") != schedule_contract.DERIVATION_VERSION:
        raise ValueError("census schedule derivation version is not frozen")
    if payload.get("experiment_id") != schedule_contract.EXPERIMENT_ID:
        raise ValueError("census schedule experiment identity is not frozen")

    raw_capsules = payload.get("capsules")
    raw_keys = payload.get("logical_keys")
    if not isinstance(raw_capsules, list) or not isinstance(raw_keys, list):
        raise ValueError("census schedule must contain capsule and logical-key lists")
    try:
        capsules = tuple(
            schedule_contract.CensusCapsule(
                row_index=row["row_index"],
                capsule_sha=row["capsule_sha"],
                parent_sha=row["parent_sha"],
                source_row_sha256=row["source_row_sha256"],
            )
            for row in raw_capsules
        )
        logical_keys = tuple(
            schedule_contract.CensusLogicalKey(
                family=row["family"],
                capsule_sha=row["capsule_sha"],
                sample_index=row["sample_index"],
                angle=row.get("angle"),
                parent_sha=row.get("parent_sha"),
            )
            for row in raw_keys
        )
        schedule = schedule_contract.CensusSchedule(
            capsules=capsules,
            logical_keys=logical_keys,
            capsule_source_path=payload["capsule_source_path"],
            capsule_source_sha256=payload["capsule_source_sha256"],
            claude_manifest_path=payload["claude_manifest_path"],
            claude_manifest_sha256=payload["claude_manifest_sha256"],
            semantic_angles=tuple(payload["semantic_angles"]),
            derivation_version=payload["derivation_version"],
            schema_version=payload["schema_version"],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("census schedule does not satisfy the frozen contract") from exc

    if schedule.schedule_sha256 != claimed_hash:
        raise ValueError("census schedule hash does not match the reconstructed contract")
    if payload != schedule.to_mapping(include_schedule_hash=True):
        raise ValueError("census schedule contains unknown or non-canonical fields")
    return schedule


def _validate_schedule_relationships(schedule: schedule_contract.CensusSchedule) -> None:
    capsule_order = {capsule.capsule_sha: capsule.row_index for capsule in schedule.capsules}
    capsule_by_sha = {capsule.capsule_sha: capsule for capsule in schedule.capsules}
    family_order = {"spec": 0, "alternate": 1, "semantic": 2}
    previous: tuple[int, int, int] | None = None
    for key in schedule.logical_keys:
        capsule = capsule_by_sha.get(key.capsule_sha)
        if capsule is None or key.parent_sha != capsule.parent_sha:
            raise ValueError("census schedule key does not bind a frozen capsule identity")
        position = (family_order[key.family], capsule_order[key.capsule_sha], key.sample_index)
        if previous is not None and position <= previous:
            raise ValueError("census schedule logical keys are not in canonical family/capsule/sample order")
        previous = position

    expected_specs = tuple((capsule.capsule_sha, 1) for capsule in schedule.capsules)
    actual_specs = tuple((key.capsule_sha, key.sample_index) for key in schedule.spec_keys)
    if actual_specs != expected_specs:
        raise ValueError("census specification identities do not match the frozen capsule order")


def _callable_identities(
    schedule: schedule_contract.CensusSchedule,
    capsules: tuple[pilot.FrozenCapsule, ...],
) -> tuple[pilot.FrozenCallableIdentity, ...]:
    slots_by_capsule: dict[str, list[int]] = defaultdict(list)
    for key in schedule.alternate_keys:
        slots_by_capsule[key.capsule_sha].append(key.sample_index)

    identities: list[pilot.FrozenCallableIdentity] = []
    for capsule in capsules:
        slots = tuple(slots_by_capsule.get(capsule.capsule_sha, ()))
        if not slots:
            continue
        _tests, code_paths = pilot.validate.split_paths(capsule.source_files)
        if not code_paths:
            raise ValueError(f"scheduled alternate capsule has no source path: {capsule.capsule_sha}")
        identities.append(
            pilot.FrozenCallableIdentity(
                row_index=capsule.row_index,
                capsule_sha=capsule.capsule_sha,
                parent_sha=capsule.parent_sha,
                source_files=capsule.source_files,
                code_path_count=len(code_paths),
                alternate_slots=slots,
            )
        )
    return tuple(identities)


def build_census_plan(
    schedule_path: str | Path = SCHEDULE_PATH,
    capsules_path: str | Path = CAPSULE_SOURCE_PATH,
    *,
    image: str = DEFAULT_IMAGE,
) -> pilot.FullPilotPlan:
    """Build the exact 1,852-row plan without invoking Docker or the model."""

    image = pilot._require_pinned_image(image)
    schedule_source = Path(schedule_path)
    capsule_source = Path(capsules_path)
    schedule = load_schedule(schedule_source)
    _validate_schedule_relationships(schedule)
    capsules = pilot.load_frozen_capsules(
        capsule_source,
        expected_sha256=schedule.capsule_source_sha256,
        expected_count=len(schedule.capsules),
        source_rows_are_json_lines=True,
    )
    if tuple(
        (row.row_index, row.capsule_sha, row.parent_sha, row.source_row_sha256)
        for row in capsules
    ) != tuple(
        (row.row_index, row.capsule_sha, row.parent_sha, row.source_row_sha256)
        for row in schedule.capsules
    ):
        raise ValueError("census capsule source does not match the frozen schedule identities")

    if pilot._repo_relative(capsule_source, PROJECT_ROOT) != schedule.capsule_source_path:
        raise ValueError("census capsule source path does not match the frozen schedule")
    if pilot._repo_relative(schedule_source, PROJECT_ROOT) != "docs/miner/2026-08-26-opencode-go-census-schedule.json":
        raise ValueError("census schedule must use the committed repository path")

    config_spec = PROJECT_ROOT / "ops" / "opencode" / "config-spec"
    config_source = PROJECT_ROOT / "ops" / "opencode" / "config"
    plugin = PROJECT_ROOT / "ops" / "opencode" / "benchme-guard.js"
    hashes = pilot._input_hashes(
        PROJECT_ROOT,
        capsule_source,
        schedule_source,
        config_spec,
        config_source,
        plugin,
    )
    hashes["controller"] = hashes["planner"]
    hashes["planner"] = pilot.sha256(Path(__file__).read_bytes())
    hashes["schedule"] = schedule.schedule_sha256
    hashes["schedule_file"] = pilot.sha256(schedule_source.read_bytes())
    hashes["callable_source"] = schedule.claude_manifest_sha256
    treatment_modules = {
        "schedule_contract": PROJECT_ROOT / "miner" / "opencode_census_schedule.py",
        "dsh_pipeline": PROJECT_ROOT / "miner" / "dsh_pipeline.py",
        "regions": PROJECT_ROOT / "miner" / "regions.py",
        "validate": PROJECT_ROOT / "miner" / "validate.py",
        "validate_response": PROJECT_ROOT / "miner" / "validate_response.py",
        "qwen_spec_context": PROJECT_ROOT / "miner" / "qwen_spec_context.py",
        "pipeline_records": PROJECT_ROOT / "miner" / "pipeline_records.py",
    }
    hashes.update({name: pilot.sha256(path.read_bytes()) for name, path in treatment_modules.items()})

    callable_identities = _callable_identities(schedule, capsules)
    logical_keys = tuple(
        pilot.LogicalOutcomeKey(
            schedule_contract.EXPERIMENT_ID,
            key.capsule_sha,
            key.family,
            key.sample_index,
        )
        for key in schedule.logical_keys
    )
    if len(logical_keys) != schedule.counts["total"] or len(set(logical_keys)) != len(logical_keys):
        raise ValueError("census logical plan is not exactly the frozen unique schedule")

    alternate_capsules = {key.capsule_sha for key in schedule.alternate_keys}
    semantic_capsules = {key.capsule_sha for key in schedule.semantic_keys}
    downstream_tripwire = tuple(
        capsule.capsule_sha
        for capsule in schedule.capsules
        if capsule.capsule_sha in alternate_capsules and capsule.capsule_sha in semantic_capsules
    )[:3]
    if len(downstream_tripwire) != 3:
        raise ValueError("census schedule cannot provide the frozen downstream tripwire")
    tripwire_shapes = {
        capsule_sha: {
            "alternate": tuple(
                key.sample_index
                for key in schedule.alternate_keys
                if key.capsule_sha == capsule_sha
            ),
            "semantic": tuple(
                key.sample_index
                for key in schedule.semantic_keys
                if key.capsule_sha == capsule_sha
            ),
        }
        for capsule_sha in downstream_tripwire
    }
    if any(
        shape["alternate"] != (1, 2) or shape["semantic"] != (1, 2, 3, 4)
        for shape in tripwire_shapes.values()
    ):
        raise ValueError("census schedule does not provide the exact 18-row downstream tripwire")

    return pilot.FullPilotPlan(
        experiment_id=schedule_contract.EXPERIMENT_ID,
        capsules=capsules,
        callable_identities=callable_identities,
        logical_keys=logical_keys,
        semantic_angles=schedule.semantic_angles,
        counts=dict(schedule.counts),
        jobs={"spec": 4, "alternate": 4, "semantic": 4},
        attempts_per_key=1,
        retries=0,
        image=image,
        capsule_source_path=schedule.capsule_source_path,
        capsule_source_sha256=schedule.capsule_source_sha256,
        callable_source_path=schedule.claude_manifest_path,
        callable_source_sha256=schedule.claude_manifest_sha256,
        treatment=pilot._treatment_descriptors(PROJECT_ROOT, hashes, image),
        input_hashes=hashes,
        tripwire_capsule_shas=tuple(capsule.capsule_sha for capsule in schedule.capsules[:3]),
        tripwire_callable_capsule_shas=downstream_tripwire,
        tripwire_downstream_capsule_shas=downstream_tripwire,
    )


def _plan_payload(plan: pilot.FullPilotPlan) -> dict[str, Any]:
    payload = plan.to_mapping(include_plan_hash=True)
    payload.update(
        {
            "dry_run": True,
            "model_runs": 0,
            "evidence_mutations": 0,
            "quota_dispatch": False,
            "adjudication": False,
            "continuation_policy": "persisted terminal rows win; only untouched logical keys continue",
        }
    )
    return payload


def _add_plan_inputs(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--schedule", default=str(SCHEDULE_PATH))
    parser.add_argument("--capsules", default=str(CAPSULE_SOURCE_PATH))
    parser.add_argument("--image", default=DEFAULT_IMAGE)


def _add_runtime_inputs(parser: argparse.ArgumentParser, *, auth: bool = True) -> None:
    _add_plan_inputs(parser)
    parser.add_argument("--root", required=True)
    parser.add_argument("--repo", required=True)
    if auth:
        parser.add_argument("--auth-file", required=True)


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("value must be a positive integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be a positive integer")
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Guarded OpenCode Go matched census controller")
    commands = parser.add_subparsers(dest="command", required=True)

    plan_parser = commands.add_parser("plan", help="print the frozen plan without runtime calls")
    _add_plan_inputs(plan_parser)

    prepare_parser = commands.add_parser("prepare", help="prepare one stage without invoking OpenCode")
    _add_runtime_inputs(prepare_parser)
    prepare_parser.add_argument("--stage", choices=RUNTIME_STAGES, required=True)

    run_parser = commands.add_parser("run-stage", help="run one explicit generation stage")
    _add_runtime_inputs(run_parser)
    run_parser.add_argument("--stage", choices=RUNTIME_STAGES, required=True)
    run_parser.add_argument("--max-new", type=_positive_int)

    freeze_parser = commands.add_parser("freeze-handoff", help="freeze the complete fresh specification handoff")
    _add_runtime_inputs(freeze_parser)

    audit_parser = commands.add_parser("audit", help="audit exact persisted terminal accounting")
    _add_runtime_inputs(audit_parser, auth=False)

    args = parser.parse_args(argv)
    plan = build_census_plan(args.schedule, args.capsules, image=args.image)
    if args.command == "plan":
        print(json.dumps(_plan_payload(plan), ensure_ascii=False, sort_keys=True, indent=2))
        return 0

    if args.command == "audit":
        controller = pilot.PilotController(plan, args.root, repo=args.repo, project_root=PROJECT_ROOT)
        print(json.dumps({"plan_sha256": plan.plan_sha256, "accounting": controller.audit()}, sort_keys=True, indent=2))
        return 0

    controller = pilot.PilotController(
        plan,
        args.root,
        repo=args.repo,
        project_root=PROJECT_ROOT,
        auth_file=args.auth_file,
    )
    if args.command == "prepare":
        cases = controller.prepare_stage(args.stage)
        print(json.dumps({"stage": args.stage, "prepared": len(cases), "plan_sha256": plan.plan_sha256}, sort_keys=True))
        return 0
    if args.command == "freeze-handoff":
        handoff = controller.freeze_handoff()
        print(json.dumps({"stage": "freeze_handoff", "handoff_sha256": handoff.file_sha256, "plan_sha256": plan.plan_sha256}, sort_keys=True))
        return 0

    try:
        rows = (
            controller.run_stage(args.stage)
            if args.max_new is None
            else controller.run_stage(args.stage, max_new=args.max_new)
        )
    except pilot.QuotaPause as pause:
        print(
            json.dumps(
                {
                    "status": "quota_pause",
                    "stage": args.stage,
                    "signal_id": pause.evidence.signal_id,
                    "plan_sha256": plan.plan_sha256,
                    "evidence": pause.evidence.as_mapping(),
                },
                sort_keys=True,
            )
        )
        return QUOTA_PAUSE_EXIT_STATUS
    print(json.dumps({"stage": args.stage, "terminal_rows": len(rows), "plan_sha256": plan.plan_sha256}, sort_keys=True))
    return 0


__all__ = [
    "CAPSULE_SOURCE_PATH",
    "DEFAULT_IMAGE",
    "FROZEN_SCHEDULE_SHA256",
    "PROJECT_ROOT",
    "QUOTA_PAUSE_EXIT_STATUS",
    "SCHEDULE_PATH",
    "build_census_plan",
    "load_schedule",
    "main",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
