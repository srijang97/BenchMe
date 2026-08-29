"""One-shot live operator for the frozen Qwen/standard-DSH full pilot.

The module deliberately keeps the model boundary in :mod:`miner.generate` and
the DSH boundary in the committed standard launchers.  Its pure helpers are
tested offline; the ``run`` command is the explicitly authorized live path.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shlex
import socket
import shutil
import subprocess
import time
from typing import Any, Iterable, Mapping, Sequence

from . import generate, qwen, qwen_full_pilot, qwen_pipeline, qwen_runtime_attestation
from .pipeline_records import LogicalOutcomeKey, OutcomeStore


EXPERIMENT_ID = qwen_full_pilot.EXPERIMENT_ID
LOCAL_LIVE_ROOT = qwen_pipeline.ROOT / "out" / "qwen-pipeline-rd" / EXPERIMENT_ID
REMOTE_RUNS_ROOT = PurePosixPath("/opt/benchme/runs")
REMOTE_LIVE_ROOT = REMOTE_RUNS_ROOT / EXPERIMENT_ID
SOURCE_REPO = qwen_full_pilot.REPO if hasattr(qwen_full_pilot, "REPO") else qwen_full_pilot.REPO
DSH_IMAGE = qwen_full_pilot.DSH_IMAGE
DSH_NETWORK = qwen_full_pilot.DSH_NETWORK
DSH_CONTAINER = qwen_runtime_attestation.CONTAINER_NAME
QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
SSH_FORWARD_PORT = 18000


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _write_json_exclusive(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def _write_text_exclusive(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(value)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"{path}:{line_number} is not an object")
        rows.append(value)
    return rows


def _latest_evidence_file(root: Path, pattern: str) -> Path:
    matches = sorted(root.glob(pattern), key=lambda path: path.name)
    if not matches:
        raise FileNotFoundError(f"missing runtime evidence {pattern} under {root}")
    return matches[-1]


def build_attestation_from_evidence(evidence_root: str | Path) -> dict[str, Any]:
    root = Path(evidence_root)
    # scp copies a remote directory beneath an existing destination, so the
    # first live attempt may arrive as ``remote-runtime-evidence/attestation``.
    if not any(root.glob("container-inspect-*.json")) and (root / "attestation").is_dir():
        root = root / "attestation"
    snapshot_candidates = sorted(
        [*root.glob("active-snapshot-manifest.json"), *root.glob("*active-snapshot-manifest*.json"), *root.glob("snapshot-manifest.json")],
        key=lambda path: path.name,
    )
    if not snapshot_candidates:
        raise FileNotFoundError(f"missing snapshot manifest under {root}")
    payload = qwen_runtime_attestation.build_runtime_attestation(
        container_inspect_raw=_latest_evidence_file(root, "container-inspect*.json").read_text(encoding="utf-8"),
        image_inspect_raw=_latest_evidence_file(root, "image-inspect*.json").read_text(encoding="utf-8"),
        snapshot_manifest=json.loads(snapshot_candidates[-1].read_text(encoding="utf-8")),
        version_raw=_latest_evidence_file(root, "version*.json").read_text(encoding="utf-8"),
        models_raw=_latest_evidence_file(root, "models*.json").read_text(encoding="utf-8"),
        attestation_code_sha256=_sha256_bytes(Path(qwen_runtime_attestation.__file__).read_bytes()),
        model_realpath_raw=_latest_evidence_file(root, "model-realpath*.txt").read_text(encoding="utf-8"),
    )
    return qwen_runtime_attestation.validate_attestation_payload(payload)


def preflight_live_qwen_models(base_url: str) -> dict[str, Any]:
    return qwen.preflight_qwen_models(
        base_url,
        model_repository=qwen_runtime_attestation.MODEL_CONTAINER_PATH,
        # This vLLM card omits revision; the scoped runtime attestation binds
        # the exact revision to the immutable snapshot manifest.
        model_revision=None,
        served_model_alias=qwen_runtime_attestation.SERVED_MODEL_ALIAS,
    )


def require_absent_root(path: str | Path) -> Path:
    root = Path(path)
    if root.exists() or root.is_symlink():
        raise FileExistsError(f"refusing existing live root: {root}")
    root.parent.mkdir(parents=True, exist_ok=True)
    if root.parent.is_symlink():
        raise ValueError(f"live root parent must not be a symlink: {root.parent}")
    return root


def choose_local_root(path: str | Path) -> Path:
    """Preserve an empty pre-outcome attempt and choose the next physical root."""

    root = Path(path)
    if not root.exists() and not root.is_symlink():
        return require_absent_root(root)
    if not root.is_dir() or any(root.iterdir()):
        raise FileExistsError(f"refusing existing live root: {root}")
    for index in range(2, 100):
        candidate = root.parent / f"{root.name}-r{index}"
        if not candidate.exists() and not candidate.is_symlink():
            return require_absent_root(candidate)
    raise FileExistsError(f"no fresh versioned live root is available below: {root.parent}")


def select_fresh_callable_specs(
    plan: qwen_full_pilot.FullPilotPlan,
    fresh_source: Any,
) -> tuple[dict[str, str], tuple[str, ...]]:
    """Select only eligible fresh handoff specs for predefined callable IDs."""

    entries = getattr(fresh_source, "entries", None)
    rows = {row.get("sha"): row for row in getattr(fresh_source, "rows", ()) if isinstance(row, Mapping)}
    if not isinstance(entries, Mapping):
        raise TypeError("fresh specification source must expose entries")
    selected: dict[str, str] = {}
    unusable: list[str] = []
    for capsule_sha in plan.callable_capsule_shas:
        row = rows.get(capsule_sha)
        spec = entries.get(capsule_sha)
        if (
            isinstance(spec, str)
            and bool(spec.strip())
            and isinstance(row, Mapping)
            and row.get("eligible") is True
        ):
            selected[capsule_sha] = spec
        else:
            unusable.append(capsule_sha)
    return selected, tuple(unusable)


def partition_tripwire(
    rows: Sequence[Mapping[str, Any]],
    plan: qwen_full_pilot.FullPilotPlan,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    tripwire_capsules = set(plan.tripwire_capsule_shas)
    tripwire_callable = set(plan.tripwire_callable_capsule_shas)
    tripwire: list[dict[str, Any]] = []
    remaining: list[dict[str, Any]] = []
    for raw in rows:
        row = dict(raw)
        family = row.get("family")
        capsule_sha = row.get("capsule_sha")
        selected = (
            family == "alternate" and capsule_sha in tripwire_callable
        ) or (
            family == "semantic" and capsule_sha in tripwire_capsules
        )
        (tripwire if selected else remaining).append(row)
    return tripwire, remaining


def spec_unusable_terminal_rows(
    plan: qwen_full_pilot.FullPilotPlan,
    capsule_shas: Iterable[str],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for capsule_sha in capsule_shas:
        for sample_index in (1, 2):
            key = LogicalOutcomeKey(EXPERIMENT_ID, capsule_sha, "alternate", sample_index)
            rows.append(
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
    return rows


def audit_terminal_accounting(
    plan: qwen_full_pilot.FullPilotPlan,
    rows: Sequence[Mapping[str, Any]],
) -> dict[str, int]:
    expected = set(plan.logical_keys)
    observed: list[LogicalOutcomeKey] = []
    for row in rows:
        if row.get("terminal") is not True:
            raise ValueError("terminal accounting received a non-terminal row")
        observed.append(LogicalOutcomeKey.from_mapping(row))
    if len(observed) != len(set(observed)) or set(observed) != expected:
        raise ValueError("terminal accounting has duplicate or missing logical keys")
    return {"spec": 30, "alternate": 36, "semantic": 120, "total": 186}


def _case_id(key: LogicalOutcomeKey) -> str:
    return ":".join((key.experiment_id, key.capsule_sha, key.family, str(key.sample_index)))


def _key_from_case_id(value: str) -> LogicalOutcomeKey:
    parts = value.split(":")
    if len(parts) != 4:
        raise ValueError(f"malformed case identity: {value}")
    return LogicalOutcomeKey(parts[0], parts[1], parts[2], int(parts[3]))


def _to_remote_path(local_path: str, prepared_root: Path, remote_root: PurePosixPath) -> str:
    local = Path(local_path).resolve()
    relative = local.relative_to(prepared_root.resolve()).as_posix()
    return str(remote_root / "prepared" / PurePosixPath(relative))


def render_remote_manifest(
    local_manifest: str | Path,
    prepared_root: str | Path,
    remote_root: str | PurePosixPath,
    destination: str | Path,
) -> Path:
    prepared = Path(prepared_root)
    remote = PurePosixPath(str(remote_root))
    rows = _read_jsonl(Path(local_manifest))
    converted: list[dict[str, Any]] = []
    for row in rows:
        value = dict(row)
        for field in ("workspace", "prompt_file", "allowlist_file", "reference_patch_file"):
            if value.get(field):
                value[field] = _to_remote_path(value[field], prepared, remote)
        converted.append(value)
    target = Path(destination)
    _write_text_exclusive(target, "".join(json.dumps(row, sort_keys=True) + "\n" for row in converted))
    return target


def _hash_tree(root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        hashes[path.relative_to(root).as_posix()] = _sha256_bytes(path.read_bytes())
    return hashes


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ssh_target(host: str) -> str:
    return host if "@" in host else f"ubuntu@{host}"


def _ssh_command(key: str, host: str, command: str) -> list[str]:
    return [
        "ssh", "-i", key, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
        _ssh_target(host), command,
    ]


def _run_local(argv: Sequence[str], *, env: Mapping[str, str] | None = None, timeout: int | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(argv), capture_output=True, text=True, check=False, env=dict(env) if env else None, timeout=timeout)


def _run_ssh(key: str, host: str, command: str, *, timeout: int | None = None) -> subprocess.CompletedProcess[str]:
    return _run_local(_ssh_command(key, host, command), timeout=timeout)


def _require_remote_ok(result: subprocess.CompletedProcess[str], label: str) -> None:
    if result.returncode != 0:
        detail = " ".join((result.stderr or result.stdout or "").split())[:500]
        raise RuntimeError(f"{label} failed rc={result.returncode}: {detail}")


def _preserve_stale_active_manifest(key: str, host: str, remote_root: str | PurePosixPath) -> None:
    source = "/opt/benchme/qwen-evidence/active-snapshot-manifest.json"
    destination_dir = PurePosixPath(str(remote_root)) / "qwen-evidence"
    destination = destination_dir / "active-snapshot-manifest-preexisting.json"
    command = (
        f"sudo -n install -d -m 0750 {shlex.quote(str(destination_dir))}; "
        f"if sudo -n test -e {shlex.quote(source)}; then sudo -n mv {shlex.quote(source)} {shlex.quote(str(destination))}; fi"
    )
    result = _run_ssh(key, host, command, timeout=30)
    _require_remote_ok(result, "stale active snapshot manifest preservation")


def _wait_for_qwen_health(
    key: str,
    host: str,
    *,
    timeout_seconds: int = 900,
    poll_seconds: int = 5,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    while True:
        result = _run_ssh(
            key,
            host,
            "curl --fail --silent --show-error --max-time 30 http://127.0.0.1:8000/health",
            timeout=45,
        )
        if result.returncode == 0:
            return
        if time.monotonic() >= deadline:
            detail = " ".join((result.stderr or result.stdout or "").split())[:300]
            raise RuntimeError(f"Qwen health did not become ready: {detail}")
        time.sleep(min(poll_seconds, max(0, int(deadline - time.monotonic()))))


def _collect_remote_runtime_evidence(key: str, host: str, remote_root: str | PurePosixPath) -> PurePosixPath:
    destination = PurePosixPath(str(remote_root)) / "attestation"
    command = (
        "set -eu; "
        f"sudo -n install -d -m 0750 {shlex.quote(str(destination))}; "
        f"sudo -n chown ubuntu:ubuntu {shlex.quote(str(destination))}; "
        f"sudo -n docker container inspect --format '{{{{json .}}}}' {shlex.quote(DSH_CONTAINER)} > {shlex.quote(str(destination / 'container-inspect.json'))}; "
        f"sudo -n docker image inspect --format '{{{{json .}}}}' {shlex.quote(qwen_runtime_attestation.IMAGE_DIGEST_REF)} > {shlex.quote(str(destination / 'image-inspect.json'))}; "
        f"curl --fail --silent --show-error --max-time 30 http://127.0.0.1:8000/version > {shlex.quote(str(destination / 'version.json'))}; "
        f"curl --fail --silent --show-error --max-time 30 http://127.0.0.1:8000/v1/models > {shlex.quote(str(destination / 'models.json'))}; "
        f"sudo -n docker exec {shlex.quote(DSH_CONTAINER)} readlink -f /opt/benchme/qwen-snapshot > {shlex.quote(str(destination / 'model-realpath.txt'))}; "
        f"sudo -n cp /opt/benchme/qwen-evidence/active-snapshot-manifest.json {shlex.quote(str(destination / 'snapshot-manifest.json'))}; "
        f"sudo -n chown -R ubuntu:ubuntu {shlex.quote(str(destination))}"
    )
    result = _run_ssh(key, host, command, timeout=120)
    _require_remote_ok(result, "scoped runtime evidence collection")
    return destination


def _remove_nonrunning_qwen_container(key: str, host: str) -> bool:
    inspect = _run_ssh(key, host, f"sudo -n docker inspect --format '{{{{.State.Status}}}}' {shlex.quote(DSH_CONTAINER)}", timeout=30)
    if inspect.returncode != 0 or inspect.stdout.strip() in {"running", "restarting", "paused"}:
        return False
    _run_ssh(key, host, f"sudo -n docker stop --time 30 {shlex.quote(DSH_CONTAINER)}", timeout=60)
    remove = _run_ssh(key, host, f"sudo -n docker rm {shlex.quote(DSH_CONTAINER)}", timeout=60)
    _require_remote_ok(remove, "non-running Qwen container removal")
    return True


def _remote_root_choice(key: str, host: str) -> PurePosixPath:
    exact = str(REMOTE_LIVE_ROOT)
    base = PurePosixPath(exact)
    script = f"ls -1d {base.parent}/{base.name}* 2>/dev/null || true"
    result = _run_ssh(key, host, script, timeout=30)
    _require_remote_ok(result, "remote root absence/version check")
    existing = {PurePosixPath(line.strip()).name for line in result.stdout.splitlines() if line.strip()}
    if base.name not in existing:
        return base
    for index in range(2, 100):
        candidate = f"{base.name}-{index}"
        if candidate not in existing:
            return base.parent / candidate
    raise RuntimeError("no fresh versioned remote root is available below /opt/benchme/runs")


def _inspect_qwen_network_membership(key: str, host: str) -> subprocess.CompletedProcess[str]:
    command = f"sudo -n docker inspect --format '{{{{json .NetworkSettings.Networks}}}}' {shlex.quote(DSH_CONTAINER)}"
    for attempt in range(2):
        result = _run_ssh(key, host, command, timeout=120)
        if result.returncode == 0:
            return result
        detail = " ".join((result.stderr or result.stdout or "").split()).lower()
        if attempt == 1 or "timed out" not in detail:
            return result
        time.sleep(5)
    raise AssertionError("unreachable")


def _remote_network_and_qwen(
    key: str,
    host: str,
    operations: list[dict[str, Any]],
    *,
    remote_root: str | PurePosixPath = REMOTE_LIVE_ROOT,
) -> bool:
    result = _run_ssh(key, host, f"sudo -n docker network inspect {shlex.quote(DSH_NETWORK)} --format '{{{{.Internal}}}}'")
    created = False
    network_preexisting = result.returncode == 0
    if result.returncode != 0:
        create = _run_ssh(key, host, f"sudo -n docker network create --internal {shlex.quote(DSH_NETWORK)}")
        _require_remote_ok(create, "private DSH network creation")
        created = True
        operations.append({"action": "network_create", "returncode": create.returncode})
    else:
        if result.stdout.strip() != "true":
            raise RuntimeError("existing DSH network is not internal")
        operations.append({"action": "network_reused", "returncode": result.returncode})

    _remove_nonrunning_qwen_container(key, host)
    inspect = _run_ssh(key, host, f"sudo -n docker inspect --format '{{{{.State.Status}}}}' {shlex.quote(DSH_CONTAINER)}")
    qwen_running = inspect.returncode == 0 and inspect.stdout.strip() in {"running", "restarting", "paused"}
    if qwen_running:
        operations.append({"action": "qwen_reused_running", "returncode": 0})
    else:
        _preserve_stale_active_manifest(key, host, remote_root)
        operations.append({"action": "preserve_stale_active_manifest", "returncode": 0})
        if inspect.returncode == 0:
            stop = _run_ssh(key, host, f"sudo -n docker stop --time 30 {shlex.quote(DSH_CONTAINER)}")
            remove = _run_ssh(key, host, f"sudo -n docker rm {shlex.quote(DSH_CONTAINER)}")
            _require_remote_ok(stop, "stale Qwen container stop")
            _require_remote_ok(remove, "stale Qwen container removal")
        if network_preexisting:
            containers = _run_ssh(key, host, f"sudo -n docker network inspect {shlex.quote(DSH_NETWORK)} --format '{{{{json .Containers}}}}'")
            if containers.returncode == 0:
                try:
                    attached = json.loads(containers.stdout.strip() or "{}")
                except json.JSONDecodeError as exc:
                    raise RuntimeError("private DSH network container inventory is not JSON") from exc
                if not attached:
                    remove_network = _run_ssh(key, host, f"sudo -n docker network rm {shlex.quote(DSH_NETWORK)}")
                    _require_remote_ok(remove_network, "stale private DSH network removal")
                    create_network = _run_ssh(key, host, f"sudo -n docker network create --internal {shlex.quote(DSH_NETWORK)}")
                    _require_remote_ok(create_network, "private DSH network recreation")
                    created = True
                    operations.append({"action": "network_recreate", "returncode": 0})
        preflight = _run_ssh(key, host, "sudo -n bash /opt/benchme/ops/qwen/preflight_vllm_gh200.sh", timeout=1800)
        _require_remote_ok(preflight, "pinned Qwen preflight")
        operations.append({"action": "qwen_preflight", "returncode": preflight.returncode})
        start = _run_ssh(key, host, "sudo -n bash /opt/benchme/ops/qwen/run_vllm_gh200.sh", timeout=1800)
        _require_remote_ok(start, "pinned Qwen start")
        operations.append({"action": "qwen_start", "returncode": start.returncode})

    membership = _inspect_qwen_network_membership(key, host)
    _require_remote_ok(membership, "Qwen network membership inspection")
    try:
        memberships = json.loads(membership.stdout.strip() or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError("Qwen network membership is not JSON") from exc
    if not isinstance(memberships, Mapping) or DSH_NETWORK not in memberships:
        connect = _run_ssh(key, host, f"sudo -n docker network connect {shlex.quote(DSH_NETWORK)} {shlex.quote(DSH_CONTAINER)}")
        _require_remote_ok(connect, "Qwen private network attachment")
        operations.append({"action": "qwen_network_connect", "returncode": 0})
    return created


def _start_tunnel(key: str, host: str) -> subprocess.Popen[str]:
    process = subprocess.Popen(
        ["ssh", "-i", key, "-N", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-L", f"{SSH_FORWARD_PORT}:127.0.0.1:8000", _ssh_target(host)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 30
    while True:
        if process.poll() is not None:
            stderr = (process.stderr.read() if process.stderr else "").strip()
            raise RuntimeError(f"Qwen SSH tunnel exited before use: {stderr[:500]}")
        try:
            with socket.create_connection(("127.0.0.1", SSH_FORWARD_PORT), timeout=1):
                return process
        except OSError:
            if time.monotonic() >= deadline:
                raise RuntimeError("Qwen SSH tunnel did not open its local listener")
            time.sleep(0.2)


def _stop_services(key: str, host: str, network_created: bool, tunnel: subprocess.Popen[str] | None, operations: list[dict[str, Any]]) -> None:
    if tunnel is not None and tunnel.poll() is None:
        tunnel.terminate()
        try:
            tunnel.wait(timeout=10)
        except subprocess.TimeoutExpired:
            tunnel.kill()
            tunnel.wait(timeout=10)
    operations.append({"action": "ssh_tunnel_stop", "returncode": 0 if tunnel is None or tunnel.poll() is not None else None})
    stop = _run_ssh(key, host, f"sudo -n bash /opt/benchme/ops/qwen/stop_vllm_gh200.sh")
    operations.append({"action": "qwen_stop", "returncode": stop.returncode, "stdout": " ".join(stop.stdout.split())[:300], "stderr": " ".join(stop.stderr.split())[:300]})
    if network_created:
        remove = _run_ssh(key, host, f"sudo -n docker network rm {shlex.quote(DSH_NETWORK)}")
        operations.append({"action": "network_remove", "returncode": remove.returncode, "stdout": " ".join(remove.stdout.split())[:300], "stderr": " ".join(remove.stderr.split())[:300]})
    state = _run_ssh(key, host, f"sudo -n docker inspect --format '{{{{.State.Status}}}}' {shlex.quote(DSH_CONTAINER)}")
    network = _run_ssh(key, host, f"sudo -n docker network inspect {shlex.quote(DSH_NETWORK)} --format '{{{{.Internal}}}}'")
    operations.append({"action": "services_stopped_check", "qwen_present": state.returncode == 0, "network_present": network.returncode == 0, "network_internal": network.stdout.strip() if network.returncode == 0 else None, "vm_terminated": False})


def _copy_to_remote(key: str, host: str, source: Path, destination: PurePosixPath, *, recursive: bool = False) -> None:
    argv = ["scp", "-i", key]
    if recursive:
        argv.append("-r")
    argv.extend([str(source), f"{_ssh_target(host)}:{destination}"])
    result = _run_local(argv, timeout=1800)
    _require_remote_ok(result, f"copy to Lambda: {source.name}")


def _copy_from_remote(key: str, host: str, source: str, destination: Path, *, recursive: bool = False) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    argv = ["scp", "-i", key]
    if recursive:
        argv.append("-r")
    argv.extend([f"{_ssh_target(host)}:{source}", str(destination)])
    result = _run_local(argv, timeout=1800)
    _require_remote_ok(result, f"copy from Lambda: {source}")


def _write_outcome(store: OutcomeStore, key: LogicalOutcomeKey, *, terminal_status: str, apparatus_status: str, structural_status: str, substantive_status: str, hidden_status: str, request_id: Any = None, seed: Any = None, queue_ms: Any = None, **extra: Any) -> Path:
    record = {
        **key.as_mapping(),
        "terminal": True,
        "terminal_status": terminal_status,
        "apparatus_status": apparatus_status,
        "structural_status": structural_status,
        "substantive_status": substantive_status,
        "hidden_status": hidden_status,
        "request_id": request_id,
        "seed": seed,
        "queue_ms": queue_ms,
        "attempt_count": extra.pop("attempt_count", 1),
        "retry_count": extra.pop("retry_count", 0),
        **extra,
    }
    return store.create(record)


def _record_spec_outcomes(store: OutcomeStore, plan: qwen_full_pilot.FullPilotPlan, spec_root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key in plan.logical_keys:
        if key.family != "spec":
            continue
        path = spec_root / f"{key.capsule_sha[:12]}.json"
        row = json.loads(path.read_text(encoding="utf-8"))
        _write_outcome(
            store,
            key,
            terminal_status=str(row.get("terminal_status") or "completed"),
            apparatus_status=str(row.get("apparatus_status") or "apparatus"),
            structural_status=str(row.get("structural_status") or "invalid"),
            substantive_status=str(row.get("substantive_status") or "unmeasured"),
            hidden_status=str(row.get("hidden_status") or "not_applicable"),
            request_id=row.get("request_id"),
            seed=row.get("seed"),
            queue_ms=row.get("queue_ms"),
            attempt_count=row.get("attempt_count", 1),
            retry_count=row.get("retry_count", 0),
            source_record=str(path),
            prompt_tokens=row.get("prompt_tokens"),
            completion_tokens=row.get("completion_tokens"),
            total_tokens=row.get("total_tokens"),
            steps=None,
            latency_ms=row.get("elapsed_ms"),
            finish_reason=row.get("finish_reason"),
        )
        rows.append({**key.as_mapping(), "terminal": True, **row})
    return rows


def _dsh_metrics(case_root: Path) -> dict[str, Any]:
    raw_files = [path for path in (case_root / "evidence" / "raw-sessions").rglob("*") if path.is_file()]
    events: list[dict[str, Any]] = []
    for path in raw_files:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                events.append(value)
    steps = {(
        value.get("data", {}).get("turn"),
        value.get("data", {}).get("step"),
    ) for value in events if value.get("type") in {"step/start", "step/end"} and isinstance(value.get("data"), Mapping)}
    tool_calls = sum(1 for value in events if value.get("type") == "tool/call")
    timestamps = [value.get("time") for value in events if isinstance(value.get("time"), (int, float))]
    return {
        "raw_session_files": len(raw_files),
        "event_count": len(events),
        "steps": len({item for item in steps if item != (None, None)}) or None,
        "tool_calls": tool_calls,
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
        "wall_ms": (max(timestamps) - min(timestamps)) if len(timestamps) > 1 else None,
        "token_status": "unavailable_from_dsh_session" if not any("usage" in value for value in events) else "present_nested_usage_unparsed",
    }


def _record_dsh_results(store: OutcomeStore, result_root: Path, manifest_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, manifest in enumerate(manifest_rows):
        case_root = result_root / "cases" / f"{index:04d}"
        result_path = case_root / "result.json"
        if not result_path.is_file():
            raise RuntimeError(f"missing DSH result: {result_path}")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        terminal = result.get("terminal") if isinstance(result, Mapping) else None
        raw_files = [path for path in (case_root / "evidence" / "raw-sessions").rglob("*") if path.is_file()]
        if not result.get("terminal_record") or not isinstance(terminal, Mapping) or not raw_files:
            raise RuntimeError(f"mechanical DSH evidence failure for {manifest['case_id']}")
        key = _key_from_case_id(str(manifest["case_id"]))
        metrics = _dsh_metrics(case_root)
        complete = terminal.get("status") == "complete" and int(terminal.get("exit_code", 2)) == 0
        row = _write_outcome(
            store,
            key,
            terminal_status="completed" if complete else "invalid",
            apparatus_status="clean" if raw_files and terminal.get("terminal") else "apparatus",
            structural_status="valid" if complete else "invalid",
            substantive_status="unmeasured",
            hidden_status="not_run",
            request_id=None,
            seed=None,
            queue_ms=None,
            attempt_count=1,
            retry_count=0,
            dsh_exit_code=terminal.get("exit_code"),
            dsh_status=terminal.get("status"),
            validation_error=terminal.get("validation_error"),
            authoritative_patch_sha256=terminal.get("authoritative_patch_sha256"),
            raw_session_files=terminal.get("raw_session_files"),
            metrics=metrics,
            case_root=str(case_root),
        )
        rows.append({**key.as_mapping(), "terminal": True, "outcome_path": str(row), "terminal_record": dict(terminal), "metrics": metrics})
    return rows


@dataclass(frozen=True)
class LiveConfig:
    local_root: Path = LOCAL_LIVE_ROOT
    remote_root: PurePosixPath = REMOTE_LIVE_ROOT
    source_repo: Path = qwen_full_pilot.REPO
    recipe: Path = qwen_pipeline.RECIPE_PATH


def run_live(
    *,
    ssh_key: str,
    lambda_host: str,
    config: LiveConfig = LiveConfig(),
) -> dict[str, Any]:
    """Execute the frozen sequence once and always perform service cleanup."""

    local_root = choose_local_root(config.local_root)
    inference_root = qwen_pipeline.ROOT / "out" / "inference" / EXPERIMENT_ID
    if inference_root.exists():
        raise FileExistsError(f"refusing existing Qwen inference root: {inference_root}")
    plan = qwen_full_pilot.build_full_pilot_plan()
    local_root.mkdir()
    store = OutcomeStore(local_root.parent)
    operations: list[dict[str, Any]] = []
    tunnel: subprocess.Popen[str] | None = None
    network_created = False
    all_terminal_rows: list[dict[str, Any]] = []
    previous_base_url: str | None = None
    started = time.monotonic()
    remote_root = _remote_root_choice(ssh_key, lambda_host)
    try:
        _write_json_exclusive(local_root / "plan.json", {**plan.to_mapping(), "plan_sha256": plan.plan_sha256, "local_root": str(local_root), "remote_root": str(remote_root), "started_at": _utc_now()})
        preserved = qwen_full_pilot.replay_preserved_attestation()
        _write_json_exclusive(local_root / "preserved-attestation-replay.json", preserved)
        network_created = _remote_network_and_qwen(ssh_key, lambda_host, operations, remote_root=remote_root)
        _wait_for_qwen_health(ssh_key, lambda_host)
        operations.append({"action": "qwen_health", "returncode": 0})
        remote_attestation_remote_root = _collect_remote_runtime_evidence(ssh_key, lambda_host, remote_root)
        remote_attestation_local_root = local_root / "remote-runtime-evidence"
        _copy_from_remote(ssh_key, lambda_host, str(remote_attestation_remote_root), remote_attestation_local_root, recursive=True)
        remote_attestation = build_attestation_from_evidence(remote_attestation_local_root)
        _write_json_exclusive(local_root / "remote-runtime-attestation.json", remote_attestation)
        tunnel = _start_tunnel(ssh_key, lambda_host)
        previous_base_url = os.environ.get("BENCHME_QWEN_BASE_URL")
        os.environ["BENCHME_QWEN_BASE_URL"] = QWEN_BASE_URL
        preflight = preflight_live_qwen_models(QWEN_BASE_URL)
        _write_json_exclusive(local_root / "qwen-model-preflight.json", preflight)
        generate.run_generation(
            pilot=True,
            family="spec",
            provider="qwen",
            recipe=str(config.recipe),
            experiment_id=EXPERIMENT_ID,
            capsules_path=str(plan.capsule_source_path),
            jobs=4,
            dry_run=False,
            resume=False,
        )
        generated_root = inference_root
        handoff = generate.materialize_qwen_spec_handoff(
            generated_root / "specs",
            local_root / "handoff.json",
            capsules_path=plan.capsule_source_path,
            approved_root=local_root,
        )
        fresh = qwen_pipeline.load_frozen_spec_source(handoff.path)
        selected, unusable = select_fresh_callable_specs(plan, fresh)
        _write_json_exclusive(local_root / "fresh-handoff-summary.json", {"handoff": str(handoff.path), "handoff_sha256": handoff.file_sha256, "selected_callable": sorted(selected), "spec_unusable_callable": list(unusable), "eligible": len(fresh.eligible_rows)})
        _record_spec_outcomes(store, plan, generated_root / "specs")
        prepared_root = qwen_full_pilot.prepare_full_pilot_plan(
            plan,
            local_root / "prepared",
            repo=config.source_repo,
            fresh_spec_source=fresh,
        )
        terminal_spec_unusable = _read_jsonl(prepared_root / "stages" / "alternate" / "terminal.jsonl")
        for row in terminal_spec_unusable:
            key = LogicalOutcomeKey.from_mapping(row)
            _write_outcome(store, key, terminal_status="spec_unusable", apparatus_status="clean", structural_status="unusable_spec", substantive_status="not_run", hidden_status="not_applicable", attempt_count=0, retry_count=0, reason=row.get("reason"))
        all_terminal_rows.extend(terminal_spec_unusable)

        ops_root = local_root / "remote-sync" / "dsh"
        ops_root.mkdir(parents=True)
        for name in ("run_batch_standard.sh", "run_case_standard.sh", "benchme.cordis.full-pilot.patch.yml", "benchme-budget-core.mjs", "benchme-budget-plugin.mjs"):
            shutil.copy2(qwen_pipeline.BENCH_ROOT / "ops" / "dsh" / name, ops_root / name)
        mkdir = _run_ssh(ssh_key, lambda_host, f"sudo -n install -d -m 0750 {shlex.quote(str(remote_root))} {shlex.quote(str(remote_root / 'dsh'))} {shlex.quote(str(remote_root / 'manifests'))} {shlex.quote(str(remote_root / 'results'))}")
        _require_remote_ok(mkdir, "remote scoped root creation")
        chown = _run_ssh(ssh_key, lambda_host, f"sudo -n chown -R ubuntu:ubuntu {shlex.quote(str(remote_root))}")
        _require_remote_ok(chown, "remote scoped root ownership")
        _copy_to_remote(ssh_key, lambda_host, prepared_root, remote_root, recursive=True)
        _copy_to_remote(ssh_key, lambda_host, ops_root, remote_root, recursive=True)
        manifest_rows = {family: _read_jsonl(prepared_root / "stages" / family / "manifest.jsonl") for family in ("alternate", "semantic")}
        tripwire_alt, remainder_alt = partition_tripwire(manifest_rows["alternate"], plan)
        tripwire_sem, remainder_sem = partition_tripwire(manifest_rows["semantic"], plan)
        phases = (("tripwire", tripwire_alt, tripwire_sem), ("remaining", remainder_alt, remainder_sem))
        for phase, alternate_rows, semantic_rows in phases:
            for family, rows in (("alternate", alternate_rows), ("semantic", semantic_rows)):
                if not rows:
                    continue
                local_manifest = local_root / "manifests" / f"{phase}-{family}.jsonl"
                _write_text_exclusive(local_manifest, "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
                remote_manifest = render_remote_manifest(local_manifest, prepared_root, remote_root, local_root / "manifests" / f"remote-{phase}-{family}.jsonl")
                _copy_to_remote(ssh_key, lambda_host, remote_manifest, remote_root / "manifests", recursive=False)
                remote_manifest_path = remote_root / "manifests" / remote_manifest.name
                remote_output = remote_root / "results" / f"{phase}-{family}"
                command = " ".join([
                    f"RUN_CASE_COMMAND={shlex.quote(str(remote_root / 'dsh' / 'run_case_standard.sh'))}",
                    f"BENCHME_APPROVED_ROOTS={shlex.quote(str(remote_root))}",
                    f"DSH_IMAGE={shlex.quote(DSH_IMAGE)}",
                    f"VLLM_CONTAINER={shlex.quote(DSH_CONTAINER)}",
                    f"bash {shlex.quote(str(remote_root / 'dsh' / 'run_batch_standard.sh'))} 4 {shlex.quote(str(remote_manifest_path))} {shlex.quote(str(remote_output))}",
                ])
                result = _run_ssh(ssh_key, lambda_host, command, timeout=3600 * 8)
                operations.append({"action": f"dsh_{phase}_{family}", "returncode": result.returncode, "stdout": " ".join(result.stdout.split())[-500:], "stderr": " ".join(result.stderr.split())[-500:]})
                local_result = local_root / "remote-results" / f"{phase}-{family}"
                _copy_from_remote(ssh_key, lambda_host, str(remote_output), local_result, recursive=True)
                dsh_rows = _record_dsh_results(store, local_result, rows)
                all_terminal_rows.extend(dsh_rows)
            current = list(all_terminal_rows)
            if phase == "tripwire":
                tripwire_keys = {row["case_id"] for row in tripwire_alt + tripwire_sem}
                tripwire_observed = [row for row in current if _case_id(LogicalOutcomeKey.from_mapping(row)) in tripwire_keys]
                if len(tripwire_observed) != len(tripwire_keys):
                    raise RuntimeError("tripwire mechanical terminal accounting failed")

        outcome_paths = sorted((local_root / EXPERIMENT_ID / "outcomes").rglob("*.json")) if (local_root / EXPERIMENT_ID / "outcomes").exists() else sorted((local_root / "outcomes").rglob("*.json"))
        terminal_rows = []
        for path in outcome_paths:
            value = json.loads(path.read_text(encoding="utf-8"))
            terminal_rows.append(value)
        summary = audit_terminal_accounting(plan, terminal_rows)
        _write_json_exclusive(local_root / "terminal-accounting.json", summary)
        if generated_root.exists():
            shutil.copytree(generated_root, local_root / "qwen-inference", dirs_exist_ok=False)
        _write_json_exclusive(local_root / "run-summary.json", {"status": "complete", "counts": summary, "elapsed_seconds": time.monotonic() - started, "operations": operations})
        return {"status": "complete", "counts": summary, "local_root": str(local_root), "remote_root": str(remote_root)}
    finally:
        try:
            _stop_services(ssh_key, lambda_host, network_created, tunnel, operations)
        finally:
            if previous_base_url is None:
                os.environ.pop("BENCHME_QWEN_BASE_URL", None)
            else:
                os.environ["BENCHME_QWEN_BASE_URL"] = previous_base_url
            if not (local_root / "cleanup.json").exists():
                _write_json_exclusive(local_root / "cleanup.json", {"completed_at": _utc_now(), "operations": operations, "lambda_vm_terminated": False})
            hashes = _hash_tree(local_root)
            if not (local_root / "evidence-sha256.json").exists():
                _write_json_exclusive(local_root / "evidence-sha256.json", hashes)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Execute the frozen Qwen DSH full pilot once")
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--ssh-key", default=os.environ.get("LAMBDA_SSH_KEY"))
    run_parser.add_argument("--lambda-host", default=os.environ.get("LAMBDA_HOST"))
    args = parser.parse_args(argv)
    if args.command == "run":
        if not args.ssh_key or not args.lambda_host:
            parser.error("--ssh-key/--lambda-host or LAMBDA_SSH_KEY/LAMBDA_HOST are required")
        result = run_live(ssh_key=args.ssh_key, lambda_host=args.lambda_host)
        print(json.dumps(result, sort_keys=True))
        return 0
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = [
    "DSH_IMAGE",
    "DSH_NETWORK",
    "EXPERIMENT_ID",
    "LOCAL_LIVE_ROOT",
    "LiveConfig",
    "REMOTE_LIVE_ROOT",
    "audit_terminal_accounting",
    "build_attestation_from_evidence",
    "choose_local_root",
    "main",
    "partition_tripwire",
    "render_remote_manifest",
    "require_absent_root",
    "run_live",
    "select_fresh_callable_specs",
    "spec_unusable_terminal_rows",
]
