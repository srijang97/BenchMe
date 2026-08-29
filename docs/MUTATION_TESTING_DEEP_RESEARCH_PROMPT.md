# Deep research prompt - mutation testing and oracle-strength validation

**Written**: 2026-08-15 - **For**: a deep-research AI with web access
**Purpose**: a complete literature review of how mutation testing and related techniques are
used to check whether a test suite is strong enough to reject wrong code.

Paste everything below the line into the research tool.

---

## Who is asking and why

I am building **BenchMe**, an execution-verified regression suite that checks whether an AI
coding agent has got worse after a configuration change. The unit of evaluation is a
**capsule**: a real repository rewound to just before a real bug-fix commit, plus that
commit's new tests. Those tests fail at that state and pass once the real fix is applied. The
failing-then-passing tests are the capsule's **oracle** - the thing that decides whether an AI
has solved the task.

I have 402 capsules mined from the `pydantic` repository across 13 quarters. **63% of them
have exactly one oracle test.**

I have verified that every oracle ACCEPTS the correct fix. I have never verified that any
oracle REJECTS a wrong one. Published work on a comparable benchmark found 77% of tasks
accepted at least one wrong patch. I need to know what my number is, and the established
methods for finding out.

I am one person with one machine running Docker locally. Cost and human effort are real
constraints. I need methods I can actually run, not just methods that exist.

## What I want

A thorough, referenced literature review of **every public method for validating that a test
suite is strong enough to catch wrong code** - mutation testing above all, but also anything
that serves the same purpose.

Breadth matters more than depth on any single paper. I would rather have 40 sources with the
key numbers than 5 sources explained at length. **Aim for at least 30-40 distinct primary
sources.**

---

## Part 1 - Classical mutation testing (the foundations)

Mutation testing is decades old. I need the established knowledge, not just recent AI papers.

1. The origin and core idea. Key early papers (DeMillo, Lipton, Sayward; Hamlet). The
   **competent programmer hypothesis** and the **coupling effect** - what they claim, and what
   evidence supports or undermines them.
2. **The standard operator sets.** What are the classical mutation operators, by name? Which
   are considered essential versus redundant? Is there a recognised minimal sufficient set,
   and what is the evidence for it?
3. **The equivalent mutant problem.** Mutants that change the code but not its behaviour
   inflate survival counts and are, in general, undecidable to detect. What is the measured
   prevalence? What detection and mitigation techniques exist - compiler equivalence, trivial
   compiler equivalence, coverage-based heuristics, normalised-AST comparison, differential
   execution? How well does each work, with numbers?
4. **Cost reduction.** Selective mutation, mutant sampling, mutant schemata, higher-order
   mutation, predictive mutation testing. How much compute does each save and at what loss of
   signal?
5. **Does mutation score predict real fault detection?** This is the central validity question.
   Summarise the empirical work both for and against, including any work arguing mutation
   score is a poor proxy for real-defect detection. Give effect sizes.
6. **Python tooling as of 2026.** `mutmut`, `cosmic-ray`, `mutpy`, and anything newer. For
   each: maintenance status, operator set, runtime cost, and critically **whether it can be
   restricted to a specific diff or line range rather than a whole module**. Include install
   and invocation examples if you can find them.

## Part 2 - Mutation testing applied to AI-coding benchmarks

This is the newest work and the most directly relevant.

1. **arXiv 2604.01518.** Note it was renamed between versions: v1 was "Are Benchmark Tests
   Strong Enough? Mutation-Guided Diagnosis and Augmentation of Regression Suites" with the
   tool called STING; v2 (August 2026) is "Probe to Generate: Program Variant-Guided Test
   Augmentation for Repository-Level Repair Benchmarks" with the tool called PROBE. I need
   its full method: the complete operator list, how variants are filtered for validity, how
   equivalent variants are excluded, how many variants per task, the compute cost, and the
   full results table. I already know it reports 77% of 500 SWE-bench Verified instances
   admitting a surviving variant, split as 10% from operator-based and 76% from LLM-based
   generation - **verify this split and correct me if it is wrong.**
2. **UTBoost** (arXiv 2506.09289) - method and results.
3. **SWE-smith**, **SWE-Factory**, **R2E-Gym**, **Commit0**, **SWE-bench Pro**, **Multi-SWE-
   bench**, **SWE-Lancer**, **Terminal-Bench**, **DeepSWE** (arXiv 2607.07946). For each:
   does it validate its own oracles, and how? Bug injection is NOT the same as mutating a
   reference fix - be explicit about which each one does.
4. **The OpenAI SWE-bench Verified audit.** I have seen "at least 59.4% of examined problems
   have flawed tests, 35.5% narrow and 18.8% wide" attributed to it. **Find the primary
   source and verify.** How were narrow and wide determined, by whom, at what cost?
5. **arXiv 2503.15223** - I have seen this cited as "PatchDiff" with figures of 7.8% and
   46.8%. I believe that ID actually belongs to "Are 'Solved Issues' in SWE-bench Really
   Solved Correctly?", reporting 28.6%. **Resolve this.** If PatchDiff exists separately,
   find its real identifier and figures.
6. **arXiv 2607.22880** - reportedly an ISSTA 2026 replicability study finding mutation score
   unreliable for defect-exposure settings. Verify and state precisely what it measured.
7. Anything from 2026 I may not know about: benchmark oracle validation, test-suite strength
   for agent evaluation, wrong-patch detection, reward hacking in code evaluation.

## Part 3 - LLM-generated variants

1. Who uses language models to generate mutants or wrong patches? What prompting strategies?
2. **The central problem: if a model writes a supposedly-wrong patch and the tests pass, how
   does anyone establish the patch was actually wrong rather than accidentally correct?** Is
   there a standard adjudication procedure, or is it always human review? What does it cost?
3. How do LLM-generated mutants compare to operator-generated ones in realism, and in ability
   to expose weak oracles? Give measured comparisons.
4. Are LLM mutants harder or easier to kill? Is there evidence they are more like real agent
   mistakes than operator mutants are?

## Part 4 - The opposite failure, and other methods

A test can be too weak (accepts wrong code) or too strict (rejects correct code written
differently). Hardening against the first causes the second. I need both sides.

1. **Alternate-implementation validation.** Who checks that a genuinely different but correct
   solution still passes? What is the published human cost per task?
2. **Metamorphic testing** and **property-based testing** (Hypothesis, QuickCheck). Has either
   been used for benchmark oracle validation? Are they a cheaper substitute for hand-authored
   alternates?
3. **Differential testing** between a candidate patch and a reference patch - methods and
   measured results.
4. **Test amplification / augmentation** - EvalPlus and successors. How much do augmented
   tests move published scores?
5. **Coverage as a proxy.** Does patch-region coverage predict oracle strength? Any numbers.
6. **A specific idea I want checked:** mining a repository's OWN FUTURE HISTORY for free
   alternate implementations - later commits that refactored the same code while the original
   test kept passing would be real, execution-verified alternative implementations, at zero
   authoring cost. **Has anyone published this? Does it have a name? Any evidence on yield?**
   If nobody has done it, say so plainly - that is a useful finding either way.

## Part 5 - Practical guidance

Answer these directly. They drive a build decision I am making now.

1. **How many mutants per task do published methods actually use?** Give the real numbers per
   paper. Is there evidence on diminishing returns?
2. **Does anyone mutate only the reference patch diff rather than whole files or modules?**
   This changes my compute cost by an order of magnitude.
3. **What is the measured compute cost per task** for a diff-scoped mutation run?
4. **What does a mutation survival rate actually license you to claim?** What must never be
   claimed from it?
5. **Is there published guidance on validating a machine-mined, single-repository corpus?**
   Most published work uses human-curated multi-repo benchmarks. Does anything address my
   situation - one repo, no human curation, mostly single-test oracles?
6. **What is the minimum credible protocol** a small team could run to claim its oracles have
   been strength-tested? Cite whoever has stated one.

---

## Evidence rules - these matter more than completeness

- **Every factual claim needs a source URL.** No source, no claim.
- **Distinguish what a paper MEASURED from what it ASSERTED or recommended.**
- **Give exact numbers with their denominators.** "77% (385 of 500)" not "most".
- **If you cannot verify something, write "could not verify".** Do not fill gaps with
  plausible-sounding detail. A previous research pass on this topic produced confident,
  specific method descriptions that turned out not to be in the sources at all, including
  invented operator counts and two different arXiv IDs for the same paper. **An absence of
  evidence is a finding and must be reported as one.**
- **Check arXiv IDs against titles.** Several citations I hold are mismatched.
- **Note publication dates.** This field moves fast; 2025-2026 work supersedes older work, and
  at least one key paper changed both its title and its tool name between versions.
- Where a claim is contested in the literature, present both sides rather than picking one.

## Output format

1. **Summary table of every source**: identifier, title, date, venue, what it measured, the
   single most important number.
2. **A section per Part above**, answering the numbered questions in order.
3. **The practical-guidance answers in Part 5**, stated plainly.
4. **Contradictions and open disputes** - where sources disagree, and on what.
5. **What nobody appears to have published** - gaps, stated as gaps.
6. **Corrections to my stated beliefs** - anywhere I have a fact wrong above, say so directly.

Length is not a constraint. Completeness and accuracy are.
