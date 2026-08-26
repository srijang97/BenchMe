# BenchMe Agent Guidance

## Subagent Dev Guidelines

The controlling agent remains the architect and final decision-maker. It owns the plan, integration, verification, and scientific boundaries even when work is delegated.

### Choose the right delegation surface

- Use a **Codex project thread** for a long-running or multi-stage outcome that should stay visible, inspectable, and resumable. Prefer an isolated worktree when it may edit code.
- Use a **temporary subagent** for a quick, bounded investigation, review, test run, or small patch with a clearly disjoint write scope.
- Parallelize independent read-only work freely. Do not run parallel writers against overlapping files or shared live state.
- Keep urgent, tightly coupled, or architecture-critical work in the controlling thread.

### Name and scope delegated work

- Name every new project thread `Codex Agent <N> - Task <M> <short task name>`.
- Give every delegate: the objective, absolute workspace, branch, exact read/write ownership, applicable constraints, required evidence, and completion contract.
- One delegate owns one outcome. Do not duplicate work merely to balance model usage.
- Preserve existing edits and artifacts. Delegates must not revert other agents or mutate out-of-scope files.

### Allowed development models

- Use only these two models for offloaded development work:
  - `gpt-5.6-luna` with `max` reasoning at standard speed.
  - `google-antigravity/gemini-3.7-flash` with `high` reasoning.
- Never use GPT-5.6 Sol or Terra for offloaded work.
- Alternate eligible delegated tasks between Luna and Gemini so completed dispatch counts differ by no more than one. Balance by task count, not duplicated effort.
- If the required provider route is unavailable or produces malformed output, stop that delegate and let the controller take over or use the next allowed model. Never silently substitute a disallowed model.

### Controller duties

- Inspect delegated diffs, files, commands, and test evidence before accepting any claim.
- Interrupt a delegate after two repeated failures with no new evidence, obvious scope drift, malformed output, or a suboptimal loop. Narrow the task, correct it, or finish the blocking part directly.
- Keep the critical path moving while delegates handle non-overlapping work.
- Close temporary subagents after their result is captured. Keep project threads visible until their work is integrated; archive rather than delete completed threads.
- Follow stricter task-specific safety, experiment, credential, and provenance rules whenever they apply.
