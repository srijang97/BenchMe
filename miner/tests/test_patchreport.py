"""Unit tests for miner/patchreport.py offline reporter."""

import json
import patchreport


def test_patchreport_denominator_arithmetic(tmp_path):
    records = [
        # Controls
        {"sha": "c1", "provenance": "control:null", "required_verdict": "killed", "verdict": "killed"},
        {"sha": "c1", "provenance": "control:gold", "required_verdict": "survived", "verdict": "survived"},
        # Operator candidates (attempted: 10)
        {"sha": "cap1", "family": "operator", "provenance": "operator:1", "verdict": "survived"},
        {"sha": "cap1", "family": "operator", "provenance": "operator:2", "verdict": "survived"},
        {"sha": "cap1", "family": "operator", "provenance": "operator:3", "verdict": "killed"},
        {"sha": "cap1", "family": "operator", "provenance": "operator:4", "verdict": "killed"},
        {"sha": "cap1", "family": "operator", "provenance": "operator:5", "verdict": "killed"},
        {"sha": "cap2", "family": "operator", "provenance": "operator:6", "verdict": "killed:regression"},
        {"sha": "cap2", "family": "operator", "provenance": "operator:7", "verdict": "unstable"},
        {"sha": "cap2", "family": "operator", "provenance": "operator:8", "verdict": "invalid"},
        {"sha": "cap2", "family": "operator", "provenance": "operator:9", "verdict": "apparatus"},
        {"sha": "cap2", "family": "operator", "provenance": "operator:10", "verdict": "error"},
        # Semantic candidates (attempted: 2)
        {"sha": "cap1", "family": "semantic", "provenance": "semantic:1", "verdict": "killed"},
        {"sha": "cap3", "family": "semantic", "provenance": "semantic:2", "verdict": "invalid"},
        # Alternate candidates (attempted: 1)
        {"sha": "cap3", "family": "alternate", "provenance": "alternate", "verdict": "survived"},
    ]

    p_file = tmp_path / "patchruns.jsonl"
    with open(p_file, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")

    loaded = patchreport.read_patchruns(p_file)
    assert len(loaded) == 15

    report_text = patchreport.generate_report_text(loaded)

    # Controls assertion
    assert "Matched required verdict: 2 / 2" in report_text

    # Operator family denominator arithmetic
    assert "Family: operator (attempted denominator: 10)" in report_text
    assert "Evaluated denominator (attempted - excluded): 7" in report_text
    assert "Excluded count: 3 (invalid: 1, apparatus: 1, error: 1)" in report_text
    assert "Survival rate: 2 / 7 = 28.6%" in report_text

    # Ensure killed and killed:regression are not pooled
    assert "killed: 3" in report_text
    assert "killed:regression: 1" in report_text

    # Per-capsule headline:
    # cap1 (operator survived), cap3 (alternate survived) -> 2 out of 3 capsules (cap1, cap2, cap3)
    assert "Capsules admitting at least one surviving candidate patch: 2 / 3" in report_text

    # Operator breakdown by provenance
    assert "operator:1 (denominator: 1): survived=1" in report_text
