"""Deterministic offline preflight for the frozen OpenCode census treatment.

The preflight has one job: prove that a supplied census plan still binds the
committed schedule and local treatment inputs, then emit a small redacted
freeze packet.  It deliberately does not import or invoke a model runner,
Docker, a provider, authentication, or any network client.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import argparse
import hashlib
import json
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Mapping, Sequence

try:  # pragma: no cover - supports package and direct script imports
    from . import opencode_census as census
    from . import opencode_full_pilot as pilot
    from . import opencode_runner as runner
except ImportError:  # pragma: no cover
    import opencode_census as census  # type: ignore
    import opencode_full_pilot as pilot  # type: ignore
    import opencode_runner as runner  # type: ignore


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEDULE_PATH = PROJECT_ROOT / "docs" / "miner" / "2026-08-26-opencode-go-census-schedule.json"
CAPSULE_SOURCE_PATH = PROJECT_ROOT / "docs" / "miner" / "2026-08-20-census-capsules.json"
PREFLIGHT_LAUNCHER_PATH = PROJECT_ROOT / "ops" / "opencode" / "run_census_preflight.py"
CENSUS_LAUNCHER_PATH = PROJECT_ROOT / "ops" / "opencode" / "run_census.py"
# Backward-compatible module alias; packet fields use the explicit names above.
LAUNCHER_PATH = PREFLIGHT_LAUNCHER_PATH

PACKET_SCHEMA_VERSION = 1
PACKET_TYPE = "opencode-go-census-treatment-freeze"
EXPECTED_COUNTS = MappingProxyType(
    {"spec": 322, "alternate": 264, "semantic": 1266, "total": 1852}
)
EXPECTED_PROVIDER = "opencode-go"
EXPECTED_MODEL = "opencode-go/deepseek-v4-flash"
EXPECTED_VERSION = "1.18.15"
EXPECTED_STEPS = 32
EXPECTED_OUTPUT_TOKEN_CAP = 16_384
EXPECTED_TIMEOUT_SECONDS = 1_800
EXPECTED_JOBS = MappingProxyType({"spec": 4, "alternate": 4, "semantic": 4})
EXPECTED_ATTEMPTS_PER_KEY = 1
EXPECTED_CONTROLLER_RETRIES = 0
EXPECTED_REPAIR_TURNS = 0
EXPECTED_NATIVE_TOOLS = tuple(sorted(runner.OPEN_CODE_NATIVE_TOOLS))
EXPECTED_IMAGE = pilot.DEFAULT_IMAGE
EXPECTED_BASE_IMAGE = runner.OPEN_CODE_BASE_IMAGE

_EXPECTED_CONFIG_TOP_LEVEL_KEYS = frozenset(
    {
        "$schema",
        "model",
        "default_agent",
        "enabled_providers",
        "share",
        "autoupdate",
        "snapshot",
        "subagent_depth",
        "instructions",
        "mcp",
        "lsp",
        "formatter",
        "compaction",
        "experimental",
        "plugin",
        "permission",
        "agent",
    }
)
_EXPECTED_CONFIG_COMMON = {
    "$schema": "https://opencode.ai/config.json",
    "model": EXPECTED_MODEL,
    "default_agent": "benchme",
    "enabled_providers": [EXPECTED_PROVIDER],
    "share": "disabled",
    "autoupdate": False,
    "snapshot": False,
    "subagent_depth": 0,
    "instructions": [],
    "mcp": {},
    "lsp": False,
    "formatter": False,
    "compaction": {"auto": False, "prune": False},
    "experimental": {"batch_tool": False, "continue_loop_on_deny": False},
    "plugin": ["/plugin/benchme-guard.js"],
}
_EXPECTED_CONFIG_PROFILES = {
    "spec": {
        "config_path": "ops/opencode/config-spec",
        "tool_profile": "none",
        "source_context": "prompt-context-with-empty-source-workspace",
        "permissions": {"*": "deny", "external_directory": "deny"},
        "allowed_tools": [],
        "write_allowlist_policy": "none",
    },
    "alternate": {
        "config_path": "ops/opencode/config",
        "tool_profile": "source_edit",
        "source_context": "complete-buggy-parent-source-only",
        "permissions": {
            "*": "deny",
            "edit": "allow",
            "external_directory": "deny",
            "glob": "allow",
            "grep": "allow",
            "read": "allow",
        },
        "allowed_tools": list(EXPECTED_NATIVE_TOOLS),
        "write_allowlist_policy": "exact-existing-source-paths-only",
    },
    "semantic": {
        "config_path": "ops/opencode/config",
        "tool_profile": "source_edit",
        "source_context": "complete-gold-applied-source-only",
        "permissions": {
            "*": "deny",
            "edit": "allow",
            "external_directory": "deny",
            "glob": "allow",
            "grep": "allow",
            "read": "allow",
        },
        "allowed_tools": list(EXPECTED_NATIVE_TOOLS),
        "write_allowlist_policy": "exact-existing-source-paths-only",
    },
}
_AUTH_METADATA_KEYS = frozenset(
    {"mechanism", "source", "kind", "location", "credential_values"}
)
_AUTH_METADATA_PROFILES = {
    "external_file": {
        "source": EXPECTED_PROVIDER,
        "kind": "api",
        "location": "outside_repository",
    },
    "environment": {
        "source": EXPECTED_PROVIDER,
        "kind": "api",
        "location": "environment",
    },
}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PINNED_IMAGE_RE = re.compile(r"@sha256:([0-9a-f]{64})$")
_FORBIDDEN_WORD_RE = re.compile(
    r"(?i)\b(?:unresolved|inferred|placeholder|tbd|todo)\b"
)
_SAFE_SCALAR_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,128}$")

_FROZEN_PLAN_FIELDS = frozenset(
    {
        "schema_version",
        "experiment_id",
        "capsule_source_path",
        "capsule_source_sha256",
        "capsules",
        "callable_source_path",
        "callable_source_sha256",
        "callable_identities",
        "semantic_angles",
        "logical_keys",
        "counts",
        "jobs",
        "attempts_per_key",
        "retries",
        "image",
        "treatment",
        "input_hashes",
        "tripwire_capsules",
        "tripwire_callable_capsules",
        "tripwire_downstream_capsules",
        "barrier",
        "candidate_bases",
        "stage_order",
        "plan_sha256",
    }
)
_PLAN_ANNOTATION_FIELDS = frozenset(
    {
        "dry_run",
        "logical_key_count",
        "model_runs",
        "evidence_mutations",
        "quota_dispatch",
        "adjudication",
        "continuation_policy",
        "resume",
        "stop_on",
        "continue_on",
        "candidate_manifest",
    }
)
_EXPECTED_INPUT_HASH_KEYS = frozenset(
    {
        "planner",
        "runner",
        "guard",
        "prompts",
        "schema",
        "capsule_source",
        "callable_source",
        "config_spec",
        "config_source_edit",
        "plugin",
        "controller",
        "schedule",
        "schedule_file",
        "schedule_contract",
        "dsh_pipeline",
        "regions",
        "validate",
        "validate_response",
        "qwen_spec_context",
        "pipeline_records",
    }
)
_MODULE_PATHS = {
    "planner": "miner/opencode_census.py",
    "controller": "miner/opencode_full_pilot.py",
    "runner": "miner/opencode_runner.py",
    "guard": "miner/opencode_guard.py",
    "prompts": "miner/prompts.py",
    "schedule_contract": "miner/opencode_census_schedule.py",
    "dsh_pipeline": "miner/dsh_pipeline.py",
    "regions": "miner/regions.py",
    "validate": "miner/validate.py",
    "validate_response": "miner/validate_response.py",
    "qwen_spec_context": "miner/qwen_spec_context.py",
    "pipeline_records": "miner/pipeline_records.py",
}
class PreflightError(ValueError):
    """Base class for fail-closed frozen-treatment errors."""


class FrozenPlanError(PreflightError):
    """Raised when plan structure, identity, or binding is not frozen."""


class HashDriftError(PreflightError):
    """Raised when a bound source or treatment hash differs."""


class SecretRedactionError(PreflightError):
    """Raised when auth metadata attempts to carry a credential value."""


class PacketImmutableError(PreflightError):
    """Raised when an existing packet would have to be overwritten."""


def sha256(value: bytes | str) -> str:
    """Return a lowercase SHA-256 digest for bytes or UTF-8 text."""

    payload = value.encode("utf-8") if isinstance(value, str) else value
    if not isinstance(payload, bytes):
        raise TypeError("sha256 input must be bytes or text")
    return hashlib.sha256(payload).hexdigest()


def canonical_json_bytes(value: Any, *, trailing_newline: bool = True) -> bytes:
    """Serialize JSON with the repository's stable UTF-8 ordering."""

    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return encoded + (b"\n" if trailing_newline else b"")


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PreflightError(f"{label} is not valid UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise PreflightError(f"{label} must be a JSON object")
    return value


def _digest_file(path: Path, label: str) -> str:
    if path.is_symlink() or not path.is_file():
        raise PreflightError(f"{label} is not a regular file")
    try:
        return sha256(path.read_bytes())
    except OSError as exc:
        raise PreflightError(f"{label} cannot be read") from exc


def _repo_path(repo_root: Path, relative: str, label: str) -> Path:
    path = repo_root / Path(relative)
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError as exc:
        raise PreflightError(f"{label} is missing") from exc
    try:
        resolved.relative_to(repo_root.resolve(strict=True))
    except ValueError as exc:
        raise PreflightError(f"{label} escapes the repository") from exc
    return resolved


def _safe_scalar(value: Any, field: str) -> str:
    if not isinstance(value, str) or _SAFE_SCALAR_RE.fullmatch(value) is None:
        raise SecretRedactionError(f"{field} is not safe auth metadata")
    if _FORBIDDEN_WORD_RE.search(value):
        raise SecretRedactionError(f"{field} contains a forbidden marker")
    return value


def _reject_forbidden_markers(value: Any, field: str = "plan") -> None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            key_text = str(key)
            if _FORBIDDEN_WORD_RE.search(key_text):
                raise FrozenPlanError(f"{field} contains a forbidden field marker")
            _reject_forbidden_markers(child, f"{field}.{key_text}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _reject_forbidden_markers(child, f"{field}[{index}]")
    elif isinstance(value, str) and _FORBIDDEN_WORD_RE.search(value):
        raise FrozenPlanError(f"{field} contains a forbidden marker")


def _plan_input_mapping(plan: Any) -> dict[str, Any]:
    if isinstance(plan, pilot.FullPilotPlan):
        payload = plan.to_mapping(include_plan_hash=True)
    elif isinstance(plan, Mapping):
        payload = deepcopy(dict(plan))
    else:
        path = Path(plan)
        payload = _read_json(path, "frozen plan")

    if not isinstance(payload, dict):
        raise FrozenPlanError("frozen plan must be a JSON object")
    unknown = set(payload) - _FROZEN_PLAN_FIELDS - _PLAN_ANNOTATION_FIELDS
    if unknown:
        raise FrozenPlanError(f"frozen plan has unknown fields: {sorted(unknown)}")
    missing = _FROZEN_PLAN_FIELDS - set(payload)
    if missing:
        raise FrozenPlanError(f"frozen plan is missing fields: {sorted(missing)}")
    return {field: payload[field] for field in _FROZEN_PLAN_FIELDS}


def load_frozen_plan(plan: str | Path | Mapping[str, Any] | pilot.FullPilotPlan) -> dict[str, Any]:
    """Load a plan while discarding only known dry-run presentation fields."""

    return _plan_input_mapping(plan)


def _identity_token(value: Any) -> str:
    try:
        return canonical_json_bytes(value, trailing_newline=False).decode("utf-8")
    except (TypeError, ValueError) as exc:
        raise FrozenPlanError("logical identity is not canonical JSON") from exc


def _validate_identity_sequence(
    observed: Any,
    expected: Sequence[Mapping[str, Any]],
) -> None:
    if not isinstance(observed, list):
        raise FrozenPlanError("logical identity list is missing")
    observed_tokens = [_identity_token(value) for value in observed]
    expected_tokens = [_identity_token(value) for value in expected]
    if len(observed_tokens) != len(set(observed_tokens)):
        raise FrozenPlanError("logical identity list contains a duplicate")
    if len(observed_tokens) != len(expected_tokens):
        raise FrozenPlanError("logical identity list has missing or extra identities")
    if set(observed_tokens) != set(expected_tokens):
        raise FrozenPlanError("logical identity list contains an unknown identity")
    if observed_tokens != expected_tokens:
        raise FrozenPlanError("logical identity list is reordered")


def _validate_plan_sha(payload: Mapping[str, Any]) -> None:
    claimed = payload.get("plan_sha256")
    if not isinstance(claimed, str) or _SHA256_RE.fullmatch(claimed) is None:
        raise FrozenPlanError("frozen plan hash is missing or malformed")
    unsigned = dict(payload)
    unsigned.pop("plan_sha256", None)
    actual = sha256(canonical_json_bytes(unsigned, trailing_newline=False))
    if actual != claimed:
        raise FrozenPlanError("frozen plan self-hash does not match its canonical contents")


def _validate_counts(payload: Mapping[str, Any]) -> None:
    if payload.get("counts") != dict(EXPECTED_COUNTS):
        raise FrozenPlanError("frozen plan counts are not exactly 322/264/1266/1852")
    logical_keys = payload.get("logical_keys")
    if not isinstance(logical_keys, list) or len(logical_keys) != EXPECTED_COUNTS["total"]:
        raise FrozenPlanError("frozen plan logical-key count is not exactly 1852")
    if payload.get("jobs") != dict(EXPECTED_JOBS):
        raise FrozenPlanError("frozen plan jobs are not exactly four per family")
    if payload.get("attempts_per_key") != EXPECTED_ATTEMPTS_PER_KEY:
        raise FrozenPlanError("frozen plan attempts-per-key value is not frozen")
    if payload.get("retries") != EXPECTED_CONTROLLER_RETRIES:
        raise FrozenPlanError("frozen plan controller retry value is not frozen")


def _validate_plan_hashes(
    observed: Mapping[str, Any],
    expected: Mapping[str, Any],
) -> None:
    observed_hashes = observed.get("input_hashes")
    expected_hashes = expected.get("input_hashes")
    if not isinstance(observed_hashes, Mapping):
        raise HashDriftError("frozen plan input hashes are missing")
    missing = _EXPECTED_INPUT_HASH_KEYS - set(observed_hashes)
    if missing:
        raise HashDriftError(f"frozen plan is missing hashes: {sorted(missing)}")
    if set(observed_hashes) != _EXPECTED_INPUT_HASH_KEYS:
        raise HashDriftError("frozen plan input hash set is not exact")
    if observed_hashes != expected_hashes:
        raise HashDriftError("frozen plan input hash drift detected")
    for field in ("capsule_source_sha256", "callable_source_sha256"):
        if observed.get(field) != expected.get(field):
            raise HashDriftError(f"frozen plan {field} drift detected")


def _canonical_repo_root(repo_root: str | Path) -> Path:
    root = Path(repo_root)
    try:
        resolved = root.resolve(strict=True)
    except FileNotFoundError as exc:
        raise PreflightError("repository root is missing") from exc
    if not resolved.is_dir():
        raise PreflightError("repository root is not a directory")
    return resolved


def _canonical_input_path(root: Path, path: str | Path, expected_relative: str, label: str) -> Path:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        resolved = candidate.resolve(strict=True)
        expected = (root / expected_relative).resolve(strict=True)
    except FileNotFoundError as exc:
        raise PreflightError(f"{label} is missing") from exc
    if resolved != expected:
        raise PreflightError(f"{label} must use the committed repository path")
    return resolved


def _validate_external_auth_file(
    repo_root: Path,
    auth_file: str | Path | None,
) -> Path | None:
    """Validate an external auth path using metadata only; never open it."""

    if auth_file is None:
        return None
    try:
        candidate = Path(auth_file)
    except (TypeError, ValueError) as exc:
        raise SecretRedactionError("auth file path is malformed") from exc
    if not candidate.is_absolute():
        candidate = repo_root / candidate
    if "\x00" in str(candidate):
        raise SecretRedactionError("auth file path is malformed")
    if candidate.is_symlink():
        raise PreflightError("auth file must be an external regular file")
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise PreflightError("auth file must be an external regular file") from exc
    if not resolved.is_file() or resolved.is_symlink():
        raise PreflightError("auth file must be an external regular file")
    try:
        resolved.relative_to(repo_root)
    except ValueError:
        return resolved
    raise PreflightError("auth file must remain outside the repository")


def _expected_plan(
    root: Path,
    schedule_path: Path,
    capsules_path: Path,
) -> dict[str, Any]:
    del root  # the census planner binds paths to this checkout by construction
    try:
        plan = census.build_census_plan(schedule_path, capsules_path)
    except (OSError, ValueError, TypeError) as exc:
        raise PreflightError("committed census inputs cannot produce the frozen plan") from exc
    return plan.to_mapping(include_plan_hash=True)


def validate_frozen_plan(
    plan: str | Path | Mapping[str, Any] | pilot.FullPilotPlan,
    *,
    repo_root: str | Path = PROJECT_ROOT,
    project_root: str | Path | None = None,
    schedule_path: str | Path = SCHEDULE_PATH,
    capsules_path: str | Path = CAPSULE_SOURCE_PATH,
) -> dict[str, Any]:
    """Validate plan identity, counts, self-hash, and current frozen bindings."""

    if project_root is not None:
        repo_root = project_root
    root = _canonical_repo_root(repo_root)
    schedule = _canonical_input_path(
        root,
        schedule_path,
        "docs/miner/2026-08-26-opencode-go-census-schedule.json",
        "census schedule",
    )
    capsules = _canonical_input_path(
        root,
        capsules_path,
        "docs/miner/2026-08-20-census-capsules.json",
        "census capsule source",
    )
    observed = _plan_input_mapping(plan)
    _reject_forbidden_markers(observed)
    _validate_plan_sha(observed)
    _validate_counts(observed)
    expected = _expected_plan(root, schedule, capsules)
    _validate_identity_sequence(observed["logical_keys"], expected["logical_keys"])
    _validate_plan_hashes(observed, expected)
    if observed != expected:
        raise FrozenPlanError("frozen plan treatment or source binding differs")
    return observed


def _pinned_digest(reference: Any, field: str) -> str:
    if not isinstance(reference, str):
        raise HashDriftError(f"{field} image reference is malformed")
    match = _PINNED_IMAGE_RE.search(reference)
    if match is None:
        raise HashDriftError(f"{field} image is not pinned by SHA-256")
    return match.group(1)


def _schema_hash() -> str:
    return sha256(
        pilot._canonical_json(pilot.validate_response.json_schema_for("spec"))
    )


def _validate_runner_contract() -> None:
    if (
        runner.OPEN_CODE_PROVIDER != EXPECTED_PROVIDER
        or runner.OPEN_CODE_FULL_MODEL != EXPECTED_MODEL
        or runner.OPEN_CODE_VERSION != EXPECTED_VERSION
        or runner.OPEN_CODE_OUTPUT_TOKEN_CAP != EXPECTED_OUTPUT_TOKEN_CAP
        or runner.OPEN_CODE_TIMEOUT_SECONDS != EXPECTED_TIMEOUT_SECONDS
        or tuple(sorted(runner.OPEN_CODE_NATIVE_TOOLS)) != EXPECTED_NATIVE_TOOLS
        or runner.OPEN_CODE_BASE_IMAGE != EXPECTED_BASE_IMAGE
    ):
        raise FrozenPlanError("runner runtime contract is not the frozen treatment")


def _verify_bound_hashes(
    root: Path,
    plan: Mapping[str, Any],
    schedule_path: Path,
    capsules_path: Path,
) -> tuple[dict[str, str], Any]:
    _validate_runner_contract()
    try:
        loaded_schedule = census.load_schedule(schedule_path)
    except (OSError, ValueError, TypeError) as exc:
        raise HashDriftError("frozen schedule cannot be independently loaded") from exc

    expected_hashes = plan["input_hashes"]
    if not isinstance(expected_hashes, Mapping):
        raise HashDriftError("frozen plan input hashes are malformed")
    actual: dict[str, str] = {}
    actual["schedule"] = loaded_schedule.schedule_sha256
    actual["schedule_file"] = _digest_file(schedule_path, "census schedule")
    actual["capsule_source"] = _digest_file(capsules_path, "census capsule source")
    actual["callable_source"] = loaded_schedule.claude_manifest_sha256
    actual["schema"] = _schema_hash()

    module_paths = {
        key: _repo_path(root, relative, key)
        for key, relative in _MODULE_PATHS.items()
    }
    for key, path in module_paths.items():
        actual[key] = _digest_file(path, key)

    config_spec = _repo_path(root, "ops/opencode/config-spec", "specification config")
    config_source = _repo_path(root, "ops/opencode/config", "source-edit config")
    if not config_spec.is_dir() or not config_source.is_dir():
        raise HashDriftError("frozen config input is not a directory")
    actual["config_spec"] = pilot._config_hash(config_spec)
    actual["config_source_edit"] = pilot._config_hash(config_source)
    actual["plugin"] = _digest_file(
        _repo_path(root, "ops/opencode/benchme-guard.js", "guard plugin"),
        "guard plugin",
    )

    for key in _EXPECTED_INPUT_HASH_KEYS:
        if actual.get(key) != expected_hashes.get(key):
            raise HashDriftError(f"bound treatment hash drift detected for {key}")

    image = plan.get("image")
    if image != EXPECTED_IMAGE:
        raise HashDriftError("treatment image reference is not the frozen image")
    if plan.get("experiment_id") != census.schedule_contract.EXPERIMENT_ID:
        raise FrozenPlanError("experiment identity is not frozen")
    actual["image"] = _pinned_digest(image, "treatment")
    actual["base_image"] = _pinned_digest(EXPECTED_BASE_IMAGE, "runtime base")
    actual["preflight"] = _digest_file(Path(__file__), "preflight module")
    actual["preflight_launcher"] = _digest_file(
        _repo_path(root, "ops/opencode/run_census_preflight.py", "preflight launcher"),
        "preflight launcher",
    )
    actual["census_launcher"] = _digest_file(
        _repo_path(root, "ops/opencode/run_census.py", "census launcher"),
        "census launcher",
    )
    return actual, loaded_schedule


def _config_file_hashes(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    try:
        entries = sorted(path.iterdir(), key=lambda item: item.name)
    except OSError as exc:
        raise HashDriftError("frozen config directory cannot be read") from exc
    for entry in entries:
        if entry.is_symlink() or not entry.is_file():
            continue
        result[entry.name] = _digest_file(entry, f"config file {entry.name}")
    return result


def _permissions(config: Mapping[str, Any], label: str) -> dict[str, str]:
    value = config.get("permission")
    if not isinstance(value, Mapping) or any(
        not isinstance(key, str) or not isinstance(action, str)
        for key, action in value.items()
    ):
        raise FrozenPlanError(f"{label} permissions are malformed")
    return dict(sorted((str(key), str(action)) for key, action in value.items()))


def _validate_exact_json_value(
    observed: Any,
    expected: Any,
    field: str,
) -> None:
    """Compare JSON semantics, including scalar types, without normalization."""

    if type(observed) is not type(expected):
        raise FrozenPlanError(f"{field} config semantic value is not frozen")
    if isinstance(expected, Mapping):
        if set(observed) != set(expected):
            raise FrozenPlanError(f"{field} config key set is not frozen")
        for key, expected_child in expected.items():
            _validate_exact_json_value(observed[key], expected_child, f"{field}.{key}")
        return
    if isinstance(expected, list):
        if len(observed) != len(expected):
            raise FrozenPlanError(f"{field} config list length is not frozen")
        for index, expected_child in enumerate(expected):
            _validate_exact_json_value(observed[index], expected_child, f"{field}[{index}]")
        return
    if observed != expected:
        raise FrozenPlanError(f"{field} config value is not frozen")


def _expected_config(profile: Mapping[str, Any]) -> dict[str, Any]:
    permissions = dict(profile["permissions"])
    expected = deepcopy(_EXPECTED_CONFIG_COMMON)
    expected["permission"] = permissions
    expected["agent"] = {
        "benchme": {
            "description": "BenchMe source-only guarded mutation operator",
            "mode": "primary",
            "model": EXPECTED_MODEL,
            "steps": EXPECTED_STEPS,
            "permission": permissions,
        }
    }
    return expected


def _validate_config_semantics(
    config: Mapping[str, Any],
    profile: Mapping[str, Any],
    label: str,
) -> None:
    if set(config) != _EXPECTED_CONFIG_TOP_LEVEL_KEYS:
        raise FrozenPlanError(f"{label} top-level key set is not frozen")
    _validate_exact_json_value(config, _expected_config(profile), label)


def _tool_permissions(
    root: Path,
    plan: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for family, expectation in _EXPECTED_CONFIG_PROFILES.items():
        descriptor = plan["treatment"].get(family)
        if not isinstance(descriptor, Mapping):
            raise FrozenPlanError(f"{family} treatment descriptor is missing")
        if descriptor.get("tool_profile") != expectation["tool_profile"]:
            raise FrozenPlanError(f"{family} tool profile is not frozen")
        if descriptor.get("source_context") != expectation["source_context"]:
            raise FrozenPlanError(f"{family} source context is not frozen")
        if family == "spec":
            if descriptor.get("write_allowlist") != [] or "write_allowlist_policy" in descriptor:
                raise FrozenPlanError("spec write profile is not frozen")
            if descriptor.get("schema_sha256") != plan["input_hashes"].get("schema"):
                raise HashDriftError("spec schema binding is not exact")
        elif descriptor.get("write_allowlist_policy") != expectation["write_allowlist_policy"]:
            raise FrozenPlanError(f"{family} write profile is not frozen")

        config_path = str(expectation["config_path"])
        if descriptor.get("config_path") != config_path:
            raise FrozenPlanError(f"{family} config path is not frozen")
        config_dir = _repo_path(root, config_path, f"{family} config")
        config_json = _read_json(config_dir / "opencode.json", f"{family} config")
        _validate_config_semantics(
            config_json,
            expectation,
            f"{family} config",
        )
        permissions = _permissions(config_json, f"{family} config")
        agent = config_json.get("agent")
        if not isinstance(agent, Mapping) or not isinstance(agent.get("benchme"), Mapping):
            raise FrozenPlanError(f"{family} benchme agent config is missing")
        agent_permissions = _permissions(agent["benchme"], f"{family} agent")
        expected_permissions = dict(expectation["permissions"])
        if permissions != expected_permissions or agent_permissions != expected_permissions:
            raise FrozenPlanError(f"{family} tool permissions are not exact")
        allowed_tools = [
            tool for tool in EXPECTED_NATIVE_TOOLS if permissions.get(tool) == "allow"
        ]
        if allowed_tools != expectation["allowed_tools"]:
            raise FrozenPlanError(f"{family} allowed tools are not exact")
        config_hash_key = "config_spec" if family == "spec" else "config_source_edit"
        if descriptor.get("config_sha256") != plan["input_hashes"].get(config_hash_key):
            raise HashDriftError(f"{family} config hash binding is not exact")
        result[family] = {
            "profile": descriptor.get("tool_profile"),
            "config_path": config_path,
            "config_sha256": descriptor["config_sha256"],
            "native_tools": list(EXPECTED_NATIVE_TOOLS),
            "allowed_tools": allowed_tools,
            "permissions": permissions,
            "agent_permissions": agent_permissions,
            "write_allowlist_policy": expectation["write_allowlist_policy"],
        }
    return result


def _auth_payload(
    auth_metadata: Mapping[str, Any] | str | None,
    *,
    has_external_file: bool = False,
) -> dict[str, Any]:
    if auth_metadata is None:
        mechanism = "external_file"
        metadata: Mapping[str, Any] = {}
    elif isinstance(auth_metadata, str):
        mechanism = auth_metadata
        metadata = {}
    elif isinstance(auth_metadata, Mapping):
        metadata = auth_metadata
        mechanism = metadata.get("mechanism")
    else:
        raise SecretRedactionError("auth metadata must identify a mechanism")

    if mechanism is None:
        mechanism = "external_file"
    if not isinstance(mechanism, str) or mechanism not in _AUTH_METADATA_PROFILES:
        raise SecretRedactionError("auth mechanism is not allowlisted")
    if has_external_file and mechanism != "external_file":
        raise SecretRedactionError("external auth file requires the external_file mechanism")

    for raw_key, value in metadata.items():
        if not isinstance(raw_key, str) or raw_key not in _AUTH_METADATA_KEYS:
            raise SecretRedactionError("auth metadata contains an unallowlisted field")
        key = raw_key
        if key == "credential_values":
            if value is not None:
                raise SecretRedactionError("auth credential values are not accepted")
        elif key == "mechanism":
            if value != mechanism:
                raise SecretRedactionError("auth mechanism metadata is not exact")
        elif value != _AUTH_METADATA_PROFILES[mechanism][key]:
            raise SecretRedactionError(f"auth {key} metadata is not allowlisted")

    return {
        "mechanism": mechanism,
        **_AUTH_METADATA_PROFILES[mechanism],
        "credential_values": None,
    }


@dataclass(frozen=True, slots=True)
class TreatmentFreezePacket:
    """Immutable canonical packet with a self-hash over its unsigned payload."""

    _unsigned_bytes: bytes
    _signed_bytes: bytes
    packet_sha256: str

    def to_mapping(self, *, include_packet_hash: bool = False) -> dict[str, Any]:
        encoded = self._signed_bytes if include_packet_hash else self._unsigned_bytes
        value = json.loads(encoded.decode("utf-8"))
        if not isinstance(value, dict):
            raise PreflightError("freeze packet serialization is malformed")
        return value

    @property
    def payload(self) -> Mapping[str, Any]:
        return MappingProxyType(self.to_mapping(include_packet_hash=True))

    def to_json_bytes(self) -> bytes:
        return self._signed_bytes


FreezePacket = TreatmentFreezePacket
PreflightPacket = TreatmentFreezePacket


def _packet_from_payload(payload: Mapping[str, Any]) -> TreatmentFreezePacket:
    unsigned = deepcopy(dict(payload))
    unsigned.pop("packet_sha256", None)
    unsigned_bytes = canonical_json_bytes(unsigned)
    packet_hash = sha256(unsigned_bytes)
    signed = dict(unsigned)
    signed["packet_sha256"] = packet_hash
    signed_bytes = canonical_json_bytes(signed)
    return TreatmentFreezePacket(unsigned_bytes, signed_bytes, packet_hash)


def build_treatment_freeze_packet(
    plan: str | Path | Mapping[str, Any] | pilot.FullPilotPlan | None = None,
    *,
    repo_root: str | Path = PROJECT_ROOT,
    project_root: str | Path | None = None,
    schedule_path: str | Path = SCHEDULE_PATH,
    capsules_path: str | Path = CAPSULE_SOURCE_PATH,
    auth_file: str | Path | None = None,
    auth_metadata: Mapping[str, Any] | str | None = None,
    auth_mechanism: str | None = None,
) -> TreatmentFreezePacket:
    """Build the redacted packet using only frozen local inputs."""

    if project_root is not None:
        repo_root = project_root
    if auth_mechanism is not None:
        if auth_metadata is not None:
            raise PreflightError("auth mechanism and auth metadata were both supplied")
        auth_metadata = {"mechanism": auth_mechanism}
    root = _canonical_repo_root(repo_root)
    validated_auth_file = _validate_external_auth_file(root, auth_file)
    schedule = _canonical_input_path(
        root,
        schedule_path,
        "docs/miner/2026-08-26-opencode-go-census-schedule.json",
        "census schedule",
    )
    capsules = _canonical_input_path(
        root,
        capsules_path,
        "docs/miner/2026-08-20-census-capsules.json",
        "census capsule source",
    )
    if plan is None:
        plan = census.build_census_plan(schedule, capsules)
    frozen_plan = validate_frozen_plan(
        plan,
        repo_root=root,
        schedule_path=schedule,
        capsules_path=capsules,
    )
    bound_hashes, loaded_schedule = _verify_bound_hashes(
        root, frozen_plan, schedule, capsules
    )
    tool_permissions = _tool_permissions(root, frozen_plan)
    image = str(frozen_plan["image"])
    image_digest = bound_hashes["image"]
    base_image = EXPECTED_BASE_IMAGE
    base_image_digest = bound_hashes["base_image"]
    config_entries: dict[str, dict[str, Any]] = {}
    for family, relative in (
        ("spec", "ops/opencode/config-spec"),
        ("source_edit", "ops/opencode/config"),
    ):
        config_path = _repo_path(root, relative, f"{family} config")
        config_key = "config_spec" if family == "spec" else "config_source_edit"
        config_entries[relative] = {
            "sha256": bound_hashes[config_key],
            "files": _config_file_hashes(config_path),
        }
    module_entries = {
        relative: {"sha256": bound_hashes[key]}
        for key, relative in _MODULE_PATHS.items()
    }
    packet_payload: dict[str, Any] = {
        "schema_version": PACKET_SCHEMA_VERSION,
        "packet_type": PACKET_TYPE,
        "experiment_id": frozen_plan["experiment_id"],
        "plan": {
            "schema_version": frozen_plan["schema_version"],
            "sha256": frozen_plan["plan_sha256"],
            "barrier": frozen_plan["barrier"],
            "stage_order": list(frozen_plan["stage_order"]),
        },
        "counts": dict(EXPECTED_COUNTS),
        "identities": {
            "logical_key_count": len(frozen_plan["logical_keys"]),
            "sequence_sha256": sha256(
                canonical_json_bytes(
                    frozen_plan["logical_keys"], trailing_newline=False
                )
            ),
            "order": "frozen schedule family/capsule/sample order",
        },
        "hashes": dict(sorted(bound_hashes.items())),
        "artifacts": {
            "sources": {
                "schedule": {
                    "path": "docs/miner/2026-08-26-opencode-go-census-schedule.json",
                    "file_sha256": bound_hashes["schedule_file"],
                    "schedule_sha256": loaded_schedule.schedule_sha256,
                },
                "census": {
                    "path": frozen_plan["capsule_source_path"],
                    "sha256": bound_hashes["capsule_source"],
                },
                "claude_manifest": {
                    "path": frozen_plan["callable_source_path"],
                    "sha256": bound_hashes["callable_source"],
                },
            },
            "modules": module_entries,
            "configs": config_entries,
            "plugin": {
                "path": "ops/opencode/benchme-guard.js",
                "sha256": bound_hashes["plugin"],
            },
            "launchers": {
                "preflight": {
                    "path": "ops/opencode/run_census_preflight.py",
                    "sha256": bound_hashes["preflight_launcher"],
                },
                "census": {
                    "path": "ops/opencode/run_census.py",
                    "sha256": bound_hashes["census_launcher"],
                },
            },
            "images": {
                "treatment": {
                    "reference": image,
                    "sha256": image_digest,
                },
                "runtime_base": {
                    "reference": base_image,
                    "sha256": base_image_digest,
                },
            },
        },
        "runtime": {
            "provider": EXPECTED_PROVIDER,
            "model": EXPECTED_MODEL,
            "version": EXPECTED_VERSION,
            "provider_revision": None,
            "model_revision": None,
            "max_model_steps": EXPECTED_STEPS,
            "max_response_tokens": EXPECTED_OUTPUT_TOKEN_CAP,
            "wall_timeout_seconds": EXPECTED_TIMEOUT_SECONDS,
            "jobs": dict(EXPECTED_JOBS),
            "attempts_per_key": EXPECTED_ATTEMPTS_PER_KEY,
            "controller_retries": EXPECTED_CONTROLLER_RETRIES,
            "repair_turns": EXPECTED_REPAIR_TURNS,
            "native_tools": list(EXPECTED_NATIVE_TOOLS),
            "sampling_parameters": None,
            "seed": None,
            "request_ids": None,
            "tool_permissions": tool_permissions,
            "candidate_bases": dict(frozen_plan["candidate_bases"]),
            "image": image,
            "base_image": base_image,
        },
        "auth": _auth_payload(
            auth_metadata,
            has_external_file=validated_auth_file is not None,
        ),
        "policies": {
            "accepted_attempts_per_logical_key": 1,
            "controller_retries": 0,
            "survivor_adjudication": "excluded",
            "continuation": "persisted terminal rows win; only untouched logical keys continue",
            "provider_revision": None,
            "sampling": None,
            "seed": None,
            "request_ids": None,
        },
    }
    _reject_forbidden_markers(packet_payload, "freeze packet")
    return _packet_from_payload(packet_payload)


build_freeze_packet = build_treatment_freeze_packet
build_preflight_packet = build_treatment_freeze_packet


def write_freeze_packet(
    path: str | Path,
    packet: TreatmentFreezePacket,
) -> None:
    """Write one packet exclusively, allowing only an identical replay."""

    if not isinstance(packet, TreatmentFreezePacket):
        raise TypeError("packet must be a TreatmentFreezePacket")
    target = Path(path)
    if target.is_symlink():
        raise PacketImmutableError("packet output is a symlink")
    if target.exists():
        if not target.is_file():
            raise PacketImmutableError("packet output is not a regular file")
        try:
            existing = target.read_bytes()
        except OSError as exc:
            raise PacketImmutableError("existing packet cannot be read") from exc
        if existing == packet.to_json_bytes():
            return
        raise PacketImmutableError("existing packet differs; refusing overwrite")
    if not target.parent.is_dir():
        raise PacketImmutableError("packet output parent directory is missing")
    try:
        with target.open("xb") as handle:
            handle.write(packet.to_json_bytes())
            handle.flush()
            import os

            os.fsync(handle.fileno())
    except FileExistsError:
        try:
            existing = target.read_bytes()
        except OSError as exc:
            raise PacketImmutableError("concurrent packet cannot be read") from exc
        if existing != packet.to_json_bytes():
            raise PacketImmutableError("concurrent packet differs; refusing overwrite")


write_packet = write_freeze_packet


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build the offline redacted OpenCode census treatment freeze packet"
    )
    parser.add_argument("--repo", default=str(PROJECT_ROOT))
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--schedule", type=Path, default=SCHEDULE_PATH)
    parser.add_argument("--capsules", type=Path, default=CAPSULE_SOURCE_PATH)
    parser.add_argument("--output", "--packet", dest="output", type=Path, required=True)
    parser.add_argument("--auth-file", type=Path)
    parser.add_argument("--auth-mechanism", default="external_file")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        packet = build_treatment_freeze_packet(
            args.plan,
            repo_root=args.repo,
            schedule_path=args.schedule,
            capsules_path=args.capsules,
            auth_file=args.auth_file,
            auth_mechanism=args.auth_mechanism,
        )
        write_freeze_packet(args.output, packet)
    except (PreflightError, OSError, TypeError) as exc:
        print(
            json.dumps(
                {"status": "rejected", "error": str(exc)},
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 2
    print(
        json.dumps(
            {
                "status": "ok",
                "packet_sha256": packet.packet_sha256,
                "counts": dict(EXPECTED_COUNTS),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


__all__ = [
    "CAPSULE_SOURCE_PATH",
    "CENSUS_LAUNCHER_PATH",
    "EXPECTED_COUNTS",
    "FreezePacket",
    "FrozenPlanError",
    "HashDriftError",
    "PACKET_SCHEMA_VERSION",
    "PACKET_TYPE",
    "PREFLIGHT_LAUNCHER_PATH",
    "PROJECT_ROOT",
    "PreflightError",
    "PreflightPacket",
    "SCHEDULE_PATH",
    "SecretRedactionError",
    "TreatmentFreezePacket",
    "build_freeze_packet",
    "build_preflight_packet",
    "build_treatment_freeze_packet",
    "canonical_json_bytes",
    "load_frozen_plan",
    "main",
    "sha256",
    "validate_frozen_plan",
    "write_freeze_packet",
    "write_packet",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
