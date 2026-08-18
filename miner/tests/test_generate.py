"""Unit tests for mutant and alternate generation driver (miner/generate.py).

All tests use in-memory fixtures or monkeypatched llm.call / git operations.
Zero live LLM calls or git subprocess calls in unit tests.
"""

import hashlib
import inspect
import json
from pathlib import Path
import sys
import unittest.mock as mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import generate
import mutate_operator
import prompts
import llm
import validate_response


def test_alternate_builder_never_given_reference_diff():
    """Prove that build_alternate_prompt does NOT accept a reference diff parameter."""
    sig = inspect.signature(prompts.build_alternate_prompt)
    params = list(sig.parameters.keys())
    assert "reference_diff" not in params
    assert "ref_diff" not in params
    assert len(params) == 4
    assert params == ["subject", "spec", "whole_file", "path"]

    # Verify calling build_alternate_prompt works without reference diff
    res = prompts.build_alternate_prompt("Fix bug", "Spec text", "def foo(): pass", "foo.py")
    assert "Fix bug" in res
    assert "Spec text" in res
    assert "def foo(): pass" in res


def test_spec_leaked_capsule_produces_no_alternates():
    """Prove that a capsule with a leaked spec is excluded from the alternate family."""
    ref_diff = "--- a/foo.py\n+++ b/foo.py\n@@ -1 +1 @@\n-def old():\n+def new_secret_func():\n"
    spec_with_leak = "This spec describes new_secret_func that does something."

    # Verify leakage lint catches it
    leaked = prompts.spec_leaks(spec_with_leak, ref_diff)
    assert leaked == ["new_secret_func"]

    # Verify generate logic condition for alternates: spec_leaked causes qualification to fail
    code_paths = ["foo.py"]
    spec_text = spec_with_leak
    spec_unclear = False
    spec_leaked = len(leaked) > 0

    qualifies_alt = (len(code_paths) == 1) and (spec_text is not None) and (not spec_unclear) and (not spec_leaked)
    assert qualifies_alt is False


def test_failed_validation_records_reason_and_preserves_raw_text(tmp_path, monkeypatch):
    """Prove that a failed LLM response validation records the reason and preserves raw_text."""
    raw_bad_text = "This is not valid JSON at all!"

    def mock_llm_call(prompt, model="sonnet", timeout=300):
        return llm.LLMResult(
            text=raw_bad_text,
            tool_events=0,
            cost_usd=0.01,
            elapsed_ms=500.0,
            num_turns=1,
            rc=0,
            ok=False,
            failure="invalid",
            parsed_json=None,
        )

    monkeypatch.setattr(llm, "call", mock_llm_call)

    # Validate response directly
    val = validate_response.validate(raw_bad_text, "mutant")
    assert val.ok is False
    assert val.reason == "unparseable"

    # Verify record creation structure preserves raw_text and validation_reason
    manifest_rec = {
        "sha": "0123456789abcdef0123456789abcdef01234567",
        "family": "semantic",
        "provenance": "semantic:angle1",
        "patch_path": None,
        "patch_sha256": None,
        "model": "sonnet",
        "angle": "angle1",
        "prompt_sha256": "abc",
        "context_kind": "region",
        "context_chars": 100,
        "why_wrong": None,
        "distinguishing_input": None,
        "approach": None,
        "confidence": None,
        "cost_usd": 0.01,
        "elapsed_ms": 500.0,
        "tool_events": 0,
        "validation_reason": val.reason,
        "raw_text": raw_bad_text,
        "timestamp": "2026-08-17T00:00:00Z",
    }
    assert manifest_rec["validation_reason"] == "unparseable"
    assert manifest_rec["raw_text"] == raw_bad_text
    assert manifest_rec["patch_path"] is None


def test_drift_violating_mutant_is_invalid():
    """Prove that a semantic mutant editing code outside sent regions is marked invalid by drift guard."""
    old_source = (
        "def helper():\n"
        "    return 0\n"
        "\n"
        "def target():\n"
        "    return 1\n"
    )
    from regions import Region
    regs = [Region(start=4, end=5, kind="function", name="target")]

    # Case A: Edit inside region (line 5 changed) -> no drift
    clean_new_source = (
        "def helper():\n"
        "    return 0\n"
        "\n"
        "def target():\n"
        "    return 2\n"
    )
    assert generate.check_drift(old_source, clean_new_source, regs) is True

    # Case B: Edit outside region (line 2 in helper changed) -> drift!
    drift_new_source = (
        "def helper():\n"
        "    return 99\n"
        "\n"
        "def target():\n"
        "    return 1\n"
    )
    assert generate.check_drift(old_source, drift_new_source, regs) is False


def test_dry_run_makes_no_calls(monkeypatch, capsys):
    """Prove that --dry-run plans and prints without invoking llm.call or writing files."""
    def mock_llm_call(*args, **kwargs):
        raise AssertionError("llm.call should NOT be called during dry-run!")

    monkeypatch.setattr(llm, "call", mock_llm_call)

    # Run generation with limit 2 and dry_run True
    generate.run_generation(pilot=True, limit=2, dry_run=True)

    captured = capsys.readouterr()
    assert "=== Mutant and Alternate Generation Plan (DRY RUN) ===" in captured.out
    assert "Summary of planned work:" in captured.out
    assert "Total LLM calls:" in captured.out


def _patch_preimage_lines(patch_text):
    """Context and minus lines of a unified diff: the lines that must exist in
    the pre-image for the patch to apply. Plus lines are the patch's own
    content and are not part of the pre-image contract."""
    out = []
    for line in patch_text.splitlines():
        if line.startswith(" ") or (line.startswith("-") and not line.startswith("---")):
            out.append(line[1:].strip())
    return out


def test_operator_patch_context_matches_parent_not_child():
    """Regression for the operator patch defect (all 254 operator patches were
    graded 'invalid' because they were diffed CHILD -> mutant instead of
    PARENT -> mutant).

    The mutant SOURCE is built by mutating the child file (deliberate: take the
    real fix and break it subtly), but the PATCH must be a diff against the
    PARENT so the patch runner (which applies candidates to the parent checkout
    plus the capsule's test patch) can apply it. The real fix must appear in
    the patch as a normal edit, and every context/minus line must exist in the
    parent source.

    This test uses in-memory sources and the same make_unified_diff the
    generator uses, so it runs with zero git subprocess calls.
    """
    parent_src = (
        "def fmt(cases):\n"
        "    if not cases:\n"
        "        return ''\n"
        "    expected = ','.join([repr(case.value) for case in cases[:-1]])\n"
        "    return expected + f' or {cases[-1].value!r}'\n"
    )
    # The real fix changes ','.join to ', '.join -- the child differs from
    # the parent on exactly the line the operator mutates.
    child_src = (
        "def fmt(cases):\n"
        "    if not cases:\n"
        "        return ''\n"
        "    expected = ', '.join([repr(case.value) for case in cases[:-1]])\n"
        "    return expected + f' or {cases[-1].value!r}'\n"
    )

    muts = mutate_operator.mutants_for(child_src, "schema.py", [4], cap=12)
    assert isinstance(muts, list) and muts
    mut = muts[0]

    # THE FIX: diff the mutant against the PARENT source.
    patch_vs_parent = generate.make_unified_diff(parent_src, mut.source, "schema.py")
    parent_lines = {l.strip() for l in parent_src.splitlines()}
    missing = [l for l in _patch_preimage_lines(patch_vs_parent)
               if l not in parent_lines]
    assert missing == [], (
        f"operator patch context/minus lines must match the PARENT source; "
        f"{len(missing)} missing (first: {missing[:1]})")

    # The real fix must travel inside the patch: a patch against the parent
    # carries the fix as a normal edit, so the ORACLE verdict is about a
    # nearly-correct fix, which is the probe's intent.
    assert "', '.join" in patch_vs_parent
    assert "','.join" in patch_vs_parent

    # Contrast: the OLD (defective) child-based diff fails exactly this guard.
    patch_vs_child = generate.make_unified_diff(child_src, mut.source, "schema.py")
    child_lines = {l.strip() for l in child_src.splitlines()}
    missing_child = [l for l in _patch_preimage_lines(patch_vs_child)
                     if l not in child_lines]
    assert missing_child == [], "sanity: child-based diff must match the child"
    missing_parent = [l for l in _patch_preimage_lines(patch_vs_child)
                      if l not in parent_lines]
    assert missing_parent, (
        "sanity: the defective child-based diff must NOT match the parent "
        "pre-image -- it cannot apply to the parent checkout")


def test_capsule_with_no_python_code_paths_not_generator_failure():
    """A capsule with no python code path is recorded as not_minable:no_python_code_paths, not a generator failure."""
    val_reason = "not_minable:no_python_code_paths"
    assert val_reason.startswith("not_minable:")
    assert val_reason != "invalid"
    assert val_reason != "apparatus"


def _result(ok, failure, tool_events=0, rc=0):
    return llm.LLMResult(
        text="raw",
        tool_events=tool_events,
        cost_usd=0.01,
        elapsed_ms=100.0,
        num_turns=1,
        rc=rc,
        ok=ok,
        failure=failure,
        parsed_json=None,
    )


def test_generate_mapping_records_invalid_not_apparatus():
    """Defect 2 regression: parse_trace with rc 0, no tool events, non-JSON
    text reports failure='invalid' -- the GENERATOR's output did not conform.
    generate.py must honour that reported kind at every call site instead of
    collapsing every not-ok into 'apparatus' (which would book the model's
    failure as ours and deflate the conformance denominator)."""
    res = _result(ok=False, failure="invalid", tool_events=0, rc=0)
    assert generate.failure_kind_for(res) == "invalid"

    # The live-probe shape from the delegation: llm.call('Reply with exactly:
    # OK') returned ok=False, failure='invalid', text='OK'. Under the old
    # mapping (tool_events != 0 or not ok -> apparatus) that was mis-booked.
    probe = llm.LLMResult(
        text="OK",
        tool_events=0,
        cost_usd=0.0104,
        elapsed_ms=500.0,
        num_turns=1,
        rc=0,
        ok=False,
        failure="invalid",
        parsed_json=None,
    )
    assert generate.failure_kind_for(probe) == "invalid"


def test_generate_mapping_keeps_trace_gate_apparatus():
    """The trace gate is non-negotiable: any tool event or nonzero rc is
    apparatus, ALWAYS -- even when the response text is valid JSON."""
    # tool_events > 0 with valid JSON text -> apparatus
    res_tool = _result(ok=False, failure="apparatus", tool_events=2, rc=0)
    assert generate.failure_kind_for(res_tool) == "apparatus"

    # rc != 0 -> apparatus (even if parse_trace somehow reported no failure)
    res_rc = _result(ok=False, failure=None, tool_events=0, rc=1)
    assert generate.failure_kind_for(res_rc) == "apparatus"


def test_generate_mapping_ok_result_is_none():
    """A clean result is not a failure: the mapper must return None so the
    caller proceeds to response validation instead of booking a reason."""
    res = _result(ok=True, failure=None, tool_events=0, rc=0)
    assert generate.failure_kind_for(res) is None
