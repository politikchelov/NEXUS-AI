from pathlib import Path

import pytest

from nexus_agent import execute, resolve_workspace


def test_workspace_access_is_confined(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "note.txt").write_text("hello", encoding="utf-8")
    assert execute("read_file", {"path": "note.txt"}, workspace)["content"] == "hello"
    with pytest.raises(ValueError):
        resolve_workspace(workspace, "../outside.txt")


def test_listing_returns_only_workspace_entries(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "note.txt").write_text("hello", encoding="utf-8")
    result = execute("list_files", {"path": "."}, workspace)
    assert result["entries"][0]["name"] == "note.txt"


def test_workspace_access_rejects_symlinks_outside_root(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "private.txt"
    outside.write_text("not available", encoding="utf-8")
    (workspace / "escape.txt").symlink_to(outside)
    with pytest.raises(ValueError):
        resolve_workspace(workspace, "escape.txt")
