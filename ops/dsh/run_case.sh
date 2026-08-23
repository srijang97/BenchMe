#!/usr/bin/env bash
set -euo pipefail

workspace=${1:?workspace mount}
prompt_file=${2:?prompt file}
output_dir=${3:?output directory}
quarter_image=${4:?test image}
network_name=${5:?internal network}
: "${DSH_IMAGE:?DSH_IMAGE must be pinned by the operator}"
: "${VLLM_CONTAINER:=benchme-qwen38}"
: "${DSH_PROFILE:?DSH_PROFILE must be supplied}"
: "${DSH_FAMILY:=alternate}"
case "$DSH_FAMILY" in
  alternate|semantic) ;;
  *) echo 'DSH_FAMILY must be alternate or semantic' >&2; exit 2 ;;
esac
readonly DSH_JS_ENTRYPOINT="/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/bin.js"
readonly BENCHME_LOCAL_VLLM_NOAUTH="benchme-local-vllm-noauth"

test -d "$workspace"
test -f "$prompt_file"
test -d "$output_dir"
test "$(find "$output_dir" -mindepth 1 -maxdepth 1 -print -quit)" = ""
test -f "$DSH_PROFILE"
mkdir -p "$output_dir/dsh-home" "$output_dir/home"
chown -R -- 1000:1000 "$workspace" "$output_dir/dsh-home" "$output_dir/home"
docker network inspect "$network_name" >/dev/null 2>&1 || docker network create --internal "$network_name" >/dev/null
docker network connect "$network_name" "$VLLM_CONTAINER" >/dev/null 2>&1 || true

export DSH_TELEMETRY_DISABLED=1
export BENCHME_DSH_FAMILY="$DSH_FAMILY"
run_name="benchme-dsh-$(basename -- "$output_dir")-$$"
set +e
timeout --signal=KILL 900s docker run --rm \
  --name "$run_name" \
  --workdir /workspace \
  --user 1000:1000 \
  --network "$network_name" \
  --cap-drop=ALL --security-opt=no-new-privileges --read-only \
  --pids-limit=512 --memory=8g --tmpfs /tmp:rw,noexec,nosuid,size=1g \
  -v "$workspace:/workspace:rw" \
  -v "$output_dir:/evidence:rw" \
  -v "$prompt_file:/evidence/prompt:ro" \
  -v "$DSH_PROFILE:/evidence/profile:ro" \
  -e HOME=/evidence/home -e DSH_HOME=/evidence/dsh-home \
  -e BENCHME_LOCAL_VLLM_NOAUTH=benchme-local-vllm-noauth \
  -e BENCHME_DSH_FAMILY="$BENCHME_DSH_FAMILY" \
  --entrypoint node "$DSH_IMAGE" --expose-internals "$DSH_JS_ENTRYPOINT" \
  --profile headless --patch /evidence/profile -- "$(<"$prompt_file")"
status=$?
set -e

# Keep uncompressed DSH sessions as primary evidence before any parser runs.
raw_dir="$output_dir/raw-sessions"
mkdir -p "$raw_dir"
if test -d "$output_dir/dsh-home/sessions"; then
  cp -a -- "$output_dir/dsh-home/sessions"/. "$raw_dir"/
fi
printf '{"exit_code":%s,"family":"%s","raw_session_dir":"raw-sessions"}\n' \
  "$status" "$DSH_FAMILY" > "$output_dir/terminal.json"
exit "$status"
