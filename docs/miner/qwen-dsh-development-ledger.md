# Qwen DeepSeek Harness development ledger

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
