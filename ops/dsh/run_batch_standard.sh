#!/usr/bin/env bash
set -euo pipefail
jobs=${1:?usage: run_batch_standard.sh JOBS MANIFEST OUTPUT_ROOT}; manifest=${2:?manifest}; output_root=${3:?output}
case "$jobs" in 1|2|4) ;; *) echo 'jobs must be one of 1, 2, or 4' >&2; exit 2 ;; esac
test -f "$manifest"; test ! -e "$output_root"; mkdir -p "$output_root/cases"
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P); normalized="$output_root/.manifest.tsv"
run_case_command=${RUN_CASE_COMMAND:-"$script_dir/run_case_standard.sh"}
run_python(){
  if test -n "${PYTHON_COMMAND:-}"; then "$PYTHON_COMMAND" "$@"
  elif test -x /usr/bin/python3; then /usr/bin/python3 "$@"
  elif command -v py >/dev/null 2>&1; then py -3 "$@"
  else python3 "$@"
  fi
}
MANIFEST="$manifest" NORMALIZED="$normalized" APPROVED_ROOTS="${BENCHME_APPROVED_ROOTS:?BENCHME_APPROVED_ROOTS must name approved absolute roots}" run_python - <<'PY'
import base64, hashlib, json, os, pathlib, re

def native_path(value):
    if os.name == 'nt' and re.match(r'^/[A-Za-z](?:/|$)', value):
        return value[1].upper() + ':' + value[2:]
    return value

roots = [pathlib.Path(native_path(value)).resolve(strict=True) for value in os.environ['APPROVED_ROOTS'].split(';')]

def safe(value, kind):
    if not isinstance(value, str) or not value.startswith('/'):
        raise ValueError(f'{kind} must be absolute')
    candidate = pathlib.Path(native_path(value))
    real = candidate.resolve(strict=True)
    if candidate.is_symlink() or not any(real == root or root in real.parents for root in roots):
        raise ValueError(f'{kind} outside approved roots or symlink')
    if kind == 'workspace' and not real.is_dir():
        raise ValueError('workspace must be a directory')
    if kind != 'workspace' and not real.is_file():
        raise ValueError(f'{kind} must be a regular file')
    return value

rows, ids = [], set()
for line_number, line in enumerate(pathlib.Path(os.environ['MANIFEST']).read_text(encoding='utf-8').splitlines(), 1):
    if not line.strip():
        continue
    try:
        item = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ValueError(f'manifest line {line_number} is not JSON') from exc
    required = ('case_id', 'workspace', 'prompt_file', 'allowlist_file', 'network_name', 'image', 'allowlist_sha256')
    for key in required:
        if not isinstance(item.get(key), str) or not item[key]:
            raise ValueError(f'manifest line {line_number} missing {key}')
    if item.get('family') == 'semantic':
        for key in ('buggy_tree_sha256', 'gold_tree_sha256', 'reference_patch_file', 'reference_patch_sha256'):
            if not isinstance(item.get(key), str) or not item[key]:
                raise ValueError(f'manifest line {line_number} missing semantic {key}')
    if not re.fullmatch(r'[0-9a-f]{64}', item['allowlist_sha256']):
        raise ValueError(f'manifest line {line_number} invalid allowlist hash')
    if item['case_id'] in ids:
        raise ValueError(f"duplicate case_id: {item['case_id']}")
    ids.add(item['case_id'])
    workspace = safe(item['workspace'], 'workspace')
    prompt = safe(item['prompt_file'], 'prompt_file')
    allow = safe(item['allowlist_file'], 'allowlist_file')
    allow_bytes = pathlib.Path(native_path(allow)).read_bytes()
    if not allow_bytes or b'\0' in allow_bytes:
        raise ValueError(f'manifest line {line_number} empty/invalid allowlist')
    allow_text = allow_bytes.decode('utf-8')
    if hashlib.sha256(allow_bytes).hexdigest() != item['allowlist_sha256']:
        raise ValueError(f'manifest line {line_number} allowlist hash mismatch')
    if item.get('family') == 'semantic':
        reference = safe(item['reference_patch_file'], 'reference_patch_file')
        reference_bytes = pathlib.Path(native_path(reference)).read_bytes()
        if hashlib.sha256(reference_bytes).hexdigest() != item['reference_patch_sha256']:
            raise ValueError(f'manifest line {line_number} reference patch hash mismatch')
    paths = [value for value in allow_text.splitlines() if value]
    if len(paths) != len(set(paths)) or any('\\' in value or value.startswith('/') or '..' in value.split('/') or any(part.startswith('.') for part in value.split('/')) for value in paths):
        raise ValueError('allowlist paths must be unique canonical POSIX source paths')
    values = (
        item['case_id'], workspace, prompt, item['network_name'], item['image'], allow,
        item['allowlist_sha256'], item.get('family') or 'alternate', item.get('buggy_tree_sha256') or '',
        item.get('gold_tree_sha256') or '', item.get('reference_patch_file') or '', item.get('reference_patch_sha256') or '',
    )
    rows.append('\t'.join(base64.b64encode(value.encode()).decode() for value in values))
if not rows:
    raise ValueError('manifest has no cases')
pathlib.Path(os.environ['NORMALIZED']).write_text(''.join(f'{index}\t{row}\n' for index, row in enumerate(rows)), encoding='utf-8')
PY
decode(){ printf '%s' "$1" | base64 --decode; }
run_one(){ local i=$1 id=$2 ws=$3 prompt=$4 net=$5 image=$6 allow=$7 allowhash=$8 family=$9 buggy=${10} gold=${11} patch=${12} patchhash=${13}; local root="$output_root/cases/$(printf '%04d' "$i")"; mkdir -p "$root/evidence"; local staged="$root/workspace"; mkdir "$staged"; cp -a -- "$(decode "$ws")"/. "$staged"/; local rc=0; DSH_FAMILY="$(decode "$family")" DSH_ALLOWLIST_SHA256="$(decode "$allowhash")" DSH_BUGGY_TREE_SHA256="$(decode "$buggy")" DSH_GOLD_TREE_SHA256="$(decode "$gold")" DSH_REFERENCE_PATCH_FILE="$(decode "$patch")" DSH_REFERENCE_PATCH_SHA256="$(decode "$patchhash")" bash "$run_case_command" "$staged" "$(decode "$prompt")" "$root/evidence" "$(decode "$image")" "$(decode "$net")" "$(decode "$allow")" >"$root/launcher.stdout" 2>"$root/launcher.stderr" || rc=$?; CASE_ID="$(decode "$id")" ROOT="$root" RC="$rc" run_python - <<'PY'
import json, os, pathlib, sys
root = pathlib.Path(os.environ['ROOT'])
case_id, rc, terminal, error = os.environ['CASE_ID'], int(os.environ['RC']), None, None
try:
    terminal = json.loads((root / 'evidence' / 'terminal.json').read_text(encoding='utf-8'))
except (OSError, json.JSONDecodeError):
    error = 'missing or malformed terminal.json'
if error is None and (terminal.get('schema_version') != 1 or not isinstance(terminal.get('raw_session_files'), list) or not terminal['raw_session_files'] or terminal.get('exit_code') != rc):
    error = 'invalid terminal/evidence record'
(root / 'result.json').write_text(json.dumps({'case_id': case_id, 'exit_code': rc, 'terminal_record': error is None, 'validation_error': error, 'terminal': terminal}, separators=(',', ':')) + '\n', encoding='utf-8')
raise SystemExit(2 if error else 0)
PY
return "$rc"; }
failed=0; pids=(); while IFS=$'\t' read -r i id ws prompt net image allow allowhash family buggy gold patch patchhash; do run_one "$i" "$id" "$ws" "$prompt" "$net" "$image" "$allow" "$allowhash" "$family" "$buggy" "$gold" "$patch" "$patchhash" & pids+=("$!"); if ((${#pids[@]}>=jobs)); then wait "${pids[0]}" || failed=1; pids=("${pids[@]:1}"); fi; done < "$normalized"; for p in "${pids[@]}"; do wait "$p" || failed=1; done
CASES="$output_root/cases" OUT="$output_root/aggregate.json" JOBS="$jobs" run_python - <<'PY'
import json, os, pathlib
root = pathlib.Path(os.environ['CASES'])
cases = [json.loads((path / 'result.json').read_text(encoding='utf-8')) for path in sorted(root.iterdir()) if path.is_dir() and path.name.isdigit()]
all_terminal = all(item.get('terminal_record') is True for item in cases)
ok = all_terminal and all(item.get('exit_code') == 0 for item in cases)
pathlib.Path(os.environ['OUT']).write_text(json.dumps({'jobs': int(os.environ['JOBS']), 'attempts_per_case': 1, 'all_terminal_records': all_terminal, 'cases': cases}, indent=2) + '\n', encoding='utf-8')
raise SystemExit(0 if ok else 2)
PY
test "$failed" -eq 0
