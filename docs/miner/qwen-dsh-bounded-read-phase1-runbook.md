# Qwen DSH bounded-read treatment — Phase 1/v5

This document freezes the local implementation and v5 endpoint boundary for
the council-approved bounded-read alternate treatment. The v4 HTTP-404 record
is historical and immutable; v5 is the single authorized continuation.

The active fresh IDs for this v5 continuation are:

- `qwen38-task5-alternate-bounded-read-spec-input-v5`
- `qwen38-task5-alternate-bounded-read-3case-v5`

They are prerequisites for a later fresh panel only. Their specifications can
never be imported into Task 6. The existing Task 5 raw root and outcomes stay
immutable and are not resumed, regenerated, or repaired.

The v1, v2, v3, and v4 bounded-read identities and records are historical only.
They are excluded from v5 selection and are not accepted as v5 handoffs.

The no-model pinned `defineTool` preflight found a schema incompatibility before
any valid outcome: the runtime requires `oneOf` for nullable values and an
explicit `additionalProperties` boolean for object-valued output properties.
The subsequent review waves are recorded under historical apparatus identities
`qwen38-task5-alternate-bounded-read-preflight-v3` and the v4 continuation;
they add the contract
transport, serialized controller, provenance, terminal telemetry, identity,
and pinned finalization controls below. No logical panel ID or model outcome
was consumed.

## Model and DSH settings

The later Phase 2 run must retain the existing Qwen/Qwen3.8-27B revision
`1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, BF16, nonthinking mode, the
nonthinking single-attempt v3 recipe, DSH `0.1.1-rc.2`, 16 model steps, 8,192
response tokens, jobs 4, the existing timeout, and zero retries. The profile
keeps the existing private `llm-pi-ai` route and does not create a public
endpoint.

Use `ops/dsh/benchme.cordis.bounded-read.patch.yml`. The prior baseline profile
remains unchanged for historical Task 5 identity. The bounded profile disables
model-facing bash/shell, `str_replace_editor`, full-file and unbounded editor
views, generic filesystem/search, Python/test/runtime tools, web, subagents,
jobs, commands, and retry surfaces. It inserts the existing step limiter plus
the bounded-read controller plugin.

The only permitted Phase 2 image reference is
`benchme-dsh:qwen-dsh-task3-fix1-20260823@sha256:f4a91f67e02ddac14fe7f9e0fd11d9e655470ebafcf1f404476e4cbe294134e3`.
The launcher checks this exact digest against the preregistration. Case
finalization always runs from that image with `--network none`; host Node is
not an accepted finalizer.

## Historical v1-v3 model-facing contract

The full buggy-parent source remains mounted. The information boundary is the
subject, accepted new-panel specification, and source through the controller;
the fix, tests, oracle, reference diff, execution feedback, Git, network, and
interpreter hunting are unavailable.

The historical controller contract was schema version 2, implemented by
`ops/dsh/benchme-bounded-read-core.mjs`:

```json
{
  "schema_version": 2,
  "identity": {
    "experiment_id": "qwen38-task5-alternate-bounded-read-3case-v1",
    "case_id": "<logical identity, not prompt-only>",
    "capsule_sha256": "<40 hex>", "parent_sha256": "<40 hex>",
    "slot": "<frozen slot>", "prompt_sha256": "<64 hex>",
    "spec_sha256": "<64 hex>", "contract_sha256": "<64 hex>",
    "controller_sha256": "<64 hex>", "profile_sha256": "<64 hex>"
  },
  "subject": {"text": "<capsule metadata>", "sha256": "<64 hex>", "provenance": {}},
  "accepted_spec": {"text": "<fresh Qwen handoff>", "sha256": "<64 hex>", "provenance": {}},
  "source_paths": ["pkg/target.py", "pkg/helper.py"],
  "target_paths": ["pkg/target.py"],
  "target_line_counts": {"pkg/target.py": 12, "pkg/helper.py": 4},
  "source_file_sha256": {"pkg/target.py": "<64 hex>", "pkg/helper.py": "<64 hex>"},
  "changed_region_coordinates": [
    {"path": "pkg/target.py", "start_line": 3, "end_line": 4}
  ]
}
```

The JSONL batch manifest carries each canonical contract path and raw-byte
SHA-256. `run_batch.sh` validates the exact schema and final identity before
any case starts, then copies the contract into a unique empty case evidence
root as `bounded-read.json`. `run_case.sh` verifies the copy, mounts that file
read-only at `/evidence/bounded-read.json`, and passes the same hash into the
image. Subject/spec text is hash-bound; changed-region excerpts are
recomputed from the mounted parent source and frozen enclosing coordinates.
Reference diff/fix/test/oracle artifacts are rejected as paths, while
legitimate prose containing those words is not scanned or rejected.

For the active v4 alternate, the DSH contract is schema 3 and adds a
`v4_spec_context` object plus child/source-diff/context/provenance/freeze
identities. It separates `spec_prompt_sha256` (the persisted direct-Qwen
prompt) from `dsh_task_prompt_sha256` (the rendered bounded-read task); both
are independently bound in the handoff, contract, plan, and terminal
snapshot. Its durable handoff must be Qwen, clear, lint-v2-clean,
single-attempt, terminal, and `task6_importable=false`; a generic nonempty
specification or any v1-v3 handoff is rejected before DSH startup.

Only four tools are registered:

- `source_search({query, path?})`: literal search, at most 40 matches per
  result and 40 matches in the session;
- `source_view({path, start_line, end_line})`: explicit range, at most 200
  lines per call;
- `source_edit({path, old_text, new_text})`: one exact anchor occurrence in an
  allowlisted target, with overlapping occurrence count exactly one,
  no-op rejection, lock/re-read/revalidate immediately before atomic rename,
  and a compact receipt only;
- `finish_edit({})`: one terminal conclusion after a nonempty edit.

All tool operations are serialized per session and every call after
`finish_edit` is rejected. Existing path components are `lstat`-checked and
symlink escapes are rejected. Node and Python apply the same POSIX-relative
policy and exact forbidden components (`tests`, `test_*`, `*_test`, `.git`,
`.env`, credentials, secrets, keys, oracle, reference/fix artifacts).

Returned source is capped cumulatively at 800 lines and 40,000 characters per
session. Every per-call, search, end-of-file, or cumulative truncation is
explicit. Relative POSIX paths are required; traversal, absolute/drive paths,
forbidden components, symlinks, and realpath escapes are rejected. The
controller records exact UTF-8 rendered tool-result bytes, assistant/chunk
count when present in the persisted session, read calls/lines/chars, search
matches, truncations, edit count, and finish count. `finish_edit` emits one
hashed terminal `bounded_read_snapshot`; the Python parser accepts it only as
the terminal tool result bound to the session and expected contract/case.

The prompt seeds the exact target paths and pre-edit line counts, followed by
controller-derived enclosing changed-region excerpts already allowed by the
alternate direct context. It instructs: search relevant symbols, inspect
bounded ranges, make the smallest edit, and call `finish_edit`. No prose,
tests, execution, Git, network, interpreter hunting, or unbounded file view is
allowed.

## Active v4 persisted-context and Phase 2 gates

For the later v4 three-case panel, require 3/3 finish/nonempty/syntax/allowlist/
apply, at least 2/3 blinded source-correct, zero length/blocked/forbidden/
retry outcomes, p95 at most 89.32 seconds, total panel output at most 16,000
tokens, and read-budget compliance in all three sessions. Failure stops DSH
alternate development; it does not authorize tuning or selective retry.

Before any later panel call, materialize the verified v4 BoundedSpecContext
freeze and controller contract, mechanically
select fresh capsules by the preregistered strata, prove the new IDs/roots and
logical keys are absent, and preserve the existing Task 5 evidence. Run no
model in Phase 1.

## Phase 1 continuation — v4 specification context and leakage lint

The conservative-intersection continuation is local-only at this revision and
uses the fresh IDs
`qwen38-task5-alternate-bounded-read-spec-input-v4` and
`qwen38-task5-alternate-bounded-read-3case-v4`. It does not rewrite or relabel
v3 records and does not rerun the v3 canary. The detailed preregistration is
`docs/miner/2026-08-23-qwen-task5-bounded-read-v4-preregistration.json`.

The v4 specification prompt is built by
`miner/qwen_spec_context.py`. Its only data inputs are the frozen commit
subject, canonical unified=3 source hunks, and buggy-parent source. Module
changes receive a +/-10-line window; function/class regions are capped at 200
lines; oversized definitions receive the hunk +/-40-line window. The builder
admits at most four regions per path and eight total, requires every changed
path before secondary context, and measures the fully rendered prompt against
600 source lines, 24,000 UTF-8 bytes, and 8,192 exact Qwen tokenizer tokens.
Secondary omissions have explicit deterministic markers. A required path or
token budget that cannot fit is `context_overflow` before the provider and
makes that capsule ineligible with zero calls.

The persisted v4 freeze is schema 2 only. Its loader recomputes the active
lint, tokenizer, Python/Node controller, profile, recipe, tokenizer-artifact,
and pinned image identities from disk/preregistration before provider
construction; schema 1, stale hashes, incomplete exclusion provenance, and
prior outcome identities fail closed.

The controller obtains both parent and child bytes from the exact frozen Git
objects named by the capsule, recomputes every per-path hash, and replays the
Git diff against the parent before freezing it. Header paths, hunk starts,
counts, body lines, and complete child bytes must all match. The v4 dispatch
loader requires this persisted freeze record and passes its exact rendered
prompt; the legacy arbitrary-text builder is not a dispatch fallback.

Canonical unified=3 requires three context lines on each side whenever the
parent has them; exact file boundaries may naturally provide fewer. Distant
hunks copy unchanged parent gaps, while overlap, reordering, count, context,
or child-reproduction mismatches are rejected.

The active v4 tokenizer identity is pinned to Qwen/Qwen3.8-27B revision
`1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, vLLM `0.27.1` commit
`6e448d0ea9bf3d88d898b65449ca6dc2aec170ac`, and tokenizer identity hash
`759bd3366ecac4a2e0dcd307ac758476a709f045af4f80201fe9e020823bfc24`.
Before any v4 context freeze, the controller must use the attested offline
sidecar `qwen-offline-tokenizer-sidecar-v1` in
`miner/qwen_tokenizer_sidecar.py` and
`ops/qwen/qwen_tokenizer_sidecar_runner.py`. The sidecar runs only in
`benchme/vllm-gh200@sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`,
with Python `3.12.13`, transformers `5.15.1`, tokenizers `0.22.2`, and vLLM
`0.27.1`; it mounts the exact revision snapshot and read-only blob targets,
uses `--network none` and `--read-only`, and never starts a server or loads
weights. Its exact snapshot manifest hash is
`3ae59b9fed1447ef8a98a82f49c18d32485c92057f0aea38611a94d4d1745905`, its
chat-template hash is
`c3cf9e34abf4f9e36c2d72165aa9c132d3e2a725b6c2586aaa3a8af9d7a81041`, and its
`apply_chat_template` options are `tokenize=true`,
`add_generation_prompt=true`, `enable_thinking=false`, and
`return_dict=false`. Any image, revision, artifact, runtime, template,
request, or returned-ID mismatch fails closed without provider construction.

The historical `prompts.spec_leaks` function remains unchanged. v4 records
use `spec-leak-lint-v2`, whose hash is persisted with each handoff; definition
and class names require exact Python identifier tokens, while assignment/local
targets require exact code styling or a distinctive underscore/dunder/capital
identifier. Ordinary prose such as aliases, defaults, names, initialization,
parameters, and signatures is not treated as leakage unless the introduced
identifier itself is exact code-styled evidence.

Lint-v2 reconstructs complete parent/child AST symbol tables controller-side,
including multiline/tuple/walrus/loop/with/except/comprehension assignments
and import aliases. Those symbols and child/reference source are never added
to the model prompt; lint runs only after the durable response is received.

The v4 freeze helper applies the existing source-size/file-count policy only
after context preflight: minimum unexcluded small single-file source, maximum
unexcluded large single-file source, and maximum file-count/source-size
unexcluded multi-file source. The resulting three cases, prompt/context/lint/
controller/profile/tokenizer hashes, and caps must be persisted before any
future provider startup. No v4 capsule, root, or model call exists in this
Phase 1 revision.

## Phase 2 continuation — v5 endpoint apparatus stop

The v4 ID was consumed only by three HTTP-404 attempts with no model output or
tokens and remains historical. The same three frozen capsules were rebound to
the fresh v5 IDs after the attested offline tokenizer sidecar and exact
schema-2 freeze. The v5 freeze record is
`miner/out/qwen-pipeline-rd/qwen38-task5-v5-tokenizer-sidecar-preflight-v2/freeze-record.json`
with SHA `1e18143664aeb133801b30b335ba01186df98567735228683d7ae494ab7694e0`.

The v5 controller requires `BENCHME_QWEN_BASE_URL` to normalize exactly to
`http://127.0.0.1:18000/v1`, derives the chat endpoint through the central
Qwen URL helper, and performs `GET /v1/models` before constructing a provider.
The private pinned server was started once and the model card returned the
exact served alias `benchme-qwen3.8-27b-bf16` and repository root
`Qwen/Qwen3.8-27B`, but vLLM's actual card had no revision field. Because the
required exact revision could not be attested by that pre-provider response,
the v5 run stopped before provider construction and before any chat request.
The raw response packet is
`miner/out/qwen-pipeline-rd/qwen38-task5-v5-tokenizer-sidecar-preflight-v2/live-model-preflight-stop.json`
with response SHA
`3fe000c7d27efd1a1f9582ab31190989589cae977eed31a2e15a2c9f2f0afbc0`.
No v5 spec or DSH alternate denominator exists. This is the terminal v5
apparatus stop required by the continuation rule; no further version loop or
quality treatment is authorized. The Qwen container, tunnel, and container
record were stopped/removed; the Lambda VM remains running.
