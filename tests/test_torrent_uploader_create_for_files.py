"""Targeted tests for create_torrent_for_files() using a fake libtorrent."""

import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import pytest


class FakeFileStorage:
    def __init__(self):
        self.files = []

    def add_file(self, path, size):
        self.files.append({"path": path, "size": size})

    def num_files(self):
        return len(self.files)


class FakeTorrent:
    def __init__(self, fs, piece_size=0, flags=0):
        self.fs = fs
        self.piece_size = piece_size
        self.flags = flags
        self.comment = ""
        self.creator = ""
        self.trackers = []
        self.renames = []

    def set_comment(self, c):
        self.comment = c

    def set_creator(self, c):
        self.creator = c

    def add_tracker(self, url):
        self.trackers.append(url)

    def rename_file(self, index, path):
        self.fs.files[index]["path"] = path
        self.renames.append((index, path))

    def generate(self):
        return {"info": {"files": [f["path"] for f in self.fs.files]}}


class FakeLT(types.SimpleNamespace):
    pass


def _install_fake_libtorrent(monkeypatch):
    fake = FakeLT()
    fake.file_storage = FakeFileStorage
    fake.create_torrent = FakeTorrent
    fake.create_torrent.v1_only = 1
    calls = {}

    def set_piece_hashes(tor, root):
        calls["set_piece_hashes"] = (tor, root)

    def bencode(data):
        return b"bencoded"

    fake.set_piece_hashes = set_piece_hashes
    fake.bencode = bencode
    monkeypatch.setitem(sys.modules, "libtorrent", fake)
    # reload module-level binding
    import importlib
    import thuis.plugins.torrent_uploader as tu
    importlib.reload(tu)
    return tu, calls


def _make_files(tmp_path):
    season = tmp_path / "Season 01"
    season.mkdir()
    f1 = season / "Show.S01E01.mkv"
    f2 = season / "Show.S01E02.mkv"
    f1.write_bytes(b"one")
    f2.write_bytes(b"two")
    return season, [f1, f2]


def test_create_torrent_for_files_rejects_mixed_parents(tmp_path, monkeypatch):
    tu, _ = _install_fake_libtorrent(monkeypatch)
    season, files = _make_files(tmp_path)
    other = tmp_path / "other" / "Show.S01E03.mkv"
    other.parent.mkdir()
    other.write_bytes(b"three")

    uploader = tu.TorrentUploader()
    with pytest.raises(RuntimeError, match="same parent directory"):
        uploader.create_torrent_for_files(
            files=[files[0], other],
            output_dir=tmp_path,
            torrent_name="Pack",
        )


def test_create_torrent_for_files_propagates_stat_error(tmp_path, monkeypatch):
    tu, _ = _install_fake_libtorrent(monkeypatch)
    season, files = _make_files(tmp_path)
    missing = season / "Show.S01E03.mkv"  # not created

    uploader = tu.TorrentUploader()
    with pytest.raises(OSError):
        uploader.create_torrent_for_files(
            files=[files[0], missing],
            output_dir=tmp_path,
            torrent_name="Pack",
        )


def test_create_torrent_for_files_honors_internal_dir_name(tmp_path, monkeypatch):
    tu, calls = _install_fake_libtorrent(monkeypatch)
    season, files = _make_files(tmp_path)

    uploader = tu.TorrentUploader()
    out = uploader.create_torrent_for_files(
        files=files,
        output_dir=tmp_path,
        torrent_name="My.Show.Season.01.Pack",
        internal_dir_name="My Show S01",
    )

    assert out == tmp_path / "My.Show.Season.01.Pack.torrent"
    tor, root = calls["set_piece_hashes"]
    assert root == str(tmp_path)
    # internal paths renamed for metadata
    assert tor.fs.files[0]["path"] == "My Show S01/Show.S01E01.mkv"
    assert tor.fs.files[1]["path"] == "My Show S01/Show.S01E02.mkv"
    # but hashing was invoked before rename (we can only assert it was called; rename happened after)
    assert len(tor.renames) == 2


def test_create_torrent_for_files_defaults_to_on_disk_folder_name(tmp_path, monkeypatch):
    tu, calls = _install_fake_libtorrent(monkeypatch)
    season, files = _make_files(tmp_path)

    uploader = tu.TorrentUploader()
    uploader.create_torrent_for_files(
        files=files,
        output_dir=tmp_path,
        torrent_name="Pack",
        internal_dir_name=None,
    )

    tor, _ = calls["set_piece_hashes"]
    assert tor.fs.files[0]["path"] == "Season 01/Show.S01E01.mkv"
    assert tor.renames == []
