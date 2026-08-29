"""Build the committed identity-only OpenCode census schedule artifact."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CAPSULES = PROJECT_ROOT / "docs" / "miner" / "2026-08-20-census-capsules.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "docs" / "miner" / "2026-08-26-opencode-go-census-schedule.json"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from miner.opencode_census_schedule import CensusSchedule, derive_schedule  # noqa: E402


def _canonical_json_bytes(value: object) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        + b"\n"
    )


def build_artifact(schedule: CensusSchedule) -> bytes:
    """Return canonical artifact bytes with the unsigned schedule self-hash."""

    return _canonical_json_bytes(schedule.to_mapping(include_schedule_hash=True))


def write_artifact(output_path: Path, content: bytes) -> None:
    """Write once, allowing an identical existing artifact to be re-used."""

    output_path = Path(output_path)
    if output_path.exists():
        if output_path.read_bytes() != content:
            raise ValueError(f"refusing to overwrite a different schedule artifact: {output_path}")
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(content)


def build_schedule_artifact(
    capsules_path: Path,
    claude_manifest_path: Path,
    output_path: Path,
) -> CensusSchedule:
    """Derive and persist one schedule from an explicit manifest path."""

    schedule = derive_schedule(Path(capsules_path), Path(claude_manifest_path))
    write_artifact(Path(output_path), build_artifact(schedule))
    return schedule


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the matched OpenCode census identity schedule")
    parser.add_argument("--capsules", type=Path, default=DEFAULT_CAPSULES)
    parser.add_argument("--claude-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    schedule = build_schedule_artifact(args.capsules, args.claude_manifest, args.output)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "counts": dict(schedule.counts),
                "schedule_sha256": schedule.schedule_sha256,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = ["build_artifact", "build_schedule_artifact", "main", "write_artifact"]
