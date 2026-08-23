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
container. Supply a named, pre-existing Docker network whose `Internal` flag
is `true`; `host`, `bridge`, `none`, network creation, and network connection
are refused. The launcher checks that the pinned `benchme-qwen38` vLLM
container is already a member of that exact network before starting DSH. This
membership check does not prove endpoint health or restrict traffic beyond the
Docker network boundary; those remain operator controls.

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

## Task 3 family-general contracts

Task 3 adds two typed controller contracts. An alternate request carries only
the capsule and parent identities, an accepted specification plus provenance,
source bytes, and its source write allowlist. Its staged workspace is a fresh
source-only tree: `.git`, tests, credentials, and hidden files are omitted.
The request has no reference diff, test patch, oracle, or execution feedback.

A semantic request carries one frozen mutation angle, the controller-frozen
reference source diff, source-coordinate region maps, and hashes for the
deterministic virtual region files. The staged directory contains those
virtual files only; the repository, tests, oracle, alternate specification,
credentials, and region/hash maps remain controller-side. `finish_semantic_edit`
requires nonempty `why_wrong`, a concrete `distinguishing_input`, and one of
`high|medium|low`; alternate sessions continue to use the argument-free
`finish_edit` tool.

The controller uses `splice_all` to reconstruct complete source files and then
fails closed on syntax errors, region drift, no-change, reference-equivalent
patches, extra/forbidden paths, malformed virtual output, or malformed claims.
Raw DSH JSONL sessions are copied before downstream parsing. `run_case.sh` may
write a terminal `complete` record only when the container exits zero and at
least one copied raw session file is nonempty; otherwise it records
`apparatus`. `run_batch.sh` validates the terminal schema, safe evidence paths,
regular-file existence, and nonempty raw-session evidence before counting a
case as terminal success. Metrics that DSH or the provider cannot expose
remain explicit `null` rather than estimates.

For serial or bounded case execution, use:

```text
bash ops/dsh/run_batch.sh JOBS MANIFEST OUTPUT_ROOT
```

`JOBS` is exactly `1`, `2`, or `4`. The JSONL manifest is consumed once in
input order; every case receives a new staged workspace and evidence/session
root, has exactly one launcher attempt, and contributes one validated terminal
record to `aggregate.json`. The launcher exits nonzero if any terminal record
is absent, malformed, lacks nonempty raw-session evidence, or any case command
fails. Set `RUN_CASE_COMMAND` only for a controlled fake or operator wrapper;
the default is the private `run_case.sh` above. All controller artifact paths
are relative, free of anchors, drive/UNC prefixes, parent traversal, hidden
components, tests, and credentials, and must remain under their destination
or declared evidence allowlist.

## Task 2 full-pilot offline gate

The fresh full-pilot family is qwen38-full30-standard-dsh-v1. Its immutable plan
is 30 direct structured Qwen specifications, two standard full-source DSH
alternates for each of the 18 frozen callable rows (36), and four standard
full-source DSH semantic sessions for each of the 30 capsules (120), for 186
logical outcomes. Every identity has one destination, one terminal-row path,
raw-session/evidence paths, and an authoritative-diff path. The policy is jobs
4, one attempt, and zero retries.

Before any operator action, replay the preserved runtime evidence without
contacting SSH, Lambda, Docker, vLLM, DSH, or a model:

    python -m miner.qwen_full_pilot attest-replay

The replay accepts the preserved bare vllm serve representation only when it
resolves exactly to /usr/local/bin/vllm, checks the exact digest, configured and
resolved arguments, read-only HostConfig.Mounts/runtime mounts, offline
environment, direct snapshot, model revision, all referenced shards, vLLM
version, and served alias/root. A changed digest, argument, executable
resolution, mount source/target/permission, snapshot manifest, or shard is a
fail-closed attestation error.

The pure plan command is the required no-side-effect gate:

    python -m miner.qwen_full_pilot plan --dry-run

It prints the exact capsule order, tripwire identities, logical keys, counts,
recipe/prompt/schema identities, DSH profile/plugin/image identities, treatment
hashes, and per-key evidence destinations. It must not create an output root or
call a provider, store, subprocess, SSH client, Docker client, endpoint, or
model.

After the plan and runtime gate are separately accepted, prepare may create a
new local preparation root exactly once:

    python -m miner.qwen_full_pilot prepare --destination <new-preparation-root> --repo <pydantic-checkout>

prepare refuses any existing destination before reading Git trees. It writes
source-only alternate workspaces from the buggy parent, gold-applied source-only
semantic workspaces, prompts rendered by miner.dsh_pipeline, allowlists,
canonical reference patches, immutable manifests, the plan, and the three
capsule tripwire declaration. It does not launch the standard DSH batch launcher
or provide a live execution path. Later operator execution must persist exactly
one terminal row per logical key and stop only on mechanical apparatus failure;
quality failures never gate continuation.
