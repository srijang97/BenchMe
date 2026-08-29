"""Fail-closed path and source-staging primitives for the OpenCode pilot."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


class GuardPathError(ValueError):
    """Raised when a path or staged tree violates the guard contract."""


GuardError = GuardPathError

_DRIVE_PATH = re.compile(r"^[A-Za-z]:")
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
_EXCLUDED_COMPONENTS = {
    ".git",
    "__tests__",
    "__pycache__",
    "credential",
    "credentials",
    "secret",
    "secrets",
    "test",
    "tests",
}
_LOCAL_INSTRUCTIONS = {
    "agents.md",
    "claude.md",
    "copilot-instructions.md",
    "gemini.md",
    "opencode.md",
}
_CREDENTIAL_NAMES = {
    "auth.json",
    "credential.json",
    "credentials.json",
    "oauth.json",
    "oauth.yaml",
    "oauth.yml",
    "password.txt",
    "passwords.txt",
    "passwd.txt",
    "secret.json",
    "secret.txt",
    "secrets.json",
    "secrets.txt",
    "token.json",
    "token.txt",
    "tokens.json",
}
_TEST_FILENAMES = {"test.py", "test.js", "test.mjs", "test.ts"}
_CREDENTIAL_SUFFIXES = (".key", ".pem", ".p12", ".pfx", ".token")


def _as_text(value: os.PathLike[str] | str) -> str:
    try:
        text = os.fspath(value)
    except TypeError as exc:
        raise GuardPathError("path must be a string or path-like value") from exc
    if isinstance(text, bytes):
        text = os.fsdecode(text)
    if not isinstance(text, str) or "\x00" in text:
        raise GuardPathError("path must be a NUL-free string")
    return text


def _is_absolute_portable(text: str) -> bool:
    normalized = text.replace("\\", "/")
    return normalized.startswith("/") or _DRIVE_PATH.match(normalized) is not None


def _is_drive_relative(text: str) -> bool:
    normalized = text.replace("\\", "/")
    return _DRIVE_PATH.match(normalized) is not None and not normalized[2:].startswith("/")


def _relative_parts(text: str) -> list[str]:
    normalized = text.replace("\\", "/")
    if _is_absolute_portable(normalized):
        raise GuardPathError("absolute path is not a relative path")
    parts: list[str] = []
    for part in normalized.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                raise GuardPathError("path escapes its root")
            parts.pop()
            continue
        parts.append(part)
    if not parts:
        raise GuardPathError("path must name a relative entry")
    return parts


def _portable_absolute(text: str) -> tuple[str, list[str], bool]:
    normalized = text.replace("\\", "/")
    if _is_drive_relative(normalized):
        raise GuardPathError("drive-relative path is not safe")
    if not _is_absolute_portable(normalized):
        normalized = os.path.abspath(normalized).replace("\\", "/")
    if normalized.startswith("//"):
        prefix = "//"
        rest = normalized[2:]
        windows = True
    elif _DRIVE_PATH.match(normalized) is not None:
        prefix = normalized[:2].casefold()
        rest = normalized[2:]
        if rest.startswith("/"):
            rest = rest[1:]
        windows = True
    else:
        prefix = "/"
        rest = normalized[1:] if normalized.startswith("/") else normalized
        windows = False
    parts: list[str] = []
    for part in rest.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            else:
                raise GuardPathError("root path escapes its root")
            continue
        parts.append(part)
    return prefix, parts, windows


def canonical_relative_path(
    value: os.PathLike[str] | str,
    root: os.PathLike[str] | str | None = None,
) -> str:
    """Return a slash-separated relative path, rejecting escapes.

    With ``root`` supplied, both Windows and POSIX absolute spellings are
    accepted only when they name an entry below that root.
    """

    text = _as_text(value)
    if root is None:
        return "/".join(_relative_parts(text))

    root_prefix, root_parts, root_windows = _portable_absolute(_as_text(root))
    if _is_drive_relative(text):
        raise GuardPathError("drive-relative path is not safe")
    if text.replace("\\", "/") in ("", "."):
        candidate_parts = root_parts
        candidate_prefix = root_prefix
        candidate_windows = root_windows
    elif _is_absolute_portable(text):
        candidate_prefix, candidate_parts, candidate_windows = _portable_absolute(text)
        if candidate_windows != root_windows or candidate_prefix.casefold() != root_prefix.casefold():
            raise GuardPathError("path is outside the workspace")
    else:
        candidate_parts = root_parts + _relative_parts(text)
        candidate_prefix = root_prefix
        candidate_windows = root_windows

    equal = (str.casefold if root_windows else (lambda item: item))
    root_key = [equal(part) for part in root_parts]
    candidate_key = [equal(part) for part in candidate_parts]
    if candidate_key[: len(root_key)] != root_key:
        raise GuardPathError("path is outside the workspace")
    relative = candidate_parts[len(root_parts) :]
    if not relative:
        return "."
    return "/".join(relative)


def _is_reparse_point(path: Path) -> bool:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & _REPARSE_POINT)


def _assert_no_reparse_components(root: Path, relative: str) -> None:
    current = root
    if relative == ".":
        return
    for component in relative.split("/"):
        current /= component
        if _is_reparse_point(current):
            raise GuardPathError(f"reparse or symlink component: {component}")


def _raise_walk_error(error: OSError) -> None:
    raise GuardPathError(f"cannot walk workspace: {error}") from error


def _resolve_source_file(source: Path, relative: str) -> Path:
    _assert_no_reparse_components(source, relative)
    candidate = source / Path(relative)
    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise GuardPathError(f"staged source does not exist: {relative}") from exc
    try:
        resolved.relative_to(source)
    except ValueError as exc:
        raise GuardPathError(f"staged source resolves outside source root: {relative}") from exc
    if not resolved.is_file():
        raise GuardPathError(f"staged source is not a regular file: {relative}")
    return resolved


def resolve_workspace_path(
    workspace: os.PathLike[str] | str,
    requested: os.PathLike[str] | str,
    *,
    must_exist: bool = True,
) -> Path:
    """Resolve a requested path only after checking lexical and real containment."""

    raw_workspace = Path(workspace)
    if _is_reparse_point(raw_workspace):
        raise GuardPathError("workspace itself is a reparse point or symlink")
    try:
        canonical_workspace = raw_workspace.resolve(strict=True)
    except FileNotFoundError as exc:
        raise GuardPathError("workspace does not exist") from exc
    if not canonical_workspace.is_dir():
        raise GuardPathError("workspace is not a directory")

    relative = canonical_relative_path(requested, root=canonical_workspace)
    _assert_no_reparse_components(canonical_workspace, relative)
    candidate = canonical_workspace if relative == "." else canonical_workspace / Path(relative)
    if must_exist and not candidate.exists():
        raise GuardPathError("path does not name an existing entry")
    try:
        resolved = candidate.resolve(strict=must_exist)
    except FileNotFoundError as exc:
        raise GuardPathError("path does not name an existing entry") from exc
    try:
        resolved.relative_to(canonical_workspace)
    except ValueError as exc:
        raise GuardPathError("resolved path is outside the workspace") from exc
    return resolved


@dataclass(frozen=True)
class GuardContract:
    """Canonical workspace and exact existing-file edit allowlist."""

    workspace: Path
    write_allowlist: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        canonical_workspace = resolve_workspace_path(self.workspace, ".", must_exist=True)
        canonical_allowlist = tuple(sorted({canonical_relative_path(item) for item in self.write_allowlist}))
        object.__setattr__(self, "workspace", canonical_workspace)
        object.__setattr__(self, "write_allowlist", canonical_allowlist)

    def resolve_read(self, requested: os.PathLike[str] | str) -> Path:
        path = resolve_workspace_path(self.workspace, requested, must_exist=True)
        if not path.is_file():
            raise GuardPathError("read target is not an existing regular file")
        return path

    def resolve_search_root(self, requested: os.PathLike[str] | str | None = None) -> Path:
        path = self.workspace if requested is None else resolve_workspace_path(self.workspace, requested, must_exist=True)
        if not path.exists():
            raise GuardPathError("search root does not exist")
        return path

    def resolve_edit(self, requested: os.PathLike[str] | str) -> Path:
        relative = canonical_relative_path(requested, root=self.workspace)
        if relative not in self.write_allowlist:
            raise GuardPathError("edit target is not on the exact write allowlist")
        path = resolve_workspace_path(self.workspace, relative, must_exist=True)
        if not path.is_file():
            raise GuardPathError("edit target is not an existing regular file")
        return path


def _excluded_source_path(relative_parts: Iterable[str]) -> bool:
    parts = tuple(relative_parts)
    lowered = [part.casefold() for part in parts]
    if any(part.startswith(".") or part in _EXCLUDED_COMPONENTS for part in lowered):
        return True
    name = lowered[-1]
    return (
        name in _LOCAL_INSTRUCTIONS
        or name in _CREDENTIAL_NAMES
        or name in _TEST_FILENAMES
        or name == ".env"
        or name.startswith(".env.")
        or name.startswith("test_")
        or name.endswith("_test.py")
        or ".test." in name
        or name.endswith(("-secret.txt", "-token.txt", "_secret.txt", "_token.txt"))
        or name.endswith(_CREDENTIAL_SUFFIXES)
    )


def stage_source_tree(
    source_root: os.PathLike[str] | str,
    destination_root: os.PathLike[str] | str,
    source_paths: Iterable[os.PathLike[str] | str] | None = None,
) -> tuple[str, ...]:
    """Copy only visible, non-test, non-credential regular source files."""

    source = Path(source_root)
    if _is_reparse_point(source):
        raise GuardPathError("source root is a reparse point or symlink")
    source = source.resolve(strict=True)
    if not source.is_dir():
        raise GuardPathError("source root is not a directory")
    destination = Path(destination_root)
    if destination.exists() and _is_reparse_point(destination):
        raise GuardPathError("destination staging root is a reparse point or symlink")
    destination_resolved = destination.resolve(strict=False)
    try:
        destination_resolved.relative_to(source)
    except ValueError:
        pass
    else:
        raise GuardPathError("destination staging root must be outside the source root")
    if destination.exists() and any(destination.iterdir()):
        raise GuardPathError("destination staging root must be empty")
    destination.mkdir(parents=True, exist_ok=True)

    if source_paths is None:
        candidates: list[Path] = []
        for current, directories, files in os.walk(
            source,
            topdown=True,
            followlinks=False,
            onerror=_raise_walk_error,
        ):
            current_path = Path(current)
            kept_directories: list[str] = []
            for name in sorted(directories):
                relative_parts = (current_path / name).relative_to(source).parts
                if _excluded_source_path(relative_parts):
                    continue
                candidate = current_path / name
                if _is_reparse_point(candidate):
                    raise GuardPathError(f"reparse or symlink component: {candidate}")
                kept_directories.append(name)
            directories[:] = kept_directories
            for name in sorted(files):
                relative = (current_path / name).relative_to(source)
                if _excluded_source_path(relative.parts):
                    continue
                candidate = current_path / name
                if _is_reparse_point(candidate) or not candidate.is_file():
                    raise GuardPathError(f"staged source is not a regular file: {relative}")
                candidates.append(candidate)
    else:
        candidates = []
        for raw_relative in source_paths:
            relative = canonical_relative_path(raw_relative)
            if _excluded_source_path(Path(relative).parts):
                continue
            candidates.append(_resolve_source_file(source, relative))

    staged: list[str] = []
    for candidate in sorted(candidates, key=lambda item: item.relative_to(source).as_posix()):
        relative = candidate.relative_to(source).as_posix()
        target = destination / Path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(candidate, target)
        staged.append(relative)
    return tuple(staged)


def workspace_tree_sha256(root: os.PathLike[str] | str) -> str:
    """Hash sorted path/type/size/content identities, excluding metadata."""

    workspace = Path(root)
    if _is_reparse_point(workspace):
        raise GuardPathError("tree root is a reparse point or symlink")
    workspace = workspace.resolve(strict=True)
    if not workspace.is_dir():
        raise GuardPathError("tree root is not a directory")

    manifest: list[bytes] = []
    for current, directories, files in os.walk(
        workspace,
        topdown=True,
        followlinks=False,
        onerror=_raise_walk_error,
    ):
        current_path = Path(current)
        directories.sort()
        files.sort()
        for name in directories:
            candidate = current_path / name
            if _is_reparse_point(candidate):
                raise GuardPathError(f"tree contains a reparse or symlink component: {candidate}")
            relative = candidate.relative_to(workspace).as_posix()
            manifest.append(f"d\0{relative}\n".encode("utf-8"))
        for name in files:
            candidate = current_path / name
            if _is_reparse_point(candidate) or not candidate.is_file():
                raise GuardPathError(f"tree contains a non-regular file: {candidate}")
            content = candidate.read_bytes()
            relative = candidate.relative_to(workspace).as_posix()
            digest = hashlib.sha256(content).hexdigest()
            manifest.append(f"f\0{relative}\0{len(content)}\0{digest}\n".encode("utf-8"))
    return hashlib.sha256(b"".join(manifest)).hexdigest()


__all__ = [
    "GuardContract",
    "GuardError",
    "GuardPathError",
    "canonical_relative_path",
    "resolve_workspace_path",
    "stage_source_tree",
    "workspace_tree_sha256",
]
