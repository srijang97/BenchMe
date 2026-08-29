"""Deterministic pre-adjudication comparison and survivor-freeze helpers."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from typing import Any


Identity = tuple[str, str, str | None, int]


def _current_identity(row: Mapping[str, Any]) -> Identity:
    family = str(row["family"])
    bindings = row.get("bindings")
    angle = bindings.get("angle") if family == "semantic" and isinstance(bindings, Mapping) else row.get("angle")
    return (str(row["capsule_sha"]), family, str(angle) if angle is not None else None, int(row["sample_index"]))


def _validation_identity(row: Mapping[str, Any]) -> Identity:
    provenance = str(row["provenance"])
    if provenance.startswith("control:"):
        raise ValueError("control rows do not have candidate identities")
    family = str(row["family"])
    angle = row.get("angle") if family == "semantic" else None
    return (str(row.get("capsule_sha", row.get("sha"))), family, str(angle) if angle is not None else None, int(provenance.rsplit(":", 1)[1]))


def _claude_schedule(rows: Iterable[Mapping[str, Any]]) -> tuple[dict[Identity, dict[str, Any]], dict[str, Identity]]:
    ordinals: defaultdict[tuple[str, str], int] = defaultdict(int)
    schedule: dict[Identity, dict[str, Any]] = {}
    by_path: dict[str, Identity] = {}
    for raw in rows:
        family = str(raw.get("family"))
        if family not in {"alternate", "semantic"}:
            continue
        row = dict(raw)
        capsule = str(row["sha"])
        ordinals[(capsule, family)] += 1
        angle = row.get("angle") if family == "semantic" else None
        identity = (capsule, family, str(angle) if angle is not None else None, ordinals[(capsule, family)])
        if identity in schedule:
            raise ValueError("Claude schedule contains a duplicate identity")
        schedule[identity] = row
        patch_path = row.get("patch_path")
        if isinstance(patch_path, str):
            by_path[patch_path] = identity
    return schedule, by_path


def _status_counts(values: Iterable[str]) -> dict[str, int]:
    counts = Counter(values)
    return {key: counts[key] for key in sorted(counts)}


def _family_counts(identities: Iterable[Identity], families: tuple[str, ...]) -> dict[str, int]:
    counts = Counter(identity[1] for identity in identities)
    result = {family: counts[family] for family in families}
    result["total"] = sum(result.values())
    return result


def _unique_current_rows(rows: Iterable[Mapping[str, Any]], field: str) -> dict[Identity, dict[str, Any]]:
    result: dict[Identity, dict[str, Any]] = {}
    for raw in rows:
        identity = _current_identity(raw)
        if identity in result:
            raise ValueError(f"{field} contains a duplicate identity")
        result[identity] = dict(raw)
    return result


def build_exact_comparison(
    *,
    current_rows: Iterable[Mapping[str, Any]],
    current_validation_rows: Iterable[Mapping[str, Any]],
    claude_manifest_rows: Iterable[Mapping[str, Any]],
    claude_validation_rows: Iterable[Mapping[str, Any]],
    prior_arm_record_rows: Iterable[Mapping[str, Any]],
    prior_arm_candidate_rows: Iterable[Mapping[str, Any]],
    prior_arm_validation_rows: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compare exact Claude/OpenCode identities and keep the 30-capsule arm separate."""

    current_schedule = _unique_current_rows(
        (row for row in current_rows if row.get("family") in {"alternate", "semantic"}),
        "current schedule",
    )
    claude_schedule, claude_by_path = _claude_schedule(claude_manifest_rows)
    current_keys = set(current_schedule)
    claude_keys = set(claude_schedule)
    if current_keys != claude_keys:
        raise ValueError("current and Claude schedule identities do not match exactly")

    claude_last_by_path: dict[str, dict[str, Any]] = {}
    for raw in claude_validation_rows:
        patch_path = raw.get("patch_path")
        if isinstance(patch_path, str):
            claude_last_by_path[patch_path] = dict(raw)
    claude_by_key = {
        identity: claude_last_by_path[path]
        for path, identity in claude_by_path.items()
        if path in claude_last_by_path
    }

    current_by_key: dict[Identity, dict[str, Any]] = {}
    for raw in current_validation_rows:
        if str(raw.get("provenance", "")).startswith("control:"):
            continue
        identity = _validation_identity(raw)
        if identity in current_by_key:
            raise ValueError("current validation contains a duplicate identity")
        current_by_key[identity] = dict(raw)

    shared = set(current_by_key) & set(claude_by_key)
    cross = Counter(
        f"{current_by_key[key]['verdict']}|{claude_by_key[key]['verdict']}"
        for key in shared
    )
    by_family: dict[str, Counter[str]] = defaultdict(Counter)
    for key in shared:
        by_family[key[1]][f"{current_by_key[key]['verdict']}|{claude_by_key[key]['verdict']}"] += 1

    prior_records = [dict(row) for row in prior_arm_record_rows]
    prior_candidates = [dict(row) for row in prior_arm_candidate_rows]
    prior_validation = [
        dict(row)
        for row in prior_arm_validation_rows
        if not str(row.get("provenance", "")).startswith("control:")
    ]
    current_capsules = {identity[0] for identity in current_keys}
    prior_capsules = {
        str(row.get("capsule_sha", row.get("sha")))
        for row in (*prior_records, *prior_candidates, *prior_validation)
        if row.get("capsule_sha", row.get("sha")) is not None
    }
    overlap = prior_capsules & current_capsules
    if overlap:
        raise ValueError("OpenCode-30 prior arm has capsule overlap with the census")

    family_counts = Counter(identity[1] for identity in current_keys)
    return {
        "schedule": {
            "current": len(current_keys),
            "claude": len(claude_keys),
            "shared": len(current_keys & claude_keys),
            "current_only": len(current_keys - claude_keys),
            "claude_only": len(claude_keys - current_keys),
            "by_family": {key: family_counts[key] for key in sorted(family_counts)},
        },
        "current_validation": {
            "observed": len(current_by_key),
            "status_counts": _status_counts(str(row["verdict"]) for row in current_by_key.values()),
        },
        "claude_generation": {
            "generated": len(claude_by_path),
            "not_generated": len(claude_keys) - len(claude_by_path),
        },
        "claude_validation": {
            "observed": len(claude_by_key),
            "status_counts": _status_counts(str(row["verdict"]) for row in claude_by_key.values()),
        },
        "matched_validation": {
            "shared": len(shared),
            "cross_tab": {key: cross[key] for key in sorted(cross)},
            "cross_tab_by_family": {
                family: {key: counts[key] for key in sorted(counts)}
                for family, counts in sorted(by_family.items())
            },
        },
        "opencode_30_prior_arm": {
            "record_rows": len(prior_records),
            "candidate_rows": len(prior_candidates),
            "validation_candidate_rows": len(prior_validation),
            "capsules": len(prior_capsules),
            "capsule_overlap_with_census": len(prior_capsules & current_capsules),
            "status_counts": _status_counts(str(row["verdict"]) for row in prior_validation),
            "comparison_basis": "separate prior arm; not pooled with the matched census",
        },
    }


def validate_validation_candidate_integrity(
    *,
    candidate_rows: Iterable[Mapping[str, Any]],
    manifest_rows: Iterable[Mapping[str, Any]],
    validation_rows: Iterable[Mapping[str, Any]],
) -> None:
    """Require every subject verdict to join the exact frozen patch and base."""

    candidates: dict[tuple[str, str, int], dict[str, Any]] = {}
    for raw in candidate_rows:
        key = (str(raw["capsule_sha"]), str(raw["family"]), int(raw["sample_index"]))
        if key in candidates:
            raise ValueError("candidate inventory contains a duplicate identity")
        candidates[key] = dict(raw)

    manifests: dict[Identity, dict[str, Any]] = {}
    for raw in manifest_rows:
        identity = _validation_identity(raw)
        if identity in manifests:
            raise ValueError("validation manifest contains a duplicate identity")
        candidate = candidates.get((identity[0], identity[1], identity[3]))
        if candidate is None:
            raise ValueError("validation manifest has no candidate backing")
        checks = (
            (raw.get("patch_sha256"), candidate.get("candidate_patch_sha256"), "patch hash"),
            (raw.get("source_patch_sha256", raw.get("patch_sha256")), candidate.get("candidate_patch_sha256"), "source patch hash"),
            (raw.get("candidate_base"), candidate.get("candidate_base"), "candidate base"),
            (raw.get("candidate_base_revision"), candidate.get("candidate_base_revision"), "candidate base revision"),
        )
        for actual, expected, label in checks:
            if actual != expected:
                raise ValueError(f"validation manifest {label} mismatch")
        manifests[identity] = dict(raw)

    seen: set[Identity] = set()
    for raw in validation_rows:
        if str(raw.get("provenance", "")).startswith("control:"):
            continue
        identity = _validation_identity(raw)
        if identity in seen:
            raise ValueError("validation ledger contains a duplicate identity")
        seen.add(identity)
        manifest = manifests.get(identity)
        if manifest is None:
            raise ValueError("validation ledger has no manifest backing")
        if raw.get("patch_sha256") != manifest.get("patch_sha256"):
            raise ValueError("validation ledger patch hash mismatch")
        if raw.get("patch_path") != manifest.get("patch_path"):
            raise ValueError("validation ledger patch path mismatch")
    if seen != set(manifests):
        raise ValueError("validation manifest and ledger identities do not match exactly")


def build_full_model_output_summary(
    *,
    scheduled_rows: Iterable[Mapping[str, Any]],
    accepted_attempt_rows: Iterable[Mapping[str, Any]],
    candidate_rows: Iterable[Mapping[str, Any]],
    validation_rows: Iterable[Mapping[str, Any]],
    live_launch_attempts: int,
) -> dict[str, Any]:
    """Recover the complete model-output denominator from accepted attempts.

    Imported outcomes remain read-only; the separate live-launch count preserves
    which outcomes were newly run in r10.
    """

    schedule = _unique_current_rows(scheduled_rows, "schedule")
    attempts = _unique_current_rows(accepted_attempt_rows, "accepted attempts")
    if not set(attempts) <= set(schedule):
        raise ValueError("accepted attempts contain an unknown schedule identity")

    by_coarse = {(key[0], key[1], key[3]): key for key in schedule}
    candidate_keys: set[Identity] = set()
    seen_candidates: set[tuple[str, str, int]] = set()
    for row in candidate_rows:
        coarse = (str(row["capsule_sha"]), str(row["family"]), int(row["sample_index"]))
        if coarse in seen_candidates:
            raise ValueError("candidate inventory contains a duplicate identity")
        seen_candidates.add(coarse)
        identity = by_coarse.get(coarse)
        if identity is None:
            raise ValueError("candidate inventory contains an unknown schedule identity")
        candidate_keys.add(identity)

    applicable_statuses = {"killed", "killed:regression", "survived"}
    validation_status: dict[Identity, str] = {}
    for row in validation_rows:
        if str(row.get("provenance", "")).startswith("control:"):
            continue
        identity = _validation_identity(row)
        if identity in validation_status:
            raise ValueError("validation rows contain a duplicate identity")
        if identity not in candidate_keys:
            raise ValueError("validation row has no candidate backing")
        validation_status[identity] = str(row["verdict"])

    output_keys = set(attempts)
    downstream_schedule = {key for key in schedule if key[1] in {"alternate", "semantic"}}
    downstream_outputs = output_keys & downstream_schedule
    applicable = {
        key
        for key in downstream_outputs
        if key in candidate_keys and validation_status.get(key) in applicable_statuses
    }
    not_applicable = downstream_outputs - applicable
    missing_downstream = downstream_schedule - downstream_outputs
    return {
        "model_output": {
            "denominator": _family_counts(schedule, ("spec", "alternate", "semantic")),
            "observed": _family_counts(output_keys, ("spec", "alternate", "semantic")),
            "missing": _family_counts(set(schedule) - output_keys, ("spec", "alternate", "semantic")),
            "basis": "accepted one-attempt evidence, including read-only imported outcomes",
        },
        "applicability": {
            "denominator": _family_counts(downstream_outputs, ("alternate", "semantic")),
            "applicable": _family_counts(applicable, ("alternate", "semantic")),
            "not_applicable": _family_counts(not_applicable, ("alternate", "semantic")),
            "missing_model_output": _family_counts(missing_downstream, ("alternate", "semantic")),
        },
        "live_launch_provenance": {"launch_attempts": int(live_launch_attempts)},
    }


def validate_credential_scan(
    scan: Mapping[str, Any], *, required_artifacts: Iterable[Mapping[str, Any]]
) -> dict[str, Any]:
    """Fail closed unless exact-value credential coverage is positive and clean."""

    result = dict(scan)
    for field in ("credential_values_loaded", "files_scanned", "bytes_scanned", "exact_value_hits"):
        value = result.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("credential scan contains malformed counts")
    if result["credential_values_loaded"] <= 0 or result["files_scanned"] <= 0 or result["bytes_scanned"] <= 0:
        raise ValueError("credential scan has empty coverage")
    if result["exact_value_hits"] != 0:
        raise ValueError("credential scan found an exact credential hit")

    def normalized(rows: Iterable[Mapping[str, Any]]) -> list[tuple[str, int, str]]:
        values: list[tuple[str, int, str]] = []
        for row in rows:
            path = row.get("path")
            size = row.get("size")
            digest = row.get("sha256")
            if (
                not isinstance(path, str)
                or not path
                or isinstance(size, bool)
                or not isinstance(size, int)
                or size <= 0
                or not isinstance(digest, str)
                or len(digest) != 64
            ):
                raise ValueError("credential scan artifact coverage is malformed")
            values.append((path, size, digest))
        return sorted(values)

    observed = normalized(result.get("scanned_artifacts", []))
    expected = normalized(required_artifacts)
    if observed != expected or result["files_scanned"] != len(expected):
        raise ValueError("credential scan artifact coverage mismatch")
    if result["bytes_scanned"] != sum(size for _path, size, _digest in expected):
        raise ValueError("credential scan byte coverage mismatch")
    return result


def build_unlabeled_survivor_inventory(
    *,
    candidate_rows: Iterable[Mapping[str, Any]],
    terminal_rows: Iterable[Mapping[str, Any]],
    validation_rows: Iterable[Mapping[str, Any]],
    validation_ledger_sha256: Iterable[str],
) -> list[dict[str, Any]]:
    """Freeze validator survivors without adding semantic adjudication claims."""

    terminals = {
        _current_identity(row): dict(row)
        for row in terminal_rows
        if row.get("family") in {"alternate", "semantic"}
    }
    candidates = {
        (str(row["capsule_sha"]), str(row["family"]), int(row["sample_index"])): dict(row)
        for row in candidate_rows
    }
    ledger_hashes = sorted(str(value) for value in validation_ledger_sha256)
    result: list[dict[str, Any]] = []
    seen: set[Identity] = set()
    for raw in validation_rows:
        if str(raw.get("provenance", "")).startswith("control:") or raw.get("verdict") != "survived":
            continue
        identity = _validation_identity(raw)
        if identity in seen:
            raise ValueError("survivor validation contains a duplicate identity")
        seen.add(identity)
        candidate = candidates.get((identity[0], identity[1], identity[3]))
        terminal = terminals.get(identity)
        if candidate is None or terminal is None:
            raise ValueError("survivor validation has no exact candidate and terminal join")
        if raw.get("patch_sha256") != candidate.get("candidate_patch_sha256"):
            raise ValueError("survivor validation patch hash mismatch")
        capsule, family, angle, sample = identity
        experiment = str(candidate.get("experiment_id", "opencode-go-census-v1"))
        result.append(
            {
                "angle": angle,
                "candidate_base": candidate["candidate_base"],
                "candidate_base_revision": candidate["candidate_base_revision"],
                "capsule_sha": capsule,
                "family": family,
                "logical_key": f"{experiment}:{capsule}:{family}:{sample}",
                "patch_path": candidate["candidate_patch"],
                "patch_sha256": candidate["candidate_patch_sha256"],
                "plan_sha256": candidate["plan_sha256"],
                "sample_index": sample,
                "validation_ledger_sha256": ledger_hashes,
                "validator_status": "survived",
            }
        )
    return sorted(result, key=lambda row: (row["capsule_sha"], row["family"], row["sample_index"]))


__all__ = [
    "build_exact_comparison",
    "build_full_model_output_summary",
    "build_unlabeled_survivor_inventory",
    "validate_credential_scan",
    "validate_validation_candidate_integrity",
]
