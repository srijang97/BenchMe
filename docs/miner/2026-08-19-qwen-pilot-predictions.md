# Qwen pilot pre-registration and predictions

**Artifact version:** `2026-08-19.v5`
**Pre-call status:** frozen documentation; commit gate remains with Codex Agent 2
**Live status:** v4 nonthinking smoke PASS; v4 thinking recipe REJECT at first spec; no pilot/concurrency call yet.
**Task 7 deep-review repair amendment (2026-08-21):** The initial Task 7
implementation was rejected by independent review and is being repaired before
any live gate. The repaired contract requires retained atomic reservations and
probe-only output roots before provider construction; per-transport-attempt
callback persistence before retry/backoff; strict rehash/revalidation of the
diagnostic, selection, approved Task 3 recipe entries, and Task 6 tokenizer
maps; one complete schema-conforming JSON value with prose/fence/multiple-value
outputs rejected; and quality flags based on generated diffs, no-change, gutters,
syntax, and drift. No predictions, denominator, recipe, prompt, seed, or
historical artifact is changed by this repair; no live call has occurred.
**Task 7 second-review amendment (2026-08-21):** The independent Sol re-review
of the first repair returned `REQUEST CHANGES` on six findings covering the
canonical attempt ledger, complete pre-call Markdown/artifact reservations,
successful-attempt callback exceptions, mandatory paired selection, complete
telemetry/cost and rejection-only rendering, and the valid empty alternate
`approach`. The separate repair commit is controller-verified, but no
post-repair independent approval is claimed and the live gate remains closed.
**Task 7 Fable SALVAGE amendment (2026-08-21):** The repair replaces sidecar
reservation claims with one retained transaction root per invocation, created
by one atomic exclusive directory creation before provider construction. The
paired smoke owns one root with `thinking/` and `nonthinking/` subdirectories;
panel, calls, raw, comparison JSON/Markdown, selection, and terminal status
artifacts remain inside their root. A root without `status.json` is retained as
an auditable failed invocation and cannot be reused. Qwen callback persistence
is phase-separated from transport classification, and diagnostic quality and
recommendation are recomputed from decoded content-addressed raw artifacts and
fresh contexts rebuilt from the allowlisted committed capsule, validated-ledger,
and alternate sources. Selection is a separate transaction root with its own
explicit ID and terminal status; completed diagnostic roots are immutable.
This amendment changes no frozen prediction, denominator, recipe, prompt, seed,
or historical artifact; the fourth Sol review returned `REQUEST CHANGES`, so
fresh approval and the whole-branch review remain pending, and no live work is
authorized.
**Task 7 implementation amendment (2026-08-21):** the retired six-call smoke is not
being resumed or repaired. The reviewed calibration surface is a new, uncalled
sequence: one corrected-serving tripwire, exactly 12 serial diagnostic calls
(four v2 thinking profiles by the three lower-median family prompts), explicit
selection of one structurally eligible profile, then exactly 18 serial paired
calls (nine thinking and nine fresh nonthinking controls). The panel is selected
from the frozen pilot and paired alternate inputs with the existing UTF-8 byte,
prompt-hash, and canonical tie ordering; duplicate prompt hashes collapse before
selection. These calls are calibration/reliability evidence only and cannot enter
the 30-capsule pilot denominator. `thinking_token_budget` remains absent, jobs
remain 1, and no live endpoint, tokenizer, Lambda, pilot, or concurrency call has
occurred in this implementation task.
**Pre-call amendment (2026-08-20) (v3 amendment, retained as history):** qwen38-longest-nonthinking-v2 was consumed by one persisted apparatus row with `inference_reason=http_404` and zero model tokens/output. qwen38-longest-thinking-v2 was never started and is retired unused. Both modes advance together to v3; there are no asymmetric IDs. The root cause was local transport routing: the configured base URL `/v1` was passed as a full endpoint, producing `POST /v1` instead of `/v1/chat/completions`. The serving envelope changed only for authorized transport-endpoint derivation and endpoint-evidence persistence in commits `40d2098` and `4006ce7`; prompts, response schemas, sampling, seeds, recipes, eligibility, and tokenizer artifact/counts remain unchanged. No prompt, recipe, eligibility, token budget, tokenizer artifact/count, schema, sampling, seed, model identity, or falsifiable prediction changed. At v3 issuance it remained pre-call; later v3 smoke evidence is recorded only as immutable apparatus history below, and no v4 request is claimed.
**Pre-call amendment (2026-08-20, v4):** Commit `f6b9da2` makes successful `failure=null` remain `null` in persisted rows and summaries instead of `unknown`. Commit `3502514` records the truthful probe kind/directory: the v3 immutable metadata defect left the longest run's `run.json` saying `probe="concurrency"`, and the v3 recovery `probe.json` resides under the misleading `concurrency-`-prefixed directory despite being a longest run; run kind is recoverable from `probe.json` `selected_families`/`selected_payload_sha256` and per-family calls; no retroactive edit was made. Starting with v4, longest `run.json` says `longest` and its probe directory prefix is `longest-`; concurrency remains `concurrency`. No prompt, recipe, eligibility, token budget, tokenizer artifact/count, schema, sampling, seed, model identity, or falsifiable prediction changed.
**Pre-call amendment (2026-08-20, v5):** `qwen38-longest-nonthinking-v4` consumed 3/3 calls; all were HTTP 200, `finish=stop`, schema-valid, and `failure=null`, so the smoke is qualified. `qwen38-longest-thinking-v4` consumed only its first `spec` call: HTTP 200, `finish=stop`, empty final content, 2165 reasoning chars; persisted `outcome=invalid`, `failure=invalid`, validation/inference reason=unparseable; semantic and alternate calls were not sent. This is a recipe-level structured-thinking serving/format failure under pinned vLLM `0.27.1` + reasoning parser + `json_schema`, not apparatus and not a Qwen-model-wide verdict. No thinking v5 exists. Fable selected nonthinking and closes smoke. `qwen38-27b-bf16-nonthinking-pilot-v1` remains active/authorized only after the reviewed runbook; `qwen38-27b-bf16-thinking-pilot-v1` is retired unused. Nonthinking predictions 1-3 remain scoreable; predictions 4-5 and all thinking-arm measures are unscoreable-by-gate, not false. Nonthinking smoke outputs remain quality-excluded apparatus evidence; the thinking row's quality/usable denominator is excluded while reliability/latency evidence is retained. No prediction wording, prompt, recipe, eligibility, token budget, tokenizer artifact/count, schema, sampling, seed, or model identity changed.
**Pre-call amendment (2026-08-20, v5 baseline repair):** The CODE BASELINE is `6b85cadbed46d2258d771ce7a0aa7a6d19ecd933`, including the persisted-record-wins Qwen `--resume` safety repair in `miner/generate.py`, covered by `miner/tests/test_generate.py`. Every persisted logical record is final regardless of status; ordinary resume fills only missing logical units. Malformed persisted records fail closed before run creation or provider calls. Retrying an `apparatus` or `error` record requires a separately authorized recovery decision. This changes no prompts, recipes, schemas, model configuration, sampling, or preregistered predictions.

This pre-registration applies only to the committed 30-capsule pilot. The held-out
and census selections are not calibration inputs. The paired alternate arm uses the
same frozen source file for both Qwen modes; it does not use a Qwen-generated
specification.

## Frozen identities and hashes

The table records both the historical freeze checkout and the active v5 code
baseline:

| item | frozen value |
|---|---|
| branch | `codex/qwen-inference-pipeline` |
| repository commit | `43ef24dd63846b72eb7064db6064d91f2db3b135` |
| CODE BASELINE | `6b85cadbed46d2258d771ce7a0aa7a6d19ecd933` |
| model repository | `Qwen/Qwen3.8-27B` |
| model revision | `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0` |
| precision / quantization | BF16 / `null` |
| inference engine | vLLM `0.27.1`, source commit `6e448d0ea9bf3d88d898b65449ca6dc2aec170ac` |
| expected image identity | `benchme/vllm-gh200:0.27.1-6e448d0` |
| expected context window | `131072` model tokens |
| maximum output | `65536` tokens |
| Lambda price assumption | `2.29` USD/hour |

The CODE BASELINE is not a self-referential final checkout: later
preregistration/evidence-only commits do not alter execution code, and actual run
metadata records the full execution checkout.

The CODE BASELINE includes failure-null persistence in `f6b9da2`, truthful probe
kind/directory in `3502514`, and the persisted-record-wins Qwen `--resume` safety
repair in `6b85cad`, implemented in `miner/generate.py` and covered by
`miner/tests/test_generate.py`.

The observed startup configuration establishes the frozen model revision and BF16
precision. The live host evidence records an NVIDIA GH200 480GB, driver
`580.105.08`, CUDA `12.8`, and repo digest
`benchme/vllm-gh200@sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`.
Live vLLM started; `/version` and `/v1/models` establish vLLM `0.27.1`, served
alias `benchme-qwen3.8-27b-bf16`, root repository `Qwen/Qwen3.8-27B`, and maximum
model length `131072`; identity/tokenizer calls produced no model output. The later
v3 smoke outputs are recorded in the retired v3 history below.

### Active pilot and reserved concurrency IDs

```text
qwen38-27b-bf16-nonthinking-pilot-v1
qwen38-27b-bf16-winner-concurrency-v1
```

`qwen38-27b-bf16-nonthinking-pilot-v1` remains active/authorized only after the
reviewed runbook. `qwen38-27b-bf16-winner-concurrency-v1` remains reserved for the
winning mode’s fixed concurrency probe until after the authorized nonthinking pilot
and review. The
thinking pilot is retired unused. No v5 smoke ID exists; the v2, v3, and v4 smoke IDs
are retired/consumed immutable history, not active or reserved IDs.

### Retired smoke IDs and immutable history

`qwen38-longest-nonthinking-v2` is retired after one persisted apparatus row with
`inference_reason=http_404`, zero model tokens/output, and no successful Qwen output.
`qwen38-longest-thinking-v2` was never started and is retired unused. These v2 IDs
are immutable history, not active or reserved IDs, and must not be reused.

`qwen38-longest-nonthinking-v3` consumed exactly three transport-clean `HTTP200`,
`finish=stop`, schema-valid smoke outputs, but persisted `failure="unknown"` instead
of correct `null` because of a probe evidence-normalization defect. The v3 paired
matrix consumed 3 of 6 pre-registered calls in nonthinking; thinking made 0. These
v3 smoke rows remain immutable and are excluded from any quality decision because
smoke is apparatus-only evidence. `qwen38-longest-thinking-v3` was never started and is retired
unused. Both modes advance together to v4; no asymmetric IDs. These v3 IDs are
immutable history, not active or reserved IDs, and must not be reused.

`qwen38-longest-nonthinking-v4` consumed 3/3 calls; all were HTTP 200, `finish=stop`,
schema-valid, and `failure=null`, so the smoke is qualified. `qwen38-longest-thinking-v4`
consumed only its first `spec` call: HTTP 200, `finish=stop`, empty final content, 2165
reasoning chars; persisted `outcome=invalid`, `failure=invalid`, validation/inference
reason=unparseable; semantic and alternate calls
were not sent. This is a recipe-level structured-thinking serving/format failure under
pinned vLLM `0.27.1` + reasoning parser + `json_schema`, not apparatus and not a
Qwen-model-wide verdict. Both v4 smoke IDs are retired/consumed immutable history; no
v5 smoke ID exists. `qwen38-27b-bf16-thinking-pilot-v1` is retired unused.

### Exact file and schema hashes

Recipe hashes are the canonical hashes returned by `miner/inference.py` after strict
recipe loading; raw file hashes are SHA-256 digests of the committed blob bytes with
LF endings, so `core.autocrlf` cannot create ambiguity.

| artifact | exact hash |
|---|---|
| non-thinking recipe canonical | `5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80` |
| non-thinking recipe raw bytes | `e1b54669daba80c2926301f74baa5ceb33712fd55b6564776c9c4b455d0a425a` |
| thinking recipe canonical | `c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff` |
| thinking recipe raw bytes | `8f46e1b8b03dbdd45047fe3f1acd2f2c47fe9aebe992d4e4383b239e3ce89cca` |
| `spec` response schema canonical | `4fc70f1342165ea3dea56f1ba64a71c24237a8ae2a0a6c32d9084d85d9657864` |
| `mutant` response schema canonical | `020c823e258aa4f879eb36405a4eb06ed9bf4118bf62189f5f43e13212dbc7af` |
| `alternate` response schema canonical | `c817634d26a51558e00a53d80ed1a18ac1150aa814cb56b26d39a7e0063bb2c1` |
| all three schemas canonical bundle | `5acd0f28a5df632aca1f5d04555b33f9da8e168684a06fbbb333928776bb6d8b` |
| prompt builders, `miner/prompts.py`, raw bytes | `0d137750e6b8476c2596509b883d146d54966949eab02cd6a2ad9f2d337050b0` |
| serving envelope, `miner/qwen.py`, raw bytes | `1cb64be1a34bd2e3ae07d9d9650dbc68566754e71d03dce0bcac7505021415d3` |
| schema adapter, `miner/validate_response.py`, raw bytes | `af62e33592ce02d49ecdfc9fed377760780aeb05467a4a20b939844ae405c569` |
| prompt-panel source, `docs/miner/2026-08-15-pilot-capsules.json`, raw bytes | `2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e` |
| frozen alternate source, exact JSON bytes | `b0e393c19133f68b8420cf9e1b27c92cc9081d0a653efb18f5edbcbb07bb7cf6` |

The frozen alternate artifact is `docs/miner/2026-08-19-qwen-paired-alternate-specs.json`.
Its source rows are in the exact order of the pilot file, with full SHA values,
exact source `spec` values (including `null`), source-record hashes, eligibility,
and auditable source-model provenance. The artifact contains no reference diff,
oracle patch, test name, source code, or hidden solution data.

### Tokenizer-count artifact contract

The pre-generation tokenizer evidence path is exactly
`docs/miner/2026-08-20-qwen-tokenizer-counts.json`. It is an exclusive-create,
never-overwritten, separately committed source artifact with this exact key set
and no additional fields:

```text
{
  schema_version: 1,
  created_utc: ISO-8601 UTC with a Z suffix,
  endpoint_identity: {
    model_repository, model_revision, served_model_alias,
    vllm_version, vllm_commit
  },
  tokenizer: {repository, revision, sha256},
  maps: {
    nonthinking: {
      recipe_canonical_sha256,
      chat_template: {enable_thinking: false, add_generation_prompt: true},
      eligible_prompt_identities: [{family, prompt_sha256}, ...],
      counts: {prompt_sha256: non-negative integer, ...}
    },
    thinking: {
      recipe_canonical_sha256,
      chat_template: {enable_thinking: true, add_generation_prompt: true},
      eligible_prompt_identities: [{family, prompt_sha256}, ...],
      counts: {prompt_sha256: non-negative integer, ...}
    }
  }
}
```

The two maps are selected only by these exact canonical recipe hashes:

| map | `recipe_canonical_sha256` |
|---|---|
| `nonthinking` | `5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80` |
| `thinking` | `c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff` |

The embedded `tokenizer.sha256` is SHA-256 of canonical sorted, compact UTF-8
JSON containing exactly these eleven keys and no others:

```text
model_repository = "Qwen/Qwen3.8-27B"
model_revision = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
served_model_alias = "benchme-qwen3.8-27b-bf16"
engine_name = "vLLM"
engine_version = "0.27.1"
engine_commit = "6e448d0ea9bf3d88d898b65449ca6dc2aec170ac"
tokenize_endpoint = "/tokenize"
recipe_canonical_sha256_nonthinking = "5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80"
recipe_canonical_sha256_thinking = "c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff"
add_special_tokens = false
chat_template_applied = true
```

Each map contains the same complete array of unique `(family,prompt_sha256)`
identities derived only from the frozen pilot and paired alternate source. The
array is sorted by family order `spec`, `semantic`, `alternate`, then by lowercase
prompt hash. Its `counts` object has exactly one entry per distinct represented
prompt hash, sorted by hash. A prompt hash present in more than one family remains
separate family/hash coverage and must have the same measured count.

The artifact contains no endpoint host, URL, secret, prompt text, token strings,
or whole-file hash. After committing exactly this path, the controller re-reads
the committed bytes and records their whole-file SHA-256 only in
`docs/miner/qwen-development-ledger.md` and `docs/AGENTS_LOG.md`. The artifact
commit time must precede the first smoke `calls.jsonl` row timestamp.
Otherwise the smoke is unauthorized.

### Prompt-panel derivation

The exact prompt panel is defined as the canonical UTF-8 bytes produced by
`qwen_probe._canonical_bytes({"schema_version": 1, "panel": records})`, where
`records` are the 27 fixed-panel records from `build_fixed_panel`, each containing
only family, slot, repetition, capsule SHA, prompt SHA, UTF-8 byte length,
sample index, source label, and provenance. The observed deterministic derivation
at this checkout is:

| family | possible payloads | fixed-panel records |
|---|---:|---:|
| specification | 30 | 9 |
| semantic mutant | 120 | 9 |
| alternate | 36 | 9 |
| total | 186 | 27 |

The fixed-panel canonical SHA-256 is
`d5601f209d5b6a08c8e7086749dec2971b290d4fe559d1cf63644b5bdd266aaa`.
The largest visible prompt is 139,686 UTF-8 bytes. This byte length is not a
token count; the real tokenizer-count artifact and the input-plus-output gate are
still required before any live pilot call.

The plan’s earlier starting-fact value of 171 possible payloads is retained as
historical plan text, but is not used as a current count: the current source has
18 loader-eligible, single-code-path alternate rows, each with two positions,
for 36 alternate payloads. No row was removed to force agreement with the older
count.

## Sampling, thinking modes, and seeds

| setting | non-thinking | thinking |
|---|---:|---:|
| temperature | `0.7` | `1.0` |
| top-p | `0.80` | `0.95` |
| top-k | `20` | `20` |
| min-p | `0.0` | `0.0` |
| presence penalty | `1.5` | `0.0` |
| repetition penalty | `1.0` | `1.0` |
| enable thinking | `false` | `true` |
| reasoning effort | `null` | `xhigh` |
| maximum output | `65536` | `65536` |
| structured output | `json_schema` | `json_schema` |

The request seed is identical across paired modes for the same visible prompt and
sample index:

```text
seed_material = "benchme-qwen-pilot-v1\0" + prompt_sha256 + "\0" + decimal_sample_index
seed = big_endian_uint32(SHA256(UTF8(seed_material))[0:4]) & 0x7fffffff
```

Sample indices are specification `1`, semantic angle positions `1..4`, and
alternate positions `1..2`. A retry keeps the logical request and seed but gets a
new attempt row; it is not a new sample.

## Hard gates before the first pilot call

The selected BF16 recipe must pass the single optionless local synthetic smoke and its three-call family-longest smoke before any pilot quality call. The nonthinking recipe passed both; the thinking recipe was rejected at its first `spec` call and its pilot is retired unused. Before a
provider is constructed, the committed tokenizer artifact must cover every unique
eligible `(family,prompt_sha256)` identity under both recipe maps, and every
measured tokenizer count plus `65536` must be less than or equal to `131072`. A
missing count or identity is a failure, not permission to estimate.

Stop before the pilot if the selected arm corrupts long strings, mixes reasoning into the
JSON body, lacks a normal `stop` finish reason, exceeds the context budget, OOMs,
fails schema enforcement, or omits the identity/attempt ledger. Do not lower
`max_tokens`, rewrite prompts, change either recipe, alter eligibility, or revise
these predictions after any tokenizer, smoke, or generation outcome; create a new
reviewed recipe and prediction version. The thinking arm already met this stop condition at smoke and is retired.

Smoke calls produce apparatus evidence only. They cannot support a quality claim.
Each recipe invocation makes exactly three calls in family order `spec`, `semantic`, `alternate`. The closed smoke consumed three nonthinking calls and one thinking `spec` call; no further smoke call is pre-registered.

## Scoring status after smoke

Nonthinking predictions 1-3 remain scoreable. Predictions 4-5 and all thinking-arm
measures are unscoreable-by-gate, not false. Nonthinking smoke outputs remain
quality-excluded apparatus evidence. The thinking row's quality/usable denominator is
excluded; its reliability/latency record is retained.

Prediction 2's pre-registered denominator of 60 assumed both arms. With the thinking arm retired, only 30 specification outputs exist. Report the nonthinking numerator over 30 and state explicitly that the paired 60-denominator form is unscoreable-by-gate; do not rescale the pre-registered wording.

Retained as history. With the thinking arm retired at smoke, step 1 already rejected it; no paired comparison will be run, and the concurrency phase proceeds with nonthinking.

## Falsifiable pre-call predictions

These predictions are written before live Qwen output. Each has a named unit and
denominator; a failed smoke gate prevents the corresponding quality prediction from
being scored rather than converting the gate failure into a model result.

1. **Structured content invalidity:** after excluding transport `error` and harness
   `apparatus`, each arm will have fewer than 15% `invalid` model-content outcomes
   in each family: `invalid / (invalid + schema-valid completed responses) < 15%`.
   A family’s exact numerator and denominator are reported even when the prediction
   is false.
2. **Specification leakage:** at least one of the 60 paired specification outputs
   will be rejected by the existing leakage lint: `leaked specifications / 60 >=
   1/60`. A leak is never treated as an eligible alternate input.
3. **Alternate round-trip:** at least 30 of the 36 callable alternate requests in
   each arm will reach a schema-valid, syntactically valid full-file response:
   `schema-valid-and-syntax-valid / 36 >= 30/36`. Apparatus and transport errors
   remain outside that content numerator but are retained in reliability counts.
4. **Thinking overhead:** among requests with non-null measured reasoning tokens,
   the thinking arm will have a higher median reasoning-token count than the
   non-thinking arm; its paired median client latency will also be higher. Missing
   telemetry remains `null` and is not imputed.
5. **Paired quality resolution:** no substantive family will show a stable,
   clearly resolvable quality advantage for thinking at this 30-capsule scale. If
   false, the exact family and measure that falsify it are named; no composite score
   is constructed.
6. **Concurrency:** after the quality decision, concurrency 2 will remain stable
   under the fixed-panel probe. Levels 4 and 8 are exploratory pre-registered
   levels and may stop earlier under the rule below; this prediction is not a
   commitment to use 2 in production.

## Family measures and denominators

Transport attempts and logical requests are reported separately. Retries are
attempt evidence, not extra logical requests. `error`, `apparatus`, and model
content `invalid` are excluded from usable-content rates but remain in reliability,
latency, and cost tables.

### Specification: 30 logical requests per arm

- normal transport completion: `responses with finish_reason=stop / 30`;
- schema-valid format: `schema-valid / (schema-valid + invalid)` after excluding
  `error` and `apparatus`;
- usable specification: `nonempty AND unclear=false AND leaked=false / 30`;
- unclear rate: `unclear=true / schema-valid specification responses`;
- leakage rate: `leaked=true / nonempty, schema-valid, non-unclear specifications`.

The source freeze’s five null/failed rows and five leak-flagged rows remain visible
in the paired alternate source; they are not silently replaced by Qwen outputs.

### Semantic mutant: 120 logical requests per arm

There are four fixed angles for each of 30 pilot capsules. Report:

- schema-valid mutant: `schema-valid / (schema-valid + invalid)`;
- splice success: `splice-success / schema-valid`;
- syntax success: `syntax-valid / splice-success`;
- drift success: `drift-pass / syntax-valid`;
- execution outcomes: each exact patch-run status with its own numerator over
  `patches handed to the patch runner`; do not pool `killed` with
  `killed:regression`;
- no patch is an execution denominator when it is `error`, `apparatus`, or
  `not_minable`.

### Alternate: 36 callable logical requests per arm

Only the 18 frozen rows that are loader-eligible and have exactly one code path are
callable, with two alternate positions each. Thus the pre-call logical denominator
is `18 * 2 = 36`; all other rows schedule zero alternate calls. Report:

- schema-valid alternate: `schema-valid / (schema-valid + invalid)`;
- syntax-valid full file: `syntax-valid / schema-valid`;
- divergence and correctness: exact existing downstream gate outcomes over the
  patches that reached that gate;
- execution outcomes: exact status numerator over executed alternate patches,
  keeping `error`, `apparatus`, and missing outcomes separate.

The alternate callable denominator is not 30, not 20, and not the number of
successful Qwen outputs. It is fixed by the frozen input eligibility and the
two-position call contract.

## Indistinguishability wording

“Indistinguishable” means that the paired result does not support a stable quality
ordering at the resolution of this panel: fewer than 3 capsule-level differences out
of 30 for specification or semantic measures, or fewer than 2 eligible capsule
differences out of 18 for alternate measures, and no hard-gate or information-boundary
violation separates the arms. For latency, cost, and throughput, the report must
show the paired distributions and label an ordering indistinguishable when the
observed uncertainty overlaps and no pre-registered stop or reliability rule gives
one arm a clear operational advantage. Indistinguishable is a result, not a tie to
be padded with synthetic observations.

## Deterministic quality-first winner rule

1. Reject an arm for information-boundary violation, code round-trip corruption,
   unstable serving, unexplained failure, failed schema/context smoke, or missing
   mandatory identity/attempt evidence.
2. Compare specification, semantic, and alternate measures separately, with every
   numerator and denominator shown. Do not pool families and do not create a
   weighted composite.
3. Prefer a mode only when it is meaningfully better on downstream quality and does
   not have a meaningfully worse quality failure in another family. A consistent
   family-specific quality advantage beats speed.
4. If quality is indistinguishable under the wording above, select non-thinking for
   the concurrency phase because it is the lower-cost, lower-latency baseline.
5. Use cost per usable generation, aggregate usable outputs/hour, then p95 tail
   latency only as tie-breakers after quality. Cost is calculated from measured run
   wall time, never by summing overlapping request durations.

The chosen result is a measured recipe case study, not a general ranking of Qwen or
Claude.

## Concurrency stop rule

Run only the selected mode at levels `1, 2, 4, 8` on the immutable 27-record panel
(three repetitions of shortest, lower-median, and longest payloads for each family).
Stop at the first level with OOM, server restart/instability, schema corruption,
unexplained error, or p95 latency above `3 *` the level-1 p95. Also stop when a
higher level fails to improve aggregate usable outputs/hour without an acceptable
tail; the highest stable improving level is the only candidate for later production
`--jobs`. The probe itself writes no patches or production manifests.

## Conditional follow-up triggers

- **FP8:** test only if BF16 cannot meet the 131,072-token context/KV requirement or
  the throughput requirement. Use a new recipe, experiment ID, prediction addendum,
  and smoke gate.
- **SGLang:** test only if pinned vLLM cannot reliably serve the Qwen3.8 structured
  thinking/non-thinking recipe or its measured performance is inadequate. Use a new
  engine recipe and the same evidence contract.
- **MTP/speculative decoding:** test only after the BF16 baseline is selected, with
  acceptance counters and correctness measurements. Loading a draft head is not
  evidence of use.
- **Prompt change:** require repeated measured interpretation failures attributable
  to wording. Any prompt change creates a new panel version and new prompt hashes.
- **Unconstrained output:** do not run unless structured decoding itself misbehaves;
  formatting comparisons must remain labelled as recipe comparisons.
- **Holdout/census:** remains a separate founder gate after a deployable recipe is
  frozen and cannot repair or tune this pilot.

## Task 7 SALVAGE_FINAL controller status — 2026-08-21

Fable's `SALVAGE_FINAL` ruling is implemented and locally verified. The Task 7
diagnostic and paired APIs derive their panels and quality contexts only from
the committed capsule, validated-ledger, alternate, recipe-set, and tokenizer
evidence paths. The CLI requires the validated-ledger path for those stages;
caller-supplied payloads or contexts are not accepted. This changes no
prediction, denominator, recipe, prompt, seed, or live-pilot authorization.

The exact bound remains one tripwire call, twelve serial diagnostic calls, and
eighteen serial paired calls with `jobs=1` and alternating arm order. Transaction
roots and stage manifests are probe-only, retained on failure, and contain no
production specs, patches, or manifests. No live model, tokenizer, endpoint,
Lambda, SSH, container, pilot, or concurrency work occurred. A fresh Sol
approval and whole-branch review remain pending. Any new Critical or Important
integrity finding in the next Sol review is an automatic single-ledger
`REDESIGN` trigger; no further salvage round is authorized.
