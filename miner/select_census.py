"""Census selection of all validated capsules not in pilot or held-out sets.

Pre-registered by docs/miner/2026-08-20-census-capsules.json.
Selects EVERY validated capsule with non-empty f2p minus the 30-capsule pilot
and 50-capsule held-out set. No sampling, no bands, no stratification.

The written file is the pre-registration of WHICH capsules the census covers,
so it refuses to overwrite an existing selection unless --force is given.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Sequence, Set, Union

try:
    from miner import record
except ImportError:  # direct-script execution: python miner/select_census.py
    import record

import predictors


ROOT = Path(__file__).resolve().parent
PILOT_CAPSULES = (
    ROOT.parent / "docs" / "miner" / "2026-08-15-pilot-capsules.json"
)
HOLDOUT_CAPSULES = (
    ROOT.parent / "docs" / "miner" / "2026-08-19-holdout-capsules.json"
)
OUT_CAPSULES = (
    ROOT.parent / "docs" / "miner" / "2026-08-20-census-capsules.json"
)

EXPECTED_POOL = {
    "validated_count": 402,
    "pilot_count": 30,
    "holdout_count": 50,
    "pool_size": 322,
}


def _pool_contract(
    validated_count: int,
    pilot_count: int,
    holdout_count: int,
    pool_size: int,
    expected_pool: Dict[str, int],
) -> None:
    """Fail loudly if the measured pool numbers have moved."""
    got = {
        "validated_count": validated_count,
        "pilot_count": pilot_count,
        "holdout_count": holdout_count,
        "pool_size": pool_size,
    }
    if got != expected_pool:
        raise SystemExit(
            "Census pool has moved from expected counts "
            f"(expected {expected_pool}, got {got}); re-check the corpus before "
            "selecting. Refusing to proceed."
        )


def _sources_for(record_dict: Dict[str, Any]) -> List[str]:
    """Touched source files, mirroring the pilot/holdout capsule shape."""
    return list(record_dict.get("source_files", record_dict.get("files", [])))


def _capsule_entry(rec: Dict[str, Any]) -> Dict[str, Any]:
    """Carry the fields patchrun/generate need, mirroring the holdout shape.

    The predictor rule was RETRACTED on 2026-08-19 (Fisher p = 1.0000). The band
    field is carried for reporting continuity ONLY; must not be used to sort,
    filter or label anything.
    """
    return {
        "sha": rec["sha"],
        "parent": rec.get("parent"),
        "quarter": rec.get("quarter"),
        "f2p": rec.get("f2p", []),
        "source_files": _sources_for(rec),
        "band": predictors.band_for(rec),
        "source_lines_added": rec.get("source_lines_added"),
        "test_lines_added": rec.get("test_lines_added"),
        "n_oracle_tests": len(rec.get("f2p", [])),
        "n_files": rec.get("n_files"),
        "p2p_count": rec.get("p2p_count"),
    }


def select_census(
    records_input: Union[str, Path, Dict[str, Any], Sequence[Dict[str, Any]], None] = None,
    pilot_input: Union[str, Path, Sequence[str], Set[str], None] = None,
    holdout_input: Union[str, Path, Sequence[str], Set[str], None] = None,
    expected_pool: Union[Dict[str, int], None] = None,
) -> Dict[str, Any]:
    """Select all validated capsules not in pilot or held-out sets."""

    if records_input is None:
        records_input = record.VALIDATED
    if isinstance(records_input, (str, Path)):
        records = list(record.read_all(records_input).values())
    elif isinstance(records_input, dict):
        records = list(records_input.values())
    else:
        records = list(records_input)

    if pilot_input is None:
        pilot_input = PILOT_CAPSULES
    if isinstance(pilot_input, (str, Path)):
        with open(pilot_input, encoding="utf-8") as fh:
            pilot_shas = {c["sha"] for c in json.load(fh)["capsules"]}
    elif isinstance(pilot_input, set):
        pilot_shas = pilot_input
    else:
        pilot_shas = set(pilot_input)

    if holdout_input is None:
        holdout_input = HOLDOUT_CAPSULES
    if isinstance(holdout_input, (str, Path)):
        with open(holdout_input, encoding="utf-8") as fh:
            holdout_shas = {c["sha"] for c in json.load(fh)["capsules"]}
    elif isinstance(holdout_input, set):
        holdout_shas = holdout_input
    else:
        holdout_shas = set(holdout_input)

    last_by_sha = {}
    for r in records:
        if isinstance(r, dict) and "sha" in r:
            last_by_sha[r["sha"]] = r

    validated = [
        r for r in last_by_sha.values()
        if r.get("status") == "validated" and r.get("f2p")
    ]

    pool = [
        r for r in validated
        if r["sha"] not in pilot_shas and r["sha"] not in holdout_shas
    ]

    if expected_pool is None:
        expected_pool = EXPECTED_POOL

    _pool_contract(
        validated_count=len(validated),
        pilot_count=len(pilot_shas),
        holdout_count=len(holdout_shas),
        pool_size=len(pool),
        expected_pool=expected_pool,
    )

    pool.sort(key=lambda r: r["sha"])
    capsules = [_capsule_entry(r) for r in pool]

    by_quarter = {}
    for c in capsules:
        q = str(c.get("quarter") or "unknown")
        by_quarter[q] = by_quarter.get(q, 0) + 1

    header = {
        "selection_rule": (
            "Census of all validated capsules not in pilot or held-out sets; "
            "no sampling, no bands, no stratification"
        ),
        "script": "miner/select_census.py",
        "retraction_note": (
            "The predictor rule was RETRACTED on 2026-08-19 (Fisher p = 1.0000, "
            "it has no predictive power). Band field carried for reporting continuity ONLY; "
            "must not be used to sort, filter or label anything."
        ),
        "validated_count": len(validated),
        "pilot_count": len(pilot_shas),
        "holdout_count": len(holdout_shas),
        "pool_size": len(pool),
        "census_count": len(capsules),
        "quarters_count": len(by_quarter),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    return {"header": header, "capsules": capsules}


def write_census(
    records_input: Union[str, Path, Dict[str, Any], Sequence[Dict[str, Any]], None] = None,
    pilot_input: Union[str, Path, Sequence[str], Set[str], None] = None,
    holdout_input: Union[str, Path, Sequence[str], Set[str], None] = None,
    output_path: Union[str, Path] = OUT_CAPSULES,
    apply: bool = False,
    force: bool = False,
    expected_pool: Union[Dict[str, int], None] = None,
) -> Dict[str, Any]:
    """Select the census set and, with apply=True, write the selection file.

    Refuses to overwrite an existing selection file unless force=True: the
    file is the pre-registration of WHICH capsules the census covers.
    """
    result = select_census(
        records_input=records_input,
        pilot_input=pilot_input,
        holdout_input=holdout_input,
        expected_pool=expected_pool,
    )
    out_p = Path(output_path)
    if not apply:
        return dict(result, written=False, output_path=str(out_p))
    if out_p.exists() and not force:
        raise SystemExit(
            f"Refusing to overwrite existing selection {out_p}; pass --force "
            "to replace it (the selection is the pre-registration)."
        )
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with open(out_p, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
        fh.write(chr(10))
    return dict(result, written=True, output_path=str(out_p))


def _print_draw(result: Dict[str, Any]) -> None:
    header = result["header"]
    print("=== Census selection (DRY RUN) ===")
    print(
        f"pool={header['pool_size']} capsules across {header['quarters_count']} quarters "
        f"(validated={header['validated_count']}, pilot={header['pilot_count']} excluded, holdout={header['holdout_count']} excluded)"
    )
    by_quarter = {}
    for c in result["capsules"]:
        q = str(c.get("quarter") or "unknown")
        by_quarter[q] = by_quarter.get(q, 0) + 1
    print(f"Total: {len(result['capsules'])} capsules")
    for q in sorted(by_quarter):
        print(f"  {q}: {by_quarter[q]}")


def main(argv=None) -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description="Deterministic census selection for BenchMe capsules"
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write docs/miner/2026-08-20-census-capsules.json (default: dry run)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing selection file",
    )
    args = parser.parse_args(argv)

    result = write_census(
        records_input=None,
        pilot_input=None,
        holdout_input=None,
        apply=args.apply,
        force=args.force,
    )
    _print_draw(result)
    if args.apply:
        print(f"Wrote {result['output_path']}")
    else:
        print("Dry run: nothing written.")


if __name__ == "__main__":
    main()

