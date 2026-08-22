# Qwen DSH bounded-run runbook

This runbook covers the baseline `qwen38-dsh-alternate-3case-v1` treatment and
the optimized `qwen38-dsh-alternate-3case-optimized-v1` treatment. The optimized
treatment uses the committed prompt boundary and terminal-tool contract below.
It is a serial, non-thinking Qwen3.8-27B BF16 run through
`@deepseek-ai/dsh@0.1.1-rc.2`, with zero DSH retries, 8,192 output tokens per
response, a hard 16-step model budget, and a 900-second external case timeout.

The optimized prompt tells the model that Python, pytest, and Git are
unavailable, that hidden validation runs externally, and that it must inspect
the target, make the smallest correct edit, inspect the final target file, and
call `finish_edit` exactly once. The prompt version is frozen with the
optimized treatment plan; do not expose tests, oracle material, reference
patches, prior outcomes, or execution feedback.

The native `finish_edit` tool calls `exec.concludeTurn()` once and returns a
short successful terminal result. The `agent/pre-step` guard counts only
downstream `{ kind: "enter" }` decisions independently per agent, admits steps
1 through 16, and rejects step 17 without delegating. No other DSH plugin or
tool is enabled by the optimized patch.

Before any model call, commit the panel, controller, profile, container image
identity, and focused tests. Run `python -m miner.deepseek_harness plan` and
retain its canonical output. The plan command is read-only.

Each case must use a fresh staged parent workspace with no `.git`, credentials,
reference diff, task-test patch, oracle material, prior output, or public
network. Mount only the workspace and evidence directory into the disposable
container. The internal Docker network may connect the DSH container to the
pinned `benchme-qwen38` vLLM container only.

Run the synthetic tripwire once. A completed wrong edit, forbidden edit, or
quality failure consumes its immutable ID and stops the gate. Only a bounded
apparatus failure before a model outcome may receive one focused fix and a
fresh tripwire ID. On a tripwire pass, freeze and run the three panel cases in
committed order exactly once, serially, with no tuning or selective retry. The
serial quality gate must pass before any later concurrency gate is considered;
concurrency is a separate, newly authorized stage and must not change the
optimized prompt, model, panel, step budget, retry policy, or outcome IDs.

After live work, stop DSH containers, detach/remove the unused internal
network, stop `benchme-qwen38`, copy and hash raw JSONL/session/evidence, and
leave the Lambda VM running. Do not push, merge, or terminate the VM.
