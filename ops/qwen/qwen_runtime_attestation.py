#!/usr/bin/env python3
"""Pinned-host runtime verifier used by the private Qwen preflight."""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Mapping

MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
SERVED_MODEL_ALIAS = "benchme-qwen3.8-27b-bf16"
IMAGE_TAG = "benchme/vllm-gh200:0.27.1-6e448d0"
IMAGE_DIGEST = "sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9"
IMAGE_DIGEST_REF = f"benchme/vllm-gh200@{IMAGE_DIGEST}"
VLLM_VERSION = "0.27.1"
SNAPSHOT_CONTAINER_PATH = "/opt/benchme/qwen-snapshot"
BLOB_CONTAINER_PATH = "/opt/benchme/qwen-blobs"
_SHA = re.compile(r"^[0-9a-f]{64}$")


class AttestationError(ValueError):
    pass


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def validate_mounts(container: Mapping[str, Any]) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    mounts = container.get("Mounts")
    if not isinstance(mounts, list) or len(mounts) != 2:
        raise AttestationError("exact snapshot/blob mounts are unavailable")
    by_destination = {item.get("Destination"): item for item in mounts if isinstance(item, dict)}
    try:
        snapshot = by_destination[SNAPSHOT_CONTAINER_PATH]
        blobs = by_destination[BLOB_CONTAINER_PATH]
    except KeyError as exc:
        raise AttestationError("snapshot/blob mount destination mismatch") from exc
    for mount in (snapshot, blobs):
        if mount.get("Type") != "bind" or mount.get("RW") is not False or mount.get("Mode") != "ro":
            raise AttestationError("snapshot/blob mount is not read-only")
    return snapshot, blobs


def validate_runtime_inspect(container: Mapping[str, Any], image: Mapping[str, Any]) -> dict[str, Any]:
    if container.get("Name") != "/benchme-qwen38" or container.get("State", {}).get("Status") != "running":
        raise AttestationError("container identity/state mismatch")
    if image.get("Architecture") != "arm64" or image.get("Os") != "linux":
        raise AttestationError("image platform mismatch")
    if IMAGE_TAG not in image.get("RepoTags", []) or IMAGE_DIGEST_REF not in image.get("RepoDigests", []):
        raise AttestationError("image tag/digest mismatch")
    config = container.get("Config")
    host = container.get("HostConfig")
    if not isinstance(config, dict) or not isinstance(host, dict):
        raise AttestationError("runtime configuration is incomplete")
    if config.get("Image") != IMAGE_DIGEST_REF or config.get("Entrypoint") != ["/usr/local/bin/vllm", "serve"]:
        raise AttestationError("image/entrypoint mismatch")
    expected = [
        SNAPSHOT_CONTAINER_PATH, "--served-model-name", SERVED_MODEL_ALIAS,
        "--host", "0.0.0.0", "--port", "8000", "--dtype", "bfloat16",
        "--language-model-only", "--max-model-len", "131072", "--max-num-seqs", "8",
        "--gpu-memory-utilization", "0.92", "--enable-prefix-caching",
        "--reasoning-parser", "qwen3", "--enable-auto-tool-choice",
        "--tool-call-parser", "qwen3_coder", "--enable-per-request-metrics",
    ]
    if config.get("Cmd") != expected or container.get("Args") != ["serve", *expected]:
        raise AttestationError("actual vLLM command mismatch")
    if container.get("Path") != "/usr/local/bin/vllm":
        raise AttestationError("actual vLLM command path mismatch")
    env = dict(item.split("=", 1) for item in config.get("Env", []) if isinstance(item, str) and "=" in item)
    if any(env.get(key) != "1" for key in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE")):
        raise AttestationError("offline/no-Hub-fallback settings are not enabled")
    snapshot_mount, blob_mount = validate_mounts(container)
    expected_binds = [
        "/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/snapshots/" + MODEL_REVISION + ":" + SNAPSHOT_CONTAINER_PATH + ":ro",
        "/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/blobs:" + BLOB_CONTAINER_PATH + ":ro",
    ]
    if host.get("Binds") != expected_binds:
        raise AttestationError("Docker bind identity mismatch")
    if host.get("IpcMode") != "host" or host.get("PortBindings") != {"8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8000"}]}:
        raise AttestationError("private publish identity mismatch")
    return {
        "container_id": container.get("Id"),
        "image_id": image.get("Id"),
        "actual_command": [container["Path"], *container["Args"]],
        "configured_model_args": list(config["Cmd"]),
        "model_mount": {
            "host_source": expected_binds[0].split(":", 1)[0],
            "container_destination": SNAPSHOT_CONTAINER_PATH,
            "rw": snapshot_mount["RW"],
            "host_realpath": os.path.realpath(expected_binds[0].split(":", 1)[0]),
            "container_realpath": SNAPSHOT_CONTAINER_PATH,
        },
        "blob_mount": {
            "host_source": expected_binds[1].split(":", 1)[0],
            "container_destination": BLOB_CONTAINER_PATH,
            "rw": blob_mount["RW"],
            "host_realpath": os.path.realpath(expected_binds[1].split(":", 1)[0]),
            "container_realpath": BLOB_CONTAINER_PATH,
        },
        "offline_settings": {key: env[key] for key in sorted(env) if key in {"HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"}},
    }


def validate_http_bodies(version_raw: str, models_raw: str) -> dict[str, Any]:
    try:
        version = json.loads(version_raw)
        models = json.loads(models_raw)
    except json.JSONDecodeError as exc:
        raise AttestationError("HTTP identity body is invalid JSON") from exc
    if version.get("version") != VLLM_VERSION:
        raise AttestationError("/version mismatch")
    cards = models.get("data")
    if not isinstance(cards, list) or len(cards) != 1:
        raise AttestationError("/v1/models card count mismatch")
    card = cards[0]
    if card.get("id") != SERVED_MODEL_ALIAS or card.get("root") != MODEL_REPOSITORY:
        raise AttestationError("served alias/repository mismatch")
    keys = [key for key in ("revision", "model_revision") if key in card]
    values = [card[key] for key in keys]
    if any(value not in (None, MODEL_REVISION) for value in values):
        raise AttestationError("served model revision mismatch")
    state = "unavailable" if not keys else ("reported" if MODEL_REVISION in values else "null")
    return {
        "version": VLLM_VERSION,
        "version_raw": version_raw,
        "version_sha256": digest(version_raw.encode("utf-8")),
        "models_raw": models_raw,
        "models_sha256": digest(models_raw.encode("utf-8")),
        "served_model_alias": SERVED_MODEL_ALIAS,
        "model_repository": MODEL_REPOSITORY,
        "revision_state": state,
        "reported_revision": MODEL_REVISION if state == "reported" else None,
    }


def build_runtime_attestation(*, container_inspect_raw: str, image_inspect_raw: str, snapshot_manifest: Mapping[str, Any], version_raw: str, models_raw: str, attestation_code_sha256: str) -> dict[str, Any]:
    try:
        container = json.loads(container_inspect_raw)
        image = json.loads(image_inspect_raw)
    except json.JSONDecodeError as exc:
        raise AttestationError("Docker inspect body is invalid JSON") from exc
    runtime = validate_runtime_inspect(container, image)
    http = validate_http_bodies(version_raw, models_raw)
    body = dict(snapshot_manifest)
    manifest_hash = body.pop("manifest_sha256", None)
    if snapshot_manifest.get("snapshot_revision") != MODEL_REVISION or not _SHA.fullmatch(str(manifest_hash)) or digest(canonical(body)) != manifest_hash:
        raise AttestationError("snapshot manifest identity mismatch")
    if not _SHA.fullmatch(attestation_code_sha256):
        raise AttestationError("attestation code hash is invalid")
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
        "revision_attestation": {"source": "direct_snapshot_command_and_manifest", "models_card_state": http["revision_state"], "reported_revision": http["reported_revision"]},
        "offline_no_hub_fallback": runtime["offline_settings"],
        "raw_docker_inspect": {
            "container": container_inspect_raw,
            "container_sha256": digest(container_inspect_raw.encode("utf-8")),
            "image": image_inspect_raw,
            "image_sha256": digest(image_inspect_raw.encode("utf-8")),
        },
        "attestation_code_sha256": attestation_code_sha256,
    }
