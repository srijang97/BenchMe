# Task 1 Report: Freeze the Matched OpenCode Census Schedule

Date: 2026-08-26
Branch: `codex/opencode-go-census-v1`
Worktree: `C:\Users\Srijan\Documents\BenchMe\.worktrees\opencode-go-census-v1`

## Scope and inputs

Implemented the identity-only matched schedule freezer and builder. The locked
source artifacts were read without modification:

- Census: `docs/miner/2026-08-20-census-capsules.json`
  - SHA-256: `07125058d09b72c93f85d69611a7b6a8630cc81b64e6337f1248bf9d5e9a22e6`
- Claude manifest: `C:\Users\Srijan\Documents\BenchMe-main\miner\out\patches-2026-08-20-census-capsules\manifest.jsonl`
  - Required/observed SHA-256: `c02b7ff201912d61bae32900af679fed5ac1a0b540cd505f1386b4c66b4430ed`

The derivation preserves census order, validates capsule membership and
manifest families, rejects invalid or duplicate semantic identities, assigns
alternate indices by per-capsule manifest order, and assigns semantic indices
by the frozen four-angle order. The serialized projection contains identities,
parent/source-row provenance hashes, source artifact hashes, counts, and the
canonical schedule hash only. It does not copy Claude patches, prompts,
specifications, costs, results, validation, or adjudication fields.

## RED

The required identity test was written before the production module. Command:

```text
python -m pytest miner/tests/test_opencode_census_schedule.py -q
```

Observed output:

```text
ImportError while importing test module ...
E   ModuleNotFoundError: No module named 'miner.opencode_census_schedule'
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.08s
EXIT_CODE=1
```

Expected reason: the production schedule module did not yet exist.

The builder CLI also received a separate RED subprocess test. Before the
wrapper bootstrap was added, it failed with:

```text
E   ModuleNotFoundError: No module named 'miner'
1 failed, 4 passed in 0.46s
EXIT_CODE=1
```

## GREEN and independent artifact recount

Final focused test command:

```text
python -m pytest miner/tests/test_opencode_census_schedule.py -q
```

Output:

```text
.....                                                                    [100%]
5 passed in 0.49s
EXIT_CODE=0
```

Static compilation:

```text
python -m py_compile miner/opencode_census_schedule.py ops/opencode/build_census_schedule.py
```

Output: no diagnostics; exit code 0.

Builder invocation used the explicit read-only Claude manifest path:

```text
python ops/opencode/build_census_schedule.py --capsules docs/miner/2026-08-20-census-capsules.json --claude-manifest C:/Users/Srijan/Documents/BenchMe-main/miner/out/patches-2026-08-20-census-capsules/manifest.jsonl --output docs/miner/2026-08-26-opencode-go-census-schedule.json
```

Output:

```json
{"counts": {"alternate": 264, "semantic": 1266, "spec": 322, "total": 1852}, "output": "docs\\miner\\2026-08-26-opencode-go-census-schedule.json", "schedule_sha256": "b8ca0b500fb868de9b9b896a9a8c0a83d38def38989bce3e78a535f06db673bc"}
```

A separate stdlib-only process re-read the artifact, removed its recorded
`schedule_sha256` field, recomputed the canonical unsigned hash, and asserted:

- 322 capsules;
- 322 spec, 264 alternate, 1,266 semantic, 1,852 total logical rows;
- 1,852 unique logical identities;
- exact census and Claude manifest source hashes;
- no `patch_path`, `cost_usd`, `prompt_sha256`, `validation_reason`,
  `why_wrong`, `raw_text`, `final_text`, or adjudication field names.

Independent output:

```json
{"artifact_bytes": 426088, "capsules": 322, "counts": {"alternate": 264, "semantic": 1266, "spec": 322, "total": 1852}, "schedule_sha256": "b8ca0b500fb868de9b9b896a9a8c0a83d38def38989bce3e78a535f06db673bc"}
```

The builder was rerun against the existing artifact and returned the same
counts and hash without overwriting different bytes.

## Files changed

Implementation commit changed only the four assigned paths:

- `miner/opencode_census_schedule.py`
- `miner/tests/test_opencode_census_schedule.py`
- `ops/opencode/build_census_schedule.py`
- `docs/miner/2026-08-26-opencode-go-census-schedule.json`

This report is the separately assigned report path:

- `.superpowers/sdd/2026-08-26-opencode-go-census/task-1-report.md`

No file under `BenchMe-main` was modified.
At the final read-only check, `BenchMe-main` already contained unrelated
untracked `miner/ox_probe.py`, `miner/ox_reliability.py`,
`miner/ox_sizeprobe.py`, and `miner/ox_summary.py`; this task did not touch
those paths.

## Commits

- `2f941c4` — `feat: freeze matched OpenCode census schedule`
- The report is committed in the follow-up documentation commit created after
  this report was written; its hash is returned with delivery.

## Self-review

- Source hashes are checked before parsing either locked artifact.
- Census rows are checked for exact count, header count agreement, lowercase
  capsule/parent identities, duplicate capsule identities, and preserved order.
- Manifest families are fail-closed to `operator`, `alternate`, and `semantic`;
  unknown capsules, invalid semantic angles, non-null non-semantic angles, and
  duplicate semantic identities are rejected.
- Alternate and semantic rows are projected into the exact requested matched
  counts; operator rows never enter the schedule.
- Canonical JSON uses sorted keys, compact separators, UTF-8, and a final
  newline. `schedule_sha256` is the hash of the unsigned canonical payload,
  allowing the artifact to carry a verifiable self-hash without a circular
  digest.
- The builder requires an explicit `--claude-manifest` path, is write-once for
  differing artifacts, and supports direct script invocation through the same
  repository-root bootstrap used by existing OpenCode wrappers.
- `git diff --cached --check` and `git diff HEAD^ HEAD --check` both exited 0.
- Final committed worktree status was clean on the requested named branch.

## Concerns

No material correctness concerns remain for Task 1. The repository-wide suite
was intentionally not run because the governing census plan explicitly forbids
a broad full-suite run; the required focused tests and static/artifact checks
were run instead. Multi-agent support is disabled in this session, so the
review recorded here is a self-review rather than an independent subagent
review.
