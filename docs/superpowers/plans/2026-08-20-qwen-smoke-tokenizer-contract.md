# Qwen Smoke Tokenizer Contract Implementation Plan

> For agentic workers: REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Add a fail-closed, committed Qwen tokenizer-count artifact and enforce the approved synthetic and six-call longest smoke contract before any pilot generation.

**Architecture:** A focused miner/qwen_tokenizer_counts.py derives the frozen pilot payloads, audits vLLM identity, measures both exact chat-template maps, and writes one tracked artifact exclusively. miner/qwen_probe.py strictly loads the selected recipe map, gates every eligible payload, and runs the three-family longest smoke; the controller invokes it once per recipe. Existing prompt builders, recipes, frozen inputs, and legacy Claude behavior remain authoritative.

**Tech Stack:** Python 3, urllib.request, strict stdlib JSON parsing, SHA-256, pytest, miner/inference.py, miner/generate.py, miner/prompts.py, miner/qwen.py, and miner/experiment.py evidence.

## Global Constraints

- Fable Council is the approving authority delegated by the founder; its supplied verdict is binding.
- Synthetic is exactly: python miner/qwen_probe.py synthetic. It has no recipe, endpoint, experiment ID, writes, or experiment output.
- Live longest is exactly six calls: one longest spec, semantic, and alternate payload under each of the non-thinking and thinking recipes.
- Frozen logical payloads are exactly 30 spec, 120 semantic, and 36 alternate, 186 total, before repeated-sample identity deduplication.
- The artifact path is exactly docs/miner/2026-08-20-qwen-tokenizer-counts.json. It is tracked evidence and is never overwritten.
- max_tokens is 65536, context is 131072, and count + 65536 <= 131072 is mandatory; equality passes.
- GET /version must equal vLLM 0.27.1 before /tokenize. GET /v1/models must contain exactly the expected alias, repository root, and context.
- tokenizer.sha256 hashes exactly the eleven-key canonical identity object with UTF-8, ensure_ascii=False, sorted keys, and separators=(",", ":").
- Whole-file SHA-256 is computed after the artifact commit and recorded only later in the ledger and docs/AGENTS_LOG.md.
- Artifact creation never calls /v1/chat/completions.
- Fail closed on every listed malformed, missing, duplicate, identity, network, or context-budget condition.
- Code/review commit precedes live measurement; live artifact creation is a separate commit.
- Keep the instance live for the bounded flow; apply a 72-hour stop-loss if the artifact is not committed.
- The founder retains push, pull-request, merge, and deployment authority.

---

## Exact target file map

- Create: miner/qwen_tokenizer_counts.py — frozen-payload derivation, endpoint audit, both-map measurement, exact serialization, exclusive write, and CLI.
- Modify: miner/qwen_probe.py — strict artifact loader, all-payload gate, per-family longest selection, six-call CLI flow, and exact synthetic boundary.
- Modify: miner/tests/test_qwen_probe.py — inspect the dirty partial RED diff first; preserve unrelated work and rewrite only contract-derived assertions.
- Create: miner/tests/test_qwen_tokenizer_counts.py — focused fake-HTTP artifact tests.
- Modify later in the implementation phase: docs/superpowers/plans/2026-08-19-qwen-inference-pipeline.md, docs/miner/qwen-lambda-runbook.md, and docs/miner/2026-08-19-qwen-pilot-predictions.md.
- Create later by the live controller in a separate commit: docs/miner/2026-08-20-qwen-tokenizer-counts.json.
- Update later by Codex Agent 2: docs/miner/qwen-development-ledger.md and docs/AGENTS_LOG.md.

This documentation task must not edit the dirty ledger, dirty test file, .codex/, code, recipes, frozen inputs, or existing plan/spec. The future implementation must also keep those paths out of the code commit unless a listed ownership line explicitly permits the change.

## Fixed interfaces

The implementation must expose these exact signatures:

~~~python
# miner/qwen_tokenizer_counts.py
@dataclass(frozen=True)
class PromptIdentity:
    family: str
    prompt_sha256: str

def derive_eligible_payloads(
    capsules_path: Path,
    alternate_specs_path: Path,
) -> tuple:
    raise NotImplementedError

def unique_prompt_identities(
    payloads: Iterable[qwen_probe.PromptPayload],
) -> tuple:
    raise NotImplementedError

def create_artifact(
    *,
    payloads: Iterable[qwen_probe.PromptPayload],
    nonthinking_recipe: inference.InferenceRecipe,
    thinking_recipe: inference.InferenceRecipe,
    base_url: str,
    engine_commit: str,
    output_path: Path,
    clock: Callable[[], datetime],
    opener: Callable[[Any], Any],
) -> bytes:
    raise NotImplementedError

# miner/qwen_probe.py
def load_tokenizer_counts(
    artifact_path: Path,
    *,
    recipe: inference.InferenceRecipe,
    payloads: Iterable[PromptPayload],
) -> Callable[[str], int]:
    raise NotImplementedError

def enforce_all_context_budgets(
    payloads: Iterable[PromptPayload],
    *,
    tokenizer: Callable[[str], int],
    max_output_tokens: int = 65536,
    server_max_model_length: int = 131072,
) -> dict[str, int]:
    raise NotImplementedError

def longest_payloads_by_family(
    payloads: Iterable[PromptPayload | Mapping[str, Any]],
) -> tuple:
    raise NotImplementedError
~~~

The NotImplementedError bodies only define signatures. Production behavior and tests are specified below.

## Task 1: Reconcile the dirty RED tests and establish genuine RED

Files:

- Modify miner/tests/test_qwen_probe.py only after inspecting its current dirty diff.
- Create miner/tests/test_qwen_tokenizer_counts.py.
- Read miner/qwen_probe.py, miner/inference.py, both recipes, the frozen pilot, the paired alternate source, and this plan.

Interfaces:

- Consumes the current stopped-agent diff and the fixed interfaces.
- Produces behavior-focused tests with no live HTTP or model call.

- [ ] Step 1: Capture the protected baseline.

Run:

~~~powershell
git status --short --branch
git diff -- miner/tests/test_qwen_probe.py
git diff -- docs/miner/qwen-development-ledger.md
git diff --check
~~~

Identify and discard or rewrite any partial RED assertion based on the obsolete model/endpoint/engine/recipes artifact shape, 18-call expectation, or reasoning_effort tokenizer setting. Preserve unrelated user edits.

- [ ] Step 2: Add focused fake-response tests.

Use fake response objects with status, headers, read(), and context-manager methods. Cover duplicate-key JSON, exact version/model identity, token list/count validation, fixed-clock serialization, exclusive writes, and no completion route.

Use concrete assertions:

~~~python
def test_existing_output_is_refused_before_network(tmp_path):
    output = tmp_path / "counts.json"
    output.write_bytes(b"founder bytes\n")
    opener = FakeOpener()
    with pytest.raises(qwen_probe.ImmutablePanelError, match="overwrite"):
        create_artifact_for_fixture(output, opener)
    assert output.read_bytes() == b"founder bytes\n"
    assert opener.calls == []

def test_artifact_creation_never_calls_chat_completions(tmp_path):
    opener = FakeOpener.complete_vllm_identity(token_count=3)
    output = tmp_path / "counts.json"
    create_artifact_for_fixture(output, opener)
    assert all(not call.url.endswith("/v1/chat/completions") for call in opener.calls)
    assert any(call.url.endswith("/tokenize") for call in opener.calls)
~~~

The fixture must use in-memory payloads, both committed recipes, and an injected fixed UTC clock. It must not use the committed artifact path.

- [ ] Step 3: Prove genuine RED before production code.

Run:

~~~powershell
python -m pytest miner/tests/test_qwen_tokenizer_counts.py miner/tests/test_qwen_probe.py -q
~~~

Expected: failure because the focused module and exact loader/longest interfaces are absent or the current implementation violates the new assertions. If any new contract assertion passes accidentally, add a concrete binding assertion such as the exact tokenizer hash or duplicate-key failure and rerun. Do not count a pre-existing unrelated failure as RED evidence.

- [ ] Step 4: Commit only the reviewed test changes.

~~~powershell
git add -- miner/tests/test_qwen_probe.py miner/tests/test_qwen_tokenizer_counts.py
git commit -m "test: define Qwen smoke tokenizer contract"
~~~

Before committing, confirm the staged list excludes the ledger, .codex/, recipes, frozen inputs, and unrelated tests.

## Task 2: Implement miner/qwen_tokenizer_counts.py

Files:

- Create miner/qwen_tokenizer_counts.py.
- Test miner/tests/test_qwen_tokenizer_counts.py.

Interfaces:

- Consumes strict recipes, frozen payloads, and injected opener/clock.
- Produces exact artifact bytes and one exclusive artifact file, with no generation request.

- [ ] Step 1: Implement strict parsing and canonical identity.

Use an object_pairs_hook that raises on duplicate keys. Reject malformed UTF-8, non-object bodies, booleans in integer fields, negative counts, non-finite values, and malformed SHA keys. Normalize the injected clock to an ISO-8601 UTC Z value.

Hash exactly this object, with no extra field:

~~~python
tokenizer_identity = {
    "model_repository": "Qwen/Qwen3.8-27B",
    "model_revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
    "served_model_alias": "benchme-qwen3.8-27b-bf16",
    "engine_name": "vLLM",
    "engine_version": "0.27.1",
    "engine_commit": engine_commit,
    "tokenize_endpoint": "/tokenize",
    "recipe_canonical_sha256_nonthinking": nonthinking_recipe.recipe_hash,
    "recipe_canonical_sha256_thinking": thinking_recipe.recipe_hash,
    "add_special_tokens": False,
    "chat_template_applied": True,
}
tokenizer_sha256 = hashlib.sha256(
    json.dumps(tokenizer_identity, ensure_ascii=False, sort_keys=True,
               separators=(",", ":")).encode("utf-8")
).hexdigest()
~~~

Assert the exact eleven-key set at runtime.

- [ ] Step 2: Derive and deduplicate the frozen panel.

Use the existing pilot loader, frozen alternate loader, Qwen context preparation, and prompt builders. Require exactly the committed 30-capsule pilot and derive 30 spec, 120 semantic, and 36 alternate logical payloads. Group by (family, prompt_sha256), reject differing prompt bytes, and choose the representative by (capsule_sha, sample_index, canonical provenance JSON). Sort coverage by family order spec, semantic, alternate, then hash. Test repeated alternate sample prompts and assert one identity after deduplication.

- [ ] Step 3: Audit endpoint identity before tokenization.

Normalize BENCHME_QWEN_BASE_URL by removing one trailing /v1 for root routes. Perform GET /version and GET /v1/models with the injected opener before any POST. Require version 0.27.1, exactly one model record, alias benchme-qwen3.8-27b-bf16, root Qwen/Qwen3.8-27B, and max_model_len 131072. Preserve raw response bodies in controller evidence, not in the artifact. Test wrong version, duplicate JSON key, duplicate model, wrong alias, wrong root, and wrong context with zero tokenize calls.

- [ ] Step 4: Send exact tokenize requests and validate responses.

For each map and each unique identity, POST JSON with model, one user message containing unchanged prompt bytes, add_generation_prompt=true, add_special_tokens=false, and chat_template_kwargs containing only enable_thinking. The non-thinking map uses false; thinking uses true. Require count as a non-negative integer and tokens as a list of non-negative integers with len(tokens)==count. Repeated samples within one family are sent once. If the same hash occurs in two families, require equal counts or fail as nondeterministic duplicate tokenization. Assert no completion URL in fake-opener tests.

- [ ] Step 5: Serialize and write exclusively.

Build schema_version=1, created_utc, endpoint_identity, tokenizer, and maps.nonthinking/maps.thinking. Each map contains recipe_canonical_sha256, exact chat_template, eligible_prompt_identities, and sorted counts. The only additional coverage field is eligible_prompt_identities, containing sorted objects with family and prompt_sha256. Serialize UTF-8 compact sorted JSON plus one LF. Check output_path.exists() before network. Write with open(output_path, "xb") only after all validation. Existing output remains unchanged and causes an overwrite error.

- [ ] Step 6: Run focused GREEN tests.

~~~powershell
python -m pytest miner/tests/test_qwen_tokenizer_counts.py -q
~~~

Require passing fixed-clock byte replay, exact tokenizer hash, duplicate-key rejection, endpoint identity, malformed-response rejection, full coverage, exclusive write, and zero completion calls. Do not create the live committed artifact.

## Task 3: Integrate exact loading and family-longest smoke in miner/qwen_probe.py

Files:

- Modify miner/qwen_probe.py.
- Modify miner/tests/test_qwen_probe.py.

Interfaces:

- Consumes the committed artifact, exact recipe hash, and frozen payloads.
- Produces a selected tokenizer map, complete budget gate, three family-longest jobs per recipe, and unchanged controller-only attempt evidence.

- [ ] Step 1: Implement load_tokenizer_counts.

Parse the artifact with duplicate-key rejection. Require schema_version=1, exact endpoint identity, exact tokenizer repository/revision/hash, exactly two map names, and unique recipe hashes. Select one map only by exact loaded recipe.recipe_hash. Reject absent hash, duplicate hash, wrong recipe identity, wrong chat_template, missing identity, unknown identity, and count-map mismatch. The callable hashes exact UTF-8 prompt bytes and fails on missing count.

- [ ] Step 2: Gate every eligible payload before provider construction.

Implement enforce_all_context_budgets over every unique (family,prompt_sha256) payload, not only selected longest prompts. Keep max_output_tokens=65536 and server_max_model_length=131072 fixed for this contract. Call the loader and full gate before _runtime_provider in main. Test a failing non-longest payload and assert the provider has no calls.

- [ ] Step 3: Make longest selection family-specific.

Implement longest_payloads_by_family in order spec, semantic, alternate. Deduplicate identities, verify equal prompt bytes, and select the maximum by (utf8_byte_length, prompt_sha256), with the existing canonical payload tuple as the final tie-break. Change run_longest to persist all three selected records before the first provider call and invoke exactly one job per family. Test selected hashes, order, three calls, and all-payload preflight.

- [ ] Step 4: Preserve exact synthetic behavior.

The synthetic parser accepts no options. Its branch uses only generated in-memory strings, validates round trips, emits UTF-8 JSON, and returns before recipe loading, environment reads, experiment creation, or file writes. Run exactly:

~~~powershell
python miner/qwen_probe.py synthetic
~~~

The subprocess test asserts valid UTF-8, Unicode/quotes/backslashes/triple-backticks, zero HTTP, and no filesystem side effect.

- [ ] Step 5: Run focused and full tests.

~~~powershell
python -m pytest miner/tests/test_qwen_probe.py miner/tests/test_qwen_tokenizer_counts.py -q
python -m pytest miner/tests/ -q
~~~

Record actual output. The known privilege-dependent skip may remain; new failures block review.

## Task 4: Align existing Task 9 plan, runbook, and predictions

Files:

- Modify docs/superpowers/plans/2026-08-19-qwen-inference-pipeline.md.
- Modify docs/miner/qwen-lambda-runbook.md.
- Modify docs/miner/2026-08-19-qwen-pilot-predictions.md.

- [ ] Step 1: Replace stale smoke commands.

State that synthetic is exactly the no-argument command. State that each longest invocation includes the frozen pilot, frozen alternate source, and committed tokenizer artifact, makes three calls, and that the two recipes make six total.

- [ ] Step 2: Add the exact tokenize-only PowerShell command.

Use BENCHME_QWEN_BASE_URL and frozen paths:

~~~powershell
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
python miner/qwen_tokenizer_counts.py --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --nonthinking-recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --thinking-recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --engine-commit 6e448d0ea9bf3d88d898b65449ca6dc2aec170ac --output docs/miner/2026-08-20-qwen-tokenizer-counts.json
~~~

Document output refusal before network and no /v1/chat/completions.

- [ ] Step 3: Add committed-byte and timestamp requirements.

The predictions must name the exact artifact path, schema, two map hashes, eleven-key tokenizer hash input, family/hash coverage, and post-commit whole-file hash location. State that artifact commit time precedes the first smoke calls.jsonl row and that smoke cannot change prompt, recipe, max_tokens, eligibility, or predictions.

- [ ] Step 4: Check documentation scope.

~~~powershell
git diff --check
git diff -- docs/superpowers/plans/2026-08-19-qwen-inference-pipeline.md docs/miner/qwen-lambda-runbook.md docs/miner/2026-08-19-qwen-pilot-predictions.md
~~~

Reject any command that adds a synthetic recipe/endpoint, live input outside frozen paths, outcome feedback, host literal, key, or secret.

## Task 5: Independent review and separate reviewed code commit

Files:

- Review miner/qwen_tokenizer_counts.py, miner/qwen_probe.py, their tests, and the three aligned docs.
- Exclude docs/miner/qwen-development-ledger.md, docs/AGENTS_LOG.md, .codex/, and generated artifact output.

- [ ] Step 1: Run acceptance commands.

~~~powershell
python -m pytest miner/tests/test_qwen_probe.py miner/tests/test_qwen_tokenizer_counts.py -q
python -m pytest miner/tests/ -q
git diff --check
git status --short
~~~

Record the actual full-suite count. New failures block the commit.

- [ ] Step 2: Obtain independent review.

The reviewer checks dirty-test reconciliation, prompt derivation, duplicate-key parsing, map selection, count/list validation, exclusive-write ordering, no-completion guarantee, all-payload gate, three-family selection, six-call total, synthetic no-write behavior, timestamp order, and no result-dependent lowering or dropping.

- [ ] Step 3: Commit reviewed code and documentation without the live artifact.

~~~powershell
if (Test-Path "docs/miner/2026-08-20-qwen-tokenizer-counts.json") { throw "live artifact must not be in the code commit" }
git add -- miner/qwen_tokenizer_counts.py miner/qwen_probe.py miner/tests/test_qwen_probe.py miner/tests/test_qwen_tokenizer_counts.py docs/superpowers/plans/2026-08-19-qwen-inference-pipeline.md docs/miner/qwen-lambda-runbook.md docs/miner/2026-08-19-qwen-pilot-predictions.md
git diff --cached --name-only
git commit -m "feat(miner): enforce Qwen smoke tokenizer contract"
~~~

The staged path list must contain only the reviewed implementation, tests, and three explicit documentation paths.

## Task 6: Measure and commit the artifact separately

Files:

- Create later docs/miner/2026-08-20-qwen-tokenizer-counts.json.
- Update later docs/miner/qwen-development-ledger.md and docs/AGENTS_LOG.md through Agent 2.

- [ ] Step 1: Verify server-ready identity and start the 72-hour stop-loss.

Confirm model repository/revision/alias, vLLM version, engine commit, local tunnel, and non-secret identity evidence. If the artifact is not committed within 72 hours, stop the instance and do not run generation.

- [ ] Step 2: Run the one exact synthetic command.

~~~powershell
python miner/qwen_probe.py synthetic
~~~

Do not add any argument or redirect stdout into a tracked artifact.

- [ ] Step 3: Refuse an existing artifact before network.

~~~powershell
if (Test-Path "docs/miner/2026-08-20-qwen-tokenizer-counts.json") { throw "artifact exists; do not overwrite" }
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
~~~

- [ ] Step 4: Run tokenize-only measurement.

~~~powershell
python miner/qwen_tokenizer_counts.py --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --nonthinking-recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --thinking-recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --engine-commit 6e448d0ea9bf3d88d898b65449ca6dc2aec170ac --output docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "tokenizer measurement failed; no smoke authorized" }
~~~

Capture /version and /v1/models response bodies verbatim in non-secret controller evidence. Do not run chat completions.

- [ ] Step 5: Commit exactly the artifact.

~~~powershell
git add -- docs/miner/2026-08-20-qwen-tokenizer-counts.json
git diff --cached --name-only
git commit -m "data: record Qwen tokenizer counts"
Get-FileHash "docs/miner/2026-08-20-qwen-tokenizer-counts.json" -Algorithm SHA256
git show --format=fuller --no-patch HEAD
~~~

Record the whole-file hash and commit time later in the ledger and Agent Log; never embed that hash in the artifact.

## Task 7: Load committed bytes and execute the six-call longest matrix

Files:

- Read docs/miner/2026-08-20-qwen-tokenizer-counts.json from its artifact commit.
- Evidence: controller run.json, calls.jsonl, raw response references, and later ledger/Agent Log.

- [ ] Step 1: Re-read committed artifact and gate both maps.

Verify commit path/hash, recipe hashes, embedded tokenizer hash, and complete family/hash coverage. Invoke the loader and full count + 65536 <= 131072 check for every eligible payload under each recipe before constructing the provider. Any failure stops with zero generation calls.

- [ ] Step 2: Run non-thinking, exactly three calls.

~~~powershell
$env:BENCHME_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"
python miner/qwen_probe.py longest --recipe miner/recipes/qwen3.8-27b-bf16-nonthinking.json --experiment-id qwen38-longest-nonthinking-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "non-thinking longest smoke stopped" }
~~~

- [ ] Step 3: Run thinking, exactly three calls.

~~~powershell
python miner/qwen_probe.py longest --recipe miner/recipes/qwen3.8-27b-bf16-thinking.json --experiment-id qwen38-longest-thinking-v2 --capsules docs/miner/2026-08-15-pilot-capsules.json --alternate-specs docs/miner/2026-08-19-qwen-paired-alternate-specs.json --tokenizer-counts docs/miner/2026-08-20-qwen-tokenizer-counts.json
if ($LASTEXITCODE -ne 0) { throw "thinking longest smoke stopped" }
~~~

The two commands together are the six-call matrix in recipe order non-thinking then thinking and family order spec, semantic, alternate.

- [ ] Step 4: Apply immediate smoke stops.

Stop on non-stop finish, schema invalidity, round-trip corruption, reasoning in JSON content, OOM/restart, or missing model/recipe/request/attempt identity ledger. Preserve evidence, classify the stop as apparatus or transport error, and do not change prompts, recipes, max_tokens, or eligibility.

- [ ] Step 5: Prove commit-before-first-row.

Compare the artifact commit timestamp from git show with the first smoke calls.jsonl timestamp. The first row must be later; otherwise smoke evidence is not accepted and pilot generation remains unauthorized.

## Task 8: Final review and founder handoff

- [ ] Step 1: Reconcile facts without outcome feedback.

Report frozen source hashes, logical and deduplicated identity counts, recipe/map hashes, verbatim identity bodies, artifact commit/hash, count range, budget result, exact commands, six request identities, attempt rows, raw references, and stop-rule outcomes. Do not produce a quality or winner claim from smoke.

- [ ] Step 2: Run final read-only checks.

~~~powershell
python -m pytest miner/tests/ -q
git diff --check
git status --short
git log --oneline --decorate -8
~~~

Confirm the protected dirty ledger, protected user test work outside implementation ownership, .codex/, and unrelated changes remain intact.

- [ ] Step 3: Stop at the founder boundary.

Do not push, open a pull request, merge, or begin pilot generation from this plan. Agent 2 owns later ledger/Agent Log evidence and the founder owns remote and deployment decisions.

## Plan self-review

- Every design requirement maps to a named task: exact schema/hash in Task 2, loader/gate in Task 3, commands/docs in Task 4, separate commits in Tasks 5 and 6, six-call flow and stop rules in Task 7, and evidence/no-feedback in Task 8.
- The dirty partial RED test is explicitly inspected, independently reconciled, and proven genuinely RED before production edits.
- Tests explicitly cover fake response shapes, duplicate-key parsing, exclusive writes, injected clocks, no live HTTP/model calls, no completion calls, malformed responses, identity mismatches, full coverage, equality-at-boundary, and all-payload gating.
- The plan contains no unresolved placeholder, vague edge-case instruction, or undefined interface. It contains no live-generated artifact creation in the reviewed code commit.
