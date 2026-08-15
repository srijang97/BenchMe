"""Pure verdict logic for the patch runner. No I/O: no Docker, no git, no
filesystem.

The verdict vocabulary here is about a PATCH, not about a commit, and must
never be merged with the commit-mining vocabulary in 'adjudicate.py' (spec
2026-08-15 section 3.1):

  apparatus           OUR tooling failed; terminal
  invalid             the GENERATOR's patch failed to apply; never the
                      oracle's fault
  error               a bug in this runner; NON-terminal
  killed              phase 1: an oracle node did not pass; the patch
  killed:regression   phase 2: the oracle passed twice but a previously-
                      passing test no longer passes; the patch
  unstable            phase 2: an oracle node no longer passes; the test
  survived            phase 2: oracle passed twice, no regressions; the ORACLE

'survived' is the QUALIFYING outcome. It is reached only by explicit
fallthrough past every arm below -- never by a missing value or an
unrecognised status, and never by a failure of the apparatus wearing a
verdict about the subject. Arm order is the contract (spec section 4); read
'decide' top to bottom; first match wins.
"""
from typing import NamedTuple

import outcomes


class PatchMeasurements(NamedTuple):
    applied: bool          # did the candidate patch apply
    apply_error: str       # None when applied
    phase1_oracle: dict    # oracle node id -> outcomes status, phase 1
    phase2_oracle: dict    # oracle node id -> outcomes status; None when phase 2 was skipped
    phase2_before: dict    # full-suite status map under the GOLD fix (regression baseline)
    phase2_after: dict     # full-suite status map under the candidate patch
    oracle_ids: list       # the capsule's oracle node ids (fail->pass under the real fix)
    infra_error: str       # None when fine


class PatchVerdict(NamedTuple):
    verdict: str
    reason: str
    fields: dict


def decide(m: PatchMeasurements) -> PatchVerdict:
    """Decide a patch verdict from one run's measurements.

    Pure by construction -- NamedTuples in, a PatchVerdict out, no container,
    no subprocess and no filesystem -- because the container half of
    patchrun.py cannot be unit-tested without Docker and this decision is the
    part that must not regress. See miner/tests/test_patchrun.py.

    Arm order is the design (spec section 4, plan Task 1). First match wins;
    read top to bottom. 'survived' is the qualifying outcome and is reachable
    only by falling through every arm below: a missing value or an
    unrecognised status must never default toward it.
    """
    fields = {
        "regressions": [],
        "oracle_ids": list(m.oracle_ids),
        "phase1_oracle": dict(m.phase1_oracle),
        "phase2_oracle": (dict(m.phase2_oracle)
                          if m.phase2_oracle is not None else None),
        "phase_reached": ("phase2" if m.phase2_oracle is not None
                          else "phase1" if m.phase1_oracle else "none"),
    }

    # ARM 1 -- apparatus, ours and terminal, and it sits FIRST because it must
    # outrank every verdict about the subject. An infra error (container lost,
    # image missing, unusable pytest session) means no measurement happened;
    # reading it as 'killed' or 'survived' would record our tooling's failure
    # as a verdict about the patch, which the four-statuses discipline forbids.
    if m.infra_error is not None:
        return PatchVerdict(
            "apparatus",
            f"patch runner apparatus: {m.infra_error}"[:300],
            fields)

    # ARM 2 -- invalid, the GENERATOR's failure and never the oracle's (spec
    # 4.2). A patch that will not apply says nothing about the capsule:
    # counting it as killed would flatter the numbers and counting it as
    # survived would corrupt them. It outranks killed: a patch that could not
    # be applied must never be read as caught. 'applied=False' is terminal for
    # this patch even when no apply error was recorded.
    if not m.applied:
        return PatchVerdict(
            "invalid",
            f"candidate patch did not apply: "
            f"{m.apply_error or 'no apply error recorded'}"[:300],
            fields)

    # ARM 3 -- error, a bug in THIS runner and NON-terminal, never a verdict
    # about the patch. 'oracle_ids' is the capsule's fail->pass set under the
    # real fix and phase 1 must measure exactly that set. An empty oracle set
    # -- or an id the phase-1 map lacks -- means phase 1 graded nothing, and
    # falling through would book 'survived' on an empty oracle: a missing
    # value defaulting to the qualifying outcome, forbidden outright.
    if not m.oracle_ids:
        return PatchVerdict(
            "error",
            "miner bug: capsule oracle is empty, so phase 1 measured "
            "nothing; refusing to grade a patch on no oracle",
            fields)
    missing1 = [oid for oid in m.oracle_ids if oid not in m.phase1_oracle]
    if missing1:
        return PatchVerdict(
            "error",
            f"miner bug: oracle id missing from the phase-1 oracle map "
            f"(first: {missing1[0]!r}); phase 1 did not measure the full "
            f"oracle"[:300],
            fields)

    # ARM 4 -- killed, phase 1, a verdict about the PATCH. Any oracle node not
    # PASSED -- FAILURE, ERROR or SKIPPED, or an unrecognised status -- means
    # the oracle caught the patch. The check is deliberately '!= PASSED' so no
    # unrecognised value can fall through toward a phase-2 arm or 'survived'.
    failed1 = [oid for oid in m.oracle_ids
               if m.phase1_oracle[oid] != outcomes.PASSED]
    if failed1:
        return PatchVerdict(
            "killed",
            f"phase-1 oracle did not pass (first: {failed1[0]})"[:300],
            fields)

    # ARM 5 -- error, ours and NON-terminal. Phase 1 passed, so phase 2 MUST
    # have run: the second oracle observation is what every survivor is graded
    # on (spec 3.2), and a None phase-2 oracle means the determinism check
    # never happened. Reporting 'survived' off a single run is a missing value
    # defaulting to the qualifying outcome.
    if m.phase2_oracle is None:
        return PatchVerdict(
            "error",
            "miner bug: phase 1 passed but phase 2 did not run "
            "(phase2_oracle is None); refusing to grade a patch on a single "
            "oracle observation",
            fields)

    # ARM 6 -- unstable, a verdict about the TEST, and it beats every later
    # phase-2 arm: an oracle node that passed in phase 1 and does not pass in
    # phase 2 is flaky or selection-dependent, and regressions measured on top
    # of an unstable oracle cannot be trusted.
    #
    # A phase-2 map missing an oracle id is a partial measurement -- the plan
    # designates only None (phase 2 skipped, arm 5) or the complete re-run --
    # and it is OUR bug, so it must not fall through to 'survived' on the
    # strength of the ids that did get measured.
    missing2 = [oid for oid in m.oracle_ids if oid not in m.phase2_oracle]
    if missing2:
        return PatchVerdict(
            "error",
            f"miner bug: oracle id missing from the phase-2 oracle map "
            f"(first: {missing2[0]!r}); phase 2 ran but did not re-measure "
            f"the full oracle"[:300],
            fields)
    failed2 = [oid for oid in m.oracle_ids
               if m.phase2_oracle[oid] != outcomes.PASSED]
    if failed2:
        return PatchVerdict(
            "unstable",
            f"phase-2 oracle did not pass (first: {failed2[0]}); the oracle "
            f"is flaky or selection-dependent"[:300],
            fields)

    # ARM 7 -- killed:regression, still killed and recorded distinctly (spec
    # 4.1): the oracle caught nothing, so the capsule was caught by the
    # regression set instead, which is a different fact about capsule quality.
    # The comparison is deliberately fail-closed -- 'not PASSED' rather than
    # 'FAILURE': a previously-passing node that is gone, errored or skipped
    # under the candidate is unaccounted for, and 'survived' must not be
    # reached while one exists.
    regressions = sorted(
        node for node, status in m.phase2_before.items()
        if status == outcomes.PASSED
        and m.phase2_after.get(node) != outcomes.PASSED)
    if regressions:
        fields["regressions"] = regressions
        return PatchVerdict(
            "killed:regression",
            f"{len(regressions)} previously-passing test(s) no longer pass "
            f"under the candidate (first: {regressions[0]})"[:300],
            fields)

    # ARM 8 -- the only route to 'survived', reached strictly by fallthrough:
    # the oracle passed in phase 1 and again in phase 2, and no previously-
    # passing test regressed. Every missing value and unrecognised status was
    # caught by an arm above; nothing defaults into this outcome.
    return PatchVerdict("survived", None, fields)
