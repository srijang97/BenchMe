"""Deterministic planning boundary for the bounded Qwen DeepSeek Harness run."""

from __future__ import annotations

import argparse
from collections import OrderedDict
from dataclasses import asdict, dataclass
import hashlib
import json
import difflib
import re
from pathlib import Path
import subprocess
import tempfile
import os
import stat
import sys
from types import MappingProxyType
from typing import Any, Mapping

from miner.experiment import validate_experiment_id
from miner.inference import canonical_sha256
from miner import prompts


ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "docs" / "miner" / "2026-08-22-qwen-dsh-alternate-panel.json"
_SHA256 = set("0123456789abcdef")
_SLOTS = ("shortest", "lower_median", "longest")
_CASE_KEYS = {
    "slot", "capsule_sha", "parent_sha", "quarter", "subject", "behavior_spec",
    "target_path", "target_before_sha256", "source_prompt_sha256", "source_files",
    "comparison_status",
}
_PANEL_KEYS = {"schema_version", "stage", "cases", "panel_sha256"}
_EXPECTED = (
    ("shortest", "05bc5da8b40540eee8491ec5e81622b36f7db12f", "a187a65467a588ccc00761d80f325b45381ca819"),
    ("lower_median", "332eac4beb9f620fe8b13dc1aa59ef59ac5c67ae", "4541142df5e0b007bdac976aaca7b2f6007d67e0"),
    ("longest", "061e62ca0900a6d7c09d280792f6532192c06921", "2fd2e7863294e32bafba87f71787a1fe7dabdbe6"),
)
BOUNDED_READ_EXPERIMENTS = (
    "qwen38-task5-alternate-bounded-read-spec-input-v1",
    "qwen38-task5-alternate-bounded-read-3case-v1",
)
BOUNDED_READ_V3_EXPERIMENTS = (
    "qwen38-task5-alternate-bounded-read-spec-input-v3",
    "qwen38-task5-alternate-bounded-read-3case-v3",
)
BOUNDED_READ_V4_EXPERIMENTS = (
    "qwen38-task5-alternate-bounded-read-spec-input-v4",
    "qwen38-task5-alternate-bounded-read-3case-v4",
)
_BOUNDED_READ_ALL_EXPERIMENTS = {
    *BOUNDED_READ_EXPERIMENTS,
    *BOUNDED_READ_V3_EXPERIMENTS,
    *BOUNDED_READ_V4_EXPERIMENTS,
}
_BOUNDED_READ_ALTERNATE_EXPERIMENTS = {
    BOUNDED_READ_EXPERIMENTS[1],
    BOUNDED_READ_V3_EXPERIMENTS[1],
    BOUNDED_READ_V4_EXPERIMENTS[1],
}
_BOUNDED_READ_CONTRACT_KEYS = {
    "accepted_spec", "changed_region_coordinates", "identity", "schema_version",
    "source_file_sha256", "source_paths", "subject", "target_line_counts", "target_paths",
}
_BOUNDED_READ_IDENTITY_KEYS = {
    "case_id", "capsule_sha256", "contract_sha256", "controller_sha256", "experiment_id",
    "parent_sha256", "profile_sha256", "prompt_sha256", "slot", "spec_sha256",
}
_BOUNDED_READ_V4_CONTRACT_KEYS = _BOUNDED_READ_CONTRACT_KEYS | {"v4_spec_context"}
_BOUNDED_READ_V4_IDENTITY_KEYS = (_BOUNDED_READ_IDENTITY_KEYS - {"prompt_sha256"}) | {
    "child_sha256", "source_diff_sha256", "context_sha256", "provenance_sha256", "freeze_sha256",
    "spec_prompt_sha256", "dsh_task_prompt_sha256",
}
_BOUNDED_READ_PATH_FORBIDDEN = {
    ".env", ".git", ".hg", ".svn", "__pycache__", "credential", "credentials",
    "key", "keys", "oracle", "secret", "secrets", "test", "tests",
}
_BOUNDED_READ_FORBIDDEN_COMPONENTS = {
    ".env", ".git", ".hg", ".svn", "__pycache__", "credentials", "oracle", "test", "tests",
}


@dataclass(frozen=True)
class DshCase:
    slot: str
    capsule_sha: str
    parent_sha: str
    quarter: str
    subject: str
    behavior_spec: str
    target_path: str
    target_before_sha256: str
    source_prompt_sha256: str


@dataclass(frozen=True)
class DshRunPlan:
    experiment_id: str
    case_id: str
    dsh_task_prompt: str
    dsh_task_prompt_sha256: str
    workspace_parent_sha: str
    allowed_write_paths: tuple[str, ...]
    wall_timeout_seconds: int
    max_model_steps: int
    max_response_tokens: int


@dataclass(frozen=True)
class BoundedReadRunPlan:
    experiment_id: str
    case_id: str
    dsh_task_prompt: str
    dsh_task_prompt_sha256: str
    prompt_sha256: str | None
    contract: Mapping[str, Any]
    contract_sha256: str
    allowed_write_paths: tuple[str, ...]
    wall_timeout_seconds: int
    max_model_steps: int
    max_response_tokens: int
    spec_prompt_sha256: str | None = None


@dataclass(frozen=True)
class WorkspaceSnapshot:
    manifest: Mapping[str, str]
    file_bytes: Mapping[str, bytes]


@dataclass(frozen=True)
class WorkspaceAudit:
    changed_paths: tuple[str, ...]
    forbidden_changed_paths: tuple[str, ...]
    target_diff: str
    target_diff_sha256: str | None
    syntax_valid: bool
    nonempty: bool


@dataclass(frozen=True)
class DshTelemetry:
    session_id: str
    model_requests: int
    tool_calls: int
    tool_names: tuple[str, ...]
    prompt_tokens: int | None
    reasoning_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    ttft_ms: tuple[float | None, ...]
    total_latency_ms: float | None
    finish_reasons: tuple[str | None, ...]
    retries: int
    provider_request_ids: tuple[str | None, ...]
    queue_time_ms: tuple[float | None, ...]
    assistant_chunks: int | None = None
    tool_result_bytes: int | None = None
    read_calls: int | None = None
    read_lines: int | None = None
    read_chars: int | None = None
    edit_count: int | None = None
    finish_count: int | None = None
    bounded_read_snapshot: Mapping[str, Any] | None = None


def _pairs(pairs: list[tuple[str, Any]]) -> OrderedDict[str, Any]:
    return OrderedDict(pairs)


def _strict_load(path: Path) -> dict[str, Any]:
    def hook(pairs: list[tuple[str, Any]]) -> OrderedDict[str, Any]:
        result = _pairs(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate JSON key")
        return result

    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=hook)
    if not isinstance(value, dict):
        raise ValueError("panel must be a JSON object")
    return value


def _sha(value: object, field: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or set(value) - _SHA256:
        raise ValueError(f"{field} must be a lowercase SHA-256")
    return value


def _git_sha(value: object, field: str) -> str:
    if not isinstance(value, str) or len(value) != 40 or set(value) - _SHA256:
        raise ValueError(f"{field} must be a lowercase commit SHA")
    return value


def load_dsh_panel(path: Path | str = PANEL) -> tuple[DshCase, ...]:
    raw = _strict_load(Path(path))
    if set(raw) != _PANEL_KEYS or raw["schema_version"] != 1 or raw["stage"] != "alternate":
        raise ValueError("panel schema mismatch")
    cases = raw["cases"]
    if not isinstance(cases, list) or len(cases) != 3:
        raise ValueError("panel must contain exactly three cases")
    if raw["panel_sha256"] != _panel_hash(raw):
        raise ValueError("panel_sha256 mismatch")
    result: list[DshCase] = []
    for index, item in enumerate(cases):
        if not isinstance(item, dict) or set(item) != _CASE_KEYS:
            raise ValueError("case schema mismatch")
        expected_slot, expected_capsule, expected_parent = _EXPECTED[index]
        if (item["slot"], item["capsule_sha"], item["parent_sha"]) != (expected_slot, expected_capsule, expected_parent):
            raise ValueError("panel order or identity mismatch")
        for key in ("capsule_sha", "parent_sha"):
            _git_sha(item[key], key)
        for key in ("target_before_sha256", "source_prompt_sha256"):
            _sha(item[key], key)
        if not isinstance(item["source_files"], dict) or not item["source_files"]:
            raise ValueError("source_files must be nonempty")
        for source, digest in item["source_files"].items():
            if not isinstance(source, str) or source.startswith("/") or "\\" in source:
                raise ValueError("source file path must be repository-relative")
            _sha(digest, f"source_files[{source}]")
        if item["comparison_status"] != "matched_case_study_not_fresh_holdout":
            raise ValueError("comparison status mismatch")
        result.append(DshCase(**{key: item[key] for key in DshCase.__dataclass_fields__}))
    return tuple(result)


def _panel_hash(raw: dict[str, Any]) -> str:
    body = {key: value for key, value in raw.items() if key != "panel_sha256"}
    return canonical_sha256(body)


def render_alternate_task(case: DshCase) -> str:
    return (
        "You are implementing one correct alternate solution in an existing Python repository.\n\n"
        "Implement the required observable behaviour below. Inspect the target and relevant surrounding\n"
        "source; do not guess or reconstruct another developer's patch.\n\n"
        f"Rules:\n- Modify only {case.target_path}. Do not modify tests, configuration, generated files, or other source files.\n"
        "- Keep the change minimal and follow surrounding conventions.\n"
        "- Do not use the network or Git history.\n"
        "- Python, pytest, and Git are unavailable inside this runtime. Do not search for or retry them.\n"
        "- Hidden validation runs externally after you finish; do not attempt to discover it.\n"
        "- Inspect the target and relevant surrounding source, make the smallest correct edit, inspect the final target file, then call finish_edit exactly once.\n"
        "- You have at most 16 model steps. Aim to complete and call finish_edit by step 10.\n\n"
        f"COMMIT SUBJECT: {case.subject}\n\nREQUIRED BEHAVIOUR:\n{case.behavior_spec}\n"
    )


def validate_bounded_read_path(value: object, field: str = "path") -> str:
    if not isinstance(value, str) or not value or value.startswith("/") or "\\" in value or re.match(r"^[A-Za-z]:", value):
        raise ValueError(f"{field} must be a relative POSIX path")
    parts = value.split("/")
    def forbidden(part: str) -> bool:
        lower = part.lower()
        base = lower.split(".", 1)[0]
        return (
            not part or part in {".", ".."} or part.startswith(".")
            or base in _BOUNDED_READ_PATH_FORBIDDEN
            or base.startswith("test_") or base.endswith("_test")
            or base in {"reference", "reference_diff", "fix", "fix_patch"}
        )
    if any(forbidden(part) for part in parts):
        raise ValueError(f"{field} contains a forbidden path component")
    return value


def bounded_read_contract_sha256(contract: Mapping[str, Any]) -> str:
    value = json.loads(json.dumps(contract))
    identity = value.get("identity", {})
    identity.pop("case_id", None)
    identity.pop("contract_sha256", None)
    return canonical_sha256(value)


def bounded_read_v4_case_id(identity: Mapping[str, Any]) -> str:
    return ":".join(
        [
            identity["experiment_id"], identity["slot"], identity["capsule_sha256"],
            identity["parent_sha256"], identity["child_sha256"],
            identity["spec_prompt_sha256"], identity["dsh_task_prompt_sha256"],
            identity["spec_sha256"], identity["contract_sha256"],
            identity["controller_sha256"], identity["profile_sha256"],
        ]
    )


def _bounded_hash(value: object, field: str, length: int = 64) -> str:
    if not isinstance(value, str) or len(value) != length or set(value) - _SHA256:
        raise ValueError(f"{field} must be lowercase hexadecimal")
    return value


def validate_v4_spec_handoff(
    handoff: Mapping[str, Any],
    *,
    expected_context_sha256: str | None = None,
    expected_spec_prompt_sha256: str | None = None,
    expected_dsh_task_prompt_sha256: str | None = None,
    expected_provenance_sha256: str | None = None,
    expected_capsule_sha256: str | None = None,
    expected_parent_sha256: str | None = None,
    expected_child_sha256: str | None = None,
) -> dict[str, Any]:
    """Validate the durable v4 Qwen handoff required by the alternate gate.

    The older v1-v3 handoff validator intentionally remains permissive for
    historical records.  This function is the explicit v4 boundary: a
    nonempty specification alone is not callable panel input.
    """

    if not isinstance(handoff, Mapping):
        raise ValueError("v4 specification handoff must be an object")
    required = (
        "provider", "task6_importable", "spec", "unclear", "leaked",
        "leak_lint_version", "leak_lint_sha256", "context_version",
        "context_sha256", "spec_prompt_sha256", "dsh_task_prompt_sha256", "spec_sha256",
        "source_diff_sha256", "freeze_sha256",
        "capsule_sha256", "parent_sha256", "child_sha256",
        "provenance_sha256", "raw_attempt_sha256", "source_paths", "parent_file_sha256", "child_file_sha256",
        "terminal", "attempt_count", "retry_count",
    )
    missing = [field for field in required if field not in handoff]
    if missing:
        raise ValueError("v4 handoff is missing durable context/provenance fields")
    if handoff["provider"] != "qwen" or handoff["task6_importable"] is not False:
        raise ValueError("v4 handoff provider/importability mismatch")
    if not isinstance(handoff["spec"], str) or not handoff["spec"].strip() or handoff["unclear"] is not False:
        raise ValueError("v4 handoff is not a callable clear specification")
    if handoff["leaked"] is not False or handoff["leak_lint_version"] != "spec-leak-lint-v2":
        raise ValueError("v4 handoff is not lint-v2 clean")
    _bounded_hash(handoff["leak_lint_sha256"], "leak_lint_sha256")
    if handoff["leak_lint_sha256"] != prompts.SPEC_LEAK_LINT_V2_SHA256:
        raise ValueError("v4 handoff lint-v2 hash is not the active algorithm")
    if handoff["context_version"] != "bounded-spec-context-v4":
        raise ValueError("v4 handoff context version mismatch")
    for field in (
        "context_sha256", "spec_prompt_sha256", "dsh_task_prompt_sha256", "spec_sha256",
        "provenance_sha256", "raw_attempt_sha256", "source_diff_sha256", "freeze_sha256",
    ):
        _bounded_hash(handoff[field], field)
    for field in ("capsule_sha256", "parent_sha256", "child_sha256"):
        _git_sha(handoff[field], field)
    if handoff["child_sha256"] != handoff["capsule_sha256"]:
        raise ValueError("v4 handoff child/capsule mismatch")
    if not isinstance(handoff["source_paths"], list) or not handoff["source_paths"]:
        raise ValueError("v4 handoff source paths are missing")
    for path in handoff["source_paths"]:
        validate_bounded_read_path(path, "v4 handoff source_paths[]")
    for field in ("parent_file_sha256", "child_file_sha256"):
        values = handoff[field]
        if not isinstance(values, Mapping) or set(values) != set(handoff["source_paths"]):
            raise ValueError(f"v4 handoff {field} keys mismatch")
        for path, digest in values.items():
            _bounded_hash(digest, f"v4 handoff {field}[{path}]")
    if hashlib.sha256(handoff["spec"].encode("utf-8")).hexdigest() != handoff["spec_sha256"]:
        raise ValueError("v4 handoff specification hash mismatch")
    if expected_context_sha256 is not None and handoff["context_sha256"] != expected_context_sha256:
        raise ValueError("v4 handoff context hash mismatch")
    if expected_spec_prompt_sha256 is not None and handoff["spec_prompt_sha256"] != expected_spec_prompt_sha256:
        raise ValueError("v4 handoff direct specification prompt hash mismatch")
    if expected_dsh_task_prompt_sha256 is not None and handoff["dsh_task_prompt_sha256"] != expected_dsh_task_prompt_sha256:
        raise ValueError("v4 handoff DSH task prompt hash mismatch")
    if expected_provenance_sha256 is not None and handoff["provenance_sha256"] != expected_provenance_sha256:
        raise ValueError("v4 handoff provenance hash mismatch")
    for field, expected in (
        ("capsule_sha256", expected_capsule_sha256),
        ("parent_sha256", expected_parent_sha256),
        ("child_sha256", expected_child_sha256),
    ):
        if expected is not None and handoff[field] != expected:
            raise ValueError(f"v4 handoff {field} identity mismatch")
    if handoff["terminal"] is not True or handoff["attempt_count"] != 1 or handoff["retry_count"] != 0:
        raise ValueError("v4 handoff is not a durable single-attempt terminal record")
    return dict(handoff)


def _bounded_source_lines(content: bytes | str, path: str) -> list[str]:
    try:
        text = content.decode("utf-8") if isinstance(content, bytes) else content
    except UnicodeDecodeError as exc:
        raise ValueError(f"source file is not UTF-8: {path}") from exc
    if not isinstance(text, str):
        raise ValueError(f"source file must be text: {path}")
    return text.splitlines()


def build_bounded_read_contract(
    *, identity: Mapping[str, Any], subject: str, subject_provenance: Mapping[str, Any],
    accepted_spec: str, spec_provenance: Mapping[str, Any], source_files: Mapping[str, bytes | str],
    target_paths: tuple[str, ...] | list[str], changed_region_coordinates: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
    v4_spec_handoff: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if set(identity) != {"capsule_sha256", "controller_sha256", "parent_sha256", "profile_sha256", "slot"}:
        raise ValueError("bounded-read draft identity schema mismatch")
    capsule = _git_sha(identity["capsule_sha256"], "capsule_sha256")
    parent = _git_sha(identity["parent_sha256"], "parent_sha256")
    controller = _bounded_hash(identity["controller_sha256"], "controller_sha256")
    profile = _bounded_hash(identity["profile_sha256"], "profile_sha256")
    if not isinstance(identity["slot"], str) or not identity["slot"]:
        raise ValueError("slot must be nonempty")
    if set(subject_provenance) != {"capsule_sha256", "field", "source"} or subject_provenance != {"source": "capsule_metadata", "capsule_sha256": capsule, "field": "subject"}:
        raise ValueError("subject provenance mismatch")
    if not isinstance(subject, str) or not subject.strip():
        raise ValueError("subject must be nonempty")
    if set(spec_provenance) != {"handoff_id", "handoff_path", "handoff_sha256", "provider", "task6_importable"}:
        raise ValueError("spec provenance schema mismatch")
    validate_bounded_read_path(spec_provenance["handoff_path"], "handoff_path")
    _bounded_hash(spec_provenance["handoff_sha256"], "handoff_sha256")
    if spec_provenance["provider"] != "qwen" or spec_provenance["task6_importable"] is not False or not isinstance(spec_provenance["handoff_id"], str) or not spec_provenance["handoff_id"]:
        raise ValueError("spec provenance is not a fresh Qwen handoff")
    if not isinstance(accepted_spec, str) or not accepted_spec.strip():
        raise ValueError("accepted_spec must be nonempty")
    source = [validate_bounded_read_path(path, "source_files[]") for path in source_files]
    targets = [validate_bounded_read_path(path, "target_paths[]") for path in target_paths]
    if not source or not targets or len(set(source)) != len(source) or len(set(targets)) != len(targets) or any(path not in source for path in targets):
        raise ValueError("source and target paths must be nonempty, unique, and allowlisted")
    counts = {path: len(_bounded_source_lines(source_files[path], path)) for path in source}
    hashes = {path: hashlib.sha256((source_files[path] if isinstance(source_files[path], bytes) else source_files[path].encode("utf-8"))).hexdigest() for path in source}
    coordinates: list[dict[str, Any]] = []
    for index, raw in enumerate(changed_region_coordinates):
        if set(raw) != {"path", "start_line", "end_line"}:
            raise ValueError(f"changed_region_coordinates[{index}] schema mismatch")
        path = validate_bounded_read_path(raw["path"], f"changed_region_coordinates[{index}].path")
        start, end = raw["start_line"], raw["end_line"]
        if path not in source or isinstance(start, bool) or not isinstance(start, int) or isinstance(end, bool) or not isinstance(end, int) or start < 1 or end < start or end - start + 1 > 200 or end > counts[path]:
            raise ValueError(f"changed_region_coordinates[{index}] is not an enclosing source range")
        coordinates.append({"path": path, "start_line": start, "end_line": end})
    spec_hash = hashlib.sha256(accepted_spec.encode("utf-8")).hexdigest()
    v4 = None
    if v4_spec_handoff is not None:
        validated_v4 = validate_v4_spec_handoff(
            v4_spec_handoff,
            expected_capsule_sha256=capsule,
            expected_parent_sha256=parent,
            expected_child_sha256=capsule,
        )
        if validated_v4["spec_sha256"] != spec_hash:
            raise ValueError("v4 handoff/specification hash mismatch")
        v4 = {
            "handoff": validated_v4,
            "context_version": validated_v4["context_version"],
            "context_sha256": validated_v4["context_sha256"],
            "spec_prompt_sha256": validated_v4["spec_prompt_sha256"],
            "dsh_task_prompt_sha256": validated_v4["dsh_task_prompt_sha256"],
            "provenance_sha256": validated_v4["provenance_sha256"],
            "source_diff_sha256": validated_v4["source_diff_sha256"],
            "freeze_sha256": validated_v4["freeze_sha256"],
            "source_paths": list(validated_v4["source_paths"]),
            "parent_file_sha256": dict(validated_v4["parent_file_sha256"]),
            "child_file_sha256": dict(validated_v4["child_file_sha256"]),
            "lint_version": validated_v4["leak_lint_version"],
            "lint_sha256": validated_v4["leak_lint_sha256"],
        }
    identity_value = {
            "case_id": "pending", "capsule_sha256": capsule, "contract_sha256": "0" * 64,
            "controller_sha256": controller, "experiment_id": "pending", "parent_sha256": parent,
            "profile_sha256": profile, "slot": identity["slot"], "spec_sha256": spec_hash,
        }
    if v4 is None:
        identity_value["prompt_sha256"] = "0" * 64
    if v4 is not None:
        identity_value.update({
            "spec_prompt_sha256": validated_v4["spec_prompt_sha256"],
            "dsh_task_prompt_sha256": validated_v4["dsh_task_prompt_sha256"],
            "child_sha256": validated_v4["child_sha256"],
            "source_diff_sha256": validated_v4["source_diff_sha256"],
            "context_sha256": validated_v4["context_sha256"],
            "provenance_sha256": validated_v4["provenance_sha256"],
            "freeze_sha256": validated_v4["freeze_sha256"],
        })
    result = {
        "schema_version": 3 if v4 is not None else 2,
        "identity": identity_value,
        "subject": {"text": subject, "sha256": hashlib.sha256(subject.encode("utf-8")).hexdigest(), "provenance": dict(subject_provenance)},
        "accepted_spec": {"text": accepted_spec, "sha256": spec_hash, "provenance": dict(spec_provenance)},
        "source_paths": source, "target_paths": targets, "target_line_counts": counts,
        "source_file_sha256": hashes, "changed_region_coordinates": coordinates,
    }
    if v4 is not None:
        result["v4_spec_context"] = v4
    return result


def validate_bounded_read_contract(contract: Mapping[str, Any], *, require_final_identity: bool = False) -> dict[str, Any]:
    is_v4 = isinstance(contract, Mapping) and contract.get("schema_version") == 3
    expected_contract_keys = _BOUNDED_READ_V4_CONTRACT_KEYS if is_v4 else _BOUNDED_READ_CONTRACT_KEYS
    if set(contract) != expected_contract_keys:
        raise ValueError("bounded-read contract schema mismatch")
    if contract["schema_version"] not in {2, 3}:
        raise ValueError("bounded-read contract schema_version must be 2 or v4 schema 3")
    identity = contract["identity"]
    if identity.get("experiment_id") in BOUNDED_READ_V4_EXPERIMENTS and not is_v4:
        raise ValueError("active v4 bounded-read identity requires schema 3 and a v4 handoff")
    expected_identity_keys = _BOUNDED_READ_V4_IDENTITY_KEYS if is_v4 else _BOUNDED_READ_IDENTITY_KEYS
    if set(identity) != expected_identity_keys:
        raise ValueError("bounded-read identity schema mismatch")
    if identity["experiment_id"] not in {"pending", *_BOUNDED_READ_ALL_EXPERIMENTS}:
        raise ValueError("identity experiment ID is not preregistered")
    _git_sha(identity["capsule_sha256"], "identity.capsule_sha256")
    _git_sha(identity["parent_sha256"], "identity.parent_sha256")
    if is_v4:
        _git_sha(identity["child_sha256"], "identity.child_sha256")
        if identity["child_sha256"] != identity["capsule_sha256"]:
            raise ValueError("v4 child/capsule identity mismatch")
    common_identity_fields = (
        ("spec_prompt_sha256", "dsh_task_prompt_sha256") if is_v4 else ("prompt_sha256",)
    )
    for field in (*common_identity_fields, "spec_sha256", "contract_sha256", "controller_sha256", "profile_sha256"):
        _bounded_hash(identity[field], f"identity.{field}")
    if is_v4:
        for field in ("source_diff_sha256", "context_sha256", "provenance_sha256", "freeze_sha256"):
            _bounded_hash(identity[field], f"identity.{field}")
    if not isinstance(identity["slot"], str) or not identity["slot"] or not isinstance(identity["case_id"], str) or not identity["case_id"]:
        raise ValueError("identity slot/case_id must be nonempty")
    subject = contract["subject"]
    if set(subject) != {"text", "sha256", "provenance"} or not isinstance(subject["text"], str) or not subject["text"].strip():
        raise ValueError("subject schema mismatch")
    _bounded_hash(subject["sha256"], "subject.sha256")
    if hashlib.sha256(subject["text"].encode("utf-8")).hexdigest() != subject["sha256"]:
        raise ValueError("subject hash mismatch")
    if subject["provenance"] != {"source": "capsule_metadata", "capsule_sha256": identity["capsule_sha256"], "field": "subject"}:
        raise ValueError("subject provenance mismatch")
    spec = contract["accepted_spec"]
    if set(spec) != {"text", "sha256", "provenance"} or not isinstance(spec["text"], str) or not spec["text"].strip():
        raise ValueError("accepted_spec schema mismatch")
    _bounded_hash(spec["sha256"], "accepted_spec.sha256")
    if hashlib.sha256(spec["text"].encode("utf-8")).hexdigest() != spec["sha256"] or spec["sha256"] != identity["spec_sha256"]:
        raise ValueError("accepted specification hash mismatch")
    provenance = spec["provenance"]
    if set(provenance) != {"handoff_id", "handoff_path", "handoff_sha256", "provider", "task6_importable"}:
        raise ValueError("spec provenance schema mismatch")
    validate_bounded_read_path(provenance["handoff_path"], "handoff_path")
    _bounded_hash(provenance["handoff_sha256"], "handoff_sha256")
    if provenance["provider"] != "qwen" or provenance["task6_importable"] is not False or not provenance["handoff_id"]:
        raise ValueError("spec provenance is not a fresh Qwen handoff")
    if is_v4:
        context = contract["v4_spec_context"]
        if set(context) != {"handoff", "context_version", "context_sha256", "spec_prompt_sha256", "dsh_task_prompt_sha256", "provenance_sha256", "source_diff_sha256", "freeze_sha256", "source_paths", "parent_file_sha256", "child_file_sha256", "lint_version", "lint_sha256"}:
            raise ValueError("v4 spec context schema mismatch")
        validated_handoff = validate_v4_spec_handoff(
            context["handoff"],
            expected_context_sha256=context["context_sha256"],
            expected_spec_prompt_sha256=context["spec_prompt_sha256"],
            expected_dsh_task_prompt_sha256=context["dsh_task_prompt_sha256"],
            expected_provenance_sha256=context["provenance_sha256"],
            expected_capsule_sha256=identity["capsule_sha256"],
            expected_parent_sha256=identity["parent_sha256"],
            expected_child_sha256=identity["child_sha256"],
        )
        if (
            context["context_version"] != "bounded-spec-context-v4"
            or context["lint_version"] != "spec-leak-lint-v2"
            or context["lint_sha256"] != prompts.SPEC_LEAK_LINT_V2_SHA256
            or context["lint_sha256"] != validated_handoff["leak_lint_sha256"]
        ):
            raise ValueError("v4 spec context version mismatch")
        _bounded_hash(context["context_sha256"], "v4_spec_context.context_sha256")
        _bounded_hash(context["spec_prompt_sha256"], "v4_spec_context.spec_prompt_sha256")
        _bounded_hash(context["dsh_task_prompt_sha256"], "v4_spec_context.dsh_task_prompt_sha256")
        _bounded_hash(context["provenance_sha256"], "v4_spec_context.provenance_sha256")
        _bounded_hash(context["source_diff_sha256"], "v4_spec_context.source_diff_sha256")
        _bounded_hash(context["freeze_sha256"], "v4_spec_context.freeze_sha256")
        _bounded_hash(context["lint_sha256"], "v4_spec_context.lint_sha256")
        if identity["context_sha256"] != context["context_sha256"] or identity["provenance_sha256"] != context["provenance_sha256"]:
            raise ValueError("v4 contract/context identity mismatch")
        if identity["spec_prompt_sha256"] != context["spec_prompt_sha256"] or identity["dsh_task_prompt_sha256"] != context["dsh_task_prompt_sha256"]:
            raise ValueError("v4 contract/prompt identity mismatch")
        provenance = contract["accepted_spec"]["provenance"]
        if provenance["handoff_sha256"] != context["handoff"]["raw_attempt_sha256"]:
            raise ValueError("v4 handoff raw/provenance hash mismatch")
        if (
            context["source_paths"] != context["handoff"]["source_paths"]
            or context["parent_file_sha256"] != context["handoff"]["parent_file_sha256"]
            or context["child_file_sha256"] != context["handoff"]["child_file_sha256"]
        ):
            raise ValueError("v4 handoff/source hash binding mismatch")
        if identity["source_diff_sha256"] != context["source_diff_sha256"] or identity["freeze_sha256"] != context["freeze_sha256"]:
            raise ValueError("v4 contract/source freeze identity mismatch")
    source = [validate_bounded_read_path(path, "source_paths[]") for path in contract["source_paths"]]
    target = [validate_bounded_read_path(path, "target_paths[]") for path in contract["target_paths"]]
    if not source or len(source) != len(set(source)) or not target or len(target) != len(set(target)) or any(path not in source for path in target):
        raise ValueError("source/target path allowlist mismatch")
    if is_v4:
        context = contract["v4_spec_context"]
        if context["source_paths"] != source or context["parent_file_sha256"] != contract["source_file_sha256"]:
            raise ValueError("v4 contract/source path hash binding mismatch")
    if set(contract["target_line_counts"]) != set(source) or set(contract["source_file_sha256"]) != set(source):
        raise ValueError("source metadata keys mismatch")
    for path in source:
        if isinstance(contract["target_line_counts"][path], bool) or not isinstance(contract["target_line_counts"][path], int) or contract["target_line_counts"][path] < 1:
            raise ValueError(f"target line count invalid: {path}")
        _bounded_hash(contract["source_file_sha256"][path], f"source_file_sha256[{path}]")
    coordinates = []
    for index, coordinate in enumerate(contract["changed_region_coordinates"]):
        if set(coordinate) != {"path", "start_line", "end_line"}:
            raise ValueError(f"changed region schema mismatch: {index}")
        path = validate_bounded_read_path(coordinate["path"], f"changed_region_coordinates[{index}].path")
        start, end = coordinate["start_line"], coordinate["end_line"]
        if path not in source or isinstance(start, bool) or not isinstance(start, int) or isinstance(end, bool) or not isinstance(end, int) or start < 1 or end < start or end - start + 1 > 200 or end > contract["target_line_counts"][path]:
            raise ValueError("changed region is not an enclosing source range")
        coordinates.append({"path": path, "start_line": start, "end_line": end})
    if identity["contract_sha256"] != "0" * 64 and bounded_read_contract_sha256(contract) != identity["contract_sha256"]:
        raise ValueError("contract hash mismatch")
    if require_final_identity:
        if identity["experiment_id"] not in _BOUNDED_READ_ALTERNATE_EXPERIMENTS or identity["contract_sha256"] == "0" * 64 or identity["case_id"] == "pending":
            raise ValueError("final alternate case identity is required")
        expected = (
            bounded_read_v4_case_id(identity)
            if is_v4
            else ":".join([identity["experiment_id"], identity["slot"], identity["capsule_sha256"], identity["parent_sha256"], identity["prompt_sha256"], identity["spec_sha256"], identity["contract_sha256"], identity["controller_sha256"], identity["profile_sha256"]])
        )
        if identity["case_id"] != expected:
            raise ValueError("case logical identity mismatch")
    return json.loads(json.dumps(contract))


def render_bounded_read_task(contract: Mapping[str, Any], source_files: Mapping[str, bytes | str]) -> str:
    if contract.get("schema_version") == 3:
        if contract.get("identity", {}).get("experiment_id") not in BOUNDED_READ_V4_EXPERIMENTS:
            raise ValueError("v4 spec context is restricted to active v4 IDs")
    elif contract.get("schema_version") == 2:
        if set(contract) != _BOUNDED_READ_CONTRACT_KEYS:
            raise ValueError("bounded-read contract schema mismatch")
    else:
        raise ValueError("bounded-read contract schema version is not supported")
    normalized = validate_bounded_read_contract(contract)
    for path in normalized["source_paths"]:
        raw = source_files.get(path)
        if raw is None:
            raise ValueError(f"source content missing: {path}")
        encoded = raw if isinstance(raw, bytes) else raw.encode("utf-8")
        if hashlib.sha256(encoded).hexdigest() != normalized["source_file_sha256"][path]:
            raise ValueError(f"source hash mismatch: {path}")
    excerpts = []
    for coordinate in normalized["changed_region_coordinates"]:
        lines = _bounded_source_lines(source_files[coordinate["path"]], coordinate["path"])
        if coordinate["end_line"] > len(lines):
            raise ValueError("changed region is not enclosing source")
        excerpts.append({**coordinate, "text": "\n".join(lines[coordinate["start_line"] - 1:coordinate["end_line"]])})
    lines = [
        "You are implementing one correct alternate solution in an existing source repository.",
        "",
        "INFORMATION BOUNDARY:",
        "- The full buggy-parent source is mounted, but only this subject, the accepted new-panel specification, and source are available.",
        "- Never seek a fix, hidden validation, or any material outside the source and this specification.",
        "- The controller, not the model, enforces the source and edit allowlists.",
        "",
        "AVAILABLE TOOLS:",
        "- source_search(query, optional path): search relevant literal symbols; results are capped and explicitly marked when truncated.",
        "- source_view(path, start_line, end_line): inspect an explicit range only; each call is capped at 200 lines.",
        "- source_edit(path, old_text, new_text): make one deterministic exact replacement in an allowlisted target file; it returns only a compact receipt.",
        "- finish_edit(): submit the edit and end the session exactly once.",
        "",
        "WORK RULES:",
        "- Search relevant symbols, inspect bounded ranges, make the smallest edit, and call finish_edit.",
        "- Do not write prose, run tests, execute commands, use Git, use the network, hunt for an interpreter, or inspect a full file/unbounded editor view.",
        "- Do not modify tests, an oracle, configuration, generated files, or any path outside the target allowlist.",
        "- The session has at most 16 model steps. Finish promptly after the minimal edit.",
        "",
        "TARGET FILES AND PRE-EDIT LINE COUNTS:",
    ]
    lines.extend(f"- {path} ({normalized['target_line_counts'][path]} lines)" for path in normalized["target_paths"])
    lines.extend([
        "",
        "CONTROLLER-DERIVED ENCLOSING CHANGED-REGION EXCERPTS ALREADY ALLOWED BY THE ALTERNATE DIRECT CONTEXT:",
    ])
    if excerpts:
        for excerpt in excerpts:
            lines.extend([
                f"### {excerpt['path']} lines {excerpt['start_line']}-{excerpt['end_line']}",
                excerpt["text"],
            ])
    else:
        lines.append("(none)")
    lines.extend([
        "",
        f"COMMIT SUBJECT: {normalized['subject']['text'].strip()}",
        "",
        "ACCEPTED NEW-PANEL SPECIFICATION:",
        normalized["accepted_spec"]["text"].strip(),
    ])
    return "\n".join(lines) + "\n"


def build_bounded_read_plan(experiment_id: str, contract: Mapping[str, Any], source_files: Mapping[str, bytes | str]) -> BoundedReadRunPlan:
    if experiment_id not in _BOUNDED_READ_ALTERNATE_EXPERIMENTS:
        raise ValueError("bounded-read alternate plan requires the exact preregistered alternate experiment ID")
    normalized = validate_bounded_read_contract(contract)
    is_v4 = normalized.get("schema_version") == 3
    if experiment_id == BOUNDED_READ_V4_EXPERIMENTS[1]:
        if not is_v4:
            raise ValueError("v4 bounded-read alternate requires the v4 spec-context contract")
        validate_v4_spec_handoff(normalized["v4_spec_context"]["handoff"])
    elif is_v4:
        raise ValueError("v4 spec context is not accepted by a historical alternate plan")
    if normalized["identity"]["experiment_id"] not in {"pending", experiment_id}:
        raise ValueError("contract experiment identity mismatch")
    normalized["identity"]["experiment_id"] = experiment_id
    prompt = render_bounded_read_task(normalized, source_files)
    prompt_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    if is_v4:
        normalized["identity"]["dsh_task_prompt_sha256"] = prompt_sha
        normalized["v4_spec_context"]["dsh_task_prompt_sha256"] = prompt_sha
        normalized["v4_spec_context"]["handoff"]["dsh_task_prompt_sha256"] = prompt_sha
    else:
        normalized["identity"]["prompt_sha256"] = prompt_sha
    contract_sha = bounded_read_contract_sha256(normalized)
    normalized["identity"]["contract_sha256"] = contract_sha
    normalized["identity"]["case_id"] = (
        bounded_read_v4_case_id(normalized["identity"])
        if is_v4
        else ":".join([
            experiment_id, normalized["identity"]["slot"], normalized["identity"]["capsule_sha256"], normalized["identity"]["parent_sha256"], prompt_sha, normalized["identity"]["spec_sha256"], contract_sha, normalized["identity"]["controller_sha256"], normalized["identity"]["profile_sha256"],
        ])
    )
    normalized = validate_bounded_read_contract(normalized, require_final_identity=True)
    return BoundedReadRunPlan(
        experiment_id=experiment_id,
        case_id=normalized["identity"]["case_id"],
        dsh_task_prompt=prompt,
        dsh_task_prompt_sha256=prompt_sha,
        prompt_sha256=(None if is_v4 else prompt_sha),
        contract=normalized,
        contract_sha256=contract_sha,
        allowed_write_paths=tuple(normalized["target_paths"]),
        wall_timeout_seconds=900,
        max_model_steps=16,
        max_response_tokens=8192,
        spec_prompt_sha256=(normalized["identity"]["spec_prompt_sha256"] if is_v4 else None),
    )


def build_run_plan(case: DshCase, experiment_id: str) -> DshRunPlan:
    validate_experiment_id(experiment_id)
    prompt = render_alternate_task(case)
    prompt_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    case_id = f"{experiment_id}:{case.slot}:{case.capsule_sha}:{prompt_sha}"
    return DshRunPlan(
        experiment_id=experiment_id,
        case_id=case_id,
        dsh_task_prompt=prompt,
        dsh_task_prompt_sha256=prompt_sha,
        workspace_parent_sha=case.parent_sha,
        allowed_write_paths=(case.target_path,),
        wall_timeout_seconds=900,
        max_model_steps=16,
        max_response_tokens=8192,
    )


def _safe_relative(path: Path, root: Path) -> str:
    relative = path.relative_to(root).as_posix()
    if relative == "." or relative.startswith("../") or "/../" in relative:
        raise ValueError("workspace path escaped root")
    return relative


def _manifest(workspace: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in workspace.rglob("*"):
        relative = _safe_relative(path, workspace)
        if path.is_symlink():
            result[relative] = "symlink:" + os.readlink(path)
        elif path.is_file():
            result[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def snapshot_workspace(workspace: Path | str) -> WorkspaceSnapshot:
    """Capture both hashes and immutable regular-file preimages.

    Task-specific staging code uses this controller-side snapshot after it has
    deliberately selected the files visible to a DSH session.  Keeping the
    preimage capture here makes every later audit use the same authoritative
    representation as the parent-tree staging path.
    """
    root = Path(workspace)
    if not root.is_dir():
        raise ValueError("workspace must be a directory")
    manifest = _manifest(root)
    file_bytes = {
        relative: (root / Path(relative)).read_bytes()
        for relative, digest in manifest.items()
        if not digest.startswith("symlink:")
    }
    return WorkspaceSnapshot(
        manifest=MappingProxyType(dict(manifest)),
        file_bytes=MappingProxyType(dict(file_bytes)),
    )


def stage_parent_workspace(
    repo: Path | str, parent_sha: str, destination: Path | str
) -> WorkspaceSnapshot:
    repo_path, destination_path = Path(repo), Path(destination)
    if destination_path.exists() and any(destination_path.iterdir()):
        raise ValueError("destination must be empty")
    destination_path.mkdir(parents=True, exist_ok=True)
    file_bytes: dict[str, bytes] = {}
    listing = subprocess.run(
        ["git", "-C", str(repo_path), "ls-tree", "-r", "-z", parent_sha],
        check=True, capture_output=True,
    ).stdout
    entries = listing.split(b"\0")
    for entry in entries:
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, _kind, blob = metadata.split()
        relative = raw_path.decode("utf-8")
        if relative.startswith("/") or ".." in Path(relative).parts:
            raise ValueError("unsafe tracked path")
        target = destination_path / Path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        content = subprocess.run(
            ["git", "-C", str(repo_path), "show", f"{parent_sha}:{relative}"],
            check=True, capture_output=True,
        ).stdout
        if mode == b"120000":
            target.symlink_to(content.decode("utf-8"))
        elif mode == b"100644" or mode == b"100755":
            target.write_bytes(content)
            file_bytes[relative] = content
        else:
            raise ValueError(f"unsupported tracked mode {mode!r}")
    return WorkspaceSnapshot(
        manifest=MappingProxyType(dict(_manifest(destination_path))),
        file_bytes=MappingProxyType(dict(file_bytes)),
    )


def audit_workspace_diff(
    before: WorkspaceSnapshot,
    workspace: Path | str,
    allowed_write_paths: tuple[str, ...],
) -> WorkspaceAudit:
    if not isinstance(before, WorkspaceSnapshot):
        raise TypeError(
            "authoritative audit requires a WorkspaceSnapshot with pre-edit bytes"
        )
    root = Path(workspace)
    after = _manifest(root)
    before_manifest = before.manifest
    before_bytes = before.file_bytes
    changed = tuple(sorted(set(before_manifest) | set(after)))
    changed = tuple(path for path in changed if before_manifest.get(path) != after.get(path))
    allowed = set(allowed_write_paths)
    forbidden_paths = []
    for path in changed:
        current = root / Path(path)
        before_kind = before_manifest.get(path, "")
        if path not in allowed or before_kind.startswith("symlink:") or current.is_symlink():
            forbidden_paths.append(path)

    for path in changed:
        current = root / Path(path)
        before_kind = before_manifest.get(path, "")
        if (path in allowed and path in before_manifest
                and path not in before_bytes
                and not before_kind.startswith("symlink:")
                and not current.is_symlink()):
            raise ValueError(
                f"existing manifest entry {path!r} is missing pre-edit bytes"
            )

    diff_parts: list[str] = []
    syntax_valid = True
    for path in changed:
        current = root / Path(path)
        if path.endswith(".py"):
            if current.is_symlink() or not current.is_file():
                syntax_valid = False
            else:
                try:
                    compile(current.read_bytes().decode("utf-8"), path, "exec")
                except (SyntaxError, UnicodeDecodeError):
                    syntax_valid = False

        if path not in allowed or current.is_symlink() or before_manifest.get(path, "").startswith("symlink:"):
            continue
        old = before_bytes.get(path, b"")
        new = current.read_bytes() if current.is_file() else b""
        try:
            old_text = old.decode("utf-8")
            new_text = new.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"allowlisted changed file {path!r} is not valid UTF-8"
            ) from exc
        diff_parts.append("".join(difflib.unified_diff(
            old_text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile=path, tofile=path,
        )))

    diff = "".join(diff_parts)
    target_hash = hashlib.sha256(diff.encode("utf-8")).hexdigest() if diff else None
    return WorkspaceAudit(
        changed,
        tuple(forbidden_paths),
        diff,
        target_hash,
        syntax_valid,
        bool(diff),
    )


def bounded_read_snapshot_sha256(snapshot: Mapping[str, Any]) -> str:
    value = json.loads(json.dumps(snapshot))
    value.pop("snapshot_sha256", None)
    return canonical_sha256(value)


def parse_dsh_session(
    raw: str,
    *,
    require_bounded_read: bool = False,
    expected_contract_sha256: str | None = None,
    expected_case_id: str | None = None,
    expected_spec_prompt_sha256: str | None = None,
    expected_dsh_task_prompt_sha256: str | None = None,
) -> DshTelemetry:
    if not isinstance(raw, str) or "gzip" in raw[:32].lower():
        raise ValueError("session must be raw uncompressed JSONL")
    events = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if not isinstance(event, dict) or not isinstance(event.get("seq"), int):
            raise ValueError("invalid session event")
        events.append(event)
    if not events or [event["seq"] for event in events] != list(range(len(events))):
        raise ValueError("session sequence must be contiguous")
    allowed_types = {
        "session_start", "model_request", "assistant_chunk", "tool_call", "tool_result",
        "turn_end", "session_end", "retry",
    }
    if any(event.get("type") not in allowed_types for event in events):
        raise ValueError("unknown session event schema")
    starts = [event for event in events if event.get("type") == "session_start"]
    if len(starts) != 1 or events[-1].get("type") != "session_end":
        raise ValueError("session must have one start and terminal end")
    if any(event.get("session_id") not in (None, starts[0].get("session_id")) for event in events):
        raise ValueError("multiple session transcripts")
    session_id = starts[0].get("session_id")
    if not isinstance(session_id, str):
        raise ValueError("session_id missing")
    requests = [event for event in events if event.get("type") == "model_request"]
    turns = [event for event in events if event.get("type") == "turn_end"]
    if not turns:
        raise ValueError("missing terminal turn")
    tools = tuple(event.get("tool") for event in events if event.get("type") == "tool_call")
    if any(not isinstance(tool, str) for tool in tools):
        raise ValueError("tool name missing")
    output_values = [event.get("output_tokens") for event in turns if isinstance(event.get("output_tokens"), int)]
    prompt_values = [event.get("prompt_tokens") for event in requests if isinstance(event.get("prompt_tokens"), int)]
    total_values = [event.get("total_tokens") for event in turns if isinstance(event.get("total_tokens"), int)]
    snapshot_events = [
        (index, event, event.get("bounded_read_snapshot"))
        for index, event in enumerate(events)
        if isinstance(event.get("bounded_read_snapshot"), dict)
    ]
    if snapshot_events and len(snapshot_events) != 1:
        raise ValueError("exactly one bounded-read snapshot is permitted")
    if require_bounded_read and len(snapshot_events) != 1:
        raise ValueError("exactly one terminal bounded-read snapshot is required")
    snapshot = snapshot_events[0][2] if snapshot_events else None
    if snapshot is not None:
        tool_result_indices = [index for index, event in enumerate(events) if event.get("type") == "tool_result"]
        if not tool_result_indices or snapshot_events[0][0] != tool_result_indices[-1]:
            raise ValueError("bounded-read snapshot must be the terminal tool result")
        finish_indices = [index for index, event in enumerate(events) if event.get("type") == "tool_call" and event.get("tool") == "finish_edit"]
        if not finish_indices or finish_indices[-1] > snapshot_events[0][0]:
            raise ValueError("bounded-read snapshot must follow finish_edit")
        if snapshot_events[0][1].get("type") != "tool_result":
            raise ValueError("bounded-read snapshot must be a tool result")
        if snapshot.get("schema_version") != 1 or snapshot.get("session_id") != session_id:
            raise ValueError("bounded-read snapshot session mismatch")
        if expected_case_id is not None and snapshot.get("session_id") != expected_case_id:
            raise ValueError("bounded-read snapshot case mismatch")
        if expected_contract_sha256 is not None and snapshot.get("contract_sha256") != expected_contract_sha256:
            raise ValueError("bounded-read snapshot contract mismatch")
        if expected_spec_prompt_sha256 is not None and snapshot.get("spec_prompt_sha256") != expected_spec_prompt_sha256:
            raise ValueError("bounded-read snapshot direct specification prompt mismatch")
        if expected_dsh_task_prompt_sha256 is not None and snapshot.get("dsh_task_prompt_sha256") != expected_dsh_task_prompt_sha256:
            raise ValueError("bounded-read snapshot DSH task prompt mismatch")
        if snapshot.get("snapshot_sha256") != bounded_read_snapshot_sha256(snapshot):
            raise ValueError("bounded-read snapshot hash mismatch")
        counters = snapshot.get("counters")
        required_counters = {"search_matches", "truncated_results", "tool_result_bytes", "assistant_chunks", "read_calls", "read_lines", "read_chars", "edit_count", "finish_count"}
        if not isinstance(counters, dict) or set(counters) != required_counters or counters.get("finish_count") != 1:
            raise ValueError("bounded-read terminal counters are incomplete")
        for name, value in counters.items():
            if name == "assistant_chunks" and value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("bounded-read terminal counter is invalid")
    bounded = [
        event.get("bounded_read")
        for event in events
        if isinstance(event.get("bounded_read"), dict)
    ]
    if snapshot is not None:
        bounded.append(snapshot.get("counters", {}))
    bounded_last = bounded[-1] if bounded else {}
    result_bytes = [
        event.get("tool_result_bytes")
        for event in events
        if isinstance(event.get("tool_result_bytes"), int) and not isinstance(event.get("tool_result_bytes"), bool)
    ]
    def bounded_metric(name: str) -> int | None:
        value = bounded_last.get(name)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    return DshTelemetry(
        session_id=session_id,
        model_requests=len(requests),
        tool_calls=len(tools),
        tool_names=tools,
        prompt_tokens=sum(prompt_values) if prompt_values else None,
        reasoning_tokens=None,
        output_tokens=sum(output_values) if output_values else None,
        total_tokens=sum(total_values) if total_values else (sum(prompt_values + output_values) if prompt_values and output_values else None),
        ttft_ms=tuple(event.get("ttft_ms") if isinstance(event.get("ttft_ms"), (int, float)) else None for event in requests),
        total_latency_ms=None,
        finish_reasons=tuple(event.get("finish_reason") if isinstance(event.get("finish_reason"), str) else None for event in turns),
        retries=sum(1 for event in events if event.get("type") == "retry"),
        provider_request_ids=tuple(event.get("provider_request_id") if isinstance(event.get("provider_request_id"), str) else None for event in requests),
        queue_time_ms=tuple(event.get("queue_time_ms") if isinstance(event.get("queue_time_ms"), (int, float)) else None for event in requests),
        assistant_chunks=(sum(1 for event in events if event.get("type") == "assistant_chunk") or None),
        tool_result_bytes=(bounded_last.get("tool_result_bytes") if isinstance(bounded_last.get("tool_result_bytes"), int) else (sum(result_bytes) if result_bytes else None)),
        read_calls=bounded_metric("read_calls"),
        read_lines=bounded_metric("read_lines"),
        read_chars=bounded_metric("read_chars"),
        edit_count=bounded_metric("edit_count"),
        finish_count=bounded_metric("finish_count"),
        bounded_read_snapshot=snapshot,
    )


def _plan(args: argparse.Namespace) -> None:
    cases = load_dsh_panel(args.panel)
    plans = [build_run_plan(case, args.experiment_id) for case in cases]
    print(json.dumps({"experiment_id": args.experiment_id, "cases": [asdict(plan) for plan in plans]}, ensure_ascii=False, sort_keys=True))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--panel", type=Path, required=True)
    plan.add_argument("--experiment-id", required=True)
    plan.add_argument("--repo", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "plan":
        _plan(args)


if __name__ == "__main__":
    main()
