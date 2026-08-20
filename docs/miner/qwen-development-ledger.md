# Qwen development ledger

**Ledger schema:** `2026-08-19.v1`
**Branch:** `codex/qwen-inference-pipeline`
**Owner for this entry:** Luna, scoped Task 9 implementation subagent

This ledger is append-friendly. A later checkpoint must add a new dated entry and
must not rewrite a prior observation, runtime result, prediction, or hash. This Task
9 entry freezes documentation and data only. Luna did not commit, deploy, start a
host, open a tunnel, call Qwen, or run a live smoke.

## Checkpoint 2026-08-20 — pre-freeze repository evidence

Read-only evidence at task start:

| field | observed value |
|---|---|
| branch | `codex/qwen-inference-pipeline` |
| `git rev-parse HEAD` | `43ef24dd63846b72eb7064db6064d91f2db3b135` |
| tracked worktree state | clean at inspection time |
| unrelated untracked state | founder-owned `.codex/` only; preserved untouched |
| source pilot rows | 30 |
| source records | 30 matching `miner/out/specs/<sha12>.json` files |
| source pilot SHA-256 | `2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e` |

The source record directory is ignored runtime evidence, not a tracked source of
model provenance. Its five `spec: null`/`unclear: null` records and five
`leaked: true` records were retained in the frozen artifact.

## Checkpoint 2026-08-20 — paired-input freeze

The frozen artifact is:

`docs/miner/2026-08-19-qwen-paired-alternate-specs.json`

| freeze field | value |
|---|---|
| artifact version | `2026-08-19.v1` |
| exact artifact SHA-256 | `b0e393c19133f68b8420cf9e1b27c92cc9081d0a653efb18f5edbcbb07bb7cf6` |
| exact source pilot SHA-256 | `2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e` |
| row count | 30 |
| row ordering | one-based source pilot array order; no SHA sort or eligibility filter |
| loader-eligible rows | 20 |
| alternate-callable rows | 18 |
| callable alternate denominator | 36 logical requests (18 rows x 2 positions) |
| leak-flagged rows | 5, all ineligible |
| null/failed rows | 5, all ineligible |
| clean multi-file rows | 2, frozen but not alternate-callable |
| source model attribution | Claude provider, `sonnet` alias, `claude-sonnet-5` round-one family; evidence and assumption are recorded per row |

The loader rules remain fail-closed: nonempty `spec`, `unclear == false`,
`leaked == false`, and empty `symbols_leaked`. The existing alternate dispatcher
adds the exactly-one-code-path condition. Ineligible source rows cannot become
alternate inputs; clean multi-file rows are explicitly non-callable rather than
silently counted in the 36-call denominator.

## Checkpoint 2026-08-20 — pre-registration metadata

The pre-registration records these reserved experiment IDs:

```text
qwen38-27b-bf16-nonthinking-pilot-v1
qwen38-27b-bf16-thinking-pilot-v1
qwen38-27b-bf16-winner-concurrency-v1
```

Frozen repository/model identity, recipe hashes, schema hashes, prompt-builder and
serving-envelope hashes, panel hash, sampling, seed derivation, predictions,
denominators, winner rule, and conditional gates are in
`docs/miner/2026-08-19-qwen-pilot-predictions.md`.

The current deterministic prompt derivation is 30 specification, 120 semantic, and
36 alternate payloads (186 total), with a 27-record fixed concurrency panel. The
implementation plan’s older 171-payload starting fact was not used to reduce or
pad this source-preserving panel; the discrepancy is recorded in the
pre-registration and artifact report.

## Whole-branch Gemini review gate

| review stage | reviewer | verdict | finding / disposition |
|---|---|---|---|
| prior whole-branch review | Gemini 3.6 Flash, max reasoning | **APPROVE_FOR_PREREGISTRATION** | One minor finding: the legacy Claude dry-run did not tolerate an unavailable parent source path. |
| Luna correction | Luna | commit `43ef24dd63846b72eb7064db6064d91f2db3b135` | Applied the unavailable-parent-source dry-run fix. |
| scoped whole-branch re-review | Gemini 3.6 Flash, max reasoning | **APPROVE_FOR_PREREGISTRATION** | No new findings. |
| current Task 9 artifact review | `gemini-3.6-flash` | **APPROVE_FOR_COMMIT** | One valid Minor documentation finding: this ledger incorrectly left the completed whole-branch review gate pending. This entry resolves it. |

The current Task 9 artifact reviewer independently verified:

- exact source equality for all 30 rows (`30/30`);
- 20 frozen-source loader-eligible rows;
- 18 alternate-callable rows and 36 alternate logical calls;
- 186 deterministic prompt payloads and 27 fixed concurrency-panel records;
- all 14 pre-registered hashes: two canonical recipe hashes, two raw recipe
  hashes, three canonical schema hashes, the canonical schema-bundle hash,
  prompt-builder hash, serving-envelope hash, schema-adapter hash, pilot-source
  hash, paired-artifact hash, and fixed-panel hash;
- no forbidden hidden context: no reference diff, oracle/test information,
  source-code payload, or hidden solution information is exposed by the frozen
  paired artifact; and
- the hermetic miner suite result: `608 passed, 1 skipped`.

The five source rows flagged by the existing leakage lint remain frozen and
ineligible. The reviewer’s “no forbidden hidden context” finding concerns exposure
of reference diff, oracle/test information, source code, or hidden solution data;
it does not clear, relabel, or contradict those five existing `leaked: true`
source flags.

## Live deployment and smoke fields — pending

These fields are intentionally blank/pending. They are not evidence of deployment or
smoke success.

| field | status |
|---|---|
| host / instance identity | **PENDING LIVE HOST GATE** |
| ARM64 / GH200 confirmation | **PENDING** |
| NVIDIA driver / CUDA | **PENDING** |
| Docker / NVIDIA container toolkit | **PENDING** |
| vLLM image tag, image ID, repository digest | **PENDING** |
| vLLM source tag and commit | **PENDING ATTESTATION** |
| model revision on endpoint | **PENDING ENDPOINT ATTESTATION** |
| load duration / GPU memory | **PENDING** |
| `/version`, `/v1/models`, metrics identity | **PENDING** |
| SSH tunnel | **NOT OPENED BY LUNA** |
| synthetic non-thinking smoke | **NOT RUN BY LUNA** |
| synthetic thinking smoke | **NOT RUN BY LUNA** |
| longest-payload non-thinking gate | **NOT RUN BY LUNA** |
| longest-payload thinking gate | **NOT RUN BY LUNA** |
| tokenizer-count artifact | **PENDING** |
| 131072 input-plus-65536 output gate | **PENDING LIVE MEASUREMENT** |
| paid pilot calls | **NOT STARTED / NOT CLAIMED** |

Hard-stop conditions remain active until every live field is evidenced. A future
checkpoint must record exact commands and bounded outputs, or record the mismatch and
the new reviewed recipe version; it must not lower the output limit or alter prompts
after observing a failure.

## Commit and handoff boundary

Luna made no commit. The required orchestrator commit message remains:

```text
docs: preregister Qwen pilot and freeze paired inputs
```

Before that commit, Codex Agent 2 must append the whole-branch Gemini review result,
run the requested local verification, inspect the final diff/status, and confirm that
the pre-registration was frozen before any real Qwen generation. Push, PR, merge, and
deployment decisions remain with the founder.
