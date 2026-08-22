# Qwen DeepSeek Harness development ledger

## 2026-08-22 — Task 4 Qwen tool-calling launcher reconciliation

Task 4 corrected the clean-checkout contract in the three owned Qwen scripts.
Both `run_vllm_gh200.sh` and `preflight_vllm_gh200.sh` now require grouped-help
support for the six pinned flags, run the proven no-model/no-network Qwen3
argument-converter whitespace canary, and record its parser module, alias, and
64-character lowercase SHA-256. The server launch preserves the existing
model/revision/BF16/context/scheduler/prefix-cache/loopback recipe and appends
exactly `--enable-auto-tool-choice --tool-call-parser qwen3_coder`.

`collect_evidence_vllm_gh200.sh` now rejects missing, extra, reordered, or
changed native-tool arguments and records `tool_choice_mode=auto` and
`tool_call_parser=qwen3_coder` only after the full runtime identity and
structured-output fail-closed checks pass. Task 2 and Task 3 used the same
proven remote compatibility launcher envelope, SHA-256
`f8e1bfe7b25d5ca8eecd3e55ddb15bf1afb7aa94dd681f7ec3f53f43ea1beb0d`.

No live model request, inference rerun, full suite, push, PR, merge, or VM
termination occurred. The authorized Lambda action is limited to a fresh
script sync and no-model preflight/parser compatibility probe; the VM remains
running.

## 2026-08-22 — Task 1 and Task 2 apparatus checkpoint

The immutable matched panel is
`docs/miner/2026-08-22-qwen-dsh-alternate-panel.json` with panel SHA-256
`32a0a3dd4013ae7520650a74bbfe07391d936ed6d0a080c3fbbbc7a212676e8f`.
The controller freezes one target path per case, a 900-second wall limit, and
8,192 response tokens. The `plan` command performs no SSH, Docker, network,
filesystem-write, or model call.

Task 1 TDD evidence: the missing-module RED collection failure was followed by
`python -m pytest miner/tests/test_deepseek_harness.py -q` = `4 passed`.

Task 2 currently has focused local evidence only; no Lambda, vLLM, DSH image,
synthetic tripwire, or alternate case has run. Live evidence must record exact
image/package/model/server identities, raw uncompressed session hashes,
workspace manifests, diffs, tool/session telemetry, token/timing fields, and
explicit nulls for unavailable provider metrics.

## 2026-08-22 — synthetic gate stopped as apparatus

Lambda read-only inspection succeeded with the specified key. The pinned vLLM
image `benchme/vllm-gh200:0.27.1-6e448d0` and stopped `benchme-qwen38` were
available; the DSH image was built once as `benchme-dsh:0.1.1-rc.2` and reported
Node `v24.19.0` / DSH `0.1.1-rc.2`.

Fresh synthetic setup IDs `qwen38-dsh-synthetic-tripwire-v1` through `v12`
were consumed only by pre-model apparatus attempts. The final persisted
session was v9's raw DSH JSONL with one session start and no model request;
v10-v12 remained bootstrap-only. The observed terminal defect was DSH
activating HMR and requiring `--expose-internals` even though the composed
config dump showed HMR disabled; Node rejected the `NODE_OPTIONS` workaround.
No model request, tool call, generated edit, quality outcome, or three-case
panel call occurred.

The synthetic gate therefore failed closed as `apparatus` and the matched
alternate panel was not started. DSH containers were removed, the internal
network was removed, `benchme-qwen38` was stopped, and the Lambda VM was left
running. No consumed ID was retried or regenerated after an outcome.

## 2026-08-22 — v13 direct Node-flag repair checkpoint

The focused repair commit `7960a92` changed only the launch path: Docker now
uses `--entrypoint node --expose-internals
 /usr/local/lib/node_modules/@deepseek-ai/dsh/lib/bin.js`; `NODE_OPTIONS` is not
 used. The focused test suite was `7 passed, 1 skipped`, and the no-model
 composed-config dump passed with HMR disabled and only shell/editor enabled.

Fresh `qwen38-dsh-synthetic-tripwire-v13` was run exactly once through the
repaired `run_case.sh`. It failed before any model request or tool call with:
`EACCES: permission denied, mkdir '/evidence/dsh-home/profiles/node_modules'`.
The new root cause is host-side `sudo` creation of `dsh-home`/`home` as
`root:root` while the container is intentionally run as UID/GID `1000:1000`.
Per the bounded sequence, no second repair was attempted and the alternate
panel was not started. v13 is preserved as apparatus evidence; DSH/vLLM,
containers, and the internal network were stopped/removed, and the VM remains
running.

## 2026-08-22 — v14 ownership repair checkpoint

The ownership repair was committed as `fead14b`. It chowns only the staged
workspace and per-run `dsh-home`/`home` directories to `1000:1000` before the
read-only container starts; the container UID, capabilities, root filesystem,
network, profile, prompt, model, and token caps remain frozen.

Fresh `qwen38-dsh-synthetic-tripwire-v14` ran exactly once. The ownership
defect was resolved: the container created its DSH profile/session tree as
UID/GID `1000:1000`. DSH then stopped before inference with the new bootstrap
error `dsh: NO_ADAPTER: no adapter registered for provider "llm-pi-ai"`.
No model request or tool call occurred, so the alternate panel was not
started. v14 evidence and its raw session JSONL remain preserved remotely.
DSH/vLLM, containers, and the internal network were stopped/removed; the
Lambda VM remains running.

## 2026-08-22 — v17 sentinel credential and workspace-root stop

The source-verified credential repair was committed as `a245ea2`. The route
uses `apiKeyEnv: BENCHME_LOCAL_VLLM_NOAUTH`; the runner injects the fixed
non-secret value `benchme-local-vllm-noauth` only inside the internal Docker
network. The base URL remains `http://benchme-qwen38:8000/v1`.

Fresh `qwen38-dsh-synthetic-tripwire-v17` reached a real DSH model session and
produced a non-passing synthetic result. The runner did not set Docker's
working directory to `/workspace`, so DSH started in the image's `/opt/dsh`
cwd while the mounted buggy repository was `/workspace`; the DSH sandbox then
denied the intended workspace edit. The workspace remained unchanged at its
before hash, and the session reported the edit only in `/tmp` rather than in
the mounted workspace. This is apparatus evidence, not a valid model-quality
result; the alternate panel was not started and v17 was not retried.
DSH/vLLM, containers, and the internal network were stopped/removed, and the
Lambda VM remains running.

## 2026-08-22 — v18 workspace working-directory repair and matched panel

The focused repair commit is `5bf2c69`. It adds Docker `--workdir /workspace`
to the existing strict runner and the corresponding focused launch assertion;
all profile, model, prompt, tool, sandbox, network, credential-sentinel, and
token settings remain unchanged. The RED focused command was
`python -m pytest miner/tests/test_deepseek_harness.py -q` with
`1 failed, 6 passed, 1 skipped`; GREEN was the same command with
`7 passed, 1 skipped`. `py_compile`, `git diff --check`, and the read-only
panel `plan` CLI also passed.

Fresh `qwen38-dsh-synthetic-tripwire-v18` ran exactly once. The repaired
working directory allowed a completed DSH turn to inspect the synthetic files,
edit only `synthetic_tripwire.py`, and verify the result mechanically. The
authoritative workspace changed the target from `return 1` to `return 2`, with
no test edit. The DSH image has no Python/pytest, so the synthetic gate is a
mechanical pass with test execution unavailable, recorded as a deviation rather
than a pytest claim. Its raw session is 3,898 JSONL lines, SHA-256
`8e0ba81ee90f0c7dee9fb38eebb2d87926718ea3a71d7cb1c7e403b1d114c725`; it had
one completed turn, 12 model steps, 12 tool calls (9 bash, 3 editor), zero
retries, 4,183 reported output tokens, transcript-derived first-chunk TTFT
8,375 ms, and model-loop latency 82,300 ms. The synthetic workspace before
and after target hashes were
`5d080563b57287276f589c2b2714ef499269efe7405a288b3c1474f5a92bf271` and
`d3fe37235936f63ebabd6ba2bb8d3cf67404555d856dc63b0611fe9b6231ec13`.

Because v18 passed mechanically, the frozen panel
`qwen38-dsh-alternate-3case-v1` was run once, serially, in committed order.
All three sessions completed one turn with zero retries and changed exactly
the named source file; no test/config/reference/oracle file changed. The
DSH image could not execute pytest, and the host had no matching pytest and
Pydantic-core environment, so substantive status is source-level audit only,
not an executable test pass:

| slot | case identity / target | DSH steps / tools | output tokens | TTFT / model-loop latency | target after SHA-256 | session SHA-256 |
|---|---|---:|---:|---:|---|---|
| shortest | `05bc5da8…` / `_typing_extra.py` | 12 / 18 (`bash` 11, editor 7) | 5,587 | 280 ms / 99,237 ms | `31b4ee5e3f1ca46cd01978c783f523b7ce6125c8d102823a1478cd936b2639c6` | `6154aef6efa6f3b8596aa1e8a084606a001a8cd545f9c35657fc6f9f8029224d` |
| lower_median | `332eac4b…` / `fields.py` | 23 / 32 (`bash` 30, editor 2) | 13,903 | 279 ms / 247,476 ms | `99856b15817dcf03dd702c706d69ec6fef06d8ee69ab0ee476e1517b16c1cc2b` | `a3ba1ee44a4d2563095e4f5c4e8eb910d25f080f6f29e7e343d591f1ffc600f1` |
| longest | `061e62ca…` / `json_schema.py` | 18 / 23 (`bash` 17, editor 6) | 5,493 | 278 ms / 98,485 ms | `2c83fab948b425cbca5102ba836715ac9e84aa01e262a5b71a79a0a4e414de33` | `9933049e8ac2a494afa5e76497f920e7b9bb87f9ba362607d1a9df32caa0ffd3` |

The unabridged hashes and exact session paths are retained under the remote
run root `/tmp/benchme-dsh-alternate-3case-v1/` and were copied to the local
operator audit directory. Provider queue time, provider request IDs, and
server-side TTFT/finish-reason fields were unavailable in DSH's raw session;
the recorded TTFT is transcript timestamp-derived first-chunk latency and
the recorded latency is model-loop start-to-turn-end, not full container wall
time. The three source-level fixes were: class-local annotation lookup;
explicit `None` default inclusion; and JSON Schema `number` for float
literal/enum types. No model-quality failure occurred, but executable
substantive validation remains unmeasured.

The vLLM image was `benchme/vllm-gh200:0.27.1-6e448d0`, image ID
`sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`,
served alias `benchme-qwen3.8-27b-bf16`, Qwen revision
`1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, BF16, max context 131,072,
and vLLM `0.27.1`. The DSH image was
`benchme-dsh:0.1.1-rc.2`, image digest
`sha256:5ca38fb1f71144bd2d89205987b3095cff5cc2e722e2fcf095c093d8f19db549`,
Node `v24.19.0`, and DSH `0.1.1-rc.2`. The profile kept nonthinking
(`reasoning: off`, `reasoningEfforts: false`,
`enable_thinking: false`), `maxTokens: 8192`, serial tool calls, and no DSH
retry. DSH did not expose the recipe's direct sampler/seed fields; those are
recorded as unavailable rather than inferred.

The committed panel SHA-256 remained
`32a0a3dd4013ae7520650a74bbfe07391d936ed6d0a080c3fbbbc7a212676e8f`.
The live runner, composed profile, and focused test file SHA-256 values were
respectively
`6af24f24ea3162160a6e932289e2d839b8e43f475523b52a6ed4aa9a6accb736`,
`136dd04bb1951f971cf0c533bfad748a71402b2ebde60c359a8ff35c5db6049`, and
`a394a4da4f4c8a619ecf82a4e1800c406e97696ebd3222508b0da8492503642d9`.

The observed model-loop duration was 445.198 seconds for the three panel
slots; at the frozen `$2.29/hour` instance rate this is approximately `$0.2832`
of model-loop GPU time. The billed container window from vLLM start at
`2026-08-22T12:14:28.729536705Z` through stop at
`2026-08-22T12:42:30Z` was approximately `$1.0695`, including staging and
idle time. DSH containers were removed by `--rm`, the internal network was
removed, vLLM was stopped, no tunnel remained, and the Lambda VM was left
running. No panel case was regenerated or retried.

## 2026-08-22 — post-panel external acceptance audit

The three authoritative before/after source diffs were materialized without
editing their contents under the ignored audit root
`miner/out/dsh-panel-audit/patches/`:

| slot | frozen patch SHA-256 | gold target SHA-256 | external result |
|---|---|---|---|
| shortest | `580e9217e61a279c7f030df29e15c79c0720500fa486a8ea0359196a98cd5c1e` | `d8dadf23bac49eab76aa5bb2d7150e9f7d5c17cfabe2883e684ea700e24d10f1` | `killed:regression` — apparatus-contaminated |
| lower_median | `d98ad686c3da6d2ad20e3a592bb268a6743e49628430afa0893024b509bc2a91` | `92d6a80c8f6e96885f18bacb7ebc41b89246a0ccdb2baf9be645f2468ee9a9cf` | `survived` |
| longest | `47de70f9d0d236664c310cf8bccb68080bc090f2e510d0b28426fed485d0c60a` | `2c83fab948b425cbca5102ba836715ac9e84aa01e262a5b71a79a0a4e414de33` | `survived` |

The existing locked-quarter patch runner performed six evaluations: one GOLD
control and one frozen candidate per case, serially, using the already-present
images `benchme-miner/pydantic:2026q3`, `:2024q1`, and `:2024q3`. All three
images reported `export=frozen`; no dependency was altered and no image was
rebuilt. Every GOLD control survived. Every candidate applied and passed its
phase-1 hidden fail-to-pass oracle: shortest `1/1`, lower-median `3/3`, and
longest `2/2`. Lower-median and longest then survived phase 2 with no
regressions.

The shortest phase-2 `killed:regression` is not a subject-quality result. GOLD
and candidate each had exactly 12,680 status entries with 12,078 passed, 498
skipped, and 104 failures. The runner nevertheless reported 43 regressions
because 43 parametrized node IDs changed between separate pytest sessions:
object addresses, temporary workdir strings, UUIDs, and unordered set/dict
representations are embedded in the IDs. The post hoc normalized-key audit
found 19 raw key substitutions remaining and zero status differences on every
normalized overlap; this diagnostic is not promoted to a new validator or to a
`survived` verdict. The exact existing machinery therefore leaves shortest's
parent-regression gate apparatus-contaminated, while its hidden f2p oracle,
syntax/applicability, source audit, and aggregate phase-2 counts are
preserved.

Independent source comparison against the exact capsule commits confirmed the
longest candidate is byte-equivalent to gold. The shortest candidate is
semantically equivalent to gold's nested `if`/`else` control flow; the
lower-median candidate is semantically equivalent to gold because `default`
and `default_factory` are mutually exclusive under `FieldInfo`'s constructor
invariant. No generated patch was normalized or regenerated.

Raw-session observability was independently recomputed into the ignored
`miner/out/dsh-panel-audit/observability.json`. Prompt SHA-256, session ID,
processed input token sum, output token sum, model steps, tools, retries,
transcript TTFT, model-loop latency, and unavailable request/queue/finish/
sampler/seed fields are recorded there. The recomputed processed-input total
is `85,400 + 293,553 + 165,513 = 544,466`; output total is `24,983`.

The formal acceptance gate is therefore incomplete as a strict `3/3`
external-verifier claim: two candidates are `survived`, and shortest is
preserved as an existing-runner apparatus contamination rather than a model
failure. The source-level audit remains 3/3 gold-equivalent (one byte-exact,
two semantically equivalent). No retry or patch change is authorized.

## 2026-08-22 — v16 nonthinking validation checkpoint

The focused nonthinking repair was committed as `ed6c748`: the configured
Qwen model now uses `reasoningEfforts: false`, while the route remains
`reasoning: off` and `chatTemplateKwargs.enable_thinking: false`.

Fresh `qwen38-dsh-synthetic-tripwire-v16` ran exactly once. Adapter activation
and nonthinking validation succeeded, but the run stopped before any model
request or tool call with `PI_AI_ERROR: No API key for provider: llm-pi-ai`.
No credential was added or inferred. The alternate panel was not started.
v16 evidence is preserved remotely; DSH/vLLM, containers, and the internal
network were stopped/removed, and the Lambda VM remains running.

## 2026-08-22 — v15 adapter-route checkpoint

The source-backed adapter-route repair was committed as `46978f0`. The final
composed dump showed `dsh-llm-pi-ai` with a registered `providers.llm-pi-ai`
route, `api: openai-completions`, the pinned private endpoint, compat settings,
and the served model catalog.

Fresh `qwen38-dsh-synthetic-tripwire-v15` ran exactly once. The dormant-route
defect was resolved, but DSH stopped before inference with the installed
adapter's validation error: `reasoningEfforts offers no level beyond "off";
declare a thinking level, or set reasoningEfforts to false for a
non-reasoning model`. No model request or tool call occurred, so the alternate
panel was not started. v15 evidence is preserved remotely; DSH/vLLM,
containers, and the internal network were stopped/removed, and the Lambda VM
remains running.

## 2026-08-22 — Task 2 optimized serial panel checkpoint

At reviewed commit `64b414413388a4218b2b288bfb4561c08541857e`, exact
pre-registration is preserved under `miner/out/dsh-optimization/` for
`qwen38-dsh-finish-budget-tripwire-v1`, optimized panel
`qwen38-dsh-alternate-3case-optimized-v1`, and baseline
`qwen38-dsh-alternate-3case-v1`. Panel SHA-256 is
`32a0a3dd4013ae7520650a74bbfe07391d936ed6d0a080c3fbbbc7a212676e8f`;
the optimized plan is `72f3c5b95df7afc98ae3678ad31bf0ce3398fb776557e13e5205f0b473213bb6`.
The frozen model was Qwen/Qwen3.8-27B revision
`1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, BF16, nonthinking, response cap
8192, DSH retries 0, serial tools, max 16 steps. DSH was built as
`benchme-dsh:qwen-dsh-optimized-64b4144-20260822`, digest
`sha256:c3304cfddd2cd6e9d9598ebd20f3876cfcb7890881ef8d13cf542b06668e7be3`;
vLLM remained `benchme/vllm-gh200:0.27.1-6e448d0`, digest
`sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`.
The complete treatment/source hash set is in `pre-registration.json`.

Tripwire v1 stopped pre-model at Docker permission denial; v2 stopped
pre-model at the vLLM auto-tool-choice compatibility rejection. Both were
apparatus-only. Fresh v3 was preregistered with the compatibility launcher
attestation, then passed exactly once: 5 requests/tools, 11,142 input, 472
output, 11,614 total tokens, 17,081 ms loop, TTFT
`8470/109/105/167/115` ms, zero retries, target-only/non-empty/syntax-valid,
final edit 4 and finish step 5. Raw session SHA-256:
`4cdf64a492f52fd732cabd1957905d1776b0fe655c505f0d4aead449a11bc503`.

The exact panel then ran once serially in frozen order. All cases had zero
retries, completed finish steps, target-only/non-empty/syntax-valid/applicable
edits, and provider queue time null:

| slot | steps/tools | input/output/total | TTFT ms | loop ms | before -> after target SHA-256 | diff / session SHA-256 |
|---|---:|---:|---|---:|---|---|
| shortest | 5 / 6 | 21,402 / 3,402 / 24,804 | 274/199/200/200/110 | 59,613 | `443133beb3448d44bfaa7dcabcd7a852e9abd270746c7629b5ee97361de9081f` -> `0c2127b531076ef4d47d28161a69e1a78f3f9e07136be39676765eb4c09da95b` | `7d7f3a80d47d3656bde04f1f2c21db103404f0d45d7f22c93d6c0af540ace2b` / `be32093f2977c5f0e145ed8d084fae611cbffaedb196f2ed4f4524fedb704efc` |
| lower-median | 15 / 16 | 285,293 / 17,636 / 302,929 | 275/204/243/567/123/221/227/213/284/231/232/234/266/171/167 | 313,130 | `d813d8cc32cb50056a1197e5972af774304ee40e347b100fc01fc4f1449530f1` -> `af5c6f2624a0f10ffa721c24a2cfc34be98f44b3af342e559946baa377d09dd2` | `82cc70b26e0bb8a48c6b97afb13970fbf3c58fbbaa973c060c239dd772108a1f` / `34db5804ebdb7a843a69313a23504f2c2796311196dcaa40eb8ad99c14e02150` |
| longest | 8 / 11 | 40,037 / 1,921 / 41,958 | 267/193/194/113/177/115/196/110 | 34,468 | `1ef213e06b7fd06497c2679c84ad77194d90f4c98e8bcdd800e87eb8779009d8` -> `2c83fab948b425cbca5102ba836715ac9e84aa01e262a5b71a79a0a4e414de33` | `0999a99b7aba8de62e50a0ac0512d001b8e78006198d37906f7e97dc936680c1` / `7751fa39661607723b99b8aba9569cf49d1c6ac926bdd90cc7e2ebf3a7459f13` |

Panel aggregate was 28 steps, 33 tools, 346,732 input, 22,959 output, and
407,211 ms model-loop latency (median 8 steps). The median-step target passed;
output and latency targets missed their caps (16,239 and 333,898): reductions
were 8.10% and 8.53% against baseline 24,983 output and 445,198 ms.

The locked-quarter external audit ran six evaluations serially; all GOLD
controls survived, lower-median and longest survived, and shortest reached its
phase-1 hidden oracle but was reported `killed:regression`. GOLD and candidate
each had 12,680 phase-2 entries; canonicalized run-identity/address/temp-path
and unordered set/dict representations produced 12,680/12,680 key overlap and
zero status differences. Shortest is therefore recorded as
`apparatus-contaminated`, not upgraded to raw `survived`: 2/3 raw survived,
1/3 apparatus-contaminated, with no valid model-quality failure. Evidence is
in `miner/out/dsh-optimization/external/patchruns-v2.jsonl` and the patch
manifest.

Focused local checks passed: qwen ops `63 passed`, DSH harness `9 passed,
1 skipped`, budget-core Node tests `3 passed`, and harness `py_compile`.
No full suite ran. Final Lambda verification found the Qwen container exited,
no DSH/model process or local port-18000 tunnel, and the VM remained running.
Full report: `.superpowers/sdd/2026-08-22-qwen-dsh-optimization/task-2-report.md`.

## 2026-08-22 — Task 3 bounded case-level concurrency benchmark

At clean starting commit `194abb8a9343c082fedcf2142fbd4dcff3b0eaac`, exactly
six synthetic repositories were frozen before vLLM: two 20–25 KB targets,
two 45–55 KB targets, and two 100–115 KB targets. The ordered panel was
`c01,c02,c03,c04,c05,c06`; panel SHA-256 is
`5d01d1cb70a4725a95f21c21da1a34e37f16cef5a12736fa2b181c4f4a9d866b` and the
immutable pre-registration SHA-256 is
`fad34a66e31418d8ecf8ce732d742b282e27cd28ec042feffce4e0c84f8b15a3`.
Fresh IDs were preregistered in order:
`qwen38-dsh-concurrency-j1-v1`, `qwen38-dsh-concurrency-j2-v1`, and
`qwen38-dsh-concurrency-j4-v1`. The DSH image/profile/model/vLLM envelope,
nonthinking mode, 8192 response cap, 16-step cap, zero retries, and
`maxParallelToolCalls: 1` were held fixed; only client jobs changed.

All three arms completed with 6/6 qualified target-only edits, zero failures,
and zero retries. Warm-GPU cost uses `$2.29/GPU-hour`:

| jobs | wall | qualified edits/hour | p95 case latency | cost/edit | input/output tokens | steps/tools |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 243,448 ms | 88.73 | 71,470.2 ms | $0.02581 | 362,978 / 12,693 | 47 / 52 |
| 2 | 133,708 ms | 161.55 | 54,876.2 ms | $0.01418 | 291,900 / 11,717 | 45 / 47 |
| 4 | 60,746 ms | 355.58 | 44,659.5 ms | $0.00644 | 263,626 / 9,691 | 43 / 48 |

The jobs=1 p95 reference was 71,470.2 ms, so the 2x stop threshold was
142,940.5 ms; neither later arm crossed it. GPU utilization peaked at 100%
and memory at 89,584/97,871 MiB in each arm. Prometheus exposed prefix-cache
hit ratios of 82.23%, 82.06%, and 81.53% for jobs 1/2/4; direct KV usage was
unavailable and waiting requests remained zero. Jobs=4 is selected by the
preregistered qualified-throughput-first rule, with p95 stability and cost
confirming the choice. Full evidence and concerns are in
`.superpowers/sdd/2026-08-22-qwen-dsh-optimization/task-3-report.md`; raw
evidence is ignored under `miner/out/dsh-concurrency`. The DSH containers,
18 Task 3 networks, and vLLM service were stopped; port 8000 was clear and
the Lambda VM remained running. Focused DSH harness verification was `9
passed, 1 skipped`; no full suite, push, PR, or merge occurred.
