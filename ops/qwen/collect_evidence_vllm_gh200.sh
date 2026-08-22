#!/usr/bin/env bash
set -euo pipefail
if (( EUID != 0 )); then
  printf 'ERROR: run as root: sudo -n bash %s\n' "$0" >&2
  exit 1
fi
if [[ ! "${SUDO_GID:-}" =~ ^[0-9]+$ ]]; then
  printf 'ERROR: numeric SUDO_GID required; run via sudo -n bash %s\n' "$0" >&2
  exit 1
fi
umask 077

readonly CONTAINER_NAME="benchme-qwen38"
readonly IMAGE="benchme/vllm-gh200:0.27.1-6e448d0"
readonly VLLM_TAG="v0.27.1"
readonly VLLM_COMMIT="6e448d0ea9bf3d88d898b65449ca6dc2aec170ac"
readonly MODEL_REVISION="1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
readonly HF_CACHE_DIR="/opt/benchme/hf-cache"
readonly EVIDENCE_DIR="/opt/benchme/qwen-evidence"

die() {
  printf 'ERROR: %s\n' "$*" >&2
  exit 1
}

utc_now() {
  date -u '+%Y-%m-%dT%H:%M:%SZ'
}

reserve_file() {
  local path="$1"
  if [[ -e "$path" ]]; then
    die "refusing to overwrite existing evidence file: $path"
  fi
  (set -o noclobber; : > "$path") 2>/dev/null || die "could not reserve evidence file: $path"
}

record() {
  printf '%s=%q\n' "$1" "$2" >> "$RUNTIME_FILE"
}

record_disk() {
  printf '%s=%q\n' "$1" "$2" >> "$DISK_FILE"
}

runtime_evidence_unavailable() {
  local reason="$1"
  record runtime_evidence_status "unavailable"
  record structured_outputs_enable_in_reasoning "unavailable"
  record tool_choice_mode "unavailable"
  record tool_call_parser "unavailable"
  record runtime_evidence_reason "$reason"
  die "$reason"
}

mkdir -p "$EVIDENCE_DIR"
chown root:"$SUDO_GID" "$EVIDENCE_DIR"
chmod 0750 "$EVIDENCE_DIR"
STAMP="$(date -u '+%Y%m%dT%H%M%SZ')"
RUNTIME_FILE="$EVIDENCE_DIR/runtime-$STAMP.txt"
DISK_FILE="$EVIDENCE_DIR/disk-$STAMP.txt"
reserve_file "$RUNTIME_FILE"
chown root:"$SUDO_GID" "$RUNTIME_FILE"
chmod 0640 "$RUNTIME_FILE"
reserve_file "$DISK_FILE"
chown root:"$SUDO_GID" "$DISK_FILE"
chmod 0640 "$DISK_FILE"

STARTED_AT="$(utc_now)"
STATUS="failed"
finish() {
  local rc=$?
  set +e
  record ended_at_utc "$(utc_now)"
  record status "$STATUS"
  record_disk ended_at_utc "$(utc_now)"
  record_disk status "$STATUS"
  exit "$rc"
}
trap finish EXIT

RECIPE_SHA256="$(sha256sum "$0" | awk '{print $1}')"
record started_at_utc "$STARTED_AT"
record recipe_sha256 "$RECIPE_SHA256"
record source_tag "$VLLM_TAG"
record source_commit "$VLLM_COMMIT"
record model_revision "$MODEL_REVISION"
record arch "$(uname -m)"
record kernel "$(uname -srv)"
record driver_version "$(sudo nvidia-smi --query-gpu=driver_version --format=csv,noheader | tr -d '[:space:]')"
record cuda_version "$(nvcc --version 2>&1 || printf 'unavailable')"
record docker_version "$(sudo docker version --format '{{.Server.Version}}')"

if ! IMAGE_INSPECT_JSON="$(sudo docker image inspect --format '{{json .}}' "$IMAGE" 2>/dev/null)"; then
  runtime_evidence_unavailable "pinned image identity evidence unavailable"
fi
if [[ -z "$IMAGE_INSPECT_JSON" ]]; then
  runtime_evidence_unavailable "pinned image identity evidence empty"
fi

if ! CONTAINER_INSPECT_JSON="$(sudo docker container inspect --format '{{json .}}' "$CONTAINER_NAME" 2>/dev/null)"; then
  runtime_evidence_unavailable "named container runtime evidence unavailable: $CONTAINER_NAME"
fi
if [[ -z "$CONTAINER_INSPECT_JSON" ]]; then
  runtime_evidence_unavailable "named container runtime evidence unavailable: empty inspect output"
fi

if ! RUNTIME_ATTESTATION="$(
  printf '{"container":%s,"image":%s}\n' "$CONTAINER_INSPECT_JSON" "$IMAGE_INSPECT_JSON" | python3 -c '
import json
import re
import sys

EXPECTED_IMAGE_TAG = "benchme/vllm-gh200:0.27.1-6e448d0"
EXPECTED_CONTAINER_NAME = "/benchme-qwen38"
EXPECTED_MODEL_ARGS = [
    "Qwen/Qwen3.8-27B",
    "--revision",
    "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
    "--served-model-name",
    "benchme-qwen3.8-27b-bf16",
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
EXPECTED_RUNTIME_ARGS = ["serve", *EXPECTED_MODEL_ARGS]
EXPECTED_DOCKER_OPTIONS = {
    "gpus": "all",
    "ipc": "host",
    "publish": "127.0.0.1:8000:8000",
    "volume": "/opt/benchme/hf-cache:/root/.cache/huggingface",
}
IMAGE_ID_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")
REPO_DIGEST_PATTERN = re.compile(r"^benchme/vllm-gh200@sha256:[0-9a-f]{64}$")


def fail(reason):
    print(f"runtime evidence unavailable: {reason}", file=sys.stderr)
    raise SystemExit(1)


try:
    document = json.load(sys.stdin)
except (json.JSONDecodeError, TypeError):
    fail("inspect bundle is invalid")

if not isinstance(document, dict):
    fail("inspect bundle is unavailable")
container = document.get("container")
image_inspect = document.get("image")
if not isinstance(container, dict) or not isinstance(image_inspect, dict):
    fail("inspect bundle is incomplete")

if container.get("Name") != EXPECTED_CONTAINER_NAME:
    fail("container identity mismatch")
container_id = container.get("Id")
if not isinstance(container_id, str) or not container_id:
    fail("container ID is unavailable")
state = container.get("State")
if not isinstance(state, dict) or state.get("Status") != "running":
    fail("container state is not running")
started_at = state.get("StartedAt")
if not isinstance(started_at, str) or not started_at:
    fail("container start time is unavailable")

image_id = image_inspect.get("Id")
if not isinstance(image_id, str) or not IMAGE_ID_PATTERN.fullmatch(image_id):
    fail("authoritative image ID evidence unavailable")
repo_tags = image_inspect.get("RepoTags")
if not isinstance(repo_tags, list) or EXPECTED_IMAGE_TAG not in repo_tags:
    fail("authoritative image tag identity mismatch")
repo_digests = image_inspect.get("RepoDigests")
if not isinstance(repo_digests, list) or any(
    not isinstance(item, str) or not REPO_DIGEST_PATTERN.fullmatch(item)
    for item in repo_digests
):
    fail("authoritative image digest evidence unavailable")
if image_inspect.get("Architecture") != "arm64" or image_inspect.get("Os") != "linux":
    fail("authoritative image platform mismatch")
if container.get("Image") != image_id:
    fail("container image ID mismatch")

config = container.get("Config")
host_config = container.get("HostConfig")
if not isinstance(config, dict) or not isinstance(host_config, dict):
    fail("container runtime config is incomplete")
if config.get("Image") != EXPECTED_IMAGE_TAG:
    fail("container image tag mismatch")

path = container.get("Path")
args = container.get("Args")
entrypoint = config.get("Entrypoint")
config_cmd = config.get("Cmd")
if not isinstance(path, str) or path.rsplit("/", 1)[-1] != "vllm":
    fail("runtime entrypoint mismatch")
if not isinstance(entrypoint, list) or len(entrypoint) != 2:
    fail("configured entrypoint mismatch")
if entrypoint[0].rsplit("/", 1)[-1] != "vllm" or entrypoint[1] != "serve":
    fail("configured entrypoint mismatch")
if not isinstance(args, list) or any(not isinstance(item, str) for item in args):
    fail("resolved container arguments are unavailable")
if not isinstance(config_cmd, list) or any(not isinstance(item, str) for item in config_cmd):
    fail("configured container arguments are unavailable")

for item in [*args, *config_cmd]:
    lowered = item.lower()
    if "enable_in_reasoning=true" in lowered:
        fail("unsafe structured-output argument")
    if "structured-outputs-config" in lowered or "enable_in_reasoning" in lowered:
        fail("structured-output override present")
if len(args) != len(EXPECTED_RUNTIME_ARGS) or len(config_cmd) != len(EXPECTED_MODEL_ARGS):
    fail("unexpected runtime argument")
if args != EXPECTED_RUNTIME_ARGS or config_cmd != EXPECTED_MODEL_ARGS:
    fail("command mismatch")

env = config.get("Env")
if not isinstance(env, list) or any(not isinstance(item, str) for item in env):
    fail("container environment is unavailable")
for item in env:
    key, separator, _ = item.partition("=")
    if not separator:
        fail("malformed container environment entry")
    upper_key = key.upper()
    if "STRUCTURED_OUTPUTS" in upper_key or "ENABLE_IN_REASONING" in upper_key:
        fail("structured-output environment override")

if host_config.get("IpcMode") != "host":
    fail("Docker option mismatch")
if host_config.get("Binds") != ["/opt/benchme/hf-cache:/root/.cache/huggingface"]:
    fail("Docker option mismatch")
if host_config.get("PortBindings") != {
    "8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8000"}]
}:
    fail("Docker option mismatch")
if host_config.get("DeviceRequests") != [
    {
        "Driver": "",
        "Count": -1,
        "DeviceIDs": None,
        "Capabilities": [["gpu"]],
        "Options": {},
    }
]:
    fail("Docker option mismatch")

print(json.dumps({
    "container_id": container_id,
    "container_name": EXPECTED_CONTAINER_NAME,
    "state": "running",
    "started_at": started_at,
    "image": EXPECTED_IMAGE_TAG,
    "image_id": image_id,
    "repo_digest": ",".join(repo_digests) if repo_digests else "unavailable",
    "image_arch": "arm64",
    "launch_arguments": ["vllm", *EXPECTED_RUNTIME_ARGS],
    "configured_arguments": EXPECTED_MODEL_ARGS,
    "docker_options": EXPECTED_DOCKER_OPTIONS,
    "structured_outputs_enable_in_reasoning": False,
    "structured_outputs_source": "pinned_default",
    "tool_choice_mode": "auto",
    "tool_call_parser": "qwen3_coder",
}, sort_keys=True, separators=(",", ":")))
'
)"; then
  runtime_evidence_unavailable "named container runtime launch/config attestation failed"
fi

extract_runtime_field() {
  local field="$1"
  printf '%s\n' "$RUNTIME_ATTESTATION" | python3 -c '
import json
import sys

try:
    document = json.load(sys.stdin)
    value = document[sys.argv[1]]
except (KeyError, json.JSONDecodeError, IndexError, TypeError) as exc:
    print(f"runtime evidence field unavailable: {exc}", file=sys.stderr)
    raise SystemExit(1)
if not isinstance(value, str) or not value:
    print("runtime evidence field unavailable: empty value", file=sys.stderr)
    raise SystemExit(1)
print(value)
' "$field"
}

if ! RUNTIME_CONTAINER_ID="$(extract_runtime_field container_id)"; then
  runtime_evidence_unavailable "named container runtime ID attestation unavailable"
fi
if ! RUNTIME_STATE="$(extract_runtime_field state)"; then
  runtime_evidence_unavailable "named container runtime state attestation unavailable"
fi
if ! RUNTIME_STARTED_AT="$(extract_runtime_field started_at)"; then
  runtime_evidence_unavailable "named container runtime start-time attestation unavailable"
fi
if ! RUNTIME_IMAGE="$(extract_runtime_field image)"; then
  runtime_evidence_unavailable "named container runtime image attestation unavailable"
fi
if ! RUNTIME_IMAGE_ID="$(extract_runtime_field image_id)"; then
  runtime_evidence_unavailable "authoritative image ID attestation unavailable"
fi
if ! RUNTIME_REPO_DIGEST="$(extract_runtime_field repo_digest)"; then
  runtime_evidence_unavailable "authoritative image digest attestation unavailable"
fi
if ! RUNTIME_IMAGE_ARCH="$(extract_runtime_field image_arch)"; then
  runtime_evidence_unavailable "authoritative image architecture attestation unavailable"
fi
if ! RUNTIME_TOOL_CHOICE_MODE="$(extract_runtime_field tool_choice_mode)"; then
  runtime_evidence_unavailable "tool choice mode attestation unavailable"
fi
if ! RUNTIME_TOOL_CALL_PARSER="$(extract_runtime_field tool_call_parser)"; then
  runtime_evidence_unavailable "tool call parser attestation unavailable"
fi

record runtime_evidence_status "verified"
record runtime_launch_arguments "$RUNTIME_ATTESTATION"
record structured_outputs_enable_in_reasoning "false"
record image_id "$RUNTIME_IMAGE_ID"
record repo_digest "$RUNTIME_REPO_DIGEST"
record image_arch "$RUNTIME_IMAGE_ARCH"
record tool_choice_mode "$RUNTIME_TOOL_CHOICE_MODE"
record tool_call_parser "$RUNTIME_TOOL_CALL_PARSER"
record container_state "$RUNTIME_STATE"
record container_id "$RUNTIME_CONTAINER_ID"
record container_image "$RUNTIME_IMAGE"
record container_image_id "$RUNTIME_IMAGE_ID"
record container_started_at "$RUNTIME_STARTED_AT"
record host_publish "127.0.0.1:8000:8000"
record container_listen "0.0.0.0:8000"

GPU_MEMORY="$(sudo nvidia-smi --query-gpu=name,memory.total,memory.used,memory.free --format=csv,noheader)"
record gpu_memory "$GPU_MEMORY"

record_disk started_at_utc "$STARTED_AT"
record_disk recipe_sha256 "$RECIPE_SHA256"
record_disk hf_cache "$HF_CACHE_DIR"
if [[ -d "$HF_CACHE_DIR" ]]; then
  record_disk cache_state "present"
  record_disk df_cache "$(df -h "$HF_CACHE_DIR")"
  record_disk du_cache "$(du -sh "$HF_CACHE_DIR")"
else
  record_disk cache_state "absent"
  record_disk df_cache "absent"
  record_disk du_cache "absent"
fi
record_disk docker_disk "$(sudo docker system df)"

STATUS="success"
printf 'evidence captured in %s and %s\n' "$RUNTIME_FILE" "$DISK_FILE"
