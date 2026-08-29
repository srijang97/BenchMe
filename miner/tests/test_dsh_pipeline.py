from __future__ import annotations

from dataclasses import asdict, fields
import difflib
import hashlib
import json
from pathlib import Path

import pytest

from miner.regions import Region, render_region
from miner.dsh_pipeline import (
    AlternateRequest,
    DshTreatmentPlan,
    SemanticRequest,
    SemanticValidationError,
    check_semantic_drift,
    finalize_semantic,
    stage_alternate_workspace,
    stage_semantic_workspace,
    validate_semantic_claim,
)


SHA256 = "a" * 64
CAPSULE = "b" * 40
PARENT = "c" * 40


def _git_reference_diff(old, new, path="pkg/module.py"):
    body = "".join(difflib.unified_diff(
        old.splitlines(keepends=True),
        new.splitlines(keepends=True),
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
    ))
    return f"diff --git a/{path} b/{path}\nindex 1111111..2222222 100644\n{body}"


def _alternate_request(source_paths=None):
    source_paths = source_paths or {
        ".git/config": b"[core]\n",
        ".env": b"TOKEN=secret\n",
        "credentials.json": b"{}\n",
        "tests/test_hidden.py": b"assert False\n",
        "pkg/module.py": b"def value():\n    return 1\n",
    }
    spec = "return the required value"
    return AlternateRequest(
        capsule_sha=CAPSULE,
        parent_sha=PARENT,
        subject="fix value",
        spec_text=spec,
        spec_sha256=hashlib.sha256(spec.encode()).hexdigest(),
        spec_provenance="frozen-spec:case-1",
        source_paths=source_paths,
        allowed_write_paths=("pkg/module.py",),
    )


def _semantic_request(source, regions, reference_source_diff=None):
    path = "pkg/module.py"
    rendered = render_region(source, regions)
    if reference_source_diff is None:
        reference_source_diff = _git_reference_diff(source, source.replace("left = x", "left = x + 2"))
    return SemanticRequest(
        capsule_sha=CAPSULE,
        parent_sha=PARENT,
        subject="make a plausible wrong mutation",
        angle="boundary",
        reference_source_diff=reference_source_diff,
        region_maps={path: tuple(regions)},
        virtual_files={path: rendered},
        virtual_file_hashes={path: hashlib.sha256(rendered.encode()).hexdigest()},
    )


def test_typed_requests_exclude_hidden_context_fields_and_plan_is_complete():
    alternate_names = {field.name for field in fields(AlternateRequest)}
    semantic_names = {field.name for field in fields(SemanticRequest)}
    assert not alternate_names.intersection({"reference_diff", "test_patch", "oracle"})
    assert not semantic_names.intersection(
        {"spec_text", "spec", "repository", "repo", "test_patch", "oracle", "alternate_spec"}
    )

    with pytest.raises(TypeError):
        AlternateRequest(**{**asdict(_alternate_request()), "reference_diff": "secret"})
    with pytest.raises(TypeError):
        SemanticRequest(**{**asdict(_semantic_request("x = 1\n", [Region(1, 1)])), "test_patch": "secret"})

    plan = DshTreatmentPlan(
        family="semantic",
        immutable_key="exp:case:semantic:1",
        prompt_sha256=SHA256,
        profile_sha256=SHA256,
        plugin_sha256=SHA256,
        image_digest="sha256:" + SHA256,
        source_tree_sha256=SHA256,
        allowed_evidence_paths=("raw/session.jsonl", "terminal.json", "audit.json"),
        allowed_write_paths=("pkg/module.py",),
        required_terminal_artifacts=("raw/session.jsonl", "terminal.json", "audit.json"),
    )
    canonical = plan.canonical()
    assert canonical["family"] == "semantic"
    assert canonical["max_model_steps"] == 16
    assert canonical["max_response_tokens"] == 8192
    assert canonical["wall_timeout_seconds"] == 900
    assert set(plan.required_terminal_artifacts) == {"raw/session.jsonl", "terminal.json", "audit.json"}
    assert plan.plan_sha256() == plan.plan_sha256()


@pytest.mark.parametrize(
    "unsafe_path",
    [
        "C:/escape.py",
        r"C:\\escape.py",
        "//server/share/escape.py",
        r"\\server\\share\\escape.py",
        "/root/escape.py",
        r"\root\escape.py",
        "../escape.py",
        "pkg/../../escape.py",
    ],
)
def test_typed_requests_reject_host_specific_and_parent_escape_paths(unsafe_path):
    with pytest.raises(ValueError):
        _alternate_request({"pkg/module.py": b"value = 1\n", unsafe_path: b"value = 2\n"})


def test_staging_rejects_a_destination_symlink_instead_of_writing_outside(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    destination = tmp_path / "destination-link"
    try:
        destination.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    with pytest.raises(ValueError, match="destination"):
        stage_alternate_workspace(_alternate_request({"pkg/module.py": b"value = 1\n"}), destination)


def test_treatment_plan_requires_safe_terminal_artifacts_within_evidence_allowlist():
    common = dict(
        family="semantic",
        immutable_key="exp:case:semantic:artifact",
        prompt_sha256=SHA256,
        profile_sha256=SHA256,
        plugin_sha256=SHA256,
        image_digest="sha256:" + SHA256,
        source_tree_sha256=SHA256,
        allowed_write_paths=("pkg/module.py",),
    )
    with pytest.raises(ValueError, match="required_terminal_artifacts"):
        DshTreatmentPlan(
            **common,
            allowed_evidence_paths=("terminal.json",),
            required_terminal_artifacts=("raw/session.jsonl",),
        )
    with pytest.raises(ValueError, match="repository-relative"):
        DshTreatmentPlan(
            **common,
            allowed_evidence_paths=("terminal.json", "C:/escape.json"),
            required_terminal_artifacts=("terminal.json",),
        )


def test_alternate_staging_is_source_only_and_returns_preimage_snapshot(tmp_path):
    destination = tmp_path / "alternate"
    snapshot = stage_alternate_workspace(_alternate_request(), destination)

    assert snapshot.file_bytes == {"pkg/module.py": b"def value():\n    return 1\n"}
    assert (destination / "pkg/module.py").read_bytes() == snapshot.file_bytes["pkg/module.py"]
    assert not (destination / ".git").exists()
    assert not (destination / ".env").exists()
    assert not (destination / "credentials.json").exists()
    assert not (destination / "tests").exists()
    assert all(not part.startswith(".") for path in snapshot.manifest for part in Path(path).parts)


def test_semantic_virtual_files_round_trip_with_deterministic_hashes(tmp_path):
    source = "def value(x):\n    left = x\n    right = 2\n    return left + right\n"
    request = _semantic_request(source, [Region(1, 2, "function", "value")])
    virtual = stage_semantic_workspace(request, tmp_path / "semantic")

    assert virtual.files == request.virtual_files
    assert virtual.file_hashes == request.virtual_file_hashes
    assert (tmp_path / "semantic" / "pkg" / "module.py").read_text() == request.virtual_files["pkg/module.py"]


def test_finalize_semantic_maps_disjoint_regions_and_records_claim(tmp_path):
    path = "pkg/module.py"
    source = "def value(x):\n    left = x\n    untouched = 2\n    return left + untouched\n"
    regions = [
        Region(2, 2, "function", "value"),
        Region(4, 4, "function", "value"),
    ]
    request = _semantic_request(source, regions)
    staged = stage_semantic_workspace(request, tmp_path / "semantic")
    edited = staged.files[path].replace("left = x", "left = x + 1").replace(
        "return left + untouched", "return left - untouched"
    )
    result = finalize_semantic(
        request,
        {path: source},
        {path: edited},
        claim={
            "why_wrong": "the sign is reversed for positive inputs",
            "distinguishing_input": "value(3) returns 2 instead of 6",
            "confidence": "medium",
        },
    )

    assert result.files[path] == (
        "def value(x):\n    left = x + 1\n    untouched = 2\n    return left - untouched\n"
    )
    assert result.changed_paths == (path,)
    assert result.patch_sha256 == hashlib.sha256(result.patch.encode()).hexdigest()
    assert result.claim["confidence"] == "medium"


def test_finalize_semantic_rejects_reference_equivalent_git_diff_without_reference_sources(tmp_path):
    path = "pkg/module.py"
    source = "def value(x):\n    left = x\n    return left\n"
    reference = "def value(x):\n    left = x + 1\n    return left\n"
    regions = [Region(1, 3, "function", "value")]
    request = _semantic_request(source, regions, _git_reference_diff(source, reference, path))
    edited = {path: render_region(reference, regions)}
    with pytest.raises(SemanticValidationError, match="reference_equivalent"):
        finalize_semantic(
            request,
            {path: source},
            edited,
            claim={
                "why_wrong": "changes the boundary",
                "distinguishing_input": "value(3)",
                "confidence": "medium",
            },
        )


def test_finalize_semantic_rejects_malformed_reference_diff_closed(tmp_path):
    path = "pkg/module.py"
    source = "def value(x):\n    left = x\n    return left\n"
    regions = [Region(1, 3, "function", "value")]
    request = _semantic_request(source, regions, "diff --git a/pkg/module.py b/pkg/module.py\n@@ malformed")
    edited = {path: render_region("def value(x):\n    left = x + 1\n    return left\n", regions)}
    with pytest.raises(SemanticValidationError, match="reference_invalid"):
        finalize_semantic(
            request,
            {path: source},
            edited,
            claim={
                "why_wrong": "changes the boundary",
                "distinguishing_input": "value(3)",
                "confidence": "medium",
            },
        )


def _multi_hunk_source_and_reference():
    source = "".join(f"line_{index} = {index}\n" for index in range(1, 13))
    reference = source.replace("line_2 = 2", "line_2 = 20").replace("line_11 = 11", "line_11 = 110")
    return source, reference


def _reference_claim():
    return {
        "why_wrong": "changes a branch boundary",
        "distinguishing_input": "value(2) selects the changed branch",
        "confidence": "medium",
    }


def test_finalize_semantic_rejects_inconsistent_new_start_across_reference_hunks():
    path = "pkg/module.py"
    source, reference = _multi_hunk_source_and_reference()
    reference_diff = _git_reference_diff(source, reference, path)
    hunk_headers = [line for line in reference_diff.splitlines() if line.startswith("@@")]
    assert len(hunk_headers) == 2
    malformed = reference_diff.replace("@@ -8,5 +8,5 @@", "@@ -8,5 +7,5 @@")
    request = _semantic_request(source, [Region(1, 12, "module", "module")], malformed)
    candidate = source.replace("line_2 = 2", "line_2 = 21").replace("line_11 = 11", "line_11 = 111")

    with pytest.raises(SemanticValidationError, match="reference_invalid"):
        finalize_semantic(
            request,
            {path: source},
            {path: render_region(candidate, request.region_maps[path])},
            claim=_reference_claim(),
        )


@pytest.mark.parametrize(
    ("new_start", "new_count", "new_lines"),
    [
        (999, 2, ("line_2 = 20", "line_2_extra = 200")),
        (15, 5, ("line_2 = 20", "line_2_extra_1 = 201", "line_2_extra_2 = 202", "line_2_extra_3 = 203", "line_2_extra_4 = 204")),
    ],
)
def test_finalize_semantic_rejects_impossible_new_side_coordinates_and_counts(
    new_start, new_count, new_lines
):
    path = "pkg/module.py"
    source, _reference = _multi_hunk_source_and_reference()
    body = "\n".join(["-line_2 = 2", *[f"+{line}" for line in new_lines]])
    reference_diff = (
        "diff --git a/pkg/module.py b/pkg/module.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/pkg/module.py\n"
        "+++ b/pkg/module.py\n"
        f"@@ -2,1 +{new_start},{new_count} @@\n{body}\n"
    )
    request = _semantic_request(source, [Region(1, 12, "module", "module")], reference_diff)
    candidate = source.replace("line_2 = 2", "line_2 = 21")

    with pytest.raises(SemanticValidationError, match="reference_invalid"):
        finalize_semantic(
            request,
            {path: source},
            {path: render_region(candidate, request.region_maps[path])},
            claim=_reference_claim(),
        )


def test_finalize_semantic_canonicalizes_a_valid_multi_hunk_git_reference_diff():
    path = "pkg/module.py"
    source, reference = _multi_hunk_source_and_reference()
    reference_diff = _git_reference_diff(source, reference, path)
    assert sum(line.startswith("@@") for line in reference_diff.splitlines()) == 2
    request = _semantic_request(source, [Region(1, 12, "module", "module")], reference_diff)

    with pytest.raises(SemanticValidationError, match="reference_equivalent"):
        finalize_semantic(
            request,
            {path: source},
            {path: render_region(reference, request.region_maps[path])},
            claim=_reference_claim(),
        )


def test_finalize_semantic_preserves_zero_count_insert_and_delete_git_hunks():
    path = "pkg/module.py"
    source = "".join(f"line_{index} = {index}\n" for index in range(1, 8))
    reference = "line_0 = 0\n" + source.replace("line_5 = 5\n", "")
    reference_diff = (
        "diff --git a/pkg/module.py b/pkg/module.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/pkg/module.py\n"
        "+++ b/pkg/module.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+line_0 = 0\n"
        "@@ -5 +5,0 @@\n"
        "-line_5 = 5\n"
    )
    request = _semantic_request(source, [Region(1, 7, "module", "module")], reference_diff)

    with pytest.raises(SemanticValidationError, match="reference_equivalent"):
        finalize_semantic(
            request,
            {path: source},
            {path: render_region(reference, request.region_maps[path])},
            claim=_reference_claim(),
        )


def test_drift_guard_rejects_changes_outside_the_frozen_regions():
    source = "header = 1\ndef value(x):\n    return x\nfooter = 2\n"
    changed_outside = "header = 9\ndef value(x):\n    return x\nfooter = 2\n"
    assert check_semantic_drift(source, changed_outside, (Region(2, 3, "function", "value"),)) is False


@pytest.mark.parametrize(
    ("name", "edited", "claim", "reference_sources", "expected"),
    [
        ("syntax", "def value(x):\n    left = (\n    return left\n", None, None, "syntax"),
        ("no_change", None, None, None, "no_change"),
        ("reference_equivalent", "def value(x):\n    left = x + 1\n    return left\n", None, {"pkg/module.py": "def value(x):\n    left = x + 1\n    return left\n"}, "reference_equivalent"),
        ("extra_file", None, None, None, "forbidden_path"),
        ("forbidden_path", None, None, None, "forbidden_path"),
        ("malformed_claim", None, {"why_wrong": "", "distinguishing_input": "x", "confidence": "medium"}, None, "malformed_claim"),
    ],
)
def test_finalize_semantic_fails_closed_for_invalid_results(
    name, edited, claim, reference_sources, expected, tmp_path
):
    path = "pkg/module.py"
    source = "def value(x):\n    left = x\n    return left\n"
    regions = [Region(2, 2, "function", "value")]
    request = _semantic_request(source, regions)
    staged = stage_semantic_workspace(request, tmp_path / name)
    if name == "no_change":
        edited_files = dict(staged.files)
    elif name == "extra_file":
        edited_files = {**staged.files, "pkg/extra.py": "x = 1\n"}
    elif name == "forbidden_path":
        edited_files = {**staged.files, "tests/test_x.py": "assert False\n"}
    elif name == "reference_equivalent":
        reference = reference_sources[path]
        edited_files = {path: render_region(reference, regions)}
    else:
        edited_files = {path: edited or staged.files[path]}
    with pytest.raises(SemanticValidationError, match=expected):
        finalize_semantic(
            request,
            {path: source},
            edited_files,
            claim=claim or {
                "why_wrong": "changes the boundary",
                "distinguishing_input": "value(3)",
                "confidence": "high",
            },
            reference_sources=reference_sources,
        )


def test_semantic_claim_requires_nonempty_distinguishing_input_and_frozen_confidence():
    with pytest.raises(SemanticValidationError):
        validate_semantic_claim({"why_wrong": "wrong", "distinguishing_input": "", "confidence": "high"})
    for placeholder in ("n/a", "na", "unknown", "none", "same"):
        with pytest.raises(SemanticValidationError):
            validate_semantic_claim({"why_wrong": placeholder, "distinguishing_input": "value(0)", "confidence": "high"})
        with pytest.raises(SemanticValidationError):
            validate_semantic_claim({"why_wrong": "wrong", "distinguishing_input": placeholder, "confidence": "high"})
    with pytest.raises(SemanticValidationError):
        validate_semantic_claim({"why_wrong": "wrong", "distinguishing_input": "x", "confidence": "certain"})
    assert validate_semantic_claim(
        {"why_wrong": "wrong", "distinguishing_input": "value(0)", "confidence": "low"}
    )["confidence"] == "low"
