# Qwen DSH Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preserve the successful Qwen + DeepSeek Harness alternate quality while ending completed sessions earlier and measuring safe case-level concurrency.

**Architecture:** Add one out-of-tree-compatible DSH plugin to register a terminal `finish_edit` tool and reject a seventeenth model request, while leaving Qwen, vLLM, DSH, tool permissions, response cap, and external validation unchanged. First validate the treatment serially on one fresh three-case panel, then benchmark client concurrency at jobs 1, 2, and 4 on synthetic development tasks without changing the server between arms.

**Tech Stack:** Python 3.14, pytest, Node.js 24 `node:test`, Docker ARM64, `@deepseek-ai/dsh@0.1.1-rc.2`, vLLM 0.27.1, Qwen/Qwen3.8-27B BF16.

## Global Constraints

- Work only in `C:\Users\Srijan\Documents\BenchMe\.worktrees\qwen-dsh-prototype` on `codex/qwen-dsh-prototype`.
- Do not push, open a PR, merge, terminate the Lambda VM, or expose a public model endpoint.
- Preserve all prior experiment IDs and artifacts. Never overwrite, resume, selectively retry, or regenerate a completed model outcome.
- Keep `Qwen/Qwen3.8-27B` revision `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, BF16, vLLM 0.27.1, DSH `0.1.1-rc.2`, non-thinking mode, one parallel tool call, zero DSH retries, and 8,192 output tokens per response.
- Keep the external container, no-network, no-credentials, no-`.git`, target-only acceptance, and hidden external-validation boundaries unchanged.
- The plugin may end a turn cleanly or reject a seventeenth request. It must not alter files, inspect hidden evidence, retry requests, change sampling, or fabricate a successful status.
- Use TDD: observe each new focused test fail for the intended missing behavior before writing production code.
- Run only focused tests. Do not run the full repository suite or perform repeated review waves.
- Record exact model/revision/precision/thinking mode, DSH/vLLM/image identities, prompt/profile/plugin hashes, step/tool counts, token counts, TTFT, total latency, finish reasons, request IDs, retries, exit status, and Lambda cost.

---

### Task 1: Terminal Tool, Step Guard, and Optimized Prompt

**Files:**
- Create: `ops/dsh/benchme-budget-core.mjs`
- Create: `ops/dsh/benchme-budget-plugin.mjs`
- Create: `ops/dsh/tests/benchme-budget-core.test.mjs`
- Modify: `ops/dsh/Dockerfile`
- Modify: `ops/dsh/benchme.cordis.patch.yml`
- Modify: `miner/deepseek_harness.py`
- Modify: `miner/tests/test_deepseek_harness.py`
- Modify: `docs/miner/qwen-dsh-runbook.md`

**Interfaces:**
- `createPreStepLimiter(maxSteps: number)` returns an `agent/pre-step` waterfall listener with per-agent request counts. It delegates the first 16 accepted entries and returns `{ kind: 'reject' }` before request 17.
- `finishEdit(exec)` calls `exec.concludeTurn()` exactly once and returns a short terminal result string.
- The Cordis plugin registers native tool `finish_edit` and the pre-step limiter with `maxSteps: 16`.
- `DshRunPlan.max_model_steps` is `16`; the existing response and wall limits remain 8,192 and 900.

- [ ] **Step 1: Add failing Node behavior tests**

Create `ops/dsh/tests/benchme-budget-core.test.mjs` using `node:test` and `node:assert/strict`. Test real exported behavior with fake agent identities and a real asynchronous `next` callback:

```javascript
import test from 'node:test'
import assert from 'node:assert/strict'
import { createPreStepLimiter, finishEdit } from '../benchme-budget-core.mjs'

test('step limiter admits sixteen model requests and rejects the seventeenth', async () => {
  const listener = createPreStepLimiter(16)
  const agent = {}
  let delegated = 0
  for (let request = 1; request <= 16; request += 1) {
    const result = await listener({ agent }, async () => {
      delegated += 1
      return { kind: 'enter', messages: [] }
    })
    assert.equal(result.kind, 'enter')
  }
  assert.deepEqual(await listener({ agent }, async () => {
    delegated += 1
    return { kind: 'enter', messages: [] }
  }), { kind: 'reject' })
  assert.equal(delegated, 16)
})

test('step limiter counts agents independently and does not count downstream rejection', async () => {
  const listener = createPreStepLimiter(1)
  const first = {}
  const second = {}
  assert.deepEqual(await listener({ agent: first }, async () => ({ kind: 'reject' })), { kind: 'reject' })
  assert.equal((await listener({ agent: first }, async () => ({ kind: 'enter', messages: [] }))).kind, 'enter')
  assert.equal((await listener({ agent: second }, async () => ({ kind: 'enter', messages: [] }))).kind, 'enter')
})

test('finishEdit marks the successful tool result terminal exactly once', () => {
  let conclusions = 0
  const value = finishEdit({ concludeTurn() { conclusions += 1 } })
  assert.equal(conclusions, 1)
  assert.equal(typeof value, 'string')
  assert.ok(value.length > 0)
})
```

- [ ] **Step 2: Verify Node RED**

Run:

```text
node --test ops/dsh/tests/benchme-budget-core.test.mjs
```

Expected: FAIL because `benchme-budget-core.mjs` does not exist.

- [ ] **Step 3: Add failing Python contract tests**

Extend `miner/tests/test_deepseek_harness.py` to establish these observable contracts:

```python
def test_optimized_plan_freezes_step_budget_and_prompt_boundary():
    case = load_dsh_panel(PANEL)[0]
    plan = build_run_plan(case, "qwen38-dsh-alternate-3case-optimized-v1")
    assert plan.max_model_steps == 16
    assert plan.max_response_tokens == 8192
    assert "finish_edit" in plan.dsh_task_prompt
    assert "Python, pytest, and Git are unavailable" in plan.dsh_task_prompt
    assert "Hidden validation runs externally" in plan.dsh_task_prompt
    assert "step 10" in plan.dsh_task_prompt


def test_optimized_runtime_mounts_terminal_tool_and_step_guard():
    dockerfile = (ROOT / "ops" / "dsh" / "Dockerfile").read_text()
    profile = (ROOT / "ops" / "dsh" / "benchme.cordis.patch.yml").read_text()
    assert "benchme-budget-plugin.mjs" in dockerfile
    assert "benchme-budget-plugin.mjs" in profile
    assert "maxSteps: 16" in profile
```

- [ ] **Step 4: Verify Python RED**

Run:

```text
python -m pytest miner/tests/test_deepseek_harness.py -q
```

Expected: FAIL because the plan has no step budget and the plugin/profile are absent.

- [ ] **Step 5: Implement the pure limiter and terminal operation**

Create `ops/dsh/benchme-budget-core.mjs`. Validate that `maxSteps` is a positive integer. Count only downstream `{ kind: 'enter' }` decisions in a `WeakMap` keyed by agent. Return `{ kind: 'reject' }` without calling `next` after the admitted count reaches the cap. `finishEdit(exec)` must call `exec.concludeTurn()` and return a stable short success string.

- [ ] **Step 6: Implement and mount the DSH plugin**

Create `ops/dsh/benchme-budget-plugin.mjs` using the official `@deepseek-ai/dsh-tools` `defineTool` API. Export `name`, `inject = ['tools']`, and `apply(ctx, config)`. Register:

```javascript
ctx.on('agent/pre-step', createPreStepLimiter(config.maxSteps))
ctx.tools.register(defineTool({
  name: 'finish_edit',
  description: 'Call exactly once after inspecting the final target file to submit the completed edit and end the session.',
  parameters: {},
  output: {
    schema: { type: 'string' },
    render: (_args, value) => [{ type: 'text', text: value }],
  },
  async execute(_args, exec) {
    return finishEdit(exec)
  },
}))
```

Place both plugin files inside the pinned global DSH package tree in `ops/dsh/Dockerfile`, where their bare import resolves against the same pinned DSH dependencies. Insert the plugin as one absolute-path Cordis row in `benchme.cordis.patch.yml` with `maxSteps: 16`. Do not enable any other DSH plugin or tool.

- [ ] **Step 7: Implement the optimized prompt and frozen plan field**

Add `max_model_steps: int` to `DshRunPlan`, set it to 16, and replace the misleading test instruction in `render_alternate_task()` with:

```text
- Python, pytest, and Git are unavailable inside this runtime. Do not search for or retry them.
- Hidden validation runs externally after you finish; do not attempt to discover it.
- Inspect the target and relevant surrounding source, make the smallest correct edit, inspect the final target file, then call finish_edit exactly once.
- You have at most 16 model steps. Aim to complete and call finish_edit by step 10.
```

Retain the target-only, no-network, no-Git-history, minimal-change, subject, and behavioral-specification clauses. Do not expose tests, oracle material, reference patches, or prior outcomes.

- [ ] **Step 8: Verify GREEN locally**

Run only:

```text
node --test ops/dsh/tests/benchme-budget-core.test.mjs
python -m pytest miner/tests/test_deepseek_harness.py -q
python -m py_compile miner/deepseek_harness.py
```

Expected: all focused checks pass.

- [ ] **Step 9: Verify the pinned image without a model call**

Build a fresh versioned image tag. Run the plugin's Node tests inside the image and run DSH `--dump-config` with the optimized patch. Confirm exactly one `finish_edit` registration row, `maxSteps: 16`, existing bash/editor tools only, non-thinking mode, and no model request. Preserve the build digest and config dump.

- [ ] **Step 10: Update the focused runbook and commit locally**

Document the optimized treatment IDs, terminal-tool semantics, hard cap, prompt version, immutable-outcome rule, serial quality gate, and later concurrency gate in `docs/miner/qwen-dsh-runbook.md`. Commit only Task 1 files locally. Do not push.

---

### Task 2: Fresh Serial Quality and Step-Budget Gate

**Files:**
- Modify: `docs/miner/qwen-dsh-development-ledger.md`
- Modify: `docs/AGENTS_LOG.md`
- Create ignored immutable evidence under: `miner/out/dsh-optimization/`

**Interfaces:**
- Synthetic ID: `qwen38-dsh-finish-budget-tripwire-v1`.
- Panel ID: `qwen38-dsh-alternate-3case-optimized-v1`.
- Quality comparison baseline: `qwen38-dsh-alternate-3case-v1`.

- [ ] **Step 1: Pre-register and hash the treatment**

Record the exact commit, prompt/profile/plugin/image hashes, panel order, model/runtime identity, budget, success thresholds, and IDs before the first model request. Confirm all output directories are new and empty.

- [ ] **Step 2: Run one synthetic tripwire**

Start the pinned model privately, run the fresh synthetic task once, and require: target-only non-empty syntactically valid edit; `finish_edit` in the transcript; no more than 16 model requests; no Python/pytest/Git search; terminal exit; complete observability. An apparatus failure before a valid model outcome gets the smallest TDD repair and a fresh versioned ID. A valid wrong outcome is preserved and stops Task 2.

- [ ] **Step 3: Run the exact serial three-case panel once**

Run shortest, lower-median, and longest in committed order with no setting changes, retries, or selective regeneration. Preserve each case before starting the next.

- [ ] **Step 4: Audit quality and optimization**

Require 3/3 target-only applicable patches and at least 2/3 substantively correct under the same hidden external validator. Report per case: final-edit step, terminal-tool step, model requests, post-final-edit steps, tools, processed input/output tokens, TTFT, total model-loop time, wall time, retries, exit/finish reason, and cost. Compare with baseline totals of 53 steps, 544,466 processed input tokens, 24,983 output tokens, and 445.198 seconds model-loop time.

Optimization targets are median model requests at most 12, at least 35% fewer output tokens, and at least 25% less model-loop time. Quality governs deployment; missed optimization targets trigger analysis, not outcome-conditioned reruns.

- [ ] **Step 5: Stop services and record evidence**

Stop DSH/model containers and tunnels, leave the Lambda VM running, append the development ledger and AGENTS log, and commit the evidence summary locally without raw reasoning text.

---

### Task 3: Bounded Case-Level Concurrency Benchmark

**Files:**
- Create or modify only if needed for a reusable launcher: `ops/dsh/run_batch.sh`
- Create or modify focused launcher tests only if production launcher code is added.
- Modify: `docs/miner/qwen-dsh-development-ledger.md`
- Modify: `docs/AGENTS_LOG.md`
- Create ignored immutable evidence under: `miner/out/dsh-concurrency/`

**Interfaces:**
- Jobs arms: `1`, `2`, `4` only.
- vLLM remains unchanged: prefix caching enabled, chunked prefill enabled, `max-num-seqs=8`, `max-num-batched-tokens=8192`.
- Each arm uses a fresh immutable ID and the same optimized prompt/profile/model settings.

- [ ] **Step 1: Freeze a six-task synthetic development panel**

Use six small repository-editing tasks with target-only acceptance and no hidden benchmark cases. Match the three observed context-size bands where practical. Hash every starting workspace, prompt, and expected behavioral validator. Do not use the frozen alternate panel for throughput tuning.

- [ ] **Step 2: Add a minimal bounded launcher only if necessary**

If the existing operator cannot launch isolated cases concurrently, write failing focused tests for jobs validation, unique output directories, and fail-closed aggregate status; then implement the smallest launcher. It must accept only jobs 1, 2, or 4, never share workspaces/session homes/output paths, preserve every result, and never retry.

- [ ] **Step 3: Run jobs 1, 2, and 4 in order**

Use a fresh immutable experiment ID for each arm. Do not alter the server or task profile between arms. Stop an arm on OOM, transport instability, corrupted evidence, or p95 latency exceeding twice the jobs=1 reference; preserve completed outcomes.

- [ ] **Step 4: Select the operational profile**

For each arm report total wall time, qualified edits/hour, cost per qualified edit, p50/p95 TTFT, p50/p95 case latency, aggregate input/output tokens, model steps, failures, retries, GPU utilization when available, and peak KV/cache pressure when available. Select the highest concurrency whose quality remains unchanged and whose p95 latency/transport stability stay inside the stop rules. Do not assume jobs=4 wins.

- [ ] **Step 5: Stop services, record, and commit locally**

Stop DSH/model containers and tunnels, leave Lambda running, record the selected production candidate and uncertainty, append logs, run the focused tests that cover changed code, and commit locally. Do not push.

---

## Completion Gate

The optimization is complete when focused tests are fresh and passing, the optimized three-case treatment has immutable quality/step/token/latency evidence, all three concurrency arms are either completed or stopped by a preregistered rule, services are stopped, the branch is clean, and a production recommendation identifies exact prompt/plugin/profile hashes, step cap, concurrency, throughput, cost, quality, and remaining uncertainty.
