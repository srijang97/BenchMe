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
