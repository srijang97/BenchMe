# Qwen DeepSeek Harness development ledger

## 2026-08-22 — Task 1 and Task 2 apparatus checkpoint

The immutable matched panel is
`docs/miner/2026-08-22-qwen-dsh-alternate-panel.json` with panel SHA-256
`32a0a3dd4013ae7520650a74bbfe07391d936ed6d0a080c3fbbbc7a212676e8f`.
The controller freezes one target path per case, a 900-second wall limit, and
8,192 response tokens. The `plan` command performs no SSH, Docker, network,
filesystem-write, or model call.

Task 1 TDD evidence: the missing-module RED collection failure was followed by
`python -m pytest miner/tests/test_deepseek_harness.py -q` = `4 passed`.

Task 2 currently has focused local evidence only; no Lambda, vLLM, DSH image,
synthetic tripwire, or alternate case has run. Live evidence must record exact
image/package/model/server identities, raw uncompressed session hashes,
workspace manifests, diffs, tool/session telemetry, token/timing fields, and
explicit nulls for unavailable provider metrics.

## 2026-08-22 — synthetic gate stopped as apparatus

Lambda read-only inspection succeeded with the specified key. The pinned vLLM
image `benchme/vllm-gh200:0.27.1-6e448d0` and stopped `benchme-qwen38` were
available; the DSH image was built once as `benchme-dsh:0.1.1-rc.2` and reported
Node `v24.19.0` / DSH `0.1.1-rc.2`.

Fresh synthetic setup IDs `qwen38-dsh-synthetic-tripwire-v1` through `v12`
were consumed only by pre-model apparatus attempts. The final persisted
session was v9's raw DSH JSONL with one session start and no model request;
v10-v12 remained bootstrap-only. The observed terminal defect was DSH
activating HMR and requiring `--expose-internals` even though the composed
config dump showed HMR disabled; Node rejected the `NODE_OPTIONS` workaround.
No model request, tool call, generated edit, quality outcome, or three-case
panel call occurred.

The synthetic gate therefore failed closed as `apparatus` and the matched
alternate panel was not started. DSH containers were removed, the internal
network was removed, `benchme-qwen38` was stopped, and the Lambda VM was left
running. No consumed ID was retried or regenerated after an outcome.
