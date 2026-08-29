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

# ---------------------------------------------------------------------------
# The container half. Everything above stays pure: the guard test reads this
# module's source and fails if `decide` gains an I/O import, so the driver's
# imports sit below it and are used only here.
# ---------------------------------------------------------------------------
import argparse
import concurrent.futures
import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

import quarters
import record
import runner
import validate
from miner.pytest_identity import (
    StableStatusMap,
    UnstableTestIdentity,
    stable_status_map,
)

PILOT = (Path(__file__).resolve().parents[1] / 'docs' / 'miner'
         / '2026-08-15-pilot-capsules.json')
PATCHRUNS = record.OUT / 'patchruns.jsonl'
MANIFEST = record.OUT / 'patches' / 'manifest.jsonl'

_WINDOWS_DEVICE_NAMES = {
    'CON', 'PRN', 'AUX', 'NUL',
    *(f'COM{i}' for i in range(1, 10)),
    *(f'LPT{i}' for i in range(1, 10)),
}
_CANDIDATE_PROVENANCE_FIELDS = (
    'experiment_id', 'run_id', 'request_id', 'provider',
    'model_repository', 'model_revision', 'served_model_alias',
    'recipe_hash', 'candidate_base', 'candidate_base_revision',
    'source_patch_path',
    'source_patch_sha256', 'patch_adapter', 'patch_adapter_paths',
    'patch_adapter_blocks',
)

record_lock = threading.Lock()
gold_lock = threading.Lock()


def compare_gold_stability(first, second):
    """Return the first GOLD baseline or fail closed before patch verdicts.

    Raw node IDs are deliberately not compared: they remain selectors and
    evidence, while the stable collection identity and its status/multiplicity
    determine whether the two GOLD observations are comparable.
    """
    try:
        if not first or not second:
            return "apparatus:unstable_test_identity"
        first_map = (first if isinstance(first, StableStatusMap)
                     else stable_status_map(first))
        second_map = (second if isinstance(second, StableStatusMap)
                      else stable_status_map(second))
        if len(first_map) != len(second_map):
            raise UnstableTestIdentity(
                "stable identity cardinality changed between GOLD runs")
        if first_map.statuses != second_map.statuses:
            raise UnstableTestIdentity(
                "stable identity status changed between GOLD runs")
        if first_map.multiplicity != second_map.multiplicity:
            raise UnstableTestIdentity(
                "stable identity multiplicity changed between GOLD runs")
        return first_map
    except (UnstableTestIdentity, TypeError, ValueError):
        return "apparatus:unstable_test_identity"


def _stable_report_records(container, workdir, phase, status_map):
    """Preserve reporter evidence and attach stable IDs to collapsed statuses."""
    report_path = "/tmp/benchme-{}-{}.jsonl".format(
        phase, workdir.rsplit("/", 1)[-1])
    raw_result = quarters.exec_in(container, ["cat", report_path])
    if raw_result.returncode != 0:
        return [], []
    raw_records = []
    try:
        for line in raw_result.stdout.splitlines():
            if line.strip():
                value = json.loads(line)
                if not isinstance(value, dict):
                    return [], []
                raw_records.append(value)
    except (json.JSONDecodeError, TypeError):
        return [], []
    stable_by_nodeid = {
        row.get("nodeid"): row.get("stable_id")
        for row in raw_records
        if row.get("kind") == "test" and isinstance(row.get("nodeid"), str)
    }
    stable_records = [
        {"nodeid": nodeid, "stable_id": stable_by_nodeid.get(nodeid),
         "status": status}
        for nodeid, status in status_map.items()
    ]
    return stable_records, raw_records


def record_append(path, rec):
    with record_lock:
        record.append(path, rec)


def _repo_root():
    return Path(record.BENCH).resolve()


def _raw_path_parts(value):
    """Return path components using both native and Windows separators."""
    return [part for part in str(value).replace('\\', '/').split('/')
            if part]


def _reserved_component(component):
    stem = component.rstrip(' .:').split('.', 1)[0].upper()
    return stem in _WINDOWS_DEVICE_NAMES


def _safe_repo_file(value, role, *, must_exist):
    """Resolve one user-supplied file path inside the repository.

    Explicit CLI paths may be repository-relative or absolute-inside.  They
    may not contain ``..`` components, reserved Windows device names, or any
    symlink component.  Existing targets must be regular files; a missing
    results target is allowed so append-only creation remains lazy.
    """
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise ValueError(f'{role} path must be a non-empty file path')
    raw = str(value)
    parts = _raw_path_parts(raw)
    if '..' in parts:
        raise ValueError(f'{role} path traversal is not allowed: {raw}')
    if any(_reserved_component(part) for part in parts):
        raise ValueError(f'{role} path uses a reserved Windows device name: {raw}')

    native = Path(raw)
    windows = PureWindowsPath(raw)
    if native.is_absolute():
        target = native
    elif windows.is_absolute() or windows.drive:
        raise ValueError(f'{role} path is outside the repository root: {raw}')
    else:
        target = _repo_root() / native

    root = _repo_root()
    try:
        relative = target.relative_to(root)
    except ValueError as exc:
        raise ValueError(f'{role} path is outside the repository root: {raw}') from exc

    probe = root
    for part in relative.parts:
        probe = probe / part
        if probe.is_symlink():
            raise ValueError(f'{role} path may not contain symlinks: {raw}')

    resolved = target.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f'{role} path is outside the repository root: {raw}') from exc

    if target.exists() and not target.is_file():
        raise ValueError(f'{role} path must be a file, not a directory: {raw}')
    if must_exist and not target.is_file():
        raise ValueError(f'{role} path must be an existing file: {raw}')
    return target


def _manifest_patch_path(patch_path, manifest_path):
    """Validate a manifest patch path and return its repository path.

    Candidate manifests use repository-relative patch paths.  A patch must be
    inside the directory containing its owning manifest, which is the stable
    experiment root for both legacy and Qwen manifests.  Missing patch files
    remain the runner's existing apparatus case; existing directories and
    symlink escapes are rejected at manifest load time.
    """
    if not isinstance(patch_path, str) or not patch_path.strip():
        raise ValueError('manifest patch_path must be a non-empty string')
    raw = patch_path
    native = Path(raw)
    if native.is_absolute() or PureWindowsPath(raw).is_absolute() \
            or PureWindowsPath(raw).drive:
        raise ValueError(f'manifest patch_path must be repository-relative: {raw}')
    target = _safe_repo_file(raw, 'manifest patch_path', must_exist=False)
    expected_root = Path(manifest_path).resolve().parent
    try:
        target.resolve(strict=False).relative_to(expected_root)
    except ValueError as exc:
        raise ValueError(
            f'manifest patch_path must stay inside its expected experiment root: {raw}'
        ) from exc
    return target


def _copy_candidate_provenance(out, candidate):
    """Copy generation provenance exactly, including explicit JSON nulls."""
    if any(key in candidate for key in _CANDIDATE_PROVENANCE_FIELDS):
        for key in _CANDIDATE_PROVENANCE_FIELDS:
            if key in candidate:
                out[key] = candidate[key]
        # ``model`` predates Task 7 and is present on legacy Claude rows.  It
        # is copied only when the additive provenance envelope is present, so
        # the old default route keeps its exact record shape and bytes.
        if 'model' in candidate:
            out['model'] = candidate['model']
    return out


def manifest_for_capsules(capsules_path):
    """The manifest that pairs with a capsule source.

    Mirrors generate.manifest_path_for and patchruns_path_for: the pilot keeps
    out/patches/manifest.jsonl, a --capsules run reads
    out/patches-<stem>/manifest.jsonl. Reading the pilot manifest for a
    held-out run finds no matching capsules and silently reports 0 patches.
    """
    if capsules_path is None:
        return MANIFEST
    stem = Path(capsules_path).stem
    return record.OUT / ('patches-' + stem) / 'manifest.jsonl'

CONTROL_NULL = 'control:null'
CONTROL_GOLD = 'control:gold'

# The workdir tag is a filesystem path inside the container, so it must be
# shell-safe: no spaces, no slashes, no quotes (runner._apply writes the patch
# via `sh -c "cat > {path}"`, which word-splits anything else -- measured as
# "cat: the: No such file or directory" when provenance reached the path).
# Candidate provenance is a free-text generation angle and is never safe to
# embed in a path; the recorded provenance is unchanged, only the derived
# slug is. ^[A-Za-z0-9._-]+$ is enforced by construction and by the charset
# tests in test_patchrun.py.
_SLUG_SAFE = frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZ'
                       'abcdefghijklmnopqrstuvwxyz0123456789._-')


def workdir_slug(provenance, patch_path=None):
    """A filesystem-safe, bounded tag for one patch run's container workdir.

    Distinct for every candidate patch even when several patches share one
    provenance (one operator fires at several AST sites): the patch file
    basename is unique within a capsule (verified against the 336-record
    manifest), and the capsule sha prefix keeps basenames from different
    capsules apart. Falls back to provenance-derived suffixes (used for the
    two controls, whose provenance is the fixed 'control:null' / 'control:gold'
    and contains no unsafe characters) when no patch path exists.

    The slug is derived ONLY -- the recorded provenance is never rewritten.
    """
    if patch_path:
        stem = Path(patch_path).name
    else:
        stem = provenance.replace(':', '-')
    if not stem:
        stem = 'patch'
    cleaned = ''.join(c if c in _SLUG_SAFE else '_' for c in stem)
    if len(cleaned) > 32:
        cleaned = cleaned[:32]
    return cleaned or 'patch'


def patchruns_path_for(capsules_path):
    """The results file for a capsule source.

    The pilot (no --capsules) writes to miner/out/patchruns.jsonl exactly as
    before. A custom capsule set (--capsules) writes to a SEPARATE file
    derived from the capsules file name -- miner/out/patchruns-<stem>.jsonl --
    so a held-out run can never pool its results into the fitted sample's
    patchruns.jsonl, which would silently destroy the experiment.
    """
    if capsules_path is None or Path(capsules_path) == PILOT:
        return PATCHRUNS
    return record.OUT / ('patchruns-' + Path(capsules_path).stem + '.jsonl')


def load_pilot(path=PILOT):
    """The pre-registered pilot selection, enriched with what the runner needs.

    Read from the TRACKED path, never from miner/out/: that directory is
    gitignored, and the whole point of the selection is that it was committed
    to git BEFORE the pilot ran (design spec 6.1). Reading the untracked copy
    would silently defeat the pre-registration gate.

    The selection file deliberately carries only what a HUMAN needs to audit
    the choice -- sha, parent, quarter, oracle ids, bucket, label. Rebuilding
    a capsule additionally needs its full touched-file list and core pin,
    which live on the mined record. Those are joined here, by sha, from the
    append-only store rather than copied into the selection: the selection is
    a COMMITMENT about which capsules, and must not silently drift if a record
    is later re-derived.
    """
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    mined = record.read_all(record.VALIDATED)
    caps = []
    for cap in data['capsules']:
        rec = mined.get(cap['sha'])
        if rec is None:
            raise SystemExit(
                'pilot capsule %s is not in %s; the selection and the corpus '
                'have diverged' % (cap['sha'][:12], record.VALIDATED))
        merged = dict(cap)
        merged['files'] = rec['files']
        merged['core_pin'] = rec.get('core_pin')
        caps.append(merged)
    return data['header'], caps


def load_manifest_candidates(manifest_path=MANIFEST):
    """Load candidate patch records from manifest.jsonl.

    Filters to records with a non-null patch_path and validates each path
    against the manifest's owning experiment directory.
    """
    raw_path = Path(manifest_path)
    if not raw_path.exists():
        # Preserve the legacy default route: a not-yet-created default
        # manifest means there are no candidates.  Explicit CLI manifests are
        # validated before this function is called.
        return []
    p = _safe_repo_file(raw_path, 'manifest', must_exist=True)
    records = []
    with open(p, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if line:
                rec = json.loads(line)
                if rec.get('patch_path'):
                    _manifest_patch_path(rec['patch_path'], p)
                    candidate_base = rec.get('candidate_base')
                    if candidate_base not in (None, 'parent', 'gold'):
                        raise ValueError(
                            'manifest candidate_base must be parent or gold')
                    if candidate_base == 'gold' \
                            and rec.get('family') != 'semantic':
                        raise ValueError(
                            'candidate_base=gold requires family=semantic')
                    records.append(rec)
    return records


def verify_patch_file(patch_path_str, expected_sha256):
    """Verify that a candidate patch file exists on disk and its sha256 matches.

    Normalizes CRLF to LF to handle Windows host line ending conversions.
    Returns (ok, text_or_error_reason).
    """
    p = record.BENCH / patch_path_str
    if not p.exists():
        return False, f'patch file missing: {patch_path_str}'
    try:
        data = p.read_bytes()
        norm_data = data.replace(b'\r\n', b'\n')
        actual_sha256 = hashlib.sha256(norm_data).hexdigest()
        if actual_sha256 != expected_sha256:
            return False, (f'sha256 mismatch for {patch_path_str}: expected '
                           f'{expected_sha256[:12]}, got {actual_sha256[:12]}')
        return True, norm_data.decode('utf-8')
    except Exception as exc:
        return False, f'failed to read patch file {patch_path_str}: {exc}'

def control_patches(repo, cap):
    """The two control patches for one capsule, in run order.

    NULL is an empty diff, leaving the base state with only the test patch
    applied -- exactly the state the capsule was mined from. Its oracle was
    MEASURED failing there, so the required verdict is `killed`. A survival
    means the oracle passes with no fix at all, and the capsule is not a
    capsule.

    GOLD is the commit's real code patch. Its oracle was measured passing
    there and reproducing in pass 2, so the required verdict is `survived`.
    A kill means the runner is broken, not the capsule.

    Returns [(provenance, patch_text, required_verdict)].
    """
    gold = _gold_source_patch(cap, repo=repo)
    return [(CONTROL_NULL, '', 'killed'),
            (CONTROL_GOLD, gold, 'survived')]


def _gold_source_patch(cap, *, repo=None):
    """Return the capsule's source-only parent-to-gold patch."""
    _tests, code_paths = validate.split_paths(cap['files'])
    return validate.make_patch(
        record.REPO if repo is None else repo,
        cap['parent'], cap['sha'], code_paths)


def _oracle_args(oracle_ids):
    """pytest arguments selecting exactly the oracle node ids."""
    return list(oracle_ids)


def _setup_state(container, cap, workdir):
    """Rebuild the capsule's base state: parent checkout, core-pin alignment,
    the capsule's own TEST patch. Returns (targets, err).

    Every failure here is OURS (design spec 4.2). The capsule could not be
    reconstructed, so nothing was measured about the candidate patch. These
    must NOT be routed through `decide` as applied=False, which would book
    `invalid` and blame the generator for our own setup failure.
    """
    tests, _code = validate.split_paths(cap['files'])
    if not tests:
        return None, 'no test paths in candidate files'
    fail = runner._checkout(container, cap['parent'], workdir)
    if fail:
        return None, 'checkout: ' + str(fail.reason)
    if cap.get('core_pin'):
        fail = runner._align_core_pin(container, workdir, cap['core_pin'])
        if fail:
            return None, 'core pin: ' + str(fail.reason)
    try:
        test_patch = validate.make_patch(
            record.REPO, cap['parent'], cap['sha'], tests)
    except RuntimeError as exc:
        return None, 'make_patch: ' + str(exc)
    fail = runner._apply(container, workdir, test_patch, 'test')
    if fail:
        return None, 'test patch would not apply: ' + str(fail.reason)
    found = runner._runnable_targets(container, workdir, tests)
    if found.err:
        return None, found.err
    if not found.paths:
        return None, 'no runnable pytest target among the touched test paths'
    return found.paths, None


def run_one(container, cap, provenance, patch_text, logs, gold_baseline,
            patch_path=None, candidate_base_patch=None):
    """Run ONE patch against ONE capsule; return a result record.

    Two phases (design spec 3.2). Phase 1 runs the oracle node ids only,
    median 0.6s. Phase 2 runs only when phase 1 passed, re-running the oracle
    alongside the full suite, median 15.1s -- so the determinism check of
    council decision 7 is nearly free, and every reported survivor has been
    seen passing its oracle twice, in two separate pytest sessions.
    """
    sha = cap['sha']
    tag = sha[:12] + '-' + workdir_slug(provenance, patch_path)
    workdir = '/work/patchrun-' + tag
    oracle_ids = list(cap['f2p'])
    t0 = time.monotonic()
    out = {
        'sha': sha,
        'quarter': cap['quarter'],
        'provenance': provenance,
        'oracle_ids': oracle_ids,
        'timestamp': datetime.now(timezone.utc).isoformat(timespec='seconds'),
    }
    m = dict(applied=False, apply_error=None, phase1_oracle={},
             phase2_oracle=None, phase2_before=dict(gold_baseline or {}),
             phase2_after={}, oracle_ids=oracle_ids, infra_error=None)
    try:
        targets, err = _setup_state(container, cap, workdir)
        if err:
            out.update(verdict='apparatus', reason=('setup: ' + err)[:300],
                       setup_ms=int((time.monotonic() - t0) * 1000))
            return out
        out['setup_ms'] = int((time.monotonic() - t0) * 1000)

        if candidate_base_patch is not None:
            tb = time.monotonic()
            fail = runner._apply(
                container, workdir, candidate_base_patch, 'candidate-base')
            out['candidate_base_ms'] = int((time.monotonic() - tb) * 1000)
            if fail:
                out.update(
                    verdict=(fail.status if fail.status == 'error'
                             else 'apparatus'),
                    reason=('candidate base: ' + str(fail.reason))[:300],
                    candidate_base_applied=False,
                    regressions=[],
                    n_regressions=0,
                    phase_reached='none',
                )
                return out
            out['candidate_base_applied'] = True

        ta = time.monotonic()
        if patch_text:
            fail = runner._apply(container, workdir, patch_text, 'candidate')
            if fail:
                m['apply_error'] = fail.reason
            else:
                m['applied'] = True
        else:
            m['applied'] = True
        out['apply_ms'] = int((time.monotonic() - ta) * 1000)

        if m['applied']:
            t1 = time.monotonic()
            status1 = runner._pytest(
                container, workdir, _oracle_args(oracle_ids),
                logs / (tag + '.phase1.log'), 'phase1')[0]
            m['phase1_oracle'] = {n: status1.get(n) for n in oracle_ids}
            stable1, raw1 = _stable_report_records(
                container, workdir, 'phase1', m['phase1_oracle'])
            out['phase1_stable_records'] = stable1
            out['phase1_raw_report_records'] = raw1
            out['phase1_ms'] = int((time.monotonic() - t1) * 1000)

            if all(m['phase1_oracle'].get(n) == outcomes.PASSED
                   for n in oracle_ids):
                t2 = time.monotonic()
                status2 = runner._pytest(
                    container, workdir, ['tests'],
                    logs / (tag + '.phase2.log'), 'phase2', timeout=900)[0]
                m['phase2_oracle'] = {n: status2.get(n) for n in oracle_ids}
                m['phase2_after'] = status2
                stable2, raw2 = _stable_report_records(
                    container, workdir, 'phase2', status2)
                out['phase2_ms'] = int((time.monotonic() - t2) * 1000)
                out['phase2_after_map'] = status2
                out['phase2_stable_records'] = stable2
                out['phase2_raw_report_records'] = raw2

        verdict = decide(PatchMeasurements(**m))
        out.update(verdict=verdict.verdict, reason=verdict.reason)
        out['regressions'] = verdict.fields.get('regressions', [])
        out['n_regressions'] = len(out['regressions'])
        out['phase_reached'] = verdict.fields.get('phase_reached')
        return out
    except runner.ContainerLost:
        out.update(verdict='apparatus', reason='container lost')
        raise
    except Exception:   # noqa: BLE001 - book as error and keep the run going
        import traceback
        out.update(verdict='error', reason=traceback.format_exc()[-500:])
        return out
    finally:
        out['total_ms'] = int((time.monotonic() - t0) * 1000)
        try:
            quarters.exec_in(container, ['rm', '-rf', workdir], timeout=300)
        except Exception:   # noqa: BLE001 - cleanup must not mask a result
            pass


def _build_validation_image(quarter, capsules):
    required_core_pins = {
        capsule['core_pin'] for capsule in capsules if capsule.get('core_pin')
    }
    if required_core_pins:
        return quarters.build_quarter_image(
            record.REPO,
            quarter,
            record.LOGS,
            required_core_pins=required_core_pins,
        )
    return quarters.build_quarter_image(record.REPO, quarter, record.LOGS)


def run_pilot(capsules, dry_run=False, limit=None, patchruns_path=None,
              capsules_path=None, jobs=1):
    """Run every control patch for every pilot capsule, batched by quarter.

    ONE image build and ONE container per quarter, many patches inside it:
    image builds dominate wall time (the sublabel re-derivation spent most of
    ~20 minutes on nine builds, not on pytest). Each patch still gets a fresh
    workdir, removed after use, so no patch can observe another's state.
    """
    if patchruns_path is not None:
        patchruns = patchruns_path
    elif capsules_path is not None:
        patchruns = patchruns_path_for(capsules_path)
    else:
        patchruns = PATCHRUNS
    by_quarter = {}
    for cap in capsules:
        by_quarter.setdefault(cap['quarter'], []).append(cap)
    order = sorted(by_quarter)
    planned = sum(len(v) * 2 for v in by_quarter.values())

    print('Planned patch run%s:' % (' (dry run)' if dry_run else ''))
    for q in order:
        n = len(by_quarter[q])
        print('  %s: %d capsule(s) -> %d patch(es)' % (q, n, n * 2))
    print('Total: %d capsules, %d planned patches' % (len(capsules), planned))
    if dry_run:
        print('dry run: no container work done')
        return 0

    written = 0
    for q in order:
        caps = by_quarter[q]
        if limit is not None:
            caps = caps[:limit]
        img = _build_validation_image(q, caps)
        if img.tag is None:
            print('  %s: image unavailable (%s); booking apparatus for its '
                  'capsules' % (q, img.reason))
            for cap in caps:
                for prov, _p, _req in [(CONTROL_NULL, '', ''),
                                       (CONTROL_GOLD, '', '')]:
                    record.append(patchruns, {
                        'sha': cap['sha'], 'quarter': q, 'provenance': prov,
                        'verdict': 'apparatus',
                        'reason': ('image build: %s' % img.reason)[:300]})
            continue
        cid = quarters.start_container(img.tag, 'patchrun-%s' % q.lower())
        if not cid:
            print('  %s: container would not start' % q)
            continue
        err = quarters.install_reporter(cid)
        if err:
            quarters.stop_container(cid)
            print('  %s: %s' % (q, err))
            continue
        logs = record.LOGS / 'patchrun' / q
        logs.mkdir(parents=True, exist_ok=True)
        try:
            for cap in caps:
                gold_baseline = {}
                for prov, patch_text, required in control_patches(
                        record.REPO, cap):
                    rec = run_one(cid, cap, prov, patch_text, logs,
                                  gold_baseline)
                    rec['required_verdict'] = required
                    rec['deviation'] = (rec.get('verdict') != required)
                    # GOLD's full-suite result is the regression baseline for
                    # every later patch of this capsule: computed once, never
                    # recomputed (design spec, plan Task 3).
                    if prov == CONTROL_GOLD and rec.get('phase_reached') == 'phase2':
                        gold_baseline = rec.get('phase2_after_map') or gold_baseline
                    record.append(patchruns, rec)
                    written += 1
                    flag = '  <-- DEVIATION' if rec['deviation'] else ''
                    print('    %s %-14s %-18s %sms%s' % (
                        cap['sha'][:12], prov, rec.get('verdict'),
                        rec.get('total_ms'), flag), flush=True)
        finally:
            quarters.stop_container(cid)
    print('appended %d record(s) to %s' % (written, patchruns))
    return 0




def run_candidates(capsules, candidate_records, dry_run=False, limit=None,
                   resume=False, quarter=None, patchruns_path=None,
                   capsules_path=None, jobs=1, resume_from_paths=None):
    """Run candidate patches against validated capsules, batched by quarter."""
    if patchruns_path is not None:
        patchruns = patchruns_path
    elif capsules_path is not None:
        patchruns = patchruns_path_for(capsules_path)
    else:
        patchruns = PATCHRUNS
    cap_map = {c['sha']: c for c in capsules}
    valid_cands = [r for r in candidate_records if r.get('sha') in cap_map]
    if quarter:
        valid_cands = [r for r in valid_cands if cap_map[r['sha']]['quarter'] == quarter]

    by_quarter = {}
    for r in valid_cands:
        q = cap_map[r['sha']]['quarter']
        by_quarter.setdefault(q, []).append(r)

    order = sorted(by_quarter)
    planned_cands = sum(len(v) for v in by_quarter.values())
    unique_capsules = len(set(r['sha'] for r in valid_cands))

    print('Planned candidate patch run%s:' % (' (dry run)' if dry_run else ''))
    for q in order:
        q_cands = by_quarter[q]
        n_caps = len(set(r['sha'] for r in q_cands))
        n_patches = len(q_cands)
        print('  %s: %d capsule(s) -> %d candidate patch(es)' % (q, n_caps, n_patches))
    print('Total: %d capsules, %d planned candidate patches' % (unique_capsules, planned_cands))

    if dry_run:
        print('dry run: no container work done')
        return 0

    existing_paths = []
    seen_existing_paths = set()
    for source in list(resume_from_paths or []) + [patchruns]:
        source = Path(source)
        if not source.exists():
            continue
        resolved = source.resolve()
        if resolved in seen_existing_paths:
            continue
        seen_existing_paths.add(resolved)
        existing_paths.append(source)
    # Resume ledgers can be several gigabytes.  Accumulate only the small
    # amount of state needed to skip durable work and restore GOLD gates;
    # retaining every decoded record here can exhaust memory before any
    # continuation work starts.
    done_controls = set()
    done_candidate_paths = set()
    gold_baselines = {}
    gold_reached = {}
    gold_stable_records = {}
    gold_unstable = {}
    pending_gold_first = {}
    for source in existing_paths:
        with open(source, encoding='utf-8') as fh:
            records = (json.loads(line) for line in fh if line.strip())
            for r in records:
                provenance = r.get('provenance')
                if provenance in (CONTROL_NULL, CONTROL_GOLD):
                    done_controls.add((r['sha'], provenance))
                patch_path = r.get('patch_path')
                if patch_path:
                    done_candidate_paths.add(patch_path)
                if provenance != CONTROL_GOLD:
                    continue
                sha = r['sha']
                if r.get('gold_observation') == 1:
                    pending_gold_first[sha] = r
                phase2 = (r.get('phase_reached') == 'phase2')
                gold_reached[sha] = phase2
                if phase2 and r.get('phase2_after_map'):
                    gold_baselines[sha] = r['phase2_after_map']
                evidence = r.get('gold_stability_evidence')
                if not (phase2 and isinstance(evidence, dict)
                        and evidence.get('observations') == 2):
                    gold_reached[sha] = False
                    gold_stable_records.pop(sha, None)
                    gold_unstable.pop(sha, None)
                    continue
                pending_gold_first.pop(sha, None)
                if evidence.get('status') != 'stable':
                    gold_reached[sha] = False
                    gold_stable_records.pop(sha, None)
                    gold_unstable[sha] = 'apparatus:unstable_test_identity'
                    continue
                stable_result = compare_gold_stability(
                    evidence.get('first'), evidence.get('second'))
                if isinstance(stable_result, str):
                    gold_reached[sha] = False
                    gold_stable_records.pop(sha, None)
                    gold_unstable[sha] = stable_result
                else:
                    gold_reached[sha] = True
                    gold_unstable.pop(sha, None)
                    gold_stable_records[sha] = evidence.get('first')

    written = 0
    written_lock = threading.Lock()

    def process_quarter(q):
        nonlocal written
        q_cands = by_quarter[q]
        q_caps_shas = sorted(list(set(r['sha'] for r in q_cands)))
        q_caps = [cap_map[sha] for sha in q_caps_shas]
        if limit is not None:
            q_caps = q_caps[:limit]

        img = _build_validation_image(q, q_caps)
        if img.tag is None:
            print('  [%s] image unavailable (%s); booking apparatus for candidate patches' % (q, img.reason), flush=True)
            for cap in q_caps:
                sha = cap['sha']
                for cand in [r for r in q_cands if r['sha'] == sha]:
                    prov = cand['provenance']
                    cand_patch_path = cand['patch_path']
                    with record_lock:
                        if resume and cand_patch_path in done_candidate_paths:
                            continue
                    rec = _copy_candidate_provenance({
                        'sha': sha, 'quarter': q,
                        'family': cand['family'], 'provenance': prov,
                        'angle': cand.get('angle'), 'patch_sha256': cand['patch_sha256'],
                        'patch_path': cand_patch_path,
                        'oracle_ids': list(cap['f2p']),
                        'timestamp': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                        'verdict': 'apparatus',
                        'reason': ('image build: %s' % img.reason)[:300],
                        'regressions': [], 'n_regressions': 0, 'phase_reached': 'none',
                        'total_ms': 0,
                    }, cand)
                    record_append(patchruns, rec)
                    with record_lock:
                        done_candidate_paths.add(cand_patch_path)
                    with written_lock:
                        written += 1
            return

        cid = quarters.start_container(img.tag, 'patchrun-%s' % q.lower())
        if not cid:
            print('  [%s] container would not start' % q, flush=True)
            return
        err = quarters.install_reporter(cid)
        if err:
            quarters.stop_container(cid)
            print('  [%s] %s' % (q, err), flush=True)
            return

        logs = record.LOGS / 'patchrun' / q
        logs.mkdir(parents=True, exist_ok=True)
        try:
            for cap in q_caps:
                sha = cap['sha']
                cands_for_cap = [r for r in q_cands if r['sha'] == sha]

                # Ensure GOLD baseline is established
                with gold_lock:
                    has_gold = (sha in gold_baselines and sha in gold_reached
                                and sha in gold_stable_records)
                    gold_gate_failed = sha in gold_unstable
                    persisted_gold_first = (
                        pending_gold_first.get(sha) if resume else None)
                if not has_gold and not gold_gate_failed:
                    _tests, code_paths = validate.split_paths(cap['files'])
                    gold_text = validate.make_patch(record.REPO, cap['parent'], cap['sha'], code_paths)
                    if persisted_gold_first is None:
                        rec_gold = run_one(cid, cap, CONTROL_GOLD, gold_text,
                                           logs, gold_baseline={})
                        rec_gold['gold_observation'] = 1
                        rec_gold['required_verdict'] = 'survived'
                        rec_gold['deviation'] = (
                            rec_gold.get('verdict') != 'survived')
                        record_append(patchruns, rec_gold)
                        with record_lock:
                            done_controls.add((sha, CONTROL_GOLD))
                        with written_lock:
                            written += 1
                        flag = ('  <-- DEVIATION'
                                if rec_gold['deviation'] else '')
                        print('    [%s] %s %-14s %-18s %sms%s' % (
                            q, sha[:12], CONTROL_GOLD,
                            rec_gold.get('verdict'),
                            rec_gold.get('total_ms'), flag), flush=True)
                    else:
                        rec_gold = persisted_gold_first
                    phase2 = (rec_gold.get('phase_reached') == 'phase2')

                    rec_gold_probe = run_one(
                        cid, cap, CONTROL_GOLD, gold_text, logs,
                        gold_baseline={})
                    rec_gold_probe['gold_observation'] = 2
                    rec_gold_probe['required_verdict'] = 'survived'
                    rec_gold_probe['deviation'] = (
                        rec_gold_probe.get('verdict') != 'survived')

                    stable_result = None
                    if phase2 and rec_gold_probe.get('phase_reached') == 'phase2':
                        stable_result = compare_gold_stability(
                            rec_gold.get('phase2_stable_records'),
                            rec_gold_probe.get('phase2_stable_records'))
                    if not phase2 or rec_gold_probe.get('phase_reached') != 'phase2':
                        stable_result = 'apparatus:unstable_test_identity'
                    rec_gold_probe['gold_stability'] = (
                        stable_result if isinstance(stable_result, str) else 'stable')
                    rec_gold_probe['gold_stability_evidence'] = {
                        'observations': 2,
                        'status': (stable_result if isinstance(stable_result, str)
                                   else 'stable'),
                        'first': rec_gold.get('phase2_stable_records'),
                        'second': rec_gold_probe.get('phase2_stable_records'),
                    }
                    record_append(patchruns, rec_gold_probe)
                    with written_lock:
                        written += 1
                    with gold_lock:
                        pending_gold_first.pop(sha, None)
                        if isinstance(stable_result, str):
                            gold_unstable[sha] = stable_result
                            gold_reached[sha] = False
                            gold_baselines.pop(sha, None)
                            gold_stable_records.pop(sha, None)
                        else:
                            gold_unstable.pop(sha, None)
                            gold_reached[sha] = True
                            gold_baselines[sha] = rec_gold.get('phase2_after_map') or {}
                            gold_stable_records[sha] = rec_gold.get(
                                'phase2_stable_records')

                for cand in cands_for_cap:
                    cand_prov = cand['provenance']
                    cand_patch_path = cand['patch_path']
                    patch_name = Path(cand_patch_path).name
                    if resume:
                        with record_lock:
                            if cand_patch_path in done_candidate_paths:
                                continue

                    with gold_lock:
                        g_reached = gold_reached.get(sha, False)
                        g_base = gold_baselines.get(sha, {})
                        g_unstable = gold_unstable.get(sha)

                    if g_unstable:
                        rec = _copy_candidate_provenance({
                            'sha': sha,
                            'quarter': q,
                            'family': cand['family'],
                            'provenance': cand_prov,
                            'angle': cand.get('angle'),
                            'patch_sha256': cand['patch_sha256'],
                            'patch_path': cand_patch_path,
                            'oracle_ids': list(cap['f2p']),
                            'timestamp': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                            'verdict': 'apparatus',
                            'reason': g_unstable,
                            'gold_stability': g_unstable,
                            'regressions': [],
                            'phase_reached': 'none',
                            'total_ms': 0,
                        }, cand)
                        record_append(patchruns, rec)
                        with record_lock:
                            done_candidate_paths.add(cand_patch_path)
                        with written_lock:
                            written += 1
                        print('    [%s] %s %-14s %-16s %-18s %sms' % (
                            q, sha[:12], cand_prov[:14], patch_name,
                            'apparatus', 0), flush=True)
                        continue

                    ok, text_or_err = verify_patch_file(cand_patch_path, cand['patch_sha256'])
                    if not ok:
                        rec = _copy_candidate_provenance({
                            'sha': sha,
                            'quarter': q,
                            'family': cand['family'],
                            'provenance': cand_prov,
                            'angle': cand.get('angle'),
                            'patch_sha256': cand['patch_sha256'],
                            'patch_path': cand_patch_path,
                            'oracle_ids': list(cap['f2p']),
                            'timestamp': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                            'verdict': 'apparatus',
                            'reason': text_or_err[:300],
                            'regressions': [],
                            'n_regressions': 0,
                            'phase_reached': 'none',
                            'total_ms': 0,
                        }, cand)
                        record_append(patchruns, rec)
                        with record_lock:
                            done_candidate_paths.add(cand_patch_path)
                        with written_lock:
                            written += 1
                        print('    [%s] %s %-14s %-16s %-18s %sms' % (
                            q, sha[:12], cand_prov[:14], patch_name, 'apparatus', 0), flush=True)
                        continue

                    with gold_lock:
                        g_reached = gold_reached.get(sha, False)
                        g_base = gold_baselines.get(sha, {})
                        g_unstable = gold_unstable.get(sha)

                    if g_unstable:
                        rec = _copy_candidate_provenance({
                            'sha': sha,
                            'quarter': q,
                            'family': cand['family'],
                            'provenance': cand_prov,
                            'angle': cand.get('angle'),
                            'patch_sha256': cand['patch_sha256'],
                            'patch_path': cand_patch_path,
                            'oracle_ids': list(cap['f2p']),
                            'timestamp': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                            'verdict': 'apparatus',
                            'reason': g_unstable,
                            'gold_stability': g_unstable,
                            'regressions': [],
                            'n_regressions': 0,
                            'phase_reached': 'none',
                            'total_ms': 0,
                        }, cand)
                        record_append(patchruns, rec)
                        with record_lock:
                            done_candidate_paths.add(cand_patch_path)
                        with written_lock:
                            written += 1
                        print('    [%s] %s %-14s %-16s %-18s %sms' % (
                            q, sha[:12], cand_prov[:14], patch_name,
                            'apparatus', 0), flush=True)
                        continue

                    if not g_reached:
                        rec = _copy_candidate_provenance({
                            'sha': sha,
                            'quarter': q,
                            'family': cand['family'],
                            'provenance': cand_prov,
                            'angle': cand.get('angle'),
                            'patch_sha256': cand['patch_sha256'],
                            'patch_path': cand_patch_path,
                            'oracle_ids': list(cap['f2p']),
                            'timestamp': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                            'verdict': 'apparatus',
                            'reason': 'no gold baseline',
                            'regressions': [],
                            'n_regressions': 0,
                            'phase_reached': 'none',
                            'total_ms': 0,
                        }, cand)
                        record_append(patchruns, rec)
                        with record_lock:
                            done_candidate_paths.add(cand_patch_path)
                        with written_lock:
                            written += 1
                        print('    [%s] %s %-14s %-16s %-18s %sms' % (
                            q, sha[:12], cand_prov[:14], patch_name, 'apparatus', 0), flush=True)
                        continue

                    candidate_base_patch = None
                    if cand.get('candidate_base') == 'gold':
                        candidate_base_patch = _gold_source_patch(cap)
                    if candidate_base_patch is None:
                        rec = run_one(
                            cid, cap, cand_prov, text_or_err, logs,
                            g_base, patch_path=cand_patch_path)
                    else:
                        rec = run_one(
                            cid, cap, cand_prov, text_or_err, logs,
                            g_base, patch_path=cand_patch_path,
                            candidate_base_patch=candidate_base_patch)
                    rec['family'] = cand['family']
                    rec['angle'] = cand.get('angle')
                    rec['patch_sha256'] = cand['patch_sha256']
                    rec['patch_path'] = cand_patch_path
                    _copy_candidate_provenance(rec, cand)
                    record_append(patchruns, rec)
                    with record_lock:
                        done_candidate_paths.add(cand_patch_path)
                    with written_lock:
                        written += 1
                    print('    [%s] %s %-14s %-16s %-18s %sms' % (
                        q, sha[:12], cand_prov[:14], patch_name, rec.get('verdict'), rec.get('total_ms')), flush=True)
        finally:
            quarters.stop_container(cid)

    if jobs > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = [pool.submit(process_quarter, q) for q in order]
            for f in futures:
                f.result()
    else:
        for q in order:
            process_quarter(q)

    print('appended %d record(s) to %s' % (written, patchruns))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Run patches against validated capsules and report what '
                    'their oracles say.')
    parser.add_argument('--pilot', action='store_true',
                        help='run the pre-registered pilot selection')
    parser.add_argument('--capsules', default=None,
                        help='path to a custom capsules JSON file; results '
                             'are written to a separate patchruns file '
                             'derived from its name')
    parser.add_argument('--candidates', action='store_true',
                        help='run candidate patches catalogued in manifest.jsonl')
    parser.add_argument('--manifest', default=None,
                        help='candidate manifest path override; valid only with --candidates')
    parser.add_argument('--results', default=None,
                        help='append-only patchruns output path override')
    parser.add_argument('--resume', action='store_true',
                        help='skip candidate patch paths already present in the results or resume ledgers')
    parser.add_argument('--resume-from', action='append', default=[],
                        help='read-only patchruns ledger used for resume state; may be repeated')
    parser.add_argument('--dry-run', action='store_true',
                        help='plan only; touch no container')
    parser.add_argument('--limit', type=int, default=None,
                        help='max capsules per quarter')
    parser.add_argument('--quarter', default=None,
                        help='restrict to one quarter')
    parser.add_argument('--jobs', type=int, default=1,
                        help='number of quarter workers to run concurrently')
    args = parser.parse_args(argv)
    if not args.pilot and not args.candidates:
        parser.error('nothing to do: pass --pilot or --candidates')
    if args.manifest is not None and not args.candidates:
        parser.error('--manifest is only valid with --candidates')
    if args.resume_from and not args.resume:
        parser.error('--resume-from requires --resume')
    if args.resume_from and not args.candidates:
        parser.error('--resume-from is only valid with --candidates')

    manifest_override = None
    results_override = None
    resume_from_paths = []
    try:
        if args.manifest is not None:
            manifest_override = _safe_repo_file(
                args.manifest, 'manifest', must_exist=True)
        if args.results is not None:
            results_override = _safe_repo_file(
                args.results, 'results', must_exist=False)
        for value in args.resume_from:
            resume_from_paths.append(_safe_repo_file(
                value, 'resume-from', must_exist=True))
        if (manifest_override is not None and results_override is not None
                and manifest_override.resolve() == results_override.resolve()):
            parser.error(
                'ambiguous output: --manifest and --results must be different files')
    except ValueError as exc:
        parser.error(str(exc))

    capsules_path = args.capsules
    selected_manifest_path = (
        manifest_override if manifest_override is not None
        else manifest_for_capsules(capsules_path)
    )
    if results_override is not None:
        protected_inputs = [
            selected_manifest_path, PILOT, record.VALIDATED,
            record.CANDIDATES,
        ]
        if capsules_path is not None:
            protected_inputs.append(capsules_path)
        result_target = results_override.resolve()
        for protected in protected_inputs:
            if result_target == Path(protected).resolve():
                parser.error(
                    'ambiguous output: --results may not overwrite a '
                    f'protected input file ({protected})')
        for resume_source in resume_from_paths:
            if result_target == resume_source.resolve():
                parser.error(
                    'ambiguous output: --results and --resume-from must be '
                    'different files')
    _header, capsules = load_pilot(PILOT if capsules_path is None
                                   else capsules_path)
    patchruns_path = (results_override if results_override is not None
                      else patchruns_path_for(capsules_path))
    if args.quarter:
        capsules = [c for c in capsules if c['quarter'] == args.quarter]

    if args.candidates:
        # The manifest routes with the capsule source, exactly as the results
        # file does. Reading the PILOT manifest for a --capsules run silently
        # finds no matching capsules and reports 0 patches -- routing applied
        # to one side but not the other.
        manifest_path = selected_manifest_path
        try:
            candidate_records = load_manifest_candidates(manifest_path)
        except ValueError as exc:
            parser.error(str(exc))
        return run_candidates(capsules, candidate_records, dry_run=args.dry_run,
                              limit=args.limit, resume=args.resume,
                              quarter=args.quarter,
                              patchruns_path=patchruns_path,
                              capsules_path=capsules_path,
                              jobs=args.jobs,
                              resume_from_paths=resume_from_paths)

    return run_pilot(capsules, dry_run=args.dry_run, limit=args.limit,
                     patchruns_path=patchruns_path,
                     capsules_path=capsules_path,
                     jobs=args.jobs)


if __name__ == '__main__':
    raise SystemExit(main())
