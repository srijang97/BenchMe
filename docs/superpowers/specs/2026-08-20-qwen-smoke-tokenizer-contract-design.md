# Qwen smoke and tokenizer-count contract design

**Date:** 2026-08-20
**Branch:** `codex/qwen-inference-pipeline`
**Base inspected:** `14d8e5c`
**Status:** approved design contract
**Approving authority:** Fable Council, acting under approval delegated by the founder.
**Scope:** tokenizer measurement, context-budget gating, synthetic smoke, and the six-call live longest smoke matrix.

## Context and problem

The existing Qwen pre-registration freezes a 30-capsule pilot, two BF16 recipes,
the prompt builders, the paired alternate source, a 131,072-token model context,
and `max_tokens=65536`. It derives 186 logical prompt payloads: 30 `spec`, 120
`semantic`, and 36 `alternate`. The current probe has deterministic panel selection
and append-only evidence, but its tokenizer loader and longest probe do not yet
express the approved live contract. In particular, the stopped-agent RED diff
assumes a different artifact shape and does not provide the exact per-family,
per-recipe evidence required before generation.

This design supplies one fail-closed measurement artifact and a narrow controller
boundary. Tokenization is measured against the running vLLM server using the exact
chat-template settings of both committed recipes. The artifact is then committed,
loaded from committed bytes, and used to gate every eligible prompt before any
generation call. Synthetic validation remains entirely local. The live longest
smoke is exactly six generation calls: three family-longest prompts in each of the
non-thinking and thinking recipes.

## Decisions

1. Fable Council is the approving authority for this contract because the founder
   delegated approval to it. The verdict supplied with this task is binding design
   approval; implementation must conform to it rather than reopen the choices.
2. Synthetic smoke is exactly one local invocation:
   `python miner/qwen_probe.py synthetic`. It takes no recipe, endpoint, experiment
   ID, or input path; it makes no network request and writes no artifact or
   experiment output.
3. Live longest smoke uses only the frozen pilot and frozen paired alternate source.
   For each family, select the longest eligible payload by descending
   `(utf8_byte_length, prompt_sha256)` after deterministic identity deduplication,
   then run those three prompts under each recipe. The matrix is therefore six
   calls, in recipe order non-thinking then thinking and family order `spec`,
   `semantic`, `alternate`.
4. Tokenizer measurement covers every eligible identity
   `(family, prompt_sha256)` under both recipes. Repeated sample prompts within a
   family are deduplicated by that identity after verifying identical UTF-8 prompt
   bytes. Cross-family identity collisions remain separate coverage identities and
   must return the same count when their exact prompt bytes and template mode are
   the same; a disagreement is a nondeterministic duplicate-tokenization failure.
5. The committed artifact path is exactly
   `docs/miner/2026-08-20-qwen-tokenizer-counts.json`. It is tracked preregistration
   evidence, not ignored runtime output. It is written exclusively and never
   overwritten. A correction gets a reviewed `-v2` path and a new recipe/prediction
   version when the measured contract changes.
6. Measurement happens before freezing the artifact, freezing happens before
   generation, and the gate is evaluated from the committed artifact bytes. No
   outcome, smoke result, or generation result can change the eligible panel,
   recipes, prompt text, output limit, or artifact schema.
7. The instance stays available for the bounded measurement and smoke sequence. If
   the artifact has not been committed within 72 hours of the live controller's
   server-ready checkpoint, the controller stops the instance and records the
   stop without attempting generation.

## Boundaries and non-goals

In scope are the focused tokenizer artifact CLI, strict artifact loader, prompt
identity derivation, all-prompt context gating, synthetic smoke, the six-call
longest smoke, and their tests and runbook commands.

Out of scope are model or prompt tuning, changes to either recipe, lowering
`max_tokens`, dropping an over-budget prompt, live pilot generation, concurrency
ramping, patch execution, quality scoring, a new endpoint, a public service, and
any modification to the frozen pilot or paired alternate inputs. The artifact
creator never calls `/v1/chat/completions`; it is a tokenize-only controller.

This documentation task itself owns only this design file and the paired plan
file. It does not edit the dirty development ledger, dirty partial RED tests,
`.codex/`, source code, recipes, frozen inputs, `docs/AGENTS_LOG.md`, or any
existing plan/spec. Later implementation and controller work has separate
ownership boundaries.

## Components and interfaces

### Frozen input derivation

`miner/qwen_tokenizer_counts.py` owns a focused, reusable derivation boundary. It
uses the existing authoritative loaders and prompt builders rather than copying
prompt text:

```python
def derive_eligible_payloads(
    capsules_path: Path,
    alternate_specs_path: Path,
) -> tuple:
    raise NotImplementedError

def unique_prompt_identities(
    payloads: Iterable[qwen_probe.PromptPayload],
) -> tuple:
    raise NotImplementedError
```

`derive_eligible_payloads` accepts only the exact committed pilot path
`docs/miner/2026-08-15-pilot-capsules.json` and the exact committed paired source
`docs/miner/2026-08-19-qwen-paired-alternate-specs.json`. It must reject the
holdout, census, an alternate source with a different resolved path, a missing
source, a non-30-capsule pilot, or an ineligible frozen alternate row. It returns
the current 186 logical payloads with the exact prompt bytes produced by the
existing context preparation and prompt builders.

`PromptIdentity` is an immutable record containing only `family` and
`prompt_sha256` for artifact coverage. During derivation, the full payload remains
available for the request body and the deterministic representative tie-break.
The identity hash is SHA-256 of `prompt.encode("utf-8")`.

### Tokenizer artifact creator

The focused module exposes this testable boundary:

```python
def create_artifact(
    *,
    payloads: Iterable[qwen_probe.PromptPayload],
    nonthinking_recipe: inference.InferenceRecipe,
    thinking_recipe: inference.InferenceRecipe,
    base_url: str,
    engine_commit: str,
    output_path: Path,
    clock: Callable[[], datetime],
    opener: Callable[[Any], Any],
) -> bytes:
    raise NotImplementedError
```

The function returns the exact bytes that it writes or would write. It performs
all validation and network requests in memory, then opens `output_path` with
exclusive creation only after the complete artifact has been serialized. `clock`
and `opener` are mandatory injection points in tests; the CLI supplies UTC time
and `urllib.request.urlopen`.

The creator verifies that both recipes are the two committed Qwen recipes, have
the same model repository, revision, served alias, engine name, and engine
version, and have distinct exact canonical recipe hashes. It requires engine
commit `6e448d0ea9bf3d88d898b65449ca6dc2aec170ac` as the pinned vLLM source
identity. The endpoint host is read from `BENCHME_QWEN_BASE_URL` by the CLI and is
never persisted in the artifact.

### Exact artifact loader

`miner/qwen_probe.py` owns the smoke-side loader and gate:

```python
def load_tokenizer_counts(
    artifact_path: Path,
    *,
    recipe: inference.InferenceRecipe,
    payloads: Iterable[PromptPayload],
) -> Callable[[str], int]:
    raise NotImplementedError

def enforce_all_context_budgets(
    payloads: Iterable[PromptPayload],
    *,
    tokenizer: Callable[[str], int],
    max_output_tokens: int = 65_536,
    server_max_model_length: int = 131_072,
) -> dict[str, int]:
    raise NotImplementedError
```

The loader selects exactly one map by the loaded recipe's canonical hash. It
rejects an absent hash, a hash present in both maps, a map with the wrong exact
chat-template settings, a missing identity, a duplicate key, an unknown prompt
identity, or a count that is not a non-negative integer. The loader verifies the
artifact's `eligible_prompt_identities` against the supplied frozen payloads,
not only against the count-map keys. `enforce_all_context_budgets` runs over all
unique eligible identities before a provider is constructed or called. Equality
at `count + 65536 == 131072` passes; any larger value fails.

### Longest smoke controller

The existing `run_longest` interface is narrowed to the approved three-payload
family matrix while retaining controller-only writes:

```python
def longest_payloads_by_family(
    payloads: Iterable[PromptPayload | Mapping[str, Any]],
) -> tuple:
    raise NotImplementedError

def run_longest(
    payloads: Iterable[PromptPayload | Mapping[str, Any]],
    *,
    provider: Any,
    tokenizer: Any,
    max_model_length: int = 131_072,
    max_output_tokens: int = 65_536,
    experiment_id: str = "qwen-longest",
    output_root: Path | str | None = None,
    clock: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    raise NotImplementedError
```

`longest_payloads_by_family` first deduplicates eligible payload identities,
then selects one maximum per family using exactly
`(utf8_byte_length, prompt_sha256)`, with the existing canonical payload tie-break
only after those two fields. `run_longest` gates the complete supplied eligible
set, persists the selected three hashes before the first provider call, invokes
exactly one request for each selected family, and appends every attempt row before
returning. The CLI invokes it once per recipe, so the live matrix is six calls.

## Artifact schema and deterministic serialization

The single artifact has this object shape. No host, URL, timestamp-derived hash,
prompt text, token strings, secret, or whole-file hash is added:

```json
{
  "schema_version": 1,
  "created_utc": "2026-08-20T00:00:00Z",
  "endpoint_identity": {
    "model_repository": "Qwen/Qwen3.8-27B",
    "model_revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
    "served_model_alias": "benchme-qwen3.8-27b-bf16",
    "vllm_version": "0.27.1",
    "vllm_commit": "6e448d0ea9bf3d88d898b65449ca6dc2aec170ac"
  },
  "tokenizer": {
    "repository": "Qwen/Qwen3.8-27B",
    "revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
    "sha256": "0000000000000000000000000000000000000000000000000000000000000000"
  },
  "maps": {
    "nonthinking": {
      "recipe_canonical_sha256": "5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80",
      "chat_template": {
        "enable_thinking": false,
        "add_generation_prompt": true
      },
      "eligible_prompt_identities": [
        {"family": "spec", "prompt_sha256": "0000000000000000000000000000000000000000000000000000000000000000"}
      ],
      "counts": {"0000000000000000000000000000000000000000000000000000000000000000": 123}
    },
    "thinking": {
      "recipe_canonical_sha256": "c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff",
      "chat_template": {
        "enable_thinking": true,
        "add_generation_prompt": true
      },
      "eligible_prompt_identities": [
        {"family": "spec", "prompt_sha256": "0000000000000000000000000000000000000000000000000000000000000000"}
      ],
      "counts": {"0000000000000000000000000000000000000000000000000000000000000000": 123}
    }
  }
}
```

The `eligible_prompt_identities` array is the one additional coverage field. It
is strictly needed because `counts` is keyed by prompt hash while the required
coverage identity includes family. Each map contains the same complete identity
array, sorted by family order `spec`, `semantic`, `alternate`, then lowercase
`prompt_sha256`. Repeated sample prompts with the same family/hash appear once.
The counts object contains one key for each distinct prompt hash represented by
the identity array, sorted by `prompt_sha256`; if a hash occurs in two families,
the creator records both identity entries and requires equal measured counts.
No capsule SHA, sample index, prompt length, or source label is added because the
frozen source derivation and identity array already prove the required coverage.

`created_utc` is an ISO-8601 UTC timestamp produced by the injected clock and
normalized to a `Z` suffix. Artifact bytes use UTF-8 and the canonical JSON
serializer `json.dumps(value, ensure_ascii=False, sort_keys=True,
separators=(",", ":"))` followed by one LF. The tests use the same clock value
for byte-for-byte replay. The live whole-file SHA-256 is computed from the exact
committed bytes after the artifact commit and recorded only in the development
ledger and `docs/AGENTS_LOG.md`; it is never self-embedded.

The embedded `tokenizer.sha256` is computed from an object with exactly these
eleven keys and no others:

```python
tokenizer_identity = {
    "model_repository": model_repository,
    "model_revision": model_revision,
    "served_model_alias": served_model_alias,
    "engine_name": "vLLM",
    "engine_version": "0.27.1",
    "engine_commit": engine_commit,
    "tokenize_endpoint": "/tokenize",
    "recipe_canonical_sha256_nonthinking": nonthinking_recipe.recipe_hash,
    "recipe_canonical_sha256_thinking": thinking_recipe.recipe_hash,
    "add_special_tokens": False,
    "chat_template_applied": True,
}
tokenizer_sha256 = hashlib.sha256(
    json.dumps(
        tokenizer_identity,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
).hexdigest()
```

The artifact's `tokenizer.repository` and `tokenizer.revision` are the pinned
model repository and revision, not a locally inferred tokenizer version.

## Eligible-prompt derivation

The controller reads the frozen pilot and paired alternate source through the
existing `generate.load_pilot_capsules`, frozen-source loader, Qwen context
preparation, and the three existing prompt builders. It does not read the
holdout, census, live manifests, generated Qwen output, source patches, tests,
or oracle data. The expected logical derivation remains:

| family | logical payloads before identity deduplication |
|---|---:|
| `spec` | 30 |
| `semantic` | 120 |
| `alternate` | 36 |
| total | 186 |

The derivation validates each payload's exact UTF-8 hash. It groups by
`(family, prompt_sha256)`, rejects a group whose prompt strings differ, and keeps
the representative with the smallest canonical tuple
`(capsule_sha, sample_index, canonical_json(provenance))`. This removes repeated
sample prompts without changing prompt bytes or input eligibility. The coverage
array is generated from the resulting identity groups, never from a dict's
incidental insertion order.

For longest selection, the representative groups are ordered by
`(utf8_byte_length, prompt_sha256, capsule_sha, sample_index, provenance)` within
each family, and the last item is selected. This means the primary selection is
exactly descending `(utf8_byte_length, prompt_sha256)` and the canonical tuple is
only a deterministic final tie-break.

## Endpoint requests and identity audit

The CLI reads the endpoint only from `BENCHME_QWEN_BASE_URL`. The committed runbook
uses `http://127.0.0.1:18000/v1` for the OpenAI-compatible generation client. The
measurement client derives the loopback root by removing one trailing `/v1`, then
uses these exact routes:

1. `GET /version`. Parse with a duplicate-key-rejecting JSON parser. Require an
   object whose `version` is exactly `0.27.1`; any duplicate key, malformed JSON,
   different version, missing version, HTTP failure, or network error aborts.
2. `GET /v1/models`. Parse with the same strict parser. Require exactly one model
   record, with `id` exactly `benchme-qwen3.8-27b-bf16`, `root` exactly
   `Qwen/Qwen3.8-27B`, and `max_model_len` exactly `131072`. A duplicate model,
   missing field, extra model, wrong revision-related identity, malformed response,
   HTTP failure, or network error aborts. The response body is retained verbatim
   in controller evidence, with no secrets.
3. For each recipe map and each unique eligible identity, `POST /tokenize` with
   this exact JSON request shape:

   ```json
   {
     "model": "benchme-qwen3.8-27b-bf16",
     "messages": [{"role": "user", "content": "<unchanged prompt>"}],
     "add_generation_prompt": true,
     "add_special_tokens": false,
     "chat_template_kwargs": {"enable_thinking": false}
   }
   ```

   The thinking map changes only `enable_thinking` to `true`. The request uses the
   exact loaded prompt bytes and never sends `reasoning_effort`, generation
   sampling settings, a synthetic prompt, or a completion request. The response
   must be a JSON object with a non-negative integer `count` and a `tokens` list
   of non-negative integer token IDs whose length equals `count`. Boolean counts,
   malformed token lists, count/list mismatches, missing fields, malformed JSON,
   HTTP failures, and network errors abort without creating the artifact.

The controller captures the raw `/version` and `/v1/models` response bodies
verbatim, plus request/response status and UTC observation time, in its local
evidence and later ledger entry. It does not capture endpoint credentials,
authorization headers, SSH values, or secret-bearing URLs. The artifact stores
only the pinned identity fields above.

The output-exists check runs before the first identity request. The creator then
uses in-memory maps and exclusive `xb` creation; a failed measurement leaves no
candidate artifact. If the path exists, even with unrelated bytes, it aborts
before network. A correction is a separately reviewed
`docs/miner/2026-08-20-qwen-tokenizer-counts-v2.json` artifact and
prediction/recipe version, never an overwrite.

## Failure behavior

Every failure is fail-closed and records enough local controller evidence to show
which gate stopped progress. The following are hard failures:

- duplicate JSON keys in any response or artifact;
- duplicate model records or duplicate prompt identities;
- wrong `/version`, model alias, model root, model context, recipe hash, model
  revision, engine version, engine commit, or chat-template mode;
- malformed `/tokenize` response, missing prompt, unknown prompt identity,
  non-integer or negative count, token list/count mismatch, or a conflicting count
  for a repeated cross-family prompt hash;
- missing required map, absent map selected by the loaded recipe, incomplete
  coverage, endpoint/network error, or a pre-existing output path;
- any context result with `count + 65536 > 131072`.

The controller never responds to an over-budget prompt by lowering `max_tokens`,
dropping that prompt, altering the prompt, or selecting a different tokenizer.
The required response is a new reviewed recipe and prediction version. A failure
before artifact commit means no live generation is authorized.

## Six-call smoke flow

The live flow is ordered and bounded:

1. Confirm the reviewed code commit and tests. Confirm the frozen pilot,
   paired-alternate source, both recipe canonical hashes, and the expected
   endpoint identity. Do not include the dirty ledger, dirty RED test file,
   `.codex/`, or any generated output in the code commit.
2. Start the 72-hour stop-loss clock when the server-ready identity checkpoint is
   available. Keep the instance live while the controller performs measurement.
3. Run the single exact synthetic invocation. It is local-only and produces stdout
   round-trip evidence, not a file or experiment row.
4. Run the tokenizer-only creator. It performs `/version`, `/v1/models`, and the
   two recipe maps' `/tokenize` requests, verifies all coverage and context
   counts, and writes only the requested artifact after all checks pass.
5. Commit exactly the artifact path in a separate controller commit. Record its
   commit hash and commit timestamp. Re-read the committed bytes, recompute the
   whole-file SHA-256, and verify the embedded tokenizer hash and both map hashes.
6. Load the artifact from the committed path and re-run the all-prompt gate for
   both maps. No `/chat/completions` call may occur before this check succeeds.
7. Run the longest command once with the non-thinking recipe and once with the
   thinking recipe. Each invocation re-derives the same frozen inputs, selects
   three family-longest prompts, persists their selected hashes before calling,
   and emits exactly three generation requests. The combined live longest matrix
   is exactly six calls.
8. Record each call's identity, attempt rows, raw response hash/path, finish reason,
   validation result, and stop-rule evaluation. Smoke output is apparatus evidence
   only and supplies no quality or winner feedback.

The six smoke stop rules are immediate: stop on any non-`stop` finish reason, any
schema invalidity, any round-trip corruption including reasoning in JSON content,
any OOM or server restart, or any missing identity/attempt ledger. The controller
does not proceed to pilot generation after a stop. It preserves the failed
evidence and records a reviewed follow-up boundary.

The first `calls.jsonl` row timestamp must be later than the artifact commit
timestamp. If this ordering cannot be proven from the commit and row evidence,
the smoke is not considered authorized.

## Observability and evidence

The tokenizer artifact is source evidence. It contains no endpoint host and no
whole-file hash. The controller and Agent 2's later ledger/`AGENTS_LOG.md` entry
record:

- exact code and artifact commit hashes and commit timestamps;
- exact pilot and paired-source hashes, recipe hashes, and the deterministic
  identity count after sample deduplication;
- verbatim `/version` and `/v1/models` response bodies without secrets;
- artifact whole-file SHA-256 computed after commit;
- per-map count totals, minimum/maximum counts, and the all-prompt budget result;
- exact synthetic and longest commands, run IDs, six logical request identities,
  every attempt row, raw response references, and stop-rule outcomes;
- any failure classification as apparatus or transport error, never as a model
  quality result.

No artifact or smoke result is fed back into prompt selection, recipe sampling,
output limits, eligibility, or prediction wording. The live report must preserve
the distinction between measured facts, controller observations, and later
quality outcomes.

## Tests

All tests use fake opener/response objects and complete response shapes. They make
no live HTTP or model calls. Required behavior-focused coverage includes:

- exact frozen-path eligibility and 30/120/36 logical derivation;
- deterministic family/hash deduplication, conflicting prompt-byte rejection,
  cross-family equal-count enforcement, and deterministic longest selection;
- exact artifact key set, exact map chat-template settings, exact tokenizer hash
  input, sorted compact UTF-8 bytes, injected-clock replay, and full coverage;
- duplicate-key JSON parsing, duplicate model rejection, version/model/context
  identity rejection, malformed token response rejection, negative/bool count
  rejection, token list/count mismatch, and nondeterministic duplicate
  tokenization rejection;
- output existence checked before any opener call, exclusive writes, no partial
  output after failure, and correction-path refusal;
- one `/version`, one `/v1/models`, and one `/tokenize` request per unique
  `(map, family, prompt_sha256)` identity, with no `/v1/chat/completions` request;
- loader selection by exact recipe hash, absent/duplicate map failure, missing
  prompt failure, and all-prompt equality-at-boundary budget acceptance;
- `python miner/qwen_probe.py synthetic` using generated hard JSON strings only,
  zero HTTP calls, zero filesystem writes, and UTF-8 stdout;
- longest smoke selecting exactly three calls per recipe, gating all eligible
  payloads before the first provider call, and stopping on each of the six
  registered smoke rules;
- current dirty `miner/tests/test_qwen_probe.py` inspection: the implementer
  must discard or rewrite any partial RED assertion not independently derived
  from this approved contract, then run a genuine RED command before production
  code is written.

## Live execution order and handoff

The reviewed code commit precedes controller measurement. The controller then
creates and commits the artifact, evaluates committed bytes, and only then starts
the six longest smoke calls. Agent 2 owns later ledger and `AGENTS_LOG.md`
evidence; the founder retains push, pull-request, merge, and deployment authority.
This task creates no live artifact and makes no live call.

## Self-review

This design contains no unresolved placeholder, open design question, or outcome
feedback loop. Its artifact shape, tokenizer hash formula, prompt identity rule,
endpoint routes, output exclusivity, six-call count, context inequality, 72-hour
stop-loss, commit ordering, test isolation, and ownership boundaries are stated
once and consistently. The existing dirty ledger, partial RED tests, `.codex/`,
code, recipes, and frozen inputs remain outside this documentation task.
