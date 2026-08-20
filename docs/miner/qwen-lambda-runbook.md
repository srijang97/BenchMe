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
- No tools, shell, MCP, or function calling exposed to the model.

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
`docker run --rm`), and requires all four serving flags before a model can
download:

```powershell
ssh -i $env:LAMBDA_SSH_KEY "ubuntu@$env:LAMBDA_HOST" "sudo -n bash /opt/benchme/ops/qwen/preflight_vllm_gh200.sh"
```

The full-help gate requires `--language-model-only`, `--reasoning-parser`,
`--enable-per-request-metrics`, and the parent
`--structured-outputs-config`. A missing or renamed flag is a hard stop
requiring a reviewed recipe correction.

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
`enable_in_reasoning=False` in its default. A grep for the parent alone would
not prove the child is accepted, so both gates additionally run the pinned
image's OpenAI serve parser with the exact hidden dotted form used by the
launch command:

```python
parser = make_arg_parser(FlexibleArgumentParser())
args = parser.parse_args(
    ["--structured-outputs-config.enable_in_reasoning=True"]
)
config = args.structured_outputs_config
```

The gate requires `config` to be a `StructuredOutputsConfig` and
`config.enable_in_reasoning is True`. Pinned `FlexibleArgumentParser` rewrites
the dotted child into the parent JSON object before argparse validation
(`vllm/utils/argparse_utils.py:298-429`), and `make_arg_parser` is the parser
builder used by the OpenAI server (`vllm/entrypoints/openai/cli_args.py:358-380`).
The probe prints and records the resolved config object followed by the exact
boolean `True`.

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
The safe recovery is to inspect logs, run the stop script, explicitly remove
that one stopped container, and then retry. It never replaces a container or
reuses a stale evidence file implicitly.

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

## Tokenizer measurement and six-call smoke gate

Run one optionless synthetic check from the local BenchMe controller. This is
the exact synthetic invocation; it uses generated strings only, makes no network
request, and writes no artifact or experiment output:

```powershell
python miner/qwen_probe.py synthetic
```

Before tokenization, refuse an existing artifact and keep the endpoint confined
to the local tunnel. Then run the exact tokenize-only command against the frozen
pilot, frozen paired alternate source, and both committed BF16 recipes:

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

Commit exactly
`docs/miner/2026-08-20-qwen-tokenizer-counts.json` in a separate artifact commit.
Record the artifact commit hash and time, re-read its committed bytes, and compute
the whole-file SHA-256 from those bytes. Record that post-commit hash only in
`docs/miner/qwen-development-ledger.md` and `docs/AGENTS_LOG.md`; do not embed it
in the artifact. Before constructing a provider, verify both recipe-keyed maps,
complete `(family,prompt_sha256)` coverage, and `count + 65536 <= 131072` for
every eligible identity under each map.

Only after that committed-byte gate passes, run the two longest commands in
recipe order. Each invocation re-derives only the frozen pilot and frozen paired
alternate source, loads the committed tokenizer artifact, persists the three
selected hashes before its first call, and makes exactly three generation calls
in family order `spec`, `semantic`, `alternate`:

```powershell
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
python miner/qwen_probe.py longest --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-longest-nonthinking-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "non-thinking longest smoke stopped" }
python miner/qwen_probe.py longest --recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --experiment-id qwen38-longest-thinking-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "thinking longest smoke stopped" }
```

The two invocations make exactly six generation calls total. The artifact commit
time must precede the first smoke `calls.jsonl` row timestamp; if that ordering
cannot be proved, the smoke is unauthorized and pilot generation remains stopped.
Stop immediately on any registered smoke failure and preserve its apparatus or
transport evidence. No token count, smoke result, or generation outcome may alter
prompt text, either recipe, `max_tokens=65536`, eligibility, or predictions.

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
measurements. It uses formatted Docker fields only; it never dumps Docker
environment, command secrets, SSH material, tokens, credential-bearing URLs,
or public host data.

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
