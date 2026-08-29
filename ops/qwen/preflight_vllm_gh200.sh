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
readonly VLLM_TAG="v0.27.1"
readonly VLLM_COMMIT="6e448d0ea9bf3d88d898b65449ca6dc2aec170ac"
readonly MODEL_REVISION="1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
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
  printf '%s=%q\n' "$1" "$2" >> "$EVIDENCE_FILE"
}

mkdir -p "$EVIDENCE_DIR"
chown root:"$SUDO_GID" "$EVIDENCE_DIR"
chmod 0750 "$EVIDENCE_DIR"
STAMP="$(date -u '+%Y%m%dT%H%M%SZ')"
EVIDENCE_FILE="$EVIDENCE_DIR/preflight-$STAMP.txt"
reserve_file "$EVIDENCE_FILE"
chown root:"$SUDO_GID" "$EVIDENCE_FILE"
chmod 0640 "$EVIDENCE_FILE"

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
record source_tag "$VLLM_TAG"
record source_commit "$VLLM_COMMIT"
record model_revision "$MODEL_REVISION"
record arch "$(uname -m)"
record kernel "$(uname -srv)"
record driver_version "$(sudo nvidia-smi --query-gpu=driver_version --format=csv,noheader | tr -d '[:space:]')"
record cuda_version "$(nvcc --version 2>&1 || printf 'unavailable')"
record docker_version "$(sudo docker version --format '{{.Server.Version}}')"

sudo docker image inspect "$IMAGE_REF" >/dev/null || die "pinned image is not available: $IMAGE_REF"
IMAGE_ARCH="$(sudo docker image inspect --format '{{.Architecture}}' "$IMAGE_REF")"
[[ "$IMAGE_ARCH" == "arm64" ]] || die "pinned image architecture is not arm64: $IMAGE_ARCH"
record image_id "$(sudo docker image inspect --format '{{.Id}}' "$IMAGE_REF")"
record repo_digest "$(sudo docker image inspect --format '{{join .RepoDigests ","}}' "$IMAGE_REF" 2>/dev/null || printf 'unavailable')"
record image_arch "$IMAGE_ARCH"

# This is a read-only CLI compatibility gate; full grouped help is required.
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

if sudo docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
  record container_state "$(sudo docker container inspect --format '{{.State.Status}}' "$CONTAINER_NAME")"
  record container_id "$(sudo docker container inspect --format '{{.Id}}' "$CONTAINER_NAME")"
else
  record container_state "absent"
  record container_id "unavailable"
fi

STATUS="success"
printf 'preflight passed for %s\n' "$IMAGE_REF"
