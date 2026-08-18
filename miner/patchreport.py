import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATCHRUNS = ROOT / "out" / "patchruns.jsonl"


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


def generate_report_text(records):
    lines = []
    lines.append("=== BENCHME PATCH RUN REPORT ===")
    lines.append("")

    # 1. Controls
    controls = [
        r for r in records
        if "required_verdict" in r or r.get("provenance", "").startswith("control:")
    ]
    matched = sum(1 for r in controls if r.get("verdict") == r.get("required_verdict"))
    denom_ctrl = len(controls)
    lines.append("--- CONTROLS ---")
    lines.append(f"Matched required verdict: {matched} / {denom_ctrl} (denominator: {denom_ctrl} planned control runs)")
    lines.append("")

    # 2. Candidates by Family
    candidates = []
    for r in records:
        if r in controls:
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

    families = ["operator", "semantic", "alternate"]
    verdict_kinds = [
        "killed", "killed:regression", "unstable", "survived",
        "invalid", "apparatus", "error"
    ]

    lines.append("--- CANDIDATES BY FAMILY ---")
    for fam in families:
        fam_recs = [r for r in candidates if r.get("family") == fam]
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

    # 3. Per-capsule Headline Quantity
    by_sha = {}
    for r in candidates:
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

    # 4. Operator Mutants Breakdown by Provenance / Angle
    op_recs = [r for r in candidates if r.get("family") == "operator"]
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
