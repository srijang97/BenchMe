"""Attested offline Qwen tokenizer sidecar transport.

The sidecar is deliberately narrower than provider transport: it accepts one
canonical message/options request on stdin, runs only the pinned tokenizer in
the pinned image, and returns integer token IDs plus an independently checked
attestation.  No caller-supplied command, path, endpoint, or model operation
is part of the contract.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import subprocess
from types import MappingProxyType
from typing import Any, Callable, Mapping, Sequence


SIDECAR_SCHEMA_VERSION = "qwen-offline-tokenizer-sidecar-v1"
MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
CONTAINER_IMAGE = "benchme/vllm-gh200@sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9"
CONTAINER_DIGEST = "sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9"
REMOTE_TARGET = "ubuntu@192.222.50.160"
REMOTE_HF_CACHE_ROOT = "/opt/benchme/hf-cache"
REMOTE_BLOBS_PATH = "/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/blobs"
REMOTE_SNAPSHOT_PATH = (
    "/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/snapshots/"
    + MODEL_REVISION
)
REMOTE_RUNNER_PATH = "/tmp/benchme-qwen-tokenizer-sidecar-v1.py"
CONTAINER_SNAPSHOT_PATH = "/hf-snapshot"
CONTAINER_BLOBS_PATH = "/blobs"
RUNNER_CONTAINER_PATH = "/runner/qwen_tokenizer_sidecar_runner.py"
RUNNER_SOURCE = Path(__file__).resolve().parents[1] / "ops/qwen/qwen_tokenizer_sidecar_runner.py"
RUNNER_SHA256 = "1216fab57d0a78747f2e846bd1d84e8fc863c01ee83065d7aa872cd0c972cd23"
RUNTIME_VERSIONS = MappingProxyType(
    {
        "python": "3.12.13",
        "transformers": "5.15.1",
        "tokenizers": "0.22.2",
        "vllm": "0.27.1",
    }
)
SNAPSHOT_ARTIFACTS = MappingProxyType(
    {
        "chat_template.jinja": "c3cf9e34abf4f9e36c2d72165aa9c132d3e2a725b6c2586aaa3a8af9d7a81041",
        "config.json": "191e0af232104ed8b65258cf3fb2b842e288008baca7633c11b82a1ac7203aab",
        "generation_config.json": "e70c136c1b78ddc1fb0905bac8e733a4dc448d4f852a5dd75143fffc70be550e",
        "merges.txt": "a9d356d7bdf1ef4949e3e748e95b8e10ad9d4e2e838eddc38a0a7b6b94d1db8d",
        "tokenizer.json": "0997f410c57a1f4e53b09e4be8f4a172d90edd9564368fb0847030937229b9f3",
        "tokenizer_config.json": "b11349aafa7cdc6a320767cf7ceb29ed82f7eda5d65e8e0819e76f0ce947bf27",
        "vocab.json": "ce99b4cb2983d118806ce0a8b777a35b093e2000a503ebde25853284c9dfa003",
    }
)
SNAPSHOT_ARTIFACTS_SHA256 = "3ae59b9fed1447ef8a98a82f49c18d32485c92057f0aea38611a94d4d1745905"
CHAT_TEMPLATE_SHA256 = "c3cf9e34abf4f9e36c2d72165aa9c132d3e2a725b6c2586aaa3a8af9d7a81041"
DEFAULT_OPTIONS = MappingProxyType(
    {
        "tokenize": True,
        "add_generation_prompt": True,
        "enable_thinking": False,
        "return_dict": False,
    }
)
_REQUEST_KEYS = frozenset({"schema_version", "messages", "options"})
_RESPONSE_KEYS = frozenset({"schema_version", "token_ids", "attestation"})
_ATTESTATION_KEYS = frozenset(
    {
        "schema_version",
        "model_repository",
        "model_revision",
        "container_image",
        "container_digest",
        "runtime",
        "snapshot_artifacts",
        "snapshot_artifacts_sha256",
        "chat_template_sha256",
        "input_sha256",
        "messages_sha256",
        "options_sha256",
        "token_ids_sha256",
        "token_ids_count",
        "model_load_attempted",
    }
)


class SidecarMismatch(ValueError):
    """The sidecar response or request is not the exact pinned contract."""


@dataclass(frozen=True)
class VerifiedSidecarResponse:
    token_ids: tuple[int, ...]
    attestation: Mapping[str, Any]
    attestation_sha256: str
    response: Mapping[str, Any]


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _validate_messages(messages: Any) -> list[dict[str, str]]:
    if not isinstance(messages, list) or not messages:
        raise SidecarMismatch("messages must be a non-empty list")
    validated: list[dict[str, str]] = []
    for message in messages:
        if not isinstance(message, dict) or set(message) != {"role", "content"}:
            raise SidecarMismatch("message schema is not exact")
        if not isinstance(message["role"], str) or not isinstance(message["content"], str):
            raise SidecarMismatch("message role/content must be strings")
        if message["role"] not in {"system", "user", "assistant", "tool"}:
            raise SidecarMismatch("message role is not allowed")
        validated.append({"role": message["role"], "content": message["content"]})
    return validated


def _validate_options(options: Any) -> dict[str, bool]:
    if not isinstance(options, dict) or set(options) != set(DEFAULT_OPTIONS):
        raise SidecarMismatch("tokenizer options schema is not exact")
    if any(type(value) is not bool for value in options.values()):
        raise SidecarMismatch("tokenizer options must be booleans")
    if options != dict(DEFAULT_OPTIONS):
        raise SidecarMismatch("tokenizer options do not match the pinned call")
    return dict(options)


def build_request(messages: Sequence[Mapping[str, str]], options: Mapping[str, bool] | None = None) -> bytes:
    payload = {
        "schema_version": SIDECAR_SCHEMA_VERSION,
        "messages": _validate_messages(list(messages)),
        "options": _validate_options(dict(DEFAULT_OPTIONS) if options is None else dict(options)),
    }
    return canonical_json_bytes(payload)


def parse_request(raw: bytes) -> dict[str, Any]:
    if not isinstance(raw, bytes) or not raw:
        raise SidecarMismatch("sidecar stdin must be non-empty UTF-8 JSON")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SidecarMismatch("sidecar request is not valid JSON") from exc
    if not isinstance(payload, dict) or set(payload) != _REQUEST_KEYS:
        raise SidecarMismatch("sidecar request has an unknown field or schema field")
    if payload.get("schema_version") != SIDECAR_SCHEMA_VERSION:
        raise SidecarMismatch("sidecar request schema mismatch")
    expected = build_request(payload["messages"], payload["options"])
    if raw != expected:
        raise SidecarMismatch("sidecar request is not canonical JSON")
    return json.loads(expected.decode("utf-8"))


def _expected_attestation_fields(attestation: Mapping[str, Any]) -> None:
    if set(attestation) != _ATTESTATION_KEYS:
        raise SidecarMismatch("sidecar attestation fields are not exact")
    if attestation["schema_version"] != SIDECAR_SCHEMA_VERSION:
        raise SidecarMismatch("sidecar attestation schema mismatch")
    if attestation["model_repository"] != MODEL_REPOSITORY:
        raise SidecarMismatch("sidecar model repository mismatch")
    if attestation["model_revision"] != MODEL_REVISION:
        raise SidecarMismatch("sidecar model revision mismatch")
    if attestation["container_image"] != CONTAINER_IMAGE:
        raise SidecarMismatch("sidecar container image mismatch")
    if attestation["container_digest"] != CONTAINER_DIGEST:
        raise SidecarMismatch("sidecar container digest mismatch")
    if attestation["runtime"] != dict(RUNTIME_VERSIONS):
        raise SidecarMismatch("sidecar runtime version mismatch")
    if attestation["snapshot_artifacts"] != dict(SNAPSHOT_ARTIFACTS):
        raise SidecarMismatch("sidecar tokenizer artifact mismatch")
    if attestation["snapshot_artifacts_sha256"] != SNAPSHOT_ARTIFACTS_SHA256:
        raise SidecarMismatch("sidecar snapshot artifact digest mismatch")
    if attestation["chat_template_sha256"] != CHAT_TEMPLATE_SHA256:
        raise SidecarMismatch("sidecar chat template mismatch")
    if type(attestation["model_load_attempted"]) is not bool or attestation["model_load_attempted"]:
        raise SidecarMismatch("sidecar model loading was attempted")


def verify_response(response: Mapping[str, Any], request: bytes) -> VerifiedSidecarResponse:
    if not isinstance(response, Mapping) or set(response) != _RESPONSE_KEYS:
        raise SidecarMismatch("sidecar response fields are not exact")
    if response["schema_version"] != SIDECAR_SCHEMA_VERSION:
        raise SidecarMismatch("sidecar response schema mismatch")
    request_obj = parse_request(request)
    ids = response["token_ids"]
    if not isinstance(ids, list) or any(type(item) is not int or item < 0 for item in ids):
        raise SidecarMismatch("sidecar token IDs must be non-negative integers")
    attestation = response["attestation"]
    if not isinstance(attestation, Mapping):
        raise SidecarMismatch("sidecar attestation is missing")
    _expected_attestation_fields(attestation)
    expected_input_sha = hashlib.sha256(request).hexdigest()
    if attestation["input_sha256"] != expected_input_sha:
        raise SidecarMismatch("sidecar input hash mismatch")
    if attestation["messages_sha256"] != canonical_sha256(request_obj["messages"]):
        raise SidecarMismatch("sidecar messages hash mismatch")
    if attestation["options_sha256"] != canonical_sha256(request_obj["options"]):
        raise SidecarMismatch("sidecar options hash mismatch")
    if attestation["token_ids_sha256"] != canonical_sha256(ids):
        raise SidecarMismatch("sidecar token ID hash mismatch")
    if type(attestation["token_ids_count"]) is not int or attestation["token_ids_count"] < 0:
        raise SidecarMismatch("sidecar token ID count is invalid")
    if attestation["token_ids_count"] != len(ids):
        raise SidecarMismatch("sidecar token ID count mismatch")
    canonical_response = json.loads(canonical_json_bytes(response).decode("utf-8"))
    return VerifiedSidecarResponse(
        token_ids=tuple(ids),
        attestation=MappingProxyType(dict(attestation)),
        attestation_sha256=hashlib.sha256(canonical_json_bytes(canonical_response)).hexdigest(),
        response=MappingProxyType(canonical_response),
    )


def response_sha256(response: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json_bytes(response)).hexdigest()


def construct_after_attestation(
    response: Mapping[str, Any], request: bytes, provider_factory: Callable[[tuple[int, ...]], Any]
) -> Any:
    verified = verify_response(response, request)
    return provider_factory(verified.token_ids)


def _validate_key_path(ssh_key: str | os.PathLike[str]) -> str:
    value = os.fspath(ssh_key)
    if not value or "\x00" in value or "\r" in value or "\n" in value:
        raise SidecarMismatch("SSH key path contains command characters")
    return value


def build_ssh_argv(ssh_key: str | os.PathLike[str]) -> list[str]:
    """Return the fixed, no-server sidecar command; no caller path is accepted."""

    key = _validate_key_path(ssh_key)
    return [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-i",
        key,
        REMOTE_TARGET,
        "sudo",
        "-n",
        "docker",
        "run",
        "--rm",
        "-i",
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=16m",
        "--mount",
        f"type=bind,src={REMOTE_SNAPSHOT_PATH},dst={CONTAINER_SNAPSHOT_PATH},readonly",
        "--mount",
        f"type=bind,src={REMOTE_BLOBS_PATH},dst={CONTAINER_BLOBS_PATH},readonly",
        "--mount",
        f"type=bind,src={REMOTE_RUNNER_PATH},dst={RUNNER_CONTAINER_PATH},readonly",
        "--entrypoint",
        "python3",
        CONTAINER_IMAGE,
        RUNNER_CONTAINER_PATH,
    ]


def build_scp_argv(ssh_key: str | os.PathLike[str]) -> list[str]:
    """Return the fixed SSH copy command for the one reviewed runner file."""

    key = _validate_key_path(ssh_key)
    source = RUNNER_SOURCE
    try:
        if hashlib.sha256(source.read_bytes()).hexdigest() != RUNNER_SHA256:
            raise SidecarMismatch("reviewed tokenizer runner hash mismatch")
    except OSError as exc:
        raise SidecarMismatch("reviewed tokenizer runner is unavailable") from exc
    return [
        "scp",
        "-q",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-i",
        key,
        str(source),
        f"{REMOTE_TARGET}:{REMOTE_RUNNER_PATH}",
    ]


def run_over_ssh(
    messages: Sequence[Mapping[str, str]],
    *,
    ssh_key: str | os.PathLike[str],
    subprocess_run: Callable[..., subprocess.CompletedProcess[bytes]] = subprocess.run,
) -> VerifiedSidecarResponse:
    """Deploy only the fixed runner and perform one offline tokenization call."""

    request = build_request(messages)
    copy_result = subprocess_run(
        build_scp_argv(ssh_key),
        check=False,
        capture_output=True,
    )
    if copy_result.returncode != 0:
        raise SidecarMismatch("sidecar runner copy failed")
    result = subprocess_run(
        build_ssh_argv(ssh_key),
        input=request,
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        raise SidecarMismatch("sidecar execution failed")
    try:
        response = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SidecarMismatch("sidecar output is not JSON") from exc
    return verify_response(response, request)


class SSHSidecarTokenizer:
    """Adapter consumed by the existing exact Qwen prompt/context builder."""

    def __init__(self, *, ssh_key: str | os.PathLike[str]):
        self.ssh_key = _validate_key_path(ssh_key)
        self.benchme_chat_template_sha256 = CHAT_TEMPLATE_SHA256
        self.benchme_tokenizer_artifact_sha256 = SNAPSHOT_ARTIFACTS_SHA256
        self.benchme_tokenizer_identity = {
            "model_repository": MODEL_REPOSITORY,
            "model_revision": MODEL_REVISION,
            "served_model_alias": "benchme-qwen3.8-27b-bf16",
            "engine_name": "vLLM",
            "engine_version": "0.27.1",
            "engine_commit": "6e448d0ea9bf3d88d898b65449ca6dc2aec170ac",
            "tokenize_endpoint": "/tokenize",
            "recipe_canonical_sha256_nonthinking": "75d7faf34d814551a5005ed89ee742e82d9650f453901b26af5049ab4786d94c",
            "recipe_canonical_sha256_thinking": "c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff",
            "add_special_tokens": False,
            "chat_template_applied": True,
        }
        self.chat_template = None
        self.responses: list[Mapping[str, Any]] = []

    def apply_chat_template(self, messages, *, tokenize, add_generation_prompt, enable_thinking):
        if (tokenize, add_generation_prompt, enable_thinking) != (True, True, False):
            raise SidecarMismatch("sidecar adapter received non-pinned tokenizer options")
        verified = run_over_ssh(messages, ssh_key=self.ssh_key)
        self.responses.append(verified.response)
        return list(verified.token_ids)
