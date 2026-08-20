import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import inference
import qwen_probe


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
            "sha256": "f" * 64,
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


def test_cli_parser_exposes_exact_three_probe_subcommands():
    parser = qwen_probe.build_parser()
    assert set(parser._subparsers._group_actions[0].choices) == {
        "synthetic",
        "longest",
        "concurrency",
    }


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
