#!/usr/bin/env bash
set -euo pipefail
workspace=${1:?workspace}; prompt_file=${2:?prompt}; output_dir=${3:?output}; image=${4:?image}; network=${5:?network}; allowlist_file=${6:?allowlist}
: "${DSH_IMAGE:=$image}"; : "${DSH_PROFILE:=$(cd "$(dirname "$0")" && pwd)/benchme.cordis.full-pilot.patch.yml}"
: "${DSH_FAMILY:=alternate}"
readonly EXPECTED_DSH_IMAGE_DIGEST="sha256:f4a91f67e02ddac14fe7f9e0fd11d9e655470ebafcf1f404476e4cbe294134e3"
: "${VLLM_CONTAINER:=benchme-qwen38}"
test -d "$workspace"; test -f "$prompt_file"; mkdir -p "$output_dir"
test -f "$allowlist_file"; test "$(sha256sum "$allowlist_file" | awk '{print $1}')" = "${DSH_ALLOWLIST_SHA256:?DSH_ALLOWLIST_SHA256 required}"
mapfile -t allowed_paths < "$allowlist_file"
test "${#allowed_paths[@]}" -gt 0
for path in "${allowed_paths[@]}"; do case "$path" in /*|*\\*|*..*|.*|*/.*) echo "invalid allowlist path: $path" >&2; exit 2 ;; esac; done
test ! -e "$output_dir/before-manifest.tsv"; test ! -e "$output_dir/terminal.json"
case "$DSH_IMAGE" in *@$EXPECTED_DSH_IMAGE_DIGEST) ;; *) echo "DSH_IMAGE must be the preregistered digest $EXPECTED_DSH_IMAGE_DIGEST" >&2; exit 2 ;; esac
case "$DSH_FAMILY" in alternate|semantic) ;; *) exit 2 ;; esac
if test "$DSH_FAMILY" = semantic; then
  test -f "${DSH_REFERENCE_PATCH_FILE:?DSH_REFERENCE_PATCH_FILE required for semantic runs}"
  test "$(sha256sum "$DSH_REFERENCE_PATCH_FILE" | awk '{print $1}')" = "${DSH_REFERENCE_PATCH_SHA256:?DSH_REFERENCE_PATCH_SHA256 required}"
fi
network_kind=$(printf '%s' "$network" | tr '[:upper:]' '[:lower:]')
case "$network_kind" in host|bridge|none) echo "refusing non-private Docker network: $network" >&2; exit 2 ;; esac
network_internal=$(docker network inspect --format '{{.Internal}}' "$network" 2>/dev/null) || { echo "required existing Docker network not found: $network" >&2; exit 2; }
test "$network_internal" = true || { echo "Docker network is not internal: $network" >&2; exit 2; }
vllm_networks=$(docker inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{"\n"}}{{end}}' "$VLLM_CONTAINER" 2>/dev/null) || { echo "vLLM container membership could not be inspected: $VLLM_CONTAINER" >&2; exit 2; }
printf '%s\n' "$vllm_networks" | grep -Fx -- "$network" >/dev/null || { echo "vLLM container is not attached to internal network: $network" >&2; exit 2; }
manifest() { (cd "$1" && find . -type f -not -path './.*' -print0 | sort -z | xargs -0 sha256sum); }
manifest "$workspace" > "$output_dir/before-manifest.tsv"
cp -a -- "$workspace" "$output_dir/before-source"
mkdir -p "$output_dir/dsh-home" "$output_dir/home" "$output_dir/raw-sessions"
chown -R -- 1000:1000 "$workspace" "$output_dir/dsh-home" "$output_dir/home"
set +e
timeout --signal=KILL 1800s docker run --rm --network "$network" --workdir /workspace --user 1000:1000 \
  --cap-drop=ALL --security-opt=no-new-privileges --read-only \
  -v "$workspace:/workspace:rw" -v "$output_dir:/evidence:rw" \
  -v "$DSH_PROFILE:/evidence/profile:ro" -v "$(cd "$(dirname "$0")" && pwd)/benchme-budget-core.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-budget-core.mjs:ro" \
  -v "$(cd "$(dirname "$0")" && pwd)/benchme-budget-plugin.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-budget-plugin.mjs:ro" \
  -e HOME=/evidence/home -e DSH_HOME=/evidence/dsh-home -e BENCHME_DSH_FAMILY="$DSH_FAMILY" \
  --entrypoint node "$DSH_IMAGE" --expose-internals /usr/local/lib/node_modules/@deepseek-ai/dsh/lib/bin.js --profile headless --patch /evidence/profile -- "$(<"$prompt_file")"
status=$?
set -e
if test -d "$output_dir/dsh-home/sessions"; then cp -a -- "$output_dir/dsh-home/sessions"/. "$output_dir/raw-sessions"/; fi
manifest "$workspace" > "$output_dir/after-manifest.tsv"
cp -a -- "$workspace" "$output_dir/after-source"
diff -ruN "$output_dir/before-source" "$workspace" > "$output_dir/authoritative.patch" || true
python - "$output_dir/before-manifest.tsv" "$output_dir/after-manifest.tsv" "$allowlist_file" <<'PY' || status=2
import sys
before={line.split('  ./',1)[-1].strip(): line for line in open(sys.argv[1], encoding='utf8')}
after={line.split('  ./',1)[-1].strip(): line for line in open(sys.argv[2], encoding='utf8')}
allowed={line.strip() for line in open(sys.argv[3], encoding='utf8') if line.strip()}
for path in set(before)|set(after):
    if before.get(path) != after.get(path) and path not in allowed: raise SystemExit(f'forbidden workspace change: {path}')
PY
test -s "$output_dir/raw-sessions"/* 2>/dev/null || status=2
python - "$output_dir" "$status" "$DSH_FAMILY" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1]); status = int(sys.argv[2])
files = sorted(str(p.relative_to(root)).replace('\\','/') for p in (root/'raw-sessions').rglob('*') if p.is_file())
nonempty = [p for p in files if (root/p).stat().st_size]
complete = status == 0 and bool(nonempty)
(root/'terminal.json').write_text(json.dumps({'schema_version': 1, 'status': 'complete' if complete else 'apparatus', 'terminal': complete, 'exit_code': status, 'family': sys.argv[3], 'raw_session_files': files, 'nonempty_raw_session_files': nonempty})+'\n')
raise SystemExit(0 if complete else status or 2)
PY
exit $status
