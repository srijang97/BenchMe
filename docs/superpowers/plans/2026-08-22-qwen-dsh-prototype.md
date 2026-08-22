# Qwen DeepSeek Harness Bounded Prototype Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and run one bounded, auditable DeepSeek Harness treatment that asks Qwen3.8-27B to generate alternates on a synthetic tripwire and the frozen three-case comparison panel.

**Architecture:** A small Python controller builds immutable case plans, stages buggy-parent workspaces, invokes a pinned DSH headless container through a narrow shell boundary, parses the append-only DSH session log, and audits the resulting diff. DSH itself supplies the multi-turn coding loop; an external disposable container supplies the real security boundary. Agentless remains a documented, unimplemented fallback.

**Tech Stack:** Python 3.14 controller/tests, pytest, Git archive, Docker on Lambda ARM64, Node.js 24, `@deepseek-ai/dsh@0.1.1-rc.2`, vLLM 0.27.1, Qwen/Qwen3.8-27B BF16.

## Global Constraints

- Work only in `C:\Users\Srijan\Documents\BenchMe\.worktrees\qwen-dsh-prototype` on `codex/qwen-dsh-prototype`.
- Start from commit `76d4e121ef01a4cbda85c731f2583c3e4e347cc9` and preserve other branches/worktrees.
- Use TDD: every production behavior needs a focused failing test before implementation.
- Run only `miner/tests/test_deepseek_harness.py` plus directly adjacent Qwen/experiment tests. Do not run the full miner suite.
- Never modify `screener/metrics.py`, `screener/tierb.py`, `miner/out/validated.jsonl`, historical experiment artifacts, or the abandoned custom-controller branch.
- No model call occurs before the panel, profile, controller, focused tests, and preregistration are committed.
- No model sees the reference diff, task test patch, oracle IDs, hidden verifier output, prior generation, `.git`, credentials, or public internet.
- Completed model outcomes are immutable and never retried, resumed, overwritten, or selectively regenerated.
- The only live sequence authorized here is one synthetic non-thinking tripwire followed, on pass, by one serial three-case alternate panel. No semantic, thinking, concurrency, or 30-capsule run.
- DSH identity is `@deepseek-ai/dsh@0.1.1-rc.2`, source reference `b150a551b8d465e31e418e1b2eaf5e79bbb7d28e`.
- Model identity is `Qwen/Qwen3.8-27B@1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0`, BF16, vLLM 0.27.1, alias `benchme-qwen3.8-27b-bf16`.
- Runtime is native tools, shell plus `str_replace_editor`, serial tool calls, thinking disabled, DSH retries 0, 8,192 tokens per response, 900 seconds per case.
- Keep telemetry disabled; preserve raw local DSH JSONL instead.
- Push, PR, merge, and Lambda VM termination are not authorized.

---

### Task 1: Deterministic panel, prompt, and immutable case planning

**Files:**
- Create: `miner/deepseek_harness.py`
- Create: `miner/tests/test_deepseek_harness.py`
- Create: `docs/miner/2026-08-22-qwen-dsh-alternate-panel.json`
- Modify: `docs/AGENTS_LOG.md`

**Interfaces:**
- Produces `DshCase`, `DshRunPlan`, `load_dsh_panel()`, `render_alternate_task()`, `build_run_plan()`, and the `plan` CLI.
- Consumes existing `miner.experiment.validate_experiment_id`, `canonical_sha256`, the committed pilot capsule/alternate-spec files, and the canonical Pydantic checkout supplied by CLI.
- `plan` is read-only: it prints canonical JSON and makes no directories, network calls, SSH calls, Docker calls, or model calls.

- [ ] **Step 1: Write the failing panel and prompt tests**

Add tests equivalent to:

```python
def test_panel_is_exact_three_case_matched_comparison():
    cases = load_dsh_panel(PANEL)
    assert [(c.slot, c.capsule_sha, c.parent_sha, c.target_path) for c in cases] == [
        ("shortest", "05bc5da8b40540eee8491ec5e81622b36f7db12f", "a187a65467a588ccc00761d80f325b45381ca819", "pydantic/_internal/_typing_extra.py"),
        ("lower_median", "332eac4beb9f620fe8b13dc1aa59ef59ac5c67ae", "4541142df5e0b007bdac976aaca7b2f6007d67e0", "pydantic/fields.py"),
        ("longest", "061e62ca0900a6d7c09d280792f6532192c06921", "2fd2e7863294e32bafba87f71787a1fe7dabdbe6", "pydantic/json_schema.py"),
    ]

def test_agent_prompt_contains_only_allowed_task_facts():
    prompt = render_alternate_task(load_dsh_panel(PANEL)[0])
    assert "COMMIT SUBJECT:" in prompt
    assert "REQUIRED BEHAVIOUR:" in prompt
    assert "pydantic/_internal/_typing_extra.py" in prompt
    assert "reference diff" not in prompt.lower()
    assert "oracle" not in prompt.lower()
    assert "test_safe_get_annotations_from_dict" not in prompt
    assert "Modify only" in prompt
```

- [ ] **Step 2: Verify RED**

Run:

```powershell
python -m pytest miner/tests/test_deepseek_harness.py -q
```

Expected: collection/import failure because `miner.deepseek_harness` and the panel do not exist.

- [ ] **Step 3: Add the exact committed panel**

Create schema version 1 with exactly the three case identities in the test. Each row must also contain:

- quarter (`2026Q3`, `2024Q1`, `2024Q3` respectively);
- subject and frozen behavioral specification from `docs/miner/2026-08-19-qwen-paired-alternate-specs.json`;
- source prompt SHA and target-before SHA from the preserved custom-controller `panel.json` evidence;
- source files and their SHA-256 values;
- `comparison_status: matched_case_study_not_fresh_holdout`.

The outer document records the exact order and its own canonical `panel_sha256`. Do not copy absolute paths from the abandoned worktree.

- [ ] **Step 4: Implement the pure planning API**

Use these exact shapes:

```python
@dataclass(frozen=True)
class DshCase:
    slot: str
    capsule_sha: str
    parent_sha: str
    quarter: str
    subject: str
    behavior_spec: str
    target_path: str
    target_before_sha256: str
    source_prompt_sha256: str

@dataclass(frozen=True)
class DshRunPlan:
    experiment_id: str
    case_id: str
    dsh_task_prompt: str
    dsh_task_prompt_sha256: str
    workspace_parent_sha: str
    allowed_write_paths: tuple[str, ...]
    wall_timeout_seconds: int
    max_response_tokens: int
```

`load_dsh_panel()` must reject duplicate keys, extra/missing keys, wrong order, bad SHA values, source-file hash drift, and a wrong inner panel hash. `build_run_plan()` permits only the named target path, freezes 900/8192, and derives a unique case ID from experiment ID + slot + capsule + DSH prompt hash.

- [ ] **Step 5: Add a dry `plan` CLI and prove zero side effects**

The exact surface is:

```powershell
python -m miner.deepseek_harness plan `
  --panel docs/miner/2026-08-22-qwen-dsh-alternate-panel.json `
  --experiment-id qwen38-dsh-alternate-3case-v1 `
  --repo C:\Users\Srijan\Documents\BenchMe\screener\work\pydantic
```

Test with monkeypatched `subprocess.run`, socket/network entry points, and write methods that raise. Assert canonical JSON is printed and no forbidden function is called.

- [ ] **Step 6: Verify GREEN and commit preregistration**

Run:

```powershell
python -m pytest miner/tests/test_deepseek_harness.py -q
python -m miner.deepseek_harness plan --panel docs/miner/2026-08-22-qwen-dsh-alternate-panel.json --experiment-id qwen38-dsh-alternate-3case-v1 --repo C:\Users\Srijan\Documents\BenchMe\screener\work\pydantic
git diff --check
```

Commit only the Task 1 paths with message:

```text
test(miner): preregister bounded Qwen DSH panel
```

---

### Task 2: Pinned DSH profile, external container boundary, and evidence parser

**Files:**
- Modify: `miner/deepseek_harness.py`
- Modify: `miner/tests/test_deepseek_harness.py`
- Create: `ops/dsh/Dockerfile`
- Create: `ops/dsh/benchme.cordis.patch.yml`
- Create: `ops/dsh/run_case.sh`
- Create: `docs/miner/qwen-dsh-runbook.md`
- Create: `docs/miner/qwen-dsh-development-ledger.md`
- Modify: `docs/AGENTS_LOG.md`

**Interfaces:**
- Produces `stage_parent_workspace()`, `parse_dsh_session()`, `audit_workspace_diff()`, `DshTelemetry`, and `audit` CLI.
- `ops/dsh/run_case.sh` consumes one staged workspace, one prompt file, one output directory, one quarter/test-base image, and the internal vLLM network name.
- The controller never parses assistant prose as an edit. The filesystem diff is authoritative.

- [ ] **Step 1: Write failing isolation/profile tests**

Tests must read the real profile/script/Dockerfile and assert:

```python
assert "@deepseek-ai/dsh@0.1.1-rc.2" in dockerfile
assert "maxParallelToolCalls: 1" in profile
assert "thinkingFormat: qwen-chat-template" in profile
assert "enable_thinking" in profile
assert "compression: none" in profile
assert "packChunks: false" in profile
assert "DSH_TELEMETRY_DISABLED" in script
assert "--network" in script and "--network=host" not in script
assert "--cap-drop=ALL" in script
assert "no-new-privileges" in script
assert "--read-only" in script
assert "docker.sock" not in script
assert "--pids-limit" in script and "--memory" in script
assert "timeout" in script
```

Also assert the profile disables every model-facing tool except one shell tool and `tool-str-replace-editor`, configures the custom OpenAI-compatible route, sets retry count to zero, sets the model default to the served alias, and keeps web/subagents/skills/workflows/goals/todo/jobs disabled.

- [ ] **Step 2: Verify RED**

Run the focused test file and confirm failures name the absent files/functions.

- [ ] **Step 3: Build the pinned image/profile**

The Dockerfile must use Node `24` on ARM64, install the exact DSH package during image build, record the npm lock/integrity, and not run `npx` at case time. It may extend a capsule-compatible test image or copy the Node/DSH layer into it. Runtime package installation is forbidden.

The profile must:

- point `llm-pi-ai` to the internal vLLM URL with protocol `openai-completions`;
- set `supportsDeveloperRole: false`, `maxTokensField: max_tokens`, `thinkingFormat: qwen-chat-template`, and `chatTemplateKwargs.enable_thinking`;
- declare only the `off` reasoning effort and force non-thinking;
- use raw one-event-per-line session persistence;
- keep native tools with serial execution;
- use a complete fixed system prompt that adds no solution clues.

- [ ] **Step 4: Implement deterministic workspace staging and diff audit**

`stage_parent_workspace(repo, parent_sha, destination)` must export tracked bytes from the exact parent without `.git`; refuse a nonempty destination; hash every staged file; verify the target file hash against the panel; and write no oracle/test-patch artifact.

`audit_workspace_diff(before_manifest, workspace, allowed_write_paths)` returns:

```python
@dataclass(frozen=True)
class WorkspaceAudit:
    changed_paths: tuple[str, ...]
    forbidden_changed_paths: tuple[str, ...]
    target_diff: str
    target_diff_sha256: str | None
    syntax_valid: bool
    nonempty: bool
```

It must detect added/deleted/symlinked files and reject any changed path outside the exact target. Tests cover a target-only edit, test edit, second-source edit, deletion, symlink, no-change, and syntax error.

- [ ] **Step 5: Implement raw DSH session parsing**

Parse the raw JSONL without mutating it. Return explicit measured/null fields:

```python
@dataclass(frozen=True)
class DshTelemetry:
    session_id: str
    model_requests: int
    tool_calls: int
    tool_names: tuple[str, ...]
    prompt_tokens: int | None
    reasoning_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    ttft_ms: tuple[float | None, ...]
    total_latency_ms: float | None
    finish_reasons: tuple[str | None, ...]
    retries: int
    provider_request_ids: tuple[str | None, ...]
    queue_time_ms: tuple[float | None, ...]
```

Use event timestamps for client-derived TTFT and total latency only when the corresponding events exist. Never infer server queue time or provider IDs. Reject duplicate/non-contiguous sequence numbers, multiple transcripts, a missing terminal turn, compressed logs, or unknown schema before claiming a completed case.

- [ ] **Step 6: Implement the one-case container runner**

`run_case.sh` must be strict (`set -euo pipefail`), create or reuse one `--internal` Docker network, attach the existing stopped/started vLLM container by name, and launch a fresh DSH container. Mount only the staged workspace and case evidence directories. The prompt is passed as a file or exact argv value without shell evaluation. On timeout/nonzero exit, retain workspace/session/stdout/stderr and return nonzero. Never resume a DSH session.

The script must not start a model call when the profile dump, image identity, source workspace hash, or output-directory exclusivity gate fails.

- [ ] **Step 7: Verify focused tests and commit apparatus**

Run:

```powershell
python -m pytest miner/tests/test_deepseek_harness.py miner/tests/test_experiment.py -q
python -m py_compile miner/deepseek_harness.py
git diff --check
```

Do not run the full suite. Commit Task 2 paths with message:

```text
feat(miner): add bounded DeepSeek Harness prototype
```

---

### Task 3: One synthetic tripwire and one matched three-case live gate

**Files:**
- Modify: `docs/miner/qwen-dsh-development-ledger.md`
- Modify: `docs/AGENTS_LOG.md`
- Runtime only: ignored experiment artifacts under a fresh `miner/out/inference/<experiment-id>/`

**Interfaces:**
- Consumes the committed Task 1 panel and Task 2 apparatus without code/config/prompt changes after the first real-case outcome.
- Produces an immutable audit JSON/Markdown and a concise founder-facing result.

- [ ] **Step 1: Verify clean committed pre-call state**

Record HEAD, `git status --short`, panel/profile/Dockerfile/script hashes, DSH package integrity, model/server identities, and absence of all intended experiment IDs. Stop if an ID already exists.

- [ ] **Step 2: Build/cache DSH and test environments on Lambda**

Use `ubuntu@192.222.50.160` and the existing dedicated SSH key. Read-only inspect first. Build the DSH Node layer once. For each required Pydantic quarter (`2026Q3`, `2024Q1`, `2024Q3`), reuse an exact existing BenchMe test image if present; otherwise build the smallest capsule-compatible image using the existing quarter environment logic. Runtime images must contain test dependencies and the exact `pydantic-core` pin but must import Pydantic from the staged workspace.

Run `dsh --profile headless --patch ... --dump-config` inside the image with no task argument and preserve the dump. Verify only the intended tools/routes are active before starting vLLM.

- [ ] **Step 3: Run one fresh synthetic tripwire**

Use a new experiment ID `qwen38-dsh-synthetic-tripwire-v1`. The synthetic repository contains one small Python module and existing tests; the prompt asks for one unambiguous edit. Run once.

Pass requires:

- one terminal completed DSH session;
- at least one file-inspection action, one edit action, and one check/test action;
- exact expected target-only diff;
- tests pass;
- no forbidden edit/network/credential exposure;
- complete transcript and telemetry audit.

If it fails before a model outcome due a bounded apparatus bug, preserve the ID and artifacts, add one focused regression, make the smallest fix, commit it, and use a fresh tripwire ID. If Qwen completes with a wrong edit or tool strategy, do not repair/tune/retry; stop the live gate and report model+harness failure.

- [ ] **Step 4: Freeze and run the three cases exactly once**

Only after tripwire pass, create `qwen38-dsh-alternate-3case-v1`. Run cases serially in committed panel order. No prompt/profile/sampling/tool/budget changes and no outcome-conditioned continuation. Preserve each case before starting the next.

- [ ] **Step 5: Stop live services before evaluation**

Stop/remove DSH case containers, detach/remove the internal network when unused, and stop `benchme-qwen38`. Do not terminate the Lambda VM. Fetch immutable evidence locally and verify hashes.

- [ ] **Step 6: Apply external gates and compare**

For every case, compute syntax/applicability/forbidden-path results, run the existing BenchMe patch runner with hidden oracle material outside the agent-visible workspace, and adjudicate substantive correctness. Compare against:

- the failed custom-controller run `qwen38-agentic-alternate-heldout-3case-v2`;
- available direct Qwen evidence, clearly marking non-identical case joins;
- available Claude alternate evidence, clearly marking missing per-request telemetry.

Report exact denominators, output tokens, model calls, tool calls, retries, wall time, TTFT, warm Lambda cost, successful alternates/hour, and null/unavailable metrics.

- [ ] **Step 7: Gate and final verification**

Pass requires 3/3 mechanically valid target-only patches and at least 2/3 substantively correct. A fail is still a completed experiment, not an apparatus excuse.

Run the focused test file again, `py_compile`, `git diff --check`, and inspect every changed path plus every runtime artifact hash. Append the final ledger/log entries and commit documentation only after evidence is complete.

Use one focused Luna/Gemini read-only final review of production code and experiment evidence. Fix only a concrete Critical/Important apparatus defect in one bounded wave; never regenerate a consumed outcome. Do not run a full suite or another review wave.

