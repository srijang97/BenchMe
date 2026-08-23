#!/usr/bin/env python3
"""Create the fixed Qwen revision snapshot manifest before server start."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import os
import stat
import sys


MODEL_REPOSITORY = "Qwen/Qwen3.8-27B"
MODEL_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
SNAPSHOT = Path(
    "/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/"
    f"snapshots/{MODEL_REVISION}"
)
BLOBS = Path("/opt/benchme/hf-cache/hub/models--Qwen--Qwen3.8-27B/blobs")
REQUIRED = {
    "config.json",
    "model.safetensors.index.json",
    "chat_template.jinja",
    "tokenizer.json",
    "tokenizer_config.json",
    "merges.txt",
    "vocab.json",
}


def fail(message: str) -> "NoReturn":
    raise SystemExit(f"snapshot manifest failed: {message}")


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def no_symlink_components(path: Path, stop: Path) -> None:
    current = path
    parts = []
    while current != stop and current != current.parent:
        parts.append(current)
        current = current.parent
    if current != stop:
        fail(f"path is not below approved root: {path}")
    for part in reversed(parts):
        try:
            if stat.S_ISLNK(part.lstat().st_mode):
                fail(f"reparse/symlink component: {part}")
        except OSError as exc:
            fail(f"path component unavailable: {part}: {exc}")


def digest(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
                h.update(block)
    except OSError as exc:
        fail(f"cannot hash {path}: {exc}")
    return h.hexdigest()


def main() -> int:
    if sys.argv[1:]:
        fail("no caller arguments are accepted")
    try:
        if stat.S_ISLNK(SNAPSHOT.lstat().st_mode) or not SNAPSHOT.is_dir():
            fail("snapshot root is not a real directory")
        if stat.S_ISLNK(BLOBS.lstat().st_mode) or not BLOBS.is_dir():
            fail("blob root is not a real directory")
    except OSError as exc:
        fail(f"snapshot/blob root unavailable: {exc}")
    snapshot_real = SNAPSHOT.resolve(strict=True)
    blobs_real = BLOBS.resolve(strict=True)
    no_symlink_components(snapshot_real, snapshot_real.parent)
    no_symlink_components(blobs_real, blobs_real.parent)
    entries = sorted(item.name for item in SNAPSHOT.iterdir())
    if any(item.startswith(".") for item in entries):
        fail("hidden snapshot entry")
    missing = sorted(REQUIRED - set(entries))
    if missing:
        fail(f"missing required files: {missing}")
    try:
        index = json.loads((SNAPSHOT / "model.safetensors.index.json").read_text())
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        fail(f"invalid model index: {exc}")
    weight_map = index.get("weight_map") if isinstance(index, dict) else None
    if not isinstance(weight_map, dict) or not weight_map:
        fail("model index weight_map is unavailable")
    referenced = set(weight_map.values())
    actual = {item for item in entries if item.endswith(".safetensors")}
    if actual != referenced:
        fail(f"model shard closure differs; missing={sorted(referenced - actual)}, extra={sorted(actual - referenced)}")
    files = []
    for name in entries:
        link = SNAPSHOT / name
        try:
            info = link.lstat()
        except OSError as exc:
            fail(f"entry unavailable: {name}: {exc}")
        if stat.S_ISLNK(info.st_mode):
            resolved = link.resolve(strict=True)
            if not within(resolved, blobs_real):
                fail(f"entry escapes blob root: {name}")
            if stat.S_ISLNK(resolved.lstat().st_mode) or not stat.S_ISREG(resolved.lstat().st_mode):
                fail(f"blob target is not a regular file: {name}")
            no_symlink_components(resolved, blobs_real)
            link_target = os.readlink(link)
        else:
            resolved = link.resolve(strict=True)
            if not within(resolved, snapshot_real) or not stat.S_ISREG(info.st_mode):
                fail(f"entry is outside snapshot or not a file: {name}")
            link_target = None
        files.append(
            {
                "relative_link_path": name,
                "link_target": link_target,
                "resolved_blob_path": str(resolved),
                "size": resolved.stat().st_size,
                "sha256": digest(resolved),
            }
        )
    body = {
        "schema_version": "qwen-snapshot-manifest-v1",
        "model_repository": MODEL_REPOSITORY,
        "snapshot_revision": MODEL_REVISION,
        "snapshot_realpath": str(snapshot_real),
        "blob_root_realpath": str(blobs_real),
        "files": files,
    }
    body["manifest_sha256"] = hashlib.sha256(canonical(body)).hexdigest()
    sys.stdout.write(json.dumps(body, sort_keys=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
