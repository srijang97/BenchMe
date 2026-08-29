"""Tests for miner/recover.py using isolated tmp_path fixtures."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import recover
import generate


def test_recover_dry_run(tmp_path, monkeypatch):
    manifest_file = tmp_path / "manifest.jsonl"
    patches_dir = tmp_path / "patches"
    patches_dir.mkdir()

    rec1 = {
        "sha": "0061aabcfd6a521d9801282af88e5b2f146b2780",
        "family": "alternate",
        "provenance": "alternate",
        "validation_reason": "apparatus",
        "raw_text": '```json\n{"full_file": "print(1)\\n", "approach": "app", "confidence": "high"}\n```',
        "patch_path": None,
        "patch_sha256": None,
    }
    manifest_file.write_text(json.dumps(rec1) + "\n", encoding="utf-8")

    # Run dry run
    recover.run_recovery(manifest_path=manifest_file, patches_dir=patches_dir, apply=False)

    # Verify manifest was not modified
    lines = manifest_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    saved = json.loads(lines[0])
    assert saved["validation_reason"] == "apparatus"
    assert "recovered" not in saved
    # Verify patch directory is empty
    assert list(patches_dir.glob("**/*.patch")) == []


def test_recover_apply_creates_patch_and_updates_manifest(tmp_path, monkeypatch):
    manifest_file = tmp_path / "manifest.jsonl"
    patches_dir = tmp_path / "patches"
    patches_dir.mkdir()

    # Mock pilot capsule lookup & git file content
    sha = "0061aabcfd6a521d9801282af88e5b2f146b2780"
    sha12 = sha[:12]
    monkeypatch.setattr(generate, "load_pilot_capsules", lambda: [{"sha": sha, "parent": "p123", "source_files": ["foo.py"]}])
    monkeypatch.setattr(generate, "get_file_content", lambda repo, commit, path: "print(0)\n")

    rec = {
        "sha": sha,
        "family": "alternate",
        "provenance": "alternate",
        "validation_reason": "apparatus",
        "raw_text": '```json\n{"full_file": "print(1)\\n", "approach": "fix print", "confidence": "high"}\n```',
        "patch_path": None,
        "patch_sha256": None,
    }
    manifest_file.write_text(json.dumps(rec) + "\n", encoding="utf-8")

    recover.run_recovery(manifest_path=manifest_file, patches_dir=patches_dir, apply=True)

    lines = manifest_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    saved = json.loads(lines[0])
    assert saved["validation_reason"] is None
    assert saved["recovered"] is True
    assert saved["approach"] == "fix print"
    assert saved["confidence"] == "high"
    assert saved["patch_path"] == f"miner/out/patches/{sha12}/alternate-01.patch"
    assert saved["patch_sha256"] is not None

    patch_file = patches_dir / sha12 / "alternate-01.patch"
    assert patch_file.exists()
    assert "print(1)" in patch_file.read_text(encoding="utf-8")


def test_recover_session_limit_remains_apparatus(tmp_path):
    manifest_file = tmp_path / "manifest.jsonl"
    patches_dir = tmp_path / "patches"
    patches_dir.mkdir()

    rec = {
        "sha": "1234567890abcdef1234567890abcdef12345678",
        "family": "semantic",
        "provenance": "semantic:wrong_operator",
        "validation_reason": "apparatus",
        "raw_text": "You've hit your session limit · resets 3:10am (Europe/Dublin)",
        "patch_path": None,
    }
    manifest_file.write_text(json.dumps(rec) + "\n", encoding="utf-8")

    recover.run_recovery(manifest_path=manifest_file, patches_dir=patches_dir, apply=True)

    saved = json.loads(manifest_file.read_text(encoding="utf-8").strip())
    assert saved["validation_reason"] == "apparatus"
    assert "recovered" not in saved
