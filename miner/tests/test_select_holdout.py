"""Unit tests for miner/select_holdout.py -- the held-out experiment selector.

The selection is pre-registered by
docs/superpowers/specs/2026-08-19-predictor-experiment.md (section 4 governs
sampling). Every fixture below is built in memory; the real corpus, pilot
file and network are never touched, and Docker is never required.

The real draw must be deterministic under a pinned seed (20260819), stratified
by quarter with documented rounding slack, and must redistribute shortfall when
a quarter cannot supply its allocation -- still ending with exactly 25 capsules
per band.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import predictors  # noqa: E402
import select_holdout  # noqa: E402

WEAK = predictors.PREDICTED_WEAK
STRONG = predictors.PREDICTED_STRONG


def make_record(
    sha,
    quarter="2023Q3",
    sla=5,
    tla=20,
    n_files=2,
    f2p_count=3,
    p2p_count=5,
    parent="parent_sha",
    status="validated",
):
    """A plausible validated-record dict. Defaults give PREDICTED_STRONG."""
    return {
        "sha": sha,
        "parent": parent,
        "quarter": quarter,
        "status": status,
        "f2p": [f"tests/test_mod.py::test_fn_{i}" for i in range(f2p_count)],
        "files": [f"pydantic/src{i}.py" for i in range(n_files)],
        "source_files": [f"pydantic/src{i}.py" for i in range(n_files)],
        "source_lines_added": sla,
        "test_lines_added": tla,
        "n_files": n_files,
        "p2p_count": p2p_count,
    }


def build_balanced_fixture():
    """40 WEAK + 40 STRONG across two quarters, 20 per band per quarter.

    Every quarter can supply its share, so the proportional allocator must
    land exactly on 12/13 or 13/12 splits (rounding slack = 1)."""
    records = []
    for i in range(20):
        records.append(
            make_record(sha=f"weak_q1_{i:02d}", quarter="2023Q3", sla=1, tla=20)
        )
        records.append(
            make_record(sha=f"weak_q2_{i:02d}", quarter="2024Q1", sla=1, tla=20)
        )
        records.append(
            make_record(sha=f"strong_q1_{i:02d}", quarter="2023Q3", sla=10, tla=30)
        )
        records.append(
            make_record(sha=f"strong_q2_{i:02d}", quarter="2024Q1", sla=10, tla=30)
        )
    return records


def build_starved_fixture():
    """One STRONG quarter with a single capsule; all other quarters ample.

    The STRONG band's proportional share for that quarter is large, so the
    allocator must redistribute the shortfall to quarters that can supply it
    and still end with exactly 25 STRONG capsules."""
    records = []
    for i in range(24):
        records.append(
            make_record(sha=f"weak_q1_{i:02d}", quarter="2023Q3", sla=1, tla=20)
        )
        records.append(
            make_record(sha=f"weak_q2_{i:02d}", quarter="2024Q1", sla=1, tla=20)
        )
        records.append(
            make_record(sha=f"strong_q1_{i:02d}", quarter="2023Q3", sla=10, tla=30)
        )
    records.append(
        make_record(
            sha="strong_starved_q2",
            quarter="2024Q1",
            sla=10,
            tla=30,
        )
    )
    # Pilot shas that must never appear in the draw.
    records.append(make_record(sha="pilot_weak", quarter="2023Q3", sla=1, tla=20))
    records.append(make_record(sha="pilot_strong", quarter="2024Q1", sla=10, tla=30))
    return records


def balanced_pool():
    """Expected pool numbers for build_balanced_fixture()."""
    return {"pool_size": 80, WEAK: 40, STRONG: 40}


def starved_pool():
    """Expected pool numbers for build_starved_fixture() (48 WEAK, 25 STRONG)."""
    return {"pool_size": 73, WEAK: 48, STRONG: 25}


def test_determinism_same_seed_identical_sha_lists():
    fixture = build_balanced_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    res1 = select_holdout.select_holdout(
        fixture, pilot, seed=20260819, expected_pool=balanced_pool()
    )
    res2 = select_holdout.select_holdout(
        fixture, pilot, seed=20260819, expected_pool=balanced_pool()
    )
    assert [c["sha"] for c in res1["capsules"]] == [
        c["sha"] for c in res2["capsules"]
    ]


def test_different_seed_gives_different_draw():
    fixture = build_balanced_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    draws = {
        tuple(
            c["sha"]
            for c in select_holdout.select_holdout(
                fixture, pilot, seed=s, expected_pool=balanced_pool()
            )["capsules"]
        )
        for s in (20260819, 20260820, 20260821)
    }
    # At least two seeds must disagree; otherwise the seed is being ignored.
    assert len(draws) >= 2


def build_ample_fixture():
    """40 WEAK + 40 STRONG across two quarters: 24 in q1, 16 in q2 per band.

    This keeps every quarter strictly more eligible than its allocation while
    making the proportional allocation EXACTLY integer for every quarter:
    quota 25, avail 24/16 over total 40 -> shares 15/10, floors sum to 25,
    remainder 0. The allocator therefore never rounds, never caps, never
    redistributes, and never consults the seeded RNG: the allocation is
    IDENTICAL for every seed. Only the seeded member draw inside each quarter
    can differ between seeds -- exactly the code path the original
    test_different_seed_gives_different_draw never exercised (it only varied
    the rounding-up capsule, not the members)."""
    records = []
    for i in range(24):
        records.append(
            make_record(sha=f"weak_q1_{i:02d}", quarter="2023Q3", sla=1, tla=20)
        )
    for i in range(16):
        records.append(
            make_record(sha=f"weak_q2_{i:02d}", quarter="2024Q1", sla=1, tla=20)
        )
    for i in range(24):
        records.append(
            make_record(sha=f"strong_q1_{i:02d}", quarter="2023Q3", sla=10, tla=30)
        )
    for i in range(16):
        records.append(
            make_record(sha=f"strong_q2_{i:02d}", quarter="2024Q1", sla=10, tla=30)
        )
    return records


def ample_pool():
    """Expected pool numbers for build_ample_fixture() (40 WEAK, 40 STRONG)."""
    return {"pool_size": 80, WEAK: 40, STRONG: 40}


def test_different_seed_changes_members_not_just_allocation():
    """Regression test for the sorted-prefix defect.

    With every quarter able to supply its allocation and the proportional
    shares exactly integer, the quarter allocation is seed-invariant (15/10).
    Two different seeds must therefore draw DIFFERENT member shas purely from
    the within-quarter seeded sample. Before the fix this failed: members were
    always the lowest shas in sorted order, so both seeds returned the
    identical sha set.
    """
    fixture = build_ample_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    draws = [
        tuple(
            c["sha"]
            for c in select_holdout.select_holdout(
                fixture, pilot, seed=s, expected_pool=ample_pool()
            )["capsules"]
        )
        for s in (20260819, 999)
    ]
    assert len(draws[0]) == len(draws[1]) == 50
    assert set(draws[0]) != set(draws[1]), (
        "two seeds produced identical sha sets: the seed is not choosing "
        "quarter members, only (at best) allocation"
    )


def test_no_pilot_capsule_in_selection():
    fixture = build_starved_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    res = select_holdout.select_holdout(
        fixture, pilot, seed=20260819, expected_pool=starved_pool()
    )
    selected = {c["sha"] for c in res["capsules"]}
    assert selected.isdisjoint(pilot)


def test_exactly_25_per_band():
    fixture = build_starved_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    res = select_holdout.select_holdout(
        fixture, pilot, seed=20260819, expected_pool=starved_pool()
    )
    bands = [c["band"] for c in res["capsules"]]
    assert bands.count(WEAK) == 25
    assert bands.count(STRONG) == 25


def test_quarter_stratification_within_documented_slack():
    fixture = build_balanced_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    res = select_holdout.select_holdout(
        fixture, pilot, seed=20260819, expected_pool=balanced_pool()
    )

    for band in (WEAK, STRONG):
        band_caps = [c for c in res["capsules"] if c["band"] == band]
        assert len(band_caps) == 25
        # 20 per quarter -> proportional share is 12.5 per quarter.
        # Documented rounding slack: ceil(25 * 20/40) - floor(...) = 1.
        slack = select_holdout.ROUNDING_SLACK
        for quarter in ("2023Q3", "2024Q1"):
            got = sum(1 for c in band_caps if c["quarter"] == quarter)
            assert abs(got - 12.5) <= slack


def test_starved_quarter_redistributes_still_25():
    fixture = build_starved_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    res = select_holdout.select_holdout(
        fixture, pilot, seed=20260819, expected_pool=starved_pool()
    )
    strong = [c for c in res["capsules"] if c["band"] == STRONG]
    assert len(strong) == 25
    # The starved quarter has exactly one capsule; at most one can be taken.
    q2_taken = sum(1 for c in strong if c["quarter"] == "2024Q1")
    assert q2_taken <= 1
    # The remaining 24..25 are drawn from the quarter that can supply them.
    q1_taken = sum(1 for c in strong if c["quarter"] == "2023Q3")
    assert q1_taken + q2_taken == 25
    assert q1_taken >= 24
    # Same seed -> same redistribution (deterministic even under shortfall).
    res2 = select_holdout.select_holdout(
        fixture, pilot, seed=20260819, expected_pool=starved_pool()
    )
    assert [c["sha"] for c in res2["capsules"]] == [
        c["sha"] for c in res["capsules"]
    ]


def test_selected_band_matches_frozen_rule():
    fixture = build_starved_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    res = select_holdout.select_holdout(
        fixture, pilot, seed=20260819, expected_pool=starved_pool()
    )
    rec_by_sha = {r["sha"]: r for r in fixture}
    for c in res["capsules"]:
        assert c["band"] == predictors.band_for(rec_by_sha[c["sha"]])


def test_dry_run_default_writes_nothing(tmp_path):
    fixture = build_balanced_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    out_path = tmp_path / "docs" / "miner" / "2026-08-19-holdout-capsules.json"
    res = select_holdout.write_holdout(
        fixture,
        pilot,
        out_path,
        seed=20260819,
        apply=False,
        expected_pool=balanced_pool(),
    )
    assert res["written"] is False
    assert not out_path.exists()


def test_apply_writes_envelope_and_round_trips(tmp_path):
    fixture = build_balanced_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    out_path = tmp_path / "docs" / "miner" / "2026-08-19-holdout-capsules.json"
    res = select_holdout.write_holdout(
        fixture,
        pilot,
        out_path,
        seed=20260819,
        apply=True,
        expected_pool=balanced_pool(),
    )
    assert res["written"] is True
    assert out_path.exists()
    with open(out_path, encoding="utf-8") as fh:
        data = json.load(fh)
    assert set(data.keys()) == {"header", "capsules"}
    header = data["header"]
    assert header["seed"] == 20260819
    assert header["script"] == "miner/select_holdout.py"
    assert header["pool_size"] == 80
    assert header["pool_counts"] == {WEAK: 40, STRONG: 40}
    assert header["sla_threshold"] == predictors.SLA_THRESHOLD
    assert header["tla_threshold"] == predictors.TLA_THRESHOLD
    assert len(data["capsules"]) == 50
    # Mirror the pilot shape so existing loaders work unchanged.
    required = {
        "sha",
        "parent",
        "quarter",
        "f2p",
        "source_files",
        "band",
        "source_lines_added",
        "test_lines_added",
        "n_oracle_tests",
        "n_files",
        "p2p_count",
    }
    for cap in data["capsules"]:
        assert required.issubset(set(cap.keys()))
        assert cap["band"] == predictors.band_for(
            {r["sha"]: r for r in fixture}[cap["sha"]]
        )


def test_refuses_overwrite_without_force(tmp_path):
    fixture = build_balanced_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    out_path = tmp_path / "docs" / "miner" / "2026-08-19-holdout-capsules.json"
    select_holdout.write_holdout(
        fixture,
        pilot,
        out_path,
        seed=20260819,
        apply=True,
        expected_pool=balanced_pool(),
    )
    try:
        select_holdout.write_holdout(
            fixture,
            pilot,
            out_path,
            seed=20260819,
            apply=True,
            expected_pool=balanced_pool(),
        )
    except SystemExit as exc:
        assert "force" in str(exc)
    else:
        raise AssertionError("overwrite without --force must refuse")


def test_force_allows_overwrite(tmp_path):
    fixture = build_balanced_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    out_path = tmp_path / "docs" / "miner" / "2026-08-19-holdout-capsules.json"
    select_holdout.write_holdout(
        fixture,
        pilot,
        out_path,
        seed=20260819,
        apply=True,
        expected_pool=balanced_pool(),
    )
    res = select_holdout.write_holdout(
        fixture,
        pilot,
        out_path,
        seed=20260819,
        apply=True,
        force=True,
        expected_pool=balanced_pool(),
    )
    assert res["written"] is True


def test_pool_counts_are_asserted_and_fail_loudly():
    fixture = build_balanced_fixture()
    pilot = {"pilot_weak", "pilot_strong"}
    res = select_holdout.select_holdout(
        fixture, pilot, seed=20260819, expected_pool=balanced_pool()
    )
    assert res["header"]["pool_size"] == 80
    assert res["header"]["pool_counts"] == {WEAK: 40, STRONG: 40}
    assert res["header"]["pilot_count"] == 2
