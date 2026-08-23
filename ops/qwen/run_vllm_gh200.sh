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
readonly IMAGE_TAG="benchme/vllm-gh200:0.27.1-6e448d0"
readonly IMAGE_DIGEST="sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9"
readonly IMAGE_REF="benchme/vllm-gh200@$IMAGE_DIGEST"
readonly MODEL_REVISION="1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
readonly SERVED_MODEL_NAME="benchme-qwen3.8-27b-bf16"
readonly SNAPSHOT_HOST_PATH="/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/snapshots/$MODEL_REVISION"
readonly BLOB_HOST_PATH="/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/blobs"
readonly SNAPSHOT_CONTAINER_PATH="/opt/benchme/qwen-snapshot"
readonly BLOB_CONTAINER_PATH="/opt/benchme/qwen-blobs"
readonly MODEL_CONTAINER_PATH="$SNAPSHOT_CONTAINER_PATH"
readonly MODEL="$MODEL_CONTAINER_PATH"
readonly VLLM_TAG="v0.27.1"
readonly VLLM_COMMIT="6e448d0ea9bf3d88d898b65449ca6dc2aec170ac"
readonly EVIDENCE_DIR="/opt/benchme/qwen-evidence"
readonly SNAPSHOT_MANIFEST_RUNNER="/opt/benchme/ops/qwen/qwen_snapshot_manifest.py"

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
  printf '%s=%q\n' "$1" "$2" >> "$EVIDENCE_FILE"
}

mkdir -p "$EVIDENCE_DIR"
chown root:"$SUDO_GID" "$EVIDENCE_DIR"
chmod 0750 "$EVIDENCE_DIR"
STAMP="$(date -u '+%Y%m%dT%H%M%SZ')"
EVIDENCE_FILE="$EVIDENCE_DIR/server-$STAMP.txt"
reserve_file "$EVIDENCE_FILE"
chown root:"$SUDO_GID" "$EVIDENCE_FILE"
chmod 0640 "$EVIDENCE_FILE"
ACTIVE_MANIFEST_FILE="$EVIDENCE_DIR/active-snapshot-manifest.json"
if [[ -e "$ACTIVE_MANIFEST_FILE" ]]; then
  die "active snapshot manifest already exists; refuse stale evidence reuse: $ACTIVE_MANIFEST_FILE"
fi

STARTED_AT="$(utc_now)"
STATUS="failed"
finish() {
  local rc=$?
  set +e
  record ended_at_utc "$(utc_now)"
  record status "$STATUS"
  exit "$rc"
}
trap finish EXIT

RECIPE_SHA256="$(sha256sum "$0" | awk '{print $1}')"
record started_at_utc "$STARTED_AT"
record recipe_sha256 "$RECIPE_SHA256"
record image "$IMAGE_REF"
record image_tag "$IMAGE_TAG"
record image_digest "$IMAGE_DIGEST"
record model "$MODEL"
record model_revision "$MODEL_REVISION"
record served_model_name "$SERVED_MODEL_NAME"
record snapshot_host_path "$SNAPSHOT_HOST_PATH"
record blob_host_path "$BLOB_HOST_PATH"
record snapshot_container_path "$SNAPSHOT_CONTAINER_PATH"
record blob_container_path "$BLOB_CONTAINER_PATH"
record source_tag "$VLLM_TAG"
record source_commit "$VLLM_COMMIT"
record arch "$(uname -m)"
record kernel "$(uname -srv)"
record driver_version "$(sudo nvidia-smi --query-gpu=driver_version --format=csv,noheader | tr -d '[:space:]')"
record cuda_version "$(nvcc --version 2>&1 || printf 'unavailable')"
record docker_version "$(sudo docker version --format '{{.Server.Version}}')"

sudo docker image inspect "$IMAGE_REF" >/dev/null || die "pinned image digest is not available: $IMAGE_REF"
IMAGE_ARCH="$(sudo docker image inspect --format '{{.Architecture}}' "$IMAGE_REF")"
[[ "$IMAGE_ARCH" == "arm64" ]] || die "pinned image architecture is not arm64: $IMAGE_ARCH"

if sudo docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
  die "container already exists: $CONTAINER_NAME; run docker stop, then docker rm $CONTAINER_NAME explicitly before retrying"
fi

# The pinned image must expose all required flags before model download/start.
HELP_OUTPUT="$(
    sudo docker run --rm --gpus all --platform linux/arm64 --entrypoint vllm "$IMAGE_REF" serve --help=all 2>&1
)"
for REQUIRED_FLAG in \
  "--language-model-only" \
  "--reasoning-parser" \
  "--enable-per-request-metrics" \
  "--structured-outputs-config" \
  "--enable-auto-tool-choice" \
  "--tool-call-parser"; do
  grep -Fq -- "$REQUIRED_FLAG" <<< "$HELP_OUTPUT" || die "pinned image does not advertise required flag: $REQUIRED_FLAG"
done

STRUCTURED_OUTPUTS_PROBE="$(
  sudo docker run --rm --pull=never --network none --gpus all \
    --platform linux/arm64 --entrypoint python3 "$IMAGE_REF" -c '
from vllm.config.structured_outputs import StructuredOutputsConfig
from vllm.entrypoints.openai.cli_args import make_arg_parser
from vllm.utils.argparse_utils import FlexibleArgumentParser

parser = make_arg_parser(FlexibleArgumentParser())
args = parser.parse_args([])
config = args.structured_outputs_config
if not isinstance(config, StructuredOutputsConfig):
    raise SystemExit(f"unexpected structured outputs config type: {type(config)!r}")
if config.enable_in_reasoning is not False:
    raise SystemExit(f"enable_in_reasoning did not resolve false: {config!r}")
print(config)
print(config.enable_in_reasoning)
'
)"
record structured_outputs_parser "$STRUCTURED_OUTPUTS_PROBE"
record structured_outputs_enable_in_reasoning "false"

TOOL_ARGUMENT_PROBE="$(
  sudo docker run --rm --pull=never --network none --gpus all \
    --platform linux/arm64 --entrypoint python3 "$IMAGE_REF" -c '
import hashlib
import json

from vllm.parser.qwen3 import _qwen3_arg_converter

xml_payload = """<parameter=content>
    indented

trailing-newline

</parameter>"""
expected = "    indented\n\ntrailing-newline\n"
converted_args = json.loads(_qwen3_arg_converter(xml_payload, partial=False))
if converted_args != {"content": expected}:
    raise SystemExit(
        f"qwen3_coder payload conversion changed whitespace: {converted_args!r}"
    )
converted = converted_args["content"]
print(f"parser_module={_qwen3_arg_converter.__module__}")
print("parser_alias=qwen3_coder")
print(
    "canary_output_sha256="
    + hashlib.sha256(converted.encode("utf-8")).hexdigest()
)
'
)"
TOOL_PARSER_MODULE="$(printf '%s\n' "$TOOL_ARGUMENT_PROBE" | awk -F= '$1 == "parser_module" {print substr($0, index($0, "=") + 1)}')"
TOOL_PARSER_ALIAS="$(printf '%s\n' "$TOOL_ARGUMENT_PROBE" | awk -F= '$1 == "parser_alias" {print substr($0, index($0, "=") + 1)}')"
TOOL_PARSER_CANARY_SHA256="$(printf '%s\n' "$TOOL_ARGUMENT_PROBE" | awk -F= '$1 == "canary_output_sha256" {print substr($0, index($0, "=") + 1)}')"
[[ "$TOOL_PARSER_MODULE" == "vllm.parser.qwen3" ]] || die "unexpected Qwen3 parser module: $TOOL_PARSER_MODULE"
[[ "$TOOL_PARSER_ALIAS" == "qwen3_coder" ]] || die "unexpected Qwen3 parser alias: $TOOL_PARSER_ALIAS"
[[ "$TOOL_PARSER_CANARY_SHA256" =~ ^[0-9a-f]{64}$ ]] || die "invalid Qwen3 parser canary hash: $TOOL_PARSER_CANARY_SHA256"
record tool_parser_module "$TOOL_PARSER_MODULE"
record tool_parser_alias "$TOOL_PARSER_ALIAS"
record tool_parser_canary_sha256 "$TOOL_PARSER_CANARY_SHA256"

[[ -x "$SNAPSHOT_MANIFEST_RUNNER" || -f "$SNAPSHOT_MANIFEST_RUNNER" ]] || die "snapshot manifest runner is unavailable"
SNAPSHOT_MANIFEST_JSON="$(python3 "$SNAPSHOT_MANIFEST_RUNNER")" || die "snapshot manifest preflight failed"
SNAPSHOT_MANIFEST_SHA256="$(printf '%s' "$SNAPSHOT_MANIFEST_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["manifest_sha256"])')"
(set -o noclobber; printf '%s\n' "$SNAPSHOT_MANIFEST_JSON" > "$ACTIVE_MANIFEST_FILE") 2>/dev/null || die "could not reserve active snapshot manifest"
chown root:"$SUDO_GID" "$ACTIVE_MANIFEST_FILE"
chmod 0640 "$ACTIVE_MANIFEST_FILE"
record snapshot_manifest_runner "$SNAPSHOT_MANIFEST_RUNNER"
record snapshot_manifest_sha256 "$SNAPSHOT_MANIFEST_SHA256"
record active_snapshot_manifest "$ACTIVE_MANIFEST_FILE"

sudo install -d -m 700 /opt/benchme/hf-cache
CONTAINER_ID="$(sudo docker run --detach --name "$CONTAINER_NAME" \
  --gpus all --ipc=host \
  --publish 127.0.0.1:8000:8000 \
  --mount type=bind,src="$SNAPSHOT_HOST_PATH",dst="$SNAPSHOT_CONTAINER_PATH",readonly \
  --mount type=bind,src="$BLOB_HOST_PATH",dst="$BLOB_CONTAINER_PATH",readonly \
  --env HF_HUB_OFFLINE=1 \
  --env TRANSFORMERS_OFFLINE=1 \
  --env HF_DATASETS_OFFLINE=1 \
  "$IMAGE_REF" \
  "$MODEL" \
  --served-model-name "$SERVED_MODEL_NAME" \
  --host 0.0.0.0 --port 8000 \
  --dtype bfloat16 \
  --language-model-only \
  --max-model-len 131072 \
  --max-num-seqs 8 \
  --gpu-memory-utilization 0.92 \
  --enable-prefix-caching \
  --reasoning-parser qwen3 \
  --enable-auto-tool-choice \
  --tool-call-parser qwen3_coder \
  --enable-per-request-metrics)"

record container_id "$CONTAINER_ID"
record image_id "$(sudo docker image inspect --format '{{.Id}}' "$IMAGE_REF")"
record repo_digest "$(sudo docker image inspect --format '{{join .RepoDigests ","}}' "$IMAGE_REF" 2>/dev/null || printf 'unavailable')"
record host_publish "127.0.0.1:8000:8000"
record container_listen "0.0.0.0:8000"
record hf_cache "/opt/benchme/hf-cache"
STATUS="started"
printf 'started %s (%s)\n' "$CONTAINER_NAME" "$CONTAINER_ID"
