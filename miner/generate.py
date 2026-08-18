"""Mutant and alternate generation driver (Task 4).

Reads pre-registered pilot selection from docs/miner/2026-08-15-pilot-capsules.json,
joins each capsule's full file list and metadata from miner/out/validated.jsonl,
and generates/plans four families per capsule:
  1. spec (1 call)
  2. operator (mechanical, cap=12)
  3. semantic (4 calls, 1 per angle)
  4. alternate (2 calls, single-file & clean spec only)

Artifacts written (pilot / no --capsules):
  miner/out/patches/<sha12>/<family>-<nn>.patch
  miner/out/patches/manifest.jsonl
  miner/out/specs/<sha12>.json

With --capsules PATH, every artifact routes by the capsules file stem:
  miner/out/patches-<stem>/<sha12>/<family>-<nn>.patch
  miner/out/patches-<stem>/manifest.jsonl
  miner/out/specs-<stem>/<sha12>.json
so a held-out run can never pool records into (or read spec files
from) the fitted pilot set. Mirrors patchrun.patchruns_path_for.

CLI: python generate.py --pilot [--family operator|semantic|alternate|spec] [--limit N] [--dry-run]
     python generate.py --capsules PATH [--family ...] [--limit N] [--dry-run]
"""

import argparse
import ast
import datetime
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import llm
import mutate_operator
import prompts
import record
import regions
import splice
import validate
import validate_response

PILOT_CAPSULES_PATH = ROOT.parent / "docs" / "miner" / "2026-08-15-pilot-capsules.json"
PATCHES_DIR = ROOT / "out" / "patches"
SPECS_DIR = ROOT / "out" / "specs"
MANIFEST_PATH = PATCHES_DIR / "manifest.jsonl"


def patches_root_for(capsules_path):
    """The patches directory for a capsule source.

    The pilot (no --capsules) writes to miner/out/patches exactly as before.
    A custom capsule set (--capsules) writes to a SEPARATE directory derived
    from the capsules file name -- miner/out/patches-<stem> -- so a held-out
    run can never pool its patch files into the fitted sample's directory.
    Mirrors patchrun.patchruns_path_for so the two drivers route identically.
    """
    if capsules_path is None or Path(capsules_path) == PILOT_CAPSULES_PATH:
        return PATCHES_DIR
    return record.OUT / ("patches-" + Path(capsules_path).stem)


def specs_root_for(capsules_path):
    """The specs directory for a capsule source, routed exactly like
    patches_root_for: the pilot keeps miner/out/specs, a custom capsule set
    uses miner/out/specs-<stem> so spec files can never be shared (or
    cross-read) between the fitted and held-out runs."""
    if capsules_path is None or Path(capsules_path) == PILOT_CAPSULES_PATH:
        return SPECS_DIR
    return record.OUT / ("specs-" + Path(capsules_path).stem)


def manifest_path_for(capsules_path):
    """The manifest for a capsule source, inside the routed patches root."""
    return patches_root_for(capsules_path) / "manifest.jsonl"


def get_file_content(repo, commit_sha, path):
    """Retrieve file content from git repository at given commit."""
    proc = subprocess.run(
        ["git", "-C", str(repo), "show", f"{commit_sha}:{path}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git show failed for {commit_sha[:8]}:{path}")
    return proc.stdout


def make_unified_diff(old_code: str, new_code: str, path: str) -> str:
    """Produce standard git unified diff between old_code and new_code for path."""
    old_lines = old_code.splitlines(keepends=True)
    new_lines = new_code.splitlines(keepends=True)
    if old_lines and not old_lines[-1].endswith("\n"):
        old_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"
    return "".join(
        difflib.unified_diff(
            old_lines, new_lines, fromfile=f"a/{path}", tofile=f"b/{path}"
        )
    )


def check_syntax(code_str: str) -> bool:
    """Return True if code_str parses as syntactically valid Python."""
    try:
        ast.parse(code_str)
        return True
    except SyntaxError:
        return False


def check_drift(old_source: str, new_source: str, regs: list) -> bool:
    """Drift guard for semantic mutants (spec 8).

    Returns True if clean (every edit hunk falls inside sent regions).
    Returns False if any edit hunk touches lines outside regs.
    """
    old_lines = old_source.splitlines()
    new_lines = new_source.splitlines()
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            for line_no in range(i1 + 1, i2 + 1):
                if not regions.region_contains(regs, line_no):
                    return False
        elif tag == "insert":
            line_no = max(1, i1)
            if not regions.region_contains(regs, line_no):
                return False
    return True


def failure_kind_for(res):
    """Map an LLMResult to a failure kind, per status discipline."""
    if res.tool_events != 0 or res.rc != 0:
        return "apparatus"
    if not res.ok:
        return res.failure or "invalid"
    return None


def readable_parent_paths(repo, parent, paths):
    return _readable_parent_paths_impl(repo, parent, paths)


SESSION_LIMIT_PREFIX = "You've hit your session limit"


def completed_capsules(manifest_path):
    """Capsules already generated CLEANLY, safe to skip on a resumed run.

    A capsule counts as complete only if it has manifest records and NONE of
    them is a session-limit apparatus. A capsule the limit interrupted is
    deliberately NOT complete: its panel is partial, and a partial panel is the
    exact defect that made the pilot's headline a floor rather than a measure.
    Better to regenerate it than to grade an unevenly-probed capsule.

    Returns (complete, interrupted) so the caller can report both.
    """
    import collections as _c
    path = Path(manifest_path)
    if not path.exists():
        return set(), set()
    seen, limited = set(), set()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            rec = json.loads(line)
            seen.add(rec["sha"])
            if (rec.get("raw_text") or "").startswith(SESSION_LIMIT_PREFIX):
                limited.add(rec["sha"])
    return seen - limited, limited


def _readable_parent_paths_impl(repo, parent, paths):
    """The subset of `paths` that actually exists at `parent`, plus what was skipped.

    A commit frequently ADDS a file -- a changelog entry, a new doc -- and
    validate.split_paths counts it as a code path. There is nothing at the
    parent to read, so `git show parent:<path>` fails.

    That is a property of the CAPSULE, not a failure of the generator and not a
    failure of our tooling: there is simply nothing there to mutate. It must
    never abort the run. Measured the hard way -- capsule 7b526de44882 lists
    `changes/6479-adriangb.md`, which the commit creates, and the unguarded read
    killed a 50-capsule run at capsule 26, taking the remaining 24 with it.
    6 of those 50 capsules carry a non-python code path.

    Returns (sources, skipped) where `skipped` maps path -> reason, so the
    skip is always visible rather than silent.
    """
    sources, skipped = {}, {}
    for p in paths:
        try:
            sources[p] = get_file_content(repo, parent, p)
        except RuntimeError as exc:
            skipped[p] = str(exc)
    return sources, skipped


def _legacy_failure_kind_for(res):
    """Superseded by failure_kind_for above; kept only so the diff stays small.

    apparatus = OUR tooling failed. The trace gate is non-negotiable: rc != 0
    or any tool event is apparatus, always. Otherwise the generator reported
    failure kind is used (invalid = the model output did not conform). Never
    re-label the model failure as ours, and never default a missing value to
    a qualifying outcome.
    """
    if res.tool_events != 0 or res.rc != 0:
        return "apparatus"
    if not res.ok:
        return res.failure or "invalid"
    return None


def append_manifest(record_dict, manifest_path=None):
    """Append a record to the manifest. Defaults to the pilot manifest
    miner/out/patches/manifest.jsonl; a --capsules run passes the routed
    manifest so records never pool into the fitted sample file."""
    path = manifest_path if manifest_path is not None else MANIFEST_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record_dict, sort_keys=True) + "\n")


def load_pilot_capsules(path=None):
    """Load pre-registered pilot capsules from the given path, defaulting to
    the committed pilot file docs/miner/2026-08-15-pilot-capsules.json.

    An explicit path (--capsules) selects a different committed capsule set,
    e.g. the held-out predictor experiment. The default is unchanged so
    existing invocations read exactly the pilot file as before.
    """
    capsules_path = Path(path) if path is not None else PILOT_CAPSULES_PATH
    if not capsules_path.exists():
        raise FileNotFoundError(f"Capsules file not found: {capsules_path}")
    with open(capsules_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data.get("capsules", [])


def run_generation(pilot=True, family=None, limit=None, dry_run=False,
                   capsules_path=None, resume=False):
    """Run generation driver or plan dry-run."""
    capsules = load_pilot_capsules(capsules_path)
    validated_records = record.read_all(record.VALIDATED)

    # Every artifact under out/ routes with the capsule source: the pilot
    # keeps miner/out/patches and miner/out/specs exactly as today; a
    # custom --capsules run writes to out/patches-<stem> and
    # out/specs-<stem> so the held-out run can never pool into (or read
    # from) the fitted set.
    patches_root = patches_root_for(capsules_path)
    specs_root = specs_root_for(capsules_path)
    manifest_path = manifest_path_for(capsules_path)
    # The patch_path strings in the manifest are relative to the BenchMe
    # repo root (patchrun resolves them against record.BENCH). The repo
    # layout is fixed: <repo>/<ROOT.name>/<out>/... -- record.OUT is
    # ROOT/out in production, and tests route it under tmp_path, so build
    # the prefix from the layout names rather than filesystem relative_to.
    patches_rel = (Path(ROOT.name) / record.OUT.name / patches_root.name).as_posix()

    if limit is not None:
        capsules = capsules[:limit]

    # --resume skips capsules already generated CLEANLY and RETRIES any the
    # session limit interrupted. A limit-interrupted capsule has a partial
    # panel, and an unevenly-probed capsule is exactly what made the pilot's
    # headline a floor rather than a measurement -- so it is regenerated, not
    # kept. Skipping is by capsule, so no capsule is ever half-written twice.
    if resume:
        done, interrupted = completed_capsules(manifest_path)
        before = len(capsules)
        capsules = [c for c in capsules if c["sha"] not in done]
        print("resume: %d already complete, %d interrupted and will be redone, "
              "%d of %d capsules to run"
              % (len(done), len(interrupted & {c["sha"] for c in capsules}),
                 len(capsules), before))

    # A selected capsule that is not in the validated corpus means the
    # selection and the corpus have diverged: generating against stale
    # source_files metadata would silently grade the wrong shape. Fail loud.
    for cap in capsules:
        if cap["sha"] not in validated_records:
            raise SystemExit(
                f"capsule {cap['sha'][:12]} is not in {record.VALIDATED}; "
                "the selection and the corpus have diverged")

    planned = {
        "capsules": len(capsules),
        "spec_calls": 0,
        "operator_mutants": 0,
        "semantic_calls": 0,
        "alternate_calls": 0,
    }

    if dry_run:
        print("=== Mutant and Alternate Generation Plan (DRY RUN) ===")
        print(f"Capsules selected: {len(capsules)}")
        print(f"Target family filter: {family or 'all'}")

    for idx, cap in enumerate(capsules, 1):
        sha = cap["sha"]
        parent = cap["parent"]
        sha12 = sha[:12]
        val_rec = validated_records.get(sha, {})
        full_files = val_rec.get("files", cap.get("source_files", []))
        subject = val_rec.get("subject", f"Commit {sha12}")
        test_paths, code_paths = validate.split_paths(full_files)

        if dry_run:
            print(f"\nCapsule {idx}/{len(capsules)} [{sha12}]:")
            print(f"  Subject: {subject}")
            print(f"  Code files ({len(code_paths)}): {code_paths}")

        # Spec state for this capsule
        spec_text = None
        spec_unclear = False
        spec_leaked = False

        # ---------------------------------------------------------------------
        # 1. SPEC
        # ---------------------------------------------------------------------
        run_spec = family in (None, "spec", "alternate")
        spec_file = specs_root / f"{sha12}.json"

        if spec_file.exists():
            try:
                with open(spec_file, "r", encoding="utf-8") as sf:
                    sdata = json.load(sf)
                    spec_text = sdata.get("spec")
                    spec_unclear = sdata.get("unclear", False)
                    spec_leaked = sdata.get("leaked", False)
            except Exception:
                pass

        if run_spec and not spec_file.exists():
            planned["spec_calls"] += 1
            if dry_run:
                print("  [spec] Planned: 1 LLM call (Sonnet, region context)")
            else:
                ref_diff = validate.make_patch(record.REPO, parent, sha, code_paths)
                reg_chunks = []
                spec_sources, spec_skipped = readable_parent_paths(
                    record.REPO, parent, code_paths)
                if spec_skipped:
                    print("  [spec] skipped %d unreadable-at-parent path(s): %s"
                          % (len(spec_skipped), ", ".join(sorted(spec_skipped))))
                for p in [q for q in code_paths if q in spec_sources]:
                    src_p = spec_sources[p]
                    lines_added = regions.changed_lines(record.REPO, parent, sha, p, added_only=True)
                    regs_p = regions.enclosing_regions(src_p, lines_added)
                    rt = regions.render_region(src_p, regs_p, changed=lines_added)
                    if len(spec_sources) > 1:
                        reg_chunks.append(f"### FILE: {p}\n" + rt)
                    else:
                        reg_chunks.append(rt)
                regions_text = "\n".join(reg_chunks)

                prompt_text = prompts.build_spec_prompt(subject, ref_diff, regions_text)
                prompt_sha = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()

                res = llm.call(prompt_text, model="sonnet")
                val = validate_response.validate(res.text, "spec")

                if res.tool_events != 0 or not res.ok or not val.ok:
                    # OUR failure (tool event, harness error) and the
                    # GENERATOR's failure (malformed JSON) are different facts
                    # and must not both be recorded as `unclear`. `unclear` is
                    # the MODEL's own honest report that the fix's intent could
                    # not be determined -- a finding about the capsule. Booking
                    # a harness failure as `unclear` would attribute our defect
                    # to the commit, which is the one thing this project forbids
                    # outright.
                    spec_unclear = True
                    failure_kind = failure_kind_for(res) or "invalid"
                    sdata = {
                        "sha": sha,
                        "spec": None,
                        "unclear": None,
                        "failure": failure_kind,
                        "leaked": False,
                        "symbols_leaked": [],
                        "prompt_sha256": prompt_sha,
                        "cost_usd": res.cost_usd,
                        "elapsed_ms": res.elapsed_ms,
                        "tool_events": res.tool_events,
                        "validation_reason": val.reason if val else "apparatus",
                        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }
                else:
                    data = val.data
                    spec_text = data.get("spec", "")
                    spec_unclear = data.get("unclear", False)
                    leaked_syms = prompts.spec_leaks(spec_text, ref_diff) if not spec_unclear else []
                    spec_leaked = len(leaked_syms) > 0
                    sdata = {
                        "sha": sha,
                        "spec": spec_text,
                        "unclear": spec_unclear,
                        "leaked": spec_leaked,
                        "symbols_leaked": leaked_syms,
                        "prompt_sha256": prompt_sha,
                        "cost_usd": res.cost_usd,
                        "elapsed_ms": res.elapsed_ms,
                        "tool_events": res.tool_events,
                        "validation_reason": None,
                        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }

                specs_root.mkdir(parents=True, exist_ok=True)
                with open(spec_file, "w", encoding="utf-8") as sf:
                    sf.write(json.dumps(sdata, indent=2) + "\n")

        # ---------------------------------------------------------------------
        # 2. OPERATOR
        # ---------------------------------------------------------------------
        run_op = family in (None, "operator")
        if run_op:
            all_op_mutants = []
            for p in code_paths:
                src_sha = get_file_content(record.REPO, sha, p)
                lines_added = regions.changed_lines(record.REPO, parent, sha, p, added_only=True)
                muts = mutate_operator.mutants_for(src_sha, p, lines_added, cap=12)
                if muts != mutate_operator.NO_SITES and isinstance(muts, list):
                    all_op_mutants.extend(muts)

            planned["operator_mutants"] += len(all_op_mutants)
            if dry_run:
                print(f"  [operator] Planned: {len(all_op_mutants)} mechanical mutants (cap=12)")
            else:
                out_dir = patches_root / sha12
                out_dir.mkdir(parents=True, exist_ok=True)
                for op_idx, mut in enumerate(all_op_mutants, 1):
                    op_src, op_skipped = readable_parent_paths(
                        record.REPO, parent, [mut.path])
                    if mut.path in op_skipped:
                        # Nothing at the parent to diff against: a property of
                        # the capsule, not a generator failure. Skip, never abort.
                        continue
                    src_parent = op_src[mut.path]
                    patch_text = make_unified_diff(src_parent, mut.source, mut.path)
                    patch_name = f"operator-{op_idx:02d}.patch"
                    patch_file = out_dir / patch_name
                    with open(patch_file, "w", encoding="utf-8") as pf:
                        pf.write(patch_text)

                    p_sha256 = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()
                    manifest_rec = {
                        "sha": sha,
                        "family": "operator",
                        "provenance": f"operator:{mut.category}:{mut.description}",
                        "patch_path": f"{patches_rel}/{sha12}/{patch_name}",
                        "patch_sha256": p_sha256,
                        "model": None,
                        "angle": None,
                        "prompt_sha256": None,
                        "context_kind": "region",
                        "context_chars": 0,
                        "why_wrong": None,
                        "distinguishing_input": None,
                        "approach": None,
                        "confidence": None,
                        "cost_usd": 0.0,
                        "elapsed_ms": 0.0,
                        "tool_events": 0,
                        "validation_reason": None,
                        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }
                    append_manifest(manifest_rec, manifest_path)

        # ---------------------------------------------------------------------
        # 3. SEMANTIC
        # ---------------------------------------------------------------------
        run_sem = family in (None, "semantic")
        if run_sem:
            planned["semantic_calls"] += len(prompts.ANGLES)
            if dry_run:
                print(f"  [semantic] Planned: {len(prompts.ANGLES)} LLM calls (Sonnet, 4 angles)")
            else:
                sources_parent = {}
                regions_by_path = {}
                reg_chunks = []
                mutable_paths = []
                sem_sources, sem_skipped = readable_parent_paths(
                    record.REPO, parent, code_paths)
                if sem_skipped:
                    print("  [semantic] skipped %d unreadable-at-parent path(s): %s"
                          % (len(sem_skipped), ", ".join(sorted(sem_skipped))))
                for p in [q for q in code_paths if q in sem_sources]:
                    src_p = sem_sources[p]
                    lines_added = regions.changed_lines(record.REPO, parent, sha, p, added_only=False)
                    regs_p = regions.enclosing_regions(src_p, lines_added)
                    if not regs_p:
                        continue
                    mutable_paths.append(p)
                    sources_parent[p] = src_p
                    regions_by_path[p] = regs_p
                    rt = regions.render_region(src_p, regs_p, changed=lines_added)
                    reg_chunks.append((p, rt))

                if not mutable_paths:
                    for sem_idx, angle in enumerate(prompts.ANGLES, 1):
                        manifest_rec = {
                            "sha": sha,
                            "family": "semantic",
                            "provenance": f"semantic:{angle}",
                            "patch_path": None,
                            "patch_sha256": None,
                            "model": "sonnet",
                            "angle": angle,
                            "prompt_sha256": None,
                            "context_kind": "region",
                            "context_chars": 0,
                            "why_wrong": None,
                            "distinguishing_input": None,
                            "approach": None,
                            "confidence": None,
                            "cost_usd": 0.0,
                            "elapsed_ms": 0.0,
                            "tool_events": 0,
                            "validation_reason": "not_minable:no_python_code_paths",
                            "raw_text": None,
                            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        }
                        append_manifest(manifest_rec, manifest_path)
                else:
                    ref_diff = validate.make_patch(record.REPO, parent, sha, mutable_paths)
                    formatted_chunks = []
                    for p, rt in reg_chunks:
                        if len(mutable_paths) > 1:
                            formatted_chunks.append(f"### FILE: {p}\n" + rt)
                        else:
                            formatted_chunks.append(rt)
                    regions_text = "\n".join(formatted_chunks)

                out_dir = patches_root / sha12
                out_dir.mkdir(parents=True, exist_ok=True)

                for sem_idx, angle in enumerate(prompts.ANGLES, 1):
                    prompt_text = prompts.build_mutant_prompt(
                        subject, regions_text, ref_diff, angle, ", ".join(mutable_paths)
                    )
                    prompt_sha = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()

                    res = llm.call(prompt_text, model="sonnet")
                    val_reason = None
                    data = {}

                    if res.tool_events != 0 or not res.ok:
                        val_reason = failure_kind_for(res)
                    else:
                        val = validate_response.validate(res.text, "mutant")
                        if not val.ok:
                            val_reason = val.reason
                        else:
                            data = val.data
                            try:
                                spliced = splice.splice_all(sources_parent, regions_by_path, data["region"])
                            except splice.SpliceError:
                                val_reason = "splice_error"
                            else:
                                for p, new_src in spliced.items():
                                    if not check_syntax(new_src):
                                        val_reason = "syntax_error"
                                        break
                                if val_reason is None:
                                    for p, new_src in spliced.items():
                                        if not check_drift(sources_parent[p], new_src, regions_by_path[p]):
                                            val_reason = "drift_guard"
                                            break

                    patch_path_str = None
                    p_sha256 = None

                    if val_reason is None:
                        diff_parts = []
                        for p in mutable_paths:
                            diff_parts.append(make_unified_diff(sources_parent[p], spliced[p], p))
                        patch_text = "".join(diff_parts)
                        patch_name = f"semantic-{sem_idx:02d}.patch"
                        patch_file = out_dir / patch_name
                        with open(patch_file, "w", encoding="utf-8") as pf:
                            pf.write(patch_text)

                        patch_path_str = f"{patches_rel}/{sha12}/{patch_name}"
                        p_sha256 = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()

                    manifest_rec = {
                        "sha": sha,
                        "family": "semantic",
                        "provenance": f"semantic:{angle}",
                        "patch_path": patch_path_str,
                        "patch_sha256": p_sha256,
                        "model": "sonnet",
                        "angle": angle,
                        "prompt_sha256": prompt_sha,
                        "context_kind": "region",
                        "context_chars": len(prompt_text),
                        "why_wrong": data.get("why_wrong"),
                        "distinguishing_input": data.get("distinguishing_input"),
                        "approach": None,
                        "confidence": data.get("confidence"),
                        "cost_usd": res.cost_usd,
                        "elapsed_ms": res.elapsed_ms,
                        "tool_events": res.tool_events,
                        "validation_reason": val_reason,
                        "raw_text": res.text if val_reason is not None else None,
                        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }
                    append_manifest(manifest_rec, manifest_path)

        # ---------------------------------------------------------------------
        # 4. ALTERNATE
        # ---------------------------------------------------------------------
        run_alt = family in (None, "alternate")
        # In a dry run no spec call was made, so `spec_text` is None for every
        # capsule and a spec-dependent gate would report zero alternates
        # planned -- silently hiding the entire too-strict control from the
        # plan. The dry run must predict what a real run WILL do, so it gates
        # only on what is knowable without calling the model.
        if dry_run:
            qualifies_alt = (len(code_paths) == 1)
        else:
            qualifies_alt = ((len(code_paths) == 1) and (spec_text is not None)
                             and (not spec_unclear) and (not spec_leaked))

        if run_alt:
            if qualifies_alt:
                planned["alternate_calls"] += 2
                if dry_run:
                    print("  [alternate] Planned: 2 LLM calls (Sonnet, whole-file context)")
                else:
                    path = code_paths[0]
                    alt_src, alt_skipped = readable_parent_paths(
                        record.REPO, parent, [path])
                    if path in alt_skipped:
                        print("  [alternate] skipped: %s unreadable at parent" % path)
                        continue
                    src_parent = alt_src[path]
                    # NOTE: build_alternate_prompt takes NO reference diff
                    prompt_text = prompts.build_alternate_prompt(subject, spec_text, src_parent, path)
                    prompt_sha = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()

                    out_dir = patches_root / sha12
                    out_dir.mkdir(parents=True, exist_ok=True)

                    for alt_idx in range(1, 3):
                        res = llm.call(prompt_text, model="sonnet")
                        val_reason = None
                        data = {}

                        if res.tool_events != 0 or not res.ok:
                            val_reason = failure_kind_for(res)
                        else:
                            val = validate_response.validate(res.text, "alternate")
                            if not val.ok:
                                val_reason = val.reason
                            else:
                                data = val.data
                                new_src = data.get("full_file", "")
                                if not check_syntax(new_src):
                                    val_reason = "syntax_error"

                        patch_path_str = None
                        p_sha256 = None

                        if val_reason is None:
                            patch_text = make_unified_diff(src_parent, data["full_file"], path)
                            patch_name = f"alternate-{alt_idx:02d}.patch"
                            patch_file = out_dir / patch_name
                            with open(patch_file, "w", encoding="utf-8") as pf:
                                pf.write(patch_text)

                            patch_path_str = f"{patches_rel}/{sha12}/{patch_name}"
                            p_sha256 = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()

                        manifest_rec = {
                            "sha": sha,
                            "family": "alternate",
                            "provenance": "alternate",
                            "patch_path": patch_path_str,
                            "patch_sha256": p_sha256,
                            "model": "sonnet",
                            "angle": None,
                            "prompt_sha256": prompt_sha,
                            "context_kind": "whole_file",
                            "context_chars": len(prompt_text),
                            "why_wrong": None,
                            "distinguishing_input": None,
                            "approach": data.get("approach"),
                            "confidence": data.get("confidence"),
                            "cost_usd": res.cost_usd,
                            "elapsed_ms": res.elapsed_ms,
                            "tool_events": res.tool_events,
                            "validation_reason": val_reason,
                            "raw_text": res.text if val_reason is not None else None,
                            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        }
                        append_manifest(manifest_rec, manifest_path)
            else:
                if dry_run:
                    reason = "multi-file capsule" if len(code_paths) != 1 else "spec unclear/leaked/missing"
                    print(f"  [alternate] Excluded ({reason})")

    if dry_run:
        print("\nSummary of planned work:")
        print(f"  Total capsules: {planned['capsules']}")
        print(f"  Spec calls: {planned['spec_calls']}")
        print(f"  Operator mutants: {planned['operator_mutants']} (mechanical, 0 LLM calls)")
        print(f"  Semantic calls: {planned['semantic_calls']}")
        print(f"  Alternate calls: {planned['alternate_calls']}")
        total_llm = planned['spec_calls'] + planned['semantic_calls'] + planned['alternate_calls']
        print(f"  Total LLM calls: {total_llm} (0 calls executed during dry-run)")
        print("=== End of Plan ===")


def main():
    parser = argparse.ArgumentParser(description="Mutant and alternate generation driver.")
    parser.add_argument("--pilot", action="store_true", help="Read pre-registered pilot capsules.")
    parser.add_argument(
        "--capsules",
        default=None,
        help="Path to a custom capsules JSON file to generate for instead of "
             "the pre-registered pilot set.",
    )
    parser.add_argument(
        "--family",
        choices=["operator", "semantic", "alternate", "spec"],
        default=None,
        help="Filter execution to a specific family.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Limit number of capsules to process.")
    parser.add_argument("--dry-run", action="store_true", help="Plan and print without making LLM calls or writing files.")
    parser.add_argument("--resume", action="store_true",
                        help="Skip capsules already generated cleanly; retry any the session limit interrupted.")
    args = parser.parse_args()

    run_generation(pilot=args.pilot, family=args.family, limit=args.limit,
                   dry_run=args.dry_run, capsules_path=args.capsules,
                   resume=args.resume)


if __name__ == "__main__":
    main()
