"""Fail-closed attestation for the pinned private Qwen vLLM runtime.

The remote shell wrapper owns Docker/curl and emits only this module's JSON
contract.  The controller validates the returned object before constructing a
provider.  No caller-supplied command, model path, endpoint, or revision is
accepted by this module.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from typing import Any, Mapping


MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
SERVED_MODEL_ALIAS = "benchme-qwen3.8-27b-bf16"
IMAGE_TAG = "benchme/vllm-gh200:0.27.1-6e448d0"
IMAGE_DIGEST = "sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9"
IMAGE_DIGEST_REF = f"benchme/vllm-gh200@{IMAGE_DIGEST}"
VLLM_VERSION = "0.27.1"
SNAPSHOT_HOST_PATH = (
    "/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/"
    f"snapshots/{MODEL_REVISION}"
)
BLOB_HOST_PATH = "/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/blobs"
SNAPSHOT_CONTAINER_PATH = "/opt/benchme/qwen-snapshot"
BLOB_CONTAINER_PATH = "/opt/benchme/qwen-blobs"
MODEL_CONTAINER_PATH = f"{SNAPSHOT_CONTAINER_PATH}"
REMOTE_ATTESTATION_SCRIPT = "/opt/benchme/ops/qwen/attest_vllm_gh200.sh"
CONTAINER_NAME = "benchme-qwen38"

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED_FILES = frozenset(
    {
        "config.json",
        "model.safetensors.index.json",
        "chat_template.jinja",
        "tokenizer.json",
        "tokenizer_config.json",
        "merges.txt",
        "vocab.json",
    }
)
_OFFLINE_KEYS = frozenset(
    {"HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"}
)


class AttestationError(ValueError):
    """The runtime or snapshot cannot prove the pinned identity."""


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise AttestationError(f"snapshot file cannot be hashed: {path}") from exc
    return digest.hexdigest()


def _require_sha(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise AttestationError(f"{field} is not a SHA-256")
    return value


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _existing_components_are_not_symlinks(path: Path, stop: Path) -> None:
    current = path
    components: list[Path] = []
    while current != stop and current != current.parent:
        components.append(current)
        current = current.parent
    if current != stop:
        raise AttestationError(f"path is not rooted below the approved directory: {path}")
    for component in reversed(components):
        try:
            info = component.lstat()
        except OSError as exc:
            raise AttestationError(f"snapshot path component is unavailable: {component}") from exc
        if stat.S_ISLNK(info.st_mode):
            raise AttestationError(f"snapshot parent component is a symlink: {component}")


def _resolve_snapshot_entry(path: Path, snapshot_root: Path, blob_root: Path) -> tuple[Path, str | None]:
    try:
        info = path.lstat()
    except OSError as exc:
        raise AttestationError(f"snapshot entry is missing: {path.name}") from exc
    link_target = os.readlink(path) if stat.S_ISLNK(info.st_mode) else None
    if stat.S_ISLNK(info.st_mode):
        resolved = Path(os.path.realpath(path))
        blob_real = Path(os.path.realpath(blob_root))
        if not _is_within(resolved, blob_real) or resolved == blob_real:
            raise AttestationError(f"snapshot symlink escapes the approved blob root: {path.name}")
        try:
            resolved_info = resolved.lstat()
        except OSError as exc:
            raise AttestationError(f"snapshot symlink target is missing: {path.name}") from exc
        if stat.S_ISLNK(resolved_info.st_mode) or not stat.S_ISREG(resolved_info.st_mode):
            raise AttestationError(f"snapshot symlink target is not a regular blob: {path.name}")
        _existing_components_are_not_symlinks(resolved, blob_real)
    else:
        resolved = Path(os.path.realpath(path))
        snapshot_real = Path(os.path.realpath(snapshot_root))
        if not _is_within(resolved, snapshot_real):
            raise AttestationError(f"snapshot file resolves outside the snapshot: {path.name}")
        if not stat.S_ISREG(info.st_mode):
            raise AttestationError(f"snapshot entry is not a regular file: {path.name}")
    return resolved, link_target


def build_snapshot_manifest(snapshot_root: Path | str, blob_root: Path | str) -> dict[str, Any]:
    """Hash the exact revision snapshot before a model container is started."""
    snapshot = Path(snapshot_root)
    blobs = Path(blob_root)
    try:
        if stat.S_ISLNK(snapshot.lstat().st_mode) or not snapshot.is_dir():
            raise AttestationError("snapshot root is not a real directory")
        if stat.S_ISLNK(blobs.lstat().st_mode) or not blobs.is_dir():
            raise AttestationError("blob root is not a real directory")
    except OSError as exc:
        raise AttestationError("snapshot/blob root is unavailable") from exc

    names = []
    for entry in snapshot.iterdir():
        if entry.name.startswith("."):
            raise AttestationError("hidden snapshot entry is forbidden")
        names.append(entry.name)
    present = set(names)
    missing = sorted(_REQUIRED_FILES - present)
    if missing:
        raise AttestationError(f"required snapshot files are missing: {missing}")

    try:
        index = json.loads((snapshot / "model.safetensors.index.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise AttestationError("model safetensors index is unreadable") from exc
    weight_map = index.get("weight_map") if isinstance(index, dict) else None
    if not isinstance(weight_map, dict) or not weight_map or any(
        not isinstance(key, str) or not isinstance(value, str) for key, value in weight_map.items()
    ):
        raise AttestationError("model safetensors index has no valid weight map")
    referenced = set(weight_map.values())
    if any(not name.endswith(".safetensors") for name in referenced):
        raise AttestationError("model safetensors index references a non-safetensors file")
    actual_shards = {name for name in present if name.endswith(".safetensors")}
    if actual_shards != referenced:
        missing_shards = sorted(referenced - actual_shards)
        extra_shards = sorted(actual_shards - referenced)
        raise AttestationError(
            f"snapshot safetensors set differs from index references; "
            f"missing={missing_shards}, extra={extra_shards}"
        )
    optional = {"generation_config.json"} if "generation_config.json" in present else set()
    expected = set(_REQUIRED_FILES) | optional | referenced
    if not expected.issubset(present):
        raise AttestationError("snapshot expected file closure is incomplete")

    files: list[dict[str, Any]] = []
    snapshot_real = Path(os.path.realpath(snapshot))
    blobs_real = Path(os.path.realpath(blobs))
    _existing_components_are_not_symlinks(snapshot_real, snapshot_real.parent)
    _existing_components_are_not_symlinks(blobs_real, blobs_real.parent)
    for name in sorted(present):
        path = snapshot / name
        resolved, link_target = _resolve_snapshot_entry(path, snapshot, blobs)
        data_size = resolved.stat().st_size
        files.append(
            {
                "relative_link_path": name,
                "link_target": link_target,
                "resolved_blob_path": str(resolved),
                "size": data_size,
                "sha256": _sha256_file(resolved),
            }
        )
    body = {
        "schema_version": "qwen-snapshot-manifest-v1",
        "model_repository": MODEL_REPOSITORY,
        "snapshot_revision": MODEL_REVISION,
        "snapshot_realpath": str(snapshot_real),
        "blob_root_realpath": str(blobs_real),
        "files": files,
    }
    body["manifest_sha256"] = _sha256_bytes(canonical_json_bytes(body))
    return body


def _expected_model_args() -> list[str]:
    return [
        MODEL_CONTAINER_PATH,
        "--served-model-name",
        SERVED_MODEL_ALIAS,
        "--host",
        "0.0.0.0",
        "--port",
        "8000",
        "--dtype",
        "bfloat16",
        "--language-model-only",
        "--max-model-len",
        "131072",
        "--max-num-seqs",
        "8",
        "--gpu-memory-utilization",
        "0.92",
        "--enable-prefix-caching",
        "--reasoning-parser",
        "qwen3",
        "--enable-auto-tool-choice",
        "--tool-call-parser",
        "qwen3_coder",
        "--enable-per-request-metrics",
    ]


def _mounts(container: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    mounts = container.get("Mounts")
    if not isinstance(mounts, list) or len(mounts) != 2 or any(not isinstance(item, dict) for item in mounts):
        raise AttestationError("exact read-only snapshot/blob mounts are unavailable")
    by_destination = {item.get("Destination"): item for item in mounts}
    try:
        snapshot_mount = by_destination[SNAPSHOT_CONTAINER_PATH]
        blob_mount = by_destination[BLOB_CONTAINER_PATH]
    except KeyError as exc:
        raise AttestationError("snapshot/blob mount destination mismatch") from exc
    for mount in (snapshot_mount, blob_mount):
        if mount.get("Type") != "bind" or mount.get("RW") is not False or mount.get("Mode") != "ro":
            raise AttestationError("snapshot/blob mounts are not read-only")
    if snapshot_mount.get("Source") != SNAPSHOT_HOST_PATH or blob_mount.get("Source") != BLOB_HOST_PATH:
        raise AttestationError("snapshot/blob mount source mismatch")
    return snapshot_mount, blob_mount


def validate_runtime_inspect(container: Mapping[str, Any], image: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(container, Mapping) or not isinstance(image, Mapping):
        raise AttestationError("Docker inspect bundle is incomplete")
    if container.get("Name") != f"/{CONTAINER_NAME}" or container.get("State", {}).get("Status") != "running":
        raise AttestationError("container identity/state mismatch")
    image_id = image.get("Id")
    if not isinstance(image_id, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise AttestationError("image ID is unavailable")
    if image.get("Architecture") != "arm64" or image.get("Os") != "linux":
        raise AttestationError("pinned image platform mismatch")
    if not isinstance(image.get("RepoTags"), list) or IMAGE_TAG not in image["RepoTags"]:
        raise AttestationError("immutable image tag identity mismatch")
    if not isinstance(image.get("RepoDigests"), list) or IMAGE_DIGEST_REF not in image["RepoDigests"]:
        raise AttestationError("immutable image digest/tag mismatch")
    config = container.get("Config")
    host_config = container.get("HostConfig")
    if not isinstance(config, Mapping) or not isinstance(host_config, Mapping):
        raise AttestationError("container runtime config is incomplete")
    if config.get("Image") != IMAGE_DIGEST_REF or config.get("Entrypoint") != ["/usr/local/bin/vllm", "serve"]:
        raise AttestationError("container image/entrypoint mismatch")
    args = config.get("Cmd")
    resolved_args = container.get("Args")
    if args != _expected_model_args() or resolved_args != ["serve", *args]:
        if isinstance(args, list) and args and args[0] == MODEL_REPOSITORY:
            raise AttestationError("model must use the direct snapshot path, not a repository name")
        raise AttestationError("actual vLLM command mismatch")
    path = container.get("Path")
    if path != "/usr/local/bin/vllm":
        raise AttestationError("actual vLLM command path mismatch")
    env = config.get("Env")
    if not isinstance(env, list):
        raise AttestationError("offline environment is unavailable")
    env_map = {}
    for item in env:
        if not isinstance(item, str) or "=" not in item:
            raise AttestationError("offline environment is malformed")
        key, value = item.split("=", 1)
        env_map[key] = value
    if any(env_map.get(key) != "1" for key in _OFFLINE_KEYS):
        raise AttestationError("offline/no-Hub-fallback settings are not enabled")
    snapshot_mount, blob_mount = _mounts(container)
    expected_binds = [
        f"{SNAPSHOT_HOST_PATH}:{SNAPSHOT_CONTAINER_PATH}:ro",
        f"{BLOB_HOST_PATH}:{BLOB_CONTAINER_PATH}:ro",
    ]
    if host_config.get("Binds") != expected_binds:
        raise AttestationError("Docker read-only bind identity mismatch")
    if host_config.get("IpcMode") != "host" or host_config.get("PortBindings") != {
        "8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8000"}]
    }:
        raise AttestationError("private Docker network/publish identity mismatch")
    return {
        "container_id": container.get("Id"),
        "container_name": f"/{CONTAINER_NAME}",
        "image_id": image_id,
        "image_tag": IMAGE_TAG,
        "image_digest": IMAGE_DIGEST_REF,
        "actual_command": [path, *resolved_args],
        "configured_model_args": list(args),
        "model_mount": {
            "host_source": SNAPSHOT_HOST_PATH,
            "container_destination": SNAPSHOT_CONTAINER_PATH,
            "rw": snapshot_mount["RW"],
            "host_realpath": os.path.realpath(SNAPSHOT_HOST_PATH),
            "container_realpath": SNAPSHOT_CONTAINER_PATH,
        },
        "blob_mount": {
            "host_source": BLOB_HOST_PATH,
            "container_destination": BLOB_CONTAINER_PATH,
            "rw": blob_mount["RW"],
            "host_realpath": os.path.realpath(BLOB_HOST_PATH),
            "container_realpath": BLOB_CONTAINER_PATH,
        },
        "offline_settings": {key: env_map[key] for key in sorted(_OFFLINE_KEYS)},
    }


def validate_http_bodies(version_raw: str, models_raw: str) -> dict[str, Any]:
    if not isinstance(version_raw, str) or not isinstance(models_raw, str):
        raise AttestationError("raw vLLM HTTP bodies are required")
    try:
        version = json.loads(version_raw)
        models = json.loads(models_raw)
    except json.JSONDecodeError as exc:
        raise AttestationError("vLLM HTTP body is invalid JSON") from exc
    if not isinstance(version, dict) or version.get("version") != VLLM_VERSION:
        raise AttestationError("vLLM /version mismatch")
    cards = models.get("data") if isinstance(models, dict) else None
    if not isinstance(cards, list) or len(cards) != 1 or not isinstance(cards[0], dict):
        raise AttestationError("/v1/models must return exactly one card")
    card = cards[0]
    if card.get("id") != SERVED_MODEL_ALIAS or card.get("root") != MODEL_REPOSITORY:
        raise AttestationError("served model alias/repository mismatch")
    revision_keys = [key for key in ("revision", "model_revision") if key in card]
    if not revision_keys:
        revision_state = "unavailable"
        reported_revision = None
    else:
        values = [card[key] for key in revision_keys]
        if any(value not in (None, MODEL_REVISION) for value in values):
            raise AttestationError("served model revision mismatch")
        if any(value == MODEL_REVISION for value in values):
            revision_state = "reported"
            reported_revision = MODEL_REVISION
        else:
            revision_state = "null"
            reported_revision = None
    return {
        "version": VLLM_VERSION,
        "version_raw": version_raw,
        "version_sha256": _sha256_bytes(version_raw.encode("utf-8")),
        "models_raw": models_raw,
        "models_sha256": _sha256_bytes(models_raw.encode("utf-8")),
        "served_model_alias": SERVED_MODEL_ALIAS,
        "model_repository": MODEL_REPOSITORY,
        "revision_state": revision_state,
        "reported_revision": reported_revision,
    }


def build_runtime_attestation(
    *,
    container_inspect_raw: str,
    image_inspect_raw: str,
    snapshot_manifest: Mapping[str, Any],
    version_raw: str,
    models_raw: str,
    attestation_code_sha256: str,
) -> dict[str, Any]:
    try:
        container = json.loads(container_inspect_raw)
        image = json.loads(image_inspect_raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise AttestationError("raw Docker inspect body is invalid JSON") from exc
    runtime = validate_runtime_inspect(container, image)
    http = validate_http_bodies(version_raw, models_raw)
    if not isinstance(snapshot_manifest, Mapping):
        raise AttestationError("snapshot manifest is missing")
    if snapshot_manifest.get("snapshot_revision") != MODEL_REVISION:
        raise AttestationError("snapshot manifest revision mismatch")
    manifest_hash = snapshot_manifest.get("manifest_sha256")
    body = dict(snapshot_manifest)
    body.pop("manifest_sha256", None)
    if _sha256_bytes(canonical_json_bytes(body)) != manifest_hash:
        raise AttestationError("snapshot manifest hash mismatch")
    _require_sha(attestation_code_sha256, "attestation_code_sha256")
    return {
        "schema_version": "qwen-runtime-attestation-v1",
        "model_repository": MODEL_REPOSITORY,
        "model_revision": MODEL_REVISION,
        "served_model_alias": SERVED_MODEL_ALIAS,
        "vllm_version": VLLM_VERSION,
        "image_digest": IMAGE_DIGEST_REF,
        "runtime": runtime,
        "snapshot_manifest": dict(snapshot_manifest),
        "snapshot_manifest_sha256": manifest_hash,
        "http": http,
        "revision_attestation": {
            "source": "direct_snapshot_command_and_manifest",
            "models_card_state": http["revision_state"],
            "reported_revision": http["reported_revision"],
        },
        "offline_no_hub_fallback": runtime["offline_settings"],
        "raw_docker_inspect": {
            "container": container_inspect_raw,
            "container_sha256": _sha256_bytes(container_inspect_raw.encode("utf-8")),
            "image": image_inspect_raw,
            "image_sha256": _sha256_bytes(image_inspect_raw.encode("utf-8")),
        },
        "attestation_code_sha256": attestation_code_sha256,
    }


def validate_attestation_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Recheck the remote result independently before provider construction."""
    if not isinstance(payload, Mapping) or payload.get("schema_version") != "qwen-runtime-attestation-v1":
        raise AttestationError("runtime attestation schema mismatch")
    if payload.get("model_repository") != MODEL_REPOSITORY or payload.get("model_revision") != MODEL_REVISION:
        raise AttestationError("runtime attestation model identity mismatch")
    if payload.get("served_model_alias") != SERVED_MODEL_ALIAS or payload.get("vllm_version") != VLLM_VERSION:
        raise AttestationError("runtime attestation served identity mismatch")
    if payload.get("image_digest") != IMAGE_DIGEST_REF:
        raise AttestationError("runtime attestation image digest mismatch")
    raw = payload.get("raw_docker_inspect")
    http = payload.get("http")
    manifest = payload.get("snapshot_manifest")
    if not isinstance(raw, Mapping) or not isinstance(http, Mapping) or not isinstance(manifest, Mapping):
        raise AttestationError("runtime attestation evidence is incomplete")
    if raw.get("container_sha256") != _sha256_bytes(str(raw.get("container", "")).encode("utf-8")):
        raise AttestationError("container inspect digest mismatch")
    if raw.get("image_sha256") != _sha256_bytes(str(raw.get("image", "")).encode("utf-8")):
        raise AttestationError("image inspect digest mismatch")
    runtime = validate_runtime_inspect(json.loads(raw["container"]), json.loads(raw["image"]))
    if runtime["model_mount"]["rw"] is not False:
        raise AttestationError("runtime model mount is not read-only")
    mount = runtime["model_mount"]
    if mount.get("container_realpath") != MODEL_CONTAINER_PATH:
        raise AttestationError("runtime model mount destination mismatch")
    if runtime["model_mount"].get("model_resolves_inside_mount") is False:
        raise AttestationError("runtime model path resolution proof failed")
    expected_http = validate_http_bodies(http["version_raw"], http["models_raw"])
    for key in ("version_sha256", "models_sha256", "revision_state", "reported_revision"):
        if http.get(key) != expected_http[key]:
            raise AttestationError(f"runtime HTTP attestation mismatch: {key}")
    manifest_body = dict(manifest)
    manifest_hash = manifest_body.pop("manifest_sha256", None)
    if manifest_hash != payload.get("snapshot_manifest_sha256") or _sha256_bytes(canonical_json_bytes(manifest_body)) != manifest_hash:
        raise AttestationError("runtime snapshot manifest attestation mismatch")
    _require_sha(payload.get("attestation_code_sha256"), "attestation_code_sha256")
    return dict(payload)


def fixed_remote_attestation_command() -> tuple[str, ...]:
    return ("sudo", "-n", "bash", REMOTE_ATTESTATION_SCRIPT)


def run_remote_attestation(*, ssh_key: str, host: str) -> dict[str, Any]:
    if not isinstance(ssh_key, str) or not ssh_key or any(char in ssh_key for char in "\r\n\x00"):
        raise AttestationError("SSH key path is invalid")
    if not isinstance(host, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+", host):
        raise AttestationError("Lambda host identity is invalid")
    argv = [
        "ssh",
        "-i",
        ssh_key,
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=accept-new",
        host,
        *fixed_remote_attestation_command(),
    ]
    result = subprocess.run(argv, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise AttestationError("remote Qwen runtime attestation failed")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AttestationError("remote Qwen runtime attestation is not JSON") from exc
    return validate_attestation_payload(payload)


def run_remote_attestation_from_environment() -> dict[str, Any]:
    key = os.environ.get("LAMBDA_SSH_KEY")
    host = os.environ.get("LAMBDA_HOST")
    if not key or not host:
        raise AttestationError("LAMBDA_SSH_KEY and LAMBDA_HOST are required for Qwen attestation")
    return run_remote_attestation(ssh_key=key, host=f"ubuntu@{host}" if "@" not in host else host)
