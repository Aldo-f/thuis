#!/usr/bin/env python3
"""Regression: persisting DRM status must not close/rebind the shared db."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from thuis.main import _persist_drm_status
from thuis.watchlist import WatchlistDB


def test_persist_drm_status_keeps_db_usable(tmp_path):
    db_path = str(tmp_path / "state.db")
    db = WatchlistDB(db_path)
    url = "https://www.vrt.be/vrtmax/a-z/flikken-maastricht/x"

    _persist_drm_status(db, url)

    assert db.get_last_status(url) == "drm"
    # The whole point: the SAME handle still works afterwards.
    db.set_last_run("https://example.com/other", status="ok")
    assert db.get_last_status("https://example.com/other") == "ok"
    db.close()
