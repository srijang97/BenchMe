"""Task 4 tests for the pure Qwen stage coordinator and frozen handoff."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path

import pytest

from miner import inference, prompts, validate_response
from miner.qwen_pipeline import (
    FrozenSpecSource,
    PipelineConfig,
    freeze_spec_source,
    load_frozen_spec_source,
    main,
    plan_pipeline,
    run_pipeline,
)


ROOT = Path(__file__).resolve().parents[2]
HISTORICAL = ROOT / "docs" / "miner" / "2026-08-19-qwen-paired-alternate-specs.json"
CAPSULE_SOURCE_SHA = "2cae61af922b0c56aa17aac65d520e06c78f2c9f125b8e59d6389cf23989549e"
RECIPE_SHA = "75d7faf34d814551a5005ed89ee742e82d9650f453901b26af5049ab4786d94c"
MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"


def _historical_document() -> dict:
    return json.loads(HISTORICAL.read_text(encoding="utf-8"))


def _valid_config(source: FrozenSpecSource | None = None) -> PipelineConfig:
    document = _historical_document()
    return PipelineConfig(
        experiment_id="qwen-task4-test",
        capsule_source=document,
        frozen_spec_source=source,
        family_treatments={
            "spec": "direct-qwen",
            "alternate": "dsh",
            "semantic": "dsh-virtual-region",
        },
        counts={"spec": 30, "semantic_per_capsule": 4, "alternate_per_callable": 2},
        jobs={"spec": 2, "alternate": 4, "semantic": 4},
        prompts={"spec": "a" * 64, "alternate": "b" * 64, "semantic": "c" * 64},
        schemas={
            "spec": inference.canonical_sha256(validate_response.json_schema_for("spec")),
            "alternate": inference.canonical_sha256(
                validate_response.json_schema_for("alternate")
            ),
            "semantic": inference.canonical_sha256(
                validate_response.json_schema_for("semantic")
            ),
        },
        controllers={"qwen": "d" * 64, "dsh": "e" * 64},
        validator="f" * 64,
        runtime_hashes={"recipe": RECIPE_SHA, "model_revision": MODEL_REVISION},
    )


def test_plan_has_exact_source_order_stage_order_and_logical_keys(tmp_path):
    source = freeze_spec_source(_historical_document(), tmp_path / "frozen.json")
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
    source = freeze_spec_source(_historical_document(), tmp_path / "frozen.json")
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
    source = freeze_spec_source(_historical_document(), tmp_path / "frozen.json")
    plan = plan_pipeline(_valid_config(source))
    calls: list[str] = []

    def transport(item):
        calls.append(item.key.family)
        return {"terminal": True, "key": item.key.as_mapping()}

    result = run_pipeline(
        plan,
        {"spec": transport, "alternate": transport, "semantic": transport},
    )

    assert result.completed_stage_names == ("spec", "alternate", "semantic")
    assert calls[:30] == ["spec"] * 30
    assert calls[30:66] == ["alternate"] * 36
    assert calls[66:] == ["semantic"] * 120


def test_run_pipeline_refuses_downstream_when_frozen_source_is_absent():
    plan = plan_pipeline(_valid_config(None))
    called: list[str] = []

    def transport(item):
        called.append(item.key.family)
        return {"terminal": True}

    with pytest.raises(RuntimeError, match="frozen specification"):
        run_pipeline(plan, {"spec": transport, "alternate": transport, "semantic": transport})
    assert called == ["spec"] * 30


def test_freeze_spec_source_preserves_ineligible_rows_but_excludes_them_from_alternates(tmp_path):
    document = _historical_document()
    source = freeze_spec_source(document, tmp_path / "frozen.json")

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
    document = _historical_document()
    mutation(document)

    with pytest.raises(ValueError):
        freeze_spec_source(document, tmp_path / "frozen.json")


def test_freeze_spec_source_refuses_overwrite_and_keeps_existing_bytes(tmp_path):
    destination = tmp_path / "frozen.json"
    destination.write_bytes(b"existing immutable bytes\n")

    with pytest.raises(FileExistsError):
        freeze_spec_source(_historical_document(), destination)

    assert destination.read_bytes() == b"existing immutable bytes\n"


def test_frozen_handoff_round_trips_with_its_file_hash(tmp_path):
    destination = tmp_path / "frozen.json"
    written = freeze_spec_source(_historical_document(), destination)
    loaded = load_frozen_spec_source(destination)

    assert loaded.file_sha256 == hashlib.sha256(destination.read_bytes()).hexdigest()
    assert loaded.source_sha256 == written.source_sha256 == CAPSULE_SOURCE_SHA
    assert loaded.callable_capsule_shas == written.callable_capsule_shas
    assert loaded.denominators == written.denominators


def test_plan_cli_is_read_only_and_reports_all_logical_keys(capsys):
    assert main(["plan", "--dry-run"]) == 0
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
        freeze_spec_source(document, tmp_path / "frozen.json")
