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

readonly SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
readonly CONTAINER_NAME="benchme-qwen38"

"$SCRIPT_DIR/stop_vllm_gh200.sh"

if sudo docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
  sudo docker rm "$CONTAINER_NAME"
fi

exec "$SCRIPT_DIR/run_vllm_gh200.sh"
