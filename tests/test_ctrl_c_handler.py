import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

select = pytest.importorskip("select")

# Ensure project root is on sys.path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))


def test_ctrl_c_handler():
    """Run the main script, send SIGINT, and verify graceful interruption.

    The script should catch KeyboardInterrupt and print "Interrupted by user".
    No stack trace should appear in stdout.
    """
    if os.name == 'nt':
        pytest.skip("POSIX select on pipes and SIGINT required")
    # Use a single-episode URL with --force --dry-run so the download actually
    # starts in the processing loop (a season URL without --force would
    # DB-skip all episodes and exit 0 before the signal can interrupt).
    dummy_url = "https://www.vrt.be/vrtmax/a-z/thuis/02/thuis-s02a91/"
    cmd = [sys.executable, "-u", str(Path('src/thuis/main.py')), "--force", "--dry-run", dummy_url]

    # Start the process
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=os.environ.copy(),
    )

    # Wait until the script has started producing output before sending
    # SIGINT. The SIGINT handler is installed at the very start of main()
    # (before any output), so once we see output the handler is guaranteed
    # active. Waiting for output instead of a fixed sleep avoids flakiness on
    # slow CI runners (e.g. Python 3.13) where module imports take longer
    # than the previous hard-coded 2s sleep.
    #
    # Fall back: if no output ever appears (e.g. stuck before first print),
    # still send SIGINT once the process has had ample time to install the
    # handler.
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        ready, _, _ = select.select([proc.stdout], [], [], 0.1)
        if ready:
            line = proc.stdout.readline()
            if line:
                break  # script is running past main()'s signal handler setup
        if proc.poll() is not None:
            break  # process exited on its own before we could interrupt

    # Send SIGINT only if the process is still running. By this point the
    # handler installed in main() is certainly active.
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)

    try:
        out, _ = proc.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()

    # Assertions
    # Expect non-zero exit code indicating interruption and no traceback.
    assert proc.returncode != 0, f"Expected non-zero exit code, got {proc.returncode}"
    assert any(msg in out for msg in ["Interrupted by user", "Interrupted"]), "Expected interruption message not found"
    assert "Traceback" not in out, "Unexpected traceback in output"


def test_watchlistdb_creates_parent_dir():
    """Regression test: WatchlistDB.__init__ creates parent directories for the database path."""
    import os
    import tempfile
    from pathlib import Path
    from pathlib import Path
    
    # Test with a nested directory that doesn't exist yet
    test_dir = tempfile.mkdtemp()
    db_path = os.path.join(test_dir, 'nonexistent', 'deep', 'db.sqlite3')
    assert not os.path.exists(os.path.dirname(db_path)), "Parent directory should not exist yet"
    
    from src.thuis.watchlist import WatchlistDB
    db = WatchlistDB(db_path=db_path)
    assert os.path.exists(os.path.dirname(db_path)), "Parent directory should have been created"
    assert os.path.exists(db_path), "SQLite file should have been created"
    
    # Clean up
    db.close()
    import shutil
    shutil.rmtree(test_dir)

