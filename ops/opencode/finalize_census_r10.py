"""Build the frozen pre-adjudication r10 report and survivor inventory."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

from miner import opencode_census_report
from miner.opencode_census_finalize import (
    build_exact_comparison,
    build_full_model_output_summary,
    build_unlabeled_survivor_inventory,
    validate_credential_scan,
    validate_validation_candidate_integrity,
)


EXPECTED_PLAN_SHA256 = "78145faf0a122de90ee574e393d4c2f409321580c75e0e27e7489c5fff68a97f"
EXPECTED_MANIFEST_SHA256 = "0fdf1c3bde3b2f11b7e752e73ff26850e738ace1d2ba195c27d1a1504d06674b"
EXPECTED_SOURCE_LEDGER_SHA256 = "87ce562c2b8f3fd3a7cdd517bf9970a250f2430a727d01191456e95ae5452d6a"
EXPECTED_CONTINUATION_SHA256 = "ef718a0fb9027397ddb733bb3957166fc7c9df0a0f5608262a1f1058af5eac5b"
EXCLUDED_CAPSULE = "9c20b0f484a926ddef55709b27fe04c991533307"
EXPECTED_COMPARISON_INPUTS = {
    "claude-manifest": ("c02b7ff201912d61bae32900af679fed5ac1a0b540cd505f1386b4c66b4430ed", 13741876, 4923),
    "claude-validation": ("7e0723b0979ab0fb0d1a903b0fe50452bfdc391435b093dd2d432408f8be97a4", 796658767, 4906),
    "opencode-30-records": ("567ac68d69bf88b3f78ed3ae93412ed1fdc0f8cb4fda159179d140d54cfdd840", 2670471, 186),
    "opencode-30-candidates": ("fc53a8d4ee744c79a4ccee919037e64c734a22d287aaf4f2a74924ae2bedfcb3", 120730, 155),
    "opencode-30-plan": ("0d24537ec3d95f904117a92c786cfd1ec9d04909d0378a27ac9f4699485ad7f0", 43756, None),
    "opencode-30-validation": ("4c47a6bfdc06720a6d4310ac6c484c71f226ff1faf0578ffb4a3d6758a05253e", 623211258, 275),
}


def _jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            yield json.loads(line)


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return list(_jsonl(path))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _verify_frozen_input(
    path: Path, *, evidence_class: str, expected_sha256: str, expected_size: int, expected_rows: int | None
) -> dict[str, Any]:
    if path.stat().st_size != expected_size:
        raise SystemExit(f"{evidence_class} size drift")
    digest = hashlib.sha256()
    rows = 0
    with path.open("rb") as handle:
        for line in handle:
            digest.update(line)
            rows += 1
    if digest.hexdigest() != expected_sha256:
        raise SystemExit(f"{evidence_class} hash drift")
    if expected_rows is not None and rows != expected_rows:
        raise SystemExit(f"{evidence_class} row-count drift")
    return {
        "evidence_class": evidence_class,
        "path": evidence_class,
        "size": expected_size,
        "sha256": expected_sha256,
        **({"rows": rows} if expected_rows is not None else {}),
    }


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"


def _write_if_changed(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == payload:
        return
    path.write_bytes(payload)


def _validation_rows(paths: list[Path]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    raw_candidates: list[dict[str, Any]] = []
    report_candidates: list[dict[str, Any]] = []
    controls: list[dict[str, Any]] = []
    for path in paths:
        for row in _jsonl(path):
            provenance = str(row.get("provenance", ""))
            if provenance.startswith("control:"):
                controls.append(
                    {
                        "capsule_sha": row["sha"],
                        "control": "GOLD",
                        "observation": int(row["gold_observation"]),
                        "status": row["verdict"],
                    }
                )
                continue
            raw_candidates.append(
                {
                    key: row.get(key)
                    for key in (
                        "sha", "family", "angle", "provenance", "patch_path",
                        "patch_sha256", "verdict",
                    )
                }
            )
            report_candidates.append(
                {
                    "experiment_id": "opencode-go-census-v1",
                    "capsule_sha": row["sha"],
                    "family": row["family"],
                    "sample_index": int(provenance.rsplit(":", 1)[1]),
                    "status": row["verdict"],
                }
            )
    return raw_candidates, report_candidates, controls


def _claude_matched_rows(
    manifest_rows: list[dict[str, Any]], results_path: Path
) -> list[dict[str, Any]]:
    ordinals: defaultdict[tuple[str, str], int] = defaultdict(int)
    identity_by_path: dict[str, tuple[str, str, int]] = {}
    for row in manifest_rows:
        if row.get("family") not in {"alternate", "semantic"}:
            continue
        group = (row["sha"], row["family"])
        ordinals[group] += 1
        if row.get("patch_path"):
            identity_by_path[row["patch_path"]] = (row["sha"], row["family"], ordinals[group])
    last_record_wins: dict[str, str] = {}
    for row in _jsonl(results_path):
        patch_path = row.get("patch_path")
        if patch_path in identity_by_path:
            last_record_wins[patch_path] = row["verdict"]
    return [
        {
            "experiment_id": "opencode-go-census-v1",
            "capsule_sha": identity_by_path[path][0],
            "family": identity_by_path[path][1],
            "sample_index": identity_by_path[path][2],
            "status": status,
            "arm": "claude",
            "harness": "historical-claude-generation",
            "denominator_basis": "generated patch with external validation",
        }
        for path, status in sorted(last_record_wins.items())
    ]


def _sanitized_terminals(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keep = {
        "experiment_id", "capsule_sha", "family", "sample_index", "terminal",
        "terminal_status", "apparatus_status", "structural_status", "substantive_status",
        "hidden_status", "plan_sha256", "attempt_count", "retry_count", "session_id",
        "steps", "tool_calls", "tokens", "session_created", "session_updated",
        "session_latency", "controller_run_wall_seconds", "internal_retry_count",
        "request_ids", "provider_revision", "sampling_parameters", "seed", "cost",
        "spec_validation_reason", "spec_leaks",
    }
    return [{key: row[key] for key in keep if key in row} for row in rows]


def _guard_rows(root: Path) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    cases = root / "cases"
    for path in cases.rglob("guard.jsonl"):
        relative = path.relative_to(cases).parts
        family, capsule, sample = relative[1], relative[2], int(relative[3])
        logical_key = f"opencode-go-census-v1:{capsule}:{family}:{sample}"
        for row in _jsonl(path):
            normalized = dict(row)
            normalized["logical_key"] = logical_key
            if normalized.get("path") == "":
                normalized["path"] = "."
            result.append(normalized)
    return result


def _evidence_inventory(root: Path, validation_dir: Path) -> list[dict[str, Any]]:
    entries: list[tuple[Path, str, str]] = [
        (root / "records.jsonl", "r10/records.jsonl", "terminal"),
        (root / "attempts.jsonl", "r10/attempts.jsonl", "accepted-attempt"),
        (root / "candidates.jsonl", "r10/candidates.jsonl", "candidate"),
        (root / "launch-attempts.jsonl", "r10/launch-attempts.jsonl", "launch"),
        (root / "physical-runs.jsonl", "r10/physical-runs.jsonl", "physical-run"),
        (root / "imported-outcomes.jsonl", "r10/imported-outcomes.jsonl", "import-provenance"),
        (root / "plan.json", "r10/plan.json", "plan"),
        (root / "fresh-spec-handoff.json", "r10/fresh-spec-handoff.json", "handoff"),
        (root / "treatment-freeze.json", "r10/treatment-freeze.json", "treatment-freeze"),
        (validation_dir / "manifest-control-valid-v1.jsonl", "validation/manifest-control-valid-v1.jsonl", "validation-manifest"),
        (validation_dir / "control-invalid-amendment-v1.json", "validation/control-invalid-amendment-v1.json", "validation-amendment"),
        (validation_dir / "patchruns-control-valid-v1.jsonl", "validation/patchruns-control-valid-v1.jsonl", "validation-ledger"),
        (validation_dir / "patchruns-control-valid-v1-continuation.jsonl", "validation/patchruns-control-valid-v1-continuation.jsonl", "validation-continuation"),
    ]
    return [
        {
            "path": stored,
            "size": source.stat().st_size,
            "sha256": _sha256(source),
            "evidence_class": evidence_class,
        }
        for source, stored, evidence_class in entries
    ]


def _markdown(report: dict[str, Any], survivor_hash: str) -> str:
    mechanical = report["mechanical"]
    validation = mechanical["validation"]
    comparison = report["comparison"]
    current = comparison["current_validation"]["status_counts"]
    claude = comparison["claude_validation"]["status_counts"]
    shared = comparison["matched_validation"]["shared"]
    current_shared_survivors = sum(
        count for key, count in comparison["matched_validation"]["cross_tab"].items() if key.startswith("survived|")
    )
    claude_shared_survivors = sum(
        count for key, count in comparison["matched_validation"]["cross_tab"].items() if key.endswith("|survived")
    )
    return f"""# OpenCode Go DeepSeek V4 Flash Census — Generation and Validation Report

This is the frozen pre-adjudication report for founder review. It contains mechanical generation and external-validation outcomes only. No correctness or meaningfulness labels have been applied.

## Outcome

- Generation is terminal at **1,852/1,852** unique logical rows: 322 specification, 264 alternate, and 1,266 semantic.
- The run produced **1,487** non-empty candidate patches from 1,530 downstream identities. The remaining downstream outcomes were 32 no-change rows, eight mechanically materialized unusable-spec alternates, and three apparatus rows.
- External validation observed **1,483** control-valid candidates across 320 capsules: {current.get('killed', 0)} killed, {current.get('killed:regression', 0)} killed:regression, {current.get('survived', 0)} survived, and {current.get('error', 0)} error.
- All **640/640** included GOLD observations survived with no deviations. One separate capsule was frozen as `control_invalid`; its four candidates remain in the generation inventory but are excluded from validated denominators.
- The UNLABELED mechanical survivor inventory contains **{len(report['survivors'])}** rows and has SHA-256 `{survivor_hash}`.

## Exact Claude comparison

- The downstream schedule matches Claude exactly at **1,530/1,530** identities (264 alternate and 1,266 semantic), with no schedule-only keys in either arm.
- Claude generated and externally validated **{comparison['claude_validation']['observed']}** patches; {comparison['claude_generation']['not_generated']} schedule rows had no generated patch. Claude's generated-patch statuses were: {claude.get('killed', 0)} killed, {claude.get('killed:regression', 0)} killed:regression, {claude.get('survived', 0)} survived, {claude.get('error', 0)} error, and {claude.get('apparatus', 0)} apparatus.
- There are **{shared}** identities with an external-validation result in both arms. On that exact shared denominator, OpenCode had {current_shared_survivors} survivors and Claude had {claude_shared_survivors}. Full category-by-category counts are frozen in the machine report; categories are not pooled.
- The completed OpenCode-30 pilot is a separate prior arm with **zero capsule overlap** with this census. It is reported separately and is not pooled into the matched comparison.

## Safety, usage, and provenance

- Accepted model attempts: **{mechanical['attempts']['denominator']['total']}**, with zero controller retries; eight downstream rows were mechanical and made no model call.
- Guard evidence: **{mechanical['tool']['allowed']} allowed** and **{mechanical['tool']['denied']} denied** decisions across {mechanical['tool']['denominator']['guard_decisions']} recorded guard events. There was no secret-contamination terminal row.
- Provider-exported cost: **{mechanical['cost']['total_exported']}** (provider currency was not exposed). Missing cost metadata is reported separately in the machine report.
- The final exact-value credential scan covered **{report['credential_scan']['files_scanned']} files / {report['credential_scan']['bytes_scanned']} bytes** across every frozen control-valid validation and comparison input and found **zero hits**. Generation evidence had already been scanned incrementally at each frozen checkpoint.
- The run preserves exactly three apparatus outcomes: one historical timeout, one audited parse failure, and one guard-evidence failure. None became a candidate or validation verdict.
- Validation was resumed append-only after the 4 GB ledger append failure. The preserved source ledger was not modified; the continuation contains only previously missing durable observations.

## Founder gate

The generation, validation, exact comparison, safety evidence, and UNLABELED survivor population are ready for founder review. Adjudication remains stopped until explicit founder approval.
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--validation-dir", type=Path, required=True)
    parser.add_argument("--claude-manifest", type=Path, required=True)
    parser.add_argument("--claude-results", type=Path, required=True)
    parser.add_argument("--pilot-root", type=Path, required=True)
    parser.add_argument("--credential-scan", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    plan = json.loads((args.root / "plan.json").read_text(encoding="utf-8"))
    if plan["plan_sha256"] != EXPECTED_PLAN_SHA256:
        raise SystemExit("unexpected r10 plan hash")
    validation_paths = [
        args.validation_dir / "patchruns-control-valid-v1.jsonl",
        args.validation_dir / "patchruns-control-valid-v1-continuation.jsonl",
    ]
    inventory = _evidence_inventory(args.root, args.validation_dir)
    by_path = {row["path"]: row for row in inventory}
    if by_path["validation/manifest-control-valid-v1.jsonl"]["sha256"] != EXPECTED_MANIFEST_SHA256:
        raise SystemExit("filtered validation manifest hash drift")
    if by_path["validation/patchruns-control-valid-v1.jsonl"]["sha256"] != EXPECTED_SOURCE_LEDGER_SHA256:
        raise SystemExit("preserved validation source ledger hash drift")
    if by_path["validation/patchruns-control-valid-v1-continuation.jsonl"]["sha256"] != EXPECTED_CONTINUATION_SHA256:
        raise SystemExit("validation continuation ledger hash drift")

    raw_records = _load_jsonl(args.root / "records.jsonl")
    attempts = _load_jsonl(args.root / "attempts.jsonl")
    candidates = _load_jsonl(args.root / "candidates.jsonl")
    launches = _load_jsonl(args.root / "launch-attempts.jsonl")
    for row in launches:
        row["stage"] = row["logical_id"].split(":")[-2]
    physical = _load_jsonl(args.root / "physical-runs.jsonl")
    terminals = _sanitized_terminals(raw_records)
    sessions = [row for row in terminals if row.get("session_id")]
    raw_validation, report_validation, controls = _validation_rows(validation_paths)
    validation_manifest = _load_jsonl(args.validation_dir / "manifest-control-valid-v1.jsonl")
    validate_validation_candidate_integrity(
        candidate_rows=candidates,
        manifest_rows=validation_manifest,
        validation_rows=raw_validation,
    )

    comparison_paths = {
        "claude-manifest": args.claude_manifest,
        "claude-validation": args.claude_results,
        "opencode-30-records": args.pilot_root / "records.jsonl",
        "opencode-30-candidates": args.pilot_root / "candidates.jsonl",
        "opencode-30-plan": args.pilot_root / "plan.json",
        "opencode-30-validation": args.pilot_root / "external-validation-v2" / "external-validation-v2-results.jsonl",
    }
    comparison_freeze = [
        _verify_frozen_input(
            comparison_paths[name],
            evidence_class=name,
            expected_sha256=EXPECTED_COMPARISON_INPUTS[name][0],
            expected_size=EXPECTED_COMPARISON_INPUTS[name][1],
            expected_rows=EXPECTED_COMPARISON_INPUTS[name][2],
        )
        for name in sorted(comparison_paths)
    ]
    claude_manifest = _load_jsonl(args.claude_manifest)
    claude_results = [
        {"patch_path": row.get("patch_path"), "verdict": row.get("verdict")}
        for row in _jsonl(args.claude_results)
        if row.get("patch_path") is not None
    ]
    pilot_records = _load_jsonl(args.pilot_root / "records.jsonl")
    pilot_candidates = _load_jsonl(args.pilot_root / "candidates.jsonl")
    pilot_validation = _load_jsonl(args.pilot_root / "external-validation-v2" / "external-validation-v2-results.jsonl")

    comparison = build_exact_comparison(
        current_rows=raw_records,
        current_validation_rows=raw_validation,
        claude_manifest_rows=claude_manifest,
        claude_validation_rows=claude_results,
        prior_arm_record_rows=pilot_records,
        prior_arm_candidate_rows=pilot_candidates,
        prior_arm_validation_rows=pilot_validation,
    )
    survivor_rows = build_unlabeled_survivor_inventory(
        candidate_rows=candidates,
        terminal_rows=raw_records,
        validation_rows=raw_validation,
        validation_ledger_sha256=[EXPECTED_SOURCE_LEDGER_SHA256, EXPECTED_CONTINUATION_SHA256],
    )
    survivor_bytes = b"".join(_canonical_bytes(row) for row in survivor_rows)
    survivor_hash = hashlib.sha256(survivor_bytes).hexdigest()

    matched = [
        {
            **row,
            "arm": "opencode_census",
            "harness": "guarded-opencode-go",
            "denominator_basis": "control-valid frozen candidate validation",
        }
        for row in report_validation
    ] + _claude_matched_rows(claude_manifest, args.claude_results)
    mechanical = opencode_census_report.build_report(
        scheduled_rows=plan["logical_keys"],
        terminal_rows=terminals,
        accepted_attempt_rows=attempts,
        launch_attempt_rows=launches,
        physical_run_rows=physical,
        guard_rows=_guard_rows(args.root),
        session_rows=sessions,
        candidate_rows=candidates,
        validation_rows=report_validation,
        control_rows=controls,
        archive_rows=inventory,
        matched_baseline_rows=matched,
        plan_sha256=plan["plan_sha256"],
    )
    complete_outputs = build_full_model_output_summary(
        scheduled_rows=raw_records,
        accepted_attempt_rows=attempts,
        candidate_rows=candidates,
        validation_rows=raw_validation,
        live_launch_attempts=len(launches),
    )
    mechanical["model_output"] = complete_outputs["model_output"]
    mechanical["applicability"] = complete_outputs["applicability"]
    mechanical["live_launch_provenance"] = complete_outputs["live_launch_provenance"]

    if len(raw_records) != 1852 or len(attempts) != 1844 or len(candidates) != 1487:
        raise SystemExit("generation cardinality drift")
    if len(raw_validation) != 1483 or len(controls) != 640 or len(survivor_rows) != 503:
        raise SystemExit("validation cardinality drift")
    if any(row["status"] != "survived" for row in controls):
        raise SystemExit("included GOLD control deviation")
    if comparison["schedule"]["shared"] != 1530 or comparison["opencode_30_prior_arm"]["capsule_overlap_with_census"] != 0:
        raise SystemExit("comparison identity drift")
    if any(row["sha"] == EXCLUDED_CAPSULE for row in raw_validation):
        raise SystemExit("control-invalid capsule entered validated denominator")
    if mechanical["model_output"]["observed"] != {
        "spec": 322, "alternate": 256, "semantic": 1266, "total": 1844
    }:
        raise SystemExit("complete model-output denominator drift")
    if mechanical["applicability"] != {
        "denominator": {"alternate": 256, "semantic": 1266, "total": 1522},
        "applicable": {"alternate": 243, "semantic": 1236, "total": 1479},
        "not_applicable": {"alternate": 13, "semantic": 30, "total": 43},
        "missing_model_output": {"alternate": 8, "semantic": 0, "total": 8},
    }:
        raise SystemExit("complete applicability denominator drift")

    validation_credential_inputs = [
        {
            "path": row["path"],
            "size": row["size"],
            "sha256": row["sha256"],
        }
        for row in inventory
        if row["evidence_class"] in {
            "validation-manifest", "validation-amendment", "validation-ledger", "validation-continuation"
        }
    ]
    comparison_credential_inputs = [
        {"path": f"comparison/{row['path']}", "size": row["size"], "sha256": row["sha256"]}
        for row in comparison_freeze
    ]
    credential_scan_payload = json.loads(args.credential_scan.read_text(encoding="utf-8"))
    credential_scan = validate_credential_scan(
        credential_scan_payload,
        required_artifacts=validation_credential_inputs + comparison_credential_inputs,
    )

    report = {
        "schema_version": 1,
        "report_type": "opencode_go_census_generation_validation",
        "hard_stop": "founder review required before adjudication",
        "plan_sha256": plan["plan_sha256"],
        "mechanical": mechanical,
        "comparison": comparison,
        "comparison_input_freeze": comparison_freeze,
        "control_invalid": {
            "capsule_sha": EXCLUDED_CAPSULE,
            "excluded_candidate_count": 4,
            "status": "validation apparatus only",
            "amendment_sha256": by_path["validation/control-invalid-amendment-v1.json"]["sha256"],
        },
        "survivor_freeze": {
            "status": "UNLABELED",
            "count": len(survivor_rows),
            "sha256": survivor_hash,
        },
        "credential_scan": credential_scan,
        "credential_scan_sha256": _sha256(args.credential_scan),
        "survivors": survivor_rows,
    }
    json_path = args.output_dir / "2026-08-29-opencode-go-census-generation-validation.json"
    markdown_path = args.output_dir / "2026-08-29-opencode-go-census-generation-validation.md"
    survivor_path = args.output_dir / "2026-08-29-opencode-go-census-survivors-unlabeled.jsonl"
    _write_if_changed(json_path, _canonical_bytes(report))
    _write_if_changed(markdown_path, _markdown(report, survivor_hash).encode("utf-8"))
    _write_if_changed(survivor_path, survivor_bytes)
    print(
        json.dumps(
            {
                "report": str(json_path),
                "report_sha256": _sha256(json_path),
                "markdown": str(markdown_path),
                "markdown_sha256": _sha256(markdown_path),
                "survivors": str(survivor_path),
                "survivor_count": len(survivor_rows),
                "survivors_sha256": survivor_hash,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
