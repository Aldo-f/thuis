# Plan: Fix thuis-v4 auto-download issues

**Date:** 2026-12-14
**Repo:** `/mnt/HDD1/dev/06-apps-thuis-v4` (cron references it as `/home/aldo/dev/06-apps-thuis-v4` — verify symlink in Task 0)
**Branch:** `v4/main`

## Goal

Make the hourly thuis-v4 watchlist auto-download run cleanly for every watchlist (Thuis, Flikken Maastricht, Flikken, Fc De Kampioenen, podcasts, Postbus X): no crashed DB sessions, no silently-dead entries, no unbounded logs, and every fix tracked as a GitHub issue (beads fallback).

## Current context / assumptions (verified 2026-12-14)

- **Scheduler:** cron job `thuis-watchlist` runs hourly: `/usr/local/bin/run-serial.sh thuis-watchlist --max-wait=7200 -- <repo>/scripts/watchlist-runner.sh >> <repo>/logs/watchlist.log 2>&1`. It is defined **twice**: user crontab line 6 AND `/etc/cron.d/01-core-infra` line 20. `run-serial` flock serializes them, so no overlap — but every hour runs twice (second run is all `[skip]` lines, doubling `watchlist.log` growth).
- **Watchlists** in `watchlists/`: `Thuis.txt` ([daily]), `Flikken_Maastricht.txt` ([weekdays]), `Flikken.txt` (**no schedule tag**), `Fc_De_Kampioenen.txt` ([weekly]), `podcast.txt` ([weekly] De Gifmenger/Waanzinnig, [daily] Postbus X).
- **State DB:** `WatchlistDB()` with no args uses `~/.thuis/state.db` (`src/thuis/watchlist.py:428-433`). Tables: `entries`, `downloaded_files`, `episode_progress`, `watchlist_scans`, `episode_cache`. (Config `database_path: data/watchlist.db` in `config.yaml:28` appears unused by `WatchlistDB` — see Risks.)
- **Thuis works:** daily episode downloads land (e.g. 2026-12-14 07:02 `Thuis.S32E6185...mp4`), subtitles embedded, auto-upload plugin runs.
- **Fc De Kampioenen:** complete (S1–21 × 13 in `episode_progress`, 471 files, last download 2026-11-04). Weekly scans run, nothing new. **No action.**
- **Podcasts:** weekly scans run, no new episodes since 2026-11-04. **No action** beyond final verification.
- **Flikken Maastricht is DRM-blocked AND triggers the DB bug** (details in Tasks 1 and 4).
- **Flikken (plain)** never auto-runs: manual-only entries are skipped without `--now` (`src/thuis/main.py:1440-1442`); the runner never passes `--now`.
- **Postbus X** triggers daily but its output dir `Media/tv/Postbus_X` does not exist; nothing ever lands, no error surfaces.
- **`logs/watchlist.log` is 5.0 GB** (appended hourly since 2026-09-28, no rotation).
- **9 files of uncommitted WIP** on `v4/main` since 2026-10-20/24 (incl. `src/thuis/plugins/transcoder.py` +214, `torrent_uploader.py` +73 category support, `qbittorrent_client.py` +29, `main.py`, `tools/plugins/scene_namer.py`, `src/thuis/season_detector.py`). Get the exact list in Task 0.
- **Tests:** `python3 -m pytest --collect-only -q` → **455 tests collected**. `pyproject.toml:10-13` sets `python_files = ["test_*.py"]` only — the four `*_test.py` files (`tests/classifier_test.py`, `tests/metadata_fetcher_test.py`, `tests/scene_namer_test.py`, `tests/url_parser_test.py`) may be silently excluded (Task 8 verifies).
- **Secrets hygiene:** `.env` contains `DECRYPT_DRM` and a `WVD*` key (names only verified; values never printed anywhere). `.env` is gitignored (`.gitignore:17`) and untracked (`git ls-files .env` → not known to git) — that is the correct pattern and is fine. The rule is only: never print values into issues, commits, or logs; replace any credential in text with `[REDACTED]`. qBittorrent credentials live in `config.local.yaml` under `torrent_uploader.qbittorrent` — same handling.

## Architecture / proposed approach

The cron runner (`scripts/watchlist-runner.sh`) invokes `thuis --watchlist … --auto-upload` hourly; `main._run_watchlist` (`src/thuis/main.py:1404`) groups due URLs by output dir and re-invokes `python -m thuis.main` per dir (`main.py:1478-1503`). Inside that subprocess, `main()` opens **one long-lived `WatchlistDB` at `main.py:1791`** and closes it at `main.py:2591` — every episode in the run shares it. The fixes below keep that design: (1) stop the DRM-persist code from rebinding/closing the shared `db`, (2) make missing output dirs fail loudly instead of silently, (3) fix watchlist config data (schedule tag, output dir), (4) DRM decided wontfix (future DRM only as optional plugin), (5) ops hygiene (log rotation, cron dedupe, commit the WIP). Each code fix follows TDD: failing test → minimal fix → green → commit.

---

## Task 0 — Tracker setup + baseline (no code changes)

1. Confirm canonical repo path and tracker:

```bash
cd /mnt/HDD1/dev/06-apps-thuis-v4
readlink -f /home/aldo/dev/06-apps-thuis-v4        # expected: /mnt/HDD1/dev/06-apps-thuis-v4
git remote -v                                       # note the GitHub remote
git status --porcelain                              # exact uncommitted file list for Task 9
which bd gh                                         # bd presence decides fallback
```

2. Create one GitHub issue per task group below (run from repo root). If `gh` is not authed or there is no GitHub remote, run `bd init` instead and create equivalent beads issues with the same titles.

```bash
gh issue create --title "P0: closed-database cascade after first DRM episode (main.py db rebinding)" \
  --body "Every weekday Flikken Maastricht run logs ~160 'Cannot operate on a closed database' warnings after the first DRM episode. Root cause: DRM-persist blocks at src/thuis/main.py:1940-1942, 1951-1953, 2350-2352 rebind the shared db (opened main.py:1791) and close it. Plan: .hermes/plans/2026-12-14_112500-fix-thuis-v4-auto-download.md Task 1."
gh issue create --title "Flikken Maastricht DRM: wontfix for now (future DRM = optional plugin)" \
  --body "All Flikken Maastricht episodes status=drm since 2026-11-04. DECIDED 2026-12-14: wontfix — no CDM available, DRM cannot be fixed currently. Any future DRM decryption must land as an optional plugin, not core code (DRM code can be flagged). Plan Task 4."
gh issue create --title "Postbus X output dir missing — daily trigger lands nothing" \
  --body "Media/tv/Postbus_X does not exist; [daily] Postbus X triggers but no files/DB rows. Plan Task 2: create dir + ensure_output_dir guard."
gh issue create --title "Flikken (plain) watchlist entry has no schedule — never auto-runs" \
  --body "watchlists/Flikken.txt entry lacks [schedule] tag; manual-only entries skipped without --now (main.py:1440-1442). Plan Task 3: add [weekly]."
gh issue create --title "Verify qBittorrent seeding actually happens (no torrent-added line in daily log)" \
  --body "torrent_uploader.py:433 logs 'Episode torrent added to qBittorrent' but 2026-12-14 daily log has no such line after a successful Thuis download. Plan Task 5."
gh issue create --title "logs/watchlist.log is 5.0 GB — add rotation + daily-log retention" \
  --body "Hourly append since 2026-09-28, no rotation. Plan Task 6: truncate + logrotate + prune old daily logs in runner."
gh issue create --title "Duplicate thuis-watchlist cron definitions (user crontab + /etc/cron.d)" \
  --body "Same job in user crontab line 6 and /etc/cron.d/01-core-infra line 20. Keep system one, remove user line. Plan Task 7."
gh issue create --title "Check *_test.py files are collected by pytest; commit 9-file WIP" \
  --body "pyproject python_files only test_*.py; 4 *_test.py files may be excluded (455 collected). Also 9 modified files uncommitted since Oct. Plan Tasks 8-9."
```

3. Baseline test run (record result in the WIP issue):

```bash
python3 -m pytest -q 2>&1 | tail -3
# expected: N passed (455 collected), record exact line; any failures are pre-existing — list them, do not fix here
```

**Commit:** none (setup only). Close each issue only when its task's verification passes.

---

## Task 1 — P0: closed-database cascade (TDD)

**Root cause (verified by reading code):** `main()` opens the shared connection at `src/thuis/main.py:1791` (`db = watchlist.WatchlistDB()`), uses it throughout the episode loop (`db.get_last_episode` :1842, `db.any_file_for_url` :2099, `db.record_download` :2366, …) and closes it at `:2591`. Three DRM-persist blocks **rebind that same local name** and close the new instance:

- `src/thuis/main.py:1938-1944` (decrypt-failed path)
- `src/thuis/main.py:1949-1955` (missing-metadata path)
- `src/thuis/main.py:2348-2354` (yt-dlp DRM-marker path)

After the first DRM episode, `db` points at a closed connection → every subsequent episode in the run raises `sqlite3.ProgrammingError: Cannot operate on a closed database`. ~160 warnings/weekday run, every weekday since ≥2026-12-01.

Note: `fetch_season_episodes` (`main.py:953-985`) is a *separate function* with its own local `db` — not part of this bug. Leave it alone.

### 1a. Write the failing test

Extract-first design: the fix introduces a helper `_persist_drm_status(db, url)` in `src/thuis/main.py` that uses the caller's DB and never closes it. Test it in `tests/test_drm_status.py` (append; follow existing imports/fixtures in that file — check `tests/conftest.py` for the DB fixture pattern first):

```python
def test_persist_drm_status_keeps_db_usable(tmp_path):
    """Regression: DRM persist must not close/rebind the shared WatchlistDB.

    Before the fix, main() rebound the shared `db` to a new WatchlistDB()
    and closed it, poisoning every later episode in the run with
    'Cannot operate on a closed database'.
    """
    from thuis.watchlist import WatchlistDB
    from thuis.main import _persist_drm_status

    db = WatchlistDB(db_path=str(tmp_path / "state.db"))
    url = "https://www.vrt.be/vrtmax/a-z/flikken-maastricht/s15a4/"
    _persist_drm_status(db, url)
    assert db.get_last_status(url) == "drm"
    # The whole point: the same connection must still work afterwards.
    db.set_last_run(url, status="ok")
    assert db.get_last_status(url) == "ok"
    db.close()
```

Run it — must fail with `ImportError: cannot import name '_persist_drm_status'`:

```bash
python3 -m pytest tests/test_drm_status.py::test_persist_drm_status_keeps_db_usable -q
# expected: FAILED (ImportError) — this is the RED step
```

### 1b. Implement the helper + replace the three blocks

Add the helper near the other small helpers in `src/thuis/main.py` (e.g. right after `get_decrypt_policy` ~line 412):

```python
def _persist_drm_status(db, url: str) -> None:
    """Record status='drm' for url on the caller's shared WatchlistDB.

    Never close or rebind the caller's connection: main() owns the
    long-lived db (opened at the top of main(), closed at the end).
    """
    try:
        db.set_last_run(url, status="drm")
    except Exception as e:
        logger.warning("Failed to persist DRM status: %s", e)
```

Replace block 1 (`main.py:1937-1945`, including its comment) with:

```python
                            # Persist DRM status on the shared connection
                            _persist_drm_status(db, url)
                            continue
```

Replace block 2 (`main.py:1949-1956`) with:

```python
                        results.append("drm")
                        _persist_drm_status(db, url)
                        continue
```

Replace block 3 (`main.py:2347-2355`) with:

```python
                    # Persist DRM status on the shared connection
                    _persist_drm_status(db, url)
                    continue  # Skip post-download processing for DRM
```

(Keep each block's existing indentation — block 1/2 sit inside the DRM gate ~24 spaces deep, block 3 ~20 spaces. Verify with the read output above; do not reindent surrounding code.)

### 1c. Verify + commit

```bash
python3 -m pytest tests/test_drm_status.py -q
# expected: all passed, including test_persist_drm_status_keeps_db_usable
grep -n "db = WatchlistDB()" src/thuis/main.py
# expected: only lines 953, 983 (fetch_season_episodes, own scope), 1417 (_run_watchlist), 1791 (main owner)
#           — NO occurrences at 1940/1951/2350
python3 -m pytest -q 2>&1 | tail -2   # full suite still green vs baseline
git add src/thuis/main.py tests/test_drm_status.py
git commit -m "fix(main): stop DRM persist from closing shared WatchlistDB

The three DRM-status blocks rebound main()'s long-lived db to a fresh
WatchlistDB() and closed it, so every episode after the first DRM hit
failed with 'Cannot operate on a closed database' (~160/run).
_persist_drm_status() now writes via the caller's connection.
Regression test in test_drm_status.py."
```

**Live verification (next weekday run):** after the next Mon–Fri 00:00 cron run:
`grep -c "closed database" logs/$(date +%F).log` → expected `0` (was ~160).

---

## Task 2 — Postbus X: missing output dir fails silently (TDD)

**Facts:** `watchlists/podcast.txt` has `[daily] …/postbus-x/` with file-level output dir `~/…/Media/tv/Postbus_X` (see file line 1). That directory does not exist on disk (`find Media -iname "*postbus*"` → nothing; no `downloaded_files` rows). `resolve_output_dir` (`src/thuis/watchlist.py:145`) never creates dirs, and `check_file_exists` (`watchlist.py:631`) returns False for a missing dir, so the pipeline proceeds and yt-dlp fails downstream with no actionable log line.

### 2a. Failing test

Append to `tests/test_watchlist.py` (match existing style/fixtures):

```python
def test_ensure_output_dir_creates_missing_dir(tmp_path):
    from thuis.watchlist import ensure_output_dir

    target = tmp_path / "Postbus_X"
    assert not target.exists()
    result = ensure_output_dir(str(target))
    assert target.is_dir()
    assert result == str(target)
    # idempotent: second call is a no-op success
    assert ensure_output_dir(str(target)) == str(target)
```

```bash
python3 -m pytest tests/test_watchlist.py::test_ensure_output_dir_creates_missing_dir -q
# expected: FAILED (ImportError: ensure_output_dir) — RED
```

### 2b. Implement

Add after `resolve_output_dir` in `src/thuis/watchlist.py` (after line 177):

```python
def ensure_output_dir(output_dir: str) -> str:
    """Create output_dir (and parents) if missing; return it unchanged.

    Watchlist output dirs are data, not code: a missing dir (e.g. a show
    added to a watchlist before its folder exists) must not silently
    swallow downloads. Logs a warning when it creates the directory.
    """
    import logging
    p = Path(output_dir)
    if not p.is_dir():
        logging.getLogger(__name__).warning(
            "Output dir missing, creating: %s", output_dir)
        p.mkdir(parents=True, exist_ok=True)
    return output_dir
```

Wire it in:

1. `src/thuis/main.py` `_run_watchlist`: import it (`from thuis.watchlist import (…)` at :1407-1413) and call `ensure_output_dir(file_out_dir)` right after `print(f"Watchlist {wl_path} → output: {file_out_dir}")` (:1425).
2. `src/thuis/main.py` `main()`: once before the per-URL download loop, after `args.output_dir` is finalized (find where `db = watchlist.WatchlistDB()` at :1791 happens; add just before it):

```python
    watchlist.ensure_output_dir(str(args.output_dir))
```

(Check the exact local name used for the watchlist module import in `main()` — :1791 uses `watchlist.WatchlistDB()`, so use the same module object.)

### 2c. Ops step + verify + commit

```bash
mkdir -p "/mnt/HDD1/services/nextcloud/data/aldo/files/Media/tv/Postbus_X"
ls -ld "/mnt/HDD1/services/nextcloud/data/aldo/files/Media/tv/Postbus_X"
test -w "/mnt/HDD1/services/nextcloud/data/aldo/files/Media/tv/Postbus_X" && echo writable
# expected: drwxr-xr-x aldo aldo … and "writable"
python3 -m pytest tests/test_watchlist.py -q        # new test passes
python3 -m pytest -q 2>&1 | tail -2
git add src/thuis/watchlist.py src/thuis/main.py tests/test_watchlist.py
git commit -m "fix(watchlist): create missing output dirs instead of failing silently

Postbus X triggered daily into a non-existent Media/tv/Postbus_X dir and
landed nothing. ensure_output_dir() creates the dir (with a warning log)
and is called from _run_watchlist and main()."
```

Live check: next daily trigger → `ls "/mnt/HDD1/services/nextcloud/data/aldo/files/Media/tv/Postbus_X"` shows episode files, and `sqlite3 ~/.thuis/state.db "SELECT COUNT(*) FROM downloaded_files WHERE output_dir LIKE '%Postbus%';"` ≥ 1.

---

## Task 3 — Flikken (plain): add a schedule tag

**Facts:** `watchlists/Flikken.txt` entry line has no `[schedule]` prefix → `schedule=None` (`src/thuis/watchlist.py:138-140`) → skipped in scheduled runs (`main.py:1440-1442`). No `entries` row exists; 11 old files on disk (last 2026-09-10).

### 3a. Failing test (append to `tests/test_watchlist.py`)

```python
def test_flikken_watchlist_has_schedule():
    from thuis.watchlist import parse_watchlist_file

    wl = parse_watchlist_file("watchlists/Flikken.txt")
    assert wl.entries, "Flikken.txt must contain at least one entry"
    assert all(e.schedule for e in wl.entries), (
        "every Flikken entry needs a [schedule] tag or it never auto-runs")
```

Run → fails (`AssertionError: every Flikken entry needs a [schedule] tag…`). RED.

### 3b. Change

In `watchlists/Flikken.txt`, prefix the entry URL line with `[weekdays] ` (decided by Aldo 2026-12-14: weekdays, matching Flikken Maastricht; rescans are cheap when nothing new). Do not touch line 1 (output dir) or any other line.

### 3c. Verify + commit

```bash
python3 -m pytest tests/test_watchlist.py::test_flikken_watchlist_has_schedule -q
# expected: 1 passed
python3 -c "from thuis.watchlist import parse_watchlist_file; wl=parse_watchlist_file('watchlists/Flikken.txt'); print([(e.schedule, e.url) for e in wl.entries])"
# expected: [('weekdays', 'https://www.vrt.be/vrtmax/a-z/flikken/...')]
git add watchlists/Flikken.txt tests/test_watchlist.py
git commit -m "fix(watchlist): give Flikken a [weekdays] schedule so it auto-runs

Entry had no [schedule] tag = manual-only; the hourly runner never
passes --now, so Flikken never downloaded."
```

Live check: next hourly run's `logs/watchlist.log` contains `[due ] [weekdays]` or `[skip] … [weekdays] …flikken/…` for this entry (either proves scheduling works; `[due]` expected first time since `last_run` is NULL).

---

## Task 4 — Flikken Maastricht DRM: DECIDED wontfix (2026-12-14) — no code change

**Decision (Aldo, 2026-12-14): wontfix for now.** Currently no way to fix DRM issues: no CDM available. Do **not** wire decryption into core `main.py`. If DRM decryption is ever implemented, it must be an **optional plugin** (like `transcoder`/`torrent_uploader`), not core code — DRM-related code can be flagged (legal/ToS exposure), so it stays opt-in, separately installable, and out of the default codebase. The existing optional `drm_decrypt` import (`main.py:127-131`, "enable with separate repo using --enable-drm flag") already follows that intent; keep it that way.

**What to do now (Task 4e only):**

1. Close the GitHub issue from Task 0 as wontfix with: "No CDM available; DRM cannot be fixed currently. FM episodes fail fast with status=drm and are skipped on scheduled runs (main.py:1448-1452). Future DRM work, if any, lands as an optional plugin — never core."
2. Leave `watchlists/Flikken_Maastricht.txt` untouched ([weekdays] stays; fail-fast + skip is harmless and keeps the door open). Removing the entry is optional owner choice — default: leave it.
3. Do **not** set `DECRYPT_DRM=yes` without a CDM — every episode would just fail slower. Leave `.env` and `config.yaml` drm settings as-is.

Steps 4b–4d below are retained **only as reference** for a future plugin implementation (they document the current wiring bugs: `main.py:1923` hardcodes `cdm_path=None`; `get_decrypt_policy()` defaults to `"yes"` vs config `"no"`). Do not execute them in this pass.

**Facts (verified):**

- `config.yaml:30-37`: `drm.enabled: false`, `drm.cdm_path: ""`, `drm.decrypt_policy: "no"`. `config.local.yaml` has **no** `drm:` override.
- `src/thuis/config.py:55-57` maps env → config: `drm.enabled = (DECRYPT_DRM == "yes")`, `drm.cdm_path = WVD_CDM_PATH`. `.env` contains `DECRYPT_DRM` and a `WVD*` key (names only — check values read-only in step 4b).
- `main.py:400-412` `get_decrypt_policy()` reads env `DECRYPT_DRM`, **defaulting to `"yes"`** when unset — inconsistent with `config.yaml`'s `decrypt_policy: "no"`. Unset env ⇒ policy yes ⇒ decryption attempted.
- DRM gate `main.py:1883-1956`: on decrypt failure → status `drm`; scheduled runs then skip drm entries (`main.py:1448-1452`) unless `--now`.
- **Bug inside the gate:** `main.py:1923` hardcodes `cdm_path=None` in the `drm_decrypt.decrypt_drm_content(...)` call, ignoring config/env entirely. Even with a valid WVD configured, the decryptor receives no CDM path (only `key_file`/`cli_keys`).
- `src/thuis/main.py:127-131`: `drm_decrypt` import is optional ("enable with separate repo using --enable-drm flag") — confirm the module actually imports (step 4b).
- Existing tests: `tests/test_drm_decrypt.py`, `tests/test_cdm.py`, `tests/test_drm_policy.py`, `tests/test_extract_cdm.py`, `tests/test_doctor.py`.

### 4a. Decision — DONE (wontfix)

Decided 2026-12-14: **wontfix** (see Task 4 header). Skip 4b–4d; do 4e.

### 4b. Verify current DRM wiring (read-only, secrets-safe)

```bash
cd /mnt/HDD1/dev/06-apps-thuis-v4
grep -q '^DECRYPT_DRM=yes' .env && echo "DECRYPT_DRM=yes" || echo "DECRYPT_DRM not yes"
grep -q '^WVD_CDM_PATH=..*' .env && echo "WVD_CDM_PATH set (value not shown)" || echo "WVD_CDM_PATH unset/empty"
python3 -c "import sys; sys.path.insert(0,'src'); from thuis import drm_decrypt; print('drm_decrypt importable:', drm_decrypt is not None)"
grep -n "cfg\s*=\|get_config()" src/thuis/main.py | head -5   # find how main() loads cfg (needed for 4c)
```

Expected baseline today: `DECRYPT_DRM not yes` or yes-without-CDM, and `cdm_path=None` at :1923 guarantees failure regardless.

### 4c. Failing test first

Append to `tests/test_drm_decrypt.py` (check its existing fixtures/mocks for `decrypt_drm_content` first — reuse them; the assertion that matters is the `cdm_path` kwarg):

```python
def test_drm_gate_passes_configured_cdm_path(monkeypatch, tmp_path):
    """main() must pass the configured CDM path, not hardcoded None."""
    import inspect
    import thuis.main as m

    src = inspect.getsource(m)
    assert "cdm_path=None" not in src, (
        "main.py still hardcodes cdm_path=None in decrypt_drm_content()")
```

Run → fails (`AssertionError: main.py still hardcodes cdm_path=None…`). RED. (Source-scan tests are ugly but honest here: `main()` is a 120 KB monolith with no seam to call the gate in isolation. If reviewers push back, acceptable alternative is the manual verification in 4d alone — note it in the PR/issue.)

### 4d. Wire the CDM path

In `src/thuis/main.py:1917-1927`, replace `cdm_path=None,` with the configured value. Resolve once, before the `decrypt_drm_content` call (uses whatever config object `main()` already loaded — see 4b grep; adapt the exact expression to that object, e.g. `cfg`):

```python
                        _drm_cfg = (cfg.get("drm", {}) or {}) if 'cfg' in dir() else {}
                        _cdm_path = _drm_cfg.get("cdm_path") or os.getenv("WVD_CDM_PATH") or None
```

then `cdm_path=_cdm_path,`. Cleaner (preferred if `cfg` is a plain dict in scope): compute `_cdm_path` once near `db = watchlist.WatchlistDB()` (:1791) and reuse. Also align the policy default: in `get_decrypt_policy()` (`main.py:407`) change the env default from `"yes"` to reading config `drm.decrypt_policy` with fallback `"no"` — config.yaml already says `"no"`, code should not silently default to yes. Keep this change minimal; if `get_decrypt_policy` has no config access, change default to `"no"` and rely on `.env` `DECRYPT_DRM=yes` (set explicitly) to enable.

Set the env (values are config, not code — do not commit `.env`):

```bash
# in .env (edit by hand; never echo the WVD value into any log/issue):
#   DECRYPT_DRM=yes
#   WVD_CDM_PATH=/absolute/path/to/device.wvd
grep -q '^DECRYPT_DRM=yes' .env && echo ok
python3 -c "import sys; sys.path.insert(0,'src'); from thuis.config import get_config; c=get_config(); print('cdm configured:', bool(c.get('drm.cdm_path')))"
# expected: True
```

Verify + commit:

```bash
python3 -m pytest tests/test_drm_decrypt.py tests/test_drm_policy.py -q   # green
# manual smoke (single episode, explicit --now, watch closely):
./thuis.sh --watchlist watchlists/Flikken_Maastricht.txt --now --dry-run 2>&1 | head -20
# then ONE real episode:
./thuis.sh "https://www.vrt.be/vrtmax/a-z/flikken-maastricht/s15a4/" --output-dir "/mnt/HDD1/services/nextcloud/data/aldo/files/Media/tv/Flikken Maastricht" 2>&1 | grep -i "drm\|decrypt" 
# expected: 'DRM decryption successful: …' and an .mp4 appears in the FM dir
git add src/thuis/main.py tests/test_drm_decrypt.py
git commit -m "fix(drm): pass configured CDM path to decryptor instead of None

main.py hardcoded cdm_path=None, so decryption could never succeed even
with WVD_CDM_PATH set. Also stop defaulting DECRYPT_DRM policy to yes."
```

### 4e. Wontfix execution (THE active path — decided 2026-12-14)

No code change. Comment + close the GitHub issue: "No CDM available; FM episodes fail fast with status=drm and are skipped on scheduled runs (main.py:1448). Revisit if a CDM is obtained." Optionally remove FM from `watchlists/Flikken_Maastricht.txt` — owner call; default: leave it (fail-fast is harmless and keeps the door open).

---

## Task 5 — Verify qBittorrent seeding really happens

**Facts:** After a successful download the torrent_uploader plugin logs `Episode torrent added to qBittorrent: %s` (`src/thuis/plugins/torrent_uploader.py:433`) and the client logs `Torrent added to qBittorrent (savepath=…)` (`qbittorrent_client.py:231`). On 2026-12-14 the Thuis download completed 07:02, plugin tag resolution (`Default tag resolved: seed,tv`) logged 07:03:11, but **no "torrent added" line** exists in `logs/2026-12-14.log`. Either the plugin logs elsewhere, fails silently, or the grep missed it. qBittorrent host/user come from `config.local.yaml` (`torrent_uploader.qbittorrent.host` = `torrent.aldof.duckdns.org`) — credentials `[REDACTED]`, never print.

### Steps (read-only diagnosis first)

```bash
cd /mnt/HDD1/dev/06-apps-thuis-v4
grep -h "torrent added" logs/2026-12-14.log logs/watchlist.log | tail -3
# expected (healthy): ≥1 line naming Thuis.S32E6185… — if found in watchlist.log, seeding works; just also mirror to daily log (see below)
grep -h -i "6185" logs/2026-12-14.log | grep -i -E "torrent|seed|plugin|upload" | tail -10
# expected: shows plugin outcome after 07:03
```

If no added-line anywhere: check plugin logger routing — read how plugins are invoked in `main.py` (search `_plugin_config` / plugin host, cf. `tests/test_plugin_host.py`) and where `torrent_uploader`'s logger output goes; then run ONE manual download with `--auto-upload` and watch stdout:

```bash
./thuis.sh --watchlist watchlists/Thuis.txt --auto-upload 2>&1 | grep -i -E "torrent|seed" | tail -10
```

Confirm against qBittorrent itself (credentials from config file only — use python to read config, never echo password):

```bash
python3 - <<'EOF'
import sys; sys.path.insert(0, 'src')
from thuis.config import get_config
from thuis.plugins.qbittorrent_client import QBittorrentClient
cfg = get_config()
qb = cfg["plugins"]["torrent_uploader"]["qbittorrent"]
c = QBittorrentClient(host=qb["host"], username=qb["username"],
                      password=qb.get("password", ""), api_key=qb.get("api_key", ""))
assert c.auth_log_in(), "qB auth failed"
names = [t.get("name", "") for t in c.torrents_info()]
hits = [n for n in names if "Thuis.S32E6185" in n or "Thuis.S32E6184" in n]
print("seeding matches:", hits)   # expected: non-empty list
EOF
```

**Fix if broken** (only as diagnosed): most likely candidates — plugin logger not attached in subprocess mode (fix logger config in plugin host), or `add_torrent` returning False swallowed (ensure the `logger.warning` at `torrent_uploader.py:435/437/439` actually reaches a log file). Mirror the plugin's logger to the daily log file handler used by `thuis` logger. Add/extend a test in `tests/test_plugin_host.py` asserting the "torrent added" line is emitted (mock client). Keep the fix to log routing — do not redesign the uploader.

**Commit (if code changed):** `git add <changed files> && git commit -m "fix(plugins): route torrent_uploader logs to daily log"`. If seeding already works and only the daily log lacks the line, commit the one-line logging mirror or close the issue with the grep evidence.

---

## Task 6 — Log hygiene: 5.0 GB watchlist.log + daily-log retention

### 6a. Truncate now (ops)

```bash
cd /mnt/HDD1/dev/06-apps-thuis-v4
pgrep -f watchlist-runner && echo "runner active — wait for it to finish" || echo "idle"
truncate -s 0 logs/watchlist.log
ls -lh logs/watchlist.log     # expected: 0 bytes
```

(Append-mode `>>` makes truncation safe even mid-run, but prefer idle.)

### 6b. logrotate for watchlist.log

```bash
sudo tee /etc/logrotate.d/thuis-watchlist >/dev/null <<'EOF'
/mnt/HDD1/dev/06-apps-thuis-v4/logs/watchlist.log {
    weekly
    maxsize 100M
    rotate 4
    compress
    copytruncate
    missingok
    notifempty
}
EOF
sudo logrotate -d /etc/logrotate.d/thuis-watchlist 2>&1 | head -5
# expected: no error lines; 'considering log …' for watchlist.log
```

If `readlink -f` in Task 0 showed the canonical path differs, use that path above instead.

### 6c. Daily-log retention in the runner

Read `scripts/watchlist-runner.sh`, then add near the top (after `cd` into repo, before the `thuis` invocation):

```bash
# Retention: keep 30 days of daily app logs (watchlist.log is handled by logrotate)
find "$REPO/logs" -maxdepth 1 -name '20*.log' -mtime +30 -delete 2>/dev/null || true
```

Adapt `$REPO` to the variable the script already uses (read it first; if none, use the script's own dir: `REPO="$(cd "$(dirname "$0")/.." && pwd)"`).

### 6d. Verify + commit

```bash
ls -lh logs/*.log | head -5
bash -n scripts/watchlist-runner.sh && echo "syntax ok"
git add scripts/watchlist-runner.sh
git commit -m "chore(logs): prune daily logs >30d in runner (watchlist.log via logrotate)"
```

---

## Task 7 — Dedupe cron definitions (ops)

**Facts:** identical job in user crontab (line 6) and `/etc/cron.d/01-core-infra` (line 20, with user field `aldo`). **Decided by Aldo 2026-12-14: keep the system one (`/etc/cron.d`) as canonical, remove the user line.**

```bash
grep -c thuis-watchlist /etc/cron.d/01-core-infra   # expected: 1 (system copy stays)
crontab -l | grep -v 'thuis-watchlist' | crontab -
crontab -l | grep -c thuis-watchlist                 # expected: 0
grep -n thuis-watchlist /etc/cron.d/01-core-infra    # expected: the one surviving line
```

No repo commit (system config). Note the change in the GitHub issue. Rollback if needed: re-add the user line with `crontab -e`.

---

## Task 8 — Test collection: are `*_test.py` files picked up?

`pyproject.toml:10-13`:
```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
python_files = ["test_*.py"]
python_functions = ["test_*"]
```
Files `tests/classifier_test.py`, `tests/metadata_fetcher_test.py`, `tests/scene_namer_test.py`, `tests/url_parser_test.py` match `*_test.py` but **not** `test_*.py` → likely never collected (455 collected may exclude them).

```bash
cd /mnt/HDD1/dev/06-apps-thuis-v4
python3 -m pytest --collect-only -q 2>/dev/null | grep -c "_test.py::"
# if 0 → they are excluded. Fix:
```

Fix (only if excluded): add `"*_test.py"` to `python_files` in `pyproject.toml`, run full suite, fix fallout minimally (imports/fixtures only — if a `*_test.py` file is bit-rotted beyond a quick fix, rename it `test_<name>.py` only when fixing it; do not delete coverage silently — if unfixable in this pass, note it in the issue and leave `python_files` unchanged):

```bash
python3 -m pytest -q 2>&1 | tail -2     # expected: collected count >455, all passing (or documented pre-existing failures)
git add pyproject.toml tests/
git commit -m "test: collect *_test.py files (classifier/metadata/scene_namer/url_parser)"
```

If already collected (count > 0): close issue with the count as evidence; no change.

---

## Task 9 — Commit the 9-file WIP (after Tasks 1–3 are in, so diffs are clean)

```bash
cd /mnt/HDD1/dev/06-apps-thuis-v4
git status --porcelain        # exact list (Task 0 recorded it; re-check — Tasks 1-3 changed main.py/tests)
git diff --stat
```

Read each diff (`git diff -- <file>`) before committing. Group into logical commits (adjust to what the diff actually shows; if a file's diff mixes concerns, commit it alone with an honest message):

```bash
python3 -m pytest -q 2>&1 | tail -2    # MUST be green (vs Task 0 baseline) before first WIP commit
git add src/thuis/plugins/transcoder.py   # + its tests if modified
git commit -m "feat(transcoder): <summarize from diff>"
git add src/thuis/plugins/torrent_uploader.py src/thuis/plugins/qbittorrent_client.py
git commit -m "feat(torrent): category support for qBittorrent uploads"
git add src/thuis/main.py src/thuis/season_detector.py tools/plugins/scene_namer.py
git commit -m "feat: <summarize from diff>"
# any remaining files: one commit each, message from its diff summary
git status --porcelain        # expected: clean
```

If the full suite is red on WIP files: do not commit red. Either fix forward (small, tested) or `git stash` the offending file, commit the rest, and file/stay on the issue with the failure output. Never commit with `--no-verify`.

Then push **once, at the end** (decided by Aldo 2026-12-14: push at end, after all task commits — not after each commit): `git push` after Tasks 1–3, 5–6, 8–9 commits are all in and the full suite is green. Confirm remote/branch (`git remote -v`, `git branch -vv`) before pushing; if `v4/main` has no upstream yet, `git push -u origin v4/main`.

---

## Task 10 — Hygiene + idle-show verification (no code)

```bash
cd /mnt/HDD1/dev/06-apps-thuis-v4
rm -f src/thuis/state.db        # 0-byte stub from 2026-10-09; real DB is ~/.thuis/state.db
sqlite3 ~/.thuis/state.db "SELECT path, last_scan FROM watchlist_scans ORDER BY last_scan DESC LIMIT 5;"
# expected: podcast.txt + Fc_De_Kampioenen.txt last_scan within ~1 week (proves idle = scanned, nothing new)
sqlite3 ~/.thuis/state.db "SELECT url, last_status, last_run FROM entries WHERE last_status='drm' ORDER BY last_run DESC LIMIT 5;"
# expected: Flikken Maastricht episodes (documented DRM block, Task 4)
```

Also answer in the issue: is config `database_path: data/watchlist.db` (`config.yaml:28`) read anywhere? `grep -rn database_path src/` — if only `config.py:54` env mapping and never consumed by `WatchlistDB` (which defaults to `~/.thuis/state.db`), note as dead config in the issue; removing it is a separate, owner-approved change (YAGNI: just document).

---

## Tests / validation (overall)

- **Per-task TDD** as written above: Tasks 1, 2, 3, 4c, 8 each start from a demonstrably failing test/command and end green.
- **Full suite gate** before every commit: `python3 -m pytest -q` (455+ collected; compare against Task 0 baseline — no new failures).
- **Live acceptance checks** (after deploy, next scheduled runs):
  1. Weekday 00:00 FM run: `grep -c "closed database" logs/$(date +%F).log` → `0`.
  2. Next Thuis episode: file in `Media/tv/Thuis/`, `downloaded_files` row exists, “torrent added” line found in a log (Task 5 evidence).
  3. Postbus X: dir exists, files landing within 24 h of a `[daily]` trigger.
  4. Flikken: `[weekdays]` due/skip line in `logs/watchlist.log` on the next weekday.
  5. `ls -lh logs/watchlist.log` stops growing unboundedly (logrotate debug shows config accepted).
  6. `crontab -l | grep -c thuis-watchlist` → `0`; system cron still fires hourly (watchlist.log mtime advances).
- **Rollback:** all code fixes are small, single-purpose commits — revert per-commit if a live check regresses. Ops changes (logrotate file, crontab line, truncated log) are individually reversible; `watchlist.log` content before truncation is not recoverable (it is a debug log; accepted).

## Risks, tradeoffs, open questions

1. **DRM: wontfix + future-plugin rule (decided 2026-12-14).** No CDM available; DRM cannot be fixed currently. Do not wire decryption into core. Any future DRM decryption must be an optional plugin (opt-in, separately installable), because DRM-related code can be flagged. The existing optional `drm_decrypt` import pattern (`main.py:127-131`) is the model. This plan never prints or commits `.env` values (`.env` is gitignored + untracked — correct).
2. **`main.py` is a 120 KB monolith** (2606 lines). Tasks 1/4 touch surgical blocks; the helper-extraction in Task 1 is the only structural change. Resist further refactors in this pass (YAGNI).
3. **DB path ambiguity:** `WatchlistDB()` defaults to `~/.thuis/state.db`; `config.yaml database_path` looks dead. Task 10 documents it; unifying is out of scope unless grep proves something reads it.
4. **Duplicate cron removal** relies on `/etc/cron.d/01-core-infra` persisting. If that file is generated by 01-core-infra tooling (name suggests so), regenerating it later is fine — the user-crontab copy is the redundant one either way.
5. **Log truncation** destroys history in `watchlist.log` (the 5 GB file). It is append-only debug output; daily logs (`logs/YYYY-MM-DD.log`) retain the real record. Accepted tradeoff, called out in Task 6.
6. **WIP commit grouping** depends on diffs not inspected line-by-line for this plan; Task 9's read-first steps are mandatory. If WIP and Task 1 fixes collide in `main.py`, commit Task 1 first (order above already does).
7. **Decisions recorded (Aldo, 2026-12-14):**
   - Task 4 DRM: **wontfix for now** (no CDM; cannot be fixed currently). Future DRM = optional plugin only, never core (DRM code can be flagged).
   - Task 3 Flikken schedule: **[weekdays]** (not weekly).
   - Task 7 cron: **keep system `/etc/cron.d`**, remove user crontab line.
   - Task 9 push policy: **push once at the end**, after all commits.
   - `.env` gitignored + untracked = acceptable; only rule is never print values.
   - Remaining minor open item: whether to remove the FM entry from `watchlists/Flikken_Maastricht.txt` — default leave it (fail-fast + skip); decide at execution time.
