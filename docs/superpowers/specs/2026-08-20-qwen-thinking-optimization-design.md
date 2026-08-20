# Qwen3.8 thinking optimization design

**Status:** Approved in chat by the founder on 2026-08-20; written specification awaiting founder review.

**Owner:** Codex Agent 2.

**Purpose:** Repair the Qwen generation apparatus, establish a correct and reproducible Qwen3.8-27B thinking configuration, and compare it with a fresh non-thinking control on a paired nine-prompt reliability smoke before any 30-capsule thinking pilot is considered.

## Decision summary

Use a staged empirical calibration rather than a broad hyperparameter grid:

1. Land the already-required persistence and `no_change` repairs, plus truthful thinking telemetry.
2. Restart the pinned vLLM server without `structured_outputs_config.enable_in_reasoning=True`.
3. Run one corrected-serving tripwire, then a 12-call, four-recipe thinking diagnostic over three frozen prompts.
4. Freeze the winning thinking recipe before running a paired nine-prompt smoke: nine thinking calls and nine fresh non-thinking controls on the same server.
5. Do not introduce `thinking_token_budget` in the diagnostic or smoke. A later budget experiment is permitted only if observed outputs demonstrate an operational need.

The shared user prompt and context bytes remain unchanged. A tested Qwen-specific instruction, if selected, is a separate hashed system message.

## Evidence and root cause

The retired thinking-v4 smoke returned HTTP 200 and `finish_reason=stop`, but placed output in the reasoning path while leaving normal assistant content empty. This is a serving-format failure, not evidence that Qwen thinking is intrinsically poor.

The server currently starts vLLM 0.27.1 at commit `6e448d0ea9bf3d88d898b65449ca6dc2aec170ac` with:

```text
--reasoning-parser qwen3
--structured-outputs-config.enable_in_reasoning=True
```

vLLM issue `#50948` documents the same failure: when `enable_in_reasoning=True`, the JSON grammar is active from the first generated token, prevents Qwen's normal reasoning transition, and causes grammar-constrained JSON to be classified as reasoning with `content=null`. The proposed fix, PR `#50955`, remains open and unmerged. The pinned vLLM commit postdates the PR's opening but does not contain the fix.

Primary sources:

- Qwen3.8-27B model card: <https://huggingface.co/Qwen/Qwen3.8-27B>
- Exact Qwen3.8 tokenizer/chat template: <https://huggingface.co/Qwen/Qwen3.8-27B/blob/main/tokenizer_config.json>
- Official vLLM Qwen3.8-27B recipe: <https://github.com/vllm-project/recipes/blob/main/models/Qwen/Qwen3.8-27B.yaml>
- vLLM reasoning-output documentation: <https://docs.vllm.ai/en/stable/features/reasoning_outputs/>
- vLLM structured-output documentation: <https://docs.vllm.ai/en/stable/features/structured_outputs/>
- Exact matching vLLM bug: <https://github.com/vllm-project/vllm/issues/50948>
- Still-open proposed fix: <https://github.com/vllm-project/vllm/pull/50955>

The exact Qwen3.8 chat template accepts only `xhigh`, `medium`, and `low` reasoning effort. It rejects `high`. At `xhigh`, the template itself injects a general instruction to think carefully, validate assumptions, consider alternatives, and prioritize correctness. Therefore the baseline does not add a redundant generic "think step by step" prompt.

## Goals

- Preserve the Claude-compatible user prompt and context machinery.
- Correct the thinking/structured-output serving path without changing the pinned model or inference-engine source.
- Make interrupted stages recoverable from each persisted logical outcome rather than an entire buffered stage.
- Classify empty generated diffs as `no_change`, never as usable patches.
- Capture exact recipe, server, prompt-stack, reasoning/content split, token, latency, request, retry, and validation provenance without inventing unavailable measurements.
- Compare the best small-sample thinking configuration against a fresh non-thinking control on the same corrected server.
- Keep diagnostics small, sequential, deterministic, and explicitly separate from pilot evidence.

## Non-goals

- No alternate-stage continuation under the historical non-thinking experiment ID.
- No regeneration or mutation of the completed 120 semantic rows.
- No vLLM source patch, engine upgrade, model revision change, quantization change, schema redesign, or concurrency tuning in this work.
- No broad sampling sweep, prompt search, automatic optimizer, weighted composite score, or post-hoc prompt selection.
- No claim that a 12-call diagnostic or 18-call paired smoke establishes production quality.
- No 30-capsule thinking pilot until the smoke is complete and the founder authorizes the next gate.

## Considered approaches

### Selected: staged single-pass structured thinking

Remove the unsafe server flag, retain `--reasoning-parser qwen3`, use Qwen's official sampling, compare four predeclared thinking recipes on three frozen prompts, and then run a paired nine-prompt smoke.

This isolates the known serving defect, keeps cost and wall time small, and tests prompt adaptation without changing the shared user prompt.

### Rejected: broad grid search

A grid across effort, temperature, top-p, prompt wording, and token budgets would consume many calls and tune against an extremely small, already-observed panel. It would produce a fragile winner without causal clarity.

### Fallback only: two-pass reasoning then constrained finalization

One unconstrained reasoning call followed by a schema-constrained finalization call can avoid parser interaction, but doubles calls, latency, and failure surfaces while changing the original single-call task contract. It is allowed only under a new design if corrected single-pass serving still cannot emit reliable final content.

## Phase 0: mandatory apparatus repairs

No live Qwen request may run until these changes are tests-first, committed, and independently reviewed.

### Per-outcome persistence

The controller must validate and persist every yielded provider outcome before accepting the next yielded outcome for that stage. Workers remain filesystem-free. The controller writes call attempts, raw output, spec/patch artifact, and downstream manifest linkage as one logical persistence operation.

`jobs=1` must retain its existing serial behavior. With `jobs>1`, the dispatcher may preserve stable sequence yielding, but a stage may no longer retain all outcomes in memory and wait for every call before writing any row. A deterministic interruption test must prove that after exactly `N` yielded outcomes, exactly those `N` logical records are resumable and are not called again.

### Provider-neutral `no_change` gate

After constructing `patch_text` for either semantic or alternate generation:

```text
if patch_text == "":
    validation_reason = "no_change"
    patch_path = null
    patch_sha256 = null
```

No zero-byte patch file is created. `no_change` is a model-output failure, not apparatus, not schema-invalid, and never usable or eligible for patch execution.

The reporter must also inspect referenced patch bytes and reclassify historical empty files as `no_change` without modifying historical manifests. This rule applies uniformly to Claude and Qwen artifacts, including the known historical Claude empty patch.

### Thinking observability

Requests set vLLM's `return_token_ids=true`. The streaming client counts token IDs assigned to reasoning and content deltas and records:

- total completion tokens from server usage;
- reasoning token count and final-content token count when every returned token ID can be assigned unambiguously;
- unassigned token count and a token-accounting status when an exact split is unavailable;
- reasoning characters and bytes, final-content characters and bytes;
- whether reasoning was received through `reasoning` or legacy `reasoning_content`;
- whether final content was empty, schema-invalid, or contaminated by a parser/channel failure.

The implementation must never fabricate a reasoning-token estimate. If the server does not provide assignable IDs, the count is `null` with an explicit reason while total completion tokens remain authoritative.

Every Qwen attempt continues to record the exact model repository and revision, precision/quantization, thinking mode, schema hash, server and engine versions, sampling and seed, prompt/input/output tokens, queue time, TTFT, total latency, finish reason, request ID, and retry count. New records additionally include:

- `system_instruction_sha256` or `null`;
- `message_stack_sha256` over canonical role/content messages;
- `structured_outputs_enable_in_reasoning=false`;
- `reasoning_effort` and `preserve_thinking`;
- reasoning/content token-accounting fields.

## Phase 1: corrected serving envelope

Keep these identities unchanged:

```text
model_repository = Qwen/Qwen3.8-27B
model_revision = 1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0
precision = BF16
quantization = null
engine = vLLM 0.27.1
engine_commit = 6e448d0ea9bf3d88d898b65449ca6dc2aec170ac
reasoning_parser = qwen3
```

Remove `--structured-outputs-config.enable_in_reasoning=True` and allow the documented default `false`. Do not patch or upgrade vLLM.

The startup preflight must assert that the resolved `StructuredOutputsConfig.enable_in_reasoning` is `False`. Server evidence must explicitly record `structured_outputs_enable_in_reasoning=false`, the script hash, image identity, model revision, vLLM version/commit, and launch arguments.

Historical recipe files remain immutable. New v2 recipe files include the false server setting and prompt profile in their canonical hash. The tokenizer artifact is regenerated because it binds exact recipe hashes, even though removing a server-only flag does not itself change prompt tokenization.

Before real diagnostic calls, run one schema-constrained thinking tripwire against the previously failing longest specification prompt. It must return:

- HTTP 200;
- `finish_reason=stop`;
- non-empty final content;
- schema-valid final JSON;
- no final JSON routed solely to reasoning;
- persisted reasoning/content telemetry.

Failure stops the experiment. It does not trigger a retry with changed settings.

## Phase 2: thinking prompt/configuration diagnostic

### Frozen panel

Before calls, deterministically select the lower-median eligible prompt from each family (`spec`, `semantic`, `alternate`) using the existing ordering:

```text
(utf8_byte_length, prompt_sha256, canonical_tie_key)
```

Persist the exact three identities and their full user-prompt hashes. These diagnostics are calibration evidence only and cannot enter later pilot denominators.

### Four predeclared recipes

All candidates use the official thinking sampler:

```text
temperature = 1.0
top_p = 0.95
top_k = 20
min_p = 0.0
presence_penalty = 0.0
repetition_penalty = 1.0
enable_thinking = true
max_tokens = 65536
preserve_thinking = true
structured_outputs_enable_in_reasoning = false
```

The two tested effort values are `xhigh` and `medium`. `low` is excluded because quality is the primary objective. `high` is invalid for the exact Qwen3.8 chat template.

Each effort is tested with no additional system instruction and with this exact separately hashed self-check instruction:

```text
Use the private reasoning channel to solve and verify the task. Before emitting final JSON, check that every required field is non-empty and substantive; any returned code contains no line-number gutters, diff or change markers, or Markdown fences unless explicitly requested; file and region headers exactly follow the user's contract; and the final response contains only the schema-constrained JSON.
```

This creates four candidates and 12 sequential calls: four recipes times three prompts. The user message bytes, context, schema, `max_tokens`, and per-prompt seed remain identical across candidates.

### Fail-closed selection

A candidate is eliminated if any of its three calls has non-200 transport, a non-`stop` finish, empty final content, schema-invalid content, final JSON routed as reasoning, or visible reasoning contamination in final content.

Among surviving candidates, compare in this order without a weighted composite:

1. More substantive, contract-conforming outputs.
2. Fewer obvious `no_change`, line-gutter, diff-marker, fence, or header-contract failures.
3. `xhigh` over `medium` when quality evidence ties, because quality is the stated objective.
4. No added system instruction over the self-check instruction when all earlier evidence ties, because the smaller adaptation preserves greater prompt comparability.

Latency and token use are reported but do not overturn a demonstrated quality difference during this diagnostic. If no candidate clears the structural gate, stop before the paired smoke.

## Thinking-budget rule

`thinking_token_budget` is absent from the corrected-serving tripwire, 12-call diagnostic, and paired smoke. The existing `max_tokens=65536` remains the request-level output safety envelope; it is not treated as a desired reasoning budget.

A separate budgeted recipe may be proposed only if observed evidence shows at least one of:

- `finish_reason=length` or missing final content after valid reasoning began;
- repeated reasoning without a closing transition;
- operationally unacceptable reasoning growth that materially harms deployability.

Any budget must be derived from measured reasoning-token evidence for the selected recipe, include explicit headroom for final content, receive a new recipe hash and experiment ID, and pass a new paired smoke. No percentile or token value is preselected in this design.

## Phase 3: paired nine-prompt smoke

Freeze one shortest, one lower-median, and one longest eligible prompt from each family. This is nine prompt identities total.

Run each identity once under:

1. the selected thinking recipe; and
2. a fresh v2 non-thinking recipe using Qwen's official non-thinking sampler.

This produces 18 calls total, not nine shared between modes. Both arms run sequentially (`jobs=1`) on the same corrected server. The non-thinking arm is rerun because historical non-thinking outputs were produced under the old server envelope and are background evidence, not a clean paired control.

Paired dimensions held constant are user-prompt bytes, context, schema, prompt selection, `max_tokens`, model/revision/precision, engine build, and seed. Mode-specific official sampling remains attributable to the full deployable recipe.

The smoke report compares by family and prompt slot:

- HTTP/finish/final-content/schema reliability;
- visible no-change, gutter, marker, fence, and header-contract failures;
- exact total completion tokens and available reasoning/content split;
- queue time, TTFT, decode time, total latency, and observed throughput;
- retry count and request identity;
- estimated warm Lambda cost at `$2.29/hour`;
- side-by-side final outputs with reasoning excluded from the displayed answer.

Both arms must achieve 9/9 HTTP 200, `finish_reason=stop`, non-empty final content, and schema-valid responses. A parser/channel classification failure rejects the affected recipe. Quality differences are reported directly; the smoke does not produce a production winner from a weighted score.

After the smoke, the founder decides whether to authorize the 30-capsule thinking pilot. Concurrency remains out of scope until a mode wins on quality and reliability.

## Error handling and experiment integrity

- Every new call uses a fresh experiment ID; retired IDs are never reused.
- No automatic regeneration, resume, or changed-setting retry follows a structural gate failure.
- Transport retries remain only the already-defined bounded retries for retryable HTTP/network failures and preserve the same request payload and seed.
- Raw outputs and hashes are immutable. Derived classifications are append-only reports.
- Any interruption resumes only from persisted logical outcomes after an audit; completed calls are not selectively regenerated.
- A server restart, engine mismatch, recipe-hash mismatch, tokenizer-map mismatch, schema mismatch, or unknown parser classification stops calls immediately.

## Testing and review

Implementation uses strict red-green-refactor development. Required coverage includes:

- empty semantic and alternate diffs become `no_change` with no patch file;
- historical empty patch bytes are reported as `no_change` for any provider;
- controller persistence survives deterministic interruption after `N` outcomes and resumes exactly the remainder;
- server startup/preflight proves `enable_in_reasoning=False` and no launch argument re-enables it;
- exact recipe validation for allowed effort values and hashed prompt profiles;
- request-body role ordering, unchanged user prompt bytes, system/message hashes, `preserve_thinking`, and `return_token_ids`;
- streaming reasoning/content token assignment, ambiguous token accounting, empty-content classification, and legacy compatibility;
- deterministic three-prompt diagnostic and nine-prompt paired selection;
- fail-closed diagnostic/smoke gates and immutable evidence writes;
- `jobs=1` behavior and the full existing test suite.

GPT-5.6 Luna at xhigh performs each tightly scoped implementation task. Every task receives an independent review before the next task. Routine code review uses the configured Gemini max route when available; medium-complexity design or concurrency findings use Opus high. Fable is reserved for a genuinely new experiment-integrity ruling.

## Documentation and git

Append `docs/AGENTS_LOG.md` and `docs/miner/qwen-development-ledger.md` at each committed apparatus, server, diagnostic, and smoke gate. Record exact commands, test counts, commit IDs, experiment/run/request IDs, recipe and schema hashes, raw artifact paths, deviations, and reviewer verdicts.

All work remains on `codex/qwen-thinking-optimization`. Commits are permitted for the approved specification and reviewed implementation tasks. Push, PR, merge, branch deletion, and worktree deletion each remain separate founder decisions.

## Acceptance gates

The implementation portion is complete only when:

1. The three mandatory apparatus repairs and thinking telemetry are tests-first, reviewed, and green.
2. The server preflight proves the unsafe flag is absent and effective value is false.
3. The corrected-serving tripwire returns non-empty schema-valid final content.
4. All 12 diagnostic calls and their selection evidence are persisted under predeclared recipes.
5. The selected thinking recipe is frozen before the paired smoke.
6. The paired smoke completes exactly nine thinking and nine fresh non-thinking calls with complete provenance.
7. A report explains quality, reliability, latency, token use, and cost in plain language without overstating the sample.
8. No 30-capsule thinking pilot or concurrency run has begun without a new founder authorization.
