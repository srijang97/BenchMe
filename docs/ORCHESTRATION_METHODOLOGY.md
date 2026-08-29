# Orchestration methodology - how development is run on BenchMe

**Established**: 2026-08-14 - **By**: founder, encoded by `codex agent 1` (claude-opus-5 via Codex/OpenCodex)
**Status**: standing operating rules. Adds to `docs/AGENTS_LOG.md`'s standing rules.

Every capability claim below was verified live on 2026-08-14 rather than read off
documentation. Where a probe contradicted the documentation, the probe is recorded and
the documentation is flagged. This is the same discipline the project applies to pytest:
measure the tool's actual behaviour before designing around it.

---

## 1. Division of labour

**The orchestrator (this role, Opus 5) does not write code.** It plans, decomposes,
delegates, reviews returned findings, integrates, and decides. Writing implementation code
in the orchestrator context burns the most expensive tokens in the system on the task least
deserving of them.

What the orchestrator keeps:

- reading and reconciling controlling docs, deciding what the work *is*;
- decomposition into disjoint, self-contained units of work;
- adjudicating returned work against the spec and against the status discipline;
- anything requiring Contested/Superseded judgement - deciding an earlier conclusion was wrong;
- the final answer to the founder.

Always delegated: implementation, mechanical measurement, test writing, code review,
literature/API research, log and data trawls.

**Frugality is a first-class constraint.** Multiple projects share a budget; no single
project may monopolise it. Delegating to a cheap fast model is the default, not the fallback.

---

## 2. Two delegation mechanisms

| | subagents (`multi_agent_v1__*`) | Codex threads (`codex_app__*`) |
|---|---|---|
| for | quick bounded tasks, code review, research, measurement | long/complex implementation, multi-step research |
| lifetime | minutes; closed when done | hours/days; archived when done |
| visibility | in-chat, not in the sidebar | a real task the founder can open and read |
| control | `send_input`, `wait_agent`, `close_agent`, `resume_agent` | `send_message_to_thread`, `wait_threads`, `read_thread`, `set_thread_archived` |
| concurrency | **6** (`max_threads` in `~/.codex/config.toml`) | separate cap; wait on <=8 at once |
| context | `fork_context: true` forks full history; default is prompt-only | fresh thread in the project |

**Rule of thumb**: if the founder would want to watch it or return to it, it is a thread.
If it returns one answer and dies, it is a subagent.

Both are massively parallelisable and should be. Independent work dispatched in one round
is the largest speed lever available.

### Verified mechanics

- **`multi_agent_v1` is the active surface**; `multi_agent_v2` is disabled. This matters: a
  prior repair established that V2 fails to dispatch cross-provider routed models while V1
  succeeds. Do not enable V2 without re-verifying routing.
- **Concurrency is 6, and a completed agent still holds its slot until closed.** Always
  `close_agent`. Budget slots before a wide fan-out.
- `wait_agent` takes multiple ids and returns on the *first* to finish; loop for the rest.
- A finished agent also fires a notification, so a fan-out needs no babysitting - dispatch,
  do other work, collect.
- **`create_thread` is non-blocking** and may return `clientThreadId` (worktree still
  building) instead of `threadId`. Only `threadId` may be passed onward.
- BenchMe `projectId` is `local-0ad24c6ecde069841666091ed9621840`, `isGitRepository: true`
  -> default to a **worktree** environment for thread work.

---

## 3. Model policy

**Never use Anthropic or OpenAI models for delegated work.** Those are the expensive seats
and the orchestrator already occupies one.

Approved delegation models, by exact spawn id:

| model | spawn `model` value | use for |
|---|---|---|
| Muse Spark 1.2 Contributor | `command-code/meta-muse-spark-1.2-contributor` | implementation, review |
| DeepSeek V4 Flash | `command-code/deepseek-deepseek-v4-flash` | implementation, review, research |
| Gemini 3.6 Flash | `google-antigravity/gemini-3.6-flash` | fast measurement, research, wide fan-out |

**Gemini through Antigravity only - never through Command Code.** Founder's explicit
instruction, 2026-08-14. `command-code/google-gemini-3.7-flash` exists and admits
successfully; it is **out of policy**. Antigravity's Gemini line currently tops out at
3.6 Flash, so **3.7 is unavailable under this policy** despite being in the catalog.

Also permitted if a specific need arises, via Command Code or opencode-go: Kimi K3,
Qwen3.8 Max, GLM 5.2, Grok 4.5/4.6, MiniMax, MiMo. The seven-seat council across five labs
(`scripts/ask-model.sh`) remains the mechanism for contested decisions.

### The id-format trap - measured, not assumed

The catalog and the live router disagree on id format, and only the catalog form works:

```
catalog / spawn_agent  OK    command-code/google-gemini-3.7-flash
live /v1/models        FAIL  command-code/google/gemini-3.7-flash
                             -> "Unknown model ... for spawn_agent"
```

**Take spawn ids from `~/.codex/opencodex-catalog.json`** - never from the router's
`/v1/models`, and never from the five models `spawn_agent`'s own description advertises,
which is incomplete and omits every routed model that in fact works.

### Verifying a model is really being used

**Self-report is a contaminated instrument.** The harness instructs every spawned agent to
identify as `claude-opus-5`, so "what model are you?" returns `claude-opus-5` regardless of
backend - measured on all four routed models on 2026-08-14. Confirm routing by
*behavioural* evidence (a real tool call in the workspace) or provider-side attribution,
never the model's word.

---

## 4. All development goes through superpowers

No exceptions, for anything non-trivial:

1. **`brainstorming`** -> spec in `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md`
2. **`writing-plans`** -> plan in `docs/superpowers/plans/`, real code in every step, no placeholders
3. **`subagent-driven-development`** -> fresh subagent per task, spec-compliance *and* quality
   review after each, ledger in `.superpowers/sdd/<plan>/progress.md`, whole-branch review at the end
4. **`finishing-a-development-branch`** -> verify, present integration options, founder chooses

Used in place, not optionally: `test-driven-development` before implementation,
`systematic-debugging` on unexpected behaviour, `verification-before-completion` before any
"done" claim, `requesting-code-review` / `receiving-code-review` around reviews,
`using-git-worktrees` for isolation.

**The reviews are not ceremony.** The whole-branch review of the classifier work found three
Critical defects the per-task reviews had missed.

---

## 5. Writing a delegated task

- **Disjoint write sets.** Each parallel worker owns named files. Overlap is how parallel
  work destroys itself.
- **Tell every worker it is not alone in the codebase**, must not revert others' edits, and
  must accommodate them.
- **State ownership explicitly** - which files, which responsibility.
- **Require the changed file paths** in the final answer.
- **Carry the status discipline into the prompt.** A worker that does not know `apparatus`
  from `rejected:*` will blur them. Paste the four-status table when the task touches verdicts.
- **Never delegate the immediate blocking step.** Delegate sidecar work; keep the critical
  path local.
- **Do not delegate reading a skill's `SKILL.md`.** The orchestrator reads its own instructions.
- Forbid `screener/metrics.py` and `screener/tierb.py` edits in any prompt going near the
  screener - shared with merged code.

---

## 6. Trust and verification of returned work

Delegated output is **evidence to be checked, not a result to be accepted.**

Measured 2026-08-14: three independent models (Gemini 3.6 Flash, Muse Spark, DeepSeek V4
Flash) were asked to count the lines of `miner/adjudicate.py`. All three returned **451**.
The orchestrator had asserted 397 from memory, and a PowerShell `Measure-Object -Line`
returned **401**. Ground truth by byte-level newline count is **451** - the subagents were
right and both orchestrator numbers were wrong.

Two lessons, pointing opposite ways, which is why both are recorded:

1. **Cheap models are not weak.** Unanimous agreement across three independent backends is
   real evidence.
2. **The orchestrator's own casual numbers are the least reliable input in the system.**
   `Measure-Object -Line` disagrees with a byte-level count on this file; never print a
   number from a convenience command without checking what it counts. Same defect class as
   `import_block_kind`.

Corollary: **agreement is evidence, not proof.** Three models sharing a wrong prior would
agree just as loudly. Check against the artefact when the number is load-bearing.

---

## 7. Thread lifecycle

1. `create_thread` into the BenchMe project, worktree environment, **named for the work**
   (`set_thread_title` if the default is vague).
2. Prompt carries: the task, the owned files, the four-status discipline if relevant, the
   superpowers stage it must run, and the instruction to report changed paths.
3. `wait_threads` with `timeoutMs: 0` for a snapshot, or a bounded wait across up to 8
   targets. Commentary never wakes the wait; keep cursors current so final text is not
   re-delivered.
4. Check in, correct course with `send_message_to_thread`, review the diff.
5. `set_thread_archived` once integrated and no longer needed.

Do not narrate unchanged snapshots. Do report raw outputs continuously and stage long runs
with checkpoints - `CLAUDE_AGENT_2_HANDOFF.md` section 18.

---

## 8. Environment facts verified 2026-08-14

- Codex model is `anthropic/claude-opus-5` via the OpenCodex proxy at `127.0.0.1:10100`.
- Catalog `~/.codex/opencodex-catalog.json` lists 52 models; the live proxy lists 53.
- `max_threads = 6`; `multi_agent_v2` disabled; `sandbox_mode = danger-full-access`;
  `approval_policy = never`.
- The router log's last line records a prior exit (`code=3221225786`) but the proxy is
  **currently healthy** - `/v1/models` returns HTTP 200. Check liveness, not the log tail.
- **The Docker daemon is not running.** `docker --version` works; the named pipe does not
  answer. Any miner work needing containers must start it first.
