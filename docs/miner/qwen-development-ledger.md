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

## Checkpoint 2026-08-20T04:01:22Z — committed pre-registration and first host gate

This checkpoint appends later evidence; it does not rewrite the earlier pre-commit
boundary. The pre-registration and Agent Log were committed as `18a7643` before the
first SSH command. Fresh controller verification then passed `608` tests with one
known privilege-dependent skip; the exact Qwen dry-run planned `186` calls, executed
zero, created no experiment output path, and left only the founder-owned `.codex/`
untracked.

The first read-only SSH attestation succeeded and observed:

| field | observed value |
|---|---|
| architecture / OS | `aarch64`; Ubuntu `24.04` |
| GPU | NVIDIA GH200 480GB; `97871 MiB` visible total memory |
| NVIDIA driver | `580.105.08` |
| host CUDA toolkit | `12.8` |
| Docker server / architecture | `29.2.1`; `aarch64` |
| root filesystem | `3.9T` total, `3.9T` available at observation time |
| noninteractive sudo | available |
| pinned image before build | absent |
| pinned vLLM source checkout before build | absent |
| evidence directory before build | absent |
| named server container before build | absent |

Only the six reviewed operations scripts were copied, hash-verified, installed under
`/opt/benchme/ops/qwen`, and removed from the temporary upload directory. No BenchMe
repository, prompt, test, capsule, manifest, patch, generation, or secret was copied.

The first build command followed the committed runbook and failed immediately:

```text
bash /opt/benchme/ops/qwen/build_vllm_gh200.sh
mkdir: cannot create directory '/opt/benchme/qwen-evidence': Permission denied
```

Post-failure inspection confirmed that the evidence directory, vLLM checkout, and
pinned image were still absent. Therefore no builder pull, vLLM clone, image build,
model download, endpoint call, smoke result, or paid generation occurred. The failure
is classified as an apparatus defect: the runbook invoked an unprivileged shell while
the scripts intentionally own state below root-controlled `/opt`. Systematic debugging
and tests-first correction are in progress; the stale installed scripts must not be
retried until the reviewed privilege-contract fix is committed and reinstalled.

## Checkpoint 2026-08-20 — reviewed privilege-contract correction

Luna reproduced the live failure under tests before changing production artifacts.
Commit `701aba1` made all six scripts fail before mutation unless invoked as root and
changed every runbook script command to noninteractive `sudo -n bash`. The RED run was
`2 failed, 18 passed`; GREEN was `20 passed`; the then-current full suite was
`610 passed, 1 skipped`.

Independent Gemini security/operations review returned `CHANGES_REQUIRED`: root-owned
mode `0700/0600` evidence would make the documented unprivileged `scp` allowlist
unreadable. This was accepted as an apparatus blocker, not waived. Luna added another
failing test first and committed `2fcb194`, which requires a numeric sudo-caller GID,
keeps the evidence directory `root:<operator-group>` mode `0750`, makes only allowlisted
`.txt` evidence `root:<operator-group>` mode `0640`, and keeps the unallowlisted build
`.log` root-only mode `0600`. The second RED run was `3 failed, 20 passed`; GREEN was
`23 passed`; the full suite was `613 passed, 1 skipped`; all Bash syntax and diff checks
passed. Gemini's scoped re-review returned `APPROVE_FOR_REINSTALL` with no new blocker.

No remote retry occurred during these corrections. The six installed scripts from the
earlier commit remain stale until their local/remote hashes are re-verified against
`2fcb194`.

## Checkpoint 2026-08-20T04:16:41Z — first privileged build attempt

After Gemini returned `APPROVE_FOR_REINSTALL`, all six remote scripts were replaced and
verified byte-for-byte against local commit `2fcb194`. The new unprivileged guard exited
before mutation as designed; `sudo` propagated numeric operator GID `1000`; evidence,
source, and pinned image were absent before the privileged retry.

The privileged build passed the architecture, driver, and CUDA 13 compatibility gate.
It pulled the ARM64 builder
`pytorch/manylinuxaarch64-builder@sha256:4c06d37c1aa8542fba4233a8dfd12af2e2675e98db10fa6f340a3cde9f2754ae`
and cloned a clean vLLM checkout at exact commit
`6e448d0ea9bf3d88d898b65449ca6dc2aec170ac`. The group-scoped evidence contract also
worked: the failed build evidence is `root:ubuntu` mode `0640` and readable through the
operator account; the build log remains outside the allowlist.

The Docker build then failed from `04:16:41Z` to `04:18:20Z` before producing the pinned
BenchMe image:

```text
/bin/sh: apt-get: command not found
Dockerfile:140
status=failed
```

Root-cause evidence from the exact pinned source is unambiguous: its Dockerfile defaults
`BUILD_OS=ubuntu`, but instructs operators to set `BUILD_OS=manylinux` with a manylinux
base. Its own ARM64 CUDA 13 release command pairs
`--build-arg BUILD_OS=manylinux` with
`pytorch/manylinuxaarch64-builder:cuda13.0`. The pulled builder exposes `dnf`, not
`apt-get`. The committed BenchMe script set the manylinux base but omitted the paired
build-OS argument, causing the wrong package-manager branch. This is an apparatus recipe
defect. The image remains absent; no model download, endpoint, smoke, or generation call
occurred. A tests-first one-argument correction is in progress and must be reviewed before
another build retry.

## Checkpoint 2026-08-20 — reviewed manylinux build-OS correction

Luna added the build-OS contract tests first (`2 failed, 23 passed`) and committed the
minimal correction as `fb0362d`: declare immutable `BUILD_OS=manylinux`, record it in
build evidence, and pass it to Docker through the declared variable. The runbook now pins
the build OS beside the unchanged ARM64 CUDA 13 builder. No other builder, vLLM, CUDA,
architecture, parallelism, target-image, model, or serving setting changed. GREEN was
`25 passed`; the full miner suite was `615 passed, 1 skipped`; all Bash syntax and diff
checks passed. Independent Gemini review returned `APPROVE_FOR_REINSTALL` and found no
likely blocker introduced by the change.

No retry occurred during this correction. The remote build script remains stale until all
six installed-script hashes are re-verified against local `fb0362d`.

## Checkpoint 2026-08-20T04:24:08Z — native build completed; wheel-size gate failed

All six remote scripts were reinstalled from commit `fb0362d` and matched their local
SHA-256 hashes before the next privileged retry. The corrected Docker invocation used
`build_os=manylinux`, the unchanged ARM64 CUDA 13 builder, and the exact clean vLLM
commit `6e448d0ea9bf3d88d898b65449ca6dc2aec170ac`. The build passed the former package-
manager failure, completed all `452/452` native CUDA/C++ objects, completed Rust
compilation, linked the extension modules, and assembled the Python wheel.

The attempt ran from `04:24:08Z` to `04:56:27Z` and then failed at the pinned vLLM
Dockerfile's packaging-size check:

```text
Not allowed: Wheel dist/vllm-0.27.1-cp38-abi3-linux_aarch64.whl is larger
(579.70 MB) than the limit (500 MB).
Dockerfile:594
status=failed
```

The largest uncompressed members reported by the gate were the CUDA 13 native modules:
`_vllm_fa3_C.abi3.so` at `1023.84 MB`, `_vllm_fa2_C.abi3.so` at `389.42 MB`, and
`_C_stable_libtorch.abi3.so` at `357.37 MB`. The pinned BenchMe image is still absent.
The host retained about `3.8T` free space after the failed attempt. No model was
downloaded, no endpoint was started, and no inference or paid generation call occurred.

This is currently classified as an apparatus packaging-gate failure, not a compiler or
GH200 runtime failure. The build settings remain frozen while Luna verifies the exact
pinned-upstream release control for this size check and implements a tests-first change
only if upstream evidence justifies narrowly disabling the packaging check for the
private digest-pinned image. Any correction requires independent review and remote hash
verification before another retry.

## Checkpoint 2026-08-20 — reviewed wheel-gate correction and successful image build

Luna verified that pinned upstream `docker/Dockerfile:588-599` labels this as the CUDA 13
wheel-size check for artifacts uploaded to PyPI, declares `ARG RUN_WHEEL_CHECK=true`, and
gates only `.buildkite/check-wheel-size.py`. That script only compares wheel byte size to
the configured `500 MB` threshold. Luna added focused RED tests (`2 failed, 25
deselected`) and committed `ee58943`, which declares and records
`RUN_WHEEL_CHECK=false` and passes that exact build argument for the private container
image. Focused GREEN was `2 passed`; the Qwen operations suite was `27 passed`; Bash and
diff checks passed. The controller independently ran the full miner suite with
`617 passed, 1 skipped`.

Gemini independently reviewed the exact patch and pinned upstream controls and returned
`APPROVE_FOR_REINSTALL`, with no critical or important finding. The reviewer confirmed
that compilation, wheel assembly and checksum, source/commit and architecture gates,
image identity evidence, networking boundary, and later serving preflight remain active.

All six remote scripts were then reinstalled from commit `ee58943`, matched their local
SHA-256 hashes, and the temporary upload was removed. The cached retry ran from
`05:03:33Z` to `05:08:55Z`, reused the completed compile layers, and succeeded:

```text
run_wheel_check=false
image_id=sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9
repo_digest=benchme/vllm-gh200@sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9
status=success
```

Independent inspection reports Linux `arm64` and image size `9497378858` bytes. The
image exists locally under the frozen tag; no model had been downloaded and no server or
inference had run at this checkpoint.

## Checkpoint 2026-08-20T05:09:29Z — preflight hard stop on incomplete help mode

The first image preflight inspected the exact successful image and then failed before
model start:

```text
ERROR: pinned image does not advertise required flag: --language-model-only
status=failed
```

The evidence records the expected source/model revisions, ARM64 image architecture, and
the exact image ID and repository digest above. No named server container, model download,
endpoint, or inference followed the failure.

Read-only diagnosis against the exact pinned source shows that `--language-model-only`
does exist in `vllm/engine/arg_utils.py` and that vLLM 0.27.1 explicitly documents
`vllm serve --help=all` for the full argument list. The committed preflight instead uses
ordinary `--help`, which omits grouped engine arguments. Running the image with
`--help=all` exposes `--language-model-only`, `--reasoning-parser`, and
`--enable-per-request-metrics`. The structured-output child setting requires separate
validation because full help advertises the parent `--structured-outputs-config` JSON
argument and its default `enable_in_reasoning=False`, while pinned upstream documentation
also describes the dotted child form. The serving hard stop remains active while Luna
performs tests-first diagnosis; no help gate will be weakened without independent review.

## Checkpoint 2026-08-20 — reviewed semantic preflight correction

Luna first committed `f218f72` to query `vllm serve --help=all`. Controller review
rejected that commit as incomplete before remote installation: live full help exposes
three direct flags and parent `--structured-outputs-config`, but intentionally does not
render the dotted child `--structured-outputs-config.enable_in_reasoning`. The unchanged
fourth literal grep would therefore have produced another false hard stop.

Luna accepted the finding and added a regression test reproducing the exact pinned live
parent/child distinction. Follow-up commit `14d8e5c` checks the three direct flags plus
the parent in full help, then runs the exact OpenAI serve parser with the exact dotted
launch form in an ephemeral `--pull=never --network none` container with no model argument
or cache mount. The gate requires a real `StructuredOutputsConfig` and strict boolean
`enable_in_reasoning is True`. The actual launch syntax and text-only boundary remain
unchanged.

RED was `1 failed, 29 deselected`; focused GREEN was `2 passed, 28 deselected`; the Qwen
suite was `30 passed`; the full miner suite was `620 passed, 1 skipped`; all six Bash
scripts and diff checks passed. Independent Gemini review of `f218f72` plus `14d8e5c`
returned `APPROVE_FOR_REINSTALL` with no critical or important finding.

All six scripts were reinstalled and hash-matched against `14d8e5c`. The live preflight
ran from `05:31:29Z` to `05:31:59Z` and passed against image
`sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`.
Its evidence records:

```text
structured_outputs_parser=StructuredOutputsConfig(... enable_in_reasoning=True) + True
container_state=absent
status=success
```

## Checkpoint 2026-08-20T05:32:32Z — server ready; smoke CLI hard stop

The reviewed start script created only named container `benchme-qwen38` with loopback
publish `127.0.0.1:8000:8000`. Its evidence records the frozen image/source/model
identities, semantic structured-output parser proof, container ID, and `status=started`.
Runtime logs independently confirm:

- vLLM `0.27.1`, model `Qwen/Qwen3.8-27B`, exact frozen revision, BF16, served alias
  `benchme-qwen3.8-27b-bf16`, and maximum model length `131072`;
- `language_model_only=True`, all multimodal modality limits set to zero, and text-only
  mode active;
- reasoning parser `qwen3` and `enable_in_reasoning=True` in the engine config;
- checkpoint size `51.75 GiB`, 18/18 shards loaded, model memory `50.22 GiB`;
- `33.69 GiB` KV cache, `530314` KV tokens, and estimated `4.05x` concurrency at the
  full 131072-token request length;
- model download `28.02 s`, model load `34.12 s`, engine warmup `90.85 s`, no OOM;
- `/version`, `/v1/models`, and `/metrics` reachable through the local SSH tunnel with
  the exact expected version, alias, root repository, and context length.

The first documented smoke command then failed locally in argparse before constructing a
provider or making any endpoint call:

```text
qwen_probe.py: error: unrecognized arguments: --recipe ... --experiment-id ...
```

Diagnosis found a preregistration/apparatus mismatch. The implemented `synthetic`
subcommand is local generated-string round-trip only and accepts no live recipe or
experiment ID. The live `longest` subcommand requires `--alternate-specs` and
`--tokenizer-counts`, but the preregistered command omits both, and no real immutable
tokenizer-count artifact exists yet. No generation call has run. The healthy endpoint
remains idle while Luna performs a tests-first repair; the controller will not bypass the
missing measured context gate or improvise unregistered smoke inputs.

## Checkpoint 2026-08-20T08:32:37Z — Fable contract frozen; tokenizer implementation reviewed

The permanent Fable Council seat reviewed the live-state mismatch and issued the binding
recovery contract. Commit `820bd90` freezes that contract in the design and execution
plan; commit `ecaf130` freezes its RED tests. The contract requires:

- exactly one optionless, local-only `python miner/qwen_probe.py synthetic` run;
- tokenize-only measurement of every unique eligible payload under both exact recipe
  hashes before generation, with `/version` and `/v1/models` identity checks first;
- one no-overwrite preregistration artifact at
  `docs/miner/2026-08-20-qwen-tokenizer-counts.json`, covering the exact two maps and all
  `(family,prompt_sha256)` identities;
- the approved eleven-field tokenizer hash input, plus a separate post-commit whole-file
  hash recorded only in this ledger and `docs/AGENTS_LOG.md`;
- an all-payload `count + 65536 <= 131072` gate before provider construction;
- six live smoke calls only after the artifact commit: the longest `spec`, `semantic`,
  and `alternate` payload under each of the nonthinking and thinking recipes;
- no adaptation of prompts, recipes, eligibility, output budget, or predictions after
  observing outcomes.

Luna implemented the tokenize-only artifact generator without any live request. Its
focused suite is `16 passed`; the combined contract suite is `31 passed` with only three
intentional Task 3 RED failures. Gemini found one Important route defect: the vLLM
tokenizer endpoint is root `/tokenize`, not `/v1/tokenize`. Luna reproduced it test-first,
corrected exactly the production route and expectation, and Gemini returned `ADDRESSED`
with no new Critical or Important finding. The endpoint remains idle and no Qwen
generation call has occurred. Task 3 smoke-runner integration and the independent
documentation alignment are now proceeding in disjoint Luna scopes.

## Checkpoint 2026-08-20T09:33:42Z — reviewed smoke/tokenizer code committed

Commit `4474f089242159dd59d8aa83b2b2493554d1c068` contains exactly the reviewed
tokenizer creator, smoke loader/controller, their two test files, and the three aligned
documentation files. The live tokenizer artifact, this ledger, `docs/AGENTS_LOG.md`,
founder-owned `.codex/`, and test temporary output were excluded.

The final implementation now:

- derives all 186 logical prompts through one frozen production path and proves 30 spec,
  120 semantic, 36 alternate, and 168 unique `(family,prompt_sha256)` identities;
- refuses existing output before network, checks `/version` and `/v1/models`, uses root
  `/tokenize` only, never calls chat completions, and writes only after all measurements
  validate;
- binds both exact recipe hashes, the exact eleven-field tokenizer digest, both complete
  maps, canonical identity order, and deterministic byte replay;
- exposes the exact validated identity-response bodies reversibly on successful CLI
  stdout, without embedding them, a host, or a whole-file hash in the artifact;
- loads and gates every eligible identity before provider construction, then persists all
  three family-longest selections before the first generation call;
- records a failed family attempt, stops later families immediately, emits a structured
  stop, and returns nonzero so the second recipe cannot run after the first recipe fails;
- keeps `synthetic` optionless, generated in memory, local-only, and write-free.

Luna used RED-first fixes for the exact tokenizer digest, hard-stop propagation, pinned
non-selected recipe hash, explicit unknown status, shared eligibility derivation, and raw
identity evidence. Final controller evidence is `49 passed` focused and `653 passed, 1
skipped` across `miner/tests`; `git diff --check` passed. Gemini returned
`APPROVE_FOR_CODE_COMMIT`. Fable's component and whole-diff reviews found and then
re-reviewed the same issues; its final verdict is also `APPROVE_FOR_CODE_COMMIT` with no
remaining finding. No `/tokenize` request and no Qwen generation request has yet occurred.

## Checkpoint 2026-08-20T09:39:04Z — tokenizer artifact measured and committed

The one permitted optionless local synthetic command had already run exactly once during
the final pre-commit verification against the bytes subsequently committed in `4474f08`.
It exited `0`, emitted valid UTF-8 JSON round trips containing Unicode, quotes,
backslashes, and triple backticks, and made no environment read, write, endpoint, or model
call. It was not repeated.

At `2026-08-20T09:34:42Z`, the endpoint again reported vLLM `0.27.1`, the exact served
alias and repository, and model length `131072`. The pinned container was running on host
loopback only; the GH200 reported `86990 / 97871 MiB` used and 0% utilization. The explicit
72-hour stop-loss is `2026-08-23T09:34:42Z` if this deployment does not progress to its
committed evidence gate.

The exact reviewed tokenize-only command then made two identity GETs and 336 root
`/tokenize` POSTs: 168 unique identities under each of the nonthinking and thinking maps.
It made no `/v1/chat/completions` request. The artifact was exclusively created at
`2026-08-20T09:35:22.391379Z`, only after every response passed count/list validation.
The exact identity bodies that gated creation were:

```json
{"version":"0.27.1"}
{"object":"list","data":[{"id":"benchme-qwen3.8-27b-bf16","object":"model","created":1787218523,"owned_by":"vllm","root":"Qwen/Qwen3.8-27B","parent":null,"max_model_len":131072,"permission":[{"id":"modelperm-a835228f9d2aeb14","object":"model_permission","created":1787218523,"allow_create_engine":false,"allow_sampling":true,"allow_logprobs":true,"allow_search_indices":false,"allow_view":true,"allow_fine_tuning":false,"organization":"*","group":null,"is_blocking":false}]}]}
```

Their SHA-256 values are respectively
`87223cbc5331882e3193d819017b91a0adf0b43fb73e8a742cce75e166303194` and
`04e5545a207405a83929db2beb93ec632f9f2902e0dfd666730718a049815174`.

Strict post-measurement loading proved 186 logical payloads and 168 complete identity
rows in each map. Nonthinking input counts range from 481 to 39112, leaving at least
26424 tokens after the fixed 65536-token output reservation. Thinking counts range from
521 to 39152, leaving at least 26384 tokens. Both all-payload context gates pass. The
worst prompt hash in both maps is
`688914bc2508c8a5e937f13e91129c4334a7c18e027eb36246c2c597ff978a1d`.

Commit `2e56a76a3abe08fdcd38dc56850ef0d8888bc243` contains exactly
`docs/miner/2026-08-20-qwen-tokenizer-counts.json`; its commit timestamp is
`2026-08-20T10:38:36+01:00`. Re-reading the 60212 committed blob bytes gives whole-file
SHA-256 `6cdfd08805a1c0537775c0cf3517decea346de0b36273b74f3e7c4c91038f1af`.
The embedded eleven-field tokenizer identity digest is
`7452d434d3e17ffb653c385435c8378f20122174c5fbb001f87d5f15678ff62d`.
No Qwen generation request has occurred; the artifact commit therefore precedes every
future smoke `calls.jsonl` row.

## Checkpoint 2026-08-20T09:41:57Z — first longest invocation stopped before provider construction

The exact nonthinking longest command exited `1` during local artifact loading, before
`_runtime_provider`, experiment creation, or any endpoint call:

```text
ProbeError: payload must be a PromptPayload or mapping
nonthinking_exit=1
```

The thinking invocation was therefore not started. Both preregistered experiment
directories remain absent and no smoke `calls.jsonl` exists. Bounded server logs contain
only the prior successful `/tokenize` requests and no chat-completion request.

Diagnosis is an apparatus-only script import-identity defect introduced by the reviewed
shared-derivation correction: running `miner/qwen_probe.py` as `__main__` and then importing
`qwen_tokenizer_counts` caused the latter's absolute fallback to import a second
`qwen_probe` module. The canonical builder returned that second module's `PromptPayload`
class, which the script module correctly but incompatibly rejected. No prompt, recipe,
eligibility rule, token budget, prediction, artifact byte, or model outcome is changed or
interpreted. The artifact and its commit remain valid. A RED subprocess regression and
minimal module-alias repair are required before the same frozen command may be retried.

## Checkpoint 2026-08-20T09:57:12Z — nonthinking v2 persisted transport apparatus and stopped

The reviewed script-identity repair was committed as
`3b6568e6687faabde1d7773c15bc36aa0641b037`; its real subprocess regression passed,
the full miner suite passed `653` tests with one skip and the consumed standalone
synthetic CLI test deliberately deselected, and both Gemini and Fable returned
`APPROVE_FOR_RETRY`.

The exact nonthinking v2 command then reached the provider and persisted one `spec`
attempt before the hard stop. No semantic or alternate request was sent, and the thinking
arm was not started. The immutable attempt identity is:

```text
experiment_id=qwen38-longest-nonthinking-v2
run_id=d53b2226-a239-4ccf-b5e8-de402f700f7b
request_id=f219a0a7-d29e-4e4b-bca4-8fba10cee9c4
http_request_id=87cfcb8c-68b3-42a3-b129-755317f208f5
timestamp=2026-08-20T09:55:36.504650+00:00
family=spec
prompt_sha256=c980a4f72a07fa926777dddb4cf5d543ae7cba96e80e1af119ad6049599f540c
http_status=404
error_type=HTTPError
error_text={"detail":"Not Found"}
failure=apparatus
outcome=apparatus
inference_reason=http_404
finish_reason=null
prompt_tokens=null
completion_tokens=null
total_tokens=null
raw_response_sha256=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
```

The server access log independently records exactly `POST /v1 HTTP/1.1` with `404 Not
Found`; it records no `/v1/chat/completions` request. This is a transport apparatus result,
not a model-quality or format result: `BENCHME_QWEN_BASE_URL` and the runbook correctly
name a base URL ending in `/v1`, while both probe and production generation passed that
value into the Qwen client's explicit full-endpoint parameter. The client therefore posted
to `/v1` instead of appending `/chat/completions`. The v2 nonthinking ID is now consumed
and must not be overwritten or reused. No fix, new ID, prediction version, artifact change,
or retry is authorized until Fable issues the requested binding recovery decision.

## Checkpoint 2026-08-20T11:05:35Z — v2 transport apparatus recorded; v3 retry pre-smoke

The persisted v2 evidence is the exact single-row calls ledger at:

`miner/out/inference/qwen38-longest-nonthinking-v2/runs/d53b2226-a239-4ccf-b5e8-de402f700f7b/calls.jsonl`

It is `2213` bytes with SHA-256
`04081c9b99e78c7d88351342b50de12276f24cc0dd1654dbe53ce48b10fced3f`. The exact row
is:

```
{"angle":null,"attempt":1,"capsule_sha":"0ca1cf2649fc2f0d7fa795a65d9c84aef62ef462","client_request_started_at":"2026-08-20T09:55:36.504650+00:00","client_ttft_ms":null,"completion_tokens":null,"cuda_version":null,"decode_ms":null,"downstream_manifest_key":null,"downstream_manifest_path":null,"driver_version":null,"elapsed_ms":231.07390000950545,"engine":"vLLM","engine_version":"0.27.1","error_text":"{\"detail\":\"Not Found\"}","error_type":"HTTPError","experiment_id":"qwen38-longest-nonthinking-v2","failure":"apparatus","family":"spec","finish_reason":null,"http_request_id":"87cfcb8c-68b3-42a3-b129-755317f208f5","http_status":404,"inference_reason":"http_404","max_tokens":65536,"mean_itl_ms":null,"min_p":0.0,"model_repository":"Qwen/Qwen3.8-27B","model_revision":"1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0","outcome":"apparatus","precision":"BF16","presence_penalty":1.5,"prompt_sha256":"c980a4f72a07fa926777dddb4cf5d543ae7cba96e80e1af119ad6049599f540c","prompt_tokens":null,"quantization":null,"queue_ms":null,"raw_path":"miner/out/inference/qwen38-longest-nonthinking-v2/runs/d53b2226-a239-4ccf-b5e8-de402f700f7b/raw/e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.txt","raw_response_sha256":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855","raw_response_text":"","reasoning_content":null,"reasoning_content_compatibility":false,"reasoning_effort":null,"reasoning_text":"","reasoning_tokens":null,"recipe_hash":"5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80","repetition_penalty":1.0,"request_id":"f219a0a7-d29e-4e4b-bca4-8fba10cee9c4","requested_concurrency":1,"retry_count":0,"run_id":"d53b2226-a239-4ccf-b5e8-de402f700f7b","schema_sha256":"4fc70f1342165ea3dea56f1ba64a71c24237a8ae2a0a6c32d9084d85d9657864","schema_version":1,"seed":0,"served_model_alias":"benchme-qwen3.8-27b-bf16","server_batch_size":null,"server_request_id":null,"server_ttft_ms":null,"server_version":null,"structured_output_mode":"json_schema","temperature":0.7,"tensor_parallel_size":null,"thinking_mode":false,"timestamp":"2026-08-20T09:55:36.504650+00:00","tokens_per_second":null,"top_k":20,"top_p":0.8,"total_tokens":null,"validation_ok":null,"validation_reason":null}
```

The referenced raw response is:

`miner/out/inference/qwen38-longest-nonthinking-v2/runs/d53b2226-a239-4ccf-b5e8-de402f700f7b/raw/e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.txt`

It exists with `0` bytes and SHA-256
`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.
Independent remote-log evidence is exact: `POST /v1 HTTP/1.1` returned `404 Not Found`;
there was no `/v1/chat/completions` request for v2. The configured base URL ending in
`/v1` was passed as an explicit full endpoint, so the local transport returned
apparatus evidence only. This is not a prompt, model, quality, format, or schema
outcome; no model output or prompt/model outcome was obtained.

The v2-to-v3 mapping is:

- `qwen38-longest-nonthinking-v2` (consumed one apparatus row) ->
  `qwen38-longest-nonthinking-v3`
- `qwen38-longest-thinking-v2` (never started; retired unused) ->
  `qwen38-longest-thinking-v3`

Both v3 directories were absent at this checkpoint, and no v3 request has occurred.
The repair/review commits are `40d2098bf06f1567ea25f34dda5f02b6e93247b9` (URL
derivation), `4006ce70c9590550b89f6a8856938d200e5a34e9` (endpoint evidence), and
`0f2c7bd155d2b6c02cb6750ff86a91362c5a2df8` (v3 preregistration).

The observability patch evidence is RED `4 fail / 1 pass / 123 deselected`, GREEN
`5 pass / 123 deselected`, owned `127 pass / 1 deliberate deselection`, full
`665 pass / 1 skip / 1 deliberate deselection`, and controller `5 pass / 123
deselected`. Gemini approved. Opus required stale-hash/checkpoint repair and then
approved the preregistration. Fable remains the only binding recovery source; Opus is
the medium crucial gate and Gemini is the routine review.

No recipes, prompts, eligibility, token budget, tokenizer artifact or counts, schema,
sampling, seed, model identity, or prediction changed. The prediction section is
`7914` bytes with SHA-256
`c5412c14756bbc92ec31c57fbaa8ce91c869be522ca0f1b50e8faab5e286207b`.

Next gate: run the v3 nonthinking exact three-family longest smoke; only if it is clean
run the v3 thinking exact three-family longest smoke. Any v3 failure, nonzero exit,
non-stop result, schema issue, OOM, or evidence issue halts the sequence and returns
to Fable before any third ID scheme. No pilot or concurrency run is authorized.

## Checkpoint 2026-08-20T12:17:56Z — v3 halted; v4 pre-call audit

The v3 nonthinking smoke ID qwen38-longest-nonthinking-v3 was consumed by one
three-family longest run with run_id=9fc4fa66-35b6-4262-b9ae-774b19bf8310.
The v3 thinking ID qwen38-longest-thinking-v3 never started and is retired unused.
All v3 outputs remain smoke-only and are excluded from quality and pilot denominators.

### Persisted v3 evidence

| artifact | exact path | bytes | SHA-256 |
|---|---|---:|---|
| calls | miner/out/inference/qwen38-longest-nonthinking-v3/runs/9fc4fa66-35b6-4262-b9ae-774b19bf8310/calls.jsonl | 275377 | 878ea1fc3e8fcc551fbdcdce27aec2033d996e004ec3002f2bbd834805a63f43 |
| run metadata | miner/out/inference/qwen38-longest-nonthinking-v3/runs/9fc4fa66-35b6-4262-b9ae-774b19bf8310/run.json | 384 | 381554f0712181af25bdcb7685e58ce7957e76ca5be8c9acab1d0a984a424c7c |
| probe | miner/out/inference/qwen38-longest-nonthinking-v3/probes/concurrency-9fc4fa66-35b6-4262-b9ae-774b19bf8310/probe.json | 12831 | f2da0b23682fd1d431986d61e727f7ed498496320dea2d2a4c191d54198c8da2 |
| selected panel | miner/out/inference/qwen38-longest-nonthinking-v3/probes/concurrency-9fc4fa66-35b6-4262-b9ae-774b19bf8310/selected.json | 1220 | 433c22599f70142e9a1e0b29c0f10caea50cb6f1ffbe218c8e44c06bfa6804a4 |

The three persisted raw files are intentionally not quoted. Their smoke-only
evidence is:

| family | bytes | SHA-256 |
|---|---:|---|
| spec | 622 | a9874692d55fcbd0984e82657522b6be3d47f66de78e11752d82218e8977c16f |
| semantic | 126304 | edcc247850b7ec4e044dcb7fe89f836248997848340a963309acf0174bf3a7fb |
| alternate | 135159 | 37886146983b10d32ade6ff98b2b3cdbbb937e702cde3c80a0a08cefac516fac |

### Exact v3 row facts

| family | timestamp | request ID | HTTP request ID | prompt SHA-256 | prompt tokens | completion tokens | total tokens | elapsed ms | client TTFT ms | queue ms | decode ms | mean ITL ms | tokens per second |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| spec | 2026-08-20T12:20:51.782857+01:00 | 30b9ed97-d5f9-46f1-a1e1-a14a0d6a709b | fa112a20-ed0c-4233-906e-f07801cf2085 | c980a4f72a07fa926777dddb4cf5d543ae7cba96e80e1af119ad6049599f540c | 38904 | 125 | 39029 | 6985.2586 | 5320.3231 | 25.4046 | 2248.8492 | 18.1359 | 20.5599 |
| semantic | 2026-08-20T12:20:58.771082+01:00 | 6dd1ad8c-f1cc-4669-aa2e-273cad2bfc3e | 3e86bee6-c329-4474-9fd1-6198d5c24de7 | 688914bc2508c8a5e937f13e91129c4334a7c18e027eb36246c2c597ff978a1d | 39112 | 36489 | 75601 | 677653.9712 | 4772.2720 | 2.9094 | 673513.0344 | 18.4585 | 53.8813 |
| alternate | 2026-08-20T12:32:16.434063+01:00 | fde85dfe-9141-48a0-abdb-5fd32537a6a2 | 32b988f6-d129-416d-bb97-54c7accdfc99 | 5a39856b4d8148532c67a1905d342204d7d4240c895115968e841b52d7cce83c | 28956 | 29617 | 58573 | 542387.5952 | 3786.9276 | 1.4446 | 539134.3678 | 18.2042 | 54.6567 |

All three rows have attempt=1, retry_count=0, http_status=200, outcome=completed,
finish_reason=stop, validation_ok=true, inference_reason=null,
reasoning_content=null, reasoning_tokens=null, and persisted failure="unknown".
The controller exited 0 with stop=null, and all outcomes were completed with
failure="unknown". Exactly three calls were made in the order spec -> semantic ->
alternate.

The run metadata correctly records the loopback base URL
http://127.0.0.1:18000/v1 and derived endpoint
http://127.0.0.1:18000/v1/chat/completions. No external host or IP is recorded here.

### Binding halt and defects

Defect 1 is a provider-success observability defect: provider success had
failure=null, but qwen_probe mechanically rewrote it to the string unknown in
persisted rows and the summary, contradicting the records contract. The mechanical
interpretation is null, meaning no failure, but no retroactive edit is authorized.
Fable ruled HALT_AND_PREREGISTER_V4. The v3 outputs are quality-excluded smoke
evidence, not apparatus or invalid model verdicts.

Defect 2 is a probe-label defect: run.json falsely records probe=concurrency, and
the probe directory is concurrency-9fc4fa66-35b6-4262-b9ae-774b19bf8310 for a
longest run. The immutable record is recoverable from probe.json fields
selected_families and selected_payload_sha256, together with the calls shapes.
No retroactive edit is authorized.

The semantic call produced 36489 output tokens at about 53.9 tokens per second over
about 677.7 seconds, or about 11.3 minutes. The alternate call produced 29617 output
tokens at about 54.7 tokens per second over about 542.4 seconds, or about 9.0 minutes.
Both were valid stop and schema outputs, not output_limit results. Total request
elapsed time was approximately 1227027 ms, or about 20.45 minutes, for an approximate
GH200 run-time cost of $0.78 at $2.29/hour. Thinking xhigh may exceed the frozen
900-second timeout; this is a measured risk and does not authorize adapting the timeout
or max_tokens.

### Repairs, reviews, and v4 mapping

The reviewed repairs and preregistration are:

- f6b9da23c5bfb2b4890c7ca11cd8894f5e39a0d7: failure-null repair. TDD RED was
  3 failed / 1 passed / 33 deselected; GREEN was 4 passed / 33 deselected;
  owned was 37 passed; full was 667 passed / 1 skipped / 1 deliberate deselection;
  controller was 4 passed / 33 deselected; Gemini approved.
- 35025142d022fc5ed507581ec2a2e676aa7e633f: truthful probe label and directory.
  TDD RED was 3 failed / 1 passed / 35 deselected; GREEN was
  4 passed / 35 deselected; owned was 39 passed; full was
  669 passed / 1 skipped / 1 deliberate deselection; controller was
  4 passed / 35 deselected; Gemini approved and Opus authorized.
- 7e321eef370d61176078108d8937cbbaefc299d7: v4 preregistration. The predictions
  segment remains 7914 bytes with SHA-256
  c5412c14756bbc92ec31c57fbaa8ce91c869be522ca0f1b50e8faab5e286207b; Opus approved.

The v3-to-v4 mapping is:

- qwen38-longest-nonthinking-v3 (consumed three rows) ->
  qwen38-longest-nonthinking-v4
- qwen38-longest-thinking-v3 (never started; retired unused) ->
  qwen38-longest-thinking-v4

Both v4 directories were absent at this checkpoint, and no v4 call has occurred. No
recipes, prompts, eligibility, token budget, tokenizer artifact, schema, sampling,
seed, model identity, or prediction changed.

Next exact gate: run v4 nonthinking with exactly three calls; only if it is clean run
v4 thinking with exactly three calls. Any non-clean result, timeout, or evidence issue
returns to Fable before v5. No pilot or concurrency run is authorized.

## Checkpoint 2026-08-20T12:56:34Z — v4 smoke closure audit

### NONTHINKING v4 PASS

Experiment qwen38-longest-nonthinking-v4 consumed run
d793d0d9-eb09-4645-a5e4-01127937ceb8. The exact persisted evidence is:

| artifact | exact path | bytes | SHA-256 |
|---|---|---:|---|
| calls | miner/out/inference/qwen38-longest-nonthinking-v4/runs/d793d0d9-eb09-4645-a5e4-01127937ceb8/calls.jsonl | 275372 | 724633a5710d01d6dc6e5b6b1e48b14ffaa5aad8c03c058f3e8a1786815bf6b2 |
| run metadata | miner/out/inference/qwen38-longest-nonthinking-v4/runs/d793d0d9-eb09-4645-a5e4-01127937ceb8/run.json | 380 | 1edb1c71b3c144fc45c25c3e0412a95c721c4cf9b39b58aeb95bde4403cab2f7 |
| probe | miner/out/inference/qwen38-longest-nonthinking-v4/probes/longest-d793d0d9-eb09-4645-a5e4-01127937ceb8/probe.json | 12807 | 9c51f3eca35d6ae7b794d00c4d789699a79eb9424737306d453cf7b7b3164c57 |
| selected panel | miner/out/inference/qwen38-longest-nonthinking-v4/probes/longest-d793d0d9-eb09-4645-a5e4-01127937ceb8/selected.json | 1220 | 433c22599f70142e9a1e0b29c0f10caea50cb6f1ffbe218c8e44c06bfa6804a4 |

The nonthinking raw files are not quoted. Their exact smoke-only evidence is:

| family | bytes | SHA-256 |
|---|---:|---|
| spec | 622 | a9874692d55fcbd0984e82657522b6be3d47f66de78e11752d82218e8977c16f |
| semantic | 126304 | edcc247850b7ec4e044dcb7fe89f836248997848340a963309acf0174bf3a7fb |
| alternate | 135159 | 37886146983b10d32ade6ff98b2b3cdbbb937e702cde3c80a0a08cefac516fac |

These raw sizes and hashes exactly match v3 by family and are fixed-seed determinism
evidence. The controller made exactly three calls, exited 0 with stop=null, and
reported outcomes completed with failures [null, null, null]. Every row had
attempt=1, retry_count=0, http_status=200, finish_reason=stop, validation_ok=true,
failure=null, inference_reason=null, and no reasoning content or reasoning tokens.
The run records probe=longest, the correct longest directory, and the correct endpoint.

The exact nonthinking row metrics are:

| family | timestamp | request ID | HTTP request ID | prompt SHA-256 | prompt tokens | completion tokens | total tokens | elapsed ms | TTFT ms | queue ms | decode ms | mean ITL ms | tokens per second |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| spec | 2026-08-20T13:27:56.830997+01:00 | 85ff3105-27d8-472f-83e9-3d99982256c9 | 66694076-52d9-422f-8983-50a7de8db644 | c980a4f72a07fa926777dddb4cf5d543ae7cba96e80e1af119ad6049599f540c | 38904 | 125 | 39029 | 2730.5993 | 1009.524 | 0.020193 | 2246.5638 | 18.11745 | 53.3377 |
| semantic | 2026-08-20T13:27:59.563516+01:00 | 30689557-68ba-41ef-bc05-cc6d88c768fd | aa5a6a5e-831d-4f30-b232-390fb079536f | 688914bc2508c8a5e937f13e91129c4334a7c18e027eb36246c2c597ff978a1d | 39112 | 36489 | 75601 | 674114.9794 | 1077.0011 | 0.00992 | 673540.0307 | 18.45922 | 54.1677 |
| alternate | 2026-08-20T13:39:13.684368+01:00 | 60cd4db7-43d7-4557-aff1-6a0144377f13 | 737c2b1f-076b-4aa2-91d2-c6b9ce8ab75a | 5a39856b4d8148532c67a1905d342204d7d4240c895115968e841b52d7cce83c | 28956 | 29617 | 58573 | 539783.3826 | 1093.7504 | 0.014721 | 539250.7739 | 18.20809 | 54.9126 |

### THINKING v4 REJECT

Experiment qwen38-longest-thinking-v4 consumed exactly one spec call under run
9840a66c-2ee6-4ba7-b7a8-a6c4affad790. The command exited 1; semantic and alternate
were not sent. The exact persisted evidence is:

| artifact | exact path | bytes | SHA-256 |
|---|---|---:|---|
| calls | miner/out/inference/qwen38-longest-thinking-v4/runs/9840a66c-2ee6-4ba7-b7a8-a6c4affad790/calls.jsonl | 4433 | 88f7373e1727c7ac70adf68aefcbc43ec5041c09939465183631720cc4e59979 |
| run metadata | miner/out/inference/qwen38-longest-thinking-v4/runs/9840a66c-2ee6-4ba7-b7a8-a6c4affad790/run.json | 377 | cba48dfe4721e8dc7694352c1f41223a3f94505d543520401618fd11185403c3 |
| probe | miner/out/inference/qwen38-longest-thinking-v4/probes/longest-9840a66c-2ee6-4ba7-b7a8-a6c4affad790/probe.json | 12940 | 33a787be2172729ff5d4888eca7c387bae096d6e6247a93e3ae2683fa0919851 |
| selected panel | miner/out/inference/qwen38-longest-thinking-v4/probes/longest-9840a66c-2ee6-4ba7-b7a8-a6c4affad790/selected.json | 1220 | 433c22599f70142e9a1e0b29c0f10caea50cb6f1ffbe218c8e44c06bfa6804a4 |
| raw | thinking spec output | 0 | e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 |

The thinking row timestamp was 2026-08-20T13:49:09.171601+01:00, request ID
c8b1476a-e74e-4486-9dee-c37da5f86491, HTTP request ID
2c0fec12-3442-4cb2-96bc-afeaa33f3761, prompt SHA-256
c980a4f72a07fa926777dddb4cf5d543ae7cba96e80e1af119ad6049599f540c, prompt tokens
38944, completion tokens 444, total tokens 39388, elapsed 12095.1021 ms, TTFT
4685.3455 ms, queue 0.02 ms, decode 8000.8422 ms, mean ITL 18.06059 ms, and
tokens per second 37.7697. It had attempt=1, retry_count=0, http_status=200,
finish_reason=stop, outcome=invalid, failure=invalid, validation_ok=false, and
inference_reason=unparseable. reasoning_text length was 2165; content and raw output
were zero length; reasoning_content was null, reasoning_content_compatibility was
false, and reasoning_tokens was null.

This is a recipe-level structured-thinking serving/format failure, not apparatus and
not a Qwen-model-wide conclusion. The serving recipe composed of vLLM 0.27.1, the
reasoning parser, json_schema, and the frozen sampling delivered no scorable content.
Thinking enters no quality or usable denominator and remains only in reliability,
latency, and cost tables as the sole thinking row. Nonthinking smoke outputs remain
apparatus-evidence-only and are never quality-scored.

### Fable binding selection and closure

Fable binding verdict: SELECT_NONTHINKING_AND_CLOSE_SMOKE.

- Only nonthinking is smoke-qualified; there is no thinking v5 now.
- qwen38-27b-bf16-nonthinking-pilot-v1 remains authorized after documentation and
  reviewed runbook gates.
- qwen38-27b-bf16-thinking-pilot-v1 is retired unused.
- Predictions 1 through 3 are scoreable. Predictions 4 and 5 and the thinking
  measures are unscoreable-by-gate, not false.
- Any future thinking run requires a new serving-envelope recipe, version, and hash,
  plus a new tokenizer map, addendum, and smoke after the nonthinking pilot.
- Immediate order is ledger and log, then the v5 predictions amendment, then the
  reviewed pilot runbook, then the pilot.
- Keep Lambda live. If the first pilot call has not occurred by
  2026-08-23T12:56:34Z, stop and record.
- No pilot or concurrency call has occurred.

Combined smoke request elapsed time was approximately 1228724 ms, or about 20.48
minutes, for an approximate GH200 run-time cost of $0.78 at $2.29/hour. No prompt,
recipe, schema, tokenizer, sampling, seed, model identity, or prediction changed.

## Checkpoint 2026-08-20T14:06:02Z — codex agent 2 pilot readiness closure

This append-only checkpoint records the final pre-pilot documentation and verification
state. No live Qwen call, Lambda connection, push, PR, merge, or commit was made for
this checkpoint.

### Resume repair and verification

Commit `6b85cadbed46d2258d771ce7a0aa7a6d19ecd933` changed exactly
`miner/generate.py` and `miner/tests/test_generate.py`. The Qwen resume contract is
persisted-record-wins: every persisted logical unit is final regardless of status;
resume fills only units missing from artifacts; malformed persisted records fail
before a run or provider call; operator records use the exact `patch_path`; and
recovery of persisted `apparatus` or `error` requires separate authorization.

Verification was TDD-first: Luna RED was `15 failed / 2 passed / 51 deselected`,
GREEN was `18 passed / 51 deselected`, 69 generator tests passed, and the controller
subset passed 69. The controller project suite `miner/tests+screener/tests` passed
`687 passed / 1 skipped` with a short Windows basetemp. The initial long-basetemp
failure was Windows path-length; the individual test passed with the short root.
Gemini routine review was `APPROVE` with no findings.

### Frozen preregistration and runbook

The v5 preregistration is commit `b7fb505f6052919d14ed436aab77983e42d38398`, file
`docs/miner/2026-08-19-qwen-pilot-predictions.md`, committed whole-file SHA-256
`32377ee3cad3151338c72fe59ca47071d39ecd907c76bfdfba4301e82535560d`; its frozen
tail is 7914 bytes with SHA-256
`c5412c14756bbc92ec31c57fbaa8ce91c869be522ca0f1b50e8faab5e286207b`. It is based
on code baseline `6b85cad`, selects nonthinking only, retires thinking, and records
the predictions and denominators accurately.

The production runbook is commit `fdb8ab03fa7970bf1afda9463264c5d3deb3c62c`, file
`docs/miner/qwen-lambda-runbook.md`, 28984 bytes with SHA-256
`6d5754f35a03a048a7d7e610d4f3b178b8d6ea60888a91d6b114d6a98a29c1f1`. Its gate is
serial `jobs=1` canary/spec-resume/operator/semantic/alternate; it defines
persisted-record-wins, exact identity auditing, filesystem monitoring no more often
than every five minutes without endpoint polling, intervention after 30 minutes
without a new row, about 28 GPU-hours/`$64` expected worst case, hard 32-hour/`$73`
limits, at most 60 minutes interstage idle, and the deadline
`2026-08-23T12:56:34Z`.

Opus's initial `REQUEST CHANGES` findings on stale six-call/both-arm wording,
tail-hash boundary, baseline/untracked gate, and calls-row provider mismatch were
corrected. Final Opus review is `APPROVE` with no remaining blockers.

### Current gate status

The dry-run remains exact: 30 capsules, 30 specs, 254 operator, 120 semantic, 36
alternate, and 186 provider calls, with zero calls/writes and the pilot directory
absent. No pilot or concurrency call has occurred. Lambda remains warm. The next
exact gate is preflight, followed by one specification canary only; no later family
stage is authorized yet.

## Checkpoint 2026-08-20T15:33:29Z — codex agent 2 nonthinking spec/operator completion

This append-only checkpoint records completed nonthinking specification and operator
stages for `qwen38-27b-bf16-nonthinking-pilot-v1`. No network, Lambda, endpoint, model,
or generation call was made by this logging task; no generated artifact was changed.

### Specification stage

One canary was authorized, followed by Opus `AUTHORIZE_SPEC_RESUME` for the missing
29: run `213fd3a4-882f-493e-a83c-59ee568693b8` contains 1 row and run
`5eabf0df-638e-47d2-8c00-ec73dd5a2ba4` contains 29. The 30 capsules/specs/logical
requests/attempts are unique; all 30 are HTTP 200, `stop`, completed, with
`failure=null` and valid schema. Counts are 0 retry, error, apparatus, output-limit,
invalid, and unclear; 5 leaked and 25 usable.

Prediction 1 structured invalidity is `0/30`; prediction 2 nonthinking leakage is
`5/30`; the paired `/60` form is unscoreable-by-gate. All 30 frozen tokenizer counts
exactly match measured `prompt_tokens`; maximum prompt is `38904`, and
`38904 + 65536 = 104440 <= 131072`. There are 0 model/revision/recipe/schema/
sampling/seed/raw/hash/link/reasoning mismatches. Official `qwen_report` p50/p95:

| measure | p50 | p95 |
|---|---:|---:|
| latency (ms) | 2395.8292 | 7143.2114 |
| TTFT (ms) | 991.4702 | 2115.5418 |
| throughput (tokens/s) | 52.7646 | 55.3774 |

Prompt tokens total `125866`, completion tokens total `4376`, total tokens
`130242`. Cost remains null because `ended_at` is null; the request-duration sum is
not converted to cost. Opus independently re-derived the specification result and
returned `AUTHORIZE_OPERATOR`.

### Operator stage

Exact run `0d4835bf-e5cc-4adb-aa7a-9e5e280c25f8` exited 0 with `dirty=false` at
execution HEAD `0f5f803`. The reviewed `operator` family with `jobs=1` ran exactly
once, with no resume. It made zero provider calls; cumulative calls remain the same
30 spec rows.

The manifest is exactly 254 rows / 325484 bytes, SHA-256
`cbfd1411e7b68a1845aba266e3f0987024cd2f0c2e7c9b891d628fd725238d5b`, with 254 unique
logical keys. There are 254 patch files across 29 capsules, 0 hash mismatches, and
normalized aggregate SHA-256
`48aa783f7cd5cfcc92412b22140890d3d9b1f54e3d44386ed585cebc485d4803`.

All 254/254 patches apply to the exact frozen parent through an isolated temporary
index after the same CRLF-to-LF normalization used by `patchrun.verify_patch_file`,
with zero failures. The initial direct `git apply` of raw Windows CRLF patch bytes
rejected 254/254. Systematic debugging identified an audit-path CRLF mismatch; a
one-variable LF-normalized reproduction passed, followed by a full normalized audit
passing 254/254. This was an audit defect, not an experiment/operator defect; no
artifact changed.

No semantic or alternate records/calls exist yet. No stop rule remains active. The
next reviewed stage is semantic family `jobs=1`; it has not been run or authorized by
this logging task. No push, PR, or merge.

## Checkpoint 2026-08-20T15:52:30Z — codex agent 2 semantic buffered-stage resilience

The authorized semantic stage began under the exact committed `jobs=1` command,
experiment run `f6579f43-3d9b-4ff5-9a17-b00f58abb8e0`, and remains active. No semantic
result is claimed. At the first filesystem checkpoint at or beyond five minutes the
process was alive; semantic `calls.jsonl` had 0 rows and the manifest still contained
254 operator rows.

The root cause of the absent row cadence is confirmed from the implementation:
dispatch in `miner/generation_jobs.py` is lazy and order-preserving, but
`generate.py` `run_stage` at approximately line 1062 drains every `DispatchOutcome`
into an in-memory dictionary. Semantic persistence loops only after all 120 dispatches
return. The same buffering governs alternate. Consequently the row-cadence/
30-minute no-row tripwire cannot monitor these stages, and a process crash can lose
completed in-memory attempt evidence.

This was escalated to Fable as an extremely complex active-experiment issue. The exact
binding directive is:

> FABLE_RULING: CONTINUE_CURRENT_STAGE — monitor process liveness only at >=5m with the 30-minute row tripwire suspended for buffered stages; on any pre-completion process exit, halt everything and return for a recovery ruling with no resume; if the stage completes normally its results stand under the current experiment ID with a transparent ledger entry; land the reviewed per-outcome persistence repair before the alternate stage (or any later Qwen stage) begins.

Classification: this is a prospective resilience limitation, not invalidating apparatus
if the stage completes normally. It can cause absent evidence on crash but cannot corrupt
successfully persisted evidence. The current experiment ID stands on normal completion;
there is no version bump. If the process crashes, do not blindly resume: obtain a fresh
recovery ruling and version first.

Killing the run now was rejected because it guarantees unknown consumed-call evidence
loss; continuing carries only the risk of loss on crash.

After normal semantic completion, the next engineering gate is TDD plus Luna
implementation, Gemini review, and controller tests/commit for controller per-outcome
persistence as dispatch yields, before alternate or any later Qwen generation. No
outcome-driven prompt, recipe, schema, model, or sampling change is authorized.
The monitoring amendment is explicit and supersedes only the inapplicable row-cadence
tripwire for buffered semantic/alternate stages; there is no endpoint polling.
No push, PR, or merge, and no additional model call was made by this logging task.

## Checkpoint 2026-08-20T18:15:39Z — codex agent 2 Qwen semantic-stage audit correction

The completed semantic run is `f6579f43-3d9b-4ff5-9a17-b00f58abb8e0` for
`qwen38-27b-bf16-nonthinking-pilot-v1`, using the exact command family
`semantic jobs=1`; process exit was `0`. Run metadata records baseline
`62394f4eb9d22ea7e24bfaceb6f16ef76847f0b8` and `dirty=false`.

All `120/120` calls were HTTP 200, finish `stop`, schema-valid, `failure=null`,
with zero retries. Raw files/hashes and prompt/hash/tokenizer/seed/schema/model/
recipe/request linkage were controller-audited with zero mismatches. The downstream
manifest has exactly 120 semantic records: validation reasons are `35 syntax_error`,
`4 splice_error`, and `1 drift_guard`; 80 records had `patch_path`.

### Critical yield correction

Twenty of the 80 patch files are empty no-op diffs. The generator currently writes
`patch_path` when `validation_reason` is null without rejecting empty `patch_text`,
and `qwen_report` counts any truthy `patch_path` as usable. The substantive
non-empty/applicable yield is therefore `60/120 = 50.0%`, not the report's nominal
`80/120 = 66.7%`. Classify the no-op output as a generator-output failure /
prospective reporting-driver defect. The exact label is `no_change`: these 20 are
model-content generation failures, not apparatus, not schema `invalid`, not usable,
never pooled, and excluded from every patch-runner denominator. The historical
Claude manifest also contains 1 empty semantic patch among 68 `patch_path` rows, so
this gate is pre-existing/provider-neutral; the observed Qwen no-op rate is `20/120`.

FABLE_RULING: SEMANTIC_EVIDENCE_STANDS_SAME_ID

Zero retroactive edits were made to immutable output, manifest, or run artifacts;
there is no resume or regeneration of any of the 120 because selective re-calling
would be outcome-conditioned sampling. Before alternate, both tests-first reviewed
repairs are mandatory: (a) a generator non-empty `patch_text` gate setting
`validation_reason=no_change` with `patch_path=null`; (b) report reclassification
of empty patch bytes uniformly, including historical Claude `1/68`; plus the
already-required per-outcome persistence repair. No prompt/schema/sampling/seed/
eligibility/recipe change is authorized. Alternate remains authorized under
existing pilot authorization only after those repairs, with no new council gate
unless review surfaces a broader semantic change.

The production patch hash verifier passes `80/80` after its documented CRLF-to-LF
normalization. Exact-parent `git apply --check` passes `60/60` non-empty patches;
the 20 failures are exactly `No valid patches in input` for empty files. Raw byte
patch hashes differ for CRLF files, but all 80 match the canonical manifest hash
after the production verifier's documented LF normalization. This is not corruption.

### Semantic-only measurements and report

| measure | exact value |
|---|---:|
| prompt tokens | `517,320` |
| completion tokens | `417,382` |
| total tokens | `934,702` |
| completion p50 / p95 / max | `1,175 / 14,996 / 36,531` |
| latency p50 / p95 / max | `20.928 / 268.899 / 678.385s` |
| TTFT p50 / p95 | `0.989 / 2.321s` |
| decode throughput p50 / p95 | `56.833 / 57.040 tok/s` |

Observed serialized wall, derived from run start to last response end, is
`7,561.479s = 2h06m01.479s`. Derived warm cost is `$4.8099` at `$2.29/h`; this
is an audit estimate, not a persisted official measure; derived wall and cost remain
controller observations only. `run.json` `ended_at` remains null, so official
`qwen_report` cost is null.

`qwen_report` currently reports experiment totals including 30 specs: `150/150`
completed/schema-valid, zero error/apparatus/output-limit/retry; spec usable
`25/30`; semantic nominal usable `80/120`, corrected non-empty `60/120`.

Fable's normal-completion ruling is that the results stand under the same experiment
ID with this transparent ledger. Per-outcome persistence repair remains mandatory
before alternate or any later Qwen stage. The new no-op gate/report defect must also
be repaired, tested, and reviewed before alternate. Do not start alternate. No fix,
production-readiness claim, code/test/output/plan change, or commit is made by this
documentation checkpoint.

## Checkpoint 2026-08-20T19:31:11Z — codex agent 2 Qwen thinking optimization design

The founder approved the proposed design and the git-isolation action in chat. The
prior semantic audit documentation was committed as `92e18a9`; `.worktrees/` was
added to `.gitignore` in `d4b1723`; and the isolated branch is
`codex/qwen-thinking-optimization` at baseline `d4b1723`.

Primary-source research identifies the retired thinking-v4 empty-content result as
the exact behavior documented by vLLM issue `#50948`: with `qwen3` reasoning parsing,
JSON structured output, and
`--structured-outputs-config.enable_in_reasoning=True`, the grammar starts at token
one and the constrained answer can be classified as reasoning while normal content
is null. The proposed upstream repair, PR `#50955`, is still open and unmerged, and
the pinned vLLM commit `6e448d0` does not contain it. The design therefore removes
the flag and does not patch or upgrade the pinned engine.

The exact Qwen3.8 model card, tokenizer template, and official vLLM recipe were
checked. Official thinking sampling remains temperature `1.0`, top-p `0.95`, top-k
`20`, min-p `0.0`, presence penalty `0.0`, and repetition penalty `1.0`. Supported
reasoning efforts are only `xhigh`, `medium`, and `low`; an Opus-high council proposal
to test `high` was rejected as incompatible with the exact template. The template
already injects a general correctness instruction at `xhigh`.

The selected diagnostic is deliberately bounded: one corrected-serving tripwire,
then four predeclared thinking recipes (`xhigh`/`medium` crossed with absent/isolated
self-check system instruction) on one deterministic lower-median prompt per family,
for 12 sequential calibration calls. No `thinking_token_budget` is set. The winner is
frozen before a paired smoke containing nine thinking and nine fresh non-thinking
calls over shortest/lower-median/longest prompts in all three families. User-prompt
bytes stay unchanged; any Qwen instruction is a separate hashed system message.

Before any live call, the design requires tests-first per-outcome persistence,
provider-neutral `no_change` handling/reporting, and truthful reasoning/content token
telemetry. The historical 120 semantic rows remain immutable and are not resumed.

The written design is
`docs/superpowers/specs/2026-08-20-qwen-thinking-optimization-design.md`. It passed
placeholder, consistency, scope, and ambiguity self-review. Project-owned baseline
tests pass `687 passed, 1 skipped`; the ignored local Pydantic fixture is linked to
the existing checkout and is not modified. No implementation, live model call,
server restart, push, PR, merge, or production-readiness claim occurred. The next
gate is founder review of the committed specification.

## Checkpoint 2026-08-20T19:46:56Z — codex agent 2 Qwen thinking implementation plan

The founder approved the written specification at commit `2329d87`. The resulting
implementation plan is
`docs/superpowers/plans/2026-08-20-qwen-thinking-optimization.md` and contains eight
dependency-ordered tasks: provider-neutral `no_change`, per-yield Qwen persistence,
versioned recipes/prompt hashes, exact reasoning/content telemetry, corrected vLLM
ops, recipe-set tokenizer evidence, bounded diagnostics/paired smoke, and the final
reviewed live operator gate.

GPT-5.6 Luna xhigh completed a read-only implementation map. The controller accepted
four concrete corrections from that audit: the `no_change` repair covers legacy
Claude generator and `genreport` sites as well as Qwen; new Qwen provenance/token
fields propagate through `generate.py`; calibration quality checks reuse frozen
contexts and existing splice/syntax/drift functions in memory without production
artifact writes; and the historical exact-three-subcommand parser test is amended by
the new runner task. The sidecar made no edit, test run, endpoint call, or server
action.

Plan self-review maps every design requirement to a task, finds no placeholders,
and confirms cross-task helper/type names. Historical recipes, tokenizer evidence,
manifests, and retired IDs remain immutable. The tripwire, 12-call diagnostic, and
paired 9+9 smoke remain `jobs=1` with no `thinking_token_budget`; no live call occurs
until Tasks 1-7 and whole-branch review pass.

No implementation, Lambda mutation, endpoint call, push, PR, merge, pilot, or
concurrency run occurred. The next action is to commit the plan, initialize its
Subagent-Driven Development ledger, and dispatch Task 1 to GPT-5.6 Luna xhigh.

## Checkpoint 2026-08-20T20:02:07Z — Task 1 provider-neutral `no_change` repair

Task 1 was implemented in the isolated `codex/qwen-thinking-optimization`
checkout with strict tests-first evidence. The four generator RED tests failed
against the old zero-byte-patch behavior; after the minimal gate, Qwen and
legacy Claude semantic/alternate paths classify empty diffs as `no_change`, keep
`patch_path`/`patch_sha256` null, avoid creating `.patch` files, and leave Qwen
downstream attempt links null. Both reporters now inspect the effective file:
missing paths fail closed, zero-byte files become `no_change`, and only
non-empty files contribute to patch yield/usable counts. Historical manifests
remain unchanged.

The final named suites passed `101 passed in 5.78s` using
`python -m pytest -q miner/tests/test_generate.py miner/tests/test_genreport.py miner/tests/test_qwen_report.py`.
No endpoint call, server/Lambda action, production artifact write, push, PR,
merge, or historical artifact edit was performed. Detailed RED/GREEN output,
self-review, changed paths, and commit evidence are recorded in
`.superpowers/sdd/2026-08-20-qwen-thinking-optimization/task-1-report.md`.

## Checkpoint 2026-08-20T21:25:35+01:00 — Task 2 per-outcome Qwen persistence

Task 2 was implemented by Codex Agent 2 in the isolated
`codex/qwen-thinking-optimization` checkout from BASE `e52a5d2`. The new
deterministic interruption test was written first and the required RED command
failed against the buffered `run_stage`: `assert 0 == 1`, `1 failed in 0.30s`.

The controller now streams each `CallOutcome` directly into a stage-specific
controller callback for spec, semantic, or alternate persistence. Each callback
derives call metadata, validates/classifies the result, writes an eligible
immutable artifact, appends attempts with downstream linkage, appends the
logical spec/manifest row, and reports any session-limit observation. No
stage-wide outcome dictionary remains; worker code still performs only provider
invocation. Semantic not-minable rows are written before semantic dispatch so
resume treats them as persisted logical records.

Verification evidence: the interruption test GREEN was `1 passed in 0.35s`;
the four required Task 2 tests passed `4 passed in 0.77s`; the full generator
file passed `74 passed in 5.63s`; the Task 1 generator/reporting regression set
passed `102 passed in 5.91s`; dispatch/storage regressions passed `59 passed in
0.97s`; `python -m py_compile` and `git diff --check` exited 0. No live model
call, Lambda contact, historical-artifact mutation, pilot, push, PR, or merge
occurred. The exact commit SHA and full RED/GREEN transcript are in the
ignored Task 2 report at
`.superpowers/sdd/2026-08-20-qwen-thinking-optimization/task-2-report.md`.

## Checkpoint 2026-08-20T21:36:23+01:00 — Task 2 independent-review fix

The independent Task 2 review found one Important resume defect: semantic
`not_minable:no_python_code_paths` manifest rows omitted `sample_index`, even
though `_qwen_persisted_logical_records` requires a positive sample index for
semantic and alternate rows. The prior Task 2 checkpoint's no-concerns claim is
superseded by this correction.

TDD evidence: the new deterministic no-code-path resume test was RED with
`ValueError: malformed manifest identity` before the production change. The
minimal fix adds `sample_index: semantic_index` to that row. GREEN was `1 passed
in 0.25s`; the new test plus the four original Task 2 tests passed `5 passed in
0.97s`; the full generator suite passed `75 passed in 5.64s`; generator/report
regressions passed `103 passed in 5.99s`; dispatch/storage regressions passed
`59 passed in 0.95s`; `git diff --check` exited 0.

The resume test confirms all four saved no-code-path logical rows are skipped,
the fake Qwen client receives zero calls, and the manifest remains
byte-identical. No live call, Lambda contact, historical mutation, pilot, push,
PR, merge, or Task 3 work occurred. A separate fix commit and exact SHA will be
recorded in the existing ignored Task 2 report.

## Checkpoint 2026-08-20 — Task 3 versioned v2 recipe and prompt-stack provenance

Task 3 was implemented in the isolated `codex/qwen-thinking-optimization`
checkout from BASE `dd39bce`. The exact Task 3 brief, approved design/plan,
current owned code/tests, legacy recipes, Agent Log, and this ledger were read
before editing. No live model/tokenizer request, Lambda/server contact,
historical-artifact mutation, pilot, push, PR, or merge occurred.

Strict RED/GREEN evidence:

- `python -m pytest -q miner/tests/test_inference.py` RED: `8 failed, 10 passed
  in 0.24s`; GREEN: `19 passed in 0.10s`.
- `python -m pytest -q miner/tests/test_qwen.py` RED: `3 failed, 37 passed in
  0.17s`; GREEN: `40 passed in 0.11s`.
- `python -m pytest -q
  miner/tests/test_generate.py::test_qwen_rows_are_observable_and_do_not_use_sonnet`
  RED: `1 failed in 0.23s`; GREEN: `1 passed in 0.23s`.
- Combined scoped GREEN: `python -m pytest -q miner/tests/test_inference.py
  miner/tests/test_qwen.py miner/tests/test_generate.py` → `134 passed in 6.30s`.

The implementation preserves the legacy recipe payloads and hashes, adds an
exact v2 loader path, freezes the five v2 recipe payloads, and records the exact
ordered profile set. Qwen v2 sends the explicit system/user message stack,
`preserve_thinking`, and `return_token_ids`; legacy bodies remain unchanged.
`system_instruction_sha256`, `message_stack_sha256`,
`structured_outputs_enable_in_reasoning`, `preserve_thinking`,
`return_token_ids`, and `recipe_schema_version` are present through result/config
helpers, controller manifests, and calls JSONL.

Recipe hashes:

| profile | canonical SHA-256 |
|---|---|
| `thinking-xhigh-baseline-v2` | `aabb84ed3992ee5fcc2effb230c18efa846ad8856cdb56fc0771925182f77697` |
| `thinking-xhigh-selfcheck-v2` | `2c06520759445bfd6b2409474dbb47735197b51cd7cda45aec4c544d7255b599` |
| `thinking-medium-baseline-v2` | `05614edff0e9e76ed8e8a664463d51473c43e686071e4a78354bb7dbfdca0152` |
| `thinking-medium-selfcheck-v2` | `7aee35bf38512277435504d28f78b52e78e7bdab83266155dadca96f1ee0a972` |
| `nonthinking-v2` | `09140fe22a70161f95d17a32d732c9024e0796ab3a9832cbc18ba59d6c3933ed` |

Manual scoped review found no remaining Task 3 issue. Independent delegated
review was unavailable because the current Codex session exposes no subagent
dispatch tools; this limitation is carried into the Task 3 report. The exact
commit SHA and final verification transcript are recorded there.

## Checkpoint 2026-08-20 — Task 4 exact reasoning/content streaming telemetry

Task 4 was implemented in the isolated
`codex/qwen-thinking-optimization` checkout from BASE
`7610e37324c163c7053a97def01bf549244e136a`. The v2 Qwen stream now
strictly validates `choice.token_ids`, assigns IDs only to one
unambiguous non-empty channel, retains mixed/channel-less IDs as
`unassigned_token_ids`, and keeps the model response valid when
accounting is ambiguous. Exact splits require status `exact`;
ambiguous splits null reasoning/content counts and preserve exact unassigned
evidence; missing assignable IDs are `unavailable` with null counts.
The four channel classifications are exactly `empty`,
`content_only`, `reasoning_only`, and
`reasoning_and_content`. `final_content_empty` is persisted
from the final content string, including reasoning-only responses.

Server `completion_tokens` remains authoritative. A mismatch with
returned-ID count makes the split ambiguous and never creates an estimate.
Character/UTF-8 byte counts, ID partitions, content/unassigned fields, and
status propagate through attempts, manifests, calls, and report aggregates.
Reports provide p50/p95 numeric telemetry plus exact/ambiguous/unavailable
measured/total status denominators. The record contract is documented in
`docs/miner/qwen-inference-records.md`.

The fix-loop regression covers an ambiguous-ID chunk followed by non-empty
text with missing IDs and with an empty ID list. Missing/empty evidence now
takes precedence: status is `unavailable`, split and unassigned counts are
null, and `unassigned_token_ids` retains the earlier raw IDs without presenting
a partial ambiguous count.

Fix-loop RED was `2 failed in 0.15s`; GREEN was `2 passed in 0.06s`. The
post-fix Task 4 targeted suites passed `148 passed in 5.65s`, and the full
miner suite passed `719 passed, 1 skipped in 69.77s`. `py_compile` and
`git diff --check` exited 0 with only existing line-ending warnings. The
separate exact-scope fix commit is recorded in the Task 4 report and
controller handoff; no live model call, Lambda/server contact, historical
mutation, push, PR, merge, or Task 5 work occurred.

Strict TDD evidence: the focused RED command failed
`13 failed in 0.43s`; the same focused command GREEN passed
`13 passed in 0.27s`. The required combined suite passed
`146 passed in 6.73s`. Full verification passed
`717 passed, 1 skipped in 69.33s`, py_compile exited 0, and
`git diff --check` exited 0 with only existing line-ending warnings.
No live model call, Lambda/server contact, historical artifact mutation,
pilot, push, PR, merge, or worktree deletion occurred. Full evidence is in
`.superpowers/sdd/2026-08-20-qwen-thinking-optimization/task-4-report.md`.

Independent delegated review was unavailable because the current Codex tool
surface exposes no subagent/reviewer dispatch capability; the controller
performed the scoped diff/spec review and records that limitation rather than
claiming approval. Exact commit SHA is pending the final exact-message
commit/amend; final hash is recorded in the Task 4 report and controller handoff.

## Checkpoint 2026-08-20 — Task 5 corrected pinned vLLM serving envelope

Task 5 was implemented by Codex Agent 2 in the isolated
`codex/qwen-thinking-optimization` checkout from BASE
`5f5ba2e8faaca1ac21a7be23274357a5c04c369a`. The unsafe launch flag was removed
without changing the pinned `benchme/vllm-gh200:0.27.1-6e448d0` image, model,
revision, BF16 dtype, `qwen3` parser, max model length, max sequences, GPU
utilization, private loopback bind, prefix caching, or per-request metrics.

Strict TDD evidence:

- The exact brief RED command failed `2 failed in 0.10s` because the old launch
  still contained `--structured-outputs-config.enable_in_reasoning=True` and
  both parser probes explicitly set the child field to true.
- The same exact focused command GREEN passed `2 passed in 0.06s` after the
  tests and minimal production change.
- The final Qwen operations suite passed `32 passed in 1.17s`.
- Relevant regressions passed `148 passed in 5.84s` across
  `miner/tests/test_qwen.py`, `miner/tests/test_inference.py`, and
  `miner/tests/test_generate.py`.
- Git Bash syntax checks for
  `ops/qwen/run_vllm_gh200.sh`, `ops/qwen/preflight_vllm_gh200.sh`, and
  `ops/qwen/collect_evidence_vllm_gh200.sh` exited `0`; `git diff --check`
  exited `0` with only existing CRLF normalization warnings.

The run/preflight probes now call `parser.parse_args([])`, require a real
`StructuredOutputsConfig`, and fail closed unless
`config.enable_in_reasoning is False`. Startup, preflight, and evidence output
each record `structured_outputs_enable_in_reasoning=false`. The runbook records
the issue `https://github.com/vllm-project/vllm/issues/50948`, proposed PR
`https://github.com/vllm-project/vllm/pull/50955`, the grammar-at-token-one
root cause, the expected False attestation, exact named-container recovery
commands, and the prohibition on patching/upgrading vLLM during this
experiment.

No SSH, container stop/start, Lambda contact, model call, historical-artifact
mutation, pilot, push, PR, or merge occurred. Scoped manual review found no
remaining implementation concern. Independent delegated review was
unavailable because the current Codex tool surface exposes no subagent/reviewer
dispatch capability; no delegated approval is claimed. The exact-message
commit and complete report are recorded at
`.superpowers/sdd/2026-08-20-qwen-thinking-optimization/task-5-report.md`.

## Checkpoint 2026-08-21 — Task 6 independent-review fix loop

The independent Task 6 review returned REQUEST CHANGES with one Important and
two Minor findings against parent commit
`5d86b81060278d3729b7c20abc1087e606f12c55`.

The v2 loader now fails closed directly when any count exceeds the fixed input
budget `131072 - 65536 = 65536`, across every profile and prompt. The tokenizer
creator tests now include a true deterministic TOCTOU race: output is absent at
the initial check, all fake endpoint/tokenize calls and serialization complete,
a competitor creates known bytes immediately before exclusive `xb`, and the
creator raises without changing those bytes. The original pre-existing-output,
zero-network test remains separate. The Task 6 report now states `complete`
and records the exact parent/fix commit references.

Fix-loop TDD evidence:

- Direct-loader RED: `python -m pytest -q
  miner/tests/test_qwen_probe.py -k
  'recipe_set_loader_context_gate_reserves_65536_output_tokens'` returned
  `5 failed, 48 deselected` because the loader accepted `65537`.
- TOCTOU characterization: `python -m pytest -q
  miner/tests/test_qwen_tokenizer_counts.py -k 'toctou_competitor'` returned
  `1 passed, 21 deselected`; no production change was required for the already
  exclusive `xb` behavior.
- Direct-loader GREEN: the same focused loader test returned
  `5 passed, 48 deselected`.
- Required combined suite: `75 passed in 59.53s`.
- Relevant inference/Qwen/generation regressions: `148 passed in 5.76s`.
- Full miner suite: `770 passed, 1 skipped in 70.11s`.
- `py_compile` and `git diff --check` exited `0`.

No live endpoint, SSH, Lambda/container action, pilot, historical mutation,
push, PR, merge, or Task 7 work occurred. The separate fix commit and final
report reference are recorded after post-commit verification.

## Checkpoint 2026-08-20 — Task 6 v2 recipe-set tokenizer evidence

Task 6 was implemented by Codex Agent 2 in the isolated
`codex/qwen-thinking-optimization` checkout from BASE
`68d99efcab2e22c2a1ff9aca8c8d33f0a9c5ec89`.

The new `create_recipe_set_artifact` path measures all five exact Task 3 v2
profiles in order: thinking xhigh baseline, thinking xhigh self-check,
thinking medium baseline, thinking medium self-check, and non-thinking control.
It uses the exact `qwen.recipe_messages` role stack and v2 chat-template
settings, records system-instruction hashes and prompt-hash identity, performs
one `/version` and one `/v1/models` audit, and sends one `/tokenize` request per
unique `(recipe_hash, prompt_sha256)`. The v2 loader returns one callable per
profile and rejects unknown or missing profiles, duplicate/mismatched recipe
hashes, endpoint drift, system/message/chat-template drift, malformed counts,
and non-exact eligible identity coverage. The existing schema-v1 creator and
loader function bodies remain unchanged.

Strict TDD evidence:

- Creator RED: `python -m pytest -q miner/tests/test_qwen_tokenizer_counts.py
  -k 'v2_recipe_set'` returned `3 failed, 18 deselected` because the v2
  creator interface was absent.
- Loader scaffolding RED: `python -m pytest -q
  miner/tests/test_qwen_probe.py -k 'recipe_set_loader'` returned `9 failed`
  while the creator interface was absent.
- Strict boolean RED: after adding the malformed chat-template case,
  `python -m pytest -q miner/tests/test_qwen_probe.py -k 'wrong_chat_kwargs'`
  returned `1 failed, 48 deselected`; the exact boolean guard then passed in
  the loader suite.
- Focused GREEN: `python -m pytest -q
  miner/tests/test_qwen_tokenizer_counts.py miner/tests/test_qwen_probe.py`
  returned `70 passed in 61.09s`.
- Relevant regressions: `python -m pytest -q miner/tests/test_inference.py
  miner/tests/test_qwen.py miner/tests/test_generate.py` returned `148 passed
  in 6.05s`.
- Full miner suite: `python -m pytest -q miner/tests` returned
  `765 passed, 1 skipped in 71.19s`.
- `python -m py_compile miner/qwen_tokenizer_counts.py miner/qwen_probe.py`
  exited `0`; `git diff --check` exited `0` with only Git's existing
  LF-to-CRLF warnings.

The tests use only in-memory fake version/models/tokenize responses. No live
endpoint, server/tokenizer artifact generation, SSH/Lambda/container action,
historical mutation, pilot, push, PR, or merge occurred. Delegated reviewer
tools were unavailable in this Codex session; the controller performed a
manual scoped review and makes no delegated-review claim. The exact commit
hash is recorded in the Task 6 report after the final commit.

## Checkpoint 2026-08-20 — Task 5 third review fix: Docker GPU inspect compatibility

The third Task 5 re-review returned REQUEST CHANGES with one Important
finding: the launch script uses bare `--gpus all`, whose Docker inspect
`DeviceRequests[0].Driver` is the empty string rather than necessarily
`nvidia`. The collector's prior strict expectation therefore rejected the
valid pinned launch. This fix is based on `2fe086b0475f206a89b27b810d2fec803c3a10d2`
and is a separate commit.

Strict fix-loop TDD evidence:

- The positive fixture was changed first and nonempty-driver plus malformed-
  capability negatives were retained/added. RED was `2 failed, 20 passed, 41
  deselected in 1.01s`.
- The minimal validator change produced GREEN at `22 passed, 41 deselected
  in 0.93s`.
- The runbook contract extension was RED at `1 failed in 0.10s` and GREEN at
  `1 passed in 0.03s`.

The collector now accepts only the exact empty-driver GPU request shape:
one request, `Driver=""`, `Count=-1`, `DeviceIDs=null`,
`Capabilities=[["gpu"]]`, and `Options={}`. Arbitrary nonempty drivers,
malformed capabilities, request-count drift, and all other pinned command or
runtime drift remain unavailable failures. The runbook documents the Docker
inspect reason for the empty driver.

No SSH, Lambda/container action, model call, historical mutation, push, PR,
merge, or Task 6 work occurred. Complete evidence and the separate commit hash
are recorded in the Task 5 report.

## Checkpoint 2026-08-20 — Task 5 second review fix: full runtime identity and command

The second Task 5 re-review returned REQUEST CHANGES with one Important
finding: runtime evidence validated only a tag and partial argument shapes. The
collector could therefore attest a same-tag container with drifted model,
revision, dtype, parser, limits, bind, metrics, or secret-bearing arguments.
This fix is based on `113fa07a24383515bc0c4b00cbea993d531a12ea` and is a
separate commit.

Strict fix-loop TDD evidence:

- The expanded full-command/identity/drift/redaction matrix was RED at
  `26 failed, 1 passed, 32 deselected in 1.43s`.
- Focused GREEN was `27 passed, 32 deselected in 1.25s`.
- The new runbook evidence-contract test was RED at `1 failed in 0.21s` and
  GREEN at `1 passed in 0.03s`.
- Final pre-commit verification passed `60 passed in 2.40s` for
  `miner/tests/test_qwen_ops.py` and `148 passed in 5.55s` for relevant
  regressions. Git Bash syntax checks and `git diff --check` exited `0`.

The collector now requires exact `/benchme-qwen38` identity, compares the
container image ID with authoritative `docker image inspect` ID evidence,
validates tag/architecture/OS/repository-digest semantics, checks the complete
model/revision/served-name/host/port/BF16/language-only/length/sequences/GPU
utilization/prefix-cache/reasoning-parser/metrics vector, and checks exact
IPC, cache volume, loopback port binding, and `--gpus all` Docker options. It
rejects any extra or secret-bearing argument without echoing rejected values,
and records only a fixed sanitized command/options representation.

No SSH, Lambda/container action, model call, historical mutation, push, PR,
merge, or Task 6 work occurred. Complete evidence and the separate commit hash
are recorded in the Task 5 report.

## Checkpoint 2026-08-20 — Task 5 independent-review fix: runtime evidence

The independent Task 5 review returned REQUEST CHANGES with one Important
finding: `collect_evidence_vllm_gh200.sh` hard-coded the false attestation before
proving the named container's runtime. The fix is based on committed
`65ec957ea17f57011df22e06044d652431160ac8` and is a separate commit.

Strict fix-loop TDD evidence:

- New focused runtime-attestation tests were RED at `4 failed in 0.11s`:
  the collector had no embedded JSON runtime probe and no unavailable-before-
  false ordering guard.
- GREEN was `4 passed in 0.17s`.
- The full Qwen operations suite passed `35 passed in 1.28s`. A follow-up
  missing-`Config.Env` test was RED at `1 failed in 0.14s`, and a shell-quoting
  guard was RED at `1 failed in 0.08s`; the focused set was GREEN at `4 passed
  in 0.20s` after both corrections. Final pre-commit verification was `35
  passed in 1.22s`, relevant regressions `148 passed in 5.65s`, Git Bash syntax
  exit `0`, and `git diff --check` exit `0`.

The collector now reads one JSON Docker-inspect document for the named
container, requires running state and the exact pinned image, validates actual
path/args plus configured command and environment, rejects unsafe true or
unsupported structured-output settings and config disagreement, records
`runtime_launch_arguments`, and writes the false attestation only after those
checks pass. Absent, stopped, mismatched, incomplete, or unsafe runtime
evidence records `runtime_evidence_status=unavailable` and
`structured_outputs_enable_in_reasoning=unavailable`, then exits nonzero.

No SSH, Lambda/container action, model call, historical mutation, push, PR,
merge, or Task 6 work occurred. The complete fix-loop evidence and separate
commit hash are recorded in
`.superpowers/sdd/2026-08-20-qwen-thinking-optimization/task-5-report.md`.

## Checkpoint 2026-08-21 — Task 7 bounded thinking calibration runner

Task 7 was implemented by Codex Agent 2 in the isolated
`codex/qwen-thinking-optimization` checkout from BASE
`e579e85bcf2a83bd3f29d8535476938f8ea78bfd`.

The runner selects an immutable three-item lower-median diagnostic panel and an
immutable nine-item paired panel from the frozen pilot/alternate population.
It provides the exact one-call tripwire, four-profile twelve-call serial
diagnostic, immutable eligible-profile selection, and alternating eighteen-call
paired smoke. Each attempt is persisted through `experiment.RunStore` with
recipe/prompt/schema/seed/capsule provenance, hashes/paths, nullable telemetry,
structural gate results, and measured warm cost at `$2.29/hour`. Quality flags
use only frozen in-memory contexts plus the existing splice, diff, syntax, and
drift helpers. The runner never calls `run_generation` and never writes
production specs, patches, or manifests.

Strict RED/GREEN evidence:

- deterministic panel RED: `python -m pytest -q
  miner/tests/test_qwen_thinking_probe.py -k 'diagnostic_panel or paired_panel'`
  returned `2 failed, 6 deselected`; the minimal panel implementation then
  returned `2 passed, 6 deselected`;
- summary-only telemetry RED: the new `LLMResult` test returned `1 failed`,
  then `1 passed` after attempt-summary fallback preserved HTTP/finish and
  nullable usage fields;
- fresh Task 7 plus probe suite: `63 passed in 60.78s`;
- relevant Qwen/generation/report regressions: `148 passed in 5.37s`;
- tokenizer/probe regressions: `75 passed in 59.92s`;
- RunStore/splice regressions: `54 passed in 0.20s`;
- full miner suite: `780 passed, 1 skipped in 71.26s`.

The legacy parser contract was updated because Task 7 explicitly requires the
complete command set `synthetic`, `longest`, `concurrency`, `tripwire`,
`diagnostic`, `select`, and `paired`; the ownership list omitted that existing
test path, and the scope exception is recorded in the Task 7 report.

No live endpoint, tokenizer audit, SSH/Lambda/container action, real experiment
artifact, historical mutation, 30-capsule pilot, concurrency, push, PR, merge,
or worktree deletion occurred. Delegated reviewer tools were unavailable in
this session; no independent delegated approval is claimed. Required commit
message: `feat(miner): add Qwen thinking calibration smoke`; final SHA is in the
Task 7 report after commit verification.

## Checkpoint 2026-08-21 — Task 7 deep-review repair

The independent Task 7 review returned `REQUEST CHANGES`. Codex Agent 2 is
repairing the existing implementation in the same checkout; Task 8 and live
work remain explicitly out of scope. The repair replaces `experiment.RunStore`
for this surface with a Task-7-local probe-only store, retaining only the
generic `experiment.append_attempts`/raw-byte behavior needed for evidence.

The repair adds retained atomic reservations for every tripwire root, four
diagnostic roots/prefix, paired arm roots/prefix, panel, and comparison target;
reservations fail closed on rerun, collision, construction error, and races.
`QwenClient` receives one optional controller callback after each finalized
transport attempt and before retry/backoff, preserving per-attempt outcome,
HTTP/finish/channel/schema, IDs, timing, telemetry, retry index, and hashes.
Diagnostic/selection/paired artifacts are rehashed and structurally revalidated
against the exact Task 3 recipe-set entries and Task 6 maps before any provider
factory. Final content is one strict JSON value; quality flags use generated
diff/no-change, gutter, syntax, and drift checks with required region headers
excluded from diff-marker detection. Reports render explicit attempt status and
actual supplied-store paths, with reasoning excluded and cost fixed at
`$2.29/hour`.

Repair TDD evidence and final verification are recorded in the Task 7 report;
the prior 1968c276 completion claim is superseded by this repair checkpoint.

## Checkpoint 2026-08-21 — Task 7 second Sol re-review repair

The second independent Sol re-review returned `REQUEST CHANGES` on six
remaining findings. Codex Agent 2 repaired only those findings in separate
commit `5e4c497e5faff5406ffa60be1efe99ab45f7f1d3`:

- calls JSONL and comparison rows now share one full authenticated callback
  attempt representation and digest; validation covers the entire ledger in
  exact call/request/attempt/retry order and rejects unknown, duplicate, extra,
  missing, or reordered rows;
- tripwire, diagnostic, and paired panel/comparison JSON and Markdown targets
  are claimed before provider construction, with retained exclusive claims on
  collision or later failure;
- Qwen persistence callback exceptions escape unchanged after one finalized
  attempt and cannot be reclassified or retried;
- paired selection is mandatory and both recipe objects/paths must match the
  authenticated approved Task 3 entries before reservation/factory creation;
- all Qwen-shaped telemetry and nullable token fields remain in canonical
  attempts, measured elapsed/cost sums across transport attempts, and rejected
  final text is not rendered in Markdown;
- the canonical alternate schema's empty `approach` is accepted while the
  complete trimmed single-JSON gate remains strict.

Strict fix-loop evidence: the combined six-finding RED run was `7 failed, 87
passed, 2 skipped`; the grouped repair run was `24 passed, 2 skipped, 18
deselected`. Task 7/probe passed `95 passed, 2 skipped`; relevant tokenizer,
probe, generation, inference, and Qwen regressions passed `226`; RunStore/splice
passed `54`; and the full miner suite passed `815 passed, 3 skipped`. Modified
file `py_compile` and `git diff --check` exited `0`.

No live endpoint/model/tokenizer call, SSH/Lambda/container action, experiment,
historical mutation, pilot, concurrency, push, PR, merge, or Task 8 work
occurred. No post-repair independent Sol approval is claimed; the live gate
remains closed.

## Checkpoint 2026-08-21 — Task 7 Fable SALVAGE replacement

Fable ruled `SALVAGE`: replace mechanisms rather than layering another guard.
The Task 7 runner now claims exactly one transaction root with one atomic
`mkdir(exist_ok=False)` before provider construction. The root is retained on
all failures; `status.json` is written with exclusive creation last on terminal
completion, and a root without status is an auditable consumed invocation that
cannot be reused. Tripwire and diagnostic artifacts remain in that root;
paired smoke uses one root with `thinking/` and `nonthinking/` subdirectories.
There are no `.task7-claim` sidecars, `os.replace` calls, or runner-created
production specs/patches/manifests.

The Qwen client now separates transport classification/finalization from the
controller callback. Each finalized attempt is appended once, then the
callback runs outside transport exception handling and before retry/backoff;
callback failures propagate as controller/probe failures without mutation or
retry. Freeze validation recomputes quality flags and recommendation from
authenticated raw attempt bytes and serialized frozen quality contexts using
the reviewed splice/diff/syntax/drift helpers; stored derived fields are only
cross-checks.

Fable RED/GREEN evidence in this session: the replacement-focused run was
`7 failed, 7 passed, 96 deselected`; after the A/B/C replacements the focused
Qwen/probe suites were `108 passed, 2 skipped`. Fresh verification was
Task-7/probe `101 passed, 2 skipped`, Qwen `60 passed`, tokenizer/probe `75
passed`, generation/inference/Qwen `155 passed`, and full miner `825 passed, 3
skipped`; report regressions `29 passed`; `py_compile` and `git diff --check`
exited `0`. No live work, Task 8,
historical mutation, push, PR, or merge occurred. Fourth independent Sol
approval, whole-branch review PASS, and founder live authorization remain
separate gates; the Fable repair commit is the next checkpoint action.

## Checkpoint 2026-08-21 — fourth Sol Fable A/C repair

The fresh fourth independent Sol review returned `REQUEST CHANGES` on four
incomplete applications of the existing Fable A/C ruling. The repair keeps the
same transaction-root architecture and no sidecars/signatures. Diagnostic
freeze now reads and decodes only verified content-addressed raw bytes, rejects
ledger text that differs from those bytes, rebuilds quality contexts from the
allowlisted committed capsule/validated-ledger/alternate files, and cross-checks
stored contexts rather than trusting them. Raw paths must be non-symlinked,
inside the exact profile raw directory, content-addressed, and have no extra
artifacts.

Selection now reserves a separate explicit transaction root containing
`selection.json` and terminal `status.json`; completed diagnostic roots receive
no post-status writes. The CLI requires selection ID/output-root arguments and
paired validation authenticates the separate selection transaction plus the
diagnostic hash.

TDD evidence: the new RED group was `8 failed, 53 deselected`; focused trust
GREEN was `8 passed, 1 skipped, 53 deselected`; committed-source pristine
freeze was `1 passed`; Task-7/probe was `113 passed, 3 skipped`; Qwen was `60
passed`; tokenizer/probe was `76 passed`; generation/inference/Qwen/report was
`184 passed`; and full miner was `837 passed, 4 skipped`. `py_compile` and
`git diff --check` exited `0`. No live work, Task 8, historical mutation,
push, PR, or merge occurred. Fresh Sol approval and whole-branch review PASS
remain required. Code repair is `8e5e26415661e02fd88620dcd67ccb87da93403b`,
audit docs are `461e722ab3390255a2ce295d307b0078e83e8f51`, and the runbook path
correction is `47694bdb50cba17e7bdd8ae97c160412bf255eaa`.

## Checkpoint 2026-08-21 — Task 7 SALVAGE_FINAL finalization

Fable's final salvage scope is controller-verified without a new integrity
mechanism. The public diagnostic and paired APIs now require committed source
and recipe paths and internally derive the canonical panel and quality
contexts; the CLI requires `--validated` for both stages and no longer passes
caller-derived payload/context arguments. The one bounded CLI regression was
RED (`1 failed, 54 deselected`) and GREEN (`1 passed, 54 deselected`).

The transaction-root and exact-tree design remains unchanged: one atomic root
per invocation, one paired root with two arm directories, no sidecars, no
post-status writes, and a complete terminal artifact manifest. The consolidated
`lstat`/reparse audit is explicitly bounded against accidental links, junctions,
stray processes, and casual drift; it is not a malicious-local-writer race
closure and does not add handle-based machinery. No live model/tokenizer,
endpoint, SSH, Lambda, container, experiment, pilot, concurrency, historical
mutation, push, PR, merge, or Task 8 work occurred.

Final controller evidence: Task 7 `70 passed, 3 skipped`; qwen probe `54
passed`; Qwen client `60 passed`; tokenizer counts `22 passed`; combined
generation/inference/Qwen/report `184 passed`; and the completed full miner
run `848 passed, 4 skipped in 2291.19s`. Fresh Sol approval, whole-branch
review PASS, and founder live authorization remain pending. Any new Critical or
Important integrity finding in the next Sol review is an automatic
single-ledger `REDESIGN` trigger; no further salvage round is authorized.

## Checkpoint 2026-08-21 — Task 7 live-gate CLI wiring repair

The bounded `select` CLI regression now exercises the existing local
twelve-call diagnostic fixture through `qwen_probe.main(["select", ...])`.
The stale `recipe_path` keyword was removed from the dispatch, and the two
runbook commands now point to committed `miner/out/validated.jsonl`.

TDD evidence: RED reproduced `TypeError: freeze_selection() got an unexpected
keyword argument 'recipe_path'`; GREEN was `1 passed in 63.75s`; nearest
parser/select tests were `2 passed in 0.06s`. `py_compile` was limited to
`miner/qwen_probe.py`, and `git diff --check` passed. No live model/tokenizer,
endpoint, SSH, Lambda, container, experiment, or artifact work occurred; the
live gate remains closed.

## Checkpoint 2026-08-21 — Task 8 live recipe-set tokenizer CLI

The tokenizer-count CLI now accepts an explicit `--recipe-set` manifest and
routes the authenticated ordered recipes from `qwen_probe._load_recipe_set_manifest`
to the existing exclusive `create_recipe_set_artifact` creator. The historical
legacy `--nonthinking-recipe` plus `--thinking-recipe` path remains separate;
mixed and missing mode arguments fail closed.

TDD evidence: the exact recipe-set CLI RED was the old required-pair parser
failure; the mode-validation RED was the old argparse error. GREEN was `2
passed in 0.12s`; legacy CLI plus nearest recipe-set tests were `5 passed in
0.08s`. The Task 8 runbook command targets the v2 artifact and pinned vLLM
commit, with an exclusive preflight guard. No live model/tokenizer, endpoint,
SSH, Lambda, container, experiment, or artifact generation occurred.

## Checkpoint 2026-08-21T08:59:52Z — Task 7 live attempt stopped at tripwire

At HEAD `9c5853fd83cab02bc601dedfadb0a97a861e4fed`, all four Task-7 IDs were absent. The installed remote launch scripts were stale and retained `--structured-outputs-config.enable_in_reasoning=True`; the named container was replaced with the exact pinned corrected Docker envelope, without changing model, revision, precision, sampling, or engine. Preflight and loopback readiness passed. The authorized Task-8 recipe-set tokenizer command completed with schema/coverage/headroom audit PASS and artifact SHA-256 `9c7165ac9774ae773cc32d497a75583780fc1bd25ade3c7fa17b8e5f824b4512`. The exact tripwire then stopped before provider construction because `qwen_probe.py` attempted to load `...\\recipes\\qwen3.8-27b-bf16-thinking-xhigh-v2.json` instead of `...\\miner\\recipes\\...`; exit 1. No tripwire root, chat-completions call, diagnostic, selection, paired smoke, pilot, concurrency run, test, push, or commit occurred.

## Checkpoint 2026-08-21T09:28:29Z — Task 7 v2 tripwire passed; diagnostic stopped pre-provider

Resume gates passed at HEAD `2ade9705c75143631d3e101e8eb07198750d0e7f` with only the authorized dirty paths. The existing tokenizer artifact SHA remained `9c7165ac9774ae773cc32d497a75583780fc1bd25ade3c7fa17b8e5f824b4512`. Fresh tripwire `qwen38-thinking-serving-tripwire-v2` completed one HTTP 200/stop call with non-empty schema-valid final content and `reasoning_and_content` separation; persisted latency was 270212.87 ms, TTFT 5279.95 ms, 14600 completion tokens, 53544 total tokens, zero retries, 54.21 tokens/s, and warm cost `$0.171885`. Token accounting was explicitly ambiguous with two unassigned token IDs. Diagnostic `qwen38-thinking-diagnostic-v1` then stopped before provider construction because the CLI passed `PanelItem` values directly to its payload-only context-budget helper; exit 1. No diagnostic calls, selection, paired smoke, pilot, concurrency run, test, code change, push, or commit occurred; the named container was stopped.

## Checkpoint 2026-08-21T12:51:41Z — Task 7 paired smoke terminal gate

At HEAD `0fbc7522208c0b3bc06e2a79b4095241209d0b8a`, diagnostic v2 completed 12 serial calls and selection v2 froze `thinking-xhigh-selfcheck-v2`; paired v2 persisted all 18 serial calls, then failed closed at its terminal eligibility gate. All paired calls were HTTP 200 with zero retries. The nonthinking arm was structurally eligible `9/9`; thinking was `8/9` and ineligible because its alternate-longest call finished `length` and was marked `apparatus` with an unterminated JSON parse. The named `benchme-qwen38` container was stopped after audit. No retry, changed-setting run, pilot, concurrency run, test, push, or merge occurred.
