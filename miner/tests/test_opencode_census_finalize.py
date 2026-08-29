import hashlib
from pathlib import Path

import pytest


def _current(capsule: str, family: str, sample: int, *, angle: str | None = None):
    return {
        "capsule_sha": capsule,
        "family": family,
        "sample_index": sample,
        "bindings": {"angle": angle} if angle is not None else {},
    }


def _claude(capsule: str, family: str, patch_path: str | None, *, angle: str | None = None):
    return {
        "sha": capsule,
        "family": family,
        "angle": angle,
        "patch_path": patch_path,
    }


def _validation(
    capsule: str,
    family: str,
    sample: int,
    verdict: str,
    *,
    angle: str | None = None,
    patch_sha256: str = "a" * 64,
):
    return {
        "sha": capsule,
        "family": family,
        "angle": angle,
        "provenance": f"opencode-go:{family}:{sample}",
        "patch_path": f"validation/{family}/{capsule}/{sample}.patch",
        "patch_sha256": patch_sha256,
        "verdict": verdict,
    }


def test_build_exact_comparison_requires_the_same_schedule_and_keeps_prior_arm_disjoint():
    from miner.opencode_census_finalize import build_exact_comparison

    capsule = "a" * 40
    current = [
        _current(capsule, "alternate", 1),
        _current(capsule, "semantic", 1, angle="edge"),
    ]
    claude_manifest = [
        _claude(capsule, "alternate", "claude/alternate-01.patch"),
        _claude(capsule, "semantic", None, angle="edge"),
    ]
    current_validation = [_validation(capsule, "alternate", 1, "survived")]
    claude_validation = [
        {
            "patch_path": "claude/alternate-01.patch",
            "verdict": "killed",
        }
    ]

    result = build_exact_comparison(
        current_rows=current,
        current_validation_rows=current_validation,
        claude_manifest_rows=claude_manifest,
        claude_validation_rows=claude_validation,
        prior_arm_record_rows=[_current("b" * 40, "alternate", 1)],
        prior_arm_candidate_rows=[{"capsule_sha": "b" * 40}],
        prior_arm_validation_rows=[{"provenance": "opencode-go:alternate:1", "verdict": "survived"}],
    )

    assert result["schedule"] == {
        "current": 2,
        "claude": 2,
        "shared": 2,
        "current_only": 0,
        "claude_only": 0,
        "by_family": {"alternate": 1, "semantic": 1},
    }
    assert result["matched_validation"]["shared"] == 1
    assert result["matched_validation"]["cross_tab"] == {"survived|killed": 1}
    assert result["claude_generation"]["not_generated"] == 1
    assert result["opencode_30_prior_arm"]["capsule_overlap_with_census"] == 0

    with pytest.raises(ValueError, match="schedule"):
        build_exact_comparison(
            current_rows=current[:1],
            current_validation_rows=current_validation,
            claude_manifest_rows=claude_manifest,
            claude_validation_rows=claude_validation,
            prior_arm_record_rows=[],
            prior_arm_candidate_rows=[],
            prior_arm_validation_rows=[],
        )

    with pytest.raises(ValueError, match="overlap"):
        build_exact_comparison(
            current_rows=current,
            current_validation_rows=current_validation,
            claude_manifest_rows=claude_manifest,
            claude_validation_rows=claude_validation,
            prior_arm_record_rows=[],
            prior_arm_candidate_rows=[{"capsule_sha": capsule}],
            prior_arm_validation_rows=[],
        )


def test_build_unlabeled_survivor_inventory_is_deterministic_and_mechanical_only():
    from miner.opencode_census_finalize import build_unlabeled_survivor_inventory

    capsule = "a" * 40
    candidate = {
        "capsule_sha": capsule,
        "family": "semantic",
        "sample_index": 1,
        "candidate_patch": f"candidates/semantic/{capsule}/1/candidate.patch",
        "candidate_patch_sha256": "a" * 64,
        "candidate_base": "gold",
        "candidate_base_revision": "b" * 40,
        "plan_sha256": "c" * 64,
    }
    terminal = _current(capsule, "semantic", 1, angle="edge")
    validation = _validation(capsule, "semantic", 1, "survived", angle="edge")

    inventory = build_unlabeled_survivor_inventory(
        candidate_rows=[candidate],
        terminal_rows=[terminal],
        validation_rows=[validation],
        validation_ledger_sha256=["d" * 64, "e" * 64],
    )

    assert inventory == [
        {
            "angle": "edge",
            "candidate_base": "gold",
            "candidate_base_revision": "b" * 40,
            "capsule_sha": capsule,
            "family": "semantic",
            "logical_key": f"opencode-go-census-v1:{capsule}:semantic:1",
            "patch_path": f"candidates/semantic/{capsule}/1/candidate.patch",
            "patch_sha256": "a" * 64,
            "plan_sha256": "c" * 64,
            "sample_index": 1,
            "validation_ledger_sha256": ["d" * 64, "e" * 64],
            "validator_status": "survived",
        }
    ]
    encoded = repr(inventory).casefold()
    for forbidden in ("correctness", "meaningfulness", "adjudication", "quality_pass"):
        assert forbidden not in encoded

    assert hashlib.sha256((repr(inventory) + "\n").encode()).hexdigest()


def test_survivor_inventory_rejects_validation_patch_hash_mismatch():
    from miner.opencode_census_finalize import build_unlabeled_survivor_inventory

    capsule = "a" * 40
    candidate = {
        "capsule_sha": capsule,
        "family": "semantic",
        "sample_index": 1,
        "candidate_patch": "candidate.patch",
        "candidate_patch_sha256": "a" * 64,
        "candidate_base": "gold",
        "candidate_base_revision": capsule,
        "plan_sha256": "c" * 64,
    }
    with pytest.raises(ValueError, match="patch hash"):
        build_unlabeled_survivor_inventory(
            candidate_rows=[candidate],
            terminal_rows=[_current(capsule, "semantic", 1, angle="edge")],
            validation_rows=[
                _validation(
                    capsule,
                    "semantic",
                    1,
                    "survived",
                    angle="edge",
                    patch_sha256="b" * 64,
                )
            ],
            validation_ledger_sha256=["d" * 64],
        )


def test_validation_candidate_integrity_requires_manifest_hash_base_and_revision():
    from miner.opencode_census_finalize import validate_validation_candidate_integrity

    capsule = "a" * 40
    candidate = {
        "capsule_sha": capsule,
        "family": "alternate",
        "sample_index": 1,
        "candidate_patch_sha256": "a" * 64,
        "candidate_base": "parent",
        "candidate_base_revision": "b" * 40,
    }
    manifest = {
        "sha": capsule,
        "family": "alternate",
        "angle": None,
        "provenance": "opencode-go:alternate:1",
        "patch_path": "validation/1.patch",
        "patch_sha256": "a" * 64,
        "candidate_base": "parent",
        "candidate_base_revision": "b" * 40,
    }
    validation = _validation(capsule, "alternate", 1, "killed")
    validation["patch_path"] = "validation/1.patch"

    validate_validation_candidate_integrity(
        candidate_rows=[candidate],
        manifest_rows=[manifest],
        validation_rows=[validation],
    )

    validation["patch_sha256"] = "c" * 64
    with pytest.raises(ValueError, match="hash"):
        validate_validation_candidate_integrity(
            candidate_rows=[candidate],
            manifest_rows=[manifest],
            validation_rows=[validation],
        )


def test_full_model_output_summary_uses_accepted_attempts_not_only_live_launches():
    from miner.opencode_census_finalize import build_full_model_output_summary

    capsule = "a" * 40
    scheduled = [
        _current(capsule, "spec", 1),
        _current(capsule, "alternate", 1),
        _current(capsule, "alternate", 2),
        _current(capsule, "semantic", 1, angle="edge"),
    ]
    attempts = scheduled[:2] + scheduled[3:]
    candidates = [
        {"capsule_sha": capsule, "family": "alternate", "sample_index": 1},
        {"capsule_sha": capsule, "family": "semantic", "sample_index": 1},
    ]
    validation = [
        _validation(capsule, "alternate", 1, "survived"),
        _validation(capsule, "semantic", 1, "error", angle="edge"),
    ]

    result = build_full_model_output_summary(
        scheduled_rows=scheduled,
        accepted_attempt_rows=attempts,
        candidate_rows=candidates,
        validation_rows=validation,
        live_launch_attempts=1,
    )

    assert result["model_output"]["observed"] == {
        "spec": 1,
        "alternate": 1,
        "semantic": 1,
        "total": 3,
    }
    assert result["applicability"] == {
        "denominator": {"alternate": 1, "semantic": 1, "total": 2},
        "applicable": {"alternate": 1, "semantic": 0, "total": 1},
        "not_applicable": {"alternate": 0, "semantic": 1, "total": 1},
        "missing_model_output": {"alternate": 1, "semantic": 0, "total": 1},
    }
    assert result["live_launch_provenance"] == {"launch_attempts": 1}


def test_credential_scan_gate_rejects_hits_and_pins_coverage_hash(tmp_path: Path):
    from miner.opencode_census_finalize import validate_credential_scan

    artifact = tmp_path / "artifact.jsonl"
    artifact.write_text("{}\n", encoding="utf-8")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    scan = {
        "credential_values_loaded": 1,
        "exact_value_hits": 0,
        "files_scanned": 1,
        "bytes_scanned": artifact.stat().st_size,
        "scanned_artifacts": [
            {"path": "artifact.jsonl", "size": artifact.stat().st_size, "sha256": digest}
        ],
    }
    assert validate_credential_scan(scan, required_artifacts=scan["scanned_artifacts"]) == scan

    bad = dict(scan, exact_value_hits=1)
    with pytest.raises(ValueError, match="credential"):
        validate_credential_scan(bad, required_artifacts=scan["scanned_artifacts"])


def test_frozen_input_gate_rejects_hash_or_cardinality_drift(tmp_path: Path):
    from ops.opencode.finalize_census_r10 import _verify_frozen_input

    path = tmp_path / "rows.jsonl"
    path.write_text("{}\n{}\n", encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    result = _verify_frozen_input(
        path,
        evidence_class="fixture",
        expected_sha256=digest,
        expected_size=path.stat().st_size,
        expected_rows=2,
    )
    assert result["rows"] == 2

    with pytest.raises(SystemExit, match="hash drift"):
        _verify_frozen_input(
            path,
            evidence_class="fixture",
            expected_sha256="0" * 64,
            expected_size=path.stat().st_size,
            expected_rows=2,
        )
