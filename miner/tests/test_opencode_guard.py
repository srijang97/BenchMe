import os
from pathlib import Path

import pytest

from miner.opencode_guard import (
    GuardContract,
    GuardPathError,
    canonical_relative_path,
    stage_source_tree,
    workspace_tree_sha256,
)


def test_canonical_relative_path_normalizes_separators_and_dot_segments():
    assert canonical_relative_path(r"src\pkg\..\target.py") == "src/target.py"
    assert canonical_relative_path("./src/./target.py") == "src/target.py"


def test_canonical_relative_path_maps_windows_and_linux_absolute_paths_to_the_root():
    assert canonical_relative_path(
        r"C:\case\workspace\src\target.py",
        root=r"C:\case\workspace",
    ) == "src/target.py"
    assert canonical_relative_path("/workspace/src/target.py", root="/workspace") == "src/target.py"
    with pytest.raises(GuardPathError, match="drive-relative"):
        canonical_relative_path(r"C:src\target.py", root=r"C:\case\workspace")


@pytest.mark.parametrize("value", ["../outside.py", r"..\outside.py", "src/../../outside.py"])
def test_canonical_relative_path_rejects_parent_escapes(value):
    with pytest.raises(GuardPathError, match="outside|escape"):
        canonical_relative_path(value)


def test_guard_contract_rejects_absolute_outside_paths_and_reparse_components(tmp_path):
    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    (workspace / "src").mkdir()
    (workspace / "src" / "target.py").write_text("value = 1\n", encoding="utf-8")
    (outside / "secret.txt").write_text("credential-value\n", encoding="utf-8")
    link = workspace / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink test requires filesystem support: {exc}")

    contract = GuardContract(workspace, ("src/target.py",))
    with pytest.raises(GuardPathError):
        contract.resolve_read(str(outside / "secret.txt"))
    with pytest.raises(GuardPathError, match="reparse|symlink"):
        contract.resolve_read("link/secret.txt")


def test_source_staging_excludes_hidden_tests_credentials_and_local_instructions(tmp_path):
    source = tmp_path / "source"
    destination = tmp_path / "staged"
    for relative, content in {
        "src/main.py": "return 1\n",
        "pkg/util.py": "return 2\n",
        ".hidden/config": "do not stage\n",
        "src/.secret.py": "do not stage\n",
        "tests/test_main.py": "do not stage\n",
        "pkg/test_helper.py": "do not stage\n",
        "credentials/api-token.txt": "credential-value\n",
        ".env": "TOKEN=credential-value\n",
        "AGENTS.md": "local instructions\n",
    }.items():
        target = source / Path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    assert stage_source_tree(source, destination) == ("pkg/util.py", "src/main.py")
    assert (destination / "pkg/util.py").read_text(encoding="utf-8") == "return 2\n"
    assert not (destination / "tests").exists()
    assert not (destination / ".env").exists()
    assert not (destination / "credentials").exists()
    assert not (destination / "AGENTS.md").exists()


def test_edit_allowlist_requires_an_existing_regular_file_and_exact_relative_identity(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "src").mkdir()
    target = workspace / "src" / "target.py"
    target.write_text("value = 1\n", encoding="utf-8")
    contract = GuardContract(workspace, ("src/target.py", "src/new.py"))

    assert contract.resolve_edit("./src/target.py") == target.resolve()
    with pytest.raises(GuardPathError, match="allowlist"):
        contract.resolve_edit("src/other.py")
    with pytest.raises(GuardPathError, match="existing"):
        contract.resolve_edit("src/new.py")
    with pytest.raises(GuardPathError):
        contract.resolve_edit("../workspace/src/target.py")


def test_workspace_tree_sha256_is_order_independent_and_changes_with_file_bytes(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    for root in (first, second):
        (root / "src").mkdir(parents=True)
    (first / "src" / "b.py").write_bytes(b"b\n")
    (first / "src" / "a.py").write_bytes(b"a\n")
    (second / "src" / "a.py").write_bytes(b"a\n")
    (second / "src" / "b.py").write_bytes(b"b\n")

    first_hash = workspace_tree_sha256(first)
    assert first_hash == workspace_tree_sha256(second)
    assert len(first_hash) == 64

    (second / "src" / "b.py").write_bytes(b"changed\n")
    assert first_hash != workspace_tree_sha256(second)
