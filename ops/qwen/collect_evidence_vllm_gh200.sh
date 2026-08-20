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

sudo docker image inspect "$IMAGE" >/dev/null || die "pinned image is not available: $IMAGE"
record image_id "$(sudo docker image inspect --format '{{.Id}}' "$IMAGE")"
record repo_digest "$(sudo docker image inspect --format '{{join .RepoDigests ","}}' "$IMAGE" 2>/dev/null || printf 'unavailable')"
record image_arch "$(sudo docker image inspect --format '{{.Architecture}}' "$IMAGE")"

if ! CONTAINER_INSPECT_JSON="$(sudo docker container inspect --format '{{json .}}' "$CONTAINER_NAME" 2>/dev/null)"; then
  runtime_evidence_unavailable "named container runtime evidence unavailable: $CONTAINER_NAME"
fi
if [[ -z "$CONTAINER_INSPECT_JSON" ]]; then
  runtime_evidence_unavailable "named container runtime evidence unavailable: empty inspect output"
fi

if ! RUNTIME_ATTESTATION="$(
  printf '%s\n' "$CONTAINER_INSPECT_JSON" | python3 -c '
import json
import sys

EXPECTED_IMAGE = "benchme/vllm-gh200:0.27.1-6e448d0"


def fail(reason):
    print(f"runtime evidence unavailable: {reason}", file=sys.stderr)
    raise SystemExit(1)


try:
    document = json.load(sys.stdin)
except (json.JSONDecodeError, TypeError) as exc:
    fail(f"invalid docker inspect JSON: {exc}")

if not isinstance(document, dict):
    fail("inspect document is not an object")

state = document.get("State")
config = document.get("Config")
if not isinstance(state, dict) or state.get("Status") != "running":
    fail(f"container state is not running: {state!r}")
if not isinstance(config, dict):
    fail("container config is unavailable")
image = config.get("Image")
if image != EXPECTED_IMAGE:
    fail(f"container image disagrees: {image!r}")
container_id = document.get("Id")
started_at = state.get("StartedAt")
if not isinstance(container_id, str) or not container_id:
    fail("container ID is unavailable")
if not isinstance(started_at, str) or not started_at:
    fail("container start time is unavailable")

path = document.get("Path")
args = document.get("Args")
config_cmd = config.get("Cmd")
if not isinstance(path, str) or not path:
    fail("resolved container path is unavailable")
if not isinstance(args, list) or any(not isinstance(item, str) for item in args):
    fail("resolved container arguments are unavailable")
if not isinstance(config_cmd, list) or any(not isinstance(item, str) for item in config_cmd):
    fail("configured container arguments are unavailable")

env = config.get("Env")
if not isinstance(env, list) or any(not isinstance(item, str) for item in env):
    fail("container environment is unavailable")
for item in env:
    key, separator, value = item.partition("=")
    if not separator:
        fail(f"malformed container environment entry: {item!r}")
    upper_key = key.upper()
    if "STRUCTURED_OUTPUTS" in upper_key or "ENABLE_IN_REASONING" in upper_key:
        if value.strip().lower() != "false":
            fail(f"unsafe structured-output environment override: {key}")


def inspect_arguments(label, values):
    source = "pinned_default"
    index = 0
    while index < len(values):
        value = values[index]
        lowered = value.lower()
        if lowered.startswith("--structured-outputs-config.enable_in_reasoning="):
            setting = value.split("=", 1)[1].strip().lower()
            if setting == "true":
                fail(f"unsafe enable_in_reasoning=True in {label} arguments")
            if setting != "false":
                fail(f"unknown enable_in_reasoning value in {label} arguments")
            source = "explicit_false"
        elif lowered == "--structured-outputs-config.enable-in-reasoning" or lowered.startswith(
            "--structured-outputs-config.enable-in-reasoning="
        ):
            fail(f"unsupported structured-output child form in {label} arguments")
        elif lowered == "--structured-outputs-config":
            if index + 1 >= len(values):
                fail(f"missing structured-output config in {label} arguments")
            try:
                structured = json.loads(values[index + 1])
            except (json.JSONDecodeError, TypeError) as exc:
                fail(f"invalid structured-output config in {label} arguments: {exc}")
            if not isinstance(structured, dict):
                fail(f"structured-output config in {label} arguments is not an object")
            if "enable_in_reasoning" in structured:
                setting = structured["enable_in_reasoning"]
                if setting is True:
                    fail(f"unsafe enable_in_reasoning=True in {label} config")
                if setting is not False:
                    fail(f"unknown enable_in_reasoning value in {label} config")
                source = "explicit_false"
            index += 1
        elif "structured-outputs-config" in lowered or "enable_in_reasoning" in lowered:
            fail(f"unrecognized structured-output setting in {label} arguments")
        index += 1
    return source


config_source = inspect_arguments("Config.Cmd", config_cmd)
resolved_source = inspect_arguments("runtime", args)
if config_source == "pinned_default" and resolved_source == "explicit_false":
    config_source = resolved_source
if config_source == "explicit_false" and resolved_source == "pinned_default":
    resolved_source = config_source
if config_source != resolved_source:
    fail("configured and resolved structured-output settings disagree")

print(json.dumps({
    "container_id": container_id,
    "state": state["Status"],
    "started_at": started_at,
    "image": config["Image"],
    "launch_arguments": [path, *args],
    "configured_arguments": config_cmd,
    "structured_outputs_enable_in_reasoning": False,
    "structured_outputs_source": config_source,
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

record runtime_evidence_status "verified"
record runtime_launch_arguments "$RUNTIME_ATTESTATION"
record structured_outputs_enable_in_reasoning "false"
record container_state "$RUNTIME_STATE"
record container_id "$RUNTIME_CONTAINER_ID"
record container_image "$RUNTIME_IMAGE"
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
