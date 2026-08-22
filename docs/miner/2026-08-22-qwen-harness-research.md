# Qwen coding-harness research: DeepSeek Harness and Agentless

**Date:** 2026-08-22  
**Author:** codex agent 7  
**Decision:** prototype DeepSeek Harness first; keep Agentless as a distinct fallback treatment.

## Question

Can an established coding harness make Qwen3.8-27B produce correct BenchMe alternates more reliably than the failed two-request custom edit controller, without exposing the reference fix or task oracle?

## Identity correction

DeepSeek Harness and Agentless are different systems.

- **DeepSeek Harness (`deepseek-ai/deepseek-harness`)** is a new plugin-based coding-agent runtime. It provides an agent loop, tools, session persistence, model adapters, and headless execution.
- **Agentless (`OpenAutoCoder/Agentless`)** is a 2024 research workflow with three fixed phases: localization, repair sampling, and patch validation. The LLM does not choose arbitrary tools or its next action.
- DeepSeek's earlier use of Agentless to evaluate a model does not make Agentless the DeepSeek Harness.

The prior Fable ruling correctly rejected further custom-controller tuning, but its mapping of “DeepSeek harness” to Agentless is superseded by this correction.

## Sources and exact versions inspected

### DeepSeek Harness

- Official repository: <https://github.com/deepseek-ai/deepseek-harness>
- Official product page: <https://www.deepseek.com/harness/en/>
- Inspected repository commit: `b150a551b8d465e31e418e1b2eaf5e79bbb7d28e`
- Inspected package version: `0.1.1-rc.2`
- License: MIT
- Status: developer preview; the official README warns that compatibility-breaking changes are expected.

The inspected source establishes:

1. `dsh --profile headless "task"` runs one persisted agent session and exits after quiescence.
2. The generic `llm-pi-ai` adapter supports a hand-declared OpenAI Chat Completions route with a custom `baseURL`.
3. Its Qwen compatibility layer supports `thinkingFormat: qwen-chat-template` and `chatTemplateKwargs.enable_thinking`.
4. `maxParallelToolCalls: 1` serializes tool execution. Per-request output limits are supported, but there is no built-in whole-session turn limit.
5. Session persistence can be raw append-only JSONL with `compression: none` and `packChunks: false`.
6. DSH's built-in sandbox governs file effects. Official CLI documentation says reads and network are not confined, so it is not a sufficient BenchMe security boundary by itself.
7. The standard headless profile exposes many tools. BenchMe must disable web, skills, subagents, workflows, goals, todo, background jobs, and other unrelated capabilities, leaving a shell and file editor only.
8. Telemetry is off by default. It must remain disabled because enabled OTLP can include prompts, tool arguments/results, and paths.

### Agentless

- Official repository: <https://github.com/OpenAutoCoder/Agentless>
- Paper: <https://arxiv.org/abs/2407.01489>
- Inspected repository commit: `5ce5888b9f149beaace393957a55ea8ee46c9f71`
- Last inspected upstream commit date: 2024-12-22
- License: MIT

The upstream workflow is localization -> repair -> validation. Its published full SWE-bench recipe uses four localization variants and ten repair samples, producing 40 candidate patches per issue before validation. The current code is not a drop-in BenchMe/Qwen harness:

- it assumes SWE-bench datasets and repository layouts;
- its OpenAI-compatible integration and model selection need adaptation for the private vLLM endpoint;
- repair and test-generation paths hard-code 1,024-token caps in several places;
- API helpers allow up to 40 retries;
- repair post-processing contains `eval()` on model-derived text;
- observability is not sufficient for the BenchMe inference-record contract;
- its reproduction-test generation would create a new information treatment and cannot be mixed silently with BenchMe's hidden oracle.

Agentless's architecture is still useful. A future BenchMe treatment should skip file localization because the original alternate contract already names the target file, run one line/function localization sample, produce at most two repair candidates, validate only against pre-existing parent tests, and keep the hidden task oracle external. That would be an **Agentless-adapted BenchMe workflow**, not an unchanged upstream run.

### Qwen3.8 serving and agent behavior

- Official model card: <https://huggingface.co/Qwen/Qwen3.8-27B/blob/main/README.md>
- Official serving repository: <https://github.com/QwenLM/Qwen3.8>

The model card says thinking is enabled by default, supports per-request disabling, and recommends the existing non-thinking sampling recipe. It also warns that lower reasoning can increase repeated work in multi-turn agent tasks. Existing BenchMe evidence remains more directly relevant to the first gate: non-thinking produced 9/9 structurally eligible direct outputs while the thinking arm produced 8/9, used about 3.09 times as many completion tokens, and had one length failure. Therefore the first DSH treatment stays non-thinking. A thinking DSH treatment is a later, separately preregistered experiment, not an outcome-conditioned retry.

## Treatment comparison

| Property | DeepSeek Harness | Agentless | Failed custom controller |
|---|---|---|---|
| Control style | Multi-turn agent loop | Fixed staged workflow | Exactly two model requests |
| File exploration | Native shell/editor | Prompt-produced localization | One controller-provided target read |
| Test feedback | Agent may run parent tests | Validation stage runs selected/generated tests | None during generation |
| Edit protocol | Native file editing | Text patch sampling | Custom line-edit tools |
| Iteration | Until completion or external cap | Fixed sample counts | No repair turn |
| Upstream readiness | New developer preview | Old SWE-bench-specific research code | BenchMe-specific but quality failed |
| BenchMe adaptation | Configuration, isolation, evidence wrapper | Material workflow rewrite | More controller redesign |

## Recommended first experiment

Run a **DeepSeek Harness matched comparative case study** before any Agentless implementation:

1. Pin DSH `0.1.1-rc.2` and record its package integrity and source commit.
2. Use native tool presentation, a shell plus `str_replace_editor`, serial tool calls, Qwen non-thinking, no DSH retries, and a hard external wall-clock limit.
3. Run DSH inside a disposable Linux container on Lambda. Give it only a copied buggy-parent repository with no `.git`, no task test patch, no oracle, no reference diff, no credentials, and no internet route. Put it on an internal Docker network shared only with the vLLM container.
4. Let it read the parent repository and run tests that already existed at the parent. Only the named source file may survive as a modification; test edits and all other edits are recorded and rejected.
5. Run one synthetic development tripwire. If it passes, run the already-matched shortest/lower-median/longest three-case panel exactly once, serially.
6. Preserve the DSH transcript, workspace before/after hashes, diff, test commands/results, timing, token usage, model/harness identity, and all unavailable metrics as explicit `null`.

This is a harness-level comparison, not a base-model comparison: DSH changes prompt framing, available context, tools, and feedback. That is intentional because the product goal is the best deployable pipeline.

## Gate and next decision

The first DSH panel passes only if all three outputs are syntactically valid, applicable, and modify no forbidden path, and at least two of three are substantively correct under external adjudication. Report latency and cost separately; do not hide a quality pass that is operationally too slow.

If DSH fails:

- a tool-transport/profile/isolation failure is an apparatus result and may receive one tests-first apparatus fix followed by a fresh versioned synthetic tripwire;
- a completed but poor patch is model+harness evidence and is never regenerated under the same identity;
- the next architecture decision is between a Qwen Code bounded treatment and the separately specified Agentless-adapted treatment. Upstream Agentless should not be imported wholesale.

