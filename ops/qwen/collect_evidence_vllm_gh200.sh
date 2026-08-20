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
record structured_outputs_enable_in_reasoning "false"
record arch "$(uname -m)"
record kernel "$(uname -srv)"
record driver_version "$(sudo nvidia-smi --query-gpu=driver_version --format=csv,noheader | tr -d '[:space:]')"
record cuda_version "$(nvcc --version 2>&1 || printf 'unavailable')"
record docker_version "$(sudo docker version --format '{{.Server.Version}}')"

sudo docker image inspect "$IMAGE" >/dev/null || die "pinned image is not available: $IMAGE"
record image_id "$(sudo docker image inspect --format '{{.Id}}' "$IMAGE")"
record repo_digest "$(sudo docker image inspect --format '{{join .RepoDigests ","}}' "$IMAGE" 2>/dev/null || printf 'unavailable')"
record image_arch "$(sudo docker image inspect --format '{{.Architecture}}' "$IMAGE")"

if sudo docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
  record container_state "$(sudo docker container inspect --format '{{.State.Status}}' "$CONTAINER_NAME")"
  record container_id "$(sudo docker container inspect --format '{{.Id}}' "$CONTAINER_NAME")"
  record container_image "$(sudo docker container inspect --format '{{.Config.Image}}' "$CONTAINER_NAME")"
  record container_started_at "$(sudo docker container inspect --format '{{.State.StartedAt}}' "$CONTAINER_NAME")"
else
  record container_state "absent"
  record container_id "unavailable"
  record container_image "unavailable"
  record container_started_at "unavailable"
fi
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
