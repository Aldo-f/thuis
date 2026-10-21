# AGENTS.md — src/thuis

## OVERVIEW
Thuis v4 Python package (v4.1.0 from `pyproject.toml`). Module boundary at `__init__.py`; 25 core source files (~346KB). High symbol density (>30 symbols); high export count (>10 in main, transcoder, watchlist); high reference centrality (main: 32 imports; transcoder, url_parser, watchlist, cdm import counts 10-12).

## STRUCTURE
```
src/thuis/
├── __init__.py              # package entry (re-exports helpers)
├── main.py                   # CLI entry (2607 lines, 35 exports)
├── config.py                 # config (103 lines, 6 exports)
├── cdm.py                    # DRM CDM (306 lines, 9 exports)
├── classifier.py             # content type (83 lines, 3 exports)
├── codec_detector.py         # codecs (65 lines, 1 export)
├── codec_map.py              # resolution mapping (63 lines, 2 exports)
├── doctor.py                 # doctor CLI (417 lines, 5 exports)
├── drm_decrypt.py            # DRM decryption (631 lines, 17 exports)
├── extract_cdm.py            # CDM extraction (298 lines, 6 exports)
├── filename_parser.py        # filename parsing (186 lines, 2 exports)
├── metadata_fetcher.py       # metadata (223 lines, 4 exports)
├── normalizer.py             # normalization (221 lines, 1 export)
├── plugin_host.py            # plugin manager (108 lines, 3 exports)
├── plugins/                  # plugin sub-package
│   ├── ext_to_client.py
│   ├── metadata_enricher.py
│   ├── qbittorrent_client.py
│   ├── season_detector.py
│   ├── torrent_uploader.py
│   └── tribler_client.py
├── probe.py                  # credential probe (134 lines, 3 exports)
├── scene_namer.py            # naming (228 lines, 8 exports)
├── show_resolver.py          # title resolver (158 lines, 3 exports)
├── state.db                  # watchlist DB
├── transcoder.py             # transcoding (805 lines, 21 exports)
├── url_parser.py             # VRT URL parsing (119 lines, 3 exports)
└── watchlist.py              # watchlist (676 lines, 17 exports)
```

## WHERE TO LOOK
| Task | Location | Notes |
|------|----------|-------|
| CLI entry | `main.py` | Uses `cli/orchestrator.py` + `cli/args.py` |
| Config | `config.py` | Reads `config.yaml` + `config.local.yaml` + env |
| Plugins | `plugin_host.py` | `load_entry_point_plugins()` wires `pyproject.toml` entries |
| DRM | `drm_decrypt.py` | 17 exports; uses `pywidevine`; requires `mp4decrypt`/`shaka-packager`/`ffmpeg` |
| Watchlist | `watchlist.py` | `WatchlistDB`, `WatchlistEntry`, `WatchlistFile`; `--watchlist` feature |
| Transcoding | `transcoder.py` | 21 exports; `ffmpeg`-based; `scan_directory_for_videos()` |

## CONVENTIONS
- **Module boundary**: `__init__.py` exists; package entry point per `pyproject.toml` name=`thuis`
- **Config hierarchy**: `config.yaml` (tracked) → `config.local.yaml` (gitignored) → env vars (highest)
- **DRM default off**: `drm.enabled: false`; must set `cdm_path`, `decrypt_policy: yes/no/prompt`
- **Plugin postprocess**: `torrent_uploader:postprocess` declared in `pyproject.toml`; wired via `PluginManager`
- **CLI wrapper**: `thuis.sh` sets `PYTHONPATH`, prefers `.venv/bin/python3`, intercepts `doctor` subcommand
- **State DB**: `state.db` (watchlist tracking) — gitignored, persisted

## ANTI-PATTERNS (THIS PROJECT)
- ❌ Importing from `thuis.main` just to get `watchlist_helpers` (alias at bottom of `main.py`) — prefer `thuis.cli.watchlist_helpers`
- ❌ Adding new plugins without registering in `pyproject.toml` `[thuis.postprocess]` section
- ❌ Hardcoding `wvd_path` in source — always go through config/env
- ❌ Changing `main.py` without updating corresponding `.specify/` spec file (each module has a spec)

## NOTES
- **Scored 17 (>15)** — earns its own file because of module boundary, high symbol density, and reference centrality.
- **Parent (root AGENTS.md)** covers cross-subtree conventions (Config hierarchy, Plugin system, Watchlist format, TLS/Traefik external network).
- **Child directories (`cli/`, `plugins/`) score <8** — covered by this file (no separate AGENTS.md needed).
