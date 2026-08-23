#!/usr/bin/env bash
set -euo pipefail

jobs=${1:?usage: run_batch.sh JOBS MANIFEST OUTPUT_ROOT}
manifest=${2:?usage: run_batch.sh JOBS MANIFEST OUTPUT_ROOT}
output_root=${3:?usage: run_batch.sh JOBS MANIFEST OUTPUT_ROOT}
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
run_case_command=${RUN_CASE_COMMAND:-"$script_dir/run_case.sh"}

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
MANIFEST_PATH="$manifest" NORMALIZED_PATH="$tmp_root/manifest.tsv" node --input-type=module <<'NODE'
import { readFileSync, writeFileSync } from 'node:fs'

const input = readFileSync(process.env.MANIFEST_PATH, 'utf8')
const rows = []
const ids = new Set()
for (const [index, raw] of input.split(/\r?\n/).entries()) {
  if (!raw.trim()) continue
  let item
  try { item = JSON.parse(raw) } catch (error) { throw new Error(`manifest line ${index + 1} is not JSON`) }
  for (const field of ['case_id', 'workspace', 'prompt_file']) {
    if (typeof item[field] !== 'string' || item[field].length === 0) throw new Error(`manifest line ${index + 1} missing ${field}`)
  }
  if (ids.has(item.case_id)) throw new Error(`duplicate case_id: ${item.case_id}`)
  ids.add(item.case_id)
  const values = [item.case_id, item.workspace, item.prompt_file, item.quarter_image ?? '', item.network_name ?? '']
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
  local index=$1 encoded_id=$2 encoded_workspace=$3 encoded_prompt=$4 encoded_image=$5 encoded_network=$6
  local case_id workspace prompt_file quarter_image network_name case_root staged_workspace evidence_root exit_code terminal
  case_id=$(decode "$encoded_id")
  workspace=$(decode "$encoded_workspace")
  prompt_file=$(decode "$encoded_prompt")
  quarter_image=$(decode "$encoded_image")
  network_name=$(decode "$encoded_network")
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
    set +e
    bash "$run_case_command" "$staged_workspace" "$prompt_file" "$evidence_root" "$quarter_image" "$network_name" >"$case_root/launcher.stdout" 2>"$case_root/launcher.stderr"
    exit_code=$?
    set -e
  fi
  terminal=false
  if test -f "$evidence_root/terminal.json"; then terminal=true; else echo "case $case_id missing terminal record" >&2; fi
  CASE_RESULT="$case_root/result.json" CASE_ID="$case_id" EXIT_CODE="$exit_code" TERMINAL="$terminal" WORKSPACE_ROOT="$staged_workspace" EVIDENCE_ROOT="$evidence_root" node --input-type=module <<'NODE'
import { writeFileSync } from 'node:fs'
writeFileSync(process.env.CASE_RESULT, JSON.stringify({
  case_id: process.env.CASE_ID,
  attempts: 1,
  exit_code: Number(process.env.EXIT_CODE),
  terminal_record: process.env.TERMINAL === 'true',
  workspace_root: process.env.WORKSPACE_ROOT,
  evidence_root: process.env.EVIDENCE_ROOT,
}) + '\n')
NODE
}

while IFS=$'\t' read -r index encoded_id encoded_workspace encoded_prompt encoded_image encoded_network; do
  run_one "$index" "$encoded_id" "$encoded_workspace" "$encoded_prompt" "$encoded_image" "$encoded_network" &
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
AGGREGATE_PATH="$output_root/aggregate.json" NORMALIZED_PATH="$tmp_root/manifest.tsv" CASES_PATH="$output_root/cases" BATCH_JOBS="$jobs" node --input-type=module <<'NODE'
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
