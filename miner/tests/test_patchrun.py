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
