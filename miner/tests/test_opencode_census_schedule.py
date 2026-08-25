from __future__ import annotations

import json
import hashlib
from pathlib import Path
import subprocess
import sys

import pytest

from miner.opencode_census_schedule import derive_schedule


REPO_ROOT = Path(__file__).resolve().parents[2]
CENSUS = REPO_ROOT / "docs" / "miner" / "2026-08-20-census-capsules.json"
CLAUDE_MANIFEST = Path(
    r"C:\Users\Srijan\Documents\BenchMe-main\miner\out\patches-2026-08-20-census-capsules\manifest.jsonl"
)


def test_schedule_is_identity_only_and_exact():
    schedule = derive_schedule(CENSUS, CLAUDE_MANIFEST)

    assert schedule.counts == {
        "spec": 322,
        "alternate": 264,
        "semantic": 1266,
        "total": 1852,
    }
    assert len(set(schedule.logical_keys)) == 1852
    encoded = schedule.to_json_bytes().decode()
    assert "patch_path" not in encoded
    assert "cost_usd" not in encoded


def test_schedule_serialization_is_canonical_and_binds_locked_sources():
    schedule = derive_schedule(CENSUS, CLAUDE_MANIFEST)
    payload = json.loads(schedule.to_json_bytes())

    assert payload["schema_version"] == 1
    assert payload["derivation_version"] == "opencode-go-census-schedule-v1"
    assert payload["capsule_source_sha256"] == "07125058d09b72c93f85d69611a7b6a8630cc81b64e6337f1248bf9d5e9a22e6"
    assert payload["claude_manifest_sha256"] == "c02b7ff201912d61bae32900af679fed5ac1a0b540cd505f1386b4c66b4430ed"
    assert schedule.to_json_bytes() == derive_schedule(CENSUS, CLAUDE_MANIFEST).to_json_bytes()


def test_schedule_rejects_a_manifest_with_the_wrong_hash(tmp_path: Path):
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_bytes(CLAUDE_MANIFEST.read_bytes() + b"\n")

    with pytest.raises(ValueError, match="manifest source hash"):
        derive_schedule(CENSUS, manifest)


def test_builder_artifact_records_the_unsigned_schedule_hash():
    from ops.opencode.build_census_schedule import build_artifact

    schedule = derive_schedule(CENSUS, CLAUDE_MANIFEST)
    artifact = json.loads(build_artifact(schedule))
    recorded_hash = artifact.pop("schedule_sha256")
    unsigned = json.dumps(artifact, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"

    assert recorded_hash == hashlib.sha256(unsigned).hexdigest()


def test_builder_script_runs_when_invoked_by_path(tmp_path: Path):
    output = tmp_path / "schedule.json"
    script = REPO_ROOT / "ops" / "opencode" / "build_census_schedule.py"
    completed = subprocess.run(
        [
            sys.executable,
            str(script),
            "--capsules",
            str(CENSUS),
            "--claude-manifest",
            str(CLAUDE_MANIFEST),
            "--output",
            str(output),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert output.is_file()
