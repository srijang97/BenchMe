from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import qwen_report


RUN1 = "11111111-1111-4111-8111-111111111111"
RUN2 = "22222222-2222-4222-8222-222222222222"
REQ1 = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
REQ2 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
REQ3 = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
REQ4 = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
SHA = "a" * 40
PROMPT = "b" * 64
SCHEMA = "c" * 64
RECIPE = "d" * 64


def _run(root, run_id, start, end, *, experiment_id="exp-v1", price=2.29):
    run_dir = root / "runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "experiment_id": experiment_id,
                "run_id": run_id,
                "started_at": start,
                "ended_at": end,
                "instance_price_usd_per_hour": price,
                "model": {"repository": "Qwen/Qwen3.8-27B"},
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "calls.jsonl").touch()
    return run_dir


def _attempt(run_id, request_id, attempt, *, family="semantic", outcome="completed", **extra):
    row = {
        "schema_version": 1,
        "experiment_id": "exp-v1",
        "run_id": run_id,
        "request_id": request_id,
        "attempt": attempt,
        "retry_count": attempt - 1,
        "timestamp": f"2026-08-20T00:00:0{attempt}+00:00",
        "prompt_sha256": PROMPT,
        "schema_sha256": SCHEMA,
        "recipe_hash": RECIPE,
        "outcome": outcome,
        "family": family,
        "capsule_sha": SHA,
        "elapsed_ms": 10.0,
        "client_ttft_ms": 2.0,
        "queue_ms": None,
        "server_ttft_ms": None,
        "decode_ms": 6.0,
        "tokens_per_second": 4.0,
        "prompt_tokens": 5,
        "reasoning_tokens": None,
        "completion_tokens": 8,
        "total_tokens": 13,
        "validation_ok": outcome == "completed",
        "validation_reason": None if outcome == "completed" else outcome,
        "finish_reason": "stop" if outcome == "completed" else None,
        "raw_response_sha256": "e" * 64,
        "downstream_manifest_key": None,
    }
    row.update(extra)
    return row


def _write_calls(run_dir, rows):
    (run_dir / "calls.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


def test_nearest_rank_percentile_is_exact_for_empty_one_and_ties():
    assert qwen_report.nearest_rank([], 50) is None
    assert qwen_report.nearest_rank([7], 50) == 7
    assert qwen_report.nearest_rank([3, 1, 2, 2], 50) == 2
    assert qwen_report.nearest_rank([3, 1, 2, 2], 95) == 3
    assert qwen_report.nearest_rank([3, 1, 2, 2], 0) == 1


def test_report_aggregates_attempts_by_latest_logical_request_not_attempt_count(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:10+00:00")
    _write_calls(
        run,
        [
            _attempt(RUN1, REQ1, 1, outcome="error", validation_ok=None),
            _attempt(RUN1, REQ1, 2, outcome="completed", elapsed_ms=30.0),
            _attempt(RUN1, REQ2, 1, outcome="invalid", validation_ok=False),
        ],
    )

    report = qwen_report.summarize(qwen_report.load_experiment(root))

    assert report["attempts"] == 3
    assert report["logical_requests"] == 2
    assert report["completed"]["n"] == 1
    assert report["schema_valid"]["n"] == 1
    assert report["usable_outputs"]["n"] == 0
    assert report["logical_outcomes"][REQ1] == "completed"
    assert report["logical_outcomes"][REQ2] == "invalid"


def test_report_reads_all_runs_manifest_and_optional_patchruns_and_unions_overlap_cost(tmp_path):
    root = tmp_path / "exp-v1"
    run1 = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:10+00:00")
    run2 = _run(root, RUN2, "2026-08-20T00:00:05+00:00", "2026-08-20T00:00:15+00:00")
    _write_calls(run1, [_attempt(RUN1, REQ1, 1, family="semantic")])
    _write_calls(run2, [_attempt(RUN2, REQ2, 1, family="semantic")])
    (root / "patches").mkdir()
    (root / "patches" / "manifest.jsonl").write_text(
        json.dumps(
            {
                "experiment_id": "exp-v1",
                "run_id": RUN1,
                "request_id": REQ1,
                "family": "semantic",
                "sha": SHA,
                "patch_path": "miner/out/inference/exp-v1/p.patch",
                "validation_reason": None,
                "execution_key": "patch-1",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "patchruns.jsonl").write_text(
        json.dumps(
            {
                "experiment_id": "exp-v1",
                "request_id": REQ1,
                "execution_key": "patch-1",
                "verdict": "survived",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    loaded = qwen_report.load_experiment(root)
    report = qwen_report.summarize(loaded)

    assert len(loaded.runs) == 2
    assert len(loaded.attempts) == 2
    assert len(loaded.manifest) == 1
    assert len(loaded.patchruns) == 1
    assert report["cost"]["operational_wall_seconds"] == 15.0
    assert report["cost"]["operational_wall_cost_usd"] == pytest.approx(15 / 3600 * 2.29)
    assert report["cost"]["operational_wall_cost_usd"] < 2 * (10 / 3600 * 2.29)


def test_family_quality_rules_keep_spec_semantic_and_alternate_separate(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:01:00+00:00")
    rows = [
        _attempt(RUN1, REQ1, 1, family="spec", validation_reason=None, unclear=False, leaked=False),
        _attempt(RUN1, REQ2, 1, family="spec", validation_reason=None, unclear=True, leaked=False),
        _attempt(RUN1, REQ3, 1, family="semantic", validation_reason=None),
        _attempt(RUN1, REQ4, 1, family="alternate", validation_reason=None),
    ]
    _write_calls(run, rows)
    (root / "patches").mkdir()
    (root / "patches" / "manifest.jsonl").write_text(
        "".join(
            json.dumps(row)
            + "\n"
            for row in [
                {
                    "experiment_id": "exp-v1",
                    "run_id": RUN1,
                    "request_id": REQ1,
                    "family": "spec",
                    "unclear": False,
                    "leaked": False,
                    "validation_reason": None,
                },
                {
                    "experiment_id": "exp-v1",
                    "run_id": RUN1,
                    "request_id": REQ2,
                    "family": "spec",
                    "unclear": True,
                    "leaked": False,
                    "validation_reason": None,
                },
                {
                    "experiment_id": "exp-v1",
                    "run_id": RUN1,
                    "request_id": REQ3,
                    "family": "semantic",
                    "patch_path": "semantic.patch",
                    "validation_reason": None,
                },
                {
                    "experiment_id": "exp-v1",
                    "run_id": RUN1,
                    "request_id": REQ4,
                    "family": "alternate",
                    "patch_path": "alternate.patch",
                    "validation_reason": None,
                    "divergent": True,
                },
            ]
        ),
        encoding="utf-8",
    )
    (root / "patchruns.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "experiment_id": "exp-v1",
                    "request_id": request_id,
                    "verdict": verdict,
                }
            )
            + "\n"
            for request_id, verdict in ((REQ3, "killed"), (REQ4, "survived"))
        ),
        encoding="utf-8",
    )

    report = qwen_report.summarize(qwen_report.load_experiment(root))
    text = qwen_report.render(report)

    assert report["families"]["spec"]["usable"]["n"] == 1
    assert report["families"]["spec"]["unclear"]["n"] == 1
    assert report["families"]["semantic"]["patch_yield"]["n"] == 1
    assert report["families"]["semantic"]["execution"]["killed"]["n"] == 1
    assert report["families"]["alternate"]["divergence"]["n"] == 1
    assert report["families"]["alternate"]["patch_yield"]["n"] == 1
    assert "spec unclear: 1/2" in text
    assert "semantic patch yield: 1/1" in text
    assert "alternate divergence: 1/1" in text


def test_report_prints_explicit_denominators_and_null_missing_telemetry(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    _write_calls(run, [_attempt(RUN1, REQ1, 1, family="spec", queue_ms=None, server_ttft_ms=None)])

    report = qwen_report.summarize(qwen_report.load_experiment(root))
    text = qwen_report.render(report)

    assert report["telemetry"]["queue_ms"]["p50"] is None
    assert report["telemetry"]["queue_ms"]["measured"] == 0
    for phrase in ("attempts: 1", "logical requests: 1", "completed: 1/1", "schema-valid: 1/1", "usable: 0/1"):
        assert phrase in text
    assert "queue_ms p50: null (0/1 measured)" in text
    assert "0/0" not in text or "0/0" in text


def test_malformed_or_inconsistent_ledgers_fail_closed(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    row = _attempt(RUN2, REQ1, 1)
    _write_calls(run, [row])

    with pytest.raises(qwen_report.LedgerError, match="run_id"):
        qwen_report.load_experiment(root)

    _write_calls(run, [_attempt(RUN1, REQ1, 1), _attempt(RUN1, REQ1, 1)])
    with pytest.raises(qwen_report.LedgerError, match="attempt identity"):
        qwen_report.load_experiment(root)


def test_attempt_missing_record_contract_timestamp_fails_closed(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    row = _attempt(RUN1, REQ1, 1)
    row.pop("timestamp")
    _write_calls(run, [row])

    with pytest.raises(qwen_report.LedgerError, match="timestamp"):
        qwen_report.load_experiment(root)


def test_cost_per_metric_is_null_when_denominator_is_zero(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    _write_calls(run, [_attempt(RUN1, REQ1, 1, outcome="apparatus", validation_ok=None)])

    report = qwen_report.summarize(qwen_report.load_experiment(root))

    assert report["cost"]["per_completed_usd"] is None
    assert report["cost"]["per_schema_valid_usd"] is None
    assert report["cost"]["per_usable_usd"] is None
    assert "cost/completed: null (cost/0)" in qwen_report.render(report)


def test_operational_cost_is_null_when_a_run_interval_is_missing(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    _write_calls(run, [_attempt(RUN1, REQ1, 1)])
    missing = _run(root, RUN2, "2026-08-20T00:00:02+00:00", "2026-08-20T00:00:03+00:00")
    data = json.loads((missing / "run.json").read_text(encoding="utf-8"))
    data.pop("ended_at")
    (missing / "run.json").write_text(json.dumps(data), encoding="utf-8")
    _write_calls(missing, [_attempt(RUN2, REQ2, 1)])

    report = qwen_report.summarize(qwen_report.load_experiment(root))

    assert report["cost"]["operational_wall_seconds"] is None
    assert report["cost"]["operational_wall_cost_usd"] is None
