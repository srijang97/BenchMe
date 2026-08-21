import hashlib
import inspect
import json
from dataclasses import replace
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import experiment
import inference
import qwen_probe
import regions
import validate_response
try:
    import qwen_thinking_probe
except ModuleNotFoundError:
    class _MissingTask7Module:
        PANEL_SCHEMA_VERSION = -1

        @staticmethod
        def select_diagnostic_panel(_payloads):
            return ()

        @staticmethod
        def select_paired_panel(_payloads):
            return ()

    qwen_thinking_probe = _MissingTask7Module()


ROOT = Path(__file__).resolve().parents[1]
RECIPE_DIR = ROOT / "recipes"
RECIPE_FILES = {
    "thinking-xhigh-baseline-v2": "qwen3.8-27b-bf16-thinking-xhigh-v2.json",
    "thinking-xhigh-selfcheck-v2": "qwen3.8-27b-bf16-thinking-xhigh-selfcheck-v2.json",
    "thinking-medium-baseline-v2": "qwen3.8-27b-bf16-thinking-medium-v2.json",
    "thinking-medium-selfcheck-v2": "qwen3.8-27b-bf16-thinking-medium-selfcheck-v2.json",
    "nonthinking-v2": "qwen3.8-27b-bf16-nonthinking-v2.json",
}
THINKING_PROFILES = tuple(RECIPE_FILES)[:4]


def _recipes():
    return {profile: inference.load_recipe(RECIPE_DIR / name) for profile, name in RECIPE_FILES.items()}


def _payloads():
    rows = []
    for family in qwen_probe.FAMILIES:
        for index, prompt in enumerate(("short", "lower median prompt", "longest " + "x" * 32), 1):
            rows.append(
                qwen_probe.PromptPayload(
                    family=family,
                    capsule_sha=f"{len(rows) + 1:040x}",
                    prompt=f"{family}:{prompt}",
                    source="pilot",
                    sample_index=index,
                    provenance={"fixture": True, "index": index},
                )
            )
    return tuple(rows)


def _body(family, *, suffix="ok"):
    if family == "spec":
        return {"spec": f"substantive behavior {suffix}", "unclear": False}
    if family == "semantic":
        return {
            "region": "value = 2",
            "why_wrong": f"wrong {suffix}",
            "distinguishing_input": "input",
            "confidence": "high",
        }
    return {"full_file": "value = 2\n", "approach": f"independent {suffix}", "confidence": "high"}


def _result(family, *, http_status=200, finish_reason="stop", content=True, channel=None, suffix="ok"):
    text = json.dumps(_body(family, suffix=suffix), ensure_ascii=False) if content else ""
    return {
        "text": text,
        "raw_response_text": text,
        "http_status": http_status,
        "finish_reason": finish_reason,
        "channel_classification": channel or ("content_only" if content else "reasoning_only"),
        "reasoning_text": "private reasoning",
        "outcome": "completed" if http_status == 200 and finish_reason == "stop" and content else "invalid",
        "failure": None if http_status == 200 else "error",
        "validation_ok": True,
        "prompt_tokens": 11,
        "completion_tokens": 7,
        "total_tokens": 18,
        "reasoning_tokens": None,
        "content_tokens": None,
        "unassigned_tokens": None,
        "token_accounting_status": None,
        "client_ttft_ms": 2.0,
        "server_ttft_ms": 1.0,
        "decode_ms": 4.0,
        "elapsed_ms": 8.0,
        "retry_count": 0,
    }


class FakeProvider:
    def __init__(self, *, fail=None, check_persistence=None):
        self.calls = []
        self.fail = fail
        self.check_persistence = check_persistence

    def __call__(self, call):
        if self.check_persistence is not None:
            self.check_persistence(self, call)
        self.calls.append(call)
        if self.fail is not None and self.fail(call):
            return _result(call.family, **self.fail(call))
        return _result(call.family)


def _callback_attempt(*, family, text, attempt=1, elapsed_ms=8.0, retry_count=None, suffix=""):
    return {
        "attempt": attempt,
        "retry_count": attempt - 1 if retry_count is None else retry_count,
        "timestamp": f"2026-08-21T00:00:0{attempt}+00:00",
        "http_status": 200,
        "finish_reason": "stop",
        "channel_classification": "content_only",
        "final_content_empty": False,
        "validation_ok": True,
        "validation_reason": None,
        "outcome": "completed",
        "failure": None,
        "inference_reason": None,
        "http_request_id": f"http-{attempt}-{suffix}",
        "server_request_id": f"server-{attempt}-{suffix}",
        "raw_response_text": text,
        "queue_ms": 4.5 + attempt,
        "server_ttft_ms": 8.25 + attempt,
        "client_ttft_ms": 2.25 + attempt,
        "decode_ms": 19.75 + attempt,
        "mean_itl_ms": 2.5 + attempt,
        "tokens_per_second": 42.0 + attempt,
        "elapsed_ms": elapsed_ms,
        "prompt_tokens": 11,
        "reasoning_tokens": None,
        "completion_tokens": 7 + attempt,
        "total_tokens": 18 + attempt,
        "content_tokens": None,
        "unassigned_tokens": None,
        "token_accounting_status": "unavailable",
        "qwen_callback_field": f"preserved-{family}-{attempt}",
    }


class FullCallbackProvider:
    def __init__(self, *, contaminated=False, multi_attempt=False):
        self.calls = []
        self.contaminated = contaminated
        self.multi_attempt = multi_attempt

    def complete(self, prompt, schema, seed, *, attempt_callback, **kwargs):
        family = {"spec": "spec", "mutant": "semantic", "alternate": "alternate"}[kwargs["family"]]
        text = json.dumps(_body(family), ensure_ascii=False)
        if self.contaminated:
            text = f"reasoning before {text} after prose"
        self.calls.append(kwargs["request_id"])
        attempts = []
        if self.multi_attempt:
            first = _callback_attempt(
                family=family,
                text="retry response",
                attempt=1,
                elapsed_ms=10.0,
                suffix="multi",
            )
            first.update(
                {
                    "http_status": 503,
                    "finish_reason": None,
                    "channel_classification": "empty",
                    "final_content_empty": True,
                    "validation_ok": False,
                    "validation_reason": "http_503",
                    "outcome": "error",
                    "failure": "error",
                    "inference_reason": "http_503",
                    "retry_count": 0,
                }
            )
            attempts.append(first)
            attempt_callback(first)
        final = _callback_attempt(
            family=family,
            text=text,
            attempt=len(attempts) + 1,
            elapsed_ms=20.0 if attempts else 8.0,
            suffix="multi" if attempts else "full",
        )
        if self.contaminated:
            final["validation_ok"] = False
            final["validation_reason"] = "unparseable:extra prose"
            final["outcome"] = "invalid"
            final["failure"] = "invalid"
        attempts.append(final)
        attempt_callback(final)
        result = _result(family)
        result.update(
            {
                "text": text,
                "raw_response_text": text,
                "attempts": tuple(attempts),
                "http_status": final["http_status"],
                "finish_reason": final["finish_reason"],
                "channel_classification": final["channel_classification"],
                "validation_ok": final["validation_ok"],
                "failure": final["failure"],
                "elapsed_ms": final["elapsed_ms"],
            }
        )
        return result


def _callback_diagnostic(tmp_path, prefix="callback-diagnostic"):
    recipes = _recipes()
    providers = {profile: FullCallbackProvider() for profile in THINKING_PROFILES}
    result = _run_diagnostic_compat(
        _payloads(),
        recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
        providers=providers,
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix=prefix,
        output_root=tmp_path / "output",
        recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
    )
    return recipes, result


def _committed_source_paths():
    return qwen_thinking_probe._approved_quality_source_paths()


def _committed_recipe_paths():
    return {
        profile: RECIPE_DIR / RECIPE_FILES[profile]
        for profile in THINKING_PROFILES
    }


def _new_api_diagnostic(tmp_path, prefix="new-api-diagnostic", providers=None):
    providers = providers or {
        profile: FullCallbackProvider() for profile in THINKING_PROFILES
    }
    return qwen_thinking_probe.run_diagnostic(
        source_paths=_committed_source_paths(),
        recipe_paths=_committed_recipe_paths(),
        providers=providers,
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix=prefix,
        output_root=tmp_path / "output",
    )


def _run_diagnostic_compat(*args, **kwargs):
    """Migrate pre-SALVAGE_FINAL fixtures without weakening the public API."""

    if args:
        args = args[1:]
    kwargs.pop("payloads", None)
    kwargs.pop("recipes", None)
    kwargs.pop("quality_contexts", None)
    kwargs.pop("quality_inputs", None)
    kwargs.pop("quality_source_paths", None)
    kwargs.pop("tokenizer", None)
    kwargs.setdefault("source_paths", _committed_source_paths())
    kwargs.setdefault("recipe_paths", _committed_recipe_paths())
    if "tokenizer_counts" not in kwargs:
        kwargs["tokenizer_counts"] = {
            profile: (lambda prompt: 1) for profile in THINKING_PROFILES
        }
    return qwen_thinking_probe.run_diagnostic(*args, **kwargs)


def _run_paired_compat(*args, **kwargs):
    """Migrate pre-SALVAGE_FINAL paired fixtures to the source-owned API."""

    if args:
        args = args[1:]
    recipes = kwargs.pop("recipes", _recipes())
    thinking_recipe = kwargs.pop("thinking_recipe", recipes[THINKING_PROFILES[0]])
    nonthinking_recipe = kwargs.pop("nonthinking_recipe", recipes["nonthinking-v2"])
    kwargs.pop("quality_contexts", None)
    kwargs.pop("quality_inputs", None)
    kwargs.setdefault("source_paths", _committed_source_paths())
    kwargs.setdefault(
        "recipe_paths",
        {
            "thinking": RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]],
            "nonthinking": RECIPE_DIR / RECIPE_FILES["nonthinking-v2"],
        },
    )
    if thinking_recipe != inference.load_recipe(kwargs["recipe_paths"]["thinking"]):
        kwargs["recipe_paths"] = dict(kwargs["recipe_paths"], thinking=Path("tampered-thinking-recipe.json"))
    if nonthinking_recipe != inference.load_recipe(kwargs["recipe_paths"]["nonthinking"]):
        kwargs["recipe_paths"] = dict(kwargs["recipe_paths"], nonthinking=Path("tampered-nonthinking-recipe.json"))
    if "tokenizer_counts" not in kwargs:
        kwargs["tokenizer_counts"] = {"thinking": lambda prompt: 1, "nonthinking": lambda prompt: 1}
    return qwen_thinking_probe.run_paired_smoke(*args, **kwargs)


def test_public_diagnostic_and_paired_apis_have_no_caller_derived_payload_or_context_inputs():
    diagnostic_parameters = inspect.signature(qwen_thinking_probe.run_diagnostic).parameters
    paired_parameters = inspect.signature(qwen_thinking_probe.run_paired_smoke).parameters
    forbidden = {"payloads", "panel", "quality_contexts", "quality_inputs"}
    assert not forbidden.intersection(diagnostic_parameters)
    assert not forbidden.intersection(paired_parameters)


def test_source_less_diagnostic_fails_before_factory_construction(tmp_path):
    constructed = []

    def factory():
        constructed.append(True)
        return FullCallbackProvider()

    with pytest.raises((TypeError, qwen_thinking_probe.ImmutableSelectionError, ValueError)):
        qwen_thinking_probe.run_diagnostic(
            source_paths={},
            recipe_paths=_committed_recipe_paths(),
            provider_factories={profile: factory for profile in THINKING_PROFILES},
            tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
            experiment_prefix="source-less-diagnostic",
            output_root=tmp_path / "output",
        )
    assert constructed == []


def test_canonical_source_diagnostic_derives_panel_and_holds_twelve_calls(tmp_path):
    result = _new_api_diagnostic(tmp_path)
    assert result["call_count"] == 12
    assert len(result["calls"]) == 12
    assert result["source_manifest"]
    assert result["panel_path"]


def test_fake_caller_panel_cannot_complete_diagnostic_or_paired(tmp_path):
    with pytest.raises(TypeError):
        qwen_thinking_probe.run_diagnostic(
            _payloads(),
            source_paths=_committed_source_paths(),
            recipe_paths=_committed_recipe_paths(),
            providers={profile: FullCallbackProvider() for profile in THINKING_PROFILES},
            tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
            experiment_prefix="fake-panel-diagnostic",
            output_root=tmp_path / "output",
        )


@pytest.mark.parametrize("artifact", ["comparison_json", "comparison_markdown"])
def test_terminal_manifest_rejects_post_status_artifact_mutation(tmp_path, artifact):
    result = _new_api_diagnostic(tmp_path, prefix=f"manifest-{artifact}")
    target = Path(result[artifact])
    original = target.read_bytes()
    target.write_bytes(original + b" ")
    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="manifest|digest|status"):
        qwen_thinking_probe._validate_diagnostic_artifact(target)


def test_terminal_manifest_rejects_extra_tree_entry(tmp_path):
    result = _new_api_diagnostic(tmp_path, prefix="manifest-extra")
    root = Path(result["experiment_root"])
    (root / "unexpected.txt").write_text("extra", encoding="utf-8")
    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="extra|allowlist"):
        qwen_thinking_probe._validate_diagnostic_artifact(Path(result["comparison_json"]))


def test_terminal_manifest_rejects_missing_published_artifact(tmp_path):
    result = _new_api_diagnostic(tmp_path, prefix="manifest-missing")
    target = Path(result["comparison_markdown"])
    target.unlink()
    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="missing|manifest"):
        qwen_thinking_probe._validate_diagnostic_artifact(Path(result["comparison_json"]))


def test_reparse_audit_accepts_normal_transaction_component(tmp_path):
    root = tmp_path / "transaction"
    root.mkdir()
    child = root / "child"
    child.mkdir()
    leaf = child / "artifact.json"
    leaf.write_text("{}", encoding="utf-8")
    assert qwen_thinking_probe._audit_transaction_path(root, leaf, kind="file", label="artifact") == leaf


def test_reparse_audit_rejects_mocked_windows_reparse_component(tmp_path, monkeypatch):
    root = tmp_path / "transaction"
    root.mkdir()
    child = root / "junction"
    child.mkdir()
    leaf = child / "artifact.json"
    leaf.write_text("{}", encoding="utf-8")
    original_lstat = qwen_thinking_probe.os.lstat

    class ReparseStat:
        st_mode = original_lstat(leaf).st_mode
        st_file_attributes = 0x0400

    def fake_lstat(path):
        if Path(path) == child:
            return ReparseStat()
        return original_lstat(path)

    monkeypatch.setattr(qwen_thinking_probe.os, "lstat", fake_lstat)
    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="junction|reparse"):
        qwen_thinking_probe._audit_transaction_path(root, leaf, kind="file", label="artifact")


def test_exact_tree_is_phase_aware_about_terminal_status(tmp_path):
    root = tmp_path / "selection"
    root.mkdir()
    (root / "selection.json").write_text("{}", encoding="utf-8")

    pre_terminal = qwen_thinking_probe._stage_artifact_files(
        root, "selection", include_status=False
    )
    assert pre_terminal == (root / "selection.json",)
    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="status|missing"):
        qwen_thinking_probe._stage_artifact_files(root, "selection", include_status=True)

    diagnostic = tmp_path / "diagnostic.json"
    diagnostic.write_text("{}", encoding="utf-8")
    status = {
        "schema_version": 2,
        "status": "completed",
        "probe": "selection",
        "experiment_id": "selection",
        "call_count": 0,
        "artifacts": [
            {
                "path": (root / "selection.json").as_posix(),
                "sha256": hashlib.sha256((root / "selection.json").read_bytes()).hexdigest(),
            }
        ],
        "diagnostic_path": diagnostic.as_posix(),
        "diagnostic_sha256": hashlib.sha256(diagnostic.read_bytes()).hexdigest(),
    }
    (root / "status.json").write_bytes(qwen_thinking_probe._canonical_bytes(status))
    post_terminal = qwen_thinking_probe._stage_artifact_files(
        root, "selection", include_status=True
    )
    assert post_terminal == (root / "selection.json",)
    qwen_thinking_probe._validate_terminal_manifest(
        root,
        "selection",
        status,
        expected_experiment_id="selection",
        expected_call_count=0,
    )
    (root / "extra.json").write_text("{}", encoding="utf-8")
    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="allowlist|extra"):
        qwen_thinking_probe._stage_artifact_files(root, "selection", include_status=True)


def _selection_path(result):
    return Path(result["experiment_root"]) / "selection.json"


def test_diagnostic_panel_is_three_lower_medians_in_family_order_and_is_hashable(tmp_path):
    panel = qwen_thinking_probe.select_diagnostic_panel(_payloads())

    assert [(item.family, item.slot, item.repetition) for item in panel] == [
        ("spec", "lower_median", 1),
        ("semantic", "lower_median", 1),
        ("alternate", "lower_median", 1),
    ]
    path = tmp_path / "panel.json"
    qwen_thinking_probe.persist_probe_panel(path, panel)
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["schema_version"] == qwen_thinking_probe.PANEL_SCHEMA_VERSION
    assert document["panel_sha256"] == hashlib.sha256(
        json.dumps(document["panel"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    assert all(
        {"prompt_sha256", "capsule_sha", "sample_index", "family", "slot", "utf8_byte_length", "source", "provenance"}
        <= set(row)
        for row in document["panel"]
    )


def test_paired_panel_is_exact_family_slot_order_and_collapses_duplicate_prompt_ties():
    payloads = list(_payloads())
    duplicate = qwen_probe.PromptPayload(
        family="spec",
        capsule_sha="0" * 40,
        prompt=payloads[0].prompt,
        source="pilot",
        sample_index=0,
        provenance={"canonical": True},
    )
    panel = qwen_thinking_probe.select_paired_panel(payloads + [duplicate])

    assert len(panel) == 9
    assert [(item.family, item.slot) for item in panel] == [
        (family, slot) for family in qwen_probe.FAMILIES for slot in qwen_probe.SLOTS
    ]
    assert len({item.prompt_sha256 for item in panel}) == 9
    assert panel[0].capsule_sha == "0" * 40


def test_tripwire_uses_longest_spec_and_stops_after_one_structural_failure(tmp_path):
    provider = FakeProvider(fail=lambda call: {"finish_reason": "length"})
    result = qwen_thinking_probe.run_tripwire(
        _payloads(),
        recipe=_recipes()[THINKING_PROFILES[0]],
        provider=provider,
        tokenizer=lambda prompt: 1,
        experiment_id="qwen38-thinking-serving-tripwire-test",
        output_root=tmp_path / "inference",
    )

    assert len(provider.calls) == 1
    assert provider.calls[0].family == "spec"
    assert provider.calls[0].slot == "longest"
    assert result["eligible"] is False
    assert "finish_reason_not_stop" in result["failure_reasons"]
    assert Path(result["panel_path"]).exists()
    assert len(Path(result["calls_path"]).read_text(encoding="utf-8").splitlines()) == 1


def test_structural_gate_reads_http_and_finish_from_persisted_attempt_when_result_is_summary_only(tmp_path):
    class AttemptOnlyProvider:
        def __init__(self):
            self.calls = []

        def __call__(self, call):
            self.calls.append(call)
            result = _result(call.family)
            result.pop("http_status")
            result.pop("finish_reason")
            result["attempts"] = ({"http_status": 200, "finish_reason": "stop"},)
            return result

    result = qwen_thinking_probe.run_tripwire(
        _payloads(),
        recipe=_recipes()[THINKING_PROFILES[0]],
        provider=AttemptOnlyProvider(),
        tokenizer=lambda prompt: 1,
        experiment_id="summary-only",
        output_root=tmp_path / "inference",
    )

    assert result["eligible"] is True
    assert result["call"]["http_status"] == 200
    assert result["call"]["finish_reason"] == "stop"


def test_llm_result_preserves_nullable_token_split_and_authoritative_usage_telemetry(tmp_path):
    class LLMResultProvider:
        def __call__(self, call):
            text = json.dumps(_body(call.family))
            return inference.LLMResult(
                text=text,
                tool_events=0,
                cost_usd=0.0,
                elapsed_ms=8.0,
                num_turns=1,
                rc=0,
                ok=True,
                failure=None,
                finish_reason="stop",
                reasoning_text="private reasoning",
                usage=inference.TokenUsage(
                    prompt_tokens=11,
                    reasoning_tokens=None,
                    completion_tokens=7,
                    total_tokens=18,
                    content_tokens=None,
                    unassigned_tokens=None,
                    accounting_status="unavailable",
                ),
                timing=inference.TimingMetrics(client_ttft_ms=2.0, server_ttft_ms=1.0, decode_ms=4.0),
                attempts=(
                    {
                        "http_status": 200,
                        "finish_reason": "stop",
                        "channel_classification": "reasoning_and_content",
                        "reasoning_chars": 17,
                        "reasoning_bytes": 17,
                        "content_chars": len(text),
                        "content_bytes": len(text.encode("utf-8")),
                    },
                ),
            )

    result = qwen_thinking_probe.run_tripwire(
        _payloads(),
        recipe=_recipes()[THINKING_PROFILES[0]],
        provider=LLMResultProvider(),
        tokenizer=lambda prompt: 1,
        experiment_id="llm-result",
        output_root=tmp_path / "inference",
    )

    assert result["eligible"] is True
    assert result["call"]["completion_tokens"] == 7
    assert result["call"]["reasoning_tokens"] is None
    assert result["call"]["content_tokens"] is None
    assert result["call"]["token_accounting_status"] == "unavailable"
    assert result["call"]["client_ttft_ms"] == 2.0


def test_diagnostic_is_twelve_serial_calls_in_profile_then_family_order_and_persists_immediately(tmp_path):
    recipes = _recipes()
    providers = {}

    def check_persistence(provider, call):
        if call.index:
            rows = call.calls_path.read_text(encoding="utf-8").splitlines()
            assert len(rows) == call.index

    for profile in THINKING_PROFILES:
        providers[profile] = FakeProvider(check_persistence=check_persistence)

    result = _run_diagnostic_compat(
        _payloads(),
        recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
        providers=providers,
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix="diag",
        output_root=tmp_path / "inference",
        recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
    )

    assert result["call_count"] == 12
    assert [(row["profile_id"], row["family"]) for row in result["calls"]] == [
        (profile, family) for profile in THINKING_PROFILES for family in qwen_probe.FAMILIES
    ]
    assert all(len(provider.calls) == 3 for provider in providers.values())
    assert all(row["requested_jobs"] == 1 for row in result["calls"])
    assert all("thinking_token_budget" not in row["wire"] for row in result["calls"])
    assert all(Path(row["raw_path"]).name.endswith(".txt") for row in result["calls"])
    assert not (tmp_path / "inference" / "patches").exists()
    assert not (tmp_path / "inference" / "specs").exists()
    assert not list((tmp_path / "inference").rglob("manifest.jsonl"))
    assert not any(path.name in {"patches", "specs", "probes"} for path in (tmp_path / "inference").rglob("*"))
    assert not any(path.name.endswith(("-spec.json", "-patch.json", "manifest.json", "manifest.jsonl")) for path in (tmp_path / "inference").rglob("*"))


def test_diagnostic_eliminates_only_failed_candidate_and_still_runs_all_twelve_calls(tmp_path):
    recipes = _recipes()

    def fail_first(call):
        if not call.index:
            return {"http_status": 503}
        return None

    providers = {
        profile: FakeProvider(fail=fail_first if profile == THINKING_PROFILES[0] else None)
        for profile in THINKING_PROFILES
    }
    result = _run_diagnostic_compat(
        _payloads(),
        recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
        providers=providers,
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix="diag-fail",
        output_root=tmp_path / "inference",
        recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
    )

    assert result["call_count"] == 12
    assert result["candidates"][THINKING_PROFILES[0]]["eligible"] is False
    assert result["candidates"][THINKING_PROFILES[0]]["calls"] == 3
    assert all(result["candidates"][profile]["eligible"] for profile in THINKING_PROFILES[1:])
    assert len(result["eligible_profiles"]) == 3


def test_freeze_selection_requires_eligible_profile_and_refuses_overwrite(tmp_path):
    recipes = _recipes()
    result = _run_diagnostic_compat(
        _payloads(),
        recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
        providers={profile: FakeProvider() for profile in THINKING_PROFILES},
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix="d",
        output_root=tmp_path / "inference",
        recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
    )
    diagnostic_path = Path(result["comparison_json"])
    selection_root = tmp_path / "selection-output"
    selected = selection_root / "selection-d" / "selection.json"

    path = qwen_thinking_probe.freeze_selection(
        diagnostic_path,
        THINKING_PROFILES[0],
        selection_experiment_id="selection-d",
        selection_output_root=selection_root,
        clock=lambda: "2026-08-21T00:00:00+00:00",
    )
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["diagnostic_sha256"] == hashlib.sha256(diagnostic_path.read_bytes()).hexdigest()
    assert document["recipe_sha256"] == recipes[THINKING_PROFILES[0]].recipe_hash
    assert document["rationale"]
    with pytest.raises(qwen_thinking_probe.ImmutableReservationError, match="transaction root already exists"):
        qwen_thinking_probe.freeze_selection(
            diagnostic_path,
            THINKING_PROFILES[0],
            selection_experiment_id="selection-d",
            selection_output_root=selection_root,
        )


@pytest.mark.parametrize("tamper", ["eligible", "panel_sha256", "profile_order", "recipe_hash"])
def test_freeze_selection_recomputes_diagnostic_evidence_and_rejects_tamper(tmp_path, tamper):
    recipes = _recipes()
    result = _run_diagnostic_compat(
        _payloads(),
        recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
        providers={profile: FakeProvider() for profile in THINKING_PROFILES},
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix=f"tamper-{tamper}",
        output_root=tmp_path / "probe",
        recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
    )
    diagnostic_path = Path(result["comparison_json"])
    document = json.loads(diagnostic_path.read_text(encoding="utf-8"))
    if tamper == "eligible":
        document["candidates"][THINKING_PROFILES[0]]["eligible"] = False
    elif tamper == "panel_sha256":
        document["panel_sha256"] = "0" * 64
    elif tamper == "profile_order":
        document["profile_order"].append("extra-profile")
    else:
        document["candidates"][THINKING_PROFILES[0]]["recipe_hash"] = "0" * 64
    diagnostic_path.write_text(json.dumps(document, sort_keys=True), encoding="utf-8")

    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError):
        qwen_thinking_probe.freeze_selection(
            diagnostic_path,
            THINKING_PROFILES[0],
            selection_experiment_id=f"tamper-{tamper}-selection",
            selection_output_root=tmp_path / "selection-output",
        )


def test_qwen_retry_attempts_are_persisted_by_task7_store_before_summary(tmp_path):
    recipes = _recipes()
    observed = []

    class RetrySummaryProvider:
        def complete(self, prompt, schema, seed, *, attempt_callback, **kwargs):
            first = {
                "attempt": 1,
                "retry_count": 0,
                "timestamp": "2026-08-21T00:00:00+00:00",
                "http_status": 503,
                "finish_reason": None,
                "channel_classification": "empty",
                "outcome": "error",
                "failure": "error",
                "inference_reason": "http_503",
                "raw_response_text": "retry-one",
                "elapsed_ms": 3.0,
            }
            second = {
                "attempt": 2,
                "retry_count": 1,
                "timestamp": "2026-08-21T00:00:01+00:00",
                "http_status": 200,
                "finish_reason": "stop",
                "channel_classification": "content_only",
                "outcome": "completed",
                "failure": None,
                "inference_reason": None,
                "raw_response_text": json.dumps(_body("spec")),
                "elapsed_ms": 4.0,
            }
            attempt_callback(first)
            observed.append("after-first")
            attempt_callback(second)
            return inference.LLMResult(
                text=second["raw_response_text"],
                tool_events=0,
                cost_usd=0.0,
                elapsed_ms=4.0,
                num_turns=1,
                rc=0,
                ok=True,
                failure=None,
                reason=None,
                finish_reason="stop",
                attempts=(first, second),
            )

    result = qwen_thinking_probe.run_tripwire(
        _payloads(),
        recipe=recipes[THINKING_PROFILES[0]],
        provider=RetrySummaryProvider(),
        tokenizer=lambda prompt: 1,
        experiment_id="retry-provenance",
        output_root=tmp_path / "probe",
    )
    rows = [json.loads(line) for line in Path(result["calls_path"]).read_text(encoding="utf-8").splitlines()]
    assert observed == ["after-first"]
    assert [row["retry_count"] for row in rows] == [0, 1]
    assert [row["http_status"] for row in rows] == [503, 200]
    assert result["call"]["attempt_count"] == 2
    assert result["call"]["retry_count"] == 1


def test_tripwire_cli_serializes_paths_and_makes_one_fake_call_without_endpoint(tmp_path, monkeypatch, capsys):
    provider = FakeProvider()
    constructed = []
    monkeypatch.setattr(qwen_probe, "_pilot_payloads", lambda capsules, alternate: _payloads())
    monkeypatch.setattr(qwen_probe, "_load_recipe_tokenizer", lambda *args, **kwargs: lambda prompt: 1)

    def fake_runtime(recipe_path):
        constructed.append(recipe_path)
        return provider

    monkeypatch.setattr(qwen_probe, "_runtime_provider", fake_runtime)
    recipe_path = RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]]
    rc = qwen_probe.main(
        [
            "tripwire",
            "--recipe", str(recipe_path),
            "--experiment-id", "cli-tripwire",
            "--capsules", str(tmp_path / "capsules.json"),
            "--alternate-specs", str(tmp_path / "alternate.json"),
            "--tokenizer-counts", str(tmp_path / "counts.json"),
            "--output-root", str(tmp_path / "probe"),
        ]
    )
    output = capsys.readouterr().out
    document = json.loads(output)
    assert rc == 0
    assert document["call_count"] == 1
    assert len(provider.calls) == 1
    assert len(constructed) == 1
    assert isinstance(document["comparison_json"], str)


def test_diagnostic_cli_uses_authoritative_sources_without_derived_payload_inputs(tmp_path, monkeypatch, capsys):
    captured = {}
    source_paths = {
        "capsules": tmp_path / "capsules.json",
        "validated": tmp_path / "validated.jsonl",
        "alternate": tmp_path / "alternate.json",
    }

    monkeypatch.setattr(
        qwen_thinking_probe,
        "_derive_committed_payloads",
        lambda paths: tuple(_payloads()),
    )
    monkeypatch.setattr(
        qwen_probe,
        "load_recipe_set_tokenizer_counts",
        lambda *args, **kwargs: {
            profile: (lambda prompt: 1)
            for profile in (*THINKING_PROFILES, "nonthinking-v2")
        },
    )
    def reject_redundant_cli_context_gate(*_args, **_kwargs):
        raise AssertionError("CLI must delegate panel context checks to run_diagnostic")

    monkeypatch.setattr(qwen_probe, "enforce_context_budget", reject_redundant_cli_context_gate)

    def fake_run_diagnostic(**kwargs):
        captured.update(kwargs)
        return {"eligible_profiles": ["thinking-xhigh-baseline-v2"], "comparison_json": "fake.json"}

    monkeypatch.setattr(qwen_thinking_probe, "run_diagnostic", fake_run_diagnostic)
    recipe_set = Path(__file__).resolve().parents[2] / "docs" / "miner" / "2026-08-20-qwen-thinking-recipe-set.json"
    rc = qwen_probe.main(
        [
            "diagnostic",
            "--recipe-set", str(recipe_set),
            "--experiment-prefix", "cli-diagnostic",
            "--capsules", str(source_paths["capsules"]),
            "--validated", str(source_paths["validated"]),
            "--alternate-specs", str(source_paths["alternate"]),
            "--tokenizer-counts", str(tmp_path / "counts.json"),
            "--output-root", str(tmp_path / "output"),
        ]
    )

    assert rc == 0
    json.loads(capsys.readouterr().out)
    assert captured["source_paths"] == source_paths
    assert set(captured["recipe_paths"]) == set(qwen_thinking_probe.DIAGNOSTIC_PROFILE_ORDER)
    assert "payloads" not in captured
    assert "quality_inputs" not in captured


def test_select_cli_freezes_existing_twelve_call_diagnostic_fixture(tmp_path, capsys):
    recipes = _recipes()
    diagnostic = _run_diagnostic_compat(
        _payloads(),
        recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
        providers={profile: FakeProvider() for profile in THINKING_PROFILES},
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix="select-cli-diagnostic",
        output_root=tmp_path / "diagnostic",
        recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
    )
    assert diagnostic["call_count"] == 12

    recipe_path = RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]]
    selection_root = tmp_path / "selection"
    rc = qwen_probe.main(
        [
            "select",
            "--diagnostic", diagnostic["comparison_json"],
            "--profile-id", THINKING_PROFILES[0],
            "--recipe", str(recipe_path),
            "--selection-experiment-id", "select-cli-selection",
            "--selection-output-root", str(selection_root),
        ]
    )

    assert rc == 0
    output = json.loads(capsys.readouterr().out)
    selection_path = Path(output["selection"])
    assert selection_path == selection_root / "select-cli-selection" / "selection.json"
    assert json.loads(selection_path.read_text(encoding="utf-8"))["profile_id"] == THINKING_PROFILES[0]


def test_paired_preflight_rehashes_selection_and_constructs_no_provider_on_tamper(tmp_path):
    recipes = _recipes()
    diagnostic = _run_diagnostic_compat(
        _payloads(),
        recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
        providers={profile: FakeProvider() for profile in THINKING_PROFILES},
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix="paired-preflight-diagnostic",
        output_root=tmp_path / "diagnostic",
        recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
    )
    selection = _freeze_selection_transaction(diagnostic, tmp_path, "paired-preflight-selection")
    document = json.loads(selection.read_text(encoding="utf-8"))
    document["diagnostic_sha256"] = "0" * 64
    selection.write_text(json.dumps(document, sort_keys=True), encoding="utf-8")
    constructed = []

    def factory():
        constructed.append("constructed")
        return FakeProvider()

    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError):
        _run_paired_compat(
            qwen_thinking_probe.select_paired_panel(_payloads()),
            thinking_recipe=recipes[THINKING_PROFILES[0]],
            nonthinking_recipe=recipes["nonthinking-v2"],
            provider_factories={"thinking": factory, "nonthinking": factory},
            selection_path=selection,
            experiment_prefix="paired-preflight",
            output_root=tmp_path / "paired",
            recipe_paths={
                "thinking": RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]],
                "nonthinking": RECIPE_DIR / RECIPE_FILES["nonthinking-v2"],
            },
            tokenizer_counts={"thinking": lambda prompt: 1, "nonthinking": lambda prompt: 1},
        )
    assert constructed == []


def test_paired_smoke_makes_eighteen_serial_alternating_calls_and_rejects_one_arm_but_renders_both(tmp_path):
    recipes = _recipes()
    thinking_calls = []
    nonthinking_calls = []
    shared_calls = []

    class OrderedProvider(FakeProvider):
        def __init__(self, calls, **kwargs):
            super().__init__(**kwargs)
            self.external_calls = calls

        def __call__(self, call):
            self.external_calls.append((call.arm, call.family, call.slot))
            shared_calls.append((call.arm, call.family, call.slot))
            return super().__call__(call)

    thinking = OrderedProvider(thinking_calls)
    nonthinking = OrderedProvider(nonthinking_calls, fail=lambda call: {"channel": "reasoning_only"} if call.index == 0 else None)
    _selection_recipes, diagnostic = _callback_diagnostic(tmp_path, prefix="paired-selection-source")
    selection = _freeze_selection_transaction(diagnostic, tmp_path, "paired-selection")
    result = _run_paired_compat(
        qwen_thinking_probe.select_paired_panel(_payloads()),
        thinking_recipe=recipes[THINKING_PROFILES[0]],
        nonthinking_recipe=recipes["nonthinking-v2"],
        thinking_provider=thinking,
        nonthinking_provider=nonthinking,
        experiment_prefix="paired",
        output_root=tmp_path / "inference",
        recipe_paths={
            "thinking": RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]],
            "nonthinking": RECIPE_DIR / RECIPE_FILES["nonthinking-v2"],
        },
        selection_path=selection,
    )

    assert result["call_count"] == 18
    assert result["jobs"] == 1
    assert [row["arm"] for row in result["calls"]] == [
        arm for pair in range(9) for arm in (("thinking", "nonthinking") if pair % 2 == 0 else ("nonthinking", "thinking"))
    ]
    assert shared_calls == [(row["arm"], row["family"], row["slot"]) for row in result["calls"]]
    for pair in range(9):
        left, right = result["calls"][2 * pair : 2 * pair + 2]
        assert left["prompt_sha256"] == right["prompt_sha256"]
        assert left["schema_sha256"] == right["schema_sha256"]
        assert left["seed"] == right["seed"]
    assert result["arms"]["thinking"]["eligible"] is True
    assert result["arms"]["nonthinking"]["eligible"] is False
    assert result["arms"]["nonthinking"]["structural_passes"] == 8
    assert result["arms"]["nonthinking"]["failure_reasons"]
    assert all("quality" in row for row in result["calls"])
    markdown = Path(result["comparison_markdown"]).read_text(encoding="utf-8")
    assert '"private reasoning"' not in markdown
    assert "final_output_sha256" in markdown
    assert "$2.29/hour" in markdown
    assert "weighted winner" not in markdown.lower()


def test_cli_parser_contains_reviewed_task7_commands():
    parser = qwen_probe.build_parser()
    assert set(parser._subparsers._group_actions[0].choices) == {
        "synthetic",
        "longest",
        "concurrency",
        "tripwire",
        "diagnostic",
        "select",
        "paired",
    }


def test_tripwire_rerun_rejects_existing_root_before_provider_invocation(tmp_path):
    recipes = _recipes()
    first_provider = FakeProvider()
    kwargs = {
        "payloads": _payloads(),
        "recipe": recipes[THINKING_PROFILES[0]],
        "tokenizer": lambda prompt: 1,
        "experiment_id": "tripwire-rerun",
        "output_root": tmp_path / "probe",
    }
    qwen_thinking_probe.run_tripwire(provider=first_provider, **kwargs)

    second_provider = FakeProvider()
    with pytest.raises(qwen_thinking_probe.ImmutableReservationError):
        qwen_thinking_probe.run_tripwire(provider=second_provider, **kwargs)
    assert len(first_provider.calls) == 1
    assert second_provider.calls == []


def test_diagnostic_reservation_is_atomic_and_provider_factories_are_not_constructed_on_race(tmp_path):
    constructed = []
    provider_calls = []
    barrier = threading.Barrier(2)

    def run_once():
        barrier.wait()
        reservation = qwen_thinking_probe._reserve_outputs(
            output_root=tmp_path / "probe",
            probe="diagnostic",
            identity="raced-diagnostic",
            experiment_id="raced-diagnostic",
        )
        constructed.append(reservation.root_path)
        provider_calls.append("constructed-after-reservation")

    results = []
    errors = []
    threads = [threading.Thread(target=lambda: _capture(run_once, results, errors)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(results) == 1
    assert len(errors) == 1
    assert isinstance(errors[0], qwen_thinking_probe.ImmutableReservationError)
    assert len(constructed) == 1
    assert provider_calls == ["constructed-after-reservation"]


def _capture(function, results, errors):
    try:
        results.append(function())
    except Exception as exc:  # test helper records the race loser
        errors.append(exc)


def test_diagnostic_transaction_root_is_retained_after_provider_error(tmp_path):
    recipes = _recipes()
    calls = []

    def factory():
        calls.append("constructed")
        raise RuntimeError("construction interruption")

    kwargs = {
        "payloads": _payloads(),
        "recipes": {profile: recipes[profile] for profile in THINKING_PROFILES},
        "provider_factories": {profile: factory for profile in THINKING_PROFILES},
        "tokenizer_counts": {profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        "experiment_prefix": "retained-reservation",
        "output_root": tmp_path / "probe",
        "recipe_paths": {profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
    }
    with pytest.raises(RuntimeError, match="construction interruption"):
        _run_diagnostic_compat(**kwargs)
    assert calls == ["constructed"]

    with pytest.raises(qwen_thinking_probe.ImmutableReservationError):
        _run_diagnostic_compat(**kwargs)
    assert calls == ["constructed"]


def test_diagnostic_quality_context_is_prepared_before_provider_factory(tmp_path):
    recipes = _recipes()
    events = []

    def factory():
        events.append("provider")
        return FakeProvider()

    def contexts(*args):
        events.append("quality")
        raise ValueError("quality input malformed")

    original = qwen_thinking_probe.prepare_quality_contexts
    qwen_thinking_probe.prepare_quality_contexts = contexts
    try:
        with pytest.raises(ValueError, match="quality input malformed"):
            _run_diagnostic_compat(
                _payloads(),
                recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
                provider_factories={profile: factory for profile in THINKING_PROFILES},
                tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
                quality_inputs=(object(), object(), object()),
                experiment_prefix="quality-before-provider",
                output_root=tmp_path / "probe",
                recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
            )
    finally:
        qwen_thinking_probe.prepare_quality_contexts = original
    assert events == ["quality"]


@pytest.mark.parametrize(
    "contaminated",
    [
        "reasoning before {\"spec\":\"ok\",\"unclear\":false}",
        "{\"spec\":\"ok\",\"unclear\":false} after prose",
        "```json\n{\"spec\":\"ok\",\"unclear\":false}\n```",
        "{\"spec\":\"ok\",\"unclear\":false}{\"spec\":\"again\",\"unclear\":false}",
    ],
)
def test_structural_gate_rejects_any_nonexact_json_content(tmp_path, contaminated):
    class ContaminatedProvider(FakeProvider):
        def __call__(self, call):
            self.calls.append(call)
            result = _result(call.family)
            result["text"] = contaminated
            result["raw_response_text"] = contaminated
            return result

    result = qwen_thinking_probe.run_tripwire(
        _payloads(),
        recipe=_recipes()[THINKING_PROFILES[0]],
        provider=ContaminatedProvider(),
        tokenizer=lambda prompt: 1,
        experiment_id=f"strict-json-{len(contaminated)}",
        output_root=tmp_path / "probe",
    )
    assert result["eligible"] is False
    assert any(reason.startswith(("unparseable:", "schema_invalid:")) for reason in result["failure_reasons"])


def test_quality_flags_use_diff_for_no_change_gutter_and_required_region_header():
    context = SimpleNamespace(
        sources_parent={"a.py": "value = 1\n"},
        regions_by_path={"a.py": [regions.Region(start=1, end=1, kind="function", name="target")]},
        mutable_paths=("a.py",),
    )
    no_change = qwen_thinking_probe._quality_flags(
        "semantic",
        {
            "region": "# --- function target (lines 1-1) ---\nvalue = 1\n",
            "why_wrong": "why",
            "distinguishing_input": "input",
            "confidence": "high",
        },
        context,
    )
    gutter = qwen_thinking_probe._quality_flags(
        "semantic",
        {
            "region": "# --- function target (lines 1-1) ---\n    1   value = 2\n",
            "why_wrong": "why",
            "distinguishing_input": "input",
            "confidence": "high",
        },
        context,
    )
    changed = qwen_thinking_probe._quality_flags(
        "alternate",
        {"full_file": "value = 2\n", "approach": "other", "confidence": "high"},
        context,
    )
    assert "no_change" in no_change["flags"]
    assert no_change["substantive"] is False
    assert "line_gutter" in gutter["flags"]
    assert "diff_marker" not in gutter["flags"]
    assert changed["substantive"] is True


def test_comparison_markdown_renders_attempt_status_fields_and_store_paths(tmp_path):
    result = qwen_thinking_probe.run_tripwire(
        _payloads(),
        recipe=_recipes()[THINKING_PROFILES[0]],
        provider=FakeProvider(),
        tokenizer=lambda prompt: 1,
        experiment_id="report-fields",
        output_root=tmp_path / "actual-output",
    )
    row = result["call"]
    markdown = Path(result["comparison_markdown"]).read_text(encoding="utf-8")
    assert Path(row["calls_path"]).resolve().is_relative_to((tmp_path / "actual-output").resolve())
    assert row["attempt_count"] == 1
    assert row["attempts"][0]["outcome"] == "completed"
    for field in ("HTTP", "outcome", "schema", "request", "server", "retry"):
        assert field.lower() in markdown.lower()
    assert "miner/out/inference" not in json.dumps(result)
    assert not list((tmp_path / "actual-output").rglob("patches"))
    assert not list((tmp_path / "actual-output").rglob("specs"))
    assert not list((tmp_path / "actual-output").rglob("manifest.jsonl"))


def test_full_qwen_shaped_callback_diagnostic_freezes_with_canonical_attempt_rows(tmp_path):
    recipes, result = _callback_diagnostic(tmp_path)
    selection = _freeze_selection_transaction(result, tmp_path, "full-callback-selection")

    document = json.loads(selection.read_text(encoding="utf-8"))
    assert document["recipe_sha256"] == recipes[THINKING_PROFILES[0]].recipe_hash
    assert result["call_count"] == 12
    assert all(
        "qwen_callback_field" in row["attempts"][0]
        and row["attempts"][0]["attempt_digest_sha256"]
        for row in result["calls"]
    )


@pytest.mark.parametrize("tamper", ["unknown", "duplicate", "extra_retry", "reordered"])
def test_diagnostic_freeze_rejects_every_calls_ledger_row_tamper(tmp_path, tamper):
    _recipes_value, result = _callback_diagnostic(tmp_path, prefix=f"ledger-{tamper}")
    profile = THINKING_PROFILES[0]
    calls_path = Path(result["candidates"][profile]["records"][0]["calls_path"])
    rows = [json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines()]
    if tamper == "unknown":
        rows.append({**rows[0], "request_id": "unknown-request"})
    elif tamper == "duplicate":
        rows[1] = dict(rows[0])
    elif tamper == "extra_retry":
        rows.append({**rows[0], "attempt": 2, "retry_count": 1})
    else:
        rows[0], rows[1] = rows[1], rows[0]
    calls_path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )

    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError):
        qwen_thinking_probe.freeze_selection(
            result["comparison_json"],
            profile,
            selection_experiment_id=f"ledger-{tamper}-selection",
            selection_output_root=tmp_path / "selection-output",
        )


def test_diagnostic_preexisting_markdown_is_reserved_before_provider_factory(tmp_path):
    recipes = _recipes()
    base = tmp_path / "diagnostic-output"
    base.mkdir()
    preexisting_root = base / "preexisting"
    preexisting_root.mkdir()
    (preexisting_root / "comparison.md").write_text("preserve", encoding="utf-8")
    constructed = []

    def factory():
        constructed.append("constructed")
        return FakeProvider()

    with pytest.raises(qwen_thinking_probe.ImmutableReservationError):
        _run_diagnostic_compat(
            _payloads(),
            recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
            provider_factories={profile: factory for profile in THINKING_PROFILES},
            tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
            experiment_prefix="preexisting",
            output_root=base,
            recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
        )
    assert constructed == []
    assert (preexisting_root / "comparison.md").read_text(encoding="utf-8") == "preserve"


def test_paired_preexisting_markdown_is_reserved_before_provider_factory(tmp_path):
    recipes, diagnostic = _callback_diagnostic(tmp_path, prefix="selection-source")
    selection = _freeze_selection_transaction(diagnostic, tmp_path, "selection-source-selection")
    base = tmp_path / "paired-output"
    base.mkdir()
    preexisting_root = base / "paired-preexisting"
    preexisting_root.mkdir()
    (preexisting_root / "comparison.md").write_text("preserve", encoding="utf-8")
    constructed = []

    def factory():
        constructed.append("constructed")
        return FakeProvider()

    with pytest.raises(qwen_thinking_probe.ImmutableReservationError):
        _run_paired_compat(
            qwen_thinking_probe.select_paired_panel(_payloads()),
            thinking_recipe=recipes[THINKING_PROFILES[0]],
            nonthinking_recipe=recipes["nonthinking-v2"],
            provider_factories={"thinking": factory, "nonthinking": factory},
            selection_path=selection,
            experiment_prefix="paired-preexisting",
            output_root=base,
            recipe_paths={
                "thinking": RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]],
                "nonthinking": RECIPE_DIR / RECIPE_FILES["nonthinking-v2"],
            },
            tokenizer_counts={"thinking": lambda prompt: 1, "nonthinking": lambda prompt: 1},
        )
    assert constructed == []
    assert (preexisting_root / "comparison.md").read_text(encoding="utf-8") == "preserve"


def test_tripwire_reservation_race_has_one_factory_and_preserves_winner_markdown(tmp_path):
    recipes = _recipes()
    barrier = threading.Barrier(2)
    constructed = []
    providers = []
    results = []
    errors = []

    def factory():
        constructed.append("constructed")
        provider = FakeProvider()
        providers.append(provider)
        return provider

    def run_once():
        barrier.wait()
        return qwen_thinking_probe.run_tripwire(
            _payloads(),
            recipe=recipes[THINKING_PROFILES[0]],
            provider_factory=factory,
            tokenizer=lambda prompt: 1,
            experiment_id="tripwire-markdown-race",
            output_root=tmp_path / "race",
        )

    threads = [threading.Thread(target=lambda: _capture(run_once, results, errors)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(results) == 1
    assert len(errors) == 1
    assert len(constructed) == 1
    markdown = Path(results[0]["comparison_markdown"])
    assert markdown.is_file()
    assert markdown.read_bytes() == markdown.read_bytes()
    assert len(providers[0].calls) == 1


def test_paired_selection_is_mandatory_before_provider_factory(tmp_path):
    recipes = _recipes()
    constructed = []

    def factory():
        constructed.append("constructed")
        return FakeProvider()

    with pytest.raises((TypeError, qwen_thinking_probe.ImmutableSelectionError)):
        _run_paired_compat(
            qwen_thinking_probe.select_paired_panel(_payloads()),
            thinking_recipe=recipes[THINKING_PROFILES[0]],
            nonthinking_recipe=recipes["nonthinking-v2"],
            provider_factories={"thinking": factory, "nonthinking": factory},
            experiment_prefix="missing-selection",
            output_root=tmp_path / "paired",
        )
    assert constructed == []


@pytest.mark.parametrize("tamper", ["wrong_thinking", "wrong_control", "copied_path", "altered_bytes"])
def test_paired_selection_rejects_recipe_tamper_before_reservation_or_factory(tmp_path, tamper):
    recipes, diagnostic = _callback_diagnostic(tmp_path, prefix=f"recipe-selection-{tamper}")
    selection = _freeze_selection_transaction(diagnostic, tmp_path, f"recipe-selection-{tamper}-selection")
    thinking_recipe = recipes[THINKING_PROFILES[0]]
    nonthinking_recipe = recipes["nonthinking-v2"]
    thinking_path = RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]]
    nonthinking_path = RECIPE_DIR / RECIPE_FILES["nonthinking-v2"]
    if tamper == "wrong_thinking":
        thinking_recipe = recipes["nonthinking-v2"]
    elif tamper == "wrong_control":
        nonthinking_recipe = recipes[THINKING_PROFILES[0]]
    elif tamper == "copied_path":
        thinking_path = tmp_path / "copied-thinking.json"
        thinking_path.write_bytes((RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]]).read_bytes())
    else:
        thinking_recipe = replace(
            thinking_recipe,
            sampling={**dict(thinking_recipe.sampling), "temperature": 0.123},
        )
    constructed = []

    def factory():
        constructed.append("constructed")
        return FakeProvider()

    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError):
        _run_paired_compat(
            qwen_thinking_probe.select_paired_panel(_payloads()),
            thinking_recipe=thinking_recipe,
            nonthinking_recipe=nonthinking_recipe,
            provider_factories={"thinking": factory, "nonthinking": factory},
            selection_path=selection,
            experiment_prefix=f"recipe-tamper-{tamper}",
            output_root=tmp_path / "paired-output",
            recipe_paths={"thinking": thinking_path, "nonthinking": nonthinking_path},
        )
    assert constructed == []
    assert not list(tmp_path.rglob(".task7-claim"))


@pytest.mark.parametrize("family", ["spec", "semantic", "alternate"])
def test_empty_alternate_approach_is_accepted_by_strict_and_canonical_validators(family):
    if family != "alternate":
        pytest.skip("alternate-only contract")
    text = json.dumps({"full_file": "value = 2\n", "approach": "", "confidence": "high"})
    valid, reason, parsed = qwen_thinking_probe._strict_json_result(text, "alternate")
    assert valid is True
    assert reason is None
    assert parsed["approach"] == ""
    assert validate_response.validate(text, "alternate").ok is True


def test_multi_attempt_telemetry_cost_is_summed_and_rejected_text_is_not_rendered(tmp_path):
    provider = FullCallbackProvider(contaminated=True, multi_attempt=True)
    result = qwen_thinking_probe.run_tripwire(
        _payloads(),
        recipe=_recipes()[THINKING_PROFILES[0]],
        provider=provider,
        tokenizer=lambda prompt: 1,
        experiment_id="telemetry-rejection",
        output_root=tmp_path / "output",
    )
    row = result["call"]
    assert result["eligible"] is False
    assert [attempt["elapsed_ms"] for attempt in row["attempts"]] == [10.0, 20.0]
    assert row["elapsed_ms"] == 30.0
    assert row["warm_cost_usd"] == pytest.approx(30.0 / 3_600_000.0 * 2.29)
    assert [attempt["warm_cost_usd"] for attempt in row["attempts"]] == [
        pytest.approx(10.0 / 3_600_000.0 * 2.29),
        pytest.approx(20.0 / 3_600_000.0 * 2.29),
    ]
    assert row["attempts"][0]["queue_ms"] == 5.5
    assert row["attempts"][1]["mean_itl_ms"] == 4.5
    markdown = Path(result["comparison_markdown"]).read_text(encoding="utf-8")
    assert "reasoning before" not in markdown
    assert "after prose" not in markdown
    assert "REJECTED" in markdown
    assert row["final_output_sha256"] in markdown
    assert row["raw_path"] in markdown


def test_transaction_root_contention_has_one_atomic_winner_and_no_sidecars(tmp_path):
    recipes = _recipes()
    barrier = threading.Barrier(2)
    constructed = []
    results = []
    errors = []

    def factory():
        constructed.append("constructed")
        return FakeProvider()

    def run_once():
        barrier.wait()
        return qwen_thinking_probe.run_tripwire(
            _payloads(),
            recipe=recipes[THINKING_PROFILES[0]],
            provider_factory=factory,
            tokenizer=lambda prompt: 1,
            experiment_id="transaction-race",
            output_root=tmp_path / "output",
        )

    threads = [threading.Thread(target=lambda: _capture(run_once, results, errors)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(results) == 1
    assert len(errors) == 1
    assert len(constructed) == 1
    root = Path(results[0]["experiment_root"])
    assert root == tmp_path / "output" / "transaction-race"
    assert (root / "status.json").is_file()
    assert not list((tmp_path / "output").rglob(".task7-claim"))


def test_failed_transaction_root_is_retained_without_status_and_fresh_id_is_independent(tmp_path):
    recipes = _recipes()

    class CrashAfterOne:
        def __init__(self):
            self.calls = 0

        def __call__(self, call):
            self.calls += 1
            if self.calls > 1:
                raise RuntimeError("crash-after-one")
            return _result(call.family)

    failed_prefix = "transaction-crash"
    with pytest.raises(RuntimeError, match="crash-after-one"):
        _run_diagnostic_compat(
            _payloads(),
            recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
            providers={
                profile: CrashAfterOne() if profile == THINKING_PROFILES[0] else FakeProvider()
                for profile in THINKING_PROFILES
            },
            tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
            experiment_prefix=failed_prefix,
            output_root=tmp_path / "output",
            recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
        )
    failed_root = tmp_path / "output" / failed_prefix
    assert failed_root.is_dir()
    assert not (failed_root / "status.json").exists()
    assert sum(len(path.read_text(encoding="utf-8").splitlines()) for path in failed_root.rglob("calls.jsonl")) == 1

    fresh = _run_diagnostic_compat(
        _payloads(),
        recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
        providers={profile: FakeProvider() for profile in THINKING_PROFILES},
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix="transaction-fresh",
        output_root=tmp_path / "output",
        recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
    )
    assert Path(fresh["experiment_root"]) == tmp_path / "output" / "transaction-fresh"
    assert (Path(fresh["experiment_root"]) / "status.json").is_file()
    assert not (failed_root / "status.json").exists()
    assert sum(len(path.read_text(encoding="utf-8").splitlines()) for path in failed_root.rglob("calls.jsonl")) == 1


def test_paired_uses_one_transaction_root_with_two_arm_subdirectories_and_18_calls(tmp_path):
    recipes, diagnostic = _callback_diagnostic(tmp_path, prefix="paired-selection-root")
    selection = _freeze_selection_transaction(diagnostic, tmp_path, "paired-one-root-selection")
    result = _run_paired_compat(
        qwen_thinking_probe.select_paired_panel(_payloads()),
        thinking_recipe=recipes[THINKING_PROFILES[0]],
        nonthinking_recipe=recipes["nonthinking-v2"],
        thinking_provider=FakeProvider(),
        nonthinking_provider=FakeProvider(),
        selection_path=selection,
        experiment_prefix="paired-one-root",
        output_root=tmp_path / "output",
        recipe_paths={
            "thinking": RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]],
            "nonthinking": RECIPE_DIR / RECIPE_FILES["nonthinking-v2"],
        },
    )
    root = Path(result["experiment_root"])
    assert root == tmp_path / "output" / "paired-one-root"
    assert (root / "thinking").is_dir()
    assert (root / "nonthinking").is_dir()
    assert not (tmp_path / "output" / "paired-one-root-thinking").exists()
    assert not (tmp_path / "output" / "paired-one-root-nonthinking").exists()
    assert result["call_count"] == 18
    assert (root / "status.json").is_file()
    assert not list((tmp_path / "output").rglob(".task7-claim"))


def test_freeze_selection_recomputes_quality_and_ranking_from_raw_outputs(tmp_path):
    _recipes_value, result = _callback_diagnostic(tmp_path, prefix="quality-recompute")
    diagnostic_path = Path(result["comparison_json"])
    document = json.loads(diagnostic_path.read_text(encoding="utf-8"))
    first = document["candidates"][THINKING_PROFILES[0]]
    for row in first["records"]:
        row["quality"] = {"flags": ["forged"], "substantive": False}
    document["recommended_profile"] = THINKING_PROFILES[1]
    diagnostic_path.write_text(json.dumps(document, sort_keys=True), encoding="utf-8")

    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="digest"):
        qwen_thinking_probe.freeze_selection(
            diagnostic_path,
            THINKING_PROFILES[0],
            selection_experiment_id="quality-recompute-selection",
            selection_output_root=tmp_path / "selection-output",
        )


def test_freeze_selection_rejects_raw_byte_tamper_before_quality_recompute(tmp_path):
    _recipes_value, result = _callback_diagnostic(tmp_path, prefix="quality-raw-tamper")
    diagnostic_path = Path(result["comparison_json"])
    document = json.loads(diagnostic_path.read_text(encoding="utf-8"))
    attempt = document["candidates"][THINKING_PROFILES[0]]["records"][0]["attempts"][0]
    Path(attempt["raw_path"]).write_text("tampered", encoding="utf-8")

    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="digest"):
        qwen_thinking_probe.freeze_selection(
            diagnostic_path,
            THINKING_PROFILES[0],
            selection_experiment_id="quality-raw-tamper-selection",
            selection_output_root=tmp_path / "selection-output",
        )


def test_freeze_selection_names_exact_quality_record_on_derived_mismatch(tmp_path):
    _recipes_value, result = _callback_diagnostic(tmp_path, prefix="quality-record-mismatch")
    diagnostic_path = Path(result["comparison_json"])
    document = json.loads(diagnostic_path.read_text(encoding="utf-8"))
    document["candidates"][THINKING_PROFILES[0]]["records"][1]["quality"] = {
        "flags": ["forged"],
        "substantive": False,
    }
    diagnostic_path.write_text(json.dumps(document, sort_keys=True), encoding="utf-8")

    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="digest"):
        qwen_thinking_probe.freeze_selection(
            diagnostic_path,
            THINKING_PROFILES[0],
            selection_experiment_id="quality-record-mismatch-selection",
            selection_output_root=tmp_path / "selection-output",
        )


def _freeze_selection_transaction(result, tmp_path, selection_id="selection-transaction"):
    recipes = _recipes()
    return qwen_thinking_probe.freeze_selection(
        result["comparison_json"],
        THINKING_PROFILES[0],
        selection_experiment_id=selection_id,
        selection_output_root=tmp_path / "selection-output",
        clock=lambda: "2026-08-21T00:00:00+00:00",
    )


def _tree_snapshot(root):
    snapshot = {}
    for path in sorted(Path(root).rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_dir():
            snapshot[relative] = ("dir",)
        else:
            snapshot[relative] = ("file", path.read_bytes())
    return snapshot


def _rewrite_first_attempt_artifacts(result, mutate):
    diagnostic_path = Path(result["comparison_json"])
    document = json.loads(diagnostic_path.read_text(encoding="utf-8"))
    profile = THINKING_PROFILES[0]
    candidate_row = document["candidates"][profile]["records"][0]
    attempt = dict(candidate_row["attempts"][0])
    mutate(attempt)
    attempt["attempt_digest_sha256"] = qwen_thinking_probe._attempt_digest(attempt)
    candidate_row["attempts"] = [attempt]
    candidate_row["attempts_digest_sha256"] = hashlib.sha256(
        qwen_thinking_probe._canonical_bytes(candidate_row["attempts"])
    ).hexdigest()
    candidate_row["raw_path"] = attempt["raw_path"]
    for row in document["candidates"][profile]["records"]:
        if row["request_id"] == candidate_row["request_id"]:
            row["attempts"] = candidate_row["attempts"]
            row["attempts_digest_sha256"] = candidate_row["attempts_digest_sha256"]
            row["raw_path"] = candidate_row["raw_path"]
    for row in document["calls"]:
        if row["request_id"] == candidate_row["request_id"]:
            row["attempts"] = candidate_row["attempts"]
            row["attempts_digest_sha256"] = candidate_row["attempts_digest_sha256"]
            row["raw_path"] = candidate_row["raw_path"]
    calls_path = Path(candidate_row["calls_path"])
    ledger = [json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines()]
    for row in ledger:
        if row["request_id"] == candidate_row["request_id"]:
            row["raw_response_text"] = attempt["raw_response_text"]
            row["raw_path"] = attempt["raw_path"]
            row["attempt_digest_sha256"] = attempt["attempt_digest_sha256"]
    calls_path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n" for row in ledger),
        encoding="utf-8",
    )
    diagnostic_path.write_text(
        json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    return diagnostic_path, candidate_row, attempt


def test_freeze_uses_verified_raw_bytes_not_coordinated_ledger_text(tmp_path):
    _recipes_value, result = _callback_diagnostic(tmp_path, prefix="raw-trust-boundary")

    def mutate(attempt):
        attempt["raw_response_text"] = json.dumps(_body("spec", suffix="coordinated"))

    diagnostic_path, _row, _attempt = _rewrite_first_attempt_artifacts(result, mutate)
    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="digest"):
        _freeze_selection_transaction(result, tmp_path)


def test_freeze_rebuilds_quality_contexts_from_committed_sources_not_stored_contexts(tmp_path):
    _recipes_value, result = _callback_diagnostic(tmp_path, prefix="context-trust-boundary")
    diagnostic_path = Path(result["comparison_json"])
    document = json.loads(diagnostic_path.read_text(encoding="utf-8"))
    document["quality_contexts"] = {
        "spec:forged": {
            "family": "spec",
            "capsule_sha": "forged",
            "sources_parent": {},
            "regions_by_path": {},
            "mutable_paths": [],
        }
    }
    for row in document["candidates"][THINKING_PROFILES[0]]["records"]:
        row["quality"] = {"flags": [], "substantive": True}
    document["recommended_profile"] = THINKING_PROFILES[0]
    diagnostic_path.write_text(
        json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="digest"):
        _freeze_selection_transaction(result, tmp_path)


def test_pristine_diagnostic_freezes_after_rebuilding_contexts_from_committed_sources(tmp_path):
    capsules = qwen_thinking_probe.generate.load_pilot_capsules(qwen_probe.PILOT_CAPSULES_PATH)
    validated = qwen_thinking_probe.generate.record.read_all(qwen_thinking_probe.generate.record.VALIDATED)
    alternate = qwen_thinking_probe.generate._load_frozen_alternate_source(
        qwen_thinking_probe._approved_quality_source_paths()["alternate"]
    )
    contexts = qwen_thinking_probe.prepare_quality_contexts(capsules, validated, alternate)
    shas = sorted({sha for _family, sha in contexts})[:3]
    payloads = tuple(
        qwen_probe.PromptPayload(
            family=family,
            capsule_sha=sha,
            prompt=f"{family}:committed:{index}",
            source=qwen_probe.PILOT_SOURCE_LABEL,
            sample_index=1,
            provenance={"fixture": "committed-source-rebuild", "index": index},
        )
        for family in qwen_probe.FAMILIES
        for index, sha in enumerate(shas, 1)
    )
    recipes = _recipes()
    source_paths = qwen_thinking_probe._approved_quality_source_paths()
    result = _run_diagnostic_compat(
        payloads,
        recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
        providers={profile: FakeProvider() for profile in THINKING_PROFILES},
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix="committed-source-freeze",
        output_root=tmp_path / "output",
        recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
        quality_inputs=(capsules, validated, alternate),
        quality_source_paths=source_paths,
    )
    selection = qwen_thinking_probe.freeze_selection(
        result["comparison_json"],
        THINKING_PROFILES[0],
        selection_experiment_id="committed-source-selection",
        selection_output_root=tmp_path / "selection-output",
    )
    assert selection.is_file()


def test_completed_diagnostic_is_immutable_and_selection_uses_separate_transaction(tmp_path):
    _recipes_value, result = _callback_diagnostic(tmp_path, prefix="immutable-diagnostic")
    diagnostic_root = Path(result["experiment_root"])
    before = _tree_snapshot(diagnostic_root)
    selection_path = _freeze_selection_transaction(result, tmp_path, "selection-separate")
    assert _tree_snapshot(diagnostic_root) == before
    assert selection_path == tmp_path / "selection-output" / "selection-separate" / "selection.json"
    assert (selection_path.parent / "status.json").is_file()
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    assert selection["diagnostic_sha256"] == hashlib.sha256(Path(result["comparison_json"]).read_bytes()).hexdigest()


def test_selection_root_reuse_and_contention_fail_without_work(tmp_path):
    _recipes_value, result = _callback_diagnostic(tmp_path, prefix="selection-race-source")
    selection_root = tmp_path / "selection-output" / "selection-race"
    selection_root.mkdir(parents=True)
    with pytest.raises(qwen_thinking_probe.ImmutableReservationError):
        qwen_thinking_probe.freeze_selection(
            result["comparison_json"],
            THINKING_PROFILES[0],
            selection_experiment_id="selection-race",
            selection_output_root=tmp_path / "selection-output",
        )
    assert not (selection_root / "selection.json").exists()
    assert not (selection_root / "status.json").exists()


def test_failed_selection_root_is_retained_without_terminal_status(tmp_path):
    _recipes_value, result = _callback_diagnostic(tmp_path, prefix="selection-failure-source")

    def fail_clock():
        raise RuntimeError("selection interrupted")

    with pytest.raises(RuntimeError, match="selection interrupted"):
        qwen_thinking_probe.freeze_selection(
            result["comparison_json"],
            THINKING_PROFILES[0],
            selection_experiment_id="selection-failure",
            selection_output_root=tmp_path / "selection-output",
            clock=fail_clock,
        )
    root = tmp_path / "selection-output" / "selection-failure"
    assert root.is_dir()
    assert not (root / "status.json").exists()


@pytest.mark.parametrize("case", ["external", "symlink", "wrong_profile", "wrong_filename", "missing", "extra"])
def test_freeze_rejects_raw_artifact_identity_and_containment_failures(tmp_path, case):
    _recipes_value, result = _callback_diagnostic(tmp_path, prefix=f"raw-containment-{case}")
    row = result["candidates"][THINKING_PROFILES[0]]["records"][0]
    raw_path = Path(row["attempts"][0]["raw_path"])
    raw_bytes = raw_path.read_bytes()
    raw_hash = hashlib.sha256(raw_bytes).hexdigest()
    if case == "external":
        target = tmp_path / "external-raw.txt"
        target.write_bytes(raw_bytes)
    elif case == "symlink":
        target = tmp_path / "symlink-target.txt"
        target.write_bytes(raw_bytes)
        raw_path.unlink()
        try:
            raw_path.symlink_to(target)
        except OSError as exc:
            pytest.skip(f"symlink test requires Windows symlink privilege: {exc}")
        target = raw_path
    elif case == "wrong_profile":
        target = Path(result["candidates"][THINKING_PROFILES[1]]["records"][0]["attempts"][0]["raw_path"])
    elif case == "wrong_filename":
        target = raw_path.parent / "wrong-name.txt"
        target.write_bytes(raw_bytes)
    elif case == "missing":
        raw_path.unlink()
        target = raw_path
    else:
        target = raw_path.parent / ("f" * 64 + ".txt")
        target.write_bytes(raw_bytes)
    if case != "extra":
        _rewrite_first_attempt_artifacts(result, lambda attempt: attempt.update({"raw_path": str(target)}))
    else:
        with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="allowlist|extra"):
            _freeze_selection_transaction(result, tmp_path)
        return
    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError):
        _freeze_selection_transaction(result, tmp_path)
