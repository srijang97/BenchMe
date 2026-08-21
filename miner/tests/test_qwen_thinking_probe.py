import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import experiment
import inference
import qwen_probe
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

    result = qwen_thinking_probe.run_diagnostic(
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
    result = qwen_thinking_probe.run_diagnostic(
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
    result = qwen_thinking_probe.run_diagnostic(
        _payloads(),
        recipes={profile: recipes[profile] for profile in THINKING_PROFILES},
        providers={profile: FakeProvider() for profile in THINKING_PROFILES},
        tokenizer_counts={profile: (lambda prompt: 1) for profile in THINKING_PROFILES},
        experiment_prefix="d",
        output_root=tmp_path / "inference",
        recipe_paths={profile: RECIPE_DIR / RECIPE_FILES[profile] for profile in THINKING_PROFILES},
    )
    diagnostic_path = Path(result["comparison_json"])
    selected = tmp_path / "selection.json"

    path = qwen_thinking_probe.freeze_selection(
        diagnostic_path,
        THINKING_PROFILES[0],
        recipe_path=RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]],
        output_path=selected,
        clock=lambda: "2026-08-21T00:00:00+00:00",
    )
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["diagnostic_sha256"] == hashlib.sha256(diagnostic_path.read_bytes()).hexdigest()
    assert document["recipe_sha256"] == recipes[THINKING_PROFILES[0]].recipe_hash
    assert document["rationale"]
    with pytest.raises(qwen_thinking_probe.ImmutableSelectionError, match="overwrite"):
        qwen_thinking_probe.freeze_selection(
            diagnostic_path,
            THINKING_PROFILES[0],
            recipe_path=RECIPE_DIR / RECIPE_FILES[THINKING_PROFILES[0]],
            output_path=selected,
        )


def test_paired_smoke_makes_eighteen_serial_alternating_calls_and_rejects_one_arm_but_renders_both(tmp_path):
    recipes = _recipes()
    thinking_calls = []
    nonthinking_calls = []

    class OrderedProvider(FakeProvider):
        def __init__(self, calls, **kwargs):
            super().__init__(**kwargs)
            self.external_calls = calls

        def __call__(self, call):
            self.external_calls.append((call.arm, call.family, call.slot))
            return super().__call__(call)

    thinking = OrderedProvider(thinking_calls)
    nonthinking = OrderedProvider(nonthinking_calls, fail=lambda call: {"channel": "reasoning_only"} if call.index == 0 else None)
    result = qwen_thinking_probe.run_paired_smoke(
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
    )

    assert result["call_count"] == 18
    assert result["jobs"] == 1
    assert [row["arm"] for row in result["calls"]] == [
        arm for pair in range(9) for arm in (("thinking", "nonthinking") if pair % 2 == 0 else ("nonthinking", "thinking"))
    ]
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
