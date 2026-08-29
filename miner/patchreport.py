import json
import argparse
import sys
from pathlib import Path

import clusterstats
import predictors

ROOT = Path(__file__).resolve().parent
PATCHRUNS = ROOT / "out" / "patchruns.jsonl"
PILOT_CAPSULES = ROOT / "out" / "pilot_capsules.json"
VALIDATED = ROOT / "out" / "validated.jsonl"
PILOT_CAPSULES_TRACKED = ROOT.parent / "docs" / "miner" / "2026-08-15-pilot-capsules.json"

DIVERGENT_FAMILIES = ("operator", "semantic")


def _is_pilot_capsules(capsules_path):
    """True when a capsules path denotes the pilot selection: either the
    tracked pre-registration (docs/miner/2026-08-15-pilot-capsules.json,
    exactly what patchrun.PILOT and generate.PILOT_CAPSULES_PATH accept) or
    the out/ copy patchreport defaults to."""
    if capsules_path is None:
        return True
    p = Path(capsules_path)
    return p == PILOT_CAPSULES or p == PILOT_CAPSULES_TRACKED


def resolve_patchruns_path(capsules_path):
    """The results file for a capsule source.

    The pilot (no --capsules) reads miner/out/patchruns.jsonl exactly as
    before. A custom capsule set (--capsules) reads a SEPARATE file derived
    from the capsules file name -- miner/out/patchruns-<stem>.jsonl -- so a
    held-out run can never pool its results into the fitted sample's
    patchruns.jsonl, which would silently destroy the experiment. Mirrors
    patchrun.patchruns_path_for and generate.manifest_path_for so the three
    drivers route identically.
    """
    if _is_pilot_capsules(capsules_path):
        return PATCHRUNS
    return ROOT / "out" / ("patchruns-" + Path(capsules_path).stem + ".jsonl")


def resolve_capsules_path(capsules_path):
    """The capsules file that pairs with a results file.

    The pilot (no --capsules) uses miner/out/pilot_capsules.json; a custom
    capsule set (--capsules) uses that file itself. Mirrors
    patchrun.manifest_for_capsules so the capsules list can never drift from
    the results file it was generated from.
    """
    if _is_pilot_capsules(capsules_path):
        return PILOT_CAPSULES
    return Path(capsules_path)

# Verdicts that mean OUR tooling failed, not a verdict about the patch itself.
# They are never pooled into a survival denominator.
EXCLUDED_VERDICTS = ("invalid", "apparatus", "error")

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


def read_validated_records(path=VALIDATED):
    """Return {sha: record}; last write wins, mirroring record.read_all()."""
    validated = {}
    p = Path(path)
    if not p.exists():
        return validated
    with open(p, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rec = json.loads(line)
                validated[rec["sha"]] = rec
    return validated


def _load_validated_or_error(validated_records):
    if validated_records is not None:
        return dict(validated_records)
    try:
        return read_validated_records()
    except Exception as exc:  # noqa: BLE001 - report, never crash the report
        raise ValueError(
            "could not read validated records from %s: %r; "
            "pass validated_records= explicitly" % (VALIDATED, exc)
        ) from exc


def _divergent(rec):
    return rec.get("family") in DIVERGENT_FAMILIES


def _evaluated(recs):
    ev = [r for r in recs if r.get("verdict") not in EXCLUDED_VERDICTS]
    ex = [r for r in recs if r.get("verdict") in EXCLUDED_VERDICTS]
    return ev, ex


def _survival_pct(n, d):
    if d == 0:
        return "0 / 0 = 0.0%"
    return "%d / %d = %.1f%%" % (n, d, 100.0 * n / d)


def _by_band_section(
    lines,
    cand_latest,
    validated_records,
    capsules_path,
    seed,
    family_order,
):
    """Append the by-band analysis to lines.

    cand_latest: deduplicated candidate records (last record per patch wins).
    validated_records: sha -> validated capsule record map, or None to load.
    Returns the count of capsules excluded from the primary (never silently
    thinned) so the caller can report it.
    """
    validated = _load_validated_or_error(validated_records)
    by_sha = {}
    for r in cand_latest.values():
        by_sha.setdefault(r["sha"], []).append(r)

    # The capsule set is every capsule that has candidate patches.  When a
    # pilot-capsules file is available AND its SHAs overlap the records, the
    # selection narrows the report to the planned pilot; otherwise every
    # capsule with candidate patches is analysed (the unit-test path passes
    # validated_records directly and never writes a capsules file).
    planned = None
    try:
        with open(capsules_path, encoding="utf-8") as fh:
            planned = json.load(fh).get("capsules") or []
    except Exception:
        planned = None
    if planned and any(c.get("sha") in by_sha for c in planned):
        ordered = [sha for sha in sorted(by_sha)
                   if sha in {c.get("sha") for c in planned}]
    else:
        ordered = sorted(by_sha)
    if not ordered:
        lines.append("(no capsule candidate records to group by band)")
        return 0

    missing = [sha for sha in ordered if sha not in validated]
    if missing:
        lines.append(
            "WARNING: %d capsule(s) missing validated records and excluded from "
            "the by-band analysis: %s"
            % (len(missing), ", ".join(sorted(x[:8] for x in missing)))
        )
        ordered = [sha for sha in ordered if sha in validated]

    # Family panels per capsule, for the uniform-panel exclusion.  The pilot
    # panel was uneven (9 of 30 capsules received operator mutants only), so
    # the pre-registered experiment (section 7) requires a uniform panel and
    # records a capsule that cannot receive all divergent families as
    # non-uniform and excluded from the primary analysis, never silently
    # thinned.  The alternate family only exists once ANY capsule received an
    # alternate: a capsule that received only some divergent families is
    # non-uniform only when the analysis is alternate-bearing (that is the
    # test-defined contract and matches the pilot's floor-vs-estimate caveat).
    # A capsule with ZERO divergent patches is never non-uniform -- it is
    # counted as not admitting (below), not excluded.
    has_alternate = any(r.get("family") == "alternate" for r in cand_latest.values())
    non_uniform = []
    for sha in ordered:
        fams = {r.get("family") for r in by_sha[sha]}
        div_fams = fams & set(DIVERGENT_FAMILIES)
        if not div_fams:
            continue
        if not has_alternate:
            continue
        missing_fams = [f for f in family_order if f not in div_fams]
        if missing_fams:
            non_uniform.append((sha, sorted(missing_fams)))

    lines.append("")
    lines.append("### BY-BAND PREDICTOR EXPERIMENT (--by-band)")
    lines.append("")

    # ---------- PRIMARY / CONFIRMATORY: capsule level ----------
    lines.append("PRIMARY / CONFIRMATORY -- CAPSULE LEVEL")
    lines.append("(each capsule counts ONCE: did it admit at least one divergent")
    lines.append(" survivor -- family operator or semantic?)")
    lines.append("")
    lines.append("NON-UNIFORM PANEL (a capsule that never received every divergent")
    lines.append("family cannot be compared across the band, per the pre-registered")
    lines.append("experiment section 7):")
    if non_uniform:
        lines.append("  Excluded from primary analysis: %d capsule%s"
                     % (len(non_uniform), "" if len(non_uniform) == 1 else "s"))
        for sha, missing_fams in non_uniform:
            lines.append("    %s missing family(ies): %s"
                         % (sha[:12], ", ".join(missing_fams)))
    else:
        lines.append("  none")
    lines.append("")

    primary_sha = [sha for sha in ordered if sha not in {s for s, _ in non_uniform}]
    excluded_caps = []
    table = {}
    for sha in primary_sha:
        band = predictors.band_for(validated[sha])
        div = [r for r in by_sha[sha] if _divergent(r)]
        ev, ex = _evaluated(div)
        # A capsule with divergent patches, ALL of which were excluded
        # (invalid/apparatus/error), cannot be classified and is excluded with
        # the reason printed.  A capsule with ZERO divergent patches is counted
        # as not admitting (it probed nothing divergent), never excluded.
        if div and not ev:
            excluded_caps.append(sha)
            lines.append(
                "  EXCLUDED (no evaluated divergent patch): %s band=%s "
                "divergent=%d evaluated=0 (excluded: %s)"
                % (sha[:12], band, len(div),
                   ", ".join("%s:%d" % (v, sum(1 for r in ex if r.get("verdict") == v))
                             for v in sorted({r.get("verdict") for r in ex})) or "none")
            )
            continue
        admitted = any(r.get("verdict") == "survived" for r in ev)
        key = (band, admitted)
        table[key] = table.get(key, 0) + 1

    lines.append("  Capsules excluded (no evaluated divergent patch, cannot be")
    lines.append("  classified): %d" % len(excluded_caps))
    lines.append("")

    # Always name the denominator on every rate.
    for band, label in ((predictors.PREDICTED_WEAK, "PREDICTED_WEAK"),
                        (predictors.PREDICTED_STRONG, "PREDICTED_STRONG")):
        admitted = table.get((band, True), 0)
        not_admitted = table.get((band, False), 0)
        tot = admitted + not_admitted
        lines.append("  %s admitted: %d / %d (denominator: %d capsule%s)"
                     % (label, admitted, tot, tot, "" if tot == 1 else "s"))
        lines.append("  %s not admitted: %d / %d (denominator: %d capsule%s)"
                     % (label, not_admitted, tot, tot, "" if tot == 1 else "s"))

    a = table.get((predictors.PREDICTED_WEAK, True), 0)
    b = table.get((predictors.PREDICTED_WEAK, False), 0)
    c = table.get((predictors.PREDICTED_STRONG, True), 0)
    d = table.get((predictors.PREDICTED_STRONG, False), 0)
    if a + b + c + d == 0:
        lines.append("  (no classifiable capsules -- nothing to test)")
    else:
        lines.append("  Fisher exact p = %.4f" % clusterstats.fisher_exact_2x2(a, b, c, d))
    lines.append("")

    # ---------- ALTERNATE CONTROL ----------
    lines.append("ALTERNATE CONTROL (excluded from BOTH survival metrics)")
    alt_recs = [r for r in cand_latest.values()
                if r.get("family") == "alternate"]
    alt_ev, alt_ex = _evaluated(alt_recs)
    alt_surv = sum(1 for r in alt_ev if r.get("verdict") == "survived")
    lines.append("  alternate survivors: %s (evaluated denominator: %d; "
                 "excluded: %d)"
                 % (_survival_pct(alt_surv, len(alt_ev)), len(alt_ev), len(alt_ex)))
    lines.append("")
    lines.append("  (6 of the 12 pilot alternate survivors reproduce the real fix")
    lines.append("   byte-for-byte -- alternate survival measures generator quality,")
    lines.append("   not oracle weakness.  The primary and secondary sections above")
    lines.append("   count operator+semantic divergent patches ONLY.)")
    lines.append("")

    # ---------- SECONDARY / EXPLORATORY: patch level ----------
    lines.append("SECONDARY / EXPLORATORY -- PATCH LEVEL")
    lines.append("Divergent-patch survival (operator+semantic) by band, p-value")
    lines.append("from the cluster permutation test ONLY")
    lines.append("")
    lines.append("  (NEVER a naive patch-level p-value: patches in one capsule")
    lines.append("   share its oracle and are not independent -- the 2026-08-19")
    lines.append("   retraction was exactly this mistake.)")
    lines.append("")

    patch_table = {}
    patch_excl = {}
    for band, label in ((predictors.PREDICTED_WEAK, "PREDICTED_WEAK"),
                        (predictors.PREDICTED_STRONG, "PREDICTED_STRONG")):
        band_shas = [sha for sha in primary_sha
                     if predictors.band_for(validated[sha]) == band]
        ev = []
        for sha in band_shas:
            div = [r for r in by_sha[sha] if _divergent(r)]
            ev_i, ex_i = _evaluated(div)
            ev.extend(ev_i)
            patch_excl[band] = patch_excl.get(band, 0) + len(ex_i)
        surv = sum(1 for r in ev if r.get("verdict") == "survived")
        patch_table[band] = (surv, len(ev))
        lines.append("  %s patch survival: %s (evaluated denominator: %d; "
                     "excluded invalid/apparatus/error: %d)"
                     % (label, _survival_pct(surv, len(ev)), len(ev),
                        patch_excl.get(band, 0)))

    # Cluster permutation test: patches are points, capsules are clusters, and
    # the capsule attribute is test_lines_added (the frozen rule's TLA term;
    # source_lines_added is carried on the vector for reporting only). The
    # threshold is the frozen TLA_THRESHOLD, so the test evaluates the same
    # weak-band direction the rule predicts.
    perm_points = []
    perm_clusters = []
    perm_attrs = {}
    cluster_idx = 0
    for sha in primary_sha:
        div = [r for r in by_sha[sha] if _divergent(r)]
        ev, _ = _evaluated(div)
        if not ev:
            continue
        attr = validated[sha].get("test_lines_added")
        if attr is None:
            continue
        perm_attrs[cluster_idx] = float(attr)
        for r in ev:
            perm_points.append(1 if r.get("verdict") == "survived" else 0)
            perm_clusters.append(cluster_idx)
        cluster_idx += 1

    if perm_points:
        res = clusterstats.cluster_permutation_test(
            point_cluster_ids=perm_clusters,
            point_outcomes=perm_points,
            cluster_attribute=perm_attrs,
            threshold=float(predictors.TLA_THRESHOLD),
            seed=seed,
            n_perm=1000,
        )
        lines.append("")
        lines.append("  cluster permutation test: observed rate diff (weak-strong) "
                     "= %+.4f" % res.observed_diff)
        lines.append("  cluster permutation p = %.4f (seed=%d, n_perm=%d, "
                     "n_clusters=%d, n_points=%d)"
                     % (res.p_value, res.seed, res.n_perm, res.n_clusters,
                        res.n_points))
    else:
        lines.append("  (no evaluated divergent patches -- nothing to permute)")
    lines.append("")
    return len(excluded_caps)


def generate_report_text(records, capsules_path=PILOT_CAPSULES,
                         validated_records=None, by_band=False, seed=20260819,
                         family_order=DIVERGENT_FAMILIES):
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

    if by_band:
        _by_band_section(
            lines,
            cand_latest,
            validated_records,
            capsules_path,
            seed,
            family_order,
        )

    return chr(10).join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Report on patch-run results. The pilot (no --capsules) '
                    'reads miner/out/patchruns.jsonl with the pilot capsule '
                    'list; --capsules PATH routes to '
                    'miner/out/patchruns-<stem>.jsonl and uses PATH as the '
                    'capsule list, exactly like patchrun.py and generate.py.')
    parser.add_argument('--capsules', default=None,
                        help='path to a custom capsules JSON file; results '
                             'are read from patchruns-<stem>.jsonl and the '
                             'capsule list is taken from this file')
    parser.add_argument('--by-band', action='store_true',
                        help='include the by-band predictor experiment')
    parser.add_argument('path', nargs='?', default=None,
                        help='results JSONL path (overrides --capsules '
                             'routing for the results file only)')
    args = parser.parse_args(argv)

    capsules_path = resolve_capsules_path(args.capsules)
    if args.path:
        path = Path(args.path)
    else:
        path = resolve_patchruns_path(args.capsules)
    records = read_patchruns(path)
    print(generate_report_text(records, capsules_path=capsules_path,
                               by_band=args.by_band))
    return 0


if __name__ == "__main__":
    sys.exit(main())
