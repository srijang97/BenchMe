# Private Qwen GH200 Lambda runbook

This runbook operates the private, loopback-only Qwen3.8-27B BF16 recipe for
BenchMe. It is deliberately limited to the six scripts in `ops/qwen/`. The
scripts are assumed to be installed in `/opt/benchme/ops/qwen` by an
operator-approved mechanism; this document does not prescribe copying the
BenchMe repository to Lambda.

Repository boundary: never copy the BenchMe repository to Lambda. The only
source clone performed by the build script is the pinned vLLM source clone.
BenchMe prompts, tests, manifests, patches, raw generations, and
experiment records remain on the local controller.

## Frozen recipe and compatibility gate

The baseline is one exact serving recipe:

| Item | Pin or setting |
| --- | --- |
| vLLM tag | `v0.27.1` |
| vLLM commit | `6e448d0ea9bf3d88d898b65449ca6dc2aec170ac` |
| vLLM image | `benchme/vllm-gh200:0.27.1-6e448d0` |
| Build OS | `manylinux` |
| Upstream wheel-size gate | `RUN_WHEEL_CHECK=false` |
| Model | `Qwen/Qwen3.8-27B` |
| Model revision | `1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0` |
| Precision | BF16 (`bfloat16`) |
| Context window | `131072` |
| Maximum sequences | `8` |
| GPU utilization | `0.92` |
| Cache | `/opt/benchme/hf-cache` only |
| Native tool choice | `auto` |
| Tool-call parser | `qwen3_coder` |
| Structured-output reasoning | `enable_in_reasoning=False` pinned default; no override |
| Lambda price | `2.29 USD/hour` |

The build uses the `manylinux` build OS paired with the official ARM64/GH200
builder `pytorch/manylinuxaarch64-builder:cuda13.0`. The build uses
`max_jobs=66`, `nvcc_threads=2`, and CUDA architectures `9.0 10.0+PTX`.
There is no alternate builder in this recipe.

The pinned upstream vLLM Dockerfile has a packaging-only wheel-size gate at
`docker/Dockerfile:588-599`: it declares `ARG RUN_WHEEL_CHECK=true` and runs
`.buildkite/check-wheel-size.py` only when that argument is `true` for CUDA 13.
The pinned build observed a completed 579.70 MiB ARM64 wheel against the
upstream 500 MiB limit, so this private image sets the upstream-supported
`RUN_WHEEL_CHECK=false` build argument. The image is not uploaded to PyPI, so
the PyPI packaging limit is not an applicable deployment constraint; we do not
raise the limit or alter the wheel contents. The build evidence records this
setting as `run_wheel_check=false`.

Disabling this one packaging gate does not skip compilation, wheel checksums,
the exact source tag/commit attestation, the ARM64/CUDA 13/driver gate, image
ID and digest recording, or the later image-architecture and serving-flag
preflight. The `579.70 MiB` observation and the upstream `500 MiB` limit remain
part of the deployment evidence; a future public PyPI release would require a
separate reviewed wheel-size decision.

The pinned CUDA 13.0 builder must execute with NVIDIA driver `580.105.08`.
The host's CUDA 12.8 toolkit alone does not force a fallback to a 12.x
builder. If the driver, builder runtime, architecture, or required vLLM CLI
flags do not match, stop and create a new reviewed recipe; do not edit the
command until that review exists.

The host must be ARM64 (`aarch64`/`arm64`). The Docker build is explicitly
`linux/arm64`. The image is checked for ARM64 before the server starts.

The serving baseline intentionally has:

- No FP8.
- No quantization.
- No MTP.
- No speculative decoding.
- No SGLang.
- Native Qwen3 tool calling uses only the exact `auto` / `qwen3_coder`
  envelope required by DSH. No shell, MCP, or other external tool is exposed.

The process listens on `0.0.0.0:8000` only inside its private Docker network
namespace. Docker publishes it on the host only as
`127.0.0.1:8000:8000`. Keep the Lambda firewall/security-group policy closed
to port 8000; a loopback Docker mapping is not a substitute for a firewall.

## Operator variables

Set these in the local PowerShell session without placing their values in the
repository. Do not paste their values into commands, logs, or evidence:

```powershell
if ([string]::IsNullOrWhiteSpace($env:LAMBDA_SSH_KEY)) { throw "LAMBDA_SSH_KEY is required" }
if ([string]::IsNullOrWhiteSpace($env:LAMBDA_HOST)) { throw "LAMBDA_HOST is required" }
```

The scripts use the `ubuntu` account on the remote instance. The SSH key and
instance host are supplied only through `LAMBDA_SSH_KEY` and `LAMBDA_HOST`.

Privilege contract: every installed operations script refuses to run unless
its effective UID is root, before it changes shell or host state. Invoke each
script over SSH exactly as the documented `sudo -n bash` command;
`sudo -n` fails closed instead of opening an interactive password prompt. Root
is required because the scripts clone and own the pinned vLLM source under
`/opt/benchme`, create/use the root-owned Hugging Face cache at
`/opt/benchme/hf-cache`, and write evidence under
`/opt/benchme/qwen-evidence`. The evidence-writing scripts require the numeric
`SUDO_GID` supplied by `sudo`; they create the directory as `root:<SUDO_GID>`
with mode `0750`, and each allowlisted `.txt` as `root:<SUDO_GID>` with mode
`0640`. This is group-scoped read access for the invoking `ubuntu` operator;
the build `.log` remains `root:root` mode `0600` and is not allowlisted. The
restart script executes the run script without clearing the sudo environment,
so the original `SUDO_GID` is inherited. The SSH tunnel and the read-only
endpoint queries remain separate, non-script operations and are not sudo
commands.

## Build the pinned image

Run this from PowerShell after the operations scripts have been installed at
the documented remote path:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo -n bash /opt/benchme/ops/qwen/build_vllm_gh200.sh"
```

The build script:

1. Records UTC start time, the recipe hash, host architecture/kernel/driver/
   CUDA/Docker versions, and the source tag/commit.
2. Clones only `https://github.com/vllm-project/vllm.git` when the pinned vLLM
   source checkout is absent.
3. Checks out the exact commit and verifies that `v0.27.1^{commit}` resolves
   to the same commit before building.
4. Runs the GPU-visible CUDA 13.0 compatibility gate before `docker build`.
5. Builds the exact ARM64 image with the upstream `RUN_WHEEL_CHECK=false`
   private-image setting and records image ID and repository digest when Docker
   provides one.

The build evidence is append-only under `/opt/benchme/qwen-evidence/` and is
created with restrictive permissions. Existing evidence is never overwritten.

## Preflight and start

The read-only preflight verifies the pinned image architecture, runs the
image's `vllm serve --help=all` path (the temporary check uses
`docker run --rm`), and requires all six serving flags before a model can
download:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo -n bash /opt/benchme/ops/qwen/preflight_vllm_gh200.sh"
```

The full-help gate requires `--language-model-only`, `--reasoning-parser`,
`--enable-per-request-metrics`, the parent `--structured-outputs-config`,
`--enable-auto-tool-choice`, and `--tool-call-parser`. A missing or renamed
flag is a hard stop requiring a reviewed recipe correction.

The server launch appends exactly:

```text
--enable-auto-tool-choice
--tool-call-parser qwen3_coder
```

These two arguments must remain in this order after `--reasoning-parser qwen3`
and before `--enable-per-request-metrics`. The runtime collector rejects a
missing, extra, reordered, or changed argument and records
`tool_choice_mode=auto` and `tool_call_parser=qwen3_coder` only after that
exact attestation succeeds.

Both preflight and start also run the no-model Qwen3 argument-converter canary
with `--pull=never --network none`, importing
`vllm.parser.qwen3._qwen3_arg_converter`. The canary converts a multiline
`<parameter=content>` payload, checks exact whitespace preservation, asserts
module `vllm.parser.qwen3` and alias `qwen3_coder`, and records a lowercase
64-character SHA-256 of the converted content. It does not mount the model
cache, pass a model argument, detach a container, or make a network request.

The exact pinned vLLM CLI uses grouped help. Bare `vllm serve --help` lists
configuration groups, while `vllm serve --help=all` lists every parameter
(`docs/cli/README.md:37-50` and
`vllm/utils/argparse_utils.py:169-215` at the pinned commit). Both the
standalone preflight and the duplicate start-time gate therefore request full
help before checking the required flags.

Pinned help does not render the dotted child option
`--structured-outputs-config.enable_in_reasoning`; targeted help for
`enable-in-reasoning` reports no matching argument. Parent help instead
advertises `--structured-outputs-config STRUCTURED_OUTPUTS_CONFIG`, states
that JSON keys may be passed individually, and shows
`enable_in_reasoning=False` in its default. The active serving defect is the
behavior documented by [vLLM issue #50948](https://github.com/vllm-project/vllm/issues/50948):
when `enable_in_reasoning=True`, JSON grammar starts at token one, prevents
Qwen's normal reasoning transition, and can classify the constrained answer as
reasoning with `content=null`. The proposed repair remains open in
[vLLM PR #50955](https://github.com/vllm-project/vllm/pull/50955); this
experiment does not patch or upgrade vLLM.

A grep for the parent alone would not prove the effective child default, so
both gates run the pinned image's OpenAI serve parser without setting the child
field:

```python
parser = make_arg_parser(FlexibleArgumentParser())
args = parser.parse_args([])
config = args.structured_outputs_config
```

The gate requires `config` to be a `StructuredOutputsConfig` and fails if
`config.enable_in_reasoning is not False`. Pinned
`FlexibleArgumentParser` still rewrites dotted children into the parent JSON
object when explicitly supplied, so neither the launch command nor an
environment/default path may reintroduce the unsafe true value. The probe
prints and records the resolved config object, the exact boolean `False`, and
`structured_outputs_enable_in_reasoning=false`.

The launch command intentionally omits
`--structured-outputs-config.enable_in_reasoning=True`; only the documented
default is used. Do not set a structured-output override through a shell or
container environment. If the parser probe does not attest `False`, stop and
do not start the server.

Clean-checkout reproducibility: Task 2 and Task 3 both used the same proven
remote compatibility launcher envelope, SHA-256
`f8e1bfe7b25d5ca8eecd3e55ddb15bf1afb7aa94dd681f7ec3f53f43ea1beb0d`.
The checked-in run and preflight scripts must preserve the native-tool flags,
the parser canary, and the attestation fields above so a clean checkout has the
same tool-calling compatibility contract. This reconciliation changes no
model, revision, precision, structured-output default, scheduler setting,
network exposure, or experiment result.

Pinned `FlexibleArgumentParser` rewrites the dotted child into the parent JSON
object before argparse validation
(`vllm/utils/argparse_utils.py:298-429`), and `make_arg_parser` is the parser
builder used by the OpenAI server (`vllm/entrypoints/openai/cli_args.py:358-380`).

This parser probe runs in an ephemeral container with `--pull=never`,
`--network none`, no cache volume, and no model argument. GPU visibility is
supplied only because pinned vLLM constructs its device default while
registering the serving arguments; the probe does not initialize or download
model weights.

This help-mode correction does not weaken the text-only boundary. Pinned vLLM
registers `--language-model-only` in `MultiModalConfig`
(`vllm/engine/arg_utils.py:1283-1294`) and defines it as disabling all
multimodal inputs by setting every modality limit to zero
(`vllm/config/multimodal.py:88-95,345-357`). Qwen3.8-27B is a native
vision-language checkpoint, so the server launch still passes
`--language-model-only`; omission from the launch remains forbidden even when
the help probe passes.

Start the named container only after preflight passes:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo -n bash /opt/benchme/ops/qwen/run_vllm_gh200.sh"
```

The start script refuses to replace an existing `benchme-qwen38` container.
The safe recovery is explicitly scoped to that named container:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo docker logs --tail 200 benchme-qwen38"
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo docker stop --time 30 benchme-qwen38"
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo docker rm benchme-qwen38"
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo -n bash /opt/benchme/ops/qwen/preflight_vllm_gh200.sh"
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo -n bash /opt/benchme/ops/qwen/run_vllm_gh200.sh"
```

The preflight must again attest `enable_in_reasoning=False` and
`structured_outputs_enable_in_reasoning=false` before the start command is
allowed. Do not patch or upgrade vLLM during this experiment; retain the
pinned image, model, revision, and engine. Never replace a container or reuse
a stale evidence file implicitly.

## Readiness, version, model identity, and metrics

The first health check is local to Lambda and does not expose a public
service:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "curl --fail --silent --show-error http://127.0.0.1:8000/health"
```

Create the local tunnel in a separate PowerShell window:

```powershell
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
ssh -i $env:LAMBDA_SSH_KEY -N -L 18000:127.0.0.1:8000 "ubuntu@$env:LAMBDA_HOST"
```

With the tunnel running, these commands query only the local loopback end:

```powershell
Invoke-RestMethod "http://127.0.0.1:18000/version"
Invoke-RestMethod "http://127.0.0.1:18000/v1/models"
(Invoke-WebRequest "http://127.0.0.1:18000/metrics").Content
```

The `/v1/models` response must identify the served alias
`benchme-qwen3.8-27b-bf16`. The version and metrics responses are evidence of
the endpoint reached through the tunnel; they are not a substitute for the
image, source, and driver attestation files.

## Historical tokenizer measurement and six-call smoke evidence (retired; DO NOT RUN)

This entire section is retained historical evidence. DO NOT RUN any command in
this section and do not use it as a current gate. The v2, v3, and v4 smoke IDs
are consumed/retired. The selected nonthinking v4 smoke already passed; the
thinking v4 smoke was rejected at its first specification call. The active
preflight and pilot procedure begins below.

Historical record: one optionless synthetic check was run from the local
BenchMe controller. This is the retained synthetic invocation; DO NOT RUN it.
It used generated strings only, made no network request, and wrote no artifact
or experiment output:

```powershell
python miner/qwen_probe.py synthetic
```

Historical record: tokenization refused an existing artifact and kept the
endpoint confined to the local tunnel. The retained tokenize-only command below
was run against the frozen pilot, frozen paired alternate source, and both
committed BF16 recipes. DO NOT RUN it:

```powershell
if (Test-Path "docs/miner/2026-08-20-qwen-tokenizer-counts.json") { throw "artifact exists; do not overwrite" }
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
python miner/qwen_tokenizer_counts.py --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --nonthinking-recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --thinking-recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --engine-commit 6e448d0ea9bf3d88d898b65449ca6dc2aec170ac --output docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "tokenizer measurement failed; no smoke authorized" }
```

The creator independently refuses a pre-existing output path before its first
network request. It verifies `/version` and `/v1/models`, measures through
`/tokenize`, creates the artifact only after all checks pass, and leaves no
partial artifact after failure. It never calls `/v1/chat/completions`.

Historical record: exactly
`docs/miner/2026-08-20-qwen-tokenizer-counts.json` was committed in a separate
artifact commit. The artifact commit hash and time were recorded, its committed
bytes were re-read, and the whole-file SHA-256 was computed from those bytes.
The post-commit hash was recorded only in `docs/miner/qwen-development-ledger.md`
and `docs/AGENTS_LOG.md`, not embedded in the artifact. The historical provider
gate verified both recipe-keyed maps, complete `(family,prompt_sha256)` coverage,
and `count + 65536 <= 131072` for every eligible identity under each map.

## Task 8 live v2 tokenizer evidence creation

Only after the pinned endpoint is ready and the live gate is explicitly
authorized, create the required five-profile artifact exactly once:

```powershell
if (Test-Path "docs/miner/2026-08-20-qwen-thinking-tokenizer-counts-v2.json") { throw "artifact exists; do not overwrite" }
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
python miner/qwen_tokenizer_counts.py --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --recipe-set docs/miner/2026-08-20-qwen-thinking-recipe-set.json --engine-commit 6e448d0ea9bf3d88d898b65449ca6dc2aec170ac --output docs/miner/2026-08-20-qwen-thinking-tokenizer-counts-v2.json
if ($LASTEXITCODE -ne 0) { throw "tokenizer measurement failed; no smoke authorized" }
```

The command authenticates the exact recipe-set manifest, audits the pinned
vLLM endpoint, measures all five profiles, and refuses both mixed legacy
recipe arguments and any pre-existing output path.

Historical record only: the following v2 commands preserve the pre-registered
six-call shape, with three family slots per arm in order `spec`, `semantic`,
`alternate`. They are consumed and retired evidence; DO NOT RUN them and do not
treat them as a current gate. The historical invocations re-derived only the
frozen pilot and frozen paired alternate source, loaded the committed tokenizer
artifact, and persisted the selected hashes before their first calls:

```powershell
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
python miner/qwen_probe.py longest --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-longest-nonthinking-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "non-thinking longest smoke stopped" }
python miner/qwen_probe.py longest --recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --experiment-id qwen38-longest-thinking-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "thinking longest smoke stopped" }
```

Six generation calls were pre-registered for the consumed two-arm smoke. The
selected nonthinking v4 smoke made three calls; the thinking v4 smoke was
rejected after its first specification call, so only one thinking call was made.
The artifact commit time had to precede the first smoke `calls.jsonl` row
timestamp; if that ordering could not be proved, the smoke was unauthorized and
pilot generation remained stopped.
Historical stop rules were applied to those retired smoke calls; their
apparatus or transport evidence is preserved. No token count, smoke result, or
generation outcome altered prompt text, either recipe, `max_tokens=65536`,
eligibility, or predictions.

## Task 7 thinking calibration runner (Fable SALVAGE_FINAL controller-verified; DO NOT RUN without the live gate)

The first, second, and fourth independent Sol reviews returned `REQUEST
CHANGES`; Fable then issued `SALVAGE_FINAL`. The bounded replacement is
controller-verified, but no post-repair independent Sol approval is claimed and
the live gate remains closed. This runner has made no live model, tokenizer,
endpoint, Lambda, SSH, or container call.

Task 7 adds a separate, serial calibration surface. It is not the production
pilot and it does not consume historical v2/v3/v4 smoke IDs. The only reviewed
live sequence is one tripwire, a twelve-call diagnostic, explicit selection, and
an eighteen-call paired smoke. Every diagnostic and paired command below
requires the frozen capsule source, validated ledger, frozen alternate source,
v2 tokenizer evidence, and an exclusive output root. The runner uses `jobs=1`;
it never accepts a `thinking_token_budget`,
never mutates a recipe, prompt, seed, or retry policy after an outcome, and never
writes production specs, patches, or manifests.

Tripwire v1 (`qwen38-thinking-serving-tripwire-v1`) is retired after a
pre-provider apparatus failure while resolving the v2 tokenizer recipe path;
it made no provider call. The next one-call attempt must use the fresh exact
ID `qwen38-thinking-serving-tripwire-v2`. Diagnostic, selection, and paired
IDs remain v1. The corrected-serving tripwire is exactly one call and must use
the longest `spec` prompt. Any HTTP, finish, empty-content, schema, or channel
failure is a hard stop with the attempt and raw output retained:

```powershell
python miner/qwen_probe.py tripwire --recipe miner/recipes/qwen3.8-27b-bf16-thinking-xhigh-v2.json --experiment-id qwen38-thinking-serving-tripwire-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-thinking-tokenizer-counts-v2.json --output-root miner/out/inference
if ($LASTEXITCODE -ne 0) { throw "thinking tripwire failed; do not run diagnostic" }
```

Only after the tripwire passes, run the four-profile diagnostic. It makes
exactly twelve serial calls in profile order
`xhigh-baseline, xhigh-selfcheck, medium-baseline, medium-selfcheck`, with
family order `spec, semantic, alternate` inside each profile. A candidate is
eliminated on its own structural failure; the other candidates still receive
their pre-registered three calls:

`qwen38-thinking-diagnostic-v1` is retired after a pre-provider CLI context
gate failure. It made zero calls and created no transaction root. The fresh
diagnostic, selection, and paired chain below uses `v2` IDs.

```powershell
python miner/qwen_probe.py diagnostic --recipe-set docs/miner/2026-08-20-qwen-thinking-recipe-set.json --experiment-prefix qwen38-thinking-diagnostic-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --validated miner/out/validated.jsonl --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-thinking-tokenizer-counts-v2.json --output-root miner/out/inference
```

Audit the diagnostic JSON, then freeze one structurally eligible exact profile.
The diagnostic transaction root is
`miner/out/inference/qwen38-thinking-diagnostic-v2/`; its panel, per-profile
probe-only stores, calls ledgers, raw bytes, comparison JSON/Markdown, and
terminal `status.json` all remain inside that root. A root is claimed by one
atomic `mkdir`; rerunning the same ID/prefix fails before provider construction,
including when a prior run failed. Selection is a separate transaction with its
own explicit ID and output root; the completed diagnostic root is never written
again. Replace the profile and recipe only with values present in that
diagnostic artifact:

```powershell
python miner/qwen_probe.py select --diagnostic miner/out/inference/qwen38-thinking-diagnostic-v2/comparison-comparison.json --profile-id <eligible-profile-id> --recipe <eligible-recipe-path> --selection-experiment-id qwen38-thinking-selection-v2 --selection-output-root miner/out/inference
```

This creates `miner/out/inference/qwen38-thinking-selection-v2/` containing
`selection.json` and terminal `status.json`; both selection and diagnostic
hashes are authenticated before paired preflight. A failed selection root is
retained without status and requires a fresh selection ID.

The paired smoke is then nine fixed identities per arm, eighteen total calls.
For pair indices 1 through 9 the order is
`thinking,nonthinking`, `nonthinking,thinking`, alternating. Both arms must
pass all nine structural gates; failures remain rendered with final answers
only and reasoning excluded:

```powershell
python miner/qwen_probe.py paired --thinking-recipe <selected-thinking-recipe> --nonthinking-recipe miner/recipes/qwen3.8-27b-bf16-nonthinking-v2.json --selection miner/out/inference/qwen38-thinking-selection-v2/selection.json --experiment-prefix qwen38-thinking-paired-smoke-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --validated miner/out/validated.jsonl --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-thinking-tokenizer-counts-v2.json --output-root miner/out/inference
```

The SALVAGE runner creates exactly one retained transaction root per probe
invocation, atomically and before any provider/client construction. Paired
smoke uses one root with `thinking/` and `nonthinking/` arm subdirectories;
there are no sidecar claims and no second top-level arm roots. Panel JSON,
calls ledgers, raw bytes, comparisons, Markdown, selection, and status all
live inside the owned root. A failed root is retained without `status.json`;
use a fresh ID/prefix for a new invocation. The Task-7 store is probe-only and
creates no production `patches`, `specs`, `probes`, or manifests.

The report records exact prompt/schema/seed identities, output hashes/paths,
every persisted attempt's outcome/failure/inference reason/queue time/HTTP/
finish/schema/channel/request and server IDs/retry/token/timing/accounting
fields, and warm cost at exactly `$2.29/hour`. Raw bytes are decoded from the
verified content-addressed artifacts; ledger text is only a cross-check. Freeze
rebuilds quality contexts from the allowlisted committed capsule, validated
ledger, and alternate sources using `generate._prepare_qwen_contexts` helpers.
Qwen retry attempts are persisted
by a controller callback before retry/backoff; interruption leaves the last
attempt durable. Structural selection recomputes from verified raw bytes and
committed frozen sources,
and the paired gate rehashes the diagnostic/selection and authenticates both
approved recipe entries plus Task-6 tokenizer maps before constructing either
client. Final content must be one complete trimmed schema-conforming JSON value;
prose, fences, multiple values, and visible reasoning contamination fail
closed. No weighted winner is computed. This calibration is reliability
evidence only; it does not authorize a 30-capsule thinking pilot or concurrency
run.

## Production pilot: qwen38-27b-bf16-nonthinking-pilot-v1

This is the reviewed non-thinking pilot. No pilot call has occurred. The
thinking pilot is retired; there is no thinking v5. The first live pilot call
must start by `2026-08-23T12:56:34Z`; if that deadline is missed, stop the
Lambda instance and record the stop.

### Gates before the first live call

From the BenchMe checkout, confirm all of the following and record the evidence:

- The tracked miner execution tree matches code baseline
  `6b85cadbed46d2258d771ce7a0aa7a6d19ecd933`. Later evidence-only commits to
  the predictions and runbook are allowed; any tracked miner execution change
  fails this gate.
- Preflight is blocked until `docs/miner/2026-08-19-qwen-pilot-predictions.md`
  and this runbook were each separately committed and separately reviewed. Do
  not treat one combined commit as both gates.
- The exact dry-run plan is 30 capsules, 30 spec calls, 254 operator mutants,
  120 semantic calls, 36 alternate calls, and 186 provider calls. It creates no
  experiment output directory.
- The tunnel health check succeeds. Complete the readiness checks above before
  this check; do not use endpoint polling as stage monitoring.

```powershell
$CodeBaseline = "6b85cadbed46d2258d771ce7a0aa7a6d19ecd933"
git diff --quiet $CodeBaseline -- miner
if ($LASTEXITCODE -ne 0) { throw "tracked miner execution content differs from code baseline" }
$untracked = git ls-files --others --exclude-standard -- miner
if ($untracked) { throw "untracked files under miner/: $untracked" }
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
$ExperimentDir = "miner/out/inference/qwen38-27b-bf16-nonthinking-pilot-v1"
if (Test-Path -LiteralPath $ExperimentDir) { throw "experiment output already exists" }
python miner/generate.py --pilot --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-27b-bf16-nonthinking-pilot-v1 --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --jobs 1 --dry-run
if ($LASTEXITCODE -ne 0) { throw "pilot dry-run failed" }
if (Test-Path -LiteralPath $ExperimentDir) { throw "dry-run created experiment output" }
Invoke-RestMethod "http://127.0.0.1:18000/health"
```

The dry-run output must contain exactly:

```text
Total capsules: 30
Spec calls: 30
Operator mutants: 254 (mechanical, 0 LLM calls)
Semantic calls: 120
Alternate calls: 36
Total LLM calls: 186 (0 calls executed during dry-run)
```

### Family-staged execution

Keep the instance warm between reviewed stages. Every new PowerShell session
must set the endpoint to the loopback tunnel before any stage command:

```powershell
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
```

Every live command uses the frozen recipe, paired
alternate source, provider `qwen`, pilot input, and `--jobs 1` exactly as shown.
Run only the next reviewed stage:

1. Canary, one specification:

   ```powershell
   python miner/generate.py --pilot --family spec --limit 1 --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-27b-bf16-nonthinking-pilot-v1 --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --jobs 1
   if ($LASTEXITCODE -ne 0) { throw "spec canary failed" }
   ```

2. Audit the persisted canary exactly once immediately after the canary and
   before the spec resume. This read-only audit uses the controller-owned
   `specs`, `runs`, and `calls.jsonl` paths created by the generator; any
   mismatch halts the pilot. Do not rerun it after resume or later stages;
   resume and later stages create additional run directories.

   ```powershell
   @'
   from pathlib import Path
   import json

   experiment_id = "qwen38-27b-bf16-nonthinking-pilot-v1"
   root = Path("miner/out/inference") / experiment_id
   spec_files = sorted((root / "specs").glob("*.json"))
   if len(spec_files) != 1:
       raise SystemExit(f"expected one persisted canary spec, found {len(spec_files)}")
   spec = json.loads(spec_files[0].read_text(encoding="utf-8"))
   spec_identity = {
       "provider": "qwen",
       "experiment_id": experiment_id,
       "served_model_alias": "benchme-qwen3.8-27b-bf16",
       "model_repository": "Qwen/Qwen3.8-27B",
       "model_revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
       "recipe_hash": "5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80",
   }
   call_identity = {
       key: value for key, value in spec_identity.items() if key != "provider"
   }
   for key, expected in spec_identity.items():
       if spec.get(key) != expected:
           raise SystemExit(f"canary spec {key} mismatch: {spec.get(key)!r}")
   for key in ("run_id", "request_id"):
       if not spec.get(key):
           raise SystemExit(f"canary spec missing {key}")
   run_dirs = sorted((root / "runs").iterdir())
   if len(run_dirs) != 1:
       raise SystemExit(f"expected one canary run directory, found {len(run_dirs)}")
   rows = [json.loads(line) for line in (run_dirs[0] / "calls.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
   if not rows or any(row.get("family") != "spec" for row in rows):
       raise SystemExit("canary call ledger is missing or mismatched")
   for row_number, row in enumerate(rows, 1):
       for key, expected in call_identity.items():
           if row.get(key) != expected:
               raise SystemExit(f"canary call {row_number} {key} mismatch: {row.get(key)!r}")
   print(json.dumps({
       "persisted_spec_records": len(spec_files),
       "call_attempts": len(rows),
       "failure": spec.get("failure"),
       "validation_reason": spec.get("validation_reason"),
       "outcomes": [row.get("outcome") for row in rows],
       "latency_ms": [row.get("elapsed_ms") for row in rows],
   }, sort_keys=True))
   '@ | python -
   if ($LASTEXITCODE -ne 0) { throw "canary audit failed" }
   ```

   Then fill only logical units absent from the persisted artifacts:

   ```powershell
   python miner/generate.py --pilot --family spec --resume --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-27b-bf16-nonthinking-pilot-v1 --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --jobs 1
   if ($LASTEXITCODE -ne 0) { throw "remaining spec stage failed" }
   ```

3. Operator family, exactly once:

   ```powershell
   python miner/generate.py --pilot --family operator --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-27b-bf16-nonthinking-pilot-v1 --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --jobs 1
   if ($LASTEXITCODE -ne 0) { throw "operator stage failed" }
   ```

4. Semantic family:

   ```powershell
   python miner/generate.py --pilot --family semantic --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-27b-bf16-nonthinking-pilot-v1 --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --jobs 1
   if ($LASTEXITCODE -ne 0) { throw "semantic stage failed" }
   ```

5. Alternate family:

   ```powershell
   python miner/generate.py --pilot --family alternate --provider qwen --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-27b-bf16-nonthinking-pilot-v1 --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --jobs 1
   if ($LASTEXITCODE -ne 0) { throw "alternate stage failed" }
   ```

Resume is persisted-record-wins as of commit
`6b85cadbed46d2258d771ce7a0aa7a6d19ecd933`: every persisted logical unit is
final regardless of status. Resume fills only units absent from the artifacts;
it does not retry a persisted `invalid`, `not_minable`, `apparatus`, or `error`
unit. Malformed persisted JSON/JSONL or scoped identity fails closed before a
run or provider call. Recovery of an apparatus or error requires separate
authorization and must use an explicit `--family`; never use an unscoped
resume.

During an active stage, inspect local filesystem artifacts only, no more often
than once every five minutes. Record artifact counts, statuses/outcomes, and
latencies from the persisted spec files, `patches/manifest.jsonl`, and
`runs/<run-id>/calls.jsonl`. Do not poll `/metrics` or `/v1/models` during a
stage. Server silence can be normal. If the process has not exited, do not
intervene until 30 minutes have passed with no new persisted row; a process
error is an immediate stop.

Halt the current stage on a malformed or ambiguous ledger, duplicate logical
key, overwrite, provider or experiment mismatch, endpoint or configuration
drift, unexpected schema/recipe/model identity, process error, or apparatus
condition requiring recovery. A subject-level `invalid` or `not_minable` result
does not stop the stage by itself; preserve and report that row.

The worst expected pilot budget is about 28 GPU-hours / `$64`. Hard-stop at 32
wall-clock hours / about `$73` at `$2.29` per hour. Maximum interstage idle is
60 minutes; keep the instance warm only between reviewed stages and stop it
when the pilot or a stop rule ends.

## Logs, GPU memory, and disk

Use bounded log output and host-only diagnostics:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo docker logs --tail 200 benchme-qwen38"
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "nvidia-smi --query-gpu=name,driver_version,memory.total,memory.used,memory.free --format=csv,noheader"
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "df -h /opt/benchme/hf-cache; du -sh /opt/benchme/hf-cache"
```

The cache is on the instance's ephemeral disk, not an attached persistent
filesystem. termination loses the cache and requires a fresh
model download on a later instance. Monitor free disk space before a cold
start; the model is large and the cache is not a safe place for unrelated
files.

## Stop, restart, and recovery

Stop keeps the named container available for bounded log inspection:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo -n bash /opt/benchme/ops/qwen/stop_vllm_gh200.sh"
```

Restart safely stops the named container, removes only that stopped container,
and reruns the complete image/flag preflight before model start:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo -n bash /opt/benchme/ops/qwen/restart_vllm_gh200.sh"
```

For explicit rollback or cleanup after collecting evidence:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo -n bash /opt/benchme/ops/qwen/stop_vllm_gh200.sh"
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo docker rm benchme-qwen38"
```

The second command is intentionally scoped to the one known container. Do not
run a broad Docker prune, recursive filesystem delete, or cache delete as part
of recovery. Do not delete the HF cache by default; preserving it reduces the
next cold-start cost and keeps the evidence of the deployed recipe intact.

If the instance is no longer needed, stop the instance through the approved
Lambda control surface immediately after stopping the container. Lambda bills
by runtime, so billing stop discipline is part of the experiment protocol:
never leave a GH200 running while waiting for a later analysis step.

## Evidence collection and local allowlist

Collect non-secret runtime, image, driver, GPU-memory, and disk evidence:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo -n bash /opt/benchme/ops/qwen/collect_evidence_vllm_gh200.sh"
```

The collector records UTC start/end, vLLM source tag/commit, model revision,
recipe hash, ARM64/kernel, driver, host CUDA, Docker, image ID, repository
digest when available, named-container state, GPU memory, and bounded disk
measurements. Before it reports success, it inspects the actual running
`benchme-qwen38` container as one JSON Docker-inspect document and requires the
pinned image, running state, resolved path/arguments, configured command, and
environment evidence. It rejects the unsafe
`--structured-outputs-config.enable_in_reasoning=True` argument, true JSON
structured-output configuration, unsupported child forms, unsafe relevant
environment overrides, and disagreements between configured and resolved
arguments. It records the JSON `runtime_launch_arguments` attestation and only
then writes `structured_outputs_enable_in_reasoning=false`. If the named
container is absent, stopped, mismatched, or any runtime evidence is missing or
unsafe, it records `runtime_evidence_status=unavailable`, never writes a false
attestation, and exits nonzero. It never dumps unrelated environment values,
command secrets, SSH material, tokens, credential-bearing URLs, or public host
data.

The identity check is not tag-only: the container image ID from inspect
(`.Image`) must equal
the authoritative image inspect `.Id`; the image inspect `RepoTags` must include
the pinned tag, and every available `RepoDigests` value must have the pinned
repository and SHA-256 form. If no repository digest is available, the
evidence records `repo_digest=unavailable` rather than treating the tag as an
immutable identity. The allowlisted command representation covers the complete
frozen launch:

```text
Qwen/Qwen3.8-27B --revision 1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0 --served-model-name benchme-qwen3.8-27b-bf16 --host 0.0.0.0 --port 8000 --dtype bfloat16 --language-model-only --max-model-len 131072 --max-num-seqs 8 --gpu-memory-utilization 0.92 --enable-prefix-caching --reasoning-parser qwen3 --enable-per-request-metrics
--gpus all --ipc=host --publish 127.0.0.1:8000:8000
```

Because the launch uses bare `--gpus all`, Docker inspect is expected to
report the exact GPU request shape
`DeviceRequests[0].Driver=""`, `Count=-1`, `DeviceIDs=null`,
`Capabilities=[["gpu"]]`, and `Options={}`. The collector requires one such
request; any nonempty driver, malformed capability shape, or other field drift
is a `Docker option mismatch`.

Any mismatch is classified as `command mismatch`, `Docker option mismatch`, or
`unexpected runtime argument`; the collector never echoes rejected command
arguments. The collector never echoes rejected command arguments. Only the
sanitized allowlisted representation is written as
`runtime_launch_arguments`.

The evidence directory is `root:<SUDO_GID>` mode `0750`. The allowlisted
`build-*.txt`, `preflight-*.txt`, `server-*.txt`, `runtime-*.txt`, and
`disk-*.txt` files are `root:<SUDO_GID>` mode `0640`, allowing the invoking
operator's primary group to traverse and read them. Build `.log` files remain
private at `root:root` mode `0600` and are deliberately excluded from the
allowlist.

Copy only the following allowlisted evidence prefixes into the already-created
local experiment run directory. Set `$RunDir` to that directory; it must be
inside the relevant local `miner/out/inference/<experiment-id>/runs/<run-id>`
tree and must not be a new source or repository copy:

```powershell
$RunDir = (Resolve-Path "miner/out/inference/<experiment-id>/runs/<run-id>").Path
$EvidenceAllowlist = @(
  "build-*.txt",
  "preflight-*.txt",
  "server-*.txt",
  "runtime-*.txt",
  "disk-*.txt"
)
foreach ($Pattern in $EvidenceAllowlist) {
  scp -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST:/opt/benchme/qwen-evidence/$Pattern" $RunDir
}
```

Do not copy `.log` files, arbitrary remote paths, the vLLM checkout, the HF
cache, Docker metadata beyond the collector's formatted fields, or any shell
environment. Evidence is an audit attachment, not a replacement for the
controller-owned `run.json`/`calls.jsonl` records.

## Cost and operational stop condition

The GH200 assumption is `2.29 USD/hour`. Record cold-start/model-load time
separately from warm inference time. A stopped container does not necessarily
stop instance billing: after the run and evidence copy, stop the Lambda
instance through the approved control surface. If compatibility or readiness
fails, stop the container and instance, preserve evidence, and open a new
reviewed recipe rather than experimenting in place.
