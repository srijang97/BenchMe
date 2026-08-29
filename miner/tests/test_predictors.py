"""Unit tests for miner/predictors.py -- the frozen weak-oracle predictor.

The rule is pre-registered and frozen by
docs/superpowers/specs/2026-08-19-predictor-experiment.md: it was fitted on
the 30-capsule pilot and must not change after held-out results are seen.
These tests lock the exact boundaries, the fail-closed discipline (an unknown
input never yields PREDICTED_STRONG), and the carried-fields contract.

All fixtures are plain in-memory dicts. No file I/O, network, or containers.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import predictors  # noqa: E402


WEAK = predictors.PREDICTED_WEAK
STRONG = predictors.PREDICTED_STRONG


def make_record(sla=5, tla=20, n_files=3, f2p=("t_a", "t_b"), p2p_count=7):
    return {
        "source_lines_added": sla,
        "test_lines_added": tla,
        "n_files": n_files,
        "f2p": list(f2p),
        "p2p_count": p2p_count,
    }


def test_frozen_constants_are_exposed():
    assert predictors.PREDICTED_WEAK == "PREDICTED_WEAK"
    assert predictors.PREDICTED_STRONG == "PREDICTED_STRONG"
    assert predictors.SLA_THRESHOLD == 2
    assert predictors.TLA_THRESHOLD == 10


def test_sla_boundary_2_weak_3_strong():
    assert predictors.band_for(make_record(sla=2, tla=20)) == WEAK
    assert predictors.band_for(make_record(sla=3, tla=20)) == STRONG


def test_tla_boundary_10_weak_11_strong():
    assert predictors.band_for(make_record(sla=5, tla=10)) == WEAK
    assert predictors.band_for(make_record(sla=5, tla=11)) == STRONG


def test_or_fires_and_strong_only_when_both_above():
    assert predictors.band_for(make_record(sla=1, tla=20)) == WEAK
    assert predictors.band_for(make_record(sla=20, tla=5)) == WEAK
    assert predictors.band_for(make_record(sla=2, tla=10)) == WEAK
    assert predictors.band_for(make_record(sla=0, tla=0)) == WEAK
    assert predictors.band_for(make_record(sla=3, tla=11)) == STRONG
    assert predictors.band_for(make_record(sla=100, tla=200)) == STRONG


def test_sla_missing_none_string_never_strong():
    for sla in (None, "5", "two", ""):
        record = make_record(sla=sla)
        assert predictors.band_for(record) == WEAK
        vector = predictors.vector_for(record)
        assert vector.band == WEAK
        assert vector.missing_input is True
    record = make_record()
    del record["source_lines_added"]
    assert predictors.band_for(record) == WEAK
    assert predictors.vector_for(record).missing_input is True


def test_tla_missing_none_string_never_strong():
    for tla in (None, "11", "ten", ""):
        record = make_record(tla=tla)
        assert predictors.band_for(record) == WEAK
        vector = predictors.vector_for(record)
        assert vector.band == WEAK
        assert vector.missing_input is True
    record = make_record()
    del record["test_lines_added"]
    assert predictors.band_for(record) == WEAK
    assert predictors.vector_for(record).missing_input is True


def test_both_missing_weak_and_flag_set():
    for record in (
        make_record(sla=None, tla=None),
        make_record(sla="?", tla=None),
        {},
    ):
        vector = predictors.vector_for(record)
        assert vector.band == WEAK
        assert vector.missing_input is True


def test_weak_because_small_flag_clear():
    vector = predictors.vector_for(make_record(sla=1, tla=11))
    assert vector.band == WEAK
    assert vector.missing_input is False
    vector = predictors.vector_for(make_record(sla=5, tla=5))
    assert vector.band == WEAK
    assert vector.missing_input is False


def test_non_finite_values_fail_closed():
    assert predictors.band_for(make_record(sla=float("nan"), tla=20)) == WEAK
    assert predictors.band_for(make_record(sla=float("inf"), tla=20)) == WEAK
    assert predictors.band_for(make_record(sla=5, tla=float("nan"))) == WEAK


def test_carried_fields_never_change_band():
    for n_files in (0, 1, 500):
        for n_oracle_tests in (0, 1, 100):
            for p2p_count in (0, 1, 9999):
                f2p = [f"t_{i}" for i in range(n_oracle_tests)]
                weak = predictors.band_for(
                    make_record(
                        sla=2, tla=11, n_files=n_files, f2p=f2p, p2p_count=p2p_count
                    )
                )
                strong = predictors.band_for(
                    make_record(
                        sla=3, tla=11, n_files=n_files, f2p=f2p, p2p_count=p2p_count
                    )
                )
                assert weak == WEAK
                assert strong == STRONG


def test_vector_for_carries_n_oracle_tests_from_f2p():
    vector = predictors.vector_for(make_record(f2p=("a", "b", "c")))
    assert vector.n_oracle_tests == 3
    vector = predictors.vector_for(make_record(f2p=()))
    assert vector.n_oracle_tests == 0


def test_vector_for_carries_reporting_fields():
    record = make_record(sla=3, tla=11, n_files=9, f2p=("a", "b"), p2p_count=42)
    vector = predictors.vector_for(record)
    assert vector.source_lines_added == 3
    assert vector.test_lines_added == 11
    assert vector.n_files == 9
    assert vector.n_oracle_tests == 2
    assert vector.p2p_count == 42
    assert vector.band == STRONG
    assert vector.missing_input is False


def test_vector_band_matches_band_for():
    records = [
        make_record(sla=2, tla=20),
        make_record(sla=3, tla=11),
        make_record(sla=100, tla=5),
        make_record(sla=None, tla=20),
    ]
    for record in records:
        assert predictors.vector_for(record).band == predictors.band_for(record)
