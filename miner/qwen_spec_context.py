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
import re
from types import MappingProxyType
from typing import Any, Callable, Mapping

try:
    from . import prompts
except ImportError:  # pragma: no cover - supports ``python miner/generate.py``
    import prompts  # type: ignore


CONTEXT_VERSION = "bounded-spec-context-v4"
LINT_V2_VERSION = prompts.SPEC_LEAK_LINT_V2_VERSION
SPEC_INPUT_EXPERIMENT_ID = "qwen38-task5-alternate-bounded-read-spec-input-v4"
ALTERNATE_EXPERIMENT_ID = "qwen38-task5-alternate-bounded-read-3case-v4"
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
TOKENIZER_IDENTITY = MappingProxyType(
    {
        "model_repository": "Qwen/Qwen3.8-27B",
        "model_revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
        "served_model_alias": "benchme-qwen3.8-27b-bf16",
        "engine_name": "vLLM",
        "engine_version": "0.27.1",
        "engine_commit": "6e448d0ea9bf3d88d898b65449ca6dc2aec170ac",
        "tokenize_endpoint": "/tokenize",
        "recipe_canonical_sha256_nonthinking": "5be63326db5a072b6c6d317e0978b24d38229318252e5367b1e031ee4adeba80",
        "recipe_canonical_sha256_thinking": "c1e31e432af1567452051a644845bf50c0bb44bf8343612995134968b902afff",
        "add_special_tokens": False,
        "chat_template_applied": True,
    }
)
TOKENIZER_SHA256 = "7452d434d3e17ffb653c385435c8378f20122174c5fbb001f87d5f15678ff62d"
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


def _canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def tokenizer_identity_sha256(identity: Mapping[str, Any]) -> str:
    if dict(identity) != dict(TOKENIZER_IDENTITY):
        raise TokenizerMismatch("tokenizer identity does not match the pinned Qwen apparatus")
    digest = hashlib.sha256(_canonical_json_bytes(dict(identity))).hexdigest()
    if digest != TOKENIZER_SHA256:
        raise TokenizerMismatch("tokenizer identity digest does not match the committed tokenizer artifact")
    return digest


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


def build_v4_freeze_record(
    selected_capsules: tuple[Mapping[str, Any], ...],
    contexts: Mapping[str, BoundedSpecContext],
    *,
    controller_sha256: str,
    profile_sha256: str,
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
    cases = []
    for row in selected_capsules:
        sha = row["sha"]
        if not isinstance(row.get("parent"), str) or not re.fullmatch(r"[0-9a-f]{40}", row["parent"]):
            raise SpecContextError(f"capsule {sha} has an invalid parent SHA")
        context = contexts.get(sha)
        if context is None:
            raise ContextOverflow(f"capsule {sha} has no completed context preflight")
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
                "slot": row["stratum"],
                "source_paths": list(declared_paths),
                "prompt_sha256": context.prompt_sha256,
                "context_sha256": hashlib.sha256(context.context_text.encode("utf-8")).hexdigest(),
                "tokenizer_sha256": context.tokenizer_sha256,
                "lint_version": context.lint_version,
                "lint_sha256": context.lint_sha256,
                "prompt_tokens": context.prompt_tokens,
                "source_lines": context.source_lines,
                "source_bytes": context.source_bytes,
                "truncated": context.truncated,
            }
        )
    record = {
        "schema_version": 1,
        "context_version": CONTEXT_VERSION,
        "spec_input_experiment_id": SPEC_INPUT_EXPERIMENT_ID,
        "alternate_experiment_id": ALTERNATE_EXPERIMENT_ID,
        "controller_sha256": controller_sha256,
        "profile_sha256": profile_sha256,
        "tokenizer_identity": dict(TOKENIZER_IDENTITY),
        "tokenizer_sha256": TOKENIZER_SHA256,
        "caps": dict(CONTEXT_LIMITS),
        "cases": cases,
    }
    record["freeze_sha256"] = hashlib.sha256(_canonical_json_bytes(record)).hexdigest()
    return record
