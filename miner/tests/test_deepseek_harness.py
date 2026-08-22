from __future__ import annotations

import json
from pathlib import Path

import pytest

from miner.deepseek_harness import (
    PANEL,
    build_run_plan,
    load_dsh_panel,
    render_alternate_task,
)


def test_panel_is_exact_three_case_matched_comparison():
    cases = load_dsh_panel(PANEL)
    assert [(c.slot, c.capsule_sha, c.parent_sha, c.target_path) for c in cases] == [
        (
            "shortest",
            "05bc5da8b40540eee8491ec5e81622b36f7db12f",
            "a187a65467a588ccc00761d80f325b45381ca819",
            "pydantic/_internal/_typing_extra.py",
        ),
        (
            "lower_median",
            "332eac4beb9f620fe8b13dc1aa59ef59ac5c67ae",
            "4541142df5e0b007bdac976aaca7b2f6007d67e0",
            "pydantic/fields.py",
        ),
        (
            "longest",
            "061e62ca0900a6d7c09d280792f6532192c06921",
            "2fd2e7863294e32bafba87f71787a1fe7dabdbe6",
            "pydantic/json_schema.py",
        ),
    ]


def test_agent_prompt_contains_only_allowed_task_facts():
    prompt = render_alternate_task(load_dsh_panel(PANEL)[0])
    assert "COMMIT SUBJECT:" in prompt
    assert "REQUIRED BEHAVIOUR:" in prompt
    assert "pydantic/_internal/_typing_extra.py" in prompt
    assert "reference diff" not in prompt.lower()
    assert "oracle" not in prompt.lower()
    assert "test_safe_get_annotations_from_dict" not in prompt
    assert "Modify only" in prompt


def test_build_run_plan_freezes_case_contract():
    case = load_dsh_panel(PANEL)[0]
    plan = build_run_plan(case, "qwen38-dsh-alternate-3case-v1")
    assert plan.workspace_parent_sha == case.parent_sha
    assert plan.allowed_write_paths == (case.target_path,)
    assert plan.wall_timeout_seconds == 900
    assert plan.max_response_tokens == 8192
    assert plan.case_id.startswith("qwen38-dsh-alternate-3case-v1:shortest:")


def test_plan_cli_is_read_only(monkeypatch, capsys):
    import miner.deepseek_harness as harness

    def forbidden(*args, **kwargs):
        raise AssertionError("side effect attempted")

    monkeypatch.setattr(harness.subprocess, "run", forbidden)
    monkeypatch.setattr(Path, "mkdir", forbidden)
    monkeypatch.setattr(Path, "write_text", forbidden)
    harness.main(
        [
            "plan",
            "--panel",
            str(PANEL),
            "--experiment-id",
            "qwen38-dsh-alternate-3case-v1",
            "--repo",
            "C:/pydantic",
        ]
    )
    output = json.loads(capsys.readouterr().out)
    assert output["experiment_id"] == "qwen38-dsh-alternate-3case-v1"
    assert len(output["cases"]) == 3
