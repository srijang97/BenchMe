# Qwen inference pipeline design

**Date:** 2026-08-19  
**Author:** Codex Agent 2  
**Status:** Approved by the founder in conversation on 2026-08-19
**Branch:** `codex/qwen-inference-pipeline`

## 1. Purpose

Replace Claude-backed BenchMe generation with a private, observable, open-weight
inference path on the founder's Lambda GH200 instance where the measured result supports
the replacement. The target is the best deployable generation pipeline, not a bare-model
benchmark.

The first candidate is `Qwen/Qwen3.8-27B`. The scored unit is the complete serving recipe:

```text
model revision + precision + inference engine + thinking mode
+ structured decoding + sampling + concurrency
```

The implementation must preserve BenchMe's existing information boundaries, prompts,
validation semantics, append-only evidence, and apparatus-versus-generator distinction.

## 2. Scope

### In scope

- A Qwen provider compatible with the existing generation driver's result contract.
- Private inference on the existing single-GH200 Lambda instance.
- JSON-Schema-constrained output for all LLM call families.
- Request-level telemetry sufficient to compare deployable model recipes.
- A lean run summary covering quality, speed, reliability, and cost.
- Calibration on the already approved 30-capsule pilot only.
- Deployment and operating documentation with exact, versioned commands.

### Out of scope

- Rewriting the BenchMe task prompts from scratch.
- Tuning on the 50-capsule held-out set or 322-capsule census.
- A public inference endpoint.
- Copying the BenchMe repository to Lambda.
- Grafana, a database, distributed tracing, a queue service, or a model registry.
- Testing many engines, precisions, modes, and models as a combinatorial grid.
- Using an LLM judge as the primary quality signal.
- Changing capsule, oracle, adjudication, or patch-runner semantics.

## 3. Controlling project contracts

The implementation is subordinate to:

- `docs/AGENTS_LOG.md`, including the Contested / Superseded table;
- `docs/CLAUDE_AGENT_2_HANDOFF.md`;
- `docs/ORCHESTRATION_METHODOLOGY.md`;
- `docs/superpowers/specs/2026-08-17-mutant-generation-design.md`;
- `miner/prompts.py`, `miner/validate_response.py`, `miner/llm.py`, and
  `miner/generate.py`.

In particular:

1. Apparatus failures must not become verdicts about a model or capsule.
2. Every reported rate names its denominator.
3. Corrections produce new append-only records rather than rewriting history.
4. No generator sees the test patch or oracle details.
5. Alternate generation never sees the reference fix.
6. Invalid model content is recorded, not silently regenerated.

## 4. Prompt and context compatibility boundary

The existing prompt builders remain authoritative and unchanged for the baseline:

- `build_spec_prompt(subject, reference_diff, regions_text)`;
- `build_mutant_prompt(subject, regions_text, reference_diff, angle, path)`;
- `build_alternate_prompt(subject, spec, whole_file, path)`.

The visible prompt string and permitted context are preserved byte-for-byte. Existing
`prompt_sha256` values therefore continue to identify the task payload. The Qwen chat
template necessarily adds model-specific role/control tokens; those belong to the serving
envelope and are recorded separately from the visible prompt hash.

The existing explicit `Return ONLY a JSON object` language remains in every prompt even
when the inference server also enforces a schema. It is cheap, model-readable guidance and
does not replace the serving constraint.

No Qwen-specific persona or extra repository context is added during the baseline. The
alternate prompt's defensive no-tools/no-file-access wording remains even though a direct
inference server has no Claude Code agent system prompt. Prompt wording may change later
only after a repeated, measured Qwen failure attributable to interpretation, and any such
change creates a new panel version.

## 5. Structured output

Structured decoding is part of the deployable Qwen recipe, not evidence that the model
natively follows JSON better than Claude. Reports must label comparisons accordingly.

The preferred API is the OpenAI-compatible `response_format: json_schema` surface exposed
by vLLM. The server may use XGrammar or the engine's supported equivalent. The prompt still
states the output contract.

Three schemas mirror `miner/validate_response.py`:

### Specification

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["spec", "unclear"],
  "properties": {
    "spec": {"type": "string"},
    "unclear": {"type": "boolean"}
  }
}
```

### Semantic mutant

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["region", "why_wrong", "distinguishing_input", "confidence"],
  "properties": {
    "region": {"type": "string"},
    "why_wrong": {"type": "string"},
    "distinguishing_input": {"type": "string"},
    "confidence": {"type": "string", "enum": ["high", "medium", "low"]}
  }
}
```

### Alternate

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["full_file", "approach", "confidence"],
  "properties": {
    "full_file": {"type": "string"},
    "approach": {"type": "string"},
    "confidence": {"type": "string", "enum": ["high", "medium", "low"]}
  }
}
```

The existing validator remains authoritative after decoding. It catches blank required
strings, server bugs, unsupported-schema behaviour, and regressions in the adapter.
Transport-level truncation is different: the provider must intercept
`finish_reason=length` and classify `output_limit` before invoking
`validate_response.validate()`. Otherwise incomplete JSON would become `unparseable` and
incorrectly enter a model-content denominator. Syntax, splice, drift, leakage, and
execution checks also remain unchanged. Structured output guarantees only supported
structural constraints when generation finishes normally; it does not establish semantic
correctness.

Function/tool calling is not used as a formatting mechanism because it would blur the
project's zero-tool information policy.

## 6. Runtime architecture

BenchMe remains the local controller. Lambda is a private inference appliance:

```text
local generate.py
  -> existing prompt builder
  -> provider-compatible Qwen client
  -> encrypted SSH tunnel
  -> OpenAI-compatible Qwen server bound to Lambda loopback
  -> streamed response reconstructed locally
  -> existing validation, patch construction, manifests, and execution
```

### Lambda side

- Load the model once on the GH200.
- Prefer vLLM after a compatibility smoke test; use SGLang only if vLLM cannot serve this
  newly released architecture reliably or efficiently.
- Bind to `127.0.0.1`, not a public interface.
- Keep model weights and server logs on the instance SSD.
- Pin the model revision and serving/container versions.
- Expose no repository, filesystem tools, shell, MCP, or function calls to the model.

### Local side

- Reach the endpoint through the dedicated SSH key and local tunnel.
- Keep selection, prompts, schemas, validation, patching, manifests, and raw outputs local.
- Select the provider explicitly through configuration rather than changing prompt code.
- Preserve resume semantics so completed calls are not repeated after interruption.
- Send bounded concurrent requests only during the concurrency phase.

The repository stores no private key, token, transient credential, or public instance IP.

## 7. Provider boundary

The Qwen client implements a backend-neutral extension of the internal success/failure
contract consumed by `miner/generate.py`. The result includes `served_model_alias`,
`model_repository`, `model_revision`, `experiment_id`, `run_id`, `request_id`,
`finish_reason`, token usage, and a telemetry-record reference in addition to the existing
text, timing, status, and failure fields.

`miner/generate.py` currently hardcodes both `llm.call(..., model="sonnet")` and
`"model": "sonnet"` in manifest constructors. Provider integration must remove those
hardcodings and populate provenance from the result/configuration. The driver must not need
family-specific Qwen prompt branches.

The transport envelope owns:

- endpoint and model alias;
- thinking/reasoning configuration;
- JSON schema;
- sampling and token limits;
- streaming reconstruction;
- timeout handling and bounded pre-classification transport retries;
- request telemetry.

The prompt builders own task semantics and context. The existing validator owns response
conformance. Downstream generation code owns patch construction and content gates.

Thinking content, when enabled and supported, is separated into `reasoning_content` by the
server/parser and never prepended to the JSON response body. Non-thinking structured mode
is the primary speed configuration; thinking structured mode is its quality challenger.

## 8. Lean observability artifacts

Observability is evidence capture, not a monitoring platform.

Each run writes:

1. `run.json`: immutable run configuration and run-level timing/cost metadata.
2. `calls.jsonl`: one append-only row per attempted inference, including failed attempts.
3. Existing BenchMe outputs linked by `run_id` and `request_id`.
4. Raw generations in ignored output storage, addressed by hash/path.

All generated artifacts are additionally isolated beneath the stable `experiment_id`.
The thinking and non-thinking arms must not share mutable spec files, patch filenames,
manifests, raw-output paths, or patch-run result files. Legacy Claude runs retain their
existing paths when no experiment ID is supplied.

A stable `experiment_id` identifies one logical pilot/configuration evaluation across
interruptions. A unique `run_id` identifies one process invocation; a resumed invocation
gets a new `run_id` under the same `experiment_id`. Summary code groups the logical result
by `experiment_id` while retaining per-run cold-start and failure evidence.

Generated specification records and patch-manifest records gain additive `experiment_id`,
`run_id`, `request_id`, `model_repository`, `model_revision`, `served_model_alias`, and
`recipe_hash` fields. Existing readers must continue to accept records that predate these
fields. Every `calls.jsonl` row carries a nullable downstream manifest key/path, so calls
that produce no patch remain represented.

A small summary command reports quality, throughput, latency, reliability, and cost. No
database or dashboard is required.

## 9. Inference call record

Every Qwen attempt is independently auditable and records at least:

### Identity

- record schema version;
- `experiment_id`, `run_id`, `request_id`, attempt number, and retry count;
- capsule SHA, generator family, and angle where applicable;
- exact model repository, immutable revision, and served alias;
- precision/quantization and tensor-parallel configuration;
- inference engine and version, server/container version, CUDA and driver versions;
- thinking mode and structured-output mode;
- prompt hash, schema hash, and serving-configuration hash.

### Generation settings

- temperature, top-p, top-k, min-p, presence penalty, repetition penalty, maximum tokens,
  reasoning effort, and seed;
- requested concurrency and observed server batch data when available.

### Token and timing measurements

- prompt/input tokens;
- reasoning tokens when exposed;
- output and total tokens;
- client-observed request start timestamp;
- exact server queue time when exposed, otherwise `null`;
- time to first token, decode duration, and total latency;
- finish reason.

### Outcome and provenance

- HTTP/server status and normalized error kind;
- structured-validation result and reason;
- raw-response SHA-256 and storage path;
- downstream manifest path/key when one exists.

Missing metrics remain `null`; they are never inferred and presented as measured. The
client consumes streaming responses internally to measure time to first token, while
BenchMe receives only the fully reconstructed final response.

## 10. Error and retry semantics

Every attempt receives its own row. A retry never overwrites or hides the failed attempt.

Retries happen at the transport-attempt layer before a BenchMe status is assigned. Only a
connection failure, bounded timeout, or explicitly retriable server response may receive a
capped retry. If all attempts fail, the call becomes non-terminal `error`, not terminal
`apparatus`, so it can return after the transport problem is fixed. A confirmed
misconfiguration, unsupported schema, OOM at the selected recipe, or other deterministic
harness defect is `apparatus` and is not repeatedly retried unchanged. The following are
also never retried automatically:

- malformed or schema-invalid model content;
- blank required content;
- syntax errors;
- splice failures;
- drift failures;
- leakage or `unclear` specifications;
- patches killed or accepted by downstream execution.

Truncation and `finish_reason=length` are recorded distinctly and are not retried. They map
to `apparatus` with normalized inference reason `output_limit` for that serving recipe,
because BenchMe did not receive a complete scorable response. They are excluded from
content-quality denominators but included in recipe reliability and cost reporting. The raw
finish reason is never collapsed, and the output limit must be diagnosed before a later
recipe version is run.

## 11. Cost accounting

Concurrent request latencies overlap, so cost is calculated at the run level rather than by
summing per-request durations.

Reports separate:

- cold start: instance readiness, model download/load, and warm-up;
- warm run: measured wall time multiplied by the Lambda hourly price;
- cost per completed response;
- cost per schema-valid response;
- cost per usable BenchMe generation.

The denominator is printed beside every rate. Idle time and failed attempts are not hidden;
operational and warm-steady-state views are reported separately.

## 12. Calibration protocol

Only `docs/miner/2026-08-15-pilot-capsules.json` is available for configuration selection.
The 50-capsule held-out set and 322-capsule census are forbidden tuning inputs.

### Phase 0: smoke test

Use synthetic in-memory fixtures plus a few pilot calls to verify:

- model and server compatibility;
- long JSON code strings containing quotes, backslashes, Unicode, and triple backticks;
- streaming reconstruction and token accounting;
- reasoning separation;
- exact JSON round-trip integrity;
- failure and retry records.

### Phase 1: thinking-mode comparison

Run the 30 pilot capsules under two BF16 structured recipes. Task prompts, contexts,
schemas, maximum output, and deterministic per-request seeds remain paired. Sampling is
mode-specific because the optimization target is each best deployable recipe, and Qwen's
official model card recommends different settings for the two modes:

| Setting | Non-thinking | Thinking |
|---|---:|---:|
| `temperature` | 0.7 | 1.0 |
| `top_p` | 0.80 | 0.95 |
| `top_k` | 20 | 20 |
| `min_p` | 0.0 | 0.0 |
| `presence_penalty` | 1.5 | 0.0 |
| `repetition_penalty` | 1.0 | 1.0 |
| `reasoning_effort` | `null` (thinking disabled) | `xhigh` |
| `max_tokens` | 65,536 | 65,536 |

The seed for a request is the same in both arms:

```text
seed_material = "benchme-qwen-pilot-v1\0" + prompt_sha256 + "\0" + decimal_sample_index
seed = big_endian_uint32(SHA256(UTF8(seed_material))[0:4]) & 0x7fffffff
```

The derivation is tested and recorded. The 65,536-token output limit must pass the
longest-payload smoke gate before any pilot result is produced. If it fails, the pilot does
not begin: a new recipe version with an adequate, precommitted limit is required.

Where a generator family consumes an upstream generated artifact, the paired comparison
uses the same frozen, eligible upstream artifact in both arms. Upstream specification
quality is evaluated separately. Results are attributed to the full mode recipe, not to
thinking in isolation.

For the initial paired alternate comparison, the shared upstream specifications are frozen
from the existing 30-capsule pilot into a committed, hash-addressed artifact before either
Qwen arm runs. This isolates alternate-generation ability from specification-generation
variance while the two arms' own specification quality is reported separately.

### Phase 2: quality decision

Report families separately:

- specification validity, leakage, and `unclear` rate;
- semantic-mutant format, syntax, splice, drift, and execution outcomes;
- alternate correctness, divergence, and execution outcomes;
- latency, reasoning-token use, and cost per usable output.

No weighted composite score is used. If thinking is not clearly and consistently better,
non-thinking wins because it is faster and permits more concurrency. Differences smaller
than the experiment can resolve are labelled `indistinguishable`, not ranked.

### Phase 3: concurrency

Test only the winning mode at concurrency 1, 2, 4, and 8 on a fixed mixture of short,
median, and long pilot prompts. A dedicated bounded dispatcher performs this probe without
writing patches or production manifests. Stop increasing concurrency after OOM, unstable
serving, or unacceptable tail latency. Record aggregate throughput and p50/p95 latency
without double-counting overlapping request time.

After selection, production generation may enable the measured `--jobs N` value. The
network calls run in a bounded worker pool, but the controller thread remains the sole
writer of specs, raw outputs, telemetry ledgers, and patch manifests. Default `--jobs 1`
must preserve current behaviour. Dependency stages remain ordered: specifications first,
then independent semantic calls, then alternates only for capsules with an eligible frozen
specification.

### Conditional work only

- Test FP8 only if BF16 throughput or KV-cache capacity is insufficient.
- Test SGLang only if vLLM support or performance is inadequate.
- Change prompts only after a repeated interpretation failure is measured.
- Do not run an unconstrained-output arm unless structured decoding itself misbehaves.

## 13. Selection rule

The winner is a deployable recipe, selected quality-first:

1. Reject information-boundary violations, code round-trip corruption, unstable serving,
   or unexplained failures.
2. Compare format conformance and downstream quality separately for each family.
3. Prefer meaningfully better quality.
4. If quality is indistinguishable, prefer lower cost per usable generation.
5. Use aggregate throughput and tail latency as further tie-breakers.

Results from one checkpoint/run remain a case study for that recipe, not a general model
ranking.

## 14. Testing and verification

Implementation follows tests-first development.

Unit tests use in-memory/fake streamed server responses and make no live model calls. They
cover:

- provider result compatibility;
- all three structured schemas;
- long code strings, embedded fences, Unicode, quotes, and backslashes;
- reasoning/content separation;
- truncation and every finish reason;
- telemetry completeness and explicit `null` metrics;
- bounded retry eligibility and one-row-per-attempt history;
- resume/idempotency behaviour;
- dry-run with zero model calls and zero writes.

Live Lambda checks are a separately labelled integration phase. Before any completion
claim, run targeted tests, the full miner suite, a dry run, schema round-trip fixtures, and
the bounded live smoke test. Preserve actual command output in the development ledger and
agent log.

## 15. Development and documentation workflow

This work follows Superpowers from design through branch completion:

1. approved design and committed specification;
2. detailed implementation plan;
3. test-driven, subagent-driven implementation;
4. per-task specification and quality review;
5. whole-branch review;
6. verification before completion;
7. founder chooses push, PR, and merge actions.

Per the founder's current direct instruction for this work:

- GPT-5.6 Luna at extra-high reasoning performs tightly scoped development tasks;
- Gemini 3.6 Flash at max reasoning
  (`google-antigravity/gemini-3.6-flash`, `reasoning=max`) independently reviews
  specifications, code, and integration;
- Codex Agent 2 orchestrates, reconciles, verifies, and explains in plain language.

The current instruction overrides older model-routing policy for this Qwen work. Every
delegated task records the requested model, observed backend evidence when available,
owned files, returned findings, changed paths, and review disposition.

Documentation produced during development includes:

- this specification;
- an implementation plan and subagent progress ledger;
- a Lambda deployment/runbook with versioned commands and no secrets;
- inference record/schema documentation;
- pilot predictions and decision rules committed before measurement;
- a measured pilot report and final recommendation;
- newest-first `docs/AGENTS_LOG.md` entries under `codex agent 2` for design,
  implementation, deployment, and calibration checkpoints.

## 16. Primary references checked

- Qwen, [`Qwen/Qwen3.8-27B` model card](https://huggingface.co/Qwen/Qwen3.8-27B)
- vLLM, [`Qwen/Qwen3.8-27B` deployment recipe](https://recipes.vllm.ai/Qwen/Qwen3.8-27B)
- Qwen, [vLLM deployment and structured output](https://qwen.readthedocs.io/en/stable/deployment/vllm.html)
- vLLM, [Structured Outputs](https://docs.vllm.ai/en/stable/features/structured_outputs/)
- vLLM, [Per-request metrics](https://docs.vllm.ai/en/latest/features/per_request_metrics/)
- vLLM, [ARM64/GH200 installation](https://docs.vllm.ai/en/latest/getting_started/installation/gpu/)
- Dong et al., [XGrammar](https://arxiv.org/abs/2411.15100)
- NVIDIA NeMo AutoModel, [Qwen3.8 model coverage](https://docs.nvidia.com/nemo/automodel/model-coverage/vision-language-models/qwen/qwen3-8-vl)

These establish availability and mechanism. BenchMe's own pilot remains the evidence for
quality, throughput, concurrency, and cost on the actual GH200 deployment.
