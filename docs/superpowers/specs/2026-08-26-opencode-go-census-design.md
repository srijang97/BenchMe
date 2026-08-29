# OpenCode Go DeepSeek Census Design

## Decision

Run a fresh, guarded OpenCode Go `deepseek-v4-flash` treatment over the locked
322-capsule census. The primary estimand is the complete model-harness-context-
tools-budget-environment-verifier pipeline, not the model in isolation.

The new arm uses the actual Claude census schedule as its frozen comparison
frame:

- 322 fresh, tool-free behavioural specification sessions;
- 264 alternate logical rows on the exact Claude alternate identities;
- 1,266 semantic logical rows on the exact Claude semantic identities;
- 1,852 terminal logical rows in total.

The schedule is derived once, before any OpenCode census outcome, from:

- `docs/miner/2026-08-20-census-capsules.json`, SHA-256
  `07125058d09b72c93f85d69611a7b6a8630cc81b64e6337f1248bf9d5e9a22e6`;
- the frozen Claude census manifest
  `miner/out/patches-2026-08-20-census-capsules/manifest.jsonl`, SHA-256
  `c02b7ff201912d61bae32900af679fed5ac1a0b540cd505f1386b4c66b4430ed`.

The derived schedule is committed as a compact identity-only artifact. It
contains no Claude patch, result, prompt text, specification, adjudication, or
validation verdict. The Claude worktree remains untouched.

This run covers the 322-capsule census. The previously completed OpenCode
30-capsule pilot remains a separate prior arm and is not silently pooled into
the primary census estimates. The 50-capsule held-out set is likewise not added
to this census after the treatment is frozen.

## Research-Grade Scope Boundary

This is an experimental arm, not a production service. The implementation must
preserve treatment identity, prevent information leakage or unsafe writes,
retain every attempted outcome, and support reproducible external validation.
It does not need release-grade operational ceremony.

The completed 30-capsule pilot is accepted as prior evidence for the unchanged
container, guard, tool allowlist, candidate extraction, and jobs=4 envelope.
The census changed planner/controller code, so one compact current-branch
integration smoke remains necessary. Repeating the full boundary, exact-edit,
concurrency, staged-review, and archive-review sequence is not.

The streamlined rule is:

- one deterministic pre-live verification of the frozen treatment;
- one synthetic exact-edit smoke plus four final specification rows at jobs=4;
- one small mechanical checkpoint in each live stage;
- automatic continuation after a clean checkpoint;
- one external validation and one final deterministic reconciliation.

No gate may fail because a generated specification or patch is low quality.
No independent model review is required for completion. One may be used if
agent quota is available, but only a concrete safety, identity, or evidence-
integrity defect can block live outcomes.

## Approaches Considered

### Expand to every structurally possible OpenCode call

This would schedule all four semantic angles for every capsule and two
alternates for every single-source capsule. It could measure additional
OpenCode yield, but its denominators would differ from Claude's actual census
and would weaken the immediate comparison. Reject for this primary run.

### Reuse Claude specifications

This would isolate editing more narrowly, but it would not measure a deployable
OpenCode pipeline and would condition DeepSeek on another model's output.
Reject. Every OpenCode alternate must use its own frozen fresh specification.

### Chosen: exact Claude logical schedule, fresh OpenCode pipeline

Freeze the exact Claude downstream identities while generating fresh OpenCode
specifications. If an OpenCode specification is unusable, every scheduled
alternate for that capsule becomes a terminal `spec_unusable` row without a
replacement model call. This preserves the matched intention-to-treat
denominator and measures the complete pipeline honestly.

## Reused Safety Envelope

The treatment reuses the independently approved 30-capsule OpenCode v1 safety
envelope without outcome-conditioned tuning:

- OpenCode 1.18.15 and model `opencode-go/deepseek-v4-flash`;
- maximum 32 model steps, 16,384 output tokens, and 1,800 seconds wall time;
- jobs=4, already supported by the matched synthetic concurrency result;
- one accepted provider attempt per logical key and zero controller repair
  turns;
- non-root pinned container, read-only root, dropped capabilities,
  `no-new-privileges`, bounded PIDs, and separated workspace/config/runtime/
  evidence mounts;
- specification sessions with no model tools;
- alternate and semantic sessions limited to guarded `read`, `glob`, `grep`,
  and exact existing-file `edit`;
- no tests, Git metadata, credentials, hidden evaluator data, execution
  feedback, web, shell, MCP, LSP, skills, subagents, or arbitrary writes;
- append-only raw sessions, tool traces, guard ledgers, tree manifests,
  authoritative diffs, and terminal rows;
- controller-side credential-value scanning before evidence acceptance.

The completed 30-pilot plan and outcomes remain immutable historical evidence.
Because a plan binds the controller-source hash, a fresh plan built after the
census generalization must carry a new hash. The controller must reject, not
resume or relabel, old run roots whose historical plan hash differs.

The model may attempt disallowed actions. Such attempts are evidence to retain,
not reasons to weaken the guard. Unsafe access or writes stop the run; ordinary
model-quality failures, no-change, and wrong patches do not.

## Information Boundaries

### Specification

Use the existing specification prompt contract: commit subject, canonical
reference source diff, and enclosing parent-source regions. The workspace is
empty and every model tool is denied. Freeze all 322 terminal specification
rows and one hash-bound handoff before any alternate is prepared.

### Alternate

Use the capsule's buggy parent source plus its accepted fresh OpenCode
behavioural specification. Expose no reference fix or tests. The model may
read/search only the staged source tree and may edit only the exact pre-existing
target source path frozen for that identity.

### Semantic

Use the gold-applied source tree, canonical reference source diff, and the
exact frozen semantic angle from the Claude schedule. Expose no tests or
execution feedback. Candidate validation later applies the patch against the
gold-applied base.

## Schedule and Identity Contract

The committed schedule records, in canonical order:

- all 322 census SHA/parent pairs for specification rows;
- each of the 264 Claude alternate `(capsule_sha, sample_index)` identities;
- each of the 1,266 Claude semantic `(capsule_sha, angle, sample_index)`
  identities;
- the source artifact hashes and derivation version;
- the final schedule SHA-256.

No model-output field may influence membership. Duplicate, unknown, missing,
or reordered identities fail preflight. A completed logical key is never
regenerated or overwritten.

The first three specification rows are a transport tripwire. After all 322
specifications are frozen, a deterministic downstream tripwire selects the
first three capsules in census order that have both matched alternate and
semantic identities. Those downstream outcomes are part of the final 1,852
rows, not extra benchmark calls.

## Quota-Aware Pause and Resume

The controller runs untouched keys in bounded chunks at jobs=4. It maintains
two append-only ledgers:

1. terminal logical outcomes;
2. physical launch attempts, including provider quota denials.

A provider limit detected before a session produces a valid model outcome is
recorded as `quota_pause`, stops new dispatch, and does not create a terminal
logical row. After a reset or top-up, only the untouched logical key may be
launched under a fresh physical identity. A valid model outcome always consumes
the logical key, even when its patch is wrong, empty, or low quality.

The first live specification checkpoint is four terminal rows. The controller
checks only treatment identity, durable terminal/raw evidence, credential
scanning, and absence of unexpected tools or writes. If clean, the same frozen
stage continues automatically; there is no reviewer or quality gate.

After the 322-row specification handoff is frozen, the first downstream
checkpoint is the already scheduled 6 alternate and 12 semantic rows. If their
mechanical evidence is clean, all untouched downstream keys continue
automatically. The controller may use bounded dispatch internally, but manual
review and cost reconciliation are required only at the two checkpoints, quota
pause, stage completion, or a safety/evidence stop. Provider quota errors pause
the automation; they never trigger selective retries or prompt changes.

## Gate Sequence

1. Accept the completed schedule/planner/quota-controller work and close the
   current preflight/report task with its existing focused verification.
2. Run one combined pre-live gate: focused safety/identity tests, static checks,
   the redacted freeze packet, and one bounded controller audit limited to
   treatment drift, unsafe access/write, or evidence corruption. An independent
   model review is optional, not a gate.
3. Run one synthetic exact-edit smoke under the current runner. Require the
   exact allowed edit, complete traces, no outside write or credential match,
   and clean child shutdown. Prior pilot evidence plus offline guard tests cover
   the unchanged boundary; do not repeat its jobs=1/jobs=4 comparison.
4. Run four final specification rows at jobs=4 as the current-controller
   mechanical checkpoint, then continue
   untouched specification keys automatically to 322 and freeze the handoff.
5. Materialize scheduled `spec_unusable` rows, run the scheduled 6-alternate /
   12-semantic mechanical checkpoint, then continue all untouched downstream
   keys automatically to exact 1,852-row accounting or quota pause.
6. Stop runtime children and run the unchanged external validator on frozen
   patches and controls only.
7. Produce one deterministic pre-adjudication report with exact denominators,
   matched Claude/OpenCode-30 comparisons, usage, latency, safety, and tool
   traces. Preserve one verified evidence archive plus its hash inventory.
8. Run one final controller-side count/hash/credential reconciliation, commit
   the report, and publish the provenance branch without merging historical
   stacks. Do not add a separate final model-review gate.

## External Validation

Use the existing `miner/patchrun.py` contract without exposing tests to the
generator:

- NULL and GOLD controls are generated and validated independently;
- alternates apply to the buggy parent;
- semantics apply to the gold-applied source;
- applicability, hidden-oracle kills, regression kills, survivors, apparatus,
  invalid patches, and unstable test identities are reported separately;
- intention-to-treat denominators remain 264 alternates and 1,266 semantics,
  even when OpenCode emits no patch.

## Explicit Adjudication Exclusion

This run does **not** source-adjudicate survivors. It must not invent a new
alternate or semantic review rubric, dispatch a survivor reviewer, or report
survivor correctness/meaningfulness claims. It freezes every survivor's
canonical patch, family, angle, source base, and validation provenance for a
later phase.

That later phase will first inspect the Claude/Codex survivor-adjudication
methodology and then reproduce the same rubric, context boundary, reviewer
instructions, blinding, and reporting format across both tracks. Until then,
the census report uses only mechanical generation, safety, and external
execution-validation language.

## Git and GitHub Strategy

- Develop and run only on `codex/opencode-go-census-v1`, forked from the
  approved OpenCode pilot commit `f5c019c`.
- Do not modify, rebase, merge, or depend on the active Claude/main worktree.
- Keep the historical Qwen and DSH branches as local provenance; do not open a
  giant stacked PR from them.
- Push the census branch as an experiment/provenance branch after secret scan
  and preflight, but do not merge it directly to `main`.
- After the experiment, create small main-based integration PRs for
  provider-neutral evidence contracts and the guarded OpenCode runner. Keep
  bulky raw evidence out of Git; commit only verified inventories, hashes,
  schedules, reports, and reusable code.
- Preserve raw evidence in one verified local archive with a committed hash
  inventory. A second durable copy is recommended housekeeping, not an
  experiment-completion gate.

## Completion Criteria

The run is complete when:

- all 1,852 logical rows are terminal and uniquely accounted for;
- all accepted evidence passes credential, path, tree, and trace audits;
- all candidate patches have frozen validation results or an explicitly
  preserved validator apparatus outcome;
- survivor artifacts are frozen but not adjudicated;
- usage, cost, latency, concurrency, and comparison metrics are reproducible;
- the single pre-live verification approves the frozen treatment, and the live
  synthetic/checkpoint evidence remains mechanically clean;
- one verified evidence archive and hash inventory exist;
- the experiment branch, archive inventory, and future PR extraction strategy
  are coherent and documented.
