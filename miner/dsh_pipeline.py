"""Typed, controller-side contracts for alternate and semantic DSH runs.

The model-facing objects in this module are deliberately smaller than the
controller's evidence.  Alternate requests contain an accepted specification
and source bytes, but no reference fix or oracle.  Semantic requests contain
only virtual region files and the frozen reference context, never a checkout
or test material.  All source reconstruction and validation remains on the
controller side.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import difflib
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
from types import MappingProxyType
from typing import Any, Mapping

from miner.deepseek_harness import WorkspaceSnapshot, snapshot_workspace
from miner.regions import Region, region_contains
from miner.splice import SpliceError, splice_all


_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_GIT_SHA = re.compile(r"^[0-9a-f]{40}$")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?$")
CONFIDENCE_LEVELS = ("high", "medium", "low")
_FORBIDDEN_COMPONENTS = {".git", ".hg", ".svn", "tests", "test", "__pycache__"}
_SECRET_WORDS = ("credential", "secret", "token", "password", "passwd", ".env")


class SemanticValidationError(ValueError):
    """A semantic result was malformed or failed a fail-closed guard."""


def _hash(value: object, field: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ValueError(f"{field} must be a lowercase SHA-256")
    return value


def _git_sha(value: object, field: str) -> str:
    if not isinstance(value, str) or not _GIT_SHA.fullmatch(value):
        raise ValueError(f"{field} must be a lowercase commit SHA")
    return value


def _relative(value: object, field: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise ValueError(f"{field} must be a repository-relative POSIX path")
    if value.startswith(("/", "\\")) or value.startswith(("//", "\\\\")):
        raise ValueError(f"{field} must be a repository-relative POSIX path")
    if re.match(r"^[A-Za-z]:", value):
        raise ValueError(f"{field} must be a repository-relative POSIX path")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or value == ".":
        raise ValueError(f"{field} must be a repository-relative POSIX path")
    return value


def _freeze_mapping(mapping: Mapping[str, Any], field: str) -> MappingProxyType:
    if not isinstance(mapping, Mapping):
        raise TypeError(f"{field} must be a mapping")
    return MappingProxyType({key: mapping[key] for key in sorted(mapping)})


def _is_hidden(path: str) -> bool:
    return any(part.startswith(".") for part in PurePosixPath(path).parts)


def _is_test_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return any(part in _FORBIDDEN_COMPONENTS or part.startswith("test_") for part in parts)


def _is_credential_path(path: str) -> bool:
    lowered = path.lower()
    return any(word in lowered for word in _SECRET_WORDS)


def _check_write_paths(paths: tuple[str, ...], field: str) -> tuple[str, ...]:
    if not isinstance(paths, tuple):
        paths = tuple(paths)
    clean = tuple(sorted({_relative(path, field) for path in paths}))
    if not clean:
        raise ValueError(f"{field} must be nonempty")
    if any(_is_hidden(path) or _is_test_path(path) or _is_credential_path(path) for path in clean):
        raise ValueError(f"{field} contains a forbidden path")
    return clean


def _check_terminal_artifacts(
    artifacts: tuple[str, ...], allowed_evidence_paths: tuple[str, ...]
) -> tuple[str, ...]:
    if not isinstance(artifacts, tuple):
        artifacts = tuple(artifacts)
    clean = tuple(sorted({_relative(path, "required_terminal_artifacts") for path in artifacts}))
    if not clean:
        raise ValueError("required_terminal_artifacts must be nonempty")
    if any(_is_hidden(path) or _is_test_path(path) or _is_credential_path(path) for path in clean):
        raise ValueError("required_terminal_artifacts contains a forbidden path")
    if not set(clean).issubset(set(allowed_evidence_paths)):
        raise ValueError("required_terminal_artifacts must be a subset of allowed_evidence_paths")
    return clean


@dataclass(frozen=True, slots=True)
class AlternateRequest:
    capsule_sha: str
    parent_sha: str
    subject: str
    spec_text: str
    spec_sha256: str
    spec_provenance: str
    source_paths: Mapping[str, bytes]
    allowed_write_paths: tuple[str, ...]

    def __post_init__(self) -> None:
        _git_sha(self.capsule_sha, "capsule_sha")
        _git_sha(self.parent_sha, "parent_sha")
        if not isinstance(self.subject, str) or not self.subject.strip():
            raise ValueError("subject must be nonempty")
        if not isinstance(self.spec_text, str) or not self.spec_text.strip():
            raise ValueError("spec_text must be nonempty")
        _hash(self.spec_sha256, "spec_sha256")
        if hashlib.sha256(self.spec_text.encode("utf-8")).hexdigest() != self.spec_sha256:
            raise ValueError("spec_sha256 does not match spec_text")
        if not isinstance(self.spec_provenance, str) or not self.spec_provenance.strip():
            raise ValueError("spec_provenance must be nonempty")
        if not isinstance(self.source_paths, Mapping):
            raise TypeError("source_paths must be a mapping")
        frozen_sources: dict[str, bytes] = {}
        for raw_path, content in self.source_paths.items():
            path = _relative(raw_path, "source_paths")
            if not isinstance(content, bytes):
                raise TypeError("source_paths values must be bytes")
            frozen_sources[path] = content
        object.__setattr__(self, "source_paths", MappingProxyType(dict(sorted(frozen_sources.items()))))
        object.__setattr__(self, "allowed_write_paths", _check_write_paths(self.allowed_write_paths, "allowed_write_paths"))
        if not set(self.allowed_write_paths).issubset(set(frozen_sources)):
            raise ValueError("allowed_write_paths must be present in source_paths")


@dataclass(frozen=True, slots=True)
class FullSourceSemanticRequest:
    capsule_sha: str
    parent_sha: str
    subject: str
    angle: str
    reference_source_diff: str
    buggy_parent_source: Mapping[str, bytes]
    gold_applied_source: Mapping[str, bytes]
    allowed_write_paths: tuple[str, ...]
    buggy_parent_source_sha256: str
    gold_applied_source_sha256: str
    reference_source_diff_sha256: str

    def __post_init__(self) -> None:
        _git_sha(self.capsule_sha, "capsule_sha")
        _git_sha(self.parent_sha, "parent_sha")
        if not isinstance(self.subject, str) or not self.subject.strip():
            raise ValueError("subject must be nonempty")
        if not isinstance(self.angle, str) or not self.angle.strip():
            raise ValueError("angle must be nonempty")
        if not isinstance(self.reference_source_diff, str) or not self.reference_source_diff.strip():
            raise ValueError("reference_source_diff must be nonempty")
        if not isinstance(self.buggy_parent_source, Mapping) or not isinstance(self.gold_applied_source, Mapping):
            raise TypeError("source trees must be mappings")
        buggy = { _relative(path, "buggy_parent_source"): value for path, value in self.buggy_parent_source.items() }
        gold = { _relative(path, "gold_applied_source"): value for path, value in self.gold_applied_source.items() }
        if set(buggy) != set(gold) or any(not isinstance(value, bytes) for value in (*buggy.values(), *gold.values())):
            raise ValueError("source trees must have identical paths and byte values")
        if any(_is_hidden(path) or _is_test_path(path) or _is_credential_path(path) for path in gold):
            raise ValueError("source trees contain a forbidden path")
        touched = tuple(sorted(path for path in gold if buggy[path] != gold[path]))
        if not touched or tuple(sorted(self.allowed_write_paths)) != touched:
            raise ValueError("allowed_write_paths must equal gold-touched source paths")
        def tree_hash(tree: Mapping[str, bytes]) -> str:
            payload = b"".join(path.encode() + b"\0" + tree[path] for path in sorted(tree))
            return hashlib.sha256(payload).hexdigest()
        for value, tree, field in ((self.buggy_parent_source_sha256, buggy, "buggy_parent_source_sha256"), (self.gold_applied_source_sha256, gold, "gold_applied_source_sha256")):
            if not _SHA256.fullmatch(value) or value != tree_hash(tree):
                raise ValueError(f"{field} does not match source tree")
        if not _SHA256.fullmatch(self.reference_source_diff_sha256) or hashlib.sha256(self.reference_source_diff.encode()).hexdigest() != self.reference_source_diff_sha256:
            raise ValueError("reference_source_diff_sha256 does not match reference_source_diff")
        diff_paths = set(re.findall(r"^diff --git a/([^ ]+) b/([^ ]+)$", self.reference_source_diff, re.MULTILINE))
        if not diff_paths or {left for left, _ in diff_paths} != set(touched) or {right for _, right in diff_paths} != set(touched):
            raise ValueError("reference diff paths do not equal gold-touched paths")
        expected_parts = []
        for path in touched:
            try:
                old = buggy[path].decode("utf-8").splitlines(keepends=True)
                new = gold[path].decode("utf-8").splitlines(keepends=True)
            except UnicodeDecodeError as exc:
                raise ValueError("source trees must be UTF-8 for canonical reference diff") from exc
            expected_parts.append(f"diff --git a/{path} b/{path}\n")
            expected_parts.extend(difflib.unified_diff(old, new, fromfile=f"a/{path}", tofile=f"b/{path}", n=3))
        if self.reference_source_diff != "".join(expected_parts):
            raise ValueError("reference_source_diff does not equal computed source transition")
        object.__setattr__(self, "buggy_parent_source", MappingProxyType(dict(sorted(buggy.items()))))
        object.__setattr__(self, "gold_applied_source", MappingProxyType(dict(sorted(gold.items()))))
        object.__setattr__(self, "allowed_write_paths", touched)


def _coerce_region(value: object, field: str) -> Region:
    if isinstance(value, Region):
        region = value
    elif isinstance(value, Mapping):
        try:
            region = Region(int(value["start"]), int(value["end"]), str(value["kind"]), str(value["name"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{field} contains an invalid region") from exc
    else:
        raise TypeError(f"{field} must contain Region values")
    if region.start < 1 or region.end < region.start or not region.kind or not region.name:
        raise ValueError(f"{field} contains an invalid region")
    return region


@dataclass(frozen=True, slots=True)
class SemanticRequest:
    capsule_sha: str
    parent_sha: str
    subject: str
    angle: str
    reference_source_diff: str
    region_maps: Mapping[str, tuple[Region, ...]]
    virtual_files: Mapping[str, str]
    virtual_file_hashes: Mapping[str, str]

    def __post_init__(self) -> None:
        _git_sha(self.capsule_sha, "capsule_sha")
        _git_sha(self.parent_sha, "parent_sha")
        if not isinstance(self.subject, str) or not self.subject.strip():
            raise ValueError("subject must be nonempty")
        if not isinstance(self.angle, str) or not self.angle.strip():
            raise ValueError("angle must be nonempty")
        if not isinstance(self.reference_source_diff, str) or not self.reference_source_diff.strip():
            raise ValueError("reference_source_diff must be nonempty")
        if not isinstance(self.region_maps, Mapping) or not self.region_maps:
            raise ValueError("region_maps must be nonempty")
        clean_regions: dict[str, tuple[Region, ...]] = {}
        for raw_path, raw_regions in self.region_maps.items():
            path = _relative(raw_path, "region_maps")
            if _is_hidden(path) or _is_test_path(path) or _is_credential_path(path):
                raise ValueError("region_maps contains a forbidden path")
            if not raw_regions:
                raise ValueError("region_maps cannot contain empty region lists")
            clean_regions[path] = tuple(_coerce_region(item, f"region_maps[{path}]") for item in raw_regions)
        if not isinstance(self.virtual_files, Mapping) or set(self.virtual_files) != set(clean_regions):
            raise ValueError("virtual_files must exactly match region_maps")
        clean_files: dict[str, str] = {}
        for raw_path, text in self.virtual_files.items():
            path = _relative(raw_path, "virtual_files")
            if path not in clean_regions or not isinstance(text, str) or not text:
                raise ValueError("virtual_files contains an invalid file")
            clean_files[path] = text
        if not isinstance(self.virtual_file_hashes, Mapping) or set(self.virtual_file_hashes) != set(clean_files):
            raise ValueError("virtual_file_hashes must exactly match virtual_files")
        clean_hashes = {path: _hash(self.virtual_file_hashes[path], f"virtual_file_hashes[{path}]") for path in clean_files}
        for path, text in clean_files.items():
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != clean_hashes[path]:
                raise ValueError(f"virtual_file_hashes[{path}] does not match virtual_files")
        object.__setattr__(self, "region_maps", MappingProxyType(dict(sorted(clean_regions.items()))))
        object.__setattr__(self, "virtual_files", MappingProxyType(dict(sorted(clean_files.items()))))
        object.__setattr__(self, "virtual_file_hashes", MappingProxyType(dict(sorted(clean_hashes.items()))))


@dataclass(frozen=True, slots=True)
class VirtualRegionMap:
    files: Mapping[str, str]
    source_paths: Mapping[str, str]
    region_maps: Mapping[str, tuple[Region, ...]]
    file_hashes: Mapping[str, str]

    @property
    def virtual_files(self) -> Mapping[str, str]:
        return self.files

    @property
    def virtual_file_hashes(self) -> Mapping[str, str]:
        return self.file_hashes


@dataclass(frozen=True, slots=True)
class DshTreatmentPlan:
    family: str
    immutable_key: str
    prompt_sha256: str
    profile_sha256: str
    plugin_sha256: str
    image_digest: str
    source_tree_sha256: str
    allowed_evidence_paths: tuple[str, ...]
    allowed_write_paths: tuple[str, ...]
    required_terminal_artifacts: tuple[str, ...]
    max_model_steps: int = 16
    max_response_tokens: int = 8192
    wall_timeout_seconds: int = 900
    treatment_name: str = "legacy"

    def __post_init__(self) -> None:
        if self.family not in {"alternate", "semantic"}:
            raise ValueError("family must be alternate or semantic")
        if self.treatment_name not in {"legacy", "full-pilot-standard"}:
            raise ValueError("unknown treatment_name")
        if not isinstance(self.immutable_key, str) or not self.immutable_key.strip():
            raise ValueError("immutable_key must be nonempty")
        for field in ("prompt_sha256", "profile_sha256", "plugin_sha256", "source_tree_sha256"):
            _hash(getattr(self, field), field)
        if not isinstance(self.image_digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", self.image_digest):
            raise ValueError("image_digest must be a sha256 digest")
        object.__setattr__(self, "allowed_evidence_paths", _check_write_paths(self.allowed_evidence_paths, "allowed_evidence_paths"))
        object.__setattr__(self, "allowed_write_paths", _check_write_paths(self.allowed_write_paths, "allowed_write_paths"))
        object.__setattr__(
            self,
            "required_terminal_artifacts",
            _check_terminal_artifacts(self.required_terminal_artifacts, self.allowed_evidence_paths),
        )
        expected = (32, 16384, 1800) if self.treatment_name == "full-pilot-standard" else (16, 8192, 900)
        if (self.max_model_steps, self.max_response_tokens, self.wall_timeout_seconds) != expected:
            raise ValueError("DSH limits do not match the named treatment")

    def canonical(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "immutable_key": self.immutable_key,
            "prompt_sha256": self.prompt_sha256,
            "profile_sha256": self.profile_sha256,
            "plugin_sha256": self.plugin_sha256,
            "image_digest": self.image_digest,
            "source_tree_sha256": self.source_tree_sha256,
            "allowed_evidence_paths": list(self.allowed_evidence_paths),
            "allowed_write_paths": list(self.allowed_write_paths),
            "required_terminal_artifacts": list(self.required_terminal_artifacts),
            "max_model_steps": self.max_model_steps,
            "max_response_tokens": self.max_response_tokens,
            "wall_timeout_seconds": self.wall_timeout_seconds,
            "treatment_name": self.treatment_name,
        }

    def plan_sha256(self) -> str:
        payload = json.dumps(self.canonical(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class SemanticFinalization:
    files: Mapping[str, str]
    changed_paths: tuple[str, ...]
    patch: str
    patch_sha256: str
    claim: Mapping[str, str]


def render_alternate_prompt(request: AlternateRequest) -> str:
    """Build the alternate prompt without fix, test, or oracle context."""
    paths = "\n".join(f"- {path}" for path in request.allowed_write_paths)
    return (
        "Implement the required observable behaviour in the disposable source workspace.\n\n"
        f"COMMIT SUBJECT: {request.subject}\n\n"
        f"ACCEPTED BEHAVIOURAL SPECIFICATION:\n{request.spec_text}\n\n"
        "Only these source paths may be changed:\n"
        f"{paths}\n"
        "Do not use Git history, tests, credentials, network access, or hidden files. "
        "Inspect the final target and call finish_edit exactly once."
    )


def render_semantic_prompt(request: SemanticRequest) -> str:
    """Build the semantic prompt from virtual paths and frozen region context."""
    paths = "\n".join(f"- {path}" for path in request.virtual_files)
    return (
        "Produce one plausible but intentionally wrong local semantic mutation.\n\n"
        f"COMMIT SUBJECT: {request.subject}\n"
        f"MUTATION ANGLE: {request.angle}\n\n"
        "The editable workspace contains only deterministic virtual region files:\n"
        f"{paths}\n\n"
        "REFERENCE SOURCE DIFF (controller-frozen context):\n"
        f"{request.reference_source_diff}\n\n"
        "Do not use a repository, tests, an alternate specification, an oracle, Git history, "
        "credentials, or execution feedback. Call finish_semantic_edit exactly once with a "
        "nonempty why_wrong, concrete distinguishing_input, and confidence high, medium, or low."
    )


def render_full_source_semantic_prompt(request: FullSourceSemanticRequest) -> str:
    paths = "\n".join(f"- {path}" for path in request.allowed_write_paths)
    return (
        "The workspace starts from the correct reference implementation. Inspect the complete repository source "
        "using Bash or the editor and produce one plausible but intentionally wrong mutation.\n\n"
        f"COMMIT SUBJECT: {request.subject}\nMUTATION ANGLE: {request.angle}\n\n"
        f"REFERENCE SOURCE DIFF:\n{request.reference_source_diff}\n\n"
        "Only these source paths may be edited:\n" f"{paths}\n"
        "Do not inspect or edit tests, hidden files, credentials, Git, or use network access. "
        "Call finish_semantic_edit exactly once with why_wrong, distinguishing_input, and confidence."
    )


def _ensure_empty(destination: Path) -> None:
    if destination.is_symlink():
        raise ValueError("destination must not be a symlink")
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("destination must be empty")
    destination.mkdir(parents=True, exist_ok=True)


def _safe_destination_target(destination: Path, relative: str) -> Path:
    root = destination.resolve()
    target = (destination / Path(relative)).resolve()
    if target != root and not target.is_relative_to(root):
        raise ValueError("staged target escaped destination")
    return target


def stage_alternate_workspace(request: AlternateRequest, destination: Path | str) -> WorkspaceSnapshot:
    """Write only safe source bytes and return their authoritative preimage."""
    destination_path = Path(destination)
    _ensure_empty(destination_path)
    for relative, content in request.source_paths.items():
        if _is_hidden(relative) or _is_test_path(relative) or _is_credential_path(relative):
            continue
        target = _safe_destination_target(destination_path, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return snapshot_workspace(destination_path)


def stage_semantic_workspace(request: SemanticRequest, destination: Path | str) -> VirtualRegionMap:
    """Write exactly the deterministic virtual region files, never a checkout."""
    destination_path = Path(destination)
    _ensure_empty(destination_path)
    for relative, text in request.virtual_files.items():
        if _is_hidden(relative) or _is_test_path(relative) or _is_credential_path(relative):
            raise SemanticValidationError("forbidden_path: virtual file is not source-only")
        target = _safe_destination_target(destination_path, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="")
    return VirtualRegionMap(
        files=request.virtual_files,
        source_paths=MappingProxyType({path: path for path in request.virtual_files}),
        region_maps=request.region_maps,
        file_hashes=request.virtual_file_hashes,
    )


def stage_full_source_semantic_workspace(request: FullSourceSemanticRequest, destination: Path | str) -> WorkspaceSnapshot:
    destination_path = Path(destination)
    _ensure_empty(destination_path)
    for relative, content in request.gold_applied_source.items():
        target = _safe_destination_target(destination_path, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return snapshot_workspace(destination_path)


def validate_semantic_claim(claim: Mapping[str, object]) -> dict[str, str]:
    if not isinstance(claim, Mapping) or set(claim) != {"why_wrong", "distinguishing_input", "confidence"}:
        raise SemanticValidationError("malformed_claim: exact claim keys required")
    result: dict[str, str] = {}
    for field in ("why_wrong", "distinguishing_input"):
        value = claim[field]
        if not isinstance(value, str) or not value.strip():
            raise SemanticValidationError(f"malformed_claim: {field} must be nonempty")
        if value.strip().lower() in {"n/a", "na", "unknown", "none", "same"}:
            raise SemanticValidationError(f"malformed_claim: {field} must be concrete")
        result[field] = value.strip()
    confidence = claim["confidence"]
    if confidence not in CONFIDENCE_LEVELS:
        raise SemanticValidationError("malformed_claim: confidence must be high, medium, or low")
    result["confidence"] = confidence
    return result


def parse_semantic_finish_claim(raw: str | Path) -> dict[str, str]:
    """Extract exactly one validated canonical tool/call finish event from JSONL."""
    text = Path(raw).read_text(encoding="utf-8") if isinstance(raw, Path) else raw
    claims = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SemanticValidationError("malformed_session: invalid JSONL") from exc
        if not isinstance(event, Mapping):
            raise SemanticValidationError("malformed_session: event must be an object")
        if event.get("type") != "tool/call":
            continue
        data = event.get("data")
        if not isinstance(data, Mapping) or data.get("name") != "finish_semantic_edit":
            continue
        arguments = data.get("arguments")
        if not isinstance(arguments, str):
            raise SemanticValidationError("malformed_claim: arguments must be a JSON string")
        try:
            claims.append(validate_semantic_claim(json.loads(arguments)))
        except json.JSONDecodeError as exc:
            raise SemanticValidationError("malformed_claim: arguments are not valid JSON") from exc
    if not claims:
        raise SemanticValidationError("missing_claim: finish_semantic_edit was not persisted")
    if len(claims) != 1:
        raise SemanticValidationError("duplicate_claim: finish_semantic_edit must occur exactly once")
    return claims[0]


def _edited_virtual_files(edited: Mapping[str, str] | Path, expected: set[str]) -> dict[str, str]:
    if isinstance(edited, Path):
        if not edited.is_dir():
            raise SemanticValidationError("forbidden_path: virtual workspace is not a directory")
        found: dict[str, str] = {}
        for path in edited.rglob("*"):
            relative = path.relative_to(edited).as_posix()
            if path.is_symlink() or not path.is_file() or relative not in expected:
                raise SemanticValidationError(f"forbidden_path: {relative}")
            found[relative] = path.read_text(encoding="utf-8")
        files = found
    elif isinstance(edited, Mapping):
        files = dict(edited)
    else:
        raise TypeError("edited_virtual must be a mapping or directory")
    if set(files) != expected:
        extra = sorted(set(files) - expected)
        missing = sorted(expected - set(files))
        reason = extra[0] if extra else missing[0] if missing else "unknown"
        raise SemanticValidationError(f"forbidden_path: {reason}")
    for path, text in files.items():
        _relative(path, "edited_virtual")
        if not isinstance(text, str):
            raise SemanticValidationError(f"malformed_virtual: {path}")
    return files


def _returned_text(files: Mapping[str, str]) -> str:
    if len(files) == 1:
        return next(iter(files.values()))
    return "\n".join(f"### FILE: {path}\n{text}" for path, text in sorted(files.items()))


def _check_drift(old_source: str, new_source: str, regions: tuple[Region, ...]) -> bool:
    old_lines = old_source.splitlines()
    new_lines = new_source.splitlines()
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    for tag, i1, i2, _j1, _j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            if any(not region_contains(regions, line_no) for line_no in range(i1 + 1, i2 + 1)):
                return False
        elif tag == "insert" and not region_contains(regions, max(1, i1)):
            return False
    return True


def check_semantic_drift(old_source: str, new_source: str, regions: tuple[Region, ...]) -> bool:
    """Expose the existing region drift guard for controller-side tests."""
    return _check_drift(old_source, new_source, regions)


def _patch(old_sources: Mapping[str, str], new_sources: Mapping[str, str]) -> tuple[tuple[str, ...], str]:
    changed = tuple(sorted(path for path in old_sources if old_sources[path] != new_sources[path]))
    parts: list[str] = []
    for path in changed:
        parts.append("".join(difflib.unified_diff(
            old_sources[path].splitlines(keepends=True),
            new_sources[path].splitlines(keepends=True),
            fromfile=path,
            tofile=path,
        )))
    return changed, "".join(parts)


def _reference_path(raw_path: str, marker: str) -> str:
    path = raw_path.split("\t", 1)[0]
    if path == "/dev/null":
        raise SemanticValidationError("reference_invalid: null paths are not source patches")
    if path.startswith(marker + "/"):
        path = path[len(marker) + 1:]
    return _relative(path, "reference patch path")


def _apply_reference_hunks(
    source: str, hunks: list[tuple[int, int, int, int, list[str]]], path: str
) -> str:
    source_lines = source.splitlines()
    result = list(source_lines)
    source_length = len(source_lines)
    offset = 0
    previous_old_end: int | None = None
    previous_old_count: int | None = None
    previous_new_end: int | None = None
    previous_new_count: int | None = None
    for old_start, old_count, new_start, new_count, body in hunks:
        if old_count == 0:
            if not 0 <= old_start <= source_length:
                raise SemanticValidationError(f"reference_invalid: old hunk anchor out of bounds for {path}")
            old_position = old_start
        else:
            if old_start < 1 or old_start + old_count - 1 > source_length:
                raise SemanticValidationError(f"reference_invalid: old hunk range out of bounds for {path}")
            old_position = old_start - 1
        if old_count == 0 and new_count == 0:
            raise SemanticValidationError(f"reference_invalid: empty hunk for {path}")
        old_lines = [line[1:] for line in body if line.startswith((" ", "-"))]
        new_lines = [line[1:] for line in body if line.startswith((" ", "+"))]
        if len(old_lines) != old_count or len(new_lines) != new_count:
            raise SemanticValidationError(f"reference_invalid: hunk counts do not match for {path}")
        old_end = old_position + old_count
        if previous_old_end is not None and (
            old_position < previous_old_end
            or (old_position == previous_old_end and (old_count == 0 or previous_old_count == 0))
        ):
            raise SemanticValidationError(f"reference_invalid: overlapping old hunk ranges for {path}")
        position = old_position + offset
        if position < 0 or position + old_count > len(result):
            raise SemanticValidationError(f"reference_invalid: old hunk application range out of bounds for {path}")
        if result[position:position + len(old_lines)] != old_lines:
            raise SemanticValidationError(f"reference_invalid: hunk context mismatch for {path}")
        post_length = len(result) - old_count + new_count
        expected_new_start = position + 1 if new_count else position
        if new_start != expected_new_start:
            raise SemanticValidationError(f"reference_invalid: inconsistent new hunk coordinates for {path}")
        if new_count == 0:
            if not 0 <= new_start <= post_length:
                raise SemanticValidationError(f"reference_invalid: new hunk anchor out of bounds for {path}")
        elif new_start < 1 or new_start + new_count - 1 > post_length:
            raise SemanticValidationError(f"reference_invalid: new hunk range out of bounds for {path}")
        new_end = position + new_count
        if previous_new_end is not None and (
            position < previous_new_end
            or (position == previous_new_end and (new_count == 0 or previous_new_count == 0))
        ):
            raise SemanticValidationError(f"reference_invalid: overlapping new hunk ranges for {path}")
        result[position:position + len(old_lines)] = new_lines
        if len(result) != post_length or result[position:position + new_count] != new_lines:
            raise SemanticValidationError(f"reference_invalid: inconsistent produced postimage for {path}")
        offset += len(new_lines) - len(old_lines)
        previous_old_end = old_end
        previous_old_count = old_count
        previous_new_end = new_end
        previous_new_count = new_count
    if len(result) != source_length + offset:
        raise SemanticValidationError(f"reference_invalid: final produced postimage length mismatch for {path}")
    trailing_newline = source.endswith(("\n", "\r"))
    return "\n".join(result) + ("\n" if trailing_newline else "")


def _apply_reference_diff(reference_diff: str, original_sources: Mapping[str, str]) -> dict[str, str]:
    """Apply a strict unified/Git diff to authoritative source text.

    Git metadata and context formatting are ignored, but every file header,
    hunk coordinate, context line, and old/new line count must be valid. This
    deliberately refuses binary, rename, null-file, malformed, or fuzzy
    patches instead of treating an unapplied reference as equivalence evidence.
    """
    if not isinstance(reference_diff, str) or not reference_diff.strip():
        raise SemanticValidationError("reference_invalid: reference diff is empty")
    lines = reference_diff.splitlines()
    applied = dict(original_sources)
    seen_paths: set[str] = set()
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue
        if line.startswith(("GIT binary patch", "Binary files ", "old mode ", "new mode ", "similarity ", "rename ")):
            raise SemanticValidationError("reference_invalid: unsupported non-source Git patch")
        if line.startswith("diff --git ") or line.startswith("index "):
            index += 1
            continue
        if not line.startswith("--- "):
            raise SemanticValidationError(f"reference_invalid: expected file header at line {index + 1}")
        old_path = _reference_path(line[4:], "a")
        index += 1
        if index >= len(lines) or not lines[index].startswith("+++ "):
            raise SemanticValidationError("reference_invalid: missing new file header")
        new_path = _reference_path(lines[index][4:], "b")
        if old_path != new_path or old_path not in original_sources or old_path in seen_paths:
            raise SemanticValidationError("reference_invalid: path mismatch or duplicate file")
        seen_paths.add(old_path)
        index += 1
        hunks: list[tuple[int, int, int, int, list[str]]] = []
        while index < len(lines) and not lines[index].startswith(("diff --git ", "--- ")):
            if not lines[index].strip():
                index += 1
                continue
            match = _HUNK.fullmatch(lines[index])
            if not match:
                raise SemanticValidationError(f"reference_invalid: malformed hunk for {old_path}")
            old_start = int(match.group(1))
            old_count = int(match.group(2) or "1")
            new_start = int(match.group(3))
            new_count = int(match.group(4) or "1")
            index += 1
            body: list[str] = []
            while index < len(lines) and not lines[index].startswith(("@@ ", "diff --git ", "--- ")):
                hunk_line = lines[index]
                if hunk_line.startswith("\\ No newline") or not hunk_line.startswith((" ", "+", "-")):
                    raise SemanticValidationError(f"reference_invalid: malformed hunk body for {old_path}")
                body.append(hunk_line)
                index += 1
            hunks.append((old_start, old_count, new_start, new_count, body))
        if not hunks:
            raise SemanticValidationError(f"reference_invalid: file has no hunks for {old_path}")
        applied[old_path] = _apply_reference_hunks(original_sources[old_path], hunks, old_path)
    if not seen_paths:
        raise SemanticValidationError("reference_invalid: no source files in reference diff")
    return applied


def finalize_semantic(
    request: SemanticRequest,
    original_sources: Mapping[str, str],
    edited_virtual: Mapping[str, str] | Path,
    *,
    claim: Mapping[str, object] | str | Path,
    reference_sources: Mapping[str, str] | None = None,
) -> SemanticFinalization:
    """Splice virtual edits and reject every unsafe or uninformative result."""
    normalized_claim = parse_semantic_finish_claim(claim) if isinstance(claim, (str, Path)) else validate_semantic_claim(claim)
    if not isinstance(original_sources, Mapping) or set(original_sources) != set(request.region_maps):
        raise SemanticValidationError("forbidden_path: original source set mismatch")
    if any(not isinstance(path, str) or not isinstance(text, str) for path, text in original_sources.items()):
        raise SemanticValidationError("malformed_source: source text must be strings")
    files = _edited_virtual_files(edited_virtual, set(request.virtual_files))
    try:
        spliced = splice_all(dict(original_sources), dict(request.region_maps), _returned_text(files))
    except SpliceError as exc:
        raise SemanticValidationError(f"malformed_virtual: {exc}") from exc
    for path, text in spliced.items():
        try:
            ast.parse(text, filename=path)
        except SyntaxError as exc:
            raise SemanticValidationError(f"syntax: {path}") from exc
        if not check_semantic_drift(original_sources[path], text, request.region_maps[path]):
            raise SemanticValidationError(f"drift: {path}")
    changed_paths, patch = _patch(original_sources, spliced)
    if not patch:
        raise SemanticValidationError("no_change: semantic edit is empty")
    reference_sources_from_diff = _apply_reference_diff(request.reference_source_diff, original_sources)
    if dict(spliced) == reference_sources_from_diff:
        raise SemanticValidationError("reference_equivalent: generated edit equals applied reference")
    if reference_sources is not None and dict(spliced) == dict(reference_sources):
        raise SemanticValidationError("reference_equivalent: generated edit equals reference")
    return SemanticFinalization(
        files=MappingProxyType(dict(spliced)),
        changed_paths=changed_paths,
        patch=patch,
        patch_sha256=hashlib.sha256(patch.encode("utf-8")).hexdigest(),
        claim=MappingProxyType(normalized_claim),
    )


__all__ = [
    "AlternateRequest",
    "DshTreatmentPlan",
    "SemanticFinalization",
    "SemanticRequest",
    "SemanticValidationError",
    "VirtualRegionMap",
    "finalize_semantic",
    "check_semantic_drift",
    "render_alternate_prompt",
    "render_semantic_prompt",
    "stage_alternate_workspace",
    "stage_semantic_workspace",
    "FullSourceSemanticRequest",
    "render_full_source_semantic_prompt",
    "stage_full_source_semantic_workspace",
    "validate_semantic_claim",
    "parse_semantic_finish_claim",
]
