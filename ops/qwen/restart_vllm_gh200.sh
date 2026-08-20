#!/usr/bin/env bash
set -euo pipefail
umask 077

readonly SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
readonly CONTAINER_NAME="benchme-qwen38"

"$SCRIPT_DIR/stop_vllm_gh200.sh"

if sudo docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
  sudo docker rm "$CONTAINER_NAME"
fi

exec "$SCRIPT_DIR/run_vllm_gh200.sh"
