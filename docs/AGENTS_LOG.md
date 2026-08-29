# BenchMe — Agent Contribution Log

Central register of AI-agent work on this project. **Every agent session that produces a durable
artifact or a decision MUST append an entry here before finishing.** Read this file first, before
doing anything else — it tells you what already exists, what was decided, and what is contested.

---

## How to use this file

**Before starting work**
1. Read this log top to bottom. It is ordered newest-first.
2. Read the handoff document of the most recent agent whose scope overlaps yours.
3. Check the **Contested / Superseded** table before acting on any earlier conclusion.

**Before finishing work**
1. Append an entry using the template below. Newest entries go at the top of the Session Register.
2. If you overturned an earlier conclusion, add a row to **Contested / Superseded**.
3. If you produced a durable artifact, add it to the **Artifact Index**.
4. Never edit another agent's entry. Supersede it with a new one and cross-reference.

**Agent naming**: `<surface> agent <n>` — e.g. `cowork agent 1`, `claude-code agent 1`,
`codex agent 1`. Increment `n` per surface. Record the model you ran on; conclusions are not
model-independent.

**Entry template**

```markdown
### <agent-id> — <YYYY-MM-DD>
- **Model / surface**: <e.g. claude-opus-5 via Cowork>
- **Scope**: <one line — what you were asked to do>
- **Inputs read**: <files, dirs, external sources>
- **Artifacts produced**: <paths, relative to repo root>
- **Decisions made**: <bulleted, each one actionable>
- **Conclusions overturned**: <what you disagreed with and why, or "none">
- **Open questions left**: <what the next agent must resolve>
- **Cost / effort**: <rough, if known>
```

---

## Session register

### codex agent 10 - 2026-08-25 (guarded OpenCode Go full 30-capsule pilot)

- **Model / surface**: Codex desktop orchestrator with GPT-5.6 Luna Max Fast/priority implementation and read-only review agents; treatment model `opencode-go/deepseek-v4-flash` through OpenCode Go 1.18.15.
- **Scope**: Design, implement, safety-gate, run, externally validate, source-adjudicate, and compare the exact 30-specification / 36-alternate / 120-semantic OpenCode Go panel against Qwen DSH and the historical Claude arm.
- **Inputs read**: frozen 30-capsule and callable manifests, existing DSH staging/prompt/validation contracts, historical Claude manifests/results, OpenCode 1.18.15 preflight/config/session exports, all v7 raw traces/guard ledgers/terminal rows, and DSH v4 external results.
- **Artifacts produced**: guarded OpenCode controller/runner/plugin and focused tests; append-only evidence under `miner/out/opencode-go/`; `docs/miner/2026-08-24-opencode-go-full-30-pilot.md`; `docs/miner/2026-08-24-opencode-go-survivor-adjudication.jsonl`; `docs/miner/2026-08-24-opencode-go-full-30-pilot-evidence-inventory.json`; and verified local archive `miner/out/opencode-go/opencode-go-full30-complete-evidence-v1.tar.gz`.
- **Decisions made**: freeze one attempt and zero retries per logical key; give specs no tools, alternates parent source plus fresh spec, and semantics gold source plus reference diff/angle; allow only guarded source read/glob/grep/edit; preserve every apparatus identity; continue through quality/no-change outcomes; validate all non-empty patches under fresh NULL/GOLD controls; count source correctness only after independent source-only adjudication.
- **Conclusions overturned**: the earlier assumption that a direct structured/splice path was necessarily safer or more dependable is not supported by this panel. The guarded agentic OpenCode path completed 155 candidate patches without unsafe access or validation apparatus and materially exceeded the historical Claude arm's end-to-end patch yield.
- **Open questions left**: none for delivery. DSH survivors still lack equivalent source-only adjudication, and subscription-amortized OpenCode cash cost/quotas are not exposed by the run artifacts; both are comparison limitations, not blockers.
- **Verification / runtime**: exact v7 accounting is 186/186 unique clean terminal rows, 1 attempt each, 0 retries; v2 validation is 120 clean controls plus 155/155 applicable candidates with 66 hidden kills, 32 regression kills, 57 survivors, and 0 apparatus/unstable rows; independent source review classified 26/29 alternate survivors exact/equivalent and 28/28 semantic survivors valid mutants; all 186 exports and guard ledgers were audited; exact credential scan found 0 matches across 3,046 archived files; archive SHA-256 `9bf38a3ed72d1f4a29cd00069583a774c766d646cec8561f9d3537df340fbd18`; final Luna Max Fast/priority read-only review returned APPROVE with no Critical or Important findings. Focused verification was 156 passed / 3 skipped plus Node 8 passed / 2 skipped. No push, PR, merge, GPU/VM work, or historical evidence mutation.

### codex agent 9 - 2026-08-23 (Task 5 v5 endpoint apparatus stop)

- **Model / surface**: GPT-5 via Codex desktop.
- **Scope**: Repair the v4 Qwen base URL boundary, rebind the same no-valid-outcome capsules to v5, and perform the single authorized v5 pre-provider continuation.
- **Inputs read**: v4 apparatus-stop evidence/preregistration, frozen v4 context/freeze records, Qwen client/generation/context/DSH controllers, tokenizer sidecar, Lambda runbooks, pinned HF snapshot/image, focused Python/Node tests, and the frozen three-case source metadata.
- **Artifacts produced**: v5 active-ID/preregistration updates, central Qwen `/v1` URL/model-preflight helper and focused tests, v5 sidecar/freeze evidence under `miner/out/qwen-pipeline-rd/qwen38-task5-v5-tokenizer-sidecar-preflight-v1/` and `...-v2/`, and the v5 live `/v1/models` stop packet.
- **Decisions made**: preserve v4 as a three-attempt HTTP-404 apparatus failure with zero model output/tokens; reuse the same frozen capsules only because no valid v4 outcome existed; require exact `http://127.0.0.1:18000/v1`, derive `/v1/chat/completions` through the central helper, and require model-card revision attestation before provider construction; stop permanently when actual vLLM `/v1/models` omitted the revision field.
- **Conclusions overturned**: none. The v5 gate has no model-output or quality denominator; the stop is a pre-provider endpoint identity apparatus failure.
- **Open questions left**: Council must decide whether the serving apparatus can expose an exact revision in `/v1/models` or provide an approved attested companion identity. No v6 endpoint loop, DSH alternate, semantic treatment, or Task 6 is authorized by this continuation.
- **Verification / runtime**: RED then GREEN focused URL/model-preflight `9 passed`, context/freeze/dispatch `32 passed`, active-v5 ordering `2 passed`, Node review `3 passed` plus batch subset `22 passed`, pycompile and Node syntax passed. Pinned Qwen image `sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9` started once; `/v1/models` response SHA `3fe000c7d27efd1a1f9582ab31190989589cae977eed31a2e15a2c9f2f0afbc0`; provider/chat/spec/DSH calls `0`; container, tunnel, and exited container were stopped/removed; VM remains running. No full suite, push, PR, merge, or Task 6.

### codex agent 9 - 2026-08-23 (Task 5 v4 offline tokenizer sidecar and spec apparatus stop)

- **Model / surface**: GPT-5 via Codex desktop.
- **Scope**: Continue the authorized v4 panel after an attested offline tokenizer sidecar and context freeze, preserving v1-v3 evidence and stopping before DSH when the prerequisite spec transport failed.
- **Inputs read**: current v4 preregistration and bounded-read runbook, Qwen/vLLM Lambda runbook, Qwen context/generation/client controllers, frozen 30-capsule source metadata, prior Task5/DSH/custom exclusions, and prior no-model stop evidence.
- **Artifacts produced**: fixed sidecar controller `miner/qwen_tokenizer_sidecar.py`, fixed container runner `ops/qwen/qwen_tokenizer_sidecar_runner.py`, focused fake-runner tests `miner/tests/test_qwen_tokenizer_sidecar.py`, exact sidecar identity in the v4 preregistration/runbook, and ignored evidence under `miner/out/qwen-pipeline-rd/qwen38-task5-v4-tokenizer-sidecar-preflight-v1/`, `...-v2/`, and `...-v3/`.
- **Decisions made**: inspect the Lambda HF snapshot and pinned image read-only; require canonical JSON, exact runtime/artifact/template/input/ID hashes, `return_dict=false`, read-only exact snapshot/blob mounts, `--network none`, and no model import in the sidecar; mechanically freeze `2e454031dd0d777d2565188555cc9140989f3343`, `00b4b4fe9548cdf9195f5909d922b1de8f59850f`, and `050972eb42e0d42fa5a7cf0da8cd480506e2af3e`; retire the first invalid freeze after the focused diff-hash fix; preserve exactly three v4 HTTP-404 apparatus attempts with zero retries; do not run DSH, semantic treatments, or Task6.
- **Conclusions overturned**: none. The v4 spec gate has no valid model-output denominator; the failure is transport apparatus caused by omitting `/v1` from the base URL, not a Qwen quality result.
- **Open questions left**: the consumed v4 experiment ID must not be resumed. A fresh versioned experiment identity and preregistration are required before correcting the base URL and making another provider request; alternate DSH development remains unstarted.
- **Verification / runtime**: read-only image/snapshot inspection passed; sidecar fake-runner `13 passed`; the focused context/spec/Qwen union was `122 passed`; exact offline sidecar canary returned 30 IDs with response SHA `a2c6e57d874c0aa1d6afeda95453ee0c17bae61b22c49deb414a143a2169eaf1`; endpoint regression `3 passed`; v4 spec attempts were `3/3 apparatus`, `1 attempt` each, `0 retries`, HTTP 404, with elapsed `236.9421/334.7017/425.2935 ms`; Qwen image digest `sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`; Qwen/DSH containers, tunnel, and network-facing process were stopped/removed; VM remains running. No full suite, push, PR, merge, or Task6.

### codex agent 9 - 2026-08-23 (Task 5 bounded-read v4 context/lint continuation)

- **Model / surface**: GPT-5 via Codex desktop.
- **Scope**: Implement the council-approved conservative-intersection bounded specification context and leakage lint v2 locally, with no live model/provider calls.
- **Inputs read**: immutable v3 ledger/evidence boundary, bounded-read controller and focused tests, existing Qwen tokenizer identity apparatus, frozen 30-capsule metadata, preregistration/runbook, and prior DSH/custom exclusions.
- **Artifacts produced**: `miner/qwen_spec_context.py`, v2 lint additions in `miner/prompts.py`, v4 identity wiring in `miner/deepseek_harness.py` and `ops/dsh/benchme-bounded-read-core.mjs`, focused `miner/tests/test_qwen_spec_context.py`, `docs/miner/2026-08-23-qwen-task5-bounded-read-v4-preregistration.json`, and updates to the bounded-read runbook and Qwen development ledger.
- **Decisions made**: preserve `spec_leaks` v1 and v3 records; require exact v2 lint version/hash for v4; bound source-only context before provider dispatch; fail closed on missing/mismatched exact tokenizer or required-path/token overflow; apply the existing mechanical small/large/multi selection policy only after context preflight; exclude all prior valid/v1/v3 capsule identities; keep v4 selection and live roots deferred to the authorized Phase 2.
- **Conclusions overturned**: none; v3 remains immutable and its substantive classification was not relabeled.
- **Open questions left**: authorized Phase 2 must perform the actual v4 context preflight/freeze, prove new roots and logical keys absent, then separately run the exact spec and bounded-read gates; no v4 capsule is frozen here.
- **Verification**: expected RED was missing `miner.qwen_spec_context`; GREEN was `8 passed` for context/lint/freeze tests and `12 passed, 79 deselected` for the selected context/generation/bounded-read identity union. No full suite, SSH, Lambda, network, model, Task 6, push, PR, or merge.

### codex agent 9 - 2026-08-23 (Task 5 bounded-read Phase2 v2/v3 continuation)

- **Model / surface**: GPT-5 via Codex desktop.
- **Scope**: Continue Phase2 after the approved long-path fix, preserving v1 evidence and stopping before alternate DSH when the fresh prerequisite spec gate failed.
- **Inputs read**: current bounded-read controller/core/tests, prior v1/v2 freeze metadata and Task5/DSH/custom identity records, frozen 30-capsule source, Qwen/DSH runbooks, and Lambda runtime metadata.
- **Artifacts produced**: ignored v2 retirement/v3 freeze and spec evidence under `miner/out/qwen-pipeline-rd/phase2/`, ignored Council packet `miner/out/qwen-pipeline-rd/phase2/council-decision-request-bounded-read-v2-v3-stop.md`, and focused v3 identity/chunking support in `miner/deepseek_harness.py` and `ops/dsh/benchme-bounded-read-core.mjs` with tests.
- **Decisions made**: retire the partial v2 pre-provider scaffold after the 2,023-line bounded-coordinate RED; use the authorized fresh v3 identity; mechanically select `1c698d7a6e3159070884bb8ba1a14ef7476e8194`, `52599452379995ce14f369ed7debe6410cc78c67`, and `0ca1cf2649fc2f0d7fa795a65d9c84aef62ef462`; run exactly three jobs=2 prerequisite specs; preserve all three durable responses; fail closed because the multi-file spec leaked symbols; do not regenerate or launch alternate DSH; block Task6.
- **Conclusions overturned**: none. The result is a prerequisite spec-usability failure, not a bounded-read model-quality conclusion.
- **Open questions left**: Opus/Sol must rule on whether a further fresh identity is authorized after the v3 spec leak. The current tool surface had no thread-message dispatcher, so the packet was prepared but not sent.
- **Verification / runtime**: v3 freeze had zero pre-freeze calls; v3 spec run had 3/3 raw/hash/attempt/schema-valid rows, exactly three HTTP-200 provider calls, one attempt and zero retries; focused v3 Python/Node identity tests passed. The Qwen container exited after 320.374753 seconds (approximately `$0.203794`); local/remote model services, network, and tunnel were stopped; VM remains running. No full suite, push, PR, merge, or Task6.

### codex agent 9 - 2026-08-23 (Task 5 bounded-read Phase 2 prerequisite stop)

- **Model / surface**: GPT-5 via Codex desktop.
- **Scope**: Execute the freshly authorized bounded-read Phase 2 in the existing `codex/qwen-dsh-prototype` worktree, stopping at the first failed prerequisite gate without rerunning old outcomes or starting the DSH panel.
- **Inputs read**: Task 5 brief/plan/design, bounded-read preregistration and Phase 1 runbook, current Qwen/DSH/generation/evidence controllers, prior DSH/custom-agentic evidence, frozen 30-capsule source, and Lambda/Qwen runbooks.
- **Artifacts produced**: ignored Phase 2 freeze/spec evidence under `miner/out/qwen-pipeline-rd/phase2/`, ignored Council packet `miner/out/qwen-pipeline-rd/phase2/council-decision-request-bounded-read-phase2.md`, and the focused Windows long-path evidence-store fix in `miner/experiment.py` with regression coverage in `miner/tests/test_experiment.py`.
- **Decisions made**: freeze exactly `0061aabcfd6a521d9801282af88e5b2f146b2780`, `2f4723f64b8e034fcc9c35eb756c8b4c724e3408`, and `0d33ece12cd7c03af997c2ecde6dd7718d1bd044` in small/large/multi order; run the exact fresh spec-input ID once with jobs=2; classify the prerequisite as failed because 0/3 complete durable handoffs were available; preserve the valid-but-raw-missing small row and the two HTTP-200 consumed responses; do not retry, regenerate, or launch the alternate panel; block Task 6.
- **Conclusions overturned**: none. The fresh Phase 2 gate did not support a model-quality conclusion because the persistence apparatus failed before a complete handoff.
- **Open questions left**: Opus/Sol must rule on whether a new versioned repair may restart from the frozen capsules. The current tool surface had no thread-message dispatcher, so the packet was prepared but not sent.
- **Verification**: remote vLLM readiness and private DSH transport passed; remote log recorded exactly two HTTP-200 chat-completion POSTs; focused raw-store tests were `3 passed, 42 deselected`, focused experiment subset `6 passed, 39 deselected`, and `py_compile` passed. Lambda model wall time was 1,302.692519 seconds, approximately `$0.828657` at `$2.29/GPU-hour`; provider call-cost fields were `$0.00`. Qwen/DSH containers, the internal network, and SSH tunnel were stopped; the Lambda VM remains running. No full suite, Task 6, push, PR, or merge.

### codex agent 9 - 2026-08-23 (Task 5 Qwen specification/DSH/semantic gate)

- **Model / surface**: GPT-5 via Codex desktop.
- **Scope**: Execute the fresh three-case Task 5 Qwen spec canary, validator controls, jobs=4 DSH alternate gate, matched semantic treatments, audit, shutdown, and decision handoff.
- **Inputs read**: applicable design/plan/brief/preregistration, Qwen/DSH controllers and runbooks, prior DSH/custom-agentic evidence, validator records, and the frozen three-case source metadata.
- **Artifacts produced**: `docs/miner/qwen-pipeline-development-ledger.md`, ignored Task 5 raw evidence under `miner/out/qwen-pipeline-rd/`, DSH host-Node portability fixes in `ops/dsh/run_case.sh` and `ops/dsh/run_batch.sh` with focused tests, and the ignored council decision request.
- **Decisions made**: preserve validator instability and the semantic DSH case-id deviation as apparatus contamination; accept the 3/3 spec canary; fail the alternate gate at structural 1/3/source-level 1/3 and latency p95 197.115 s; select direct semantic treatment by valid plausible-wrong count 2 vs 1 but fail its 2/3 structural gate; block Task 6; stop live tuning.
- **Conclusions overturned**: none; the fresh evidence did not support the preregistered quality gates.
- **Open questions left**: Opus/Sol must rule on whether the large/multi-file DSH failures require a task-contract/runtime redesign or a new fresh panel. The current tool surface did not expose thread-message dispatch, so no external council message was sent.
- **Cost / effort**: Lambda estimate approximately `$2.00` at `$2.29/GPU-hour`; Qwen call cost fields `$0.00`. Focused DSH launcher tests: `9 passed`; no full suite, push, PR, merge, or Task 6.

### codex agent 8 - 2026-08-22 (Task 4 Qwen launcher contract reconciliation)

- **Model / surface**: GPT-5 via Codex desktop.
- **Scope**: Reconcile the checked-in Qwen native-tool launcher contract with
  the proven Task 2/3 remote compatibility envelope, without a model request.
- **Inputs read**: Task 4 brief, the owned Qwen scripts/tests/runbook, and the
  existing Task 2/3 DSH compatibility evidence.
- **Artifacts produced**: `ops/qwen/run_vllm_gh200.sh`,
  `ops/qwen/preflight_vllm_gh200.sh`, `ops/qwen/collect_evidence_vllm_gh200.sh`,
  focused `miner/tests/test_qwen_ops.py` coverage, the operator runbook, and
  the Task 4 report.
- **Decisions made**: require all six grouped-help flags; preserve the exact
  `auto` / `qwen3_coder` argument order; run the identical no-model/no-network
  Qwen3 whitespace canary in start and preflight; fail closed on runtime drift;
  retain `enable_in_reasoning=False` with no structured-output override.
- **Conclusions overturned**: the prior clean-checkout contract's prohibition
  of native-tool flags was stale; Task 2/3's proven remote envelope is now
  represented in the checked-in scripts and tests.
- **Verification**: strict TDD RED was captured before script edits; focused
  GREEN and authorized no-model Lambda preflight evidence are recorded in the
  Task 4 report. No live model request, full suite, push, PR, merge, or VM
  termination occurred.
- **Open questions left**: none for this bounded launcher reconciliation.

### codex agent 8 - 2026-08-22 (DSH post-panel external acceptance audit)

- **Model / surface**: GPT-5.6 Luna at xhigh via Codex desktop.
- **Scope**: Audit the three frozen DSH patches through the existing locked-quarter patch runner, without model calls or patch regeneration.
- **Inputs read**: frozen DSH sessions/prompt hashes, authoritative before/after files, exact capsule/parent records, `miner/patchrun.py`, `miner/quarters.py`, and existing quarter images.
- **Artifacts produced**: ignored frozen patch artifacts, external patch-run records/logs, source-equivalence comparison, and recomputed observability under `miner/out/dsh-panel-audit/`; post-panel results in the DSH ledger.
- **Decisions made**: preserve the shortest `killed:regression` as apparatus-contaminated because the existing comparator keys dynamic parametrized pytest IDs; do not normalize the runner, rerun a patch, or promote the post hoc key diagnostic to a new validator. Record the strict gate as incomplete: lower-median and longest survived, shortest's hidden f2p passed but phase-2 regression status was not trustworthy.
- **Conclusions overturned**: the prior unqualified source-level `3/3` panel impression is narrowed to `3/3` gold-equivalent source audit, with only `2/3` strict external-runner acceptance.
- **Verification**: all three GOLD controls survived; candidate phase-1 f2p passed `1/1`, `3/3`, and `2/2`; lower-median and longest survived phase 2. Shortest GOLD and candidate had identical aggregate phase-2 status counts but 43 unstable raw node IDs, causing the existing runner's apparatus-contaminated regression verdict. Processed input sums independently recomputed to `85,400`, `293,553`, `165,513`; outputs to `5,587`, `13,903`, `5,493`.
- **Open questions left**: repair and separately preregister a stable phase-2 node identity contract before any future DSH evaluation; no current patch or model call should be repeated.

### codex agent 8 - 2026-08-22 (DSH v18 repair and matched-panel completion)

- **Model / surface**: GPT-5.6 Luna at xhigh via Codex desktop.
- **Scope**: Add only Docker `--workdir /workspace`, run synthetic v18 once, and on its mechanical pass run the frozen three-case panel once serially.
- **Inputs read**: v17 evidence, the controlling DSH plan/spec/research/runbook, current runner/profile/tests, exact panel, and exact Pydantic parent blobs.
- **Artifacts produced**: focused runner/test repair in commit `5bf2c69`; v18 and panel evidence recorded in `docs/miner/qwen-dsh-development-ledger.md`.
- **Decisions made**: preserve v1-v17; accept v18 as a mechanical synthetic pass because the target-only edit succeeded while recording the DSH image's missing pytest as a deviation; execute the exact panel once in order; classify all three source-level correct diffs as unvalidated by executable tests rather than claiming a test pass; stop DSH/vLLM/network and leave the VM running.
- **Conclusions overturned**: none.
- **Verification**: focused RED was `1 failed, 6 passed, 1 skipped`; GREEN was `7 passed, 1 skipped`, with `py_compile`, `git diff --check`, and the read-only plan CLI passing. v18 used one turn, 12 model steps, 12 tools, zero retries. Panel slots completed with 18/32/23 tool calls respectively, zero retries, target-only diffs, and source-level fixes matching all three behavior specifications. DSH transcript timestamps supplied TTFT/model-loop latency; provider queue, IDs, and server finish fields were unavailable. No Python/pytest was present in the DSH image.
- **Open questions left**: executable quarter-environment validation and Agentless adaptation remain future work; this bounded DSH result is not a production integration or a fully test-validated quality rate.

### codex agent 8 - 2026-08-22 (DSH v17 sentinel and workspace-root stop)

- **Model / surface**: GPT-5.6 Luna at xhigh via Codex desktop.
- **Scope**: Add the fixed internal no-auth sentinel binding and run synthetic v17 exactly once.
- **Inputs read**: installed adapter credential source/README, v16 evidence, focused tests, and composed config dump.
- **Artifacts produced**: sentinel profile/runner/test repair in commit `a245ea2`; v17 apparatus checkpoint in the DSH ledger.
- **Decisions made**: use only `BENCHME_LOCAL_VLLM_NOAUTH=benchme-local-vllm-noauth` on the internal route; stop after v17 exposed the missing `/workspace` working-directory mount; do not classify it as model quality or retry/panel-run.
- **Conclusions overturned**: none.
- **Verification**: RED was the absent sentinel/private-route assertions; GREEN was `7 passed, 1 skipped`, `py_compile`, diff check, and config dump. v17 created a real DSH session but left the workspace unchanged because DSH ran from `/opt/dsh` and sandbox-denied `/workspace` edits.
- **Open questions left**: a new bounded repair must set the container working directory to `/workspace`; the exact alternate panel remains unconsumed.


### codex agent 8 - 2026-08-22 (DSH v16 nonthinking validation stop)

- **Model / surface**: GPT-5.6 Luna at xhigh via Codex desktop.
- **Scope**: Apply the exact adapter-required `reasoningEfforts: false` nonthinking repair and execute synthetic v16 exactly once.
- **Inputs read**: v15 evidence, frozen profile, focused tests, and composed config dump.
- **Artifacts produced**: nonthinking profile/test repair in commit `ed6c748`; v16 apparatus checkpoint in the DSH ledger.
- **Decisions made**: preserve `reasoning: off` and `enable_thinking: false`; do not add credentials or run another repair after the new pre-model credential error; do not start the alternate panel.
- **Conclusions overturned**: none.
- **Verification**: RED was the absent boolean assertion; GREEN was `7 passed, 1 skipped`, `py_compile`, diff check, and config dump. v16 activated the adapter but stopped with `PI_AI_ERROR: No API key for provider: llm-pi-ai` before inference/tool use.
- **Open questions left**: credential handling for the private OpenAI-compatible route requires a new bounded authorization; exact panel remains unconsumed.


### codex agent 8 - 2026-08-22 (DSH v15 adapter-route stop)

- **Model / surface**: GPT-5.6 Luna at xhigh via Codex desktop.
- **Scope**: Identify and repair the precise dormant `llm-pi-ai` route defect, then execute synthetic v15 exactly once.
- **Inputs read**: installed DSH `0.1.1-rc.2` adapter README/source, registration code, composed config dump, and v14 evidence.
- **Artifacts produced**: adapter-route profile/test repair in commit `46978f0`; v15 apparatus checkpoint in the DSH ledger.
- **Decisions made**: declare the OpenAI-compatible route under `config.providers.llm-pi-ai` with `api`, endpoint, compat, and model catalog; preserve all sandbox/model settings; stop on the adapter's new reasoning validation error without another repair or panel run.
- **Conclusions overturned**: none.
- **Verification**: RED was the absent registered-route assertion; GREEN was `7 passed, 1 skipped`, `py_compile`, diff check, and composed dump. v15 reached adapter validation but made no model request/tool call.
- **Open questions left**: adapter requires `reasoningEfforts: false` for the frozen nonthinking model; this needs a new bounded repair authorization before another tripwire.


### codex agent 8 - 2026-08-22 (DSH v14 ownership repair and stop)

- **Model / surface**: GPT-5.6 Luna at xhigh via Codex desktop.
- **Scope**: Repair only per-run mount ownership, then execute synthetic v14 exactly once.
- **Inputs read**: v13 evidence, current `run_case.sh`, focused runner tests, and the frozen DSH profile/container settings.
- **Artifacts produced**: ownership regression and `run_case.sh` repair in commit `fead14b`; v14 apparatus checkpoint in the DSH ledger.
- **Decisions made**: chown only the staged workspace and evidence `dsh-home`/`home` directories to `1000:1000`; preserve container UID/capabilities/read-only root/profile/model/network; stop on the new adapter bootstrap defect without another repair or panel run.
- **Conclusions overturned**: none.
- **Verification**: RED was the absent ownership assertion; GREEN was `7 passed, 1 skipped`, `py_compile`, and diff check. v14 resolved ownership but stopped at `NO_ADAPTER` before any model request/tool call.
- **Open questions left**: DSH `llm-pi-ai` adapter registration requires a new authorized bootstrap investigation; exact alternate panel remains unconsumed.


### codex agent 8 - 2026-08-22 (DSH direct Node-flag repair and v13 stop)

- **Model / surface**: GPT-5.6 Luna at xhigh via Codex desktop.
- **Scope**: Apply the one authorized pre-model repair to invoke DSH through Node with `--expose-internals` directly, then run synthetic v13 exactly once.
- **Inputs read**: prior v1-v12 apparatus evidence, current DSH image entrypoint, `run_case.sh`, focused tests, and the no-model composed config dump.
- **Artifacts produced**: focused launch regression and `run_case.sh` repair in commit `7960a92`; v13 apparatus checkpoint in the DSH ledger.
- **Decisions made**: resolve `/usr/local/lib/node_modules/@deepseek-ai/dsh/lib/bin.js` and invoke `node --expose-internals`; preserve the frozen profile/settings; stop after v13’s unrelated root-owned evidence-home failure without another repair loop or panel run.
- **Conclusions overturned**: none.
- **Verification**: RED was the absent direct-Node launch assertion; GREEN was `7 passed, 1 skipped`, `py_compile`, diff check, and composed config dump. v13 made no model request/tool call and failed at `EACCES` creating `/evidence/dsh-home/profiles/node_modules`.
- **Open questions left**: next authority must repair host/container evidence-home ownership in a new bounded wave; the exact alternate panel remains unconsumed.


### codex agent 8 - 2026-08-22 (DSH synthetic apparatus gate)

- **Model / surface**: GPT-5.6 Luna at xhigh via Codex desktop.
- **Scope**: Execute the one authorized synthetic DSH tripwire and stop before the matched panel on any apparatus failure.
- **Inputs read**: committed DSH panel/controller/profile/runbook, pinned Lambda/vLLM environment, and the DSH config dump.
- **Artifacts produced**: append-only DSH synthetic evidence under remote `/tmp/benchme-dsh-synthetic-v1` through `v12`, plus the DSH development-ledger checkpoint.
- **Decisions made**: classify the gate as apparatus-only because no model request occurred; preserve all consumed setup IDs/evidence; do not start the three-case panel; stop DSH containers, internal network, and vLLM while leaving the VM running.
- **Conclusions overturned**: none.
- **Verification**: Lambda key/host inspection, DSH image build, composed config dump, and local focused tests passed; runtime bootstrap stopped at HMR/service activation before inference. Final focused verification remains local and no live quality claim is made.
- **Open questions left**: resolve DSH runtime HMR activation/profile semantics in a new authorized treatment before any fresh tripwire; Agentless remains unimplemented fallback.


### codex agent 8 - 2026-08-22 (DSH Task 2 apparatus boundary)

- **Model / surface**: GPT-5.6 Luna at xhigh via Codex desktop.
- **Scope**: Add the pinned DSH profile/container boundary, deterministic parent staging and workspace audit, raw JSONL telemetry parser, and bounded run documentation.
- **Inputs read**: the controlling DSH plan/spec/research, Task 1 panel/controller, and the prior custom-controller evidence only for non-secret comparison metadata.
- **Artifacts produced**: `ops/dsh/Dockerfile`, `ops/dsh/benchme.cordis.patch.yml`, `ops/dsh/run_case.sh`, `docs/miner/qwen-dsh-runbook.md`, `docs/miner/qwen-dsh-development-ledger.md`, and Task 2 controller/tests.
- **Decisions made**: runtime uses a disposable read-only-root container with dropped capabilities, no-new-privileges, bounded memory/PIDs, an internal network, telemetry disabled, and only staged workspace/evidence mounts; filesystem audit remains authoritative over assistant prose.
- **Conclusions overturned**: none.
- **Verification**: Task 2 RED was the expected missing `DshTelemetry` import; focused GREEN is `python -m pytest miner/tests/test_deepseek_harness.py miner/tests/test_experiment.py -q` = `51 passed, 1 skipped`; `python -m py_compile miner/deepseek_harness.py` and `git diff --check` passed.
- **Open questions left**: exact DSH config-dump compatibility, Lambda image build, synthetic tripwire, and the live matched panel remain unrun.


### codex agent 8 - 2026-08-22 (DSH Task 1 deterministic panel and planner)

- **Model / surface**: GPT-5.6 Luna at xhigh via Codex desktop.
- **Scope**: Implement the tests-first deterministic panel, prompt renderer, immutable case planner, and read-only `plan` CLI for the preregistered DSH prototype.
- **Inputs read**: the DSH plan/spec/research documents; the frozen paired alternate specs and pilot capsules; the preserved custom-controller v2 panel evidence; `miner/experiment.py` and `miner/inference.py` contracts.
- **Artifacts produced**: `miner/deepseek_harness.py`, `miner/tests/test_deepseek_harness.py`, and `docs/miner/2026-08-22-qwen-dsh-alternate-panel.json`.
- **Decisions made**: copied only the exact three matched case identities and source hashes; froze 900-second case timeout, 8192 response tokens, exact target-only write path, and a distinct DSH prompt hash; `plan` performs no repository, subprocess, network, SSH, Docker, or model side effects.
- **Conclusions overturned**: none.
- **Verification**: TDD RED was the expected missing-module collection error; GREEN is `python -m pytest miner/tests/test_deepseek_harness.py -q` = `4 passed`.
- **Open questions left**: Task 2 isolation profile, staging/diff audit, raw DSH parser, and container runner remain to be implemented and tested before any live call.


### codex agent 7 - 2026-08-22 (DSH and Agentless identity correction, research, and prototype plan)

- **Model / surface**: GPT-5 Codex desktop.
- **Scope**: Correct the DeepSeek Harness/Agentless conflation, research both
  systems independently from primary sources and exact source revisions, and
  preregister the smallest DSH-first alternate prototype for Luna execution.
- **Inputs read**: this log and standing rules; project knowledge base and
  orchestration methodology; mutant/Qwen inference/thinking specs and evidence
  contracts; the preserved custom-controller v2 panel/audit; official
  `deepseek-ai/deepseek-harness` source at
  `b150a551b8d465e31e418e1b2eaf5e79bbb7d28e`; official
  `OpenAutoCoder/Agentless` source at
  `5ce5888b9f149beaace393957a55ea8ee46c9f71`; the Agentless paper; and the
  Qwen3.8-27B model card/serving documentation.
- **Artifacts produced**:
  `docs/miner/2026-08-22-qwen-harness-research.md`,
  `docs/superpowers/specs/2026-08-22-qwen-dsh-prototype-design.md`, and
  `docs/superpowers/plans/2026-08-22-qwen-dsh-prototype.md`.
- **Decisions made**:
  - DeepSeek Harness and Agentless are separate systems; the former is the
    first prototype and the latter is an unimplemented fallback treatment;
  - use pinned DSH `0.1.1-rc.2`, a two-tool native profile, non-thinking Qwen,
    serial tool calls, no DSH retries, and an external disposable-container
    boundary rather than trusting DSH's file-effect sandbox for network/read
    isolation;
  - expose the buggy parent repository and pre-existing parent tests, but no
    `.git`, reference fix, task test patch, oracle, credentials, or internet;
  - run one synthetic tripwire, then exactly one matched three-case alternate
    panel only on pass; no semantic, thinking, concurrency, or 30-capsule work;
  - classify the result as a harness-level deployable-pipeline comparison, not
    a base-model apples-to-apples comparison.
- **Conclusions overturned**: the prior Fable-backed statement that the
  “DeepSeek harness” was Agentless was wrong. Agentless was used in older model
  evaluation, but it is not `deepseek-ai/deepseek-harness`.
- **Verification**: official repository identities and relevant source
  contracts were inspected locally; Lambda was inspected read-only and has the
  stopped pinned vLLM container/image but no reusable Pydantic quarter images;
  `git diff --check` passed for the three new documents. No model call,
  container start/build, experiment, push, PR, or merge occurred.
- **Open questions left**: Luna must implement the tests-first apparatus, prove
  the composed DSH profile without a model call, and run the authorized live
  sequence. Agentless adaptation is considered only after the DSH result.
- **Cost / effort**: research and planning only; zero Lambda generation cost.

### codex agent 2 - 2026-08-21 (Task 8 recipe-set tokenizer CLI repair)

- **Model / surface**: GPT-5 Codex desktop
- **Scope**: Expose the bounded Task 8 five-profile tokenizer artifact CLI and
  document its exclusive live-phase command; no live endpoint or experiment.
- **Inputs read**: current tokenizer creator/tests, authenticated
  `qwen_probe` recipe-set loader, exact v2 manifest, and Lambda runbook.
- **Artifacts produced**: `--recipe-set` CLI mode, focused CLI/mode tests, and
  the exact v2 tokenizer creation command in the runbook.
- **Decisions made**: legacy recipe-pair arguments remain behavior-compatible;
  recipe-set mode is mutually exclusive with them and delegates manifest
  validation to `qwen_probe._load_recipe_set_manifest`.
- **Conclusions overturned**: none.
- **TDD / verification**: recipe-set CLI RED was the old required-pair parser
  failure; mode-validation RED was the old argparse message. GREEN was `2
  passed in 0.12s`; legacy CLI plus nearest recipe-set tests were `5 passed in
  0.08s`. Scoped compile and diff checks remain the final gate.
- **Boundaries**: no model/tokenizer/endpoint call, SSH, Lambda, container,
  experiment, artifact generation, push, PR, merge, or Task 7 work occurred.
- **Open questions left**: live gate authorization and the actual remote
  tokenizer evidence remain pending.

### codex agent 2 - 2026-08-21 (Task 7 live-gate CLI wiring repair)

- **Model / surface**: GPT-5 Codex desktop
- **Scope**: Verify and repair the bounded Task 7 `select` CLI dispatch and two
  stale validated-ledger paths; no live gate or experiment work.
- **Inputs read**: current `qwen_probe.py`, `qwen_thinking_probe.py`, focused
  Qwen probe tests, committed `miner/out/validated.jsonl`, and Task 7 logs.
- **Artifacts produced**: one `qwen_probe.main(["select", ...])` regression,
  one stale-keyword removal, and exactly two runbook path corrections.
- **Conclusions overturned**: none.
- **TDD / verification**: RED reproduced `TypeError: freeze_selection() got an
  unexpected keyword argument 'recipe_path'` after the local 12-call fixture;
  GREEN was `1 passed in 63.75s`; nearest parser/select tests were `2 passed in
  0.06s`. `py_compile` and `git diff --check` exited successfully.
- **Boundaries**: no model/tokenizer/endpoint call, SSH, Lambda, container,
  experiment, artifact mutation, push, PR, merge, or Task 8 work occurred.
- **Open questions left**: live gate remains closed; independent review and
  founder authorization remain pending.

### codex agent 2 - 2026-08-21 (Task 7 SALVAGE_FINAL finalization)

- **Model / surface**: GPT-5 Codex desktop
- **Scope**: Resume the preserved Task 7 SALVAGE_FINAL edits, complete the
  full miner verification, repair the bounded diagnostic CLI source-path
  fallout, and finalize the owned documentation. No Task 8 or live work.
- **Inputs read**: preserved Task 7 implementation/tests, Fable SALVAGE_FINAL
  scope, current runbook/predictions/report/ledger, and CLI/API call paths.
- **Artifacts produced**: diagnostic/paired CLI now require `--validated` and
  pass only authoritative `source_paths`/`recipe_paths`; the dead duplicate
  CLI branches that still passed caller-derived payload/context arguments were
  removed; focused CLI regression and final documentation updates.
- **Decisions made**:
  - keep the transaction-root, reparse audit, and committed-source boundary
    unchanged; the CLI correction is an adapter to the existing public API;
  - retain the explicit threat boundary: the lstat/reparse helper handles
    bugs, stray processes, symlinks/junctions, and casual drift, not a
    malicious local writer who owns code/Git;
  - keep fresh Sol approval, whole-branch review PASS, and founder live
    authorization pending;
  - any new Critical or Important integrity finding in the next Sol review is
    an automatic single-ledger `REDESIGN` trigger; no further salvage round.
- **Conclusions overturned**: the prior claim that Task 7 CLI integration was
  fully aligned was incomplete: diagnostic/paired dispatch still used the old
  caller-derived API. The focused regression caught it before finalization.
- **TDD / verification**: CLI RED was `1 failed, 54 deselected` because
  `--validated` was not accepted; GREEN was `1 passed, 73 deselected`; final
  `test_qwen_probe.py` was `54 passed`; the completed full miner run was
  `848 passed, 4 skipped in 2291.19s`; Task 7 was `70 passed, 3 skipped`.
  Remaining final regression/compile/diff checks are recorded in the Task 7
  report after this bounded commit.
- **Boundaries**: no live model/tokenizer/endpoint call, SSH, Lambda/container,
  experiment execution, historical mutation, pilot, concurrency, push, PR,
  merge, or Task 8 work occurred.
- **Open questions left**: fresh independent Sol approval, then whole-branch
  review PASS, then separate founder live authorization. No REDESIGN trigger
  is present in controller verification.

### codex agent 2 - 2026-08-21 (Task 7 fourth Sol Fable A/C repair)

- **Model / surface**: GPT-5 Codex desktop
- **Scope**: Repair exactly four incomplete Fable A/C applications after the
  fourth independent Sol `REQUEST CHANGES`; Task 8 and live work remain out of
  scope.
- **Inputs read**: fourth review findings, current probe/client/CLI data flow,
  committed capsule/validated/alternate source interfaces, and Task 7 tests,
  runbook, predictions, report, and ledger.
- **Artifacts produced**: verified raw-byte trust boundary and containment,
  committed-source quality-context rebuilding, separate immutable selection
  transactions, explicit selection CLI ID/root arguments, and regressions for
  all four findings.
- **Decisions made**:
  - use decoded content-addressed raw bytes as the only structural/quality
    model output and compare ledger text against them;
  - rebuild contexts from allowlisted committed capsule, validated-ledger, and
    alternate files, treating stored contexts as cross-checks only;
  - keep completed diagnostic roots immutable and allocate selection JSON/status
    in a separate explicit transaction root;
  - reject external, symlinked, wrong-profile, wrong-filename, missing, and
    extra raw artifacts before recomputation.
- **Conclusions overturned**: the prior same-root selection and mutable-context
  validation were incomplete; the fourth Sol rejection remains recorded and no
  fresh approval is claimed.
- **TDD / verification**: RED `8 failed, 53 deselected`; focused trust GREEN
  `8 passed, 1 skipped, 53 deselected`; Task-7/probe `113 passed, 3 skipped`;
  Qwen `60 passed`; tokenizer/probe `76 passed`; generation/inference/Qwen/
  report `184 passed`; full miner `837 passed, 4 skipped`; `py_compile` and
  `git diff --check` exited `0`.
- **Boundaries**: no live model/tokenizer/endpoint call, SSH, Lambda/container,
  experiment execution, historical mutation, pilot, concurrency, push, PR,
  merge, or Task 8 work.
- **Open questions left**: fresh Sol approval, then whole-branch review PASS,
  then separate founder live authorization. Repair commits are
  `8e5e26415661e02fd88620dcd67ccb87da93403b`,
  `461e722ab3390255a2ce295d307b0078e83e8f51`, and runbook path correction
  `47694bdb50cba17e7bdd8ae97c160412bf255eaa`.

### codex agent 2 - 2026-08-21 (Task 7 Fable SALVAGE repair)

- **Model / surface**: GPT-5 Codex desktop
- **Scope**: Replace the rejected Task 7 reservation, callback, and quality
  mechanisms under the Fable `SALVAGE` ruling; Task 8 and live work remain out
  of scope.
- **Inputs read**: Fable ruling, current Task 7 implementation and tests,
  Qwen callback contract, probe/experiment interfaces, and the owned Task 7
  report, runbook, predictions, and ledger.
- **Artifacts produced**: one atomic transaction-root owner per invocation,
  paired arm subdirectories, terminal status semantics, callback phase
  separation, serialized frozen quality contexts, and recomputed quality/
  recommendation validation with new A/B/C regression tests.
- **Decisions made**:
  - remove sidecar claims and all extra top-level diagnostic/paired roots;
  - retain failed roots without `status.json` and require fresh IDs for reruns;
  - keep the generic Qwen callback change minimal and preserve the no-callback
    legacy path;
  - make freeze validation authenticate the complete calls ledger, raw hashes,
    structural evidence, quality flags, eligibility, ranking, and status.
- **Conclusions overturned**: the prior repair's multi-root/sidecar design is
  superseded by the Fable ruling; no independent approval is claimed.
- **TDD / verification**: mandated A/B/C RED was observed before the
  replacement; focused Qwen/probe GREEN is `108 passed, 2 skipped`; focused
  A/B/C filter is `15 passed, 95 deselected`; Task 7/probe is `101 passed, 2
  skipped`; Qwen is `60 passed`; tokenizer/probe is `75 passed`;
  generation/inference/Qwen is `155 passed`; full miner is `825 passed, 3
  skipped`; report regressions are `29 passed`; `py_compile` and `git
  diff --check` exited `0`.
- **Boundaries**: no live model/tokenizer/endpoint call, SSH, Lambda/container,
  experiment execution, historical mutation, pilot, concurrency, push, PR,
  merge, or Task 8 work.
- **Open questions left**: fourth independent Sol `APPROVE`, whole-branch review
  PASS, and separate founder live authorization remain required gates; no
  repair commit has been created yet in this session.

### codex agent 2 - 2026-08-21 (Task 7 second Sol re-review repair)

- **Model / surface**: GPT-5 Codex desktop
- **Scope**: Repair exactly the six findings from the second independent Sol
  `REQUEST CHANGES` re-review; Task 8 and live work remain out of scope.
- **Inputs read**: the first repair implementation, Sol's six findings, Qwen
  callback/probe/CLI code and tests, and the Task 7 report, runbook, predictions,
  and development ledger.
- **Artifacts produced**: canonical authenticated attempt reconciliation,
  complete retained artifact reservations, callback-exception boundary,
  mandatory paired selection/recipe authentication, full telemetry/cost and
  rejection-only rendering, empty-alternate acceptance, and grouped tests.
- **Decisions made**:
  - use one full callback-attempt representation and digest in both calls JSONL
    and comparison evidence; reject every unknown, duplicate, extra, missing,
    or reordered ledger row;
  - atomically claim panel, comparison JSON, and comparison Markdown targets
    before any provider/client construction and retain claims after failure;
  - propagate a persistence callback exception unchanged after one finalized
    attempt, with no transport reclassification or retry;
  - require authenticated selection and exact approved recipe bytes/paths for
    both paired arms before reservation or factory construction;
  - sum measured transport elapsed/cost across attempts, preserve nulls, and
    hide rejected final text from Markdown.
- **Conclusions overturned**: the prior repair's completion claim is superseded
  by Sol's second `REQUEST CHANGES`; no post-repair independent approval is
  claimed.
- **TDD / verification**: RED `7 failed, 87 passed, 2 skipped`; focused repair
  GREEN `24 passed, 2 skipped, 18 deselected`; Task 7/probe `95 passed, 2
  skipped`; relevant regressions `226 passed`; RunStore/splice `54 passed`; full
  miner `815 passed, 3 skipped`; modified-file `py_compile` and `git diff
  --check` exited `0`.
- **Boundaries**: no live model/tokenizer/endpoint call, SSH, Lambda/container,
  experiment execution, historical mutation, pilot, concurrency, push, PR,
  merge, or Task 8 work.
- **Commit**: `5e4c497e5faff5406ffa60be1efe99ab45f7f1d3`
  (`fix(miner): repair Task 7 review findings`).
- **Open questions left**: post-repair independent Sol review/approval remains
  pending; the live gate remains closed.

### codex agent 2 - 2026-08-21 (Task 7 deep-review repair)

- **Model / surface**: GPT-5 Codex desktop
- **Scope**: Repair the existing Task 7 implementation after the independent
  deep review returned `REQUEST CHANGES`; Task 8 and live work remain out of
  scope.
- **Inputs read**: the prior Task 7 implementation/report, review findings,
  `miner/qwen.py`, `miner/qwen_probe.py`, probe tests, Qwen client tests,
  experiment/splice/generation interfaces, and the Task 7 runbook/predictions/
  ledger/log entries.
- **Artifacts produced**: Task-7-local retained reservation and probe store,
  strict artifact/selection validation, per-attempt Qwen callback persistence,
  strict JSON/quality/report repairs, CLI preflight/serialization repairs, and
  grouped regression tests. Documentation/report repair evidence is updated in
  the owned Task 7 paths.
- **Decisions made**:
  - reserve one retained marker plus every tripwire/diagnostic/paired root and
    result/panel target atomically before provider factories are invoked;
  - keep Task 7 storage probe-only so no production `patches`, `specs`,
    `probes`, or manifests are created;
  - add only an optional `QwenClient.complete(..., attempt_callback=...)`
    controller hook; legacy Qwen callers remain compatible;
  - validate exact diagnostic evidence, approved Task 3 recipe identities,
    selection hashes/rationale, and Task 6 tokenizer maps before paired client
    construction;
  - require one complete trimmed JSON value, use unified diff/no-change and
    explicit gutter/diff-marker detection, and render per-attempt status without
    reasoning text.
- **Conclusions overturned**: the prior Task 7 report's completion claim is
  superseded by the independent review; its original commit remains the repair
  base and no historical artifacts are mutated.
- **Open questions left**: final repair-suite and full-miner verification plus
  the repair commit remain the completion gate.
- **Boundaries**: no live endpoint/model/tokenizer call, SSH, Lambda/container,
  experiment execution, historical mutation, Task 8, push, PR, or merge.

### codex agent 2 - 2026-08-21 (Task 7 bounded thinking calibration runner)

- **Model / surface**: GPT-5 Codex desktop
- **Scope**: Implement the approved Task 7 bounded Qwen thinking diagnostic and
  paired nine-prompt smoke runner from BASE `e579e85bcf2a83bd3f29d8535476938f8ea78bfd`.
- **Inputs read**: Task 7 brief, approved Qwen thinking optimization spec and
  full plan, Task 3/4/6 briefs and reports, current `qwen_probe`, `experiment.RunStore`,
  generation/splice/validation helpers, parser tests, runbook, predictions,
  development ledger, and this log.
- **Artifacts produced**: `miner/qwen_thinking_probe.py`,
  `miner/tests/test_qwen_thinking_probe.py`, additive Task 7 commands and panel
  hash persistence in `miner/qwen_probe.py`, the reviewed parser contract update,
  runbook/prediction amendments, and the Task 7 report.
- **Decisions made**:
  - select diagnostic lower medians and paired shortest/lower-median/longest
    items with the existing UTF-8 byte, prompt-hash, and canonical tie order;
  - persist immutable panel hashes/provenance before calls and use one
    `experiment.RunStore` root per diagnostic profile and paired arm;
  - enforce one tripwire, twelve serial diagnostic calls, and eighteen serial
    paired calls with candidate-only fail-closed structural gating;
  - preserve null token telemetry, calculate only measured warm cost at
    `$2.29/hour`, exclude reasoning from comparison answers, and compute no
    weighted winner;
  - use frozen quality contexts and existing splice/diff/syntax/drift helpers;
    do not call `run_generation` or write production artifacts.
- **TDD / verification**: panel RED `2 failed, 6 deselected`, panel GREEN `2
  passed, 6 deselected`; summary-only telemetry RED `1 failed`, GREEN `1
  passed`; fresh Task 7/probe suite `63 passed in 60.78s`; relevant Qwen/
  generation/report regressions `148 passed in 5.37s`; tokenizer/probe
  regressions `75 passed in 59.92s`; RunStore/splice regressions `54 passed in
  0.20s`; full miner suite `780 passed, 1 skipped in 71.26s`.
- **Boundaries**: no live model/tokenizer call, endpoint, SSH, Lambda/container
  action, real experiment artifact, historical mutation, pilot, concurrency,
  push, PR, merge, or worktree deletion occurred. Delegated reviewer tools were
  unavailable, so no independent delegated-review claim is made.
- **Open questions left**: the ownership list omitted `miner/tests/test_qwen_probe.py`,
  but Task 7 Step 7 and the full-suite gate explicitly require updating its
  historical parser assertion; that exact scope exception is recorded in the
  Task 7 report.
- **Commit**: required exact message `feat(miner): add Qwen thinking calibration smoke`;
  final SHA is recorded in the Task 7 report after commit verification.

### codex agent 2 - 2026-08-21 (Task 6 independent-review fix loop)

- **Scope**: Address the three scoped Task 6 review findings from parent commit
  `5d86b81060278d3729b7c20abc1087e606f12c55`.
- **Findings fixed**:
  - `load_recipe_set_tokenizer_counts` now directly rejects every profile/prompt
    count above `131072 - 65536 = 65536` with `ContextBudgetError`;
  - the v2 creator test suite now includes a deterministic true TOCTOU race in
    which a competitor creates known bytes after all network/serialization work
    and before exclusive `xb`, while the initial pre-existence/no-network test
    remains separate;
  - the Task 6 report status and commit references were corrected.
- **TDD evidence**: the direct-loader RED was `5 failed, 48 deselected`; the
  TOCTOU characterization passed with `1 passed, 21 deselected` before code
  changes; the loader fix then passed `5 passed, 48 deselected`.
- **Verification**: the combined tokenizer/probe suite passed `75 passed in
  59.53s`; relevant regressions passed `148 passed in 5.76s`; the full miner
  suite passed `770 passed, 1 skipped in 70.11s`; `py_compile` and
  `git diff --check` passed.
- **Boundaries**: no live endpoint, SSH, Lambda/container, pilot, historical
  mutation, push, PR, merge, or Task 7 work occurred.
- **Commit**: separate fix commit created; final SHA is recorded in the Task 6
  report after post-commit verification.

### codex agent 2 - 2026-08-20 (Task 6 v2 recipe-set tokenizer evidence)

- **Scope**: Implement Task 6 on `codex/qwen-thinking-optimization` from
  BASE `68d99efcab2e22c2a1ff9aca8c8d33f0a9c5ec89`, adding the five-profile v2
  tokenizer artifact and loader without changing schema-v1 behavior.
- **Inputs read**: the complete Task 6 brief, approved Qwen thinking
  optimization specification and plan, Task 3 report and v2 recipes/recipe-set,
  current `QwenClient` message construction, tokenizer/probe modules and tests,
  and the relevant logs.
- **Artifacts produced**: additive v2 creator/loader code in
  `miner/qwen_tokenizer_counts.py` and `miner/qwen_probe.py`, fake-transport
  tests in both owned test modules, and the Task 6 report.
- **Decisions made**:
  - preserve the legacy `create_artifact` and `load_tokenizer_counts` function
    bodies and schema-v1 bytes; v2 uses a separate schema-version-2 path;
  - require the exact Task 3 five-profile order and canonical hashes;
  - build tokenize messages through `qwen.recipe_messages`, with exact system
    roles/hashes, `enable_thinking`, `preserve_thinking`, and nullable
    `reasoning_effort` semantics;
  - deduplicate calls by `(recipe_hash, prompt_sha256)`, audit `/version` and
    `/v1/models` once each, and write only after complete validation with
    exclusive creation;
  - fail closed on profile/hash/endpoint/message/count/schema drift and retain
    the existing 131072-context/65536-output budget gate.
- **TDD evidence**: initial creator RED was `3 failed, 18 deselected`; the
  initial recipe-set loader scaffolding RED was `9 failed`; the strict boolean
  chat-template validation RED was `1 failed, 48 deselected`. Final focused
  tests passed `70 passed in 61.09s`; relevant inference/Qwen/generation
  regressions passed `148 passed in 6.05s`; the full miner suite passed
  `765 passed, 1 skipped in 71.19s`; `py_compile` and `git diff --check`
  passed, with only existing LF-to-CRLF warnings from Git.
- **Review / concerns**: the scoped manual review found no Critical or
  Important implementation issue. Delegated subagent/reviewer tools were not
  exposed by this Codex session, so no independent delegated approval is
  claimed. No live endpoint, tokenizer artifact generation against a server,
  SSH/Lambda/container action, historical mutation, pilot, push, PR, or merge
  occurred.
- **Commit**: exact-message implementation commit created; final SHA is recorded
  in the Task 6 report after post-commit verification.

### codex agent 2 - 2026-08-20 (Task 5 third review fix: Docker GPU inspect compatibility)

- **Scope**: Address the third Important Task 5 review finding: accept the
  exact empty `DeviceRequests[0].Driver` shape produced by bare `--gpus all`
  without broadening GPU/runtime validation.
- **Inputs read**: the complete review finding, current collector and hermetic
  Qwen ops tests, launch script, runbook, Task 5 report, Agent Log, and Qwen
  development ledger.
- **TDD evidence**: after changing the positive fixture and adding nonempty
  driver/malformed-capability negatives, RED was `2 failed, 20 passed, 41
  deselected in 1.01s`; after the minimal collector change, GREEN was `22
  passed, 41 deselected in 0.93s`. The runbook contract extension was RED at
  `1 failed in 0.10s` and GREEN at `1 passed in 0.03s`.
- **Decision made**: require exactly `Driver=""`, `Count=-1`,
  `DeviceIDs=null`, `Capabilities=[["gpu"]]`, `Options={}`, and one request;
  continue rejecting every nonempty driver, malformed capability shape, and
  all other pinned-field drift.
- **Artifacts produced**: `ops/qwen/collect_evidence_vllm_gh200.sh`,
  `miner/tests/test_qwen_ops.py`, `docs/miner/qwen-lambda-runbook.md`, and
  the Task 5 report; this log and the Qwen development ledger were updated.
- **Review / concerns**: no SSH, Lambda/container action, model call,
  historical mutation, push, PR, merge, or Task 6 work occurred. Delegated
  re-review is unavailable in this Codex tool surface; no delegated approval
  is claimed. Separate commit hash is recorded in the Task 5 report after
  final verification.

### codex agent 2 - 2026-08-20 (Task 5 second review fix: full runtime identity and command)

- **Scope**: Address the second Important Task 5 review finding: prove exact
  named-container/image identity, validate the complete frozen Docker/runtime
  command, reject unexpected or secret-bearing arguments, and record only a
  sanitized allowlisted representation.
- **Inputs read**: the complete review finding, current Task 5 collector/tests,
  runbook, Agent Log, Qwen development ledger, and the approved pinned launch
  contract. The fix stayed on BASE
  `113fa07a24383515bc0c4b00cbea993d531a12ea` in the isolated checkout.
- **TDD evidence**: the expanded runtime drift matrix RED was
  `26 failed, 1 passed, 32 deselected in 1.43s`; focused GREEN was
  `27 passed, 32 deselected in 1.25s`. The new runbook contract test was RED at
  `1 failed in 0.21s` and GREEN at `1 passed in 0.03s`. Final pre-commit
  verification passed `60 passed in 2.40s` for Qwen ops and `148 passed in
  5.55s` for relevant regressions; all three Git Bash syntax checks and
  `git diff --check` exited `0`.
- **Decision made**: compare container `.Image` to authoritative image
  inspect `.Id`, require exact name `/benchme-qwen38`, validate image tags,
  architecture, OS, and available repository digests, require the complete
  model/runtime argument vector plus IPC, volume, private port binding, and
  GPU allocation, reject any extra or secret-bearing argument without echoing
  it, and record only fixed allowlisted command/options data.
- **Review finding addressed**: same-tag drift, wrong image identity, command
  drift, Docker-option drift, structured-output overrides, unexpected args, and
  secret-bearing args now fail before runtime arguments are recorded.
- **Review / concerns**: no SSH, Lambda/container action, model call,
  historical mutation, push, PR, merge, or Task 6 work occurred. Delegated
  re-review is unavailable in this Codex tool surface; no delegated approval is
  claimed.
- **Commit**: separate fix commit with hash recorded in the Task 5 report.

### codex agent 2 - 2026-08-20 (Task 5 review fix: runtime evidence attestation)

- **Scope**: Address the Important independent-review finding on Task 5:
  prevent the evidence collector from claiming a false structured-output
  setting without proving the actual named-container runtime.
- **Inputs read**: the complete review finding, committed Task 5 collector,
  tests, runbook, Task 5 report, and the approved false-envelope contract.
  The fix stayed on BASE `65ec957ea17f57011df22e06044d652431160ac8` in the
  isolated `codex/qwen-thinking-optimization` checkout.
- **TDD evidence**: new hermetic runtime-validator tests were RED at
  `4 failed in 0.11s` because the collector had no embedded runtime probe and
  no unavailable ordering guard. GREEN was `4 passed in 0.17s`. The full Qwen
  operations suite then passed `35 passed in 1.28s`. A follow-up missing-
  `Config.Env` test was RED at `1 failed in 0.14s`, and a shell-quoting guard
  was RED at `1 failed in 0.08s`; the focused set was GREEN at `4 passed in
  0.20s` after both corrections. Final pre-commit verification was `35 passed
  in 1.22s`, relevant regressions `148 passed in 5.65s`, Git Bash syntax exit
  `0`, and `git diff --check` exit `0`.
- **Decision made**: validate one JSON Docker-inspect document with Python;
  require the named container to be running and use the pinned image; require
  resolved path/args, configured command, and environment data; scan both
  configured and resolved arguments for unsafe structured-output settings;
  reject unsafe relevant environment overrides and disagreement; record
  `runtime_launch_arguments`; and write false only after verified attestation.
  Failure writes `runtime_evidence_status=unavailable` and
  `structured_outputs_enable_in_reasoning=unavailable`, then exits nonzero.
- **Review finding addressed**: the collector no longer hard-codes a false
  value before runtime inspection and cannot report success for absent,
  stopped, mismatched, incomplete, or unsafe runtime evidence.
- **Review / concerns**: no SSH, Lambda/container action, model call,
  historical mutation, push, PR, merge, or Task 6 work occurred. Delegated
  re-review remains unavailable in this Codex tool surface; no delegated
  approval is claimed.
- **Commit**: separate fix commit with hash recorded in the Task 5 report.

### codex agent 2 - 2026-08-20 (Task 5 corrected Qwen serving envelope)

- **Scope**: Implement Task 5 from the approved Qwen thinking optimization plan:
  remove the unsafe structured-output reasoning flag, prove the pinned parser
  default resolves to `False`, attest the value in startup/preflight/evidence,
  and document named-container recovery.
- **Inputs read**: the complete Task 5 brief, approved design and plan, the
  existing three Qwen operations scripts, `miner/tests/test_qwen_ops.py`, the
  Qwen Lambda runbook, this log, the Qwen development ledger, and the
  documented vLLM issue `#50948` and proposed PR `#50955`. Work started from
  BASE `5f5ba2e8faaca1ac21a7be23274357a5c04c369a` in the isolated
  `codex/qwen-thinking-optimization` checkout.
- **Artifacts produced**: the launch script no longer passes
  `--structured-outputs-config.enable_in_reasoning=True`; run and preflight
  parse the default `StructuredOutputsConfig` and fail unless
  `enable_in_reasoning is False`; all three startup/preflight/evidence paths
  record `structured_outputs_enable_in_reasoning=false`; static tests cover the
  false envelope, environment/default guard, and recovery documentation; the
  runbook now contains the issue/PR root cause and exact named-container
  stop/remove/preflight/start commands.
- **TDD evidence**: the exact brief RED command failed `2 failed in 0.10s` on
  the old launch true flag and explicit true parser probe. The same exact
  focused command GREEN passed `2 passed in 0.06s`. Final Qwen operations GREEN
  was `32 passed in 1.17s`; relevant Qwen/inference/generator regressions were
  `148 passed in 5.84s`; Git Bash `-n` checks for all three owned scripts
  exited `0`; and `git diff --check` exited `0` with only existing CRLF
  normalization warnings.
- **Decisions made**: use `parser.parse_args([])` as the default-path guard;
  retain the parent structured-output help gate and all pinned model, revision,
  BF16, parser, length, sequence, utilization, private-bind, prefix-cache,
  and metrics settings; record the explicit false attestation as an immutable
  evidence key; and fail closed on any future environment/default override.
- **Conclusions overturned**: the prior active runbook/parser contract that
  intentionally asserted `enable_in_reasoning=True` is superseded because it
  recreates the exact issue #50948 serving failure.
- **Review / concerns**: scoped manual diff/spec review found no remaining
  implementation concern. Independent delegated review was unavailable because
  this Codex session exposes no subagent/reviewer dispatch capability; no
  delegated approval is claimed. No SSH, container stop/start, Lambda contact,
  model call, historical-artifact mutation, pilot, push, PR, or merge occurred.
- **Commit**: exact-message commit
  `fix(ops): disable structured grammar during Qwen reasoning`; final SHA is
  recorded in `.superpowers/sdd/2026-08-20-qwen-thinking-optimization/task-5-report.md`.

### codex agent 2 - 2026-08-20 (Task 4 exact Qwen reasoning/content telemetry)

- **Scope**: Implement Task 4 from the approved Qwen thinking optimization
  plan: exact streamed reasoning/content token accounting, channel
  classification, propagation, report aggregates, and record documentation.
- **Inputs read**: the complete Task 4 brief, approved design and plan,
  Task 1–3 reports, current inference/Qwen/generator/report code and tests,
  the Qwen inference-record contract, this log, and the Qwen development
  ledger. Work started from BASE
  `7610e37324c163c7053a97def01bf549244e136a` on the isolated
  `codex/qwen-thinking-optimization` checkout.
- **Artifacts produced**: strict token-ID validation; exact, ambiguous, and
  unavailable v2 accounting; reasoning/content character and UTF-8 byte
  telemetry; four-value channel classification and truthful
  `final_content_empty`; propagation through attempts/manifests/calls;
  p50/p95 and accounting-status report aggregates; focused tests; and the
  updated inference-record documentation.
- **TDD evidence**: the focused RED command failed
  `13 failed in 0.43s` for the intended absent telemetry behavior.
  The focused GREEN command passed `13 passed in 0.27s`. The required
  combined suite passed `146 passed in 6.73s`. The full miner suite
  passed `717 passed, 1 skipped in 69.33s`; py_compile exited 0 and
  `git diff --check` exited 0 apart from the existing line-ending
  normalization warnings. Full transcripts are in
  `.superpowers/sdd/2026-08-20-qwen-thinking-optimization/task-4-report.md`.
- **Decisions made**: only a chunk with exactly one non-empty
  `reasoning`/legacy `reasoning_content`/`content` channel receives its IDs;
  mixed/channel-less IDs are exact unassigned evidence unless any non-empty
  chunk has missing/empty IDs, in which case unavailable takes precedence and
  the raw partition is retained without exposing a partial count; server
  `completion_tokens` remains authoritative; a mismatch makes the
  split ambiguous without invalidating valid model content; no token estimate
  is created; legacy schema-version-1 behavior remains compatible; and report
  status denominators keep unknown status rows outside the measured count.
- **Conclusions overturned**: none.
- **Review / concerns**: no implementation blocker remains. The current Codex
  tool surface exposed no independent subagent/reviewer dispatch capability,
  so controller diff review plus focused/full verification was used and no
  delegated approval is claimed. No live model call, Lambda/server contact,
  historical mutation, pilot, push, PR, merge, or worktree deletion occurred.
- **Commit**: exact-message commit; final hash is recorded in the Task 4 report
  and controller handoff after the final amend.
- **Review fix loop**: the combined missing/empty-ID regression was RED at
  `2 failed in 0.15s` and GREEN at `2 passed in 0.06s`. The precedence fix
  leaves raw `unassigned_token_ids` intact but reports `unavailable` with null
  split/unassigned counts when later non-empty text lacks IDs. Post-fix Task 4
  suites passed `148 passed in 5.65s`; the full miner suite passed
  `719 passed, 1 skipped in 69.77s`. py_compile and diff-check exited 0.
- **Fix commit**: separate exact-scope fix commit; final hash is recorded in
  the Task 4 report and controller handoff. No live model call, Lambda/server
  contact, historical mutation, push, PR, merge, or Task 5 work.

### codex agent 2 - 2026-08-20 (Task 3 versioned Qwen thinking recipes)

- **Scope**: Implement Task 3 from the approved Qwen thinking optimization plan:
  versioned v2 recipes, explicit prompt-stack/server behavior, and additive
  provenance through Qwen attempts, manifests, and calls JSONL.
- **Inputs read**: the complete Task 3 brief, approved Qwen thinking optimization
  specification and plan, current inference/Qwen/generator code and tests, the
  legacy recipe files, `docs/AGENTS_LOG.md`, and
  `docs/miner/qwen-development-ledger.md`.
- **Artifacts produced**: versioned v2 recipe loader support; five v2 recipe JSON
  files; ordered recipe-set artifact; Qwen message-stack/provenance propagation;
  tests in the three owned test modules; and the ignored Task 3 report.
- **TDD evidence**: inference RED was `8 failed, 10 passed in 0.24s`; Qwen RED
  was `3 failed, 37 passed in 0.17s`; generator provenance RED was `1 failed in
  0.23s`. GREEN was `19 passed in 0.10s` for inference, `40 passed in 0.11s`
  for Qwen, `1 passed in 0.23s` for the focused generator test, and `134 passed
  in 6.30s` for the combined scoped suites. The exact commands and transcripts
  are in `.superpowers/sdd/2026-08-20-qwen-thinking-optimization/task-3-report.md`.
- **Decisions made**: legacy recipes remain unversioned on disk, load as
  `schema_version=1`, retain their original canonical hashes, and keep their
  request bodies byte-identical; v2 hashes the original payload before runtime
  defaults, rejects unsafe structured reasoning, invalid Qwen efforts, blank
  system instructions, and any thinking-token budget; self-check text is a
  separate system message; and user prompt bytes/hashes remain independent.
- **Recipe hashes**: legacy non-thinking
  `5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80`, legacy
  thinking `c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff`;
  v2 hashes are recorded in the recipe-set artifact and Task 3 report.
- **Conclusions overturned**: none.
- **Review / concerns**: manual scoped review found no remaining Task 3 defect;
  the required subagent/reviewer tools were not exposed in this session, so no
  independent delegated review was performed. No live model/tokenizer call,
  Lambda/server contact, historical mutation, pilot, push, PR, or merge occurred.
- **Commit**: exact Task 3 commit is recorded in the Task 3 report after final
  verification.

### codex agent 2 - 2026-08-20 (Task 2 independent-review fix)

- **Scope**: Address the one Important review finding on the Task 2 Qwen
  streaming persistence change: semantic `not_minable:no_python_code_paths`
  rows lacked `sample_index`, causing resume validation to reject them.
- **Finding verified**: the new no-code-path resume test was RED with
  `ValueError: malformed manifest identity` before the production change.
- **Fix**: added `"sample_index": semantic_index` to the controller-persisted
  no-code-path semantic manifest row and added
  `test_qwen_no_code_paths_resume_skips_persisted_semantic_rows`. Resume now
  skips all saved semantic logical rows without provider calls or manifest
  duplication.
- **Evidence**: focused review-fix test `1 passed in 0.25s`; all five focused
  Task 2 tests `5 passed in 0.97s`; full generator suite `75 passed in 5.64s`;
  generator/report regressions `103 passed in 5.99s`; dispatch/storage
  regressions `59 passed in 0.95s`; `git diff --check` exited 0.
- **Correction**: this entry supersedes the prior Task 2 entry's statement
  that no concerns remained; the omitted sample index was a real resume defect.
  The review-fix self-review found no remaining concerns. No live call, Lambda
  contact, historical mutation, pilot, push, PR, merge, or Task 3 work occurred.
- **Commit**: separate fix commit pending; exact SHA will be recorded in the
  existing ignored Task 2 report.

### codex agent 2 - 2026-08-20 (Task 2 Qwen per-outcome persistence)

- **Checkpoint**: Task 2 implementation at the approved BASE `e52a5d2`; branch
  `codex/qwen-thinking-optimization` in the isolated worktree.
- **Scope**: Persist every yielded Qwen `CallOutcome` on the controller before
  requesting the next outcome, while preserving stage barriers, resume
  semantics, controller-only writes, Task 1 `no_change`, and deterministic
  `jobs=1`/`jobs=4` artifacts.
- **Inputs read**: Task 2 brief, approved Qwen design and implementation plan,
  current `miner/generate.py`, `miner/tests/test_generate.py`,
  `docs/AGENTS_LOG.md`, and `docs/miner/qwen-development-ledger.md`.
- **Artifacts produced**: `miner/generate.py`,
  `miner/tests/test_generate.py`, and the ignored
  `.superpowers/sdd/2026-08-20-qwen-thinking-optimization/task-2-report.md`.
- **Decisions made**: added controller callbacks
  `_persist_qwen_spec_outcome`, `_persist_qwen_semantic_outcome`, and
  `_persist_qwen_alternate_outcome`; replaced stage-wide outcome retention with
  a callback-driven streaming loop; kept provider workers limited to invocation;
  wrote not-minable semantic records before the provider stage so resume sees
  them as persisted logical records.
- **Evidence**: RED interruption test was `1 failed` with `assert 0 == 1` on
  the old buffered implementation. GREEN targeted Task 2 set was `4 passed in
  0.77s`; full generator tests were `74 passed in 5.63s`; Task 1 generator/
  reporting regressions were `102 passed in 5.91s`; dispatch/storage regressions
  were `59 passed in 0.97s`; `py_compile` and `git diff --check` exited 0.
- **Conclusions overturned**: none; the documented buffered-stage limitation is
  repaired prospectively without touching historical artifacts or making live
  calls.
- **Open questions left**: none for Task 2. No live model call, Lambda action,
  pilot, push, PR, merge, or historical-artifact mutation was performed.
- **Commit / review**: the requested commit message is
  `fix(miner): persist Qwen outcomes incrementally`; controller self-review
  found no remaining Task 2 concerns. The exact final commit SHA is recorded in
  the ignored Task 2 report.

### codex agent 2 - 2026-08-20 (Qwen thinking implementation plan)

- **Checkpoint**: `2026-08-20T19:46:56Z`; branch
  `codex/qwen-thinking-optimization`, input specification commit `2329d87`.
- **Scope**: Convert the founder-approved Qwen thinking optimization design into
  eight dependency-ordered, tests-first tasks and prepare Subagent-Driven
  Development. No implementation or live model/server action occurred.
- **Plan structure**: provider-neutral `no_change`; per-yield persistence; v2
  recipes and prompt-stack provenance; exact reasoning/content telemetry; corrected
  vLLM launch; multi-recipe tokenizer evidence; bounded 12-call diagnostic and
  paired 9+9 smoke; final review plus controller-operated live gate.
- **Independent mapping**: GPT-5.6 Luna xhigh performed a read-only file/function
  audit. Its findings added legacy Claude generation/reporting sites, Qwen result
  propagation fields, in-memory smoke quality evaluation, and the existing parser
  contract test to the plan. No sidecar edits or calls were accepted.
- **Self-review**: all specification requirements map to a task; placeholder scan is
  clean; public helper signatures and cross-task names are consistent; historical
  recipes/artifacts remain immutable. Live work is explicitly gated behind all code
  reviews and full-suite verification.
- **Artifact**:
  `docs/superpowers/plans/2026-08-20-qwen-thinking-optimization.md`.
- **Next action**: commit this plan, initialize its SDD ledger, and dispatch Task 1
  to GPT-5.6 Luna xhigh. No push, PR, merge, Lambda restart, endpoint call, or
  experiment is part of this checkpoint.

### codex agent 2 - 2026-08-20 (Qwen thinking optimization design)

- **Checkpoint**: `2026-08-20T19:31:11Z`; branch
  `codex/qwen-thinking-optimization`, baseline `d4b1723`.
- **Scope**: Research and specify the corrected Qwen3.8-27B structured-thinking
  path, prerequisite apparatus repairs, small prompt/configuration diagnostic,
  and paired nine-prompt thinking versus non-thinking smoke. No implementation or
  model call occurred.
- **Research finding**: vLLM issue `#50948` exactly matches the retired thinking-v4
  empty-content signature. The server's
  `--structured-outputs-config.enable_in_reasoning=True` applies JSON grammar from
  token one and can route the constrained answer as reasoning with `content=null`.
  Proposed fix PR `#50955` remains open and unmerged; pinned commit `6e448d0` does
  not contain it. The selected design removes the flag and retains the pinned model,
  BF16 precision, vLLM version, and `qwen3` reasoning parser.
- **Prompt/config finding**: the exact Qwen3.8 template supports only `xhigh`,
  `medium`, and `low`; `high` is invalid. The template already injects a general
  reasoning instruction at `xhigh`, so the diagnostic compares official baseline
  prompting against one separately hashed task-specific self-check instead of adding
  a generic chain-of-thought request. The diagnostic is four recipes times three
  frozen prompts; `thinking_token_budget` is excluded.
- **Council**: Opus high agreed on removing the flag, fresh non-thinking controls,
  byte-identical user prompts, no blind token budget, and blocking apparatus repairs.
  Its proposed `high` effort value was rejected after checking the exact tokenizer
  template; the corrected matrix uses `xhigh` and `medium`.
- **Git/setup**: committed the prior semantic audit as `92e18a9` and the required
  project-local worktree ignore as `d4b1723`; created the approved isolated worktree.
  The ignored local Pydantic fixture is a junction to the existing checkout and is
  not modified. Baseline project suites pass `687 passed, 1 skipped`.
- **Artifact**:
  `docs/superpowers/specs/2026-08-20-qwen-thinking-optimization-design.md`.
  The spec passed placeholder, consistency, scope, and ambiguity self-review.
- **Next gate**: founder review of the committed written specification. No
  implementation plan, code, server restart, endpoint request, push, PR, or merge is
  authorized by this checkpoint.

### codex agent 2 - 2026-08-20 (Qwen semantic-stage audit correction)

- **Checkpoint**: `2026-08-20T18:15:39Z`; semantic run
  `f6579f43-3d9b-4ff5-9a17-b00f58abb8e0`, experiment
  `qwen38-27b-bf16-nonthinking-pilot-v1`, exact command family `semantic jobs=1`,
  process exit `0`; run metadata baseline `62394f4eb9d22ea7e24bfaceb6f16ef76847f0b8`,
  `dirty=false`.
- **Call audit**: `120/120` calls were HTTP 200, finish `stop`, schema-valid,
  `failure=null`, with zero retries. Raw files/hashes and prompt/hash/tokenizer/
  seed/schema/model/recipe/request linkage were controller-audited with zero
  mismatches. The downstream manifest has exactly 120 semantic records:
  `35 syntax_error`, `4 splice_error`, `1 drift_guard`, and 80 records with
  `patch_path`.
- **Critical correction**: 20 of those 80 patch files are empty no-op diffs. The
  generator writes `patch_path` when `validation_reason` is null without rejecting
  empty `patch_text`, while `qwen_report` counts any truthy `patch_path` as usable.
  Therefore substantive non-empty/applicable yield is `60/120 = 50.0%`, not the
  nominal `80/120 = 66.7%`. The exact label is `no_change`: these 20 are
  model-content generation failures, not apparatus, not schema `invalid`, not
  usable, never pooled, and excluded from every patch-runner denominator. The
  historical Claude manifest also has 1 empty semantic patch among 68
  `patch_path` rows: the gate is pre-existing/provider-neutral; observed Qwen
  no-op rate is `20/120`.
- **Fable ruling**:

FABLE_RULING: SEMANTIC_EVIDENCE_STANDS_SAME_ID

  Zero retroactive edits were made to immutable output, manifest, or run artifacts;
  there is no resume or regeneration of any of the 120 because selective re-calling
  would be outcome-conditioned sampling. Derived wall and cost remain controller
  observations only. Before alternate, both tests-first reviewed repairs are
  mandatory: (a) a generator non-empty `patch_text` gate setting
  `validation_reason=no_change` with `patch_path=null`; (b) report
  reclassification of empty patch bytes uniformly, including historical Claude
  `1/68`; plus the already-required per-outcome persistence repair. No
  prompt/schema/sampling/seed/eligibility/recipe change is authorized. Alternate
  remains authorized under existing pilot authorization only after those repairs,
  with no new council gate unless review surfaces a broader semantic change.
- **Patch audit**: production patch hash verification passes `80/80` after its
  documented CRLF-to-LF normalization. Exact-parent `git apply --check` passes
  `60/60` non-empty patches; the 20 failures are exactly `No valid patches in
  input` for empty files. Raw CRLF byte hashes differ, but all 80 match the
  canonical manifest hash after production normalization; this is not corruption.
- **Semantic-only measurements**: prompt `517,320`; completion `417,382`; total
  `934,702` tokens. Completion p50/p95/max `1,175 / 14,996 / 36,531`; latency
  p50/p95/max `20.928 / 268.899 / 678.385s`; TTFT p50/p95 `0.989 / 2.321s`;
  decode throughput p50/p95 `56.833 / 57.040 tok/s`. Observed serialized wall,
  derived from run start to last response end, is `7,561.479s = 2h06m01.479s`;
  derived warm cost is `$4.8099` at `$2.29/h`, an audit estimate only. `run.json`
  `ended_at` remains null, so official `qwen_report` cost is null; the estimate is
  not a persisted official measure.
- **Report and ruling**: `qwen_report` totals including 30 specs are `150/150`
  completed/schema-valid, zero error/apparatus/output-limit/retry; spec usable
  `25/30`; semantic nominal usable `80/120`, corrected non-empty `60/120`.
  Fable's normal-completion ruling is that results stand under the same experiment
  ID with this transparent ledger. Per-outcome persistence repair remains mandatory
  before alternate or any later Qwen stage; the no-op gate/report defect must also
  be repaired, tested, and reviewed before alternate. Do not start alternate.
- **Artifacts**: this newest-first entry and the matching append-only checkpoint in
  `docs/miner/qwen-development-ledger.md`; no code, tests, experiment outputs,
  plans, commit, push, PR, merge, stage, or production-readiness claim.
- **Self-review**: only the two user-owned documentation paths were changed; all
  unrelated worktree state was preserved. No fix is claimed.

### codex agent 2 - 2026-08-20 (Qwen semantic buffered-stage resilience checkpoint)

- **Checkpoint**: `2026-08-20T15:52:30Z`.
- **Model / surface**: GPT-5 Codex via Codex desktop; append-only audit checkpoint.
- **Scope**: Record the active semantic-stage checkpoint, the confirmed buffered-stage
  persistence limitation, and the binding recovery/engineering gates for the Qwen pilot.
- **Inputs read**: the existing Qwen development ledger, SDD progress record, and prior
  session register; the active-run checkpoint and code-level dispatch/persistence finding
  supplied for this logging task. No network, endpoint, model, Lambda, SSH, Docker, or
  generation call was made by this logging task.
- **Artifacts produced**: this newest-first session entry, an EOF checkpoint in
  `docs/miner/qwen-development-ledger.md`, and an append-only SDD progress update;
  no code, runbook, generated artifact, push, PR, merge, stage, or commit.
- **Decisions made**:
  - The authorized semantic stage began under the exact committed `jobs=1` command,
    run `f6579f43-3d9b-4ff5-9a17-b00f58abb8e0`, and remains active. No semantic result
    is claimed. At the first filesystem checkpoint at or beyond five minutes the
    process was alive, semantic `calls.jsonl` had 0 rows, and the manifest still had
    254 operator rows.
  - Root cause is confirmed from the implementation: dispatch in
    `miner/generation_jobs.py` is lazy and order-preserving, but `generate.py`'s
    `run_stage` at approximately line 1062 drains every `DispatchOutcome` into an
    in-memory dictionary; semantic persistence begins only after all 120 dispatches
    return. The same buffering applies to alternate. Therefore the row-cadence/
    30-minute no-row tripwire cannot monitor these stages, and a crash can lose
    completed in-memory attempt evidence.
  - The issue was escalated to Fable as an extremely complex active-experiment issue.
    Binding directive: “FABLE_RULING: CONTINUE_CURRENT_STAGE — monitor process liveness
    only at >=5m with the 30-minute row tripwire suspended for buffered stages; on any
    pre-completion process exit, halt everything and return for a recovery ruling with
    no resume; if the stage completes normally its results stand under the current
    experiment ID with a transparent ledger entry; land the reviewed per-outcome
    persistence repair before the alternate stage (or any later Qwen stage) begins.”
  - This is a prospective resilience limitation, not invalidating apparatus if the
    stage completes normally: it can cause absent evidence on crash but cannot corrupt
    successfully persisted evidence. The current experiment ID stands on normal
    completion with no version bump. If the process crashes, there is no blind resume;
    obtain a fresh recovery ruling and version first.
  - Killing the active run now was rejected because it guarantees unknown consumed-call
    evidence loss; continuing carries only the risk of loss on crash.
  - After normal semantic completion, the next engineering gate is TDD, Luna
    implementation, Gemini review, and controller tests/commit for per-outcome
    persistence as dispatch yields, before alternate or any later Qwen generation.
    No outcome-driven prompt, recipe, schema, model, or sampling change is authorized.
  - The monitoring amendment is explicit and supersedes only the inapplicable
    row-cadence tripwire for buffered semantic/alternate stages; no endpoint polling.
    No push, PR, or merge. No additional model call was made by this logging task.
- **Conclusions overturned**: none; the prior normal-completion and crash-recovery
  classification is clarified by the buffered-stage finding.
- **Open questions left**: Monitor only process liveness at or beyond five-minute
  filesystem checkpoints while the semantic stage remains active; if it exits before
  completion, halt and return for a recovery ruling with no resume. If it completes,
  record the result and land/review the required per-outcome persistence repair before
  the alternate stage.
- **Cost / effort**: Documentation-only; no provider call or external-state change.

### codex agent 2 - 2026-08-20 (Qwen nonthinking pilot spec/operator checkpoint)

- **Checkpoint**: `2026-08-20T15:33:29Z`.
- **Model / surface**: GPT-5 Codex via Codex desktop; append-only audit checkpoint.
- **Scope**: Record completed nonthinking specification and operator stages for
  `qwen38-27b-bf16-nonthinking-pilot-v1`.
- **Inputs read**: the Qwen development ledger, generated-run audit evidence, the
  reviewed run command, and the prior preregistration/runbook/readiness commits. No
  network, Lambda, endpoint, model, or generation call was made by this logging task.
- **Artifacts produced**: this newest-first session entry, the EOF checkpoint in
  `docs/miner/qwen-development-ledger.md`, and the append-only SDD progress update;
  no generated experiment artifact, push, PR, merge, stage, or commit.
- **Decisions made**:
  - **SPEC**: one canary was authorized, followed by Opus `AUTHORIZE_SPEC_RESUME` for
    the missing 29: run `213fd3a4-882f-493e-a83c-59ee568693b8` (1) and run
    `5eabf0df-638e-47d2-8c00-ec73dd5a2ba4` (29). The 30 capsules/specs/logical
    requests/attempts are unique; all 30 are HTTP 200, `stop`, completed, with
    `failure=null` and valid schema. There are 0 retry/error/apparatus/output-limit/
    invalid/unclear rows, 5 leaks, and 25 usable outputs.
  - SPEC prediction 1 is structured invalidity `0/30`; prediction 2 is nonthinking
    leakage `5/30`; the paired `/60` form is unscoreable-by-gate. All 30 frozen
    tokenizer counts exactly match measured `prompt_tokens`; maximum prompt is
    `38904`, and `38904 + 65536 = 104440 <= 131072`. There are 0
    model/revision/recipe/schema/sampling/seed/raw/hash/link/reasoning mismatches.
    Official `qwen_report` p50/p95 are latency `2395.8292/7143.2114 ms`, TTFT
    `991.4702/2115.5418 ms`, and throughput `52.7646/55.3774 tokens/s`; token
    totals are prompt `125866`, completion `4376`, total `130242`. Cost remains
    null because `ended_at` is null; request-duration sums are not converted to cost.
    Opus independently re-derived the result and returned `AUTHORIZE_OPERATOR`.
  - **OPERATOR**: exact run `0d4835bf-e5cc-4adb-aa7a-9e5e280c25f8` exited 0 with
    `dirty=false` at execution HEAD `0f5f803`. Reviewed family `operator`, `jobs=1`,
    ran exactly once with no resume. Provider calls are zero; cumulative calls remain
    the same 30 spec rows. The manifest is exactly 254 rows / 325484 bytes with
    SHA-256 `cbfd1411e7b68a1845aba266e3f0987024cd2f0c2e7c9b891d628fd725238d5b` and
    254 unique logical keys. All 254 patch files across 29 capsules have matching
    hashes; normalized aggregate SHA-256 is
    `48aa783f7cd5cfcc92412b22140890d3d9b1f54e3d44386ed585cebc485d4803`.
  - The initial direct `git apply` audit false alarm rejected raw Windows CRLF patch
    bytes `254/254`; systematic debugging identified the audit-path CRLF/LF mismatch,
    one-variable LF-normalized reproduction passed, and the full normalized audit
    applied `254/254` patches to the exact frozen parent through an isolated temp
    index with zero failures. This was an audit defect, not an experiment/operator
    defect; no artifact changed.
  - No semantic or alternate records/calls exist yet. No stop rule remains active.
    The next reviewed stage is semantic family `jobs=1`; it has not been run or
    authorized by this logging task. No push, PR, or merge.
- **Conclusions overturned**: none; the CRLF audit false alarm is recorded as an
  audit-path defect and does not overturn the operator result.
- **Open questions left**: Obtain the semantic-stage authorization, run it, and
  independently review it before any later family stage.
- **Cost / effort**: Documentation-only; no provider call or external-state change.

### codex agent 2 - 2026-08-20 (Qwen pilot readiness checkpoint)

- **Checkpoint**: `2026-08-20T14:06:02Z`.
- **Model / surface**: GPT-5 Codex via Codex desktop; documentation checkpoint.
- **Scope**: Record the Qwen resume-repair verification, v5 preregistration, production
  runbook gate, and final independent-review status before the pilot.
- **Inputs read**: `miner/generate.py`, `miner/tests/test_generate.py`, the v5
  predictions and runbook commits, Qwen development evidence, and Luna/Gemini/Opus
  review results. No live endpoint or Lambda call was made.
- **Artifacts produced**: one newest-first entry here and one append-only checkpoint
  at the end of `docs/miner/qwen-development-ledger.md`; no push, PR, merge, or commit.
- **Decisions made**:
  - Resume repair commit `6b85cadbed46d2258d771ce7a0aa7a6d19ecd933` changes exactly
    `miner/generate.py` and `miner/tests/test_generate.py`. Qwen resume is
    persisted-record-wins: persisted logical units are final regardless of status,
    only missing units are filled, malformed persisted records fail before a run or
    provider call, operator records require the exact `patch_path`, and recovery of
    persisted `apparatus`/`error` requires separate authorization.
  - TDD/verification recorded: Luna RED `15 failed / 2 passed / 51 deselected`;
    GREEN `18 passed / 51 deselected`; 69 generator tests passed; controller 69
    passed; controller project suite `miner/tests+screener/tests` was `687 passed / 1
    skipped` with a short Windows basetemp. The initial long-basetemp failure was a
    Windows path-length issue; the individual test passed with the short root.
    Gemini routine review was `APPROVE` with no findings.
  - v5 preregistration commit `b7fb505f6052919d14ed436aab77983e42d38398` is
    `docs/miner/2026-08-19-qwen-pilot-predictions.md`, committed whole-file
    SHA-256 `32377ee3cad3151338c72fe59ca47071d39ecd907c76bfdfba4301e82535560d`,
    frozen tail 7914 bytes with SHA-256
    `c5412c14756bbc92ec31c57fbaa8ce91c869be522ca0f1b50e8faab5e286207b`, against
    code baseline `6b85cad`. It records the nonthinking-only arm, retired thinking
    arm, and accurate prediction/denominator status.
  - Production runbook commit `fdb8ab03fa7970bf1afda9463264c5d3deb3c62c` is
    `docs/miner/qwen-lambda-runbook.md`, 28984 bytes with SHA-256
    `6d5754f35a03a048a7d7e610d4f3b178b8d6ea60888a91d6b114d6a98a29c1f1`. It records
    serial `jobs=1` canary/spec-resume/operator/semantic/alternate stages,
    persisted-record-wins, exact identity audit, filesystem monitoring at no more
    than once per five minutes with no endpoint polling, the 30-minute no-row
    threshold, about 28 GPU-hours/`$64` expected worst case, hard 32-hour/`$73`
    limits, at most 60 minutes interstage idle, and the
    `2026-08-23T12:56:34Z` deadline.
  - Opus's initial `REQUEST CHANGES` findings on stale six-call/both-arm wording,
    the tail-hash boundary, baseline/untracked gate, and calls-row provider mismatch
    were corrected; final Opus review is `APPROVE` with no remaining blockers.
  - The dry-run remains exact: 30 capsules, 30 specs, 254 operator, 120 semantic,
    36 alternate, and 186 provider calls; zero calls/writes and the pilot directory
    absent.
  - Explicit current status: no pilot or concurrency call has occurred; Lambda
    remains warm; the next exact gate is preflight, then one specification canary
    only. No push, PR, or merge occurred.
- **Conclusions overturned**: Earlier review concerns listed above are superseded by
  the final Opus `APPROVE`; no unresolved blocker remains.
- **Open questions left**: Complete preflight and review the single spec canary before
  authorizing any resume or later family stage.
- **Cost / effort**: No live-call cost; Lambda remains warm pending the explicit gate.

### codex agent 2 - 2026-08-20 (Qwen v4 smoke closure audit)

- **Checkpoint**: 2026-08-20T12:56:34Z.
- **Model / surface**: GPT-5 Codex via Codex desktop; documentation-only audit.
- **Scope**: Record the nonthinking v4 smoke pass, thinking v4 recipe-level reject, and
  Fable's binding nonthinking-only pilot selection.
- **Inputs read**: the current docs/miner/qwen-development-ledger.md and
  docs/AGENTS_LOG.md; supplied v4 smoke evidence, file sizes, hashes, metrics, and
  Fable decision facts. Runtime and raw contents were not inspected.
- **Artifacts produced**: one append-only checkpoint in
  docs/miner/qwen-development-ledger.md and this newest-first entry; no commit.
- **Decisions made**:
  - qwen38-longest-nonthinking-v4 passed with run
    d793d0d9-eb09-4645-a5e4-01127937ceb8. Its exact calls path is
    miner/out/inference/qwen38-longest-nonthinking-v4/runs/d793d0d9-eb09-4645-a5e4-01127937ceb8/calls.jsonl,
    275372 bytes, SHA-256
    724633a5710d01d6dc6e5b6b1e48b14ffaa5aad8c03c058f3e8a1786815bf6b2.
  - Its run.json is 380 bytes with SHA-256
    1edb1c71b3c144fc45c25c3e0412a95c721c4cf9b39b58aeb95bde4403cab2f7;
    probe.json is 12807 bytes with SHA-256
    9c51f3eca35d6ae7b794d00c4d789699a79eb9424737306d453cf7b7b3164c57; and
    selected.json is 1220 bytes with SHA-256
    433c22599f70142e9a1e0b29c0f10caea50cb6f1ffbe218c8e44c06bfa6804a4.
  - Its raw family evidence is spec 622 bytes with SHA-256
    a9874692d55fcbd0984e82657522b6be3d47f66de78e11752d82218e8977c16f, semantic
    126304 bytes with SHA-256
    edcc247850b7ec4e044dcb7fe89f836248997848340a963309acf0174bf3a7fb, and
    alternate 135159 bytes with SHA-256
    37886146983b10d32ade6ff98b2b3cdbbb937e702cde3c80a0a08cefac516fac. These
    exactly match v3 by family and support fixed-seed determinism; raw content is not
    quoted.
  - The nonthinking controller made three calls, exited 0 with stop=null, and all
    rows were completed with failure=null, HTTP 200, finish stop, validation true,
    attempt 1, retry 0, and no reasoning.
  - qwen38-longest-thinking-v4 consumed exactly one spec call under run
    9840a66c-2ee6-4ba7-b7a8-a6c4affad790, exited 1, and sent no semantic or alternate
    call. Its calls path is
    miner/out/inference/qwen38-longest-thinking-v4/runs/9840a66c-2ee6-4ba7-b7a8-a6c4affad790/calls.jsonl,
    4433 bytes, SHA-256
    88f7373e1727c7ac70adf68aefcbc43ec5041c09939465183631720cc4e59979.
  - The thinking run.json is 377 bytes with SHA-256
    cba48dfe4721e8dc7694352c1f41223a3f94505d543520401618fd11185403c3;
    probe.json is 12940 bytes with SHA-256
    33a787be2172729ff5d4888eca7c387bae096d6e6247a93e3ae2683fa0919851; selected.json
    is 1220 bytes with SHA-256
    433c22599f70142e9a1e0b29c0f10caea50cb6f1ffbe218c8e44c06bfa6804a4; and raw is
    0 bytes with SHA-256
    e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.
  - The thinking spec row used full prompt SHA
    c980a4f72a07fa926777dddb4cf5d543ae7cba96e80e1af119ad6049599f540c and was
    HTTP 200 with finish stop but outcome and failure invalid, validation false, and
    inference_reason unparseable. Its 2165-character reasoning text accompanied zero
    content and raw output. This is a recipe-level structured-thinking serving/format
    failure, not apparatus or a Qwen-model-wide verdict, and it is excluded from
    quality and usable denominators.
  - Fable selected SELECT_NONTHINKING_AND_CLOSE_SMOKE. Only the nonthinking pilot
    remains authorized; thinking pilot-v1 is retired unused; no thinking v5 is planned.
- **Conclusions overturned**: none; the thinking result is retained as a recipe-level
  reliability failure and not generalized to the model.
- **Open questions left**: immediate order is ledger and log, v5 predictions amendment,
  reviewed pilot runbook, then the nonthinking pilot. Future thinking requires a new
  serving-envelope recipe, version, hash, tokenizer map, addendum, and smoke after the
  nonthinking pilot. No pilot or concurrency call has occurred.
- **Cost / effort**: combined smoke request elapsed time was approximately 1228724 ms,
  about 20.48 minutes and approximately $0.78 at $2.29/hour. Keep Lambda live; if the
  first pilot call has not occurred by 2026-08-23T12:56:34Z, stop and record. No
  prompt, recipe, schema, tokenizer, sampling, seed, model identity, or prediction
  changed.

### codex agent 2 - 2026-08-20 (Qwen v3 halt and v4 pre-call audit)

- **Checkpoint**: 2026-08-20T12:17:56Z.
- **Model / surface**: GPT-5 Codex via Codex desktop; documentation-only audit.
- **Scope**: Append the mandatory v3 halt evidence and v4 pre-call boundary without
  changing prior ledger observations, the artifact index, or runtime data.
- **Inputs read**: the current docs/miner/qwen-development-ledger.md and
  docs/AGENTS_LOG.md; founder-supplied v3 smoke evidence; and the supplied repair,
  review, and v4 preregistration facts.
- **Artifacts produced**: one append-only checkpoint in
  docs/miner/qwen-development-ledger.md and this newest-first entry; no commit.
- **Decisions made**:
  - qwen38-longest-nonthinking-v3 consumed three smoke rows under
    run_id=9fc4fa66-35b6-4262-b9ae-774b19bf8310; its exact calls path is
    miner/out/inference/qwen38-longest-nonthinking-v3/runs/9fc4fa66-35b6-4262-b9ae-774b19bf8310/calls.jsonl,
    275377 bytes, SHA-256
    878ea1fc3e8fcc551fbdcdce27aec2033d996e004ec3002f2bbd834805a63f43.
  - The corresponding run.json is 384 bytes with SHA-256
    381554f0712181af25bdcb7685e58ce7957e76ca5be8c9acab1d0a984a424c7c;
    probe.json is 12831 bytes with SHA-256
    f2da0b23682fd1d431986d61e727f7ed498496320dea2d2a4c191d54198c8da2; and
    selected.json is 1220 bytes with SHA-256
    433c22599f70142e9a1e0b29c0f10caea50cb6f1ffbe218c8e44c06bfa6804a4.
  - The raw smoke files are recorded by family only as spec 622 bytes with SHA-256
    a9874692d55fcbd0984e82657522b6be3d47f66de78e11752d82218e8977c16f, semantic
    126304 bytes with SHA-256
    edcc247850b7ec4e044dcb7fe89f836248997848340a963309acf0174bf3a7fb, and
    alternate 135159 bytes with SHA-256
    37886146983b10d32ade6ff98b2b3cdbbb937e702cde3c80a0a08cefac516fac; their
    contents are not quoted.
  - Thinking-v3 never started and is retired unused. Fable binding verdict is
    HALT_AND_PREREGISTER_V4; all v3 outputs are smoke-only and quality-excluded.
  - The provider-success failure=null value was mechanically rewritten to the
    string unknown, and the longest run was mislabeled as concurrency in immutable
    metadata. Both defects remain unrepaired in historical output; the evidence is
    not reclassified as a model verdict.
- **Conclusions overturned**: none; v3 remains a halted smoke-only record.
- **Repair / review evidence**: f6b9da23c5bfb2b4890c7ca11cd8894f5e39a0d7
  failure-null repair, Gemini approved; 35025142d022fc5ed507581ec2a2e676aa7e633f
  truthful probe label and directory, Gemini approved and Opus authorized; and
  7e321eef370d61176078108d8937cbbaefc299d7 v4 preregistration, Opus approved.
  The recorded RED/GREEN/owned/full/controller counts are in the ledger checkpoint.
- **Open questions left**: both v4 directories were absent and no v4 call occurred at
  the checkpoint. Next gate is exactly three v4 nonthinking calls, followed by exactly
  three v4 thinking calls only if clean. Any non-clean result, timeout, or evidence
  issue returns to Fable before v5. No pilot or concurrency is authorized.
- **Cost / effort**: measured request elapsed time was approximately 1227027 ms, with
  approximate GH200 run-time cost $0.78 at $2.29/hour; no network, runtime, or raw
  contents were accessed by this documentation audit.

### codex agent 2 - 2026-08-20 (Qwen v3 live-smoke checkpoint)

- **Checkpoint**: `2026-08-20T11:05:35Z`.
- **Model / surface**: `GPT-5 Codex` via Codex desktop; documentation checkpoint only.
- **Scope**: Record the persisted v2 transport-apparatus evidence and the reviewed v3
  retry boundary before the v3 live smoke.
- **Inputs read**: the full `docs/miner/qwen-development-ledger.md`; the full
  `docs/AGENTS_LOG.md`; commits `40d2098bf06f1567ea25f34dda5f02b6e93247b9`,
  `4006ce70c9590550b89f6a8856938d200e5a34e9`, and
  `0f2c7bd155d2b6c02cb6750ff86a91362c5a2df8`; and the existing local v2 calls/raw
  evidence.
- **Artifacts produced**: append-only checkpoint in
  `docs/miner/qwen-development-ledger.md` and this newest-first session entry;
  no commit.
- **Decisions made**:
  - The exact v2 calls path is
    `miner/out/inference/qwen38-longest-nonthinking-v2/runs/d53b2226-a239-4ccf-b5e8-de402f700f7b/calls.jsonl`,
    with `2213` bytes and SHA-256
    `04081c9b99e78c7d88351342b50de12276f24cc0dd1654dbe53ce48b10fced3f`.
  - Its raw path is
    `miner/out/inference/qwen38-longest-nonthinking-v2/runs/d53b2226-a239-4ccf-b5e8-de402f700f7b/raw/e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.txt`,
    with `0` bytes and SHA-256
    `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.
  - The independent log evidence is `POST /v1 HTTP/1.1 -> 404`; there was no
    `/v1/chat/completions` request for v2. The configured `/v1` base URL was passed as
    an explicit full endpoint, so this is local transport apparatus only and provides
    no prompt/model outcome.
  - Map `qwen38-longest-nonthinking-v2` (one consumed apparatus row) to
    `qwen38-longest-nonthinking-v3`; map `qwen38-longest-thinking-v2` (never started,
    retired unused) to `qwen38-longest-thinking-v3`. Both v3 directories were absent
    at the checkpoint; no v3 call yet.
- **Repair / review evidence**: `40d2098bf06f1567ea25f34dda5f02b6e93247b9` URL
  derivation; `4006ce70c9590550b89f6a8856938d200e5a34e9` endpoint evidence; and
  `0f2c7bd155d2b6c02cb6750ff86a91362c5a2df8` v3 preregistration.
- **Conclusions overturned**: none; the v2 404 remains a transport-apparatus result,
  not a model or prompt outcome.
- **Test / review evidence**: observability RED `4 fail / 1 pass / 123 deselected`;
  GREEN `5 pass / 123 deselected`; owned `127 pass / 1 deliberate deselection`; full
  `665 pass / 1 skip / 1 deliberate deselection`; controller `5 pass / 123 deselected`.
  Gemini approved. Opus required stale-hash/checkpoint repair, then approved the
  preregistration. Fable remains the only binding recovery source; Opus is the medium
  crucial gate and Gemini the routine review.
- **Scope invariants**: no recipes, prompts, eligibility, token budget, tokenizer
  artifact/counts, schema, sampling, seed, model identity, or prediction changed.
  The prediction section remains `7914` bytes with SHA-256
  `c5412c14756bbc92ec31c57fbaa8ce91c869be522ca0f1b50e8faab5e286207b`.
- **Open questions left**: no v3 call yet. Next gate is the v3 nonthinking exact
  three-family longest smoke, followed by v3 thinking only if clean. Any v3 failure,
  nonzero exit, non-stop result, schema issue, OOM, or evidence issue halts and returns
  to Fable before any third ID scheme. No pilot or concurrency is authorized.
- **Cost / effort**: GH200 rate remains `$2.29/hour`; this checkpoint did not access
  Lambda/network/model or generate live output.

### codex agent 2 - 2026-08-20 (Qwen tokenizer artifact checkpoint)

- **Model / surface**: `GPT-5 Codex` via Codex desktop, orchestrating GPT-5.6 Luna
  extra-high implementation, Gemini 3.6 Flash max review, and binding Fable Council
  review.
- **Scope**: Repair the preregistered smoke/tokenizer mismatch, prove all frozen prompt
  identities fit the GH200 context, and commit the tokenizer evidence before any Qwen
  generation request.
- **Inputs read**: Fable's frozen 2026-08-20 smoke/tokenizer design and plan; both exact
  Qwen recipes; frozen pilot and paired alternate inputs; probe, tokenizer, prompt,
  inference, runbook, prediction, ledger, and Agent Log contracts; live loopback-only vLLM
  identity responses.
- **Artifacts produced**: reviewed code/docs commit `4474f08`; tokenizer artifact commit
  `2e56a76`; `docs/miner/2026-08-20-qwen-tokenizer-counts.json`; append-only evidence in
  `docs/miner/qwen-development-ledger.md`.
- **Decisions made**:
  - Use one canonical frozen derivation for both measurement and smoke: 186 logical
    payloads (30 spec, 120 semantic, 36 alternate) and 168 unique family/hash identities.
  - Require exact `/version` and `/v1/models` identity, root `/tokenize`, both pinned recipe
    hashes, the eleven-field tokenizer digest, complete two-map coverage, exclusive output,
    and zero chat-completion calls during measurement.
  - Reserve the full 65,536-token output for every prompt. Maximum measured input is 39,112
    tokens nonthinking and 39,152 thinking, leaving 26,424 and 26,384 tokens of minimum
    headroom under the 131,072-token server window.
  - Keep synthetic exactly once and local-only. Any failed longest-family call must persist
    its attempt, stop later families, emit structured stop evidence, and return nonzero.
  - The exact 60,212 committed artifact bytes have whole-file SHA-256
    `6cdfd08805a1c0537775c0cf3517decea346de0b36273b74f3e7c4c91038f1af`; its embedded
    tokenizer identity digest is
    `7452d434d3e17ffb653c385435c8378f20122174c5fbb001f87d5f15678ff62d`.
- **Conclusions overturned**: the old one-global-longest smoke and duplicate eligibility
  builders were insufficient. The approved contract is three family-longest calls per
  recipe, and measurement/smoke now share one exact eligibility implementation.
- **Open questions left**: six live smoke calls remain; any non-stop finish, invalid schema,
  reasoning leakage, OOM, missing attempt evidence, or nonzero CLI exit stops before the
  pilot. No pilot or concurrency run is authorized by this checkpoint.
- **Cost / effort**: GH200 remained at `$2.29/hour`. Tokenize-only measurement made 336
  `/tokenize` requests plus two identity GETs and no generation request. Final controller
  verification passed 49 focused tests and 653 full miner tests with one existing
  privilege-dependent skip; Fable and Gemini both returned `APPROVE_FOR_CODE_COMMIT`.

### codex agent 2 - 2026-08-20 (Qwen pipeline Task 9 pre-registration checkpoint)

- **Model / surface**: `GPT-5 Codex` via Codex desktop, orchestrating GPT-5.6 Luna
  extra-high artifact construction and Gemini 3.6 Flash max independent review.
- **Scope**: Review the complete Qwen branch, freeze the paired Claude specification
  inputs, and pre-register the BF16 thinking-mode pilot before any Lambda or Qwen call.
- **Inputs read**: approved design/Task 9 plan; all changed branch code and tests; the
  30-capsule pilot; all 30 ignored source-specification records; Qwen recipes, schemas,
  prompts, probe panel, inference records, deployment runbook, and prior Agent Log entries.
- **Artifacts produced**: `docs/miner/2026-08-19-qwen-paired-alternate-specs.json`,
  `docs/miner/2026-08-19-qwen-pilot-predictions.md`, and
  `docs/miner/qwen-development-ledger.md`.
- **Decisions made**:
  - Preserve all 30 Claude/Sonnet source outcomes in exact pilot order and bind each to
    its exact source-record hash. Five empty/unclear and five leak-flagged records remain
    visibly ineligible; 20 pass the loader, 18 also pass the one-code-path alternate gate,
    fixing the paired alternate denominator at 36 calls.
  - Freeze 30 specification, 120 semantic, and 36 alternate requests per arm: 186 total,
    not the plan's earlier 171 starting fact. Freeze the separate 27-record concurrency
    panel and every recipe, model, schema, prompt, seed, context, and artifact identity.
  - Pre-register falsifiable family-specific predictions, explicit numerator/denominator
    rules, quality-first indistinguishability/winner logic, concurrency levels 1/2/4/8,
    and hard FP8/SGLang/MTP/prompt-change gates before deployment.
  - The whole-branch Gemini review returned `APPROVE_FOR_PREREGISTRATION`; its one minor
    legacy-Claude dry-run source-availability finding was fixed in `43ef24d`, and re-review
    returned the same verdict with no new findings. The artifact review returned
    `APPROVE_FOR_COMMIT`; its one ledger-status correction was applied and re-reviewed
    `CLEAN`.
  - No forbidden reference diff, oracle/test information, source-code payload, or hidden
    solution information is exposed by the paired artifact. This does not relabel the five
    pre-existing `leaked: true` source records; they remain frozen and unusable.
- **Conclusions overturned**: the plan's 171-payload starting fact. The implemented,
  source-preserving dispatcher deterministically derives 186 because 18 eligible
  single-code-path specifications each produce two alternate requests.
- **Open questions left**: actual SSH/host identity, driver/CUDA compatibility, pinned
  image build and digest, model download/readiness, tokenizer counts/context headroom,
  GPU memory, endpoint metrics, and both synthetic/longest-payload live smoke gates.
- **Cost / effort**: no Lambda, SSH, Docker, endpoint, or paid model call. Luna and the
  controller independently verified 30/30 source rows, 20 loader entries, 18 callable
  rows, 36 alternate calls, 186 dry-run calls with zero execution/writes, and all frozen
  hashes. The hermetic miner suite passed 608 tests with one privilege-dependent skip;
  `git diff --check` was clean.

### codex agent 2 - 2026-08-20 (Qwen pipeline Task 8 checkpoint)

- **Model / surface**: `GPT-5 Codex` via Codex desktop, orchestrating GPT-5.6 Luna
  extra-high implementation and Gemini 3.6 Flash max security/reproducibility review.
- **Scope**: Produce pinned, private GH200 build/run/lifecycle scripts and a copy-pasteable
  Lambda operations runbook before any remote mutation.
- **Inputs read**: approved design/Task 8 plan; pinned model/vLLM recipes and official GH200
  build decisions; current evidence/secret contracts and founder instance constraints.
- **Artifacts produced**: six `ops/qwen/*.sh` scripts,
  `docs/miner/qwen-lambda-runbook.md`, and static tests in commits `0d90ac8` and `6ee9a12`.
- **Decisions made**:
  - Pin vLLM `v0.27.1`/commit `6e448d0...`, Qwen revision `1d4bf0...`, ARM64,
    CUDA 13.0 builder, BF16, language-only, 131072 context, seqs 8, prefix cache,
    qwen3 reasoning, structured reasoning, and per-request metrics.
  - Hard-stop if the CUDA 13 builder cannot execute on driver `580.105.08` or if the
    pinned image's `vllm serve --help` lacks any required flag. Never silently downgrade.
  - Publish Docker only on host loopback and reach it through an SSH tunnel parameterized
    by `LAMBDA_SSH_KEY`/`LAMBDA_HOST`; no repository, literal host, key, token, or secret is
    copied to Lambda or captured in evidence.
  - Preserve the HF cache by default, explain that it resides on ephemeral instance disk,
    and make billing stop/termination discipline explicit at `$2.29/hour`.
  - Gemini's initial review was security/reproducibility `CLEAN` but identified evidence
    collection before cache creation, sudo BuildKit propagation, and duplicated launch pins.
    All three were fixed and the scoped re-review returned `CLEAN`.
- **Conclusions overturned**: none.
- **Open questions left**: Task 9 whole-branch/preregistration gate; actual SSH access,
  CUDA compatibility, image build/digest, model download/readiness, GPU memory, endpoint
  metrics, tokenizer counts, and context headroom remain unverified deployment facts.
- **Cost / effort**: no SSH, Docker execution, network, download, Lambda mutation, or model
  call. Fresh controller verification: 18 targeted and 607 full tests passed; one existing
  privilege-dependent symlink test skipped; all six scripts passed Bash syntax.

### codex agent 2 - 2026-08-20 (Qwen pipeline Task 7 checkpoint)

- **Model / surface**: `GPT-5 Codex` via Codex desktop, orchestrating GPT-5.6 Luna
  extra-high implementation and Gemini 3.6 Flash max review.
- **Scope**: Route experiment-isolated candidate manifests/results through the existing
  patch runner while freezing all adjudication, execution-order, and denominator behavior.
- **Inputs read**: approved design/Task 7 plan; patch runner/report tests; adjudication and
  outcome contracts; Qwen generation manifests, experiment records, and protected paths.
- **Artifacts produced**: safe `--manifest`/`--results` routing and tests in commits
  `4c29bfd` and `5ab262b`; `patchreport.py` production code remained unchanged.
- **Decisions made**:
  - Allow repository-relative or absolute-inside explicit files; reject traversal, outside
    roots, Windows device names, symlink components, directories, and protected-input aliases.
  - Make explicit results independent append/resume domains; preserve existing
    last-record-wins patch-path keys within each file.
  - Copy additive generation identity/model/recipe provenance exactly into candidate
    patch-run rows while leaving legacy rows byte-compatible.
  - Do not change capsule/control selection, oracle IDs, Docker phases, `decide()` arm order,
    status/reason ownership, regression classification, or report denominators.
  - Gemini's main review was `CLEAN`. Its three minor notes were still implemented: trailing
    colon device forms fail closed, nonprivileged tests deterministically exercise symlink
    rejection, and patchreport tests no longer depend on gitignored runtime outputs.
- **Conclusions overturned**: none.
- **Open questions left**: Task 8 pinned GH200 deployment; the real filesystem symlink test
  remains conditionally skipped on Windows without symlink privilege, but mocked branch
  coverage is mandatory and green.
- **Cost / effort**: no Docker, network, model, Lambda, or live patch execution. Fresh
  controller verification: 80 targeted and 589 full tests passed; one privilege-dependent
  real-symlink test skipped; `git diff --check` clean.

### codex agent 2 - 2026-08-20 (Qwen pipeline Task 6 checkpoint)

- **Model / surface**: `GPT-5 Codex` via Codex desktop, orchestrating GPT-5.6 Luna
  extra-high implementation and Gemini 3.6 Flash max review.
- **Scope**: Build deterministic smoke/concurrency probes and denominator-safe experiment
  reporting without running a live model.
- **Inputs read**: approved design/Task 6 plan; pilot prompt sources; frozen-alternate,
  experiment, generation, telemetry, patch-manifest/patchrun, and existing report schemas.
- **Artifacts produced**: `miner/qwen_probe.py`, `miner/qwen_report.py`, their tests, and
  additive `genreport.py` path support in commits `6c827e6` and `1e420a5`.
- **Decisions made**:
  - Select each family's shortest/lower-median/longest payload by UTF-8 byte length and
    prompt hash; freeze nine hashes before invocation and repeat them three times per
    allowed concurrency level for 27 logical requests.
  - Permit only levels 1/2/4/8 and preserve precommitted stop reasons. Context checks now
    require immutable tokenizer repository/revision/hash/count provenance; no character
    heuristic may authorize a request.
  - Separate attempts from latest logical requests, use exact nearest-rank percentiles,
    merge overlapping run intervals for operational wall cost, and expose every rate's
    numerator/denominator with missing measurements left null.
  - Join calls to owning specs/manifests by request/downstream identity and manifests to
    patchruns by canonical patch path; reject ambiguous or disagreeing identities. Family
    quality never comes from fabricated fields on a call row.
  - Apply receiving-review verification rather than blind changes. Gemini's claim about a
    `mined` status allowlist did not match the actual 30-pilot artifacts, which carry no
    such status; other already-safe malformed-ledger/timezone/identity behavior gained
    regression tests. Four real gaps plus latest-run/path ordering were fixed; re-review
    returned `CLEAN`.
- **Conclusions overturned**: the first Task 6 report implementation sourced family quality
  too close to call rows and lacked complete artifact joins. It now follows owning artifact
  and patchrun provenance exactly.
- **Open questions left**: Task 7 patch-execution routing; creation of the frozen alternate
  artifact; real tokenizer counts, live telemetry, context headroom, OOM/restart behavior,
  and measured concurrency remain gates.
- **Cost / effort**: no network, Lambda, model, Docker, or live probe calls. Fresh controller
  verification: 42 targeted and 565 full tests passed; all three synthetic schema round
  trips validated and compile checks passed.

### codex agent 2 - 2026-08-20 (Qwen pipeline Task 5 checkpoint)

- **Model / surface**: `GPT-5 Codex` via Codex desktop, orchestrating GPT-5.6 Luna
  extra-high implementation and Gemini 3.6 Flash max review.
- **Scope**: Add bounded deterministic Qwen concurrency while enforcing controller-only
  filesystem/evidence writes and preserving dependency-stage ordering.
- **Inputs read**: approved design/Task 5 plan; Task 4 provider integration; generation,
  telemetry, prompt, validation, resume, and frozen-alternate code/tests.
- **Artifacts produced**: `miner/generation_jobs.py`,
  `miner/tests/test_generation_jobs.py`, and staged-generation changes/tests in commits
  `377939b` and `8a5f65c`.
- **Decisions made**:
  - Define frozen `CallJob`/`CallOutcome` boundaries; `jobs=1` is truly inline, while
    Qwen jobs 2-64 use a lazy sliding executor window and yield only in stable sequence.
  - Workers execute only the in-memory provider call. The controller owns raw storage,
    attempt JSONL, specifications, deterministic operators, patches, and manifests.
  - Preserve explicit barriers: all specs and controller writes, then operators, then all
    semantics and writes, then frozen-source eligibility and alternates.
  - Reject Claude jobs greater than one clearly; preserve its default serial path. Dry-run
    remains call-free/write-free for Qwen jobs=4.
  - Gemini found the original dispatcher bounded pending futures but not completed buffered
    outcomes. Luna reproduced the defect and changed the invariant to
    `pending + ready <= max_workers`, with lazy 64-job stress coverage. Re-review was clean.
  - Retain the separate legacy dry-run planning loop temporarily to preserve its exact text
    and zero-write behavior; Gemini classed consolidation as non-blocking cleanup.
- **Conclusions overturned**: the initial claim that limiting pending futures alone made
  dispatch bounded. A slow early sequence allowed an unbounded completed-result buffer;
  the combined pending-plus-ready bound is now the tested contract.
- **Open questions left**: Task 6 dedicated smoke/concurrency probes and summary reporting;
  live endpoint/server compatibility and measured production concurrency remain untested.
- **Cost / effort**: no network, Lambda, model, or live calls. Fresh controller verification:
  66 targeted and 530 full tests passed; jobs=4 dry-run planned 150 calls, executed zero,
  and left the inference path absent.

### codex agent 2 - 2026-08-20 (Qwen pipeline Task 4 checkpoint)

- **Model / surface**: `GPT-5 Codex` via Codex desktop, orchestrating GPT-5.6 Luna
  extra-high implementation and Gemini 3.6 Flash max review.
- **Scope**: Integrate Qwen into the existing three-family generation driver while locking
  legacy Claude behavior, prompt bytes, dry-run semantics, and output paths.
- **Inputs read**: approved design/Task 4 plan; generation, prompt, validator, provider,
  experiment-store, and session-limit code/tests; frozen pilot inputs and pinned recipes.
- **Artifacts produced**: provider routing and regression coverage in `miner/generate.py`
  and `miner/tests/test_generate.py`, commit `ae36dae`.
- **Decisions made**:
  - Keep Claude as the default and preserve `llm.call(..., model="sonnet")`, current prompt
    builders, legacy paths, record shapes, validation, resume, and session-limit behavior.
  - Require an explicit recipe and safe experiment ID for Qwen live runs; reject `--jobs`
    greater than one until Task 5; never construct a provider or create files in dry-run.
  - Generate deterministic per-logical-call request IDs, prompt hashes, sample indices, and
    paired seeds; record exact provider/model/revision/recipe/token/timing provenance.
  - Controller writes raw output and every attempt row before any downstream spec/manifest
    row. Failed/no-output calls retain telemetry with null downstream linkage.
  - Resume is experiment-local and skips only the latest clean logical result; `error`,
    `apparatus:output_limit`, and `invalid` remain distinct and retryable as specified.
  - Frozen alternate specifications are read-only, full-SHA keyed, hash/provenance-bearing,
    and never sourced from the competing Qwen mode arm.
  - Gemini reviewed the full 83 KB integration patch and returned `CLEAN` with no issues.
- **Conclusions overturned**: none.
- **Open questions left**: Task 5 bounded concurrency/controller-only ordering; later live
  endpoint, timeout, metric-name, tokenizer/context, and memory-headroom gates.
- **Cost / effort**: no network, paid provider, Lambda, or model calls. Fresh controller
  verification: 53 targeted and 511 full tests passed. The exact Qwen dry-run planned 150
  calls, executed zero, and left `miner/out/inference` absent before and after.

### codex agent 2 - 2026-08-20 (Qwen pipeline Task 3 checkpoint)

- **Model / surface**: `GPT-5 Codex` via Codex desktop, orchestrating GPT-5.6 Luna
  extra-high implementation and Gemini 3.6 Flash max review.
- **Scope**: Build and independently review the standard-library streaming client for the
  pinned Qwen/vLLM endpoint, including attempt-level telemetry and bounded retries.
- **Inputs read**: approved design §§7-10, 12, and 14; Task 3 plan/brief; Task 1 result and
  schema contracts; Task 2 append-only record contract; pinned recipe files.
- **Artifacts produced**: `miner/qwen.py` and `miner/tests/test_qwen.py` in implementation
  commit `9d710e2` and review-fix commit `2f2e97c`.
- **Decisions made**:
  - Use `urllib.request` plus incremental UTF-8/SSE parsing; send the exact recipe/schema
    body with no tools or function fields and no serving defaults hidden outside the recipe.
  - Keep model content, primary reasoning, and compatibility `reasoning_content` separate;
    start client TTFT at the first non-empty content or either reasoning representation.
  - Retry only connection/timeouts and the precommitted transient HTTP statuses, at most
    three attempts with 0.5/1.0-second injected delays; retain every failed and partial
    attempt in `LLMResult.attempts`.
  - Classify output-limit truncation before content validation and keep client/server timing,
    local request IDs, outbound HTTP IDs, and server response IDs distinct.
  - Gemini found two Important protocol gaps: legal SSE `event/id/retry` fields were rejected,
    and fallback reasoning did not start TTFT. Luna reproduced both under tests and fixed
    them; scoped re-review returned `CLEAN` with no new issue.
- **Conclusions overturned**: the initial parser's assumption that every non-comment,
  non-`data:` SSE line was malformed. Standard SSE metadata fields are now accepted without
  entering model content; unknown fields still fail closed.
- **Open questions left**: Task 4 integration with unchanged Claude behavior. Standard
  `urllib` exposes one socket timeout, so separate 10-second connect versus 900-second read
  behavior remains an explicit live-smoke/deployment gate, not a measured capability.
- **Cost / effort**: no network, Lambda, model, or live endpoint calls. Fresh controller
  verification: 32 focused tests and 485 full miner tests passed; `git diff --check` clean.

### codex agent 2 - 2026-08-20 (Qwen pipeline Task 2 checkpoint)

- **Model / surface**: `GPT-5 Codex` via Codex desktop, orchestrating GPT-5.6 Luna
  extra-high implementation and Gemini 3.6 Flash max review.
- **Scope**: Build the deterministic, append-only evidence store used to compare Qwen
  deployment recipes without rewriting run history or losing failed attempts.
- **Inputs read**: the approved Qwen design §§8-11 and 14; Task 2 plan/brief; Task 1
  canonical serialization primitives; current miner output conventions and controlling log.
- **Artifacts produced**: `miner/experiment.py`, `miner/tests/test_experiment.py`, and
  `docs/miner/qwen-inference-records.md` in commit `626ed41`.
- **Decisions made**:
  - Restrict experiment IDs to the exact precommitted regex and additionally reject path
    separators, traversal, reserved Windows device names, and symlink escapes.
  - Give every process invocation a new UUID4 `run_id` while retaining the stable
    experiment ID; derive paired-arm request seeds from the exact frozen SHA-256 algorithm.
  - Create `run.json` exclusively once, validate an entire attempt batch before appending
    any JSONL row, flush before returning, preserve explicit null metrics, and reject bools
    masquerading as integer counters.
  - Store exact raw UTF-8 bytes by SHA-256 with exclusive creation, byte-for-byte duplicate
    verification, collision failure, and controller-only writes.
  - Gemini found no Critical or Important issue and returned `CLEAN`. Its sole optional note
    concerns a fallback display path used only when tests inject an output root outside the
    repository; production passes the explicit repository-relative ignored directory.
- **Conclusions overturned**: none.
- **Open questions left**: Task 3 streaming transport/attempt normalization; later provider
  integration, real server telemetry availability, and measured concurrency.
- **Cost / effort**: no Lambda, network, or model calls. Fresh controller verification:
  44 focused tests and 453 full miner tests passed; `git diff --check` clean.

### codex agent 2 - 2026-08-20 (Qwen pipeline Task 1 checkpoint)

- **Model / surface**: `GPT-5 Codex` via Codex desktop, orchestrating GPT-5.6 Luna
  extra-high implementation and Gemini 3.6 Flash max review.
- **Scope**: Implement and independently review the provider-neutral inference contract,
  canonical structured-output schemas, and frozen pinned Qwen recipes in Task 1 of the
  founder-approved Qwen inference plan.
- **Inputs read**: the approved Qwen design and implementation plan; Task 1 brief and SDD
  evidence ledger; existing `miner/llm.py`, `miner/validate_response.py`, and their tests.
- **Artifacts produced**: `miner/inference.py`;
  `miner/recipes/qwen3.8-27b-bf16-{nonthinking,thinking}.json`; additions to
  `miner/llm.py`, `miner/validate_response.py`, and their tests. Implementation commits:
  `aaa1234` and review-fix commit `81f8248`.
- **Decisions made**:
  - Keep the provider result/provenance contract additive so the legacy Claude constructor,
    flags, trace parsing, timeout behavior, and script-style imports remain compatible.
  - Freeze the Qwen repository revision, BF16 precision, vLLM version, endpoint environment
    variable, Lambda price, retries/timeouts, and both approved thinking-mode samplers in
    strict recipes with no silent defaults.
  - Fail closed on unknown schema families, malformed or duplicate-key recipes, non-finite
    values, and non-string canonical JSON mapping keys; return isolated schema copies and
    deeply frozen loaded recipe sections.
  - Gemini's first review returned two Critical and three Important findings. Luna reproduced
    all five with failing tests before fixing them. Gemini's scoped re-review marked every
    finding resolved with verdict `CLEAN`.
- **Conclusions overturned**: the initial `aaa1234` self-review said duplicate recipe keys
  were a minor caveat with no known functional failure. Independent review correctly treated
  this as a fail-closed contract violation; `81f8248` now rejects duplicates at every nesting
  level and preserves the correction as a regression test.
- **Open questions left**: Task 2 append-only experiment evidence store; later live GH200
  compatibility, tokenizer/context preflight, Qwen quality, and measured concurrency.
- **Cost / effort**: no Lambda, network, or live model calls. Fresh controller verification:
  46 targeted tests and 409 full miner tests passed; `git diff --check` clean.

### codex agent 2 - 2026-08-19 (Qwen inference implementation plan)

- **Model / surface**: `GPT-5 Codex` via Codex desktop; founder-assigned identity
  `codex agent 2`.
- **Scope**: Convert the founder-approved Qwen inference design into a tests-first,
  subagent-driven implementation, Lambda deployment, calibration, and review plan.
- **Inputs read**: the approved Qwen design; this log and controlling handoff/methodology;
  current `miner/generate.py`, `miner/llm.py`, `miner/prompts.py`,
  `miner/validate_response.py`, generation/patch-run/report tests and routing; the 30-capsule
  pilot and existing frozen specification outputs; official Qwen3.8 model metadata/model
  card, vLLM Qwen3.8 recipe, structured-output, per-request-metrics, reasoning, and ARM64
  GH200 installation documentation.
- **Artifacts produced**:
  `docs/superpowers/plans/2026-08-19-qwen-inference-pipeline.md`; approval/output-isolation
  clarifications in
  `docs/superpowers/specs/2026-08-19-qwen-inference-pipeline-design.md`.
- **Decisions made**:
  - Use a lean standard-library OpenAI-compatible streaming client; do not add an SDK only
    for this endpoint.
  - Pin `Qwen/Qwen3.8-27B` at
    `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0` and vLLM `v0.27.1` at
    `6e448d0ea9bf3d88d898b65449ca6dc2aec170ac` for the initial GH200 recipe.
  - Use a 131,072-token server window provisionally, but make the real tokenizer's longest
    pilot input plus the precommitted 65,536 output allowance a hard pre-pilot gate. The
    largest current visible prompt is 139,686 characters; characters are not treated as
    tokens.
  - Isolate every recipe under `miner/out/inference/<experiment_id>` so mode arms cannot
    overwrite one another. Preserve all legacy paths when no experiment ID is present.
  - Freeze the same existing pilot behavioural specifications for both alternate arms;
    evaluate each Qwen arm's own specification quality separately.
  - Keep BF16 without MTP as the first baseline. FP8, MTP, SGLang, and prompt changes are
    conditional new recipes, not silent tuning dimensions.
  - Split work into ten tests-first tasks, each implemented by Luna, reviewed by Gemini,
    integrated/logged by Codex Agent 2, with pre-registration before paid pilot calls and a
    founder-only git integration decision at the end.
  - The first Gemini plan-review task returned findings about nonexistent files and was
    rejected as fabricated after checking its worktree at the correct commit. A fresh
    filesystem-verified Gemini 3.6 Flash max review checked commit `0bcb483` and approved the
    plan with three minor observations. The semantic-family-to-`mutant` schema mapping and
    exact vLLM CLI preflight were made explicit. Its suggested silent CUDA 12.x fallback was
    rejected: current official GH200 build guidance uses the pinned CUDA 13.0 ARM64 builder,
    so compatibility is a hard preflight gate and any fallback is a new reviewed recipe.
- **Conclusions overturned**: none. A missing detail in the approved design was closed:
  per-recipe artifact paths must be isolated or the paired arms would reuse current patch
  filenames. This is an implementation-safety clarification, not a changed quality rule.
- **Open questions left**: plan execution approval; actual ARM64 vLLM build compatibility;
  exact longest-payload token count and GH200 memory headroom; measured Qwen family quality
  and stable concurrency.
- **Cost / effort**: planning and read-only research only; no remote mutation and no Qwen
  generation calls. Baseline remains 393 passing miner tests.

### codex agent 2 - 2026-08-19 (Qwen inference pipeline design)

- **Model / surface**: `GPT-5 Codex` via Codex desktop. Founder-assigned identity:
  `codex agent 2`.
- **Scope**: Design the best deployable open-weight generation pipeline for BenchMe on the
  founder's Lambda GH200, beginning with `Qwen/Qwen3.8-27B`, while preserving the existing
  prompt, context, validation, and information-policy contracts.
- **Inputs read**: this log including Contested / Superseded; `docs/CLAUDE_AGENT_2_HANDOFF.md`;
  `docs/ORCHESTRATION_METHODOLOGY.md`; `miner/prompts.py`, `miner/validate_response.py`,
  `miner/llm.py`, `miner/generate.py`; the mutant-generation design; current pilot,
  held-out, and census generation manifests; official Qwen, vLLM, XGrammar, NVIDIA, and
  Lambda documentation used during the design discussion.
- **Artifacts produced**:
  `docs/superpowers/specs/2026-08-19-qwen-inference-pipeline-design.md` on branch
  `codex/qwen-inference-pipeline`.
- **Decisions made**:
  - The optimization target is the complete deployable recipe, not a bare-model ranking.
  - Existing prompt strings and context boundaries remain the baseline; Qwen adaptation
    belongs in the provider/serving envelope.
  - Qwen uses JSON-Schema-constrained output while the existing validator and all
    downstream content gates remain authoritative.
  - BenchMe remains local; Lambda exposes a loopback-only model server reached through an
    SSH tunnel. The repository is not copied to Lambda and the model receives no tools.
  - Observability is lean but mandatory: one run record, one append-only row per attempt,
    existing manifests linked by request id, and a small summary report.
  - Calibration uses only the approved 30-capsule pilot: BF16 thinking versus non-thinking,
    then a concurrency ramp for the winner. FP8 and SGLang are conditional follow-ups.
  - Founder-directed delegation for this work is GPT-5.6 Luna extra-high for scoped
    implementation and Gemini 3.6 Flash at max reasoning for independent review, with
    Codex Agent 2 orchestrating and verifying.
  - Independent spec review ran on configured backend
    `google-antigravity/gemini-3.6-flash` with `reasoning=max` and returned REQUEST CHANGES:
    model/request provenance was not wired into existing manifests; truncation ownership
    crossed the transport/validator boundary; concurrency dispatch was unspecified;
    resumed-run identity was ambiguous; and sampling was not precommitted. All five were
    resolved in the written spec. A clean reviewer follow-up could not be created because
    the Codex app rejected both project identifiers it exposed; no APPROVE verdict is
    claimed. Founder review remains the controlling written-spec gate.
- **Conclusions overturned**: none. The design distinguishes structured format compliance
  from downstream code quality and does not reinterpret prior Claude results.
- **Open questions left**: founder review of the written spec; implementation-plan approval;
  live vLLM compatibility and reasoning/structured-output behaviour for the immutable
  Qwen3.8 revision; measured BF16 concurrency on the GH200.
- **Cost / effort**: design and documentation only; no Qwen generation calls. Lambda billing
  was not measured in this phase.

### codex agent 1 - 2026-08-19 (Stage 2: held-out predictor result)

- **Model / surface**: `claude-opus-5` via Codex (OpenCodex), delegating to Gemini 3.6
  Flash and DeepSeek V4 Flash Codex tasks.
- **Scope**: Grade the held-out predictor experiment and deliver a verdict on whether the
  frozen rule generalises.
- **Artifacts**: `docs/miner/2026-08-19-holdout-results.md`. Grading results in
  `miner/out/patchruns-2026-08-19-holdout-capsules.jsonl` (544 distinct patches, 50
  capsules). Commits `c4921cc`, `19a9db6`, `325af99`, `f6584e0`.
- **THE RESULT: the frozen predictor rule did NOT generalise.**
  Capsule level (PRIMARY): weak 11/18 = 61.1% vs strong 14/24 = 58.3%, **Fisher p =
  1.0000**. Patch level (secondary, exploratory): weak 12.6% vs strong 17.7%,
  cluster-permutation p = 0.378 — **direction reversed**. Fitted pilot values were 69.2% /
  31.2%.
  P1 holds vacuously (2.8-point gap), P2 MISS, P3 MISS, P4 MISS on both counts, P5 SPLIT.
- **Decisions made**:
  - **P5 is the diagnostic finding.** The weak band reproduced (61.1% vs fitted 69.2%, 8.1
    points) while the strong band nearly doubled (58.3% vs fitted 31.2%, 27.1 points). The
    rule did not weaken uniformly — **it never had a strong band.** The pilot's 31.2% rested
    on 5 admitting capsules out of 16, and five events is enough to manufacture a contrast
    by chance when the population rate is near 60%.
  - **What replicated matters more than what failed.** Family survival across two
    independent samples: operator 3.9% -> 10.3%, semantic 35.9% -> 31.0%, alternate 85.7%
    -> 84.6%. Generator rejection 15.2% -> 14.2%. The family ORDERING and the alternate
    rate are strikingly stable. The apparatus measures family-level behaviour reliably and
    capsule-level behaviour not at all.
  - **The 8 excluded capsules are diagnosed.** 7 have zero operator mutants because
    `mutate_operator` returns `NO_SITES` — the added lines contain no mutable AST
    construct (verified individually; `8364920acb27` adds zero lines at all). That is a
    property of the COMMIT, not a defect, and not `invalid` or `apparatus`.
    `372d4e2f51f3` is the only real gap: 32 operator patches but 13 semantic records
    producing none.
  - **Labelling recommendation: do not use the predictor at all.** Even at the fitted rates
    it would have missed ~47% of admitting capsules on the full corpus; at the measured
    rate it sorts nothing. Run every capsule, label by measured outcome, and report the
    ~14% thin-panel class as a named exclusion.
  - **The 834-vs-544 discrepancy is reconciled**: 834 manifest RECORDS, 544 distinct
    `patch_path` values, because regeneration after session limits reused filenames. All
    274 duplicated paths carry identical sha256 and every on-disk file matches its latest
    record, so nothing was lost. Fifth record-versus-entity confusion on this project.
- **Conclusions overturned**: the fitted predictor rule — see Contested row.
- **Open questions left**: the operator rate moving 3.9% -> 10.3% is the one family figure
  that did not hold tightly and needs attention in the census. The three escalated
  decisions from the grading goal remain open.
- **Cost / effort**: \$40.22 generation, 544 patches graded. 380 tests green.

### codex agent 1 - 2026-08-18 (fifth session: closing the audit)

- **Model / surface**: `claude-opus-5` via Codex (OpenCodex).
- **Scope**: Finish the reading of the alternate survivors, resolve the >=90% conformance
  clause, and reconcile the results document with its own later evidence.
- **Artifacts**: Finding 7 and the Finding 4 addendum in
  `docs/miner/2026-08-18-oracle-strength-results.md`. Commits `58aaff6`, `c24126a`.
  Suite 305 green.
- **Decisions made**:
  - **All 12 alternate survivors are now read.** 6 reproduce the real fix exactly (confirmed
    by AST equality as well as byte equality, so it is not a whitespace artefact); the
    other 6 are equivalent solutions written differently -- one of them additionally adds a
    docstring documenting the new opt-in contract. **Zero are evidence of a weak oracle.**
  - **Finding 3 marked SUPERSEDED, not rewritten.** Its reasoning was right and it named
    the reading as the next step; the reading answered it. Keeping the superseded text
    preserves that the claim was falsifiable and was falsified.
  - **The >=90% conformance bar is resolved arithmetically.** Under the definition
    `validate_response.py` itself states -- format compliance, five enumerated failure
    kinds -- it is **113 of 113 = 100%**. Under the yield reading it is 72.6% and
    **arithmetically unreachable**: even if all 34 never-ran generations were regenerated
    AND every one produced a patch, yield reaches only **78.9%**, because the 31 downstream
    rejections stay in the denominator. Reaching 90% would need **197 additional flawless
    calls**, roughly tripling the pilot's LLM volume.
  - **And regeneration is blocked regardless**: all 17 capsules affected by the 43
    apparatus generations are already graded, so adding patches would change a denominator
    after the result is known -- the goal's own stop condition.
  - Escalated rather than decided. Choosing the flattering definition after seeing the
    result is the failure mode this project exists to avoid.
- **Conclusions overturned**: Finding 3's framing (superseded, see above).
- **Open questions left**: three, all for the founder -- (1) which reading of requirement
  (a) governs; (2) whether an uncollectable oracle is `killed` or stays `error`; (3)
  whether to regenerate the 34 now the argv bug is fixed, accepting that it trips the stop
  condition and still cannot reach 90%.
- **Final state**: 336/336 patches graded; killed 213, killed:regression 49, survived 44,
  unstable 0; error 25 and apparatus 5 excluded from every denominator; controls 60/60;
  **16 of 30 capsules admitted at least one execution-adjudicated divergent patch under
  panel v1**; single-test oracles 2.3x weaker (14.1% vs 6.1%) -- **RETRACTED 2026-08-19,
  p=0.298 once patch clustering is respected; see Contested table**; 305 tests green from a 263
  baseline.

### codex agent 1 - 2026-08-18 (fourth session: apparatus root cause, survivor reading)

- **Model / surface**: `claude-opus-5` via Codex (OpenCodex), delegating to DeepSeek V4
  Flash. Orchestrator measured, diagnosed and wrote the findings.
- **Scope**: Close the remaining half of requirement (a) -- diagnose the 43 apparatus
  generations -- and read the 32 divergent survivors.
- **Artifacts**: Findings 5 and 6 in `docs/miner/2026-08-18-oracle-strength-results.md`;
  `miner/llm.py` stdin fix. Commits `2370e57`, `d03c31b`. Suite 303 -> 305.
- **Decisions made**:
  - **The 34 "never ran" generations had ONE cause and it was ours.** `llm.call()` passed
    the prompt as a command-line ARGUMENT; Windows caps a command line at ~32,767 chars.
    Proven by experiment: 32,000 chars rc=0, 33,000 chars
    `FileNotFoundError [WinError 206]`. The corpus signature matches exactly -- every
    alternate that RAN had `context_chars <= 31,174`, every one that FAILED had
    `>= 48,777`, no overlap, both calls failing in the same second with elapsed=0 cost=0.
    Fixed by moving the prompt to **stdin as utf-8 bytes** with `text=False`. Verified
    live: 60,094 and 120,094-char prompts now succeed with real cost; the largest
    never-ran prompt was 134,218.
  - **The deeper defect was invisibility, not the limit.** A bare `except Exception`
    swallowed WinError 206 into anonymous apparatus 34 times. `call()` now records the
    exception type and message. An apparatus with no reason is a dead end.
  - **All 32 divergent survivors are genuinely divergent, verified by AST equality** --
    0 are formatting artefacts. Worth checking: `ast.unparse` strips comments and reflows
    statements, so a one-token operator mutation can present as a 165-line diff.
  - **Single-test oracles are 2.3x weaker, measured** -- **RETRACTED 2026-08-19**: the
    patch-level test ignored that 292 patches sit inside only 29 capsules. Cluster-corrected
    p = 0.298, not significant. Fix SIZE survives instead. See the Contested table.
    Original text: 25/177 = 14.1% divergent survival
    vs 7/115 = 6.1% for multi-test. 14 of 29 capsules admitted a divergent survivor and 10
    of those are single-test. The corpus's central risk is now quantified, not assumed --
    63% of the 402 capsules have exactly one oracle test.
  - **Worked example, `1c698d7a6e31`**: 8 divergent survivors on ONE oracle test. The fix
    flips an opt-out env var to opt-in; `semantic-02` adopts the new logic but keeps the
    OLD variable name so validation silently never runs, and `operator-01` replaces the
    guard with `if False:` so it can never run at all. Both accepted. One test checking one
    error message cannot tell "correctly opt-in" from "off forever".
- **Conclusions overturned**: the 34 never-ran generations were previously attributed to
  interrupted foreground runs. That was wrong -- see Contested row.
- **Open questions left**: the two escalations stand (uncollectable-oracle verdict
  semantics; regeneration into already-graded capsules). 3 alternates remain unreviewed.
- **Cost / effort**: ~$1.40 in verification probes. No regeneration.

### codex agent 1 - 2026-08-18 (third session: conformance semantics, survivor reading)

- **Model / surface**: `claude-opus-5` via Codex (OpenCodex). Orchestrator measured and
  diagnosed; DeepSeek V4 Flash task attempted the write-ups but stalled on shell quoting,
  so the orchestrator wrote the genreport fix, its tests, and Finding 4 directly.
- **Scope**: Close requirement (a) of the grading goal -- conformance -- and finish reading
  the alternate survivors.
- **Artifacts**: `miner/tests/test_genreport.py` (new), `miner/genreport.py`,
  Finding 4 + revised G4 diagnosis in `docs/miner/2026-08-18-oracle-strength-results.md`.
  Commits `77b6aaf`, `de762b7`. Suite 297 -> 303.
- **Decisions made**:
  - **"Conformance" was measuring a YIELD RATE.** `genreport` counted a call
    non-conformant if it failed ANY downstream gate. Measured against
    `validate_response`'s own vocabulary -- which is where this project DEFINES
    conformance -- **113 of 113 calls that ran are format-conformant, 100%**. Not one
    response failed to parse or to match its schema. All 31 rejections are downstream
    content gates on already-conforming responses. Now reports three rates, each with its
    denominator named: format conformance 113/113 = 100%, patch yield 82/113 = 73%,
    generator-attributable rejection 15/113 = 13%. The 73% is kept and printed alongside,
    not renamed into something flattering.
  - **The 12 alternate survivors are read, mechanically.** Applying each of the 336
    candidate patches to the parent and comparing the resulting file to the actual fixed
    file: **6 of 12 alternate survivors reproduce the real fix byte-for-byte**, while
    **0 of 23 semantic and 0 of 9 operator survivors** do. The control is what makes it
    trustworthy. The alternate generator never sees the fix. An oracle MUST accept the real
    fix, so those 6 are not oracle weakness. 3 more were inspected and are equivalent; 3
    are UNREVIEWED and reported as such.
  - **This revises Finding 3, not the run.** 85.7% alternate survival is what a behavioural
    oracle SHOULD produce. The real oracle-strength question is the **32 divergent
    survivors** (23 semantic + 9 operator), none of which reproduces the fix.
  - **G4's diagnosis is settled** by its own premise: the prediction offered "either our
    oracles are unusually behavioural or the alternates paraphrase", and the evidence
    supports the first. The SCORE stays MISS -- 0 of 14 killed by their own oracle, and
    `killed:regression` is never pooled with `killed`.
  - **A methodological trap, recorded because it nearly became a result.** The first pass
    compared changed lines as a SET and reported 8 of 12, producing three impossible
    records: semantic patches "identical to gold" that the oracle had KILLED. Capsule
    `061e62ca0900`'s gold fixes `'numeric'` -> `'number'` at TWO call sites; its mutant
    fixes ONE. As sets they are equal; as patches they are not. The contradiction was the
    finding, and the count was corrected 8 -> 6 downward.
- **Conclusions overturned**: see Contested rows -- the "72.6% conformance" figure and
  Finding 3's framing of 85.7% as the most alarming number in the run.
- **Open questions left**: the two escalations from the previous session both stand
  (uncollectable-oracle verdict semantics; regenerating into already-graded capsules --
  now ALL 17 affected capsules are graded, so the goal's own STOP condition applies). Plus:
  the 32 divergent survivors have not been read, and 3 alternates remain unreviewed.
- **Cost / effort**: no LLM generation spend this session.

### codex agent 1 - 2026-08-18 (second session: grading run)

- **Model / surface**: `claude-opus-5` via Codex (OpenCodex), orchestrating Gemini 3.6 Flash
  and DeepSeek V4 Flash Codex tasks. Orchestrator planned, measured, diagnosed, reviewed.
- **Scope**: Grade all 336 generated patches through the oracle and reach a defensible
  first oracle-strength result.
- **Artifacts produced**: `docs/miner/2026-08-18-oracle-strength-results.md`,
  `docs/miner/2026-08-18-invalid-diagnosis.md`. Commits `c1d8ba3`, `f8bbcc9`, `46a940a`,
  `b3f7d85`. Suite 263 -> 297, no assertion weakened.
- **THE RESULT**: **16 of 30 capsules admitted at least one execution-adjudicated
  divergent patch under panel v1.** Controls 60/60 matched, 0 conflicts.

  | family | attempted | killed | killed:reg | survived | apparatus | error | survival |
  |---|---|---|---|---|---|---|---|
  | operator | 254 | 185 | 34 | 9 | 1 | 25 | 9/228 = 3.9% |
  | semantic | 68 | 28 | 13 | 23 | 4 | 0 | 23/64 = 35.9% |
  | alternate | 14 | 0 | 2 | 12 | 0 | 0 | 12/14 = 85.7% |

  Predictions: G1 HOLD-with-caveat, G2 HOLD, G3 MISS, G4 MISS, G5 MISS, G6 HOLD, G7 HOLD.
- **Decisions made**:
  - **G1 holds only when the suite is counted.** Operator mutants die at 219/228 = 96.1%
    pooled but 185/228 = 81.1% on their OWN ORACLE -- below the predicted 90%. The suite
    does 14.9% of the work. This is exactly why the council forbade pooling
    `killed:regression` with `killed`: pooled, the oracle looks stronger than it is.
  - **G4 misses and it is the most important miss.** ZERO of 14 alternates were killed by
    their own oracle; 12 survived. The alternate generator never sees the real fix. 85.7%
    is the highest survival in the run and is UNINTERPRETABLE by execution alone -- a
    survivor is either a genuinely correct independent solution or a weak oracle, and no
    amount of running separates them. Those 12 must be read by hand.
  - **Four more defects of ours found and fixed**, all of which produced numbers rather
    than errors: (1) `llm.py` carried a SECOND copy of the fence-splitting bug, upstream of
    everything, deciding `failure` on every call; (2) `generate.py` collapsed every not-ok
    into `apparatus`, booking the MODEL's failure as OURS -- the mirror image of the
    mistake this project guards against; (3) `enclosing_regions` computed file length as
    `count('\n')+1`, over-counting by one on all 46 of 46 parent code files; (4)
    `patchreport` counted control RECORDS not planned runs, reporting 70/74 where the truth
    is 60/60 -- the 4 apparent failures were stale attempts from a container-lost incident.
  - **All 16 `splice_error` generations were OURS, not the model's.** Every one parses.
    4 were the off-by-one; 12 demanded a region for a non-python file we never showed the
    model. The remaining 15 invalids (9 syntax_error, 6 drift_guard) are genuinely the
    generator's, which is a legitimate result.
  - Conformance is **82 of 113 calls that ran = 72.6%**, denominator named. It did NOT
    reach the 90% target: recovering 11 generations moved numerator AND denominator
    together (102 -> 113 calls). Reaching 90% would require regenerating, which is blocked
    on an escalation below.
- **Conclusions overturned**: see Contested rows. The handoff's prose-before-fence
  diagnosis was wrong; `genreport`'s implied 336 usable patches was wrong at the time.
- **Open questions left, BOTH ESCALATED, neither decided**:
  1. **Uncollectable oracle**: 25 `error` records, all pytest exit 4 "found no collectors",
     in 3 capsules. Verified mechanism -- the mutation lands in import-time machinery, the
     module fails to import, the oracle can never be collected; killed patches on the same
     capsules mutate runtime-only modules. Should this count as `killed` or stay `error`?
     Reclassifying raises the oracle-alone rate 81.1% -> 83.0%. It moves the number in the
     flattering direction, which is why it must not be decided casually.
  2. **Regeneration vs. graded capsules**: 34 generations never ran (session limit, now
     lifted). But 12 of the 17 affected capsules are ALREADY GRADED. Regenerating would add
     patches to capsules whose results exist -- changing a denominator after seeing the
     result. The goal's own stop condition names this case.
- **Cost / effort**: no new generation spend; generation total stands at $14.22. Grading
  run ~3.5h wall, 336 patches, one container per quarter.

### codex agent 1 - 2026-08-18

- **Model / surface**: `claude-opus-5` via Codex (OpenCodex), orchestrating Gemini 3.6 Flash
  (Antigravity) and DeepSeek V4 Flash (CommandCode) Codex tasks. The orchestrator planned,
  measured, diagnosed and reviewed; delegated workers wrote the implementation code.
- **Scope**: Repair the mis-labelled generations from the mutant/alternate pass, build the
  path that grades the 336 generated patches through the oracle, and start the first
  oracle-strength run.
- **Inputs read**: `miner/validate_response.py`, `miner/generate.py`, `miner/patchrun.py`,
  `miner/out/patches/manifest.jsonl` (410 records), `miner/out/patchruns.jsonl`,
  `docs/superpowers/specs/2026-08-15-patch-runner-design.md`, `docs/council/ROUND_04_SYNTHESIS.md`.
- **Artifacts produced**: `miner/recover.py`, `miner/redo_operator.py`, `miner/patchreport.py`,
  `patchrun.py --candidates` mode, tests in `miner/tests/`. Commits `8d2c9a1`, `5657b87`.
  Test suite 263 -> 283, no assertion weakened.
- **Decisions made**:
  - Four defects found, each by MEASURING before designing. Every one would have produced
    numbers rather than errors, which is the dangerous kind.
  - **strip_fence split on the fence delimiter.** The JSON payload itself carries triple
    backticks: `full_file` holds whole source files, `region` holds rendered code. Splitting
    on the delimiter cut the JSON in half. Measured: a 17,233-char response truncated to
    4,571; a 23,399-char one to 1,507. Replaced with brace-balanced, quote-aware
    `raw_decode`. 11 of 11 stored failures recovered with **zero new LLM calls**.
  - **Conformance moved 71% -> 73%, not to 90%,** and that is the honest result. The
    recovered calls enter the DENOMINATOR as well as the numerator (102 -> 113 calls that
    ran, 72 -> 82 conforming). A repair that only moved the numerator would have been a
    reporting artefact. Denominator named on every rate.
  - **The remaining 43 apparatus are genuine**: 9 session-limit (`cost=0`), 34 never ran.
    They stay apparatus. Never promote an unparseable value to a qualifying outcome.
  - **Resume was keyed on (sha, provenance), which is not unique.** 70 pairs repeat because
    one mutation operator fires at several AST sites; capsule `0ca1cf2649fc` has six patches
    under one provenance string. That key would have silently skipped **130 of 336 patches,
    39% of the experiment**, on any resumed run - and a multi-hour run is always resumed.
    Re-keyed on `patch_path` (unique 336/336), verified by replay.
  - **The container workdir was built from the provenance sentence.** `run_one` used
    `provenance.replace(':','-')`; for controls that yields `control-null` and had always
    worked, but candidate provenance IS the generation angle - an English sentence with
    spaces - so the workdir word-split in the container shell. Measured on 2025Q4: 4 of 4
    apparatus, `cat: the: No such file or directory`. Latent since the runner was written,
    invisible until candidates first ran.
  - **Operator patches were diffed against the child, not the parent.** All 254 graded
    `invalid`. Replay of `operator-01`: 650 context lines, **1 mismatch vs parent, 0 vs
    child** - and the one mismatching line is the commit's real fix
    (`','.join` -> `', '.join`). The mutant SOURCE is still built from the child (that is the
    design: take the real fix and break it subtly); only the diff BASE changed. The runner
    was NOT weakened, no `--3way`, no fuzzy apply: the patches were wrong, not the runner.
    `redo_operator.py` regenerated all 254 mechanically, no LLM call; 254/254 reproduce the
    stored mutant byte-for-byte and 254/254 verify against the parent.
  - **Every verdict produced by our own defect was deleted and re-run, never adjusted.**
    7 operator `invalid` and 4 semantic `apparatus` were removed and re-graded. A failure of
    the apparatus must never stand as a verdict about a capsule.
- **Conclusions overturned**: The inherited handoff diagnosed the extraction failure as
  "the model wrote prose before the JSON fence". That is wrong - see Contested table. Only
  2 of 11 had a prose prefix; all 11 had fences inside the payload. Acting on the prose
  theory recovered 0 of 20, which is what prompted measuring instead of theorising again.
- **Open questions left**: the full 336-patch run is in flight (~15 graded at handoff, first
  real verdicts: `killed`, `killed:regression`, `survived`). G1-G7 in
  `docs/superpowers/specs/2026-08-17-mutant-generation-design.md` are unscored. The 34
  never-ran generations still need re-running now the session limit has lifted.
- **Cost / effort**: no new LLM generation spend; generation total stands at $14.22.
  Delegation on Gemini 3.6 Flash and DeepSeek V4 Flash. Gemini returned a provider 400
  (`thought_signature`) mid-session; DeepSeek covered.

### codex agent 1 - 2026-08-14
- **Model / surface**: `claude-opus-5` via Codex (OpenCodex), orchestrating DeepSeek V4 Flash and
  Muse Spark 1.2 subagents. Orchestrator planned and reviewed; it wrote no implementation code.
- **Scope**: Fix `import_block_kind`, which labelled 29 of 30 `rejected:base_import_blocked`
  cases `other`, then re-derive the 30 sublabels - the denominator for deciding whether the
  near-miss probe (adjudication spec section 5.4) is worth building.
- **Inputs read**: `AGENTS_LOG.md`, `CLAUDE_AGENT_2_HANDOFF.md`, `ROUND_02_SYNTHESIS.md`,
  `miner/adjudicate.py`, `01_task_mining_facts.md`, `2025Q3-rerun.md`, the adjudication spec,
  `outcomes.py`, `reporter_plugin.py`, `runner.py`, and pytest's own `_pytest/python.py` source.
- **Artifacts produced**:
  - `docs/superpowers/specs/2026-08-14-import-block-kind-design.md` - design, predictions committed before any run
  - `docs/superpowers/plans/2026-08-14-import-block-kind.md` - 5-task plan
  - `docs/miner/2026-08-14-sublabel-rederivation.md` - results and what they overturned
  - `docs/ORCHESTRATION_METHODOLOGY.md` - how development is run here (founder-set, verified live)
  - `miner/rederive_sublabels.py` + `miner/out/rederived.jsonl` (30 records)
- **Measured result**: `other` 29 of 30 -> **0 of 30**. `missing_symbol` 1 of 30 -> **27 of 30**;
  `missing_module` **2 of 30**; `exception:PydanticSchemaGenerationError` **1 of 30**; `unparsed`
  0 of 30. Zero apparatus, zero errors. Tests 164 -> 182, none weakened.
- **Predictions**: 8 of 8 held, including the known-answer control `8e98bc0a6637`. Caveat recorded:
  the predictions were written after the pytest-shape measurement, so three of the eight were close
  to mechanical.
- **The near-miss probe now has a denominator**: **27 of 30** base_import_blocked candidates are
  `missing_symbol`, the class where the stub probe is mechanical. Also **27 of 691** enumerated and
  **27 of 506** adjudicated - a successful probe would grow a 402-capsule corpus by ~6.7%. The value
  is not the count; it is that this would be the **first oracle-strength control the project has run**.
- **Conclusions overturned**: 3 rows added to the Contested table.
- **The finding that matters most**: the defect was not one wrong branch. pytest emits **three**
  message shapes and the plan anticipated one; `ModuleNotFoundError` was mislabelled by construction
  because the wrapper's first line always says `ImportError`; and the stored form was *doubly*
  unparseable - the old parser returns `py` on it 27 times out of 27. Measuring first, on ten
  synthetic failure shapes, surfaced all three. Measuring second is what caused the defect.
- **Open questions left**:
  - **`missing_module` (2 of 30) may be misfiled as a verdict about the commit.** An absent module
    is more often an environment fact, which would make these `not_minable:*` rather than
    `rejected:*`. Out of scope here because it changes a verdict; now visible because the label exists.
  - **`warning_as_error` has zero members across all 30.** The adjudication spec named it as one of
    two verified shapes. Unpopulated in this class, not disproven - `aa7705f7` validated instead.
  - **The probe itself is still unbuilt**, and remains the highest-value work in the project.
  - A subagent reported a test count of 185 that did not reproduce; the orchestrator measured 182.
    Delegated numbers are evidence to check, not results to accept.
- **Cost / effort**: one session; 6 subagents (2 stalled or provider-errored and were reassigned);
  9 quarter images built.

---

### claude-code agent 2 — 2026-08-14 (review + handoff)
- **Model / surface**: `claude-opus-5` via Claude Code
- **Scope**: Review the team's execution of the adjudication plan and the v2-era
  sweep as lead researcher; write a handoff for continuation on Codex.
- **Artifacts produced**: `docs/CLAUDE_AGENT_2_HANDOFF.md` — project state plus
  the working methodology, each rule paired with the incident that produced it.
- **Review verdict**: strong execution. **402 validated capsules, all 402
  `anchored=True`.** `_measure` 370→172 lines and 19→5 status assignments; 164
  tests; apparatus 47.6%→8.2%, under the tripwire; 21/21 on predictions
  committed before the run.
- **The team overrode a decision of mine, correctly.** I said table the
  environment work. They found pydantic used `pdm.lock` through 2024Q3, so the
  uv-only builder was falling back to unpinned fresh resolution and stamping it
  as an environment. Their locked-profile abstraction fails closed instead, and
  **240 of 402 capsules (60%) exist because of it**.
- **Defects found**:
  - `import_block_kind` labels 29 of 30 cases `other`. **My defect** — it assumes
    `"ExcName: message"` where pytest emits `"ImportError while importing test
    module '<path>'"`. I skipped the measure-first habit on the one function
    that felt obvious.
  - The team's own prediction caught it (`missing_symbol` predicted, `other`
    actual) and recorded it as a HIT with the miss in a Notes column. The
    mechanism worked; the finding got softened.
  - 44 unresolved `error` records, 27 of them retryable infrastructure.
  - `select_pdm_rerun_queue` sits in `compare_rerun.py` after `if __name__ ==
    "__main__"`, with a bottom-of-file import.
- **The number to be careful with**: 79.4% conversion is against *adjudicated*.
  Against the denominator the published 2.2% uses — all commits in range — it is
  **14.18%**, a 6.4× gap explained by pydantic being selected as the
  highest-yield repo of 18.
- **Open questions left**:
  - **No oracle-strength control has ever run** — no mutation testing, no
    alternate implementation, no near-miss probe. 402 capsules, zero evidence any
    oracle rejects a wrong patch, against a recorded 77% wrong-patch admission
    rate for SWE-bench Verified. Largest risk in the project.
  - 63% single-test oracles; one capsule has 115 fail-to-pass tests. A
    capsule-size policy is needed before the experiment set is chosen.
  - `rejected:unstable` is 0 across 402 and zero partial reproductions. Consistent
    with the screener's measured 0.0 flake rate, so probably genuine — but the
    determinism check has **never fired negatively**. Unproven, not proven.
  - **Statement provenance is still undecided** and blocks stage 3 entirely.
- **Cost / effort**: one review session, no subagents.

---

### claude-code agent 2 — 2026-08-12
- **Model / surface**: `claude-opus-5` via Claude Code, with subagents on `claude-opus-5` and
  `claude-sonnet-5`. Council seats on seven models across five labs (see below).
- **Scope**: Continues the 2026-08-10 entry. Decide how tasks are mined, by multi-model council;
  build miner stages 0–2 against `pydantic`; run it; fix what running it exposed.
- **Inputs read**: the 2026-08-10 entry and its artifacts; `screener/metrics.py`, `screener/tierb.py`;
  `docs/PROJECT_KNOWLEDGE_BASE.md`; published task-mining literature (see `docs/council/01_task_mining_facts.md`
  for the sourced figures). **Not read**: `dev_workbench_research_docs/`, `demo/`.
- **Artifacts produced**:
  - `docs/council/` — two council rounds. Motions, per-model raw responses, chaired syntheses.
    `scripts/ask-model.sh` is the dispatch harness.
  - `docs/superpowers/specs/2026-08-11-miner-stages-0-2-design.md` and two plans
    (`2026-08-11-miner-stages-0-2.md`, `2026-08-11-classifier-redesign.md`)
  - `miner/` — enumeration, repo-quarter images, two-pass validation, funnel report. 90 unit tests.
  - `docs/miner/2025Q3-rerun.md` — the known-answer regression against a hand audit
  - Merged to `main` as PR #2 (42 commits, `5f4c15e`)

**The council.** Seven seats, five labs: Opus 5 (chair), Gemini 3.6 Flash, GPT-5.6 Luna, GPT-5.6 Sol,
DeepSeek V4 Flash, Kimi K3, GLM 5.2, Qwen3.8 Max — all at their highest available reasoning effort.
Round 1 ruled on the oracle contract; round 2 revised round 1 on evidence from running the build.

- **Decisions made**:
  - **Round 1 (oracle contract), unanimous**: mutation survival is a reported diagnostic and never a
    gate; no LLM judge decides solved/unsolved; an implementation-sensitive oracle measures style
    rather than capability.
  - **Round 2, 7–0: failure kind labels a capsule, it does not gate one.** Fail-to-pass against the
    genuine upstream fix already establishes the failure was caused by the missing fix, so the
    exception's name adds nothing about validity. The classifier does taxonomy, not validity.
  - **Gate on execution integrity instead**: pytest's own `<failure>` vs `<error>`. An exception raised
    in the *call* phase admits whatever its name; only collection/setup errors are disqualifying.
  - **Three requirements round 1 did not have**, each volunteered by multiple seats: the fail→pass
    transition must reproduce (pass 2 supplies this free — fresh clone, full-suite selection); one
    collection error must not zero unrelated tests (`--continue-on-collection-errors`); a node-ID
    change is a **rename to reconcile, never automatic regression breakage**.
  - **Read pytest through a plugin, not its terminal output.** `miner/reporter_plugin.py` is installed
    into the quarter container and hooks `pytest_runtest_logreport`. It yields node ids verbatim, the
    execution phase, and untruncated messages — and is immune to whatever the terminal reporter does.
    JUnit XML was measured and rejected for this: it carries no `file` attribute, so a node id has to
    be guessed back out of a dotted `classname`.
  - **Alternate implementations are sampled, stratified by failure label** (6–1; the dissent improved
    the rule — a random sample cannot certify a label it never touches).
  - **Composition is a mandatory report section, not an optional analysis**, and mining halts if
    apparatus exceeds 10% of a batch.
- **Measured result** — same 21 candidates, before and after the redesign: **validated 1 → 7**;
  `rejected:other` 4 → 0; `regression_broken` 3 → 1. `eb2c860a` had read *"34 previously-passing tests
  fail after the code patch"* and now records **34 renamed, 0 broken**. **4 of the 9 oracle tests carry
  labels round 1 would have rejected** — the retired rule's cost, measured rather than argued.
- **Conclusions overturned**: 4 rows added to the Contested table, three of them my own.
- **The finding that matters most**: the 2026-08-10 entry recorded that every layer of the screener
  eliminated good candidates for reasons about the tool rather than the subject. The miner repeated it
  exactly, and the numbers are worse than they look. Of the first batch's ten rejections, **seven were
  our defects**. The final whole-branch review then found three more Criticals of the same shape —
  including a crashed pytest session still writing the "session finished" marker, so a truncated report
  parsed as complete. And **my fix for one of them over-corrected in the opposite direction**: it
  discarded a candidate that had collected 869 tests and passed 773. The apparatus rate *rose* 28.6% →
  47.6% across two re-runs, which is the fix working — four candidates moved out of `rejected:*` once
  our own path filters stopped being booked as verdicts about commits.
- **Open questions left**:
  - **`missing_api = 0` is an artifact, not a measurement.** Both batches read zero, and Kimi and GLM
    both flagged zero-in-21 as consistent with a true rate near 14%. It is worse than weak: feature work
    whose test imports a new symbol at *module top level* dies at **collection**, so it never reaches
    the call-level check at all. Verified on `3a7fe26a`, whose new test imports a class the code patch
    adds. Feature work has been in the corpus throughout, filed under "our tooling broke".
  - **A vanished test is being counted as a failed one.** `f7a9b735` books `regression_broken` on
    *"0 previously-passing tests fail … and 7 vanished"*. Both remaining regression rejections are
    docs-example tests parametrised on **line ranges inside markdown files the commit edits**. The
    reconciliation key (`base_id`) lumps every docs file into one bucket, so two genuine deletions
    poisoned the verdict for seven pure renames.
  - **The pass-2 collection-error predicate is deliberately broad.** Narrowing it to the candidate's own
    target files is follow-up; a blanket rule would retire nearly every candidate under dependency drift.
  - **Two cheap enumeration filters are unbuilt**: 105 of 1,568 candidates are pydantic-**core** commits
    grafted into the pydantic clone; and 2 of 21 change the pinned `pydantic-core` version, so their
    before and after states need different environments by construction.
  - **Repo-quarter profiles survive scrutiny — barely, and by luck.** Only 29% of 2025Q3 candidates have
    a parent pinned to the image's `pydantic-core`, which looked fatal; cross-referencing against outcomes
    disproved it (capsules validated at every pin level). The genuine predictor is narrow: commits that
    *change* the pin. Do not re-derive this from the pin distribution alone.
  - **`CONVERSION_RATE` still unvalidated.** 7/11 adjudicated reads 63.6%, but 10 of 21 candidates could
    not be adjudicated at all. Recalibrate only after the filters above land.
  - **Docs-example tests as oracles.** `aa7705f7`'s oracle is a test that checks a documentation snippet
    executes. It is a real fail→pass, but a thin oracle, and pydantic has hundreds. Decide deliberately
    whether they may carry a capsule or belong only in the regression set.
- **Cost / effort**: one extended session; 7 council responses ×2 rounds; ~1.6 M subagent tokens across
  14 subagents (7 implementers, 7 reviewers)

---

### claude-code agent 2 — 2026-08-10
- **Model / surface**: `claude-opus-5` via Claude Code, with subagents on `claude-opus-5` and `claude-sonnet-5`
- **Scope**: Select, by measurement rather than judgement, the public Python repo BenchMe builds its
  first evaluation corpus against. Build the screener that does it.
- **Inputs read**: `docs/AGENTS_LOG.md`; `research/00`–`11`; `research/claude/` (teardown, methodology
  report, cost model); `research/claude/COWORK_AGENT_1_HANDOFF.md`; `docs/PROJECT_KNOWLEDGE_BASE.md`;
  `docs/DEMO_01_CODEX_ITS_DANGEROUS.md`; `demo/` layout. **Not read**: `dev_workbench_research_docs/`.
- **Artifacts produced**:
  - `docs/superpowers/specs/2026-08-10-repo-screener-design.md` — design, with two recorded retractions
  - `docs/superpowers/plans/2026-08-10-repo-screener.md` — 9-task implementation plan
  - `screener/` — two-tier screener. **`metrics.py` is the harvestable stage-0 rule set**
  - `screener/out/REPORT.md` + `tier_a.jsonl` / `tier_b.jsonl` — gate ledger and measurements, 18 repos
- **Decision — corpus repo is `pydantic`**, 35.13 projected capsules, passing all four Tier B gates
  (6,884 tests, 0 deterministic failures, 1 recorded skip, flake rate 0.0, hardening 2.77 h).
  Runners-up by diversity tag for repos 2 and 3: `urllib3` (io, 15.51), `click` (cli, 8.98).
  All four Tier A survivors ultimately passed Tier B; `starlette` (io, 8.98) is suppressed only because
  `urllib3` holds the `io` slot at higher yield.
- **Decisions made**:
  - First artifact varies the **model-tier** axis (segment 1). At MDE ≈12.5 pp, frontier-vs-frontier
    (~3 pp) and prompt-level (~2 pp) effects are not observable, so only tier-scale effects qualify.
  - **Top-1 corpus now**; a diversity tag is recorded so repos 2–3 need no re-run.
  - **Gate-and-rank on a single key**, `projected_capsules`. No composite score, per `PROJECT_KNOWLEDGE_BASE.md` §12.
  - **Freshness ranks, does not gate** — a fresh-only gate eliminates the entire field.
  - **Three Tier A gates withdrawn on evidence** (G4, G5, G6 — see Contested table). Ids retired, not reused.
  - **Tier A gates only on what Tier B cannot measure**: ecosystem, volume, freshness, determinism.
    Environment feasibility is settled by building, not predicted from filenames.
  - **A recorded skip list is legitimate** and was used once: pydantic's `test_public_internal` exercises
    its own mypy-plugin internals at the mypy version its lockfile pins — tooling hygiene, not library
    behaviour. Configured per-repo in `candidates.yaml` with a reason; a stale skip fails loudly.
- **Conclusions overturned**: see Contested table — 4 entries, two of which are my own retractions.
- **The finding that matters most**: every layer of this tool, on first contact with real repositories,
  eliminated good candidates for reasons that were about the tool rather than the repository — and each
  emitted a confident, specific, checkable-sounding justification. Three Tier A gates withdrawn; a
  transient network drop recorded as `error` nearly discarded the second-highest-yield repo; my own
  pytest invocation (`-v` with `-q`) would have parsed zero tests and fabricated a flake rate; a nodeid
  regex missed 1,604 of 1,977 tests; containers running as root manufactured a permission-test failure;
  `core.autocrlf` injected CRLF that broke string comparisons; bind-mount shadowing produced zero
  collected tests twice. **Gate B4 was unreachable by construction** — its input set could only be
  non-empty when B2 had already eliminated the repo — so the repo it existed to rescue was eliminated
  with a reason pointing elsewhere. I had triaged that as a deferred minor; the final review caught it.
  Caveat, stated because it matters: B4's corrected routing is confirmed synthetically and by replaying
  the stored record from the sweep that exposed it, but **B4 has still never fired on live data** —
  no finalist has since produced a network-dependent failure.
- **Open questions left**:
  - **Cross-sweep instability that k=5 cannot see.** `urllib3`'s Tier B verdict flipped across sweeps:
    2 passed, 1 gated. Stated carefully, because an earlier draft of this entry overstated it — most of
    that instability was **our own B4 defect**, and under the corrected code the gated sweep would also
    have passed. The residual finding is still real and still awkward: a pyopenssl HTTP/2 variant failed
    5-of-5 in one sweep having passed in others, so five runs *within* a sweep cannot detect variance
    that lives *between* sweeps. Consistent in direction with arXiv 2602.07150's "36 runs for +1 pp",
    but this is n=3 sweeps on one repo and should not be cited as more.
  - **The fresh stream is ~4× thinner than estimated**: `projected_fresh` is 0.77 (pydantic) and 0.81
    (click) — under *one* contamination-resistant capsule per repo. Contamination is effectively
    unavoidable for this corpus; report the fresh/stale split beside every downstream result.
  - **2.2% conversion is unvalidated here** and gates G2 on it. `jinja` missed by 26 pairs. Recalibrate
    after the miner's first real run; several eliminated candidates may return.
  - **The corpus cannot speak to application-shaped code.** Both application probes were eliminated
    (`pre-commit` G3, `mkdocs` G1); all survivors are libraries. The spec committed to reporting this.
  - Uniform zero-collection is misclassified as an apparatus error rather than a real `gated:B2`
    (parked: cannot cause false admission, unexercised by the current field).
- **Cost / effort**: one extended session; ~2.0 M subagent tokens across 13 subagents

---

### cowork agent 1 — 2026-08-08
- **Model / surface**: `claude-opus-5` via Cowork (remote sandbox + device bridge)
- **Scope**: (1) Analyse all prior research and simplify what to keep, rethink, discard.
  (2) Explain benchmarking mechanics in depth. (3) Build a real cost model on live API rates.
  (4) Analyse the 2026-07-10 benchmark dossier and complete it with missing state-of-the-art.
  (5) Strategy: validation → MVP → funding path for a solo founder.
- **Inputs read**:
  - `research/` — all 14 numbered docs + `research/claude/agent-eval-ci-teardown.md`
  - `docs/` — `PROJECT_KNOWLEDGE_BASE.md`, `CODING_BENCHMARKS_DEEP_RESEARCH_PROMPT.md`,
    `DEMO_01_CODEX_ITS_DANGEROUS.md`
  - `benchme_coding_benchmarks_research_2026-07-10/` — full dossier (183 KB), exec brief,
    landscape CSV, MVP schemas
  - ~60 external web sources; live API pricing verified 2026-08-04
  - **Not read**: `dev_workbench_research_docs/`, `demo/` source (only its documentation)
- **Artifacts produced**:
  - `research/claude/COWORK_AGENT_1_HANDOFF.md` — full brain dump, **read this**
  - `research/claude/benchmark_methodology_report.html` — methodology analysis + completion
  - `research/claude/cost_model/costmodel.py` — runnable cost model
  - `research/claude/cost_model/results.json` — computed outputs
  - `research/claude/cost_model/benchme_cost_calculator.html` — interactive calculator
  - `research/claude/cost_model/charts.py` + 3 PNG charts
  - `docs/AGENTS_LOG.md` — this file
- **Decisions made**:
  - **Routing is dead.** Cut entirely, not "third party at start". Includes policy artifacts.
  - **Reframe as verification/CI for the agent stack**, not benchmarking. Budget line matters.
  - **Environment reuse, not synthesis** — snapshot the customer's existing CI container.
  - **Oracle hardening (mutation + differential + alternate-solution) is the differentiator.**
  - **Verified wedge over judged wedge** — config regression, not AI-code-review replication.
  - **Target segment reranked**: cost-aware / gateway-instrumented orgs first, harness vendors
    second, regulated on-prem third, enterprise monorepo fourth (was first).
  - **Cost objection dissolved** — prior estimates were ~10–20× too high (ignored prompt caching).
  - **Task mining: automate the evidence, not the decision** — scored funnel + calibrated
    three-band human triage.
  - **Open-core split**: capsule format, miner, validator, triage queue open source; config grid,
    statistics, cross-customer priors, reporting commercial.
- **Conclusions overturned**: see Contested / Superseded table below (6 entries)
- **Open questions left**:
  - Actual prompt-cache hit rate for Codex and Claude Code — measurable from JSONL traces, one
    afternoon of work, replaces the largest assumption in the cost model.
  - Real capsule yield and curation cost on a repo not controlled by the author.
  - Whether mutation survival is a valid ranking signal on BenchMe's own capsules
    (ISSTA 2026 casts doubt in the defect-detection setting).
  - Whether the routing-counterfactual finding reproduces on public repos (~$150 experiment).
- **Cost / effort**: one extended session; ~340 k subagent tokens across 5 research subagents

---

## Contested / superseded

| Earlier claim | Source | Status | Superseded by |
|---|---|---|---|
| The frozen predictor rule (`source_lines_added <= 2 OR test_lines_added <= 10`) identifies capsules with weak oracles: pilot weak 69.2% vs strong 31.2% | fitted on the 30-capsule pilot, pre-registered in `docs/superpowers/specs/2026-08-19-predictor-experiment.md` | **DOES NOT GENERALISE.** Held out on 50 capsules never used in fitting: weak 11/18 = 61.1% vs strong 14/24 = 58.3%, **Fisher p = 1.0000**; patch level 12.6% vs 17.7% with the direction REVERSED, cluster-permutation p = 0.378. P1 holds only vacuously, P2/P3/P4 all miss. The diagnostic detail is P5: the weak band reproduced within 8.1 points while the strong band moved 27.1 — the pilot never had a strong band, its 31.2% rested on 5 admitting capsules out of 16. The rule must not be used to sort, filter or label capsules | codex agent 1, 2026-08-19, `docs/miner/2026-08-19-holdout-results.md` |
| Single-test oracles are 2.3x weaker (14.1% vs 6.1%, p=0.035), "the corpus's central risk quantified" | `docs/miner/2026-08-18-oracle-strength-results.md` Finding 6, 2026-08-18 | **RETRACTED on statistical grounds.** The rate was computed over 292 PATCHES clustered inside only 29 capsules (up to 30 patches from one capsule). Patches from one capsule share its oracle, so they are not independent, and the naive p-value is anti-conservative. A cluster-permutation test preserving patch grouping (10,000 perms, seed 20260818) gives **p = 0.298**; at capsule level, 10/18 = 55.6% vs 4/11 = 36.4%, p = 0.45. **Not significant.** What survives correction is fix SIZE, not oracle count: `source_lines_added <= 2` (p = 0.011) and `test_lines_added <= 10` (p = 0.0002). Those were fitted on the same 30 capsules and remain unvalidated pending the held-out experiment | codex agent 1, 2026-08-19, `docs/superpowers/specs/2026-08-19-predictor-experiment.md` |
| The 34 never-ran generations are shell-timeout artefacts from interrupted foreground runs | `docs/CLAUDE_AGENT_2_HANDOFF.md` and codex agent 1's own earlier session entry, 2026-08-17/18 | **Wrong. One cause, and it is a hard limit, not an interruption.** `llm.call()` passed the prompt as a command-line ARGUMENT and Windows caps a command line at ~32,767 characters. Proven by experiment: 32,000 chars rc=0, 33,000 chars `FileNotFoundError [WinError 206] The filename or extension is too long`. The corpus signature is exact -- every alternate that ran had `context_chars <= 31,174`, every one that failed had `>= 48,777`, no overlap, and both calls for a failing capsule fail in the SAME SECOND with elapsed=0 and cost=0. A bare `except Exception` swallowed the error, which is why it read as an interruption. Fixed via stdin-as-bytes; 120k-char prompts now succeed | codex agent 1, 2026-08-18, commit `2370e57`, Finding 5 |
| LLM conformance is 72.6% (82 of 113 calls that ran) | `miner/genreport.py`, carried since 2026-08-17 | **That is a YIELD rate, not conformance.** It counted a call non-conformant if it failed any downstream gate. Measured against `validate_response`'s own failure vocabulary -- unparseable, missing_key, wrong_type, empty_field, bad_enum, which is where conformance is DEFINED -- **113 of 113 = 100%**: not one response failed to parse or match its schema. All 31 rejections are downstream content gates. Now reported as three separate rates with named denominators: conformance 100%, yield 73%, generator-attributable rejection 13% | codex agent 1, 2026-08-18, commit `77b6aaf` |
| Alternate survival of 85.7% is the most alarming number in the run and cannot be interpreted by execution alone | `docs/miner/2026-08-18-oracle-strength-results.md` Finding 3, 2026-08-18 | **Read mechanically and substantially revised.** Reconstructing each patch's resulting file and comparing to the real fix: **6 of 12 alternate survivors reproduce the fix byte-for-byte**, 3 more are equivalent on inspection, 3 unreviewed. Control: **0 of 23 semantic and 0 of 9 operator** survivors reproduce it. An oracle must accept the real fix, so high alternate survival is what a behavioural oracle SHOULD produce. The real question is the 32 divergent survivors | codex agent 1, same day, commit `de762b7`, Finding 4 |
| Predictions G1-G7 are unscored | `docs/superpowers/specs/2026-08-17-mutant-generation-design.md`, 2026-08-17 | **Now scored on the completed 336-patch run.** G1 HOLD only when the suite is pooled in (81.1% on the oracle alone, below its own 90% bar); G2 HOLD (semantic 35.9% vs operator 3.9%); G3 MISS (0 capsules killed only by regression, though 49 patches across 15 capsules were -- the prediction named capsules); G4 MISS (0 of 14 alternates killed by their own oracle); G5 MISS (semantic 15.2% generator-attributable, above the 15% bar); G6 HOLD (5 of 30 specs leaked); G7 HOLD (tool_events 0 across all 410 records) | codex agent 1, 2026-08-18, `docs/miner/2026-08-18-oracle-strength-results.md` |
| The 16 `splice_error` generations are the generator's failures (`invalid`) | `miner/out/patches/manifest.jsonl`, 2026-08-17 | **All 16 are OURS.** Every one re-validates cleanly. 4 hit an off-by-one module window (`count('\n')+1` over-counts by exactly one on all 46 of 46 parent code files); 12 were rejected for not returning a region for a non-python file that was never shown to the model. Only the 9 `syntax_error` and 6 `drift_guard` records are genuinely the generator's | codex agent 1, 2026-08-18, `docs/miner/2026-08-18-invalid-diagnosis.md`, commit `c1d8ba3` |
| The 20 mis-labelled `apparatus` generations failed because the model wrote prose before the JSON fence | `claude-code agent 2` handoff, `docs/CLAUDE_AGENT_2_HANDOFF.md`, 2026-08-17 | **Wrong cause.** Only 2 of 11 recoverable records have a prose prefix; ALL 11 contain triple backticks INSIDE the JSON payload, because `full_file` carries whole source files and `region` carries rendered code. `strip_fence` split on that delimiter and cut the JSON in half - a 17,233-char response became 4,571 chars. The prose theory recovered 0 of 20 when tried, which is the evidence it was wrong. `json.JSONDecoder().raw_decode` from the first `{` is brace-balanced and quote-aware and recovers 11 of 11 | codex agent 1, 2026-08-18, commit `8d2c9a1` |
| Generation produced 336 usable candidate patches | implied by `genreport.py` output, 2026-08-17 | **Only 82 were usable at the time.** All 254 operator patches were diffed child->mutant while the runner applies to the parent, so every one graded `invalid` - 76% of the experiment. Fixed and regenerated; 254/254 now verify against the parent source | codex agent 1, 2026-08-18, commit `5657b87` |
| `missing_module` (2 of 30) may be misfiled - an absent module is more often an environment fact, so these may be `not_minable:*` rather than `rejected:*` | codex agent 1's own finding, 2026-08-14 | **Withdrawn same day, on evidence.** Both modules are ADDED BY THE COMMIT ITSELF (`git show --name-status` reports `A`; absent at parent, present at commit): `bd2b5249a284` adds `pydantic/_internal/_mock_val_ser.py`, `e2c2e811e3ca` adds `pydantic/experimental/arguments_schema.py`. The block is intrinsic to the commit, so `rejected:base_import_blocked` is CORRECT and `not_minable` would be wrong. The sub-label distinction still holds - a missing module is not a missing symbol - but it carries no verdict implication | codex agent 1, same session. Rule reaffirmed: **a distribution is not an outcome; cross-reference before concluding** |
| `warning_as_error` has zero members because its cited example `aa7705f7` validated instead of being rejected | codex agent 1, 2026-08-14 | **Right conclusion, wrong reasoning.** `aa7705f7` did validate, but it is not merely absent from the class - its own before-side collect errors PERSISTED into the after side (`before_collect_errors` non-empty, `after_collect_errors` empty, and it reached `validated` via row 9 on a found oracle). Its warning does appear in the corpus, as a call-phase failure label `exception:PydanticExperimentalWarning`, not as an import block. So `warning_as_error` is unpopulated among import blocks while the PHENOMENON it names is real and lands elsewhere in the taxonomy | codex agent 1, same session |

| `import_block_kind` sub-labels: 29 of 30 `rejected:base_import_blocked` cases are `other` | claude-code agent 2's own plan, transcribed into `miner/adjudicate.py` | **Wrong, and wrong in three ways at once** - it assumed pytest emits `"ExcName: message"`, but pytest emits THREE shapes; the import wrapper's first colon belongs to `Hint:`; and `ModuleNotFoundError` is mislabelled by construction because the wrapper's line 1 always says `ImportError`. Re-derived on fresh container evidence: **27 of 30 `missing_symbol`, 2 `missing_module`, 1 `exception:PydanticSchemaGenerationError`, 0 `other`** | codex agent 1, 2026-08-14, `docs/miner/2026-08-14-sublabel-rederivation.md` |
| The root cause of a base import block is unrecoverable because the miner runs `--tb=no` | audit performed during codex agent 1's session, 2026-08-14 | **Wrong about the mechanism** - `--tb=no` suppresses pytest's TERMINAL output but not the reporter plugin's capture, which is what `adjudicate` reads. Measured: the plugin's JSONL message is **byte-identical (560 chars, 8 lines) at `--tb=no`, `--tb=short` and `--tb=long`**, root cause included. Confirmed in pytest's source: `importtestmodule` uses a hardcoded `getrepr(style="short")`. The re-run was still needed, but because WE truncated at storage, not because pytest suppressed at display | codex agent 1, same session. `runner.py` now persists `before_collect_messages` |
| The `other` sub-label is a valid terminal category for an import block | adjudication spec section 4.2, 2026-08-12 | **Retired** - it conflated "we parsed it and it is none of the above" with "our parser failed", which is the `other:unparsed` defect that cost half the first batch. Replaced by `missing_module`, `syntax_error`, `exception:<Name>` for real causes and `unparsed` for OUR parse failures, per standing rule 6 | codex agent 1, 2026-08-14 |

| Full sweep costs $6–12 k; ~$300–600 k/yr compute for one customer | `research/claude/agent-eval-ci-teardown.md` §VIII | **Wrong** — priced all input at list rate, ignored prompt caching (3.4× lever) | cowork agent 1: ~$4.9 k/sweep, ~$93 k/yr enterprise. `cost_model/results.json` |
| Start with the AI-code-review wedge (DashBench replica) | teardown §IV.3 | **Contested** — contradicts the same doc's "execution-based primary, refuse the LLM judge" doctrine | cowork agent 1: verified wedge preferred; see handoff §3 |
| Enterprise monorepo (500–2,000 eng) is the primary target | teardown §IV.4, research `08_gtm` | **Reranked to 4th** — worst ratio of unmeasured variance to access friction | cowork agent 1 handoff §4 |
| "30–60% per-repo variance" as a load-bearing fact | `research/01`, `research/09` | **Do not cite** — sourced from Sigmabench, a vendor selling repo evals | Already flagged in `PROJECT_KNOWLEDGE_BASE.md` banned-claims list; reaffirmed |
| Routing as Phase 3 via gateway partners | `research/03`, `research/09` | **Cut entirely** | cowork agent 1 handoff §2 |
| `codeprobe` is a competitor | `research/02` | **Could not be verified to exist** — no company, product, repo or paper found | cowork agent 1 competitive sweep 2026-08-08 |
| Demo 01's repo-selection criteria: "small enough to understand in one evening, fast, deterministic" | `docs/DEMO_01_CODEX_ITS_DANGEROUS.md` §1 | **Superseded** — those select a development *rig*, not a corpus. Used for a corpus they produced 3/3 solved (zero discrimination) on a 36-file repo that cannot exhibit a harness effect at all | claude-code agent 2: spec §1. New rule: **repo size sets a floor on which effects are observable** |
| `test_map_ratio` predicts whether targeted test selection is possible (gate G4) | claude-code agent 2's own spec, 2026-08-10 | **Withdrawn same day** — it measures whether tests are *named* after source modules. `pytest tests/test_basic.py::test_x` runs regardless, and a capsule's fail-to-pass tests come from the mined commit itself. Eliminated 3 of 3 trial repos on normal feature-based naming | claude-code agent 2, after the first live sweep |
| Filename scanning predicts environment feasibility (gates G5, G6) | claude-code agent 2's own spec, 2026-08-10 | **Withdrawn same day** — both scanned the whole repo tree while describing the primary package's build path, so vendored subprojects and peripheral CI tripped them. Both also *predicted* what Tier B *measures* | claude-code agent 2. Tier A now gates only on what Tier B cannot measure |
| "Installing pydantic compiles no Rust" → corrected to "the lockfile requires a Rust toolchain" | claude-code agent 2's own spec, 2026-08-10 | **Correction retracted** — the real cause was bind-mount shadowing; `_pydantic_core.so` was in the image and no toolchain was ever needed. The correction was worse than the original error because it dressed a misdiagnosis as evidence | claude-code agent 2. Operating rule recorded: **when a candidate fails, the apparatus is the leading hypothesis, not the fallback** |
| Task yield 10–50 capsules/repo (unsourced) vs 50–200 needed | `research/00`, `research/04`, `research/06` — mutually inconsistent | **Resolved** — 2.2% conversion from raw commit pairs is the published figure; and 30 tasks × k=5 gives a defensible ~12.5 pp MDE | cowork agent 1 handoff §5, §6 |
| A capsule's base negative must fail for the *right reason*, and only an assertion failure qualifies; `AttributeError`/`ImportError` mean feature work and are rejected | Council round 1, `docs/council/ROUND_01_SYNTHESIS.md` | **Superseded 7–0** — fail-to-pass against the genuine upstream fix already establishes the failure was caused by the missing fix, so the exception name is taxonomy, not validity. Measured cost of the rule: **4 of 9 oracle tests**, and 50% of the first batch's classified f2p tests, rejected on a parser artefact | Council round 2, `docs/council/ROUND_02_SYNTHESIS.md`. Replacement gates on execution integrity (`<failure>` vs `<error>`) and labels everything else |
| `missing_api` occurs at a rate of zero — the assertion-only rule cost no yield in practice | claude-code agent 2, both 2025Q3 batches | **Artifact, not a measurement** — feature work whose test imports a new symbol at module top level dies at **collection**, so it never reaches the call-level check the rate was computed from. Verified on `3a7fe26a`. Two seats had already flagged zero-in-21 as consistent with ~14% | claude-code agent 2, 2026-08-12. The rate must be recomputed at the collection layer before it means anything |
| The first batch's 10 apparatus cases were 8 × `tests/typechecking/` fixtures and 2 grafted pydantic-core commits | claude-code agent 2's own hand audit, 2026-08-11 | **Wrong on both counts** — the real causes were `tests/mypy/` fixtures, pydantic-core version skew, commits from a *different project* grafted into the clone, and warning-as-error at import. The audit also mis-called one of four `other:unparsed` rejections as a false rejection when the candidate has a genuine regression | claude-code agent 2, 2026-08-12, `docs/miner/2025Q3-rerun.md`. **The redesign is validated by execution, not by that audit** |
| A pass-1 collection error means the candidate could not be measured, so book `apparatus` | claude-code agent 2's own fix, 2026-08-12 | **Over-corrected** — `aa7705f7` had 869 tests collected and 773 passing, and was discarded because 2 of its 4 touched files failed to import. The reviewer had warned in the same review that over-correcting into `apparatus` is also a defect, because `apparatus` is terminal | claude-code agent 2, same day. Correct rule: a collection error matters only when it leaves us **unable to conclude** |

---

## Artifact index

| Path | Produced by | What it is |
|---|---|---|
| `research/claude/COWORK_AGENT_1_HANDOFF.md` | cowork agent 1 | Full session brain dump — decisions, findings, build queue |
| `research/claude/benchmark_methodology_report.html` | cowork agent 1 | Methodology analysis; 34 systems the July dossier missed |
| `research/claude/cost_model/costmodel.py` | cowork agent 1 | Runnable cost model, live API rates as of 2026-08-04 |
| `research/claude/cost_model/results.json` | cowork agent 1 | Computed scenarios, sensitivity, build-side costs |
| `research/claude/cost_model/benchme_cost_calculator.html` | cowork agent 1 | Interactive calculator, self-contained |
| `research/claude/agent-eval-ci-teardown.md` | prior claude session | Strategic teardown, 2026-08-04. Strong except §VIII (costs) |
| `research/00`–`11` + `research/_raw/` | prior researcher | Market/competitive research, 2026-07-05. See caution list |
| `benchme_coding_benchmarks_research_2026-07-10/` | prior researcher | Benchmark methodology dossier, 123 sources, 27 families |
| `docs/PROJECT_KNOWLEDGE_BASE.md` | founder + agents | **Controlling doctrine.** Oracle ladder, tracks, manifests, gates |
| `docs/DEMO_01_CODEX_ITS_DANGEROUS.md` | founder | The empirical anchor. Read before touching `demo/` |
| `docs/superpowers/specs/2026-08-10-repo-screener-design.md` | claude-code agent 2 | Corpus selection: gates, metrics, candidate set. Records 3 gate withdrawals and 2 retractions |
| `docs/superpowers/plans/2026-08-10-repo-screener.md` | claude-code agent 2 | 9-task implementation plan, amended in flight |
| `screener/` | claude-code agent 2 | Two-tier screener. **`metrics.py` is the harvestable stage-0 rule set** for the miner |
| `screener/out/REPORT.md` | claude-code agent 2 | Gate ledger + measurements for 18 candidates. Corpus decision: `pydantic` |
| `screener/FUTURE_WORK.md` | claude-code agent 2 | Parked screener backlog. Top item: `sqlalchemy`, 4,098 candidate pairs, eliminated only on unpinned requirements — possibly a detector gap |
| `docs/council/01_task_mining_facts.md` | claude-code agent 2 | **Read before any oracle decision.** How SOTA benchmarks mine tasks, with sourced figures: 2.2% honest yield, 77.0% of SWE-bench Verified admit a wrong patch, ≥59.4% have flawed tests |
| `docs/council/ROUND_01_*.md` + `round01/` | claude-code agent 2 + 7 council seats | Oracle contract. Motion, seven raw responses, chaired synthesis |
| `docs/council/ROUND_02_*.md` + `round02/` | claude-code agent 2 + 7 council seats | **Supersedes round 1's base-negative rule 7–0.** 14 numbered decisions in the synthesis table |
| `scripts/ask-model.sh` | claude-code agent 2 | Council dispatch across five labs. Records two live workarounds (a codex-cli config parse failure, a validated-but-nonexistent `CODEX_BIN`) |
| `docs/superpowers/specs/2026-08-11-miner-stages-0-2-design.md` | claude-code agent 2 | Miner design: quarter images, two-pass validation, the rejected/apparatus/error split |
| `docs/superpowers/plans/2026-08-11-miner-stages-0-2.md` | claude-code agent 2 | 7-task plan for the miner |
| `docs/superpowers/plans/2026-08-11-classifier-redesign.md` | claude-code agent 2 | 7-task plan implementing council round 2 |
| `miner/` | claude-code agent 2 | Stages 0–2. `outcomes.py` is the pure core; `reporter_plugin.py` runs *inside* the container and is never imported by the miner |
| `miner/out/REPORT.md` | claude-code agent 2 | Funnel, oracle composition by failure label, apparatus tripwire |
| `docs/miner/2025Q3-rerun.md` | claude-code agent 2 | Known-answer regression: 1 → 7 validated, and an honest account of which predictions failed |
| `docs/CLAUDE_AGENT_2_HANDOFF.md` | claude-code agent 2 | **Read after this log.** Project state and, more importantly, the working methodology — each rule with the incident that produced it |
| `docs/superpowers/specs/2026-08-12-miner-adjudication-and-sweep-design.md` | claude-code agent 2 | Adjudicator split, the verdict table, `not_minable:*`, and §5.4's deferred near-miss probe |
| `docs/superpowers/specs/2026-08-13-locked-environment-profiles-design.md` | founder's team | Lockfile-native environment profiles. Unlocked 240 of 402 capsules (2023Q3–2024Q3 use `pdm.lock`) |
| `miner/adjudicate.py` | claude-code agent 2 + team | **The verdict table.** Pure, no I/O, guard-tested against imports that would make it untestable |
| `docs/miner/2026-08-12-sweep-predictions.md` | founder's team | Predictions committed before the run; 21/21 on status |
| `docs/ORCHESTRATION_METHODOLOGY.md` | founder + codex agent 1 | **How development is run.** Orchestrator/delegate split, subagent-vs-thread rules, approved delegation models, superpowers-only workflow. Read before delegating anything |
| `docs/superpowers/specs/2026-08-19-qwen-inference-pipeline-design.md` | codex agent 2 | Private Qwen-on-Lambda generation design: frozen prompt boundary, structured output, telemetry contract, pilot calibration, and delegated-development rules |
| `docs/superpowers/plans/2026-08-19-qwen-inference-pipeline.md` | codex agent 2 | Ten-task tests-first execution plan: provider contract, telemetry, Qwen client, experiment isolation, concurrency, reporting, GH200 deployment, pre-registration, and pilot gates |
| `miner/inference.py` | codex agent 2 + GPT-5.6 Luna | Provider-neutral result/provenance dataclasses, canonical JSON hashing, and strict frozen inference-recipe loading |
| `miner/recipes/qwen3.8-27b-bf16-{nonthinking,thinking}.json` | codex agent 2 + GPT-5.6 Luna | Pinned paired Qwen3.8-27B BF16 recipes for the founder-approved thinking-mode experiment |
| `miner/validate_response.py` structured schemas | codex agent 2 + GPT-5.6 Luna | Exact provider-boundary JSON schemas with explicit family mapping; the legacy validator remains authoritative |
| `miner/experiment.py` | codex agent 2 + GPT-5.6 Luna | Safe experiment/run identity, deterministic paired seeds, immutable run metadata, append-only attempt rows, and hash-addressed raw output storage |
| `docs/miner/qwen-inference-records.md` | codex agent 2 + GPT-5.6 Luna | Field-level observability contract: nullability, timing provenance, status ownership, denominators, resume semantics, raw storage, and secret policy |
| `miner/qwen.py` | codex agent 2 + GPT-5.6 Luna | Structured OpenAI-compatible vLLM streaming client with incremental SSE decoding, reasoning separation, bounded retries, and one evidence record per attempt |
| `miner/generate.py` Qwen routing | codex agent 2 + GPT-5.6 Luna | Additive provider routing with experiment isolation, controller-owned evidence writes, frozen alternate inputs, deterministic identities/seeds, and unchanged legacy Claude behavior |
| `miner/generation_jobs.py` | codex agent 2 + GPT-5.6 Luna | Bounded lazy inference dispatch with stable sequence output, inline jobs=1, explicit error outcomes, and a hard pending-plus-buffered window |
| `miner/qwen_probe.py` | codex agent 2 + GPT-5.6 Luna | Deterministic synthetic/longest/concurrency probes with frozen payload panels, context preflight, bounded stop rules, and probe-only writes |
| `miner/qwen_report.py` | codex agent 2 + GPT-5.6 Luna | Experiment aggregation with exact artifact joins, latest logical outcomes, explicit denominators, nearest-rank telemetry, and interval-based GPU cost |
| `miner/patchrun.py` experiment overrides | codex agent 2 + GPT-5.6 Luna | Safe explicit candidate-manifest/result routing with isolated resume domains and additive generation provenance; adjudication is unchanged |
| `ops/qwen/` | codex agent 2 + GPT-5.6 Luna | Pinned ARM64 GH200 build, preflight, private launch, lifecycle, and redaction-safe evidence scripts for Qwen3.8-27B/vLLM |
| `docs/miner/qwen-lambda-runbook.md` | codex agent 2 + GPT-5.6 Luna | Private SSH-tunnel deployment and recovery runbook with compatibility, disk, readiness, evidence, and billing gates |
| `docs/miner/qwen-dsh-development-ledger.md` | codex agent 8 | Task 4 clean-checkout Qwen native-tool launcher reconciliation and no-model preflight evidence |
| `.superpowers/sdd/2026-08-22-qwen-dsh-optimization/task-4-report.md` | codex agent 8 | Full Task 4 TDD, focused verification, and Lambda no-model preflight report |
| `docs/miner/2026-08-19-qwen-paired-alternate-specs.json` | codex agent 2 + GPT-5.6 Luna | Hash-addressed 30-row Claude/Sonnet specification freeze; 20 loader-eligible rows, 18 alternate-callable rows, and no hidden fix/test/oracle payload |
| `docs/miner/2026-08-19-qwen-pilot-predictions.md` | codex agent 2 + GPT-5.6 Luna | Pre-call paired-pilot identities, hashes, predictions, explicit family denominators, winner rule, concurrency stop rule, and conditional follow-up gates |
| `docs/miner/qwen-development-ledger.md` | codex agent 2 + GPT-5.6 Luna | Append-friendly Qwen development/deployment evidence ledger with independent-review chronology and pending live-smoke fields |
| `docs/miner/2026-08-20-qwen-tokenizer-counts.json` | codex agent 2 + GPT-5.6 Luna | Committed two-map Qwen tokenizer preregistration: 168 frozen identities per mode, exact endpoint/tokenizer/recipe hashes, and measured context counts before generation |
| `docs/miner/2026-08-22-qwen-harness-research.md` | codex agent 7 | Primary-source correction and comparison of actual DeepSeek Harness, Agentless, and the failed custom controller; selects DSH first |
| `docs/superpowers/specs/2026-08-22-qwen-dsh-prototype-design.md` | codex agent 7 | Founder-approved bounded DSH alternate treatment, information boundary, isolation, evidence contract, and gate |
| `docs/superpowers/plans/2026-08-22-qwen-dsh-prototype.md` | codex agent 7 | Tests-first Luna implementation and one-time synthetic plus three-case live execution plan |

---

## Standing rules for all agents

1. **Do not add research.** The project is over-researched and under-built. If your output is a
   document rather than code or a measurement, justify it explicitly in your log entry.
2. **Never cite the banned-claims list** in `PROJECT_KNOWLEDGE_BASE.md` §external-claims without
   re-verification: market-size and ARR figures from aggregators, the 30–60% variance figure,
   EU-law compliance requirements, routing/subagent savings, any "no competitor does X".
3. **Absence of evidence from a search sweep is weak evidence.** The July research graded
   "nobody does this" as [HARD] from 15 searches. Do not repeat that error.
4. **Single-run results are case studies, not rankings.** Published noise floor is 2.2–6.0 pp
   (arXiv 2602.07150). Anything smaller than your MDE is `indistinguishable`.
5. **Corrections create a new version.** Never rewrite a task, capsule or result in place.
6. **A failure of the apparatus must never be recorded as a verdict about the subject.** Learned twice
   at cost — the screener eliminated 6 of 7 repos on its own defects, and 7 of the miner's first 10
   rejections were ours. Keep the three statuses rigidly apart: `rejected:*` is a verdict about the
   subject, `apparatus` is our tooling failing, `error` is a bug and is **non-terminal** so the
   candidate returns after a fix. Two corollaries, both paid for: an empty result is not a verdict —
   if nothing parsed, say so rather than concluding "nothing changed"; and **over-correcting is also a
   defect**, because `apparatus` is terminal and silently shrinks the corpus. When something fails,
   the apparatus is the leading hypothesis, not the fallback.

## Checkpoint 2026-08-20T20:02:07Z — Task 1 provider-neutral `no_change` repair

The isolated `codex/qwen-thinking-optimization` checkout implemented the scoped
Task 1 repair before any Qwen thinking experiment. Empty semantic and alternate
diffs from both Qwen and legacy Claude now record `validation_reason=no_change`
with null patch path and digest; no empty patch file is created, and Qwen attempt
downstream manifest links remain null. Legacy and Qwen reporters classify existing
zero-byte historical files as `no_change` and count only non-empty files for patch
yield and usable output without rewriting manifests.

TDD evidence: the exact four generator RED command failed `4` tests because the
old code wrote zero-byte patch artifacts; the two historical reporter tests then
failed because the effective classification helpers/quality field were absent.
The final named Task 1 suites were run with
`python -m pytest -q miner/tests/test_generate.py miner/tests/test_genreport.py miner/tests/test_qwen_report.py`
and passed `101 passed in 5.78s`. No live endpoint, Lambda/server action, push,
PR, merge, or historical artifact edit was performed. Full evidence is in
`.superpowers/sdd/2026-08-20-qwen-thinking-optimization/task-1-report.md`.

## Checkpoint 2026-08-21T08:59:52Z — Task 7 live attempt stopped at tripwire

At HEAD `9c5853fd83cab02bc601dedfadb0a97a861e4fed`, all four Task-7 IDs were absent. The installed remote launch scripts were stale and retained `--structured-outputs-config.enable_in_reasoning=True`; the named container was replaced with the exact pinned corrected Docker envelope, without changing model, revision, precision, sampling, or engine. Preflight and loopback readiness passed. The authorized Task-8 recipe-set tokenizer command completed with schema/coverage/headroom audit PASS and artifact SHA-256 `9c7165ac9774ae773cc32d497a75583780fc1bd25ade3c7fa17b8e5f824b4512`. The exact tripwire then stopped before provider construction because `qwen_probe.py` attempted to load `...\\recipes\\qwen3.8-27b-bf16-thinking-xhigh-v2.json` instead of `...\\miner\\recipes\\...`; exit 1. No tripwire root, chat-completions call, diagnostic, selection, paired smoke, pilot, concurrency run, test, push, or commit occurred.

## Checkpoint 2026-08-21T09:28:29Z — Task 7 v2 tripwire passed; diagnostic stopped pre-provider

Resume gates passed at HEAD `2ade9705c75143631d3e101e8eb07198750d0e7f` with only the authorized dirty paths. The existing tokenizer artifact SHA remained `9c7165ac9774ae773cc32d497a75583780fc1bd25ade3c7fa17b8e5f824b4512`. Fresh tripwire `qwen38-thinking-serving-tripwire-v2` completed one HTTP 200/stop call with non-empty schema-valid final content and `reasoning_and_content` separation; persisted latency was 270212.87 ms, TTFT 5279.95 ms, 14600 completion tokens, 53544 total tokens, zero retries, 54.21 tokens/s, and warm cost `$0.171885`. Token accounting was explicitly ambiguous with two unassigned token IDs. Diagnostic `qwen38-thinking-diagnostic-v1` then stopped before provider construction because the CLI passed `PanelItem` values directly to its payload-only context-budget helper; exit 1. No diagnostic calls, selection, paired smoke, pilot, concurrency run, test, code change, push, or commit occurred; the named container was stopped.

## Checkpoint 2026-08-21T12:51:41Z — Task 7 paired smoke terminal gate

At HEAD `0fbc7522208c0b3bc06e2a79b4095241209d0b8a`, diagnostic v2 completed 12 serial calls and selection v2 froze `thinking-xhigh-selfcheck-v2`; paired v2 persisted all 18 serial calls, then failed closed at its terminal eligibility gate. All paired calls were HTTP 200 with zero retries. The nonthinking arm was structurally eligible `9/9`; thinking was `8/9` and ineligible because its alternate-longest call finished `length` and was marked `apparatus` with an unterminated JSON parse. The named `benchme-qwen38` container was stopped after audit. No retry, changed-setting run, pilot, concurrency run, test, push, or merge occurred.

## Checkpoint 2026-08-22 — Task 2 optimized DSH panel

At reviewed commit `64b414413388a4218b2b288bfb4561c08541857e`, the frozen
synthetic/panel IDs, panel/capsule/parent/target hashes, optimized plan, model
revision, DSH image digest `sha256:c3304cfddd2cd6e9d9598ebd20f3876cfcb7890881ef8d13cf542b06668e7be3`,
vLLM image digest `sha256:a938eb2a050f0965018b4e6647e347572bb8566fa41c36144c0db1f080f624b9`,
and treatment hashes were preregistered before requests. Tripwire v1/v2 were
apparatus-only; fresh v3 passed once. The exact optimized panel then ran once
serially: shortest 5 steps, lower-median 15, longest 8; aggregate
346,732 input / 22,959 output tokens and 407,211 ms model-loop latency.
All cases were target-only, non-empty, syntax-valid, applicable, finished, and
zero-retry. Hidden audit: all GOLD controls survived, lower-median and longest
survived; shortest raw `killed:regression` was retained as
`apparatus-contaminated` after 12,680/12,680 normalized phase-2 key overlap
with zero status differences. No valid model-quality failure; output/latency
optimization caps missed, median-step cap passed. Raw evidence is immutable
under ignored `miner/out/dsh-optimization`; the full report is
`.superpowers/sdd/2026-08-22-qwen-dsh-optimization/task-2-report.md`. Focused
checks passed; no full suite, push, or merge. DSH/model containers and tunnel
were stopped, the VM remains running.

## Checkpoint 2026-08-22 — Task 3 bounded DSH case-level concurrency

Task 3 completed in the assigned `codex/qwen-dsh-prototype` worktree from
clean commit `194abb8`. Exactly six synthetic source-only repositories were
frozen before vLLM, in fixed order `c01,c02,c03,c04,c05,c06`, with target
sizes 22,400 / 24,800 / 48,600 / 52,400 / 103,200 / 112,400 bytes. Panel
SHA-256: `5d01d1cb70a4725a95f21c21da1a34e37f16cef5a12736fa2b181c4f4a9d866b`.
Pre-registration SHA-256:
`fad34a66e31418d8ecf8ce732d742b282e27cd28ec042feffce4e0c84f8b15a3`.
Fresh immutable IDs were used exactly once and in order:
`qwen38-dsh-concurrency-j1-v1`, `qwen38-dsh-concurrency-j2-v1`, and
`qwen38-dsh-concurrency-j4-v1`.

The reviewed optimized DSH/model/profile/image settings were held constant;
only client jobs changed. No production launcher was added. The ignored
case-level runner gave every case an isolated workspace, DSH home, output,
container name, and internal network, with no retry path. All 18 cases were
6/6 target-only, non-empty, syntax-valid, externally validator-qualified,
completed, and zero-retry. Results:

| jobs | wall | qualified edits/hour | p95 case latency | cost/edit | input/output tokens | steps/tools |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 243,448 ms | 88.73 | 71,470.2 ms | $0.02581 | 362,978 / 12,693 | 47 / 52 |
| 2 | 133,708 ms | 161.55 | 54,876.2 ms | $0.01418 | 291,900 / 11,717 | 45 / 47 |
| 4 | 60,746 ms | 355.58 | 44,659.5 ms | $0.00644 | 263,626 / 9,691 | 43 / 48 |

Jobs=1 p95 was the 71,470.2 ms reference; the 142,940.5 ms stop threshold
was not crossed by jobs=2 or jobs=4. GPU utilization peaked at 100% and
memory at 89,584/97,871 MiB in each arm; waiting requests were zero. Prefix
cache hit ratios were 82.23%, 82.06%, and 81.53%; direct KV pressure was
unavailable. Jobs=4 is the selected candidate under the preregistered
qualified-throughput-first rule. The Lambda VM remains running; the vLLM
container is `Exited (0)`, DSH containers are absent, the 18 Task 3 networks
were removed, and port 8000 is clear. Focused DSH harness verification was
`9 passed, 1 skipped`; no full suite, push, PR, or merge occurred. Full report:
`.superpowers/sdd/2026-08-22-qwen-dsh-optimization/task-3-report.md`.
Raw evidence is ignored under `miner/out/dsh-concurrency`. Concerns retained
in the report include unavailable provider/server TTFT and KV metrics, the
synthetic six-case scope, batching-dependent token totals, and the distinct
hashes of the Task 2 remote compatibility launcher versus the current local
source launcher.

## Codex Agent 9 — 2026-08-23 — v4 spec-context review fix round 1

Starting from local base `a14096b`, implemented the tests-first v4
fail-closed dispatch/source-binding wave. No SSH, Lambda, model call, Task 6,
full suite, push, merge, or historical-record rewrite occurred. v1-v3 remain
historical and immutable; active IDs are the exact v4 spec-input and
bounded-read panel IDs.

The controller now requires a verified persisted freeze before provider
construction, loads exact parent/child Git blobs, recomputes per-path hashes,
replays canonical unified=3 hunks, and freezes exact prompt/context/tokenizer/
lint/provenance identities. The pinned tokenizer path uses exact Qwen recipe
messages and chat-template kwargs with integer-token-ID validation and no API
fallback. Complete-source AST comparison covers multiline assignment targets,
loops/with/except/comprehensions, definitions, and import aliases; lint is
post-output only and v1 remains unchanged. Python and Node DSH v4 validation
rejects generic/non-durable handoffs.

Focused GREEN evidence: Python `134 passed, 1 skipped` across review,
context, generation, and DSH contract/pipeline tests; Node `30 passed` across
bounded-read, batch, and budget tests. Raw evidence is untouched.

## Codex Agent 9 — 2026-08-23 — v4 spec-context review fix round 2

Starting from `e6625d3`, implemented the tests-first identity, strict replay,
freeze, and handoff cross-binding wave. Active v4 now carries independent
`spec_prompt_sha256` and `dsh_task_prompt_sha256` identities through the
handoff, schema-3 contract, plan, case identity, and terminal snapshot;
historical schema-2 behavior remains separate. Canonical unified=3 replay
validates counts/context, copies distant unchanged parent gaps, and rejects
overlap, order, unified-0, tampering, and non-reproducing child output.

The active freeze loader is schema-2-only, requires fresh-selection exclusions,
all persisted cap/hash identities, and recomputed current Python/Node/profile/
recipe/tokenizer/image hashes before provider construction. Python and Node
validate the same durable v4 handoff and source/raw-hash bindings. No live
call, SSH/Lambda activity, full suite, Task 6, or historical outcome rewrite
occurred.

Focused GREEN evidence: Python `126 passed, 1 skipped`; Node `32 passed`.
Pycompile, Node syntax, preregistration JSON, and diff checks passed; raw
evidence is untouched.

## Codex Agent 9 — 2026-08-23 — v4 live-panel preflight stop

Starting from `96f5731`, proved both exact v4 roots and logical keys absent and
mechanically resolved the fresh small/large/multi candidates:
`2e454031dd0d777d2565188555cc9140989f3343`,
`00b4b4fe9548cdf9195f5909d922b1de8f59850f`, and
`050972eb42e0d42fa5a7cf0da8cd480506e2af3e`. The strict v4 preflight then
stopped before freeze because the exact local/cached tokenizer required for
`apply_chat_template` token IDs was unavailable. No remote tokenizer call,
Lambda/SSH/model/DSH service, v4 root, freeze, or outcome was created; prior
evidence remains immutable. The ignored preflight packet is
`miner/out/qwen-pipeline-rd/preflight-v4-tokenizer-blocked.json`, SHA-256
`59d2a6d4569bf8cac9e656ea96eefc49027dee94575012ee79ceb4da051cb188`.

## Codex Agent 9 — 2026-08-23 — v6 revision-attestation terminal stop

At base 28e7baa, implemented and committed the Council-approved v6
revision-attestation apparatus without changing the v5 frozen cases or
treatment. Commits: 72b0da4, 727cb35, 358ca75. The active IDs are
qwen38-task5-alternate-bounded-read-spec-input-v6 and
qwen38-task5-alternate-bounded-read-3case-v6. The final non-overwriting
freeze is
miner/out/qwen-pipeline-rd/qwen38-task5-v6-revision-attestation-r3/freeze-record.json,
freeze SHA af5031f4f94c12a18d6b7aac63e37deee0c803538fa592fa716db6a9b4b60d74.
It preserves the exact v5 small/large/multi capsules, parent/child/source
hashes, prompts, contexts, and token IDs (1478, 749, 2234).

Focused RED/GREEN evidence: snapshot/runtime contracts and ops tests ended
75 passed, 2 skipped; generator/spec/DSH focused tests had already passed
52 passed, 2 skipped; Node bounded-read tests passed 13; pycompile, Node
syntax, prereg JSON, and diff checks passed. Bash syntax could not run on
this Windows host because /bin/bash is unavailable.

The no-model pinned-image preflight passed, then one corrected private launch
reached a healthy server. The independent attestor failed closed before
provider construction because actual Docker inspect reported
Config.Entrypoint=["vllm","serve"] and Path="vllm" while the validator required
/usr/local/bin/vllm. A prior pre-valid launch also exposed and preserved the
incorrect blob mount geometry; both were classified as apparatus-only and no
model output was received. Provider constructions, chat requests, spec calls,
DSH sessions, and output tokens were all zero; quality, structural, latency,
token, and cost gates were not evaluated. Raw evidence and the terminal packet
are under the ignored v6 r3 evidence root. Qwen/DSH services and related
networks were stopped/removed, port 8000 and tunnel port 18000 were clear,
and the Lambda VM remains running. This is terminal: no v7, rerun, DSH
alternate, semantic/validator gate, Task 6, push, PR, merge, or quality claim.

Post-stop Council review split on whether the pinned image's bare
`["vllm","serve"]` entrypoint could be accepted under the same v6 identity.
Opus approved one exact argv/PATH-resolution correction because no provider or
model outcome existed. Sol found that the v6 freeze cryptographically binds the
attestor and that fail-fast had not yet reached two additional Docker
representation differences (`HostConfig.Mounts` versus `Binds`, and
`RW=false` with an empty `Mode`), so a valid repair would require a forbidden
v7 apparatus identity. The conservative intersection is STOP. This is a
provenance/governance conflict rather than an architecture conflict, so Fable
was not invoked. Task 5 is reported as terminally blocked and Task 6 remains
unauthorized.

## Codex Agent 10 — 2026-08-24 — Qwen full 30-capsule pilot Task 5

Completed the founder-approved Task 5 evidence gate at validation HEAD
301a5e1. The immutable outcome store independently rechecks as 186 unique
terminal rows: 30 specification, 36 alternate, and 120 semantic; all are
structurally valid, apparatus_status=clean, one attempt, and zero retries.
The 108 remaining semantic rows were recovered without a model rerun or
logical-outcome overwrite.

Fresh external-validation-v4 ran 60 NULL/GOLD controls and 145 structural
candidates with jobs=4. Controls were 30/30 NULL=killed and 30/30
GOLD=survived. Candidate validation was 145/145 applicable, with 71 hidden
oracle kills, 28 regression kills, 46 survived, zero v4 apparatus rows, and
zero unstable-GOLD identities. The v4 result and prior v1-v3 artifacts remain
append-only and hash-recorded. DSH input/output/total token fields and exact
full-run wall/cost remain null where unavailable.

Wrote docs/miner/2026-08-23-qwen-dsh-full-30-pilot.md and updated the SDD
ledger. Focused verification was 67 passed/1 skipped Python patch-runner
tests, 5/5 Node contract tests, py_compile, and git diff --check. Qwen/DSH
services, private network, and tunnel are stopped/absent; Lambda remains
running. No model call, endpoint restart, prompt/settings change, broad full
suite, push, PR, or merge occurred.
