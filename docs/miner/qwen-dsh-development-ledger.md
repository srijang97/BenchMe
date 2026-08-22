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
