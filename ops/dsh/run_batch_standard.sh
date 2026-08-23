#!/usr/bin/env bash
set -euo pipefail
jobs=${1:?usage: run_batch_standard.sh JOBS MANIFEST OUTPUT_ROOT}; manifest=${2:?manifest}; output_root=${3:?output}
case "$jobs" in 1|2|4) ;; *) echo 'jobs must be one of 1, 2, or 4' >&2; exit 2 ;; esac
test -f "$manifest"; test ! -e "$output_root"; mkdir -p "$output_root"
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
while IFS=$'\t' read -r workspace prompt output image network family; do
  test -z "$workspace" && continue
  DSH_FAMILY="${family:-alternate}" "$script_dir/run_case_standard.sh" "$workspace" "$prompt" "$output" "$image" "$network" &
  while [ "$(jobs -rp | wc -l)" -ge "$jobs" ]; do wait -n; done
done < "$manifest"
wait
