import hashlib
import difflib
import json
from pathlib import Path

import pytest

from miner.dsh_pipeline import (
    FullSourceSemanticRequest,
    DshTreatmentPlan,
    render_full_source_semantic_prompt,
    stage_full_source_semantic_workspace,
    SemanticRequest,
    SemanticValidationError,
    finalize_semantic,
    parse_semantic_finish_claim,
)
from miner.regions import Region


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _tree_hash(tree):
    return hashlib.sha256(b"".join(path.encode() + b"\0" + tree[path] for path in sorted(tree))).hexdigest()


def _transition_diff():
    return "diff --git a/src/a.py b/src/a.py\n" + "".join(difflib.unified_diff(["reference\n"], ["gold\n"], fromfile="a/src/a.py", tofile="b/src/a.py"))


def _request():
    buggy = {"src/a.py": b"reference\n", "src/b.py": b"b\n"}
    gold = {"src/a.py": b"gold\n", "src/b.py": b"b\n"}
    return FullSourceSemanticRequest(
        capsule_sha="a" * 40,
        parent_sha="b" * 40,
        subject="fix parser",
        angle="invert the guard",
        reference_source_diff=_transition_diff(),
        buggy_parent_source=buggy,
        gold_applied_source=gold,
        allowed_write_paths=("src/a.py",),
        buggy_parent_source_sha256=_tree_hash(buggy),
        gold_applied_source_sha256=_tree_hash(gold),
        reference_source_diff_sha256=_sha(_transition_diff()),
    )


def test_full_source_request_stages_gold_source_only_and_prompt_is_unbounded(tmp_path):
    request = _request()
    snapshot = stage_full_source_semantic_workspace(request, tmp_path)
    assert (tmp_path / "src/a.py").read_bytes() == b"gold\n"
    assert (tmp_path / "src/b.py").read_bytes() == b"b\n"
    assert snapshot.file_bytes["src/a.py"] == b"gold\n"
    prompt = render_full_source_semantic_prompt(request)
    assert "complete repository source" in prompt
    assert "finish_semantic_edit" in prompt
    assert "src/a.py" in prompt


def test_full_source_request_rejects_allowlist_mismatch():
    with pytest.raises(ValueError, match="hash|source"):
        FullSourceSemanticRequest("a" * 40, "b" * 40, "fix parser", "invert the guard", "diff", {"src/a.py": b"reference\n", "src/b.py": b"b\n"}, {"src/a.py": b"other\n", "src/b.py": b"b\n"}, ("src/b.py",), "0" * 64, "0" * 64, "0" * 64)


def test_full_source_request_rejects_source_hash_mismatch():
    with pytest.raises(ValueError, match="source tree"):
        FullSourceSemanticRequest("a" * 40, "b" * 40, "s", "a", "diff", {"src/a.py": b"a"}, {"src/a.py": b"b"}, ("src/a.py",), "0" * 64, "0" * 64, "0" * 64)


def test_full_pilot_treatment_accepts_only_named_envelope():
    common = dict(
        family="semantic", immutable_key="case", prompt_sha256="a" * 64,
        profile_sha256="b" * 64, plugin_sha256="c" * 64,
        image_digest="sha256:" + "d" * 64, source_tree_sha256="e" * 64,
        allowed_evidence_paths=("evidence.json",), allowed_write_paths=("src/a.py",),
        required_terminal_artifacts=("evidence.json",),
    )
    plan = DshTreatmentPlan(**common, treatment_name="full-pilot-standard", max_model_steps=32, max_response_tokens=16384, wall_timeout_seconds=1800)
    assert plan.max_model_steps == 32
    with pytest.raises(ValueError):
        DshTreatmentPlan(**common, treatment_name="full-pilot-standard", max_model_steps=31, max_response_tokens=16384, wall_timeout_seconds=1800)


def test_full_source_request_rejects_forbidden_paths_and_unknown_treatment():
    with pytest.raises(ValueError, match="forbidden"):
        FullSourceSemanticRequest("a" * 40, "b" * 40, "s", "a", "diff", {"tests/x.py": b"a"}, {"tests/x.py": b"b"}, ("tests/x.py",), "0" * 64, "0" * 64, "0" * 64)
    common = dict(family="alternate", immutable_key="case", prompt_sha256="a" * 64, profile_sha256="b" * 64, plugin_sha256="c" * 64, image_digest="sha256:" + "d" * 64, source_tree_sha256="e" * 64, allowed_evidence_paths=("e.json",), allowed_write_paths=("src/a.py",), required_terminal_artifacts=("e.json",))
    with pytest.raises(ValueError, match="treatment"):
        DshTreatmentPlan(**common, treatment_name="other")


def test_semantic_finalization_rejects_no_change_reference_equivalent_and_forbidden_virtual_path():
    request = SemanticRequest("a" * 40, "b" * 40, "s", "angle", "diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-old\n+gold\n", {"src/a.py": (Region(1, 1, "line", "line"),)}, {"src/a.py": "old\n"}, {"src/a.py": _sha("old\n")})
    claim = {"why_wrong": "bad", "distinguishing_input": "x", "confidence": "low"}
    with pytest.raises(SemanticValidationError, match="no_change"):
        finalize_semantic(request, {"src/a.py": "old\n"}, {"src/a.py": "old\n"}, claim=claim)
    with pytest.raises(SemanticValidationError, match="reference_equivalent"):
        finalize_semantic(request, {"src/a.py": "old\n"}, {"src/a.py": "gold\n"}, claim=claim)
    with pytest.raises(SemanticValidationError, match="forbidden_path"):
        finalize_semantic(request, {"src/a.py": "old\n"}, {"src/other.py": "bad\n"}, claim=claim)


def test_semantic_finish_claim_requires_exactly_one_valid_finish_event():
    claim = {"why_wrong": "w", "distinguishing_input": "i", "confidence": "high"}
    raw = json.dumps({"type": "tool/call", "data": {"name": "finish_semantic_edit", "arguments": json.dumps(claim)}}) + "\n"
    rendered = json.dumps({"type": "assistant/message", "data": {"content": [{"type": "tool-call", "name": "finish_semantic_edit", "arguments": claim}]}}) + "\n"
    legacy = json.dumps({"type": "tool_call", "tool": "finish_semantic_edit", "arguments": {"why_wrong": "legacy", "distinguishing_input": "legacy", "confidence": "low"}}) + "\n"
    assert parse_semantic_finish_claim(raw + rendered + legacy) == claim
    with pytest.raises(SemanticValidationError, match="duplicate"):
        parse_semantic_finish_claim(raw + raw)
    with pytest.raises(SemanticValidationError, match="missing"):
        parse_semantic_finish_claim(rendered)


def test_semantic_finalization_accepts_one_persisted_claim_and_rejects_invalid_session_claims():
    request = SemanticRequest("a" * 40, "b" * 40, "s", "angle", "diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-old\n+gold\n", {"src/a.py": (Region(1, 1, "line", "line"),)}, {"src/a.py": "old\n"}, {"src/a.py": _sha("old\n")})
    raw = json.dumps({"type": "tool/call", "data": {"name": "finish_semantic_edit", "arguments": json.dumps({"why_wrong": "w", "distinguishing_input": "i", "confidence": "high"})}}) + "\n"
    result = finalize_semantic(request, {"src/a.py": "old\n"}, {"src/a.py": "mutant\n"}, claim=raw)
    assert result.claim == {"why_wrong": "w", "distinguishing_input": "i", "confidence": "high"}
    for invalid in (
        json.dumps({"type": "tool/call", "data": {"name": "Bash", "arguments": "{}"}}) + "\n",
        raw + raw,
        json.dumps({"type": "tool/call", "data": {"name": "finish_semantic_edit", "arguments": json.dumps({"why_wrong": "w", "distinguishing_input": "i", "confidence": "invalid"})}}) + "\n",
    ):
        with pytest.raises(SemanticValidationError):
            finalize_semantic(request, {"src/a.py": "old\n"}, {"src/a.py": "mutant\n"}, claim=invalid)
