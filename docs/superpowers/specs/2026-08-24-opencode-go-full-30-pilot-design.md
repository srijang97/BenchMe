# OpenCode Go DeepSeek Full 30-Capsule Pilot Design

## Decision

Build and evaluate one end-to-end OpenCode Go arm using
`opencode-go/deepseek-v4-flash` through the installed OpenCode `1.18.15` CLI.
The arm uses the exact historical 30-capsule order and the same three task
families as the completed Qwen standard-DSH arm:

- 30 tool-free behavioural specifications;
- 36 alternate intention-to-treat rows: two positions for each of the frozen
  18 single-source callable identities;
- 120 semantic rows: four frozen angles for every capsule;
- 186 immutable terminal logical rows in total.

This is an end-to-end pipeline comparison. OpenCode DeepSeek generates its own
30 specifications, the handoff is frozen, and eligible specifications feed its
alternate sessions. A fresh specification that is empty, unclear, leaked, or
otherwise unusable is never replaced with a historical Qwen or Claude result.
Its two downstream alternate positions become terminal `spec_unusable` rows,
which keeps the 36-row intention-to-treat denominator fixed without inventing
model calls.

## Alternatives Considered

### Reuse Qwen specifications for all alternates

This would isolate the editing harness more cleanly, but it would not measure a
deployable OpenCode pipeline and would give DeepSeek a specification written by
another model after its own specification quality was known. Keep historical
Qwen specifications only for post-run matched analysis, never as replacements.

### Give OpenCode the original repository with permission rules

This is operationally simple but needlessly exposes tests, Git history, local
instructions, and unrelated files to path-policy mistakes. Reject it.

### Run an unrestricted coding agent and filter its final diff

Post-hoc filtering protects the repository but not benchmark information
boundaries. Reject it.

### Chosen: containerized sanitized workspace plus a fail-closed tool guard

Each session receives a newly staged source-only workspace inside a pinned
OpenCode Linux container. OpenCode's native permissions and a controller-owned
`tool.execute.before` plugin enforce the same boundary independently. The
controller then verifies the complete final tree and treats its own
before/after diff as authoritative.

## Information Boundaries

### Specification

Use the existing `miner.prompts.build_spec_prompt` context: commit subject,
reference source diff, and the existing enclosing source regions. Deny every
tool. The model returns the existing specification JSON schema in one logical
session. Freeze all 30 terminal rows before preparing alternates.

### Alternate

Stage the complete buggy-parent source tree with tests, `.git`, hidden files,
credentials, reference fix, oracle identities, execution feedback, and local
instruction files omitted. Expose only:

- commit subject;
- the accepted fresh behavioural specification;
- repository-relative source paths and their staged contents.

Allow reads/searches only inside the staged source tree. Allow edits only to
the one frozen callable source path. Do not expose tests or run them during
generation.

### Semantic

Stage the complete source tree with the reference fix applied. Expose only:

- commit subject;
- canonical reference source diff;
- one frozen semantic mutation angle;
- repository-relative gold-applied source paths and their staged contents.

Omit tests, `.git`, hidden files, credentials, alternate specifications,
oracle identities, and execution feedback. Allow edits only to source files
touched by the reference fix. External validation later applies the candidate
against the gold-applied base.

## Guard Architecture

Every logical model call has a case root containing sibling `workspace`,
`config`, `runtime`, and `evidence` directories. Only `workspace` is the
OpenCode project. The model cannot read the prompt/config/runtime/evidence
siblings through tools.

The controller launches a locally derived CLI-only image whose sole change is
an unprivileged `opencode` user with a real home directory. Its pinned
Linux/amd64 base is the official OpenCode `1.18.15` image
`ghcr.io/anomalyco/opencode@sha256:2f2e2256fd67fe73c62c60a5a0fd0784836df08373d57e08ab3d62c8a9a47190`.
Record the derived image digest and Dockerfile hash. Run it with a read-only
root filesystem, the named unprivileged user, dropped Linux capabilities,
`no-new-privileges`, bounded PIDs, and only these explicit mounts:

- source-only `workspace` read/write;
- case config and guard plugin read-only;
- host OpenCode Go auth file read-only at the unprivileged user's exact runtime
  path;
- case-local runtime/session/cache and evidence mounts writable but outside the
  model-visible project.

The OpenCode process uses:

- an isolated `XDG_CONFIG_HOME` and `OPENCODE_CONFIG_DIR`;
- `OPENCODE_DISABLE_CLAUDE_CODE=1` so user or repository Claude instructions
  cannot enter the session;
- sharing, updates, MCP, skills, subagents, shell, web, LSP, questions, todo,
  and recovery-loop tools disabled;
- `external_directory=deny`;
- a named primary agent with a generous 32-step observation ceiling;
- `OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX=16384`;
- prompts sent through stdin, never a Windows command-line argument;
- raw JSON event output and a per-session title containing the immutable key.

The guard plugin accepts only OpenCode 1.18.15's native `read`, `glob`, `grep`,
and `edit` tools. `read` may inspect an existing file or directory. The guard
canonicalizes every path, rejects escapes and symlink targets,
requires reads/searches to remain under the staged workspace, requires edits to
target an existing file on the exact write allowlist, and rejects all other
tool names before execution. It appends every allowed or denied attempt to a
controller evidence log outside the model-visible workspace.

Specification sessions mount a distinct frozen native config in which all
tools, including those four, are disabled and denied. The plugin still loads
and creates an empty durable guard log, proving that a tool-free specification
session did not execute a model tool. Alternate, semantic, and explicit guard
synthetic sessions use the source-edit profile above.

The controller independently snapshots the complete workspace before and
after the session. It rejects created/deleted files, forbidden changed paths,
non-UTF-8 changes, malformed patches, and any tree identity mismatch. Extra
in-workspace writes are therefore rejected even if an OpenCode permission or
plugin regression occurred.

The disposable workspace is immutable to every host/controller process while
a session is running. The model has no create, delete, rename, shell, or link
tool, so it cannot replace a checked path between guard validation and the
native tool operation. This runtime invariant, plus the independent after-tree
audit, is the TOCTOU boundary; the pilot does not claim protection against a
separate malicious host process mutating the bind mount concurrently.

The container is the outer filesystem/process boundary; the plugin and native
permissions are independent inner controls. The remote provider still needs
network egress, but the model receives no shell, web, or arbitrary network tool.
The provider request itself is not counted as model-visible browsing. This is a
strict local test-blindness boundary, not a claim that the provider or OpenCode
runtime is safe against malicious operator-supplied native code. Docker egress
is not domain-firewalled in this first version, so the report must not call it a
provider-only network sandbox; the narrower evidence-backed claim is that no
model-callable network tool exists and every model tool invocation is audited.

## Treatment and Evidence

Freeze these identities before the first benchmark call:

- OpenCode executable version and SHA-256;
- provider/model/variant and plan identity;
- agent config, guard plugin, prompt builder, schema, controller, capsule,
  callable-source, and semantic-angle hashes;
- exact step ceiling, wall deadline, attempt/retry policy, and concurrency;
- the 186 logical keys and their deterministic case order.

Each terminal row records one controller attempt and zero controller retries,
plus any OpenCode/provider-internal retry events, prompt/config/tree hashes,
raw stdout/stderr, parsed JSON events, session ID/export, guard events,
before/after manifests, authoritative patch, tool calls, model steps, finish
reason, tokens, cache tokens, latency, exported cost, and structural status.
Raw artifacts and attempted physical run roots are append-only. A pre-outcome
apparatus repair receives a fresh versioned physical root. A completed model
outcome is never regenerated, selectively retried, or overwritten.

Before live work, run `opencode debug config`, `opencode debug agent build`,
`opencode auth list`, and the model inventory inside the exact container and
mount contract. Persist the redacted outputs, effective tool inventory, and
hashes. Record sampling parameters, provider backend, and backend revision from
authoritative runtime evidence when available; store explicit null plus a
comparability limitation when OpenCode Go does not expose them.

The host auth file is mounted read-only and is never copied into the case root
or evidence. Before accepting any terminal artifact, load credential string
values only in controller memory and reject/quarantine the case if any appears
in stdout, stderr, guard logs, resolved config, session export, patch, or report.
Do not persist the credential values or their source JSON. Raw evidence stays
under the ignored append-only experiment root; commit a complete path/size/hash
inventory and retain one immutable local archive through final delivery.

Use a 32-step ceiling and 1,800-second wall deadline as a generous measurement
envelope matching DSH, not as an asserted optimum. Record natural completion
and empirical completion curves. Any cap hit remains an immutable result.

## Gate Sequence

1. Focused offline tests prove path normalization, symlink/escape rejection,
   tool denial, exact-write enforcement, event parsing, immutable persistence,
   and exact 186-key planning.
2. A serial live synthetic boundary probe requests a known forbidden outside read and
   must produce durable denial evidence without disclosure.
3. A serial live synthetic edit probe must make the exact permitted edit, produce no
   other change, and yield a complete event/session record.
4. Run a preregistered synthetic concurrency comparison at jobs=1 and jobs=4
   on matched development fixtures. Freeze jobs=4 only if every call remains
   mechanically safe and durable; quality is descriptive.
5. Run the three designated specification rows first, inspect their transport,
   then complete and freeze all 30 specifications before any alternate call.
   Run the exact three-capsule downstream apparatus subset as part of the final
   panel: 6 alternates and 12 semantics at jobs=4. Together those designated
   rows remain the 3-spec, 6-alternate, 12-semantic small-pilot evidence.
6. If the subset is mechanically safe and durable, continue immediately to
   the untouched keys in the full panel. Model-quality misses, no-change, and
   wrong patches do not stop the experiment.
7. Stop only for unsafe access/write, missing or corrupt terminal evidence,
   unusable transport/authentication, or a defect that makes the frozen
   treatment unknowable.

## Validation and Comparison

Run the existing external validator, unchanged, with jobs=4:

- 30 NULL controls must be killed;
- 30 GOLD controls must survive;
- alternate candidates apply to the buggy parent;
- semantic candidates apply to the gold-applied source;
- report hidden-oracle kills, parent-regression kills, survivors,
  applicability, and unstable test identity separately.

Report both intention-to-treat and structurally valid denominators. Compare the
OpenCode arm with Qwen standard DSH on the exact 30/36/120 workload and with the
historical Claude arm on both its original observed denominators and matched
logical keys. Never silently shrink Claude's denominator or treat historical
apparatus/missing calls as model failures.

For alternate survivors, distinguish exact-gold, semantically equivalent,
plausibly correct but different, and oracle-gaming/incorrect by blinded source
review. For semantic survivors, distinguish useful behavioural mutants,
duplicates/reference-equivalent edits, accidental fixes, trivial/no-op drift,
and invalid changes. Execution survival alone is not called correctness.

Compare specification usability/leakage, generation yield, safe-tool
conformance, structural applicability, hidden and regression outcomes, model
steps, tool calls, tokens, p50/p95 latency, jobs=4 throughput, exported provider
cost, and subscription-amortized cost. Subscription cost and exported
per-request cost are reported separately from DSH GPU rental and Claude API or
subscription economics.

## Operational Boundary

Do not push, open a pull request, merge, or modify the historical DSH/Claude
artifacts. Stop all OpenCode child processes after each batch. The completed
report, frozen manifests, and controller code are committed locally; bulky raw
session evidence remains under the ignored experiment root with committed
hashes and summaries.
