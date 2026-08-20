"""Unit tests for miner/patchreport.py offline reporter."""

import json
import pytest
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



def _validated_record(sha, sla=5, tla=20):
    return {
        "sha": sha,
        "source_lines_added": sla,
        "test_lines_added": tla,
        "n_files": 3,
        "f2p": ["t_a"],
        "p2p_count": 7,
    }

def _patch(sha, family, verdict, provenance=None, patch_path=None):
    rec = {"sha": sha, "family": family, "verdict": verdict}
    if provenance:
        rec["provenance"] = provenance
    if patch_path:
        rec["patch_path"] = patch_path
    return rec


def _band_text(records, tmp_path, validated, seed=20260819, **kw):
    """Render the by-band report for records plus a validated sha-to-record map."""
    return patchreport.generate_report_text(
        patchreport.read_patchruns(_write_patchruns(tmp_path, records)),
        validated_records=validated,
        seed=seed,
        by_band=True,
        **kw,
    )


def test_by_band_capsule_2x2_arithmetic_and_named_denominators(tmp_path):
    weak = {"w1", "w2", "w3", "w4", "w5"}
    strong = {"s1", "s2", "s3", "s4"}
    records = []
    for i, sha in enumerate(sorted(weak)):
        records.append(_patch(sha, "operator", "survived", "operator:%d" % i))
    for i, sha in enumerate(sorted(strong)):
        records.append(_patch(sha, "semantic", "survived", "semantic:%d" % i))
    validated = {sha: _validated_record(sha, sla=1, tla=11) for sha in weak}
    validated.update({sha: _validated_record(sha, sla=100, tla=100) for sha in strong})

    text = _band_text(records, tmp_path, validated)
    assert "PRIMARY / CONFIRMATORY" in text
    assert "PREDICTED_WEAK admitted: 5 / 5 (denominator: 5 capsules)" in text
    assert "PREDICTED_STRONG admitted: 4 / 4 (denominator: 4 capsules)" in text
    assert "PREDICTED_WEAK not admitted: 0 / 5 (denominator: 5 capsules)" in text
    assert "PREDICTED_STRONG not admitted: 0 / 4 (denominator: 4 capsules)" in text
    assert "Fisher exact p =" in text


def test_by_band_capsule_30_patches_count_once(tmp_path):
    validated = {
        "big": _validated_record("big", sla=1, tla=5),
        "other": _validated_record("other", sla=100, tla=100),
    }
    records = []
    for i in range(30):
        records.append(
            _patch("big", "operator", "survived" if i == 0 else "killed",
                   "operator:mut%d" % i, "miner/out/patches/big/op-%d.patch" % i)
        )
    records.append(_patch("other", "semantic", "survived", "semantic:1"))
    text = _band_text(records, tmp_path, validated)
    assert "PREDICTED_WEAK admitted: 1 / 1 (denominator: 1 capsule)" in text
    assert "PREDICTED_STRONG admitted: 1 / 1 (denominator: 1 capsule)" in text
    assert "PREDICTED_WEAK not admitted: 0 / 1 (denominator: 1 capsule)" in text
    assert "PREDICTED_STRONG not admitted: 0 / 1 (denominator: 1 capsule)" in text


def test_by_band_alternates_never_in_survival_denominator(tmp_path):
    validated = {
        "a": _validated_record("a", sla=1, tla=5),
        "b": _validated_record("b", sla=100, tla=100),
    }
    records = [
        _patch("a", "alternate", "survived", "alternate"),
        _patch("b", "operator", "survived", "operator:1"),
        _patch("b", "semantic", "survived", "semantic:1"),
    ]
    text = _band_text(records, tmp_path, validated)
    assert "ALTERNATE CONTROL" in text
    assert "alternate survivors:" in text
    assert "PREDICTED_WEAK admitted: 0 / 1 (denominator: 1 capsule)" in text
    assert "PREDICTED_STRONG admitted: 1 / 1 (denominator: 1 capsule)" in text
    assert "Divergent-patch survival (operator+semantic)" in text


def test_by_band_non_uniform_panel_excluded_from_primary(tmp_path):
    validated = {
        "op_only": _validated_record("op_only", sla=1, tla=5),
        "full": _validated_record("full", sla=100, tla=100),
    }
    records = [
        _patch("op_only", "operator", "survived", "operator:1"),
        _patch("full", "operator", "survived", "operator:1"),
        _patch("full", "semantic", "survived", "semantic:1"),
        _patch("full", "alternate", "killed", "alternate"),
    ]
    text = _band_text(records, tmp_path, validated)
    assert "NON-UNIFORM PANEL" in text
    assert "Excluded from primary analysis: 1 capsule" in text
    assert "op_only" in text
    assert "missing family(ies):" in text
    assert "semantic" in text
    assert "PREDICTED_STRONG admitted: 1 / 1 (denominator: 1 capsule)" in text


def test_by_band_killed_regression_never_pooled_with_killed(tmp_path):
    validated = {
        "w": _validated_record("w", sla=1, tla=5),
        "s": _validated_record("s", sla=100, tla=100),
    }
    records = [
        _patch("w", "operator", "killed:regression", "operator:1"),
        _patch("s", "semantic", "killed", "semantic:1"),
        _patch("s", "operator", "survived", "operator:1"),
    ]
    text = _band_text(records, tmp_path, validated)
    assert "killed:regression" in text
    assert "PREDICTED_WEAK admitted: 0 / 1 (denominator: 1 capsule)" in text
    assert "PREDICTED_STRONG admitted: 1 / 1 (denominator: 1 capsule)" in text


def test_by_band_exploratory_patch_level_present_with_seed(tmp_path):
    validated = {
        "w": _validated_record("w", sla=1, tla=5),
        "s": _validated_record("s", sla=100, tla=100),
    }
    records = [
        _patch("w", "operator", "survived", "operator:1"),
        _patch("s", "operator", "killed", "operator:1"),
        _patch("s", "semantic", "killed", "semantic:1"),
    ]
    text = _band_text(records, tmp_path, validated, seed=1234)
    assert "SECONDARY / EXPLORATORY" in text
    assert "seed=1234" in text
    assert "cluster permutation test" in text
    assert "PREDICTED_WEAK patch survival: 1 / 1" in text
    assert "PREDICTED_STRONG patch survival: 0 / 2" in text


def test_cli_no_capsules_resolves_pilot_results_and_pilot_capsules(
        tmp_path, monkeypatch):
    """Omitted --capsules must resolve to today's pilot results file and the
    pilot capsule list -- the behaviour the existing 372 tests rely on."""
    patchruns = tmp_path / "patchruns.jsonl"
    pilot_capsules = tmp_path / "pilot_capsules.json"
    patchruns.write_text("", encoding="utf-8")
    pilot_capsules.write_text(json.dumps({"capsules": []}), encoding="utf-8")
    monkeypatch.setattr(patchreport, "PATCHRUNS", patchruns)
    monkeypatch.setattr(patchreport, "PILOT_CAPSULES", pilot_capsules)

    resolved = patchreport.resolve_patchruns_path(None)
    capsules = patchreport.resolve_capsules_path(None)
    assert resolved == patchruns
    assert capsules == pilot_capsules
    assert resolved.exists()
    assert capsules.exists()


def test_cli_capsules_resolves_heldout_results_and_heldout_capsules(tmp_path):
    """--capsules PATH must route the results file and the capsule list to the
    held-out pair, never the pilot's."""
    caps = tmp_path / "2026-08-19-holdout-capsules.json"
    caps.write_text(json.dumps({"capsules": [{"sha": "a"}]}), encoding="utf-8")
    resolved = patchreport.resolve_patchruns_path(str(caps))
    capsules = patchreport.resolve_capsules_path(str(caps))
    assert resolved.name == "patchruns-2026-08-19-holdout-capsules.jsonl"
    assert resolved.parent == patchreport.ROOT / "out"
    assert capsules == caps
    # A --capsules run must never read the pilot results file or the pilot
    # capsule list.
    assert resolved != patchreport.PATCHRUNS
    assert capsules != patchreport.PILOT_CAPSULES
    assert resolved != patchreport.resolve_patchruns_path(None)
    assert capsules != patchreport.resolve_capsules_path(None)


def test_cli_pilot_path_is_normalized_to_pilot_defaults(tmp_path):
    """Passing the pilot capsules file explicitly is the pilot, exactly like
    patchrun.patchruns_path_for and generate.manifest_path_for."""
    caps = patchreport.PILOT_CAPSULES_TRACKED
    assert caps.exists()
    resolved = patchreport.resolve_patchruns_path(str(caps))
    capsules = patchreport.resolve_capsules_path(str(caps))
    assert resolved == patchreport.PATCHRUNS
    assert capsules == patchreport.PILOT_CAPSULES


def test_cli_results_path_never_collides_with_pilot(tmp_path):
    """The two results paths can never be equal -- a held-out run pooling its
    records into patchruns.jsonl would silently destroy the experiment."""
    caps = tmp_path / "holdout.json"
    caps.write_text(json.dumps({"capsules": []}), encoding="utf-8")
    assert patchreport.resolve_patchruns_path(str(caps)) != patchreport.resolve_patchruns_path(None)
    assert patchreport.resolve_patchruns_path(str(caps)) != patchreport.PATCHRUNS


def test_controls_denominator_from_capsule_count_50(tmp_path):
    """50-capsule file -> 100 planned controls, printed and named."""
    caps = tmp_path / "holdout-capsules.json"
    caps.write_text(
        json.dumps({"capsules": [{"sha": "c%02d" % i} for i in range(50)]}),
        encoding="utf-8",
    )
    records = []
    for i in range(50):
        sha = "c%02d" % i
        records.append({"sha": sha, "provenance": "control:null", "required_verdict": "killed", "verdict": "killed"})
        records.append({"sha": sha, "provenance": "control:gold", "required_verdict": "survived", "verdict": "survived"})
    text = patchreport.generate_report_text(
        patchreport.read_patchruns(_write_patchruns(tmp_path, records)),
        capsules_path=caps,
    )
    assert "All 100 control pairs have run" in text
    assert "Matched required verdict: 100 / 100 (denominator: 50 pilot capsules x 2 controls)" in text


def test_controls_denominator_from_capsule_count_30(tmp_path):
    """30-capsule file -> 60 planned controls, exactly as the pilot today."""
    caps = tmp_path / "pilot-capsules.json"
    caps.write_text(
        json.dumps({"capsules": [{"sha": "p%02d" % i} for i in range(30)]}),
        encoding="utf-8",
    )
    records = []
    for i in range(30):
        sha = "p%02d" % i
        records.append({"sha": sha, "provenance": "control:null", "required_verdict": "killed", "verdict": "killed"})
        records.append({"sha": sha, "provenance": "control:gold", "required_verdict": "survived", "verdict": "survived"})
    text = patchreport.generate_report_text(
        patchreport.read_patchruns(_write_patchruns(tmp_path, records)),
        capsules_path=caps,
    )
    assert "All 60 control pairs have run" in text
    assert "Matched required verdict: 60 / 60 (denominator: 30 pilot capsules x 2 controls)" in text


def test_cli_help_exits_without_running_report(monkeypatch, capsys):
    """--help must print usage and exit 0 WITHOUT running the report."""
    called = {"report": False}

    def _no_report(*a, **k):
        called["report"] = True
        return "SHOULD NOT RUN"

    monkeypatch.setattr(patchreport, "generate_report_text", _no_report)
    with pytest.raises(SystemExit) as excinfo:
        patchreport.main(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "--capsules" in out
    assert "usage" in out.lower()
    assert not called["report"]


def test_cli_unknown_flag_is_an_error(monkeypatch):
    """Routing is explicit: an unknown flag must fail loudly, never silently
    run the pilot report (the --help bug was exactly this silence)."""
    with pytest.raises(SystemExit) as excinfo:
        patchreport.main(["--not-a-real-flag"])
    assert excinfo.value.code == 2


def test_explicit_results_path_is_the_only_report_input(tmp_path, capsys):
    selected = _write_patchruns(tmp_path, [
        {"sha": "selected", "family": "operator", "provenance": "operator:1",
         "verdict": "survived", "patch_path": "selected.patch"},
    ])
    patchreport.main([str(selected)])
    output = capsys.readouterr().out

    assert "Family: operator (attempted denominator: 1)" in output
    assert "Capsules admitting at least one surviving candidate patch: 1 / 1" in output


def test_additive_experiment_provenance_does_not_change_report_totals(tmp_path):
    base = [
        {"sha": "selected", "family": "operator", "provenance": "operator:1",
         "verdict": "survived", "patch_path": "selected.patch"},
        {"sha": "selected", "family": "operator", "provenance": "operator:2",
         "verdict": "killed", "patch_path": "selected-2.patch"},
    ]
    enriched = [dict(row, experiment_id="exp-a", run_id="generation-a",
                     request_id="request-a", provider="qwen",
                     model_repository="Qwen/Qwen3.8-27B",
                     model_revision="revision-a", served_model_alias=None,
                     recipe_hash=None) for row in base]

    assert patchreport.generate_report_text(base) == patchreport.generate_report_text(enriched)

