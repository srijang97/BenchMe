# Qwen3.8 Thinking Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and validate a corrected, observable Qwen3.8-27B structured-thinking path, then run a bounded prompt/configuration diagnostic and paired nine-prompt thinking versus non-thinking smoke.

**Architecture:** Preserve all historical recipes and experiment artifacts. First harden the existing generator and reporter, then introduce an explicitly versioned recipe contract and streaming telemetry, correct the pinned vLLM launch envelope, generalize tokenizer evidence for a fixed recipe set, and add a dedicated serial calibration/smoke runner. Live calls are a final controller-operated gate after every code task and whole-branch review passes.

**Tech Stack:** Python 3.14, pytest 8.3, standard-library JSON/urllib/concurrency, vLLM 0.27.1 OpenAI-compatible API, Bash/Docker on Lambda GH200, append-only JSON/JSONL evidence.

## Global Constraints

- Design authority: `docs/superpowers/specs/2026-08-20-qwen-thinking-optimization-design.md`.
- Work only on branch `codex/qwen-thinking-optimization`; preserve unrelated and untracked user files.
- Historical recipe files, hashes, tokenizer artifacts, run rows, raw outputs, and manifests are immutable.
- Exact model repository: `Qwen/Qwen3.8-27B`.
- Exact model revision: `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`.
- Exact precision/quantization: `BF16` / `null`.
- Exact engine: vLLM `0.27.1`, commit `6e448d0ea9bf3d88d898b65449ca6dc2aec170ac`.
- Keep `--reasoning-parser qwen3`; remove `--structured-outputs-config.enable_in_reasoning=True`; effective value must be `false`.
- Shared user prompt/context bytes and `prompt_sha256` remain unchanged. A system instruction is a separate role and separately hashed.
- Valid Qwen3.8 reasoning efforts are exactly `xhigh`, `medium`, and `low`; the calibration uses only `xhigh` and `medium`.
- Thinking sampling is exactly temperature `1.0`, top-p `0.95`, top-k `20`, min-p `0.0`, presence penalty `0.0`, repetition penalty `1.0`.
- Non-thinking sampling is exactly temperature `0.7`, top-p `0.8`, top-k `20`, min-p `0.0`, presence penalty `1.5`, repetition penalty `1.0`.
- `max_tokens=65536`; no `thinking_token_budget` in the tripwire, diagnostic, or paired smoke.
- Unit tests use in-memory/fake transports only. They must make zero live model calls and zero Lambda mutations.
- Live tripwire, diagnostic, and smoke run with `jobs=1`; concurrency tuning is out of scope.
- Every filesystem append remains controller-owned; worker threads perform provider calls only.
- Every task follows RED → verify RED → GREEN → verify GREEN → commit, then independent review.
- Append `docs/AGENTS_LOG.md` newest-first and `docs/miner/qwen-development-ledger.md` append-only for each completed task, including commands, exact test results, commit, and reviewer verdict.
- No push, PR, merge, 30-capsule thinking pilot, alternate continuation, or concurrency run without a separate founder decision.

---

### Task 1: Provider-neutral `no_change` generation and reporting

**Files:**
- Modify: `miner/generate.py:1297-1310,1403-1415,2003-2020,2163-2180`
- Modify: `miner/genreport.py:49-170`
- Modify: `miner/qwen_report.py:492-590`
- Modify: `miner/tests/test_generate.py`
- Modify: `miner/tests/test_genreport.py`
- Modify: `miner/tests/test_qwen_report.py`
- Modify: `docs/AGENTS_LOG.md`
- Modify: `docs/miner/qwen-development-ledger.md`

**Interfaces:**
- Consumes: existing `make_unified_diff`, semantic/alternate validation flow, and canonical manifest patch paths.
- Produces: `generate._nonempty_patch(patch_text: str) -> bool`, `genreport._effective_patch_status(row: Mapping[str, Any], report_root: Path) -> tuple[str | None, bool]`, and `qwen_report._effective_patch_status(row: Mapping[str, Any], experiment_root: Path) -> tuple[str | None, bool]`.
- Contract: empty patch text from Qwen or Claude yields `validation_reason="no_change"`, `patch_path=None`, and `patch_sha256=None`; historical empty files are reported the same way without manifest mutation.

- [ ] **Step 1: Write failing generator tests for semantic and alternate no-change outputs**

Extend the existing `_FakeQwenClient` fixture so a queued response can return the exact parent region or exact parent whole file. Add tests with these assertions:

```python
assert row["validation_reason"] == "no_change"
assert row["patch_path"] is None
assert row["patch_sha256"] is None
assert list(patches_root.rglob("*.patch")) == []
assert call_row["downstream_manifest_path"] is None
assert call_row["downstream_manifest_key"] is None
```

Use one semantic call and one alternate call under Qwen. Add matching in-memory Claude-path tests using monkeypatched `llm.call`. Assert each provider response itself remains schema-valid and `failure is None`; only the generated artifact classification is `no_change`.

- [ ] **Step 2: Verify generator RED**

Run:

```powershell
python -m pytest -q `
  miner/tests/test_generate.py::test_qwen_semantic_empty_diff_is_no_change_without_patch_file `
  miner/tests/test_generate.py::test_qwen_alternate_empty_diff_is_no_change_without_patch_file `
  miner/tests/test_generate.py::test_claude_semantic_empty_diff_is_no_change_without_patch_file `
  miner/tests/test_generate.py::test_claude_alternate_empty_diff_is_no_change_without_patch_file
```

Expected: both fail because current code writes a zero-byte patch with a truthy `patch_path`.

- [ ] **Step 3: Implement the minimal generation gate**

Add:

```python
def _nonempty_patch(patch_text: str) -> bool:
    return isinstance(patch_text, str) and patch_text != ""
```

In Qwen and Claude semantic/alternate paths, construct `patch_text` before creating directories. If `_nonempty_patch` is false, set `validation_reason = "no_change"` and leave path/digest null. Only create the directory and file in the non-empty branch.

- [ ] **Step 4: Write failing historical-report test**

Build Qwen-report and legacy-genreport fixtures containing two manifest rows with truthy patch paths: one zero-byte file and one non-empty file. Assert:

```python
quality = report["families"]["semantic"]["quality"]
assert quality["no_change"] == {"n": 1, "d": 2, "rate": 0.5}
assert quality["patch_yield"] == {"n": 1, "d": 2, "rate": 0.5}
assert quality["usable"] == {"n": 1, "d": 2, "rate": 0.5}
assert json.loads(manifest_path.read_text().splitlines()[0])["patch_path"]
```

The final assertion proves reporting did not rewrite historical evidence.

- [ ] **Step 5: Verify reporter RED, implement effective patch classification, and verify GREEN**

Run the new reporter tests and confirm each current numerator is two. Implement effective patch classification in both reporters so missing paths fail closed, an existing zero-byte file returns `("no_change", False)`, and a non-empty file returns the stored validation reason plus `True`. Add `no_change` to family quality output and build usable/patch-yield numerators from effective non-empty status.

Run:

```powershell
python -m pytest -q miner/tests/test_generate.py miner/tests/test_genreport.py miner/tests/test_qwen_report.py
```

Expected: all tests pass.

- [ ] **Step 6: Update logs and commit Task 1**

```powershell
git add -- miner/generate.py miner/genreport.py miner/qwen_report.py miner/tests/test_generate.py miner/tests/test_genreport.py miner/tests/test_qwen_report.py docs/AGENTS_LOG.md docs/miner/qwen-development-ledger.md
git commit -m "fix(miner): classify empty generated patches"
```

---

### Task 2: Persist each yielded Qwen outcome before stage completion

**Files:**
- Modify: `miner/generate.py:1004-1451`
- Modify: `miner/tests/test_generate.py`
- Modify: `docs/AGENTS_LOG.md`
- Modify: `docs/miner/qwen-development-ledger.md`

**Interfaces:**
- Consumes: `generation_jobs.dispatch`, `_qwen_call_info`, `_qwen_record_attempts`, `append_manifest`, and Task 1 no-change behavior.
- Produces: stage-specific controller callbacks `_persist_qwen_spec_outcome`, `_persist_qwen_semantic_outcome`, and `_persist_qwen_alternate_outcome`.
- Contract: no stage-wide `outcomes` dictionary; each yielded `CallOutcome` is fully persisted before requesting the next dispatcher outcome.

- [ ] **Step 1: Write the deterministic interruption RED test**

Use two semantic jobs and monkeypatch `generate.dispatch` with a generator that yields the first real `CallOutcome`, then raises `RuntimeError("injected interruption")`. After the exception, assert exactly one logical call row and one manifest row exist. Invoke the same generation with `resume=True` and assert only the previously missing logical sample reaches `_FakeQwenClient.complete`.

The test must also assert all observed filesystem writer thread IDs equal `threading.get_ident()` for the controller.

- [ ] **Step 2: Verify RED**

Run:

```powershell
python -m pytest -q miner/tests/test_generate.py::test_qwen_persists_each_yielded_outcome_before_stage_interruption
```

Expected: failure because `run_stage` currently buffers its full stage in an outcomes dictionary before any persistence.

- [ ] **Step 3: Extract stage-specific persistence callbacks**

Move the current spec, semantic, and alternate post-processing blocks into helpers that accept one `CallOutcome`, its prepared context metadata, the active run, and routed artifact paths. Each helper must perform, in order:

```text
derive call_info
validate/classify result
write immutable artifact when eligible
append attempts with downstream linkage
append spec/manifest logical record
return whether session limit was observed
```

Workers must not call these helpers.

- [ ] **Step 4: Replace buffered `run_stage` with streaming controller persistence**

Implement the stage loop in this shape:

```python
for outcome in dispatch(stage_jobs, invoke, jobs):
    persist_outcome(outcome)
```

Do not retain completed `LLMResult` objects after their logical record is persisted. Preserve stage barriers: all spec outcomes finish before semantic dispatch; all semantic outcomes finish before alternate eligibility/dispatch.

- [ ] **Step 5: Verify targeted and full generator GREEN**

Run:

```powershell
python -m pytest -q `
  miner/tests/test_generate.py::test_qwen_persists_each_yielded_outcome_before_stage_interruption `
  miner/tests/test_generate.py::test_qwen_jobs_are_bounded_and_all_controller_writes_stay_on_controller_thread `
  miner/tests/test_generate.py::test_qwen_dependency_stages_are_barriered_before_next_stage `
  miner/tests/test_generate.py::test_qwen_jobs_one_and_four_have_the_same_deterministic_artifact_snapshot
python -m pytest -q miner/tests/test_generate.py
```

Expected: all pass; `jobs=1` snapshot remains unchanged except Task 1's intentional `no_change` classification.

- [ ] **Step 6: Update logs and commit Task 2**

```powershell
git add -- miner/generate.py miner/tests/test_generate.py docs/AGENTS_LOG.md docs/miner/qwen-development-ledger.md
git commit -m "fix(miner): persist Qwen outcomes incrementally"
```

---

### Task 3: Versioned v2 recipe and prompt-stack provenance

**Files:**
- Modify: `miner/inference.py:13-283`
- Modify: `miner/qwen.py:302-432`
- Modify: `miner/generate.py:505-657`
- Modify: `miner/tests/test_inference.py`
- Modify: `miner/tests/test_qwen.py`
- Modify: `miner/tests/test_generate.py`
- Create: `miner/recipes/qwen3.8-27b-bf16-nonthinking-v2.json`
- Create: `miner/recipes/qwen3.8-27b-bf16-thinking-xhigh-v2.json`
- Create: `miner/recipes/qwen3.8-27b-bf16-thinking-xhigh-selfcheck-v2.json`
- Create: `miner/recipes/qwen3.8-27b-bf16-thinking-medium-v2.json`
- Create: `miner/recipes/qwen3.8-27b-bf16-thinking-medium-selfcheck-v2.json`
- Create: `docs/miner/2026-08-20-qwen-thinking-recipe-set.json`
- Modify: `docs/AGENTS_LOG.md`
- Modify: `docs/miner/qwen-development-ledger.md`

**Interfaces:**
- Consumes: legacy unversioned recipe JSON and `inference.canonical_sha256`.
- Produces: `InferenceRecipe.schema_version`, `InferenceRecipe.prompt`, v2 `server.structured_outputs_enable_in_reasoning`, and `QwenClient._messages(prompt)`.
- Contract: legacy recipes load with their existing canonical hashes and existing wire bodies; v2 recipes make prompt/server behavior explicit and hash it.

- [ ] **Step 1: Write recipe compatibility and validation RED tests**

Add tests proving:

```python
legacy = inference.load_recipe(legacy_path)
assert legacy.schema_version == 1
assert legacy.recipe_hash == "5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80"

v2 = inference.load_recipe(v2_path)
assert v2.schema_version == 2
assert v2.server["structured_outputs_enable_in_reasoning"] is False
assert v2.prompt["preserve_thinking"] is True
assert v2.prompt["system_instruction"] is None
```

Parameterized invalid v2 tests must reject schema versions other than `2`, `structured_outputs_enable_in_reasoning=True`, reasoning efforts outside `xhigh|medium|low` for thinking, non-null effort for non-thinking, blank system instructions, and any `thinking_token_budget` field.

- [ ] **Step 2: Verify recipe RED and implement versioned loader**

Run the new tests. Then retain an exact legacy schema path and add an exact v2 path. Do not add synthesized fields to the canonical hash input. Store runtime defaults on the `InferenceRecipe` object only after hashing the original payload.

Run:

```powershell
python -m pytest -q miner/tests/test_inference.py
```

- [ ] **Step 3: Write prompt-stack and wire-body RED tests**

For v2 baseline and self-check recipes, decode `QwenClient._request_body` and assert:

```python
assert body["messages"] == [{"role": "user", "content": prompt}]
assert body["chat_template_kwargs"] == {
    "enable_thinking": True,
    "preserve_thinking": True,
}
assert body["reasoning_effort"] == "xhigh"
assert body["return_token_ids"] is True
```

For the self-check recipe, assert messages are exactly `[system, user]`, the user string and `prompt_sha256` are unchanged, and the attempt contains SHA-256 hashes for the system instruction and canonical message stack. Re-run the existing legacy exact-body test unchanged.

- [ ] **Step 4: Implement v2 messages and provenance**

Add `_messages(prompt)` and hash canonical role/content objects with `canonical_json_bytes`. V2 sends `preserve_thinking` and `return_token_ids`; legacy requests remain byte-for-byte compatible with the existing test. Add these attempt fields and propagate them through `_qwen_config_fields`, `_qwen_result_fields`, manifest rows, and calls JSONL:

```text
recipe_schema_version
system_instruction_sha256
message_stack_sha256
structured_outputs_enable_in_reasoning
preserve_thinking
```

- [ ] **Step 5: Create the five exact v2 recipes and recipe-set artifact**

The self-check instruction is exactly:

```text
Use the private reasoning channel to solve and verify the task. Before emitting final JSON, check that every required field is non-empty and substantive; any returned code contains no line-number gutters, diff or change markers, or Markdown fences unless explicitly requested; file and region headers exactly follow the user's contract; and the final response contains only the schema-constrained JSON.
```

`docs/miner/2026-08-20-qwen-thinking-recipe-set.json` lists profiles in this exact order:

```text
thinking-xhigh-baseline-v2
thinking-xhigh-selfcheck-v2
thinking-medium-baseline-v2
thinking-medium-selfcheck-v2
```

Each item contains its repository-relative recipe path and computed canonical recipe hash. The non-thinking v2 control is recorded separately in the same artifact.

- [ ] **Step 6: Verify Task 3 and commit**

```powershell
python -m pytest -q miner/tests/test_inference.py miner/tests/test_qwen.py
git diff --check
git add -- miner/inference.py miner/qwen.py miner/generate.py miner/tests/test_inference.py miner/tests/test_qwen.py miner/tests/test_generate.py miner/recipes/qwen3.8-27b-bf16-nonthinking-v2.json miner/recipes/qwen3.8-27b-bf16-thinking-xhigh-v2.json miner/recipes/qwen3.8-27b-bf16-thinking-xhigh-selfcheck-v2.json miner/recipes/qwen3.8-27b-bf16-thinking-medium-v2.json miner/recipes/qwen3.8-27b-bf16-thinking-medium-selfcheck-v2.json docs/miner/2026-08-20-qwen-thinking-recipe-set.json docs/AGENTS_LOG.md docs/miner/qwen-development-ledger.md
git commit -m "feat(miner): add versioned Qwen thinking recipes"
```

---

### Task 4: Exact reasoning/content streaming telemetry

**Files:**
- Modify: `miner/inference.py:13-19`
- Modify: `miner/qwen.py:56-80,434-619`
- Modify: `miner/generate.py:611-657`
- Modify: `miner/qwen_report.py:593-623`
- Modify: `miner/tests/test_qwen.py`
- Modify: `miner/tests/test_generate.py`
- Modify: `miner/tests/test_qwen_report.py`
- Modify: `docs/miner/qwen-inference-records.md`
- Modify: `docs/AGENTS_LOG.md`
- Modify: `docs/miner/qwen-development-ledger.md`

**Interfaces:**
- Consumes: v2 `return_token_ids=true`, streamed `choice.token_ids`, `delta.reasoning`, legacy `delta.reasoning_content`, and `delta.content`.
- Produces: `TokenUsage.content_tokens`, `TokenUsage.unassigned_tokens`, `TokenUsage.accounting_status`, and matching attempt/report fields.
- Contract: token splits are exact only when every returned token ID belongs unambiguously to one channel; no inferred token estimates.

- [ ] **Step 1: Write token-accounting RED tests**

Add fake SSE cases for:

1. separate reasoning and content chunks with token IDs;
2. legacy `reasoning_content` token IDs;
3. a chunk containing both reasoning and content with token IDs;
4. token IDs on a chunk with neither channel;
5. server usage totals that differ from assignable token totals.

For the clean split assert:

```python
assert attempt["reasoning_tokens"] == 3
assert attempt["content_tokens"] == 2
assert attempt["unassigned_tokens"] == 0
assert attempt["token_accounting_status"] == "exact"
assert attempt["reasoning_chars"] == len(reasoning)
assert attempt["reasoning_bytes"] == len(reasoning.encode("utf-8"))
assert attempt["content_chars"] == len(content)
assert attempt["content_bytes"] == len(content.encode("utf-8"))
assert attempt["channel_classification"] == "reasoning_and_content"
```

For ambiguous cases, `reasoning_tokens` and `content_tokens` are null, `unassigned_tokens` is exact, and status is `ambiguous`; total completion tokens remain the server usage value.

- [ ] **Step 2: Verify RED and implement stream-state accounting**

Validate `choice.token_ids` as a list of non-boolean, non-negative integers. Assign a chunk's IDs only when exactly one of reasoning/compatibility/content contributes non-empty text. Any ambiguous or channel-less IDs enter `unassigned_token_ids` and invalidate the split without invalidating the model response.

- [ ] **Step 3: Add explicit channel classification**

Use exactly:

```text
empty
content_only
reasoning_only
reasoning_and_content
```

If reasoning is non-empty and final content is empty, persist `channel_classification="reasoning_only"` and `final_content_empty=true`; normal schema validation remains fail-closed.

- [ ] **Step 4: Extend report telemetry and verify GREEN**

Propagate the new attempt fields through Qwen manifest/call linking without converting nulls to estimates. Add p50/p95 coverage for content/unassigned tokens and byte/character fields, plus measured/total denominators for accounting status. Document the exact new record fields, null/ambiguous semantics, and authoritative server-total rule in `docs/miner/qwen-inference-records.md`. Run:

```powershell
python -m pytest -q miner/tests/test_qwen.py miner/tests/test_generate.py miner/tests/test_qwen_report.py
```

- [ ] **Step 5: Update logs and commit Task 4**

```powershell
git add -- miner/inference.py miner/qwen.py miner/generate.py miner/qwen_report.py miner/tests/test_qwen.py miner/tests/test_generate.py miner/tests/test_qwen_report.py docs/miner/qwen-inference-records.md docs/AGENTS_LOG.md docs/miner/qwen-development-ledger.md
git commit -m "feat(miner): capture Qwen reasoning token splits"
```

---

### Task 5: Correct and attest the pinned vLLM serving envelope

**Files:**
- Modify: `ops/qwen/run_vllm_gh200.sh`
- Modify: `ops/qwen/preflight_vllm_gh200.sh`
- Modify: `ops/qwen/collect_evidence_vllm_gh200.sh`
- Modify: `miner/tests/test_qwen_ops.py`
- Modify: `docs/miner/qwen-lambda-runbook.md`
- Modify: `docs/AGENTS_LOG.md`
- Modify: `docs/miner/qwen-development-ledger.md`

**Interfaces:**
- Consumes: pinned image `benchme/vllm-gh200:0.27.1-6e448d0` and `StructuredOutputsConfig` CLI parser.
- Produces: launch/preflight evidence with `structured_outputs_enable_in_reasoning=false`.
- Contract: the unsafe true flag is absent from the launch command and cannot be reintroduced through a default or environment path.

- [ ] **Step 1: Replace old positive assertions with failing false-envelope tests**

Tests must assert:

```python
assert "--structured-outputs-config.enable_in_reasoning=True" not in launch
assert "config.enable_in_reasoning is not False" in parser_probe
assert "structured_outputs_enable_in_reasoning" in evidence_source
assert "false" in evidence_source.lower()
```

Retain all exact image/model/revision/BF16/private-bind assertions.

- [ ] **Step 2: Verify RED**

```powershell
python -m pytest -q `
  miner/tests/test_qwen_ops.py::test_run_script_has_exact_private_bf16_qwen_recipe_and_cli_gate `
  miner/tests/test_qwen_ops.py::test_structured_outputs_parser_probe_validates_exact_dotted_launch_form_without_model
```

Expected: failures on the current true flag and true parser assertion.

- [ ] **Step 3: Implement the corrected launch and preflight**

Remove the launch flag. Parse the default structured-output configuration without setting the child field, assert `enable_in_reasoning is False`, print it, and record the explicit false value in startup/preflight/evidence artifacts. Do not change the image, model, revision, dtype, parser, model length, max sequences, GPU utilization, bind address, or metrics flag.

- [ ] **Step 4: Update runbook recovery commands**

Document exact named-container stop/remove/start/preflight commands, the root cause and issue/PR URLs, the expected `False` attestation, and the prohibition on patching/upgrading vLLM during this experiment.

- [ ] **Step 5: Verify shell/tests and commit Task 5**

```powershell
python -m pytest -q miner/tests/test_qwen_ops.py
bash -n ops/qwen/run_vllm_gh200.sh ops/qwen/preflight_vllm_gh200.sh ops/qwen/collect_evidence_vllm_gh200.sh
git add -- ops/qwen/run_vllm_gh200.sh ops/qwen/preflight_vllm_gh200.sh ops/qwen/collect_evidence_vllm_gh200.sh miner/tests/test_qwen_ops.py docs/miner/qwen-lambda-runbook.md docs/AGENTS_LOG.md docs/miner/qwen-development-ledger.md
git commit -m "fix(ops): disable structured grammar during Qwen reasoning"
```

---

### Task 6: Multi-recipe tokenizer evidence without breaking legacy artifacts

**Files:**
- Modify: `miner/qwen_tokenizer_counts.py:169-625`
- Modify: `miner/qwen_probe.py:382-621`
- Modify: `miner/tests/test_qwen_tokenizer_counts.py`
- Modify: `miner/tests/test_qwen_probe.py`
- Modify: `docs/AGENTS_LOG.md`
- Modify: `docs/miner/qwen-development-ledger.md`

**Interfaces:**
- Consumes: Task 3 v2 recipe-set artifact and Qwen `/tokenize` endpoint.
- Produces: `create_recipe_set_artifact(*, payloads: Iterable[PromptPayload], recipes: Mapping[str, InferenceRecipe], base_url: str, engine_commit: str, output_path: Path, clock: Callable, opener: Callable) -> bytes` and `load_recipe_set_tokenizer_counts(artifact_path: Path, *, recipes: Mapping[str, InferenceRecipe], payloads: Iterable[PromptPayload]) -> Mapping[str, Callable[[str], int]]`.
- Contract: existing schema-version-1 two-map artifact bytes and loader behavior remain supported; v2 maps exact canonical message stacks for all five v2 recipes.

- [ ] **Step 1: Write v2 artifact RED tests**

Using fake version/models/tokenize responses, assert one audit of each identity endpoint, one tokenize request per unique `(recipe_hash, prompt_sha256)`, exact recipe-set profile order, exclusive output creation, and no partial artifact after any malformed response.

The v2 map for each profile has exactly these keys: `recipe_canonical_sha256`,
`message_template`, `chat_template_kwargs`, `reasoning_effort`,
`eligible_prompt_identities`, and `counts`. `message_template` has exactly
`roles`, `system_instruction_sha256`, and `user_content_identity`; `roles` is
`["user"]` or `["system", "user"]`, and `user_content_identity` is the literal
string `prompt_sha256`. `system_instruction_sha256` is null for baseline recipes
and the exact SHA-256 of the Task 3 instruction for self-check recipes.
`chat_template_kwargs` contains exact booleans for `enable_thinking` and
`preserve_thinking`. For non-thinking, `enable_thinking=false` and
`reasoning_effort=null`.

- [ ] **Step 2: Verify RED and implement v2 artifact generation**

Generalize tokenization request construction to use the same message and chat-template data as `QwenClient`. Keep the legacy `create_artifact` wrapper unchanged and add the new recipe-set path rather than rewriting historical output.

- [ ] **Step 3: Write and implement fail-closed v2 loader tests**

Reject unknown profile IDs, duplicate recipe hashes, missing loaded-recipe maps, mismatched system/message hashes, wrong endpoint identity, non-exact recipe set, malformed counts, and any context exceeding `131072` with `65536` reserved output tokens.

- [ ] **Step 4: Verify compatibility and commit Task 6**

```powershell
python -m pytest -q miner/tests/test_qwen_tokenizer_counts.py miner/tests/test_qwen_probe.py
git add -- miner/qwen_tokenizer_counts.py miner/qwen_probe.py miner/tests/test_qwen_tokenizer_counts.py miner/tests/test_qwen_probe.py docs/AGENTS_LOG.md docs/miner/qwen-development-ledger.md
git commit -m "feat(miner): attest Qwen tokenizer recipe sets"
```

---

### Task 7: Bounded thinking diagnostic and paired nine-prompt smoke runner

**Files:**
- Create: `miner/qwen_thinking_probe.py`
- Create: `miner/tests/test_qwen_thinking_probe.py`
- Modify: `miner/qwen_probe.py:217-296`
- Modify: `docs/miner/qwen-lambda-runbook.md`
- Modify: `docs/miner/2026-08-19-qwen-pilot-predictions.md`
- Modify: `docs/AGENTS_LOG.md`
- Modify: `docs/miner/qwen-development-ledger.md`

**Interfaces:**
- Consumes: Task 3 recipe set, Task 4 telemetry, Task 6 tokenizer evidence, `qwen_probe.select_extremes`, and `experiment.RunStore`.
- Produces: `select_diagnostic_panel`, `select_paired_panel`, `run_tripwire`, `run_diagnostic`, `freeze_selection`, `run_paired_smoke`, and `render_comparison`.
- Contract: exactly one tripwire call; exactly 12 serial diagnostic calls; exactly nine serial calls per paired arm; immutable panel and result artifacts before downstream decisions.

- [ ] **Step 1: Write deterministic panel RED tests**

`select_diagnostic_panel` returns lower-median items in family order `spec, semantic, alternate`, repetition `1`. `select_paired_panel` returns nine items in family order and slot order `shortest, lower_median, longest`, each once. Exact duplicate prompts collapse with the existing canonical tie-break.

- [ ] **Step 2: Verify RED and implement panel helpers**

Persist panel schema version, prompt hash, capsule SHA, sample index, family, slot, UTF-8 byte length, source, provenance, and canonical panel SHA before any provider call.

- [ ] **Step 3: Write tripwire and diagnostic RED tests**

Fake providers must prove:

- tripwire uses the longest spec prompt and stops after one structural failure;
- diagnostic order is the four recipe-set profiles, then family order;
- every attempt is appended immediately;
- any HTTP/finish/empty-content/schema/channel failure eliminates only that candidate and is explicitly recorded;
- no altered recipe, prompt, seed, or retry is generated after seeing an outcome;
- zero `thinking_token_budget` keys appear on the wire.

- [ ] **Step 4: Implement diagnostic runner and immutable selection**

Create one experiment root per candidate using the supplied prefix plus exact profile ID. Emit a comparison JSON and Markdown file that show structural gates, final-output hashes/paths, reasoning excluded from displayed final answers, token/latency metrics, and the pre-registered tie hierarchy.

For quality flags, derive the same frozen in-memory contexts through `generate._prepare_qwen_contexts()` and evaluate returned data with `splice.splice_all()`, `generate.make_unified_diff()`, `generate.check_syntax()`, and `generate.check_drift()`. Do not call `run_generation()` and do not write production specs, patches, or manifests. Persist only probe attempts, raw outputs, panels, and comparison artifacts.

`freeze_selection` accepts only a structurally eligible profile ID from the diagnostic artifact and exclusively writes a selection artifact containing diagnostic hash, recipe hash/path, rule-by-rule rationale, and timestamp. It must refuse overwrite and refuse a non-eligible profile.

- [ ] **Step 5: Write paired-smoke RED tests**

Use fake thinking/non-thinking providers and assert 18 total calls, `jobs=1`, same prompt hash/schema/seed per pair, and deterministic mode order alternating by pair index to balance warm-order effects:

```text
pair 1: thinking, nonthinking
pair 2: nonthinking, thinking
pair 3: thinking, nonthinking
pair 4: nonthinking, thinking
pair 5: thinking, nonthinking
pair 6: nonthinking, thinking
pair 7: thinking, nonthinking
pair 8: nonthinking, thinking
pair 9: thinking, nonthinking
```

Both arms require 9/9 HTTP 200, `stop`, non-empty final content, and schema-valid output. Any channel/parser classification failure rejects that arm. The report must still render both arms and the failure reason.

- [ ] **Step 6: Implement paired runner and comparison report**

Persist each attempt immediately under separate arm experiment IDs derived from one prefix. Report by family/slot: outcome, schema, channel classification, output hash/path, total/reasoning/content tokens, TTFT, latency, retry count, and warm cost at `$2.29/hour`. Do not compute a weighted winner.

- [ ] **Step 7: Add exact CLI and runbook commands**

Expose subcommands `tripwire`, `diagnostic`, `select`, and `paired`. Update the existing parser contract test from the historical exact three subcommands to the complete reviewed command set. All commands require explicit experiment IDs/prefixes, recipe paths/set, frozen capsule/alternate paths, tokenizer evidence, and output root. Dry argument or artifact errors occur before endpoint construction.

- [ ] **Step 8: Verify Task 7 and commit**

```powershell
python -m pytest -q miner/tests/test_qwen_thinking_probe.py miner/tests/test_qwen_probe.py
python -m pytest -q miner/tests miner/tests/test_qwen_thinking_probe.py
git add -- miner/qwen_thinking_probe.py miner/tests/test_qwen_thinking_probe.py miner/qwen_probe.py docs/miner/qwen-lambda-runbook.md docs/miner/2026-08-19-qwen-pilot-predictions.md docs/AGENTS_LOG.md docs/miner/qwen-development-ledger.md
git commit -m "feat(miner): add Qwen thinking calibration smoke"
```

---

### Task 8: Whole-branch verification and reviewed live operator gate

**Files:**
- Modify after each completed live gate: `docs/AGENTS_LOG.md`
- Modify after each completed live gate: `docs/miner/qwen-development-ledger.md`
- Create from the live tokenizer audit: `docs/miner/2026-08-20-qwen-thinking-tokenizer-counts-v2.json`
- Create after diagnostic selection: `docs/miner/2026-08-20-qwen-thinking-selection.json`
- Create after paired smoke: `docs/miner/2026-08-20-qwen-thinking-paired-smoke-report.md`

**Interfaces:**
- Consumes: reviewed Tasks 1-7, Lambda host alias from the runbook, corrected ops scripts, candidate recipes, and exact experiment IDs below.
- Produces: live preflight, tripwire, diagnostic, selected recipe, paired smoke evidence, and founder-facing report.
- Contract: this task is controller-operated after the final whole-branch code review; subagents do not independently restart the server or issue generation calls.

- [ ] **Step 1: Verify the complete local branch before Lambda mutation**

```powershell
python -m pytest -q miner/tests screener/tests
git diff --check
git status --short --branch
```

Expected baseline: all project tests pass, no uncommitted code, only explicitly named live-evidence docs may be absent.

- [ ] **Step 2: Obtain final whole-branch review**

Create the Subagent-Driven Development review package from merge base `d4b1723` to current HEAD. Dispatch the most capable available reviewer. Resolve every Critical/Important finding through one reviewed fix wave before continuing.

- [ ] **Step 3: Deploy corrected scripts and restart only the named container**

Follow `docs/miner/qwen-lambda-runbook.md` exactly. Confirm target host identity and current named container first. Stop and remove only `benchme-qwen38`, deploy reviewed scripts, start it, and require the persisted false attestation before endpoint access. Do not modify firewall rules, model cache, image, or unrelated containers.

- [ ] **Step 4: Generate immutable v2 tokenizer evidence**

Run the recipe-set tokenizer command from the runbook with output:

```text
docs/miner/2026-08-20-qwen-thinking-tokenizer-counts-v2.json
```

Audit model/revision/engine identity, all five recipe hashes, all prompt counts, context headroom, exclusive creation, and file hash before any generation call.

- [ ] **Step 5: Run the one-call corrected-serving tripwire**

Use experiment ID:

```text
qwen38-thinking-serving-tripwire-v1
```

Require HTTP 200, `finish_reason=stop`, non-empty final content, schema-valid JSON, no reasoning-only final classification, and complete persisted telemetry. Any failure halts without changed-setting retry.

- [ ] **Step 6: Run and audit the 12-call diagnostic**

Use prefix:

```text
qwen38-thinking-diagnostic-v1
```

Confirm exactly four profiles times three prompts, zero extra calls, immutable prompt hashes, no token budget, and complete attempt/raw evidence. Apply the pre-registered hierarchy and exclusively create `docs/miner/2026-08-20-qwen-thinking-selection.json` with one eligible exact profile.

- [ ] **Step 7: Run and audit the paired smoke**

Use prefix:

```text
qwen38-thinking-paired-smoke-v1
```

Confirm exactly nine thinking and nine fresh non-thinking calls on the corrected server. Write the Markdown report with family/slot outputs, quality flags, token use, latency, TTFT, retries, and cost. State that this is reliability evidence, not a production-quality verdict.

- [ ] **Step 8: Log, commit live evidence, and stop at the founder gate**

```powershell
git add -- docs/miner/2026-08-20-qwen-thinking-tokenizer-counts-v2.json docs/miner/2026-08-20-qwen-thinking-selection.json docs/miner/2026-08-20-qwen-thinking-paired-smoke-report.md docs/AGENTS_LOG.md docs/miner/qwen-development-ledger.md
git commit -m "docs(miner): record Qwen thinking calibration smoke"
```

Report results in simple language and ask separately whether to push the branch and whether to authorize a 30-capsule thinking pilot. Do not begin pilot or concurrency work.
