"""Recover one completed specification session whose stdout export was truncated.

This command never invokes ``opencode run``.  It performs one offline export
into a bind-mounted file, validates it against the immutable run stream, and
creates a fresh derivative source root suitable for hash-checked import.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from miner import opencode_full_pilot as pilot  # noqa: E402
from miner import opencode_runner  # noqa: E402
from miner.pipeline_records import LogicalOutcomeKey  # noqa: E402


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"


def _write_new(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(value)
        handle.flush()
        os.fsync(handle.fileno())


def recover(args: argparse.Namespace) -> dict[str, object]:
    source = Path(args.source_root).resolve()
    derivative = Path(args.recovery_root)
    if derivative.is_symlink() or derivative.exists():
        raise RuntimeError("recovery root must be a fresh absent path")
    plan_path = source / "plan.json"
    records_path = source / "records.jsonl"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in records_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    matches = [
        row
        for row in rows
        if row.get("capsule_sha") == args.capsule_sha
        and row.get("family") == "spec"
        and row.get("sample_index") == 1
    ]
    if len(matches) != 1:
        raise RuntimeError("source does not contain exactly one requested specification row")
    source_row = matches[0]
    binding = source_row.get("bindings")
    if not isinstance(binding, dict):
        raise RuntimeError("source row has no binding")
    if not (
        source_row.get("terminal_status") == "apparatus"
        and source_row.get("reason") == "parse_failure"
        and source_row.get("run_returncode") == 0
        and source_row.get("export_returncode") == 0
        and source_row.get("container_cleanup_status") == "not_required"
    ):
        raise RuntimeError("source row is not the exact recoverable export-truncation shape")

    case_root = (source / binding["physical_root"]).resolve()
    case_root.relative_to(source)
    stdout_path = case_root / "raw" / "stdout.jsonl"
    truncated_export_path = case_root / "raw" / "export.json"
    metadata_path = case_root / "metadata.json"
    terminal_path = case_root / "terminal.json"
    stdout = stdout_path.read_bytes()
    truncated_export = truncated_export_path.read_bytes()
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if len(truncated_export) != 65536:
        raise RuntimeError("source export is not the observed exact 65536-byte truncation")
    try:
        json.loads(truncated_export)
    except json.JSONDecodeError:
        pass
    else:
        raise RuntimeError("source export is valid JSON and must not use truncation recovery")
    if not (
        metadata.get("run_returncode") == 0
        and metadata.get("export_returncode") == 0
        and metadata.get("before_tree_sha256") == metadata.get("after_tree_sha256")
    ):
        raise RuntimeError("source metadata does not prove a clean unchanged model run")

    run_trace = opencode_runner._parse_run_events(stdout)
    if run_trace.tools or run_trace.finish_reasons != ("stop",):
        raise RuntimeError("source specification run is not tool-free with a natural stop")
    auth_file = Path(args.auth_file).resolve()
    auth_values = pilot.auth_string_values(auth_file.read_text(encoding="utf-8"))
    scanner = opencode_runner.ExactValueScanner(auth_values)
    attempt = opencode_runner.OpenCodeAttempt(
        logical_key=str(source_row["logical_key"]),
        prompt=b"offline-export-recovery-does-not-run-the-model",
        case_root=case_root,
        workspace=case_root / "workspace",
        config=case_root / "config",
        data=case_root / "data",
        cache=case_root / "cache",
        evidence=case_root / "evidence",
        auth_file=auth_file,
        plugin_file=case_root / "benchme-guard.js",
        write_allowlist=(),
        image=str(binding["image"]),
        title=str(source_row["logical_key"]),
        agent="benchme",
        tool_profile="none",
    )

    derivative.mkdir(parents=True)
    recovery_evidence = derivative / "recovery-evidence"
    recovery_evidence.mkdir()
    invocation = opencode_runner.build_export_invocation(
        attempt, run_trace.session_id, evidence_mount=recovery_evidence
    )
    started = time.monotonic()
    process = subprocess.run(
        list(invocation.argv),
        input=invocation.stdin,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=invocation.timeout_seconds,
        check=False,
        env=os.environ.copy(),
    )
    wall_seconds = time.monotonic() - started
    export_file = recovery_evidence / opencode_runner._EXPORT_FILE_NAME
    if process.returncode != 0 or not export_file.is_file() or export_file.is_symlink():
        raise RuntimeError("offline bind-file export failed")
    if process.stdout.strip():
        raise RuntimeError("offline bind-file export unexpectedly emitted stdout")
    exported = export_file.read_bytes()
    if scanner.scan("recovered_export", exported) is not None or scanner.scan("recovered_stderr", process.stderr) is not None:
        raise RuntimeError("offline export contains credential material")
    parsed = opencode_runner.parse_opencode_result(
        stdout,
        exported,
        expected_identity=opencode_runner.OpenCodeIdentity(
            session_id=run_trace.session_id,
            provider_id=opencode_runner.OPEN_CODE_PROVIDER,
            model_id=opencode_runner.OPEN_CODE_MODEL,
            title=str(source_row["logical_key"]),
            version=opencode_runner.OPEN_CODE_VERSION,
            directory="/workspace",
            agent="benchme",
        ),
    )
    if parsed.tools or parsed.finish_reasons != ("stop",) or any(event.kind == "retry" for event in parsed.internal_events):
        raise RuntimeError("recovered export is not a clean tool-free specification session")

    frozen_plan = pilot.build_full_pilot_plan()
    capsule = next(item for item in frozen_plan.capsules if item.capsule_sha == args.capsule_sha)
    bundle = pilot._default_source_loader(Path(args.repo).resolve())(capsule)
    accepted, reason, leaks = pilot._accepted_spec(parsed.final_text, bundle)
    if accepted is None:
        raise RuntimeError(f"recovered specification is unusable: {reason}")

    derivative_case = derivative / binding["physical_root"]
    derivative_case.mkdir(parents=True)
    for name in ("workspace", "config", "evidence", "raw", "audit"):
        shutil.copytree(case_root / name, derivative_case / name)
    for name in ("benchme-guard.js", "terminal.json", "metadata.json", "hashes.json", "authoritative.patch"):
        shutil.copy2(case_root / name, derivative_case / name)
    (derivative_case / "raw" / "export.json").write_bytes(exported)
    clean_terminal = {
        "terminal": True,
        "terminal_status": "completed",
        "apparatus_status": "clean",
        "structural_status": "no_change",
        "substantive_status": "not_run",
        "hidden_status": "not_run",
        "logical_key": source_row["logical_key"],
        "session_id": parsed.session_id,
        "provider_id": parsed.provider_id,
        "model_id": parsed.model_id,
        "agent": parsed.agent,
        "title": parsed.title,
        "version": parsed.version,
        "directory": parsed.directory,
        "steps": len(parsed.steps),
        "tool_calls": len(parsed.tools),
        "finish_reasons": list(parsed.finish_reasons),
        "tokens": parsed.tokens.as_mapping(),
        "cost": parsed.cost,
        "final_text_sha256": _sha(parsed.final_text.encode("utf-8")),
        "final_text_length": len(parsed.final_text.encode("utf-8")),
        "attempt_count": 1,
        "retry_count": 0,
        "internal_retry_count": 0,
        "request_ids": [],
        "request_id_source": "not_exposed_by_opencode_1.18.15",
        "session_created": parsed.session_created,
        "session_updated": parsed.session_updated,
        "session_latency": parsed.session_latency,
        "assistant_message_times": [timing.as_mapping() for timing in parsed.assistant_timings],
        "controller_run_wall_seconds": metadata.get("controller_run_wall_seconds"),
        "controller_export_wall_seconds": wall_seconds,
        "run_returncode": 0,
        "export_returncode": 0,
        "container_cleanup_status": "not_required",
        "container_cleanup_error_type": None,
        "export_transport": "bind_file_recovery",
    }
    (derivative_case / "terminal.json").write_bytes(_json_bytes(clean_terminal))
    clean_metadata = dict(metadata)
    clean_metadata.update(
        {
            "terminal_status": "completed",
            "export_transport": "bind_file_recovery",
            "controller_export_wall_seconds": wall_seconds,
            "export_recovery_source_sha256": _sha(truncated_export),
            "export_recovery_model_run_repeated": False,
        }
    )
    (derivative_case / "metadata.json").write_bytes(_json_bytes(clean_metadata))
    artifact_hashes = {
        name: {"sha256": _sha(path.read_bytes()), "length": len(path.read_bytes())}
        for name, path in {
            "stdout": derivative_case / "raw" / "stdout.jsonl",
            "stderr": derivative_case / "raw" / "stderr.txt",
            "export": derivative_case / "raw" / "export.json",
            "guard": derivative_case / "evidence" / "guard.jsonl",
            "config_snapshot": derivative_case / "raw" / "config.snapshot.json",
            "patch": derivative_case / "authoritative.patch",
        }.items()
    }
    (derivative_case / "hashes.json").write_bytes(_json_bytes(artifact_hashes))

    clean_row = dict(source_row)
    clean_row.update(clean_terminal)
    clean_row.update(
        {
            **LogicalOutcomeKey.from_mapping(source_row).as_mapping(),
            "plan_sha256": source_row["plan_sha256"],
            "bindings": binding,
            "before_tree_sha256": metadata.get("before_tree_sha256"),
            "after_tree_sha256": metadata.get("after_tree_sha256"),
            "authoritative_patch_sha256": None,
            "authoritative_patch_length": 0,
            "accepted_spec": accepted,
            "spec_text_sha256": pilot.sha256(accepted),
            "spec_validation_reason": reason,
            "spec_leaks": list(leaks),
            "model_run_repeated": False,
            "export_recovery": {
                "source_terminal_sha256": _sha(terminal_path.read_bytes()),
                "source_truncated_export_sha256": _sha(truncated_export),
                "recovered_export_sha256": _sha(exported),
                "recovered_export_bytes": len(exported),
                "export_attempt_count": 1,
                "transport": "bind_file",
                "script_sha256": _sha(Path(__file__).read_bytes()),
            },
        }
    )
    _write_new(derivative / "plan.json", plan_path.read_bytes())
    _write_new(derivative / "records.jsonl", _json_bytes(clean_row))
    recovery_record = {
        "schema_version": 1,
        "record_type": "spec_export_recovery",
        "capsule_sha": args.capsule_sha,
        "session_id": parsed.session_id,
        "source_plan_sha256": plan["plan_sha256"],
        "source_record_sha256": _sha(_json_bytes(source_row)),
        "source_truncated_export_sha256": _sha(truncated_export),
        "recovered_export_sha256": _sha(exported),
        "recovered_export_bytes": len(exported),
        "model_run_repeated": False,
        "passed": True,
    }
    _write_new(derivative / "recovery.json", _json_bytes(recovery_record))
    return recovery_record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", required=True)
    parser.add_argument("--recovery-root", required=True)
    parser.add_argument("--auth-file", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--capsule-sha", required=True)
    result = recover(parser.parse_args())
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
