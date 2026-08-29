# Qwen three-generator pipeline design

**Date:** 2026-08-23
**Author:** codex agent 9
**Status:** founder-approved autonomous scope through the Step 5 pilot

## Goal

Turn the proven Qwen3.8-27B serving and DeepSeek Harness work into one
dependable BenchMe pipeline for:

1. behavioral specifications;
2. correct, fix-blind alternates; and
3. plausible, intentionally wrong semantic mutants.

The deliverable ends with one frozen 30-capsule pilot. Production-scale
generation beyond that pilot is Step 6 and is not part of this design.

## Evidence this design starts from

- Model: `Qwen/Qwen3.8-27B`, revision
  `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, BF16, no quantization.
- Server: vLLM `0.27.1` on the private Lambda GH200; exact launcher and parser
  canaries are checked in.
- Direct structured nonthinking was structurally clean in the paired smoke;
  the thinking arm was less reliable and much more expensive.
- The optimized DSH alternate panel produced three target-only, source-level
  correct patches. Two passed the strict external runner; one result was
  contaminated by unstable parametrized pytest IDs rather than model quality.
- The optimized DSH treatment uses nonthinking mode, an 8,192-token response
  cap, a hard 16-model-step limit, `finish_edit`, no retries, and serial tools.
- DSH jobs 4 produced 18/18 qualified synthetic edits at 355.58 edits/hour,
  with no retries or failures and p95 case latency 44.66 seconds.
- The old direct 30-capsule Qwen run already contains 30 immutable structured
  specification outcomes and 120 immutable semantic outcomes. They are
  historical evidence, not outputs to overwrite or selectively repair.

Current primary sources support the chosen envelope: the Qwen model card
documents per-request nonthinking and the exact nonthinking sampler; its
official tool template requires native structured tool calls. DSH documents
that its sandbox governs file effects only, not network or process visibility,
so BenchMe's disposable container and internal-network boundary remain the
security boundary.

## Architecture

### One coordinator, two generation transports

The pipeline has one coordinator and two deliberately different transports:

- **Direct structured Qwen** for short schema-bound specification calls.
- **Bounded DSH file editing** for code-producing treatments where serializing
  a whole file or disjoint regions in chat is the observed failure mode.

They share identities, immutable outcome storage, family status vocabulary,
telemetry, staging, validation, and reporting. They do not share prompt
contexts or hidden information.

The coordinator is responsible for stage barriers. Specification outcomes are
persisted and frozen before any alternate session starts. No model request in
one family can observe another family's patch, tests, or execution result.

### Family 1: behavioral specification

Transport: direct OpenAI-compatible chat completion with JSON-schema
constrained decoding.

Mode: nonthinking with the pinned official nonthinking sampler.

The model receives only:

- commit subject;
- reference source diff; and
- enclosing changed source regions from the buggy parent.

It never receives tests, task-test patch, oracle IDs, execution feedback,
another generation, or a writable workspace.

The existing prompt and schema remain unchanged. A new versioned production
recipe changes only `retry.max_attempts` from 3 to 1; the Qwen client therefore
cannot silently consume a second model outcome under one logical ID. A
specification is eligible only when schema-valid, nonempty, `unclear=false`,
and the existing introduced-symbol leakage lint passes. Leakage and unclear
results are substantive spec failures, not apparatus and not retryable.

The existing immutable 30-capsule Qwen specification run is imported by exact
file hash and per-row provenance into the Step 5 bundle if its prompt, schema,
recipe, capsule source, and model identities match the frozen treatment, every
row used had exactly one attempt, and no retry was consumed. This avoids an
outcome-conditioned rerun. A mismatch causes a fresh full-stage ID; individual
rows are never selectively regenerated.

### Family 2: alternate

Transport: the proven optimized DSH treatment.

The agent receives only:

- commit subject;
- one accepted behavioral specification; and
- a disposable buggy-parent source workspace.

The workspace contains source needed to implement the behavior. It contains no
`.git`, credentials, network route except the private model network, task-test
patch, oracle material, reference fix, prior output, or execution result.
Pre-task tests are not executable inside the pinned image and no test or syntax
feedback is returned to the model.

Writes are allowlisted to the capsule's source paths. Single- and multi-file
capsules use the same atomic workspace audit: every changed path must be in the
preregistered allowlist, every changed Python source must compile, and the
authoritative diff must be computed from preserved pre-edit bytes. A completed
empty edit is `no_change`; a forbidden edit is `invalid`; a missing container,
adapter, or transcript is `apparatus`.

The prompt keeps the proven 16-step / finish-tool treatment. Client concurrency
is jobs 4. The three earlier DSH cases remain matched development evidence and
are never represented as a fresh holdout.

### Family 3: semantic mutant

The estimand is a local, plausible, intentionally wrong near-miss—not a broad
rewrite and not the original bug.

The control treatment remains the existing direct region/splice path because
it has the strongest established line-level boundary. In parallel R&D, one
separately labelled **DSH virtual-region** treatment is permitted on a fresh
matched development panel. It is not pooled with the historical direct arm.

For the DSH virtual-region treatment, the agent receives only:

- commit subject;
- one mutation angle;
- reference source diff;
- buggy-parent enclosing/changed source regions; and
- virtual editable files containing exactly those regions plus deterministic
  source-coordinate metadata.

It receives no repository, related files, tests, oracle, generated alternate
specification, network, Git history, or execution feedback. The controller
maps the edited virtual files back through the existing splice machinery and
retains the existing post-splice syntax and drift guards. Thus DSH changes the
edit interface while the region estimand remains explicit.

The semantic profile exposes a separate terminal `finish_semantic_edit` tool
whose required arguments are `why_wrong`, a concrete `distinguishing_input`,
and confidence. The claim is evidence only; confidence never gates acceptance.
It is recorded from the terminal tool event and is never spliced into source.

The direct and virtual-region DSH arms are compared on a fresh three-case
development panel. The selected treatment is frozen before the 30-capsule
pilot. Selection is quality-first: plausible-wrong validity and executable
witness, then structural yield, then latency/tokens. If DSH does not improve
quality without weakening the region boundary, direct structured generation
remains the production candidate.

## Shared records and status vocabulary

Every logical outcome records:

- exact experiment, run, capsule, family, sample, and request/session IDs;
- model repository, revision, precision/quantization, served alias;
- thinking mode, reasoning effort, sampling parameters, seed or explicit null;
- recipe, prompt, schema, controller, DSH profile/plugin/image, and source-tree
  hashes as applicable;
- vLLM, DSH, Python, container, CUDA, and driver versions when available;
- input, reasoning, output, content, unassigned, and total token counts;
- queue time, per-turn and aggregate TTFT, decode/loop/wall latency;
- finish/termination reason, step and tool counts, retries, response cap, and
  step-cap flags;
- files read when observable, changed paths, before/after tree hashes,
  authoritative diff hash, claim hash, and validation results;
- Lambda price and warm/billed cost, with unavailable fields stored as null.

The common status dimensions are kept separate:

1. **apparatus** — no trustworthy model outcome due to our runtime;
2. **structural** — output exists, is bounded, nonempty, syntax-valid, and
   applicable;
3. **substantive** — spec is faithful, alternate is correct, or semantic is a
   plausible wrong near-miss with a witness;
4. **hidden verifier** — alternate survives or semantic is killed by the hidden
   task test, with parent-regression results separate.

No composite pass rate hides those dimensions. A valid model outcome is
immutable. Apparatus repair uses tests first and a fresh versioned ID. There
is no selective retry, patch repair after execution, or overwritten artifact.

## Validator stability

Before candidate scoring, the reporter and patch runner gain a prospective,
symmetric pytest identity contract:

- retain raw pytest node IDs as selectors and evidence;
- emit a separate stable ID at collection time from repository-relative test
  path, test function/class identity, and deterministic `callspec` parameter
  indices—never runtime reprs, addresses, UUIDs, temp paths, or unordered
  container rendering;
- apply the same stable identity to NULL, GOLD, and every candidate;
- reject missing mappings, stable-key collisions, multiplicity changes, or
  incomplete phase maps rather than merging tests; and
- run a GOLD-vs-GOLD stability probe per capsule before candidate verdicts.

If stable GOLD maps still differ, that capsule's regression dimension is
`apparatus_contaminated` for every family before candidate inspection. It is
not rescued to `survived`. Raw node IDs and raw maps remain preserved beside
stable maps.

## Staged gates

### Stage 1 — runtime gate

- Focused direct-Qwen, DSH, coordinator, and validator tests pass.
- DSH audit proves its diff against preserved pre-edit bytes.
- Malformed, colliding, and unstable pytest identities fail closed.
- Dry run performs zero provider calls, SSH, output writes, or experiment
  creation.
- Launcher/preflight canaries pass without a model call.

### Stage 2 — specification gate

- Import contract verifies all 30 historical rows by exact hashes, or a fresh
  all-row stage is run under one new ID.
- 30/30 have a terminal structural record.
- Eligible, unclear, leaked, and apparatus denominators are reported.
- A blind three-row comparison against the frozen Claude specifications checks
  observable-behavior fidelity; at least 2/3 must be substantively acceptable.

### Stage 3 — alternate gate

Use three fresh capsules not present in the earlier DSH panel, including one
multi-file case. The two alternate samples for a capsule are independent
sessions with separate immutable IDs.

- apparatus: zero forbidden writes/access and zero missing terminal records;
- structural: at least 3/3 target-allowlisted, nonempty, syntax-valid,
  applicable patches;
- substantive: at least 2/3 independently correct;
- operational: no truncation, no retries, median at most 16 steps, and p95 case
  latency no more than twice the jobs-4 development reference.

A model-quality miss is preserved and stops alternate tuning, but it does not
erase valid semantic/spec evidence. Architecture changes after a valid miss
require a Council ruling.

### Stage 4 — semantic selection gate

Use three fresh matched capsules and one output per treatment. The selected
treatment then uses the four frozen mutation angles as four independent
sessions per capsule.

- zero forbidden context or drift;
- at least 3/3 structural outcomes per selected treatment;
- at least 2/3 plausible-wrong outputs with concrete executable witnesses;
- zero mutants equivalent to the real fix or unchanged parent;
- hidden-verifier kills are reported separately and not used to rewrite the
  generator after inspection.

If both treatments fail, one regular Council decision is required before any
new live tuning. Fable is reserved for an unresolved architecture-level
conflict, not ordinary debugging.

### Stage 5 — unified frozen 30-capsule pilot

Freeze before starting:

- exact 30-capsule order and source hash;
- imported or fresh specification artifact;
- selected semantic treatment;
- alternate and semantic prompts/profiles/controllers;
- model/runtime/image identities;
- 30 specification outcomes, four semantic outcomes per capsule (120 total),
  and two alternate outcomes per callable specification (the callable set is
  frozen before execution; the expected legacy shape is 18 capsules / 36
  alternates and any difference is reported rather than silently broadened);
- jobs setting; and
- every success/reporting rule.

Run order is specification freeze, alternates, semantics, then external
validation. DSH case concurrency is jobs 4. Direct structured calls use a
separately measured bounded client concurrency; jobs 2 is the initial default
unless a no-outcome synthetic probe validates jobs 4.

The report gives explicit denominators for all 30 capsules and for each
eligibility subset. It includes:

- spec eligible/unclear/leaked/apparatus rates;
- alternate structural, substantive-correct, hidden-oracle, parent-regression,
  and apparatus-contaminated rates;
- semantic structural, plausible-wrong-with-witness, hidden-oracle kill,
  accidental-correct, unchanged, and drift rates;
- complete-capsule yield (eligible spec plus qualified alternate plus qualified
  semantic), without replacing the family tables;
- wall time, tokens, steps, latency percentiles, retries, throughput, warm and
  billed cost;
- matched Claude comparisons where exact historical artifacts exist; and
- every deviation and unavailable metric.

Pilot deployment targets are 0 forbidden-access outcomes; at least 29/30
apparatus-clean and 24/30 substantively accepted specifications; at least
114/120 apparatus-clean, 108/120 structurally qualified, 72/120 useful
semantic mutants, and 24/30 capsules with at least one useful mutant; at least
35/36 apparatus-clean, 33/36 structurally qualified, 26/36 correct alternates,
and 13/18 callable capsules with at least one correct alternate. Complete-
capsule yield remains a separate secondary metric. Missing a target is a
measured Step 5 result, not a license for outcome-conditioned reruns.

## Operational boundaries

- Work only on `codex/qwen-dsh-prototype`; commit locally and do not push,
  merge, or open a PR.
- Never terminate the Lambda VM. Stop model/DSH containers, networks, and SSH
  tunnels when no authorized live stage is active.
- No public model endpoint and no credentials in staged workspaces or records.
- Do not modify capsule status, the frozen panel, task tests, or oracle files.
- Use focused tests during iteration. The final gate runs the focused union and
  exact pilot validators; it does not run an unrelated 38-minute repository
  suite merely for ceremony.
