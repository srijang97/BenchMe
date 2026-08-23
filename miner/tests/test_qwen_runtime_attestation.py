from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import posixpath

import pytest

from miner import qwen_runtime_attestation as attestation


def _write_snapshot(tmp_path: Path, *, symlink_mode: bool = False) -> tuple[Path, Path]:
    snapshot = tmp_path / "snapshot"
    blobs = tmp_path / "blobs"
    snapshot.mkdir(parents=True)
    blobs.mkdir(parents=True)
    weights = {"model-00001.safetensors", "model-00002.safetensors"}
    payloads = {
        "config.json": b'{"model_type":"qwen3"}\n',
        "generation_config.json": b'{"temperature":0.6}\n',
        "chat_template.jinja": b"{{ messages }}\n",
        "tokenizer.json": b"{}\n",
        "tokenizer_config.json": b"{}\n",
        "merges.txt": b"#version: 0.2\n",
        "vocab.json": b"{}\n",
        "model-00001.safetensors": b"shard-one",
        "model-00002.safetensors": b"shard-two",
    }
    payloads["model.safetensors.index.json"] = json.dumps(
        {
            "metadata": {},
            "weight_map": {
                "layer.one": "model-00001.safetensors",
                "layer.two": "model-00002.safetensors",
            },
        },
        sort_keys=True,
    ).encode("utf-8") + b"\n"
    for name, data in payloads.items():
        blob = blobs / (hashlib.sha256(data).hexdigest() + ".blob")
        blob.write_bytes(data)
        target = snapshot / name
        if symlink_mode:
            try:
                target.symlink_to(os.path.relpath(blob, target.parent))
            except (OSError, NotImplementedError):
                pytest.skip("symlink creation is unavailable on this Windows host")
        else:
            target.write_bytes(data)
    return snapshot, blobs


def _runtime_bundle() -> dict[str, object]:
    model_args = [
        attestation.MODEL_CONTAINER_PATH,
        "--served-model-name",
        attestation.SERVED_MODEL_ALIAS,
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
    return {
        "container": {
            "Id": "container-id",
            "Name": "/benchme-qwen38",
            "State": {"Status": "running", "StartedAt": "2026-08-23T14:00:00Z"},
            "Config": {
                "Image": attestation.IMAGE_DIGEST_REF,
                "Entrypoint": ["/usr/local/bin/vllm", "serve"],
                "Cmd": model_args,
                "Env": [
                    "HF_HUB_OFFLINE=1",
                    "TRANSFORMERS_OFFLINE=1",
                    "HF_DATASETS_OFFLINE=1",
                ],
            },
            "HostConfig": {
                "IpcMode": "host",
                "Binds": [
                    f"{attestation.SNAPSHOT_HOST_PATH}:{attestation.SNAPSHOT_CONTAINER_PATH}:ro",
                    f"{attestation.BLOB_HOST_PATH}:{attestation.BLOB_CONTAINER_PATH}:ro",
                ],
                "PortBindings": {
                    "8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8000"}]
                },
                "DeviceRequests": [{"Count": -1, "Capabilities": [["gpu"]]}],
            },
            "Mounts": [
                {
                    "Type": "bind",
                    "Source": attestation.SNAPSHOT_HOST_PATH,
                    "Destination": attestation.SNAPSHOT_CONTAINER_PATH,
                    "RW": False,
                    "Mode": "ro",
                },
                {
                    "Type": "bind",
                    "Source": attestation.BLOB_HOST_PATH,
                    "Destination": attestation.BLOB_CONTAINER_PATH,
                    "RW": False,
                    "Mode": "ro",
                },
            ],
            "Path": "/usr/local/bin/vllm",
            "Args": ["serve", *model_args],
        },
        "image": {
            "Id": "sha256:" + "1" * 64,
            "Architecture": "arm64",
            "Os": "linux",
            "RepoTags": [attestation.IMAGE_TAG],
            "RepoDigests": [attestation.IMAGE_DIGEST_REF],
        },
    }


def test_snapshot_manifest_accepts_linked_snapshot_and_closes_index_shards(tmp_path):
    snapshot, blobs = _write_snapshot(tmp_path, symlink_mode=True)

    manifest = attestation.build_snapshot_manifest(snapshot, blobs)

    assert manifest["snapshot_revision"] == attestation.MODEL_REVISION
    assert manifest["files"]
    assert {item["relative_link_path"] for item in manifest["files"]} >= {
        "config.json",
        "model.safetensors.index.json",
        "model-00001.safetensors",
        "model-00002.safetensors",
        "chat_template.jinja",
    }
    assert all(item["size"] >= 0 and len(item["sha256"]) == 64 for item in manifest["files"])
    assert len(manifest["manifest_sha256"]) == 64


def test_snapshot_manifest_rejects_outside_symlink_and_extra_shard(tmp_path):
    snapshot, blobs = _write_snapshot(tmp_path, symlink_mode=True)
    outside = tmp_path / "outside"
    outside.write_bytes(b"escape")
    target = snapshot / "config.json"
    target.unlink()
    target.symlink_to(outside)
    with pytest.raises(attestation.AttestationError, match="outside|escape"):
        attestation.build_snapshot_manifest(snapshot, blobs)

    snapshot, blobs = _write_snapshot(tmp_path / "second", symlink_mode=False)
    (snapshot / "model-00003.safetensors").write_bytes(b"unreferenced")
    with pytest.raises(attestation.AttestationError, match="extra|referenced"):
        attestation.build_snapshot_manifest(snapshot, blobs)


def test_snapshot_manifest_rejects_missing_referenced_shard(tmp_path):
    snapshot, blobs = _write_snapshot(tmp_path, symlink_mode=False)
    index = json.loads((snapshot / "model.safetensors.index.json").read_text())
    index["weight_map"]["missing"] = "model-00003.safetensors"
    (snapshot / "model.safetensors.index.json").write_text(json.dumps(index), encoding="utf-8")
    with pytest.raises(attestation.AttestationError, match="missing|shard"):
        attestation.build_snapshot_manifest(snapshot, blobs)


def test_runtime_attestation_requires_direct_snapshot_model_and_read_only_mounts():
    bundle = _runtime_bundle()
    result = attestation.validate_runtime_inspect(bundle["container"], bundle["image"])
    assert result["model_mount"]["rw"] is False
    assert result["actual_command"][2] == attestation.MODEL_CONTAINER_PATH

    tampered = json.loads(json.dumps(bundle))
    tampered["container"]["Config"]["Cmd"][0] = attestation.MODEL_REPOSITORY
    with pytest.raises(attestation.AttestationError, match="direct snapshot"):
        attestation.validate_runtime_inspect(tampered["container"], tampered["image"])

    tampered = json.loads(json.dumps(bundle))
    tampered["container"]["Mounts"][0]["RW"] = True
    with pytest.raises(attestation.AttestationError, match="read-only"):
        attestation.validate_runtime_inspect(tampered["container"], tampered["image"])


def test_blob_mount_matches_huggingface_snapshot_relative_symlink_target():
    resolved = posixpath.normpath(posixpath.join(attestation.MODEL_CONTAINER_PATH, "../../blobs"))
    assert resolved == attestation.BLOB_CONTAINER_PATH


def test_runtime_attestation_rejects_image_digest_and_offline_drift():
    bundle = _runtime_bundle()
    tampered = json.loads(json.dumps(bundle))
    tampered["image"]["RepoDigests"] = ["benchme/vllm-gh200@sha256:" + "2" * 64]
    with pytest.raises(attestation.AttestationError, match="digest"):
        attestation.validate_runtime_inspect(tampered["container"], tampered["image"])

    tampered = json.loads(json.dumps(bundle))
    tampered["container"]["Config"]["Env"] = ["HF_HUB_OFFLINE=0"]
    with pytest.raises(attestation.AttestationError, match="offline"):
        attestation.validate_runtime_inspect(tampered["container"], tampered["image"])


def test_http_attestation_accepts_unavailable_revision_but_rejects_mismatch():
    version = '{"version":"0.27.1"}\n'
    models = json.dumps(
        {
            "object": "list",
            "data": [
                {
                    "id": attestation.SERVED_MODEL_ALIAS,
                    "root": attestation.MODEL_REPOSITORY,
                    "object": "model",
                }
            ],
        }
    )
    result = attestation.validate_http_bodies(version, models)
    assert result["revision_state"] == "unavailable"
    assert result["version"] == "0.27.1"
    assert result["version_sha256"] == hashlib.sha256(version.encode()).hexdigest()

    mismatch = json.loads(models)
    mismatch["data"][0]["revision"] = "wrong"
    with pytest.raises(attestation.AttestationError, match="revision"):
        attestation.validate_http_bodies(version, json.dumps(mismatch))


def test_remote_attestation_command_is_fixed_and_has_no_caller_command_surface():
    command = attestation.fixed_remote_attestation_command()
    assert command == (
        "sudo",
        "-n",
        "bash",
        "/opt/benchme/ops/qwen/attest_vllm_gh200.sh",
    )
    with pytest.raises(TypeError):
        attestation.fixed_remote_attestation_command("arbitrary command")
