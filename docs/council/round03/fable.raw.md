2026-08-14T17:27:20.957595Z ERROR codex_core_skills::service: failed to install system skills: io error while remove existing system skills dir: Access is denied. (os error 5)
2026-08-14T17:27:21.041851Z  WARN codex_protocol::openai_models: Model personality requested but model_messages is missing, falling back to base instructions. model=anthropic/claude-fable-5 personality=pragmatic
2026-08-14T17:27:21.071997Z  WARN codex_core::shell_snapshot: Failed to create shell snapshot for powershell: Shell snapshot not supported yet for PowerShell
OpenAI Codex v0.144.2
--------
workdir: C:\Users\Srijan\Documents\BenchMe
model: anthropic/claude-fable-5
provider: openai
approval: never
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a00150-64d2-7252-a3cc-997337f3e985
--------
user
# Council round 3 - how should oracle strengthening be architected?

You are one member of a council advising a solo technical founder. Other members are
different frontier models from different labs. Your answer will be synthesised by a chair.
Disagreement is useful; do not hedge toward the middle. State your strongest objection to
your OWN position, and what evidence would change your mind.

---

## 1. The project

**BenchMe** builds a private, execution-verified regression suite that gates changes to a
customer's AI coding-agent stack. The scored unit is never a model; it is the whole
configuration: task, repo state, model, harness, prompt, context, tools, permissions,
budget, environment, verifier, trial.

A **capsule** is one evaluation task mined from a repository's real history:

1. Find a commit that changed both source and tests.
2. Check out its **parent**.
3. Apply only the commit's **test changes** - the new tests exist without the fix.
4. Run the touched tests. They should fail.
5. Apply the commit's **code changes** - the genuine upstream fix.
6. Run again. They should now pass.

A test that goes fail->pass is the capsule's oracle, its **fail-to-pass** set.

## 2. Where the project actually stands

- Corpus repo `pydantic`, chosen by measurement from 18 candidates.
- **402 validated capsules** across 13 quarters (2023Q3-2026Q3), from 691 candidate pairs,
  all anchored to their own quarter's frozen lockfile.
- Denominators, stated because this codebase has carried two meanings of "adjudicated":
  `not_minable = 92` (never entered a container), `attempted = 599`, `adjudicated = 506`
  (attempted minus 49 apparatus minus 44 error), `validated = 402` = 79.4% of adjudicated.
  Against all commits in range it is 14.18%, versus a published honest yield of 2.2%.
- **63% of capsules have a single-test oracle.** One capsule has 115 fail-to-pass tests.
- `rejected:unstable` is 0 across all 402: every capsule reaching pass 2 reproduced its
  transition on an independent rerun. The determinism check has therefore **never fired
  negatively** - unproven, not proven.

## 3. The problem this round must solve

**No oracle-strength control has ever run.** No mutation testing, no alternate
implementation, no near-miss probe. We have 402 capsules and **zero evidence that any
oracle rejects a wrong patch.**

Against that, our own sourced research file records:

- **STING** (arXiv 2604.01518): mutation testing on SWE-bench Verified found **77.0% of
  instances (385 of 500) accept at least one wrong patch** that still passes the tests,
  across 2,124 variants. Re-scoring ten repair agents against strengthened suites dropped
  resolve rates by **4.2 to 9.0 percentage points**.
- **OpenAI's audit**: **at least 59.4% of examined SWE-bench Verified problems have flawed
  tests** - 35.5% *narrow* (enforcing implementation details, so a correct answer is marked
  wrong) and 18.8% *wide*. OpenAI stopped using the benchmark as a result.
- **PatchDiff** (arXiv 2503.15223): **7.8% of patches marked correct fail the full developer
  suite**; of patches diverging behaviourally from the reference, **46.8% were legitimate
  alternative implementations**.
- **ISSTA 2026** (arXiv 2607.22880): coverage and mutation scores give reliable cross-model
  signal in the *regression* setting but are **not reliable indicators when the goal is
  exposing defects in buggy code**. Capsule hardening sits between the two cases.

**These two failure modes pull in opposite directions and no published method satisfies
both at once.** Hardening tests to kill mutants makes them stricter, which increases false
rejection of valid alternatives - manufacturing exactly the defect OpenAI deprecated the
benchmark for.

## 4. Binding constraints from earlier councils

Round 1, unanimous, reaffirmed in round 2:

- **Mutation survival is a reported diagnostic and NEVER a gate.**
- **No LLM judge decides solved/unsolved.**
- An implementation-sensitive oracle measures style rather than capability.

Round 2, 7-0: **failure kind labels a capsule, it does not gate one.** Gate on execution
integrity (pytest `<failure>` vs `<error>`), label everything else. Alternate
implementations are **sampled, stratified by failure label** rather than authored
universally - a random sample cannot certify a label it never touches.

Round 2 also recorded a reservation the chair did not resolve, from the two seats holding
at medium confidence: *labels only protect the corpus if someone acts on them, and a solo
founder may never run the audit, in which case "label" degenerates to "admit everything".*

## 5. Operational reality

- Solo founder. Compute is local Docker on one Windows machine. Containers run
  `--network none` as uid 1000. One quarter image per repo-quarter; building one takes
  minutes.
- The miner is mature: pure adjudicator, 182 unit tests, a pytest reporter plugin that
  yields node ids, execution phase and untruncated messages.
- **What does NOT exist**: any ability to take a finished capsule and re-run it against an
  arbitrary patch. Everything so far runs commit-parent-plus-test-patch, then the real fix.
- The first experiment holds the harness fixed and varies **model tier**, measuring **cost
  per solved task**. MDE is about 12.5 points at 30 tasks x k=5, so effects smaller than
  that are `indistinguishable`. The experiment needs 30-40 capsules, not 402.
- A just-completed measurement re-derived the 30 `rejected:base_import_blocked` candidates:
  **27 of 30 are `missing_symbol`** - the test imports a name the fix adds - which makes a
  stub probe (declare the name, implement nothing) mechanical for that class.

## 6. The questions

Answer all six. Be concrete and decisive. Brevity is valued over completeness.

**Q1. Sequencing.** Three controls are candidates: (a) **mutation** - damage the real fix,
check the oracle catches it; (b) **stub/near-miss** - for the 27 `missing_symbol` rejects,
declare the name and implement nothing; (c) **alternate implementation** - a different but
correct fix that must also pass. Which runs FIRST and why? Does the answer change given
that (b) applies only to REJECTED candidates while (a) and (c) apply to the 402 we intend
to use?

**Q2. Mutation generation without an LLM judge.** Round 1 forbids an LLM deciding
solved/unsolved, but does not obviously forbid an LLM *generating* mutants that execution
then adjudicates. Should mutants be (i) operator-based only (flip comparisons, alter
constants, invert conditions), (ii) LLM-generated semantic mutants adjudicated by
execution, or (iii) both, reported separately? Where exactly is the line that keeps a model
out of the verdict?

**Q3. Scope. This is the cost question.** Mutation testing all 402 capsules is expensive.
Options: full corpus; a stratified sample; or only the 30-40 destined for the experiment.
Which, and what is the stratification key - failure label, oracle size, subsystem, quarter?
Note 63% have a single-test oracle.

**Q4. What the number means, and the trap.** Suppose we measure that X% of our capsules
admit a surviving wrong patch. Given ISSTA 2026 says mutation score is unreliable for
defect-exposure settings, **what is that number actually evidence of**, and what must never
be claimed from it? How should it be reported next to the published 77% without implying a
comparison that is not sound?

**Q5. The degenerate-label risk.** Round 2 recorded that labels only protect the corpus if
someone acts on them. If a capsule survives every mutant - its oracle catches nothing -
what happens to it? It cannot be auto-deleted (mutation is never a gate) but leaving it
silently in the corpus makes the label meaningless. What is the operational rule that is
neither a gate nor a no-op?

**Q6. The opposing control.** If we harden or filter on mutation results, we risk the
narrow-test failure OpenAI found in 35.5% of cases. What is the minimum alternate-
implementation coverage that makes a mutation-driven decision safe, given a solo founder
must hand-author each alternate? Is there a cheaper substitute that is not an LLM judge?

## 7. Output format

Keep the whole response under roughly 900 words.

1. **DECISION** - a numbered recommendation per question, one or two sentences each.
2. **BUILD ORDER** - what to build first, second, third, concretely.
3. **STRONGEST OBJECTION TO YOUR OWN POSITION** - the real one, not a token caveat.
4. **WHAT WOULD CHANGE YOUR MIND** - the specific observation.
5. **CONFIDENCE** - high / medium / low, and what drives it.

2026-08-14T17:27:21.522113Z  WARN codex_core::client: falling back to HTTP
codex
**DECISION**

1. **Sequencing.** The patch-runner (apply arbitrary patch to a finished capsule, run its oracle) is the real first deliverable — all three controls are blocked on it, and today you cannot run *any* of them. Then run (b) the stub probe first, as the runner's shakedown: it is mechanical, its expected outcome is known per candidate, and it validates the harness before you trust any number from it. Then (a) mutation on the 30–40 experiment capsules. (c) alternates come last, and only where mutation results demand action. Yes, the reject-vs-validated split matters: (b) doesn't de-risk the corpus, which is exactly why it's the safe calibration workload — a bug in the runner there costs nothing.

2. **Mutation generation.** (iii) Both, reported separately, never pooled. The line: a model may *write code*; the verdict is the pytest exit status of the frozen oracle, full stop. Two extra rules keep the model out of the verdict: the mutant generator sees the fix and surrounding code but **never the test patch** (otherwise survival measures adversarial optimization against the oracle, not oracle blindness), and every survivor is stored as a diff artifact for human triage, because equivalent mutants (both operator and LLM) inflate survival and only execution-plus-eyes can discount them.

3. **Scope.** Only the 30–40 experiment capsules now, exhaustively. The experiment is the thing at risk: if its oracles admit wrong patches, cost-per-solved is noise, and the MDE math is already tight at 12.5 points. For the remaining ~360, defer to a stratified sample keyed primarily on **oracle size** (single-test vs multi — the 63% single-test mass is the obvious weakness axis) and secondarily on failure label, sized after you see the experiment-set survival rate. Quarter and subsystem are not first-order.

4. **What the number means.** X% survival is evidence of one thing: *oracle insensitivity to a declared perturbation family applied to the reference fix*. It is a lower bound on wrong-patch admission, under your operator set, versioned. It must never be claimed as (i) the probability an agent's wrong patch passes — agent patches are not drawn from the mutant distribution — nor (ii) a defect-exposure guarantee, per ISSTA 2026. Report it next to STING's 77% only as "the published failure mode is reproduced/not reproduced in this corpus," with corpus, generator, and denominator explicitly non-comparable. One sentence of framing, no shared axis, no chart putting the two numbers side by side.

5. **Degenerate label.** Make the *experiment sampler* the consumer of the label, in code. Rule: a capsule that survives every mutant gets `oracle:weak` and is **excluded from the default sampling frame for experiments**; inclusion requires an explicit override flag recorded in the experiment card. The capsule stays in the corpus unconditionally — no deletion, no gate on validity. This answers the round-2 reservation directly: the action is baked into the tooling's default path, so it happens even if the solo founder never "runs the audit." The founder's discipline is no longer the mechanism.

6. **Opposing control.** Minimum alternate coverage is not a corpus percentage — it's a per-action invariant: **no test is ever strengthened on mutation evidence unless at least one alternate implementation passes the strengthened oracle.** Since strengthening should be rare, hand-authoring cost scales with actions taken, not with 402. The cheap non-LLM substitute: mine the repo's own **future history**. Later upstream commits that touched the same code while the capsule's oracle tests kept passing are free, real, execution-adjudicated alternate implementations — refactors nature already wrote. Check for them mechanically before authoring anything by hand.

**BUILD ORDER**

1. Patch-runner: capsule + arbitrary diff → oracle verdict, reusing the existing reporter plugin. This is the only genuinely new capability.
2. Stub probe over the 27 `missing_symbol` rejects as harness validation; expected outcomes are known, discrepancies are runner bugs.
3. Operator-based mutation (flip comparisons, off-by-one constants, invert conditions, delete branch) on the 30–40 experiment capsules; store all survivors as diffs.
4. LLM semantic mutants on the same set, test-blind, reported in a separate column.
5. Future-history alternate-implementation miner; hand-author alternates only for capsules where you intend to act and history offers none.

**STRONGEST OBJECTION TO MY OWN POSITION**

Decision 5 is a gate wearing a label's clothing. Excluding `oracle:weak` capsules from the default experiment frame *is* mutation acting as a gate on the only thing that matters — what gets measured — and it flirts with the round-1 prohibition's spirit. Worse, it selects the experiment set toward strict oracles, which per OpenAI's audit skews toward narrow tests, so the "protected" experiment may over-reject valid agent solutions and *understate* capability. I hold the position because an unread label is worse, but I concede the sampler rule trades one bias for another rather than eliminating bias.

**WHAT WOULD CHANGE MY MIND**

If the stub probe or early mutation run shows survivors concentrated in *multi*-test oracles rather than single-test ones, my stratification key and the single-test-weakness assumption are wrong and Q3 should re-stratify. If future-history mining finds alternates for fewer than ~1 in 10 capsules, Q6's "cheap substitute" collapses and the hand-authoring budget must be planned honestly. And if excluded-by-default capsules turn out to be >25% of the experiment frame, Decision 5's exclusion rule is a de facto corpus gate and must be softened to a report-only warning.

**CONFIDENCE**

Medium-high. High on sequencing and the patch-runner-first claim (it's a hard dependency, not a judgment call). Medium on Decision 5 — the gate/label boundary is genuinely contested and my resolution is a design preference, not a derivation. The driver of residual uncertainty is that zero controls have ever run: every prior here is borrowed from other corpora.
2026-08-14T17:28:24.318081Z  WARN codex_protocol::openai_models: Model personality requested but model_messages is missing, falling back to base instructions. model=anthropic/claude-fable-5 personality=pragmatic
tokens used
23,155
**DECISION**

1. **Sequencing.** The patch-runner (apply arbitrary patch to a finished capsule, run its oracle) is the real first deliverable — all three controls are blocked on it, and today you cannot run *any* of them. Then run (b) the stub probe first, as the runner's shakedown: it is mechanical, its expected outcome is known per candidate, and it validates the harness before you trust any number from it. Then (a) mutation on the 30–40 experiment capsules. (c) alternates come last, and only where mutation results demand action. Yes, the reject-vs-validated split matters: (b) doesn't de-risk the corpus, which is exactly why it's the safe calibration workload — a bug in the runner there costs nothing.

2. **Mutation generation.** (iii) Both, reported separately, never pooled. The line: a model may *write code*; the verdict is the pytest exit status of the frozen oracle, full stop. Two extra rules keep the model out of the verdict: the mutant generator sees the fix and surrounding code but **never the test patch** (otherwise survival measures adversarial optimization against the oracle, not oracle blindness), and every survivor is stored as a diff artifact for human triage, because equivalent mutants (both operator and LLM) inflate survival and only execution-plus-eyes can discount them.

3. **Scope.** Only the 30–40 experiment capsules now, exhaustively. The experiment is the thing at risk: if its oracles admit wrong patches, cost-per-solved is noise, and the MDE math is already tight at 12.5 points. For the remaining ~360, defer to a stratified sample keyed primarily on **oracle size** (single-test vs multi — the 63% single-test mass is the obvious weakness axis) and secondarily on failure label, sized after you see the experiment-set survival rate. Quarter and subsystem are not first-order.

4. **What the number means.** X% survival is evidence of one thing: *oracle insensitivity to a declared perturbation family applied to the reference fix*. It is a lower bound on wrong-patch admission, under your operator set, versioned. It must never be claimed as (i) the probability an agent's wrong patch passes — agent patches are not drawn from the mutant distribution — nor (ii) a defect-exposure guarantee, per ISSTA 2026. Report it next to STING's 77% only as "the published failure mode is reproduced/not reproduced in this corpus," with corpus, generator, and denominator explicitly non-comparable. One sentence of framing, no shared axis, no chart putting the two numbers side by side.

5. **Degenerate label.** Make the *experiment sampler* the consumer of the label, in code. Rule: a capsule that survives every mutant gets `oracle:weak` and is **excluded from the default sampling frame for experiments**; inclusion requires an explicit override flag recorded in the experiment card. The capsule stays in the corpus unconditionally — no deletion, no gate on validity. This answers the round-2 reservation directly: the action is baked into the tooling's default path, so it happens even if the solo founder never "runs the audit." The founder's discipline is no longer the mechanism.

6. **Opposing control.** Minimum alternate coverage is not a corpus percentage — it's a per-action invariant: **no test is ever strengthened on mutation evidence unless at least one alternate implementation passes the strengthened oracle.** Since strengthening should be rare, hand-authoring cost scales with actions taken, not with 402. The cheap non-LLM substitute: mine the repo's own **future history**. Later upstream commits that touched the same code while the capsule's oracle tests kept passing are free, real, execution-adjudicated alternate implementations — refactors nature already wrote. Check for them mechanically before authoring anything by hand.

**BUILD ORDER**

1. Patch-runner: capsule + arbitrary diff → oracle verdict, reusing the existing reporter plugin. This is the only genuinely new capability.
2. Stub probe over the 27 `missing_symbol` rejects as harness validation; expected outcomes are known, discrepancies are runner bugs.
3. Operator-based mutation (flip comparisons, off-by-one constants, invert conditions, delete branch) on the 30–40 experiment capsules; store all survivors as diffs.
4. LLM semantic mutants on the same set, test-blind, reported in a separate column.
5. Future-history alternate-implementation miner; hand-author alternates only for capsules where you intend to act and history offers none.

**STRONGEST OBJECTION TO MY OWN POSITION**

Decision 5 is a gate wearing a label's clothing. Excluding `oracle:weak` capsules from the default experiment frame *is* mutation acting as a gate on the only thing that matters — what gets measured — and it flirts with the round-1 prohibition's spirit. Worse, it selects the experiment set toward strict oracles, which per OpenAI's audit skews toward narrow tests, so the "protected" experiment may over-reject valid agent solutions and *understate* capability. I hold the position because an unread label is worse, but I concede the sampler rule trades one bias for another rather than eliminating bias.

**WHAT WOULD CHANGE MY MIND**

If the stub probe or early mutation run shows survivors concentrated in *multi*-test oracles rather than single-test ones, my stratification key and the single-test-weakness assumption are wrong and Q3 should re-stratify. If future-history mining finds alternates for fewer than ~1 in 10 capsules, Q6's "cheap substitute" collapses and the hand-authoring budget must be planned honestly. And if excluded-by-default capsules turn out to be >25% of the experiment frame, Decision 5's exclusion rule is a de facto corpus gate and must be softened to a report-only warning.

**CONFIDENCE**

Medium-high. High on sequencing and the patch-runner-first claim (it's a hard dependency, not a judgment call). Medium on Decision 5 — the gate/label boundary is genuinely contested and my resolution is a design preference, not a derivation. The driver of residual uncertainty is that zero controls have ever run: every prior here is borrowed from other corpora.
