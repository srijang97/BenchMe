# OpenCode Census Restart-Reconciliation Performance Design

## Objective

Reduce the time between clean census chunks without weakening frozen-plan,
append-only, one-outcome, credential, candidate, or evidence checks.

## Confirmed bottleneck

`PilotController.prepare_stage()` calls `_record_map()` while scanning scheduled
keys, and `prepare_case()` calls it again. `_record_map()` rereads and validates
the complete terminal JSONL ledger. As the ledger grows, one restart performs
many complete reads of the same immutable bytes. Recent 64-row invocations grew
from about 73 to 90 minutes even though model concurrency and treatment stayed
unchanged.

The repeated reads add no new safety information while the ledger file is
unchanged. A prior bounded-read change demonstrated the intended shape, and a
later recovery-only launcher used signature-invalidated memoization. The
recovery launcher is not an acceptable runtime because it also rewrites a
historical controller hash; only the caching idea is reusable.

## Chosen design

During one `prepare_stage()` call, wrap `_record_map()` with a local cache keyed
by the terminal ledger file's size and nanosecond modification time. The first
lookup performs the existing complete parse and binding validation. Later
lookups return that validated mapping only while the signature is unchanged.
If preparation appends or rewrites terminal rows, the signature changes and the
next lookup performs the full validation again. Restore the original method in
a `finally` block before model execution begins.

This is deliberately scoped to stage preparation. It does not cache terminal,
attempt, launch, candidate, guard, patch, or credential evidence across runtime
operations. Existing append-time duplicate checks and every restart-time
candidate validation remain unchanged.

## Provenance and evidence transition

The production controller source changes, so its frozen input hash and complete
plan hash must change truthfully. Preserve `C:\Users\Srijan\bm-runs\ocv1r8`
unchanged. Build a fresh plan from actual bytes and create a new authoritative
root. Revalidate and import all 1,116 terminal rows in canonical order with
`model_run_repeated=false`, mechanically rematerialize the eight unusable
alternates, preserve the one audited timeout apparatus, and perform no provider
call. Resume only keys absent from the new terminal ledger.

## Tests and benchmark

1. Add a focused RED regression proving downstream preparation reads the
   terminal ledger a bounded number of times rather than once per scheduled
   key.
2. Add or extend a focused regression proving an in-preparation ledger append
   invalidates the cache before the next lookup.
3. Apply the smallest controller change and run only the relevant controller,
   import, timeout, and candidate-reconciliation tests plus `py_compile` and
   whitespace checks.
4. Run a no-model preparation benchmark against a copy or fresh imported root.
   Require identical prepared logical keys and a material reduction from tens
   of minutes to a bounded preparation time.

## Resume gate

Resume the frozen experiment only after the new root exactly matches r8 for
terminal keys, attempts, structural outcomes, apparatus classification,
candidate hashes, raw/session/guard/workspace/patch evidence, handoff binding,
and credential exclusion. The first live continuation still uses jobs=4, one
attempt, zero retries, and the unchanged prompts, model, tools, caps, schedule,
and source inputs.

## Rejected alternatives

- Merely increasing `--max-new` still pays the quadratic preparation cost and
  can spend hours creating case roots before the first model call.
- A runtime monkeypatch or historical-hash override would make the executed
  apparatus differ from recorded provenance.
- Removing or sampling validation would weaken the scientific integrity gate.

## Founder-approved persisted parse-failure amendment (2026-08-28)

After seven clean r9 chunks, the eighth stopped fail-closed on one consumed
`parse_failure`. The process returned zero, export was never attempted because
the run-event stream had an ordering defect, five completed tool calls matched
allowed guard decisions in one session, two additional tool calls terminated
with errors and no executable path, and the only workspace change was the
allowlisted target file. The row has one attempt, zero retries, complete raw,
guard, workspace, patch, terminal, and provenance evidence, and is not a
candidate.

Extend the existing persisted-timeout policy by one exact apparatus shape:

- A newly observed parse failure still stops its current batch.
- A later invocation may skip it only when the terminal row proves successful
  process return, no export, no cleanup requirement, one attempt, zero retries,
  no candidate, and coherent before/after tree and authoritative-patch hashes.
- A fresh-root import must additionally prove that the strict run parser still
  rejects the stream; every event and tool record is individually well formed;
  all completed tool calls match allowed guard decisions in one session; any
  unguarded tool is a terminal error with no executable path; completed edits
  stay inside the write allowlist; and the reconstructed workspace diff exactly
  matches the authoritative target-only patch.
- The consumed row remains terminal apparatus with
  `model_run_repeated=false`. It is never exported, retried, regenerated, or
  promoted to a candidate.
- Every other parse-failure shape and every other non-timeout apparatus reason
  remains blocking.

Because controller bytes change, preserve r9 unchanged and transition to a
fresh actual-byte-bound root by zero-model import before continuing untouched
keys.
