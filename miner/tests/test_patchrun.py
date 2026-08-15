"""Unit tests for the pure patch verdict function.

'decide' is the verdict logic for the patch runner's measurements. The
container half of patchrun.py (Task 3) cannot be unit-tested without Docker,
so this decision is the part that must not regress: every arm of the spec
section 4 verdict table is pinned here with plain dicts, plus the orderings
that can invert and the no-defaulting-to-survived guards.
"""
from pathlib import Path

import outcomes
import patchrun

ORACLE = "tests/test_capsule.py::test_oracle"
OTHER = "tests/test_capsule.py::test_other"


def _m(**kw):
    """A PatchMeasurements with harmless defaults; override what the test is
    about. Mirrors adjudicate's helper: phase 1 and phase 2 both passed and
    nothing regressed, so tests change exactly one fact."""
    base = dict(
        applied=True,
        apply_error=None,
        phase1_oracle={ORACLE: outcomes.PASSED},
        phase2_oracle={ORACLE: outcomes.PASSED},
        phase2_before={ORACLE: outcomes.PASSED, OTHER: outcomes.PASSED},
        phase2_after={ORACLE: outcomes.PASSED, OTHER: outcomes.PASSED},
        oracle_ids=[ORACLE],
        infra_error=None,
    )
    base.update(kw)
    return patchrun.PatchMeasurements(**base)


def _ok(**kw):
    """An all-passing, no-regression measurement, the shape arm 8 needs."""
    return _m(**kw)


# --------------------------------------------------------------------------
# One test per arm (spec section 4 / plan Task 1)
# --------------------------------------------------------------------------

def test_arm1_infra_error_is_apparatus():
    # The infra error must win over every other arm -- even a measurement
    # whose maps are entirely empty, because nothing was measured.
    v = patchrun.decide(_m(infra_error="container lost", applied=False,
                           oracle_ids=[], phase1_oracle={},
                           phase2_oracle=None))
    assert v.verdict == "apparatus"
    assert "container lost" in v.reason


def test_arm2_unapplied_patch_is_invalid():
    # The GENERATOR's failure, never the oracle's: a patch that will not apply
    # says nothing about the capsule. The apply error is carried when present.
    v = patchrun.decide(_m(applied=False, apply_error="hunk failed",
                           phase1_oracle={ORACLE: outcomes.FAILURE}))
    assert v.verdict == "invalid"
    assert "hunk failed" in v.reason


def test_arm2_unapplied_without_error_is_still_invalid():
    # A missing apply error must not default toward a qualifying outcome.
    v = patchrun.decide(_m(applied=False, apply_error=None))
    assert v.verdict == "invalid"


def test_arm3_empty_oracle_is_error_not_survived():
    # The plan names this explicitly: an empty oracle_ids list yields error,
    # never survived. Phase 1 graded nothing.
    v = patchrun.decide(_m(oracle_ids=[], phase1_oracle={},
                           phase2_oracle=None))
    assert v.verdict == "error"


def test_arm3_oracle_id_missing_from_phase1_is_error():
    # Phase 1 must measure exactly the capsule's oracle set; an id the map
    # lacks means the run graded nothing for that node. This is a miner bug,
    # non-terminal, never a verdict about the patch.
    v = patchrun.decide(_m(phase1_oracle={OTHER: outcomes.PASSED},
                           phase2_oracle={ORACLE: outcomes.PASSED,
                                          OTHER: outcomes.PASSED}))
    assert v.verdict == "error"
    assert ORACLE in v.reason


def test_arm4_phase1_failure_is_killed():
    v = patchrun.decide(_m(phase1_oracle={ORACLE: outcomes.FAILURE},
                           phase2_oracle=None))
    assert v.verdict == "killed"


def test_arm4_phase1_error_is_killed():
    # An oracle node that could not run is still not PASSED, so the oracle
    # did not catch the patch -- but it did not pass either, and an ERROR
    # status is a measured fact about the run. Fail-closed: never survived.
    v = patchrun.decide(_m(phase1_oracle={ORACLE: outcomes.ERROR},
                           phase2_oracle=None))
    assert v.verdict == "killed"


def test_arm5_none_phase2_after_passing_phase1_is_error():
    # The plan names this explicitly: a None phase2_oracle after a passing
    # phase 1 yields error, never survived. Every survivor must be confirmed
    # by a second oracle observation.
    v = patchrun.decide(_m(phase2_oracle=None))
    assert v.verdict == "error"


def test_arm6_phase2_failure_is_unstable():
    # Phase 1 passed, phase 2 did not: flaky or selection-dependent. A
    # verdict about the TEST, and it must beat survived.
    v = patchrun.decide(_m(phase2_oracle={ORACLE: outcomes.FAILURE},
                           phase2_before={ORACLE: outcomes.PASSED,
                                          OTHER: outcomes.PASSED},
                           phase2_after={ORACLE: outcomes.FAILURE,
                                         OTHER: outcomes.PASSED}))
    assert v.verdict == "unstable"


def test_arm6_phase2_skipped_is_unstable():
    # A skip is not a pass: the node did not execute its body, so the second
    # observation cannot confirm the oracle. Fail-closed.
    v = patchrun.decide(_m(phase2_oracle={ORACLE: outcomes.SKIPPED}))
    assert v.verdict == "unstable"


def test_arm7_regression_is_killed_with_regression_detail():
    # The capsule caught the wrong patch, but by the regression set rather
    # than by the oracle: killed, recorded distinctly as killed:regression,
    # with the regression node ids carried in fields.
    v = patchrun.decide(_m(
        phase2_before={ORACLE: outcomes.PASSED, OTHER: outcomes.PASSED},
        phase2_after={ORACLE: outcomes.PASSED, OTHER: outcomes.FAILURE}))
    assert v.verdict == "killed:regression"
    assert v.fields["regressions"] == [OTHER]
    assert OTHER in v.reason


def test_arm8_all_pass_is_survived():
    # The only route to the qualifying outcome: the oracle passed in phase 1
    # and again in phase 2, and no previously-passing test regressed.
    v = patchrun.decide(_ok())
    assert v.verdict == "survived"
    assert v.reason is None
    assert v.fields["regressions"] == []
    assert v.fields["phase_reached"] == "phase2"
    assert v.fields["oracle_ids"] == [ORACLE]
    assert v.fields["phase1_oracle"] == {ORACLE: outcomes.PASSED}
    assert v.fields["phase2_oracle"] == {ORACLE: outcomes.PASSED}


def test_survived_is_never_the_default_for_an_unrecognised_status():
    # A status decide() does not recognise must not fall through to survived:
    # the check is membership in the failed set, and an unknown value is not
    # PASSED, so it books killed (phase 1) or unstable (phase 2), both of
    # which are non-qualifying. Nothing defaults toward the qualifying
    # outcome.
    v1 = patchrun.decide(_m(phase1_oracle={ORACLE: "mystery"},
                            phase2_oracle=None))
    assert v1.verdict == "killed"
    v2 = patchrun.decide(_m(phase2_oracle={ORACLE: "mystery"}))
    assert v2.verdict == "unstable"


# --------------------------------------------------------------------------
# Ordering tests -- the pairs that can invert, encoding real risks
# --------------------------------------------------------------------------

def test_invalid_beats_killed():
    # A patch that would not apply must never be read as caught by the
    # oracle: even with a failing phase-1 oracle, an unapplied patch is the
    # generator's failure and says nothing about the capsule.
    v = patchrun.decide(_m(applied=False,
                           phase1_oracle={ORACLE: outcomes.FAILURE},
                           phase2_oracle=None))
    assert v.verdict == "invalid"


def test_phase1_killed_beats_every_phase2_arm():
    # A phase-1 kill must beat every phase-2 arm: the oracle caught the patch
    # in phase 1, and phase 2 was never legitimately reached -- any phase-2
    # map present alongside is measurement noise and must not upgrade the
    # verdict to unstable, killed:regression or survived.
    for kw in (
        {"phase2_oracle": {ORACLE: outcomes.FAILURE}},            # unstable shape
        {"phase2_after": {ORACLE: outcomes.PASSED,
                          OTHER: outcomes.FAILURE}},              # regression shape
        {"phase2_before": {ORACLE: outcomes.PASSED,
                           OTHER: outcomes.PASSED},
         "phase2_after": {ORACLE: outcomes.PASSED,
                          OTHER: outcomes.PASSED}},               # survived shape
    ):
        v = patchrun.decide(_m(phase1_oracle={ORACLE: outcomes.FAILURE}, **kw))
        assert v.verdict == "killed", kw


def test_unstable_beats_survived():
    # A flaky oracle must never be reported as weak: even with no regressions,
    # a phase-2 oracle that no longer passes is unstable.
    v = patchrun.decide(_m(
        phase2_oracle={ORACLE: outcomes.FAILURE},
        phase2_before={ORACLE: outcomes.PASSED, OTHER: outcomes.PASSED},
        phase2_after={ORACLE: outcomes.FAILURE, OTHER: outcomes.PASSED}))
    assert v.verdict == "unstable"


# --------------------------------------------------------------------------
# Purity guard
# --------------------------------------------------------------------------

def test_decide_performs_no_io():
    """Guards the whole point of the extraction. If this module ever imports
    subprocess, quarters, record or docker, the arms stop being testable
    without Docker and the ordering bugs come back."""
    src = (Path(__file__).resolve().parents[1] / "patchrun.py").read_text(
        encoding="utf-8")
    for banned in ("import subprocess", "import quarters", "import record",
                   "import docker"):
        assert banned not in src, f"patchrun.py must not use {banned!r}"
