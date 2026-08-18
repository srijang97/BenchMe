"""Offline recovery script for stored generation failures (Task 2).

Re-validates stored raw_text of apparatus records in manifest.jsonl using the
fixed extractor, runs downstream checks (splice, syntax, drift), and produces
patches for newly-validating records.

NO LLM CALLS ARE MADE.

CLI:
    python recover.py           # --dry-run (default, report only)
    python recover.py --apply   # write patch files and update manifest.jsonl
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import generate
import prompts
import record
import regions
import splice
import validate
import validate_response

PATCHES_DIR = ROOT / "out" / "patches"
MANIFEST_PATH = PATCHES_DIR / "manifest.jsonl"
SESSION_LIMIT_PREFIX = "You've hit your session limit"


def run_recovery(manifest_path=MANIFEST_PATH, patches_dir=PATCHES_DIR, apply=False):
    if not manifest_path.exists():
        print(f"Manifest file not found: {manifest_path}")
        return

    all_records = []
    with open(manifest_path, "r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                all_records.append(json.loads(line))

    validated_records = record.read_all(record.VALIDATED)
    pilot_capsules = {}
    try:
        pilot_capsules = {c["sha"]: c for c in generate.load_pilot_capsules()}
    except Exception:
        pass

    apparatus_records = [r for r in all_records if r.get("validation_reason") == "apparatus"]
    total_apparatus = len(apparatus_records)

    session_limit_records = []
    empty_text_records = []
    candidate_records = []

    for r in apparatus_records:
        raw = r.get("raw_text") or ""
        if raw.startswith(SESSION_LIMIT_PREFIX):
            session_limit_records.append(r)
        elif not raw.strip():
            empty_text_records.append(r)
        else:
            candidate_records.append(r)

    # Track alternate call indices per sha across the manifest
    sha_alt_counts = {}
    alt_index_map = {}
    for idx, r in enumerate(all_records):
        if r.get("family") == "alternate":
            sha = r["sha"]
            sha_alt_counts[sha] = sha_alt_counts.get(sha, 0) + 1
            alt_index_map[idx] = sha_alt_counts[sha]

    now_validated_count = 0
    gate_counts = {
        "splice_error": 0,
        "syntax_error": 0,
        "drift_guard": 0,
        "passed": 0,
    }

    new_manifest_records = []

    for idx, r in enumerate(all_records):
        if r.get("validation_reason") != "apparatus" or r not in candidate_records:
            new_manifest_records.append(r)
            continue

        raw_text = r["raw_text"]
        family = r.get("family")
        kind = "mutant" if family == "semantic" else "alternate"
        val = validate_response.validate(raw_text, kind)

        if not val.ok:
            # Remains unparseable/apparatus
            new_manifest_records.append(r)
            continue

        now_validated_count += 1
        data = val.data
        sha = r["sha"]
        sha12 = sha[:12]
        cap = pilot_capsules.get(sha, {})
        val_rec = validated_records.get(sha, {})
        parent = cap.get("parent", val_rec.get("parent"))
        full_files = val_rec.get("files", cap.get("source_files", []))
        test_paths, code_paths = validate.split_paths(full_files)

        val_reason = None
        patch_text = None
        spliced = {}

        if family == "semantic":
            sources_parent = {}
            regions_by_path = {}
            for p in code_paths:
                src_p = generate.get_file_content(record.REPO, parent, p)
                sources_parent[p] = src_p
                lines_added = regions.changed_lines(record.REPO, parent, sha, p, added_only=False)
                regs_p = regions.enclosing_regions(src_p, lines_added)
                regions_by_path[p] = regs_p

            try:
                spliced = splice.splice_all(sources_parent, regions_by_path, data.get("region", ""))
            except splice.SpliceError:
                val_reason = "splice_error"
            else:
                for p, new_src in spliced.items():
                    if not generate.check_syntax(new_src):
                        val_reason = "syntax_error"
                        break
                if val_reason is None:
                    for p, new_src in spliced.items():
                        if not generate.check_drift(sources_parent[p], new_src, regions_by_path[p]):
                            val_reason = "drift_guard"
                            break

            if val_reason is None:
                diff_parts = []
                for p in code_paths:
                    diff_parts.append(generate.make_unified_diff(sources_parent[p], spliced[p], p))
                patch_text = "".join(diff_parts)

                angle = r.get("angle")
                if not angle and r.get("provenance", "").startswith("semantic:"):
                    angle = r["provenance"].split("semantic:", 1)[1]
                sem_idx = prompts.ANGLES.index(angle) + 1 if angle in prompts.ANGLES else 1
                patch_name = f"semantic-{sem_idx:02d}.patch"

        elif family == "alternate":
            path = code_paths[0]
            src_parent = generate.get_file_content(record.REPO, parent, path)
            new_src = data.get("full_file", "")
            if not generate.check_syntax(new_src):
                val_reason = "syntax_error"
            else:
                patch_text = generate.make_unified_diff(src_parent, new_src, path)
                alt_idx = alt_index_map.get(idx, 1)
                patch_name = f"alternate-{alt_idx:02d}.patch"

        patch_path_str = None
        p_sha256 = None

        if val_reason is None:
            gate_counts["passed"] += 1
            patch_path_str = f"miner/out/patches/{sha12}/{patch_name}"
            p_sha256 = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()
            if apply:
                out_dir = patches_dir / sha12
                out_dir.mkdir(parents=True, exist_ok=True)
                with open(out_dir / patch_name, "w", encoding="utf-8") as pf:
                    pf.write(patch_text)
        else:
            gate_counts[val_reason] = gate_counts.get(val_reason, 0) + 1

        rec_updated = dict(r)
        rec_updated["validation_reason"] = val_reason
        rec_updated["raw_text"] = raw_text if val_reason is not None else None
        rec_updated["patch_path"] = patch_path_str
        rec_updated["patch_sha256"] = p_sha256
        if family == "semantic":
            rec_updated["why_wrong"] = data.get("why_wrong")
            rec_updated["distinguishing_input"] = data.get("distinguishing_input")
        elif family == "alternate":
            rec_updated["approach"] = data.get("approach")
        rec_updated["confidence"] = data.get("confidence")
        rec_updated["recovered"] = True
        new_manifest_records.append(rec_updated)

    if apply:
        temp_path = manifest_path.with_suffix(".jsonl.tmp")
        with open(temp_path, "w", encoding="utf-8") as fh:
            for rec in new_manifest_records:
                fh.write(json.dumps(rec, sort_keys=True) + "\n")
        temp_path.replace(manifest_path)

    mode_str = "APPLIED" if apply else "DRY RUN (default -- pass --apply to execute)"
    print(f"=== Offline Recovery Report ({mode_str}) ===")
    print(f"Total apparatus records in manifest: {total_apparatus}")
    print(f"  - Genuine session-limit apparatus (cost 0): {len(session_limit_records)}")
    if session_limit_records:
        sample_verbatim = repr(session_limit_records[0]["raw_text"][:61])
        print(f"    Verbatim sample: {sample_verbatim}")
    print(f"  - Empty/missing response text apparatus: {len(empty_text_records)}")
    print(f"  - Recoverable candidate records (non-empty raw_text): {len(candidate_records)} of {total_apparatus}")
    print("")
    print(f"Recovery Results for {len(candidate_records)} candidates:")
    print(f"  - Now validate: {now_validated_count} of {len(candidate_records)}")
    print(f"  - Survived all downstream gates (patches created): {gate_counts["passed"]}")
    print("  - Rejected by downstream gates:")
    print(f"      splice_error: {gate_counts["splice_error"]}")
    print(f"      syntax_error: {gate_counts["syntax_error"]}")
    print(f"      drift_guard:  {gate_counts["drift_guard"]}")
    print("")
    remaining_apparatus = len(session_limit_records) + len(empty_text_records) + (len(candidate_records) - now_validated_count)
    print(f"Remaining apparatus records: {remaining_apparatus}")
    if session_limit_records:
        print(f"  - {len(session_limit_records)} session limit: {repr(session_limit_records[0]["raw_text"][:61])}")
    if empty_text_records:
        print("  - {0} empty response text (harness error with no response text)".format(len(empty_text_records)))


def main():
    parser = argparse.ArgumentParser(description="Offline recovery script for stored generation failures.")
    parser.add_argument("--apply", action="store_true", help="Apply corrections: write patch files and update manifest.jsonl.")
    args = parser.parse_args()
    run_recovery(apply=args.apply)


if __name__ == "__main__":
    main()
