"""Pure weak-oracle predictor for validated capsule records.

This module answers exactly one question: given a validated capsule record,
is this capsule PREDICTED to have a weak oracle? It performs no I/O, touches
no containers, and spawns no subprocesses; every input arrives as a plain
validated-record dict.

THE RULE IS FROZEN. It was pre-registered in
docs/superpowers/specs/2026-08-19-predictor-experiment.md and fitted on the
30-capsule pilot. Do not re-tune, re-fit, or "improve" it after held-out
results are seen.

    PREDICTED_WEAK   if  source_lines_added <= 2  OR  test_lines_added <= 10
    PREDICTED_STRONG otherwise

FAIL-CLOSED DISCIPLINE (governing): PREDICTED_STRONG is the reassuring
outcome. It is reachable ONLY when BOTH source_lines_added and
test_lines_added are present, numeric, and strictly above their thresholds.
A missing, None, or non-numeric field must NEVER yield PREDICTED_STRONG:
not-knowing fails toward PREDICTED_WEAK. The missing_input flag lets a caller
tell "weak because small" from "weak because unknown" -- never conflate them.
"""

from typing import NamedTuple


PREDICTED_WEAK = "PREDICTED_WEAK"
PREDICTED_STRONG = "PREDICTED_STRONG"

# Thresholds are FROZEN by docs/superpowers/specs/2026-08-19-predictor-experiment.md,
# were fitted on the 30-capsule pilot, and must not change after held-out
# results are seen.
SLA_THRESHOLD = 2  # source_lines_added: at or below this is PREDICTED_WEAK
TLA_THRESHOLD = 10  # test_lines_added: at or below this is PREDICTED_WEAK


class PredictorVector(NamedTuple):
    """Carried fields for reporting; only sla/tla/missing_input drive the band.

    n_oracle_tests was RETRACTED as a predictor on 2026-08-19 (cluster-
    corrected p=0.298) and must NOT be re-added to the rule. It, n_files, and
    p2p_count are carried for reporting only.
    """

    source_lines_added: object
    test_lines_added: object
    n_files: object
    n_oracle_tests: int
    p2p_count: object
    band: str
    missing_input: bool


def _is_usable_number(value) -> bool:
    """True only for a real, finite number (bool is a subclass of int; exclude it)."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value == value  # NaN is never equal to itself
        and value not in (float("inf"), float("-inf"))
    )


def vector_for(record: dict) -> PredictorVector:
    """Build a PredictorVector from a validated-record dict.

    Expected keys: 'source_lines_added', 'test_lines_added', 'n_files',
    'f2p' (list), 'p2p_count'. n_oracle_tests = len(record['f2p']).

    Fail-closed: if either threshold field is missing, None, or non-numeric,
    the band is PREDICTED_WEAK and missing_input is True.
    """

    sla = record.get("source_lines_added")
    tla = record.get("test_lines_added")
    missing_input = not (_is_usable_number(sla) and _is_usable_number(tla))

    if missing_input:
        band = PREDICTED_WEAK
    else:
        band = (
            PREDICTED_WEAK
            if sla <= SLA_THRESHOLD or tla <= TLA_THRESHOLD
            else PREDICTED_STRONG
        )

    return PredictorVector(
        source_lines_added=sla,
        test_lines_added=tla,
        n_files=record.get("n_files"),
        n_oracle_tests=len(record.get("f2p", ())),
        p2p_count=record.get("p2p_count"),
        band=band,
        missing_input=missing_input,
    )


def band_for(record: dict) -> str:
    """Return PREDICTED_WEAK or PREDICTED_STRONG for a validated record."""
    return vector_for(record).band
