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
from typing import Any, Mapping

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
BOUNDED_READ_EXPERIMENTS = (
    "qwen38-task5-alternate-bounded-read-spec-input-v1",
    "qwen38-task5-alternate-bounded-read-3case-v1",
)
_BOUNDED_READ_CONTRACT_KEYS = {
    "schema_version", "source_paths", "target_paths", "target_line_counts",
    "changed_region_excerpts",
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
    contract: Mapping[str, Any]
    contract_sha256: str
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
    assistant_chunks: int | None = None
    tool_result_bytes: int | None = None
    read_calls: int | None = None
    read_lines: int | None = None
    read_chars: int | None = None
    edit_count: int | None = None
    finish_count: int | None = None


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


def _bounded_read_path(value: object, field: str) -> str:
    if not isinstance(value, str) or not value or value.startswith("/") or "\\" in value:
        raise ValueError(f"{field} must be a relative POSIX path")
    parts = value.split("/")
    if any(
        not part or part in {".", ".."} or part.lower() in _BOUNDED_READ_FORBIDDEN_COMPONENTS
        or part.startswith(".") for part in parts
    ):
        raise ValueError(f"{field} contains a forbidden path component")
    return value


def build_bounded_read_contract(
    *,
    source_paths: tuple[str, ...] | list[str],
    target_paths: tuple[str, ...] | list[str],
    target_line_counts: Mapping[str, int],
    changed_region_excerpts: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
) -> dict[str, Any]:
    source = [_bounded_read_path(path, "source_paths[]") for path in source_paths]
    targets = [_bounded_read_path(path, "target_paths[]") for path in target_paths]
    if not source or not targets or len(set(source)) != len(source) or len(set(targets)) != len(targets):
        raise ValueError("source and target paths must be nonempty and unique")
    if any(path not in source for path in targets):
        raise ValueError("target_paths must be a subset of source_paths")
    if set(target_line_counts) != set(source):
        raise ValueError("target_line_counts must cover exactly source_paths")
    counts: dict[str, int] = {}
    for path in source:
        value = target_line_counts[path]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"target_line_counts[{path}] must be positive")
        counts[path] = value
    excerpts: list[dict[str, Any]] = []
    for index, raw in enumerate(changed_region_excerpts):
        if set(raw) != {"path", "start_line", "end_line", "text"}:
            raise ValueError(f"changed_region_excerpts[{index}] schema mismatch")
        path = _bounded_read_path(raw["path"], f"changed_region_excerpts[{index}].path")
        start, end = raw["start_line"], raw["end_line"]
        if (
            isinstance(start, bool) or not isinstance(start, int) or start < 1
            or isinstance(end, bool) or not isinstance(end, int) or end < start
            or end - start + 1 > 200
        ):
            raise ValueError(f"changed_region_excerpts[{index}] range is invalid")
        if path not in source or not isinstance(raw["text"], str) or not raw["text"]:
            raise ValueError(f"changed_region_excerpts[{index}] is not source-only")
        excerpts.append({"path": path, "start_line": start, "end_line": end, "text": raw["text"]})
    return {
        "schema_version": 1,
        "source_paths": source,
        "target_paths": targets,
        "target_line_counts": counts,
        "changed_region_excerpts": excerpts,
    }


def render_bounded_read_task(
    subject: str,
    behavior_spec: str,
    contract: Mapping[str, Any],
) -> str:
    if not isinstance(subject, str) or not subject.strip() or not isinstance(behavior_spec, str) or not behavior_spec.strip():
        raise ValueError("subject and behavior_spec must be nonempty")
    if set(contract) != _BOUNDED_READ_CONTRACT_KEYS:
        raise ValueError("bounded-read contract schema mismatch")
    normalized = build_bounded_read_contract(
        source_paths=tuple(contract["source_paths"]),
        target_paths=tuple(contract["target_paths"]),
        target_line_counts=contract["target_line_counts"],
        changed_region_excerpts=tuple(contract["changed_region_excerpts"]),
    )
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
    if normalized["changed_region_excerpts"]:
        for excerpt in normalized["changed_region_excerpts"]:
            lines.extend([
                f"### {excerpt['path']} lines {excerpt['start_line']}-{excerpt['end_line']}",
                excerpt["text"],
            ])
    else:
        lines.append("(none)")
    lines.extend([
        "",
        f"COMMIT SUBJECT: {subject.strip()}",
        "",
        "ACCEPTED NEW-PANEL SPECIFICATION:",
        behavior_spec.strip(),
    ])
    return "\n".join(lines) + "\n"


def build_bounded_read_plan(
    experiment_id: str,
    case_slot: str,
    subject: str,
    behavior_spec: str,
    contract: Mapping[str, Any],
) -> BoundedReadRunPlan:
    validate_experiment_id(experiment_id)
    normalized = build_bounded_read_contract(
        source_paths=tuple(contract["source_paths"]),
        target_paths=tuple(contract["target_paths"]),
        target_line_counts=contract["target_line_counts"],
        changed_region_excerpts=tuple(contract["changed_region_excerpts"]),
    )
    prompt = render_bounded_read_task(subject, behavior_spec, normalized)
    prompt_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    contract_sha = canonical_sha256(normalized)
    return BoundedReadRunPlan(
        experiment_id=experiment_id,
        case_id=f"{experiment_id}:{case_slot}:{prompt_sha}",
        dsh_task_prompt=prompt,
        dsh_task_prompt_sha256=prompt_sha,
        contract=normalized,
        contract_sha256=contract_sha,
        allowed_write_paths=tuple(normalized["target_paths"]),
        wall_timeout_seconds=900,
        max_model_steps=16,
        max_response_tokens=8192,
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
    bounded = [
        event.get("bounded_read")
        for event in events
        if isinstance(event.get("bounded_read"), dict)
    ]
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
