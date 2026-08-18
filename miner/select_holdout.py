"""Deterministic held-out selection for the predictor experiment.

Pre-registered by docs/superpowers/specs/2026-08-19-predictor-experiment.md
(section 4 governs sampling). Selects 25 PREDICTED_WEAK + 25 PREDICTED_STRONG
validated capsules, stratified by quarter, from every validated capsule NOT in
the 30-capsule pilot. Deterministic under a pinned seed (20260819): same seed
-> byte-identical output. The written file is the pre-registration of WHICH
capsules were chosen, so it refuses to overwrite an existing selection unless
--force is given.
"""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Union

import random

try:
    from miner import record
except ImportError:  # direct-script execution: python miner/select_holdout.py
    import record

import predictors


SEED = 20260819
WEAK = predictors.PREDICTED_WEAK
STRONG = predictors.PREDICTED_STRONG

ROOT = Path(__file__).resolve().parent
PILOT_CAPSULES = (
    ROOT.parent / "docs" / "miner" / "2026-08-15-pilot-capsules.json"
)
OUT_CAPSULES = (
    ROOT.parent / "docs" / "miner" / "2026-08-19-holdout-capsules.json"
)

# The allocator assigns each quarter the proportional share
# floor/ceil(total * available_q / available_total). A quarter can miss its
# exact proportional share by at most the rounding slack of one capsule
# (documented for the stratification audit in test_select_holdout.py).
ROUNDING_SLACK = 1


def _pool_contract(
    pool_size: int, pool_counts: Dict[str, int], expected_pool: Dict[str, int]
) -> None:
    """Fail loudly if the measured pool numbers have moved (spec section 4)."""
    got = {
        "pool_size": pool_size,
        WEAK: pool_counts.get(WEAK, 0),
        STRONG: pool_counts.get(STRONG, 0),
    }
    if got != expected_pool:
        raise SystemExit(
            "Holdout pool has moved from the pre-registered counts "
            f"(expected {expected_pool}, got {got}); re-check the corpus before "
            "selecting. Refusing to proceed."
        )


def _sources_for(record: Dict[str, Any]) -> List[str]:
    """Touched source files, mirroring the pilot capsule shape."""
    return list(record.get("source_files", record.get("files", [])))


def _capsule_entry(rec: Dict[str, Any], band: str) -> Dict[str, Any]:
    """Carry the fields patchrun/generate need, mirroring the pilot shape."""
    return {
        "sha": rec["sha"],
        "parent": rec.get("parent"),
        "quarter": rec.get("quarter"),
        "f2p": rec.get("f2p", []),
        "source_files": _sources_for(rec),
        "band": band,
        "source_lines_added": rec.get("source_lines_added"),
        "test_lines_added": rec.get("test_lines_added"),
        "n_oracle_tests": len(rec.get("f2p", [])),
        "n_files": rec.get("n_files"),
        "p2p_count": rec.get("p2p_count"),
    }


def _deterministic_draw(
    band_records: Sequence[Dict[str, Any]], quota: int, seed: int
) -> List[Dict[str, Any]]:
    """Draw 'quota' capsules from a band, stratified by quarter.

    Allocation: each quarter gets floor or ceil of its proportional share of
    the quota (larger fractions first, tie-broken by the seeded RNG, then by
    quarter name). A quarter that cannot supply its allocation gives up its
    whole shortfall, which is redistributed deterministically to the remaining
    quarters in sorted order. Within a quarter the take is a seeded random
    sample of the eligible capsules, so different seeds draw different members
    even when the allocation is identical. The seeded RNG therefore chooses
    both the rounding-up capsule AND the members of each quarter's take.

    Note: under proportional-to-availability allocation with quota <= band
    total, a quarter's target never exceeds its availability (target_q <=
    avail_q because avail_q - quota*avail_q/total >= 0). The capping and
    redistribution below are a defensive guarantee for adversarial inputs;
    if a band genuinely cannot supply the quota it raises SystemExit rather
    than silently returning a short draw.
    """

    if not band_records:
        return []
    by_quarter: Dict[str, List[Dict[str, Any]]] = {}
    for r in band_records:
        q = str(r.get("quarter") or "unknown")
        by_quarter.setdefault(q, []).append(r)
    quarters = sorted(by_quarter)
    total = len(band_records)

    rng = random.Random(seed)
    exact = [quota * len(by_quarter[q]) / total for q in quarters]
    floors = [int(x) for x in exact]
    remainder = quota - sum(floors)
    # Break exact-fraction ties deterministically when remainder < len(quarters).
    frac_rank = sorted(
        range(len(quarters)),
        key=lambda i: (-(exact[i] - floors[i]), rng.random(), quarters[i]),
    )
    up_quarters = set(frac_rank[:remainder])

    shortfall = 0
    for i, q in enumerate(quarters):
        alloc = floors[i] + (1 if i in up_quarters else 0)
        avail = len(by_quarter[q])
        if alloc > avail:
            shortfall += alloc - avail
            alloc = avail
        # Sort for determinism, then take a seeded sample of the members:
        # the bug being fixed is sampling by prefix, not sorting.
        candidates = sorted(by_quarter[q], key=lambda r: r["sha"])
        by_quarter[q] = rng.sample(candidates, alloc)
    for q in quarters:
        if shortfall and len(by_quarter[q]) < len(
            [r for r in band_records if str(r.get("quarter") or "unknown") == q]
        ):
            remaining = sorted(
                (
                    r
                    for r in band_records
                    if str(r.get("quarter") or "unknown") == q
                ),
                key=lambda r: r["sha"],
            )
            take = min(
                shortfall,
                len(remaining) - len(by_quarter[q]),
            )
            if take:
                by_quarter[q].extend(remaining[len(by_quarter[q]) : len(by_quarter[q]) + take])
                shortfall -= take
    if shortfall:
        raise SystemExit(
            f"Could not allocate {quota} capsules for band after redistribution; "
            f"still short {shortfall}."
        )

    drawn = []
    for q in quarters:
        drawn.extend(by_quarter[q])
    return drawn


def select_holdout(
    records_input: Union[str, Path, Dict[str, Any], Sequence[Dict[str, Any]]] = None,
    pilot_input: Union[str, Path, Sequence[str], set, None] = None,
    seed: int = SEED,
    expected_pool: Union[Dict[str, int], None] = None,
) -> Dict[str, Any]:
    """Select the 50-capsule held-out experiment set, deterministically."""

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
    else:
        pilot_shas = set(pilot_input)

    last_by_sha = {}
    for r in records:
        if isinstance(r, dict) and "sha" in r:
            last_by_sha[r["sha"]] = r

    validated = [
        r for r in last_by_sha.values()
        if r.get("status") == "validated" and r.get("f2p")
    ]

    pool = [r for r in validated if r["sha"] not in pilot_shas]
    pool_counts = Counter(predictors.band_for(r) for r in pool)
    if expected_pool is None:
        # Measured on 2026-08-19 (spec section 4); fail loudly if moved.
        expected_pool = {"pool_size": 372, WEAK: 122, STRONG: 250}
    _pool_contract(len(pool), dict(pool_counts), expected_pool)

    weak = [r for r in pool if predictors.band_for(r) == WEAK]
    strong = [r for r in pool if predictors.band_for(r) == STRONG]

    selected = _deterministic_draw(weak, 25, seed) + _deterministic_draw(
        strong, 25, seed
    )
    selected.sort(key=lambda c: c["sha"])
    capsules = [_capsule_entry(r, predictors.band_for(r)) for r in selected]

    header = {
        "selection_rule": (
            "25 PREDICTED_WEAK + 25 PREDICTED_STRONG validated capsules, "
            "stratified by quarter (proportional allocation, rounding slack "
            f"{ROUNDING_SLACK}), deterministic under pinned seed {seed}; "
            "pool = validated capsules minus the 30-capsule pilot"
        ),
        "seed": seed,
        "script": "miner/select_holdout.py",
        "rule": (
            "PREDICTED_WEAK if source_lines_added <= 2 OR "
            "test_lines_added <= 10, else PREDICTED_STRONG; fail-closed on "
            "missing/non-numeric input"
        ),
        "sla_threshold": predictors.SLA_THRESHOLD,
        "tla_threshold": predictors.TLA_THRESHOLD,
        "pool_size": len(pool),
        "pool_counts": {
            WEAK: pool_counts.get(WEAK, 0),
            STRONG: pool_counts.get(STRONG, 0),
        },
        "pilot_count": len(pilot_shas),
        "per_band_quota": 25,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    return {"header": header, "capsules": capsules}


def write_holdout(
    records_input: Union[str, Path, Dict[str, Any], Sequence[Dict[str, Any]]] = None,
    pilot_input: Union[str, Path, Sequence[str], set, None] = None,
    output_path: Union[str, Path] = OUT_CAPSULES,
    seed: int = SEED,
    apply: bool = False,
    force: bool = False,
    expected_pool: Union[Dict[str, int], None] = None,
) -> Dict[str, Any]:
    """Select the holdout set and, with apply=True, write the selection file.

    Refuses to overwrite an existing selection file unless force=True: the
    file is the pre-registration of WHICH capsules were chosen, and silently
    rewriting it after results exist would void the experiment.
    """

    result = select_holdout(
        records_input, pilot_input, seed=seed, expected_pool=expected_pool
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
        fh.write("\n")
    return dict(result, written=True, output_path=str(out_p))


def _print_draw(result: Dict[str, Any]) -> None:
    print("=== Held-out selection (DRY RUN) ===")
    print(f"seed={result['header']['seed']}")
    print(
        "pool={pool_size} (pilot={pilot_count} excluded): "
        "{weak} PREDICTED_WEAK / {strong} PREDICTED_STRONG".format(
            pool_size=result["header"]["pool_size"],
            pilot_count=result["header"]["pilot_count"],
            weak=result["header"]["pool_counts"][WEAK],
            strong=result["header"]["pool_counts"][STRONG],
        )
    )
    by_band_quarter = {}
    for c in result["capsules"]:
        by_band_quarter.setdefault(c["band"], {}).setdefault(c["quarter"], 0)
        by_band_quarter[c["band"]][c["quarter"]] += 1
    for band in (WEAK, STRONG):
        print(f"{band}: {sum(by_band_quarter[band].values())} capsules")
        for q in sorted(by_band_quarter[band]):
            print(f"  {q}: {by_band_quarter[band][q]}")


def main(argv=None) -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description="Deterministic held-out selection for the predictor experiment"
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write docs/miner/2026-08-19-holdout-capsules.json (default: dry run)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing selection file",
    )
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)

    result = write_holdout(
        records_input=None,
        pilot_input=None,
        seed=args.seed,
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
