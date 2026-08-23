#!/usr/bin/env bash
set -euo pipefail
workspace=${1:?workspace}; prompt_file=${2:?prompt}; output_dir=${3:?output}; image=${4:?image}; network=${5:?network}
: "${DSH_IMAGE:=$image}"; : "${DSH_PROFILE:=$(cd "$(dirname "$0")" && pwd)/benchme.cordis.full-pilot.patch.yml}"
: "${DSH_FAMILY:=alternate}"
test -d "$workspace"; test -f "$prompt_file"; mkdir -p "$output_dir"
case "$DSH_FAMILY" in alternate|semantic) ;; *) exit 2 ;; esac
timeout --signal=KILL 1800s docker run --rm --network "$network" --workdir /workspace --user 1000:1000 \
  --cap-drop=ALL --security-opt=no-new-privileges --read-only \
  -v "$workspace:/workspace:rw" -v "$output_dir:/evidence:rw" \
  -v "$DSH_PROFILE:/evidence/profile:ro" -v "$(cd "$(dirname "$0")" && pwd)/benchme-budget-core.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-budget-core.mjs:ro" \
  -v "$(cd "$(dirname "$0")" && pwd)/benchme-budget-plugin.mjs:/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/benchme-budget-plugin.mjs:ro" \
  -e HOME=/evidence/home -e DSH_HOME=/evidence/dsh-home -e BENCHME_DSH_FAMILY="$DSH_FAMILY" \
  --entrypoint node "$DSH_IMAGE" /usr/local/lib/node_modules/@deepseek-ai/dsh/lib/bin.js --profile headless --patch /evidence/profile -- "$(<"$prompt_file")"
