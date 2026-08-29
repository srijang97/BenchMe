"""Re-derive the `import_block_kind` sub-label for `rejected:base_import_blocked`
candidates whose stored label is unreliable.

Why this exists: before the 2026-08-14 repair, the runner stored only the
FIRST line of each collect error (`first_collect_error`), so the old parser
read the pytest wrapper header ("ImportError while importing test module
'...'") and labelled 29 of 30 blocks `other`. The full root-cause line was
never written to disk, so the only way to re-derive the sub-label is a fresh
run of the BEFORE side and a read of the reporter plugin's FULL message.

Status discipline (never blurred):

    rejected:<reason>  a verdict about the COMMIT
    not_minable:<why>  outside the method
    apparatus          OUR tooling failed
    error              miner bug / transient infra (NON-terminal)

This harness touches sub-labels ONLY (P8 of the design spec). It never writes
to `validated.jsonl`, never mutates an existing record, and never writes a
status field. Corrections create a NEW version; nothing is rewritten in place.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import adjudicate  # noqa: E402
import outcomes  # noqa: E402
import quarters  # noqa: E402
import record  # noqa: E402
import runner  # noqa: E402
import validate  # noqa: E402

OUT = ROOT / "out"
REDERIVED = OUT / "rederived.jsonl"

def select_candidates(quarter):
    """Candidates whose LAST validated.jsonl record is
    `rejected:base_import_blocked` for the quarter. Append-only,
    last-write-wins."""
    done = record.read_all(record.VALIDATED)
    return sorted(
        (r for r in done.values()
         if r.get("quarter") == quarter
         and r.get("status") == "rejected:base_import_blocked"),
        key=lambda r: r["sha"])


def _root_cause_line(message):
    """The VERBATIM root-cause line from a reporter plugin message.

    Mirrors adjudicate.import_block_kind's selection rule (design spec 3.2):
    the LAST `^E`-prefixed line when one exists, else the FIRST line. Kept here so
    the record carries the exact line the label was derived from; the label
    itself comes from adjudicate.import_block_kind, never from this helper.
    """
    msg = message or ""
    e_lines = [line for line in msg.splitlines() if line[:1] == "E"]
    return (e_lines[-1] if e_lines else (msg.splitlines() or [""])[0]).strip()


def _runnable_targets(container, workdir, tests):
    """Reuse runner's own target selection (its existence probe and
    NON_PYTEST_TEST_DIRS / conftest filtering). Returns (paths, err)."""
    found = runner._runnable_targets(container, workdir, tests)
    return found.paths, found.err


def rederive_one(container, cand, anchored, dry_run):
    """Re-run the BEFORE side for one candidate and re-derive its sub-label.

    Mirrors runner._measure's before-side sequence exactly: checkout the
    PARENT, align the core pin, apply ONLY the test patch, run pytest on the
    same targets with the same argv, parse the reporter report, and let
    adjudicate.import_block_kind classify from the collect records. The code
    patch is NOT applied and the after side is NOT run -- the verdict already
    established the after side cleared (P8: sub-label only).

    Returns a record dict for rederived.jsonl. Never writes a status field.
    """
    sha = cand["sha"]
    parent = cand["parent"]
    workdir = f"/work/rederive-{sha[:12]}"
    logs = OUT / "logs" / sha[:12]
    logs.mkdir(parents=True, exist_ok=True)
    out = {
        "sha": sha,
        "quarter": cand["quarter"],
        "old_import_block_kind": cand.get("import_block_kind"),
        "new_import_block_kind": None,
        "collect_messages": {},
        "root_cause_lines": {},
        "anchored": anchored,
        "dry_run": dry_run,
        "ok": None,
        "failure": None,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if dry_run:
        out["ok"] = True
        return out

    try:
        tests, code = validate.split_paths(cand["files"])
        if not tests:
            out.update(ok=False,
                       failure="apparatus: no test paths in candidate files")
            return out

        fail = runner._checkout(container, parent, workdir)
        if fail:
            out.update(ok=False, failure=f"{fail.status}: {fail.reason}")
            return out

        cand_pin = cand.get("core_pin")
        if cand_pin:
            fail = runner._align_core_pin(container, workdir, cand_pin)
            if fail:
                out.update(ok=False, failure=f"{fail.status}: {fail.reason}")
                return out

        try:
            test_patch = validate.make_patch(record.REPO, parent, sha, tests)
        except RuntimeError as exc:
            out.update(ok=False, failure=f"apparatus: make_patch: {exc}"[:300])
            return out

        # BEFORE side only: apply ONLY the test patch. The code patch is
        # deliberately NOT applied -- the verdict already established the
        # after side cleared, and re-running it would re-litigate a settled
        # verdict (design spec section 5).
        fail = runner._apply(container, workdir, test_patch, "test")
        if fail:
            out.update(ok=False, failure=f"{fail.status}: {fail.reason}")
            return out

        found = _runnable_targets(container, workdir, tests)
        if found[1]:
            out.update(ok=False, failure=f"apparatus: {found[1]}")
            return out
        targets = found[0]
        if not targets:
            out.update(
                ok=False,
                failure="apparatus: no runnable pytest target among the "
                        "touched test paths")
            return out

        try:
            _before, before_records, before_collect, _ = runner._pytest(
                container, workdir, targets,
                logs / f"before.{sha[:12]}.log", "before")
        except ValueError as exc:
            out.update(ok=False, failure=f"apparatus: before report: {exc}"[:300])
            return out

        cleared = [r.nodeid for r in before_collect]
        messages = {r.nodeid: r.message for r in before_collect}
        kind = adjudicate.import_block_kind(before_records, cleared)
        out["new_import_block_kind"] = kind
        out["collect_messages"] = messages
        out["root_cause_lines"] = {
            nodeid: _root_cause_line(msg) for nodeid, msg in messages.items()}
        out["ok"] = True
        return out
    except runner.ContainerLost as exc:
        # The container can no longer be trusted; the caller tears it down.
        out.update(ok=False, failure=f"error: container lost: {exc}")
        raise
    except Exception as exc:  # noqa: BLE001 - book as error, keep the sweep going
        import traceback
        out.update(ok=False,
                   failure=f"error: {traceback.format_exc()[-1500:]}")
        return out
    finally:
        if not dry_run:
            try:
                quarters.exec_in(container, ["rm", "-rf", workdir], timeout=300)
            except Exception:  # noqa: BLE001 - cleanup must never mask the result
                pass


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Re-derive import_block_kind sub-labels for "
                    "rejected:base_import_blocked candidates.")
    parser.add_argument("--quarter", required=True,
                        help="quarter, e.g. 2023Q3")
    parser.add_argument("--dry-run", action="store_true",
                        help="select candidates only; do not touch Docker")
    parser.add_argument("--limit", type=int, default=None,
                        help="maximum number of candidates to process")
    args = parser.parse_args(argv)

    candidates = select_candidates(args.quarter)
    if args.limit is not None:
        candidates = candidates[: args.limit]
    if not candidates:
        print(f"no rejected:base_import_blocked candidates for {args.quarter}")
        return 0

    print(f"selected {len(candidates)} candidate(s) for {args.quarter}:")
    for c in candidates:
        print(f"  {c['sha'][:12]} old={c.get('import_block_kind')!r} "
              f"files={len(c.get('before_collect_errors') or [])} "
              f"cleared={c.get('before_collect_errors')}")
    if args.dry_run:
        print("dry run: no container work done")
        return 0

    img = quarters.build_quarter_image(record.REPO, args.quarter, record.LOGS)
    if img.tag is None:
        if img.skip:
            print(f"{args.quarter}: {img.reason}; nothing to mine here")
            return 1
        print(f"image build failed for {args.quarter}: {img.reason}")
        return 1
    if not img.anchored:
        print(f"WARNING: {args.quarter} is NOT anchored -- the frozen export "
              f"did not run, so this image holds modern dependencies wearing "
              f"the quarter's name.")

    cid = quarters.start_container(img.tag, f"miner-rederive-{args.quarter.lower()}")
    if not cid:
        print("container would not start")
        return 1
    err = quarters.install_reporter(cid)
    if err:
        quarters.stop_container(cid)
        print(err)
        return 1

    written = 0
    try:
        for cand in candidates:
            rec = rederive_one(cid, cand, img.anchored, dry_run=False)
            if rec.get("ok"):
                written += 1
            record.append(REDERIVED, rec)
            status = rec.get("new_import_block_kind")
            if rec.get("ok"):
                print(f"  {cand['sha'][:12]} old="
                      f"{rec['old_import_block_kind']!r} new={status!r}")
            else:
                print(f"  {cand['sha'][:12]} FAILED: {rec.get('failure')}")
    finally:
        quarters.stop_container(cid)
    print(f"appended {written} of {len(candidates)} records to "
          f"{REDERIVED}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
