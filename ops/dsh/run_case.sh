#!/usr/bin/env bash
set -euo pipefail

workspace=${1:?workspace mount}
prompt_file=${2:?prompt file}
output_dir=${3:?output directory}
quarter_image=${4:?test image}
network_name=${5:?internal network}
contract_path=${6:?bounded-read contract path}
contract_sha256=${7:?bounded-read contract sha256}
: "${DSH_IMAGE:?DSH_IMAGE must be pinned by the operator}"
: "${DSH_IMAGE_DIGEST:?DSH_IMAGE_DIGEST must match the preregistered image digest}"
: "${VLLM_CONTAINER:=benchme-qwen38}"
: "${DSH_PROFILE:?DSH_PROFILE must be supplied}"
: "${DSH_FAMILY:=alternate}"
readonly EXPECTED_DSH_IMAGE_DIGEST="sha256:f4a91f67e02ddac14fe7f9e0fd11d9e655470ebafcf1f404476e4cbe294134e3"
case "$DSH_IMAGE" in
  *@$EXPECTED_DSH_IMAGE_DIGEST) ;;
  *) echo "DSH_IMAGE must be the preregistered digest $EXPECTED_DSH_IMAGE_DIGEST" >&2; exit 2 ;;
esac
if test "$DSH_IMAGE_DIGEST" != "$EXPECTED_DSH_IMAGE_DIGEST"; then
  echo "DSH_IMAGE_DIGEST does not match the preregistered image digest" >&2
  exit 2
fi
case "$DSH_FAMILY" in
  alternate|semantic) ;;
  *) echo 'DSH_FAMILY must be alternate or semantic' >&2; exit 2 ;;
esac
readonly DSH_JS_ENTRYPOINT="/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/bin.js"
readonly BENCHME_LOCAL_VLLM_NOAUTH="benchme-local-vllm-noauth"
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)

test -d "$workspace"
test -f "$prompt_file"
test -d "$output_dir"
test "$contract_path" = "$output_dir/bounded-read.json"
test -f "$contract_path"
test ! -L "$contract_path"
test "$(find "$output_dir" -mindepth 1 -maxdepth 1 -print | wc -l)" -eq 1
test "$(find "$output_dir" -mindepth 1 -maxdepth 1 -print -quit)" = "$contract_path"
test "$(sha256sum "$contract_path" | awk '{print $1}')" = "$contract_sha256"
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
preflight_script=$(mktemp "$output_dir/.benchme-bounded-preflight-XXXXXX.mjs")
cat > "$preflight_script" <<'NODE'
import { readFile } from 'node:fs/promises'
import { BoundedReadController, validateBoundedReadContract } from 'file:///usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-bounded-read-core.mjs'
const contract = JSON.parse(await readFile('/evidence/bounded-read.json', 'utf8'))
validateBoundedReadContract(contract, { requireFinalIdentity: true })
await BoundedReadController.open('/workspace', contract)
NODE
set +e
docker run --rm --network none --read-only --user 1000:1000 \
  -v "$workspace:/workspace:ro" \
  -v "$output_dir:/evidence:ro" \
  -v "$contract_path:/evidence/bounded-read.json:ro" \
  -v "$preflight_script:/preflight.mjs:ro" \
  -v "$script_dir/benchme-bounded-read-core.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-bounded-read-core.mjs:ro" \
  --entrypoint node "$DSH_IMAGE" /preflight.mjs
preflight_status=$?
rm -f -- "$preflight_script"
status=$preflight_status
if test "$preflight_status" -eq 0; then
  timeout --signal=KILL 900s docker run --rm \
    --name "$run_name" \
    --workdir /workspace \
    --user 1000:1000 \
    --network "$network_name" \
    --cap-drop=ALL --security-opt=no-new-privileges --read-only \
    --pids-limit=512 --memory=8g --tmpfs /tmp:rw,noexec,nosuid,size=1g \
    -v "$workspace:/workspace:rw" \
    -v "$output_dir:/evidence:rw" \
    -v "$contract_path:/evidence/bounded-read.json:ro" \
    -v "$script_dir/benchme-budget-core.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-budget-core.mjs:ro" \
    -v "$script_dir/benchme-bounded-read-core.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-bounded-read-core.mjs:ro" \
    -v "$script_dir/benchme-budget-plugin.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-budget-plugin.mjs:ro" \
    -v "$prompt_file:/evidence/prompt:ro" \
    -v "$DSH_PROFILE:/evidence/profile:ro" \
    -e HOME=/evidence/home -e DSH_HOME=/evidence/dsh-home \
    -e BENCHME_LOCAL_VLLM_NOAUTH=benchme-local-vllm-noauth \
    -e BENCHME_BOUNDED_READ_CONTRACT=/evidence/bounded-read.json \
    -e BENCHME_BOUNDED_READ_CONTRACT_SHA256="$contract_sha256" \
    -e BENCHME_DSH_FAMILY="$BENCHME_DSH_FAMILY" \
    --entrypoint node "$DSH_IMAGE" --expose-internals "$DSH_JS_ENTRYPOINT" \
    --profile headless --patch /evidence/profile -- "$(<"$prompt_file")"
  status=$?
fi
set -e

# Keep uncompressed DSH sessions as primary evidence before any parser runs.
raw_dir="$output_dir/raw-sessions"
mkdir -p "$raw_dir"
if test -d "$output_dir/dsh-home/sessions"; then
  cp -a -- "$output_dir/dsh-home/sessions"/. "$raw_dir"/
fi
script_path=$(mktemp "$output_dir/.benchme-node-XXXXXX.mjs")
cat > "$script_path" <<'NODE'
import { readdir, readFile, stat, writeFile } from 'node:fs/promises'
import { createHash } from 'node:crypto'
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
const contractPath = join(output, 'bounded-read.json')
const contractBytes = await readFile(contractPath)
const contractSha256 = createHash('sha256').update(contractBytes).digest('hex')
const contract = JSON.parse(contractBytes.toString('utf8'))
if (contractSha256 !== process.env.BOUNDED_READ_CONTRACT_SHA256) throw new Error('bounded-read contract hash mismatch during finalization')
await writeFile(join(output, 'terminal.json'), JSON.stringify({
  schema_version: 1,
  status: complete ? 'complete' : 'apparatus',
  terminal: complete,
  exit_code: Number(process.env.EXIT_CODE),
  family: process.env.DSH_RUN_FAMILY,
  bounded_read_contract_sha256: contractSha256,
  bounded_read_case_id: contract.identity?.case_id ?? null,
  case_identity: contract.identity ?? null,
  raw_session_files: files.sort(),
  nonempty_raw_session_files: nonempty.sort(),
}) + '\n')
NODE
set +e
docker run --rm --network none --read-only \
  -v "$output_dir:/evidence:rw" \
  -v "$contract_path:/evidence/bounded-read.json:ro" \
  -v "$script_path:/script.mjs:ro" \
  -e OUTPUT_DIR=/evidence -e "EXIT_CODE=$status" -e "DSH_RUN_FAMILY=$DSH_FAMILY" \
  -e "BOUNDED_READ_CONTRACT_SHA256=$contract_sha256" \
  --entrypoint node "$DSH_IMAGE" /script.mjs
finalizer_status=$?
set -e
rm -f -- "$script_path"
if test "$finalizer_status" -ne 0; then exit 2; fi
exit "$status"
