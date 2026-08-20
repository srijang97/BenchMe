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

readonly VLLM_REPOSITORY="https://github.com/vllm-project/vllm.git"
readonly VLLM_TAG="v0.27.1"
readonly VLLM_COMMIT="6e448d0ea9bf3d88d898b65449ca6dc2aec170ac"
readonly BUILD_OS="manylinux"
readonly RUN_WHEEL_CHECK="false"
readonly CUDA_BUILDER_IMAGE="pytorch/manylinuxaarch64-builder:cuda13.0"
readonly IMAGE_TAG="benchme/vllm-gh200:0.27.1-6e448d0"
readonly VLLM_SOURCE_DIR="/opt/benchme/vllm-0.27.1-6e448d0"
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
EVIDENCE_FILE="$EVIDENCE_DIR/build-$STAMP.txt"
BUILD_LOG="$EVIDENCE_DIR/build-$STAMP.log"
reserve_file "$EVIDENCE_FILE"
chown root:"$SUDO_GID" "$EVIDENCE_FILE"
chmod 0640 "$EVIDENCE_FILE"
reserve_file "$BUILD_LOG"
chown root:root "$BUILD_LOG"
chmod 0600 "$BUILD_LOG"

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
record source_tag "$VLLM_TAG"
record source_commit "$VLLM_COMMIT"
record build_os "$BUILD_OS"
record run_wheel_check "$RUN_WHEEL_CHECK"
record builder_image "$CUDA_BUILDER_IMAGE"
record image_tag "$IMAGE_TAG"
record arch "$(uname -m)"
record kernel "$(uname -srv)"
record docker_version "$(sudo docker version --format '{{.Server.Version}}')"
record cuda_version "$(nvcc --version 2>&1 || printf 'unavailable')"

HOST_ARCH="$(uname -m)"
[[ "$HOST_ARCH" == "aarch64" || "$HOST_ARCH" == "arm64" ]] || die "GH200 build requires an ARM64 host; observed $HOST_ARCH"

DRIVER_VERSION="$(sudo nvidia-smi --query-gpu=driver_version --format=csv,noheader | tr -d '[:space:]')"
record driver_version "$DRIVER_VERSION"
[[ "$DRIVER_VERSION" == "580.105.08" ]] || die "pinned CUDA 13.0 gate requires driver 580.105.08; observed $DRIVER_VERSION"

COMPATIBILITY_OUTPUT="$(
  sudo docker run --rm --gpus all --platform linux/arm64 "$CUDA_BUILDER_IMAGE" \
    bash -ceu 'nvidia-smi --query-gpu=name,driver_version --format=csv,noheader; nvcc --version; nvcc --version | grep -F "release 13.0"'
)"
record cuda13_compatibility "$COMPATIBILITY_OUTPUT"

if [[ -e "$VLLM_SOURCE_DIR" ]]; then
  [[ -d "$VLLM_SOURCE_DIR/.git" ]] || die "existing vLLM source path is not a Git checkout: $VLLM_SOURCE_DIR"
  ORIGIN_URL="$(git -C "$VLLM_SOURCE_DIR" remote get-url origin)"
  [[ "$ORIGIN_URL" == "$VLLM_REPOSITORY" ]] || die "existing source origin is not the pinned vLLM repository"
else
  git clone --no-checkout "$VLLM_REPOSITORY" "$VLLM_SOURCE_DIR"
fi

git -C "$VLLM_SOURCE_DIR" fetch --tags --force origin "$VLLM_TAG"
git -C "$VLLM_SOURCE_DIR" checkout --detach "$VLLM_COMMIT"
HEAD_COMMIT="$(git -C "$VLLM_SOURCE_DIR" rev-parse HEAD)"
TAG_COMMIT="$(git -C "$VLLM_SOURCE_DIR" rev-parse "refs/tags/$VLLM_TAG^{commit}")"
record checked_out_head "$HEAD_COMMIT"
record resolved_tag_commit "$TAG_COMMIT"
[[ "$HEAD_COMMIT" == "$VLLM_COMMIT" ]] || die "vLLM HEAD does not match the pinned commit"
[[ "$TAG_COMMIT" == "$VLLM_COMMIT" ]] || die "vLLM tag does not resolve to the pinned commit"
git -C "$VLLM_SOURCE_DIR" diff --quiet || die "vLLM source checkout has unstaged changes"
git -C "$VLLM_SOURCE_DIR" diff --cached --quiet || die "vLLM source checkout has staged changes"

pushd "$VLLM_SOURCE_DIR" >/dev/null
set +e
sudo env DOCKER_BUILDKIT=1 docker build . \
  --file docker/Dockerfile \
  --target vllm-openai \
  --platform linux/arm64 \
  --tag benchme/vllm-gh200:0.27.1-6e448d0 \
  --build-arg max_jobs=66 \
  --build-arg nvcc_threads=2 \
  --build-arg BUILD_OS="$BUILD_OS" \
  --build-arg RUN_WHEEL_CHECK="$RUN_WHEEL_CHECK" \
  --build-arg BUILD_BASE_IMAGE=pytorch/manylinuxaarch64-builder:cuda13.0 \
  --build-arg 'torch_cuda_arch_list=9.0 10.0+PTX' 2>&1 | tee "$BUILD_LOG"
PIPE_STATUS=("${PIPESTATUS[@]}")
BUILD_RC="${PIPE_STATUS[0]}"
TEE_RC="${PIPE_STATUS[1]}"
set -e
popd >/dev/null
if (( BUILD_RC != 0 )); then
  exit "$BUILD_RC"
fi
if (( TEE_RC != 0 )); then
  exit "$TEE_RC"
fi

IMAGE_ID="$(sudo docker image inspect --format '{{.Id}}' "$IMAGE_TAG")"
REPO_DIGEST="$(sudo docker image inspect --format '{{join .RepoDigests ","}}' "$IMAGE_TAG" 2>/dev/null || printf 'unavailable')"
record image_id "$IMAGE_ID"
record repo_digest "$REPO_DIGEST"
STATUS="success"
printf 'built %s\n' "$IMAGE_TAG"
