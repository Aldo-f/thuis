"""Tests for qBittorrent save_path normalization in thuis-v4."""

from __future__ import annotations

import os
import pytest
from src.thuis.plugins.qbittorrent_client import QBittorrentClient


@pytest.fixture
def client():
    return QBittorrentClient(
        host="localhost:8080",
        username="aldo",
        password="test-pass",
    )


# ---------------------------------------------------------------
# _normalize_save_path: host mount prefix → /downloads mapping
# ---------------------------------------------------------------


def test_normalize_save_path_host_mounts(client):
    """Host mount path should map to /downloads/Media/tv etc."""
    assert client._normalize_save_path(
        "/mnt/HDD1/services/nextcloud/data/aldo/files/Media/tv"
    ) == "/downloads/Media/tv"


def test_normalize_save_path_no_host_mount(client):
    """Path already under /downloads should pass through."""
    assert client._normalize_save_path("/downloads/Media/tv") == "/downloads/Media/tv"


# ---------------------------------------------------------------
# _normalize_save_path_for_add: the critical seeding path bug
# ---------------------------------------------------------------
#
# qBittorrent treats save_path as the *parent* directory where the
# torrent's content is stored.  The parent of
# "/downloads/Media/tv/Fc De Kampioenen" is "/downloads/Media/tv".
# Before the fix, stripping one level produced "/downloads/Media",
# causing files to land in the wrong place and seeding to fail.
#
# main.py computes save_path = str(Path(output_dir).parent)
# which resolves to e.g.  /mnt/HDD1/.../files/Media/tv
# after normalization → /downloads/Media/tv.
# This must stay as-is: qBittorrent will store the torrent's content
# directly inside it.
# ---------------------------------------------------------------


class TestSavePathNormalizationForAdd:
    """TDD suite for the qBittorrent save_path normalization bug."""

    def test_keep_category_subdirectory(self, client):
        """/downloads/Media/tv must not be stripped to /downloads/Media.

        This was the root cause of seeding failing: the category
        subdirectory (/tv, /movies) was removed, so the torrent content
        was placed at /downloads/<something> instead of /downloads/Media/tv.
        """
        result = client._normalize_save_path_for_add("/downloads/Media/tv")
        assert result == "/downloads/Media/tv", f"expected /downloads/Media/tv, got {result}"

    def test_keep_deeply_nested_category_subdirectory(self, client):
        """Preserve arbitrary nesting: /downloads/Media/tv/shows/fm-show."""
        result = client._normalize_save_path_for_add(
            "/downloads/Media/tv/shows/fm-show"
        )
        assert result == "/downloads/Media/tv/shows/fm-show"

    def test_single_level_under_downloads(self, client):
        """Simple download dir with no subcategory: /downloads must stay."""
        result = client._normalize_save_path_for_add("/downloads")
        assert result == "/downloads"

    def test_trailing_slash(self, client):
        """Trailing slash should be handled without stripping content."""
        result = client._normalize_save_path_for_add("/downloads/Media/tv/")
        assert result == "/downloads/Media/tv"

    def test_no_trailing_slash(self, client):
        """No trailing slash: path is preserved as-is."""
        result = client._normalize_save_path_for_add("/downloads/Media/tv")
        assert result == "/downloads/Media/tv"

    def test_root_directory(self, client):
        """Empty string (current dir): preserved."""
        result = client._normalize_save_path_for_add("")
        assert result == ""

    def test_custom_download_prefix(self, client):
        """Custom download prefix should still be preserved."""
        client.download_prefix = "/media"
        result = client._normalize_save_path_for_add("/media/tv")
        assert result == "/media/tv"

    def test_host_mount_to_category_deep(self, client):
        """Full flow: host mount → /downloads/Media/tv and preserve it."""
        save_path = client._normalize_save_path(
            "/mnt/HDD1/services/nextcloud/data/aldo/files/Media/tv"
        )
        normalized = client._normalize_save_path_for_add(save_path)
        assert normalized == "/downloads/Media/tv"

    def test_host_mount_deep_nesting(self, client):
        """Host mount → deeply nested path: all levels preserved."""
        save_path = client._normalize_save_path(
            "/mnt/HDD1/services/nextcloud/data/aldo/files/Media/tv/shows/vizrvadubbel"
        )
        normalized = client._normalize_save_path_for_add(save_path)
        assert normalized == "/downloads/Media/tv/shows/vizrvadubbel"
