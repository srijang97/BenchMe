#!/usr/bin/env bash
set -euo pipefail
workspace=${1:?workspace}; prompt_file=${2:?prompt}; output_dir=${3:?output}; image=${4:?image}; network=${5:?network}; allowlist_file=${6:?allowlist}
: "${DSH_IMAGE:=$image}"; : "${DSH_PROFILE:=$(cd "$(dirname "$0")" && pwd)/benchme.cordis.full-pilot.patch.yml}"
: "${DSH_FAMILY:=alternate}"
readonly EXPECTED_DSH_IMAGE_DIGEST="sha256:c3304cfddd2cd6e9d9598ebd20f3876cfcb7890881ef8d13cf542b06668e7be3"
: "${VLLM_CONTAINER:=benchme-qwen38}"
docker_command=(docker)
if ! docker info >/dev/null 2>&1; then docker_command=(sudo -n docker); fi
test -d "$workspace"; test -f "$prompt_file"; mkdir -p "$output_dir"
test -f "$allowlist_file"; test "$(sha256sum "$allowlist_file" | awk '{print $1}')" = "${DSH_ALLOWLIST_SHA256:?DSH_ALLOWLIST_SHA256 required}"
mapfile -t allowed_paths < "$allowlist_file"
test "${#allowed_paths[@]}" -gt 0
for path in "${allowed_paths[@]}"; do case "$path" in /*|*\\*|*..*|.*|*/.*) echo "invalid allowlist path: $path" >&2; exit 2 ;; esac; done
test ! -e "$output_dir/before-manifest.tsv"; test ! -e "$output_dir/terminal.json"
case "$DSH_IMAGE" in *@$EXPECTED_DSH_IMAGE_DIGEST) ;; *) echo "DSH_IMAGE must be the preregistered digest $EXPECTED_DSH_IMAGE_DIGEST" >&2; exit 2 ;; esac
case "$DSH_FAMILY" in alternate|semantic) ;; *) exit 2 ;; esac
if test "$DSH_FAMILY" = semantic; then
  test -s "${DSH_REFERENCE_PATCH_FILE:?DSH_REFERENCE_PATCH_FILE required for semantic runs}"
  test "$(sha256sum "$DSH_REFERENCE_PATCH_FILE" | awk '{print $1}')" = "${DSH_REFERENCE_PATCH_SHA256:?DSH_REFERENCE_PATCH_SHA256 required}"
fi
network_kind=$(printf '%s' "$network" | tr '[:upper:]' '[:lower:]')
case "$network_kind" in host|bridge|none) echo "refusing non-private Docker network: $network" >&2; exit 2 ;; esac
network_internal=$("${docker_command[@]}" network inspect --format '{{.Internal}}' "$network" 2>/dev/null) || { echo "required existing Docker network not found: $network" >&2; exit 2; }
test "$network_internal" = true || { echo "Docker network is not internal: $network" >&2; exit 2; }
vllm_networks=$("${docker_command[@]}" inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{"\n"}}{{end}}' "$VLLM_CONTAINER" 2>/dev/null) || { echo "vLLM container membership could not be inspected: $VLLM_CONTAINER" >&2; exit 2; }
printf '%s\n' "$vllm_networks" | grep -Fx -- "$network" >/dev/null || { echo "vLLM container is not attached to internal network: $network" >&2; exit 2; }
manifest() { (cd "$1" && find . -type f -print0 | sort -z | xargs -0 sha256sum); }
manifest "$workspace" > "$output_dir/before-manifest.tsv"
cp -a -- "$workspace" "$output_dir/before-source"
mkdir -p "$output_dir/dsh-home" "$output_dir/home" "$output_dir/raw-sessions"
chown -R -- 1000:1000 "$workspace" "$output_dir/dsh-home" "$output_dir/home"
set +e
timeout --signal=KILL 1800s "${docker_command[@]}" run --rm --network "$network" --workdir /workspace --user 1000:1000 \
  --cap-drop=ALL --security-opt=no-new-privileges --read-only --tmpfs /tmp:rw,nosuid,nodev,noexec,size=1g \
  -v "$workspace:/workspace:rw" -v "$output_dir:/evidence:rw" \
  -v "$DSH_PROFILE:/evidence/profile:ro" -v "$(cd "$(dirname "$0")" && pwd)/benchme-budget-core.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-budget-core.mjs:ro" \
  -v "$(cd "$(dirname "$0")" && pwd)/benchme-bounded-read-core.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-bounded-read-core.mjs:ro" \
  -v "$(cd "$(dirname "$0")" && pwd)/benchme-budget-plugin.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-budget-plugin.mjs:ro" \
  -e HOME=/evidence/home -e DSH_HOME=/evidence/dsh-home -e BENCHME_LOCAL_VLLM_NOAUTH=benchme-local-vllm-noauth -e BENCHME_DSH_FAMILY="$DSH_FAMILY" \
  --entrypoint node "$DSH_IMAGE" --expose-internals /usr/local/lib/node_modules/@deepseek-ai/dsh/lib/bin.js --profile headless --patch /evidence/profile -- "$(<"$prompt_file")"
status=$?
set -e
if test -d "$output_dir/dsh-home/sessions"; then cp -a -- "$output_dir/dsh-home/sessions"/. "$output_dir/raw-sessions"/; fi
manifest "$workspace" > "$output_dir/after-manifest.tsv"
cp -a -- "$workspace" "$output_dir/after-source"
diff -ruN "$output_dir/before-source" "$workspace" > "$output_dir/authoritative.patch" || true
python - "$output_dir/before-manifest.tsv" "$output_dir/after-manifest.tsv" "$allowlist_file" <<'PY' || status=2
import sys
def read_manifest(path):
    result={}
    for raw in open(path, encoding='utf8'):
        line=raw.rstrip('\n')
        digest, marker, relative=line.partition('  ./')
        if not marker:
            digest, marker, relative=line.partition(' *./')
        if not marker or len(digest) != 64:
            raise SystemExit(f'invalid workspace manifest line: {line}')
        result[relative]=digest
    return result
before=read_manifest(sys.argv[1])
after=read_manifest(sys.argv[2])
allowed={line.strip() for line in open(sys.argv[3], encoding='utf8') if line.strip()}
for path in set(before)|set(after):
    if before.get(path) != after.get(path) and path not in allowed: raise SystemExit(f'forbidden workspace change: {path}')
PY
test -s "$output_dir/raw-sessions"/* 2>/dev/null || status=2
python - "$output_dir" "$status" "$DSH_FAMILY" "${DSH_BUGGY_TREE_SHA256:-}" "${DSH_GOLD_TREE_SHA256:-}" "${DSH_REFERENCE_PATCH_SHA256:-}" <<'PY' || status=$?
import hashlib, json, pathlib, sys
root=pathlib.Path(sys.argv[1]); status=int(sys.argv[2]); family=sys.argv[3]
def tree_hash(path):
    rows=[]
    for p in sorted((x for x in path.rglob('*') if x.is_file()), key=lambda item: item.relative_to(path).as_posix()):
        rows.append(p.relative_to(path).as_posix().encode()+b'\0'+p.read_bytes())
    return hashlib.sha256(b''.join(rows)).hexdigest()
files=sorted(str(p.relative_to(root)).replace('\\','/') for p in (root/'raw-sessions').rglob('*') if p.is_file())
nonempty=[p for p in files if (root/p).stat().st_size]
before_hash=tree_hash(root/'before-source'); after_hash=tree_hash(root/'after-source')
patch=(root/'authoritative.patch').read_bytes() if (root/'authoritative.patch').exists() else b''
claims=[]; validation_error=None
try:
    for name in files:
        if not name.startswith('raw-sessions/'): continue
        for line in (root/name).read_text(encoding='utf8').splitlines():
            if not line.strip(): continue
            event=json.loads(line)
            if not isinstance(event, dict): raise ValueError('malformed session event')
            if event.get('type') != 'tool/call': continue
            data=event.get('data')
            if not isinstance(data, dict) or data.get('name') != 'finish_semantic_edit': continue
            args_json=data.get('arguments')
            if not isinstance(args_json, str): raise ValueError('invalid semantic claim arguments')
            args=json.loads(args_json)
            if not isinstance(args, dict) or set(args) != {'why_wrong','distinguishing_input','confidence'}: raise ValueError('invalid semantic claim')
            for field in ('why_wrong','distinguishing_input'):
                if not isinstance(args[field], str) or not args[field].strip() or args[field].strip().lower() in {'n/a','na','unknown','none','same'}: raise ValueError('invalid semantic claim')
            if args['confidence'] not in {'high','medium','low'}: raise ValueError('invalid semantic claim')
            claims.append({field: args[field].strip() for field in ('why_wrong','distinguishing_input') } | {'confidence': args['confidence']})
    if family == 'semantic':
        if len(claims) != 1: raise ValueError('semantic claim missing or duplicated')
        if before_hash != sys.argv[5]: raise ValueError('semantic before tree is not canonical gold')
        if after_hash in {sys.argv[4], sys.argv[5]}: raise ValueError('semantic after tree is canonical gold or buggy')
except (OSError, ValueError, json.JSONDecodeError) as exc:
    validation_error=str(exc)
complete=status==0 and bool(nonempty) and (family!='semantic' or bool(patch)) and validation_error is None
effective_status=status if complete or status != 0 else 2
record={'schema_version':1,'status':'complete' if complete else 'apparatus','terminal':complete,'exit_code':effective_status,'family':family,'before_tree_sha256':before_hash,'after_tree_sha256':after_hash,'authoritative_patch_sha256':hashlib.sha256(patch).hexdigest(),'raw_session_files':files,'nonempty_raw_session_files':nonempty}
if family=='semantic':
    record['reference_patch_sha256']=sys.argv[6]
    if len(claims)==1: record['claim']=claims[0]
if validation_error: record['validation_error']=validation_error
(root/'terminal.json').write_text(json.dumps(record)+'\n')
raise SystemExit(effective_status)
PY
exit $status
