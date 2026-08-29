# Qwen inference evidence records

This document defines the local evidence contract for the Qwen pipeline. The
controller is the only component allowed to create these files. Provider workers
perform HTTP/SSE and in-memory parsing only; they never create directories or
write `run.json`, `calls.jsonl`, raw output, specs, patches, manifests, or
reports.

## Layout and identity

Every live Qwen invocation belongs to a stable experiment and a unique process
run:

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

`experiment_id` is one path component matching exactly
`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`. Traversal, absolute paths, path
separators, and Windows device names (`CON`, `NUL`, `COM1`, `LPT1`, including
their extension forms) are rejected. It is the logical recipe/pilot identity
and remains stable across interruptions.

`run_id` is a canonical RFC-4122 UUID4 for one process invocation. A resumed
process reuses the same `experiment_id` but receives a new `run_id`; earlier
run evidence remains readable. `request_id` is another canonical UUID4 for one
logical inference request. Retries keep the same `request_id` and receive a new
attempt number.

The production root is exactly `miner/out/inference`. Tests inject a temporary
parent root, so unit tests never write repository outputs.

## Pipeline outcomes and event evidence

The three-generator pipeline uses one logical record per generator outcome:

```text
miner/out/inference/<experiment_id>/outcomes/<family>/<capsule_sha>/<sample_index>.json
miner/out/inference/events.jsonl
miner/out/inference/events.jsonl.lock
```

The typed logical key is exactly
`(experiment_id, capsule_sha, family, sample_index)`. `experiment_id` is
validated by the same `validate_experiment_id` contract used by the existing
experiment store. `capsule_sha` is a lowercase 40-character commit SHA,
`family` is one safe path component, and `sample_index` is a non-negative
integer. These values determine the outcome path; the store does not accept a
caller-supplied path.

An outcome is serialized with the shared canonical JSON encoder, then created
with exclusive file creation and fsynced before `create()` returns. A second
record with the same logical key raises `FileExistsError`; it never rewrites
the first bytes. The event log is append-only canonical JSONL. Each append
holds the store lock, writes one complete line, flushes, and fsyncs before
returning. Events are attempt/session evidence and are never used to replace
the logical outcome.

Raw responses and transcripts are stored separately by their lowercase
SHA-256 references (`raw_response_sha256` and `transcript_sha256`), not in
these records. The record boundary rejects raw text and credential-bearing
endpoint URLs. Endpoint credentials, tokens, and private material must never
be copied into tracked evidence.

### Independent outcome dimensions

Every terminal outcome carries four separate fields:

| Field | Ownership | Example values |
|---|---|---|
| `apparatus_status` | transport, serving, and harness availability | `clean`, `apparatus`, `null` |
| `structural_status` | parse, schema, applicability, and bounded-shape checks | `valid`, `invalid`, `null` |
| `substantive_status` | behavioral usefulness/adjudication | `useful`, `not_useful`, `null` |
| `hidden_status` | external hidden-verifier result | `passed`, `failed`, `not_run`, `null` |

These dimensions are independent: an apparatus failure is not a structural or
quality verdict, and a missing hidden verifier result is not a pass. There is
no composite `status` field that replaces them. Any unavailable telemetry—such
as queue time, request ID, seed, or cost—is written as JSON `null`, never as a
zero, estimate, or inferred value.

Direct specification generation uses
`qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json`. It is byte-for-byte
the v2 nonthinking recipe except `retry.max_attempts` is `1`, so a logical
request is not selectively retried or regenerated after an outcome is
consumed.

## `run.json`

`run.json` is an immutable, single-write configuration record. It is created
with exclusive file creation (`open(..., "x")`), and a collision fails rather
than rewriting an existing run. End-state summaries, if needed, are separate
derived artifacts; this file has no mutable completion field.

The canonical top-level fields are:

| Field | Type | Meaning |
|---|---|---|
| `schema_version` | integer | Run-record schema version; currently `1`. |
| `experiment_id` | string | Stable logical experiment identity. |
| `run_id` | string | UUID4 process identity. |
| `started_at` | string | Controller-observed UTC start timestamp. |
| `git` | object | `commit` and `dirty`, describing the controller checkout. |
| `recipe` | object | Frozen recipe name/contents or reference plus its canonical `hash`. |
| `model` | object | Repository, immutable revision, served alias, and any precision/quantization expectations. |
| `server` | object | API/engine/server expectations and the endpoint reference. Credential-bearing endpoint parts are redacted. |
| `capsule_source` | object | Source path/reference and its SHA-256 hash. |
| `requested_jobs` | integer or `null` | Requested controller concurrency. Unknown is `null`, never guessed. |
| `instance_type` | string or `null` | Expected instance type, such as `gh200`. |
| `instance_price_usd_per_hour` | number or `null` | Price used for run-level cost derivation. |
| `command_args` | array | Reconstructed command arguments after secret redaction. |
| `runtime_versions` | object | Python, engine, server/container, CUDA, driver, and other runtime versions when observed. |

Additional frozen configuration fields may be present, but they do not turn
unknown runtime facts into measurements. Missing facts are represented as JSON
`null` where a scalar is expected.

## `calls.jsonl`

`calls.jsonl` is append-only UTF-8 JSONL. Each physical line is one completed
transport attempt, including retries and failures. Rows are canonical one-line
JSON (sorted keys, no insignificant whitespace) and are flushed before the
append operation returns. Rows are never de-duplicated or overwritten.

### Mandatory fields

The storage boundary rejects a row before opening the file if any of these
fields is missing or invalid:

| Field | Type/constraint | Meaning |
|---|---|---|
| `schema_version` | positive integer, not boolean | Attempt-record schema version. |
| `experiment_id` | safe experiment ID | Logical experiment identity. |
| `run_id` | canonical UUID4 | Process identity. |
| `request_id` | canonical UUID4 | Logical request identity, shared by retries. |
| `attempt` | positive integer, not boolean | One-based attempt number for this request. |
| `timestamp` | non-empty string | Controller/transport timestamp for this attempt. |
| `prompt_sha256` | lowercase 64-hex SHA-256 | Hash of the unchanged visible BenchMe prompt bytes. |
| `schema_sha256` | lowercase 64-hex SHA-256 | Hash of the canonical response schema. |
| `recipe_hash` | lowercase 64-hex SHA-256 | Hash of the frozen serving recipe. |
| `outcome` | non-empty string | Explicit transport/content outcome; unknown or missing outcomes are rejected. |
| `retry_count` | non-negative integer, not boolean | Number of retries already used for this logical request. |

The storage validator uses strict integer checks: JSON booleans are not accepted
as integers. It validates every row before appending any row from the supplied
batch, so a later invalid row cannot leave a partial batch behind.

### Identity and serving fields

These fields are recorded when applicable:

`capsule_sha`, `family`, `angle`, `model_repository`, `model_revision`,
`served_model_alias`, `precision`, `quantization`, `tensor_parallel_size`,
`engine`, `engine_version`, `server_version`, `cuda_version`, `driver_version`,
`thinking_mode`, `structured_output_mode`, `requested_concurrency`, and
`server_batch_size`.

### Generation fields

`temperature`, `top_p`, `top_k`, `min_p`, `presence_penalty`,
`repetition_penalty`, `max_tokens`, `reasoning_effort`, and `seed` preserve the
actual request settings. A seed is derived deterministically from
`(prompt_sha256, sample_index)` using the `benchme-qwen-pilot-v1` algorithm;
it is never inferred from an output.

### Token and timing fields

The call row may contain `prompt_tokens`, `reasoning_tokens`, `content_tokens`,
`unassigned_tokens`, `completion_tokens`, `total_tokens`,
`client_request_started_at`, `queue_ms`, `client_ttft_ms`, `server_ttft_ms`,
`decode_ms`, `elapsed_ms`, and `tokens_per_second`.

Missing metrics are explicit JSON `null`, not zeroes, estimates, or omitted
values. In particular, the client never retokenizes text or converts a null
split into an estimate.

For v2 Qwen requests, `return_token_ids=true` enables exact channel accounting
only when every returned `choice.token_ids` value is a list of non-boolean,
non-negative integers and every returned ID belongs unambiguously to one
non-empty channel. The attempt field `token_accounting_status` is exactly one
of `exact`, `ambiguous`, or `unavailable`; `TokenUsage.accounting_status` is the
same value. An `exact` row has `reasoning_tokens` and `content_tokens` set to
the counts of the assigned IDs and `unassigned_tokens=0`. An `ambiguous` row
has both split counts set to `null`; `unassigned_tokens` remains exact for
returned IDs that were channel-less or mixed, plus any positive deficit when
the authoritative server completion total exceeds the returned-ID count. A
server total smaller than the returned-ID count is still a mismatch and is
never silently reconciled. An `unavailable` row has null split and unassigned
counts because at least one non-empty channel had no assignable token IDs.
This missing/empty-ID evidence takes precedence over any unassigned IDs
observed in earlier chunks: the raw `unassigned_token_ids` partition remains
available for audit, but its partial count is not exposed as complete
ambiguous accounting.

`completion_tokens` is always copied from the server usage record and remains
authoritative even when it disagrees with assignable token IDs. A mismatch
therefore makes the split `ambiguous`; it does not invalidate an otherwise
valid model response. `reasoning_token_ids`, `content_token_ids`, and
`unassigned_token_ids` retain the exact returned-ID partitions for audit. IDs
from a mixed reasoning/content chunk, a chunk with both modern `reasoning` and
legacy `reasoning_content`, or a chunk with neither channel are put in
`unassigned_token_ids`.

The attempt also records UTF-8-aware `reasoning_chars`, `reasoning_bytes`,
`content_chars`, and `content_bytes`. `channel_classification` uses exactly
`empty`, `content_only`, `reasoning_only`, or `reasoning_and_content`, based on
the final accumulated channels. `final_content_empty` is `true` exactly when
the final content string is empty, including a `reasoning_only` response;
schema validation remains a separate fail-closed result.

Legacy schema-version-1 requests retain their existing server-reported
`reasoning_tokens` behavior and keep the v2 split fields null. No null-to-token
estimate conversion is performed in attempts, manifests, calls, or reports.

Client and server timing have different owners and meanings:

- `client_request_started_at` and `client_ttft_ms` are measured by the local
  controller/client. Client TTFT runs from request start to the first non-empty
  reasoning or content delta. Client total latency ends at the stream's
  `[DONE]` marker and is not replaced by server timing.
- `queue_ms`, `server_ttft_ms`, `decode_ms`, and server-reported
  `tokens_per_second` come only from the server's final usage/metrics chunk.
  They remain `null` when that chunk is absent or does not expose a metric.

### Outcome and linkage fields

`finish_reason`, `http_status`, `server_request_id`, `failure`,
`inference_reason`, `validation_ok`, `validation_reason`,
`raw_response_sha256`, `raw_path`, `downstream_manifest_path`, and
`downstream_manifest_key` preserve the transport, validation, and downstream
linkage evidence. A server `finish_reason=length` is recorded as an output-limit
apparatus condition before semantic validation; it is not relabelled as an
unparseable model response.

## Status ownership and denominators

The provider transport owns HTTP/retry classification and server timing capture.
The response validator owns schema/conformance results. The controller owns
attempt persistence, raw storage, downstream manifests, and patch execution.
No evidence-store helper promotes a missing or unknown status to a usable
generation.

Retries are transport-attempt evidence, not extra logical requests. Reliability
reports may use attempts as their denominator, while request-level reports
deduplicate on `request_id`. Content-quality denominators include only responses
that reached the relevant content gate. `error` and `apparatus` are included in
reliability, latency, and cost accounting but excluded from content-quality
rates. Invalid model content is recorded and excluded from usable-output counts;
it is not silently retried. Every report prints its numerator and denominator.

Qwen report telemetry computes nearest-rank p50 and p95, with measured/total
and numerator/denominator fields, for reasoning/content token counts,
unassigned tokens, and all reasoning/content character and byte counts. The
`accounting_status` aggregate counts `exact`, `ambiguous`, and `unavailable`
rows separately and reports both the number of rows with a known status
(`measured`) and the total logical-request denominator (`total`). Rows without
a status remain outside the measured numerator; they are not reclassified as
exact or unavailable.

Run cost is derived from wall-clock run duration and the instance hourly price;
concurrent request durations are not summed. Cold-start/model-load cost and
warm-run cost are reported separately.

## Raw output storage and secrets

The controller stores the exact UTF-8 bytes of a reconstructed response at:

```text
miner/out/inference/<experiment_id>/runs/<run_id>/raw/<sha256>.txt
```

The filename is the lowercase SHA-256 of those exact bytes. Creation is
exclusive. If the digest path already exists, the controller compares the
existing bytes: identical bytes are a safe deduplication; different bytes are a
hash-collision/integrity failure. The returned linkage is always a repository-
relative ignored path, never an absolute path. Raw content is retained even
when downstream validation fails, when a row links it.

Run metadata and command arguments are scrubbed for tokens, passwords, API
keys, authorization/bearer values, private-key material and paths, and
credential-bearing URLs. Runtime secrets come from environment variables and
are not copied into tracked artifacts. A public endpoint reference without
credentials may be recorded; an endpoint containing credentials may not.
