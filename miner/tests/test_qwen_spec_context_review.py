from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess

import pytest

from miner import deepseek_harness, generate, inference, qwen
from miner.qwen_spec_context import (
    ALTERNATE_EXPERIMENT_ID,
    CONTEXT_LIMITS,
    SPEC_INPUT_EXPERIMENT_ID,
    TOKENIZER_ARTIFACT_SHA256,
    TOKENIZER_IDENTITY,
    ContextOverflow,
    TokenizerMismatch,
    build_bounded_spec_context_from_bundle,
    build_git_bound_source_bundle,
    GitBoundSourceBundle,
    count_pinned_qwen_tokens,
    introduced_symbols_v2_from_sources,
    load_verified_v4_freeze,
    spec_leaks_v2_from_sources,
    verify_source_diff_replay,
)


def test_active_v5_experiment_pair_replaces_historical_v4_pair():
    assert SPEC_INPUT_EXPERIMENT_ID == "qwen38-task5-alternate-bounded-read-spec-input-v5"
    assert ALTERNATE_EXPERIMENT_ID == "qwen38-task5-alternate-bounded-read-3case-v5"


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def _git_fixture(tmp_path: Path, paths: tuple[str, ...] = ("pkg/target.py",)):
    repo = tmp_path / "source-repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "benchme@example.invalid")
    _git(repo, "config", "user.name", "BenchMe")
    for index, path in enumerate(paths, 1):
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"def target_{index}():\n    return {index}\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "parent")
    parent = _git(repo, "rev-parse", "HEAD")
    for index, path in enumerate(paths, 1):
        target = repo / path
        target.write_text(f"def target_{index}():\n    return {index + 1}\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "child")
    child = _git(repo, "rev-parse", "HEAD")
    capsule = {
        "sha": child,
        "parent": parent,
        "subject": "Frozen source behavior change",
        "source_files": list(paths),
    }
    return repo, capsule


class StrictTokenizer:
    benchme_tokenizer_identity = dict(TOKENIZER_IDENTITY)
    benchme_tokenizer_artifact_sha256 = TOKENIZER_ARTIFACT_SHA256
    chat_template = "<|im_start|>{{ messages }}<|im_end|>"

    def __init__(self):
        self.calls = []

    def apply_chat_template(self, messages, *, tokenize, add_generation_prompt, enable_thinking):
        self.calls.append((messages, tokenize, add_generation_prompt, enable_thinking))
        return [11, 22, 33]


def _tokenizer_attestation(tokenizer):
    return {
        "identity": dict(TOKENIZER_IDENTITY),
        "artifact_sha256": TOKENIZER_ARTIFACT_SHA256,
        "revision": TOKENIZER_IDENTITY["model_revision"],
        "chat_template_sha256": hashlib.sha256(tokenizer.chat_template.encode("utf-8")).hexdigest(),
    }


def test_git_bound_bundle_replays_exact_parent_to_child_and_rejects_tampered_hunks(tmp_path):
    paths = ("pkg/target.py", "pkg/helper.py")
    repo, capsule = _git_fixture(tmp_path, paths)
    bundle = build_git_bound_source_bundle(repo, capsule)
    assert bundle.capsule_sha256 == capsule["sha"]
    assert bundle.parent_sha256 == capsule["parent"]
    assert set(bundle.parent_file_sha256) == set(paths)
    assert set(bundle.child_file_sha256) == set(paths)
    assert verify_source_diff_replay(bundle) is True
    with pytest.raises(ValueError, match="header|hunk|replay|body"):
        verify_source_diff_replay(bundle, diff_override=bundle.source_diff.replace("+    return 2", "+    return 99", 1))
    with pytest.raises(ValueError, match="count|hunk|replay"):
        verify_source_diff_replay(bundle, diff_override=bundle.source_diff.replace(",2 +", ",99 +", 1))


def test_context_rejects_more_than_eight_changed_paths_before_tokenization(tmp_path):
    paths = tuple(f"pkg/file_{index}.py" for index in range(9))
    repo, capsule = _git_fixture(tmp_path, paths)
    bundle = build_git_bound_source_bundle(repo, capsule)
    tokenizer = StrictTokenizer()
    with pytest.raises(ContextOverflow, match="8|paths"):
        build_bounded_spec_context_from_bundle(
            bundle,
            tokenizer=tokenizer,
            tokenizer_attestation=_tokenizer_attestation(tokenizer),
        )
    assert tokenizer.calls == []


def test_bundle_context_preserves_exact_bound_source_diff_hash(tmp_path):
    repo, capsule = _git_fixture(tmp_path)
    bundle = build_git_bound_source_bundle(repo, capsule)
    tokenizer = StrictTokenizer()
    context = build_bounded_spec_context_from_bundle(
        bundle,
        tokenizer=tokenizer,
        tokenizer_attestation=_tokenizer_attestation(tokenizer),
    )
    assert hashlib.sha256(context.canonical_reference_diff.encode("utf-8")).hexdigest() == bundle.source_diff_sha256


def test_bundle_context_preserves_hunk_function_header_in_bound_diff_hash():
    parent = b"def target():\n    return 1\n"
    child = b"def target():\n    return 2\n"
    diff = """--- a/pkg/target.py
+++ b/pkg/target.py
@@ -1,2 +1,2 @@ def target():
 def target():
-    return 1
+    return 2
"""
    bundle = GitBoundSourceBundle(
        capsule_sha256="a" * 40,
        parent_sha256="b" * 40,
        child_sha256="a" * 40,
        subject="Frozen source behavior change",
        source_paths=("pkg/target.py",),
        parent_sources={"pkg/target.py": parent},
        child_sources={"pkg/target.py": child},
        parent_file_sha256={"pkg/target.py": hashlib.sha256(parent).hexdigest()},
        child_file_sha256={"pkg/target.py": hashlib.sha256(child).hexdigest()},
        source_diff=diff,
        source_diff_sha256=hashlib.sha256(diff.encode("utf-8")).hexdigest(),
    )
    tokenizer = StrictTokenizer()
    context = build_bounded_spec_context_from_bundle(
        bundle,
        tokenizer=tokenizer,
        tokenizer_attestation=_tokenizer_attestation(tokenizer),
    )
    assert context.canonical_reference_diff == diff


def test_strict_tokenizer_uses_exact_provider_messages_and_rejects_api_fallbacks():
    recipe = inference.load_recipe(
        Path(generate.ROOT) / "recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json"
    )
    tokenizer = StrictTokenizer()
    result = count_pinned_qwen_tokens(
        tokenizer,
        recipe,
        "Describe the behavior.",
        tokenizer_attestation=_tokenizer_attestation(tokenizer),
    )
    assert result.token_ids == (11, 22, 33)
    assert result.token_count == 3
    assert result.messages == qwen.recipe_messages(recipe, "Describe the behavior.")
    assert tokenizer.calls == [(result.messages, True, True, False)]

    class WrongSignature(StrictTokenizer):
        def apply_chat_template(self, messages, *, tokenize, add_generation_prompt):
            return [1]

    with pytest.raises(TokenizerMismatch, match="chat_template|signature|enable_thinking"):
        count_pinned_qwen_tokens(
            WrongSignature(),
            recipe,
            "Describe the behavior.",
            tokenizer_attestation=_tokenizer_attestation(tokenizer),
        )


def test_lint_v2_compares_complete_source_ast_including_multiline_locals_imports_and_case():
    parent = {
        "pkg/mod.py": """import package\nfrom module import old_name\n\ndef f(value):\n    return value\n"""
    }
    child = {
        "pkg/mod.py": """import package as package_alias\nfrom module import old_name as importedAlias\n\ndef f(value):\n    pair = (first_value, second_value) = (1, 2)\n    if (walrusValue := value):\n        for loop_value in (1, 2):\n            with manager() as context_value:\n                try:\n                    [item_value for item_value in (loop_value,)]\n                except Exception as exception_value:\n                    pass\n    return value\n\nclass AddedClass:\n    pass\n\ndef added_function():\n    return 1\n"""
    }
    introduced = introduced_symbols_v2_from_sources(parent, child)
    assert {"package_alias", "importedAlias", "first_value", "second_value", "walrusValue", "loop_value", "context_value", "exception_value", "item_value", "AddedClass", "added_function"} <= set(introduced)
    assert "package" not in introduced
    assert "value" not in introduced
    assert spec_leaks_v2_from_sources(
        "The `importedAlias` and AddedClass are implementation details.", parent, child
    ) == ["AddedClass", "importedAlias"]
    assert spec_leaks_v2_from_sources(
        "Defaults and aliases are preserved during initialization; names and parameters remain stable.",
        {"pkg/mod.py": "default = 1\nname = 2\n"},
        {"pkg/mod.py": "default = 1\nname = 2\nnew_secret_func = 3\n"},
    ) == []


def test_v4_dispatch_requires_verified_persisted_context_before_provider_construction(monkeypatch):
    starts = []
    monkeypatch.setattr(generate, "_start_qwen_run", lambda *args, **kwargs: starts.append(args))
    with pytest.raises(ValueError, match="v4|freeze|context"):
        generate._run_qwen_generation(
            [],
            {},
            family="spec",
            resume=False,
            recipe=str(Path(generate.ROOT) / "recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json"),
            experiment_id=SPEC_INPUT_EXPERIMENT_ID,
            alternate_specs=None,
            capsules_path=None,
            jobs=2,
        )
    assert starts == []


def test_v4_freeze_loader_rejects_absent_or_mismatched_persisted_record(tmp_path):
    missing = tmp_path / "missing-freeze.json"
    with pytest.raises(ValueError, match="freeze|persisted|exist"):
        load_verified_v4_freeze(missing, experiment_id=ALTERNATE_EXPERIMENT_ID)
    tampered = tmp_path / "tampered-freeze.json"
    tampered.write_text(json.dumps({"schema_version": 1, "cases": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="schema|freeze|case"):
        load_verified_v4_freeze(tampered, experiment_id=ALTERNATE_EXPERIMENT_ID)


def test_dsh_rejects_generic_non_v4_or_unclean_handoff():
    generic = {
        "provider": "qwen",
        "task6_importable": False,
        "spec": "behavior",
        "unclear": False,
        "leaked": False,
    }
    with pytest.raises(ValueError, match="v4|lint|context|provenance"):
        deepseek_harness.validate_v4_spec_handoff(generic)
