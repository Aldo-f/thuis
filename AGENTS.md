# AGENTS.md — thuis (v4/main, aldo-f/thuis)

Python CLI that downloads VRT MAX with yt-dlp (DRM-capable via patched yt-dlp in `.venv`). Local repo at `~/dev/06-apps-thuis-v4`.

## Entry / execution (do not guess)
- `./thuis.sh <url>` (sets `PYTHONPATH=src`, prefers `.venv/bin/python3`; intercepts `--follow` / `doctor`)
- Direct: `python -m thuis.main <url>` or `python src/thuis/main.py`
- `thuis doctor` subcommand delegates to `main.py doctor`
- `.venv/` contains the patched yt-dlp — use it; don't rely on global yt-dlp

## Config (deep-merge, highest wins)
1. `config.yaml` (tracked defaults) 2. `config.local.yaml` (gitignored secrets) 3. env vars (`OUTPUT_DIR`, `DECRYPT_DRM`, `WVD_CDM_PATH`, etc.)
- NEVER put secrets in `config.yaml`; copy `config.yaml.example → config.local.yaml`
- DRM default `enabled: false`; enable via `config.local.yaml` with `cdm_path` / `decrypt_policy`
- Watchlists: first non-comment line = output dir; lines = `[schedule] URL # comment`; schedules: `[daily]`, `[weekly]`, `[weekdays HH:MM]`, or none (needs `--now`)

## Tests / lint / type (CI: 3.11/3.12/3.13, `|| true` on lint/type)
- Run: `pytest tests/ --tb=short -q` (or `pytest -x` to stop first)
- Single file: `pytest tests/classifier_test.py` or `pytest tests/test_cdm.py`
- Naming is mixed: both `test_*.py` (pyproject.ini) and `*_test.py` exist; both work
- Lint: `ruff check src/ tests/`
- Type: `mypy src/thuis/ --ignore-missing-imports`
- Test fixtures / conftest in `tests/`; `.coverage/`, `.pytest_cache/` gitignored

## Package / plugins
- Source: `src/thuis/`; package entry `__init__.py` re-exports helpers
- CLI args built by `src/thuis/cli/args.py::build_parser()`; orchestrator `cli/orchestrator.py`
- Plugin manager `plugin_host.py::PluginManager`; load via entry points; postprocess hooks declared in `pyproject.toml` `[thuis.postprocess]`
- Plugins: `torrent_uploader`, `metadata_enricher`, `qbittorrent_client`, `tribler_client`, `season_detector`, `ext_to_client`

## Anti-patterns (verified)
- ❌ Do NOT commit `.env`, secrets, or `config.local.yaml`; copy `config.yaml.example → config.local.yaml`
- ❌ Don't use `:latest` tags (not applicable locally, but policy for deploy)
- ❌ `.venv/` is required for patched yt-dlp; don't assume global package
- ❌ `drm.enabled: true` without `cdm_path` set = bad config

## Quick reference commands
```bash
# CLI
./thuis.sh https://www.vrt.be/vrtmax/...
./thuis.sh doctor

# Dev / verify
pytest tests/test_cdm.py -v
ruff check src/ tests/
mypy src/thuis/ --ignore-missing-imports
cp config.yaml.example config.local.yaml
```

---
Repo: `aldo-f/thuis` branch `v4/main` · Source root `/mnt/HDD1/dev/06-apps-thuis-v4` · Generated 2026-10-28
