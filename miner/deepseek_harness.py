"""Deterministic planning boundary for the bounded Qwen DeepSeek Harness run."""

from __future__ import annotations

import argparse
from collections import OrderedDict
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import subprocess
from typing import Any

from miner.experiment import validate_experiment_id
from miner.inference import canonical_sha256


ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "docs" / "miner" / "2026-08-22-qwen-dsh-alternate-panel.json"
_SHA256 = set("0123456789abcdef")
_SLOTS = ("shortest", "lower_median", "longest")
_CASE_KEYS = {
    "slot", "capsule_sha", "parent_sha", "quarter", "subject", "behavior_spec",
    "target_path", "target_before_sha256", "source_prompt_sha256", "source_files",
    "comparison_status",
}
_PANEL_KEYS = {"schema_version", "stage", "cases", "panel_sha256"}
_EXPECTED = (
    ("shortest", "05bc5da8b40540eee8491ec5e81622b36f7db12f", "a187a65467a588ccc00761d80f325b45381ca819"),
    ("lower_median", "332eac4beb9f620fe8b13dc1aa59ef59ac5c67ae", "4541142df5e0b007bdac976aaca7b2f6007d67e0"),
    ("longest", "061e62ca0900a6d7c09d280792f6532192c06921", "2fd2e7863294e32bafba87f71787a1fe7dabdbe6"),
)


@dataclass(frozen=True)
class DshCase:
    slot: str
    capsule_sha: str
    parent_sha: str
    quarter: str
    subject: str
    behavior_spec: str
    target_path: str
    target_before_sha256: str
    source_prompt_sha256: str


@dataclass(frozen=True)
class DshRunPlan:
    experiment_id: str
    case_id: str
    dsh_task_prompt: str
    dsh_task_prompt_sha256: str
    workspace_parent_sha: str
    allowed_write_paths: tuple[str, ...]
    wall_timeout_seconds: int
    max_response_tokens: int


def _pairs(pairs: list[tuple[str, Any]]) -> OrderedDict[str, Any]:
    return OrderedDict(pairs)


def _strict_load(path: Path) -> dict[str, Any]:
    def hook(pairs: list[tuple[str, Any]]) -> OrderedDict[str, Any]:
        result = _pairs(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate JSON key")
        return result

    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=hook)
    if not isinstance(value, dict):
        raise ValueError("panel must be a JSON object")
    return value


def _sha(value: object, field: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or set(value) - _SHA256:
        raise ValueError(f"{field} must be a lowercase SHA-256")
    return value


def _git_sha(value: object, field: str) -> str:
    if not isinstance(value, str) or len(value) != 40 or set(value) - _SHA256:
        raise ValueError(f"{field} must be a lowercase commit SHA")
    return value


def load_dsh_panel(path: Path | str = PANEL) -> tuple[DshCase, ...]:
    raw = _strict_load(Path(path))
    if set(raw) != _PANEL_KEYS or raw["schema_version"] != 1 or raw["stage"] != "alternate":
        raise ValueError("panel schema mismatch")
    cases = raw["cases"]
    if not isinstance(cases, list) or len(cases) != 3:
        raise ValueError("panel must contain exactly three cases")
    if raw["panel_sha256"] != _panel_hash(raw):
        raise ValueError("panel_sha256 mismatch")
    result: list[DshCase] = []
    for index, item in enumerate(cases):
        if not isinstance(item, dict) or set(item) != _CASE_KEYS:
            raise ValueError("case schema mismatch")
        expected_slot, expected_capsule, expected_parent = _EXPECTED[index]
        if (item["slot"], item["capsule_sha"], item["parent_sha"]) != (expected_slot, expected_capsule, expected_parent):
            raise ValueError("panel order or identity mismatch")
        for key in ("capsule_sha", "parent_sha"):
            _git_sha(item[key], key)
        for key in ("target_before_sha256", "source_prompt_sha256"):
            _sha(item[key], key)
        if not isinstance(item["source_files"], dict) or not item["source_files"]:
            raise ValueError("source_files must be nonempty")
        for source, digest in item["source_files"].items():
            if not isinstance(source, str) or source.startswith("/") or "\\" in source:
                raise ValueError("source file path must be repository-relative")
            _sha(digest, f"source_files[{source}]")
        if item["comparison_status"] != "matched_case_study_not_fresh_holdout":
            raise ValueError("comparison status mismatch")
        result.append(DshCase(**{key: item[key] for key in DshCase.__dataclass_fields__}))
    return tuple(result)


def _panel_hash(raw: dict[str, Any]) -> str:
    body = {key: value for key, value in raw.items() if key != "panel_sha256"}
    return canonical_sha256(body)


def render_alternate_task(case: DshCase) -> str:
    return (
        "You are implementing one correct alternate solution in an existing Python repository.\n\n"
        "Implement the required observable behaviour below. Inspect the repository and run existing\n"
        "tests when useful. Work independently; do not guess or reconstruct another developer's patch.\n\n"
        f"Rules:\n- Modify only {case.target_path}. Do not modify tests, configuration, generated files, or other source files.\n"
        "- Keep the change minimal and follow surrounding conventions.\n"
        "- Do not use the network or Git history.\n"
        "- Finish only after inspecting the final diff and running the most relevant existing checks available.\n\n"
        f"COMMIT SUBJECT: {case.subject}\n\nREQUIRED BEHAVIOUR:\n{case.behavior_spec}\n"
    )


def build_run_plan(case: DshCase, experiment_id: str) -> DshRunPlan:
    validate_experiment_id(experiment_id)
    prompt = render_alternate_task(case)
    prompt_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    case_id = f"{experiment_id}:{case.slot}:{case.capsule_sha}:{prompt_sha}"
    return DshRunPlan(
        experiment_id=experiment_id,
        case_id=case_id,
        dsh_task_prompt=prompt,
        dsh_task_prompt_sha256=prompt_sha,
        workspace_parent_sha=case.parent_sha,
        allowed_write_paths=(case.target_path,),
        wall_timeout_seconds=900,
        max_response_tokens=8192,
    )


def _plan(args: argparse.Namespace) -> None:
    cases = load_dsh_panel(args.panel)
    plans = [build_run_plan(case, args.experiment_id) for case in cases]
    print(json.dumps({"experiment_id": args.experiment_id, "cases": [asdict(plan) for plan in plans]}, ensure_ascii=False, sort_keys=True))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--panel", type=Path, required=True)
    plan.add_argument("--experiment-id", required=True)
    plan.add_argument("--repo", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "plan":
        _plan(args)


if __name__ == "__main__":
    main()
