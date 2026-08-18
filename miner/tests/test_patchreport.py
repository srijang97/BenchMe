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

    # Controls assertion: 2 unique (sha, provenance) pairs out of the 60 planned
    # (30 pilot capsules x 2 controls), both matched by their latest record.
    assert "Matched required verdict: 2 / 60 (denominator: 30 pilot capsules x 2 controls)" in report_text
    assert "2 of 60 control pairs run so far" in report_text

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


def _write_patchruns(tmp_path, records):
    p_file = tmp_path / "patchruns.jsonl"
    with open(p_file, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")
    return p_file


def test_dedup_last_record_wins_controls_and_candidates(tmp_path):
    records = [
        # control:null -- stale apparatus attempt, then clean killed (latest wins)
        {"sha": "aaaa11111111", "provenance": "control:null", "required_verdict": "killed",
         "verdict": "apparatus", "reason": "setup: checkout: clone failed: container ... is not running"},
        {"sha": "aaaa11111111", "provenance": "control:null", "required_verdict": "killed", "verdict": "killed"},
        # control:gold -- two agreeing clean attempts
        {"sha": "aaaa11111111", "provenance": "control:gold", "required_verdict": "survived", "verdict": "survived"},
        {"sha": "aaaa11111111", "provenance": "control:gold", "required_verdict": "survived", "verdict": "survived"},
        # candidate -- same patch_path twice, last (killed) wins
        {"sha": "cap1", "family": "operator", "provenance": "operator:1",
         "patch_path": "miner/out/patches/cap1/operator-1.patch", "verdict": "survived"},
        {"sha": "cap1", "family": "operator", "provenance": "operator:1",
         "patch_path": "miner/out/patches/cap1/operator-1.patch", "verdict": "killed"},
    ]
    loaded = patchreport.read_patchruns(_write_patchruns(tmp_path, records))
    text = patchreport.generate_report_text(loaded)

    # Controls dedup: 2 unique pairs -> partial-progress note; latest wins.
    assert "2 of 60 control pairs run so far" in text
    assert "Matched required verdict: 2 / 60 (denominator: 30 pilot capsules x 2 controls)" in text
    assert "Controls not yet cleanly measured: 0" in text
    assert "Control conflicts: 0" in text

    # Candidate dedup: 1 attempted operator patch, latest verdict killed.
    assert "Family: operator (attempted denominator: 1)" in text
    assert "killed: 1" in text
    assert "survived: 0" in text

    # Superseded counts: 2 control records (1 apparatus) and 1 candidate record.
    assert "Control records superseded by a later attempt: 2 (apparatus/error: 1)" in text
    assert "Candidate records superseded by a later attempt: 1 (apparatus/error: 0)" in text


def test_superseded_apparatus_not_control_mismatch(tmp_path):
    records = [
        {"sha": "bbbb22222222", "provenance": "control:null", "required_verdict": "killed",
         "verdict": "apparatus", "reason": "setup: checkout: clone failed: container ... is not running"},
        {"sha": "bbbb22222222", "provenance": "control:null", "required_verdict": "killed", "verdict": "killed"},
    ]
    text = patchreport.generate_report_text(
        patchreport.read_patchruns(_write_patchruns(tmp_path, records))
    )
    assert "Matched required verdict: 1 / 60" in text
    assert "Clean latest records missing their required verdict: " not in text
    assert "Controls not yet cleanly measured: 0" in text
    assert "Control records superseded by a later attempt: 1 (apparatus/error: 1)" in text


def test_control_conflict_printed_loudly(tmp_path):
    records = [
        {"sha": "cccc33333333", "provenance": "control:gold", "required_verdict": "survived",
         "verdict": "killed", "timestamp": "2026-08-15T10:00:00+00:00"},
        {"sha": "cccc33333333", "provenance": "control:gold", "required_verdict": "survived",
         "verdict": "survived", "timestamp": "2026-08-15T10:05:00+00:00"},
    ]
    text = patchreport.generate_report_text(
        patchreport.read_patchruns(_write_patchruns(tmp_path, records))
    )
    assert "CONTROL CONFLICTS (disagreeing clean verdicts for one pair): 1" in text
    assert "CONFLICT!" in text
    assert "Control conflicts: 0" not in text
    # Newest still wins for the headline count: survived matches required.
    assert "Matched required verdict: 1 / 60" in text


def test_control_denominator_60_with_partial_progress(tmp_path):
    records = [
        {"sha": "dddd44444444", "provenance": "control:null", "required_verdict": "killed", "verdict": "killed"},
    ]
    text = patchreport.generate_report_text(
        patchreport.read_patchruns(_write_patchruns(tmp_path, records))
    )
    assert "1 of 60 control pairs run so far" in text
    assert "Matched required verdict: 1 / 60 (denominator: 30 pilot capsules x 2 controls)" in text


def test_control_denominator_derived_from_capsules_file(tmp_path):
    capsules = tmp_path / "pilot_capsules.json"
    capsules.write_text(
        json.dumps({"capsules": [{"sha": "a"}, {"sha": "b"}, {"sha": "c"}]}),
        encoding="utf-8",
    )
    records = []
    for sha in ["a", "b", "c"]:
        records.append({"sha": sha, "provenance": "control:null", "required_verdict": "killed", "verdict": "killed"})
        records.append({"sha": sha, "provenance": "control:gold", "required_verdict": "survived", "verdict": "survived"})
    text = patchreport.generate_report_text(
        patchreport.read_patchruns(_write_patchruns(tmp_path, records)),
        capsules_path=capsules,
    )
    assert "All 6 control pairs have run" in text
    assert "Matched required verdict: 6 / 6 (denominator: 3 pilot capsules x 2 controls)" in text


def test_latest_apparatus_reported_not_cleanly_measured(tmp_path):
    records = [
        {"sha": "eeee55555555", "provenance": "control:null", "required_verdict": "killed",
         "verdict": "apparatus", "reason": "setup: checkout: clone failed: container ... is not running"},
    ]
    text = patchreport.generate_report_text(
        patchreport.read_patchruns(_write_patchruns(tmp_path, records))
    )
    assert "Controls not yet cleanly measured: 1" in text
    assert "latest=apparatus" in text
    assert "Matched required verdict: 0 / 60" in text
    assert "Control records superseded by a later attempt: 0 (apparatus/error: 0)" in text
