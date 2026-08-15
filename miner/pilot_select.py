"""Pilot selection for patch runner.

Selects 30 validated capsules stratified by oracle size:
  1 test  -> 19
  2-5     -> 8
  6+      -> 3
Within each bucket, spreads across quarter and dominant failure label,
then takes deterministically in sorted-sha order.
"""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Union

try:
    from miner import record
except ImportError:
    import record

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
PILOT_CAPSULES = OUT / "pilot_capsules.json"


def get_dominant_failure_label(failure_labels: Union[Dict[str, str], None]) -> str:
    """Return the most common failure label, breaking ties alphabetically."""
    if not failure_labels:
        return "unknown"
    counts = Counter(failure_labels.values())
    sorted_counts = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return sorted_counts[0][0]


def select_pilot_capsules(
    records_input: Union[str, Path, Dict[str, Any], List[Dict[str, Any]]] = None,
    quotas: Union[Dict[str, int], None] = None,
) -> Dict[str, Any]:
    """Select pilot capsules deterministically from validated records."""
    if records_input is None:
        records_input = record.VALIDATED

    if quotas is None:
        quotas_config = [
            ("1_test", 1, 1, 19),
            ("2-5_tests", 2, 5, 8),
            ("6+_tests", 6, float("inf"), 3),
        ]
    else:
        quotas_config = [
            ("1_test", 1, 1, quotas.get("1_test", 19)),
            ("2-5_tests", 2, 5, quotas.get("2-5_tests", 8)),
            ("6+_tests", 6, float("inf"), quotas.get("6+_tests", 3)),
        ]

    if isinstance(records_input, (str, Path)):
        records_dict = record.read_all(records_input)
        raw_records = list(records_dict.values())
    elif isinstance(records_input, dict):
        raw_records = list(records_dict.values())
    else:
        raw_records = list(records_input)

    # Last record per sha wins
    last_by_sha = {}
    for r in raw_records:
        if isinstance(r, dict) and "sha" in r:
            last_by_sha[r["sha"]] = r

    # Only status == "validated" are eligible
    validated = [
        r for r in last_by_sha.values()
        if r.get("status") == "validated"
    ]

    # Categorize into oracle size buckets
    b1 = [r for r in validated if len(r.get("f2p", [])) == 1]
    b2 = [r for r in validated if 2 <= len(r.get("f2p", [])) <= 5]
    b3 = [r for r in validated if len(r.get("f2p", [])) >= 6]

    corpus_counts = {
        "1_test": len(b1),
        "2-5_tests": len(b2),
        "6+_tests": len(b3),
        "total": len(validated),
    }

    bucket_records = {
        "1_test": b1,
        "2-5_tests": b2,
        "6+_tests": b3,
    }

    selected_capsules = []
    bucket_quota_counts = {}
    total_quota = 0

    for b_name, _min_sz, _max_sz, quota in quotas_config:
        bucket_quota_counts[b_name] = quota
        total_quota += quota
        b_recs = bucket_records.get(b_name, [])

        q_map: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        for r in b_recs:
            q = r.get("quarter", "unknown")
            dom = get_dominant_failure_label(r.get("failure_labels"))
            q_map.setdefault(q, {}).setdefault(dom, []).append(r)

        sorted_qs = sorted(q_map.keys())
        for q in sorted_qs:
            for dom in q_map[q]:
                q_map[q][dom].sort(key=lambda x: str(x["sha"]))

        q_dom_queue = {q: sorted(q_map[q].keys()) for q in sorted_qs}
        dom_ptrs = {q: {dom: 0 for dom in q_map[q]} for q in sorted_qs}

        bucket_selected = []
        while len(bucket_selected) < quota:
            progress = False
            for q in sorted_qs:
                available_doms = [
                    d for d in q_dom_queue[q] if dom_ptrs[q][d] < len(q_map[q][d])
                ]
                if available_doms:
                    chosen_dom = available_doms[0]
                    ptr = dom_ptrs[q][chosen_dom]
                    r = q_map[q][chosen_dom][ptr]

                    capsule_entry = {
                        "sha": r["sha"],
                        "parent": r["parent"],
                        "quarter": r["quarter"],
                        "f2p": r["f2p"],
                        "oracle_size": len(r["f2p"]),
                        "bucket": b_name,
                        "dominant_failure_label": chosen_dom,
                        "source_files": r.get("source_files", []),
                    }
                    bucket_selected.append(capsule_entry)
                    dom_ptrs[q][chosen_dom] += 1

                    q_dom_queue[q].remove(chosen_dom)
                    q_dom_queue[q].append(chosen_dom)

                    progress = True
                    if len(bucket_selected) == quota:
                        break
            if not progress:
                break
        selected_capsules.extend(bucket_selected)

    bucket_quota_counts["total"] = total_quota

    header = {
        "selection_rule": (
            "Stratified on oracle size (1 test -> 19, 2-5 -> 8, 6+ -> 3), "
            "spread across quarter and dominant failure label, sorted by sha"
        ),
        "corpus_counts": corpus_counts,
        "bucket_quotas": bucket_quota_counts,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    return {
        "header": header,
        "capsules": selected_capsules,
    }


def write_pilot_capsules(
    records_input: Union[str, Path, Dict[str, Any], List[Dict[str, Any]]] = None,
    output_path: Union[str, Path] = PILOT_CAPSULES,
) -> Dict[str, Any]:
    """Select pilot capsules and write to pilot_capsules.json."""
    result = select_pilot_capsules(records_input)
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with open(out_p, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    return result


if __name__ == "__main__":
    write_pilot_capsules()
