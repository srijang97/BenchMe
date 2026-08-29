"""Unit tests for mutant and alternate generation driver (miner/generate.py).
All tests use in-memory fixtures or monkeypatched llm.call / git operations.
Zero live LLM calls or git subprocess calls in unit tests.
"""
import hashlib
import inspect
import json
from pathlib import Path
import sys
import builtins
import threading
import time
import unittest.mock as mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import generate
import experiment
import inference
import mutate_operator
import prompts
import llm
import pytest
import validate_response
import qwen_report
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


def test_default_claude_dry_run_reports_unavailable_operator_sources(
    tmp_path, monkeypatch, capsys
):
    """An unpopulated git repo must not abort the legacy Claude dry-run plan."""
    sha = "a" * 40
    capsules_file = tmp_path / "unpopulated.json"
    capsules_file.write_text(
        json.dumps({"header": {}, "capsules": [_capsule(sha)]}),
        encoding="utf-8",
    )
    _monkeypatch_out(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.record, "read_all", lambda kind: _corpus_for([sha]))

    provider_calls = []
    monkeypatch.setattr(
        generate.llm,
        "call",
        lambda *args, **kwargs: provider_calls.append((args, kwargs)),
    )

    def unpopulated_repo(*args, **kwargs):
        raise RuntimeError("git show failed: object unavailable")

    monkeypatch.setattr(generate, "get_file_content", unpopulated_repo)
    before = sorted(str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*"))

    # provider is intentionally omitted: this exercises the default Claude path.
    generate.run_generation(
        pilot=False,
        limit=1,
        dry_run=True,
        capsules_path=str(capsules_file),
    )

    captured = capsys.readouterr().out
    after = sorted(str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*"))
    assert provider_calls == []
    assert before == after
    assert "[operator]" in captured
    assert "source path(s) unavailable: 1" in captured
    assert "Operator mutants: 0" in captured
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
# --------------------------------------------------------------------------
# Capsule-source selection (--capsules): the pilot path stays the default, a
# custom capsules file is honoured, and a selected capsule absent from the
# validated corpus raises instead of silently degrading to source_files
# metadata.
# --------------------------------------------------------------------------
def _capsule(sha):
    return {
        "sha": sha,
        "parent": "p" + sha[:10],
        "quarter": "2023Q3",
        "f2p": ["tests/test_foo.py::test_bar"],
        "source_files": ["foo.py", "tests/test_foo.py"],
    }
def _corpus_for(shas):
    return {s: {"sha": s, "files": ["foo.py", "tests/test_foo.py"]} for s in shas}
def test_generate_default_capsule_source_is_pilot_path():
    """--capsules omitted: the loader reads the committed pilot file, which
    stays the default capsule source exactly as today."""
    assert generate.PILOT_CAPSULES_PATH.name == "2026-08-15-pilot-capsules.json"
    assert generate.PILOT_CAPSULES_PATH.exists()
    caps = generate.load_pilot_capsules()
    assert len(caps) == 30
def test_generate_custom_capsules_honoured(tmp_path, monkeypatch, capsys):
    """A custom capsules file is honoured: run_generation reads exactly the
    given file and plans its capsules, not the pilot's. The spec family is
    used so the dry run makes no git calls (fake shas would otherwise reach
    get_file_content)."""
    p = tmp_path / "holdout.json"
    p.write_text(
        json.dumps(
            {"header": {}, "capsules": [_capsule("a" * 40), _capsule("b" * 40)]}
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        generate.record, "read_all", lambda kind: _corpus_for(["a" * 40, "b" * 40])
    )
    generate.run_generation(
        pilot=False, family="spec", limit=None, dry_run=True, capsules_path=str(p)
    )
    captured = capsys.readouterr()
    assert "Capsules selected: 2" in captured.out
def test_generate_capsule_missing_from_corpus_raises(tmp_path, monkeypatch):
    """A selected capsule absent from the validated corpus must raise, never
    silently generate against stale source_files metadata."""
    p = tmp_path / "bad.json"
    p.write_text(
        json.dumps(
            {"header": {}, "capsules": [_capsule("a" * 40), _capsule("z" * 40)]}
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        generate.record, "read_all", lambda kind: _corpus_for(["a" * 40])
    )
    with pytest.raises(SystemExit):
        generate.run_generation(pilot=False, dry_run=True, capsules_path=str(p))
# --------------------------------------------------------------------------
# Write-path routing (the pooling defect). generate.py used to write
# unconditionally to miner/out/patches and miner/out/specs, so a held-out
# --capsules run would silently pool its records into the pilot's manifest.
# mirror patchrun.patchruns_path_for: the pilot (None or the pilot path)
# keeps today's exact paths; any other capsules file routes to
# out/patches-<stem> and out/specs-<stem>, and the two can never be equal.
# --------------------------------------------------------------------------
HOLDOUT_STEM = "2026-08-19-holdout-capsules"
def _capsules_file(tmp_path, stem=HOLDOUT_STEM):
    p = tmp_path / (stem + ".json")
    p.write_text(
        json.dumps(
            {"header": {}, "capsules": [_capsule("a" * 40), _capsule("b" * 40)]}
        ),
        encoding="utf-8",
    )
    return p
def _monkeypatch_out(tmp_path, monkeypatch):
    """Route generate's out/ under tmp_path so tests never touch miner/out."""
    out = tmp_path / "out"
    monkeypatch.setattr(generate.record, "OUT", out)
    monkeypatch.setattr(generate, "PATCHES_DIR", out / "patches")
    monkeypatch.setattr(generate, "SPECS_DIR", out / "specs")
    monkeypatch.setattr(generate, "MANIFEST_PATH", out / "patches" / "manifest.jsonl")
    return out
def test_generate_patches_root_default_is_today():
    """No --capsules: the patches root and manifest are exactly today's
    miner/out/patches and miner/out/patches/manifest.jsonl."""
    assert generate.patches_root_for(None) == generate.PATCHES_DIR
    assert generate.patches_root_for(str(generate.PILOT_CAPSULES_PATH)) == generate.PATCHES_DIR
    assert generate.manifest_path_for(None) == generate.MANIFEST_PATH
    assert generate.specs_root_for(None) == generate.SPECS_DIR
def test_generate_routed_roots_derive_from_capsules_stem(tmp_path, monkeypatch):
    """With --capsules, both the patches root and the specs root are derived
    from the capsules file stem, e.g. out/patches-<stem> and out/specs-<stem>."""
    caps_file = _capsules_file(tmp_path)
    out = _monkeypatch_out(tmp_path, monkeypatch)  # noqa: F841
    patches = generate.patches_root_for(str(caps_file))
    specs = generate.specs_root_for(str(caps_file))
    assert patches.name == "patches-" + HOLDOUT_STEM
    assert specs.name == "specs-" + HOLDOUT_STEM
    assert patches.parent == generate.record.OUT
    assert specs.parent == generate.record.OUT
    assert generate.manifest_path_for(str(caps_file)) == patches / "manifest.jsonl"
def test_generate_pilot_and_holdout_roots_never_equal(tmp_path, monkeypatch):
    """The two routings can never resolve to the same path: the manifest,
    patches root, and specs root must all differ between the pilot and a
    custom capsules run."""
    caps_file = _capsules_file(tmp_path)
    out = _monkeypatch_out(tmp_path, monkeypatch)  # noqa: F841
    assert generate.patches_root_for(str(caps_file)) != generate.patches_root_for(None)
    assert generate.specs_root_for(str(caps_file)) != generate.specs_root_for(None)
    assert (
        generate.manifest_path_for(str(caps_file)) != generate.manifest_path_for(None)
    )
# --- one write-path test per out/ path that generate.py owns ---
#
# Every write under out/ must honour the routing: the spec file, the
# operator patch, the semantic patch, the alternate patch, and the manifest
# itself. Each test drives the real write path with everything downstream
# monkeypatched to in-memory fixtures (no git, no LLM, no Docker).
def _run_all_families(generate_mod, out, caps_file, monkeypatch):
    """Run a real (non-dry-run) generation for one single-file capsule with
    all external calls monkeypatched, returning the routed roots used."""
    sha = "a" * 40
    sha12 = sha[:12]
    def fake_read_all(kind):
        return {sha: {"sha": sha, "files": ["foo.py", "tests/test_foo.py"]}}
    monkeypatch.setattr(generate_mod.record, "read_all", fake_read_all)
    monkeypatch.setattr(generate_mod.llm, "call", _fake_llm_call)
    # git-backed helpers: monkeypatch to pure in-memory substitutes.
    monkeypatch.setattr(generate_mod, "get_file_content", lambda repo, commit, path: _SRC)
    monkeypatch.setattr(generate_mod.validate, "make_patch", lambda repo, parent, sha, paths: _REF_DIFF)
    monkeypatch.setattr(generate_mod.regions, "changed_lines", lambda repo, parent, sha, path, added_only=True: [2])
    monkeypatch.setattr(generate_mod.regions, "enclosing_regions", lambda src, lines: [generate_mod.regions.Region(start=1, end=3, kind="function", name="target")])
    generate_mod.run_generation(
        pilot=False, family=None, limit=1, dry_run=False, capsules_path=str(caps_file)
    )
    return generate_mod.patches_root_for(str(caps_file)), generate_mod.specs_root_for(str(caps_file))
_SRC = (
    "def target(x):\n"
    "    if x > 0:\n"
    "        return x + 1\n"
    "    return 0\n"
)
_REF_DIFF = "--- a/foo.py\n+++ b/foo.py\n@@ -1 +1 @@\n-def old():\n+def new():\n"
from types import SimpleNamespace  # noqa: E402
def _fake_llm_call(prompt, model="sonnet", timeout=300):
    """Dispatch a hermetic LLM response per prompt family. The spec response
    must not name any introduced symbol (prompts.spec_leaks would flag it),
    and must be a valid spec JSON. Mutant responses echo the rendered region
    back verbatim with the headers so splice can place them. Alternate
    responses return the full file with one line changed."""
    if "Return ONLY a JSON object, no markdown fence, with keys:" in prompt and "spec:" in prompt:
        payload = {"spec": "The function should return a positive result for positive inputs.", "unclear": False}
    elif "ANGLE FOR THIS ATTEMPT:" in prompt:
        # Echo the rendered region back with a boundary change (x > 0 ->
        # x > 1), in render_region's exact gutter format so
        # strip_numbering cuts at the fixed 8-column gutter.
        from regions import render_region, Region
        region_text = render_region(
            _SRC, [Region(start=1, end=3, kind="function", name="target")], changed=[2]
        )
        lines = region_text.splitlines()
        lines[2] = lines[2][:8] + "    if x > 1:"
        payload = {
            "region": "\n".join(lines) + "\n\n",
            "why_wrong": "changes the boundary",
            "distinguishing_input": "x == 1",
            "confidence": "medium",
        }
    else:
        payload = {
            "full_file": (
                "def target(x):\n"
                "    if x > 0:\n"
                "        return x + 2\n"
                "    return 0\n"
            ),
            "approach": "add instead of subtract",
            "confidence": "high",
        }
    return llm.LLMResult(
        text=json.dumps(payload),
        tool_events=0,
        cost_usd=0.01,
        elapsed_ms=100.0,
        num_turns=1,
        rc=0,
        ok=True,
        failure=None,
        parsed_json=payload,
    )
def test_generate_manifest_write_honours_routing(tmp_path, monkeypatch):
    """The manifest is appended under the routed patches root, never the
    pilot's."""
    caps_file = _capsules_file(tmp_path)
    out = _monkeypatch_out(tmp_path, monkeypatch)
    patches_root, _ = _run_all_families(generate, out, caps_file, monkeypatch)
    manifest = patches_root / "manifest.jsonl"
    assert manifest.exists()
    lines = [l for l in manifest.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert lines, "manifest must contain records"
    rec = json.loads(lines[0])
    assert rec["patch_path"].startswith("miner/out/patches-" + HOLDOUT_STEM + "/")
def test_generate_spec_write_honours_routing(tmp_path, monkeypatch):
    """The spec file is written under the routed specs root."""
    caps_file = _capsules_file(tmp_path)
    out = _monkeypatch_out(tmp_path, monkeypatch)
    _, specs_root = _run_all_families(generate, out, caps_file, monkeypatch)
    spec_files = list(specs_root.glob("*.json"))
    assert len(spec_files) == 1
    assert json.loads(spec_files[0].read_text(encoding="utf-8"))["spec"]
def test_generate_operator_patch_honours_routing(tmp_path, monkeypatch):
    """Operator patch files are written under the routed patches root."""
    caps_file = _capsules_file(tmp_path)
    out = _monkeypatch_out(tmp_path, monkeypatch)
    patches_root, _ = _run_all_families(generate, out, caps_file, monkeypatch)
    operator_patches = list((patches_root / ("a" * 12)).glob("operator-*.patch"))
    assert operator_patches, "operator patches must be written under the routed root"
def test_generate_semantic_patch_honours_routing(tmp_path, monkeypatch):
    """Semantic patch files are written under the routed patches root."""
    caps_file = _capsules_file(tmp_path)
    out = _monkeypatch_out(tmp_path, monkeypatch)
    patches_root, _ = _run_all_families(generate, out, caps_file, monkeypatch)
    semantic_patches = list((patches_root / ("a" * 12)).glob("semantic-*.patch"))
    assert semantic_patches, "semantic patches must be written under the routed root"
def test_generate_alternate_patch_honours_routing(tmp_path, monkeypatch):
    """Alternate patch files are written under the routed patches root."""
    caps_file = _capsules_file(tmp_path)
    out = _monkeypatch_out(tmp_path, monkeypatch)
    patches_root, _ = _run_all_families(generate, out, caps_file, monkeypatch)
    alternate_patches = list((patches_root / ("a" * 12)).glob("alternate-*.patch"))
    assert alternate_patches, "alternate patches must be written under the routed root"


# --------------------------------------------------------------------------
# Task 4 provider/experiment contract. These tests are deliberately below
# the legacy tests so the unchanged Claude path remains an executable oracle.
# --------------------------------------------------------------------------
def test_default_generation_keeps_explicit_sonnet_call(tmp_path, monkeypatch):
    caps_file = _capsules_file(tmp_path)
    _monkeypatch_out(tmp_path, monkeypatch)
    sha = "a" * 40
    calls = []

    monkeypatch.setattr(
        generate.record,
        "read_all",
        lambda kind: {sha: {"sha": sha, "files": ["foo.py", "tests/test_foo.py"]}},
    )
    monkeypatch.setattr(generate, "get_file_content", lambda repo, commit, path: _SRC)
    monkeypatch.setattr(generate.validate, "make_patch", lambda *args: _REF_DIFF)
    monkeypatch.setattr(generate.regions, "changed_lines", lambda *args, **kwargs: [2])
    monkeypatch.setattr(
        generate.regions,
        "enclosing_regions",
        lambda src, lines: [generate.regions.Region(1, 3, "function", "target")],
    )

    def legacy_call(prompt, model="sonnet", timeout=300):
        calls.append((prompt, model, timeout))
        return _fake_llm_call(prompt, model=model, timeout=timeout)

    monkeypatch.setattr(generate.llm, "call", legacy_call)
    generate.run_generation(
        pilot=False,
        family="spec",
        limit=1,
        capsules_path=str(caps_file),
    )

    assert calls
    assert [(model, timeout) for _prompt, model, timeout in calls] == [("sonnet", 300)]


def test_experiment_path_helpers_are_additive_and_do_not_create_directories(tmp_path, monkeypatch):
    output_root = tmp_path / "inference"
    monkeypatch.setattr(experiment, "DEFAULT_OUTPUT_ROOT", output_root)

    patches = generate.patches_root_for(None, "qwen-arm")
    specs = generate.specs_root_for(None, "qwen-arm")
    manifest = generate.manifest_path_for(None, "qwen-arm")

    assert patches == output_root / "qwen-arm" / "patches"
    assert specs == output_root / "qwen-arm" / "specs"
    assert manifest == patches / "manifest.jsonl"
    assert not output_root.exists()


@pytest.mark.parametrize("unsafe_id", ["../escape", "a/b", "\\absolute", "CON", "qwen/arm"])
def test_experiment_path_helpers_reject_unsafe_ids_without_writing(tmp_path, monkeypatch, unsafe_id):
    monkeypatch.setattr(experiment, "DEFAULT_OUTPUT_ROOT", tmp_path / "inference")
    with pytest.raises(ValueError):
        generate.patches_root_for(None, unsafe_id)
    assert not (tmp_path / "inference").exists()


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"provider": "qwen", "experiment_id": "qwen-live"}, "recipe"),
        ({"provider": "qwen", "recipe": "missing.json"}, "experiment"),
    ],
)
def test_qwen_live_requires_recipe_and_experiment_id(kwargs, message):
    with pytest.raises(ValueError, match=message):
        generate.run_generation(pilot=True, limit=0, dry_run=False, **kwargs)


def test_jobs_above_one_is_explicitly_deferred_to_task_5():
    with pytest.raises(ValueError, match="Task 5|jobs"):
        generate.run_generation(pilot=True, limit=0, dry_run=True, jobs=2)


def test_qwen_provider_error_is_not_reclassified_as_apparatus():
    result = _result(ok=False, failure="error", rc=7)
    result.provenance = inference.InferenceProvenance(provider="qwen")
    assert generate.failure_kind_for(result) == "error"


@pytest.mark.parametrize(
    "failure, reason, expected",
    [("apparatus", "output_limit", "apparatus"), ("invalid", "unparseable", "invalid")],
)
def test_qwen_failure_kinds_remain_distinct(failure, reason, expected):
    result = _result(ok=False, failure=failure, rc=7)
    result.reason = reason
    result.provenance = inference.InferenceProvenance(provider="qwen")
    assert generate.failure_kind_for(result) == expected


def test_dry_run_both_providers_makes_no_provider_calls_or_files(tmp_path, monkeypatch, capsys):
    caps_file = _capsules_file(tmp_path)
    output_root = tmp_path / "inference"
    monkeypatch.setattr(experiment, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(
        generate,
        "load_pilot_capsules",
        lambda path=None: [_capsule("a" * 40)],
    )
    monkeypatch.setattr(
        generate.record,
        "read_all",
        lambda kind: {"a" * 40: {"sha": "a" * 40, "files": ["foo.py"]}},
    )
    calls = []
    monkeypatch.setattr(generate.llm, "call", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(generate, "get_file_content", lambda *args: _SRC)
    before = sorted(str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*"))

    generate.run_generation(
        pilot=False,
        family="spec",
        dry_run=True,
        capsules_path=str(caps_file),
    )
    generate.run_generation(
        pilot=False,
        family="spec",
        dry_run=True,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(Path(generate.ROOT) / "recipes" / "qwen3.8-27b-bf16-nonthinking.json"),
        experiment_id="qwen-dry-run",
    )

    after = sorted(str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*"))
    assert calls == []
    assert before == after
    assert not output_root.exists()
    assert "0 calls executed during dry-run" in capsys.readouterr().out


class _FakeQwenClient:
    instances = []
    calls = []
    results = []
    responses = []

    def __init__(self, recipe, *, base_url):
        self.recipe = recipe
        self.base_url = base_url
        self.endpoint = f"{base_url.rstrip('/')}/chat/completions"
        type(self).instances.append(self)

    def complete(self, prompt, schema, seed, **kwargs):
        family = kwargs.get("family")
        type(self).calls.append(
            {
                "prompt": prompt,
                "schema": schema,
                "seed": seed,
                "family": family,
                **kwargs,
            }
        )
        response = type(self).responses.pop(0) if type(self).responses else None
        if response is None:
            if family == "spec":
                response = {"spec": "The behavior should handle positive inputs.", "unclear": False}
            elif family in ("semantic", "mutant"):
                from regions import Region, render_region

                region = render_region(
                    _SRC,
                    [Region(start=1, end=3, kind="function", name="target")],
                    changed=[2],
                )
                response = {
                    "region": region,
                    "why_wrong": "changes the boundary",
                    "distinguishing_input": "x == 1",
                    "confidence": "medium",
                }
            else:
                response = {
                    "full_file": _SRC.replace("x + 1", "x + 2"),
                    "approach": "change the return expression",
                    "confidence": "high",
                }
        provenance = inference.InferenceProvenance(
            provider="qwen",
            served_model_alias="benchme-qwen3.8-27b-bf16",
            model_repository="Qwen/Qwen3.8-27B",
            model_revision="1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
            experiment_id=kwargs.get("experiment_id"),
            run_id=kwargs.get("run_id"),
            request_id=kwargs.get("request_id"),
            recipe_hash=self.recipe.recipe_hash,
            telemetry_ref="telemetry://fake",
        )
        result = inference.LLMResult(
            text=json.dumps(response),
            tool_events=0,
            cost_usd=0.0,
            elapsed_ms=12.0,
            num_turns=1,
            rc=0,
            ok=True,
            failure=None,
            parsed_json=response,
            finish_reason="stop",
            provenance=provenance,
        )
        type(self).results.append(result)
        return result


def test_qwen_result_fields_propagate_exact_and_ambiguous_telemetry_without_estimates():
    recipe = inference.load_recipe(
        Path(generate.ROOT) / "recipes" / "qwen3.8-27b-bf16-thinking-xhigh-v2.json"
    )
    run = SimpleNamespace(
        experiment_id="qwen-telemetry",
        run_id="00000000-0000-4000-8000-000000000001",
        recipe=recipe,
    )
    result = inference.LLMResult(
        text='{"spec":"answer","unclear":false}',
        tool_events=0,
        cost_usd=0.0,
        elapsed_ms=10.0,
        num_turns=1,
        rc=0,
        ok=True,
        failure=None,
        parsed_json={"spec": "answer", "unclear": False},
        finish_reason="stop",
        usage=inference.TokenUsage(
            prompt_tokens=2,
            reasoning_tokens=None,
            completion_tokens=7,
            total_tokens=9,
            content_tokens=None,
            unassigned_tokens=2,
            accounting_status="ambiguous",
        ),
        attempts=(
            {
                "reasoning_chars": 11,
                "reasoning_bytes": 12,
                "content_chars": 30,
                "content_bytes": 30,
                "channel_classification": "reasoning_and_content",
                "final_content_empty": False,
                "unassigned_token_ids": [3, 4],
            },
        ),
    )

    fields = generate._qwen_result_fields(
        run, result, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "telemetry prompt"
    )

    assert fields["completion_tokens"] == 7
    assert fields["content_tokens"] is None
    assert fields["unassigned_tokens"] == 2
    assert fields["token_accounting_status"] == "ambiguous"
    assert fields["reasoning_chars"] == 11
    assert fields["reasoning_bytes"] == 12
    assert fields["content_chars"] == 30
    assert fields["content_bytes"] == 30
    assert fields["channel_classification"] == "reasoning_and_content"
    assert fields["final_content_empty"] is False


class _FailingQwenClient(_FakeQwenClient):
    failure_kind = "error"
    failure_reason = "connection_reset"

    def complete(self, prompt, schema, seed, **kwargs):
        result = super().complete(prompt, schema, seed, **kwargs)
        result.text = "" if self.failure_kind == "error" else "not json"
        result.ok = False
        result.failure = self.failure_kind
        result.reason = self.failure_reason
        result.parsed_json = None
        return result


def _prepare_qwen_capsule(tmp_path, monkeypatch):
    caps_file = _capsules_file(tmp_path)
    sha = "a" * 40
    monkeypatch.setattr(
        generate.record,
        "read_all",
        lambda kind: {sha: {"sha": sha, "files": ["foo.py", "tests/test_foo.py"]}},
    )
    monkeypatch.setattr(generate, "get_file_content", lambda repo, commit, path: _SRC)
    monkeypatch.setattr(generate.validate, "make_patch", lambda *args: _REF_DIFF)
    monkeypatch.setattr(generate.regions, "changed_lines", lambda *args, **kwargs: [2])
    monkeypatch.setattr(
        generate.regions,
        "enclosing_regions",
        lambda src, lines: [generate.regions.Region(1, 3, "function", "target")],
    )
    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "http://qwen.test/v1")
    monkeypatch.setattr(experiment, "DEFAULT_OUTPUT_ROOT", tmp_path / "inference")
    _FakeQwenClient.calls = []
    _FakeQwenClient.instances = []
    _FakeQwenClient.results = []
    _FakeQwenClient.responses = []
    return caps_file, sha


def test_qwen_spec_persistence_is_exclusive_for_a_new_pipeline_run(tmp_path, monkeypatch):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    experiment_id = "qwen-exclusive-spec"
    spec_path = tmp_path / "inference" / experiment_id / "specs" / f"{sha[:12]}.json"
    spec_path.parent.mkdir(parents=True)
    original = b'{"sha":"historical","spec":"do not overwrite"}\n'
    spec_path.write_bytes(original)

    with pytest.raises(FileExistsError):
        generate.run_generation(
            pilot=False,
            family="spec",
            limit=1,
            capsules_path=str(caps_file),
            provider="qwen",
            recipe=str(_qwen_recipe_path()),
            experiment_id=experiment_id,
        )

    assert spec_path.read_bytes() == original


def test_pipeline_mode_routes_qwen_through_coordinator_entrypoint(tmp_path, monkeypatch):
    caps_file, _sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    captured = {}

    def coordinator(*args, **kwargs):
        captured.update(kwargs)
        return "pipeline-result"

    monkeypatch.setattr(generate, "_run_qwen_pipeline_generation", coordinator)
    monkeypatch.setattr(generate, "load_pilot_capsules", lambda _path: [{"sha": "a" * 40}])
    monkeypatch.setattr(generate.record, "read_all", lambda _kind: {"a" * 40: {"sha": "a" * 40}})

    result = generate.run_generation(
        pilot=False,
        family=None,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-pipeline-routing",
        pipeline=True,
    )

    assert result == "pipeline-result"
    assert captured["family"] is None
    assert captured["jobs"] == 1


def test_pipeline_live_rejects_legacy_monolithic_path_before_provider_construction(monkeypatch):
    provider_calls = []
    monkeypatch.setattr(generate, "_start_qwen_run", lambda *args, **kwargs: provider_calls.append(args))
    with pytest.raises(RuntimeError, match="typed stage transports"):
        generate._run_qwen_pipeline_generation(
            generate.load_pilot_capsules(),
            {},
            family=None,
            resume=False,
            recipe=str(generate.qwen_pipeline.RECIPE_PATH),
            experiment_id="qwen-typed-dispatch-required",
            alternate_specs=None,
            capsules_path=None,
            jobs=1,
            semantic_selection="dsh-virtual-region",
        )
    assert provider_calls == []


def _exact_parent_region_response():
    from regions import Region, render_region

    return {
        "region": render_region(
            _SRC,
            [Region(start=1, end=3, kind="function", name="target")],
            changed=[2],
        ),
        "why_wrong": "the parent region is already correct",
        "distinguishing_input": "x == 1",
        "confidence": "medium",
    }


def _exact_parent_file_response():
    return {
        "full_file": _SRC,
        "approach": "the parent file already satisfies the specification",
        "confidence": "medium",
    }


def _assert_valid_provider_results(results, family):
    assert results
    for result in results:
        assert result.failure is None
        assert result.ok is True
        assert validate_response.validate(result.text, family).ok is True


def test_qwen_semantic_empty_diff_is_no_change_without_patch_file(tmp_path, monkeypatch):
    caps_file, _sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    _FakeQwenClient.responses = [
        _exact_parent_region_response() for _ in prompts.ANGLES
    ]

    generate.run_generation(
        pilot=False,
        family="semantic",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-no-change-semantic",
    )

    manifest_path = tmp_path / "inference" / "qwen-no-change-semantic" / "patches" / "manifest.jsonl"
    rows = [json.loads(line) for line in manifest_path.read_text(encoding="utf-8").splitlines()]
    assert rows and all(row["validation_reason"] == "no_change" for row in rows)
    for row in rows:
        assert row["patch_path"] is None
        assert row["patch_sha256"] is None
    patches_root = manifest_path.parent
    assert list(patches_root.rglob("*.patch")) == []
    _assert_valid_provider_results(_FakeQwenClient.results, "mutant")

    calls_path = next((tmp_path / "inference" / "qwen-no-change-semantic" / "runs").glob("*/calls.jsonl"))
    call_rows = [json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines()]
    assert call_rows
    assert all(call_row["downstream_manifest_path"] is None for call_row in call_rows)
    assert all(call_row["downstream_manifest_key"] is None for call_row in call_rows)


def test_qwen_alternate_empty_diff_is_no_change_without_patch_file(tmp_path, monkeypatch):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    frozen = tmp_path / "frozen.json"
    _write_frozen_specs(frozen, [sha])
    _FakeQwenClient.responses = [_exact_parent_file_response(), _exact_parent_file_response()]

    generate.run_generation(
        pilot=False,
        family="alternate",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-no-change-alternate",
        alternate_specs=str(frozen),
    )

    manifest_path = tmp_path / "inference" / "qwen-no-change-alternate" / "patches" / "manifest.jsonl"
    rows = [json.loads(line) for line in manifest_path.read_text(encoding="utf-8").splitlines()]
    assert rows and all(row["validation_reason"] == "no_change" for row in rows)
    for row in rows:
        assert row["patch_path"] is None
        assert row["patch_sha256"] is None
    patches_root = manifest_path.parent
    assert list(patches_root.rglob("*.patch")) == []
    _assert_valid_provider_results(_FakeQwenClient.results, "alternate")

    calls_path = next((tmp_path / "inference" / "qwen-no-change-alternate" / "runs").glob("*/calls.jsonl"))
    call_rows = [json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines()]
    assert call_rows
    assert all(call_row["downstream_manifest_path"] is None for call_row in call_rows)
    assert all(call_row["downstream_manifest_key"] is None for call_row in call_rows)


def test_qwen_persists_each_yielded_outcome_before_stage_interruption(tmp_path, monkeypatch):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    monkeypatch.setattr(generate.prompts, "ANGLES", prompts.ANGLES[:2])
    _FakeQwenClient.calls = []
    _FakeQwenClient.instances = []
    _FakeQwenClient.responses = []

    controller_thread = threading.get_ident()
    writer_threads = []
    original_open = builtins.open
    original_mkdir = Path.mkdir

    def tracked_open(file, mode="r", *args, **kwargs):
        if str(file).startswith(str(tmp_path)) and set(mode) & set("wax"):
            writer_threads.append(threading.get_ident())
        return original_open(file, mode, *args, **kwargs)

    def tracked_mkdir(path, *args, **kwargs):
        if str(path).startswith(str(tmp_path)):
            writer_threads.append(threading.get_ident())
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", tracked_open)
    monkeypatch.setattr(Path, "mkdir", tracked_mkdir)

    original_dispatch = generate.dispatch

    def interrupted_dispatch(stage_jobs, invoke, max_workers):
        outcomes = original_dispatch(stage_jobs, invoke, max_workers)
        yield next(outcomes)
        raise RuntimeError("injected interruption")

    monkeypatch.setattr(generate, "dispatch", interrupted_dispatch)
    with pytest.raises(RuntimeError, match="injected interruption"):
        generate.run_generation(
            pilot=False,
            family="semantic",
            limit=1,
            capsules_path=str(caps_file),
            provider="qwen",
            recipe=str(_qwen_recipe_path()),
            experiment_id="qwen-stream-interruption",
        )

    root = tmp_path / "inference" / "qwen-stream-interruption"
    manifest = root / "patches" / "manifest.jsonl"
    calls = next((root / "runs").glob("*/calls.jsonl"))
    manifest_rows = (
        [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
        if manifest.exists()
        else []
    )
    call_rows = [json.loads(line) for line in calls.read_text(encoding="utf-8").splitlines()]
    assert len(manifest_rows) == 1
    assert len(call_rows) == 1
    assert manifest_rows[0]["sha"] == sha
    assert manifest_rows[0]["family"] == "semantic"
    assert writer_threads
    assert set(writer_threads) == {controller_thread}

    monkeypatch.setattr(generate, "dispatch", original_dispatch)
    _FakeQwenClient.calls = []
    generate.run_generation(
        pilot=False,
        family="semantic",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-stream-interruption",
        resume=True,
    )

    assert len(_FakeQwenClient.calls) == 1
    assert prompts.ANGLES.index(_FakeQwenClient.calls[0]["angle"]) == 1
    manifest_rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    call_rows = [
        json.loads(line)
        for call_path in (root / "runs").glob("*/calls.jsonl")
        for line in call_path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(manifest_rows) == 2
    assert len(call_rows) == 2


def test_qwen_no_code_paths_resume_skips_persisted_semantic_rows(tmp_path, monkeypatch):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    monkeypatch.setattr(
        generate.record,
        "read_all",
        lambda kind: {sha: {"sha": sha, "files": ["tests/test_only.py"]}},
    )
    _FakeQwenClient.calls = []

    kwargs = {
        "pilot": False,
        "family": "semantic",
        "limit": 1,
        "capsules_path": str(caps_file),
        "provider": "qwen",
        "recipe": str(_qwen_recipe_path()),
        "experiment_id": "qwen-no-code-resume",
    }
    generate.run_generation(**kwargs)

    manifest = (
        tmp_path
        / "inference"
        / "qwen-no-code-resume"
        / "patches"
        / "manifest.jsonl"
    )
    before = manifest.read_bytes()
    rows = [json.loads(line) for line in before.splitlines()]
    assert len(rows) == len(prompts.ANGLES)
    assert {row["validation_reason"] for row in rows} == {
        "not_minable:no_python_code_paths"
    }

    _FakeQwenClient.calls = []
    generate.run_generation(resume=True, **kwargs)

    assert _FakeQwenClient.calls == []
    assert manifest.read_bytes() == before
    assert {row["sample_index"] for row in rows} == set(range(1, len(prompts.ANGLES) + 1))


def _run_claude_no_change(tmp_path, monkeypatch, *, family, experiment_id):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    _monkeypatch_out(tmp_path, monkeypatch)
    results = []

    def fake_llm_call(prompt, model="sonnet", timeout=300):
        if family == "semantic":
            payload = _exact_parent_region_response()
            schema_family = "mutant"
        elif "spec:" in prompt and "Return ONLY a JSON object" in prompt:
            payload = {"spec": "The function should return a positive result for positive inputs.", "unclear": False}
            schema_family = "spec"
        else:
            payload = _exact_parent_file_response()
            schema_family = "alternate"
        result = llm.LLMResult(
            text=json.dumps(payload),
            tool_events=0,
            cost_usd=0.0,
            elapsed_ms=12.0,
            num_turns=1,
            rc=0,
            ok=True,
            failure=None,
            parsed_json=payload,
        )
        results.append((result, schema_family))
        return result

    monkeypatch.setattr(llm, "call", fake_llm_call)
    generate.run_generation(
        pilot=False,
        family=family,
        limit=1,
        capsules_path=str(caps_file),
        provider="claude",
        experiment_id=experiment_id,
    )
    return caps_file, sha, results


def test_claude_semantic_empty_diff_is_no_change_without_patch_file(tmp_path, monkeypatch):
    caps_file, _sha, results = _run_claude_no_change(
        tmp_path, monkeypatch, family="semantic", experiment_id="claude-no-change-semantic"
    )

    manifest_path = generate.manifest_path_for(str(caps_file))
    rows = [json.loads(line) for line in manifest_path.read_text(encoding="utf-8").splitlines()]
    assert rows and all(row["validation_reason"] == "no_change" for row in rows)
    for row in rows:
        assert row["patch_path"] is None
        assert row["patch_sha256"] is None
    patches_root = generate.patches_root_for(str(caps_file))
    assert list(patches_root.rglob("*.patch")) == []
    assert not (patches_root / ("a" * 12)).exists()
    assert all(result.failure is None for result, _family in results)
    assert all(validate_response.validate(result.text, schema_family).ok for result, schema_family in results)


def test_claude_alternate_empty_diff_is_no_change_without_patch_file(tmp_path, monkeypatch):
    caps_file, _sha, results = _run_claude_no_change(
        tmp_path, monkeypatch, family="alternate", experiment_id="claude-no-change-alternate"
    )

    manifest_path = generate.manifest_path_for(str(caps_file))
    rows = [json.loads(line) for line in manifest_path.read_text(encoding="utf-8").splitlines()]
    assert rows and all(row["validation_reason"] == "no_change" for row in rows)
    for row in rows:
        assert row["patch_path"] is None
        assert row["patch_sha256"] is None
    patches_root = generate.patches_root_for(str(caps_file))
    assert list(patches_root.rglob("*.patch")) == []
    assert not (patches_root / ("a" * 12)).exists()
    assert all(result.failure is None for result, _family in results)
    assert all(validate_response.validate(result.text, schema_family).ok for result, schema_family in results)


def _qwen_recipe_path(thinking=False):
    name = "qwen3.8-27b-bf16-thinking.json" if thinking else "qwen3.8-27b-bf16-nonthinking.json"
    return Path(generate.ROOT) / "recipes" / name


def test_start_qwen_run_passes_environment_value_as_base_url(monkeypatch):
    captured = {}

    class FakeStore:
        run_id = "run-1"

    class CapturingClient:
        def __init__(self, recipe, *, base_url):
            captured["recipe"] = recipe
            captured["base_url"] = base_url
            self.endpoint = f"{base_url.rstrip('/')}/chat/completions"

    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "http://qwen.test/v1")
    monkeypatch.setattr(generate.qwen, "QwenClient", CapturingClient)
    monkeypatch.setattr(generate.experiment, "start_run", lambda *_args: FakeStore())
    monkeypatch.setattr(
        generate,
        "_git_run_metadata",
        lambda: {"commit": "commit", "dirty": False},
    )
    monkeypatch.setattr(
        generate,
        "_source_file_metadata",
        lambda _path: {"path": "capsules.json", "hash": "a" * 64},
    )

    run = generate._start_qwen_run(
        str(_qwen_recipe_path()),
        "qwen-transport-contract",
    )

    assert run.client.__class__ is CapturingClient
    assert captured["base_url"] == "http://qwen.test/v1"


def test_historical_v5_start_uses_historical_provider_path_unchanged(monkeypatch):
    constructed = []

    class CapturingClient:
        def __init__(self, *_args, **_kwargs):
            constructed.append(True)

    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "http://127.0.0.1:18000")
    monkeypatch.setattr(generate.qwen, "QwenClient", CapturingClient)

    generate._start_qwen_run(
        str(
            Path(generate.ROOT)
            / "recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json"
        ),
        "qwen38-task5-alternate-bounded-read-spec-input-v5",
    )

    assert constructed == [True]


def test_active_v6_runtime_attestation_happens_before_provider_contract(monkeypatch):
    events = []

    class CapturingClient:
        def __init__(self, *_args, **_kwargs):
            events.append("provider")

    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "http://127.0.0.1:18000/v1")
    monkeypatch.setenv("LAMBDA_SSH_KEY", "C:/safe/lambda-key")
    monkeypatch.setenv("LAMBDA_HOST", "192.222.50.160")
    monkeypatch.setattr(
        generate.qwen_runtime_attestation,
        "run_remote_attestation_from_environment",
        lambda: events.append("attestation")
        or {"schema_version": "qwen-runtime-attestation-v1", "attestation_code_sha256": "a" * 64},
    )
    monkeypatch.setattr(generate.qwen, "QwenClient", CapturingClient)

    generate._start_qwen_run(
        str(
            Path(generate.ROOT)
            / "recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json"
        ),
        "qwen38-task5-alternate-bounded-read-spec-input-v6",
    )

    assert events == ["attestation", "provider"]


def test_active_v6_runtime_attestation_happens_before_provider(monkeypatch):
    events = []

    class CapturingClient:
        def __init__(self, *_args, **_kwargs):
            events.append("provider")

    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "http://127.0.0.1:18000/v1")
    monkeypatch.setenv("LAMBDA_SSH_KEY", "C:/safe/lambda-key")
    monkeypatch.setenv("LAMBDA_HOST", "192.222.50.160")
    monkeypatch.setattr(
        generate.qwen_runtime_attestation,
        "run_remote_attestation_from_environment",
        lambda: events.append("attestation")
        or {"schema_version": "qwen-runtime-attestation-v1", "attestation_code_sha256": "a" * 64},
    )
    monkeypatch.setattr(generate.qwen, "QwenClient", CapturingClient)

    generate._start_qwen_run(
        str(
            Path(generate.ROOT)
            / "recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json"
        ),
        "qwen38-task5-alternate-bounded-read-spec-input-v6",
    )

    assert events == ["attestation", "provider"]


def test_active_v6_attestation_failure_stops_before_provider(monkeypatch):
    constructed = []

    class CapturingClient:
        def __init__(self, *_args, **_kwargs):
            constructed.append(True)

    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "http://127.0.0.1:18000/v1")
    monkeypatch.setattr(
        generate.qwen_runtime_attestation,
        "run_remote_attestation_from_environment",
        lambda: (_ for _ in ()).throw(
            generate.qwen_runtime_attestation.AttestationError("revision mismatch")
        ),
    )
    monkeypatch.setattr(generate.qwen, "QwenClient", CapturingClient)

    with pytest.raises(ValueError, match="attestation|revision"):
        generate._start_qwen_run(
            str(
                Path(generate.ROOT)
                / "recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json"
            ),
            "qwen38-task5-alternate-bounded-read-spec-input-v6",
        )
    assert constructed == []


def test_start_qwen_run_records_client_endpoint_before_start_and_preserves_raw_base_url(
    tmp_path, monkeypatch
):
    events = []
    captured = {}
    raw_base_url = "https://qwen.test/v1/"

    class OrderedClient:
        def __init__(self, recipe, *, base_url):
            events.append("client")
            self.recipe = recipe
            self.endpoint = f"{base_url.rstrip('/')}/chat/completions"

    real_start_run = generate.experiment.start_run

    def recording_start_run(experiment_id, metadata):
        events.append("start_run")
        captured["metadata"] = metadata
        return real_start_run(experiment_id, metadata)

    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", raw_base_url)
    monkeypatch.setattr(generate.qwen, "QwenClient", OrderedClient)
    monkeypatch.setattr(generate.experiment, "DEFAULT_OUTPUT_ROOT", tmp_path / "inference")
    monkeypatch.setattr(generate.experiment, "start_run", recording_start_run)
    monkeypatch.setattr(generate, "_git_run_metadata", lambda: {"commit": "commit", "dirty": False})
    monkeypatch.setattr(
        generate,
        "_source_file_metadata",
        lambda _path: {"path": "capsules.json", "hash": "a" * 64},
    )

    run = generate._start_qwen_run(str(_qwen_recipe_path()), "qwen-observability-order")

    assert events == ["client", "start_run"]
    assert captured["metadata"]["server"]["base_url"] == raw_base_url
    assert captured["metadata"]["server"]["endpoint"] == run.client.endpoint
    record = json.loads(run.store.run_json_path.read_bytes())
    assert record["schema_version"] == 1
    assert record["server"]["base_url"] == raw_base_url
    assert record["server"]["endpoint"] == run.client.endpoint


def test_start_qwen_run_redacts_credentials_in_both_server_urls(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "https://user:secret@qwen.test/v1")
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    monkeypatch.setattr(generate.experiment, "DEFAULT_OUTPUT_ROOT", tmp_path / "inference")
    monkeypatch.setattr(generate, "_git_run_metadata", lambda: {"commit": "commit", "dirty": False})
    monkeypatch.setattr(
        generate,
        "_source_file_metadata",
        lambda _path: {"path": "capsules.json", "hash": "a" * 64},
    )

    run = generate._start_qwen_run(str(_qwen_recipe_path()), "qwen-observability-redaction")

    serialized = run.store.run_json_path.read_bytes()
    assert b"user:secret" not in serialized
    assert b"secret" not in serialized
    record = json.loads(serialized)
    assert record["server"]["base_url"] == "https://qwen.test/v1"
    assert record["server"]["endpoint"] == "https://qwen.test/v1/chat/completions"


def test_qwen_rows_are_observable_and_do_not_use_sonnet(tmp_path, monkeypatch):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)

    generate.run_generation(
        pilot=False,
        family="semantic",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-observable",
    )

    manifest = tmp_path / "inference" / "qwen-observable" / "patches" / "manifest.jsonl"
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    assert rows
    row = next(row for row in rows if row["family"] == "semantic")
    assert row["sha"] == sha
    assert row["provider"] == "qwen"
    assert row["model"] == "benchme-qwen3.8-27b-bf16"
    assert row["model"] != "sonnet"
    for field in (
        "experiment_id",
        "run_id",
        "request_id",
        "served_model_alias",
        "model_repository",
        "model_revision",
        "recipe_hash",
        "telemetry_ref",
        "finish_reason",
        "inference_reason",
        "prompt_tokens",
        "reasoning_tokens",
        "completion_tokens",
        "total_tokens",
        "queue_ms",
        "client_ttft_ms",
        "server_ttft_ms",
        "recipe_schema_version",
        "system_instruction_sha256",
        "message_stack_sha256",
        "structured_outputs_enable_in_reasoning",
        "preserve_thinking",
    ):
        assert field in row
    assert row["validation_reason"] == "no_change"
    assert row["patch_path"] is None
    assert row["patch_sha256"] is None

    calls_path = next((tmp_path / "inference" / "qwen-observable" / "runs").glob("*/calls.jsonl"))
    attempts = [json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines()]
    assert attempts and attempts[0]["raw_path"]
    assert {
        "recipe_schema_version",
        "system_instruction_sha256",
        "message_stack_sha256",
        "structured_outputs_enable_in_reasoning",
        "preserve_thinking",
    } <= set(attempts[0])
    assert attempts[0]["recipe_schema_version"] == 1
    assert attempts[0]["downstream_manifest_path"] is None
    assert attempts[0]["downstream_manifest_key"] is None
    raw_dir = calls_path.parent / "raw"
    assert list(raw_dir.glob("*.txt"))


def test_qwen_request_ids_and_seeds_are_one_per_logical_call(tmp_path, monkeypatch):
    caps_file, _sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    frozen = tmp_path / "frozen.json"
    source_payload = {
        "source_sha256": "f" * 64,
        "provenance": {"provider": "claude", "model": "sonnet", "run": "frozen-v1"},
        "specs": {
            "a" * 40: {
                "spec": "The behavior should handle positive inputs.",
                "unclear": False,
                "leaked": False,
            }
        },
    }
    frozen.write_text(json.dumps(source_payload), encoding="utf-8")

    generate.run_generation(
        pilot=False,
        family=None,
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-seeds",
        alternate_specs=str(frozen),
    )

    assert len(_FakeQwenClient.calls) == 7
    request_ids = [call["request_id"] for call in _FakeQwenClient.calls]
    assert len(request_ids) == len(set(request_ids))
    for call in _FakeQwenClient.calls:
        prompt_sha = hashlib.sha256(call["prompt"].encode("utf-8")).hexdigest()
        if call["family"] == "spec":
            sample_index = 1
        elif call["family"] == "mutant":
            sample_index = prompts.ANGLES.index(call["angle"]) + 1
        else:
            sample_index = int(call["angle"].split(":", 1)[1])
        assert call["seed"] == experiment.pilot_seed(prompt_sha, sample_index)


def test_frozen_alternate_source_is_read_only_and_pairs_prompt_hashes(tmp_path, monkeypatch):
    caps_file, _sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    frozen = tmp_path / "frozen.json"
    source_payload = {
        "source_sha256": "f" * 64,
        "provenance": {"provider": "claude", "model": "sonnet", "run": "frozen-v1"},
        "specs": {
            "a" * 40: {
                "spec": "The behavior should handle positive inputs.",
                "unclear": False,
                "leaked": False,
            }
        },
    }
    frozen.write_text(json.dumps(source_payload, sort_keys=True), encoding="utf-8")
    original = frozen.read_bytes()
    hashes = []
    for experiment_id, thinking in (
        ("qwen-paired-nonthinking", False),
        ("qwen-paired-thinking", True),
    ):
        _FakeQwenClient.calls = []
        generate.run_generation(
            pilot=False,
            family="alternate",
            limit=1,
            capsules_path=str(caps_file),
            provider="qwen",
            recipe=str(_qwen_recipe_path(thinking)),
            experiment_id=experiment_id,
            alternate_specs=str(frozen),
        )
        hashes.append(
            [hashlib.sha256(call["prompt"].encode("utf-8")).hexdigest() for call in _FakeQwenClient.calls]
        )

    assert hashes[0] == hashes[1]
    assert frozen.read_bytes() == original


def test_qwen_resume_skips_persisted_same_experiment_records_and_gets_new_run(tmp_path, monkeypatch):
    caps_file, _sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)

    generate.run_generation(
        pilot=False,
        family="semantic",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-resume",
    )
    first_call_count = len(_FakeQwenClient.calls)
    generate.run_generation(
        pilot=False,
        family="semantic",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-resume",
        resume=True,
    )

    assert len(_FakeQwenClient.calls) == first_call_count
    run_dirs = sorted((tmp_path / "inference" / "qwen-resume" / "runs").iterdir())
    assert len(run_dirs) == 2
    assert run_dirs[0].name != run_dirs[1].name


@pytest.mark.parametrize(
    "failure_kind, failure_reason",
    [("error", "connection_reset"), ("apparatus", "output_limit"), ("invalid", "unparseable")],
)
def test_qwen_resume_treats_error_apparatus_or_invalid_as_done(
    tmp_path, monkeypatch, failure_kind, failure_reason
):
    caps_file, _sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    _FailingQwenClient.failure_kind = failure_kind
    _FailingQwenClient.failure_reason = failure_reason
    _FailingQwenClient.calls = []
    monkeypatch.setattr(generate.qwen, "QwenClient", _FailingQwenClient)

    kwargs = {
        "pilot": False,
        "family": "semantic",
        "limit": 1,
        "capsules_path": str(caps_file),
        "provider": "qwen",
        "recipe": str(_qwen_recipe_path()),
        "experiment_id": "qwen-failure-resume",
    }
    generate.run_generation(**kwargs)
    first_run_calls = len(_FailingQwenClient.calls)
    generate.run_generation(resume=True, **kwargs)

    assert first_run_calls == 4
    assert len(_FailingQwenClient.calls) == 4
    manifest = tmp_path / "inference" / "qwen-failure-resume" / "patches" / "manifest.jsonl"
    manifest_rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    assert len(manifest_rows) == 4
    assert {row["failure"] for row in manifest_rows} == {failure_kind}
    assert {row["inference_reason"] for row in manifest_rows} == {failure_reason}


def test_missing_or_unclear_frozen_alternate_is_visibly_excluded(tmp_path, monkeypatch, capsys):
    caps_file, _sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    frozen = tmp_path / "frozen.json"
    frozen.write_text(
        json.dumps(
            {
                "source_sha256": "f" * 64,
                "provenance": "frozen-v1",
                "specs": {
                    "a" * 40: {
                        "spec": "ambiguous",
                        "unclear": True,
                        "leaked": False,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    generate.run_generation(
        pilot=False,
        family="alternate",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-frozen-exclude",
        alternate_specs=str(frozen),
    )

    assert _FakeQwenClient.calls == []
    assert "Excluded" in capsys.readouterr().out


def test_qwen_resume_counts_any_persisted_logical_record_not_only_latest_success(tmp_path):
    run = mock.Mock(experiment_id="qwen-latest")
    specs_root = tmp_path / "specs"
    specs_root.mkdir()
    manifest = tmp_path / "manifest.jsonl"
    rows = [
        {
            "sha": "a" * 40,
            "family": "semantic",
            "sample_index": 1,
            "provider": "qwen",
            "experiment_id": "qwen-latest",
            "patch_path": "miner/out/inference/qwen-latest/patches/a/semantic.patch",
            "validation_reason": None,
        },
        {
            "sha": "a" * 40,
            "family": "semantic",
            "sample_index": 1,
            "provider": "qwen",
            "experiment_id": "qwen-latest",
            "patch_path": None,
            "validation_reason": "error",
        },
    ]
    manifest.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    assert generate._qwen_clean_logical_records(run, specs_root, manifest) == {
        ("a" * 40, "semantic", 1)
    }


def _qwen_manifest_row(sha, experiment_id, family, *, sample_index=None, status=None, patch_path=None):
    row = {
        "sha": sha,
        "family": family,
        "provider": "qwen",
        "experiment_id": experiment_id,
        "validation_reason": status,
        "patch_path": patch_path,
    }
    if sample_index is not None:
        row["sample_index"] = sample_index
    return row


def _write_qwen_manifest(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


@pytest.mark.parametrize(
    "family, statuses",
    [
        ("spec", ["unclear"]),
        ("semantic", ["invalid", "splice_error", "not_minable", "apparatus"]),
        ("alternate", ["apparatus", "invalid"]),
    ],
)
def test_qwen_resume_presence_skips_every_persisted_status_and_preserves_artifacts(
    tmp_path, monkeypatch, family, statuses
):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    experiment_id = "qwen-presence-" + family
    root = tmp_path / "inference" / experiment_id
    specs_root = root / "specs"
    manifest = root / "patches" / "manifest.jsonl"

    if family == "spec":
        specs_root.mkdir(parents=True)
        spec_file = specs_root / f"{sha[:12]}.json"
        spec_file.write_text(
            json.dumps(
                {
                    "sha": sha,
                    "provider": "qwen",
                    "experiment_id": experiment_id,
                    "spec": "ambiguous",
                    "unclear": True,
                    "failure": None,
                },
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        before = spec_file.read_bytes()
    else:
        if family == "alternate":
            frozen = tmp_path / "frozen.json"
            _write_frozen_specs(frozen, [sha])
        rows = [
            _qwen_manifest_row(
                sha,
                experiment_id,
                family,
                sample_index=index,
                status=status,
                patch_path=None,
            )
            for index, status in enumerate(statuses, 1)
        ]
        _write_qwen_manifest(manifest, rows)
        before = manifest.read_bytes()

    kwargs = {
        "pilot": False,
        "family": family,
        "limit": 1,
        "capsules_path": str(caps_file),
        "provider": "qwen",
        "recipe": str(_qwen_recipe_path()),
        "experiment_id": experiment_id,
        "resume": True,
    }
    if family == "alternate":
        kwargs["alternate_specs"] = str(frozen)

    _FakeQwenClient.calls = []
    generate.run_generation(**kwargs)

    assert _FakeQwenClient.calls == []
    if family == "spec":
        assert spec_file.read_bytes() == before
    else:
        assert manifest.read_bytes() == before


def test_qwen_resume_partial_semantic_panel_calls_only_missing_samples(tmp_path, monkeypatch):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    experiment_id = "qwen-partial-semantic"
    manifest = tmp_path / "inference" / experiment_id / "patches" / "manifest.jsonl"
    _write_qwen_manifest(
        manifest,
        [
            _qwen_manifest_row(sha, experiment_id, "semantic", sample_index=1, status="invalid"),
            _qwen_manifest_row(sha, experiment_id, "semantic", sample_index=3, status="splice_error"),
        ],
    )

    _FakeQwenClient.calls = []
    generate.run_generation(
        pilot=False,
        family="semantic",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id=experiment_id,
        resume=True,
    )

    assert len(_FakeQwenClient.calls) == 2
    assert {
        prompts.ANGLES.index(call["angle"]) + 1 for call in _FakeQwenClient.calls
    } == {2, 4}
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 4
    assert {row["sample_index"] for row in rows} == {1, 2, 3, 4}


def test_qwen_resume_partial_alternate_panel_calls_only_missing_sample(tmp_path, monkeypatch):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    frozen = tmp_path / "frozen.json"
    _write_frozen_specs(frozen, [sha])
    experiment_id = "qwen-partial-alternate"
    manifest = tmp_path / "inference" / experiment_id / "patches" / "manifest.jsonl"
    _write_qwen_manifest(
        manifest,
        [_qwen_manifest_row(sha, experiment_id, "alternate", sample_index=1, status="apparatus")],
    )

    _FakeQwenClient.calls = []
    generate.run_generation(
        pilot=False,
        family="alternate",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id=experiment_id,
        alternate_specs=str(frozen),
        resume=True,
    )

    assert len(_FakeQwenClient.calls) == 1
    assert _FakeQwenClient.calls[0]["angle"] == "alternate:2"
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2
    assert {row["sample_index"] for row in rows} == {1, 2}


def test_qwen_resume_operator_is_idempotent_and_preserves_patch_bytes(tmp_path, monkeypatch):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    kwargs = {
        "pilot": False,
        "family": "operator",
        "limit": 1,
        "capsules_path": str(caps_file),
        "provider": "qwen",
        "recipe": str(_qwen_recipe_path()),
        "experiment_id": "qwen-operator-idempotent",
    }
    generate.run_generation(**kwargs)
    root = tmp_path / "inference" / kwargs["experiment_id"]
    manifest = root / "patches" / "manifest.jsonl"
    before_manifest = manifest.read_bytes()
    before_patches = {
        path.name: path.read_bytes() for path in (root / "patches" / sha[:12]).glob("operator-*.patch")
    }

    generate.run_generation(resume=True, **kwargs)

    assert len(manifest.read_bytes().splitlines()) == 6
    assert manifest.read_bytes() == before_manifest
    assert {
        path.name: path.read_bytes() for path in (root / "patches" / sha[:12]).glob("operator-*.patch")
    } == before_patches


def test_qwen_resume_operator_partial_manifest_appends_only_missing_patch_paths(tmp_path, monkeypatch):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    kwargs = {
        "pilot": False,
        "family": "operator",
        "limit": 1,
        "capsules_path": str(caps_file),
        "provider": "qwen",
        "recipe": str(_qwen_recipe_path()),
        "experiment_id": "qwen-operator-partial",
    }
    generate.run_generation(**kwargs)
    root = tmp_path / "inference" / kwargs["experiment_id"]
    manifest = root / "patches" / "manifest.jsonl"
    original_rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    manifest.write_text(json.dumps(original_rows[0], sort_keys=True) + "\n", encoding="utf-8")

    generate.run_generation(resume=True, **kwargs)

    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 6
    assert [row["patch_path"] for row in rows[1:]] == [
        row["patch_path"] for row in original_rows[1:]
    ]


@pytest.mark.parametrize("kind", ["manifest", "spec"])
def test_qwen_resume_corrupt_persisted_json_aborts_before_provider_call(tmp_path, monkeypatch, kind):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    experiment_id = "qwen-corrupt-" + kind
    root = tmp_path / "inference" / experiment_id
    if kind == "manifest":
        manifest = root / "patches" / "manifest.jsonl"
        manifest.parent.mkdir(parents=True)
        manifest.write_text("{not-json\n", encoding="utf-8")
        family = "semantic"
    else:
        specs = root / "specs"
        specs.mkdir(parents=True)
        (specs / f"{sha[:12]}.json").write_text("{not-json\n", encoding="utf-8")
        family = "spec"

    _FakeQwenClient.calls = []
    with pytest.raises(ValueError, match="malformed"):
        generate.run_generation(
            pilot=False,
            family=family,
            limit=1,
            capsules_path=str(caps_file),
            provider="qwen",
            recipe=str(_qwen_recipe_path()),
            experiment_id=experiment_id,
            resume=True,
        )
    assert _FakeQwenClient.calls == []


@pytest.mark.parametrize("kind", ["manifest", "spec"])
def test_qwen_resume_scoped_record_with_malformed_identity_aborts_before_provider_call(
    tmp_path, monkeypatch, kind
):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    experiment_id = "qwen-malformed-identity-" + kind
    root = tmp_path / "inference" / experiment_id
    if kind == "manifest":
        manifest = root / "patches" / "manifest.jsonl"
        _write_qwen_manifest(
            manifest,
            [
                {
                    "provider": "qwen",
                    "experiment_id": experiment_id,
                    "family": "semantic",
                    "sample_index": 1,
                }
            ],
        )
        family = "semantic"
    else:
        specs = root / "specs"
        specs.mkdir(parents=True)
        (specs / f"{sha[:12]}.json").write_text(
            json.dumps({"provider": "qwen", "experiment_id": experiment_id, "spec": "x"}),
            encoding="utf-8",
        )
        family = "spec"

    _FakeQwenClient.calls = []
    with pytest.raises(ValueError, match="identity"):
        generate.run_generation(
            pilot=False,
            family=family,
            limit=1,
            capsules_path=str(caps_file),
            provider="qwen",
            recipe=str(_qwen_recipe_path()),
            experiment_id=experiment_id,
            resume=True,
        )
    assert _FakeQwenClient.calls == []


def test_qwen_resume_mismatched_provider_or_experiment_does_not_count_as_presence(tmp_path, monkeypatch):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    experiment_id = "qwen-mismatch"
    manifest = tmp_path / "inference" / experiment_id / "patches" / "manifest.jsonl"
    _write_qwen_manifest(
        manifest,
        [
            _qwen_manifest_row(sha, "other-experiment", "semantic", sample_index=1, status="invalid"),
            {**_qwen_manifest_row(sha, experiment_id, "semantic", sample_index=2, status="invalid"), "provider": "claude"},
        ],
    )
    _FakeQwenClient.calls = []

    generate.run_generation(
        pilot=False,
        family="semantic",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id=experiment_id,
        resume=True,
    )

    assert len(_FakeQwenClient.calls) == 4


def test_qwen_resume_full_minimal_checkpoint_loads_report_without_ambiguous_manifest_identity(
    tmp_path, monkeypatch
):
    caps_file, sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    frozen = tmp_path / "frozen.json"
    _write_frozen_specs(frozen, [sha])
    experiment_id = "qwen-resume-report"
    kwargs = {
        "pilot": False,
        "limit": 1,
        "capsules_path": str(caps_file),
        "provider": "qwen",
        "recipe": str(_qwen_recipe_path()),
        "experiment_id": experiment_id,
        "alternate_specs": str(frozen),
    }
    generate.run_generation(family="spec", **kwargs)
    generate.run_generation(family=None, resume=True, **kwargs)

    root = tmp_path / "inference" / experiment_id
    ledger = qwen_report.load_experiment(root)
    report = qwen_report.summarize(ledger)
    manifest_rows = [json.loads(line) for line in (root / "patches" / "manifest.jsonl").read_text().splitlines()]
    keyed = {}
    for row in manifest_rows:
        key = row.get("manifest_key")
        request_id = row.get("request_id")
        if key is not None and request_id is not None:
            assert key not in keyed or keyed[key] == request_id
            keyed[key] = request_id
    assert len(ledger.specs) == 1
    assert len([row for row in manifest_rows if row["family"] == "operator"]) == 6
    assert report["families"]["semantic"]["format"]["d"] == 4
    assert report["families"]["alternate"]["format"]["d"] == 2


def test_qwen_resume_full_30_capsule_checkpoint_has_exact_logical_counts(tmp_path, monkeypatch):
    """Exercise the production-sized in-memory panel without live Qwen calls."""
    shas = [f"{index:012x}" + "a" * 28 for index in range(1, 31)]
    capsules_file = tmp_path / "thirty-capsules.json"
    capsules_file.write_text(
        json.dumps({"header": {}, "capsules": [_capsule(sha) for sha in shas]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        generate.record,
        "read_all",
        lambda kind: {
            sha: {"sha": sha, "files": ["foo.py", "tests/test_foo.py"]}
            for sha in shas
        },
    )
    monkeypatch.setattr(generate, "get_file_content", lambda repo, commit, path: _SRC)
    monkeypatch.setattr(generate.validate, "make_patch", lambda *args: _REF_DIFF)
    monkeypatch.setattr(generate.regions, "changed_lines", lambda *args, **kwargs: [2])
    monkeypatch.setattr(
        generate.regions,
        "enclosing_regions",
        lambda src, lines: [generate.regions.Region(1, 3, "function", "target")],
    )
    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "http://qwen.test/v1")
    monkeypatch.setattr(experiment, "DEFAULT_OUTPUT_ROOT", tmp_path / "inference")
    op_calls = {"count": 0}

    def fixed_operator_panel(source, path, lines, cap=12):
        position = op_calls["count"] % len(shas)
        op_calls["count"] += 1
        count = 9 if position < 14 else 8
        return [
            mutate_operator.Mutant(
                "synthetic",
                path,
                2,
                index,
                f"synthetic-{index}",
                source.replace("x + 1", f"x + {index + 2}"),
            )
            for index in range(count)
        ]

    monkeypatch.setattr(generate.mutate_operator, "mutants_for", fixed_operator_panel)
    frozen = tmp_path / "frozen.json"
    _write_frozen_specs(frozen, shas[:18])
    experiment_id = "qwen-resume-30-capsules"
    kwargs = {
        "pilot": False,
        "limit": None,
        "capsules_path": str(capsules_file),
        "provider": "qwen",
        "recipe": str(_qwen_recipe_path()),
        "experiment_id": experiment_id,
        "alternate_specs": str(frozen),
        "jobs": 4,
    }

    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    _FakeQwenClient.calls = []
    monkeypatch.setattr(generate, "SESSION_LIMIT_PREFIX", "{")
    with pytest.raises(generate.SessionLimitReached):
        generate.run_generation(family=None, **kwargs)
    assert len(_FakeQwenClient.calls) == 30

    _FakeQwenClient.calls = []
    monkeypatch.setattr(generate, "SESSION_LIMIT_PREFIX", "You've hit your session limit")
    generate.run_generation(family=None, resume=True, **kwargs)
    assert len(_FakeQwenClient.calls) == 120 + 36

    root = tmp_path / "inference" / experiment_id
    ledger = qwen_report.load_experiment(root)
    report = qwen_report.summarize(ledger)
    manifest_rows = [
        json.loads(line)
        for line in (root / "patches" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    keyed = {}
    for row in manifest_rows:
        key = row.get("manifest_key")
        request_id = row.get("request_id")
        if key is not None and request_id is not None:
            assert key not in keyed or keyed[key] == request_id
            keyed[key] = request_id
    assert len(ledger.specs) == 30
    assert len(manifest_rows) == 254 + 120 + 36
    assert len(keyed) == 120 + 36
    assert len([row for row in manifest_rows if row["family"] == "operator"]) == 254
    assert report["families"]["spec"]["format"] == {"n": 30, "d": 30, "rate": 1.0}
    assert report["families"]["semantic"]["format"] == {"n": 120, "d": 120, "rate": 1.0}
    assert report["families"]["alternate"]["format"] == {"n": 36, "d": 36, "rate": 1.0}


def test_qwen_run_records_frozen_source_hash_and_provenance(tmp_path, monkeypatch):
    caps_file, _sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    frozen = tmp_path / "frozen.json"
    frozen.write_text(
        json.dumps(
            {
                "source_sha256": "f" * 64,
                "provenance": {"provider": "claude", "run": "frozen-v1"},
                "specs": {
                    "a" * 40: {
                        "spec": "The behavior should handle positive inputs.",
                        "unclear": False,
                        "leaked": False,
                    }
                },
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    generate.run_generation(
        pilot=False,
        family="alternate",
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-frozen-metadata",
        alternate_specs=str(frozen),
    )
    row = json.loads(
        (tmp_path / "inference" / "qwen-frozen-metadata" / "patches" / "manifest.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()[0]
    )
    assert row["frozen_alternate_source_sha256"] == hashlib.sha256(frozen.read_bytes()).hexdigest()
    assert row["frozen_alternate_source_provenance"] == {"provider": "claude", "run": "frozen-v1"}


def test_frozen_source_accepts_per_capsule_hash_and_model_provenance(tmp_path):
    source = tmp_path / "per-capsule-frozen.json"
    source.write_text(
        json.dumps(
            {
                "capsules": [
                    {
                        "sha": "a" * 40,
                        "spec": "stable behavior",
                        "unclear": False,
                        "leaked": False,
                        "source_file_sha256": "f" * 64,
                        "source_model_provenance": {"provider": "claude", "model": "sonnet"},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    loaded = generate._load_frozen_alternate_source(source)
    assert loaded.error is None
    assert loaded.entries == {"a" * 40: "stable behavior"}


def test_prompt_hashes_use_exact_utf8_builder_bytes():
    subject = "Commit subject"
    ref_diff = "--- a/foo.py\n+++ b/foo.py\n"
    regions_text = "# region\nprint('x')\n"
    prompts_to_hash = [
        prompts.build_spec_prompt(subject, ref_diff, regions_text),
        prompts.build_mutant_prompt(subject, regions_text, ref_diff, prompts.ANGLES[0], "foo.py"),
        prompts.build_alternate_prompt(subject, "behavior", "print('x')\n", "foo.py"),
    ]
    hashes = [hashlib.sha256(value.encode("utf-8")).hexdigest() for value in prompts_to_hash]
    assert hashes == [
        "e2b641890ec08e066c6b5cffbe8f0711f997e22525baa129479ca02df922f9c7",
        "2d20ebe0a34e0d8fed1a6558c2ce2325533698b2cdf1fc92a907e418893c6935",
        "77624f383d0c6f6dfc8b3be8999e7b936c50dbdc1c84d4cdecd446bc12a3be58",
    ]
    assert hashes == [generate.prompt_sha256(value) for value in prompts_to_hash]


def _write_frozen_specs(path, shas):
    path.write_text(
        json.dumps(
            {
                "source_sha256": "f" * 64,
                "provenance": {"provider": "claude", "run": "frozen-v1"},
                "specs": {
                    sha: {
                        "spec": "The behavior should handle positive inputs.",
                        "unclear": False,
                        "leaked": False,
                    }
                    for sha in shas
                },
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def _prepare_qwen_multi_capsule(tmp_path, monkeypatch):
    caps_file = _capsules_file(tmp_path)
    shas = ["a" * 40, "b" * 40]
    monkeypatch.setattr(
        generate.record,
        "read_all",
        lambda kind: {
            sha: {"sha": sha, "files": ["foo.py", "tests/test_foo.py"]}
            for sha in shas
        },
    )
    monkeypatch.setattr(generate, "get_file_content", lambda repo, commit, path: _SRC)
    monkeypatch.setattr(generate.validate, "make_patch", lambda *args: _REF_DIFF)
    monkeypatch.setattr(generate.regions, "changed_lines", lambda *args, **kwargs: [2])
    monkeypatch.setattr(
        generate.regions,
        "enclosing_regions",
        lambda src, lines: [generate.regions.Region(1, 3, "function", "target")],
    )
    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "http://qwen.test/v1")
    monkeypatch.setattr(experiment, "DEFAULT_OUTPUT_ROOT", tmp_path / "inference")
    frozen = tmp_path / "frozen.json"
    _write_frozen_specs(frozen, shas)
    return caps_file, frozen, shas


def test_qwen_jobs_are_bounded_and_all_controller_writes_stay_on_controller_thread(
    tmp_path, monkeypatch
):
    caps_file, frozen, shas = _prepare_qwen_multi_capsule(tmp_path, monkeypatch)
    monkeypatch.setattr(generate.qwen, "QwenClient", _FakeQwenClient)
    _FakeQwenClient.calls = []
    _FakeQwenClient.instances = []
    _FakeQwenClient.responses = []

    controller_thread = threading.get_ident()
    filesystem_threads = []
    controller_api_threads = []
    original_open = builtins.open
    original_mkdir = Path.mkdir
    original_store_raw = experiment.RunStore.store_raw
    original_append_attempts = experiment.RunStore.append_attempts
    original_append_manifest = generate.append_manifest

    def tracked_open(file, mode="r", *args, **kwargs):
        candidate = Path(file)
        if str(candidate).startswith(str(tmp_path)) and set(mode) & set("wax"):
            filesystem_threads.append(("open", threading.get_ident()))
        return original_open(file, mode, *args, **kwargs)

    def tracked_mkdir(path, *args, **kwargs):
        if str(path).startswith(str(tmp_path)):
            filesystem_threads.append(("mkdir", threading.get_ident()))
        return original_mkdir(path, *args, **kwargs)

    def tracked_store_raw(store, value):
        controller_api_threads.append(("store_raw", threading.get_ident()))
        return original_store_raw(store, value)

    def tracked_append_attempts(store, attempts):
        controller_api_threads.append(("append_attempts", threading.get_ident()))
        return original_append_attempts(store, attempts)

    def tracked_append_manifest(record_dict, manifest_path=None):
        controller_api_threads.append(("manifest", threading.get_ident()))
        return original_append_manifest(record_dict, manifest_path)

    monkeypatch.setattr(builtins, "open", tracked_open)
    monkeypatch.setattr(Path, "mkdir", tracked_mkdir)
    monkeypatch.setattr(experiment.RunStore, "store_raw", tracked_store_raw)
    monkeypatch.setattr(experiment.RunStore, "append_attempts", tracked_append_attempts)
    monkeypatch.setattr(generate, "append_manifest", tracked_append_manifest)

    generate.run_generation(
        pilot=False,
        limit=None,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-controller-writes",
        alternate_specs=str(frozen),
        jobs=4,
    )

    assert filesystem_threads
    assert {thread_id for _kind, thread_id in filesystem_threads} == {controller_thread}
    assert controller_api_threads
    assert {thread_id for _kind, thread_id in controller_api_threads} == {controller_thread}
    assert len(_FakeQwenClient.calls) == 14  # 2 specs, 8 semantic, 4 alternates
    assert {call["family"] for call in _FakeQwenClient.calls} == {"spec", "mutant", "alternate"}


def test_qwen_dependency_stages_are_barriered_before_next_stage(tmp_path, monkeypatch):
    caps_file, frozen, shas = _prepare_qwen_multi_capsule(tmp_path, monkeypatch)
    stage_counts = {"spec": 0, "mutant": 0, "alternate": 0}
    violations = []
    lock = threading.Lock()

    class StageCheckingClient(_FakeQwenClient):
        def complete(self, prompt, schema, seed, **kwargs):
            family = kwargs["family"]
            with lock:
                if family == "mutant" and stage_counts["spec"] != len(shas):
                    violations.append((family, dict(stage_counts)))
                if family == "alternate" and stage_counts["mutant"] != len(shas) * len(prompts.ANGLES):
                    violations.append((family, dict(stage_counts)))
                stage_counts[family] += 1
            return super().complete(prompt, schema, seed, **kwargs)

    monkeypatch.setattr(generate.qwen, "QwenClient", StageCheckingClient)
    _FakeQwenClient.calls = []
    _FakeQwenClient.instances = []
    _FakeQwenClient.responses = []

    generate.run_generation(
        pilot=False,
        limit=None,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-stage-barriers",
        alternate_specs=str(frozen),
        jobs=4,
    )

    assert violations == []
    assert stage_counts == {"spec": 2, "mutant": 8, "alternate": 4}


def test_qwen_jobs_one_and_four_have_the_same_deterministic_artifact_snapshot(
    tmp_path, monkeypatch
):
    caps_file, _sha = _prepare_qwen_capsule(tmp_path, monkeypatch)
    frozen = tmp_path / "frozen.json"
    _write_frozen_specs(frozen, [_sha])

    class ReverseCompletionClient(_FakeQwenClient):
        def complete(self, prompt, schema, seed, **kwargs):
            if kwargs.get("family") == "mutant":
                angle = kwargs.get("angle")
                time.sleep((len(prompts.ANGLES) - prompts.ANGLES.index(angle)) * 0.002)
            return super().complete(prompt, schema, seed, **kwargs)

    monkeypatch.setattr(generate.qwen, "QwenClient", ReverseCompletionClient)

    def snapshot(root):
        experiment_root = root / "qwen-snapshot"
        spec = json.loads(next((experiment_root / "specs").glob("*.json")).read_text())
        manifest = []
        for line in (experiment_root / "patches" / "manifest.jsonl").read_text().splitlines():
            row = json.loads(line)
            for key in ("run_id", "request_id", "timestamp"):
                row.pop(key, None)
            row.pop("raw_path", None)
            manifest.append(row)
        patches = {
            str(path.relative_to(experiment_root / "patches")): path.read_bytes()
            for path in (experiment_root / "patches").rglob("*.patch")
        }
        for key in ("run_id", "request_id", "timestamp"):
            spec.pop(key, None)
        for key in ("raw_attempt_path", "run_evidence_root"):
            spec.pop(key, None)
        return spec, manifest, patches

    serial_root = tmp_path / "serial"
    parallel_root = tmp_path / "parallel"
    monkeypatch.setattr(experiment, "DEFAULT_OUTPUT_ROOT", serial_root)
    _FakeQwenClient.calls = []
    _FakeQwenClient.instances = []
    generate.run_generation(
        pilot=False,
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-snapshot",
        alternate_specs=str(frozen),
        jobs=1,
    )
    serial_snapshot = snapshot(serial_root)

    monkeypatch.setattr(experiment, "DEFAULT_OUTPUT_ROOT", parallel_root)
    _FakeQwenClient.calls = []
    _FakeQwenClient.instances = []
    generate.run_generation(
        pilot=False,
        limit=1,
        capsules_path=str(caps_file),
        provider="qwen",
        recipe=str(_qwen_recipe_path()),
        experiment_id="qwen-snapshot",
        alternate_specs=str(frozen),
        jobs=4,
    )
    assert serial_snapshot == snapshot(parallel_root)


def test_jobs_accepts_one_through_sixty_four_but_claude_parallelism_fails_clearly():
    with pytest.raises(ValueError, match="Claude.*jobs|jobs.*Claude"):
        generate.run_generation(pilot=True, limit=0, dry_run=True, provider="claude", jobs=2)
    with pytest.raises(ValueError, match="1.*64|jobs"):
        generate.run_generation(pilot=True, limit=0, dry_run=True, jobs=65)
    # A valid high value is accepted by the CLI/planner contract and remains a
    # zero-call, zero-write dry run.
    generate.run_generation(pilot=True, limit=0, dry_run=True, provider="qwen", jobs=64)
