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

network_kind=$(printf '%s' "$network_name" | tr '[:upper:]' '[:lower:]')
case "$network_kind" in
  host|bridge|none) echo "refusing non-private Docker network: $network_name" >&2; exit 2 ;;
esac
network_internal=$(docker network inspect --format '{{.Internal}}' "$network_name" 2>/dev/null) || {
  echo "required existing Docker network not found: $network_name" >&2
  exit 2
}
if test "$network_internal" != "true"; then
  echo "Docker network is not internal: $network_name" >&2
  exit 2
fi
vllm_networks=$(docker inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{"\n"}}{{end}}' "$VLLM_CONTAINER" 2>/dev/null) || {
  echo "vLLM container membership could not be inspected: $VLLM_CONTAINER" >&2
  exit 2
}
if ! printf '%s\n' "$vllm_networks" | grep -Fx -- "$network_name" >/dev/null; then
  echo "vLLM container is not attached to internal network: $network_name" >&2
  exit 2
fi
mkdir -p "$output_dir/dsh-home" "$output_dir/home"
chown -R -- 1000:1000 "$workspace" "$output_dir/dsh-home" "$output_dir/home"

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
  -e BENCHME_BOUNDED_READ_CONTRACT=/evidence/bounded-read.json \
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
run_terminal_finalizer() {
  if command -v node >/dev/null 2>&1 && node --version >/dev/null 2>&1; then
    node --input-type=module
  else
    local script_path
    script_path=$(mktemp "$output_dir/.benchme-node-XXXXXX.mjs")
    cat > "$script_path"
    local finalizer_status
    if docker run --rm --network none --read-only \
      -v "$output_dir:/evidence:rw" \
      -v "$script_path:/script.mjs:ro" \
      -e OUTPUT_DIR=/evidence -e "EXIT_CODE=$status" -e "DSH_RUN_FAMILY=$DSH_FAMILY" \
      --entrypoint node "$DSH_IMAGE" /script.mjs; then
      finalizer_status=0
    else
      finalizer_status=$?
    fi
    rm -f -- "$script_path"
    return "$finalizer_status"
  fi
}
OUTPUT_DIR="$output_dir" EXIT_CODE="$status" DSH_RUN_FAMILY="$DSH_FAMILY" run_terminal_finalizer <<'NODE'
import { readdir, stat, writeFile } from 'node:fs/promises'
import { join, relative } from 'node:path'

const output = process.env.OUTPUT_DIR
const rawRoot = join(output, 'raw-sessions')
const files = []
async function collect(directory) {
  let entries = []
  try { entries = await readdir(directory, { withFileTypes: true }) } catch { return }
  for (const entry of entries) {
    const full = join(directory, entry.name)
    if (entry.isDirectory()) await collect(full)
    else if (entry.isFile()) files.push(relative(output, full).replaceAll('\\', '/'))
  }
}
await collect(rawRoot)
const nonempty = []
for (const file of files) {
  if ((await stat(join(output, file))).size > 0) nonempty.push(file)
}
const complete = Number(process.env.EXIT_CODE) === 0 && nonempty.length > 0
await writeFile(join(output, 'terminal.json'), JSON.stringify({
  schema_version: 1,
  status: complete ? 'complete' : 'apparatus',
  terminal: complete,
  exit_code: Number(process.env.EXIT_CODE),
  family: process.env.DSH_RUN_FAMILY,
  raw_session_files: files.sort(),
  nonempty_raw_session_files: nonempty.sort(),
}) + '\n')
NODE
exit "$status"
