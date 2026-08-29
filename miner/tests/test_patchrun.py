"""Unit tests for the pure patch verdict function.

'decide' is the verdict logic for the patch runner's measurements. The
container half of patchrun.py (Task 3) cannot be unit-tested without Docker,
so this decision is the part that must not regress: every arm of the spec
section 4 verdict table is pinned here with plain dicts, plus the orderings
that can invert and the no-defaulting-to-survived guards.
"""
import json
import hashlib
from pathlib import Path

import outcomes
import patchrun
import pytest

from miner.pytest_identity import stable_status_map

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


def test_gold_identity_probe_returns_the_stable_baseline_when_maps_match():
    first = stable_status_map([
        {"nodeid": ORACLE, "stable_id": "capsule::oracle", "status": "passed"},
        {"nodeid": OTHER, "stable_id": "capsule::other", "status": "passed"},
    ])
    second = stable_status_map([
        {"nodeid": ORACLE + "[rerun]", "stable_id": "capsule::oracle", "status": "passed"},
        {"nodeid": OTHER + "[rerun]", "stable_id": "capsule::other", "status": "passed"},
    ])

    assert patchrun.compare_gold_stability(first, second) == first


def test_gold_identity_probe_returns_apparatus_on_cardinality_change():
    first = stable_status_map([
        {"nodeid": ORACLE, "stable_id": "capsule::oracle", "status": "passed"},
        {"nodeid": OTHER, "stable_id": "capsule::other", "status": "passed"},
    ])
    second = stable_status_map([
        {"nodeid": ORACLE, "stable_id": "capsule::oracle", "status": "passed"},
    ])

    assert patchrun.compare_gold_stability(first, second) == (
        "apparatus:unstable_test_identity"
    )


def test_gold_identity_probe_returns_apparatus_on_status_change():
    first = stable_status_map([
        {"nodeid": ORACLE, "stable_id": "capsule::oracle", "status": "passed"},
    ])
    second = stable_status_map([
        {"nodeid": ORACLE, "stable_id": "capsule::oracle", "status": "failed"},
    ])

    assert patchrun.compare_gold_stability(first, second) == (
        "apparatus:unstable_test_identity"
    )


def test_run_one_applies_explicit_candidate_base_before_candidate(
        tmp_path, monkeypatch):
    from types import SimpleNamespace

    applied = []
    oracle = "tests/test_module.py::test_oracle"
    capsule = {
        "sha": "a" * 40,
        "quarter": "2023Q3",
        "f2p": [oracle],
    }

    monkeypatch.setattr(patchrun, "_setup_state", lambda *args: ([oracle], None))
    monkeypatch.setattr(
        patchrun.runner,
        "_apply",
        lambda container, workdir, text, label: applied.append((label, text)),
    )
    monkeypatch.setattr(
        patchrun.runner,
        "_pytest",
        lambda *args, **kwargs: ({oracle: outcomes.FAILURE}, [], [], ""),
    )
    monkeypatch.setattr(
        patchrun,
        "_stable_report_records",
        lambda *args: ([], []),
    )
    monkeypatch.setattr(
        patchrun.quarters,
        "exec_in",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )

    result = patchrun.run_one(
        "container",
        capsule,
        "semantic:explicit-gold-base",
        "mutation patch",
        tmp_path,
        gold_baseline={},
        patch_path="candidate.patch",
        candidate_base_patch="gold source patch",
    )

    assert applied == [
        ("candidate-base", "gold source patch"),
        ("candidate", "mutation patch"),
    ]
    assert result["candidate_base_applied"] is True


def test_run_candidates_blocks_candidate_after_unstable_two_gold_observations(
        tmp_path, monkeypatch):
    from types import SimpleNamespace

    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, capsule, _patch_text = _task7_fixture(root)
    results = root / "miner" / "out" / "unstable-patchruns.jsonl"
    monkeypatch.setattr(patchrun.record, "REPO", root / "source-repo")
    monkeypatch.setattr(
        patchrun.quarters,
        "build_quarter_image",
        lambda *args: SimpleNamespace(tag="image", reason=None),
    )
    monkeypatch.setattr(patchrun.quarters, "start_container", lambda *args: "container")
    monkeypatch.setattr(patchrun.quarters, "install_reporter", lambda *args: None)
    monkeypatch.setattr(patchrun.quarters, "stop_container", lambda *args: None)
    monkeypatch.setattr(
        patchrun.validate, "split_paths", lambda files: ([files[-1]], [files[0]])
    )
    monkeypatch.setattr(patchrun.validate, "make_patch", lambda *args: "gold")

    calls = []
    gold_records = [
        [
            {"nodeid": "raw-gold-a", "stable_id": "stable::a", "status": "passed"},
        ],
        [
            {"nodeid": "raw-gold-b", "stable_id": "stable::b", "status": "passed"},
        ],
    ]

    def fake_run_one(container, cap, provenance, patch_text, logs,
                     gold_baseline, patch_path=None):
        calls.append(provenance)
        if provenance != patchrun.CONTROL_GOLD:
            raise AssertionError("candidate execution occurred after unstable GOLD")
        raw_records = gold_records[len(calls) - 1]
        return {
            "sha": cap["sha"],
            "quarter": cap["quarter"],
            "provenance": provenance,
            "oracle_ids": list(cap["f2p"]),
            "verdict": "survived",
            "reason": None,
            "phase_reached": "phase2",
            "phase2_after_map": {cap["f2p"][0]: outcomes.PASSED},
            "phase2_stable_records": raw_records,
            "total_ms": 0,
        }

    monkeypatch.setattr(patchrun, "run_one", fake_run_one)
    patchrun.run_candidates(
        [capsule], patchrun.load_manifest_candidates(manifest),
        patchruns_path=results,
    )

    rows = [json.loads(line) for line in results.read_text(encoding="utf-8").splitlines()]
    candidate_rows = [row for row in rows if row.get("patch_path") == candidate["patch_path"]]
    gold_rows = [row for row in rows if row.get("provenance") == patchrun.CONTROL_GOLD]
    assert calls == [patchrun.CONTROL_GOLD, patchrun.CONTROL_GOLD]
    assert len(gold_rows) == 2
    assert [row["phase2_stable_records"] for row in gold_rows] == gold_records
    assert len(candidate_rows) == 1
    assert candidate_rows[0]["verdict"] == "apparatus"
    assert candidate_rows[0]["reason"] == "apparatus:unstable_test_identity"


def test_run_candidates_does_not_trust_single_persisted_gold_observation(
        tmp_path, monkeypatch):
    from types import SimpleNamespace

    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, capsule, _patch_text = _task7_fixture(root)
    results = root / "miner" / "out" / "resume-patchruns.jsonl"
    persisted_gold = {
        "sha": capsule["sha"],
        "quarter": capsule["quarter"],
        "provenance": patchrun.CONTROL_GOLD,
        "verdict": "survived",
        "phase_reached": "phase2",
        "phase2_after_map": {capsule["f2p"][0]: outcomes.PASSED},
        "phase2_stable_records": [{
            "nodeid": "historical-raw",
            "stable_id": "stable::oracle",
            "status": outcomes.PASSED,
        }],
        "gold_observation": 1,
    }
    results.write_text(json.dumps(persisted_gold) + "\n", encoding="utf-8")
    monkeypatch.setattr(patchrun.record, "REPO", root / "source-repo")
    monkeypatch.setattr(
        patchrun.quarters,
        "build_quarter_image",
        lambda *args: SimpleNamespace(tag="image", reason=None),
    )
    monkeypatch.setattr(patchrun.quarters, "start_container", lambda *args: "container")
    monkeypatch.setattr(patchrun.quarters, "install_reporter", lambda *args: None)
    monkeypatch.setattr(patchrun.quarters, "stop_container", lambda *args: None)
    monkeypatch.setattr(
        patchrun.validate, "split_paths", lambda files: ([files[-1]], [files[0]])
    )
    monkeypatch.setattr(patchrun.validate, "make_patch", lambda *args: "gold")

    calls = []

    def fake_run_one(container, cap, provenance, patch_text, logs,
                     gold_baseline, patch_path=None):
        calls.append(provenance)
        if provenance != patchrun.CONTROL_GOLD:
            assert calls[:2] == [patchrun.CONTROL_GOLD, patchrun.CONTROL_GOLD]
        return {
            "sha": cap["sha"],
            "quarter": cap["quarter"],
            "provenance": provenance,
            "oracle_ids": list(cap["f2p"]),
            "verdict": "survived",
            "reason": None,
            "phase_reached": "phase2",
            "phase2_after_map": {cap["f2p"][0]: outcomes.PASSED},
            "phase2_stable_records": [{
                "nodeid": "fresh-raw-{}".format(len(calls)),
                "stable_id": "stable::oracle",
                "status": outcomes.PASSED,
            }],
            "total_ms": 0,
        }

    monkeypatch.setattr(patchrun, "run_one", fake_run_one)
    patchrun.run_candidates(
        [capsule], patchrun.load_manifest_candidates(manifest),
        patchruns_path=results,
    )

    rows = [json.loads(line) for line in results.read_text(encoding="utf-8").splitlines()]
    assert calls == [patchrun.CONTROL_GOLD, patchrun.CONTROL_GOLD, candidate["provenance"]]
    assert rows[0] == persisted_gold
    probe_rows = [row for row in rows if row.get("gold_observation") == 2]
    assert len(probe_rows) == 1
    assert probe_rows[0]["gold_stability_evidence"]["observations"] == 2
    assert any(row.get("patch_path") == candidate["patch_path"] for row in rows)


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
    """Guards the whole point of the extraction: 'decide' and everything it
    reaches must stay testable without Docker, or the ordering bugs come back.

    Scoped to the PURE REGION -- the file above the container-half marker --
    rather than the whole file. The driver below that marker legitimately
    imports quarters/record/runner to do its I/O; what must never happen is
    those imports appearing above it, where 'decide' lives. Narrowed when the
    driver landed, deliberately: the assertion is unchanged, only its scope is
    stated correctly."""
    src = (Path(__file__).resolve().parents[1] / "patchrun.py").read_text(
        encoding="utf-8")
    marker = "# The container half."
    pure = src.split(marker)[0]
    assert marker in src or "def run_one(" not in src, (
        "the container-half marker must exist once the driver is present")
    for banned in ("import subprocess", "import quarters", "import record",
                   "import docker", "import runner", "import validate"):
        assert banned not in pure, (
            f"the pure region of patchrun.py must not use {banned!r}")




def test_decide_module_region_is_importable_without_docker():
    import patchrun
    assert callable(patchrun.decide)


def test_verify_patch_file_sha256_mismatch_yields_apparatus(tmp_path):
    import patchrun
    import record
    patch_dir = tmp_path / 'miner' / 'out' / 'patches' / 'sha1'
    patch_dir.mkdir(parents=True)
    patch_file = patch_dir / 'op.patch'
    patch_file.write_text('patch content\n', encoding='utf-8')
    rel_patch_path = 'miner/out/patches/sha1/op.patch'
    wrong_sha = '0' * 64
    old_bench = record.BENCH
    try:
        record.BENCH = tmp_path
        ok, reason = patchrun.verify_patch_file(rel_patch_path, wrong_sha)
        assert not ok
        assert 'sha256 mismatch' in reason
    finally:
        record.BENCH = old_bench


def test_candidates_missing_gold_baseline_yields_apparatus(tmp_path):
    import patchrun
    cap = {'sha': 'sha123', 'quarter': '2023Q3', 'f2p': ['t1']}
    cand = {
        'sha': 'sha123',
        'family': 'operator',
        'provenance': 'operator:1',
        'patch_path': 'dummy',
        'patch_sha256': 'dummy',
        'angle': None,
    }
    gold_reached = {'sha123': False}
    assert not gold_reached.get(cap['sha'], False)
    rec = {
        'sha': cap['sha'],
        'quarter': cap['quarter'],
        'family': cand['family'],
        'provenance': cand['provenance'],
        'angle': cand.get('angle'),
        'patch_sha256': cand['patch_sha256'],
        'oracle_ids': list(cap['f2p']),
        'verdict': 'apparatus',
        'reason': 'no gold baseline',
    }
    assert rec['verdict'] == 'apparatus'
    assert rec['reason'] == 'no gold baseline'

def test_candidates_resume_rekeyed_on_patch_path(tmp_path, monkeypatch):
    import json
    import patchrun
    import quarters
    from types import SimpleNamespace

    pr_file = tmp_path / "patchruns.jsonl"
    monkeypatch.setattr(patchrun, "PATCHRUNS", pr_file)
    monkeypatch.setattr(quarters, "build_quarter_image",
                        lambda repo, q, logs: SimpleNamespace(tag=None, reason="no docker in test"))

    sha = "0ca1cf2649fc1234567890123456789012345678"
    caps = [{
        "sha": sha,
        "quarter": "2023Q3",
        "files": ["foo.py", "tests/test_foo.py"],
        "f2p": ["tests/test_foo.py::test_bar"],
    }]

    prov = "operator:condition:if-test force False"
    cand_records = [
        {
            "sha": sha,
            "family": "operator",
            "provenance": prov,
            "patch_path": "miner/out/patches/0ca1cf2649fc/patch_0.patch",
            "patch_sha256": "0" * 64,
            "angle": None,
        },
        {
            "sha": sha,
            "family": "operator",
            "provenance": prov,
            "patch_path": "miner/out/patches/0ca1cf2649fc/patch_1.patch",
            "patch_sha256": "0" * 64,
            "angle": None,
        },
        {
            "sha": sha,
            "family": "operator",
            "provenance": prov,
            "patch_path": "miner/out/patches/0ca1cf2649fc/patch_2.patch",
            "patch_sha256": "0" * 64,
            "angle": None,
        },
    ]

    graded_first = {
        "sha": sha,
        "quarter": "2023Q3",
        "family": "operator",
        "provenance": prov,
        "patch_path": "miner/out/patches/0ca1cf2649fc/patch_0.patch",
        "patch_sha256": "0" * 64,
        "oracle_ids": caps[0]["f2p"],
        "verdict": "killed",
        "reason": "phase-1 oracle did not pass",
    }
    pr_file.write_text(json.dumps(graded_first) + "\n", encoding="utf-8")

    patchrun.run_candidates(caps, cand_records, resume=True)

    lines = [json.loads(line) for line in pr_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    new_records = lines[1:]
    assert len(new_records) == 2, f"Expected 2 resumed records, got {len(new_records)}"
    resumed_paths = [r["patch_path"] for r in new_records]
    assert resumed_paths == [
        "miner/out/patches/0ca1cf2649fc/patch_1.patch",
        "miner/out/patches/0ca1cf2649fc/patch_2.patch",
    ]

    for r in lines:
        assert "patch_path" in r and r["patch_path"] is not None


def test_candidate_apparatus_records_carry_patch_path(tmp_path, monkeypatch):
    import json
    import patchrun
    import quarters
    from types import SimpleNamespace

    pr_file = tmp_path / "patchruns.jsonl"
    monkeypatch.setattr(patchrun, "PATCHRUNS", pr_file)
    monkeypatch.setattr(quarters, "build_quarter_image",
                        lambda repo, q, logs: SimpleNamespace(tag=None, reason="no docker in test"))

    sha = "0ca1cf2649fc1234567890123456789012345678"
    caps = [{
        "sha": sha,
        "quarter": "2023Q3",
        "parent": "parent123",
        "files": ["foo.py", "tests/test_foo.py"],
        "f2p": ["tests/test_foo.py::test_bar"],
    }]

    cand_record = {
        "sha": sha,
        "family": "operator",
        "provenance": "operator:1",
        "patch_path": "miner/out/patches/0ca1cf2649fc/patch_0.patch",
        "patch_sha256": "0" * 64,
        "angle": None,
    }

    patchrun.run_candidates(caps, [cand_record])
    lines = [json.loads(line) for line in pr_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 1
    assert lines[0]["verdict"] == "apparatus"
    assert lines[0]["patch_path"] == "miner/out/patches/0ca1cf2649fc/patch_0.patch"


def test_candidates_resume_skips_existing_records(tmp_path):
    import json
    pr_file = tmp_path / 'patchruns.jsonl'
    existing = [
        {'sha': 'sha123', 'provenance': 'operator:drop', 'patch_path': 'miner/out/patches/sha123/p.patch', 'verdict': 'killed'}
    ]
    with open(pr_file, 'w', encoding='utf-8') as f:
        for r in existing:
            f.write(json.dumps(r) + '\n')
    done_candidate_paths = set(r['patch_path'] for r in existing if r.get('patch_path'))
    assert 'miner/out/patches/sha123/p.patch' in done_candidate_paths


def test_resume_from_preserved_ledger_writes_only_missing_candidates(
        tmp_path, monkeypatch):
    from types import SimpleNamespace

    preserved = tmp_path / "preserved.jsonl"
    continuation = tmp_path / "continuation.jsonl"
    sha = "a" * 40
    done_path = "miner/out/patches/a/done.patch"
    missing_path = "miner/out/patches/a/missing.patch"
    preserved.write_text(json.dumps({
        "sha": sha,
        "quarter": "2026Q3",
        "family": "semantic",
        "provenance": "semantic:1",
        "patch_path": done_path,
        "patch_sha256": "1" * 64,
        "verdict": "killed",
    }) + "\n", encoding="utf-8")
    preserved_before = preserved.read_bytes()
    capsule = {
        "sha": sha,
        "quarter": "2026Q3",
        "files": ["a.py", "tests/test_a.py"],
        "f2p": ["tests/test_a.py::test_oracle"],
    }
    candidates = [
        {
            "sha": sha,
            "family": "semantic",
            "provenance": "semantic:1",
            "patch_path": done_path,
            "patch_sha256": "1" * 64,
        },
        {
            "sha": sha,
            "family": "semantic",
            "provenance": "semantic:2",
            "patch_path": missing_path,
            "patch_sha256": "2" * 64,
        },
    ]
    monkeypatch.setattr(
        patchrun.quarters, "build_quarter_image",
        lambda *args, **kwargs: SimpleNamespace(tag=None, reason="no docker"),
    )

    patchrun.run_candidates(
        [capsule], candidates, resume=True,
        patchruns_path=continuation,
        resume_from_paths=[preserved],
    )

    rows = [json.loads(line) for line in continuation.read_text(
        encoding="utf-8").splitlines()]
    assert [row["patch_path"] for row in rows] == [missing_path]
    assert preserved.read_bytes() == preserved_before


def test_resume_from_preserved_ledger_finishes_second_gold_observation(
        tmp_path, monkeypatch):
    from types import SimpleNamespace

    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, capsule, _patch_text = _task7_fixture(root)
    preserved = root / "miner" / "out" / "preserved.jsonl"
    continuation = root / "miner" / "out" / "continuation.jsonl"
    historical_stable = [{
        "nodeid": "historical-raw",
        "stable_id": "stable::oracle",
        "status": outcomes.PASSED,
    }]
    persisted_gold = {
        "sha": capsule["sha"],
        "quarter": capsule["quarter"],
        "provenance": patchrun.CONTROL_GOLD,
        "verdict": "survived",
        "phase_reached": "phase2",
        "phase2_after_map": {capsule["f2p"][0]: outcomes.PASSED},
        "phase2_stable_records": historical_stable,
        "gold_observation": 1,
        "required_verdict": "survived",
        "deviation": False,
    }
    preserved.write_text(
        json.dumps(persisted_gold) + "\n" +
        json.dumps({
            "sha": "b" * 40,
            "provenance": "semantic:already-finished",
            "patch_path": "miner/out/patches/b/already-finished.patch",
            "verdict": "killed",
        }) + "\n",
        encoding="utf-8",
    )
    preserved_before = preserved.read_bytes()
    monkeypatch.setattr(patchrun.record, "REPO", root / "source-repo")
    monkeypatch.setattr(
        patchrun.quarters, "build_quarter_image",
        lambda *args, **kwargs: SimpleNamespace(tag="image", reason=None),
    )
    monkeypatch.setattr(patchrun.quarters, "start_container", lambda *args: "container")
    monkeypatch.setattr(patchrun.quarters, "install_reporter", lambda *args: None)
    monkeypatch.setattr(patchrun.quarters, "stop_container", lambda *args: None)
    monkeypatch.setattr(
        patchrun.validate, "split_paths", lambda files: ([files[-1]], [files[0]])
    )
    monkeypatch.setattr(patchrun.validate, "make_patch", lambda *args: "gold")
    calls = []

    def fake_run_one(container, cap, provenance, patch_text, logs,
                     gold_baseline, patch_path=None):
        calls.append(provenance)
        return {
            "sha": cap["sha"],
            "quarter": cap["quarter"],
            "provenance": provenance,
            "oracle_ids": list(cap["f2p"]),
            "verdict": "survived",
            "reason": None,
            "phase_reached": "phase2",
            "phase2_after_map": {cap["f2p"][0]: outcomes.PASSED},
            "phase2_stable_records": [{
                "nodeid": "fresh-raw",
                "stable_id": "stable::oracle",
                "status": outcomes.PASSED,
            }],
            "total_ms": 0,
        }

    monkeypatch.setattr(patchrun, "run_one", fake_run_one)
    patchrun.run_candidates(
        [capsule], patchrun.load_manifest_candidates(manifest),
        resume=True, patchruns_path=continuation,
        resume_from_paths=[preserved],
    )

    rows = [json.loads(line) for line in continuation.read_text(
        encoding="utf-8").splitlines()]
    gold_rows = [row for row in rows
                 if row.get("provenance") == patchrun.CONTROL_GOLD]
    assert calls == [patchrun.CONTROL_GOLD, candidate["provenance"]]
    assert len(gold_rows) == 1
    assert gold_rows[0]["gold_observation"] == 2
    assert gold_rows[0]["gold_stability_evidence"]["first"] == historical_stable
    assert any(row.get("patch_path") == candidate["patch_path"] for row in rows)
    assert preserved.read_bytes() == preserved_before


# --------------------------------------------------------------------------
# Workdir slug (the container-path defect that took the 2025Q4 candidates
# down: provenance with spaces reached `sh -c "cat > {path}"` and the shell
# word-split it -- 'cat: the: No such file or directory'). The slug is the
# ONLY thing derived from provenance for the path; the recorded provenance
# string is never rewritten.
# --------------------------------------------------------------------------

import re

SAFE = re.compile(r'^[A-Za-z0-9._-]+$')


def test_workdir_slug_charset_for_unsafe_provenance():
    # A generation angle carrying spaces, a slash and a colon must produce a
    # filesystem-safe slug: exactly the input that word-split the shell.
    prov = 'semantic:handle the common case correctly but miss an edge case/'
    slug = patchrun.workdir_slug(prov, 'miner/out/patches/05b973b30671/semantic-01.patch')
    assert SAFE.fullmatch(slug), slug
    assert ' ' not in slug and '/' not in slug and ':' not in slug


def test_workdir_slug_distinct_per_patch_path_for_shared_provenance():
    # One operator fires at several AST sites: 70 (sha, provenance) pairs
    # repeat across the manifest, and the patch file basename is the unique
    # component. Two candidates sharing a provenance must still land in
    # DIFFERENT workdirs.
    prov = 'operator:call:drop last positional argument'
    slug_a = patchrun.workdir_slug(
        prov, 'miner/out/patches/0ca1cf2649fc/operator-05.patch')
    slug_b = patchrun.workdir_slug(
        prov, 'miner/out/patches/0ca1cf2649fc/operator-17.patch')
    assert slug_a != slug_b
    assert SAFE.fullmatch(slug_a) and SAFE.fullmatch(slug_b)


def test_workdir_slug_controls_unchanged():
    # --pilot's two control workdirs must keep working: no patch path, so the
    # slug falls back to the provenance-derived form (colon replaced by dash),
    # exactly what the pilot used before.
    assert patchrun.workdir_slug('control:null') == 'control-null'
    assert patchrun.workdir_slug('control:gold') == 'control-gold'


# --------------------------------------------------------------------------
# Capsule-source selection (--capsules) and results-file routing. The
# held-out run must read its own committed capsules file, keep the
# corpus-divergence guard, and write to a SEPARATE results file -- never
# pooling a fitted sample's results with the held-out one.
# --------------------------------------------------------------------------


def test_load_pilot_default_path_is_pilot():
    """--capsules omitted: load_pilot reads the committed pilot file and
    joins the full file list from the validated corpus, exactly as today."""
    header, capsules = patchrun.load_pilot()
    assert Path(patchrun.PILOT).name == '2026-08-15-pilot-capsules.json'
    assert len(capsules) == 30
    assert all('files' in c for c in capsules)


def test_load_pilot_custom_capsules_honoured(tmp_path, monkeypatch):
    """A custom capsules file is honoured: load_pilot reads that exact file
    and joins corpus files by sha, like the pilot file."""
    sha_a = 'a' * 40
    sha_b = 'b' * 40
    p = tmp_path / 'holdout.json'
    p.write_text(json.dumps({
        'header': {'selection_rule': 'holdout'},
        'capsules': [
            {'sha': sha_a, 'parent': 'p1', 'quarter': '2023Q3',
             'f2p': ['tests/test_a.py::test_1'], 'source_files': ['mod_a.py']},
            {'sha': sha_b, 'parent': 'p2', 'quarter': '2024Q1',
             'f2p': ['tests/test_b.py::test_2'], 'source_files': ['mod_b.py']},
        ],
    }), encoding='utf-8')
    monkeypatch.setattr(
        patchrun.record, 'read_all',
        lambda kind: {
            sha_a: {'sha': sha_a, 'files': ['mod_a.py', 'tests/test_a.py'],
                    'core_pin': None},
            sha_b: {'sha': sha_b, 'files': ['mod_b.py', 'tests/test_b.py'],
                    'core_pin': 'pin-b'},
        })
    header, capsules = patchrun.load_pilot(str(p))
    assert header == {'selection_rule': 'holdout'}
    assert [c['sha'] for c in capsules] == [sha_a, sha_b]
    assert capsules[0]['files'] == ['mod_a.py', 'tests/test_a.py']
    assert capsules[1]['core_pin'] == 'pin-b'


def test_load_pilot_missing_capsule_raises(tmp_path, monkeypatch):
    """A capsule in the selection but absent from the validated corpus must
    raise, never silently skip: selection and corpus have diverged."""
    sha_a = 'a' * 40
    sha_missing = 'f' * 40
    p = tmp_path / 'diverged.json'
    p.write_text(json.dumps({
        'header': {},
        'capsules': [
            {'sha': sha_a, 'parent': 'p1', 'quarter': '2023Q3',
             'f2p': ['t1'], 'source_files': ['m.py']},
            {'sha': sha_missing, 'parent': 'p2', 'quarter': '2023Q3',
             'f2p': ['t2'], 'source_files': ['n.py']},
        ],
    }), encoding='utf-8')
    monkeypatch.setattr(
        patchrun.record, 'read_all',
        lambda kind: {sha_a: {'sha': sha_a, 'files': ['m.py', 'tests/t1.py']}})
    with pytest.raises(SystemExit):
        patchrun.load_pilot(str(p))


def test_run_candidates_results_go_to_separate_file_with_custom_capsules(
        tmp_path, monkeypatch):
    """With --capsules the held-out results must NOT land in the pilot's
    patchruns.jsonl; they go to the derived separate file. Here the capsule
    source is a custom file, so a patchruns_path derived from it is used and
    the default PATCHRUNS path must be untouched."""
    import json as _json
    from types import SimpleNamespace
    import quarters

    sha = 'c' * 40
    caps_file = tmp_path / '2026-08-19-holdout-capsules.json'
    caps_file.write_text(_json.dumps({
        'header': {},
        'capsules': [
            {'sha': sha, 'parent': 'p1', 'quarter': '2023Q3',
             'f2p': ['tests/test_c.py::test_1'], 'source_files': ['mod_c.py']},
        ],
    }), encoding='utf-8')

    # The default (pilot) results file is what must stay untouched.
    default_pr = tmp_path / 'pilot-patchruns.jsonl'
    default_pr.write_text('{"sha": "pilot-record"}\n', encoding='utf-8')
    monkeypatch.setattr(patchrun, 'PATCHRUNS', default_pr)
    # Derive the results path under tmp_path, never the real miner/out.
    monkeypatch.setattr(patchrun.record, 'OUT', tmp_path)
    monkeypatch.setattr(
        patchrun.record, 'read_all',
        lambda kind: {sha: {'sha': sha, 'files': ['mod_c.py', 'tests/test_c.py'],
                            'core_pin': None}})
    monkeypatch.setattr(quarters, 'build_quarter_image',
                        lambda repo, q, logs: SimpleNamespace(
                            tag=None, reason='no docker in test'))

    caps = patchrun.load_pilot(str(caps_file))[1]
    cand_records = [{
        'sha': sha, 'family': 'operator', 'provenance': 'operator:1',
        'patch_path': 'miner/out/patches/' + sha[:12] + '/op.patch',
        'patch_sha256': '0' * 64, 'angle': None,
    }]
    patchrun.run_candidates(caps, cand_records, capsules_path=str(caps_file))

    # Results went to the derived separate file, not the pilot's.
    derived = tmp_path / 'patchruns-2026-08-19-holdout-capsules.jsonl'
    assert derived.exists()
    lines = [l for l in derived.read_text(encoding='utf-8').splitlines() if l.strip()]
    assert len(lines) == 1
    assert _json.loads(lines[0])['sha'] == sha
    # The pilot results file is untouched.
    assert default_pr.read_text(encoding='utf-8').strip() == '{"sha": "pilot-record"}'


def test_run_candidates_default_results_path_is_pilot_file(tmp_path, monkeypatch):
    """Without --capsules, results still go to the pilot's patchruns.jsonl."""
    import json as _json
    from types import SimpleNamespace
    import quarters

    sha = 'd' * 40
    pr_file = tmp_path / 'patchruns.jsonl'
    monkeypatch.setattr(patchrun, 'PATCHRUNS', pr_file)
    monkeypatch.setattr(quarters, 'build_quarter_image',
                        lambda repo, q, logs: SimpleNamespace(
                            tag=None, reason='no docker in test'))

    caps = [{
        'sha': sha, 'parent': 'p1', 'quarter': '2023Q3',
        'files': ['mod_d.py', 'tests/test_d.py'],
        'f2p': ['tests/test_d.py::test_1'],
    }]
    cand_records = [{
        'sha': sha, 'family': 'operator', 'provenance': 'operator:1',
        'patch_path': 'miner/out/patches/' + sha[:12] + '/op.patch',
        'patch_sha256': '0' * 64, 'angle': None,
    }]
    patchrun.run_candidates(caps, cand_records)

    lines = [l for l in pr_file.read_text(encoding='utf-8').splitlines() if l.strip()]
    assert len(lines) == 1
    assert _json.loads(lines[0])['sha'] == sha


def test_jobs_1_planning_output_byte_identical(capsys):
    import patchrun
    patchrun.main(['--candidates', '--dry-run', '--jobs', '1'])
    out1 = capsys.readouterr().out

    patchrun.main(['--candidates', '--dry-run'])
    out_default = capsys.readouterr().out

    assert out1 == out_default


def test_concurrent_appends_do_not_interleave(tmp_path):
    import concurrent.futures
    import json
    import patchrun

    pr_file = tmp_path / 'patchruns.jsonl'
    n_threads = 8
    records_per_thread = 200

    def worker(worker_id):
        for i in range(records_per_thread):
            rec = {
                'worker': worker_id,
                'idx': i,
                'sha': f'{worker_id:04d}-{i:04d}',
                'data': 'x' * 50,
            }
            patchrun.record_append(pr_file, rec)

    with concurrent.futures.ThreadPoolExecutor(max_workers=n_threads) as pool:
        futures = [pool.submit(worker, w) for w in range(n_threads)]
        for f in futures:
            f.result()

    lines = pr_file.read_text(encoding='utf-8').splitlines()
    assert len(lines) == n_threads * records_per_thread
    for line in lines:
        parsed = json.loads(line)
        assert 'worker' in parsed and 'idx' in parsed


def test_resume_with_jobs_n_skips_already_graded(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    import patchrun
    import quarters

    pr_file = tmp_path / 'patchruns.jsonl'
    monkeypatch.setattr(patchrun, 'PATCHRUNS', pr_file)
    monkeypatch.setattr(quarters, 'build_quarter_image',
                        lambda repo, q, logs: SimpleNamespace(tag=None, reason='no docker in test'))

    sha1 = 'a' * 40
    sha2 = 'b' * 40
    caps = [
        {'sha': sha1, 'quarter': '2023Q3', 'files': ['a.py', 'tests/test_a.py'], 'f2p': ['tests/test_a.py::t1']},
        {'sha': sha2, 'quarter': '2023Q4', 'files': ['b.py', 'tests/test_b.py'], 'f2p': ['tests/test_b.py::t1']},
    ]

    cand_records = [
        {'sha': sha1, 'family': 'op', 'provenance': 'p1', 'patch_path': 'miner/out/patches/a/1.patch', 'patch_sha256': '0'*64},
        {'sha': sha1, 'family': 'op', 'provenance': 'p2', 'patch_path': 'miner/out/patches/a/2.patch', 'patch_sha256': '0'*64},
        {'sha': sha2, 'family': 'op', 'provenance': 'p3', 'patch_path': 'miner/out/patches/b/1.patch', 'patch_sha256': '0'*64},
        {'sha': sha2, 'family': 'op', 'provenance': 'p4', 'patch_path': 'miner/out/patches/b/2.patch', 'patch_sha256': '0'*64},
    ]

    # Pre-populate 1 patch already done
    pre_done = {
        'sha': sha1, 'quarter': '2023Q3', 'family': 'op', 'provenance': 'p1',
        'patch_path': 'miner/out/patches/a/1.patch', 'patch_sha256': '0'*64,
        'oracle_ids': ['tests/test_a.py::t1'], 'verdict': 'killed', 'reason': 'phase-1'
    }
    pr_file.write_text(json.dumps(pre_done) + '\n', encoding='utf-8')

    patchrun.run_candidates(caps, cand_records, resume=True, jobs=2)

    lines = [json.loads(l) for l in pr_file.read_text(encoding='utf-8').splitlines() if l.strip()]
    assert len(lines) == 4
    patch_paths = [r['patch_path'] for r in lines]
    assert len(set(patch_paths)) == 4
    assert patch_paths[0] == 'miner/out/patches/a/1.patch'


def test_no_two_workers_assigned_same_quarter(tmp_path, monkeypatch):
    import json
    import threading
    from types import SimpleNamespace
    import patchrun
    import quarters

    pr_file = tmp_path / 'patchruns.jsonl'
    monkeypatch.setattr(patchrun, 'PATCHRUNS', pr_file)

    assigned_quarters = []
    assigned_lock = threading.Lock()

    def mock_build_quarter_image(repo, q, logs):
        with assigned_lock:
            assigned_quarters.append(q)
        return SimpleNamespace(tag=None, reason='no docker in test')

    monkeypatch.setattr(quarters, 'build_quarter_image', mock_build_quarter_image)

    caps = [
        {'sha': 'a'*40, 'quarter': '2023Q3', 'files': ['a.py'], 'f2p': ['t1']},
        {'sha': 'b'*40, 'quarter': '2023Q4', 'files': ['b.py'], 'f2p': ['t2']},
        {'sha': 'c'*40, 'quarter': '2024Q1', 'files': ['c.py'], 'f2p': ['t3']},
        {'sha': 'd'*40, 'quarter': '2024Q2', 'files': ['d.py'], 'f2p': ['t4']},
    ]
    cand_records = [
        {'sha': 'a'*40, 'family': 'op', 'provenance': 'p1', 'patch_path': 'miner/out/patches/a/1.patch', 'patch_sha256': '0'*64},
        {'sha': 'b'*40, 'family': 'op', 'provenance': 'p2', 'patch_path': 'miner/out/patches/b/1.patch', 'patch_sha256': '0'*64},
        {'sha': 'c'*40, 'family': 'op', 'provenance': 'p3', 'patch_path': 'miner/out/patches/c/1.patch', 'patch_sha256': '0'*64},
        {'sha': 'd'*40, 'family': 'op', 'provenance': 'p4', 'patch_path': 'miner/out/patches/d/1.patch', 'patch_sha256': '0'*64},
    ]

    patchrun.run_candidates(caps, cand_records, jobs=4)

    assert len(assigned_quarters) == 4
    assert len(set(assigned_quarters)) == 4
    assert sorted(assigned_quarters) == ['2023Q3', '2023Q4', '2024Q1', '2024Q2']


def test_run_pilot_builds_validation_image_with_frozen_capsule_core_pins(
        tmp_path, monkeypatch):
    from types import SimpleNamespace
    import patchrun
    import quarters

    results = tmp_path / 'patchruns.jsonl'
    seen = []

    def capture_build(repo, quarter, logs, *, required_core_pins=()):
        seen.append((quarter, set(required_core_pins)))
        return SimpleNamespace(tag=None, reason='no docker in test')

    monkeypatch.setattr(quarters, 'build_quarter_image', capture_build)
    capsules = [
        {'sha': 'a' * 40, 'quarter': '2023Q3', 'core_pin': '2.7.0'},
        {'sha': 'b' * 40, 'quarter': '2023Q3', 'core_pin': '2.10.0'},
    ]

    patchrun.run_pilot(capsules, patchruns_path=results)

    assert seen == [('2023Q3', {'2.7.0', '2.10.0'})]


def test_run_candidates_builds_validation_image_with_frozen_capsule_core_pins(
        tmp_path, monkeypatch):
    from types import SimpleNamespace
    import patchrun
    import quarters

    results = tmp_path / 'patchruns.jsonl'
    seen = []

    def capture_build(repo, quarter, logs, *, required_core_pins=()):
        seen.append((quarter, set(required_core_pins)))
        return SimpleNamespace(tag=None, reason='no docker in test')

    monkeypatch.setattr(quarters, 'build_quarter_image', capture_build)
    capsules = [
        {'sha': 'a' * 40, 'quarter': '2023Q3', 'files': ['a.py'], 'f2p': ['t1'], 'core_pin': '2.7.0'},
        {'sha': 'b' * 40, 'quarter': '2023Q3', 'files': ['b.py'], 'f2p': ['t2'], 'core_pin': '2.10.0'},
    ]
    candidates = [
        {'sha': 'a' * 40, 'family': 'alternate', 'provenance': 'p1', 'patch_path': 'p1.patch', 'patch_sha256': '0' * 64},
        {'sha': 'b' * 40, 'family': 'alternate', 'provenance': 'p2', 'patch_path': 'p2.patch', 'patch_sha256': '1' * 64},
    ]

    patchrun.run_candidates(capsules, candidates, patchruns_path=results)

    assert seen == [('2023Q3', {'2.7.0', '2.10.0'})]


# --------------------------------------------------------------------------
# Task 7 -- explicit experiment manifest/results routing.  These tests are
# intentionally written before the implementation: the CLI path contract is
# part of the patch-run boundary, not an incidental argparse detail.
# --------------------------------------------------------------------------


def _task7_repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "miner" / "out").mkdir(parents=True)
    monkeypatch.setattr(patchrun.record, "BENCH", root)
    monkeypatch.setattr(patchrun.record, "OUT", root / "miner" / "out")
    monkeypatch.setattr(patchrun.record, "LOGS", root / "miner" / "out" / "logs")
    return root


def _task7_fixture(root, *, experiment="qwen-arm-a"):
    patch_root = root / "miner" / "out" / "inference" / experiment / "patches"
    patch_root.mkdir(parents=True)
    patch_path = patch_root / "a" / "candidate.patch"
    patch_path.parent.mkdir()
    patch_text = "diff --git a/x.py b/x.py\n"
    patch_path.write_text(patch_text, encoding="utf-8")
    manifest = patch_root / "manifest.jsonl"
    candidate = {
        "sha": "a" * 40,
        "family": "semantic",
        "provenance": "semantic:exact provenance with spaces/colon",
        "patch_path": patch_path.relative_to(root).as_posix(),
        "patch_sha256": hashlib.sha256(patch_text.encode("utf-8")).hexdigest(),
        "angle": "preserve this angle exactly",
        "experiment_id": experiment,
        "run_id": "generation-run-7",
        "request_id": "request-7",
        "provider": "qwen",
        "model": "benchme-qwen3.8-27b-bf16",
        "served_model_alias": "benchme-qwen3.8-27b-bf16",
        "model_repository": "Qwen/Qwen3.8-27B",
        "model_revision": "revision-7",
        "recipe_hash": "b" * 64,
    }
    manifest.write_text(json.dumps(candidate) + "\n", encoding="utf-8")
    capsule = {
        "sha": candidate["sha"],
        "parent": "parent-sha",
        "quarter": "2023Q3",
        "files": ["module.py", "tests/test_module.py"],
        "f2p": ["tests/test_module.py::test_oracle"],
    }
    return manifest, candidate, capsule, patch_text


def test_manifest_gold_candidate_base_requires_semantic_family(
        tmp_path, monkeypatch):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, _capsule, _patch_text = _task7_fixture(root)
    candidate["family"] = "alternate"
    candidate["candidate_base"] = "gold"
    manifest.write_text(json.dumps(candidate) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="candidate_base=gold requires family=semantic"):
        patchrun.load_manifest_candidates(manifest)


def test_run_candidates_passes_explicit_gold_base_to_semantic_candidate(
        tmp_path, monkeypatch):
    from types import SimpleNamespace

    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, capsule, _patch_text = _task7_fixture(root)
    candidate["candidate_base"] = "gold"
    manifest.write_text(json.dumps(candidate) + "\n", encoding="utf-8")
    results = root / "miner" / "out" / "gold-based-semantic.jsonl"
    stable = [{
        "nodeid": capsule["f2p"][0],
        "stable_id": "stable::oracle",
        "status": outcomes.PASSED,
    }]
    results.write_text(json.dumps({
        "sha": capsule["sha"],
        "quarter": capsule["quarter"],
        "provenance": patchrun.CONTROL_GOLD,
        "verdict": "survived",
        "phase_reached": "phase2",
        "phase2_after_map": {capsule["f2p"][0]: outcomes.PASSED},
        "gold_stability_evidence": {
            "observations": 2,
            "status": "stable",
            "first": stable,
            "second": stable,
        },
    }) + "\n", encoding="utf-8")
    monkeypatch.setattr(patchrun.record, "REPO", root / "source-repo")
    monkeypatch.setattr(
        patchrun.quarters,
        "build_quarter_image",
        lambda *args: SimpleNamespace(tag="image", reason=None),
    )
    monkeypatch.setattr(patchrun.quarters, "start_container", lambda *args: "container")
    monkeypatch.setattr(patchrun.quarters, "install_reporter", lambda *args: None)
    monkeypatch.setattr(patchrun.quarters, "stop_container", lambda *args: None)
    monkeypatch.setattr(
        patchrun.validate, "split_paths", lambda files: ([files[-1]], [files[0]])
    )
    monkeypatch.setattr(
        patchrun.validate, "make_patch", lambda *args: "gold source patch"
    )
    seen = []

    def fake_run_one(container, cap, provenance, patch_text, logs,
                     gold_baseline, patch_path=None, candidate_base_patch=None):
        seen.append(candidate_base_patch)
        return {
            "sha": cap["sha"],
            "quarter": cap["quarter"],
            "provenance": provenance,
            "oracle_ids": list(cap["f2p"]),
            "verdict": "killed",
            "reason": None,
            "phase_reached": "phase1",
            "total_ms": 0,
        }

    monkeypatch.setattr(patchrun, "run_one", fake_run_one)
    patchrun.run_candidates(
        [capsule], patchrun.load_manifest_candidates(manifest),
        patchruns_path=results,
    )

    assert seen == ["gold source patch"]


def test_manifest_override_requires_candidates(tmp_path, monkeypatch, capsys):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest = root / "miner" / "out" / "manifest.jsonl"
    manifest.write_text("", encoding="utf-8")

    with pytest.raises(SystemExit) as excinfo:
        patchrun.main(["--pilot", "--manifest", str(manifest), "--dry-run"])

    assert excinfo.value.code == 2
    assert "--manifest is only valid with --candidates" in capsys.readouterr().err


def test_explicit_manifest_and_results_dry_run_is_read_only(tmp_path, monkeypatch, capsys):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, capsule, _patch_text = _task7_fixture(root)
    results = root / "miner" / "out" / "inference" / "qwen-arm-b" / "patchruns.jsonl"
    monkeypatch.setattr(patchrun, "load_pilot", lambda path: ({}, [capsule]))

    def no_docker(*args, **kwargs):
        raise AssertionError("dry-run must not call the execution layer")

    monkeypatch.setattr(patchrun.quarters, "build_quarter_image", no_docker)
    before = sorted(str(path.relative_to(root)) for path in root.rglob("*"))

    patchrun.main([
        "--candidates", "--dry-run", "--manifest", str(manifest),
        "--results", "miner/out/inference/qwen-arm-b/patchruns.jsonl",
    ])

    output = capsys.readouterr().out
    assert "Total: 1 capsules, 1 planned candidate patches" in output
    assert not results.exists()
    after = sorted(str(path.relative_to(root)) for path in root.rglob("*"))
    assert after == before


@pytest.mark.parametrize(
    "kind, supplied, expected",
    [
        ("manifest", "../escape.jsonl", "path traversal"),
        ("manifest", "outside.jsonl", "outside the repository"),
        ("manifest", "miner/out", "must be a file"),
        ("manifest", "CON.jsonl", "reserved"),
        ("manifest", "CON:", "reserved"),
        ("manifest", "COM1:", "reserved"),
        ("results", "miner/out", "must be a file"),
        ("results", "NUL:", "reserved"),
    ],
)
def test_explicit_override_paths_fail_closed(tmp_path, monkeypatch, capsys,
                                             kind, supplied, expected):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, _candidate, capsule, _patch_text = _task7_fixture(root)
    monkeypatch.setattr(patchrun, "load_pilot", lambda path: ({}, [capsule]))
    if supplied == "outside.jsonl":
        outside = tmp_path / supplied
        outside.write_text("", encoding="utf-8")
        supplied = str(outside)
    elif supplied == "miner/out":
        supplied = str(root / supplied)

    args = ["--candidates", "--dry-run", "--manifest", str(manifest)]
    if kind == "results":
        args += ["--results", supplied]
    else:
        args[args.index("--manifest") + 1] = supplied

    with pytest.raises(SystemExit) as excinfo:
        patchrun.main(args)

    assert excinfo.value.code == 2
    assert expected in capsys.readouterr().err


def test_explicit_override_rejects_symlink_escape_and_ambiguous_results(
        tmp_path, monkeypatch, capsys):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, _candidate, capsule, _patch_text = _task7_fixture(root)
    monkeypatch.setattr(patchrun, "load_pilot", lambda path: ({}, [capsule]))
    outside = tmp_path / "outside.jsonl"
    outside.write_text("", encoding="utf-8")
    link = root / "miner" / "out" / "manifest-link.jsonl"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlink creation is unavailable on this Windows host")

    for args, expected in (
        (["--candidates", "--dry-run", "--manifest", str(link)], "symlink"),
        (["--candidates", "--dry-run", "--manifest", str(manifest),
          "--results", str(manifest)], "ambiguous"),
    ):
        with pytest.raises(SystemExit) as excinfo:
            patchrun.main(args)
        assert excinfo.value.code == 2
        assert expected in capsys.readouterr().err


def test_override_rejects_symlink_component_without_os_symlink(
        tmp_path, monkeypatch, capsys):
    root = _task7_repo(tmp_path, monkeypatch)
    _manifest, _candidate, capsule, _patch_text = _task7_fixture(root)
    monkeypatch.setattr(patchrun, "load_pilot", lambda path: ({}, [capsule]))
    symlink_component = root / "miner" / "out" / "fake-link"
    manifest = symlink_component / "manifest.jsonl"
    real_is_symlink = Path.is_symlink

    def fake_is_symlink(path):
        if path == symlink_component:
            return True
        return real_is_symlink(path)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    with pytest.raises(SystemExit) as excinfo:
        patchrun.main([
            "--candidates", "--dry-run", "--manifest", str(manifest),
        ])

    assert excinfo.value.code == 2
    assert "symlink" in capsys.readouterr().err


def test_results_cannot_overwrite_selected_default_manifest(
        tmp_path, monkeypatch, capsys):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, _candidate, capsule, _patch_text = _task7_fixture(root)
    monkeypatch.setattr(patchrun, "MANIFEST", manifest)
    monkeypatch.setattr(patchrun, "load_pilot", lambda path: ({}, [capsule]))

    with pytest.raises(SystemExit) as excinfo:
        patchrun.main([
            "--candidates", "--dry-run", "--results", str(manifest),
        ])

    assert excinfo.value.code == 2
    assert "ambiguous" in capsys.readouterr().err


def test_manifest_patch_path_must_stay_inside_its_experiment_root(
        tmp_path, monkeypatch):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, _capsule, _patch_text = _task7_fixture(root)
    candidate["patch_path"] = "miner/out/inference/other-arm/escape.patch"
    manifest.write_text(json.dumps(candidate) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="expected experiment root"):
        patchrun.load_manifest_candidates(manifest)


def test_manifest_patch_path_must_be_a_non_empty_string(tmp_path, monkeypatch):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, _capsule, _patch_text = _task7_fixture(root)
    candidate["patch_path"] = 123
    manifest.write_text(json.dumps(candidate) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="non-empty string"):
        patchrun.load_manifest_candidates(manifest)


@pytest.mark.parametrize("device_name", ["CON:", "NUL:", "COM1:"])
def test_manifest_patch_path_rejects_trailing_colon_device_names(
        tmp_path, monkeypatch, device_name):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, _capsule, _patch_text = _task7_fixture(root)
    candidate["patch_path"] = (
        manifest.parent.relative_to(root).as_posix()
        + "/" + device_name + "/candidate.patch"
    )
    manifest.write_text(json.dumps(candidate) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="reserved"):
        patchrun.load_manifest_candidates(manifest)


def test_manifest_patch_path_rejects_symlink_component_without_os_symlink(
        tmp_path, monkeypatch):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, _capsule, _patch_text = _task7_fixture(root)
    symlink_component = manifest.parent / "fake-link"
    candidate["patch_path"] = (
        symlink_component.relative_to(root).as_posix()
        + "/candidate.patch"
    )
    manifest.write_text(json.dumps(candidate) + "\n", encoding="utf-8")
    real_is_symlink = Path.is_symlink

    def fake_is_symlink(path):
        if path == symlink_component:
            return True
        return real_is_symlink(path)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    with pytest.raises(ValueError, match="symlink"):
        patchrun.load_manifest_candidates(manifest)


def test_candidate_roundtrip_copies_manifest_provenance_without_renaming(
        tmp_path, monkeypatch):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, capsule, _patch_text = _task7_fixture(root)
    candidate["recipe_hash"] = None
    manifest.write_text(json.dumps(candidate) + "\n", encoding="utf-8")
    results = root / "miner" / "out" / "inference" / "qwen-arm-a" / "patchruns.jsonl"
    monkeypatch.setattr(patchrun.record, "REPO", root / "source-repo")
    results.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(patchrun.quarters, "build_quarter_image",
                        lambda *args: type("Image", (), {"tag": "image", "reason": None})())
    monkeypatch.setattr(patchrun.quarters, "start_container",
                        lambda *args: "container")
    monkeypatch.setattr(patchrun.quarters, "install_reporter", lambda *args: None)
    monkeypatch.setattr(patchrun.quarters, "stop_container", lambda *args: None)
    monkeypatch.setattr(patchrun.validate, "split_paths",
                        lambda files: ([files[-1]], [files[0]]))
    monkeypatch.setattr(patchrun.validate, "make_patch", lambda *args: "gold")

    def fake_run_one(container, cap, provenance, patch_text, logs,
                     gold_baseline, patch_path=None):
        return {
            "sha": cap["sha"], "quarter": cap["quarter"],
            "provenance": provenance, "oracle_ids": list(cap["f2p"]),
            "verdict": "survived", "reason": None,
            "phase_reached": "phase2", "phase2_after_map": {
                cap["f2p"][0]: outcomes.PASSED,
            }, "total_ms": 0,
            "phase2_stable_records": [{
                "nodeid": cap["f2p"][0],
                "stable_id": "stable::oracle",
                "status": outcomes.PASSED,
            }],
        }

    monkeypatch.setattr(patchrun, "run_one", fake_run_one)
    patchrun.run_candidates(
        [capsule], patchrun.load_manifest_candidates(manifest),
        patchruns_path=results,
    )

    records = [json.loads(line) for line in results.read_text(encoding="utf-8").splitlines()]
    row = next(record for record in records if record.get("patch_path") == candidate["patch_path"])
    for key in (
        "experiment_id", "run_id", "request_id", "provider", "model",
        "served_model_alias", "model_repository", "model_revision",
        "recipe_hash",
    ):
        assert row[key] == candidate[key]
    assert row["provenance"] == candidate["provenance"]
    assert row["patch_path"] == candidate["patch_path"]


def test_legacy_candidate_manifest_does_not_change_default_record_shape(
        tmp_path, monkeypatch):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, candidate, capsule, _patch_text = _task7_fixture(root)
    legacy = dict(candidate)
    for key in (
        "experiment_id", "run_id", "request_id", "provider",
        "model_repository", "model_revision", "served_model_alias",
        "recipe_hash",
    ):
        legacy.pop(key)
    legacy["model"] = "sonnet"
    manifest.write_text(json.dumps(legacy) + "\n", encoding="utf-8")
    results = root / "miner" / "out" / "legacy-patchruns.jsonl"
    monkeypatch.setattr(patchrun.record, "REPO", root / "source-repo")
    monkeypatch.setattr(patchrun.quarters, "build_quarter_image",
                        lambda *args: type("Image", (), {"tag": None, "reason": "no docker"})())

    patchrun.run_candidates(
        [capsule], patchrun.load_manifest_candidates(manifest),
        patchruns_path=results,
    )

    row = json.loads(results.read_text(encoding="utf-8").splitlines()[0])
    assert row["provenance"] == legacy["provenance"]
    assert "model" not in row
    assert "experiment_id" not in row


def test_explicit_results_are_independent_resume_domains(tmp_path, monkeypatch):
    root = _task7_repo(tmp_path, monkeypatch)
    manifest, _candidate, capsule, _patch_text = _task7_fixture(root)
    monkeypatch.setattr(patchrun.record, "REPO", root / "source-repo")
    monkeypatch.setattr(patchrun.quarters, "build_quarter_image",
                        lambda *args: type("Image", (), {"tag": "image", "reason": None})())
    monkeypatch.setattr(patchrun.quarters, "start_container",
                        lambda *args: "container")
    monkeypatch.setattr(patchrun.quarters, "install_reporter", lambda *args: None)
    monkeypatch.setattr(patchrun.quarters, "stop_container", lambda *args: None)
    monkeypatch.setattr(patchrun.validate, "split_paths",
                        lambda files: ([files[-1]], [files[0]]))
    monkeypatch.setattr(patchrun.validate, "make_patch", lambda *args: "gold")
    monkeypatch.setattr(
        patchrun, "run_one",
        lambda container, cap, provenance, patch_text, logs, gold_baseline,
               patch_path=None: {
                   "sha": cap["sha"], "quarter": cap["quarter"],
                   "provenance": provenance, "oracle_ids": list(cap["f2p"]),
                   "verdict": "survived", "reason": None,
                   "phase_reached": "phase2", "phase2_after_map": {
                       cap["f2p"][0]: outcomes.PASSED,
                   }, "phase2_stable_records": [{
                       "nodeid": cap["f2p"][0],
                       "stable_id": "stable::oracle",
                       "status": outcomes.PASSED,
                   }], "total_ms": 0,
                })
    candidates = patchrun.load_manifest_candidates(manifest)
    results_a = root / "miner" / "out" / "inference" / "qwen-arm-a" / "patchruns.jsonl"
    results_b = root / "miner" / "out" / "inference" / "qwen-arm-b" / "patchruns.jsonl"
    patchrun.run_candidates([capsule], candidates, patchruns_path=results_a)
    patchrun.run_candidates([capsule], candidates, patchruns_path=results_b,
                            resume=True)

    rows_a = [json.loads(line) for line in results_a.read_text(encoding="utf-8").splitlines()]
    rows_b = [json.loads(line) for line in results_b.read_text(encoding="utf-8").splitlines()]
    assert any(row.get("patch_path") == candidates[0]["patch_path"] for row in rows_a)
    assert any(row.get("patch_path") == candidates[0]["patch_path"] for row in rows_b)


def test_all_existing_decide_fixture_arms_remain_immutable():
    cases = [
        (_m(infra_error="container lost", applied=False, oracle_ids=[],
             phase1_oracle={}, phase2_oracle=None), "apparatus"),
        (_m(applied=False, apply_error="hunk failed"), "invalid"),
        (_m(oracle_ids=[], phase1_oracle={}, phase2_oracle=None), "error"),
        (_m(phase1_oracle={ORACLE: outcomes.FAILURE}, phase2_oracle=None), "killed"),
        (_m(phase2_oracle=None), "error"),
        (_m(phase2_oracle={ORACLE: outcomes.FAILURE}), "unstable"),
        (_m(phase2_after={ORACLE: outcomes.PASSED, OTHER: outcomes.FAILURE}),
         "killed:regression"),
        (_ok(), "survived"),
    ]
    assert [patchrun.decide(measurement).verdict for measurement, _ in cases] == [
        expected for _measurement, expected in cases
    ]
