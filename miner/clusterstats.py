"""Cluster-aware hypothesis testing for graded patch data.

This module exists because a previously reported result was retracted: we
reported single-test oracles as 2.3x weaker (25/177 = 14.1% vs 7/115 =
6.1%, naive Fisher p = 0.035) without realizing those 292 patches sat in
only 29 capsules, up to 30 patches from one capsule.  Patches from one
capsule share its oracle and are therefore not independent, so treating
them as independent inflated the effective sample size and made the naive
p-value anti-conservative; a cluster-level permutation corrected it to
p = 0.298.  This module provides the corrected test so that mistake cannot
recur silently.

Pure Python standard library only: no I/O, no subprocess, no scipy/numpy
(confirmed not already a dependency of this tree).
"""

from __future__ import annotations

import math
import random
from collections import Counter
from typing import Iterable, Mapping, NamedTuple, Sequence, Tuple


def _log_factorial(n: int) -> float:
    """log(n!) via lgamma, so large counts do not overflow."""
    return math.lgamma(n + 1)


def _log_hypergeom(a: int, b: int, c: int, d: int) -> float:
    """Log probability of a 2x2 table under the hypergeometric null."""
    row0 = a + b
    row1 = c + d
    col0 = a + c
    n = row0 + row1
    return (_log_factorial(row0) + _log_factorial(row1)
            + _log_factorial(col0) + _log_factorial(n - col0)
            - _log_factorial(n)
            - _log_factorial(a) - _log_factorial(b)
            - _log_factorial(c) - _log_factorial(d))


def fisher_exact_2x2(a: int, b: int, c: int, d: int) -> float:
    """Two-sided Fisher exact test for the table [[a, b], [c, d]].

    Returns the sum of the probabilities of all tables with the same row
    and column margins that are at least as extreme as the observed table
    BY PROBABILITY (that is, whose hypergeometric probability is <= that
    of the observed table).  Uses math.lgamma for log factorials so large
    counts do not overflow.  The result is always in [0, 1].
    """
    if min(a, b, c, d) < 0:
        raise ValueError("fisher_exact_2x2 requires non-negative counts")
    row0 = a + b
    row1 = c + d
    col0 = a + c
    n = row0 + row1
    if n == 0:
        return 1.0

    # Enumerate every table that preserves row and column margins.
    lo = max(0, col0 - row1)
    hi = min(row0, col0)
    log_p_obs = _log_hypergeom(a, b, c, d)
    total = 0.0
    for x in range(lo, hi + 1):
        log_p = _log_hypergeom(x, row0 - x, col0 - x, row1 - (col0 - x))
        if log_p <= log_p_obs:
            total += math.exp(log_p - log_p_obs)
    return min(1.0, total * math.exp(log_p_obs))


class PermutationResult(NamedTuple):
    """Outcome of a cluster-level permutation test.

    Attributes:
        observed_diff: rate(attribute <= threshold) minus
            rate(attribute > threshold), in points (not clusters).
        p_value: fraction of permutations with |permuted diff| >=
            |observed diff|.
        n_perm: number of permutations performed.
        seed: the explicit RNG seed used, so the p-value is reproducible.
        n_clusters: number of distinct clusters.
        n_points: total number of points.
    """

    observed_diff: float
    p_value: float
    n_perm: int
    seed: int
    n_clusters: int
    n_points: int


def cluster_permutation_test(
    point_cluster_ids: Sequence[object],
    point_outcomes: Sequence[object],
    cluster_attribute: Mapping[object, float],
    threshold: float,
    *,
    seed: int,
    n_perm: int = 1000,
) -> PermutationResult:
    """Cluster-level permutation test over graded patches grouped by capsule.

    The points are graded patches; each cluster is a capsule (all points in
    one capsule share its oracle).  The attribute is a capsule property such
    as source_lines_added; the predicate is attribute <= threshold.  The
    outcome of a point is truthy iff it "survived" (or otherwise met the
    criterion of interest).

    The null model shuffles the cluster-level attribute across clusters
    while keeping each cluster's points together, recomputes the rate
    difference on the pooled points, and counts how often the permuted
    |diff| is >= the observed |diff|.  This preserves within-capsule
    correlation, unlike a naive Fisher test over pooled points.

    The seed is an explicit, required keyword argument and is recorded on
    the result, so any reported p-value is reproducible.
    """
    if len(point_cluster_ids) != len(point_outcomes):
        raise ValueError("point_cluster_ids and point_outcomes must be same length")
    if len(point_cluster_ids) == 0:
        raise ValueError("need at least one point")
    if n_perm < 1:
        raise ValueError("n_perm must be >= 1")
    if not isinstance(seed, int):
        raise TypeError("seed must be an int")

    clusters: list[object] = []
    points_by_cluster: dict[object, list[Tuple[int, bool]]] = {}
    for cid, outcome in zip(point_cluster_ids, point_outcomes):
        if cid not in points_by_cluster:
            points_by_cluster[cid] = []
            clusters.append(cid)
        points_by_cluster[cid].append((len(points_by_cluster[cid]), bool(outcome)))

    for cid in clusters:
        if cid not in cluster_attribute:
            raise ValueError(f"cluster {cid!r} missing attribute value")
    attrs = [float(cluster_attribute[cid]) for cid in clusters]

    def rate_diff(attribute_values: Sequence[float]) -> float:
        """Difference of survival rates between <= threshold and > threshold."""
        n_true = 0
        tot_true = 0
        n_false = 0
        tot_false = 0
        for cid, attr in zip(clusters, attribute_values):
            pred = attr <= threshold
            n = len(points_by_cluster[cid])
            s = sum(1 for _, ok in points_by_cluster[cid] if ok)
            if pred:
                n_true += n
                tot_true += s
            else:
                n_false += n
                tot_false += s
        if n_true == 0 or n_false == 0:
            return 0.0
        return tot_true / n_true - tot_false / n_false

    observed = rate_diff(attrs)
    abs_observed = abs(observed)
    rng = random.Random(seed)
    extreme = 0
    for _ in range(n_perm):
        shuffled = attrs[:]
        rng.shuffle(shuffled)
        if abs(rate_diff(shuffled)) >= abs_observed:
            extreme += 1
    p_value = extreme / n_perm

    return PermutationResult(
        observed_diff=observed,
        p_value=p_value,
        n_perm=n_perm,
        seed=seed,
        n_clusters=len(clusters),
        n_points=len(point_cluster_ids),
    )
