#!/usr/bin/env bash
set -euo pipefail

jobs=${1:?usage: run_batch.sh JOBS MANIFEST OUTPUT_ROOT}
manifest=${2:?usage: run_batch.sh JOBS MANIFEST OUTPUT_ROOT}
output_root=${3:?usage: run_batch.sh JOBS MANIFEST OUTPUT_ROOT}
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
run_case_command=${RUN_CASE_COMMAND:-"$script_dir/run_case.sh"}

run_node() {
  if command -v node >/dev/null 2>&1 && node --version >/dev/null 2>&1; then
    node --input-type=module
    return
  fi
  : "${DSH_IMAGE:?DSH_IMAGE must be supplied when host node is unavailable}"
  local path_hint=${MANIFEST_PATH:-${AGGREGATE_PATH:-$output_root}}
  local mount_root
  mount_root=$(cd -- "$(dirname -- "$path_hint")" && pwd -P)
  local env_args=()
  local name
  for name in MANIFEST_PATH NORMALIZED_PATH AGGREGATE_PATH CASES_PATH BATCH_JOBS CASE_RESULT CASE_ID EXIT_CODE WORKSPACE_ROOT EVIDENCE_ROOT BOUNDED_READ_CORE_PATH; do
    if [[ -n "${!name+x}" ]]; then
      env_args+=("-e" "$name=${!name}")
    fi
  done
  local script_path
  script_path=$(mktemp "$mount_root/.benchme-node-XXXXXX.mjs")
  cat > "$script_path"
  local status
  if docker run --rm --network none --read-only --user 0:0 \
    -v "$mount_root:$mount_root:rw" \
    -v "$script_dir:$script_dir:ro" \
    "${env_args[@]}" \
    --entrypoint node "$DSH_IMAGE" "$script_path"; then
    status=0
  else
    status=$?
  fi
  rm -f -- "$script_path"
  return "$status"
}

case "$jobs" in
  1|2|4) ;;
  *) echo 'jobs must be one of 1, 2, or 4' >&2; exit 2 ;;
esac
test -f "$manifest" || { echo "manifest not found: $manifest" >&2; exit 2; }
if test -e "$output_root" && test -n "$(find "$output_root" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)"; then
  echo "output root must be new and empty: $output_root" >&2
  exit 2
fi
mkdir -p "$output_root"

tmp_root="$output_root/.batch-tmp-$$"
mkdir "$tmp_root"
trap 'rm -rf -- "$tmp_root"' EXIT

# Normalize JSONL once, preserving input order and avoiding jq as an extra
# operator dependency. Every case is validated before any case is launched.
MANIFEST_PATH="$manifest" NORMALIZED_PATH="$tmp_root/manifest.tsv" BOUNDED_READ_CORE_PATH="$script_dir/benchme-bounded-read-core.mjs" run_node <<'NODE'
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync, lstatSync } from 'node:fs'
import { pathToFileURL } from 'node:url'

const { validateBoundedReadContract } = await import(pathToFileURL(process.env.BOUNDED_READ_CORE_PATH).href)
const hostPath = (value) => process.platform === 'win32' && /^\/[A-Za-z]\//.test(value)
  ? `${value[1].toUpperCase()}:${value.slice(2).replaceAll('/', '\\')}`
  : value

const input = readFileSync(process.env.MANIFEST_PATH, 'utf8')
const rows = []
const ids = new Set()
for (const [index, raw] of input.split(/\r?\n/).entries()) {
  if (!raw.trim()) continue
  let item
  try { item = JSON.parse(raw) } catch (error) { throw new Error(`manifest line ${index + 1} is not JSON`) }
  for (const field of ['case_id', 'workspace', 'prompt_file', 'bounded_read_contract_path', 'bounded_read_contract_sha256']) {
    if (typeof item[field] !== 'string' || item[field].length === 0) throw new Error(`manifest line ${index + 1} missing ${field}`)
  }
  if (!/^[0-9a-f]{64}$/.test(item.bounded_read_contract_sha256)) throw new Error(`manifest line ${index + 1} bounded-read contract hash is invalid`)
  const contractPath = hostPath(item.bounded_read_contract_path)
  const contractStat = lstatSync(contractPath)
  if (!contractStat.isFile() || contractStat.isSymbolicLink()) throw new Error(`manifest line ${index + 1} bounded-read contract must be a regular file`)
  const contractBytes = readFileSync(contractPath)
  if (createHash('sha256').update(contractBytes).digest('hex') !== item.bounded_read_contract_sha256) throw new Error(`manifest line ${index + 1} bounded-read contract hash mismatch`)
  const contract = JSON.parse(contractBytes.toString('utf8'))
  const validatedContract = validateBoundedReadContract(contract, { requireFinalIdentity: true })
  if (validatedContract.identity.case_id !== item.case_id) throw new Error(`manifest line ${index + 1} case identity mismatch`)
  if (ids.has(item.case_id)) throw new Error(`duplicate case_id: ${item.case_id}`)
  ids.add(item.case_id)
  const values = [item.case_id, item.workspace, item.prompt_file, item.quarter_image ?? '', item.network_name ?? '', item.bounded_read_contract_path, item.bounded_read_contract_sha256]
  rows.push(values.map((value) => Buffer.from(value, 'utf8').toString('base64')).join('\t'))
}
if (rows.length === 0) throw new Error('manifest has no cases')
writeFileSync(process.env.NORMALIZED_PATH, rows.map((row, index) => `${index}\t${row}`).join('\n') + '\n')
NODE

mkdir -p "$output_root/cases"
pids=()
batch_failed=0

decode() { printf '%s' "$1" | base64 --decode; }

run_one() {
  local index=$1 encoded_id=$2 encoded_workspace=$3 encoded_prompt=$4 encoded_image=$5 encoded_network=$6 encoded_contract=$7 encoded_contract_sha=$8
  local case_id workspace prompt_file quarter_image network_name bounded_contract bounded_contract_sha case_root staged_workspace evidence_root exit_code terminal
  case_id=$(decode "$encoded_id")
  workspace=$(decode "$encoded_workspace")
  prompt_file=$(decode "$encoded_prompt")
  quarter_image=$(decode "$encoded_image")
  network_name=$(decode "$encoded_network")
  bounded_contract=$(decode "$encoded_contract")
  bounded_contract_sha=$(decode "$encoded_contract_sha")
  case_root="$output_root/cases/$(printf '%04d' "$index")"
  staged_workspace="$case_root/workspace"
  evidence_root="$case_root/evidence"
  mkdir -p "$case_root" "$evidence_root"
  if test -e "$staged_workspace"; then
    echo "case $case_id has a reused workspace root" >&2
    exit_code=2
  elif ! test -d "$workspace" || ! test -f "$prompt_file"; then
    echo "case $case_id has missing workspace or prompt" >&2
    exit_code=2
  else
    mkdir "$staged_workspace"
    cp -a -- "$workspace"/. "$staged_workspace"/
    cp -- "$bounded_contract" "$evidence_root/bounded-read.json"
    copied_contract_sha=$(sha256sum "$evidence_root/bounded-read.json" | awk '{print $1}')
    if test "$copied_contract_sha" != "$bounded_contract_sha"; then
      echo "case $case_id bounded-read contract copy hash mismatch" >&2
      exit_code=2
    else
      set +e
      bash "$run_case_command" "$staged_workspace" "$prompt_file" "$evidence_root" "$quarter_image" "$network_name" "$evidence_root/bounded-read.json" "$bounded_contract_sha" >"$case_root/launcher.stdout" 2>"$case_root/launcher.stderr"
      exit_code=$?
      set -e
    fi
  fi
  CASE_RESULT="$case_root/result.json" CASE_ID="$case_id" EXIT_CODE="$exit_code" WORKSPACE_ROOT="$staged_workspace" EVIDENCE_ROOT="$evidence_root" run_node <<'NODE'
import { readFileSync, statSync, writeFileSync } from 'node:fs'
import { isAbsolute, join, relative, resolve, sep } from 'node:path'

const evidence = process.env.EVIDENCE_ROOT
const result = {
  case_id: process.env.CASE_ID,
  attempts: 1,
  exit_code: Number(process.env.EXIT_CODE),
  terminal_record: false,
  terminal_status: null,
  raw_session_files: [],
  workspace_root: process.env.WORKSPACE_ROOT,
  evidence_root: evidence,
  validation_error: null,
}
const safeEvidencePath = (value) => {
  if (typeof value !== 'string' || !value || value.includes('\\') || value.startsWith('/') || /^[A-Za-z]:/.test(value)) return null
  const parts = value.split('/')
  if (parts.includes('..') || parts.some((part) => part.startsWith('.'))) return null
  const full = resolve(evidence, ...parts)
  const root = resolve(evidence)
  const rel = relative(root, full)
  return rel === '..' || rel.startsWith(`..${sep}`) || isAbsolute(rel) ? null : full
}
let terminal = null
try {
  terminal = JSON.parse(readFileSync(join(evidence, 'terminal.json'), 'utf8'))
} catch (error) {
  result.validation_error = error?.code === 'ENOENT' ? 'missing terminal record' : 'malformed terminal JSON'
}
if (result.validation_error === null) {
  result.terminal_status = terminal.status ?? null
  const listed = Array.isArray(terminal.raw_session_files) ? terminal.raw_session_files : []
  result.raw_session_files = listed
  const files = listed.map(safeEvidencePath)
  if (terminal.schema_version !== 1 || terminal.status !== 'complete' || terminal.terminal !== true || terminal.exit_code !== 0) {
    result.validation_error = 'malformed or non-complete terminal record'
  } else if (listed.length === 0) {
    result.validation_error = 'missing or empty raw session evidence'
  } else if (files.some((file) => file === null)) {
    result.validation_error = 'unsafe raw session path'
  } else if (!listed.every((item) => item.startsWith('raw-sessions/'))) {
    result.validation_error = 'raw session path outside raw-sessions'
  } else if (!files.every((file) => { try { return statSync(file).isFile() } catch { return false } })) {
    result.validation_error = 'missing raw session evidence'
  } else if (!files.some((file) => { try { return statSync(file).size > 0 } catch { return false } })) {
    result.validation_error = 'missing or empty raw session evidence'
  } else {
    result.terminal_record = true
  }
}
if (!result.terminal_record) process.stderr.write(`case ${result.case_id} ${result.validation_error}\n`)
writeFileSync(process.env.CASE_RESULT, JSON.stringify(result) + '\n')
NODE
}

while IFS=$'\t' read -r index encoded_id encoded_workspace encoded_prompt encoded_image encoded_network encoded_contract encoded_contract_sha; do
  run_one "$index" "$encoded_id" "$encoded_workspace" "$encoded_prompt" "$encoded_image" "$encoded_network" "$encoded_contract" "$encoded_contract_sha" &
  pids+=("$!")
  if (( ${#pids[@]} >= jobs )); then
    if ! wait "${pids[0]}"; then batch_failed=1; fi
    pids=("${pids[@]:1}")
  fi
done < "$tmp_root/manifest.tsv"
for pid in "${pids[@]}"; do
  if ! wait "$pid"; then batch_failed=1; fi
done

set +e
AGGREGATE_PATH="$output_root/aggregate.json" NORMALIZED_PATH="$tmp_root/manifest.tsv" CASES_PATH="$output_root/cases" BATCH_JOBS="$jobs" run_node <<'NODE'
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
const rows = readFileSync(process.env.NORMALIZED_PATH, 'utf8').trim().split(/\r?\n/)
const cases = rows.map((row) => {
  const [index] = row.split('\t')
  return JSON.parse(readFileSync(join(process.env.CASES_PATH, String(index).padStart(4, '0'), 'result.json'), 'utf8'))
})
const allTerminal = cases.every((item) => item.terminal_record)
const allZero = cases.every((item) => item.exit_code === 0)
writeFileSync(process.env.AGGREGATE_PATH, JSON.stringify({
  jobs: Number(process.env.BATCH_JOBS),
  attempts_per_case: 1,
  all_terminal_records: allTerminal,
  cases,
}, null, 2) + '\n')
if (!allTerminal) process.exitCode = 2
else if (!allZero) process.exitCode = 3
NODE
aggregate_status=$?
set -e
if test "$batch_failed" -ne 0 || test "$aggregate_status" -ne 0; then exit 1; fi
