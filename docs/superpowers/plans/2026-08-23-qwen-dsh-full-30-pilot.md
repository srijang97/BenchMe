# Qwen DSH Full 30-Capsule Pilot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Execute and audit the frozen 30-capsule Qwen workload as 30 specifications, 36 standard-DSH alternates, and 120 full-source standard-DSH semantic mutants.

**Architecture:** Extend the existing family-general DSH planner with a named generous measurement treatment and a full-source gold-applied semantic workspace. Keep the established direct specification path and pipeline counts, restore a separate standard DSH batch launcher, repair the runtime attestor by replaying preserved Docker evidence, then run one three-capsule apparatus tripwire followed immediately by the remaining frozen workload.

**Tech Stack:** Python 3.14, pytest, Node.js 24, Docker ARM64, `@deepseek-ai/dsh@0.1.1-rc.2`, vLLM 0.27.1, Qwen/Qwen3.8-27B BF16.

## Global Constraints

- Work only in `C:\Users\Srijan\Documents\BenchMe\.worktrees\qwen-dsh-prototype` on `codex/qwen-dsh-prototype`.
- Use Qwen revision `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, BF16, vLLM 0.27.1, DSH 0.1.1-rc.2, non-thinking mode, and the existing non-thinking sampler.
- The treatment is 32 model steps, 16,384 tokens per response, 1,800 seconds, one parallel tool call, zero retries, jobs=4.
- Preserve all prior IDs and artifacts. Use fresh pilot IDs and never overwrite or selectively regenerate a completed logical outcome.
- Alternates receive full buggy-parent source but no fix/tests/oracle/Git/credentials/network. Semantics receive full gold-applied source and the reference diff but no tests/oracle/Git/credentials/network.
- Complete all 186 logical outcomes regardless of model quality. Stop only for credentials, unsafe access/write, corrupt persistence, or an unusable pinned runtime.
- Use focused tests during development; no repeated review waves or unrelated full suite.
- Stop model/DSH containers, networks, and tunnels after live work; leave the Lambda VM running.
- Commit locally only. Do not push, open a PR, or merge.

---

### Task 1: Generous Standard-DSH Treatments

**Files:**
- Modify: `miner/dsh_pipeline.py`
- Modify: `miner/deepseek_harness.py`
- Modify: `ops/dsh/benchme-budget-core.mjs`
- Modify: `ops/dsh/benchme-budget-plugin.mjs`
- Create: `ops/dsh/benchme.cordis.full-pilot.patch.yml`
- Create: `ops/dsh/run_case_standard.sh`
- Create: `ops/dsh/run_batch_standard.sh`
- Test: `miner/tests/test_dsh_full_pilot.py`
- Test: `ops/dsh/tests/full-pilot-contract.test.mjs`

**Interfaces:**
- `FullSourceSemanticRequest` freezes parent/gold identities, full source bytes, reference diff, angle, and gold-touched write paths.
- `stage_full_source_semantic_workspace(...)` writes the gold-applied source-only tree and returns an authoritative preimage.
- `DshTreatmentPlan` accepts only the legacy 16/8192/900 treatment or the named full-pilot 32/16384/1800 treatment.
- Standard launchers require family, frozen profile/image, one attempt, jobs=4, and terminal raw-session evidence.

- [ ] Write focused Python and Node tests first for the new treatment, source/test filtering, gold application, write allowlist, family terminal tools, and exact limits; run them and record the expected RED.
- [ ] Implement the minimum family-general changes and separate standard launcher/profile.
- [ ] Run the focused Python/Node tests GREEN, pycompile/syntax checks, and `git diff --check`.
- [ ] Commit locally.

### Task 2: Runtime Attestation Replay and Pilot Driver

**Files:**
- Modify: `miner/qwen_runtime_attestation.py`
- Create: `miner/qwen_full_pilot.py`
- Test: `miner/tests/test_qwen_full_pilot.py`
- Modify: `docs/miner/qwen-dsh-runbook.md`

**Interfaces:**
- Runtime validation accepts only the pinned image's exact bare or absolute `vllm serve` representation, requires resolved `/usr/local/bin/vllm`, validates Docker `HostConfig.Mounts`/runtime `Mounts` read-only semantics, and preserves every existing digest/model/offline check.
- The driver freezes exact tripwire and 30-capsule plans, materializes isolated workspaces/prompts/manifests, launches direct specifications and standard DSH batches, persists one terminal row per logical key, and never retries.
- Tripwire quality does not gate continuation; only mechanical integrity does.

- [ ] Add focused RED tests using the preserved real Docker inspect shape and exact 186-count plan.
- [ ] Implement the minimum attestor and driver changes.
- [ ] Run focused GREEN tests and one no-model dry-run proving 30/120/36 identities and zero live calls.
- [ ] Commit locally.

### Task 3: Three-Capsule Apparatus Tripwire

- [ ] Freeze three callable capsules from the 30-capsule source, including varied source size and at least one multi-file semantic reference.
- [ ] Start the pinned private Qwen server, verify runtime attestation, and run jobs=4 for three specs, six alternates, and twelve semantics under the final treatment.
- [ ] Verify persistence, raw sessions, authoritative diffs, allowed writes, terminal tools, tokens/steps/latency, and service health. Continue regardless of patch quality if the apparatus is intact.

### Task 4: Full Frozen 30-Capsule Pilot

- [ ] Continue the same immutable treatment through all 30 specifications and freeze the handoff.
- [ ] Run two alternates for each of 18 callable rows at jobs=4.
- [ ] Run four semantic angles for every capsule at jobs=4.
- [ ] Persist every terminal outcome once; never selectively retry or replace.

### Task 5: Validation, Comparison, and Report

- [ ] Run external syntax/applicability, hidden task tests, and parent-regression validation for every structural candidate; preserve unstable-identity contamination separately.
- [ ] Recompute counts, unique IDs, forbidden writes, validity/usefulness, steps, token curves, p50/p95 latency, throughput, retries, GPU/warm/billed cost, and Claude comparisons.
- [ ] Write `docs/miner/2026-08-23-qwen-dsh-full-30-pilot.md`, update the development ledger and `docs/AGENTS_LOG.md`, and commit locally.
- [ ] Use one Luna Fast read-only final evidence/code review; resolve only concrete load-bearing apparatus defects in one bounded wave.
- [ ] Stop all services/networks/tunnels, leave Lambda running, verify the branch is clean and unpushed, and deliver the results.
