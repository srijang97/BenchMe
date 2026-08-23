#!/usr/bin/env bash
set -euo pipefail
jobs=${1:?usage: run_batch_standard.sh JOBS MANIFEST OUTPUT_ROOT}; manifest=${2:?manifest}; output_root=${3:?output}
case "$jobs" in 1|2|4) ;; *) echo 'jobs must be one of 1, 2, or 4' >&2; exit 2 ;; esac
test -f "$manifest"; test ! -e "$output_root"; mkdir -p "$output_root/cases"
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P); normalized="$output_root/.manifest.tsv"
MANIFEST="$manifest" NORMALIZED="$normalized" node --input-type=module <<'NODE'
import { readFileSync, writeFileSync } from 'node:fs'
const input=readFileSync(process.env.MANIFEST,'utf8'), ids=new Set(), rows=[]
for (const [i,line] of input.split(/\r?\n/).entries()) { if (!line.trim()) continue; let x; try { x=JSON.parse(line) } catch { throw Error(`manifest line ${i+1} is not JSON`) }
  for (const k of ['case_id','workspace','prompt_file','network_name','image','allowlist_sha256']) if (typeof x[k] !== 'string' || !x[k]) throw Error(`manifest line ${i+1} missing ${k}`)
  if (!/^[0-9a-f]{64}$/.test(x.allowlist_sha256)) throw Error(`manifest line ${i+1} invalid allowlist hash`)
  if (ids.has(x.case_id)) throw Error(`duplicate case_id: ${x.case_id}`); ids.add(x.case_id)
  for (const k of ['workspace','prompt_file']) if (x[k].includes('..') || x[k].startsWith('/') || /^[A-Za-z]:/.test(x[k])) throw Error(`manifest line ${i+1} unsafe path`)
  rows.push([x.case_id,x.workspace,x.prompt_file,x.network_name,x.image,x.allowlist_sha256,x.family??'alternate'].map(v=>Buffer.from(v).toString('base64')).join('\t')) }
if (!rows.length) throw Error('manifest has no cases'); writeFileSync(process.env.NORMALIZED, rows.map((x,i)=>`${i}\t${x}`).join('\n')+'\n')
NODE
decode(){ printf '%s' "$1" | base64 --decode; }
run_one(){ local i=$1 id=$2 ws=$3 prompt=$4 net=$5 image=$6 allow=$7 family=$8; local root="$output_root/cases/$(printf '%04d' "$i")"; mkdir -p "$root/evidence"; local staged="$root/workspace"; mkdir "$staged"; cp -a -- "$(decode "$ws")"/. "$staged"/; local rc=0; DSH_FAMILY="$(decode "$family")" DSH_ALLOWED_WRITE_PATHS="$(decode "$allow")" "$script_dir/run_case_standard.sh" "$staged" "$(decode "$prompt")" "$root/evidence" "$(decode "$image")" "$(decode "$net")" >"$root/launcher.stdout" 2>"$root/launcher.stderr" || rc=$?; CASE_ID="$(decode "$id")" ROOT="$root" RC="$rc" node --input-type=module <<'NODE'
import { readFileSync, writeFileSync } from 'node:fs'; import { join } from 'node:path'
const root=process.env.ROOT, id=process.env.CASE_ID, rc=Number(process.env.RC); let t=null, err=null; try { t=JSON.parse(readFileSync(join(root,'evidence','terminal.json'))) } catch { err='missing or malformed terminal.json' }
if (!err && (t.schema_version!==1 || !Array.isArray(t.raw_session_files) || !t.raw_session_files.length || t.exit_code!==rc)) err='invalid terminal/evidence record'
writeFileSync(join(root,'result.json'), JSON.stringify({case_id:id,exit_code:rc,terminal_record:!err,validation_error:err,terminal:t})+'\n'); if(err) process.exitCode=2
NODE
return "$rc"; }
failed=0; pids=(); while IFS=$'\t' read -r i id ws prompt net image allow family; do run_one "$i" "$id" "$ws" "$prompt" "$net" "$image" "$allow" "$family" & pids+=("$!"); if ((${#pids[@]}>=jobs)); then wait "${pids[0]}" || failed=1; pids=("${pids[@]:1}"); fi; done < "$normalized"; for p in "${pids[@]}"; do wait "$p" || failed=1; done
CASES="$output_root/cases" OUT="$output_root/aggregate.json" JOBS="$jobs" node --input-type=module <<'NODE'
import { readdirSync,readFileSync,writeFileSync } from 'node:fs'; import { join } from 'node:path'
const cases=readdirSync(process.env.CASES).filter(x=>/^\d+$/.test(x)).sort().map(x=>JSON.parse(readFileSync(join(process.env.CASES,x,'result.json')))); const ok=cases.every(x=>x.terminal_record&&x.exit_code===0); writeFileSync(process.env.OUT,JSON.stringify({jobs:Number(process.env.JOBS),attempts_per_case:1,all_terminal_records:cases.every(x=>x.terminal_record),cases},null,2)+'\n'); if(!ok) process.exitCode=2
NODE
test "$failed" -eq 0
