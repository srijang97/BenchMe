# Qwen DSH bounded-run runbook

This runbook is for the preregistered `qwen38-dsh-alternate-3case-v1` treatment.
It is a serial, non-thinking Qwen3.8-27B BF16 run through
`@deepseek-ai/dsh@0.1.1-rc.2`, with zero DSH retries, 8,192 output tokens per
response, and a 900-second external case timeout.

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
committed order exactly once, serially, with no tuning or selective retry.

After live work, stop DSH containers, detach/remove the unused internal
network, stop `benchme-qwen38`, copy and hash raw JSONL/session/evidence, and
leave the Lambda VM running. Do not push, merge, or terminate the VM.
