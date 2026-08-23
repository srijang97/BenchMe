#!/usr/bin/env bash
set -euo pipefail
if (( EUID != 0 )); then
  printf 'ERROR: run as root: sudo -n bash %s\n' "$0" >&2
  exit 1
fi
if [[ ! "\${SUDO_GID:-}" =~ ^[0-9]+$ ]]; then
  printf 'ERROR: numeric SUDO_GID required; run via sudo -n bash %s\n' "$0" >&2
  exit 1
fi
umask 077

readonly CONTAINER_NAME="benchme-qwen38"
readonly IMAGE_TAG="benchme/vllm-gh200:0.27.1-6e448d0"
readonly IMAGE_DIGEST="sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9"
readonly IMAGE_REF="benchme/vllm-gh200@$IMAGE_DIGEST"
readonly MODEL_REVISION="1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
readonly MODEL_CONTAINER_PATH="/opt/benchme/qwen-snapshot"
readonly ACTIVE_MANIFEST_FILE="/opt/benchme/qwen-evidence/active-snapshot-manifest.json"
readonly ATTESTATION_MODULE="/opt/benchme/ops/qwen/qwen_runtime_attestation.py"
readonly EXPECTED_ATTESTATION_SCHEMA="qwen-runtime-attestation-v1"
readonly EVIDENCE_DIR="/opt/benchme/qwen-evidence"

die() {
  printf 'ERROR: %s\n' "$*" >&2
  exit 1
}

reserve_file() {
  local path="$1"
  if [[ -e "$path" ]]; then
    die "refusing to overwrite existing evidence file: $path"
  fi
  (set -o noclobber; : > "$path") 2>/dev/null || die "could not reserve evidence file: $path"
}

mkdir -p "$EVIDENCE_DIR"
chown root:"$SUDO_GID" "$EVIDENCE_DIR"
chmod 0750 "$EVIDENCE_DIR"
STAMP="$(date -u '+%Y%m%dT%H%M%SZ')"
EVIDENCE_FILE="$EVIDENCE_DIR/attestation-$STAMP.json"
reserve_file "$EVIDENCE_FILE"
chown root:"$SUDO_GID" "$EVIDENCE_FILE"
chmod 0640 "$EVIDENCE_FILE"

[[ -s "$ACTIVE_MANIFEST_FILE" ]] || die "pre-start snapshot manifest is missing"
[[ -f "$ATTESTATION_MODULE" ]] || die "runtime attestation module is missing"
if ! sudo docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
  die "named Qwen container is unavailable: $CONTAINER_NAME"
fi

CONTAINER_INSPECT_FILE="$EVIDENCE_DIR/container-inspect-$STAMP.json"
IMAGE_INSPECT_FILE="$EVIDENCE_DIR/image-inspect-$STAMP.json"
VERSION_FILE="$EVIDENCE_DIR/version-$STAMP.json"
MODELS_FILE="$EVIDENCE_DIR/models-$STAMP.json"
MODEL_REALPATH_FILE="$EVIDENCE_DIR/model-realpath-$STAMP.txt"
for path in "$CONTAINER_INSPECT_FILE" "$IMAGE_INSPECT_FILE" "$VERSION_FILE" "$MODELS_FILE" "$MODEL_REALPATH_FILE"; do
  reserve_file "$path"
  chown root:"$SUDO_GID" "$path"
  chmod 0640 "$path"
done

sudo docker image inspect --format '{{json .}}' "$IMAGE_REF" > "$IMAGE_INSPECT_FILE"
sudo docker container inspect --format '{{json .}}' "$CONTAINER_NAME" > "$CONTAINER_INSPECT_FILE"
curl --fail --silent --show-error --max-time 30 http://127.0.0.1:8000/version > "$VERSION_FILE"
curl --fail --silent --show-error --max-time 30 http://127.0.0.1:8000/v1/models > "$MODELS_FILE"
sudo docker exec "$CONTAINER_NAME" readlink -f "$MODEL_CONTAINER_PATH" > "$MODEL_REALPATH_FILE"
MODEL_REALPATH="$(tr -d '\r\n' < "$MODEL_REALPATH_FILE")"
[[ "$MODEL_REALPATH" == "$MODEL_CONTAINER_PATH" ]] || die "container --model path does not resolve inside the read-only snapshot mount"

ATTESTATION_CODE_SHA256="$(sha256sum "$ATTESTATION_MODULE" | awk '{print $1}')"
export ATTESTATION_CODE_SHA256
RUNTIME_ATTESTATION="$(
  PYTHONPATH="/opt/benchme/ops/qwen" python3 - \
    "$CONTAINER_INSPECT_FILE" "$IMAGE_INSPECT_FILE" "$ACTIVE_MANIFEST_FILE" \
    "$VERSION_FILE" "$MODELS_FILE" "$MODEL_REALPATH_FILE" <<'PY'
import json
from pathlib import Path
import os
import sys

import qwen_runtime_attestation as attestation

container_file, image_file, manifest_file, version_file, models_file, realpath_file = sys.argv[1:]
result = attestation.build_runtime_attestation(
    container_inspect_raw=Path(container_file).read_text(encoding="utf-8"),
    image_inspect_raw=Path(image_file).read_text(encoding="utf-8"),
    snapshot_manifest=json.loads(Path(manifest_file).read_text(encoding="utf-8")),
    version_raw=Path(version_file).read_text(encoding="utf-8"),
    models_raw=Path(models_file).read_text(encoding="utf-8"),
    attestation_code_sha256=os.environ["ATTESTATION_CODE_SHA256"],
)
model_realpath = Path(realpath_file).read_text(encoding="utf-8").strip()
if model_realpath != attestation.MODEL_CONTAINER_PATH:
    raise SystemExit("container model path realpath proof mismatch")
result["runtime"]["model_mount"]["container_realpath_proof"] = model_realpath
result["runtime"]["model_mount"]["model_resolves_inside_mount"] = True
result["prestart_snapshot_manifest_file"] = manifest_file
result["prestart_snapshot_manifest_sha256"] = result["snapshot_manifest_sha256"]
print(json.dumps(result, sort_keys=True, separators=(",", ":")))
PY
)" || die "independent runtime attestation failed"

printf '%s' "$RUNTIME_ATTESTATION" | python3 -c 'import json,sys; value=json.load(sys.stdin); assert value.get("schema_version") == "qwen-runtime-attestation-v1"' || die "runtime attestation schema mismatch"

printf '%s\n' "$RUNTIME_ATTESTATION" > "$EVIDENCE_FILE"
printf '%s\n' "$RUNTIME_ATTESTATION"
