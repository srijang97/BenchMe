"""Deterministic planning boundary for the bounded Qwen DeepSeek Harness run."""

from __future__ import annotations

import argparse
from collections import OrderedDict
from dataclasses import asdict, dataclass
import hashlib
import json
import difflib
from pathlib import Path
import subprocess
import tempfile
import os
import stat
import sys
from types import MappingProxyType
from typing import Any

from miner.experiment import validate_experiment_id
from miner.inference import canonical_sha256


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


def parse_dsh_session(raw: str) -> DshTelemetry:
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
    allowed_types = {"session_start", "model_request", "tool_call", "turn_end", "session_end", "retry"}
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
