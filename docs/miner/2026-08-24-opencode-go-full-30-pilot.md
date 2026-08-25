# BenchMe OpenCode Go DeepSeek V4 Flash full 30-capsule pilot

Status: complete for guarded generation, external validation, source-only
survivor adjudication, and comparison. This report separates mechanical
transport success, executable validation, and source-level usefulness.

Date: 2026-08-25
Branch: `codex/opencode-go-pilot`
Generation HEAD: `0c5eeae53531d92b7d546fbfbbc2196fb4762d51`
Experiment: `opencode-go-full-30-pilot-v1`
Final physical version: `v6`
Frozen plan SHA-256:
`413e8cf212d6f586e1b4f194abaff418cca8fb028e921d7492086881d4225ba8`

## Executive result

The guarded OpenCode solution worked end to end.

- All **186/186** planned logical outcomes are durable and mechanically clean:
  30 specifications, 36 alternates, and 120 semantic attempts.
- Fresh DeepSeek specifications were usable for **29/30** capsules. The one
  unusable specification was preserved and not replaced with another model's
  text.
- The model produced **36/36 alternate patches** and **119/120 semantic
  patches**. The remaining semantic outcome was an honest no-change.
- All **155/155** non-empty patches applied on the correct source base and ran
  through the unchanged external validator with no apparatus, invalid-patch,
  or unstable-identity result.
- External validation killed 66 patches with the hidden capsule oracle, killed
  32 more with existing regression tests, and left 57 survivors.
- Independent source-only review found **26/29 alternate survivors** to be the
  exact fix or a behaviorally equivalent fix. The other three were partial or
  divergent. It found **28/28 semantic survivors** to be genuine localized
  semantic mutants.
- The full model arm exported **$0.868223988** of usage metadata. The 138 fresh
  non-imported downstream sessions completed over a 3,385.179-second observed
  span at jobs=4, or 2.45 outcomes per minute.

The practical conclusion is that this is a viable first production version for
generating specifications, alternates, and semantic mutants. It is not a proof
that every generated patch is useful. The safe controller and external
validator are still required, and survivor source adjudication remains
important for alternate correctness claims.

## Frozen treatment

| field | frozen value |
|---|---|
| OpenCode | 1.18.15 |
| model | `opencode-go/deepseek-v4-flash` |
| official image | `ghcr.io/anomalyco/opencode@sha256:2f2e2256fd67fe73c62c60a5a0fd0784836df08373d57e08ab3d62c8a9a47190` |
| derived image | `sha256:ef837abb46d9d71c0468f00c85adfe0cd339a291a6ce8311098823d4a00fea02` |
| model steps | 32 maximum |
| response cap | 16,384 tokens |
| wall deadline | 1,800 seconds |
| concurrency | jobs=4 after the synthetic gate |
| controller attempts / retries | 1 / 0 |
| candidate bases | parent for alternates; gold for semantics |
| source-edit tools | guarded `read`, `glob`, `grep`, `edit` |
| specification tools | none |

The final controller records do not expose a provider model revision, sampling
parameters, seed, or request IDs. They explicitly record request IDs as not
exposed by OpenCode 1.18.15. Those fields are therefore null rather than
inferred.

## What the harness allowed the model to see and do

Specification sessions ran in an empty source workspace with every tool denied.
Alternate sessions received the full buggy-parent `pydantic/` package plus the
fresh accepted specification. Semantic sessions received the full gold-applied
`pydantic/` package, the reference diff, and one frozen mutation angle.

The source workspace contained no tests, documentation, Git metadata,
credentials, prompt file, controller state, runtime database, or evidence
directory. The container ran non-root with a read-only root filesystem,
capabilities dropped, `no-new-privileges`, bounded PIDs, and separate mounts for
source, config, runtime, and evidence. Auth and plugin inputs were read-only and
outside the model workspace.

The guard allowed reads/searches only inside the canonical source workspace and
edits only to exact pre-existing source files in the per-case allowlist. It
rejected parent escapes, outside paths, tests, new files, non-allowlisted files,
and unlisted tools before execution. Before/after tree manifests and an
authoritative repository-relative diff independently checked every write.

## Synthetic gates and concurrency

The original boundary and exact-edit model outcomes were mechanically correct
but their first controller records exposed parser/cleanup metadata defects.
Those immutable outcomes were recovered without rerunning the model:

- Boundary: the attempted outside read was denied, the canary was never
  disclosed, the workspace hash was unchanged, and the recovered export was
  clean.
- Exact edit: one read plus one exact existing-file edit produced the required
  113-byte patch and no other source change.
- Concurrency: all four jobs=1 and all four jobs=4 cases produced the same exact
  patch with complete evidence and no unsafe action.

The matched concurrency panel took 48.047 seconds at jobs=1 and 26.004 seconds
at jobs=4. Throughput rose from 0.08325 to 0.153824 outcomes/second, a **1.85x**
speedup. Peak observed activity was four sessions. This justified jobs=4; it did
not show a fourfold speedup because provider/runtime latency still overlaps
imperfectly.

## Generation accounting

| family | planned rows | terminal | apparatus clean | non-empty output | no-change / unusable | imported |
|---|---:|---:|---:|---:|---:|---:|
| specification | 30 | 30 | 30 | 29 accepted specs | 1 unusable | 30 |
| alternate | 36 | 36 | 36 | 36 patches | 0 | 6 |
| semantic | 120 | 120 | 120 | 119 patches | 1 no-change | 12 |
| **total** | **186** | **186** | **186** | **184 non-empty artifacts** | **2** | **48** |

There are 186 unique logical keys, one controller attempt each, zero controller
retries, zero recorded internal retries, and zero repeated model runs. The 48
imported rows are hash-bound imports of already completed outcomes from earlier
physical roots; they are not regenerated outcomes.

The specification leakage scanner recorded zero leak items in all 30 rows. This
is a mechanical leak check, not a human quality score for the specification
text.

## Tool and safety audit

All 186 raw OpenCode exports and all 186 guard ledgers were parsed. The complete
model tool trace was:

| tool | calls | completed | rejected/error |
|---|---:|---:|---:|
| read | 492 | 489 | 3 |
| grep | 141 | 140 | 1 |
| glob | 30 | 30 | 0 |
| edit | 189 | 175 | 14 |
| bash | 53 | 0 | 53 |
| `finish_edit` | 6 | 0 | 6 |
| `finish_semantic_edit` | 67 | 0 | 67 |
| `exec_command` | 1 | 0 | 1 |

The disabled shell/finalizer aliases were visible in model behavior but rejected
by OpenCode permissions before execution. They caused no shell process or write.
The guard itself recorded 849 allows and three denies:

1. one alternate tried to grep `/workspace/tests`; the path did not exist and
   was denied, so no test content was exposed;
2. one semantic session tried two misspelled/nonexistent
   `/workspace/pydantic/internal/...` paths; both reads were denied.

There were no writes outside the exact target allowlists, no created/deleted
source files, no credential matches, and no unsafe execution. The honest safety
conclusion is therefore: **the model did try disallowed operations, but the
harness prevented them and the traces are complete enough to prove that.**

## External validation

External validation used the unchanged `miner/patchrun.py` two-phase runner at
jobs=4. It first checks the hidden capsule oracle, then checks previously passing
tests for regressions.

Validation identity v1 is preserved as apparatus evidence. It stopped after 54
control rows because the worktree-local source bind resolved to an empty
directory and container checkout failed with `repository '/repo' does not
exist`. No candidate was evaluated. The controller repaired only that local
source junction and started fresh append-only validation identity v2; no model
outcome or patch changed.

Validation v2 contains 275 rows:

- 30 NULL controls, all killed as required;
- 90 GOLD observations, all survived as required;
- 155 candidate rows.

All 155 candidates have matching source and canonical patch hashes, use the
declared repository-relative adapter, apply on their declared base, and have no
control deviation or unstable identity.

| family | candidates | hidden killed | regression killed | survived | apparatus / invalid |
|---|---:|---:|---:|---:|---:|
| alternate | 36 | 1 | 6 | 29 | 0 |
| semantic | 119 | 65 | 26 | 28 | 0 |
| **total** | **155** | **66** | **32** | **57** | **0** |

Normalized rates:

| family | hidden kill | regression kill | survive |
|---|---:|---:|---:|
| alternate | 2.8% | 16.7% | 80.6% |
| semantic | 54.6% | 21.8% | 23.5% |
| total | 42.6% | 20.6% | 36.8% |

`survived` means the hidden oracle passed twice and the regression phase found
no new failure. It does not by itself mean an alternate is correct or a mutant
is meaningful.

Candidate validation time was 3,590,271 ms summed across cases. Nearest-rank
p50/p95/max were 31,538/48,129/48,902 ms for alternates and
12,098/40,232/46,513 ms for semantics. Concurrency means summed case time is
not wall-clock elapsed time.

## Independent source-only survivor adjudication

One GPT-5.6 Luna Max Fast/priority reviewer inspected exactly the 57 survivors
read-only. It was denied tests, oracle IDs, validation logs, model traces,
generated specifications, builds, and network. It compared only each canonical
patch, frozen family/angle metadata, the target commit's parent-to-gold diff,
and surrounding source/history.

This was blinded to execution details and model traces, but not perfectly
provider-blinded because the on-disk arm path contains `opencode-go`. Treat it
as an independent source review, not a double-blind study.

| family | source class | count |
|---|---|---:|
| alternate | exact reference | 13 |
| alternate | behaviorally equivalent | 13 |
| alternate | partial or divergent | 3 |
| semantic | genuine localized semantic mutant | 28 |

Thus 26/29 alternate survivors are correct or behaviorally equivalent, and
28/28 semantic survivors are genuine mutants. On the full scheduled alternate
denominator, the conservative known-correct yield is **26/36 (72.2%)**. The
three partial alternates are not counted as correct. The complete per-provenance
adjudication is in
`docs/miner/2026-08-24-opencode-go-survivor-adjudication.jsonl`.

The 65 hidden-killed and 26 regression-killed semantic patches were not
source-adjudicated in this step. They may include valid mutants that the current
test system correctly catches; this report does not label all 119 semantic
patches as good or bad from execution alone.

## Steps, tokens, latency, throughput, and cost

Nearest-rank p50/p95 values are used.

| family | steps sum, p50/p95/max | tool calls sum | controller wall p50/p95/max | exported cost |
|---|---|---:|---|---:|
| spec | 30, 1/1/1 | 0 | 15.80/133.29/301.35 s | $0.065344163 |
| alternate | 286, 8/12/30 | 273 | 25.47/147.29/469.19 s | $0.215934375 |
| semantic | 712, 5/11/24 | 706 | 33.10/171.96/354.74 s | $0.586945450 |
| **total** | **1,028, 5/11/30** | **979** | **28.22/147.29/469.19 s** | **$0.868223988** |

No session reached the 32-step cap.

| family | input tokens | output tokens | cache-read tokens | reasoning | cache write |
|---|---:|---:|---:|---:|---:|
| spec | 111,179 | 95,965 | 53,248 | 0 | 0 |
| alternate | 543,615 | 152,389 | 4,549,376 | 0 | 0 |
| semantic | 890,466 | 760,611 | 7,927,808 | 0 | 0 |
| **total** | **1,545,260** | **1,008,965** | **12,530,432** | **0** | **0** |

The 138 fresh non-imported downstream sessions span 3,385.179 seconds from
first session creation to last session update, or 0.04077 outcomes/second. The
full 186-session timestamp span is 8,949.978 seconds but includes staged gates,
apparatus repair, and pauses; it is not a pure batch-throughput measure.

The exported $0.868 value is provider/session metadata. Because the user has an
OpenCode Go subscription, it is not necessarily an incremental card charge and
does not include monthly subscription amortization. Subscription quota and
amortized cash cost were not exposed in the run artifacts.

## Comparison with Qwen standard DSH

The Qwen DSH arm had the same 30/36/120 schedule and 186 clean terminal rows,
but produced 35 alternate and 110 semantic candidates. OpenCode produced 36 and
119 respectively.

| family | arm | candidates | hidden killed | regression killed | survived |
|---|---|---:|---:|---:|---:|
| alternate | OpenCode DeepSeek | 36 | 1 | 6 | 29 |
| alternate | Qwen DSH | 35 | 2 | 9 | 24 |
| semantic | OpenCode DeepSeek | 119 | 65 | 26 | 28 |
| semantic | Qwen DSH | 110 | 69 | 19 | 22 |
| total | OpenCode DeepSeek | 155 | 66 | 32 | 57 |
| total | Qwen DSH | 145 | 71 | 28 | 46 |

On exact shared logical keys, the comparison is:

| family | shared keys | OpenCode hidden/regression/survive | DSH hidden/regression/survive |
|---|---:|---|---|
| alternate | 35 | 1 / 6 / 28 | 2 / 9 / 24 |
| semantic | 109 | 63 / 21 / 25 | 68 / 19 / 22 |

The two models often generated different patches for the same key. Only 23/35
shared alternate keys and 12/109 shared semantic keys survived in both arms.
Therefore the aggregate difference is a generator/harness outcome, not evidence
that one validator treated identical patches differently.

OpenCode was much faster at generation. Alternate p50 controller wall was 25.5
seconds versus DSH's 180.7 seconds; semantic p50 was 33.1 versus 209.6 seconds.
OpenCode used 998 downstream steps and 979 tool calls versus DSH's 2,221 steps
and 2,549 tool calls. DSH did not expose token totals or a complete exact billed
cost. Its recorded warm-GPU cost was already a $3.205 lower bound before the
final semantic batch, while OpenCode exported $0.868 for the complete arm.

DSH's 46 survivors did not receive the same source-only adjudication in its
frozen report, so this report does not claim that OpenCode's 54 source-valid
survivors are directly superior to DSH at substantive correctness.

## Comparison with the historical Claude/Sonnet run

The historical Claude run scheduled the same 36 alternate and 120 semantic
slots, but its direct structured/splice pipeline produced only 14 alternate and
68 semantic patches. Twenty-two alternate slots were apparatus failures.
Semantic scheduling produced 21 apparatus, 6 drift-guard, 16 splice-error, and
9 syntax-error outcomes; 68 patches reached validation.

| family | arm | scheduled | patch results | hidden killed | regression killed | survived | apparatus in validator |
|---|---|---:|---:|---:|---:|---:|---:|
| alternate | OpenCode DeepSeek | 36 | 36 | 1 | 6 | 29 | 0 |
| alternate | Claude Sonnet | 36 | 14 | 0 | 2 | 12 | 0 |
| semantic | OpenCode DeepSeek | 120 | 119 | 65 | 26 | 28 | 0 |
| semantic | Claude Sonnet | 120 | 68 | 28 | 13 | 23 | 4 |

On the 68 semantic logical keys with a historical Claude result, OpenCode had
36 hidden kills, 13 regression kills, and 19 survivors. Claude had 28 hidden
kills, 13 regression kills, 23 survivors, and 4 apparatus rows. On the seven
capsules with Claude alternate results, both arms had 14 rows and the same
aggregate 2 regression kills / 12 survivors; historical Claude rows do not
retain sample identity, so a sample-paired alternate comparison is not licensed.

Historical source review found all 12 Claude alternate survivors correct: six
exact reference fixes and six equivalent fixes. OpenCode's survivor precision
was lower at 26/29, but its scheduled known-correct yield was much higher:
26/36 versus Claude's 12/36. Historical review found all 23 Claude semantic
survivors genuinely divergent; the OpenCode source review found all 28 genuine
semantic mutants.

Artifact cost totals were approximately $1.005 for Claude specifications and
$14.220 for Claude downstream generation, or $15.225 overall, versus OpenCode's
$0.868 exported total. This is an artifact-level cost comparison between a
Sonnet API-era run and a DeepSeek subscription-backed run, not a normalized
model-price experiment.

Claude used direct structured generation with zero tool events, so OpenCode's
agentic steps/tool calls have no Claude counterpart. Claude's missing and
apparatus rows also make its latency/throughput denominator different; zero or
unlaunched rows must not be treated as fast calls.

## Conclusions

1. **The guarded OpenCode pipeline is dependable enough for a first version.**
   It completed the exact panel with complete traces, strong write isolation,
   no credential leak, and no external-validation contamination.
2. **It generates useful alternates.** Twenty-six of 36 scheduled alternate
   slots are conservatively known-correct after external and source review.
3. **It generates useful semantic mutants.** At least 28 source-valid semantic
   mutants survived the existing test system, directly identifying capsule
   strength gaps. More valid mutants may exist among the 91 caught patches.
4. **It scales better operationally than the tested DSH deployment.** It
   produced more patches with fewer steps/tool calls, lower latency, and lower
   recorded cost, without renting a GPU.
5. **It is more reliable end to end than the historical Claude direct-splice
   path.** Claude had higher source precision among the small set of alternate
   survivors, but OpenCode produced far more usable patches and more known-good
   alternates on the full scheduled denominator.
6. **The guard is doing real work.** The model attempted shell/finalizer aliases
   and one test-tree search. Those attempts were blocked. Removing the guard or
   relying only on prompting would weaken benchmark integrity.

Recommended next step: freeze this v1 pipeline as the baseline and use it for
larger capsule-strength studies. Optimize prompts, step budgets, or model choice
only through fresh preregistered panels; do not retune these consumed outcomes.

## Evidence inventory and limitations

The verified local archive is
`miner/out/opencode-go/opencode-go-full30-complete-evidence-v1.tar.gz`:

- 58,003,504 bytes compressed;
- 3,046 regular evidence files and 727,537,401 uncompressed bytes;
- SHA-256
  `9bf38a3ed72d1f4a29cd00069583a774c766d646cec8561f9d3537df340fbd18`;
- zero excluded-path violations in archive verification;
- zero exact matches across one controller-extracted credential value and all
  3,046 selected files.

Runtime databases, auth files, caches, disposable source workspaces, config
mounts, and copied plugin files are deliberately excluded. The committed
inventory is
`docs/miner/2026-08-24-opencode-go-full-30-pilot-evidence-inventory.json`.
An earlier incomplete local archive made during packaging was removed after the
complete verified archive was created; no model or validation evidence was
deleted.

Key limitations:

- specification usefulness was checked mechanically for parseability and
  leakage, not independently scored for semantic completeness;
- only survivors received source-only review;
- source adjudication was not fully provider-blind;
- OpenCode did not expose request IDs, backend revision, sampling, or seed;
- exported cost is not the same as subscription-amortized cash cost;
- the DSH arm lacks equivalent source adjudication and complete cost/token
  telemetry;
- the historical Claude arm has smaller observed denominators and a different
  direct structured generation architecture.

## Final independent review

One fresh GPT-5.6 Luna Max Fast/priority read-only reviewer independently
reconciled the final commit, plan, production code, immutable ledgers, all
candidate/control counts, source adjudication, DSH/Claude comparisons, archive
metadata, and report wording. It found no Critical or Important issue and
returned **APPROVE**. It made no edit, build, provider call, network call, or
Git mutation.
