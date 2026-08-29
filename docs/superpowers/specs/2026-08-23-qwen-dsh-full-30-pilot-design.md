# Qwen DSH Full 30-Capsule Pilot Design

## Decision

Run the existing frozen 30-capsule BenchMe workload with the best currently justified Qwen pipeline, without bounded-read and without early quality stopping:

- 30 direct structured Qwen specifications;
- two standard-DSH alternates for each of the 18 frozen callable capsules (36 outcomes);
- four standard-DSH semantic mutants per capsule (120 outcomes);
- 186 total logical outcomes, matching the historical Claude workload.

The first three callable capsules are an apparatus tripwire. If persistence, isolation, finalization, and authoritative-diff checks work, those immutable outcomes count toward the final 30 and the remaining cases continue immediately. Model-quality failures never stop the panel. Only a credentials failure, unsafe access/write, corrupt persistence, or inability to run the pinned model/harness stops live work.

## Treatments

### Specification

Use the existing direct Qwen JSON-schema specification prompt and context machinery, BF16 non-thinking recipe, one attempt, zero retries, jobs=4. Persist every terminal response, including unusable specifications. Freeze the 30-row handoff before alternate scheduling.

### Alternate

Use standard DeepSeek Harness with Bash, `str_replace_editor`, and `finish_edit`; do not use bounded-read. Stage the complete buggy-parent source tree without tests, `.git`, credentials, hidden evidence, reference fix, oracle IDs, or network access. Permit writes only to the frozen callable source path and reject every other changed path after the session.

### Semantic

Use standard DeepSeek Harness with Bash, `str_replace_editor`, and `finish_semantic_edit`. Stage the complete source tree with the reference fix applied. Expose the subject, reference diff, and one frozen mutation angle. Omit tests, `.git`, credentials, alternate specifications, oracle IDs, execution feedback, and network access. Permit writes only to source files touched by the reference fix. Reject no-change, reference-equivalent, forbidden-path, malformed-claim, syntax-invalid, and non-applicable outcomes after the session.

## Measurement Envelope

DSH uses a deliberately generous observation ceiling, not a claimed production optimum:

- 32 model steps;
- 16,384 tokens per model response;
- 1,800-second wall timeout;
- one parallel tool call;
- zero retries;
- jobs=4.

Record natural finish step, per-step and cumulative input/output tokens, tool counts, TTFT where available, model-loop and wall latency, finish reason, request/session IDs, retries, GPU concurrency, throughput, and billed/warm cost. Direct Qwen stages also run jobs=4 with one attempt and zero retries.

## Comparison and Validation

Use the exact historical 30-capsule order, four semantic angles, and 18 callable alternate identities. Report both intention-to-treat and structurally valid denominators. Compare Qwen and Claude on generation yield, non-empty/applicable output, hidden-oracle outcome, parent-regression outcome, steps, tokens, latency, throughput, and cost. Existing unstable pytest identities are reported as apparatus contamination rather than used to halt or rewrite generation.

After the full run, compute empirical completion curves at steps 8, 12, 16, 20, 24, and 32. Budget optimisation happens from these observations; no outcome is regenerated to test a smaller cap.

## Operational Boundary

Before live work, replay the runtime attestor offline against the preserved real Docker inspect and accept only the exact pinned image forms actually observed: exact digest, exact `vllm serve` argv, resolved executable, direct model snapshot, read-only mounts, all referenced weight shards, offline flags, vLLM version, and served alias. The repair does not alter prompts, cases, model, sampling, or generator tools.

Stop all Qwen/DSH containers, private networks, and tunnels after live work. Leave the Lambda VM running. Commit locally; do not push, open a PR, or merge.
