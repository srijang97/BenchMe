"""Task 4 tests for the pure Qwen stage coordinator and frozen handoff."""

from __future__ import annotations

from copy import deepcopy
from collections.abc import Mapping
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace

import pytest

from miner import generate, inference, prompts, validate_response
from miner.qwen_pipeline import (
    DurableTerminalRecord,
    FrozenSpecSource,
    PipelineConfig,
    dispatch_bounded_stop,
    freeze_spec_source,
    load_frozen_spec_source,
    main,
    plan_pipeline,
    preflight_plan,
    run_pipeline,
    PipelineStageTransport,
    PipelineTransportMap,
)
from miner.pipeline_records import LogicalOutcomeKey, OutcomeStore
from miner import experiment


ROOT = Path(__file__).resolve().parents[2]
HISTORICAL = ROOT / "docs" / "miner" / "2026-08-19-qwen-paired-alternate-specs.json"
CAPSULE_SOURCE_SHA = "2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e"
RECIPE_SHA = "75d7faf34d814551a5005ed89ee742e82d9650f453901b26af5049ab4786d94c"
MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
RECIPE_RAW_SHA = "5362a3ec31a6e0a1aec1dc5b85a5f52927b1f2403bf17ba64b52538401a1b57e"
RAW_FIXTURE_ROOT = Path(tempfile.gettempdir()) / "benchme-qwen-task4-raw-evidence"


def _historical_document() -> dict:
    return json.loads(HISTORICAL.read_text(encoding="utf-8"))


def _production_document(raw_paths=None, *, run_id="run-01", experiment_id="qwen-task4-test", raw_evidence_root=None) -> dict:
    document = _historical_document()
    capsule_source = ROOT / "docs" / "miner" / "2026-08-15-pilot-capsules.json"
    capsules = json.loads(capsule_source.read_text(encoding="utf-8"))["capsules"]
    prompt_hashes = [
        row["prompt_sha256"]
        for row in json.loads(
            (ROOT / "docs" / "miner" / "2026-08-20-qwen-tokenizer-counts.json").read_text(
                encoding="utf-8"
            )
        )["maps"]["nonthinking"]["eligible_prompt_identities"]
        if row["family"] == "spec"
    ]
    schema_hash = inference.canonical_sha256(validate_response.json_schema_for("spec"))
    rows = []
    raw_dir = RAW_FIXTURE_ROOT / "runs" / run_id / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    if raw_paths is None:
        raw_paths = []
        for index in range(1, 31):
            raw_path = raw_dir / f"{index:02d}.txt"
            raw_bytes = f"raw-attempt-{index}".encode("utf-8")
            raw_path.write_bytes(raw_bytes)
            raw_paths.append(raw_path)
    raw_paths = [Path(path) for path in raw_paths]
    if len(raw_paths) != 30:
        raise ValueError("test production document requires 30 raw paths")
    evidence_root = Path(raw_evidence_root) if raw_evidence_root is not None else RAW_FIXTURE_ROOT
    for index, row in enumerate(document["specs"], 1):
        capsule = capsules[index - 1]
        handoff = deepcopy(row)
        handoff.update(
            {
                "provider": "qwen",
                "model": "benchme-qwen3.8-27b-bf16",
                "served_model_alias": "benchme-qwen3.8-27b-bf16",
                "model_repository": MODEL_REPOSITORY,
                "model_revision": MODEL_REVISION,
                "precision": "bf16",
                "thinking": False,
                "recipe_raw_sha256": RECIPE_RAW_SHA,
                "recipe_hash": RECIPE_SHA,
                "prompt_sha256": prompt_hashes[(index - 1) % len(prompt_hashes)],
                "schema_sha256": schema_hash,
                "capsule_source_sha256": CAPSULE_SOURCE_SHA,
                "source_file_path": str(capsule_source),
                "source_file_sha256": CAPSULE_SOURCE_SHA,
                "capsule_source_row_sha256": hashlib.sha256(
                    inference.canonical_json_bytes(capsule)
                ).hexdigest(),
                "experiment_id": experiment_id,
                "run_id": run_id,
                "request_id": f"request-{index:02d}",
                "attempt_count": 1,
                "retry_count": 0,
                "finish_reason": "stop",
                "terminal": True,
                "terminal_status": "completed",
                "raw_attempt_path": str(raw_paths[index - 1]),
                "raw_attempt_sha256": hashlib.sha256(raw_paths[index - 1].read_bytes()).hexdigest(),
                "run_evidence_root": str(evidence_root),
                "provenance": {
                    "provider": "qwen",
                    "model_repository": MODEL_REPOSITORY,
                    "model_revision": MODEL_REVISION,
                    "recipe_hash": RECIPE_SHA,
                },
                "apparatus_status": "clean",
                "structural_status": "valid" if row["eligible"] else "ineligible",
                "substantive_status": "unmeasured",
                "hidden_status": "not_applicable",
                "queue_ms": 1,
                "seed": index,
                "code_path_count": row.get("code_path_count", 1),
            }
        )
        rows.append(handoff)
    return {
        "schema_version": 2,
        "source_mode": "production",
        "source_type": "qwen_spec_handoff",
        "capsule_source_path": str(capsule_source),
        "source_sha256": CAPSULE_SOURCE_SHA,
        "source_order": [row["sha"] for row in capsules],
        "run_evidence_root": str(evidence_root),
        "rows": rows,
        "provenance": {
            "provider": "qwen",
            "model_repository": MODEL_REPOSITORY,
            "model_revision": MODEL_REVISION,
            "recipe_hash": RECIPE_SHA,
        },
    }


def _valid_config(source: FrozenSpecSource | None = None) -> PipelineConfig:
    document = _production_document()
    prompt_hash = hashlib.sha256((ROOT / "miner" / "prompts.py").read_bytes()).hexdigest()
    return PipelineConfig(
        experiment_id="qwen-task4-test",
        capsule_source=ROOT / "docs" / "miner" / "2026-08-15-pilot-capsules.json",
        frozen_spec_source=source,
        family_treatments={
            "spec": "direct-qwen",
            "alternate": "dsh",
            "semantic": "dsh-virtual-region",
        },
        counts={"spec": 30, "semantic_per_capsule": 4, "alternate_per_callable": 2},
        jobs={"spec": 2, "alternate": 4, "semantic": 4},
        prompts={"spec": prompt_hash, "alternate": prompt_hash, "semantic": prompt_hash},
        schemas={
            "spec": inference.canonical_sha256(validate_response.json_schema_for("spec")),
            "alternate": inference.canonical_sha256(
                validate_response.json_schema_for("alternate")
            ),
            "semantic": inference.canonical_sha256(
                validate_response.json_schema_for("semantic")
            ),
        },
        controllers={
            "qwen": hashlib.sha256((ROOT / "miner" / "qwen_pipeline.py").read_bytes()).hexdigest(),
            "dsh": hashlib.sha256((ROOT / "miner" / "dsh_pipeline.py").read_bytes()).hexdigest(),
        },
        validator=hashlib.sha256((ROOT / "miner" / "validate_response.py").read_bytes()).hexdigest(),
        runtime_hashes={"recipe": RECIPE_SHA, "model_revision": MODEL_REVISION},
        source_mode=source.mode if source is not None else "production",
        semantic_selection="dsh-virtual-region",
    )


def _typed_transports(store, runner):
    return PipelineTransportMap(
        store=store,
        spec=PipelineStageTransport("spec", "direct-qwen", "qwen", 2, runner),
        alternate=PipelineStageTransport("alternate", "dsh", "dsh", 4, runner),
        semantic=PipelineStageTransport("semantic", "dsh-virtual-region", "dsh", 4, runner),
    )


def test_plan_has_exact_source_order_stage_order_and_logical_keys(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    plan = plan_pipeline(_valid_config(source))

    assert plan.stage_names == ("spec", "alternate", "semantic")
    assert len(plan.spec_items) == 30
    assert len(plan.semantic_items) == 120
    assert len(plan.alternate_items) == 36
    assert [item.row_index for item in plan.spec_items] == list(range(1, 31))
    assert [item.key.sample_index for item in plan.semantic_items[:4]] == [1, 2, 3, 4]
    assert [item.angle for item in plan.semantic_items[:4]] == list(prompts.ANGLES)
    assert all(item.key.sample_index in (1, 2) for item in plan.alternate_items)
    assert len(plan.logical_keys) == len(set(plan.logical_keys)) == 186
    assert plan.logical_keys == tuple(item.key for stage in plan.stages for item in stage.items)


def test_plan_is_pure_and_dry_run_calls_no_provider_store_or_ssh(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    plan = plan_pipeline(_valid_config(source))
    calls: list[object] = []

    class NoSideEffects:
        def __call__(self, *_args, **_kwargs):
            calls.append("provider")
            raise AssertionError("provider call during dry-run")

        def create(self, *_args, **_kwargs):
            calls.append("store")
            raise AssertionError("store write during dry-run")

        def ssh(self, *_args, **_kwargs):
            calls.append("ssh")
            raise AssertionError("SSH call during dry-run")

    before = tmp_path / "before"
    result = run_pipeline(plan, NoSideEffects(), dry_run=True)

    assert result.dry_run is True
    assert result.logical_keys == plan.logical_keys
    assert calls == []
    assert not before.exists()
    assert list(tmp_path.glob("**/*")) == [tmp_path / "frozen.json"]


def test_run_pipeline_enforces_terminal_stage_barriers(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    plan = plan_pipeline(_valid_config(source))
    calls: list[str] = []

    store = OutcomeStore(tmp_path / "outcomes")

    def transport(item):
        calls.append(item.key.family)
        record = {
            **item.key.as_mapping(),
            "terminal": True,
            "terminal_status": "completed",
            "apparatus_status": "clean",
            "structural_status": "valid",
            "substantive_status": "unmeasured",
            "hidden_status": "not_applicable",
            "queue_ms": 1,
            "request_id": f"{item.key.family}-{item.key.sample_index}",
            "seed": item.key.sample_index,
        }
        path = store.create(record)
        return DurableTerminalRecord(
            record=record,
            path=path,
            content_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )

    result = run_pipeline(
        plan,
        _typed_transports(store, transport),
    )

    assert result.completed_stage_names == ("spec", "alternate", "semantic")
    assert calls[:30] == ["spec"] * 30
    assert calls[30:66] == ["alternate"] * 36
    assert calls[66:] == ["semantic"] * 120


def test_production_run_pipeline_rejects_plain_mapping_or_callable_before_fallback_calls(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    plan = plan_pipeline(_valid_config(source))
    store = OutcomeStore(tmp_path / "outcomes")
    calls = []

    def fallback(item):
        calls.append(item.key)
        raise AssertionError("plain fallback must not be invoked")

    plain_mapping = {
        "store": store,
        "spec": fallback,
        "alternate": fallback,
        "semantic": fallback,
    }

    class PlainCallable:
        def __init__(self):
            self.store = store
            self.spec = fallback
            self.alternate = fallback
            self.semantic = fallback

        def __call__(self, item):
            return fallback(item)

    for transports in (plain_mapping, PlainCallable()):
        with pytest.raises(TypeError, match="PipelineTransportMap"):
            run_pipeline(plan, transports)
    assert calls == []


def test_run_pipeline_refuses_downstream_when_frozen_source_is_absent(tmp_path):
    plan = plan_pipeline(_valid_config(None))
    called: list[str] = []
    store = OutcomeStore(tmp_path / "store")

    def transport(item):
        called.append(item.key.family)
        record = {
            **item.key.as_mapping(),
            "terminal": True,
            "terminal_status": "completed",
            "apparatus_status": "clean",
            "structural_status": "valid",
            "substantive_status": "unmeasured",
            "hidden_status": "not_applicable",
            "queue_ms": 1,
            "request_id": f"{item.key.family}-{item.key.sample_index}",
            "seed": item.key.sample_index,
        }
        path = store.create(record)
        return DurableTerminalRecord(record=record, path=path, content_sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    with pytest.raises(RuntimeError, match="frozen specification"):
        run_pipeline(plan, _typed_transports(store, transport))
    assert called == ["spec"] * 30


def test_freeze_spec_source_preserves_ineligible_rows_but_excludes_them_from_alternates(tmp_path):
    document = _historical_document()
    source = freeze_spec_source(document, tmp_path / "frozen.json", mode="comparison")

    assert len(source.rows) == 30
    assert len(source.visible_rows) == 30
    assert len(source.eligible_rows) == 20
    assert len(source.callable_rows) == 18
    assert len(source.ineligible_rows) == 10
    assert source.callable_capsule_shas == tuple(row["sha"] for row in document["specs"] if row["alternate_callable"])


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d["specs"].pop(),
        lambda d: d["specs"].append(deepcopy(d["specs"][0])),
        lambda d: d["specs"].__setitem__(1, deepcopy(d["specs"][0])),
        lambda d: d["specs"][0].update({"retry_count": 1}),
        lambda d: d["specs"][0].update({"attempt_count": 2}),
        lambda d: d["specs"][0].update({"model_revision": "0" * 40}),
        lambda d: d["specs"][0].update({"recipe_hash": "0" * 64}),
        lambda d: d["specs"][0].update({"prompt_sha256": "bad"}),
        lambda d: d["specs"][0].update({"schema_sha256": "0" * 64}),
        lambda d: d["specs"][0].update({"sha": "0" * 40}),
        lambda d: d["specs"][0].update({"source_file_sha256": "bad"}),
        lambda d: d["specs"][0].update({"source_model_provenance": "unclear"}),
    ],
)
def test_freeze_spec_source_rejects_malformed_or_mismatched_rows(tmp_path, mutation):
    document = _production_document()
    document["specs"] = document.pop("rows")
    mutation(document)

    with pytest.raises(ValueError):
        freeze_spec_source(document, tmp_path / "frozen.json", mode="production")


def test_freeze_spec_source_refuses_overwrite_and_keeps_existing_bytes(tmp_path):
    destination = tmp_path / "frozen.json"
    destination.write_bytes(b"existing immutable bytes\n")

    with pytest.raises(FileExistsError):
        freeze_spec_source(_historical_document(), destination, mode="comparison")

    assert destination.read_bytes() == b"existing immutable bytes\n"


def test_frozen_handoff_round_trips_with_its_file_hash(tmp_path):
    destination = tmp_path / "frozen.json"
    written = freeze_spec_source(_historical_document(), destination, mode="comparison")
    loaded = load_frozen_spec_source(destination)

    assert loaded.file_sha256 == hashlib.sha256(destination.read_bytes()).hexdigest()
    assert loaded.source_sha256 == written.source_sha256 == CAPSULE_SOURCE_SHA
    assert loaded.callable_capsule_shas == written.callable_capsule_shas
    assert loaded.denominators == written.denominators


def test_plan_cli_is_read_only_and_reports_all_logical_keys(tmp_path, capsys):
    frozen_path = tmp_path / "frozen.json"
    freeze_spec_source(_production_document(), frozen_path, mode="production")
    assert main(["plan", "--dry-run", "--frozen-specs", str(frozen_path)]) == 0
    output = json.loads(capsys.readouterr().out)

    assert output["dry_run"] is True
    assert output["stages"] == ["spec", "alternate", "semantic"]
    assert output["counts"] == {"spec": 30, "alternate": 36, "semantic": 120}
    assert output["logical_key_count"] == 186


def test_freeze_spec_source_validates_qwen_attempt_and_provenance_fields(tmp_path):
    document = _historical_document()
    row = document["specs"][0]
    row.update(
        {
            "provider": "qwen",
            "model_repository": MODEL_REPOSITORY,
            "model_revision": MODEL_REVISION,
            "recipe_hash": RECIPE_SHA,
            "prompt_sha256": "a" * 64,
            "schema_sha256": "b" * 64,
            "attempt_count": 1,
            "retry_count": 0,
            "provenance": {
                "raw_response_sha256": "c" * 64,
                "source_file_sha256": row["source_file_sha256"],
            },
        }
    )

    with pytest.raises(ValueError):
        freeze_spec_source(document, tmp_path / "frozen.json", mode="comparison")


def test_claude_historical_handoff_is_comparison_only(tmp_path):
    source = freeze_spec_source(_historical_document(), tmp_path / "comparison.json", mode="comparison")
    assert source.mode == "comparison"
    with pytest.raises(ValueError, match="comparison"):
        plan_pipeline(_valid_config(source))
    with pytest.raises(ValueError, match="production"):
        freeze_spec_source(_historical_document(), tmp_path / "production.json", mode="production")


def test_writer_shaped_qwen_rows_freeze_and_reload_as_production(tmp_path):
    destination = tmp_path / "production.json"
    written = freeze_spec_source(_production_document(), destination, mode="production")
    loaded = load_frozen_spec_source(destination)
    assert loaded.mode == "production"
    assert loaded.source_type == "qwen_spec_handoff"
    assert loaded.source_order == tuple(row["sha"] for row in _production_document()["rows"])
    assert loaded.denominators["spec"] == 30
    assert loaded.denominators["spec_eligible"] == 20
    assert loaded.denominators["alternate_callable"] == 18
    assert loaded.denominators["alternate_calls"] == 36
    assert loaded.file_sha256 == written.file_sha256


def test_qwen_writer_materializer_round_trips_exact_30_rows_to_production(tmp_path):
    document = _production_document()
    specs_root = tmp_path / "specs"
    specs_root.mkdir()
    for row in document["rows"]:
        (specs_root / f"{row['sha'][:12]}.json").write_text(
            json.dumps(row, sort_keys=True) + "\n", encoding="utf-8"
        )
    frozen = generate.materialize_qwen_spec_handoff(
        specs_root, tmp_path / "handoff.json", document["capsule_source_path"]
    )
    reloaded = load_frozen_spec_source(tmp_path / "handoff.json")
    assert frozen.mode == reloaded.mode == "production"
    assert len(reloaded.rows) == 30
    assert reloaded.source_order == tuple(row["sha"] for row in document["rows"])
    assert not any("raw_response_text" in row for row in reloaded.rows)


def test_qwen_writer_roundtrip_uses_actual_run_store_raw_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(experiment, "DEFAULT_OUTPUT_ROOT", tmp_path / "inference")
    run_store = experiment.start_run("qwen-raw-roundtrip", {}, output_root=tmp_path / "inference")
    raw_paths = []
    for index in range(30):
        raw_text = f"authoritative raw attempt {index}"
        relative = run_store.store_raw(raw_text)
        raw_paths.append(run_store.raw_dir / Path(relative).name)
    document = _production_document(
        raw_paths,
        run_id=run_store.run_id,
        experiment_id=run_store.experiment_id,
        raw_evidence_root=run_store.run_dir,
    )
    specs_root = tmp_path / "specs"
    specs_root.mkdir()
    for row in document["rows"]:
        (specs_root / f"{row['sha'][:12]}.json").write_text(json.dumps(row), encoding="utf-8")
    frozen = generate.materialize_qwen_spec_handoff(
        specs_root, tmp_path / "handoff.json", document["capsule_source_path"]
    )
    assert frozen.mode == "production"
    assert all(Path(row["raw_attempt_path"]).is_file() for row in frozen.rows)


def test_materializer_recovers_writer_schema_hash_from_authoritative_call_ledger(tmp_path, monkeypatch):
    """A consumed writer row may be enriched from its immutable call ledger, never guessed."""
    monkeypatch.setattr(experiment, "DEFAULT_OUTPUT_ROOT", tmp_path / "inference")
    run_store = experiment.start_run("qwen-schema-recovery", {}, output_root=tmp_path / "inference")
    raw_paths = []
    for index in range(30):
        relative = run_store.store_raw(f"authoritative raw attempt {index}")
        raw_paths.append(run_store.raw_dir / Path(relative).name)
    document = _production_document(
        raw_paths,
        run_id=run_store.run_id,
        experiment_id=run_store.experiment_id,
        raw_evidence_root=run_store.run_dir,
    )
    expected_schema = inference.canonical_sha256(validate_response.json_schema_for("spec"))
    calls = []
    for row in document["rows"]:
        row.pop("schema_sha256")
        calls.append({
            "request_id": row["request_id"],
            "capsule_sha": row["sha"],
            "family": "spec",
            "schema_kind": "spec",
            "schema_sha256": expected_schema,
        })
    (run_store.run_dir / "calls.jsonl").write_text(
        "".join(json.dumps(call, sort_keys=True) + "\n" for call in calls),
        encoding="utf-8",
    )
    specs_root = tmp_path / "specs"
    specs_root.mkdir()
    for row in document["rows"]:
        (specs_root / f"{row['sha'][:12]}.json").write_text(json.dumps(row), encoding="utf-8")

    frozen = generate.materialize_qwen_spec_handoff(
        specs_root, tmp_path / "handoff.json", document["capsule_source_path"]
    )

    assert all(row["schema_sha256"] == expected_schema for row in frozen.rows)
    assert all("schema_sha256" not in row for row in document["rows"])


@pytest.mark.parametrize("mutation", [
    lambda row: row.update({"raw_attempt_path": str(RAW_FIXTURE_ROOT / "missing.txt")}),
    lambda row: row.update({"raw_attempt_sha256": "0" * 64}),
    lambda row: row.update({"raw_attempt_path": str(RAW_FIXTURE_ROOT.parent / "escape.txt")}),
])
def test_production_freeze_rejects_missing_wrong_hash_or_escaped_raw_reference(tmp_path, mutation):
    document = _production_document()
    mutation(document["rows"][0])
    with pytest.raises(ValueError):
        freeze_spec_source(document, tmp_path / "bad-raw.json", mode="production")


def test_production_apparatus_terminal_row_remains_visible_but_is_not_callable(tmp_path):
    document = _production_document()
    document["rows"][0]["terminal_status"] = "apparatus_stop"
    document["rows"][0]["apparatus_status"] = "apparatus"
    document["rows"][0]["eligible"] = False
    document["rows"][0]["alternate_callable"] = False
    document["rows"][0]["alternate_call_count"] = 0
    source = freeze_spec_source(document, tmp_path / "apparatus.json", mode="production")
    assert len(source.visible_rows) == 30
    assert source.rows[0]["eligible"] is False
    assert source.rows[0]["alternate_callable"] is False
    assert len(plan_pipeline(_valid_config(source)).alternate_items) == 34


def test_dispatch_stop_predicate_includes_apparatus_and_error_results():
    from miner.generate import _qwen_pipeline_should_stop

    apparatus = inference.LLMResult(text="", tool_events=0, cost_usd=0, elapsed_ms=0, num_turns=0, rc=0, ok=False, failure="apparatus", reason="transport")
    error = inference.LLMResult(text="", tool_events=0, cost_usd=0, elapsed_ms=0, num_turns=0, rc=0, ok=False, failure="error", reason="connection")
    assert _qwen_pipeline_should_stop(apparatus) is True
    assert _qwen_pipeline_should_stop(error) is True


def test_live_coordinator_apparatus_stop_persists_only_bounded_window():
    from miner.generate import _qwen_pipeline_should_stop

    calls = []

    def invoke(job):
        calls.append(job)
        return inference.LLMResult(
            text="", tool_events=0, cost_usd=0, elapsed_ms=0, num_turns=0, rc=0,
            ok=False if job == 0 else True,
            failure="apparatus" if job == 0 else None,
            reason="stop" if job == 0 else None,
        )

    results = list(
        dispatch_bounded_stop(
            range(30), invoke, max_workers=3, should_stop=_qwen_pipeline_should_stop
        )
    )
    assert any(not result.ok and result.failure == "apparatus" for result in results)
    assert len(calls) <= 3


def test_reload_durable_terminal_keys_ignores_injected_keys_and_rejects_corruption(tmp_path):
    from miner.qwen_pipeline import reload_durable_terminal_keys

    store = OutcomeStore(tmp_path / "outcomes")
    key = {"experiment_id": "qwen-reload", "capsule_sha": "a" * 40, "family": "spec", "sample_index": 1}
    record = {
        **key, "terminal": True, "terminal_status": "completed", "apparatus_status": "clean",
        "structural_status": "valid", "substantive_status": "unmeasured", "hidden_status": "not_applicable",
        "queue_ms": 1, "request_id": "request", "seed": 1,
    }
    path = store.create(record)
    assert len(reload_durable_terminal_keys(store, "qwen-reload")) == 1
    with pytest.raises(RuntimeError, match="missing"):
        reload_durable_terminal_keys(
            store,
            "qwen-reload",
            expected_keys=[LogicalOutcomeKey("qwen-reload", "b" * 40, "spec", 1)],
        )
    path.write_text('{"corrupt":true}\n', encoding="utf-8")
    with pytest.raises(RuntimeError, match="malformed persisted"):
        reload_durable_terminal_keys(store, "qwen-reload")


def test_preflight_checks_frozen_destination_before_reserving_anything(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    plan = plan_pipeline(_valid_config(source))
    output_root = tmp_path / "experiment"
    frozen_destination = output_root / "frozen-specs.json"
    frozen_destination.parent.mkdir(parents=True)
    frozen_destination.write_text("existing", encoding="utf-8")
    with pytest.raises(FileExistsError, match="collision"):
        preflight_plan(plan, output_root, additional_destinations=[frozen_destination])
    assert not (output_root / "reservations").exists()


def test_preflight_rejects_symlink_ancestor_and_unsafe_frozen_destination(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    plan = plan_pipeline(_valid_config(source))
    outside = tmp_path / "outside"
    outside.mkdir()
    symlink = tmp_path / "link"
    try:
        symlink.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(ValueError, match="symlink"):
        preflight_plan(plan, symlink / "experiment")
    with pytest.raises(ValueError, match="contained"):
        preflight_plan(plan, tmp_path / "safe", additional_destinations=[tmp_path / ".." / "escape.json"])


@pytest.mark.parametrize(
    "field",
    [
        "provider", "model_repository", "model_revision", "recipe_hash",
        "prompt_sha256", "schema_sha256", "attempt_count", "retry_count",
        "raw_attempt_path", "raw_attempt_sha256", "terminal_status",
        "capsule_source_sha256", "capsule_source_row_sha256",
    ],
)
def test_production_freeze_rejects_missing_authoritative_handoff_fields(tmp_path, field):
    document = _production_document()
    document["rows"][0].pop(field)
    with pytest.raises(ValueError):
        freeze_spec_source(document, tmp_path / f"missing-{field}.json", mode="production")


def test_production_plan_uses_dynamic_callable_alternate_count(tmp_path):
    document = _production_document()
    for row in document["rows"][:3]:
        row["code_path_count"] = 2
        row["alternate_callable"] = False
        row["alternate_call_count"] = 0
    source = freeze_spec_source(document, tmp_path / "production.json", mode="production")
    plan = plan_pipeline(_valid_config(source))
    assert len(plan.alternate_items) == 2 * len(source.callable_rows)
    assert len(plan.alternate_items) != 36
    assert len(plan.semantic_items) == 120


@pytest.mark.parametrize("mutation", [
    lambda config: config["jobs"].update({"spec": 3}),
    lambda config: config["family_treatments"].update({"semantic": "wrong-controller"}),
])
def test_plan_rejects_non_preregistered_jobs_or_family_treatment(mutation, tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "production.json", mode="production")
    config = _valid_config(source)
    mutable = {field: dict(getattr(config, field)) if isinstance(getattr(config, field), Mapping) else getattr(config, field) for field in config.__dataclass_fields__}
    mutation(mutable)
    with pytest.raises(ValueError, match="preregistered"):
        plan_pipeline(PipelineConfig(**mutable))


def test_terminal_barrier_rejects_permissive_mapping_and_requires_reload(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    plan = plan_pipeline(_valid_config(source))
    store = OutcomeStore(tmp_path / "outcomes")

    with pytest.raises(RuntimeError, match="durable"):
        run_pipeline(plan, _typed_transports(store, lambda item: {"terminal": True}), dry_run=False)


def test_run_pipeline_reloads_store_before_releasing_each_downstream_barrier(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    plan = plan_pipeline(_valid_config(source))
    store = OutcomeStore(tmp_path / "outcomes")
    deleted = False

    def transport(item):
        nonlocal deleted
        record = {
            **item.key.as_mapping(), "terminal": True, "terminal_status": "completed",
            "apparatus_status": "clean", "structural_status": "valid",
            "substantive_status": "unmeasured", "hidden_status": "not_applicable",
            "queue_ms": 1, "request_id": f"request-{item.key.family}-{item.key.sample_index}", "seed": 1,
        }
        path = store.create(record)
        if item.key.family == "alternate" and not deleted:
            spec_path = store.root / item.key.experiment_id / "outcomes" / "spec" / plan.spec_items[0].key.capsule_sha / "1.json"
            spec_path.unlink()
            deleted = True
        return DurableTerminalRecord(record, path, hashlib.sha256(path.read_bytes()).hexdigest())

    with pytest.raises(RuntimeError, match="specification stage"):
        run_pipeline(
            plan,
            _typed_transports(store, transport),
        )


def _pipeline_config_with(source, output_root):
    config = _valid_config(source)
    values = {
        field: getattr(config, field) for field in config.__dataclass_fields__
    }
    values["output_root"] = output_root
    return PipelineConfig(**values)


def _write_pipeline_terminal(store, item, *, status="completed"):
    record = {
        **item.key.as_mapping(),
        "terminal": True,
        "terminal_status": status,
        "apparatus_status": "clean" if status == "completed" else "apparatus",
        "structural_status": "valid",
        "substantive_status": "unmeasured",
        "hidden_status": "not_applicable",
        "queue_ms": 1,
        "request_id": f"observed-{item.key.family}-{item.key.sample_index}",
        "seed": item.key.sample_index,
    }
    path = store.create(record)
    return DurableTerminalRecord(
        record, path, hashlib.sha256(path.read_bytes()).hexdigest()
    )


def test_new_run_refuses_existing_root_even_when_durable_records_exist(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    output_root = tmp_path / "experiment"
    plan = plan_pipeline(_pipeline_config_with(source, output_root))
    store = OutcomeStore(tmp_path / "outcomes")
    _write_pipeline_terminal(store, plan.spec_items[0])
    output_root.mkdir()
    calls = []

    def transport(item):
        calls.append(item.key)
        raise AssertionError("new run must fail before provider scheduling")

    with pytest.raises(FileExistsError, match="collision"):
        run_pipeline(
            plan,
            _typed_transports(store, transport),
        )
    assert calls == []


def test_resume_reloads_stage_stop_and_never_bypasses_it(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    output_root = tmp_path / "experiment"
    plan = plan_pipeline(_pipeline_config_with(source, output_root))
    store = OutcomeStore(tmp_path / "outcomes")
    calls = []

    def first_transport(item):
        calls.append(item.key)
        if item.key == plan.spec_items[0].key:
            return _write_pipeline_terminal(store, item, status="apparatus_stop")
        raise AssertionError("bounded stop must prevent further scheduling")

    first = run_pipeline(
        plan,
        _typed_transports(store, first_transport),
    )
    assert first.stage_stop == "apparatus_stop"
    before_resume = len(calls)

    def resumed_transport(item):
        raise AssertionError("resume must not bypass a persisted stage stop")

    resumed = run_pipeline(
        plan,
        _typed_transports(store, resumed_transport),
        resume=True,
    )
    assert resumed.stage_stop == "apparatus_stop"
    assert len(calls) == before_resume


def test_resume_interrupted_stage_schedules_only_missing_terminal_keys(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    output_root = tmp_path / "experiment"
    plan = plan_pipeline(_pipeline_config_with(source, output_root))
    store = OutcomeStore(tmp_path / "outcomes")
    first_calls = []

    def interrupted(item):
        first_calls.append(item.key)
        if item.key in {plan.spec_items[0].key, plan.spec_items[1].key}:
            return _write_pipeline_terminal(store, item)
        raise RuntimeError("operator interruption")

    with pytest.raises(RuntimeError, match="operator interruption"):
        run_pipeline(
            plan,
            _typed_transports(store, interrupted),
        )

    resumed_calls = []

    def resumed(item):
        resumed_calls.append(item.key)
        return _write_pipeline_terminal(store, item)

    result = run_pipeline(
        plan,
        _typed_transports(store, resumed),
        resume=True,
    )
    assert result.stage_stop is None
    assert resumed_calls[:28] == [item.key for item in plan.spec_items[2:]]
    assert resumed_calls.count(plan.spec_items[0].key) == 0
    assert resumed_calls.count(plan.spec_items[1].key) == 0


def test_resume_rejects_corrupt_durable_record_before_scheduling(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    output_root = tmp_path / "experiment"
    plan = plan_pipeline(_pipeline_config_with(source, output_root))
    store = OutcomeStore(tmp_path / "outcomes")
    def interrupted(item):
        if item.key == plan.spec_items[0].key:
            return _write_pipeline_terminal(store, item)
        raise RuntimeError("operator interruption")

    with pytest.raises(RuntimeError, match="operator interruption"):
        run_pipeline(
            plan,
            _typed_transports(store, interrupted),
        )
    corrupt = next((tmp_path / "outcomes" / plan.config.experiment_id / "outcomes").glob("spec/*/*.json"))
    corrupt.write_text('{"terminal":true}\n', encoding="utf-8")
    with pytest.raises(RuntimeError, match="malformed persisted"):
        run_pipeline(
            plan,
            _typed_transports(store, lambda item: None),
            resume=True,
        )


def test_resume_rejects_missing_record_after_terminal_progress_was_durable(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    output_root = tmp_path / "experiment"
    plan = plan_pipeline(_pipeline_config_with(source, output_root))
    store = OutcomeStore(tmp_path / "outcomes")

    def interrupted(item):
        if item.key == plan.spec_items[0].key:
            return _write_pipeline_terminal(store, item)
        raise RuntimeError("operator interruption")

    with pytest.raises(RuntimeError, match="operator interruption"):
        run_pipeline(
            plan,
            _typed_transports(store, interrupted),
        )
    terminal_path = next((tmp_path / "outcomes" / plan.config.experiment_id / "outcomes").glob("spec/*/*.json"))
    terminal_path.unlink()
    with pytest.raises(RuntimeError, match="missing"):
        run_pipeline(
            plan,
            _typed_transports(store, lambda item: None),
            resume=True,
        )


def test_stage_transport_map_is_typed_and_routes_dsh_without_qwen_fallback():
    from miner.qwen_pipeline import (
        PipelineStageTransport,
        PipelineTransportMap,
        validate_stage_transport_map,
    )

    noop = lambda item: item
    transport_map = PipelineTransportMap(
        store=SimpleNamespace(root="store"),
        spec=PipelineStageTransport("spec", "direct-qwen", "qwen", 2, noop),
        alternate=PipelineStageTransport("alternate", "dsh", "dsh", 4, noop),
        semantic=PipelineStageTransport("semantic", "dsh-virtual-region", "dsh", 4, noop),
    )
    config = _valid_config()
    values = {field: getattr(config, field) for field in config.__dataclass_fields__}
    values["semantic_selection"] = "dsh-virtual-region"
    selected = PipelineConfig(**values)
    validate_stage_transport_map(transport_map, selected)
    assert transport_map.spec.provider == "qwen"
    assert transport_map.alternate.provider == "dsh"
    assert transport_map.semantic.provider == "dsh"
    bad = PipelineTransportMap(
        store=transport_map.store,
        spec=transport_map.spec,
        alternate=PipelineStageTransport("alternate", "dsh", "qwen", 4, noop),
        semantic=transport_map.semantic,
    )
    with pytest.raises(ValueError, match="alternate"):
        validate_stage_transport_map(bad, selected)


def test_runtime_dispatch_validates_exact_recipe_and_nonthinking_before_provider(tmp_path):
    from miner.qwen_pipeline import validate_runtime_dispatch

    config = _valid_config()
    unselected_values = {field: getattr(config, field) for field in config.__dataclass_fields__}
    unselected_values["semantic_selection"] = None
    config = PipelineConfig(**unselected_values)
    with pytest.raises(ValueError, match="recipe"):
        validate_runtime_dispatch(config, tmp_path / "wrong-recipe.json", semantic_selection="dsh-virtual-region")
    with pytest.raises(ValueError, match="semantic selection"):
        validate_runtime_dispatch(config, ROOT / "miner" / "recipes" / "qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json")
    values = {field: getattr(config, field) for field in config.__dataclass_fields__}
    values["semantic_selection"] = "dsh-virtual-region"
    selected = PipelineConfig(**values)
    runtime = validate_runtime_dispatch(
        selected,
        ROOT / "miner" / "recipes" / "qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json",
        semantic_selection="dsh-virtual-region",
    )
    assert runtime["thinking"] is False
    with pytest.raises(ValueError, match="model"):
        validate_runtime_dispatch(
            selected,
            ROOT / "miner" / "recipes" / "qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json",
            semantic_selection="dsh-virtual-region",
            model_revision="0" * 40,
        )


def test_pipeline_terminal_uses_observed_telemetry_and_null_when_unavailable(tmp_path):
    run_store = experiment.start_run("qwen-telemetry", {}, output_root=tmp_path / "inference")
    run = SimpleNamespace(
        experiment_id=run_store.experiment_id,
        store=run_store,
    )
    job = SimpleNamespace(
        capsule_sha="a" * 40,
        family="spec",
        sample_index=1,
    )
    result = inference.LLMResult(
        text="{}", tool_events=0, cost_usd=0.0, elapsed_ms=123.0, num_turns=1,
        rc=0, ok=True, failure=None, finish_reason="stop",
        usage=inference.TokenUsage(prompt_tokens=11, completion_tokens=7, total_tokens=18),
        timing=inference.TimingMetrics(queue_ms=3, server_ttft_ms=5, client_ttft_ms=8),
        provenance=inference.InferenceProvenance(provider="qwen", request_id="result-request"),
        attempts=({"retry_count": 0},),
    )
    ack = generate._pipeline_terminal(
        run, job, result, metadata={"request_id": "observed-request", "seed": 987}
    )
    assert ack.record["request_id"] == "observed-request"
    assert ack.record["seed"] == 987
    assert ack.request_id == "observed-request"
    assert ack.seed == 987
    assert ack.record["queue_ms"] == 3
    assert ack.record["server_ttft_ms"] == 5
    assert ack.record["client_ttft_ms"] == 8
    assert ack.record["elapsed_ms"] == 123.0
    assert ack.record["prompt_tokens"] == 11
    assert ack.record["completion_tokens"] == 7
    assert ack.record["total_tokens"] == 18
    assert ack.record["finish_reason"] == "stop"
    assert ack.record["retry_count"] == 0

    unavailable = inference.LLMResult(
        text="", tool_events=0, cost_usd=0.0, elapsed_ms=0.0, num_turns=0,
        rc=0, ok=True, failure=None,
    )
    null_ack = generate._pipeline_terminal(
        run, SimpleNamespace(capsule_sha="a" * 40, family="spec", sample_index=2), unavailable
    )
    assert null_ack.record["request_id"] is None
    assert null_ack.record["seed"] is None


def test_dispatch_bounded_stop_does_not_replenish_after_first_apparatus_stop():
    calls = []

    def invoke(job):
        calls.append(job)
        return "apparatus_stop" if job == 0 else "completed"

    outcomes = list(
        dispatch_bounded_stop(
            range(30), invoke, max_workers=4, should_stop=lambda result: result == "apparatus_stop"
        )
    )
    assert "apparatus_stop" in outcomes
    assert set(calls).issubset({0, 1, 2, 3})
    assert len(calls) <= 4


def test_collision_preflight_rejects_existing_root_before_transport(tmp_path):
    source = freeze_spec_source(_production_document(), tmp_path / "frozen.json", mode="production")
    config = _valid_config(source)
    plan = plan_pipeline(config)
    root = tmp_path / "output"
    root.mkdir()
    with pytest.raises(FileExistsError, match="collision"):
        preflight_plan(plan, root)


def test_audit_and_report_are_explicitly_unavailable_until_task6(capsys):
    assert main(["audit"]) != 0
    assert "unavailable" in capsys.readouterr().err.lower()
    assert main(["report"]) != 0
    assert "unavailable" in capsys.readouterr().err.lower()
