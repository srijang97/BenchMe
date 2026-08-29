2026-08-14T17:27:21.072011Z  WARN codex_core::shell_snapshot: Failed to create shell snapshot for powershell: Shell snapshot not supported yet for PowerShell
OpenAI Codex v0.144.2
--------
workdir: C:\Users\Srijan\Documents\BenchMe
model: gpt-5.6-sol
provider: openai
approval: never
sandbox: read-only
reasoning effort: xhigh
reasoning summaries: none
session id: 01a00150-64d2-74a2-b233-bf0706d8a3a2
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

2026-08-14T17:27:21.562514Z  WARN codex_core::client: falling back to HTTP
codex
I’m using the required “using-superpowers” workflow first; then I’ll give a direct council position without changing the project.
exec
"C:\\WINDOWS\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" -Command "Get-Content -Raw 'C:\\Users\\Srijan\\.codex\\skills\\using-superpowers\\SKILL.md'" in C:\Users\Srijan\Documents\BenchMe
 succeeded in 143ms:
---
name: using-superpowers
description: Use when starting any conversation - establishes how to find and use skills, requiring skill invocation before ANY response including clarifying questions
---

<SUBAGENT-STOP>
If you were dispatched as a subagent to execute a specific task, ignore this skill.
</SUBAGENT-STOP>

<EXTREMELY-IMPORTANT>
If you think there is even a 1% chance a skill might apply to what you are doing, you ABSOLUTELY MUST invoke the skill.

IF A SKILL APPLIES TO YOUR TASK, YOU DO NOT HAVE A CHOICE. YOU MUST USE IT.

This is not negotiable. You cannot rationalize your way out of this.
</EXTREMELY-IMPORTANT>

## The Rule

**Invoke relevant or requested skills BEFORE any response or action** â€” including clarifying questions, exploring the codebase, or checking files. If it turns out wrong for the situation, you don't have to use it.

**Before entering plan mode:** if you haven't already brainstormed, invoke the brainstorming skill first.

Then announce "Using [skill] to [purpose]" and follow the skill exactly. If it has a checklist, create a todo per item.

## Skill Priority

When multiple skills apply, process skills come first â€” they set the approach, then implementation skills (frontend-design, etc.) carry it out. Brainstorming and systematic-debugging are Superpowers' most common process skills, but the rule holds for any of them.

- "Let's build X" â†’ superpowers:brainstorming first, then implementation skills.
- "Fix this bug" â†’ superpowers:systematic-debugging first, then domain skills.

## Red Flags

These thoughts mean STOPâ€”you're rationalizing:

| Thought | Reality |
|---------|---------|
| "This is just a simple question" | Questions are tasks. Check for skills. |
| "I need more context first" | Skill check comes BEFORE clarifying questions. |
| "Let me explore the codebase first" | Skills tell you HOW to explore. Check first. |
| "I can check git/files quickly" | Files lack conversation context. Check for skills. |
| "Let me gather information first" | Skills tell you HOW to gather information. |
| "This doesn't need a formal skill" | If a skill exists, use it. |
| "I remember this skill" | Skills evolve. Read current version. |
| "This doesn't count as a task" | Action = task. Check for skills. |
| "The skill is overkill" | Simple things become complex. Use it. |
| "I'll just do this one thing first" | Check BEFORE doing anything. |
| "This feels productive" | Undisciplined action wastes time. Skills prevent this. |
| "I know what that means" | Knowing the concept â‰  using the skill. Invoke it. |

## Platform Adaptation

If your harness appears here, read its reference file for special instructions:

- Codex: `references/codex-tools.md`
- Pi: `references/pi-tools.md`
- Antigravity: `references/antigravity-tools.md`

## User Instructions

User instructions (CLAUDE.md, AGENTS.md, GEMINI.md, etc, direct requests) take precedence over skills, which in turn override default behavior. Only skip skill workflows or instructions when your human partner has explicitly told you to.


codex
I’m also using the brainstorming skill because this is an architecture decision with competing failure modes; I’ll use it to sharpen the tradeoff, not to prolong the round with questions.
exec
"C:\\WINDOWS\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" -Command "Get-Content -Raw 'C:\\Users\\Srijan\\.codex\\skills\\brainstorming\\SKILL.md'" in C:\Users\Srijan\Documents\BenchMe
 succeeded in 153ms:
---
name: brainstorming
description: "You MUST use this before any creative work - creating features, building components, adding functionality, or modifying behavior. Explores user intent, requirements and design before implementation."
---

# Brainstorming Ideas Into Designs

Help turn ideas into fully formed designs and specs through natural collaborative dialogue.

Start by understanding the current project context, then ask questions one at a time to refine the idea. Once you understand what you're building, present the design and get user approval.

<HARD-GATE>
Do NOT invoke any implementation skill, write any code, scaffold any project, or take any implementation action until you have presented a design and the user has approved it. This applies to EVERY project regardless of perceived simplicity.
</HARD-GATE>

## Anti-Pattern: "This Is Too Simple To Need A Design"

Every project goes through this process. A todo list, a single-function utility, a config change â€” all of them. "Simple" projects are where unexamined assumptions cause the most wasted work. The design can be short (a few sentences for truly simple projects), but you MUST present it and get approval.

## Checklist

You MUST create a task for each of these items and complete them in order:

1. **Explore project context** â€” check files, docs, recent commits
2. **Offer the visual companion just-in-time** â€” NOT upfront. The first time a question would genuinely be clearer shown than described, offer it then (its own message); on approval its browser tab opens for you. If no visual question ever arises, never offer it. See the Visual Companion section below.
3. **Ask clarifying questions** â€” one at a time, understand purpose/constraints/success criteria
4. **Propose 2-3 approaches** â€” with trade-offs and your recommendation
5. **Present design** â€” in sections scaled to their complexity, get user approval after each section
6. **Write design doc** â€” save to `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md` and commit
7. **Spec self-review** â€” quick inline check for placeholders, contradictions, ambiguity, scope (see below)
8. **User reviews written spec** â€” ask user to review the spec file before proceeding
9. **Transition to implementation** â€” invoke writing-plans skill to create implementation plan

## Process Flow

```dot
digraph brainstorming {
    "Explore project context" [shape=box];
    "Ask clarifying questions" [shape=box];
    "Propose 2-3 approaches" [shape=box];
    "Present design sections" [shape=box];
    "User approves design?" [shape=diamond];
    "Write design doc" [shape=box];
    "Spec self-review\n(fix inline)" [shape=box];
    "User reviews spec?" [shape=diamond];
    "Invoke writing-plans skill" [shape=doublecircle];

    "Explore project context" -> "Ask clarifying questions";
    "Ask clarifying questions" -> "Propose 2-3 approaches";
    "Propose 2-3 approaches" -> "Present design sections";
    "Present design sections" -> "User approves design?";
    "User approves design?" -> "Present design sections" [label="no, revise"];
    "User approves design?" -> "Write design doc" [label="yes"];
    "Write design doc" -> "Spec self-review\n(fix inline)";
    "Spec self-review\n(fix inline)" -> "User reviews spec?";
    "User reviews spec?" -> "Write design doc" [label="changes requested"];
    "User reviews spec?" -> "Invoke writing-plans skill" [label="approved"];
}
```

**The terminal state is invoking writing-plans.** Do NOT invoke frontend-design, mcp-builder, or any other implementation skill. The ONLY skill you invoke after brainstorming is writing-plans.

## The Process

**Understanding the idea:**

- Check out the current project state first (files, docs, recent commits)
- Before asking detailed questions, assess scope: if the request describes multiple independent subsystems (e.g., "build a platform with chat, file storage, billing, and analytics"), flag this immediately. Don't spend questions refining details of a project that needs to be decomposed first.
- If the project is too large for a single spec, help the user decompose into sub-projects: what are the independent pieces, how do they relate, what order should they be built? Then brainstorm the first sub-project through the normal design flow. Each sub-project gets its own spec â†’ plan â†’ implementation cycle.
- For appropriately-scoped projects, ask questions one at a time to refine the idea
- Prefer multiple choice questions when possible, but open-ended is fine too
- Only one question per message - if a topic needs more exploration, break it into multiple questions
- Focus on understanding: purpose, constraints, success criteria

**Exploring approaches:**

- Propose 2-3 different approaches with trade-offs
- Present options conversationally with your recommendation and reasoning
- Lead with your recommended option and explain why
- YAGNI ruthlessly - remove unnecessary features from every approach and design

**Presenting the design:**

- Once you believe you understand what you're building, present the design
- Scale each section to its complexity: a few sentences if straightforward, up to 200-300 words if nuanced
- Ask after each section whether it looks right so far
- Cover: architecture, components, data flow, error handling, testing
- Be ready to go back and clarify if something doesn't make sense

**Design for isolation and clarity:**

- Break the system into smaller units that each have one clear purpose, communicate through well-defined interfaces, and can be understood and tested independently
- For each unit, you should be able to answer: what does it do, how do you use it, and what does it depend on?
- Can someone understand what a unit does without reading its internals? Can you change the internals without breaking consumers? If not, the boundaries need work.
- Smaller, well-bounded units are also easier for you to work with - you reason better about code you can hold in context at once, and your edits are more reliable when files are focused. When a file grows large, that's often a signal that it's doing too much.

**Working in existing codebases:**

- Explore the current structure before proposing changes. Follow existing patterns.
- Where existing code has problems that affect the work (e.g., a file that's grown too large, unclear boundaries, tangled responsibilities), include targeted improvements as part of the design - the way a good developer improves code they're working in.
- Don't propose unrelated refactoring. Stay focused on what serves the current goal.

## After the Design

**Documentation:**

- Write the validated design (spec) to `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md`
  - (User preferences for spec location override this default)
- Use elements-of-style:writing-clearly-and-concisely skill if available
- Commit the design document to git

**Spec Self-Review:**
After writing the spec document, look at it with fresh eyes:

1. **Placeholder scan:** Any "TBD", "TODO", incomplete sections, or vague requirements? Fix them.
2. **Internal consistency:** Do any sections contradict each other? Does the architecture match the feature descriptions?
3. **Scope check:** Is this focused enough for a single implementation plan, or does it need decomposition?
4. **Ambiguity check:** Could any requirement be interpreted two different ways? If so, pick one and make it explicit.

Fix any issues inline. No need to re-review â€” just fix and move on.

**User Review Gate:**
After the spec review loop passes, ask the user to review the written spec before proceeding:

> "Spec written and committed to `<path>`. Please review it and let me know if you want to make any changes before we start writing out the implementation plan."

Wait for the user's response. If they request changes, make them and re-run the spec review loop. Only proceed once the user approves.

**Implementation:**

- Invoke the writing-plans skill to create a detailed implementation plan
- Do NOT invoke any other skill. writing-plans is the next step.

## Visual Companion

A browser-based companion for showing mockups, diagrams, and visual options during brainstorming. Available as a tool â€” not a mode. Accepting the companion means it's available for questions that benefit from visual treatment; it does NOT mean every question goes through the browser.

**Offering the companion (just-in-time):** Do NOT offer it upfront. Wait until a question would genuinely be clearer shown than told â€” a real mockup / layout / diagram question, not merely a UI *topic*. The first time that happens, offer it then, as its own message:
> "This next part might be easier if I show you â€” I can put together mockups, diagrams, and comparisons in a browser tab as we go. It's still new and can be token-intensive. Want me to? I'll open it for you."

**This offer MUST be its own message.** Only the offer â€” no clarifying question, summary, or other content. Wait for the user's response. If they accept, start the server with `--open` so their browser opens to the first screen automatically. If they decline, continue text-only and don't offer again unless they raise it.

**Per-question decision:** Even after the user accepts, decide FOR EACH QUESTION whether to use the browser or the terminal. The test: **would the user understand this better by seeing it than reading it?**

- **Use the browser** for content that IS visual â€” mockups, wireframes, layout comparisons, architecture diagrams, side-by-side visual designs
- **Use the terminal** for content that is text â€” requirements questions, conceptual choices, tradeoff lists, A/B/C/D text options, scope decisions

A question about a UI topic is not automatically a visual question. "What does personality mean in this context?" is a conceptual question â€” use the terminal. "Which wizard layout works better?" is a visual question â€” use the browser.

If they agree to the companion, read the detailed guide before proceeding:
`skills/brainstorming/visual-companion.md`


codex
## DECISION

1. **Mutation runs first on accepted capsules.** It addresses the corpus about to support a commercial claim and exercises the missing arbitrary-patch runner. The stub probe should follow quickly, but it measures whether 27 rejected candidates can be rescued—not whether the 402 accepted capsules are trustworthy.

2. **Use both mutant families, reported separately—but operator mutants first.** Deterministic execution alone decides only “tests passed/failed”; it does not prove an LLM-generated survivor is wrong. A model may propose patches, but “wrong patch” requires either a mechanically guaranteed semantic violation or human adjudication; otherwise call it a *surviving patch variant*, not a wrong patch.

3. **Run mutation on every capsule selected for the first experiment: 30–40, not all 402.** Select before mutation results, stratifying primarily by failure label and oracle size (`1`, `2–5`, `6+`), then ensure subsystem and quarter diversity without creating an impossible full cross-product. Expand through the remaining corpus incrementally as capsules enter experiments.

4. **X% is evidence of sensitivity to one declared mutant distribution under one harness.** It estimates how often that finite panel found an execution-equivalent survivor—a panel-dependent lower bound—not oracle correctness, real-agent exploitability, defect exposure, or the prevalence of wrong accepted patches. Report it as “X% under BenchMe mutant panel vN,” with confidence intervals and mutant counts; cite STING’s 77% only as external motivation and explicitly state that corpus and mutation protocols make the percentages non-comparable.

5. **Assign a persistent `oracle_probe:zero_kill` status and mandatory consequences.** Retain the capsule and keep it eligible, but require every experiment report to show flagged results separately and include a sensitivity analysis excluding them; additionally, the next manual-audit allocation starts with these capsules. The flag disappears only after a versioned probe kills something or a documented review explains why the panel was inapplicable.

6. **Require alternate-implementation coverage for 100% of capsules on which mutation causes an intervention—not 100% of the corpus.** Before adding tests, excluding, down-weighting, or publicly privileging a capsule because of mutation, one independently authored valid alternative must pass both old and proposed suites. Cheaper supporting controls include the full developer suite, public-API property/metamorphic tests, and differential behavior against historical/downstream usages, but none fully substitutes for an alternate implementation when making a mutation-driven intervention.

## BUILD ORDER

1. Build a patch-neutral capsule runner: reconstruct the frozen parent-plus-tests state, apply any supplied patch, execute the exact oracle and optionally the full developer suite, and emit immutable patch/run metadata.

2. Add a small deterministic operator-mutant panel and run it across the preselected 30–40 experiment capsules. In parallel with validation of the runner, use the mechanical missing-symbol stub probe on the 27 rejected candidates as a separate recovery study.

3. Add semantic patch generation as a distinct provenance class, then hand-author alternatives only for zero-kill capsules and any capsule where mutation findings would trigger intervention. Freeze panel versions so later scores remain interpretable.

## STRONGEST OBJECTION TO YOUR OWN POSITION

Operator-first mutation may create dangerous reassurance: trivial mutants are often easy to kill, while plausible semantic near-misses are exactly what weak regression tests admit. Auditing only the experiment set also produces a selection-conditioned estimate and may miss weaknesses concentrated in another subsystem or failure label.

## WHAT WOULD CHANGE YOUR MIND

If a pilot of 10–15 capsules found low overlap between operator survivors and human-confirmed semantic near-misses—or operator mutants were almost universally killed while semantic variants frequently survived—I would move semantic generation plus human wrongness adjudication ahead of broad operator mutation. Likewise, strong clustering by subsystem or quarter would justify a larger corpus-wide stratified sample before the first experiment.

## CONFIDENCE

**High** on separating generation, execution, and wrongness adjudication; on intervention-triggered alternate coverage; and on never comparing X directly with STING’s 77%. **Medium** on limiting the first pass to 30–40 capsules, because its adequacy depends on how heterogeneous oracle weakness proves to be.
tokens used
21,275
## DECISION

1. **Mutation runs first on accepted capsules.** It addresses the corpus about to support a commercial claim and exercises the missing arbitrary-patch runner. The stub probe should follow quickly, but it measures whether 27 rejected candidates can be rescued—not whether the 402 accepted capsules are trustworthy.

2. **Use both mutant families, reported separately—but operator mutants first.** Deterministic execution alone decides only “tests passed/failed”; it does not prove an LLM-generated survivor is wrong. A model may propose patches, but “wrong patch” requires either a mechanically guaranteed semantic violation or human adjudication; otherwise call it a *surviving patch variant*, not a wrong patch.

3. **Run mutation on every capsule selected for the first experiment: 30–40, not all 402.** Select before mutation results, stratifying primarily by failure label and oracle size (`1`, `2–5`, `6+`), then ensure subsystem and quarter diversity without creating an impossible full cross-product. Expand through the remaining corpus incrementally as capsules enter experiments.

4. **X% is evidence of sensitivity to one declared mutant distribution under one harness.** It estimates how often that finite panel found an execution-equivalent survivor—a panel-dependent lower bound—not oracle correctness, real-agent exploitability, defect exposure, or the prevalence of wrong accepted patches. Report it as “X% under BenchMe mutant panel vN,” with confidence intervals and mutant counts; cite STING’s 77% only as external motivation and explicitly state that corpus and mutation protocols make the percentages non-comparable.

5. **Assign a persistent `oracle_probe:zero_kill` status and mandatory consequences.** Retain the capsule and keep it eligible, but require every experiment report to show flagged results separately and include a sensitivity analysis excluding them; additionally, the next manual-audit allocation starts with these capsules. The flag disappears only after a versioned probe kills something or a documented review explains why the panel was inapplicable.

6. **Require alternate-implementation coverage for 100% of capsules on which mutation causes an intervention—not 100% of the corpus.** Before adding tests, excluding, down-weighting, or publicly privileging a capsule because of mutation, one independently authored valid alternative must pass both old and proposed suites. Cheaper supporting controls include the full developer suite, public-API property/metamorphic tests, and differential behavior against historical/downstream usages, but none fully substitutes for an alternate implementation when making a mutation-driven intervention.

## BUILD ORDER

1. Build a patch-neutral capsule runner: reconstruct the frozen parent-plus-tests state, apply any supplied patch, execute the exact oracle and optionally the full developer suite, and emit immutable patch/run metadata.

2. Add a small deterministic operator-mutant panel and run it across the preselected 30–40 experiment capsules. In parallel with validation of the runner, use the mechanical missing-symbol stub probe on the 27 rejected candidates as a separate recovery study.

3. Add semantic patch generation as a distinct provenance class, then hand-author alternatives only for zero-kill capsules and any capsule where mutation findings would trigger intervention. Freeze panel versions so later scores remain interpretable.

## STRONGEST OBJECTION TO YOUR OWN POSITION

Operator-first mutation may create dangerous reassurance: trivial mutants are often easy to kill, while plausible semantic near-misses are exactly what weak regression tests admit. Auditing only the experiment set also produces a selection-conditioned estimate and may miss weaknesses concentrated in another subsystem or failure label.

## WHAT WOULD CHANGE YOUR MIND

If a pilot of 10–15 capsules found low overlap between operator survivors and human-confirmed semantic near-misses—or operator mutants were almost universally killed while semantic variants frequently survived—I would move semantic generation plus human wrongness adjudication ahead of broad operator mutation. Likewise, strong clustering by subsystem or quarter would justify a larger corpus-wide stratified sample before the first experiment.

## CONFIDENCE

**High** on separating generation, execution, and wrongness adjudication; on intervention-triggered alternate coverage; and on never comparing X directly with STING’s 77%. **Medium** on limiting the first pass to 30–40 capsules, because its adequacy depends on how heterogeneous oracle weakness proves to be.
