"""Fail-closed v4 bounded context and fresh-capsule preflight apparatus.

This module is deliberately independent of live provider transport. It accepts
only a frozen subject, source-only unified diff, and buggy-parent source files;
it builds the deterministic specification prompt and measures the complete
rendered prompt with an explicitly pinned local tokenizer.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess
from types import MappingProxyType
from typing import Any, Callable, Mapping

try:
    from . import prompts
except ImportError:  # pragma: no cover - supports ``python miner/generate.py``
    import prompts  # type: ignore


CONTEXT_VERSION = "bounded-spec-context-v4"
LINT_V2_VERSION = prompts.SPEC_LEAK_LINT_V2_VERSION
SPEC_INPUT_EXPERIMENT_ID = "qwen38-task5-alternate-bounded-read-spec-input-v6"
ALTERNATE_EXPERIMENT_ID = "qwen38-task5-alternate-bounded-read-3case-v6"
PINNED_RECIPE_PATH = Path(__file__).resolve().parent / "recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json"
PINNED_RECIPE_CANONICAL_SHA256 = "75d7faf34d814551a5005ed89ee742e82d9650f453901b26af5049ab4786d94c"
PINNED_RECIPE_RAW_SHA256 = "5362a3ec31a6e0a1aec1dc5b85a5f52927b1f2403bf17ba64b52538401a1b57e"
PRIOR_VALID_CAPSULES = frozenset(
    {
        "09d2036f872e5ab2a8df229c6315311d2ec454b9",
        "1dcddac2c5e1ac2361fc897f804f44338a1d8067",
        "47ba4a5d196973e88d60bdb5f9e4cd117ee39e87",
        "05bc5da8b40540eee8491ec5e81622b36f7db12f",
        "332eac4beb9f620fe8b13dc1aa59ef59ac5c67ae",
        "061e62ca0900a6d7c09d280792f6532192c06921",
        "0061aabcfd6a521d9801282af88e5b2f146b2780",
        "2f4723f64b8e034fcc9c35eb756c8b4c724e3408",
        "0d33ece12cd7c03af997c2ecde6dd7718d1bd044",
        "1c698d7a6e3159070884bb8ba1a14ef7476e8194",
        "52599452379995ce14f369ed7debe6410cc78c67",
        "0ca1cf2649fc2f0d7fa795a65d9c84aef62ef462",
    }
)
PRIOR_VALID_EXPERIMENTS = frozenset(
    {
        "qwen38-task5-alternate-bounded-read-spec-input-v1",
        "qwen38-task5-alternate-bounded-read-3case-v1",
        "qwen38-task5-alternate-bounded-read-spec-input-v2",
        "qwen38-task5-alternate-bounded-read-3case-v2",
        "qwen38-task5-alternate-bounded-read-spec-input-v3",
        "qwen38-task5-alternate-bounded-read-3case-v3",
        "qwen38-task5-alternate-bounded-read-spec-input-v4",
        "qwen38-task5-alternate-bounded-read-3case-v4",
        "qwen38-task5-alternate-bounded-read-spec-input-v5",
        "qwen38-task5-alternate-bounded-read-3case-v5",
    }
)
TOKENIZER_IDENTITY = MappingProxyType(
    {
        "model_repository": "Qwen/Qwen3.8-27B",
        "model_revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
        "served_model_alias": "benchme-qwen3.8-27b-bf16",
        "engine_name": "vLLM",
        "engine_version": "0.27.1",
        "engine_commit": "6e448d0ea9bf3d88d898b65449ca6dc2aec170ac",
        "tokenize_endpoint": "/tokenize",
        "recipe_canonical_sha256_nonthinking": PINNED_RECIPE_CANONICAL_SHA256,
        "recipe_canonical_sha256_thinking": "c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff",
        "add_special_tokens": False,
        "chat_template_applied": True,
    }
)
TOKENIZER_SHA256 = "759bd3366ecac4a2e0dcd307ac758476a709f045af4f80201fe9e020823bfc24"
# This is the hash of the exact Lambda snapshot artifact manifest attested by
# the offline sidecar.  It is deliberately separate from TOKENIZER_SHA256,
# which identifies the structured tokenizer apparatus record.
TOKENIZER_ARTIFACT_SHA256 = "3ae59b9fed1447ef8a98a82f49c18d32485c92057f0aea38611a94d4d1745905"
CONTEXT_LIMITS = {
    "regions_per_path": 4,
    "regions_total": 8,
    "source_lines": 600,
    "source_bytes": 24000,
    "prompt_tokens": 8192,
}
_HUNK_RE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?$"
)
_PATH_RE = re.compile(r"^(---|\+\+\+) (?:a/|b/)(.+)$")
_FORBIDDEN_PATH_PARTS = {".git", ".env", "credentials", "credential", "secrets", "secret", "keys", "key", "oracle"}


class SpecContextError(ValueError):
    pass


class ContextOverflow(SpecContextError):
    pass


class TokenizerMismatch(SpecContextError):
    pass


@dataclass(frozen=True)
class _Hunk:
    path: str
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: tuple[str, ...]


@dataclass(frozen=True)
class _Region:
    path: str
    start: int
    end: int
    kind: str
    name: str
    changed: tuple[int, ...]


@dataclass(frozen=True)
class BoundedSpecContext:
    context_version: str
    lint_version: str
    lint_sha256: str
    tokenizer_sha256: str
    canonical_reference_diff: str
    context_text: str
    prompt: str
    prompt_sha256: str
    prompt_tokens: int
    source_lines: int
    source_bytes: int
    represented_paths: tuple[str, ...]
    selected_regions: tuple[tuple[str, int, int, str, str], ...]
    truncated: bool
    spec_prompt_sha256: str | None = None
    # These fields are populated only by the controller-bound v4 builder.
    capsule_sha256: str | None = None
    parent_sha256: str | None = None
    child_sha256: str | None = None
    subject_sha256: str | None = None
    parent_file_sha256: Mapping[str, str] | None = None
    child_file_sha256: Mapping[str, str] | None = None
    source_diff_sha256: str | None = None
    context_sha256: str | None = None
    token_ids_sha256: str | None = None
    token_ids_count: int | None = None
    token_ids: tuple[int, ...] | None = None
    exact_messages_sha256: str | None = None
    chat_template_sha256: str | None = None
    provenance_sha256: str | None = None


@dataclass(frozen=True)
class GitBoundSourceBundle:
    """Controller-loaded parent/child bytes and their verified source diff."""

    capsule_sha256: str
    parent_sha256: str
    child_sha256: str
    subject: str
    source_paths: tuple[str, ...]
    parent_sources: Mapping[str, bytes]
    child_sources: Mapping[str, bytes]
    parent_file_sha256: Mapping[str, str]
    child_file_sha256: Mapping[str, str]
    source_diff: str
    source_diff_sha256: str


@dataclass(frozen=True)
class PinnedTokenization:
    token_ids: tuple[int, ...]
    token_count: int
    token_ids_sha256: str
    messages: list[Mapping[str, str]]
    messages_sha256: str
    chat_template_sha256: str


def _canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def tokenizer_identity_sha256(identity: Mapping[str, Any]) -> str:
    if dict(identity) != dict(TOKENIZER_IDENTITY):
        raise TokenizerMismatch("tokenizer identity does not match the pinned Qwen apparatus")
    digest = hashlib.sha256(_canonical_json_bytes(dict(identity))).hexdigest()
    if digest != TOKENIZER_SHA256:
        raise TokenizerMismatch("tokenizer identity digest does not match the committed tokenizer artifact")
    return digest


def validate_pinned_v4_recipe(recipe: Any | None = None, recipe_path: Path | str | None = None) -> Any:
    """Attest the exact active v3 recipe before tokenizer/provider use."""

    path = Path(recipe_path) if recipe_path is not None else PINNED_RECIPE_PATH
    try:
        raw = path.read_bytes()
        try:
            from . import inference
        except ImportError:  # pragma: no cover - script import compatibility
            import inference  # type: ignore
        loaded = inference.load_recipe(path)
    except (ImportError, OSError, ValueError) as exc:
        raise TokenizerMismatch("pinned v4 recipe is unavailable") from exc
    if hashlib.sha256(raw).hexdigest() != PINNED_RECIPE_RAW_SHA256:
        raise TokenizerMismatch("pinned v4 recipe raw hash mismatch")
    if loaded.recipe_hash != PINNED_RECIPE_CANONICAL_SHA256:
        raise TokenizerMismatch("pinned v4 recipe canonical hash mismatch")
    if recipe is not None and getattr(recipe, "recipe_hash", None) != PINNED_RECIPE_CANONICAL_SHA256:
        raise TokenizerMismatch("active v4 recipe canonical hash mismatch")
    if recipe is not None and getattr(recipe, "recipe_hash", None) != loaded.recipe_hash:
        raise TokenizerMismatch("active v4 recipe object/path mismatch")
    return loaded


def _count_tokens(tokenizer: Any, prompt: str) -> int:
    if tokenizer is None or not hasattr(tokenizer, "encode"):
        raise TokenizerMismatch("an exact local/cached tokenizer with encode() is required")
    try:
        value = tokenizer.encode(prompt, add_special_tokens=False)
    except TypeError:
        value = tokenizer.encode(prompt)
    if isinstance(value, bool):
        raise TokenizerMismatch("tokenizer returned a boolean count")
    try:
        count = value if isinstance(value, int) else len(value)
    except TypeError as exc:
        raise TokenizerMismatch("tokenizer did not return token IDs") from exc
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise TokenizerMismatch("tokenizer returned an invalid token count")
    return count


def _safe_source_path(path: str) -> str:
    if not isinstance(path, str) or not path or "\\" in path or path.startswith("/"):
        raise SpecContextError(f"source path is not POSIX-relative: {path!r}")
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise SpecContextError(f"source path is not canonical: {path!r}")
    if any(part.lower() in _FORBIDDEN_PATH_PARTS for part in parts):
        raise SpecContextError(f"source path is outside the source-only boundary: {path!r}")
    if any(part.lower().startswith("test_") or part.lower().endswith("_test.py") for part in parts):
        raise SpecContextError(f"test path is outside the source-only boundary: {path!r}")
    return path


def _parse_diff(reference_diff: str) -> tuple[tuple[str, ...], tuple[_Hunk, ...], str]:
    if not isinstance(reference_diff, str) or not reference_diff:
        raise SpecContextError("source-only reference diff is required")
    raw_lines = reference_diff.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    paths: list[str] = []
    hunks: list[_Hunk] = []
    current_path: str | None = None
    current: dict[str, Any] | None = None
    canonical: list[str] = []

    def flush_current() -> None:
        nonlocal current
        if current is None:
            return
        hunk = _Hunk(**current)
        hunks.append(hunk)
        canonical.append(
            f"@@ -{hunk.old_start},{hunk.old_count} +{hunk.new_start},{hunk.new_count} @@"
        )
        canonical.extend(hunk.lines)
        current = None

    for line in raw_lines:
        match = _PATH_RE.match(line)
        if match and match.group(1) == "---":
            flush_current()
            current_path = _safe_source_path(match.group(2))
            continue
        if match and match.group(1) == "+++":
            if current_path != _safe_source_path(match.group(2)):
                raise SpecContextError("reference diff file headers do not match")
            if current_path not in paths:
                paths.append(current_path)
            canonical.extend((f"--- a/{current_path}", f"+++ b/{current_path}"))
            continue
        if line.startswith("@@"):
            flush_current()
            if current_path is None:
                raise SpecContextError("reference diff hunk has no source path")
            parsed = _HUNK_RE.match(line)
            if parsed is None:
                raise SpecContextError("reference diff must use canonical unified hunk headers")
            current = {
                "path": current_path,
                "old_start": int(parsed.group(1)),
                "old_count": int(parsed.group(2) or 1),
                "new_start": int(parsed.group(3)),
                "new_count": int(parsed.group(4) or 1),
                "lines": [],
            }
            continue
        if current is not None and (line.startswith((" ", "+", "-")) or line == "\\ No newline at end of file"):
            if line != "\\ No newline at end of file":
                current["lines"].append(line)
            continue
        if line.startswith(("diff ", "index ", "new file mode ", "deleted file mode ")):
            continue
        if line:
            raise SpecContextError("reference diff contains non-canonical or non-source material")
    flush_current()
    if not paths or not hunks:
        raise SpecContextError("reference diff has no canonical source hunk")
    return tuple(paths), tuple(hunks), "\n".join(canonical) + "\n"


def _hunk_changed_lines(hunk: _Hunk) -> tuple[int, ...]:
    old_line = hunk.old_start
    new_line = hunk.new_start
    changed: list[int] = []
    for line in hunk.lines:
        if line.startswith(" "):
            old_line += 1
            new_line += 1
        elif line.startswith("-"):
            changed.append(old_line)
            old_line += 1
        elif line.startswith("+"):
            changed.append(max(1, old_line))
            new_line += 1
    return tuple(sorted(set(changed)))


def _node_regions(source: str, path: str, hunks: tuple[_Hunk, ...]) -> tuple[_Region, ...]:
    lines = source.splitlines()
    total = len(lines)
    changed = sorted(
        {
            min(max(line, 1), total)
            for hunk in hunks
            for line in _hunk_changed_lines(hunk)
            if total > 0
        }
    )
    if not changed:
        raise SpecContextError(f"reference hunk does not address existing parent source: {path}")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise SpecContextError(f"buggy parent source is not parseable: {path}") from exc
    nodes = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        start = min([node.lineno] + [item.lineno for item in node.decorator_list])
        end = node.end_lineno or node.lineno
        nodes.append((start, end, node))
    candidates: list[_Region] = []
    for line in changed:
        enclosing = [item for item in nodes if item[0] <= line <= item[1]]
        if enclosing:
            start, end, node = min(
                enclosing,
                key=lambda item: (item[1] - item[0], 0 if isinstance(item[2], (ast.FunctionDef, ast.AsyncFunctionDef)) else 1, item[0]),
            )
            if end - start + 1 <= 200:
                candidates.append(_Region(path, start, end, "function" if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else "class", getattr(node, "name", "<anonymous>"), (line,)))
                continue
            matching_hunks = [h for h in hunks if h.old_start <= line <= h.old_start + max(h.old_count, 1)]
            hunk_start = min((h.old_start for h in matching_hunks), default=line)
            hunk_end = max((h.old_start + max(h.old_count, 1) - 1 for h in matching_hunks), default=line)
            start = max(1, hunk_start - 40)
            end = min(total, hunk_end + 40)
            if end - start + 1 > 200:
                end = start + 199
            candidates.append(_Region(path, start, end, "hunk", "<oversized-definition>", (line,)))
        else:
            hunk = min((h for h in hunks if h.old_start <= line <= h.old_start + max(h.old_count, 1)), key=lambda h: abs(h.old_start - line), default=hunks[0])
            start = max(1, hunk.old_start - 10)
            end = min(total, hunk.old_start + max(hunk.old_count, 1) - 1 + 10)
            candidates.append(_Region(path, start, end, "module", "<module-window>", (line,)))
    dedup: dict[tuple[int, int, str, str], _Region] = {}
    for region in candidates:
        key = (region.start, region.end, region.kind, region.name)
        prior = dedup.get(key)
        changed_lines = tuple(sorted(set((prior.changed if prior else ()) + region.changed)))
        dedup[key] = _Region(region.path, region.start, region.end, region.kind, region.name, changed_lines)
    return tuple(sorted(dedup.values(), key=lambda item: (min(item.changed), item.start, item.end, item.kind)))


def _render_regions(regions: tuple[_Region, ...], sources: Mapping[str, str]) -> tuple[str, int, int]:
    rendered: list[str] = []
    source_lines = 0
    for path in sorted({region.path for region in regions}, key=lambda item: [r.path for r in regions].index(item)):
        rendered.append(f"### FILE: {path}")
        lines = sources[path].splitlines()
        for region in [item for item in regions if item.path == path]:
            rendered.append(f"# --- bounded {region.kind} {region.name} (lines {region.start}-{region.end}) ---")
            changed = set(region.changed)
            for number in range(region.start, min(region.end, len(lines)) + 1):
                marker = " *" if number in changed else "  "
                rendered.append(f"{number:5d}{marker} {lines[number - 1]}")
                source_lines += 1
            rendered.append("")
    text = "\n".join(rendered)
    return text, source_lines, len(text.encode("utf-8"))


def _candidate_fits(subject, reference_diff, regions, sources, tokenizer):
    text, lines, byte_count = _render_regions(regions, sources)
    prompt = prompts.build_spec_prompt(subject, reference_diff, text)
    tokens = _count_tokens(tokenizer, prompt)
    return text, lines, byte_count, prompt, tokens


def build_bounded_spec_context(
    subject: str,
    reference_diff: str,
    parent_sources: Mapping[str, str | bytes],
    *,
    tokenizer: Any,
    tokenizer_identity: Mapping[str, Any],
) -> BoundedSpecContext:
    """Build and fully measure one v4 source-only specification prompt."""
    if not isinstance(subject, str) or not subject.strip():
        raise SpecContextError("commit subject is required")
    tokenizer_sha256 = tokenizer_identity_sha256(tokenizer_identity)
    diff_paths, hunks, canonical_diff = _parse_diff(reference_diff)
    sources: dict[str, str] = {}
    for path, content in parent_sources.items():
        safe = _safe_source_path(path)
        if safe != path:
            raise SpecContextError("parent source mapping is not canonical")
        if isinstance(content, bytes):
            content = content.decode("utf-8")
        if not isinstance(content, str):
            raise SpecContextError(f"parent source is not text: {path}")
        sources[path] = content
    if set(diff_paths) - set(sources):
        raise SpecContextError("every changed source path must have buggy-parent source")
    by_path = {path: tuple(hunk for hunk in hunks if hunk.path == path) for path in diff_paths}
    all_regions = {path: _node_regions(sources[path], path, by_path[path]) for path in diff_paths}
    truncated = False
    for path, regions_for_path in all_regions.items():
        if not regions_for_path:
            raise ContextOverflow(f"every changed path cannot fit: {path}")
        if len(regions_for_path) > CONTEXT_LIMITS["regions_per_path"]:
            truncated = True
            all_regions[path] = regions_for_path[: CONTEXT_LIMITS["regions_per_path"]]
    primary = tuple(all_regions[path][0] for path in diff_paths)
    text, lines, byte_count, prompt, tokens = _candidate_fits(subject, canonical_diff, primary, sources, tokenizer)
    if lines > CONTEXT_LIMITS["source_lines"] or byte_count > CONTEXT_LIMITS["source_bytes"] or tokens > CONTEXT_LIMITS["prompt_tokens"]:
        raise ContextOverflow("every changed path cannot fit within the v4 source/token caps")
    selected = list(primary)
    for path in diff_paths:
        for region in all_regions[path][1:]:
            if len(selected) >= CONTEXT_LIMITS["regions_total"]:
                truncated = True
                continue
            candidate = tuple(selected + [region])
            ctext, clines, cbytes, cprompt, ctokens = _candidate_fits(subject, canonical_diff, candidate, sources, tokenizer)
            if clines <= CONTEXT_LIMITS["source_lines"] and cbytes <= CONTEXT_LIMITS["source_bytes"] and ctokens <= CONTEXT_LIMITS["prompt_tokens"]:
                selected.append(region)
                text, lines, byte_count, prompt, tokens = ctext, clines, cbytes, cprompt, ctokens
            else:
                truncated = True
    if truncated:
        marker = "# [bounded-context: secondary regions omitted deterministically]"
        text = text + ("\n" if text else "") + marker
        prompt = prompts.build_spec_prompt(subject, canonical_diff, text)
        tokens = _count_tokens(tokenizer, prompt)
        byte_count = len(text.encode("utf-8"))
        if tokens > CONTEXT_LIMITS["prompt_tokens"] or byte_count > CONTEXT_LIMITS["source_bytes"]:
            raise ContextOverflow("bounded-context truncation marker still exceeds the v4 caps")
    prompt_sha256 = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    return BoundedSpecContext(
        context_version=CONTEXT_VERSION,
        lint_version=LINT_V2_VERSION,
        lint_sha256=prompts.SPEC_LEAK_LINT_V2_SHA256,
        tokenizer_sha256=tokenizer_sha256,
        canonical_reference_diff=canonical_diff,
        context_text=text,
        prompt=prompt,
        prompt_sha256=prompt_sha256,
        spec_prompt_sha256=prompt_sha256,
        prompt_tokens=tokens,
        source_lines=lines,
        source_bytes=byte_count,
        represented_paths=tuple(diff_paths),
        selected_regions=tuple((item.path, item.start, item.end, item.kind, item.name) for item in selected),
        truncated=truncated,
    )


def freeze_fresh_capsules(
    capsules: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...],
    *,
    excluded_capsules: set[str],
    excluded_experiments: set[str],
    preflight: Callable[[Mapping[str, Any]], bool],
) -> tuple[Mapping[str, Any], ...]:
    """Select exactly one context-clean row from each preregistered stratum."""
    strata = ("small_single", "large_single", "multi")
    blocked_capsules = set(excluded_capsules) | set(PRIOR_VALID_CAPSULES)
    selected = []
    for stratum in strata:
        eligible = []
        for row in capsules:
            sha = row.get("sha")
            if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha) or sha in blocked_capsules:
                continue
            if row.get("experiment_id") in excluded_experiments:
                continue
            file_count = row.get("file_count", len(row.get("source_files", ())))
            source_bytes = row.get("source_bytes", row.get("source_size_bytes"))
            if source_bytes is None and row.get("source_files"):
                source_bytes = sum(item.get("bytes", 0) for item in row["source_files"])
            if row.get("stratum") is not None:
                row_stratum = row["stratum"]
            elif file_count == 1:
                row_stratum = "small_single" if stratum == "small_single" else "large_single"
            elif file_count >= 2:
                row_stratum = "multi"
            else:
                row_stratum = None
            if (
                row_stratum != stratum
                or (stratum in {"small_single", "large_single"} and file_count != 1)
                or (stratum == "multi" and file_count < 2)
                or isinstance(source_bytes, bool)
                or not isinstance(source_bytes, int)
                or source_bytes < 0
            ):
                continue
            eligible.append((row, file_count, source_bytes))
        if stratum == "small_single":
            eligible.sort(key=lambda item: (item[2], item[0]["sha"]))
        elif stratum == "large_single":
            eligible.sort(key=lambda item: (-item[2], item[0]["sha"]))
        else:
            eligible.sort(
                key=lambda item: (
                    -item[1],
                    -item[2],
                    item[0]["sha"],
                )
            )
        for row, _file_count, _source_bytes in eligible:
            if preflight(row):
                selected.append(row)
                break
        else:
            raise ContextOverflow(f"no context-clean fresh capsule for stratum {stratum}")
    return tuple(selected)


_V4_APPARATUS_FILES = {
    "prompt_builder": "miner/prompts.py",
    "qwen_client": "miner/qwen.py",
    "bounded_spec_context": "miner/qwen_spec_context.py",
    "generation_controller": "miner/generate.py",
    "bounded_read_controller": "miner/deepseek_harness.py",
    "bounded_read_core": "ops/dsh/benchme-bounded-read-core.mjs",
    "budget_plugin": "ops/dsh/benchme-budget-plugin.mjs",
    "profile": "ops/dsh/benchme.cordis.bounded-read.patch.yml",
    "recipe": "miner/recipes/qwen3.8-27b-bf16-nonthinking-single-attempt-v3.json",
    "tokenizer_sidecar": "miner/qwen_tokenizer_sidecar.py",
    "tokenizer_sidecar_runner": "ops/qwen/qwen_tokenizer_sidecar_runner.py",
    "runtime_attestation_controller": "miner/qwen_runtime_attestation.py",
    "runtime_attestation_remote": "ops/qwen/qwen_runtime_attestation.py",
    "snapshot_manifest_runner": "ops/qwen/qwen_snapshot_manifest.py",
    "runtime_launcher": "ops/qwen/run_vllm_gh200.sh",
    "runtime_preflight": "ops/qwen/preflight_vllm_gh200.sh",
    "runtime_attestor": "ops/qwen/attest_vllm_gh200.sh",
    "historical_tokenizer_count_artifact": "docs/miner/2026-08-20-qwen-tokenizer-counts.json",
}
_V4_PREREGISTRATION = Path(__file__).resolve().parents[1] / "docs/miner/2026-08-23-qwen-task5-bounded-read-v6-preregistration.json"


def current_v4_apparatus_hashes() -> tuple[dict[str, str], str]:
    """Recompute every active v4 apparatus identity from disk and prereg."""

    try:
        prereg = json.loads(_V4_PREREGISTRATION.read_text(encoding="utf-8"))
        expected = {
            key: prereg["local_apparatus_hashes"][key]["sha256"]
            for key in _V4_APPARATUS_FILES
        }
        image_digest = prereg["runtime"]["image_digest"]
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
        raise SpecContextError("v4 preregistration apparatus identity is unavailable") from exc
    root = _V4_PREREGISTRATION.parents[2]
    actual = {}
    for key, relative in _V4_APPARATUS_FILES.items():
        target = root / relative
        try:
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
        except OSError as exc:
            raise SpecContextError(f"v4 apparatus file is unavailable: {relative}") from exc
        actual[key] = digest
        if digest != expected[key]:
            raise SpecContextError(f"current v4 apparatus hash differs from preregistration: {relative}")
    if not isinstance(image_digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_digest):
        raise SpecContextError("v4 image digest is not pinned")
    return actual, image_digest


def build_v4_freeze_record(
    selected_capsules: tuple[Mapping[str, Any], ...],
    contexts: Mapping[str, BoundedSpecContext],
    *,
    controller_sha256: str,
    profile_sha256: str,
    excluded_experiments: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Freeze selection and every context identity before a provider call."""
    if len(selected_capsules) != 3:
        raise SpecContextError("v4 freeze requires exactly three selected capsules")
    if tuple(row.get("stratum") for row in selected_capsules) != ("small_single", "large_single", "multi"):
        raise SpecContextError("v4 freeze order must be small, large, multi")
    if len({row.get("sha") for row in selected_capsules}) != 3:
        raise SpecContextError("v4 freeze capsules must be distinct")
    if any(row.get("sha") in PRIOR_VALID_CAPSULES for row in selected_capsules):
        raise SpecContextError("v4 freeze includes a previously valid capsule")
    for digest, label in ((controller_sha256, "controller_sha256"), (profile_sha256, "profile_sha256")):
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise SpecContextError(f"{label} must be a lowercase SHA-256")
    bound_contexts = all(
        contexts.get(row.get("sha")) is not None
        and contexts[row.get("sha")].source_diff_sha256 is not None
        for row in selected_capsules
    )
    apparatus_hashes, image_digest = current_v4_apparatus_hashes() if bound_contexts else ({}, None)
    if bound_contexts and (controller_sha256 != apparatus_hashes["generation_controller"] or profile_sha256 != apparatus_hashes["profile"]):
        raise SpecContextError("freeze controller/profile hashes do not match current apparatus")
    cases = []
    for row in selected_capsules:
        sha = row["sha"]
        if not isinstance(row.get("parent"), str) or not re.fullmatch(r"[0-9a-f]{40}", row["parent"]):
            raise SpecContextError(f"capsule {sha} has an invalid parent SHA")
        context = contexts.get(sha)
        if context is None:
            raise ContextOverflow(f"capsule {sha} has no completed context preflight")
        if context.capsule_sha256 is not None and context.capsule_sha256 != sha:
            raise SpecContextError(f"capsule {sha} context capsule identity mismatch")
        if context.parent_sha256 is not None and context.parent_sha256 != row["parent"]:
            raise SpecContextError(f"capsule {sha} context parent identity mismatch")
        if bound_contexts and context.token_ids is None:
            raise SpecContextError(f"capsule {sha} context has no frozen token IDs")
        raw_paths = row.get("source_paths", row.get("source_files", ()))
        declared_paths = tuple(
            item.get("path") if isinstance(item, Mapping) else item
            for item in raw_paths
        )
        if tuple(context.represented_paths) != declared_paths:
            raise SpecContextError(f"capsule {sha} context does not represent every changed source path")
        cases.append(
            {
                "capsule_sha": sha,
                "parent_sha": row["parent"],
                "child_sha": context.child_sha256 or sha,
                "slot": row["stratum"],
                "source_paths": list(declared_paths),
                "subject_sha256": context.subject_sha256,
                "parent_file_sha256": dict(context.parent_file_sha256 or {}),
                "child_file_sha256": dict(context.child_file_sha256 or {}),
                "source_diff_sha256": context.source_diff_sha256,
                "canonical_reference_diff": context.canonical_reference_diff,
                "context_text": context.context_text,
                "spec_prompt": context.prompt,
                "spec_prompt_sha256": context.spec_prompt_sha256 or context.prompt_sha256,
                "dsh_task_prompt_sha256": "0" * 64,
                "context_sha256": context.context_sha256 or hashlib.sha256(context.context_text.encode("utf-8")).hexdigest(),
                "tokenizer_sha256": context.tokenizer_sha256,
                "token_ids_sha256": context.token_ids_sha256,
                "token_ids_count": context.token_ids_count,
                "token_ids": list(context.token_ids or ()),
                "exact_messages_sha256": context.exact_messages_sha256,
                "chat_template_sha256": context.chat_template_sha256,
                "provenance_sha256": context.provenance_sha256,
                "lint_version": context.lint_version,
                "lint_sha256": context.lint_sha256,
                "prompt_tokens": context.prompt_tokens,
                "source_lines": context.source_lines,
                "source_bytes": context.source_bytes,
                "selected_regions": [list(region) for region in context.selected_regions],
                "represented_paths": list(context.represented_paths),
                "truncated": context.truncated,
            }
        )
    record = {
        "schema_version": 2,
        "context_version": CONTEXT_VERSION,
        "spec_input_experiment_id": SPEC_INPUT_EXPERIMENT_ID,
        "alternate_experiment_id": ALTERNATE_EXPERIMENT_ID,
        "controller_sha256": controller_sha256,
        "profile_sha256": profile_sha256,
        "tokenizer_identity": dict(TOKENIZER_IDENTITY),
        "tokenizer_sha256": TOKENIZER_SHA256,
        "tokenizer_artifact_sha256": TOKENIZER_ARTIFACT_SHA256,
        "apparatus_hashes": apparatus_hashes,
        "image_digest": image_digest,
        "fresh_selection": {
            "excluded_capsules": sorted(PRIOR_VALID_CAPSULES),
            "excluded_experiments": sorted(PRIOR_VALID_EXPERIMENTS | set(excluded_experiments)),
            "prior_outcome_identities": [],
        },
        "caps": dict(CONTEXT_LIMITS),
        "cases": cases,
    }
    record["freeze_sha256"] = hashlib.sha256(_canonical_json_bytes(record)).hexdigest()
    return record


# ---------------------------------------------------------------------------
# v4 controller-bound source and prompt apparatus
# ---------------------------------------------------------------------------

_STRICT_HUNK_RE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$"
)


def _require_git_sha(value: Any, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise SpecContextError(f"{field} must be a lowercase git object SHA")
    return value


def _capsule_source_paths(capsule: Mapping[str, Any]) -> tuple[str, ...]:
    raw = capsule.get("source_paths", capsule.get("source_files"))
    if not isinstance(raw, (list, tuple)) or not raw:
        raise SpecContextError("capsule source paths are required")
    paths = []
    for item in raw:
        path = item.get("path") if isinstance(item, Mapping) else item
        paths.append(_safe_source_path(path))
    if len(set(paths)) != len(paths):
        raise SpecContextError("capsule source paths must be unique")
    # Git's diff ordering is lexical.  Freezing that order prevents a caller's
    # arbitrary JSON list ordering from changing the prompt identity.
    return tuple(sorted(paths))


def _git_blob(repo: Path | str, revision: str, path: str) -> bytes:
    proc = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "blob", f"{revision}:{path}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        raise SpecContextError(f"git source object is missing: {revision[:12]}:{path}")
    return bytes(proc.stdout)


@dataclass(frozen=True)
class _StrictHunk:
    path: str
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    heading: str
    lines: tuple[str, ...]


def _strict_diff_parts(source_diff: str) -> tuple[tuple[str, ...], tuple[_StrictHunk, ...]]:
    if not isinstance(source_diff, str) or not source_diff:
        raise SpecContextError("canonical git source diff is required")
    raw_lines = source_diff.splitlines(keepends=True)
    paths: list[str] = []
    hunks: list[_StrictHunk] = []
    section_path: str | None = None
    old_header = new_header = False
    current: dict[str, Any] | None = None

    def line_text(raw: str) -> str:
        return raw.rstrip("\r\n")

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        body = current["lines"]
        old_seen = sum(1 for item in body if item[:1] in {" ", "-"})
        new_seen = sum(1 for item in body if item[:1] in {" ", "+"})
        if old_seen != current["old_count"] or new_seen != current["new_count"]:
            raise SpecContextError("source diff hunk body/count mismatch")
        hunks.append(_StrictHunk(**current))
        current = None

    for raw in raw_lines:
        line = line_text(raw)
        if line.startswith("diff --git "):
            flush()
            pieces = line.split(" ")
            if len(pieces) != 4 or not pieces[2].startswith("a/") or not pieces[3].startswith("b/"):
                raise SpecContextError("source diff git header is malformed")
            left = _safe_source_path(pieces[2][2:])
            right = _safe_source_path(pieces[3][2:])
            if left != right:
                raise SpecContextError("renamed source paths are not allowed")
            section_path = left
            old_header = new_header = False
            continue
        if line.startswith(("index ", "new file mode ", "deleted file mode ")):
            continue
        if line.startswith("--- "):
            flush()
            if section_path is not None and old_header and new_header:
                section_path = None
                old_header = new_header = False
            if not line.startswith("--- a/"):
                raise SpecContextError("source diff old header is not canonical")
            path = _safe_source_path(line[6:])
            if section_path is not None and path != section_path:
                raise SpecContextError("source diff old header/path mismatch")
            section_path = path
            old_header = True
            continue
        if line.startswith("+++ "):
            if not line.startswith("+++ b/"):
                raise SpecContextError("source diff new header is not canonical")
            path = _safe_source_path(line[6:])
            if section_path != path or not old_header:
                raise SpecContextError("source diff new header/path mismatch")
            new_header = True
            if path not in paths:
                paths.append(path)
            continue
        if line.startswith("@@"):
            flush()
            if section_path is None or not (old_header and new_header):
                raise SpecContextError("source diff hunk has incomplete file headers")
            match = _STRICT_HUNK_RE.fullmatch(line)
            if match is None:
                raise SpecContextError("source diff hunk header is malformed")
            current = {
                "path": section_path,
                "old_start": int(match.group(1)),
                "old_count": int(match.group(2) or 1),
                "new_start": int(match.group(3)),
                "new_count": int(match.group(4) or 1),
                "heading": match.group(5),
                "lines": [],
            }
            continue
        if line == "\\ No newline at end of file":
            if current is None or not current["lines"]:
                raise SpecContextError("source diff newline marker has no preceding line")
            continue
        if current is not None and line[:1] in {" ", "+", "-"}:
            current["lines"].append(raw)
            continue
        if line:
            raise SpecContextError("source diff contains arbitrary non-source content")
    flush()
    if not paths or not hunks or set(paths) != {hunk.path for hunk in hunks}:
        raise SpecContextError("source diff has no complete source hunks")
    return tuple(paths), tuple(hunks)


def _canonical_strict_diff(paths: tuple[str, ...], hunks: tuple[_StrictHunk, ...]) -> str:
    rendered: list[str] = []
    for path in paths:
        rendered.extend((f"--- a/{path}\n", f"+++ b/{path}\n"))
        for hunk in (item for item in hunks if item.path == path):
            rendered.append(
                f"@@ -{hunk.old_start},{hunk.old_count} +{hunk.new_start},{hunk.new_count} @@{hunk.heading}\n"
            )
            for body_line in hunk.lines:
                rendered.append(body_line if body_line.endswith(("\n", "\r")) else body_line + "\n")
    return "".join(rendered)


def _validate_unified_three(
    parent_sources: Mapping[str, bytes], hunks: tuple[_StrictHunk, ...]
) -> None:
    """Require canonical unified=3 context, except at exact file boundaries."""

    for hunk in hunks:
        parent_lines = parent_sources.get(hunk.path)
        if parent_lines is None:
            raise SpecContextError(f"source diff path is absent from the parent: {hunk.path}")
        lines = hunk.lines
        changed_indices = [index for index, line in enumerate(lines) if line[:1] in {"+", "-"}]
        if not changed_indices:
            raise SpecContextError("source diff hunk contains no changed line")
        leading = changed_indices[0]
        trailing = len(lines) - changed_indices[-1] - 1
        if any(line[:1] != " " for line in lines[:leading]) or any(line[:1] != " " for line in lines[len(lines) - trailing:] if trailing):
            raise SpecContextError("source diff hunk context is malformed")
        old_before = sum(1 for line in lines[:leading] if line[:1] in {" ", "-"})
        old_through_last_change = sum(
            1 for line in lines[: len(lines) - trailing] if line[:1] in {" ", "-"}
        )
        changed_old_start = hunk.old_start + old_before
        changed_old_end = hunk.old_start + old_through_last_change - 1
        available_before = max(0, changed_old_start - 1)
        available_after = max(0, len(parent_lines.splitlines(keepends=True)) - changed_old_end)
        if leading != min(3, available_before) or trailing != min(3, available_after):
            raise SpecContextError("source diff is not canonical unified=3 context")


def _replay_strict_diff(
    parent_sources: Mapping[str, bytes],
    source_diff: str,
    expected_paths: tuple[str, ...] | None = None,
) -> tuple[tuple[str, ...], Mapping[str, bytes], str]:
    paths, hunks = _strict_diff_parts(source_diff)
    if expected_paths is not None and set(paths) != set(expected_paths):
        raise SpecContextError("source diff paths do not match the frozen capsule")
    _validate_unified_three(parent_sources, hunks)
    output: dict[str, bytes] = {}
    for path in paths:
        if path not in parent_sources:
            raise SpecContextError(f"source diff path is absent from the frozen parent: {path}")
        parent_lines = parent_sources[path].splitlines(keepends=True)
        cursor = 0
        new_cursor = 0
        rebuilt: list[bytes] = []
        for hunk in (item for item in hunks if item.path == path):
            if hunk.old_start <= cursor:
                raise SpecContextError("source diff hunks overlap or are out of order")
            gap = parent_lines[cursor : hunk.old_start - 1]
            rebuilt.extend(gap)
            cursor = hunk.old_start - 1
            new_cursor += len(gap)
            if hunk.new_start != new_cursor + 1:
                raise SpecContextError("source diff new hunk start does not apply to the output")
            for raw in hunk.lines:
                prefix = raw[:1]
                payload = raw[1:]
                payload_bytes = payload.encode("utf-8")
                if prefix == " ":
                    if cursor >= len(parent_lines) or parent_lines[cursor] != payload_bytes:
                        raise SpecContextError("source diff context does not match the parent")
                    rebuilt.append(parent_lines[cursor])
                    cursor += 1
                    new_cursor += 1
                elif prefix == "-":
                    if cursor >= len(parent_lines) or parent_lines[cursor] != payload_bytes:
                        raise SpecContextError("source diff removal does not match the parent")
                    cursor += 1
                elif prefix == "+":
                    rebuilt.append(payload_bytes)
                    new_cursor += 1
                else:  # pragma: no cover - strict parser already prevents this
                    raise SpecContextError("source diff body prefix is invalid")
        rebuilt.extend(parent_lines[cursor:])
        output[path] = b"".join(rebuilt)
    return paths, MappingProxyType(output), _canonical_strict_diff(paths, hunks)


def verify_source_diff_replay(
    bundle: GitBoundSourceBundle, *, diff_override: str | None = None
) -> bool:
    """Verify that a source-only diff applies to the exact frozen parent."""

    diff = bundle.source_diff if diff_override is None else diff_override
    paths, rebuilt, _canonical = _replay_strict_diff(
        bundle.parent_sources, diff, bundle.source_paths
    )
    if set(paths) != set(bundle.source_paths):
        raise SpecContextError("source diff did not represent every frozen source path")
    for path in bundle.source_paths:
        if rebuilt.get(path) != bundle.child_sources.get(path):
            raise SpecContextError(f"source diff replay does not reproduce the child: {path}")
    return True


def build_git_bound_source_bundle(
    repo: Path | str, capsule: Mapping[str, Any]
) -> GitBoundSourceBundle:
    """Load only exact git objects named by a frozen capsule and bind their diff."""

    capsule_sha = _require_git_sha(capsule.get("sha"), "capsule.sha")
    parent_sha = _require_git_sha(capsule.get("parent"), "capsule.parent")
    source_paths = _capsule_source_paths(capsule)
    subject = capsule.get("subject")
    if not isinstance(subject, str) or not subject.strip():
        raise SpecContextError("capsule subject is required")
    parent_sources = {
        path: _git_blob(repo, parent_sha, path) for path in source_paths
    }
    child_sources = {
        path: _git_blob(repo, capsule_sha, path) for path in source_paths
    }
    parent_hashes = {
        path: hashlib.sha256(value).hexdigest() for path, value in parent_sources.items()
    }
    child_hashes = {
        path: hashlib.sha256(value).hexdigest() for path, value in child_sources.items()
    }
    proc = subprocess.run(
        [
            "git", "-C", str(repo), "diff", "--no-ext-diff", "--no-color",
            "--unified=3", "--no-renames", parent_sha, capsule_sha, "--",
            *source_paths,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        raise SpecContextError("git could not produce the frozen source diff")
    try:
        raw_diff = bytes(proc.stdout).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SpecContextError("frozen source diff is not UTF-8") from exc
    paths, rebuilt, canonical = _replay_strict_diff(parent_sources, raw_diff, source_paths)
    if set(paths) != set(source_paths):
        raise SpecContextError("git source diff omitted a frozen source path")
    for path in source_paths:
        if rebuilt.get(path) != child_sources[path]:
            raise SpecContextError(f"git source diff does not reproduce child bytes: {path}")
    return GitBoundSourceBundle(
        capsule_sha256=capsule_sha,
        parent_sha256=parent_sha,
        child_sha256=capsule_sha,
        subject=subject,
        source_paths=tuple(paths),
        parent_sources=MappingProxyType(dict(parent_sources)),
        child_sources=MappingProxyType(dict(child_sources)),
        parent_file_sha256=MappingProxyType(parent_hashes),
        child_file_sha256=MappingProxyType(child_hashes),
        source_diff=canonical,
        source_diff_sha256=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    )


def _recipe_for_pinned_tokenizer():
    return validate_pinned_v4_recipe()


def count_pinned_qwen_tokens(
    tokenizer: Any,
    recipe: Any,
    prompt: str,
    *,
    tokenizer_attestation: Mapping[str, Any],
) -> PinnedTokenization:
    """Tokenize exactly the provider message stack; never use an API fallback."""

    if not isinstance(prompt, str):
        raise TokenizerMismatch("prompt must be text")
    if not isinstance(tokenizer_attestation, Mapping):
        raise TokenizerMismatch("tokenizer attestation is required")
    if tokenizer_attestation.get("identity") != dict(TOKENIZER_IDENTITY):
        raise TokenizerMismatch("tokenizer identity/revision mismatch")
    tokenizer_identity_sha256(tokenizer_attestation["identity"])
    if tokenizer_attestation.get("artifact_sha256") != TOKENIZER_ARTIFACT_SHA256:
        raise TokenizerMismatch("tokenizer artifact hash mismatch")
    if tokenizer_attestation.get("revision") != TOKENIZER_IDENTITY["model_revision"]:
        raise TokenizerMismatch("tokenizer revision mismatch")
    if getattr(tokenizer, "benchme_tokenizer_identity", None) != dict(TOKENIZER_IDENTITY):
        raise TokenizerMismatch("loaded tokenizer identity mismatch")
    if getattr(tokenizer, "benchme_tokenizer_artifact_sha256", None) != TOKENIZER_ARTIFACT_SHA256:
        raise TokenizerMismatch("loaded tokenizer artifact mismatch")
    recipe = validate_pinned_v4_recipe(recipe)
    template = getattr(tokenizer, "chat_template", None)
    if isinstance(template, str) and template:
        template_sha = hashlib.sha256(template.encode("utf-8")).hexdigest()
    else:
        # The remote sidecar intentionally does not return template source.
        # Its fixed runner attests the exact template bytes and exposes only
        # this hash to the controller.
        template_sha = getattr(tokenizer, "benchme_chat_template_sha256", None)
        if not isinstance(template_sha, str) or len(template_sha) != 64:
            raise TokenizerMismatch("tokenizer chat template is unavailable")
    if tokenizer_attestation.get("chat_template_sha256") != template_sha:
        raise TokenizerMismatch("tokenizer chat template hash mismatch")
    identity = getattr(recipe, "identity", {})
    sampling = getattr(recipe, "sampling", {})
    if (
        identity.get("provider") != "qwen"
        or identity.get("model_repository") != TOKENIZER_IDENTITY["model_repository"]
        or identity.get("model_revision") != TOKENIZER_IDENTITY["model_revision"]
        or str(identity.get("precision", "")).lower() != "bf16"
        or sampling.get("enable_thinking") is not False
    ):
        raise TokenizerMismatch("recipe is not the pinned BF16 nonthinking Qwen recipe")
    try:
        from . import qwen
        messages = qwen.recipe_messages(recipe, prompt)
    except (ImportError, AttributeError, TypeError) as exc:
        raise TokenizerMismatch("provider message construction is unavailable") from exc
    messages_hash = hashlib.sha256(_canonical_json_bytes(messages)).hexdigest()
    try:
        value = tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            enable_thinking=False,
        )
    except TypeError as exc:
        raise TokenizerMismatch("tokenizer chat_template API signature does not match the pinned contract") from exc
    if not isinstance(value, (list, tuple)) or any(
        isinstance(item, bool) or not isinstance(item, int) for item in value
    ):
        raise TokenizerMismatch("tokenizer must return a sequence of integer token IDs")
    token_ids = tuple(value)
    token_hash = hashlib.sha256(_canonical_json_bytes(list(token_ids))).hexdigest()
    return PinnedTokenization(
        token_ids=token_ids,
        token_count=len(token_ids),
        token_ids_sha256=token_hash,
        messages=[dict(message) for message in messages],
        messages_sha256=messages_hash,
        chat_template_sha256=template_sha,
    )


def build_bounded_spec_context_from_bundle(
    bundle: GitBoundSourceBundle,
    *,
    tokenizer: Any,
    tokenizer_attestation: Mapping[str, Any],
    recipe: Any = None,
) -> BoundedSpecContext:
    """Build v4 context only from a verified parent/child git source bundle."""

    verify_source_diff_replay(bundle)
    for path, raw in bundle.parent_sources.items():
        if hashlib.sha256(raw).hexdigest() != bundle.parent_file_sha256.get(path):
            raise SpecContextError(f"frozen parent source hash mismatch: {path}")
    for path, raw in bundle.child_sources.items():
        if hashlib.sha256(raw).hexdigest() != bundle.child_file_sha256.get(path):
            raise SpecContextError(f"frozen child source hash mismatch: {path}")
    if hashlib.sha256(bundle.source_diff.encode("utf-8")).hexdigest() != bundle.source_diff_sha256:
        raise SpecContextError("frozen source diff hash mismatch")
    if len(bundle.source_paths) > CONTEXT_LIMITS["regions_total"]:
        raise ContextOverflow("more than eight changed source paths cannot enter v4 context")
    sources = {}
    for path in bundle.source_paths:
        try:
            sources[path] = bundle.parent_sources[path].decode("utf-8")
        except (KeyError, UnicodeDecodeError) as exc:
            raise SpecContextError(f"frozen parent source is unavailable: {path}") from exc
    _paths, hunks, _parsed_diff = _parse_diff(bundle.source_diff)
    # The strict git-bound bundle is the authoritative canonical source diff.
    # The parser intentionally normalizes away the optional hunk function
    # header, so using its rendered text here would break the frozen source
    # hash even though replay remains exact.
    canonical_diff = bundle.source_diff
    by_path = {path: tuple(item for item in hunks if item.path == path) for path in bundle.source_paths}
    all_regions = {path: _node_regions(sources[path], path, by_path[path]) for path in bundle.source_paths}
    truncated = False
    for path, regions_for_path in tuple(all_regions.items()):
        if len(regions_for_path) > CONTEXT_LIMITS["regions_per_path"]:
            # Primary regions are retained, but the omitted-region marker is
            # part of the frozen prompt and is never produced by a later caller.
            truncated = True
            all_regions[path] = regions_for_path[: CONTEXT_LIMITS["regions_per_path"]]
    primary = tuple(all_regions[path][0] for path in bundle.source_paths)
    text, lines, byte_count = _render_regions(primary, sources)
    prompt = prompts.build_spec_prompt(bundle.subject, canonical_diff, text)
    tokenized = count_pinned_qwen_tokens(
        tokenizer, recipe or _recipe_for_pinned_tokenizer(), prompt,
        tokenizer_attestation=tokenizer_attestation,
    )
    if lines > CONTEXT_LIMITS["source_lines"] or byte_count > CONTEXT_LIMITS["source_bytes"] or tokenized.token_count > CONTEXT_LIMITS["prompt_tokens"]:
        raise ContextOverflow("v4 source context exceeds the global line/byte/token caps")
    selected = list(primary)
    for path in bundle.source_paths:
        for region in all_regions[path][1:]:
            if len(selected) >= CONTEXT_LIMITS["regions_total"]:
                truncated = True
                continue
            candidate = tuple(selected + [region])
            candidate_text, candidate_lines, candidate_bytes = _render_regions(candidate, sources)
            candidate_prompt = prompts.build_spec_prompt(bundle.subject, canonical_diff, candidate_text)
            candidate_tokens = count_pinned_qwen_tokens(
                tokenizer, recipe or _recipe_for_pinned_tokenizer(), candidate_prompt,
                tokenizer_attestation=tokenizer_attestation,
            )
            if candidate_lines <= CONTEXT_LIMITS["source_lines"] and candidate_bytes <= CONTEXT_LIMITS["source_bytes"] and candidate_tokens.token_count <= CONTEXT_LIMITS["prompt_tokens"]:
                selected.append(region)
                text, lines, byte_count, prompt, tokenized = (
                    candidate_text, candidate_lines, candidate_bytes, candidate_prompt, candidate_tokens
                )
            else:
                truncated = True
    if truncated:
        text += ("\n" if text else "") + "# [bounded-context: secondary regions omitted deterministically]"
        prompt = prompts.build_spec_prompt(bundle.subject, canonical_diff, text)
        tokenized = count_pinned_qwen_tokens(
            tokenizer, recipe or _recipe_for_pinned_tokenizer(), prompt,
            tokenizer_attestation=tokenizer_attestation,
        )
        lines = len(text.splitlines())
        byte_count = len(text.encode("utf-8"))
    if lines > CONTEXT_LIMITS["source_lines"] or byte_count > CONTEXT_LIMITS["source_bytes"] or tokenized.token_count > CONTEXT_LIMITS["prompt_tokens"]:
        raise ContextOverflow("bounded-context marker exceeds the v4 caps")
    context_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return BoundedSpecContext(
        context_version=CONTEXT_VERSION,
        lint_version=LINT_V2_VERSION,
        lint_sha256=prompts.SPEC_LEAK_LINT_V2_SHA256,
        tokenizer_sha256=TOKENIZER_SHA256,
        canonical_reference_diff=canonical_diff,
        context_text=text,
        prompt=prompt,
        prompt_sha256=hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        spec_prompt_sha256=hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        prompt_tokens=tokenized.token_count,
        source_lines=lines,
        source_bytes=byte_count,
        represented_paths=tuple(bundle.source_paths),
        selected_regions=tuple((item.path, item.start, item.end, item.kind, item.name) for item in selected),
        truncated=truncated,
        capsule_sha256=bundle.capsule_sha256,
        parent_sha256=bundle.parent_sha256,
        child_sha256=bundle.child_sha256,
        subject_sha256=hashlib.sha256(bundle.subject.encode("utf-8")).hexdigest(),
        parent_file_sha256=dict(bundle.parent_file_sha256),
        child_file_sha256=dict(bundle.child_file_sha256),
        source_diff_sha256=bundle.source_diff_sha256,
        context_sha256=context_hash,
        token_ids_sha256=tokenized.token_ids_sha256,
        token_ids_count=tokenized.token_count,
        token_ids=tokenized.token_ids,
        exact_messages_sha256=tokenized.messages_sha256,
        chat_template_sha256=tokenized.chat_template_sha256,
        provenance_sha256=hashlib.sha256(
            _canonical_json_bytes(
                {
                    "capsule_sha256": bundle.capsule_sha256,
                    "parent_sha256": bundle.parent_sha256,
                    "child_sha256": bundle.child_sha256,
                    "source_diff_sha256": bundle.source_diff_sha256,
                    "context_sha256": context_hash,
                    "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                }
            )
        ).hexdigest(),
    )


def _source_symbol_table(source: bytes | str, path: str) -> set[str]:
    if isinstance(source, bytes):
        try:
            source = source.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SpecContextError(f"source is not UTF-8: {path}") from exc
    if not isinstance(source, str):
        raise SpecContextError(f"source is not text: {path}")
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        raise SpecContextError(f"complete source is not parseable: {path}") from exc
    symbols: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbols.add(node.name)
        elif isinstance(node, ast.arg):
            symbols.add(node.arg)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                symbols.add(alias.asname or alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != "*":
                    symbols.add(alias.asname or alias.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            symbols.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            symbols.add(node.id)
    return symbols


def _source_symbol_kinds(source: bytes | str, path: str) -> dict[str, str]:
    """Return complete-source symbols with the Council lint category."""

    if isinstance(source, bytes):
        try:
            source = source.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SpecContextError(f"source is not UTF-8: {path}") from exc
    if not isinstance(source, str):
        raise SpecContextError(f"source is not text: {path}")
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        raise SpecContextError(f"complete source is not parseable: {path}") from exc
    result: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            result[node.name] = "definition"
        elif isinstance(node, ast.arg):
            result.setdefault(node.arg, "assignment")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                result.setdefault(alias.asname or alias.name.split(".", 1)[0], "assignment")
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != "*":
                    result.setdefault(alias.asname or alias.name, "assignment")
        elif isinstance(node, ast.ExceptHandler) and node.name:
            result.setdefault(node.name, "assignment")
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            result.setdefault(node.id, "assignment")
    return result


def introduced_symbols_v2_from_sources(
    parent_sources: Mapping[str, bytes | str], child_sources: Mapping[str, bytes | str]
) -> tuple[str, ...]:
    """Compare complete AST symbol tables; never infer symbols from diff lines."""

    parent_paths = {_safe_source_path(path) for path in parent_sources}
    child_paths = {_safe_source_path(path) for path in child_sources}
    if parent_paths != child_paths:
        raise SpecContextError("parent/child source path sets differ")
    introduced: set[str] = set()
    for path in sorted(parent_paths):
        introduced.update(
            _source_symbol_table(child_sources[path], path)
            - _source_symbol_table(parent_sources[path], path)
        )
    return tuple(sorted(introduced))


def _identifier_occurs_exact(text: str, identifier: str) -> bool:
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(identifier) + r"(?![A-Za-z0-9_])", text) is not None


def _identifier_occurs_code_styled(text: str, identifier: str) -> bool:
    return re.search(r"(?:`|['\"])" + re.escape(identifier) + r"(?:`|['\"])", text) is not None


def spec_leaks_v2_from_sources(
    spec_text: str,
    parent_sources: Mapping[str, bytes | str],
    child_sources: Mapping[str, bytes | str],
) -> list[str]:
    if not isinstance(spec_text, str):
        raise TypeError("spec_text must be a string")
    parent_paths = {_safe_source_path(path) for path in parent_sources}
    child_paths = {_safe_source_path(path) for path in child_sources}
    if parent_paths != child_paths:
        raise SpecContextError("parent/child source path sets differ")
    parent_tables = {
        path: _source_symbol_kinds(parent_sources[path], path) for path in parent_sources
    }
    child_tables = {
        path: _source_symbol_kinds(child_sources[path], path) for path in child_sources
    }
    introduced = {
        name: kind
        for path in child_tables
        for name, kind in child_tables[path].items()
        if name not in parent_tables[path]
    }
    leaked = []
    for identifier, kind in sorted(introduced.items()):
        # Definitions/classes are exact identifier evidence. Assignment/local
        # identifiers use Council's conservative code-style/distinctiveness
        # rule; ordinary prose words therefore remain non-leaks.
        if kind == "definition":
            if _identifier_occurs_exact(spec_text, identifier):
                leaked.append(identifier)
            continue
        distinctive = "_" in identifier or any(char.isupper() for char in identifier)
        if _identifier_occurs_code_styled(spec_text, identifier) or (
            distinctive and _identifier_occurs_exact(spec_text, identifier)
        ):
            leaked.append(identifier)
    return sorted(set(leaked))


def persist_v4_freeze(path: Path | str, record: Mapping[str, Any]) -> str:
    target = Path(path)
    payload = dict(record)
    expected = payload.get("freeze_sha256")
    body = dict(payload)
    body.pop("freeze_sha256", None)
    actual = hashlib.sha256(_canonical_json_bytes(body)).hexdigest()
    if expected != actual:
        raise SpecContextError("freeze record hash mismatch before persistence")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as handle:
        data = (_canonical_json_bytes(payload) + b"\n")
        handle.write(data)
        handle.flush()
    return actual


def load_verified_v4_freeze(
    path: Path | str,
    *,
    experiment_id: str,
    expected_controller_sha256: str | None = None,
    expected_profile_sha256: str | None = None,
) -> dict[str, Any]:
    target = Path(path)
    if not target.is_file():
        raise SpecContextError("verified persisted v4 freeze record does not exist")
    try:
        record = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise SpecContextError("persisted v4 freeze record is unreadable") from exc
    if not isinstance(record, dict) or record.get("schema_version") != 2:
        raise SpecContextError("active v4 freeze requires schema 2")
    expected = record.get("freeze_sha256")
    body = dict(record)
    body.pop("freeze_sha256", None)
    if not isinstance(expected, str) or hashlib.sha256(_canonical_json_bytes(body)).hexdigest() != expected:
        raise SpecContextError("persisted v4 freeze hash mismatch")
    allowed_ids = {SPEC_INPUT_EXPERIMENT_ID, ALTERNATE_EXPERIMENT_ID}
    if experiment_id not in allowed_ids:
        raise SpecContextError("v4 freeze requires an exact preregistered experiment ID")
    validate_pinned_v4_recipe()
    if (
        record.get("context_version") != CONTEXT_VERSION
        or record.get("tokenizer_identity") != dict(TOKENIZER_IDENTITY)
        or record.get("tokenizer_sha256") != TOKENIZER_SHA256
        or record.get("tokenizer_artifact_sha256") != TOKENIZER_ARTIFACT_SHA256
        or record.get("caps") != CONTEXT_LIMITS
    ):
        raise SpecContextError("persisted v4 context/tokenizer identity mismatch")
    apparatus_hashes, image_digest = current_v4_apparatus_hashes()
    if record.get("apparatus_hashes") != apparatus_hashes or record.get("image_digest") != image_digest:
        raise SpecContextError("persisted v4 apparatus/image identity is stale")
    if record.get("controller_sha256") != apparatus_hashes["generation_controller"] or record.get("profile_sha256") != apparatus_hashes["profile"]:
        raise SpecContextError("persisted v4 controller/profile identity is stale")
    fresh_selection = record.get("fresh_selection")
    if not isinstance(fresh_selection, dict):
        raise SpecContextError("persisted v4 fresh-selection provenance is missing")
    if not set(PRIOR_VALID_CAPSULES).issubset(set(fresh_selection.get("excluded_capsules", ()) or ())):
        raise SpecContextError("persisted v4 exclusion set is incomplete")
    if not set(PRIOR_VALID_EXPERIMENTS).issubset(set(fresh_selection.get("excluded_experiments", ()) or ())):
        raise SpecContextError("persisted v4 experiment exclusion set is incomplete")
    if fresh_selection.get("prior_outcome_identities") != []:
        raise SpecContextError("persisted v4 selection contains prior outcome identities")
    if expected_controller_sha256 is not None and record.get("controller_sha256") != expected_controller_sha256:
        raise SpecContextError("persisted v4 controller identity mismatch")
    if expected_profile_sha256 is not None and record.get("profile_sha256") != expected_profile_sha256:
        raise SpecContextError("persisted v4 profile identity mismatch")
    cases = record.get("cases")
    if not isinstance(cases, list) or len(cases) != 3:
        raise SpecContextError("persisted v4 freeze must contain exactly three cases")
    capsule_ids = [case.get("capsule_sha") for case in cases if isinstance(case, dict)]
    if len(capsule_ids) != 3 or len(set(capsule_ids)) != 3 or any(item in PRIOR_VALID_CAPSULES for item in capsule_ids):
        raise SpecContextError("persisted v4 freeze has reused or prior capsule identities")
    if (
        record.get("spec_input_experiment_id") != SPEC_INPUT_EXPERIMENT_ID
        or record.get("alternate_experiment_id") != ALTERNATE_EXPERIMENT_ID
    ):
        raise SpecContextError("persisted v4 freeze must bind both active experiment IDs")
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            raise SpecContextError("persisted v4 case is malformed")
        for field in ("capsule_sha", "parent_sha", "child_sha", "spec_prompt_sha256", "dsh_task_prompt_sha256", "context_sha256", "source_diff_sha256"):
            if field.endswith("sha"):
                _require_git_sha(case.get(field), f"case.{field}")
            elif not isinstance(case.get(field), str) or not re.fullmatch(r"[0-9a-f]{64}", case[field]):
                raise SpecContextError(f"case.{field} is not a SHA-256")
        if case.get("child_sha") != case.get("capsule_sha"):
            raise SpecContextError("persisted v4 child/capsule identity mismatch")
        if case.get("slot") != ("small_single", "large_single", "multi")[index]:
            raise SpecContextError("persisted v4 case order/stratum mismatch")
        if len(case.get("source_paths", ())) > CONTEXT_LIMITS["regions_total"]:
            raise SpecContextError("persisted v4 case exceeds changed-path cap")
        if case.get("represented_paths") != case.get("source_paths"):
            raise SpecContextError("persisted v4 context does not represent every source path")
        if isinstance(case.get("source_lines"), bool) or not isinstance(case.get("source_lines"), int) or case["source_lines"] < 0 or case["source_lines"] > CONTEXT_LIMITS["source_lines"]:
            raise SpecContextError("persisted v4 source line cap mismatch")
        if isinstance(case.get("source_bytes"), bool) or not isinstance(case.get("source_bytes"), int) or case["source_bytes"] < 0 or case["source_bytes"] > CONTEXT_LIMITS["source_bytes"]:
            raise SpecContextError("persisted v4 source byte cap mismatch")
        regions = case.get("selected_regions")
        if not isinstance(regions, list) or len(regions) > CONTEXT_LIMITS["regions_total"]:
            raise SpecContextError("persisted v4 total region cap mismatch")
        region_counts = {}
        for region in regions:
            if not isinstance(region, list) or len(region) != 5 or region[0] not in case["source_paths"]:
                raise SpecContextError("persisted v4 region schema mismatch")
            if any(isinstance(region[index], bool) or not isinstance(region[index], int) for index in (1, 2)) or region[1] < 1 or region[2] < region[1] or region[2] - region[1] + 1 > 200:
                raise SpecContextError("persisted v4 region coordinates are invalid")
            region_counts[region[0]] = region_counts.get(region[0], 0) + 1
        if any(count > CONTEXT_LIMITS["regions_per_path"] for count in region_counts.values()):
            raise SpecContextError("persisted v4 per-path region cap mismatch")
        if isinstance(case.get("prompt_tokens"), bool) or not isinstance(case.get("prompt_tokens"), int) or case["prompt_tokens"] < 0 or case["prompt_tokens"] > CONTEXT_LIMITS["prompt_tokens"]:
            raise SpecContextError("persisted v4 prompt token cap mismatch")
        for field in ("subject_sha256", "source_diff_sha256", "exact_messages_sha256", "chat_template_sha256", "provenance_sha256"):
            if not isinstance(case.get(field), str) or not re.fullmatch(r"[0-9a-f]{64}", case[field]):
                raise SpecContextError(f"case.{field} is not a SHA-256")
        if not isinstance(case.get("context_text"), str) or not isinstance(case.get("spec_prompt"), str):
            raise SpecContextError("persisted v4 rendered context/prompt is missing")
        if hashlib.sha256(case["context_text"].encode("utf-8")).hexdigest() != case["context_sha256"]:
            raise SpecContextError("persisted v4 context hash mismatch")
        if hashlib.sha256(case["spec_prompt"].encode("utf-8")).hexdigest() != case["spec_prompt_sha256"]:
            raise SpecContextError("persisted v4 prompt hash mismatch")
        if not isinstance(case.get("canonical_reference_diff"), str) or hashlib.sha256(case["canonical_reference_diff"].encode("utf-8")).hexdigest() != case["source_diff_sha256"]:
            raise SpecContextError("persisted v4 source diff hash mismatch")
        if not isinstance(case.get("source_paths"), list) or not case["source_paths"]:
            raise SpecContextError("persisted v4 source paths are missing")
        for path_name in case["source_paths"]:
            _safe_source_path(path_name)
        for map_name in ("parent_file_sha256", "child_file_sha256"):
            hashes = case.get(map_name)
            if not isinstance(hashes, dict) or set(hashes) != set(case["source_paths"]):
                raise SpecContextError(f"persisted v4 {map_name} keys mismatch")
            for path_name, digest in hashes.items():
                if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                    raise SpecContextError(f"persisted v4 {map_name} digest mismatch: {path_name}")
        if isinstance(case.get("token_ids_count"), bool) or not isinstance(case.get("token_ids_count"), int) or case["token_ids_count"] < 0:
            raise SpecContextError("persisted v4 token ID count is invalid")
        if case["prompt_tokens"] != case["token_ids_count"]:
            raise SpecContextError("persisted v4 prompt/token count mismatch")
        token_ids = case.get("token_ids")
        if not isinstance(token_ids, list) or any(isinstance(item, bool) or not isinstance(item, int) or item < 0 for item in token_ids):
            raise SpecContextError("persisted v4 token IDs are missing or invalid")
        if len(token_ids) != case["token_ids_count"]:
            raise SpecContextError("persisted v4 token ID count does not match token IDs")
        for field in ("token_ids_sha256", "exact_messages_sha256", "chat_template_sha256"):
            if not isinstance(case.get(field), str) or not re.fullmatch(r"[0-9a-f]{64}", case[field]):
                raise SpecContextError(f"persisted v4 {field} is invalid")
        if hashlib.sha256(_canonical_json_bytes(token_ids)).hexdigest() != case["token_ids_sha256"]:
            raise SpecContextError("persisted v4 token ID hash mismatch")
        if case.get("tokenizer_sha256") != TOKENIZER_SHA256:
            raise SpecContextError("persisted v4 case tokenizer identity mismatch")
        if case.get("lint_version") != LINT_V2_VERSION or case.get("lint_sha256") != prompts.SPEC_LEAK_LINT_V2_SHA256:
            raise SpecContextError("persisted v4 lint identity mismatch")
    return record
