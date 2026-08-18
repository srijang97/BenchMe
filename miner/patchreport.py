import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATCHRUNS = ROOT / "out" / "patchruns.jsonl"
PILOT_CAPSULES = ROOT / "out" / "pilot_capsules.json"

# Verdicts that mean OUR tooling failed, not a verdict about the patch itself.
# They are never pooled into a survival denominator and a control whose latest
# record is one of these has not been cleanly measured.
APPARATUS_OR_ERROR = ("apparatus", "error")


def read_patchruns(path=PATCHRUNS):
    p = Path(path)
    if not p.exists():
        return []
    records = []
    with open(p, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def is_control(r):
    return "required_verdict" in r or r.get("provenance", "").startswith("control:")


def control_key(r):
    return (r.get("sha"), r.get("provenance"))


def candidate_key(r):
    # patch_path uniquely identifies a candidate patch; fall back to the
    # (sha, provenance, family) triple when patch_path is absent.
    return r.get("patch_path") or (r.get("sha"), r.get("provenance"), r.get("family"))


def dedupe_last_wins(records, keyfn):
    """Newest attempt supersedes older: keep the LAST record per key.

    patchruns.jsonl is append-only, so file order is chronological order.
    Returns (latest_by_key, superseded) where superseded holds every older
    record that a later attempt replaced (never silently dropped).
    """
    latest = {}
    superseded = []
    for r in records:
        key = keyfn(r)
        if key in latest:
            superseded.append(latest[key])
        latest[key] = r
    return latest, superseded


def load_planned_controls(capsules_path=PILOT_CAPSULES):
    """Planned control pairs = len(capsules) x 2 controls (control:null, control:gold).

    Falls back to the known pilot protocol (30 capsules x 2 controls) when the
    capsules file is missing or unreadable.
    """
    n_capsules = 30
    try:
        with open(capsules_path, encoding="utf-8") as fh:
            data = json.load(fh)
        capsules = data.get("capsules") or []
        if capsules:
            n_capsules = len(capsules)
    except Exception:
        pass
    return n_capsules * 2, n_capsules


def generate_report_text(records, capsules_path=PILOT_CAPSULES):
    lines = []
    lines.append("=== BENCHME PATCH RUN REPORT ===")
    lines.append("")

    # 0. Controls, deduplicated by (sha, provenance), last record wins.
    controls = [r for r in records if is_control(r)]
    planned, n_capsules = load_planned_controls(capsules_path)
    ctrl_latest, ctrl_superseded = dedupe_last_wins(controls, control_key)
    ctrl_pairs = list(ctrl_latest.values())
    n_run = len(ctrl_pairs)

    matched = sum(
        1 for r in ctrl_pairs if r.get("verdict") == r.get("required_verdict")
    )
    not_clean = [
        r for r in ctrl_pairs if r.get("verdict") in APPARATUS_OR_ERROR
    ]

    # Conflicts: two or more clean (non-apparatus/error) verdicts for one pair.
    by_pair = {}
    for r in controls:
        by_pair.setdefault(control_key(r), []).append(r)
    conflicts = []
    for key, recs in by_pair.items():
        clean = [
            r.get("verdict") for r in recs if r.get("verdict") not in APPARATUS_OR_ERROR
        ]
        if len(recs) >= 2 and len(set(clean)) > 1:
            conflicts.append((key, recs))

    lines.append("--- CONTROLS ---")
    lines.append(
        f"Matched required verdict: {matched} / {planned} "
        f"(denominator: {n_capsules} pilot capsules x 2 controls)"
    )
    if n_run == planned:
        lines.append(f"All {planned} control pairs have run")
    else:
        lines.append(f"{n_run} of {planned} control pairs run so far")
    lines.append(f"Controls not yet cleanly measured: {len(not_clean)}")
    for r in not_clean:
        reason = (r.get("reason") or "").strip() or "(no reason recorded)"
        lines.append(
            f"  {r.get('sha')} {r.get('provenance')} "
            f"latest={r.get('verdict')} reason={reason}"
        )
    if conflicts:
        lines.append(
            f"--- CONTROL CONFLICTS (disagreeing clean verdicts for one pair): "
            f"{len(conflicts)} ---"
        )
        for key, recs in conflicts:
            clean = sorted(
                {r.get("verdict") for r in recs if r.get("verdict") not in APPARATUS_OR_ERROR}
            )
            lines.append(
                f"  CONFLICT! sha={key[0]} provenance={key[1]} "
                f"required_verdict={recs[-1].get('required_verdict')} "
                f"clean_verdicts_seen={clean} newest={recs[-1].get('verdict')}"
            )
    else:
        lines.append("Control conflicts: 0")
    lines.append("")

    # 0b. Candidates, deduplicated by patch_path, last record wins.
    candidates = []
    for r in records:
        if is_control(r):
            continue
        fam = r.get("family")
        if not fam:
            prov = r.get("provenance", "")
            if prov.startswith("operator:"):
                fam = "operator"
            elif prov.startswith("semantic:"):
                fam = "semantic"
            elif prov == "alternate" or prov.startswith("alternate:"):
                fam = "alternate"
        if fam:
            r_copy = dict(r)
            r_copy["family"] = fam
            candidates.append(r_copy)

    cand_latest, cand_superseded = dedupe_last_wins(candidates, candidate_key)
    lines.append("--- SUPERSEDED RECORDS (older attempts dropped by last-record-wins dedup) ---")
    lines.append(
        f"Control records superseded by a later attempt: {len(ctrl_superseded)} "
        f"(apparatus/error: "
        f"{sum(1 for r in ctrl_superseded if r.get('verdict') in APPARATUS_OR_ERROR)})"
    )
    lines.append(
        f"Candidate records superseded by a later attempt: {len(cand_superseded)} "
        f"(apparatus/error: "
        f"{sum(1 for r in cand_superseded if r.get('verdict') in APPARATUS_OR_ERROR)})"
    )
    lines.append("")

    # 1. Candidates by Family
    families = ["operator", "semantic", "alternate"]
    verdict_kinds = [
        "killed", "killed:regression", "unstable", "survived",
        "invalid", "apparatus", "error"
    ]

    lines.append("--- CANDIDATES BY FAMILY ---")
    for fam in families:
        fam_recs = [r for r in cand_latest.values() if r.get("family") == fam]
        attempted = len(fam_recs)
        counts = {
            vk: sum(1 for r in fam_recs if r.get("verdict") == vk)
            for vk in verdict_kinds
        }

        excluded = counts["invalid"] + counts["apparatus"] + counts["error"]
        evaluated = attempted - excluded
        survived = counts["survived"]
        survival_rate_pct = (survived / evaluated * 100.0) if evaluated > 0 else 0.0

        lines.append(f"Family: {fam} (attempted denominator: {attempted})")
        lines.append("  Verdicts:")
        for vk in verdict_kinds:
            lines.append(f"    {vk}: {counts[vk]}")
        lines.append(f"  Evaluated denominator (attempted - excluded): {evaluated}")
        lines.append(
            f"  Excluded count: {excluded} "
            f"(invalid: {counts['invalid']}, apparatus: {counts['apparatus']}, error: {counts['error']})"
        )
        lines.append(f"  Survival rate: {survived} / {evaluated} = {survival_rate_pct:.1f}%")
        lines.append("")

    # 2. Per-capsule Headline Quantity
    by_sha = {}
    for r in cand_latest.values():
        by_sha.setdefault(r["sha"], []).append(r)

    total_capsules = len(by_sha)
    capsules_with_survivor = sum(
        1 for sha, recs in by_sha.items()
        if any(r.get("verdict") == "survived" for r in recs)
    )
    lines.append("--- PER-CAPSULE HEADLINE ---")
    lines.append(
        f"Capsules admitting at least one surviving candidate patch: "
        f"{capsules_with_survivor} / {total_capsules} "
        f"(denominator: {total_capsules} capsules with candidate patches)"
    )
    lines.append("")

    # 3. Operator Mutants Breakdown by Provenance / Angle
    op_recs = [r for r in cand_latest.values() if r.get("family") == "operator"]
    by_prov = {}
    for r in op_recs:
        key = r.get("provenance") or r.get("angle") or "unknown"
        by_prov.setdefault(key, []).append(r)

    lines.append("--- OPERATOR BREAKDOWN BY PROVENANCE / ANGLE ---")
    lines.append(f"Total operator records: {len(op_recs)}")
    for key in sorted(by_prov):
        recs = by_prov[key]
        n_att = len(recs)
        vk_counts = {
            vk: sum(1 for r in recs if r.get("verdict") == vk)
            for vk in verdict_kinds
        }
        counts_str = ", ".join(
            f"{vk}={vk_counts[vk]}" for vk in verdict_kinds if vk_counts[vk] > 0
        )
        lines.append(f"  {key} (denominator: {n_att}): {counts_str or 'none'}")

    return chr(10).join(lines)


def main(argv=None):
    if argv is None:
        argv = sys.argv
    path = argv[1] if len(argv) > 1 else PATCHRUNS
    records = read_patchruns(path)
    print(generate_report_text(records))
    return 0


if __name__ == "__main__":
    sys.exit(main())
