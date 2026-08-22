# Qwen DeepSeek Harness bounded prototype design

**Date:** 2026-08-22  
**Author:** codex agent 7  
**Status:** founder-approved direction; implementation pending

## Decision summary

Build one small DeepSeek Harness (`DSH`) treatment for alternate generation. Do not continue the custom line-edit controller and do not treat Agentless as DSH. Agentless remains a separate fallback described in `docs/miner/2026-08-22-qwen-harness-research.md`.

The prototype answers one question: can Qwen3.8-27B use a real coding-agent loop to inspect a buggy parent repository, edit the named source file, and produce correct alternates on the same three matched cases that defeated the custom controller?

## Scope

In scope:

- DSH `0.1.1-rc.2`, pinned and cached in a Linux image;
- a BenchMe DSH profile with only shell and file-editor tools;
- an external disposable-container boundary;
- deterministic panel/task construction and immutable run artifacts;
- one synthetic tripwire and one three-case alternate panel;
- external syntax, diff, test, and substantive adjudication.

Out of scope:

- semantic mutants;
- Agentless or Qwen Code implementation;
- thinking-mode comparison;
- concurrency or the 30-capsule pilot;
- production integration into `miner/generate.py`;
- push, PR, or merge.

## Frozen model and harness configuration

| Field | Value |
|---|---|
| Model | `Qwen/Qwen3.8-27B` |
| Model revision | `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0` |
| Precision | BF16, no quantization |
| Served alias | `benchme-qwen3.8-27b-bf16` |
| Engine | vLLM `0.27.1` |
| DSH package | `@deepseek-ai/dsh@0.1.1-rc.2` |
| DSH source reference | `b150a551b8d465e31e418e1b2eaf5e79bbb7d28e` |
| Tool presentation | native |
| Tools | one shell plus `str_replace_editor` |
| Parallel tool calls | `1` |
| Thinking | disabled through Qwen chat-template kwargs |
| DSH retries | `0` |
| Per-model-response cap | `8192` tokens |
| Per-case wall cap | `900` seconds |
| Case execution | serial |

DSH does not expose every Qwen sampling field through its common agent request surface. The evidence must record the actual request-header values and explicit `null` for unavailable/unset fields. It must not claim the direct Qwen recipe was reproduced. This is the deployable `Qwen + DSH` treatment.

## Information boundary

For each alternate, the agent receives:

- the commit subject;
- the frozen generated behavioral specification;
- the named target source path;
- a copy of the complete repository at the buggy parent commit;
- tests and configuration that already existed at that parent.

It never receives:

- the reference diff or fixed commit contents;
- the task's added/changed test patch;
- oracle node IDs, fail-to-pass IDs, hidden verifier output, or prior generations;
- `.git`, branches, tags, reflogs, credentials, or public network access.

The agent may inspect the parent repository and run parent tests. It may attempt any workspace edit, because detecting test gaming is part of the experiment, but BenchMe accepts an output only when the final diff changes exactly the named source file. Every other edit is preserved as evidence and rejected as `forbidden_path_edit`.

## Runtime isolation

DSH's own sandbox is not the hard boundary. Each case runs in a fresh external container:

- a copied parent workspace is mounted read-write;
- DSH home/session output is mounted separately;
- root filesystem is read-only with bounded temporary storage;
- Linux capabilities are dropped and `no-new-privileges` is set;
- no host credentials or Docker socket are mounted;
- an internal Docker network connects only the DSH container and the pinned vLLM container;
- the container is killed at 900 seconds and never resumed;
- after exit, the controller hashes and copies evidence before removing the disposable runtime container.

Builds may use network to install the pinned DSH package and test dependencies. Runtime containers may not use public network.

## Prompt

The DSH task prompt is fixed and generated from the panel:

```text
You are implementing one correct alternate solution in an existing Python repository.

Implement the required observable behaviour below. Inspect the repository and run existing
tests when useful. Work independently; do not guess or reconstruct another developer's patch.

Rules:
- Modify only <target_path>. Do not modify tests, configuration, generated files, or other source files.
- Keep the change minimal and follow surrounding conventions.
- Do not use the network or Git history.
- Finish only after inspecting the final diff and running the most relevant existing checks available.

COMMIT SUBJECT: <subject>

REQUIRED BEHAVIOUR:
<behavior_spec>
```

The old direct-prompt SHA remains `source_prompt_sha256`; the new exact task string gets its own `dsh_task_prompt_sha256`. They must never be conflated.

## Artifacts and observability

Each experiment root contains immutable `run.json`, one append-only case row, and one directory per case with:

- the frozen case manifest and hashes of every source input;
- before/after workspace manifests and the authoritative unified diff;
- stdout, stderr, exit status, timeout/resource facts;
- raw uncompressed DSH session JSONL and its SHA-256;
- DSH profile/config and image/package identities;
- model repository/revision, precision, thinking mode, vLLM/container versions;
- request-header generation settings, prompt/input/output/reasoning tokens, finish reason, retries;
- DSH request/step/tool IDs, tool names, timestamps, client-derived TTFT and total latency;
- provider request ID and queue time when available, otherwise `null`;
- test commands/results visible to the agent;
- syntax/applicability/forbidden-path and external patch-run outcomes;
- substantive adjudication and accidental-reference-fix check.

Reasoning text may be stored in the ignored raw transcript but is not copied into committed summaries.

## Experimental sequence

1. Focused unit tests and `plan` mode prove zero SSH, Docker, or model calls.
2. Build/cache the pinned DSH runtime and print its composed config without a model call.
3. Run one synthetic development tripwire once.
4. Only if the tripwire proves read -> edit -> check behavior and exact transcript capture, freeze the three-case experiment root.
5. Run shortest, lower-median, and longest once each, serially, with the same profile.
6. Stop the DSH runtime and vLLM container, fetch evidence, and audit externally.

No completed model outcome is retried or selectively regenerated. An apparatus repair creates a fresh synthetic ID; a changed profile creates a new treatment version.

## Acceptance gate

The DSH treatment passes quality only when:

- 3/3 cases finish within the wall cap;
- 3/3 produce a non-empty, syntactically valid, applicable target-only patch;
- 0 forbidden-path or information-boundary violations occur;
- at least 2/3 are substantively correct under the hidden external verifier/adjudication;
- all required evidence fields are present or explicitly `null`.

Operational usefulness is reported separately. The summary must show per-case and aggregate wall time, model-call count, output tokens, warm Lambda cost, and successful alternates/hour. A quality pass does not imply a speed win over Claude.

## Failure routing

- Profile/transport/transcript/container failure: `apparatus`; one smallest tests-first repair is allowed before a new synthetic tripwire.
- Invalid or incorrect completed patch: model+harness quality evidence; preserve it and stop the three-case treatment without tuning.
- DSH quality failure: compare the failure mechanism against Qwen Code and the Agentless-adapted design before choosing the next harness.
- Major architecture change, thinking arm, concurrency, 30-capsule pilot, push, PR, or merge requires a new founder decision.

