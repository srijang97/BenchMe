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
    assert qwen_report.nearest_rank([1, 2, 3], 33.4) == 2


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


def test_latest_logical_attempt_prefers_newer_run_start_over_run_directory_order(tmp_path):
    root = tmp_path / "exp-v1"
    older = _run(root, RUN2, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:10+00:00")
    newer = _run(root, RUN1, "2026-08-20T00:01:00+00:00", "2026-08-20T00:01:10+00:00")
    _write_calls(older, [_attempt(RUN2, REQ1, 1, outcome="invalid", validation_ok=False)])
    _write_calls(newer, [_attempt(RUN1, REQ1, 1, outcome="completed")])

    report = qwen_report.summarize(qwen_report.load_experiment(root))

    assert report["logical_outcomes"][REQ1] == "completed"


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
                "manifest_key": f"{SHA}:semantic:1",
                "validation_reason": None,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "patchruns.jsonl").write_text(
        json.dumps(
            {
                "experiment_id": "exp-v1",
                "patch_path": "miner/out/inference/exp-v1/p.patch",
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
    (root / "specs").mkdir()
    (root / "specs" / "spec-1.json").write_text(
        json.dumps(
            {
                "provider": "qwen",
                "experiment_id": "exp-v1",
                "run_id": RUN1,
                "request_id": REQ1,
                "spec": "usable spec",
                "unclear": False,
                "leaked": False,
                "symbols_leaked": [],
                "failure": None,
            }
        ),
        encoding="utf-8",
    )
    (root / "specs" / "spec-2.json").write_text(
        json.dumps(
            {
                "provider": "qwen",
                "experiment_id": "exp-v1",
                "run_id": RUN1,
                "request_id": REQ2,
                "spec": "unclear spec",
                "unclear": True,
                "leaked": False,
                "symbols_leaked": [],
                "failure": None,
            }
        ),
        encoding="utf-8",
    )
    (root / "patches").mkdir()
    (root / "patches" / "semantic.patch").write_text(
        "diff --git a/foo.py b/foo.py\n", encoding="utf-8"
    )
    (root / "patches" / "alternate.patch").write_text(
        "diff --git a/foo.py b/foo.py\n", encoding="utf-8"
    )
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
                    "patch_path": "miner/out/inference/exp-v1/patches/semantic.patch",
                    "manifest_key": f"{SHA}:semantic:1",
                    "validation_reason": None,
                },
                {
                    "experiment_id": "exp-v1",
                    "run_id": RUN1,
                    "request_id": REQ4,
                    "family": "alternate",
                    "patch_path": "miner/out/inference/exp-v1/patches/alternate.patch",
                    "manifest_key": f"{SHA}:alternate:1",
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
                    "patch_path": (
                        "miner/out/inference/exp-v1/patches/semantic.patch"
                        if request_id == REQ3
                        else "miner/out/inference/exp-v1/patches/alternate.patch"
                    ),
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


def test_historical_empty_patch_is_no_change_and_not_usable(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    _write_calls(
        run,
        [
            _attempt(RUN1, REQ1, 1, family="semantic"),
            _attempt(RUN1, REQ2, 1, family="semantic"),
        ],
    )
    patches_root = root / "patches"
    patches_root.mkdir()
    empty_path = patches_root / "empty.patch"
    nonempty_path = patches_root / "nonempty.patch"
    empty_path.write_bytes(b"")
    nonempty_path.write_text("diff --git a/foo.py b/foo.py\n", encoding="utf-8")
    manifest_path = patches_root / "manifest.jsonl"
    manifest_path.write_text(
        "".join(
            json.dumps(row) + "\n"
            for row in [
                {
                    "experiment_id": "exp-v1",
                    "run_id": RUN1,
                    "request_id": REQ1,
                    "family": "semantic",
                    "manifest_key": f"{SHA}:semantic:1",
                    "patch_path": "miner/out/inference/exp-v1/patches/empty.patch",
                    "validation_reason": None,
                },
                {
                    "experiment_id": "exp-v1",
                    "run_id": RUN1,
                    "request_id": REQ2,
                    "family": "semantic",
                    "manifest_key": f"{SHA}:semantic:2",
                    "patch_path": "miner/out/inference/exp-v1/patches/nonempty.patch",
                    "validation_reason": None,
                },
            ]
        ),
        encoding="utf-8",
    )

    report = qwen_report.summarize(qwen_report.load_experiment(root))
    quality = report["families"]["semantic"]["quality"]

    assert quality["no_change"] == {"n": 1, "d": 2, "rate": 0.5}
    assert quality["patch_yield"] == {"n": 1, "d": 2, "rate": 0.5}
    assert quality["usable"] == {"n": 1, "d": 2, "rate": 0.5}
    assert json.loads(manifest_path.read_text(encoding="utf-8").splitlines()[0])["patch_path"]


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


def test_report_aggregates_split_percentiles_and_accounting_status_denominators(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    _write_calls(
        run,
        [
            _attempt(
                RUN1,
                REQ1,
                1,
                content_tokens=2,
                unassigned_tokens=0,
                reasoning_chars=10,
                reasoning_bytes=11,
                content_chars=20,
                content_bytes=21,
                token_accounting_status="exact",
            ),
            _attempt(
                RUN1,
                REQ2,
                1,
                content_tokens=None,
                unassigned_tokens=2,
                reasoning_chars=30,
                reasoning_bytes=31,
                content_chars=40,
                content_bytes=41,
                token_accounting_status="ambiguous",
            ),
        ],
    )

    report = qwen_report.summarize(qwen_report.load_experiment(root))
    telemetry = report["telemetry"]
    text = qwen_report.render(report)

    assert telemetry["content_tokens"] == {
        "p50": 2.0,
        "p95": 2.0,
        "measured": 1,
        "total": 2,
        "numerator": 1,
        "denominator": 2,
    }
    assert telemetry["unassigned_tokens"]["p50"] == 0.0
    assert telemetry["unassigned_tokens"]["p95"] == 2.0
    assert telemetry["reasoning_chars"]["p95"] == 30.0
    assert telemetry["reasoning_bytes"]["p95"] == 31.0
    assert telemetry["content_chars"]["p95"] == 40.0
    assert telemetry["content_bytes"]["p95"] == 41.0
    status = telemetry["accounting_status"]
    assert status["measured"] == 2
    assert status["total"] == 2
    assert status["exact"] == {"n": 1, "d": 2, "rate": 0.5}
    assert status["ambiguous"] == {"n": 1, "d": 2, "rate": 0.5}
    assert "accounting_status exact: 1/2" in text


def test_quality_joins_owning_artifacts_and_patchruns_by_canonical_path(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    _write_calls(
        run,
        [
            _attempt(
                RUN1,
                REQ1,
                1,
                family="spec",
                unclear=True,
                leaked=True,
                symbols_leaked=["fabricated"],
            ),
            _attempt(
                RUN1,
                REQ3,
                1,
                family="semantic",
                validation_reason="syntax_error",
                downstream_manifest_path="miner/out/inference/exp-v1/patches/manifest.jsonl",
                downstream_manifest_key=f"{SHA}:semantic:1",
            ),
        ],
    )
    (root / "specs").mkdir()
    (root / "specs" / "spec.json").write_text(
        json.dumps(
            {
                "provider": "qwen",
                "experiment_id": "exp-v1",
                "run_id": RUN1,
                "request_id": REQ1,
                "spec": "owning artifact",
                "unclear": False,
                "leaked": False,
                "symbols_leaked": [],
                "failure": None,
            }
        ),
        encoding="utf-8",
    )
    (root / "patches").mkdir()
    (root / "patches" / "manifest.jsonl").write_text(
        json.dumps(
            {
                "provider": "qwen",
                "experiment_id": "exp-v1",
                "run_id": RUN1,
                "request_id": REQ3,
                "family": "semantic",
                "manifest_key": f"{SHA}:semantic:1",
                "patch_path": "owned.patch",
                "validation_reason": None,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "patchruns.jsonl").write_text(
        json.dumps({"patch_path": "owned.patch", "verdict": "survived"}) + "\n",
        encoding="utf-8",
    )

    report = qwen_report.summarize(qwen_report.load_experiment(root))

    assert report["families"]["spec"]["usable"] == {"n": 1, "d": 1, "rate": 1.0}
    assert report["families"]["semantic"]["syntax"] == {"n": 0, "d": 1, "rate": 0.0}
    assert report["families"]["semantic"]["execution"]["survived"] == {"n": 1, "d": 1, "rate": 1.0}


def test_ambiguous_manifest_key_fails_closed(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    _write_calls(
        run,
        [
            _attempt(
                RUN1,
                REQ1,
                1,
                family="semantic",
                downstream_manifest_path="miner/out/inference/exp-v1/patches/manifest.jsonl",
                downstream_manifest_key="shared-key",
            )
        ],
    )
    (root / "patches").mkdir()
    (root / "patches" / "manifest.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "experiment_id": "exp-v1",
                    "run_id": RUN1,
                    "request_id": request_id,
                    "family": "semantic",
                    "manifest_key": "shared-key",
                    "patch_path": f"{request_id}.patch",
                    "validation_reason": None,
                }
            )
            + "\n"
            for request_id in (REQ1, REQ2)
        ),
        encoding="utf-8",
    )

    with pytest.raises(qwen_report.LedgerError, match="ambiguous manifest key"):
        qwen_report.load_experiment(root)


def test_patchrun_request_identity_cannot_override_canonical_patch_path(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    _write_calls(run, [_attempt(RUN1, REQ3, 1, family="semantic")])
    (root / "patches").mkdir()
    (root / "patches" / "manifest.jsonl").write_text(
        json.dumps(
            {
                "experiment_id": "exp-v1",
                "run_id": RUN1,
                "request_id": REQ3,
                "family": "semantic",
                "manifest_key": f"{SHA}:semantic:1",
                "patch_path": "owned.patch",
                "validation_reason": None,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "patchruns.jsonl").write_text(
        json.dumps({"request_id": REQ3, "patch_path": "other.patch", "verdict": "survived"}) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(qwen_report.LedgerError, match="patch_path"):
        qwen_report.summarize(qwen_report.load_experiment(root))


def test_malformed_calls_jsonl_fails_closed_with_file_and_line(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    (run / "calls.jsonl").write_text("{}\nnot-json\n", encoding="utf-8")

    with pytest.raises(qwen_report.LedgerError, match=r"calls\.jsonl:2"):
        qwen_report.load_experiment(root)


def test_mixed_naive_and_aware_run_timestamps_merge_in_utc(tmp_path):
    root = tmp_path / "exp-v1"
    run1 = _run(root, RUN1, "2026-08-20T00:00:00", "2026-08-20T00:00:10")
    run2 = _run(root, RUN2, "2026-08-19T20:00:05-04:00", "2026-08-19T20:00:15-04:00")
    _write_calls(run1, [_attempt(RUN1, REQ1, 1)])
    _write_calls(run2, [_attempt(RUN2, REQ2, 1)])

    report = qwen_report.summarize(qwen_report.load_experiment(root))

    assert report["cost"]["operational_wall_seconds"] == 15.0


def test_cost_and_telemetry_store_explicit_numerators_and_denominators(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    _write_calls(run, [_attempt(RUN1, REQ1, 1, prompt_tokens=5)])

    report = qwen_report.summarize(qwen_report.load_experiment(root))
    cost = report["cost"]

    assert cost["operational_wall"]["seconds"]["numerator"] == 1.0
    assert cost["operational_wall"]["seconds"]["denominator"] == 1
    assert cost["per_completed"]["numerator_usd"] == pytest.approx(cost["operational_wall_cost_usd"])
    assert cost["per_completed"]["denominator_requests"] == 1
    assert report["telemetry"]["prompt_tokens"]["numerator"] == 1
    assert report["telemetry"]["prompt_tokens"]["denominator"] == 1
    text = qwen_report.render(report)
    assert "numerator_seconds=1.0 / denominator_runs=1" in text
    assert "numerator_usd=" in text and "denominator_requests=1" in text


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


def test_linked_experiment_id_mismatch_fails_closed(tmp_path):
    root = tmp_path / "exp-v1"
    run = _run(root, RUN1, "2026-08-20T00:00:00+00:00", "2026-08-20T00:00:01+00:00")
    _write_calls(run, [_attempt(RUN1, REQ1, 1)])
    (root / "patches").mkdir()
    (root / "patches" / "manifest.jsonl").write_text(
        json.dumps({"experiment_id": "other-exp", "request_id": REQ1}) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(qwen_report.LedgerError, match="manifest experiment_id"):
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
