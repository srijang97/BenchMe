from __future__ import annotations

import difflib
import hashlib
import json
from pathlib import Path

import pytest

from miner import generate, prompts
from miner.deepseek_harness import BOUNDED_READ_V4_EXPERIMENTS
from miner.qwen_spec_context import (
    CONTEXT_LIMITS,
    CONTEXT_VERSION,
    LINT_V2_VERSION,
    TOKENIZER_IDENTITY,
    TOKENIZER_SHA256,
    ContextOverflow,
    TokenizerMismatch,
    build_bounded_spec_context,
    build_v4_freeze_record,
    freeze_fresh_capsules,
    tokenizer_identity_sha256,
)


class LengthTokenizer:
    def __init__(self, divisor: int = 1):
        self.divisor = divisor

    def encode(self, prompt: str, add_special_tokens: bool = False):
        del add_special_tokens
        return list(range((len(prompt) + self.divisor - 1) // self.divisor))


def _diff(path: str, old: str, new: str) -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            n=3,
        )
    )


def test_lint_v2_keeps_v1_and_only_flags_exact_identifier_evidence():
    reference = """--- a/pkg/a.py
+++ b/pkg/a.py
@@ -1,3 +1,7 @@
 def old(value):
+    new_secret_func = value
+    __private_value = value
+    camelCaseValue = value
+    alias = value
     return value
"""
    assert prompts.spec_leaks("new_secret_func", reference) == ["new_secret_func"]
    assert prompts.spec_leaks_v2(
        "new_secret_func __private_value camelCaseValue alias", reference
    ) == ["__private_value", "camelCaseValue", "new_secret_func"]
    assert prompts.spec_leaks_v2("The aliases have defaults during initialization; parameters and names use signature __signature__.", reference) == []
    assert prompts.spec_leaks_v2("Use `alias` and '__private_value'.", reference) == ["__private_value", "alias"]
    assert prompts.spec_leaks_v2("The new_secret_func handles the value.", reference) == ["new_secret_func"]
    assert prompts.SPEC_LEAK_LINT_V2_VERSION == LINT_V2_VERSION
    assert len(prompts.SPEC_LEAK_LINT_V2_SHA256) == 64


def test_v2_generic_assignment_names_do_not_flag_prose_or_longer_words():
    reference = """--- a/pkg/a.py
+++ b/pkg/a.py
@@ -1,2 +1,7 @@
 def old(value):
+    default = value
+    name = value
+    init = value
+    param = value
+    sig = value
     return value
"""
    prose = "Defaults and names are initialized from parameters; signatures and aliases are preserved."
    assert prompts.spec_leaks_v2(prose, reference) == []
    assert prompts.spec_leaks_v2("The `default` and \"sig\" values are persisted.", reference) == ["default", "sig"]


def test_context_uses_real_frozen_multifile_capsule_and_represents_every_path():
    root = Path(__file__).resolve().parents[2]
    catalog = json.loads((root / "docs/miner/2026-08-15-pilot-capsules.json").read_text(encoding="utf-8"))
    capsule = next(row for row in catalog["capsules"] if len(row["source_files"]) > 1)
    old_files = {
        path: f"def frozen_{index}():\n    return {index}\n"
        for index, path in enumerate(capsule["source_files"], 1)
    }
    new_files = {
        path: text.replace(f"return {index}", f"return {index + 1}")
        for index, (path, text) in enumerate(old_files.items(), 1)
    }
    reference = "".join(_diff(path, old_files[path], new_files[path]) for path in capsule["source_files"])
    result = build_bounded_spec_context(
        capsule["sha"],
        reference,
        old_files,
        tokenizer=LengthTokenizer(divisor=64),
        tokenizer_identity=TOKENIZER_IDENTITY,
    )
    assert result.context_version == CONTEXT_VERSION
    assert set(result.represented_paths) == set(capsule["source_files"])
    assert result.source_lines <= CONTEXT_LIMITS["source_lines"]
    assert result.source_bytes <= CONTEXT_LIMITS["source_bytes"]
    assert result.prompt_tokens <= CONTEXT_LIMITS["prompt_tokens"]
    assert result.prompt_sha256 == hashlib.sha256(result.prompt.encode("utf-8")).hexdigest()
    assert "[bounded-context" not in result.prompt or result.truncated is True


def test_context_overflow_is_preprovider_and_does_not_return_partial_paths():
    source = {
        "a.py": "def a():\n" + "    value = 1\n" * 205,
        "b.py": "def b():\n" + "    value = 1\n" * 205,
        "c.py": "def c():\n" + "    value = 1\n" * 205,
    }
    reference = "".join(
        _diff(path, text, text.replace("value = 1", "value = 2", 1))
        for path, text in source.items()
    )
    with pytest.raises(ContextOverflow, match="token|source|path"):
        build_bounded_spec_context(
            "subject",
            reference,
            source,
            tokenizer=LengthTokenizer(divisor=1),
            tokenizer_identity=TOKENIZER_IDENTITY,
        )


def test_context_limits_are_exact_and_tokenizer_identity_is_pinned():
    assert CONTEXT_LIMITS == {"regions_per_path": 4, "regions_total": 8, "source_lines": 600, "source_bytes": 24000, "prompt_tokens": 8192}
    assert tokenizer_identity_sha256(TOKENIZER_IDENTITY) == "759bd3366ecac4a2e0dcd307ac758476a709f045af4f80201fe9e020823bfc24"
    bad = dict(TOKENIZER_IDENTITY)
    bad["revision"] = "wrong"
    with pytest.raises(TokenizerMismatch):
        build_bounded_spec_context(
            "subject",
            _diff("a.py", "def a():\n    return 1\n", "def a():\n    return 2\n"),
            {"a.py": "def a():\n    return 1\n"},
            tokenizer=LengthTokenizer(divisor=64),
            tokenizer_identity=bad,
        )


def test_context_caps_regions_per_path_and_marks_deterministic_truncation():
    old = "\n".join(f"def f{index}():\n    return {index}" for index in range(1, 6)) + "\n"
    new = old.replace("return 1", "return 10", 1).replace("return 2", "return 20", 1).replace("return 3", "return 30", 1).replace("return 4", "return 40", 1).replace("return 5", "return 50", 1)
    reference = _diff("a.py", old, new)
    result = build_bounded_spec_context(
        "subject",
        reference,
        {"a.py": old},
        tokenizer=LengthTokenizer(divisor=128),
        tokenizer_identity=TOKENIZER_IDENTITY,
    )
    assert len(result.selected_regions) <= CONTEXT_LIMITS["regions_per_path"]
    assert result.truncated is True
    assert "secondary regions omitted deterministically" in result.context_text


def test_fresh_freeze_is_stratified_deterministic_and_excludes_prior_valid_ids():
    rows = [
        {"sha": "b" * 40, "stratum": "small_single", "source_files": ["a.py"], "source_bytes": 10, "context_ok": True},
        {"sha": "a" * 40, "stratum": "small_single", "source_files": ["a.py"], "source_bytes": 1, "context_ok": True},
        {"sha": "c" * 40, "stratum": "large_single", "source_files": ["a.py"], "source_bytes": 100, "context_ok": True},
        {"sha": "d" * 40, "stratum": "multi", "source_files": [{"bytes": 20}, {"bytes": 20}], "source_bytes": 40, "context_ok": False},
        {"sha": "e" * 40, "stratum": "multi", "source_files": [{"bytes": 10}, {"bytes": 10}], "source_bytes": 20, "context_ok": True},
    ]
    frozen = freeze_fresh_capsules(
        rows,
        excluded_capsules={"a" * 40},
        excluded_experiments={"old-experiment"},
        preflight=lambda row: row["context_ok"],
    )
    assert [row["sha"] for row in frozen] == ["b" * 40, "c" * 40, "e" * 40]
    assert [row["stratum"] for row in frozen] == ["small_single", "large_single", "multi"]


def test_v4_freeze_record_binds_prompt_context_lint_tokenizer_and_caps():
    rows = (
        {"sha": "b" * 40, "parent": "1" * 40, "stratum": "small_single", "source_files": ["a.py"]},
        {"sha": "c" * 40, "parent": "2" * 40, "stratum": "large_single", "source_files": ["b.py"]},
        {"sha": "e" * 40, "parent": "3" * 40, "stratum": "multi", "source_files": ["c.py", "d.py"]},
    )
    source = "def target():\n    return 1\n"
    contexts = {}
    for row, paths in zip(rows, (("a.py",), ("b.py",), ("c.py", "d.py"))):
        old_files = {path: source for path in paths}
        reference = "".join(_diff(path, source, source.replace("1", "2")) for path in paths)
        contexts[row["sha"]] = build_bounded_spec_context(
            "subject",
            reference,
            old_files,
            tokenizer=LengthTokenizer(divisor=128),
            tokenizer_identity=TOKENIZER_IDENTITY,
        )
    record = build_v4_freeze_record(rows, contexts, controller_sha256="a" * 64, profile_sha256="b" * 64)
    assert record["spec_input_experiment_id"].endswith("-v4")
    assert record["alternate_experiment_id"].endswith("-v4")
    assert record["tokenizer_sha256"] == TOKENIZER_SHA256
    assert record["caps"] == CONTEXT_LIMITS
    assert len(record["freeze_sha256"]) == 64


def test_v4_experiment_ids_are_exact_and_ordered():
    assert BOUNDED_READ_V4_EXPERIMENTS == (
        "qwen38-task5-alternate-bounded-read-spec-input-v4",
        "qwen38-task5-alternate-bounded-read-3case-v4",
    )


def test_generation_selects_v2_only_for_v4_without_relabeling_v3():
    reference = """--- a/a.py
+++ b/a.py
@@ -1,2 +1,3 @@
 def old():
+    alias = 1
     return 1
"""
    v4 = generate._spec_leak_fields(
        "qwen38-task5-alternate-bounded-read-spec-input-v4",
        "The aliases are normal prose.",
        reference,
        False,
    )
    v3 = generate._spec_leak_fields(
        "qwen38-task5-alternate-bounded-read-spec-input-v3",
        "The aliases are normal prose.",
        reference,
        False,
    )
    assert v4["leak_lint_version"] == "spec-leak-lint-v2"
    assert v4["leak_lint_sha256"] == prompts.SPEC_LEAK_LINT_V2_SHA256
    assert v4["leaked"] is False
    assert v3["leak_lint_version"] == "spec-leak-lint-v1"
    assert v3["leaked"] is True
