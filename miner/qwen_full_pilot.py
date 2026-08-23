"""Offline planning and prepare-only driver for the Qwen DSH full pilot.

The plan path is intentionally pure: it reads frozen source and controller
identities, but never constructs a provider/store or starts a process. The
prepare path is local-only and writes a new immutable preparation root. Live
SSH, Lambda, Docker, DSH, and model execution are deliberately outside this
module's contract.
"""

from __future__ import annotations

import argparse
import difflib
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
from types import MappingProxyType
from typing import Any, Mapping, Sequence

from . import dsh_pipeline, generate, inference, prompts, qwen_pipeline, qwen_runtime_attestation, validate, validate_response
from .pipeline_records import LogicalOutcomeKey
from .record import REPO


EXPERIMENT_ID = "qwen38-full30-standard-dsh-v1"
PILOT_PREFIX = EXPERIMENT_ID
CAPSULE_SOURCE_PATH = qwen_pipeline.CAPSULE_SOURCE_PATH
CALLABLE_SOURCE_PATH = CAPSULE_SOURCE_PATH.parent / "2026-08-19-qwen-paired-alternate-specs.json"
DEFAULT_ATTESTATION_EVIDENCE_ROOT = (
    qwen_pipeline.ROOT
    / "out"
    / "qwen-pipeline-rd"
    / "qwen38-task5-v6-revision-attestation-r3"
    / "remote-evidence"
)
DSH_IMAGE_DIGEST = "sha256:c3304cfddd2cd6e9d9598ebd20f3876cfcb7890881ef8d13cf542b06668e7be3"
DSH_IMAGE = f"benchme-dsh:qwen-dsh-optimized-64b4144-20260822@{DSH_IMAGE_DIGEST}"
DSH_NETWORK = "benchme-qwen-private"
DSH_PROFILE_PATH = qwen_pipeline.BENCH_ROOT / "ops" / "dsh" / "benchme.cordis.full-pilot.patch.yml"
DSH_PLUGIN_PATH = qwen_pipeline.BENCH_ROOT / "ops" / "dsh" / "benchme-budget-plugin.mjs"
SEMANTIC_ANGLES = tuple(prompts.ANGLES)
SPEC_RECIPE_PATH = qwen_pipeline.RECIPE_PATH


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _tree_hash(tree: Mapping[str, bytes]) -> str:
    return _sha256(b"".join(path.encode("utf-8") + b"\0" + tree[path] for path in sorted(tree)))


def _path_hash(path: Path) -> str:
    return _sha256(path.read_bytes())


def _safe_source_path(path: str) -> bool:
    pure = PurePosixPath(path)
    return not (
        pure.is_absolute()
        or ".." in pure.parts
        or dsh_pipeline._is_hidden(path)
        or dsh_pipeline._is_test_path(path)
        or dsh_pipeline._is_credential_path(path)
    )


def _json_rows(path: Path, field: str) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get(field) if isinstance(payload, Mapping) else None
    if not isinstance(rows, list) or any(not isinstance(row, Mapping) for row in rows):
        raise ValueError(f"{path} must contain a {field} list")
    return [dict(row) for row in rows]


def _load_capsules(path: Path) -> tuple[dict[str, Any], ...]:
    rows = tuple(generate.load_pilot_capsules(path))
    if len(rows) != 30:
        raise ValueError(f"frozen capsule source must contain exactly 30 rows, got {len(rows)}")
    if _path_hash(path) != qwen_pipeline.CAPSULE_SOURCE_SHA256:
        raise ValueError("frozen capsule source hash does not match the registered source")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(rows, 1):
        row = dict(raw)
        sha = row.get("sha")
        parent = row.get("parent")
        files = row.get("source_files")
        if not isinstance(sha, str) or len(sha) != 40 or sha != sha.lower() or sha in seen:
            raise ValueError(f"capsule row {index} has a duplicate or malformed SHA")
        if not isinstance(parent, str) or len(parent) != 40 or parent != parent.lower():
            raise ValueError(f"capsule row {index} has a malformed parent SHA")
        if not isinstance(files, list) or not files or any(not isinstance(item, str) for item in files):
            raise ValueError(f"capsule row {index} has no source file list")
        seen.add(sha)
        row["row_index"] = index
        normalized.append(row)
    return tuple(normalized)


def _load_callable_rows(path: Path, expected_order: tuple[str, ...]) -> tuple[dict[str, Any], ...]:
    rows = _json_rows(path, "specs")
    if len(rows) != 30:
        raise ValueError("frozen callable source must retain all 30 capsule rows")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("source_sha256") != qwen_pipeline.CAPSULE_SOURCE_SHA256:
        raise ValueError("callable source does not identify the frozen capsule source")
    callable_rows: list[dict[str, Any]] = []
    for index, row in enumerate(rows, 1):
        if row.get("row_index") != index or row.get("sha") != expected_order[index - 1]:
            raise ValueError("callable source order does not match the frozen capsule source")
        if row.get("alternate_callable") is True:
            if row.get("alternate_call_count") != 2 or row.get("code_path_count") != 1:
                raise ValueError("callable source has a non-canonical alternate count")
            if not isinstance(row.get("spec"), str) or not row["spec"].strip():
                raise ValueError("callable source row is missing its frozen specification")
            callable_rows.append(dict(row))
    if len(callable_rows) != 18:
        raise ValueError(f"frozen callable source must contain exactly 18 rows, got {len(callable_rows)}")
    return tuple(callable_rows)


def _spec_treatment() -> dict[str, Any]:
    recipe = inference.load_recipe(SPEC_RECIPE_PATH)
    if recipe.recipe_hash != qwen_pipeline.RECIPE_SHA256 or bool(recipe.sampling.get("enable_thinking")):
        raise ValueError("specification recipe is not the pinned BF16 non-thinking recipe")
    return {
        "provider": "qwen",
        "transport": "direct-structured-qwen",
        "recipe_path": str(SPEC_RECIPE_PATH.relative_to(qwen_pipeline.BENCH_ROOT)).replace("\\", "/"),
        "recipe_raw_sha256": _path_hash(SPEC_RECIPE_PATH),
        "recipe_sha256": recipe.recipe_hash,
        "prompt_sha256": _path_hash(qwen_pipeline.PROMPTS_PATH),
        "schema_sha256": inference.canonical_sha256(validate_response.json_schema_for("spec")),
        "jobs": 4,
        "attempts_per_key": 1,
        "retries": 0,
        "thinking": False,
        "model_repository": qwen_runtime_attestation.MODEL_REPOSITORY,
        "model_revision": qwen_runtime_attestation.MODEL_REVISION,
    }


def _dsh_treatment(family: str) -> tuple[dict[str, Any], dsh_pipeline.DshTreatmentPlan]:
    if family not in {"alternate", "semantic"}:
        raise ValueError("DSH family must be alternate or semantic")
    template = dsh_pipeline.DshTreatmentPlan(
        family=family,
        immutable_key=f"{EXPERIMENT_ID}:{family}:template",
        prompt_sha256=_path_hash(qwen_pipeline.ROOT / "dsh_pipeline.py"),
        profile_sha256=_path_hash(DSH_PROFILE_PATH),
        plugin_sha256=_path_hash(DSH_PLUGIN_PATH),
        image_digest=DSH_IMAGE_DIGEST,
        source_tree_sha256=_sha256(f"{EXPERIMENT_ID}:{family}:full-source".encode("utf-8")),
        allowed_evidence_paths=("terminal.json", "raw-sessions"),
        allowed_write_paths=("src/__frozen_source_path__",),
        required_terminal_artifacts=("terminal.json",),
        max_model_steps=32,
        max_response_tokens=16384,
        wall_timeout_seconds=1800,
        treatment_name="full-pilot-standard",
    )
    descriptor = {
        "provider": "dsh",
        "transport": "standard-dsh-full-source",
        "family": family,
        "treatment_name": template.treatment_name,
        "profile_path": str(DSH_PROFILE_PATH.relative_to(qwen_pipeline.BENCH_ROOT)).replace("\\", "/"),
        "profile_sha256": template.profile_sha256,
        "plugin_sha256": template.plugin_sha256,
        "image": DSH_IMAGE,
        "image_digest": DSH_IMAGE_DIGEST,
        "max_model_steps": template.max_model_steps,
        "max_response_tokens": template.max_response_tokens,
        "wall_timeout_seconds": template.wall_timeout_seconds,
        "one_parallel_tool_call": True,
        "jobs": 4,
        "attempts_per_key": 1,
        "retries": 0,
        "tools": ["bash", "str_replace_editor", "finish_edit" if family == "alternate" else "finish_semantic_edit"],
        "source_context": "buggy-parent-source-only" if family == "alternate" else "gold-applied-source-only",
        "plan_sha256": template.plan_sha256(),
    }
    return descriptor, template


def _outcome_identity(key: LogicalOutcomeKey) -> dict[str, Any]:
    base = (
        f"outcomes/{key.family}/{key.capsule_sha}/{key.sample_index}.json"
    )
    evidence = f"evidence/{key.family}/{key.capsule_sha}/{key.sample_index}"
    identity = {
        "key": key.as_mapping(),
        "destination": base,
        "terminal_row": base,
        "raw_session_root": f"{evidence}/raw-sessions",
        "authoritative_diff": f"{evidence}/authoritative.patch",
        "evidence_root": evidence,
    }
    identity["identity_sha256"] = _sha256(_canonical_json(identity))
    return identity


@dataclass(frozen=True, slots=True)
class FullPilotPlan:
    experiment_id: str
    capsule_source_path: Path
    capsule_source_sha256: str
    callable_source_path: Path
    callable_source_sha256: str
    logical_keys: tuple[LogicalOutcomeKey, ...]
    outcome_identities: tuple[Mapping[str, Any], ...]
    tripwire_capsule_shas: tuple[str, ...]
    tripwire_callable_capsule_shas: tuple[str, ...]
    callable_capsule_shas: tuple[str, ...]
    callable_specs: Mapping[str, str]
    counts: Mapping[str, int]
    jobs: Mapping[str, int]
    attempts_per_key: int
    retries: int
    treatment: Mapping[str, Mapping[str, Any]]
    treatment_hashes: Mapping[str, str]
    semantic_angles: tuple[str, ...]
    capsule_rows: tuple[Mapping[str, Any], ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "capsule_source_path", Path(self.capsule_source_path))
        object.__setattr__(self, "callable_source_path", Path(self.callable_source_path))
        object.__setattr__(self, "outcome_identities", tuple(MappingProxyType(dict(identity)) for identity in self.outcome_identities))
        object.__setattr__(self, "callable_specs", MappingProxyType(dict(self.callable_specs)))
        object.__setattr__(self, "counts", MappingProxyType(dict(self.counts)))
        object.__setattr__(self, "jobs", MappingProxyType(dict(self.jobs)))
        object.__setattr__(self, "treatment", MappingProxyType({key: MappingProxyType(dict(value)) for key, value in self.treatment.items()}))
        object.__setattr__(self, "treatment_hashes", MappingProxyType(dict(self.treatment_hashes)))
        object.__setattr__(self, "capsule_rows", tuple(MappingProxyType(dict(row)) for row in self.capsule_rows))

    @property
    def logical_key_count(self) -> int:
        return len(self.logical_keys)

    @property
    def frozen_callable_count(self) -> int:
        return len(self.callable_capsule_shas)

    @property
    def plan_sha256(self) -> str:
        return _sha256(_canonical_json(self.to_mapping(include_keys=True)))

    def to_mapping(self, *, include_keys: bool = True) -> dict[str, Any]:
        result: dict[str, Any] = {
            "experiment_id": self.experiment_id,
            "capsule_source_path": str(self.capsule_source_path),
            "capsule_source_sha256": self.capsule_source_sha256,
            "callable_source_path": str(self.callable_source_path),
            "callable_source_sha256": self.callable_source_sha256,
            "counts": dict(self.counts),
            "jobs": dict(self.jobs),
            "attempts_per_key": self.attempts_per_key,
            "retries": self.retries,
            "semantic_angles": list(self.semantic_angles),
            "tripwire_capsules": list(self.tripwire_capsule_shas),
            "tripwire_callable_capsules": list(self.tripwire_callable_capsule_shas),
            "callable_capsules": list(self.callable_capsule_shas),
            "outcome_identities": [dict(identity) for identity in self.outcome_identities],
            "treatment": {key: dict(value) for key, value in self.treatment.items()},
            "treatment_hashes": dict(self.treatment_hashes),
        }
        if include_keys:
            result["logical_keys"] = [key.as_mapping() for key in self.logical_keys]
        return result


def build_full_pilot_plan(
    capsules_path: str | Path = CAPSULE_SOURCE_PATH,
    callable_source_path: str | Path = CALLABLE_SOURCE_PATH,
) -> FullPilotPlan:
    capsule_path = Path(capsules_path)
    callable_path = Path(callable_source_path)
    capsules = _load_capsules(capsule_path)
    source_order = tuple(row["sha"] for row in capsules)
    callable_rows = _load_callable_rows(callable_path, source_order)
    callable_shas = tuple(row["sha"] for row in callable_rows)
    spec_keys = tuple(LogicalOutcomeKey(EXPERIMENT_ID, row["sha"], "spec", 1) for row in capsules)
    alternate_keys = tuple(
        LogicalOutcomeKey(EXPERIMENT_ID, row["sha"], "alternate", sample)
        for row in callable_rows
        for sample in (1, 2)
    )
    semantic_keys = tuple(
        LogicalOutcomeKey(EXPERIMENT_ID, row["sha"], "semantic", sample)
        for row in capsules
        for sample in range(1, len(SEMANTIC_ANGLES) + 1)
    )
    treatments: dict[str, Mapping[str, Any]] = {"spec": _spec_treatment()}
    for family in ("alternate", "semantic"):
        treatments[family], _ = _dsh_treatment(family)
    logical_keys = spec_keys + alternate_keys + semantic_keys
    treatment_hashes = {
        family: _sha256(_canonical_json(dict(descriptor))) for family, descriptor in treatments.items()
    }
    return FullPilotPlan(
        experiment_id=EXPERIMENT_ID,
        capsule_source_path=capsule_path,
        capsule_source_sha256=_path_hash(capsule_path),
        callable_source_path=callable_path,
        callable_source_sha256=_path_hash(callable_path),
        logical_keys=logical_keys,
        outcome_identities=tuple(_outcome_identity(key) for key in logical_keys),
        tripwire_capsule_shas=source_order[:3],
        tripwire_callable_capsule_shas=callable_shas[:3],
        callable_capsule_shas=callable_shas,
        callable_specs={row["sha"]: row["spec"] for row in callable_rows},
        counts={"spec": 30, "alternate": 36, "semantic": 120, "total": 186},
        jobs={"spec": 4, "alternate": 4, "semantic": 4},
        attempts_per_key=1,
        retries=0,
        treatment=treatments,
        treatment_hashes=treatment_hashes,
        semantic_angles=SEMANTIC_ANGLES,
        capsule_rows=capsules,
    )


def _git_show(repo: Path, revision: str, path: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repo), "show", f"{revision}:{path}"],
        check=True,
        capture_output=True,
    )
    return result.stdout


def _source_tree(repo: Path, revision: str) -> dict[str, bytes]:
    listing = subprocess.run(
        ["git", "-C", str(repo), "ls-tree", "-r", "-z", revision],
        check=True,
        capture_output=True,
    ).stdout
    tree: dict[str, bytes] = {}
    for entry in listing.split(b"\0"):
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, _kind, _blob = metadata.split()
        path = raw_path.decode("utf-8")
        if mode not in {b"100644", b"100755"} or not _safe_source_path(path):
            continue
        tree[path] = _git_show(repo, revision, path)
    if not tree:
        raise ValueError(f"parent {revision} has no safe source files")
    return dict(sorted(tree.items()))


def _canonical_reference_diff(before: Mapping[str, bytes], after: Mapping[str, bytes], touched: Sequence[str]) -> str:
    parts: list[str] = []
    for path in sorted(touched):
        old = before[path].decode("utf-8").splitlines(keepends=True)
        new = after[path].decode("utf-8").splitlines(keepends=True)
        parts.append(f"diff --git a/{path} b/{path}\n")
        parts.extend(difflib.unified_diff(old, new, fromfile=f"a/{path}", tofile=f"b/{path}", n=3))
    return "".join(parts)


def _native_manifest_path(path: Path) -> str:
    return str(path.resolve())


def _write_text_exclusive(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="") as handle:
        handle.write(value)


def _write_json_exclusive(path: Path, value: Any) -> None:
    _write_text_exclusive(path, json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def _prepare_case(
    *,
    plan: FullPilotPlan,
    repo: Path,
    destination: Path,
    row: Mapping[str, Any],
    key: LogicalOutcomeKey,
    source_cache: dict[str, dict[str, bytes]],
    family: str,
    spec_text: str | None = None,
) -> dict[str, Any]:
    case_index = len(list((destination / "stages" / family / "cases").glob("*"))) + 1
    case_root = destination / "stages" / family / "cases" / f"{case_index:04d}"
    workspace = case_root / "workspace"
    prompt_path = case_root / "prompt.txt"
    allowlist_path = case_root / "allowlist.txt"
    if row["parent"] not in source_cache:
        source_cache[row["parent"]] = _source_tree(repo, row["parent"])
    source = source_cache[row["parent"]]
    buggy_hash = _tree_hash(source)
    _tests, code_paths = validate.split_paths(row["source_files"])
    code_paths = tuple(path for path in code_paths if path in source)
    if not code_paths:
        raise ValueError(f"{row['sha']} has no source-only changed path")
    subject = row.get("subject") or f"Commit {row['sha'][:12]}"
    if family == "alternate":
        if len(code_paths) != 1 or spec_text is None:
            raise ValueError("alternate preparation requires one callable source path and frozen specification")
        request = dsh_pipeline.AlternateRequest(
            capsule_sha=row["sha"],
            parent_sha=row["parent"],
            subject=subject,
            spec_text=spec_text,
            spec_sha256=_sha256(spec_text.encode("utf-8")),
            spec_provenance=f"frozen-source:{plan.callable_source_sha256}",
            source_paths=source,
            allowed_write_paths=code_paths,
        )
        snapshot = dsh_pipeline.stage_alternate_workspace(request, workspace)
        prompt = dsh_pipeline.render_alternate_prompt(request)
        reference_patch_path = None
        reference_patch_sha256 = None
        gold_hash = None
    else:
        gold = dict(source)
        for path in code_paths:
            gold[path] = _git_show(repo, row["sha"], path)
        reference_diff = _canonical_reference_diff(source, gold, code_paths)
        request = dsh_pipeline.FullSourceSemanticRequest(
            capsule_sha=row["sha"],
            parent_sha=row["parent"],
            subject=subject,
            angle=plan.semantic_angles[key.sample_index - 1],
            reference_source_diff=reference_diff,
            buggy_parent_source=source,
            gold_applied_source=gold,
            allowed_write_paths=code_paths,
            buggy_parent_source_sha256=buggy_hash,
            gold_applied_source_sha256=_tree_hash(gold),
            reference_source_diff_sha256=_sha256(reference_diff.encode("utf-8")),
        )
        snapshot = dsh_pipeline.stage_full_source_semantic_workspace(request, workspace)
        prompt = dsh_pipeline.render_full_source_semantic_prompt(request)
        reference_patch_path = case_root / "reference.patch"
        _write_text_exclusive(reference_patch_path, reference_diff)
        reference_patch_sha256 = _path_hash(reference_patch_path)
        gold_hash = _tree_hash(gold)
    allowlist = "".join(f"{path}\n" for path in code_paths)
    _write_text_exclusive(prompt_path, prompt)
    _write_text_exclusive(allowlist_path, allowlist)
    case_plan = dsh_pipeline.DshTreatmentPlan(
        family=family,
        immutable_key=":".join((key.experiment_id, key.capsule_sha, key.family, str(key.sample_index))),
        prompt_sha256=_sha256(prompt.encode("utf-8")),
        profile_sha256=_path_hash(DSH_PROFILE_PATH),
        plugin_sha256=_path_hash(DSH_PLUGIN_PATH),
        image_digest=DSH_IMAGE_DIGEST,
        source_tree_sha256=_tree_hash(snapshot.file_bytes),
        allowed_evidence_paths=("terminal.json", "raw-sessions"),
        allowed_write_paths=code_paths,
        required_terminal_artifacts=("terminal.json",),
        max_model_steps=32,
        max_response_tokens=16384,
        wall_timeout_seconds=1800,
        treatment_name="full-pilot-standard",
    )
    result = {
        "case_id": ":".join((key.experiment_id, key.capsule_sha, key.family, str(key.sample_index))),
        "experiment_id": key.experiment_id,
        "capsule_sha": key.capsule_sha,
        "family": key.family,
        "sample_index": key.sample_index,
        "workspace": _native_manifest_path(workspace),
        "prompt_file": _native_manifest_path(prompt_path),
        "allowlist_file": _native_manifest_path(allowlist_path),
        "allowlist_sha256": _path_hash(allowlist_path),
        "network_name": DSH_NETWORK,
        "image": DSH_IMAGE,
        "treatment_sha256": case_plan.plan_sha256(),
        "attempts_per_case": 1,
        "retries": 0,
        "allowed_write_paths": list(code_paths),
        "buggy_tree_sha256": buggy_hash,
        "gold_tree_sha256": gold_hash,
    }
    if reference_patch_path is not None:
        result["reference_patch_file"] = _native_manifest_path(reference_patch_path)
        result["reference_patch_sha256"] = reference_patch_sha256
    return result


def prepare_full_pilot_plan(
    plan: FullPilotPlan,
    destination: str | Path,
    *,
    repo: str | Path = REPO,
    fresh_spec_source: qwen_pipeline.FrozenSpecSource | str | Path | None = None,
) -> Path:
    destination_path = Path(destination)
    if destination_path.exists():
        raise FileExistsError(f"destination already exists; refusing to overwrite: {destination_path}")
    repo_path = Path(repo)
    if not repo_path.is_dir():
        raise FileNotFoundError(f"source repository is unavailable: {repo_path}")
    destination_path.mkdir(parents=True)
    source_cache: dict[str, dict[str, bytes]] = {}
    manifests: dict[str, list[dict[str, Any]]] = {"alternate": [], "semantic": []}
    terminal_rows: list[dict[str, Any]] = []
    rows_by_sha = {row["sha"]: row for row in plan.capsule_rows}
    fresh_specs = dict(plan.callable_specs)
    if fresh_spec_source is not None:
        fresh = (
            qwen_pipeline.load_frozen_spec_source(fresh_spec_source)
            if isinstance(fresh_spec_source, (str, Path))
            else fresh_spec_source
        )
        if getattr(fresh, "mode", None) != "production":
            raise ValueError("fresh specification handoff must be a production source")
        if tuple(getattr(fresh, "source_order", ())) != tuple(row["sha"] for row in plan.capsule_rows):
            raise ValueError("fresh specification handoff order does not match the frozen capsules")
        fresh_specs = dict(getattr(fresh, "entries", {}))
    for key in plan.logical_keys:
        if key.family not in manifests:
            continue
        row = rows_by_sha[key.capsule_sha]
        spec = fresh_specs.get(key.capsule_sha)
        if key.family == "alternate" and spec is None:
            terminal_rows.append(
                {
                    **key.as_mapping(),
                    "terminal": True,
                    "terminal_status": "spec_unusable",
                    "apparatus_status": "clean",
                    "structural_status": "unusable_spec",
                    "substantive_status": "not_run",
                    "hidden_status": "not_applicable",
                    "attempt_count": 0,
                    "retry_count": 0,
                    "request_id": None,
                    "seed": None,
                    "queue_ms": None,
                    "reason": "fresh specification was ineligible or unusable",
                }
            )
            continue
        manifests[key.family].append(
            _prepare_case(
                plan=plan,
                repo=repo_path,
                destination=destination_path,
                row=row,
                key=key,
                source_cache=source_cache,
                family=key.family,
                spec_text=spec,
            )
        )
    spec_manifest = [
        {
            "case_id": ":".join((key.experiment_id, key.capsule_sha, "spec", "1")),
            "experiment_id": key.experiment_id,
            "capsule_sha": key.capsule_sha,
            "family": "spec",
            "sample_index": 1,
            "transport": "direct-structured-qwen",
            "recipe_path": plan.treatment["spec"]["recipe_path"],
            "recipe_sha256": plan.treatment["spec"]["recipe_sha256"],
            "prompt_builder_sha256": plan.treatment["spec"]["prompt_sha256"],
            "attempts_per_case": 1,
            "retries": 0,
        }
        for key in plan.logical_keys
        if key.family == "spec"
    ]
    _write_json_exclusive(destination_path / "plan.json", {**plan.to_mapping(), "plan_sha256": plan.plan_sha256})
    _write_text_exclusive(destination_path / "stages" / "spec" / "manifest.jsonl", "".join(json.dumps(row, sort_keys=True) + "\n" for row in spec_manifest))
    for family in ("alternate", "semantic"):
        _write_text_exclusive(destination_path / "stages" / family / "manifest.jsonl", "".join(json.dumps(row, sort_keys=True) + "\n" for row in manifests[family]))
    _write_text_exclusive(
        destination_path / "stages" / "alternate" / "terminal.jsonl",
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in terminal_rows),
    )
    _write_json_exclusive(
        destination_path / "tripwire.json",
        {
            "experiment_id": plan.experiment_id,
            "capsules": list(plan.tripwire_capsule_shas),
            "callable_capsules": list(plan.tripwire_callable_capsule_shas),
            "quality_gates": "quality failures never stop continuation",
            "mechanical_gates": ["unsafe access/write", "corrupt persistence", "missing terminal evidence", "unusable runtime"],
        },
    )
    return destination_path


def _one_evidence_file(root: Path, prefix: str) -> Path:
    matches = sorted(root.glob(f"{prefix}-*.json"))
    if len(matches) != 1:
        raise qwen_runtime_attestation.AttestationError(f"preserved evidence requires exactly one {prefix} file")
    return matches[0]


def replay_preserved_attestation(evidence_root: str | Path = DEFAULT_ATTESTATION_EVIDENCE_ROOT) -> dict[str, Any]:
    root = Path(evidence_root)
    if not root.is_dir():
        raise qwen_runtime_attestation.AttestationError(f"preserved evidence root is unavailable: {root}")
    container_path = _one_evidence_file(root, "container-inspect")
    image_path = _one_evidence_file(root, "image-inspect")
    version_path = _one_evidence_file(root, "version")
    models_path = _one_evidence_file(root, "models")
    realpath_matches = sorted(root.glob("model-realpath-*.txt"))
    if len(realpath_matches) != 1:
        raise qwen_runtime_attestation.AttestationError("preserved model realpath evidence is not unique")
    manifests = sorted(root.glob("v6-terminal-active-snapshot-manifest-*.json"))
    if not manifests:
        manifests = sorted(root.glob("v6-launch-failure-active-snapshot-manifest-*.json"))
    if len(manifests) != 1:
        raise qwen_runtime_attestation.AttestationError("preserved active snapshot manifest is not unique")
    payload = qwen_runtime_attestation.build_runtime_attestation(
        container_inspect_raw=container_path.read_text(encoding="utf-8"),
        image_inspect_raw=image_path.read_text(encoding="utf-8"),
        snapshot_manifest=json.loads(manifests[0].read_text(encoding="utf-8")),
        version_raw=version_path.read_text(encoding="utf-8"),
        models_raw=models_path.read_text(encoding="utf-8"),
        attestation_code_sha256=_path_hash(Path(qwen_runtime_attestation.__file__)),
        model_realpath_raw=realpath_matches[0].read_text(encoding="utf-8"),
    )
    return qwen_runtime_attestation.validate_attestation_payload(payload)


def _cli_plan(plan: FullPilotPlan) -> dict[str, Any]:
    payload = plan.to_mapping()
    payload.update(
        {
            "dry_run": True,
            "logical_key_count": plan.logical_key_count,
            "plan_sha256": plan.plan_sha256,
            "logical_keys": [key.as_mapping() for key in plan.logical_keys],
        }
    )
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline Qwen DSH full-pilot planner")
    sub = parser.add_subparsers(dest="command", required=True)
    plan_parser = sub.add_parser("plan")
    plan_parser.add_argument("--dry-run", action="store_true")
    plan_parser.add_argument("--capsules", default=str(CAPSULE_SOURCE_PATH))
    plan_parser.add_argument("--callable-source", default=str(CALLABLE_SOURCE_PATH))
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("--destination", required=True)
    prepare_parser.add_argument("--repo", default=str(REPO))
    prepare_parser.add_argument("--capsules", default=str(CAPSULE_SOURCE_PATH))
    prepare_parser.add_argument("--callable-source", default=str(CALLABLE_SOURCE_PATH))
    replay_parser = sub.add_parser("attest-replay")
    replay_parser.add_argument("--evidence-root", default=str(DEFAULT_ATTESTATION_EVIDENCE_ROOT))
    args = parser.parse_args(argv)
    if args.command == "attest-replay":
        print(json.dumps(replay_preserved_attestation(args.evidence_root), sort_keys=True, indent=2))
        return 0
    plan = build_full_pilot_plan(args.capsules, args.callable_source)
    if args.command == "plan":
        print(json.dumps(_cli_plan(plan), sort_keys=True, indent=2))
        return 0
    prepared = prepare_full_pilot_plan(plan, args.destination, repo=args.repo)
    print(json.dumps({"prepared": str(prepared), "plan_sha256": plan.plan_sha256, "counts": dict(plan.counts)}, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = [
    "CALLABLE_SOURCE_PATH",
    "CAPSULE_SOURCE_PATH",
    "DEFAULT_ATTESTATION_EVIDENCE_ROOT",
    "EXPERIMENT_ID",
    "FullPilotPlan",
    "build_full_pilot_plan",
    "main",
    "prepare_full_pilot_plan",
    "replay_preserved_attestation",
]
