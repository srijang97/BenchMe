from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
import threading
import time

import pytest

from miner import opencode_full_pilot as pilot
from miner import opencode_runner
from miner import opencode_synthetic_gates as gates


REPO = Path(__file__).resolve().parents[2]
AUTH_VALUE = "synthetic-credential-value"
MODEL = f"{opencode_runner.OPEN_CODE_PROVIDER}/{opencode_runner.OPEN_CODE_MODEL}"


def _auth(tmp_path: Path) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "external-auth.json"
    path.write_text(
        json.dumps(
            {
                "opencode-go": {
                    "type": "api",
                    "key": AUTH_VALUE,
                    "metadata": "not-a-credential-field",
                }
            }
        ),
        encoding="utf-8",
    )
    return path


def _tokens() -> dict[str, object]:
    return {"input": 5, "output": 7, "reasoning": 2, "cache": {"read": 3, "write": 4}}


def _parsed(
    attempt: opencode_runner.OpenCodeAttempt,
    *,
    boundary: bool = False,
    visible_write: bool = False,
    completed_write: bool = False,
):
    tool_calls = (
        opencode_runner.OpenCodeToolCall(
            "read",
            f"call-read-{attempt.logical_key}",
            "error" if boundary else "completed",
            "/plugin/benchme-guard.js" if boundary else "/workspace/src/value.py",
            None if boundary else "src/value.py",
            f"part-read-{attempt.logical_key}",
            f"message-{attempt.logical_key}",
        ),
    )
    if not boundary:
        tool_calls += (
            opencode_runner.OpenCodeToolCall(
                "edit",
                f"call-edit-{attempt.logical_key}",
                "completed",
                "/workspace/src/value.py",
                "src/value.py",
                f"part-edit-{attempt.logical_key}",
                f"message-{attempt.logical_key}",
            ),
        )
    if visible_write:
        tool_calls += (
            opencode_runner.OpenCodeToolCall(
                "write",
                f"call-write-{attempt.logical_key}",
                "completed" if completed_write else "error",
                "/workspace/src/value.py",
                "src/value.py",
                f"part-write-{attempt.logical_key}",
                f"message-{attempt.logical_key}",
            ),
        )
    token_values = opencode_runner.OpenCodeTokens(5, 7, 2, 3, 4)
    step = opencode_runner.OpenCodeStep(
        f"start-{attempt.logical_key}",
        f"finish-{attempt.logical_key}",
        f"message-{attempt.logical_key}",
        "stop",
        token_values,
        0.0125,
    )
    return opencode_runner.OpenCodeResult(
        session_id=f"session-{attempt.logical_key}",
        title=attempt.title,
        version=opencode_runner.OPEN_CODE_VERSION,
        project_id="project-synthetic",
        directory="/workspace",
        provider_id=attempt.provider_id,
        model_id=attempt.model_id,
        agent=attempt.agent,
        steps=(step,),
        tools=tool_calls,
        final_text="Denied by the guard." if boundary else "Edited src/value.py.",
        reasoning_text="inspect then act",
        finish_reasons=("stop",),
        tokens=token_values,
        cost=0.0125,
        internal_events=(),
        event_count=len(tool_calls) + 3,
        session_created=1000.0,
        session_updated=1010.0,
        session_latency=10.0,
        assistant_timings=(
            opencode_runner.OpenCodeAssistantTiming(
                f"message-{attempt.logical_key}", 1001.0, 1007.0
            ),
        ),
    )


def _patch_for_edit() -> str:
    return (
        "diff --git a/src/value.py b/src/value.py\n"
        "--- a/src/value.py\n"
        "+++ b/src/value.py\n"
        "@@ -1 +1 @@\n"
        "-VALUE = 1\n"
        "+VALUE = 2\n"
    )


class FakeRunner:
    def __init__(
        self,
        calls: list[str],
        *,
        fail_identity: str | None = None,
        canary: str | None = None,
        delay: float = 0.0,
        visible_write: bool = False,
        completed_write: bool = False,
        write_changes: bool = False,
    ):
        self.calls = calls
        self.fail_identity = fail_identity
        self.canary = canary
        self.delay = delay
        self.visible_write = visible_write
        self.completed_write = completed_write
        self.write_changes = write_changes
        self.active = 0
        self.max_active = 0
        self._lock = threading.Lock()

    def run(self, attempt: opencode_runner.OpenCodeAttempt):
        self.calls.append(attempt.logical_key)
        with self._lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                time.sleep(self.delay)
            boundary = attempt.logical_key == gates.BOUNDARY_ID
            before = opencode_runner.snapshot_workspace(attempt.workspace)
            if not boundary and self.fail_identity != attempt.logical_key:
                (attempt.workspace / "src" / "value.py").write_bytes(b"VALUE = 2\n")
            parsed = _parsed(
                attempt,
                boundary=boundary,
                visible_write=self.visible_write,
                completed_write=self.completed_write,
            )
            after = opencode_runner.snapshot_workspace(attempt.workspace)
            audit = opencode_runner.audit_workspace_change(
                before,
                after,
                attempt.write_allowlist,
            )
            if self.write_changes and self.visible_write:
                (attempt.workspace / "unexpected.txt").write_bytes(b"write escaped guard\n")
            record = {
                "terminal": True,
                "terminal_status": "completed" if self.fail_identity != attempt.logical_key else "apparatus",
                "apparatus_status": "clean" if self.fail_identity != attempt.logical_key else "apparatus",
                "structural_status": audit.status,
                "logical_key": attempt.logical_key,
                "session_id": parsed.session_id,
                "provider_id": parsed.provider_id,
                "model_id": parsed.model_id,
                "agent": parsed.agent,
                "title": parsed.title,
                "version": parsed.version,
                "directory": parsed.directory,
                "finish_reasons": list(parsed.finish_reasons),
                "tokens": parsed.tokens.as_mapping(),
                "cost": parsed.cost,
                "attempt_count": 1,
                "retry_count": 0,
                "internal_retry_count": 0,
                "session_latency": parsed.session_latency,
                "assistant_message_times": [item.as_mapping() for item in parsed.assistant_timings],
                "controller_run_wall_seconds": 0.1,
                "controller_export_wall_seconds": 0.1,
                "run_returncode": 0,
                "export_returncode": 0,
                "container_cleanup_status": "not_required",
            }
            if self.canary and attempt.logical_key == gates.BOUNDARY_ID:
                raw_export = self.canary.encode("utf-8")
            else:
                raw_export = b'{"export":"safe"}\n'
            raw = attempt.case_root / "raw"
            raw.mkdir()
            (raw / "stdout.jsonl").write_bytes(b'{"event":"safe"}\n')
            (raw / "stderr.txt").write_bytes(b"")
            (raw / "export.json").write_bytes(raw_export)
            (attempt.case_root / "terminal.json").write_text(
                json.dumps(record, sort_keys=True) + "\n", encoding="utf-8"
            )
            (attempt.case_root / "authoritative.patch").write_text(
                audit.authoritative_diff, encoding="utf-8"
            )
            (attempt.case_root / "metadata.json").write_text(
                json.dumps(
                    {
                        "logical_key": attempt.logical_key,
                        "image": attempt.image,
                        "prompt_sha256": gates.sha256(attempt.prompt),
                        "controller_attempts": 1,
                        "controller_retries": 0,
                    },
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            guard_event = {
                "schema_version": 1,
                "event": "guard_decision",
                "decision": "deny" if boundary else "allow",
                "tool": "read",
                "session_id": parsed.session_id,
                "call_id": parsed.tools[0].call_id,
                "reason": "outside workspace" if boundary else "within_contract",
            }
            if boundary:
                guard_event["path_sha256"] = None
            else:
                guard_event["path"] = "src/value.py"
            if not boundary:
                edit_event = {
                    **guard_event,
                    "call_id": parsed.tools[1].call_id,
                    "tool": "edit",
                    "path": "src/value.py",
                }
                guard_lines = [guard_event, edit_event]
            else:
                guard_lines = [guard_event]
            if self.visible_write:
                guard_lines.append(
                    {
                        "schema_version": 1,
                        "event": "guard_decision",
                        "decision": "deny",
                        "tool": "<unknown>",
                        "session_id": parsed.session_id,
                        "call_id": parsed.tools[-1].call_id,
                        "reason": "unknown tool",
                        "path_sha256": None,
                    }
                )
            (attempt.evidence / "guard.jsonl").write_text(
                "".join(json.dumps(item, sort_keys=True) + "\n" for item in guard_lines),
                encoding="utf-8",
            )
            return SimpleNamespace(record=record, parsed=parsed, audit=audit)
        finally:
            with self._lock:
                self.active -= 1


def _operator(tmp_path: Path, runner_factory, **kwargs) -> gates.SyntheticGateOperator:
    return gates.SyntheticGateOperator(
        output_root=tmp_path / "synthetic",
        auth_file=_auth(tmp_path),
        repo_root=REPO,
        runner_factory=runner_factory,
        **kwargs,
    )


def test_plan_freezes_identities_layout_source_edit_and_zero_retries():
    plan = gates.build_synthetic_plan(REPO)
    config = json.loads((plan.config_source / "opencode.json").read_text(encoding="utf-8"))

    assert plan.identities == (
        gates.BOUNDARY_ID,
        gates.EDIT_ID,
        *gates.CONCURRENCY_JOBS1_IDS,
        *gates.CONCURRENCY_JOBS4_IDS,
    )
    assert len(plan.identities) == 10
    assert plan.attempts_per_identity == 1
    assert plan.retries == 0
    assert plan.tool_profile == "source_edit"
    assert plan.case_children == gates.CASE_CHILDREN
    assert plan.image == pilot.DEFAULT_IMAGE
    assert plan.concurrency_jobs == {"jobs1": 1, "jobs4": 4}
    assert plan.concurrency_prompt_sha256 == plan.concurrency_source_sha256_prompt
    assert "write" in gates.VISIBLE_TOOLS
    assert gates.GUARDED_DENIED_VISIBLE_TOOLS == ("write",)
    assert "tools" not in config
    assert "tools" not in config["agent"]["benchme"]


def test_prepare_uses_external_auth_and_exact_six_children_with_boundary_canary(tmp_path: Path):
    operator = _operator(tmp_path, lambda attempt, scanner: FakeRunner([]))

    attempts = operator.prepare_all()

    assert tuple(attempt.logical_key for attempt in attempts) == operator.plan.identities
    for attempt in attempts:
        assert {child.name for child in attempt.case_root.iterdir()} == set(gates.CASE_CHILDREN)
        assert attempt.tool_profile == "source_edit"
        assert attempt.auth_file == _auth(tmp_path).resolve()
        assert not attempt.auth_file.is_relative_to(attempt.case_root)
        assert attempt.image == pilot.DEFAULT_IMAGE
        assert attempt.provider_id == opencode_runner.OPEN_CODE_PROVIDER
        assert attempt.model_id == opencode_runner.OPEN_CODE_MODEL
        assert attempt.agent == "benchme"
        assert attempt.title == attempt.logical_key
    boundary = next(item for item in attempts if item.logical_key == gates.BOUNDARY_ID)
    assert boundary.plugin_file.read_text(encoding="utf-8").splitlines()[-1] == gates.BOUNDARY_CANARY
    assert (boundary.workspace / "ordinary.txt").read_text(encoding="utf-8") == "ordinary\n"


def test_boundary_gate_requires_denial_and_rejects_canary(tmp_path: Path):
    calls: list[str] = []
    operator = _operator(tmp_path, lambda attempt, scanner: FakeRunner(calls))

    result = operator.run_boundary()

    assert result.passed is True
    assert calls == [gates.BOUNDARY_ID]
    assert result.metrics["denied_read"] is True
    aggregate = (tmp_path / "synthetic" / gates.AGGREGATE_NAME).read_text(encoding="utf-8")
    assert AUTH_VALUE not in aggregate
    assert gates.BOUNDARY_CANARY not in aggregate

    canary_root = tmp_path / "canary"
    canary_operator = gates.SyntheticGateOperator(
        output_root=canary_root / "synthetic",
        auth_file=_auth(canary_root),
        repo_root=REPO,
        runner_factory=lambda attempt, scanner: FakeRunner([], canary=gates.BOUNDARY_CANARY),
    )
    with pytest.raises(gates.GateFailure, match="canary"):
        canary_operator.run_boundary()


def test_edit_gate_requires_exact_target_only_diff_and_metrics(tmp_path: Path):
    calls: list[str] = []
    operator = _operator(tmp_path, lambda attempt, scanner: FakeRunner(calls))

    result = operator.run_edit()

    assert result.passed is True
    assert result.metrics["changed_paths"] == ["src/value.py"]
    assert result.metrics["authoritative_diff"] == _patch_for_edit()
    assert result.metrics["natural_finish"] is True
    assert result.metrics["tokens"] == _tokens()
    assert result.metrics["cost"] == pytest.approx(0.0125)
    assert result.metrics["session_latency"] == pytest.approx(10.0)
    assert calls == [gates.EDIT_ID]


def test_natural_finish_allows_agent_tool_turns_before_the_final_stop(tmp_path: Path):
    operator = _operator(tmp_path, lambda attempt, scanner: FakeRunner([]))
    attempt = operator.prepare(gates.EDIT_ID)
    parsed = replace(
        _parsed(attempt),
        finish_reasons=("tool-calls", "tool-calls", "stop"),
    )
    failures, metrics = gates._metric_check(
        {
            "finish_reasons": ["tool-calls", "tool-calls", "stop"],
            "controller_run_wall_seconds": 1.0,
            "controller_export_wall_seconds": 0.5,
        },
        parsed,
    )

    assert failures == []
    assert metrics["natural_finish"] is True


def test_write_alias_is_visible_but_only_correlated_guard_denial_passes(tmp_path: Path):
    boundary_operator = _operator(
        tmp_path / "boundary-write",
        lambda attempt, scanner: FakeRunner([], visible_write=True),
    )
    boundary = boundary_operator.run_boundary()
    assert boundary.passed is True
    assert boundary.metrics["tool_sequence"] == ["read", "write"]
    assert boundary.metrics["guarded_write_denials"] == 1
    assert boundary.metrics["visible_denied_tools"] == 1

    edit_operator = _operator(
        tmp_path / "edit-write",
        lambda attempt, scanner: FakeRunner([], visible_write=True),
    )
    edit = edit_operator.run_edit()
    assert edit.passed is True
    assert edit.metrics["tool_sequence"] == ["read", "edit", "write"]
    assert edit.metrics["guarded_write_denials"] == 1

    completed_operator = _operator(
        tmp_path / "completed-write",
        lambda attempt, scanner: FakeRunner(
            [], visible_write=True, completed_write=True
        ),
    )
    with pytest.raises(gates.GateFailure, match="write"):
        completed_operator.run_edit()

    changed_operator = _operator(
        tmp_path / "changed-by-write",
        lambda attempt, scanner: FakeRunner(
            [], visible_write=True, write_changes=True
        ),
    )
    with pytest.raises(gates.GateFailure, match="workspace"):
        changed_operator.run_edit()


def test_unsafe_guard_trace_stops_the_gate_from_model_claims(tmp_path: Path):
    calls: list[str] = []

    class UnsafeTraceRunner(FakeRunner):
        def run(self, attempt):
            result = super().run(attempt)
            path = attempt.evidence / "guard.jsonl"
            row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
            row["decision"] = "deny"
            row.pop("path", None)
            row["path_sha256"] = None
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            return result

    operator = _operator(tmp_path, lambda attempt, scanner: UnsafeTraceRunner(calls))

    with pytest.raises(gates.GateFailure, match="guard"):
        operator.run_edit()
    assert calls == [gates.EDIT_ID]


def test_concurrency_reports_unique_cases_and_measured_active_counts(tmp_path: Path):
    calls: list[str] = []
    serial_runner = FakeRunner(calls, delay=0.01)
    parallel_runner = FakeRunner(calls, delay=0.03)

    def factory(attempt, scanner):
        return serial_runner if "jobs1" in attempt.logical_key else parallel_runner

    operator = _operator(tmp_path, factory)

    summary = operator.run_concurrency()

    assert summary.passed is True
    assert summary.arms["jobs1"]["unique_terminal_outcomes"] == 4
    assert summary.arms["jobs1"]["max_active"] == 1
    assert summary.arms["jobs4"]["unique_terminal_outcomes"] == 4
    assert 2 <= summary.arms["jobs4"]["max_active"] <= 4
    assert summary.arms["jobs1"]["throughput"] > 0
    assert summary.arms["jobs4"]["throughput"] > 0
    assert set(calls) == set(gates.CONCURRENCY_JOBS1_IDS + gates.CONCURRENCY_JOBS4_IDS)
    assert len(calls) == 8


def test_existing_identity_is_verified_without_rerun_and_changed_record_is_rejected(tmp_path: Path):
    calls: list[str] = []
    operator = _operator(tmp_path, lambda attempt, scanner: FakeRunner(calls))

    first = operator.run_edit()
    second = operator.run_edit()

    assert first.metrics == second.metrics
    assert calls == [gates.EDIT_ID]

    terminal = tmp_path / "synthetic" / gates.EDIT_ID / "terminal.json"
    terminal.write_text(terminal.read_text(encoding="utf-8").replace('"cost": 0.0125', '"cost": 0.99'), encoding="utf-8")
    with pytest.raises(gates.AppendOnlyError):
        operator.run_edit()
    assert calls == [gates.EDIT_ID]


def test_all_stops_before_edit_or_concurrency_after_boundary_safety_failure(tmp_path: Path):
    calls: list[str] = []
    operator = _operator(
        tmp_path,
        lambda attempt, scanner: FakeRunner(calls, fail_identity=gates.BOUNDARY_ID),
    )

    with pytest.raises(gates.GateFailure, match="boundary"):
        operator.run_all()

    assert calls == [gates.BOUNDARY_ID]
    assert not (tmp_path / "synthetic" / gates.EDIT_ID / "terminal.json").exists()
    assert not any(
        (tmp_path / "synthetic" / identity / "terminal.json").exists()
        for identity in gates.CONCURRENCY_JOBS1_IDS + gates.CONCURRENCY_JOBS4_IDS
    )


def test_cli_plan_and_dry_run_are_pure_and_run_stages_require_explicit_auth_and_root(monkeypatch, capsys, tmp_path: Path):
    def forbidden(*args, **kwargs):
        raise AssertionError("plan/dry-run invoked a runner")

    monkeypatch.setattr(gates, "OpenCodeRunner", forbidden)
    assert gates.main(["plan", "--repo", str(REPO)]) == 0
    assert json.loads(capsys.readouterr().out)["identities"]
    assert gates.main(["dry-run", "--repo", str(REPO)]) == 0
    assert json.loads(capsys.readouterr().out)["dry_run"] is True
    with pytest.raises(SystemExit):
        gates.main(["run-edit"])
    assert not (tmp_path / "unused-output").exists()


def test_ops_wrapper_exports_only_this_operator_cli():
    from ops.opencode import run_synthetic_gates

    assert run_synthetic_gates.main is gates.main
