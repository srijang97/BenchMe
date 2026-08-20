# Qwen Inference Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build, deploy, and measure a private Qwen3.8-27B generation path that can replace Claude for BenchMe when the 30-capsule pilot shows comparable downstream quality at better speed/cost.

**Architecture:** BenchMe remains the local controller. It builds the existing prompts byte-for-byte, sends schema-constrained streaming requests through an SSH tunnel to a loopback-only vLLM server on Lambda's GH200, validates and writes all artifacts locally, and records immutable run configuration plus one append-only row per inference attempt. The existing Claude path remains the default and unchanged.

**Tech Stack:** Python 3 standard library, pytest, OpenAI-compatible Chat Completions over HTTP/SSE, vLLM 0.27.1 built for ARM64/GH200, Qwen/Qwen3.8-27B BF16, Docker, OpenSSH, JSON/JSONL.

## Global Constraints

- Work on `codex/qwen-inference-pipeline`; do not push, open a PR, merge, or change branches without a new founder decision.
- Baseline is `393 passed` from `python -m pytest miner/tests/ -q`; no existing assertion may be weakened or removed.
- `docs/superpowers/specs/2026-08-19-qwen-inference-pipeline-design.md` is the controlling feature specification.
- `docs/AGENTS_LOG.md`, `docs/CLAUDE_AGENT_2_HANDOFF.md`, `docs/ORCHESTRATION_METHODOLOGY.md`, and the Contested / Superseded table remain controlling project doctrine.
- Do not modify `miner/prompts.py` for the baseline. The visible prompt bytes and `prompt_sha256` must stay identical across Claude, Qwen thinking, and Qwen non-thinking calls.
- Do not expose tests, oracle node IDs, repository tools, the BenchMe repository, a shell, MCP, or function calling to Qwen.
- Do not use the 50-capsule holdout or 322-capsule census for tuning. Calibration code must fail closed unless the selected capsule file is the committed 30-capsule pilot.
- `apparatus`, `error`, and model-content `invalid` remain distinct. A missing/unknown status may never become a usable generation or a patch verdict.
- Every completed Qwen transport attempt gets an append-only call row, including retries and failures. Missing metrics are JSON `null`, never estimates presented as measurements.
- Qwen experiment outputs are isolated by `experiment_id`; one recipe must never overwrite another recipe's specs, raw generations, manifests, patches, or patch-run results.
- A resumed process keeps the same `experiment_id` and gets a new `run_id`.
- No secret, SSH key path, token, or Lambda public IP enters git. Runtime values come from environment variables.
- Production inference defaults to `--jobs 1`. Only the measured winner may later use the selected concurrency.
- Unit tests are hermetic: fake SSE/HTTP responses, in-memory fixtures, no live model, network, SSH, Docker, or paid calls.
- Implementation uses tests first. For each task, show the failing test, make the minimum implementation, run targeted tests, then run the full miner suite before claiming completion.
- GPT-5.6 Luna at extra-high reasoning implements each tightly scoped task. Gemini 3.6 Flash at max reasoning independently reviews it. Codex Agent 2 owns integration, verification, the development ledger, and `docs/AGENTS_LOG.md`.
- A subagent may edit only the files listed under its task. Codex checks `git status`, `git diff`, `git log -1`, and changed-file timestamps before and after each delegation.
- Archive completed implementation/review tasks only after their result, model/backend evidence, changed paths, tests, and review disposition have been recorded.

---

## Verified Starting Facts

- Model repository: `Qwen/Qwen3.8-27B`.
- Immutable model revision: `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`.
- Checkpoint: 27,781,427,952 BF16 parameters; 55,563,006,776 bytes across 18 safetensor shards.
- vLLM stable release: `v0.27.1`, commit `6e448d0ea9bf3d88d898b65449ca6dc2aec170ac`.
- vLLM's Qwen3.8 recipe requires vLLM 0.17.0 or newer and uses the `qwen3` reasoning parser.
- Lambda host already measured: Ubuntu 24.04 ARM64, one GH200 96 GB, CUDA 12.8 toolkit, NVIDIA driver 580.105.08, Docker 29.2.1, NVIDIA container toolkit 1.18.1.
- The current pilot creates 171 possible prompt payloads: 30 spec, 120 semantic, and 21 alternate. The longest measured visible prompt is 139,686 characters. Exact tokenizer length is deliberately deferred to the live longest-payload gate.
- The repository has no miner-level third-party HTTP client dependency. The first implementation therefore uses `urllib.request` and a small tested SSE parser instead of adding an SDK solely for one endpoint.
- vLLM can emit per-request `queue_time_ms`, server TTFT, generation duration, inter-token latency, and tokens/second when launched with `--enable-per-request-metrics`; streaming requests receive them in the final usage chunk when `stream_options.include_usage` is true.

## Target File Map

### New code and tests

- `miner/inference.py` — provider-neutral result, recipe, hashing, usage, timing, and provenance contracts.
- `miner/qwen.py` — Qwen/vLLM request builder, SSE reconstruction, retry classification, and attempt records.
- `miner/experiment.py` — safe experiment/run paths and append-only local evidence storage.
- `miner/generation_jobs.py` — bounded inference-only worker pool with stable result order.
- `miner/qwen_probe.py` — synthetic/longest-payload smoke and fixed-mixture concurrency probes.
- `miner/qwen_report.py` — run, quality, reliability, latency, throughput, and cost summaries.
- `miner/recipes/qwen3.8-27b-bf16-nonthinking.json` — frozen direct-answer recipe.
- `miner/recipes/qwen3.8-27b-bf16-thinking.json` — frozen xhigh-thinking recipe.
- `miner/tests/test_inference.py`, `test_experiment.py`, `test_qwen.py`, `test_generation_jobs.py`, `test_qwen_probe.py`, `test_qwen_report.py`, `test_qwen_ops.py`.

### Existing code to modify

- `miner/llm.py` — import/re-export the provider-neutral `LLMResult`; Claude behaviour stays unchanged.
- `miner/validate_response.py` — add canonical JSON Schemas alongside the existing authoritative semantic validator.
- `miner/generate.py` — provider selection, experiment routing, provenance, frozen alternate specs, staged dispatch, and `--jobs`.
- `miner/patchrun.py` — additive manifest/results path overrides and provenance carry-through only.
- `miner/genreport.py` — accept an explicit manifest path while retaining its default.
- Existing corresponding tests — additive regression coverage only.

### Operations and documentation

- `ops/qwen/build_vllm_gh200.sh` — pinned ARM64 vLLM build.
- `ops/qwen/run_vllm_gh200.sh` — pinned loopback-only BF16 server.
- `ops/qwen/preflight_vllm_gh200.sh` — read-only runtime/version/health capture.
- `docs/miner/qwen-lambda-runbook.md` — exact build, start, tunnel, stop, recovery, and evidence commands.
- `docs/miner/qwen-inference-records.md` — field definitions and denominator rules.
- `docs/miner/qwen-development-ledger.md` — append-only implementation/review evidence.
- `docs/miner/2026-08-19-qwen-paired-alternate-specs.json` — committed frozen upstream specs used by both arms.
- `docs/miner/2026-08-19-qwen-pilot-predictions.md` — pre-registered IDs, hashes, gates, and decision rules.
- `docs/miner/2026-08-19-qwen-pilot-results.md` — measured outcome and recommendation, created only after the run.
- `docs/AGENTS_LOG.md` — newest-first Codex Agent 2 checkpoints and artifact index rows.

---

## Task 1: Provider-Neutral Contract, Canonical Schemas, and Frozen Recipes

**Owner:** GPT-5.6 Luna, extra-high reasoning — **Reviewer:** Gemini 3.6 Flash, max reasoning
**Owns:** `miner/inference.py`, `miner/llm.py`, `miner/validate_response.py`, `miner/recipes/*.json`, `miner/tests/test_inference.py`, `miner/tests/test_llm.py`, `miner/tests/test_validate_response.py`

- [ ] Write failing tests proving the old Claude constructor/API remains valid, each schema exactly matches the approved design, recipe hashes are independent of JSON whitespace/key order, malformed recipes fail closed, and the two recipe files differ only in the approved mode-specific fields.

Run:

```powershell
python -m pytest miner/tests/test_inference.py miner/tests/test_llm.py miner/tests/test_validate_response.py -q
```

Expected initial result: import/file failures for `inference.py`, recipe loading, and JSON schema access. Existing Claude tests must still pass independently.

- [ ] Implement these exact provider-neutral shapes in `miner/inference.py` using `Optional[...]` and standard-library dataclasses:

```python
@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: Optional[int] = None
    reasoning_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None


@dataclass(frozen=True)
class TimingMetrics:
    queue_ms: Optional[float] = None
    server_ttft_ms: Optional[float] = None
    client_ttft_ms: Optional[float] = None
    decode_ms: Optional[float] = None
    mean_itl_ms: Optional[float] = None
    tokens_per_second: Optional[float] = None


@dataclass(frozen=True)
class InferenceProvenance:
    provider: str
    served_model_alias: Optional[str] = None
    model_repository: Optional[str] = None
    model_revision: Optional[str] = None
    experiment_id: Optional[str] = None
    run_id: Optional[str] = None
    request_id: Optional[str] = None
    recipe_hash: Optional[str] = None
    telemetry_ref: Optional[str] = None


@dataclass
class LLMResult:
    text: str
    tool_events: int
    cost_usd: float
    elapsed_ms: float
    num_turns: int
    rc: int
    ok: bool
    failure: Optional[str]
    reason: Optional[str] = None
    parsed_json: Optional[Any] = None
    finish_reason: Optional[str] = None
    reasoning_text: Optional[str] = None
    usage: TokenUsage = field(default_factory=TokenUsage)
    timing: TimingMetrics = field(default_factory=TimingMetrics)
    provenance: Optional[InferenceProvenance] = None
    attempts: Tuple[Dict[str, Any], ...] = ()
```

`miner/llm.py` imports and re-exports `LLMResult`. Do not alter Claude command flags, trace parsing, timeout behaviour, or its tests.

- [ ] Add `JSON_SCHEMAS` and `json_schema_for(kind)` to `validate_response.py`. The three schemas are literal transcriptions of design section 5, use `additionalProperties: false`, and do not replace `validate()`.

Use the existing validator keys as the canonical schema keys: `spec`, `mutant`, and
`alternate`. Add and test one explicit provider-boundary mapping
`{"spec": "spec", "semantic": "mutant", "alternate": "alternate"}`. Unknown family or
schema names fail closed; do not rely on a label such as "semantic mutant" becoming an
implicit lookup alias.

- [ ] Implement `canonical_json_bytes`, `canonical_sha256`, and a strict `load_recipe(path)` that validates required identity, engine, server, sampling, retry, and cost fields before returning a frozen recipe object.

- [ ] Add the two recipe files with these paired sampling settings:

| field | non-thinking | thinking |
|---|---:|---:|
| temperature | 0.7 | 1.0 |
| top_p | 0.80 | 0.95 |
| top_k | 20 | 20 |
| min_p | 0.0 | 0.0 |
| presence_penalty | 1.5 | 0.0 |
| repetition_penalty | 1.0 | 1.0 |
| enable_thinking | false | true |
| reasoning_effort | null | xhigh |
| max_tokens | 65536 | 65536 |

Both files pin the model revision above, BF16/no quantization, vLLM 0.27.1, served alias `benchme-qwen3.8-27b-bf16`, `max_attempts: 3`, `connect_timeout_seconds: 10`, `read_timeout_seconds: 900`, and Lambda price `2.29` USD/hour. Endpoint is read from `BENCHME_QWEN_BASE_URL`, never stored as a host/IP.

- [ ] Run targeted and full tests.

```powershell
python -m pytest miner/tests/test_inference.py miner/tests/test_llm.py miner/tests/test_validate_response.py -q
python -m pytest miner/tests/ -q
```

Expected: targeted green; full suite greater than 393 tests and all green.

- [ ] Request independent review focused on backward compatibility, schema drift, mutable defaults, silent recipe defaults, and whether any field can be missing yet appear measured.
- [ ] Codex records implementation/review evidence in the development ledger and commits only Task 1 paths with message `feat(miner): define provider-neutral inference contract`.

---

## Task 2: Experiment Identity, Deterministic Seeds, and Append-Only Storage

**Owner:** GPT-5.6 Luna, extra-high reasoning — **Reviewer:** Gemini 3.6 Flash, max reasoning
**Owns:** `miner/experiment.py`, `miner/tests/test_experiment.py`, `docs/miner/qwen-inference-records.md`

- [ ] Write failing tests for safe experiment IDs, path traversal rejection, UUID run/request IDs, exact seed vectors, immutable `run.json`, append-only `calls.jsonl`, hash-addressed raw output, duplicate raw output deduplication, explicit JSON nulls, and separate run directories under one experiment.

The exact seed function is:

```python
def pilot_seed(prompt_sha256, sample_index):
    material = (
        "benchme-qwen-pilot-v1\0"
        + prompt_sha256
        + "\0"
        + str(sample_index)
    ).encode("utf-8")
    return int.from_bytes(hashlib.sha256(material).digest()[:4], "big") & 0x7fffffff
```

Run and observe failure:

```powershell
python -m pytest miner/tests/test_experiment.py -q
```

- [ ] Implement this output layout, with `experiment_id` restricted to `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`:

```text
miner/out/inference/<experiment_id>/
  patches/<sha12>/...
  patches/manifest.jsonl
  specs/<sha12>.json
  patchruns.jsonl
  runs/<run_id>/run.json
  runs/<run_id>/calls.jsonl
  runs/<run_id>/raw/<sha256>.txt
  probes/<probe_id>/...
```

- [ ] `run.json` is created once with `open(..., "x")` and contains start time, git commit/dirty state, recipe plus hash, model/server expectations, capsule source plus hash, requested jobs, instance type/price, command arguments with secrets redacted, and environment/runtime versions. It is never rewritten. End-state summaries are separate derived artifacts.

- [ ] `append_attempts()` opens `calls.jsonl` in append mode, writes canonical one-line JSON, flushes before returning, and rejects rows missing schema version, IDs, attempt number, timestamp, prompt/schema/recipe hashes, outcome, or retry count.

- [ ] `store_raw()` names the file by SHA-256, uses exclusive creation, verifies existing bytes on collision, and returns the repo-relative ignored path. The controller calls it; the provider worker never writes files.

- [ ] Document every record field, nullable metric, status owner, denominator, and the difference between client-observed and server-reported timing.

- [ ] Run tests and review.

```powershell
python -m pytest miner/tests/test_experiment.py -q
python -m pytest miner/tests/ -q
```

- [ ] Codex logs evidence and commits Task 2 with `feat(miner): add append-only inference evidence store`.

---

## Task 3: Qwen/vLLM Streaming Client and Attempt Semantics

**Owner:** GPT-5.6 Luna, extra-high reasoning — **Reviewer:** Gemini 3.6 Flash, max reasoning
**Owns:** `miner/qwen.py`, `miner/tests/test_qwen.py`

- [ ] Write fake-transport tests before implementation. Cover normal stop, thinking separation, non-thinking empty reasoning, fragmented SSE lines, multi-byte Unicode, quotes/backslashes/triple backticks inside JSON strings, final usage/metrics chunk, `[DONE]`, malformed SSE, HTTP 400, 408, 429, 500, 503, connection reset, timeout, retry exhaustion, `finish_reason=length`, missing finish reason, and unknown finish reason.

- [ ] Assert the exact outbound request body. It must contain no tools/functions and must include:

```json
{
  "model": "benchme-qwen3.8-27b-bf16",
  "messages": [{"role": "user", "content": "the unchanged BenchMe prompt"}],
  "n": 1,
  "stream": true,
  "stream_options": {"include_usage": true},
  "response_format": {
    "type": "json_schema",
    "json_schema": {
      "name": "benchme_family_schema",
      "schema": {}
    }
  },
  "seed": 0,
  "temperature": 0.7,
  "top_p": 0.8,
  "top_k": 20,
  "min_p": 0.0,
  "presence_penalty": 1.5,
  "repetition_penalty": 1.0,
  "max_tokens": 65536,
  "chat_template_kwargs": {"enable_thinking": false}
}
```

Tests replace the schema and seed with real canonical values; zeroes above are test-shape examples, not runtime defaults.

- [ ] Implement a small `urllib.request` transport and SSE parser. Concatenate only `choices[0].delta.content` into `text`; concatenate `delta.reasoning` into `reasoning_text`, accepting `reasoning_content` only as a recorded compatibility fallback. Never prepend reasoning to JSON content.

- [ ] Client TTFT is wall-clock time from request start to first non-empty content or reasoning delta. Total latency ends at `[DONE]`. Server metrics come only from the final usage chunk and remain null when absent.

- [ ] Normalize usage from the final chunk. Do not derive reasoning tokens by retokenizing text. If vLLM does not expose them, record null.

- [ ] Retry only connection errors, bounded timeouts, and HTTP `{408, 425, 429, 500, 502, 503, 504}`. Use at most three total attempts with fixed 0.5 and 1.0 second delays; tests inject the sleeper. Every attempt is retained in `LLMResult.attempts`.

- [ ] Classify outcomes exactly:

| condition | `failure` | `reason` | retry |
|---|---|---|---|
| normal complete response | null | null | no |
| model text fails JSON parse | `invalid` | `unparseable` | no |
| `finish_reason=length` | `apparatus` | `output_limit` | no |
| deterministic HTTP 4xx/schema/config failure | `apparatus` | normalized server reason | no |
| all transient attempts exhausted | `error` | normalized transport reason | exhausted |
| absent/unknown terminal finish reason | `apparatus` | `unknown_finish_reason` | no |

`finish_reason=stop` does not prove semantic validity; the existing validator still runs afterward.

- [ ] Each attempt row includes all design section 9 fields plus `client_ttft_ms` and `server_ttft_ms` as distinct values. HTTP response/request IDs are recorded separately from BenchMe's locally generated `request_id`.

- [ ] Run targeted/full tests and obtain a review focused on SSE correctness, retry ownership, truncation before validation, reasoning leakage, raw-data integrity, and accidental tool fields.

```powershell
python -m pytest miner/tests/test_qwen.py -q
python -m pytest miner/tests/ -q
```

- [ ] Codex logs evidence and commits Task 3 with `feat(miner): add structured Qwen streaming client`.

---

## Task 4: Integrate Qwen Without Changing Legacy Claude Behaviour

**Owner:** GPT-5.6 Luna, extra-high reasoning — **Reviewer:** Gemini 3.6 Flash, max reasoning
**Owns:** `miner/generate.py`, `miner/tests/test_generate.py`, `miner/tests/test_session_limit.py`

- [ ] Add failing regression tests for:

  - no-argument/Claude generation still calls `llm.call(..., model="sonnet")`;
  - all pre-existing output paths are unchanged when `experiment_id` is absent;
  - Qwen requires an explicit recipe and experiment ID for a live run;
  - dry-run performs zero provider calls and zero writes for both providers;
  - Qwen output roots are experiment-scoped and reject unsafe IDs;
  - every spec/manifest row receives additive request/model/revision/recipe fields;
  - no manifest retains hardcoded `"model": "sonnet"` for a Qwen call;
  - `error`, `apparatus:output_limit`, and `invalid` stay distinct;
  - resume skips only clean logical records inside the same experiment;
  - a resumed invocation gets a new run ID;
  - a frozen alternate-spec source produces identical prompt hashes in both mode arms;
  - all three prompt strings equal the current builders' bytes and hashes.

- [ ] Extend path helpers additively:

```python
patches_root_for(capsules_path, experiment_id=None)
specs_root_for(capsules_path, experiment_id=None)
manifest_path_for(capsules_path, experiment_id=None)
```

When `experiment_id is None`, current paths are exact. Otherwise they route through `experiment.experiment_root(experiment_id)`.

- [ ] Add CLI flags:

```text
--provider claude|qwen        default claude
--recipe PATH                 required for qwen live calls
--experiment-id ID            required for qwen live calls
--alternate-specs PATH        optional frozen SHA-to-spec JSON source
--jobs N                      default 1; Task 5 implements N greater than 1
```

`--model sonnet` is not needed because legacy behaviour remains its present explicit default.

- [ ] Generate one request ID per logical call and one seed per `(prompt_sha256, sample_index)`. Sample indices are spec `1`, semantic angle positions `1..4`, and alternate positions `1..2`.

- [ ] Store raw Qwen output and append all returned attempt rows from the controller before writing the downstream spec/manifest row. Add the final downstream manifest key/path to the attempt row at write time.

- [ ] Add these fields to generated spec records and patch manifests without making old readers require them:

```text
experiment_id, run_id, request_id, provider, served_model_alias,
model_repository, model_revision, recipe_hash, telemetry_ref,
finish_reason, inference_reason, prompt_tokens, reasoning_tokens,
completion_tokens, total_tokens, queue_ms, client_ttft_ms, server_ttft_ms
```

- [ ] Change `failure_kind_for()` so an explicit provider `error` does not become `apparatus` merely because its transport return code is non-zero. Claude's explicit apparatus failures remain apparatus.

- [ ] A frozen alternate-spec file is read-only, keyed by full capsule SHA, includes its own SHA-256/provenance, and is never inferred from the other mode arm's Qwen output. Missing/unclear/leaked entries exclude alternates visibly.

- [ ] Run targeted/full tests and review for prompt drift, output collision, resume identity, legacy compatibility, and failure reclassification.

```powershell
python -m pytest miner/tests/test_generate.py miner/tests/test_session_limit.py -q
python -m pytest miner/tests/ -q
python miner/generate.py --pilot --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen-plan-dry-run --dry-run
```

Expected dry-run: planned calls printed, zero inference directories created, zero network calls.

- [ ] Codex logs evidence and commits Task 4 with `feat(miner): route generation through observable providers`.

---

## Task 5: Bounded Concurrency With Controller-Only Writes

**Owner:** GPT-5.6 Luna, extra-high reasoning — **Reviewer:** Gemini 3.6 Flash, max reasoning
**Owns:** `miner/generation_jobs.py`, `miner/generate.py`, `miner/tests/test_generation_jobs.py`, `miner/tests/test_generate.py`

- [ ] Write failing tests proving no more than N provider calls are in flight, at most N futures are buffered, results are yielded in stable input sequence, exceptions become explicit non-terminal errors, `jobs=1` uses the inline path, and every filesystem append occurs on the controller thread.

- [ ] Implement these pure job boundaries:

```python
@dataclass(frozen=True)
class CallJob:
    sequence: int
    capsule_sha: str
    family: str
    angle: Optional[str]
    sample_index: int
    prompt: str
    prompt_sha256: str
    schema_kind: str


@dataclass(frozen=True)
class CallOutcome:
    job: CallJob
    result: LLMResult


def dispatch(jobs, invoke, max_workers):
    """Run only invoke() in workers; yield CallOutcome in sequence order."""
```

- [ ] Refactor generation into dependency stages without changing prompt builders or validation:

```text
prepare immutable capsule contexts
  -> dispatch all required specification calls
  -> controller validates/writes specifications
  -> controller writes deterministic operator mutants
  -> dispatch all semantic calls
  -> controller validates/splices/writes semantic records
  -> determine alternate eligibility from the frozen spec source
  -> dispatch eligible alternate calls
  -> controller validates/writes alternate records
```

- [ ] Workers perform HTTP and in-memory parsing only. They never create directories, raw files, specs, patches, manifests, ledgers, or reports.

- [ ] Maintain deterministic filenames and append order by `CallJob.sequence`, regardless of completion order. Default `--jobs 1` must reproduce the pre-refactor record order and output bytes under fake responses.

- [ ] Validate `1 <= jobs <= 64`; production documentation may authorize only a measured value from `{1, 2, 4, 8}`.

- [ ] Run stress tests with controlled barriers and the full suite.

```powershell
python -m pytest miner/tests/test_generation_jobs.py miner/tests/test_generate.py -q
python -m pytest miner/tests/ -q
```

- [ ] Reviewer focuses on hidden worker writes, unbounded submission, stage-order violations, non-deterministic manifests, deadlocks, and partial-result loss.
- [ ] Codex logs evidence and commits Task 5 with `feat(miner): add bounded deterministic inference dispatch`.

---

## Task 6: Smoke/Concurrency Probes and Lean Experiment Report

**Owner:** GPT-5.6 Luna, extra-high reasoning — **Reviewer:** Gemini 3.6 Flash, max reasoning
**Owns:** `miner/qwen_probe.py`, `miner/qwen_report.py`, `miner/tests/test_qwen_probe.py`, `miner/tests/test_qwen_report.py`, `miner/genreport.py`, `miner/tests/test_genreport.py`

- [ ] Write failing tests for deterministic shortest/median/longest prompt selection, no patch/production-manifest writes during probes, concurrency values limited to 1/2/4/8, stop reasons, nearest-rank p50/p95, overlapping wall-time cost, run aggregation by experiment ID, latest-attempt logical outcomes, explicit denominators, and family-specific usable-output rules.

- [ ] `qwen_probe.py` has three subcommands:

```text
synthetic   exercise schema round trips, Unicode, quotes, backslashes, and fences
longest     tokenize/submit the longest real pilot payload and enforce context budget
concurrency replay a committed fixed short/median/long mixture at c=1,2,4,8
```

`synthetic` uses generated strings only. `longest` and `concurrency` may use only the 30-capsule pilot.

- [ ] The fixed concurrency panel contains shortest, lower-median, and longest payloads from each of spec/semantic/alternate, selected by `(utf8_byte_length, prompt_sha256)`, then repeated three times for 27 logical requests per concurrency. Persist the selected hashes before running the first probe.

- [ ] Stop the ramp after any OOM/server restart, unexplained error, schema corruption, or p95 above three times the c=1 p95. The stop is recorded; higher levels are not attempted.

- [ ] `qwen_report.py` reads all `runs/*/run.json`, `calls.jsonl`, the experiment manifest, and optional patchruns. It prints counts beside every denominator and reports:

  - attempts, logical requests, completed responses, schema-valid responses, and usable outputs;
  - specification unclear/leak/invalid rates;
  - semantic format/syntax/splice/drift/patch yield and execution verdicts;
  - alternate format/syntax/divergence/patch yield and execution verdicts;
  - retry/error/apparatus/output-limit rates;
  - client and server p50/p95 latency, queue, TTFT, decode, output throughput, and token counts;
  - operational wall cost, warm-run cost, cost/completed, cost/schema-valid, and cost/usable.

- [ ] Run cost is `(run_end - run_start) / 3600 * 2.29`; never sum concurrent request durations. Cold-start/model-load cost is a separate deployment interval.

- [ ] Add an optional path argument to `genreport.py`; its current no-argument output remains byte-compatible under fixtures.

- [ ] Run tests and review for denominator drift, request/attempt double counting, percentile definitions, and cost overlap.

```powershell
python -m pytest miner/tests/test_qwen_probe.py miner/tests/test_qwen_report.py miner/tests/test_genreport.py -q
python -m pytest miner/tests/ -q
```

- [ ] Codex logs evidence and commits Task 6 with `feat(miner): add Qwen probes and experiment reporting`.

---

## Task 7: Route Experiment Manifests Through Existing Patch Execution

**Owner:** GPT-5.6 Luna, extra-high reasoning — **Reviewer:** Gemini 3.6 Flash, max reasoning
**Owns:** `miner/patchrun.py`, `miner/tests/test_patchrun.py`, `miner/patchreport.py`, `miner/tests/test_patchreport.py`

- [ ] Add failing tests for explicit manifest/results path overrides, dry-run zero writes, safe relative patch paths, preservation of experiment/request/model provenance, resume separation across experiment result files, and unchanged `decide()` outputs for all existing fixtures.

- [ ] Add two CLI options only:

```text
--manifest PATH   candidate manifest override; valid only with --candidates
--results PATH    append-only patchruns output override
```

When absent, existing `--pilot`/`--capsules` routing is exact. Paths outside the BenchMe repository or containing traversal are rejected.

- [ ] Candidate patch-run rows copy additive `experiment_id`, generation `run_id`, `request_id`, provider, model repository/revision, and recipe hash. They do not alter provenance keys or verdict ownership.

- [ ] Do not change capsule selection, controls, oracle IDs, Docker execution, phase order, verdict arms, last-record-wins keys, or denominator logic.

- [ ] Verify the explicit path round trip with a hermetic one-capsule fixture, then run the full suite.

```powershell
python -m pytest miner/tests/test_patchrun.py miner/tests/test_patchreport.py -q
python -m pytest miner/tests/ -q
```

- [ ] Codex logs evidence and commits Task 7 with `feat(miner): isolate patch runs by generation experiment`.

---

## Task 8: Pinned GH200 Deployment and Operations Runbook

**Owner:** GPT-5.6 Luna, extra-high reasoning — **Reviewer:** Gemini 3.6 Flash, max reasoning
**Owns:** `ops/qwen/*.sh`, `docs/miner/qwen-lambda-runbook.md`, `miner/tests/test_qwen_ops.py`

- [ ] Write static tests first. They must prove the scripts contain no IP/key/token, pin both model and vLLM commits, build `linux/arm64`, expose Docker only on host loopback, use BF16, disable multimodal loading, enable `qwen3` reasoning parsing and per-request metrics, omit MTP/FP8/SGLang from the baseline, and never copy the repository to Lambda.

- [ ] `build_vllm_gh200.sh` checks out exactly:

```bash
VLLM_TAG=v0.27.1
VLLM_COMMIT=6e448d0ea9bf3d88d898b65449ca6dc2aec170ac
```

It uses the official ARM64/GH200 source-build shape:

```bash
DOCKER_BUILDKIT=1 sudo docker build . \
  --file docker/Dockerfile \
  --target vllm-openai \
  --platform linux/arm64 \
  --tag benchme/vllm-gh200:0.27.1-6e448d0 \
  --build-arg max_jobs=66 \
  --build-arg nvcc_threads=2 \
  --build-arg BUILD_BASE_IMAGE=pytorch/manylinuxaarch64-builder:cuda13.0 \
  --build-arg 'torch_cuda_arch_list=9.0 10.0+PTX'
```

The script records source commit, final image ID/digest, build start/end, and non-secret host versions.

Before the build, run a CUDA-container compatibility check against the CUDA 13.0 ARM64
builder image. Driver compatibility and the container CUDA runtime matter here; the host's
12.8 toolkit does not by itself require a 12.x container. If the pinned CUDA 13.0 image
cannot run on driver 580.105.08, stop and review a new pinned build recipe. Do not silently
fall back to an older builder tag.

- [ ] `run_vllm_gh200.sh` launches one named container with the public model but immutable revision:

```bash
sudo docker run --detach --name benchme-qwen38 \
  --gpus all --ipc=host \
  --publish 127.0.0.1:8000:8000 \
  --volume /opt/benchme/hf-cache:/root/.cache/huggingface \
  benchme/vllm-gh200:0.27.1-6e448d0 \
  Qwen/Qwen3.8-27B \
  --revision 1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0 \
  --served-model-name benchme-qwen3.8-27b-bf16 \
  --host 0.0.0.0 --port 8000 \
  --dtype bfloat16 \
  --language-model-only \
  --max-model-len 131072 \
  --max-num-seqs 8 \
  --gpu-memory-utilization 0.92 \
  --enable-prefix-caching \
  --reasoning-parser qwen3 \
  --structured-outputs-config.enable_in_reasoning=True \
  --enable-per-request-metrics
```

Docker's host mapping is loopback-only even though the process listens on `0.0.0.0` inside its private container namespace.

Before model download/start, execute the pinned image's `vllm serve --help` path and assert
that `--language-model-only`, `--reasoning-parser`, `--enable-per-request-metrics`, and
`--structured-outputs-config.enable_in_reasoning` are accepted by vLLM 0.27.1. A missing or
renamed flag is a preflight stop requiring a reviewed recipe correction, not an argument to
drop structured reasoning or telemetry.

- [ ] The initial baseline deliberately omits speculative/MTP decoding and quantization. Either would create a new serving recipe and requires a later precommitted addendum.

- [ ] The runbook uses environment variables, not literals:

```powershell
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
ssh -i $env:LAMBDA_SSH_KEY -N -L 18000:127.0.0.1:8000 "ubuntu@$env:LAMBDA_HOST"
```

- [ ] Document image build, model download, start, readiness, `/version`, `/v1/models`, `/metrics`, logs, GPU memory, clean stop, restart, tunnel recovery, disk checks, and how to copy only non-secret evidence back to the experiment run directory.

- [ ] Run static tests and request a security/reproducibility review before any remote mutation.

```powershell
python -m pytest miner/tests/test_qwen_ops.py -q
python -m pytest miner/tests/ -q
```

- [ ] Codex logs evidence and commits Task 8 with `ops: add pinned private Qwen GH200 deployment`.

---

## Task 9: Whole-Branch Review, Pre-Registration, and Live Smoke Gate

**Owner:** Codex Agent 2 orchestrates; Luna fixes scoped findings; Gemini performs independent whole-branch review.
**Owns:** `docs/miner/qwen-development-ledger.md`, `docs/miner/2026-08-19-qwen-paired-alternate-specs.json`, `docs/miner/2026-08-19-qwen-pilot-predictions.md`, `docs/AGENTS_LOG.md`

- [ ] Run a whole-branch Gemini review against the approved spec and all changed code. Require a finding list with file/line evidence for prompt drift, hidden information, status ownership, retry inflation, write races, output collision, resume identity, observability gaps, security, and denominator errors.

- [ ] Send each actionable finding to a fresh tightly scoped Luna implementation task. Re-run targeted and full tests after every correction. Record rejected findings with technical evidence rather than silent dismissal.

- [ ] Freeze the existing 30 Claude-generated behavioural specifications into the committed paired-spec artifact. Each row contains full capsule SHA, spec text, unclear/leak eligibility, source file hash, and source model provenance. It contains no reference diff, tests, or oracle data. Both Qwen alternate arms use this same file.

- [ ] Commit the pilot pre-registration before the first real Qwen generation. It names:

```text
qwen38-27b-bf16-nonthinking-pilot-v1
qwen38-27b-bf16-thinking-pilot-v1
qwen38-27b-bf16-winner-concurrency-v1
```

It records recipe/model/schema/prompt-panel hashes, the exact 30-capsule source hash, frozen alternate-spec hash, maximum output, context gate, predictions, family-specific quality measures, indistinguishability language, winner rule, concurrency stop rule, and conditional FP8/SGLang triggers.

- [ ] Commit the pre-registration and Agent Log checkpoint before deployment with `docs: preregister Qwen pilot and freeze paired inputs`.

- [ ] Verify local software before touching Lambda:

```powershell
python -m pytest miner/tests/ -q
python miner/generate.py --pilot --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-27b-bf16-nonthinking-pilot-v1 --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --dry-run
git diff --check
git status --short
```

Expected: all tests green; dry-run reports planned calls but creates nothing; only the founder-owned untracked `.codex/` remains unrelated.

- [ ] Build/start vLLM with the runbook and capture actual host, driver, CUDA, image, vLLM, model revision, load duration, GPU memory, and endpoint model identity. If any pinned value differs, stop and create a documented recipe version; do not silently continue.

- [ ] Run exactly one local synthetic smoke. This command takes no recipe, endpoint, experiment ID, or input path, makes no network request, and writes no artifact or experiment output:

```powershell
python miner/qwen_probe.py synthetic
```

- [ ] Open the SSH tunnel, refuse an existing tokenizer artifact before network, then run the exact tokenize-only measurement against the frozen pilot, frozen paired alternate source, and both committed recipes:

```powershell
if (Test-Path "docs/miner/2026-08-20-qwen-tokenizer-counts.json") { throw "artifact exists; do not overwrite" }
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
python miner/qwen_tokenizer_counts.py --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --nonthinking-recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --thinking-recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --engine-commit 6e448d0ea9bf3d88d898b65449ca6dc2aec170ac --output docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "tokenizer measurement failed; no smoke authorized" }
```

The creator checks that the output path is absent before its first network request,
writes no partial artifact on failure, and uses only `/version`, `/v1/models`, and
`/tokenize`. It never calls `/v1/chat/completions`.

- [ ] Commit exactly `docs/miner/2026-08-20-qwen-tokenizer-counts.json` in a separate artifact commit before any generation request. Re-read the committed bytes, verify both recipe-keyed maps and complete `(family,prompt_sha256)` coverage, apply `count + 65536 <= 131072` to every eligible identity under each map, and record the post-commit whole-file SHA-256 only in the development ledger and `docs/AGENTS_LOG.md`.

- [ ] Load those committed bytes and run the two family-longest recipes in order. Each invocation includes the frozen pilot, frozen paired alternate source, and committed tokenizer artifact, persists its selected hashes before calling, and makes exactly three calls in family order `spec`, `semantic`, `alternate`:

```powershell
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
python miner/qwen_probe.py longest --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-longest-nonthinking-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "non-thinking longest smoke stopped" }
python miner/qwen_probe.py longest --recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --experiment-id qwen38-longest-thinking-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "thinking longest smoke stopped" }
```

The two invocations make exactly six generation calls total. The tokenizer artifact
commit time must precede the first smoke `calls.jsonl` row timestamp; otherwise the
smoke is unauthorized.

- [ ] Hard stop if either arm corrupts long strings, mixes reasoning into JSON, lacks a normal finish reason, exceeds 131,072 input-plus-max-output tokens, OOMs, fails schema enforcement, or omits the mandatory identity/attempt ledger. Smoke is apparatus evidence only and cannot change prompt text, either recipe, `max_tokens=65536`, input eligibility, or the frozen predictions. Do not start the pilot by adapting any of them after seeing a failure; create and review a new recipe and prediction version.

- [ ] Codex records exact smoke commands/results in the ledger and Agent Log. No quality claim is made from smoke calls.

---

## Task 10: Paired Pilot, Patch Execution, Concurrency Ramp, and Final Recommendation

**Owner:** Codex Agent 2 orchestrates measured execution; Gemini reviews the report; Luna fixes only apparatus defects that do not use outcome feedback.
**Owns:** ignored experiment outputs, `docs/miner/2026-08-19-qwen-pilot-results.md`, `docs/AGENTS_LOG.md`

- [ ] Run the non-thinking arm with `--jobs 1`, preserving one run ID per invocation under the stable experiment ID:

```powershell
python miner/generate.py --pilot --family spec --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-27b-bf16-nonthinking-pilot-v1 --jobs 1
python miner/generate.py --pilot --family semantic --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-27b-bf16-nonthinking-pilot-v1 --jobs 1 --resume
python miner/generate.py --pilot --family alternate --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-27b-bf16-nonthinking-pilot-v1 --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --jobs 1 --resume
```

- [ ] Run the thinking arm with the same task order, frozen alternate specs, sample indices, and seeds:

```powershell
python miner/generate.py --pilot --family spec --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --experiment-id qwen38-27b-bf16-thinking-pilot-v1 --jobs 1
python miner/generate.py --pilot --family semantic --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --experiment-id qwen38-27b-bf16-thinking-pilot-v1 --jobs 1 --resume
python miner/generate.py --pilot --family alternate --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --experiment-id qwen38-27b-bf16-thinking-pilot-v1 --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --jobs 1 --resume
```

- [ ] Before patch execution, verify every on-disk patch hash against its manifest and freeze each arm's manifest hash in the development ledger. Do not edit generated patches after any execution result exists.

- [ ] Execute each arm through the existing patch runner with explicit isolated paths:

```powershell
python miner/patchrun.py --pilot --candidates --manifest miner/out/inference/qwen38-27b-bf16-nonthinking-pilot-v1/patches/manifest.jsonl --results miner/out/inference/qwen38-27b-bf16-nonthinking-pilot-v1/patchruns.jsonl --jobs 4
python miner/patchrun.py --pilot --candidates --manifest miner/out/inference/qwen38-27b-bf16-thinking-pilot-v1/patches/manifest.jsonl --results miner/out/inference/qwen38-27b-bf16-thinking-pilot-v1/patchruns.jsonl --jobs 4
```

- [ ] Produce each arm's generation/execution summary, then the paired comparison. Report families separately and state every numerator/denominator inline. Do not pool `killed` with `killed:regression`, and exclude apparatus/error from content-quality denominators.

- [ ] Select the mode with the approved quality-first rule. If differences are not clearly and consistently resolvable on 30 capsules, select non-thinking for the concurrency phase and label quality `indistinguishable`.

- [ ] Run only the winning mode's fixed concurrency panel at 1, then 2, 4, and 8, stopping by the pre-registered rule:

```powershell
python miner/qwen_probe.py concurrency --recipe $env:BENCHME_QWEN_WINNER_RECIPE --experiment-id qwen38-27b-bf16-winner-concurrency-v1 --levels 1 2 4 8
```

- [ ] Choose the highest stable concurrency that improves aggregate usable outputs/hour without unacceptable p95. Do not infer cost by summing request durations.

- [ ] Write the final report with: question, exact methods, revisions/config hashes, hardware, prompt panel, quality by family, failures by owner, concurrency results, cold/warm cost, comparison to measured Claude generation where definitions align, risks/blind spots, conditional follow-up triggers, and the deploy/do-not-deploy recommendation.

- [ ] Have Gemini independently review the report against raw ledgers/manifests/patchruns. Correct only arithmetic, linkage, or documentation errors append-only; never rerun model outputs because a result is inconvenient.

- [ ] Final verification:

```powershell
python -m pytest miner/tests/ -q
git diff --check
git status --short
git log --oneline --decorate -12
```

- [ ] Codex adds the final Agent Log entry and commits the measured report. Then stop and ask the founder whether to push, open a PR, merge, retain the branch, or discard it. No remote git action is implicit.

---

## Conditional Follow-Up Gates

These are not silently folded into this implementation:

- FP8 is tested only if BF16 cannot meet context/KV or throughput requirements. It receives a new recipe file, experiment ID, prediction addendum, and smoke gate.
- SGLang is tested only if pinned vLLM cannot reliably serve Qwen3.8 structured thinking/non-thinking output. It receives the same observability contract and a new engine recipe.
- MTP/speculative decoding is tested only after the BF16 baseline is selected. Acceptance counters and correctness must be measured; loading a draft head is not evidence it was used.
- Prompt changes occur only after repeated measured interpretation failures. Any changed prompt creates a new panel version and prompt hashes.
- Holdout or census generation is a separate founder gate after the deployable recipe is frozen. Neither dataset may repair or tune this pilot.

## Final Plan Self-Review Checklist

- [ ] Every approved spec section maps to at least one task/test.
- [ ] No placeholder implementation, secret, IP, or private key path appears in tracked artifacts.
- [ ] Type names and field names are consistent across result, attempt, manifest, and report contracts.
- [ ] Legacy Claude defaults and output paths are explicitly regression-tested.
- [ ] Prompt bytes and information boundaries are explicitly regression-tested.
- [ ] Experiment outputs and patch-run results cannot collide across arms.
- [ ] Retries, truncation, invalid content, apparatus, and error have one named owner each.
- [ ] Controller-only writes are proven under concurrency.
- [ ] Run-level cost does not double-count overlapping latency.
- [ ] Predictions and paired inputs are committed before paid pilot calls.
- [ ] The plan contains a hard stop before pilot if the longest payload, schema, reasoning separation, or provenance gate fails.
- [ ] Founder retains all push/PR/merge decisions.
