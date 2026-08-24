# BenchMe Qwen full 30-capsule standard-DSH pilot

Status: complete for the frozen generation and Task 5 validation gate. This
report records the immutable Qwen generation outcomes, the recovered semantic
persistence, and the fresh external-validation-v4 validation. It does not
claim that a surviving patch is substantively correct beyond the frozen hidden
oracle and regression evidence.

Date: 2026-08-24
Worktree: codex/qwen-dsh-prototype
Validation HEAD: 301a5e1ef583338ad48f41d04393efa1eeac2d5a
Generation controller identity: 99a181a6dc74ad7c20a8e6cab9cb3d4a4eec3e7b
Remote root: /opt/benchme/runs/qwen38-full30-standard-dsh-v1-19

## Executive result

The exact logical outcome store contains 186 unique terminal rows:

| family | rows | unique identities | apparatus status | attempts | retries |
|---|---:|---:|---|---:|---:|
| specification | 30 | 30 | 30 clean | 30 x 1 | 0 |
| alternate | 36 | 36 | 36 clean | 36 x 1 | 0 |
| semantic | 120 | 120 | 120 clean | 120 x 1 | 0 |
| **total** | **186** | **186** | **186 clean** | **186 x 1** | **0** |

Identity was independently checked as (family, capsule_sha, sample_index);
there were zero duplicate logical keys. All rows are structurally valid,
terminal, and apparatus_status=clean.

The v4 external validation completed for all 145 frozen structural candidates:
35 alternates and 110 semantics. Every candidate applied under its declared
base, all 145 produced a durable validation result, and there were no v4
apparatus errors or applicability failures. Candidate verdicts were:

| family | candidates | hidden phase-1 killed | regression killed | survived | unstable identity |
|---|---:|---:|---:|---:|---:|
| alternate | 35 | 2 | 9 | 24 | 0 |
| semantic | 110 | 69 | 19 | 22 | 0 |
| **total** | **145** | **71** | **28** | **46** | **0** |

survived means that the frozen oracle passed twice and no previously passing
regression test failed under this runner. It is not a human or semantic
correctness adjudication.

## Frozen treatment and safety boundary

The live generation used the founder-approved envelope:

- Image: benchme-dsh:qwen-dsh-optimized-64b4144-20260822@sha256:c3304cfddd2cd6e9d9598ebd20f3876cfcb7890881ef8d13cf542b06668e7be3
- Model: Qwen/Qwen3.8-27B, revision
  1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0
- BF16, nonthinking, vLLM 0.27.1
- DSH limits: 32 steps, 16,384 response tokens, 1,800 seconds, jobs=4,
  attempts=1, retries=0

The 108 remaining semantic executions were recovered from immutable raw
sessions, manifests, archives, and selectively extracted after-sources. The
recovery evidence records zero model reruns, zero raw-outcome overwrites, 108
created/persisted rows, 108/108 mechanically clean cases, 12 canonical hash
ordering corrections, and 10 promotions from the corrected canonical identity.

No recursive raw-result-tree copy was performed on Windows. Four family
archives were created remotely and selectively extracted:

| family archive | SHA-256 | bytes | selected regular files | skipped members |
|---|---|---:|---:|---:|
| tripwire-alternate | b855f9e669fa62793bb1d064e5787ba636818171a68a34b66c11b238109cdc98 | 46,751,638 | 48 | 7,870 |
| tripwire-semantic | 423c5365e8affe690e7a0c4a22754ce3ba1874ca465b5e980567f21b641e48bc | 93,146,072 | 96 | 15,568 |
| remaining-alternate | 275234669b4cfe45ea2a5703adb06afa835ab9b64c5c0e3df6e4c04449d3642c | 230,417,156 | 240 | 43,444 |
| remaining-semantic | 85608482596701beedb08f612eb7d60db635718d27578c6ce2a6cf363b2c37ee | 835,869,249 | 864 | 150,244 |

Totals: four immutable archives, 1,248 selected regular files, 217,126
skipped members, zero forbidden workspace writes, and zero overwritten logical
outcomes.

## Generation validity and usefulness

The 30 direct Qwen specification rows were all HTTP 200/schema-valid,
finish_reason=stop, and retry-free. The frozen leakage lint marked 25 usable
and 5 leaked; the five are excluded from any substantive specification
usefulness claim. DSH raw token fields are not available for any DSH session.

| family | model outcome | patch outcome | interpretation |
|---|---:|---:|---|
| specification | 30 completed | not measured | 25 leakage-clean; 5 leakage-excluded |
| alternate | 33 completed; 3 model-quality/validation | 35 candidate; 1 no-change | 36 mechanically clean executions |
| semantic | 108 completed; 12 model-quality/validation | 108 candidate; 10 no-change; 2 buggy-tree | 120 mechanically clean executions |
| **DSH total** | **141 completed; 15 model-quality/validation** | **143 candidate; 11 no-change; 2 buggy-tree** | **156 mechanically clean executions** |

The DSH wrapper's nonzero exit/status on quality or validation outcomes is
retained as outcome evidence, not relabelled as a tool apparatus failure. The
persisted apparatus_status and mechanical audit fields remain clean.

## External validation v4

The fresh v4 commands, run from miner/, were:

~~~
$env:PYTHONPATH=(Resolve-Path ..).Path

python patchrun.py --capsules ../docs/miner/2026-08-15-pilot-capsules.json --pilot --results miner/out/qwen-pipeline-rd/qwen38-full30-standard-dsh-v1-r17/dsh-image-amendment-v7/external-validation-v4-results.jsonl --jobs 4

python patchrun.py --capsules ../docs/miner/2026-08-15-pilot-capsules.json --candidates --manifest miner/out/qwen-pipeline-rd/qwen38-full30-standard-dsh-v1-r17/dsh-image-amendment-v7/external-validation-v4-alternate-manifest.jsonl --results miner/out/qwen-pipeline-rd/qwen38-full30-standard-dsh-v1-r17/dsh-image-amendment-v7/external-validation-v4-results.jsonl --jobs 4

python patchrun.py --capsules ../docs/miner/2026-08-15-pilot-capsules.json --candidates --manifest miner/out/qwen-pipeline-rd/qwen38-full30-standard-dsh-v1-r17/dsh-image-amendment-v7/external-validation-v4-semantic-manifest.jsonl --results miner/out/qwen-pipeline-rd/qwen38-full30-standard-dsh-v1-r17/dsh-image-amendment-v7/external-validation-v4-results.jsonl --jobs 4
~~~

The 60 dedicated controls were exactly 30 NULL=killed and 30 GOLD=survived,
with zero apparatus rows. Candidate processing also wrote 60 additional GOLD
stability observations for the 30 candidate capsules; therefore the append-only
v4 result file has 265 records, 120 control records, and 145 candidate records.
The 205 unique result IDs reflect the deliberate repeated GOLD stability
observations and are not additional candidate executions.

The v4 preflight passed 145/145 git apply --check --cached --3way checks using
temporary indexes at the actual base revision. The 35 alternate rows declare
candidate_base=parent; the 110 semantic rows declare candidate_base=gold.
All 145 candidate result rows carry the expected base, source patch hash,
derived patch hash, and dsh-recursive-diff-relative-v1 adapter. The 145
derived patch hashes match the manifest hashes and all 145 source patch hashes
match their immutable DSH evidence.

Phase accounting is exact: 71 candidates were killed by the phase-1 hidden
oracle, 74 reached phase 2, 28 of those had one or more previously passing
regressions, and 46 survived. Regression counts across the 28 regression
rows sum to 1,502 (minimum 1, median 11, maximum 580). There were zero v4
unstable-GOLD identities, zero result deviations, and zero validation/apply
errors. The historical unstable-identity contamination and v1/v2/v3
diagnostics remain in their original artifacts and are excluded from these v4
candidate verdicts.

The v4 result timestamp span is 02:40:39–03:23:51 UTC (2,592 seconds). This is
a persisted row-cadence span, not a claimed process wall time. Sum of per-case
runner total_ms is 3,232,824 ms for candidates: 1,131,360 ms alternates and
2,101,464 ms semantics. Candidate p50/p95/max are 22,239/40,650/49,377 ms
overall, 30,359/47,670/49,377 ms for alternates, and
12,068.5/39,874/48,710 ms for semantics.

The preserved historical validation identities were not overwritten:

| identity | preserved result/evidence | result SHA-256 or preflight SHA-256 |
|---|---|---|
| v1 | four apparatus control rows | 65c530527e9bd74c0e04a038d5a9f5bf964455b51140465ff47467aad5fe6621 |
| v2 | 30 NULL killed, 30 GOLD survived, 145 parent-base invalid | f327e09b304389e6b348d91385f066469b9cd14d0c9c600361b522524c48c665 |
| v3 | failed parent-base diagnostic, 42/145 apply checks | b0d7922049927698218dccdd474731704ae1e1bc72c1f063c2577b4c5675d1e2 |

## Steps, tokens, latency, throughput, and cost

Nearest-rank p50/p95 values are used below. DSH token fields are explicitly
unavailable, not estimated.

Direct specification telemetry:

| measure | sum | p50 | p95 | max |
|---|---:|---:|---:|---:|
| prompt tokens | 125,866 | 1,567 | 15,096 | 38,904 |
| completion tokens | 3,958 | 108 | 248 | 369 |
| total tokens | 129,824 | 1,645 | 15,204 | 39,059 |
| latency (ms) | 163,797.2485 | 3,786.5472 | 15,965.8413 | 16,562.1427 |

DSH case telemetry:

| family | wall-ms sum | wall p50/p95/max | steps sum, p50/p95/max | tool calls sum | DSH tokens |
|---|---:|---|---:|---:|---|
| alternate (36) | 9,181,441 | 180,689 / 868,404 / 901,132 | 629, 15 / 32 / 32 | 708 | null for 36/36 |
| semantic (120) | 34,334,906 | 209,578 / 726,816 / 1,330,690 | 1,592, 11 / 29 / 32 | 1,841 | null for 120/120 |
| **DSH total (156)** | **43,516,347** | **202,279 / 775,604 / 1,330,690** | **2,221, 12 / 32 / 32** | **2,549** | **null for 156/156** |

All 156 DSH sessions have one raw session file (375,682,582 bytes total) and
zero retries. DSH provider input/output/total token fields and DSH billed
cost are null.

Recorded jobs=4 batch timing:

| batch | cases | elapsed | batch rc | persistence |
|---|---:|---:|---:|---:|
| tripwire alternate | 6 | 767.1034096 s | 2 | 6 |
| tripwire semantic | 12 | 1,505.7453124 s | 2 | 12 |
| remaining alternate | 30 | 2,765.6641166 s | 2 | 30 |
| remaining semantic | 108 | null; SSH disconnected after remote completion evidence | 255 locally / 2 remotely | 108 recovered |

The first three recorded batch windows total 5,038.5128386 seconds and have a
derived warm-GPU cost of $3.205054 at the previously used $2.29/GPU-hour
input. Exact full-run elapsed time, billed Lambda/GPU cost, and total warm cost
are null because the remaining-semantic SSH connection reset before a reliable
end timestamp. The last remote progress timestamp gives only a lower-bound
window, not an observed billing interval.

## Claude comparison and limits

The frozen Claude/Sonnet artifact is
docs/miner/2026-08-19-qwen-paired-alternate-specs.json, SHA-256
b0e393c19133f68b8420cf9e1b27c92cc9081d0a653efb18f5edbcbb07bb7cf6. It
contains 30 source rows, 20 loader-eligible rows, and 18 alternate-callable
rows, giving the same 36-slot alternate contract as the Qwen arm.

| apples-to-apples field | Qwen evidence | Claude evidence |
|---|---|---|
| frozen source rows | 30 | 30 |
| callable alternate slots | 36 scheduled DSH logical rows; 35 non-empty structural patches | 36 contract slots, no execution result rows |
| runtime/token/latency | measured for Qwen specs; DSH tokens null | null; source artifact has no runtime trace |
| hidden/regression quality | v4 evidence above | null |
| price/billed GPU cost | DSH billed cost null | null |

The Claude artifact is repository-attributed to the frozen Sonnet generation
contract, not a runtime trace. Its historical semantic patch material has a
different denominator and is not pooled with this 120-case Qwen semantic arm.
Consequently there is no defensible Claude-vs-Qwen quality, latency, throughput,
token, or cost ratio in this evidence set; those cells remain null rather than
being inferred.

## Evidence hashes and service state

Fresh v4 evidence:

- alternate manifest:
  4f85d1089c731515e5111ae6ef2f8ae248aeb124deacd67c92cc7b0e27d6c548
- semantic manifest:
  0caf8f6305bd679df85bccd40a0c1b0d590155dbeeb91fbef8a13ed4c3acf287
- preflight:
  722a043fef2a81cf0610b28a1d2cf39e1ea64115af8bb8195bed3e020f9722ea
- provenance:
  bad8d033fdc03ffff8d51ec3cd5622dde2ef190f6c979023099bcf7f1d9ee86a
- append-only results:
  2c456eb8c4bd15478a7174cde37545c06235d4ac43a4de07a0b4c47fcf6ccb94

Recovery evidence:

- canonical-hash-recovery-v1/root-cause.json:
  bd77b4f07c621806a4fb0a820620f023cda397a44179d901f52b2fae8ac6741c
- canonical-hash-recovery-v1/persistence.json:
  fb1da584daf169a6d4a17bb8c9826e38b5fb5945b3371763c93951518ea28978
- audits/remaining-semantic.json:
  999058a49c0f968d961ad20f98354530716fc4fe70ebdee8d149fccb9c915ce7
- canonical-hash-recovery-v1/recover_remaining_semantic.py:
  3dac0768051920e6ef30bd39ba13eca4a1b1bc56e935b8bedbaf48a61340c1ab

At final verification, the Qwen container, DSH containers, private network,
and tunnel are stopped/absent; Lambda remains running. No endpoint was polled
for this report, no model call was made during validation or recovery, and no
prompt, setting, or model outcome was changed.

## Focused verification and limitations

Focused verification run for this gate:

- python -m pytest miner/tests/test_patchrun.py -q: 67 passed, 1 skipped
- node --test ops/dsh/tests/full-pilot-contract.test.mjs: 5 passed, 0 failed
- python -m py_compile miner/patchrun.py miner/quarters.py: passed
- git diff --check: passed

The v4 tests are external patch-runner evidence. The 46 survivors are not a
claim that Qwen supplied the intended fix, that the patch is maintainable, or
that the hidden oracle is complete. Direct Qwen specification substantive
quality remains unmeasured beyond the frozen leakage filter. DSH token
telemetry is unavailable, exact remaining-semantic wall time is unavailable,
and no apples-to-apples Claude runtime trace exists.
