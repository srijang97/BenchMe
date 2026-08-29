"""Unit tests for clusterstats.py (Fisher exact + cluster permutation test).

Pure in-memory tests: no file I/O, no network, no Docker, no LLM calls.

Runtime note: n_perm is deliberately small (200-1000) so this file stays
fast.  Each permutation pass is O(n_points); even the largest dataset here
(68 points x 1000 perms) completes in milliseconds.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import clusterstats  # noqa: E402


def _unbalanced_capsules():
    """Regression fixture: 10 capsules, outcome depends ONLY on the capsule.

    Two big capsules (30 points each) dominate the pooled sample; the other
    eight are singletons.  Capsule "big_true" has attribute 10 (predicate
    False) with 30/30 surviving.  Capsule "big_false" has attribute 1
    (predicate True) with 0/30 surviving.  Singletons never survive.
    """
    ids = ["big_true"] * 30 + ["big_false"] * 30 + [
        "s2", "s3", "s4", "s6", "s7", "s8", "s9", "s10",
    ]
    outcomes = [1] * 30 + [0] * 30 + [0] * 8
    attrs = {
        "big_true": 10, "big_false": 1,
        "s2": 2, "s3": 3, "s4": 4, "s6": 6, "s7": 7,
        "s8": 8, "s9": 9, "s10": 10,
    }
    return ids, outcomes, attrs


def _singleton_capsules():
    """10 one-point capsules: nothing for a cluster permutation to correct."""
    ids = ["t0", "t1", "t2", "t3", "f0", "f1", "f2", "f3", "f4", "f5"]
    outcomes = [1, 1, 1, 0, 0, 0, 0, 0, 0, 1]
    attrs = {"t0": 1, "t1": 1, "t2": 1, "t3": 1,
             "f0": 10, "f1": 10, "f2": 10, "f3": 10, "f4": 10, "f5": 10}
    return ids, outcomes, attrs


def test_fisher_matches_reported_retraction():
    # The claim that was later retracted: 25/177 (14.1%) vs 7/115 (6.1%),
    # naive Fisher p = 0.035.  Reproduce that number to ~3 decimals.
    p = clusterstats.fisher_exact_2x2(25, 152, 7, 108)
    assert abs(p - 0.035) < 0.001


def test_fisher_symmetric_under_row_swap():
    a, b, c, d = 25, 152, 7, 108
    # Tables are summed in a different iteration order after a swap, so
    # floating-point results agree only to ~1e-15, not bit-for-bit.
    assert clusterstats.fisher_exact_2x2(a, b, c, d) == pytest.approx(
        clusterstats.fisher_exact_2x2(c, d, a, b), abs=1e-12)
    assert clusterstats.fisher_exact_2x2(3, 9, 12, 2) == pytest.approx(
        clusterstats.fisher_exact_2x2(12, 2, 3, 9), abs=1e-12)


def test_fisher_symmetric_under_transpose():
    a, b, c, d = 25, 152, 7, 108
    assert clusterstats.fisher_exact_2x2(a, b, c, d) == pytest.approx(
        clusterstats.fisher_exact_2x2(a, c, b, d), abs=1e-12)
    assert clusterstats.fisher_exact_2x2(3, 9, 12, 2) == pytest.approx(
        clusterstats.fisher_exact_2x2(3, 12, 9, 2), abs=1e-12)


def test_fisher_zero_cell_is_safe():
    p = clusterstats.fisher_exact_2x2(5, 0, 3, 7)
    assert 0.0 <= p <= 1.0
    p2 = clusterstats.fisher_exact_2x2(0, 10, 10, 0)
    assert 0.0 <= p2 <= 1.0


def test_fisher_no_association_p_near_one():
    p = clusterstats.fisher_exact_2x2(10, 10, 10, 10)
    assert p >= 0.999
    p2 = clusterstats.fisher_exact_2x2(4, 4, 4, 4)
    assert p2 >= 0.999


def test_fisher_singleton_reference_value():
    # Hand-computed: table [[3,1],[1,5]] has two-sided Fisher p =
    # (24 + 15 + 1)/210 = 40/210 (hypergeometric tail by probability).
    p = clusterstats.fisher_exact_2x2(3, 1, 1, 5)
    assert abs(p - 40.0 / 210.0) < 1e-9


def test_permutation_reproducible_same_seed():
    ids, outcomes, attrs = _unbalanced_capsules()
    r1 = clusterstats.cluster_permutation_test(
        ids, outcomes, attrs, threshold=5, seed=12345, n_perm=500)
    r2 = clusterstats.cluster_permutation_test(
        ids, outcomes, attrs, threshold=5, seed=12345, n_perm=500)
    assert r1.p_value == r2.p_value
    assert r1.observed_diff == r2.observed_diff


def test_permutation_different_seed_within_tolerance():
    # Monte Carlo tolerance: with n_perm=1000 and p near 0.5 the standard
    # error of one estimate is ~sqrt(0.5*0.5/1000) = 0.016, so two
    # independent estimates differ with SD ~0.022.  A tolerance of 0.15 is
    # > 6 SD, so this can only fail if the estimator is broken, not by
    # chance -- the test is not flaky.
    ids, outcomes, attrs = _unbalanced_capsules()
    r1 = clusterstats.cluster_permutation_test(
        ids, outcomes, attrs, threshold=5, seed=101, n_perm=1000)
    r2 = clusterstats.cluster_permutation_test(
        ids, outcomes, attrs, threshold=5, seed=202, n_perm=1000)
    assert abs(r1.p_value - r2.p_value) <= 0.15


def test_permutation_corrects_unbalanced_clusters():
    """THE regression test for the retraction.

    Pooling the 68 points and running Fisher treats 68 patches as
    independent although they sit in 10 capsules (two of them with 30
    points each sharing one oracle each).  That makes the naive p wildly
    anti-conservative.  Shuffling the attribute at the CAPSULE level keeps
    each capsule's points together, so the permutation p must be materially
    larger than the naive Fisher p.
    """
    ids, outcomes, attrs = _unbalanced_capsules()
    p_fisher = clusterstats.fisher_exact_2x2(0, 33, 30, 5)
    r = clusterstats.cluster_permutation_test(
        ids, outcomes, attrs, threshold=5, seed=7, n_perm=1000)
    assert p_fisher < 0.001          # naive test "proves" significance
    assert r.p_value > 0.05          # permutation finds nothing conclusive
    assert r.p_value < 0.95
    assert r.p_value > 1000 * p_fisher


def test_permutation_singleton_clusters_close_to_fisher():
    """Singleton capsules leave nothing to correct.

    With one point per capsule the cluster permutation is (up to Monte
    Carlo noise) the same as permuting the pooled points, so the two
    p-values must be close.  Hand-computed Fisher p for [[3,1],[1,5]] is
    40/210 ~ 0.1905; with n_perm=1000 the MC standard error is ~0.012,
    so a tolerance of 0.1 is > 8 SE and cannot flake.
    """
    ids, outcomes, attrs = _singleton_capsules()
    p_fisher = clusterstats.fisher_exact_2x2(3, 1, 1, 5)
    r = clusterstats.cluster_permutation_test(
        ids, outcomes, attrs, threshold=5, seed=99, n_perm=1000)
    assert abs(r.p_value - p_fisher) <= 0.1


def test_permutation_result_metadata():
    ids, outcomes, attrs = _unbalanced_capsules()
    r = clusterstats.cluster_permutation_test(
        ids, outcomes, attrs, threshold=5, seed=7, n_perm=200)
    assert 0.0 <= r.p_value <= 1.0
    assert r.n_perm == 200
    assert r.seed == 7
    assert r.n_clusters == 10
    assert r.n_points == 68
    # big_true contributes 30/30 to the False group (35 points total) and
    # the True group contributes 0/33, so observed diff = 0 - 30/35.
    assert abs(r.observed_diff - (-30.0 / 35.0)) < 1e-9


def test_permutation_no_association_p_is_one():
    ids = ["A"] * 5 + ["B"] * 5
    outcomes = [1, 1, 0, 0, 0, 1, 1, 0, 0, 0]
    attrs = {"A": 1, "B": 10}
    r = clusterstats.cluster_permutation_test(
        ids, outcomes, attrs, threshold=5, seed=42, n_perm=200)
    assert r.observed_diff == 0.0
    assert r.p_value == 1.0
