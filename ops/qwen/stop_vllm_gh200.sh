#!/usr/bin/env bash
set -euo pipefail
if (( EUID != 0 )); then
  printf 'ERROR: run as root: sudo -n bash %s\n' "$0" >&2
  exit 1
fi
umask 077

readonly CONTAINER_NAME="benchme-qwen38"

die() {
  printf 'ERROR: %s\n' "$*" >&2
  exit 1
}

if ! sudo docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
  printf 'container is already absent: %s\n' "$CONTAINER_NAME"
  exit 0
fi

STATE="$(sudo docker container inspect --format '{{.State.Status}}' "$CONTAINER_NAME")"
case "$STATE" in
  running|restarting|paused)
    sudo docker stop --time 30 "$CONTAINER_NAME"
    ;;
  created|exited|dead)
    printf 'container is not running: %s (state=%s)\n' "$CONTAINER_NAME" "$STATE"
    ;;
  *)
    die "refusing to act on unexpected container state: $STATE"
    ;;
esac

printf 'container stopped or inactive: %s\n' "$CONTAINER_NAME"
