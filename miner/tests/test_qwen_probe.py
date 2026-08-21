import hashlib
import inspect
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import inference
import qwen
import qwen_probe
import qwen_tokenizer_counts


V2_PROFILE_ORDER = (
    "thinking-xhigh-baseline-v2",
    "thinking-xhigh-selfcheck-v2",
    "thinking-medium-baseline-v2",
    "thinking-medium-selfcheck-v2",
    "nonthinking-v2",
)
V2_RECIPE_FILES = (
    "qwen3.8-27b-bf16-thinking-xhigh-v2.json",
    "qwen3.8-27b-bf16-thinking-xhigh-selfcheck-v2.json",
    "qwen3.8-27b-bf16-thinking-medium-v2.json",
    "qwen3.8-27b-bf16-thinking-medium-selfcheck-v2.json",
    "qwen3.8-27b-bf16-nonthinking-v2.json",
)


def _payload(family, capsule, prompt, *, source="pilot"):
    return qwen_probe.PromptPayload(
        family=family,
        capsule_sha=capsule,
        prompt=prompt,
        source=source,
    )


def _family_payloads(family):
    # The byte-order trap is deliberate: four "é" characters have more UTF-8
    # bytes than five ASCII characters while having fewer Python characters.
    prompts = [
        "éééé",
        "aaaaa",
        "bbbbbbbbbb",
        "ccccccccccccccc",
        "dddddddddddddddddddd",
        "tie-1!",
        "tie-2?",
    ]
    return [
        _payload(family, f"{index + 1:040x}", prompt)
        for index, prompt in enumerate(prompts)
    ]


def _all_payloads():
    return [payload for family in qwen_probe.FAMILIES for payload in _family_payloads(family)]


def _completed_result(job):
    body = {
        "spec": "handles the behavior",
        "unclear": False,
    }
    if job.family == "semantic":
        body = {
            "region": "region",
            "why_wrong": "wrong",
            "distinguishing_input": "input",
            "confidence": "high",
        }
    elif job.family == "alternate":
        body = {
            "full_file": "print('alternate')",
            "approach": "independent",
            "confidence": "high",
        }
    return {
        "text": json.dumps(body, ensure_ascii=False),
        "outcome": "completed",
        "validation_ok": True,
        "elapsed_ms": 10.0,
        "finish_reason": "stop",
        "prompt_tokens": 3,
        "completion_tokens": 4,
        "total_tokens": 7,
    }


class _Provider:
    def __init__(self, root, *, fail_at=None, elapsed_by_level=None):
        self.root = Path(root)
        self.fail_at = fail_at
        self.elapsed_by_level = elapsed_by_level or {}
        self.calls = []

    def __call__(self, job):
        self.calls.append(job)
        probe_dir = self.root / "inference" / "qwen-probe" / "probes"
        assert list(probe_dir.rglob("selected.json")), "panel was not persisted first"
        assert not (self.root / "inference" / "qwen-probe" / "patches").exists()
        assert not (self.root / "inference" / "qwen-probe" / "specs").exists()
        if self.fail_at == job.level:
            return {
                "text": "",
                "outcome": "apparatus",
                "failure": "apparatus",
                "reason": "oom",
                "elapsed_ms": 2.0,
            }
        result = _completed_result(job)
        result["elapsed_ms"] = self.elapsed_by_level.get(job.level, 10.0)
        return result


def test_selection_uses_utf8_bytes_hash_and_lower_median_deterministically():
    payloads = _family_payloads("spec")
    reversed_payloads = list(reversed(payloads))

    first = qwen_probe.select_extremes(payloads)["spec"]
    second = qwen_probe.select_extremes(reversed_payloads)["spec"]

    expected = sorted(
        payloads,
        key=lambda item: (len(item.prompt.encode("utf-8")), item.prompt_sha256),
    )
    assert first["shortest"].prompt == expected[0].prompt
    assert first["lower_median"].prompt == expected[(len(expected) - 1) // 2].prompt
    assert first["longest"].prompt == expected[-1].prompt
    assert second == first
    assert first["shortest"].prompt == "aaaaa"


def test_probe_nearest_rank_uses_ceil_boundary_for_fractional_percentiles():
    assert qwen_probe._nearest_rank([1.0, 2.0, 3.0], 33.4) == 2.0


def test_duplicate_payloads_are_collapsed_with_explicit_canonical_tie_break():
    duplicate = _payload("spec", "b" * 40, "same")
    canonical = _payload("spec", "a" * 40, "same")
    payloads = [
        duplicate,
        canonical,
        _payload("spec", "c" * 40, "short"),
        _payload("spec", "d" * 40, "longer"),
        _payload("spec", "e" * 40, "longest-value"),
    ]

    selection = qwen_probe.select_extremes(list(reversed(payloads)))["spec"]

    assert selection["duplicate_count"] == 1
    assert selection["duplicate_hashes"] == [duplicate.prompt_sha256]
    assert selection["shortest"].capsule_sha == "a" * 40


def test_fixed_panel_has_nine_payloads_repeated_exactly_three_times():
    panel = qwen_probe.build_fixed_panel(_all_payloads())

    assert len(panel) == 27
    assert [item.repetition for item in panel].count(1) == 9
    assert [item.repetition for item in panel].count(2) == 9
    assert [item.repetition for item in panel].count(3) == 9
    assert [item.slot for item in panel[:3]] == ["shortest", "lower_median", "longest"]
    assert len({(item.family, item.prompt_sha256) for item in panel}) == 9
    assert all(item.source == qwen_probe.PILOT_SOURCE_LABEL for item in panel)


def test_panel_persistence_is_exclusive_and_contains_hash_and_provenance(tmp_path):
    panel = qwen_probe.build_fixed_panel(_all_payloads())
    path = tmp_path / "selected.json"

    qwen_probe.persist_panel(path, panel)
    before = path.read_bytes()
    payload = json.loads(before)

    assert payload["schema_version"] == 1
    assert len(payload["panel"]) == 27
    assert all(row["prompt_sha256"] for row in payload["panel"])
    assert all(row["capsule_sha"] and row["source"] for row in payload["panel"])
    qwen_probe.persist_panel(path, panel)
    assert path.read_bytes() == before

    altered = list(panel)
    altered[0] = qwen_probe.PanelItem(
        payload=qwen_probe.PromptPayload(
            family=altered[0].family,
            capsule_sha=altered[0].capsule_sha,
            prompt=altered[0].prompt,
            sample_index=2,
        ),
        slot=altered[0].slot,
        repetition=altered[0].repetition,
    )
    with pytest.raises(qwen_probe.ImmutablePanelError):
        qwen_probe.persist_panel(path, altered)


def test_context_budget_uses_injected_tokenizer_and_fails_before_provider(tmp_path):
    provider = _Provider(tmp_path)
    payloads = _all_payloads()

    with pytest.raises(qwen_probe.ContextBudgetError, match="context budget"):
        qwen_probe.run_concurrency(
            payloads,
            levels=[1],
            provider=provider,
            tokenizer=lambda prompt: 90,
            max_model_length=100,
            max_output_tokens=11,
            experiment_id="qwen-probe",
            output_root=tmp_path / "inference",
        )

    assert provider.calls == []


def test_context_budget_missing_tokenizer_fails_before_provider(tmp_path):
    provider = _Provider(tmp_path)

    with pytest.raises(qwen_probe.ContextBudgetError, match="real or injected tokenizer"):
        qwen_probe.run_concurrency(
            _all_payloads(),
            levels=[1],
            provider=provider,
            tokenizer=None,
            max_model_length=100,
            max_output_tokens=10,
            experiment_id="qwen-probe",
            output_root=tmp_path / "inference",
        )

    assert provider.calls == []


def _require_qwen_interface(name):
    interface = getattr(qwen_probe, name, None)
    if interface is None:
        pytest.fail(f"production interface qwen_probe.{name} is absent", pytrace=False)
    return interface


def _recipe(name):
    return inference.load_recipe(
        Path(__file__).resolve().parents[1] / "recipes" / name
    )


def _tokenizer_identity_sha_for_hashes(nonthinking_hash, thinking_hash):
    identity = {
        "model_repository": "Qwen/Qwen3.8-27B",
        "model_revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
        "served_model_alias": "benchme-qwen3.8-27b-bf16",
        "engine_name": "vLLM",
        "engine_version": "0.27.1",
        "engine_commit": "6e448d0ea9bf3d88d898b65449ca6dc2aec170ac",
        "tokenize_endpoint": "/tokenize",
        "recipe_canonical_sha256_nonthinking": nonthinking_hash,
        "recipe_canonical_sha256_thinking": thinking_hash,
        "add_special_tokens": False,
        "chat_template_applied": True,
    }
    return hashlib.sha256(
        json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _tokenizer_identity_sha(nonthinking, thinking):
    return _tokenizer_identity_sha_for_hashes(
        nonthinking.recipe_hash,
        thinking.recipe_hash,
    )


def _loader_artifact(payloads, nonthinking, thinking, *, tokenizer_sha256=None):
    identities = [
        {"family": payload.family, "prompt_sha256": payload.prompt_sha256}
        for payload in payloads
    ]
    identities.sort(key=lambda row: (qwen_probe.FAMILIES.index(row["family"]), row["prompt_sha256"]))
    artifact = {
        "schema_version": 1,
        "created_utc": "2026-08-20T00:00:00Z",
        "endpoint_identity": {
            "model_repository": "Qwen/Qwen3.8-27B",
            "model_revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
            "served_model_alias": "benchme-qwen3.8-27b-bf16",
            "vllm_version": "0.27.1",
            "vllm_commit": "6e448d0ea9bf3d88d898b65449ca6dc2aec170ac",
        },
        "tokenizer": {
            "repository": "Qwen/Qwen3.8-27B",
            "revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
            "sha256": tokenizer_sha256 or _tokenizer_identity_sha(nonthinking, thinking),
        },
        "maps": {},
    }
    for recipe, mode in ((nonthinking, False), (thinking, True)):
        artifact["maps"]["thinking" if mode else "nonthinking"] = {
            "recipe_canonical_sha256": recipe.recipe_hash,
            "chat_template": {"enable_thinking": mode, "add_generation_prompt": True},
            "eligible_prompt_identities": identities,
            "counts": {payload.prompt_sha256: 65_536 for payload in payloads},
        }
    return artifact


def test_longest_payloads_by_family_requires_three_deduplicated_family_extremes():
    """Catches the missing three-family selector replacing the old one-payload probe."""
    select = _require_qwen_interface("longest_payloads_by_family")

    duplicate = _payload("spec", "a" * 40, "longest payload")
    payloads = [
        duplicate,
        _payload("spec", "b" * 40, "longest payload"),
        _payload("spec", "c" * 40, "short"),
        _payload("semantic", "d" * 40, "semantic longest"),
        _payload("semantic", "e" * 40, "semantic short"),
        _payload("alternate", "f" * 40, "alternate longest"),
        _payload("alternate", "g" * 40, "alternate short"),
    ]

    selected = select(list(reversed(payloads)))

    assert [payload.family for payload in selected] == list(qwen_probe.FAMILIES)
    assert [payload.prompt for payload in selected] == [
        "longest payload",
        "semantic longest",
        "alternate longest",
    ]


def test_longest_context_gates_all_eligible_payloads_before_any_provider_call(tmp_path):
    """Catches the old run_longest behavior that tokenizes only its selected prompt."""
    provider = _Provider(tmp_path)
    blocked_sha = _all_payloads()[0].prompt_sha256

    def tokenizer(prompt):
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        return 95 if digest == blocked_sha else 1

    with pytest.raises(qwen_probe.ContextBudgetError, match=blocked_sha):
        qwen_probe.run_longest(
            _all_payloads(),
            provider=provider,
            tokenizer=tokenizer,
            max_model_length=100,
            max_output_tokens=10,
            experiment_id="qwen-probe",
            output_root=tmp_path / "inference",
        )

    assert provider.calls == []


def test_loader_selects_exact_recipe_map_and_accepts_context_budget_boundary(tmp_path):
    """Catches the missing exact-hash loader and all-identity boundary gate."""
    loader = _require_qwen_interface("load_tokenizer_counts")
    enforce = _require_qwen_interface("enforce_all_context_budgets")
    nonthinking = _recipe("qwen3.8-27b-bf16-nonthinking.json")
    thinking = _recipe("qwen3.8-27b-bf16-thinking.json")
    payloads = tuple(_all_payloads())
    artifact = _loader_artifact(payloads, nonthinking, thinking)
    path = tmp_path / "counts.json"
    path.write_text(json.dumps(artifact), encoding="utf-8")

    tokenizer = loader(path, recipe=nonthinking, payloads=payloads)
    counts = enforce(
        payloads,
        tokenizer=tokenizer,
        max_output_tokens=65_536,
        server_max_model_length=131_072,
    )

    assert set(counts) == {payload.prompt_sha256 for payload in payloads}
    assert set(counts.values()) == {65_536}


def test_loader_rejects_shape_valid_but_wrong_tokenizer_identity_hash(tmp_path):
    loader = _require_qwen_interface("load_tokenizer_counts")
    nonthinking = _recipe("qwen3.8-27b-bf16-nonthinking.json")
    thinking = _recipe("qwen3.8-27b-bf16-thinking.json")
    payloads = tuple(_all_payloads())
    artifact = _loader_artifact(
        payloads,
        nonthinking,
        thinking,
        tokenizer_sha256="f" * 64,
    )
    path = tmp_path / "counts-wrong-tokenizer-hash.json"
    path.write_text(json.dumps(artifact), encoding="utf-8")

    with pytest.raises(qwen_probe.ProbeError, match="tokenizer.sha256"):
        loader(path, recipe=nonthinking, payloads=payloads)


def test_loader_rejects_self_consistent_wrong_nonselected_recipe_hash(tmp_path):
    loader = _require_qwen_interface("load_tokenizer_counts")
    nonthinking = _recipe("qwen3.8-27b-bf16-nonthinking.json")
    thinking = _recipe("qwen3.8-27b-bf16-thinking.json")
    payloads = tuple(_all_payloads())
    wrong_thinking_hash = "a" * 64
    artifact = _loader_artifact(payloads, nonthinking, thinking)
    artifact["maps"]["thinking"]["recipe_canonical_sha256"] = wrong_thinking_hash
    artifact["tokenizer"]["sha256"] = _tokenizer_identity_sha_for_hashes(
        nonthinking.recipe_hash,
        wrong_thinking_hash,
    )
    path = tmp_path / "counts-wrong-thinking-map-hash.json"
    path.write_text(json.dumps(artifact), encoding="utf-8")

    with pytest.raises(qwen_probe.ProbeError, match="maps.thinking.*recipe"):
        loader(path, recipe=nonthinking, payloads=payloads)


@pytest.mark.parametrize(
    ("provider_result", "expected_reason"),
    [
        (
            {
                "text": "",
                "outcome": "error",
                "failure": "error",
                "reason": "worker_exception:RuntimeError: crash",
                "finish_reason": "stop",
                "validation_ok": True,
            },
            "unexplained_error",
        ),
        (
            {
                "text": "{}",
                "outcome": "invalid",
                "failure": "invalid",
                "reason": "content rejected",
                "finish_reason": "stop",
                "validation_ok": True,
            },
            "invalid",
        ),
        (
            {
                "text": "",
                "outcome": "apparatus",
                "failure": "apparatus",
                "reason": "provider contract failure",
                "finish_reason": "stop",
                "validation_ok": True,
            },
            "apparatus",
        ),
        (
            {
                "text": "{}",
                "outcome": "completed",
                "failure": None,
                "reason": "content rejected",
                "finish_reason": "stop",
                "validation_ok": False,
            },
            "validation_failed",
        ),
        (
            {
                "text": "{}",
                "outcome": "completed",
                "failure": None,
                "reason": None,
                "finish_reason": "length",
                "validation_ok": True,
            },
            "finish_reason_not_stop",
        ),
    ],
)
def test_longest_persists_attempt_then_stops_before_remaining_families(
    tmp_path,
    provider_result,
    expected_reason,
):
    class ResultProvider(_Provider):
        def __call__(self, job):
            self.calls.append(job)
            selected = self.root / "inference" / "qwen-probe" / "probes"
            assert list(selected.rglob("selected.json")), "selection must exist before provider call"
            return dict(provider_result)

    provider = ResultProvider(tmp_path)
    result = qwen_probe.run_longest(
        _all_payloads(),
        provider=provider,
        tokenizer=lambda prompt: 1,
        max_model_length=100,
        max_output_tokens=10,
        experiment_id="qwen-probe",
        output_root=tmp_path / "inference",
    )

    assert [job.family for job in provider.calls] == ["spec"]
    assert result["stop"] == {
        "sequence": 0,
        "family": "spec",
        "request_id": provider.calls[0].request_id,
        "reason": expected_reason,
        "outcome": provider_result.get("outcome") or "unknown",
        "failure": provider_result.get("failure") or "unknown",
        "finish_reason": provider_result.get("finish_reason") or "unknown",
    }
    selected = json.loads(Path(result["selected_panel"]).read_text(encoding="utf-8"))
    assert [row["family"] for row in selected["panel"]] == list(qwen_probe.FAMILIES)
    calls_path = (
        tmp_path
        / "inference"
        / "qwen-probe"
        / "runs"
        / result["run_id"]
        / "calls.jsonl"
    )
    rows = [json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1
    assert rows[0]["family"] == "spec"
    assert rows[0]["request_id"] == provider.calls[0].request_id


def test_longest_success_makes_three_calls_and_has_no_stop(tmp_path):
    provider = _Provider(tmp_path)

    result = qwen_probe.run_longest(
        _all_payloads(),
        provider=provider,
        tokenizer=lambda prompt: 1,
        max_model_length=100,
        max_output_tokens=10,
        experiment_id="qwen-probe",
        output_root=tmp_path / "inference",
    )

    assert [job.family for job in provider.calls] == list(qwen_probe.FAMILIES)
    assert result["stop"] is None
    assert result["outcomes"] == ["completed", "completed", "completed"]
    assert result["failures"] == [None, None, None]
    assert result["outcome"] == "completed"
    assert result["failure"] is None

    calls_path = (
        tmp_path
        / "inference"
        / "qwen-probe"
        / "runs"
        / result["run_id"]
        / "calls.jsonl"
    )
    rows = [json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 3
    assert all(row["outcome"] == "completed" for row in rows)
    assert all(row["failure"] is None for row in rows)

    probe = json.loads(Path(result["selected_panel"]).with_name("probe.json").read_text(encoding="utf-8"))
    assert probe["failures"] == [None, None, None]
    assert probe["failure"] is None


def test_longest_statusless_provider_uses_unknown_summary_but_persists_canonical_success(
    tmp_path,
):
    class MissingStatusProvider(_Provider):
        def __call__(self, job):
            self.calls.append(job)
            selected = self.root / "inference" / "qwen-probe" / "probes"
            assert list(selected.rglob("selected.json")), "selection must exist before provider call"
            return {
                "text": "{}",
                "finish_reason": "stop",
                "validation_ok": True,
                "elapsed_ms": 1.0,
            }

    provider = MissingStatusProvider(tmp_path)
    result = qwen_probe.run_longest(
        _all_payloads(),
        provider=provider,
        tokenizer=lambda prompt: 1,
        max_model_length=100,
        max_output_tokens=10,
        experiment_id="qwen-probe",
        output_root=tmp_path / "inference",
    )

    assert result["outcomes"] == ["unknown", "unknown", "unknown"]
    assert result["outcome"] == "unknown"
    assert result["failures"] == [None, None, None]
    assert result["failure"] is None
    calls_path = (
        tmp_path
        / "inference"
        / "qwen-probe"
        / "runs"
        / result["run_id"]
        / "calls.jsonl"
    )
    rows = [json.loads(line) for line in calls_path.read_text(encoding="utf-8").splitlines()]
    assert all(row["outcome"] == "completed" for row in rows)
    assert all(row["failure"] is None for row in rows)


@pytest.mark.parametrize(
    ("failures", "expected_failure"),
    [
        (("timeout", "timeout", "timeout"), "timeout"),
        (("first", None, "third"), "mixed"),
    ],
)
def test_longest_failure_summary_preserves_uniform_and_mixed_values(
    tmp_path,
    failures,
    expected_failure,
):
    class FailureProvider(_Provider):
        def __call__(self, job):
            self.calls.append(job)
            result = _completed_result(job)
            result["failure"] = failures[job.sequence]
            return result

    result = qwen_probe.run_longest(
        _all_payloads(),
        provider=FailureProvider(tmp_path),
        tokenizer=lambda prompt: 1,
        max_model_length=100,
        max_output_tokens=10,
        experiment_id="qwen-probe",
        output_root=tmp_path / "inference",
    )

    assert result["failures"] == list(failures)
    assert result["failure"] == expected_failure


class _RecipeSetArtifactOpener:
    def __init__(self):
        self.calls = []

    def __call__(self, request, timeout=None):
        body = json.loads(request.data.decode("utf-8")) if request.data else None
        self.calls.append((request.full_url, body))
        if request.full_url.endswith("/version"):
            return type("Response", (), {
                "status": 200,
                "read": lambda self: b'{"version":"0.27.1"}',
                "__enter__": lambda self: self,
                "__exit__": lambda self, *_args: False,
            })()
        if request.full_url.endswith("/v1/models"):
            return type("Response", (), {
                "status": 200,
                "read": lambda self: b'{"data":[{"id":"benchme-qwen3.8-27b-bf16","root":"Qwen/Qwen3.8-27B","max_model_len":131072}]}',
                "__enter__": lambda self: self,
                "__exit__": lambda self, *_args: False,
            })()
        assert request.full_url.endswith("/tokenize")
        return type("Response", (), {
            "status": 200,
            "read": lambda self: b'{"count":1,"tokens":[0]}',
            "__enter__": lambda self: self,
            "__exit__": lambda self, *_args: False,
        })()


def _v2_loader_recipes():
    recipes_root = Path(__file__).resolve().parents[1] / "recipes"
    return dict(
        zip(
            V2_PROFILE_ORDER,
            (
                inference.load_recipe(recipes_root / filename)
                for filename in V2_RECIPE_FILES
            ),
        )
    )


def _v2_loader_payloads():
    return tuple(
        _family_payloads(family)[0]
        for family in qwen_probe.FAMILIES
    )


def _write_valid_v2_loader_artifact(tmp_path):
    output = tmp_path / "counts-v2.json"
    qwen_tokenizer_counts.create_recipe_set_artifact(
        payloads=_v2_loader_payloads(),
        recipes=_v2_loader_recipes(),
        base_url="http://127.0.0.1:18000/v1",
        engine_commit="6e448d0ea9bf3d88d898b65449ca6dc2aec170ac",
        output_path=output,
        clock=lambda: datetime(2026, 8, 20, tzinfo=timezone.utc),
        opener=_RecipeSetArtifactOpener(),
    )
    return output


def _load_v2_counts(path, recipes=None, payloads=None):
    loader = _require_qwen_interface("load_recipe_set_tokenizer_counts")
    return loader(
        path,
        recipes=_v2_loader_recipes() if recipes is None else recipes,
        payloads=_v2_loader_payloads() if payloads is None else payloads,
    )


def test_v2_recipe_tokenizer_resolver_loads_actual_miner_recipe_path(tmp_path):
    artifact_path = _write_valid_v2_loader_artifact(tmp_path)
    recipe_path = Path(__file__).resolve().parents[1] / "recipes" / V2_RECIPE_FILES[0]
    recipe = inference.load_recipe(recipe_path)

    tokenizer = qwen_probe._load_recipe_tokenizer(
        artifact_path,
        recipe=recipe,
        payloads=_v2_loader_payloads(),
    )

    assert tokenizer(_v2_loader_payloads()[0].prompt) == 1


def test_recipe_set_loader_returns_exactly_ordered_profile_callables(tmp_path):
    path = _write_valid_v2_loader_artifact(tmp_path)

    loaded = _load_v2_counts(path)

    assert list(loaded) == list(V2_PROFILE_ORDER)
    assert set(loaded) == set(V2_PROFILE_ORDER)
    assert all(callable(counter) for counter in loaded.values())
    assert all(counter(_v2_loader_payloads()[0].prompt) == 1 for counter in loaded.values())


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("unknown_profile", "unknown profile"),
        ("duplicate_recipe_hash", "unique recipe hashes"),
        ("mismatched_system_hash", "system instruction"),
        ("wrong_chat_kwargs", "booleans"),
        ("wrong_endpoint", "endpoint identity"),
        ("non_exact_recipe_set", "exact recipe set"),
        ("malformed_counts", "non-negative integers"),
    ],
)
def test_recipe_set_loader_rejects_mismatch_categories(tmp_path, mutation, message):
    path = _write_valid_v2_loader_artifact(tmp_path)
    artifact = json.loads(path.read_text(encoding="utf-8"))
    if mutation == "unknown_profile":
        artifact["maps"]["unknown-v2"] = dict(artifact["maps"][V2_PROFILE_ORDER[0]])
    elif mutation == "duplicate_recipe_hash":
        artifact["maps"][V2_PROFILE_ORDER[-1]]["recipe_canonical_sha256"] = artifact[
            "maps"
        ][V2_PROFILE_ORDER[0]]["recipe_canonical_sha256"]
    elif mutation == "mismatched_system_hash":
        artifact["maps"][V2_PROFILE_ORDER[1]]["message_template"][
            "system_instruction_sha256"
        ] = "0" * 64
    elif mutation == "wrong_chat_kwargs":
        artifact["maps"][V2_PROFILE_ORDER[0]]["chat_template_kwargs"]["enable_thinking"] = 1
    elif mutation == "wrong_endpoint":
        artifact["endpoint_identity"]["vllm_commit"] = "0" * 40
    elif mutation == "non_exact_recipe_set":
        del artifact["maps"][V2_PROFILE_ORDER[-1]]
    elif mutation == "malformed_counts":
        digest = next(iter(artifact["maps"][V2_PROFILE_ORDER[0]]["counts"]))
        artifact["maps"][V2_PROFILE_ORDER[0]]["counts"][digest] = True
    path.write_text(json.dumps(artifact), encoding="utf-8")

    with pytest.raises(qwen_probe.ProbeError, match=message):
        _load_v2_counts(path)


def test_recipe_set_loader_rejects_missing_loaded_recipe_map(tmp_path):
    path = _write_valid_v2_loader_artifact(tmp_path)
    recipes = _v2_loader_recipes()
    recipes.pop(V2_PROFILE_ORDER[-1])

    with pytest.raises(qwen_probe.ProbeError, match="missing recipe"):
        _load_v2_counts(path, recipes=recipes)


@pytest.mark.parametrize("profile_id", V2_PROFILE_ORDER)
def test_recipe_set_loader_context_gate_reserves_65536_output_tokens(tmp_path, profile_id):
    path = _write_valid_v2_loader_artifact(tmp_path)
    artifact = json.loads(path.read_text(encoding="utf-8"))
    digest = _v2_loader_payloads()[0].prompt_sha256
    artifact["maps"][profile_id]["counts"][digest] = 65_537
    path.write_text(json.dumps(artifact), encoding="utf-8")
    with pytest.raises(qwen_probe.ContextBudgetError, match="context budget"):
        _load_v2_counts(path)


@pytest.mark.parametrize(("stop", "expected_exit"), [(None, 0), ({"reason": "invalid"}, 1)])
def test_main_longest_exit_code_reflects_structured_stop(
    monkeypatch,
    capsys,
    stop,
    expected_exit,
):
    payloads = tuple(_all_payloads())
    recipe = _recipe("qwen3.8-27b-bf16-nonthinking.json")
    monkeypatch.setattr(qwen_probe, "_pilot_payloads", lambda *args: payloads)
    monkeypatch.setattr(qwen_probe.inference, "load_recipe", lambda path: recipe)
    monkeypatch.setattr(
        qwen_probe,
        "load_tokenizer_counts",
        lambda *args, **kwargs: (lambda prompt: 1),
    )
    monkeypatch.setattr(qwen_probe, "_runtime_provider", lambda path: object())
    monkeypatch.setattr(
        qwen_probe,
        "run_longest",
        lambda *args, **kwargs: {"schema_version": 1, "stop": stop},
    )

    exit_code = qwen_probe.main(
        [
            "longest",
            "--recipe",
            "recipe.json",
            "--experiment-id",
            "qwen-probe",
            "--alternate-specs",
            "alternate.json",
            "--tokenizer-counts",
            "counts.json",
        ]
    )

    assert exit_code == expected_exit
    assert json.loads(capsys.readouterr().out)["stop"] == stop


def test_runtime_provider_passes_environment_value_as_base_url(monkeypatch):
    recipe = _recipe("qwen3.8-27b-bf16-nonthinking.json")
    captured = {}

    class CapturingClient:
        def __init__(self, received_recipe, **kwargs):
            captured["recipe"] = received_recipe
            captured["kwargs"] = kwargs

    monkeypatch.setattr(qwen_probe.inference, "load_recipe", lambda _path: recipe)
    monkeypatch.setenv("BENCHME_QWEN_BASE_URL", "http://qwen.test/v1")
    monkeypatch.setattr(qwen, "QwenClient", CapturingClient)

    client = qwen_probe._runtime_provider("recipe.json")

    assert isinstance(client, CapturingClient)
    assert captured == {
        "recipe": recipe,
        "kwargs": {"base_url": "http://qwen.test/v1"},
    }


def test_longest_run_records_provider_endpoint_and_redacts_raw_base_url(tmp_path):
    provider = _Provider(tmp_path)
    provider.endpoint = "https://user:secret@qwen.test/v1/chat/completions"

    result = qwen_probe.run_longest(
        _all_payloads(),
        provider=provider,
        tokenizer=lambda prompt: 1,
        max_model_length=100,
        max_output_tokens=10,
        experiment_id="qwen-probe-endpoint",
        output_root=tmp_path / "inference",
        base_url="https://user:secret@qwen.test/v1/",
    )

    run_json = (
        tmp_path
        / "inference"
        / "qwen-probe-endpoint"
        / "runs"
        / result["run_id"]
        / "run.json"
    )
    serialized = run_json.read_bytes()
    assert b"user:secret" not in serialized
    assert b"secret" not in serialized
    record = json.loads(serialized)
    assert set(record) == {
        "schema_version",
        "experiment_id",
        "run_id",
        "probe",
        "started_at",
        "ended_at",
        "requested_jobs",
        "instance_price_usd_per_hour",
        "command_args",
        "server",
    }
    assert record["schema_version"] == 1
    assert record["probe"] == "longest"
    assert record["server"]["endpoint"] == "https://qwen.test/v1/chat/completions"
    assert record["server"]["base_url"] == "https://qwen.test/v1/"
    assert Path(result["selected_panel"]).parent.name.startswith("longest-")


def test_probe_run_records_unknown_provider_endpoint_as_null_without_guessing(tmp_path):
    provider = _Provider(tmp_path)

    result = qwen_probe.run_longest(
        _all_payloads(),
        provider=provider,
        tokenizer=lambda prompt: 1,
        max_model_length=100,
        max_output_tokens=10,
        experiment_id="qwen-probe-unknown-endpoint",
        output_root=tmp_path / "inference",
    )

    run_json = (
        tmp_path
        / "inference"
        / "qwen-probe-unknown-endpoint"
        / "runs"
        / result["run_id"]
        / "run.json"
    )
    record = json.loads(run_json.read_bytes())
    assert record["server"]["endpoint"] is None
    assert "base_url" not in record["server"]


def test_make_probe_store_requires_keyword_only_probe_kind():
    parameter = inspect.signature(qwen_probe._make_probe_store).parameters["probe_kind"]

    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default is inspect.Parameter.empty


def test_invalid_probe_kind_is_rejected_before_output_root_creation(tmp_path):
    output_root = tmp_path / "not-created"

    with pytest.raises(qwen_probe.ProbeError, match="probe_kind"):
        qwen_probe._make_probe_store(
            "qwen-probe",
            output_root,
            probe_kind="invalid",
        )

    assert not output_root.exists()


def test_concurrency_accepts_only_approved_levels_and_runs_27_logical_requests(tmp_path):
    provider = _Provider(tmp_path)
    result = qwen_probe.run_concurrency(
        _all_payloads(),
        levels=[1],
        provider=provider,
        tokenizer=lambda prompt: 1,
        max_model_length=100,
        max_output_tokens=10,
        experiment_id="qwen-probe",
        output_root=tmp_path / "inference",
    )

    assert len(provider.calls) == 27
    assert result["levels"][0]["concurrency"] == 1
    assert result["levels"][0]["logical_requests"] == 27
    assert len({job.request_id for job in provider.calls}) == 27
    assert not (tmp_path / "inference" / "qwen-probe" / "patches").exists()
    assert not (tmp_path / "inference" / "qwen-probe" / "specs").exists()
    run_json = Path(result["selected_panel"]).parents[2] / "runs" / result["run_id"] / "run.json"
    record = json.loads(run_json.read_text(encoding="utf-8"))
    assert set(record) == {
        "schema_version",
        "experiment_id",
        "run_id",
        "probe",
        "started_at",
        "ended_at",
        "requested_jobs",
        "instance_price_usd_per_hour",
        "command_args",
        "server",
    }
    assert record["schema_version"] == 1
    assert record["probe"] == "concurrency"
    assert Path(result["selected_panel"]).parent.name.startswith("concurrency-")
    with pytest.raises(ValueError, match="1, 2, 4, 8"):
        qwen_probe.validate_levels([1, 3])


def test_ramp_stops_on_oom_and_does_not_attempt_higher_levels(tmp_path):
    provider = _Provider(tmp_path, fail_at=2)

    result = qwen_probe.run_concurrency(
        _all_payloads(),
        levels=[1, 2, 4],
        provider=provider,
        tokenizer=lambda prompt: 1,
        max_model_length=100,
        max_output_tokens=10,
        experiment_id="qwen-probe",
        output_root=tmp_path / "inference",
    )

    assert [level["concurrency"] for level in result["levels"]] == [1, 2]
    assert result["stop"]["reason"] == "oom"
    assert {job.level for job in provider.calls} == {1, 2}


def test_ramp_stops_when_p95_exceeds_three_times_c1(tmp_path):
    provider = _Provider(tmp_path, elapsed_by_level={1: 10.0, 2: 40.0, 4: 1.0})

    result = qwen_probe.run_concurrency(
        _all_payloads(),
        levels=[1, 2, 4],
        provider=provider,
        tokenizer=lambda prompt: 1,
        max_model_length=100,
        max_output_tokens=10,
        experiment_id="qwen-probe",
        output_root=tmp_path / "inference",
    )

    assert [level["concurrency"] for level in result["levels"]] == [1, 2]
    assert result["stop"]["reason"] == "p95_above_3x_c1"
    assert {job.level for job in provider.calls} == {1, 2}


def test_provider_exception_is_recorded_as_unexplained_stop(tmp_path):
    class RaisingProvider(_Provider):
        def __call__(self, job):
            self.calls.append(job)
            if job.level == 2:
                raise RuntimeError("unexpected server behavior")
            return _completed_result(job)

    provider = RaisingProvider(tmp_path)
    result = qwen_probe.run_concurrency(
        _all_payloads(),
        levels=[1, 2, 4],
        provider=provider,
        tokenizer=lambda prompt: 1,
        max_model_length=100,
        max_output_tokens=10,
        experiment_id="qwen-probe",
        output_root=tmp_path / "inference",
    )

    assert [level["concurrency"] for level in result["levels"]] == [1, 2]
    assert result["stop"]["reason"] == "unexplained_error"


def test_pilot_boundary_rejects_holdout_and_census_payloads():
    with pytest.raises(ValueError, match="30-capsule pilot"):
        qwen_probe.ensure_pilot_payloads(
            [_payload("spec", "a" * 40, "x", source="holdout")]
        )


def test_pilot_payloads_delegates_to_canonical_frozen_population(monkeypatch):
    expected = (_payload("spec", "a" * 40, "delegated"),)
    calls = []

    def derive(capsules_path, alternate_specs_path):
        calls.append((capsules_path, alternate_specs_path))
        return expected

    monkeypatch.setattr(qwen_tokenizer_counts, "derive_eligible_payloads", derive)

    actual = qwen_probe._pilot_payloads(
        qwen_probe.PILOT_CAPSULES_PATH,
        qwen_tokenizer_counts.DEFAULT_ALTERNATE_PATH,
    )

    assert actual is expected
    assert calls == [
        (qwen_probe.PILOT_CAPSULES_PATH, qwen_tokenizer_counts.DEFAULT_ALTERNATE_PATH)
    ]


def test_frozen_population_matches_canonical_payloads_and_identity_counts():
    canonical = qwen_tokenizer_counts.derive_eligible_payloads(
        qwen_tokenizer_counts.DEFAULT_PILOT_PATH,
        qwen_tokenizer_counts.DEFAULT_ALTERNATE_PATH,
    )
    routed = qwen_probe._pilot_payloads(
        qwen_probe.PILOT_CAPSULES_PATH,
        qwen_tokenizer_counts.DEFAULT_ALTERNATE_PATH,
    )

    def identity(payload):
        provenance = json.dumps(
            payload.provenance or {},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return (
            payload.family,
            payload.capsule_sha,
            payload.prompt.encode("utf-8"),
            payload.prompt_sha256,
            payload.source,
            payload.sample_index,
            provenance,
        )

    assert tuple(identity(payload) for payload in routed) == tuple(
        identity(payload) for payload in canonical
    )
    assert len(routed) == 186
    assert {family: sum(payload.family == family for payload in routed) for family in qwen_probe.FAMILIES} == {
        "spec": 30,
        "semantic": 120,
        "alternate": 36,
    }
    assert len({(payload.family, payload.prompt_sha256) for payload in routed}) == 168


def test_synthetic_round_trip_uses_only_generated_strings_and_hard_json_characters():
    rows = qwen_probe.synthetic_round_trips()

    assert rows
    assert all(row["source"] == "synthetic" for row in rows)
    assert {row["family"] for row in rows} == {"spec", "semantic", "alternate"}
    assert all(row["validation_ok"] is True for row in rows)
    combined = json.dumps(rows, ensure_ascii=False)
    for value in ("é", '"', "\\", "```"):
        assert value in combined
    for row in rows:
        assert json.loads(row["encoded"]) == row["value"]


def test_cli_parser_exposes_complete_reviewed_probe_subcommands():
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


def test_select_cli_requires_explicit_selection_transaction_id_and_root():
    parser = qwen_probe.build_parser()
    args = parser.parse_args(
        [
            "select",
            "--diagnostic", "diagnostic.json",
            "--profile-id", "thinking-xhigh-baseline-v2",
            "--recipe", "recipe.json",
            "--selection-experiment-id", "selection-v1",
            "--selection-output-root", "out",
        ]
    )
    assert args.selection_experiment_id == "selection-v1"
    assert args.selection_output_root == "out"
    with pytest.raises(SystemExit):
        parser.parse_args(
            [
                "select",
                "--diagnostic", "diagnostic.json",
                "--profile-id", "thinking-xhigh-baseline-v2",
                "--recipe", "recipe.json",
            ]
        )


def test_synthetic_cli_is_a_no_call_fixture_and_emits_utf8_json():
    process = subprocess.run(
        [sys.executable, str(Path(qwen_probe.__file__)), "synthetic"],
        capture_output=True,
        text=False,
        check=False,
    )

    assert process.returncode == 0
    output = json.loads(process.stdout.decode("utf-8"))
    assert output["round_trips"]
    assert any("☃" in json.dumps(row["value"], ensure_ascii=False) for row in output["round_trips"])


def test_script_longest_loads_committed_artifact_and_gates_before_missing_endpoint(tmp_path):
    """Script mode must reach the provider boundary without writing or calling it."""
    miner_root = Path(qwen_probe.__file__).resolve().parent
    root = miner_root.parent
    command = [
        sys.executable,
        str(miner_root / "qwen_probe.py"),
        "longest",
        "--recipe",
        str(miner_root / "recipes" / "qwen3.8-27b-bf16-nonthinking.json"),
        "--experiment-id",
        "qwen38-longest-nonthinking-v2",
        "--capsules",
        str(root / "docs/miner/2026-08-15-pilot-capsules.json"),
        "--alternate-specs",
        str(root / "docs/miner/2026-08-19-qwen-paired-alternate-specs.json"),
        "--tokenizer-counts",
        str(root / "docs/miner/2026-08-20-qwen-tokenizer-counts.json"),
        "--output-root",
        str(tmp_path / "inference"),
    ]
    environment = os.environ.copy()
    environment.pop("BENCHME_QWEN_BASE_URL", None)

    process = subprocess.run(
        command,
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert process.returncode == 1
    assert "Qwen endpoint environment variable BENCHME_QWEN_BASE_URL is missing" in process.stderr
    assert "PromptPayload" not in process.stderr
    assert process.stdout == ""
    assert not (tmp_path / "inference").exists()
