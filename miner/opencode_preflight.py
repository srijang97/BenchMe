"""Bounded offline preflight for the guarded OpenCode Go pilot.

This module deliberately has no model-run path.  It can build the exact
maintenance/debug Docker invocations used by the runner, execute only the
allowlisted maintenance commands through an injected subprocess seam, and
persist a redacted, append-only attestation.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from types import MappingProxyType
from typing import Any, Callable, Mapping, Sequence

try:  # pragma: no cover - supports package and direct script imports
    from . import opencode_full_pilot as pilot
    from . import opencode_runner
except ImportError:  # pragma: no cover
    import opencode_full_pilot as pilot  # type: ignore
    import opencode_runner  # type: ignore


PROFILE_ORDER = ("none", "source_edit")
PROFILE_CONFIG_DIR = {"none": "config-spec", "source_edit": "config"}
SUPPORTED_COMMANDS = (
    "opencode --version",
    "opencode debug config",
    "opencode debug agent benchme",
    "opencode auth list",
    "opencode models opencode-go",
)
_COMMAND_TUPLES = tuple(tuple(command.split()) for command in SUPPORTED_COMMANDS)
_NATIVE_TOOLS = tuple(sorted(opencode_runner.OPEN_CODE_NATIVE_TOOLS))
_TOOL_NAMES = frozenset(_NATIVE_TOOLS)
_PERMISSION_NAMES = _TOOL_NAMES | {"*", "external_directory"}
_VERSION_RE = re.compile(r"\b(?:OpenCode\s+v?|version\s*[:=]?\s*v?)(\d+\.\d+\.\d+)\b", re.IGNORECASE)
_MODEL_RE = re.compile(r"\b(opencode-go/[A-Za-z0-9._-]+)\b")
_SAFE_VALUE_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,256}$")
_RECORD_NAME = "preflight.json"
_EXPECTED_CASE_CHILDREN = frozenset({"workspace", "config", "data", "cache", "evidence", "benchme-guard.js"})


class PreflightError(RuntimeError):
    """Base class for fail-closed preflight errors."""


class PreflightCommandError(PreflightError):
    """Raised when a command is outside the maintenance/debug allowlist."""


class PreflightParseError(PreflightError):
    """Raised when safe runtime facts cannot be extracted from output."""


class SecretContaminationError(PreflightError):
    """Raised when the injected exact-value scanner finds a credential."""


class AppendOnlyError(PreflightError):
    """Raised when an attempted physical record differs from its first write."""


class PlanAuditError(PreflightError):
    """Raised when the independent plan recount does not match the freeze."""


@dataclass(frozen=True, slots=True)
class PreflightInvocation:
    """One safe maintenance invocation using the runner's Docker contract."""

    command: str
    argv: tuple[str, ...]
    env: Mapping[str, str]
    stdin: bytes
    timeout_seconds: int
    purpose: str = "preflight"


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        + b"\n"
    )


def _coerce_bytes(value: Any) -> bytes:
    if value is None:
        return b""
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    raise PreflightError("subprocess output must be bytes or text")


def _scan(scanner: Any, artifact: str, value: bytes) -> None:
    """Scan before parsing or persisting; scanner failures are fail-closed."""

    if scanner is None or not callable(getattr(scanner, "scan", None)):
        raise TypeError("preflight requires an injected ExactValueScanner")
    try:
        match = scanner.scan(artifact, value)
    except SecretContaminationError:
        raise
    except BaseException as exc:
        raise SecretContaminationError(f"secret scanner failed for {artifact}: {type(exc).__name__}") from exc
    if match is not None:
        raise SecretContaminationError(f"secret contamination in {artifact}")


def _normal_key(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    normalized = re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")
    for prefix in ("debug_", "opencode_"):
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix) :]
    return normalized


def _safe_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value or "\x00" in value or not _SAFE_VALUE_RE.fullmatch(value):
        raise PreflightParseError(f"{field} is not a safe scalar")
    return value


def _put(fields: dict[str, Any], key: str, value: Any) -> None:
    if key in fields and fields[key] != value:
        raise PreflightParseError(f"conflicting preflight field: {key}")
    fields[key] = value


def _first_value(value: Any, names: set[str]) -> Any:
    if isinstance(value, Mapping):
        for key, child in value.items():
            if _normal_key(key) in names:
                return child
        for child in value.values():
            found = _first_value(child, names)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _first_value(child, names)
            if found is not None:
                return found
    return None


def _parse_tools(value: Any) -> dict[str, bool]:
    if isinstance(value, Mapping):
        result = {tool: False for tool in _NATIVE_TOOLS}
        for raw_key, raw_enabled in value.items():
            key = _normal_key(raw_key)
            if key not in _TOOL_NAMES:
                if raw_enabled is True:
                    raise PreflightParseError("unknown enabled tool in debug output")
                continue
            if not isinstance(raw_enabled, bool):
                raise PreflightParseError("tool permission is not boolean")
            result[key] = raw_enabled
        return result
    if isinstance(value, list):
        result = {tool: False for tool in _NATIVE_TOOLS}
        for item in value:
            if not isinstance(item, str) or item not in _TOOL_NAMES:
                raise PreflightParseError("tool inventory contains an unknown tool")
            result[item] = True
        return result
    if isinstance(value, str):
        values = [item.strip() for item in value.split(",") if item.strip()]
        return _parse_tools(values)
    raise PreflightParseError("tool inventory is malformed")


def _parse_agent_tools(value: Any) -> list[str]:
    if not isinstance(value, Mapping) or any(not isinstance(enabled, bool) for enabled in value.values()):
        raise PreflightParseError("OpenCode agent tool inventory is malformed")
    enabled = sorted(_normal_key(name) for name, allowed in value.items() if allowed)
    allowed_visible = set(_NATIVE_TOOLS) | {"write"}
    if any(name not in allowed_visible for name in enabled):
        raise PreflightParseError("OpenCode agent exposes an unexpected enabled tool")
    return enabled


def _permission_key(value: Any) -> str:
    normalized = _normal_key(value)
    if value == "*" or normalized in {"wildcard", "all"}:
        return "*"
    if normalized in {"external", "external_directory", "external_dir"}:
        return "external_directory"
    return normalized


def _parse_permissions(value: Any) -> dict[str, str]:
    if isinstance(value, Mapping):
        result: dict[str, str] = {}
        for raw_key, raw_action in value.items():
            key = _permission_key(raw_key)
            if key not in _PERMISSION_NAMES:
                if raw_action == "allow":
                    raise PreflightParseError("unknown allowed permission in debug output")
                continue
            if raw_action not in {"allow", "deny"}:
                raise PreflightParseError("permission action is malformed")
            result[key] = raw_action
        return result
    if isinstance(value, str):
        result: dict[str, str] = {}
        for item in re.split(r"\s*,\s*", value.strip()):
            if not item:
                continue
            if ":" in item:
                raw_key, raw_action = item.split(":", 1)
            elif "=" in item:
                raw_key, raw_action = item.split("=", 1)
            else:
                raise PreflightParseError("permission inventory is malformed")
            result[_permission_key(raw_key.strip())] = raw_action.strip()
        return _parse_permissions(result)
    raise PreflightParseError("permission inventory is malformed")


def _text_lines(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in text.splitlines():
        candidate = line.strip()
        if not candidate:
            continue
        if "=" in candidate:
            raw_key, raw_value = candidate.split("=", 1)
        elif ":" in candidate:
            raw_key, raw_value = candidate.split(":", 1)
        else:
            continue
        key = _normal_key(raw_key.strip())
        result[key] = raw_value.strip()
    return result


def _json_root(text: str) -> Mapping[str, Any] | None:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, Mapping) else None


def _extract_common_fields(root: Mapping[str, Any] | None, text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    line_values = _text_lines(text)

    def choose(names: set[str], line_names: set[str] | None = None) -> Any:
        if root is not None:
            value = _first_value(root, names)
            if value is not None:
                return value
        return next((line_values[name] for name in (line_names or names) if name in line_values), None)

    model = choose({"model", "model_id"})
    if model is not None:
        _put(fields, "model", _safe_string(model, "model"))
    provider = choose({"provider", "provider_id", "provider_name"})
    if provider is not None:
        _put(fields, "provider", _safe_string(provider, "provider"))
    agent = choose({"agent", "default_agent", "agent_name"})
    if isinstance(agent, Mapping):
        agent = agent.get("name") or agent.get("id")
    if agent is not None:
        _put(fields, "agent", _safe_string(agent, "agent"))
    plugin = choose({"plugin", "plugins", "guard_plugin"})
    if isinstance(plugin, list):
        plugin = plugin[0] if plugin else None
    if plugin is not None:
        plugin = _safe_string(plugin, "plugin")
        if not plugin.startswith(("file:///plugin/", "/plugin/")):
            raise PreflightParseError("debug plugin path is outside the frozen plugin mount")
        _put(fields, "plugin", plugin)

    tools_value = None
    if root is not None:
        tools_value = _first_value(root, {"tools", "enabled_tools", "tool_inventory"})
    if tools_value is None:
        tools_value = next((line_values[name] for name in ("tools", "enabled_tools", "tool_inventory") if name in line_values), None)
    if tools_value is not None:
        _put(fields, "tools", _parse_tools(tools_value))

    permission_value = None
    if root is not None:
        permission_value = _first_value(root, {"permission", "permissions", "tool_permissions"})
    if permission_value is None:
        permission_value = next(
            (line_values[name] for name in ("permission", "permissions", "tool_permissions") if name in line_values),
            None,
        )
    if permission_value is not None:
        _put(fields, "permissions", _parse_permissions(permission_value))
    if "model" in fields and "provider" not in fields and "/" in fields["model"]:
        _put(fields, "provider", fields["model"].split("/", 1)[0])
    return fields


def _parse_output_fields(command: str, payload: bytes) -> dict[str, Any]:
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PreflightParseError(f"{command} output is not UTF-8") from exc
    root = _json_root(text)
    if command == "opencode auth list":
        return {}
    if command == "opencode --version":
        fields: dict[str, Any] = {}
        version = _first_value(root, {"version", "opencode_version"}) if root is not None else None
        if version is None:
            line_values = _text_lines(text)
            version = line_values.get("version")
        if version is None:
            match = _VERSION_RE.search(text)
            version = match.group(1) if match else None
        if version is None and re.fullmatch(r"\d+\.\d+\.\d+", text.strip()):
            version = text.strip()
        if version is None or not isinstance(version, str) or re.fullmatch(r"\d+\.\d+\.\d+", version) is None:
            raise PreflightParseError("OpenCode version is missing")
        fields["version"] = version
        return fields
    if command == "opencode debug agent benchme":
        if root is None:
            raise PreflightParseError("OpenCode agent debug output is not a JSON object")
        raw_model = root.get("model")
        if not isinstance(raw_model, Mapping):
            raise PreflightParseError("OpenCode agent model identity is malformed")
        provider = raw_model.get("providerID")
        model_id = raw_model.get("modelID")
        if not isinstance(provider, str) or not isinstance(model_id, str):
            raise PreflightParseError("OpenCode agent model identity is incomplete")
        agent = root.get("name")
        steps = root.get("steps")
        if not isinstance(steps, int) or isinstance(steps, bool):
            raise PreflightParseError("OpenCode agent step budget is malformed")
        return {
            "agent": _safe_string(agent, "agent"),
            "agent_tools": _parse_agent_tools(root.get("tools")),
            "model": f"{_safe_string(provider, 'provider')}/{_safe_string(model_id, 'model')}",
            "provider": _safe_string(provider, "provider"),
            "steps": steps,
        }
    fields = _extract_common_fields(root, text)
    if command == "opencode models opencode-go":
        models: list[str] = []
        if root is not None:
            raw_models = _first_value(root, {"models", "model_ids", "inventory"})
            if isinstance(raw_models, list):
                for item in raw_models:
                    if isinstance(item, str):
                        models.append(_safe_string(item, "model inventory"))
                    elif isinstance(item, Mapping):
                        model_id = item.get("id") or item.get("model")
                        if model_id is not None:
                            models.append(_safe_string(model_id, "model inventory"))
            elif isinstance(raw_models, str):
                models = [_safe_string(item.strip(), "model inventory") for item in raw_models.split(",") if item.strip()]
        if not models:
            line_values = _text_lines(text)
            raw_models = line_values.get("models") or line_values.get("model_ids")
            if raw_models:
                models = [_safe_string(item.strip(), "model inventory") for item in raw_models.split(",") if item.strip()]
        if not models:
            match = _MODEL_RE.search(text)
            if match:
                models = [match.group(1).split("/", 1)[1]]
        if not models:
            raise PreflightParseError("OpenCode Go model inventory is missing")
        fields["models"] = models
    return fields


def _expected_permissions(profile: str) -> dict[str, str]:
    result = {"*": "deny", "external_directory": "deny"}
    if profile == "source_edit":
        result.update({tool: "allow" for tool in _NATIVE_TOOLS})
    return result


def _facts(profile: str, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    all_fields: dict[str, Any] = {}
    catalog_models: list[str] = []
    for row in rows:
        fields = row["fields"]
        for key, value in fields.items():
            if key == "models":
                catalog_models.extend(value)
                continue
            if key in all_fields and all_fields[key] != value:
                raise PreflightParseError(f"conflicting command evidence for {key}")
            all_fields[key] = value
    version = all_fields.get("version")
    model = all_fields.get("model")
    provider = all_fields.get("provider")
    agent = all_fields.get("agent")
    if not isinstance(version, str) or version != opencode_runner.OPEN_CODE_VERSION:
        raise PreflightParseError("OpenCode version does not match the frozen runner version")
    if not isinstance(model, str):
        raise PreflightParseError("OpenCode model evidence is missing")
    if "/" not in model and isinstance(provider, str):
        model = f"{provider}/{model}"
    if model != opencode_runner.OPEN_CODE_FULL_MODEL:
        raise PreflightParseError("OpenCode model identity is not frozen")
    if provider != opencode_runner.OPEN_CODE_PROVIDER:
        raise PreflightParseError("OpenCode provider identity is not frozen")
    if agent != "benchme":
        raise PreflightParseError("OpenCode agent identity is not frozen")
    expected_tools = {tool: profile == "source_edit" for tool in _NATIVE_TOOLS}
    expected_agent_tools = sorted(set(_NATIVE_TOOLS) | {"write"}) if profile == "source_edit" else []
    if all_fields.get("agent_tools") != expected_agent_tools:
        raise PreflightParseError("OpenCode agent tool inventory is not exact")
    if all_fields.get("steps") != 32:
        raise PreflightParseError("OpenCode agent step budget is not frozen")
    permissions = all_fields.get("permissions")
    if permissions != _expected_permissions(profile):
        raise PreflightParseError("OpenCode permission inventory is not exact")
    model_id = model.split("/", 1)[1]
    if not any(item in {model_id, model} for item in catalog_models):
        raise PreflightParseError("OpenCode Go model inventory does not contain the frozen model")
    facts: dict[str, Any] = {
        "version": version,
        "provider": provider,
        "model": model,
        "agent": agent,
        "steps": 32,
        "enabled_tools": [tool for tool in _NATIVE_TOOLS if expected_tools[tool]],
        "agent_enabled_tools": expected_agent_tools,
        "visible_but_guard_denied_tools": [tool for tool in expected_agent_tools if tool not in _NATIVE_TOOLS],
        "permissions": dict(sorted(permissions.items())),
    }
    plugin = all_fields.get("plugin")
    if plugin is not None:
        facts["plugin"] = plugin
    return facts


def _command_tokens(command: str | Sequence[str]) -> tuple[str, ...]:
    tokens = tuple(command.split()) if isinstance(command, str) else tuple(command)
    if tokens not in _COMMAND_TUPLES:
        raise PreflightCommandError("command is outside the exact OpenCode preflight allowlist")
    if any(not isinstance(token, str) or not token or "\x00" in token for token in tokens):
        raise PreflightCommandError("command contains an invalid token")
    return tokens


def _validate_attempt_layout(attempt: opencode_runner.OpenCodeAttempt) -> None:
    if attempt.prompt:
        raise PreflightCommandError("preflight commands cannot receive a prompt")
    if not attempt.case_root.is_dir() or {child.name for child in attempt.case_root.iterdir()} != _EXPECTED_CASE_CHILDREN:
        raise PreflightError("preflight case root must have exactly six direct children")
    if not attempt.auth_file.is_file() or attempt.auth_file.is_symlink():
        raise PreflightError("preflight auth file must be an external regular file")
    try:
        attempt.auth_file.resolve().relative_to(attempt.case_root.resolve())
    except ValueError:
        pass
    else:
        raise PreflightError("preflight auth file must remain outside the case root")


def build_debug_invocation(attempt: opencode_runner.OpenCodeAttempt, command: str | Sequence[str]) -> PreflightInvocation:
    """Build one allowlisted invocation using the runner's private prefix."""

    _validate_attempt_layout(attempt)
    tokens = _command_tokens(command)
    prefix, env = opencode_runner._docker_prefix(attempt)  # type: ignore[attr-defined]
    argv = tuple(prefix + [attempt.image, *tokens[1:]])
    return PreflightInvocation(
        command=" ".join(tokens),
        argv=argv,
        env=MappingProxyType(dict(env)),
        stdin=b"",
        timeout_seconds=opencode_runner.OPEN_CODE_TIMEOUT_SECONDS,
    )


def build_preflight_invocations(attempt: opencode_runner.OpenCodeAttempt) -> tuple[PreflightInvocation, ...]:
    return tuple(build_debug_invocation(attempt, command) for command in _COMMAND_TUPLES)


def _repo_root(value: str | Path | None) -> Path:
    return Path(value).resolve() if value is not None else Path(__file__).resolve().parents[1]


def _plan(repo_root: Path, image: str) -> pilot.FullPilotPlan:
    return pilot.build_full_pilot_plan(
        repo_root / "docs" / "miner" / "2026-08-15-pilot-capsules.json",
        repo_root / "docs" / "miner" / "2026-08-19-qwen-paired-alternate-specs.json",
        image=image,
    )


def audit_plan(plan: pilot.FullPilotPlan) -> dict[str, Any]:
    """Recount the frozen plan independently of its declared counters."""

    keys = tuple(plan.logical_keys)
    counts = Counter(key.family for key in keys)
    observed_counts = {
        "spec": counts.get("spec", 0),
        "alternate": counts.get("alternate", 0),
        "semantic": counts.get("semantic", 0),
        "total": len(keys),
    }
    expected_counts = {"spec": 30, "alternate": 36, "semantic": 120, "total": 186}
    if observed_counts != expected_counts or len(set(keys)) != 186:
        raise PlanAuditError("plan recount is not exactly 30/36/120/186 unique keys")
    if dict(plan.counts) != expected_counts:
        raise PlanAuditError("declared plan counts differ from the independent recount")
    if len(plan.callable_identities) != 18:
        raise PlanAuditError("plan does not contain exactly 18 callable identities")
    callable_shas = {identity.capsule_sha for identity in plan.callable_identities}
    alternate_by_capsule: dict[str, set[int]] = {}
    semantic_by_capsule: dict[str, set[int]] = {}
    for key in keys:
        target = alternate_by_capsule if key.family == "alternate" else semantic_by_capsule if key.family == "semantic" else None
        if target is not None:
            target.setdefault(key.capsule_sha, set()).add(key.sample_index)
    if set(alternate_by_capsule) != callable_shas or any(samples != {1, 2} for samples in alternate_by_capsule.values()):
        raise PlanAuditError("alternate plan is not exactly 18 callable identities x2")
    if set(semantic_by_capsule) != {capsule.capsule_sha for capsule in plan.capsules} or any(
        samples != {1, 2, 3, 4} for samples in semantic_by_capsule.values()
    ):
        raise PlanAuditError("semantic plan is not exactly four angles x30 capsules")
    if tuple(plan.semantic_angles) != tuple(pilot.SEMANTIC_ANGLES) or len(plan.semantic_angles) != 4:
        raise PlanAuditError("semantic angles are not frozen")
    expected_jobs = {"spec": 4, "alternate": 4, "semantic": 4}
    if dict(plan.jobs) != expected_jobs or plan.attempts_per_key != 1 or plan.retries != 0:
        raise PlanAuditError("jobs, attempts, or retries are not frozen")
    mapping = plan.to_mapping()
    expected_bases = {"alternate": "parent", "semantic": "gold"}
    if mapping.get("candidate_bases") != expected_bases:
        raise PlanAuditError("candidate bases are not parent/gold")
    expected_profiles = {"spec": "none", "alternate": "source_edit", "semantic": "source_edit"}
    observed_profiles = {family: plan.treatment[family]["tool_profile"] for family in expected_profiles}
    if observed_profiles != expected_profiles:
        raise PlanAuditError("tool profiles are not none/source_edit")
    if tuple(mapping.get("stage_order", ())) != tuple(pilot.STAGE_ORDER):
        raise PlanAuditError("stage order is not frozen")
    return {
        "counts": observed_counts,
        "unique_key_count": len(set(keys)),
        "callable_identities": len(plan.callable_identities),
        "alternate_positions_per_callable": 2,
        "semantic_angles": len(plan.semantic_angles),
        "semantic_rows_per_capsule": 4,
        "jobs": expected_jobs,
        "attempts_per_key": 1,
        "retries": 0,
        "candidate_bases": expected_bases,
        "tool_profiles": observed_profiles,
        "stage_order": list(pilot.STAGE_ORDER),
    }


def _image_provenance(reference: str) -> dict[str, str]:
    marker = "@sha256:"
    if not isinstance(reference, str) or marker not in reference:
        raise PreflightError("image reference must contain an immutable digest")
    digest = reference.rsplit(marker, 1)[1]
    if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise PreflightError("image digest must be lowercase SHA-256")
    return {"id": reference, "reference": reference, "digest": f"sha256:{digest}"}


def _frozen_file_hash(path: Path, label: str, scanner: Any) -> str:
    if path.is_symlink() or not path.is_file():
        raise PreflightError(f"frozen provenance input is not a regular file: {label}")
    content = path.read_bytes()
    _scan(scanner, f"provenance:{label}", content)
    return _sha256(content)


def _provenance(repo_root: Path, plan: pilot.FullPilotPlan, attempt: opencode_runner.OpenCodeAttempt, scanner: Any) -> dict[str, Any]:
    file_paths = {
        "dockerfile": repo_root / "ops" / "opencode" / "Dockerfile",
        "plugin": repo_root / "ops" / "opencode" / "benchme-guard.js",
        "runner": repo_root / "miner" / "opencode_runner.py",
        "coordinator": repo_root / "miner" / "opencode_full_pilot.py",
        "prompts": repo_root / "miner" / "prompts.py",
        "capsule_source": repo_root / "docs" / "miner" / "2026-08-15-pilot-capsules.json",
        "callable_source": repo_root / "docs" / "miner" / "2026-08-19-qwen-paired-alternate-specs.json",
    }
    file_hashes = {name: _frozen_file_hash(path, name, scanner) for name, path in file_paths.items()}
    for profile, config_dir in PROFILE_CONFIG_DIR.items():
        directory = repo_root / "ops" / "opencode" / config_dir
        for name in (".gitignore", "opencode.json"):
            _frozen_file_hash(directory / name, f"config_{profile}:{name}", scanner)
    file_hashes["config_spec"] = plan.input_hashes["config_spec"]
    file_hashes["config_source_edit"] = plan.input_hashes["config_source_edit"]
    file_hashes["schema"] = plan.input_hashes["schema"]
    callable_projection = [row.as_mapping() for row in plan.callable_identities]
    angles = list(plan.semantic_angles)
    plan_payload = plan.to_mapping(include_plan_hash=True)
    _scan(scanner, "provenance:callable_projection", _canonical_json_bytes(callable_projection))
    _scan(scanner, "provenance:angles", _canonical_json_bytes(angles))
    _scan(scanner, "provenance:plan", plan.to_json_bytes())
    _scan(scanner, "provenance:plan_payload", _canonical_json_bytes(plan_payload))
    return {
        "official_image": _image_provenance(opencode_runner.OPEN_CODE_BASE_IMAGE),
        "derived_image": _image_provenance(attempt.image),
        "files": file_hashes,
        "callable_projection": {"count": len(callable_projection), "sha256": _sha256(_canonical_json_bytes(callable_projection))},
        "angles": {"count": len(angles), "values": angles, "sha256": _sha256(_canonical_json_bytes(angles))},
        "plan": {
            "sha256": plan.plan_sha256,
            "row_count": len(plan.logical_keys),
            "payload": plan_payload,
        },
    }


def persist_preflight_record(path: str | Path, record: Mapping[str, Any], *, scanner: Any) -> bytes:
    """Write once; an identical retry is a read/verify, never an overwrite."""

    content = _canonical_json_bytes(dict(record))
    _scan(scanner, "preflight_record", content)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("xb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        return content
    except FileExistsError:
        try:
            existing = target.read_bytes()
        except OSError as exc:
            raise AppendOnlyError("existing preflight record cannot be read") from exc
        if existing != content:
            raise AppendOnlyError("preflight physical ID already has different bytes")
        return existing
    except OSError as exc:
        raise AppendOnlyError("preflight record persistence failed") from exc


def run_preflight(
    attempt: opencode_runner.OpenCodeAttempt,
    *,
    scanner: Any,
    process_runner: Callable[..., Any] | None = None,
    repo_root: str | Path | None = None,
    record_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run the five safe commands and return/persist only redacted evidence."""

    _validate_attempt_layout(attempt)
    root = _repo_root(repo_root)
    plan = _plan(root, attempt.image)
    plan_audit = audit_plan(plan)
    provenance = _provenance(root, plan, attempt, scanner)
    invoke = process_runner or subprocess.run
    rows: list[dict[str, Any]] = []
    for invocation in build_preflight_invocations(attempt):
        try:
            result = invoke(
                list(invocation.argv),
                input=invocation.stdin,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=invocation.timeout_seconds,
                check=False,
                env=os.environ.copy(),
            )
            stdout = _coerce_bytes(getattr(result, "stdout", b""))
            stderr = _coerce_bytes(getattr(result, "stderr", b""))
            returncode = getattr(result, "returncode", None)
        except BaseException as exc:
            stdout = _coerce_bytes(getattr(exc, "stdout", b""))
            stderr = _coerce_bytes(getattr(exc, "stderr", b""))
            _scan(scanner, f"{attempt.tool_profile}:{invocation.command}:stdout", stdout)
            _scan(scanner, f"{attempt.tool_profile}:{invocation.command}:stderr", stderr)
            raise PreflightError(f"preflight subprocess failed for {invocation.command}: {type(exc).__name__}") from exc
        _scan(scanner, f"{attempt.tool_profile}:{invocation.command}:stdout", stdout)
        _scan(scanner, f"{attempt.tool_profile}:{invocation.command}:stderr", stderr)
        if isinstance(returncode, bool) or not isinstance(returncode, int):
            raise PreflightError(f"preflight command has no integer exit code: {invocation.command}")
        fields = _parse_output_fields(invocation.command, stdout)
        rows.append(
            {
                "command": invocation.command,
                "exit_code": returncode,
                "stdout_sha256": _sha256(stdout),
                "stdout_bytes": len(stdout),
                "stderr_sha256": _sha256(stderr),
                "stderr_bytes": len(stderr),
                "fields": fields,
            }
        )
        if returncode != 0:
            raise PreflightError(f"preflight command failed: {invocation.command}")
    facts = _facts(attempt.tool_profile, rows)
    record: dict[str, Any] = {
        "schema_version": 1,
        "physical_id": attempt.logical_key,
        "tool_profile": attempt.tool_profile,
        "attempt_count": 1,
        "retry_count": 0,
        "facts": facts,
        "commands": rows,
        "plan_audit": plan_audit,
        "provenance": provenance,
    }
    if record_path is not None:
        persist_preflight_record(record_path, record, scanner=scanner)
    return record


def _install_frozen_file(source: Path, destination: Path) -> None:
    if source.is_symlink() or not source.is_file():
        raise PreflightError(f"frozen preflight input is not a regular file: {source}")
    content = source.read_bytes()
    if destination.exists() or destination.is_symlink():
        if destination.is_symlink() or not destination.is_file() or destination.read_bytes() != content:
            raise PreflightError(f"preflight physical input differs: {destination}")
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def _prepare_profile_root(
    output_root: Path,
    repo_root: Path,
    auth_file: Path,
    profile: str,
    image: str,
    physical_version: str,
) -> opencode_runner.OpenCodeAttempt:
    if profile not in PROFILE_ORDER:
        raise PreflightError(f"unknown preflight tool profile: {profile}")
    if re.fullmatch(r"v[1-9][0-9]*", physical_version) is None:
        raise PreflightError("preflight physical version must be v followed by a positive integer")
    case_name = f"case-{physical_version}"
    profile_root = output_root / profile
    profile_root.mkdir(parents=True, exist_ok=True)
    allowed_profile_entries = {case_name, _RECORD_NAME}
    actual_profile_entries = {child.name for child in profile_root.iterdir()}
    if not actual_profile_entries <= allowed_profile_entries:
        raise PreflightError(f"preflight profile root contains an unexpected entry: {profile}")
    case_root = profile_root / case_name
    case_root.mkdir(exist_ok=True)
    config = case_root / "config"
    workspace = case_root / "workspace"
    data = case_root / "data"
    cache = case_root / "cache"
    evidence = case_root / "evidence"
    plugin = case_root / "benchme-guard.js"
    for directory in (workspace, config, data, cache, evidence):
        if directory.exists() and (directory.is_symlink() or not directory.is_dir()):
            raise PreflightError(f"preflight case entry is not a regular directory: {directory}")
        directory.mkdir(exist_ok=True)
    config_source = repo_root / "ops" / "opencode" / PROFILE_CONFIG_DIR[profile]
    for name in (".gitignore", "opencode.json"):
        _install_frozen_file(config_source / name, config / name)
    _install_frozen_file(repo_root / "ops" / "opencode" / "benchme-guard.js", plugin)
    if {child.name for child in case_root.iterdir()} != _EXPECTED_CASE_CHILDREN:
        raise PreflightError("preflight case root must have exactly six direct children")
    state = data / "state"
    if state.exists() and (state.is_symlink() or not state.is_dir()):
        raise PreflightError("preflight state mount is not a regular directory")
    state.mkdir(exist_ok=True)
    auth_resolved = auth_file.resolve()
    if auth_file.is_symlink() or not auth_file.is_file():
        raise PreflightError("auth path must be an external regular file")
    try:
        auth_resolved.relative_to(output_root.resolve())
    except ValueError:
        pass
    else:
        raise PreflightError("auth path must remain outside the preflight output root")
    logical_key = f"opencode-preflight:{profile}:{physical_version}"
    return opencode_runner.OpenCodeAttempt(
        logical_key=logical_key,
        prompt=b"",
        case_root=case_root,
        workspace=workspace,
        config=config,
        data=data,
        cache=cache,
        evidence=evidence,
        auth_file=auth_resolved,
        plugin_file=plugin,
        write_allowlist=(),
        image=image,
        title=logical_key,
        agent="benchme",
        tool_profile=profile,
    )


def prepare_preflight_attempts(
    output_root: str | Path,
    *,
    repo_root: str | Path | None = None,
    auth_file: str | Path,
    image: str = pilot.DEFAULT_IMAGE,
    physical_version: str = "v1",
) -> tuple[opencode_runner.OpenCodeAttempt, ...]:
    root = Path(output_root).resolve()
    repo = _repo_root(repo_root)
    auth = Path(auth_file).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return tuple(
        _prepare_profile_root(root, repo, auth, profile, image, physical_version)
        for profile in PROFILE_ORDER
    )


def _summary_payload(plan: pilot.FullPilotPlan) -> dict[str, Any]:
    return {
        "offline": True,
        "experiment_id": plan.experiment_id,
        "plan_sha256": plan.plan_sha256,
        "plan_audit": audit_plan(plan),
        "profiles": {family: plan.treatment[family]["tool_profile"] for family in ("spec", "alternate", "semantic")},
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bounded offline preflight for the guarded OpenCode Go pilot")
    sub = parser.add_subparsers(dest="command", required=True)

    summary_parser = sub.add_parser("summary", help="print the pure offline plan/provenance summary")
    summary_parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    summary_parser.add_argument("--image", default=pilot.DEFAULT_IMAGE)

    debug_parser = sub.add_parser("run-debug", help="run only the five maintenance/debug commands per profile")
    debug_parser.add_argument("--auth-file", "--auth-path", dest="auth_file", required=True)
    debug_parser.add_argument("--output-root", required=True)
    debug_parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    debug_parser.add_argument("--image", default=pilot.DEFAULT_IMAGE)
    debug_parser.add_argument("--physical-version", default="v1")
    args = parser.parse_args(argv)

    repo = _repo_root(args.repo)
    plan = _plan(repo, args.image)
    if args.command == "summary":
        print(json.dumps(_summary_payload(plan), ensure_ascii=False, sort_keys=True, indent=2))
        return 0

    auth_path = Path(args.auth_file).resolve()
    if auth_path.is_symlink() or not auth_path.is_file():
        raise PreflightError("auth path must be an external regular file")
    try:
        auth_values = pilot.auth_string_values(auth_path.read_text(encoding="utf-8"))
    except BaseException as exc:
        raise PreflightError(f"auth path could not provide scanner values: {type(exc).__name__}") from exc
    scanner = opencode_runner.ExactValueScanner(auth_values)
    attempts = prepare_preflight_attempts(
        args.output_root,
        repo_root=repo,
        auth_file=auth_path,
        image=args.image,
        physical_version=args.physical_version,
    )
    profiles: dict[str, Any] = {}
    for attempt in attempts:
        path = Path(args.output_root).resolve() / attempt.tool_profile / _RECORD_NAME
        record = run_preflight(attempt, scanner=scanner, repo_root=repo, record_path=path)
        profiles[attempt.tool_profile] = {
            "facts": record["facts"],
            "record_sha256": _sha256(path.read_bytes()),
        }
    print(json.dumps({"run_debug": True, "plan_sha256": plan.plan_sha256, "profiles": profiles}, sort_keys=True, indent=2))
    return 0


__all__ = [
    "AppendOnlyError",
    "PlanAuditError",
    "PreflightCommandError",
    "PreflightError",
    "PreflightInvocation",
    "PreflightParseError",
    "PROFILE_ORDER",
    "SUPPORTED_COMMANDS",
    "SecretContaminationError",
    "audit_plan",
    "build_debug_invocation",
    "build_preflight_invocations",
    "main",
    "persist_preflight_record",
    "prepare_preflight_attempts",
    "run_preflight",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
