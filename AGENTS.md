# AGENTS.md — 06-apps-thuis-v4

## Overview
Thuis v4 home app (repo `aldo-f/thuis`, branch `v4/main`), deployed via manifest to `~/dev/06-apps-thuis-v4/`. Python-based CLI tool for downloading VRT MAX content using yt-dlp with DRM support.

## Structure
```
06-apps-thuis-v4/
├── infra/                          # Infra templates, deployed to runtime
│   ├── docker-compose.yml          # source of truth (copied to runtime on deploy)
│   ├── .env.template               # env template → runtime .env (gitignored)
│   └── repos.manifest.jsonc        # repo mapping: infraSubdir: "infra", branch v4/main
├── src/                            # Python source package
│   └── thuis/                      # thuis package (v4/main)
│       ├── __init__.py             # package entry point
│       ├── main.py                 # CLI entry point (2607 lines, 35 exports)
│       ├── config.py               # config loading (103 lines, 6 exports)
│       ├── cdm.py                  # DRM CDM handling (306 lines, 9 exports)
│       ├── classifier.py           # content type classification (83 lines, 3 exports)
│       ├── codec_detector.py       # codec detection (65 lines, 1 export)
│       ├── codec_map.py            # resolution mapping (63 lines, 2 exports)
│       ├── doctor.py               # doctor CLI tool (417 lines, 5 exports)
│       ├── drm_decrypt.py          # DRM decryption (631 lines, 17 exports)
│       ├── extract_cdm.py          # CDM extraction (298 lines, 6 exports)
│       ├── filename_parser.py      # filename parsing (186 lines, 2 exports)
│       ├── metadata_fetcher.py     # metadata fetch (223 lines, 4 exports)
│       ├── normalizer.py           # normalization (221 lines, 1 export)
│       ├── plugins/                # plugin system
│       │   ├── __init__.py
│       │   ├── ext_to_client.py    # ext client (179 lines, 1 export)
│       │   ├── metadata_enricher.py # TMDB/ImgBB (299 lines, 2 exports)
│       │   ├── qbittorrent_client.py # qBittorrent (285 lines, 1 export)
│       │   ├── season_detector.py  # season detection (112 lines, 1 export)
│       │   ├── torrent_uploader.py # torrent uploader (516 lines, 3 exports)
│       │   └── tribler_client.py   # Tribler client (92 lines, 1 export)
│       ├── probe.py                # credential probe (134 lines, 3 exports)
│       ├── show_resolver.py        # show title resolver (158 lines, 3 exports)
│       ├── scene_namer.py          # scene naming (228 lines, 17 exports)
│       ├── state.db                # watchlist state database
│       ├── transcoder.py           # transcoding (805 lines, 21 exports)
│       ├── url_parser.py           # VRT URL parsing (119 lines, 3 exports)
│       └── watchlist.py            # watchlist management (676 lines, 17 exports)
├── tests/                          # Full test suite (~330 tests)
├── watchlists/                     # URL watchlist files
├── scripts/                        # Utility scripts
├── config.yaml.example             # safe config template (committed)
├── config.yaml                     # user config (gitignored overrides via config.local.yaml)
├── pyproject.toml                  # build config (setuptools)
├── requirements.txt                # runtime deps (yt-dlp, pytest, python-dotenv, pywidevine)
├── .github/                        # CI (test matrix: 3.11/3.12/3.13, ruff, mypy)
├── docs/                           # Documentation
├── .specify/                       # Specifications
├── .hermes/                        # Skill plans
└── .omo/                           # Session evidence (ephemeral)
```

## WHERE TO LOOK
| File | Purpose |
|------|---------|
| `infra/docker-compose.yml` | Service definition: image, ports, volumes, networks, healthcheck (Traefik termination) |
| `infra/.env.template` | Required env vars (no secrets; copy to `.env` at runtime via `config.yaml.example` → `config.local.yaml`) |
| `src/thuis/__init__.py` | Package entry point — re-exports key helpers for convenience |
| `src/thuis/main.py` | CLI entry point — `thuis <command> [args]` |
| `src/thuis/config.py` | Config loading (yaml defaults + local overrides + env vars) |
| `src/thuis/plugins/` | Plugin system — each plugin extends `PluginManager` |
| `tests/` | Full test suite — pytest with coverage |

## CODE MAP
| Symbol | Type | Location | Refs | Role |
|--------|------|----------|------|------|
| `thuis` | package | `src/thuis/` | 35 (main) | Core package |
| `main` | function | `src/thuis/main.py` | 32 imports | CLI entry |
| `transcoder` | class/module | `src/thuis/transcoder.py` | 21 exports | Media transcoding |
| `cdm` | class/module | `src/thuis/cdm.py` | 10 imports | DRM CDM handling |
| `url_parser` | class/module | `src/thuis/url_parser.py` | 10 imports | VRT URL parsing |
| `watchlist` | class/module | `src/thuis/watchlist.py` | 12 imports | Watchlist management |
| `torrent_uploader` | class/module | `src/thuis/plugins/torrent_uploader.py` | 15 exports | Torrent upload |
| `metadata_enricher` | class/module | `src/thuis/plugins/metadata_enricher.py` | 10 exports | Metadata enrichment |
| `QBittorrentClient` | class | `src/thuis/plugins/qbittorrent_client.py` | 5 refs | qBittorrent API client |
| `TMDBClient` | class | `src/thuis/plugins/metadata_enricher.py` | 2 refs | TMDB API client |
| `SeasonDetector` | class | `src/thuis/plugins/season_detector.py` | 5 refs | Season detection |
| `build_parser` | function | `src/thuis/cli/args.py` | 3 refs | CLI argument parsing |
| `run_cli` | function | `src/thuis/cli/orchestrator.py` | 1 refs | CLI orchestrator |

## CONVENTIONS
- **Package layout**: `src/thuis/` follows standard Python package with `__init__.py` entry point
- **CLI pattern**: `thuis.sh` prepends `PYTHONPATH="$SCRIPT_DIR/src"` and invokes `thuis.main`; `thuis doctor` subcommand delegates to `main.py doctor`
- **Config hierarchy**: `config.yaml` (tracked defaults) + `config.local.yaml` (gitignored secrets) + env vars (`OUTPUT_DIR`, `DECRYPT_DRM`, `WVD_CDM_PATH`, etc.); env vars highest priority
- **Plugin system**: Each plugin registers via `PluginManager.load_entry_point_plugins()`; plugin modules export a class and optionally postprocess functions declared in `pyproject.toml` `[thuis.postprocess]` section
- **DRM disabled by default**: `config.yaml.example` has `drm.enabled: false`; enable via `config.local.yaml` with `cdm_path`, `decrypt_policy`
- **Watchlist format**: First non-comment line = output dir; subsequent lines = `[schedule] URL # comment`; schedules: `[daily]`, `[weekly]`, `[weekdays HH:MM]`, or none (requires `--now`)
- **External network**: joins `traefik_net` for TLS termination via Traefik
- **Healthcheck**: `GET /health` (Traefik + Docker both probe)
- **Volumes**: `config` (app config), `data` (app data) persisted

## ANTI-PATTERNS (THIS PROJECT)
- ❌ Editing `~/dev/06-apps-thuis-v4/infra/` directly — overwritten on next deploy
- ❌ Committing `.env` or secrets to the thuis repo — use `.env.template` + vault
- ❌ Hardcoding paths in compose — use `${CONFIG_DIR}`, `${DATA_DIR}` placeholders
- ❌ Adding services to this compose — one service per component; create new component instead
- ❌ Putting passwords, API keys, or tokens in `config.yaml` — use `config.local.yaml` (gitignored) or env vars
- ❌ Using `:latest` Docker tags — pin to specific versions
- ❌ Bypassing Ansible sentry tool declarations — add CLI tools to `01-core-infra/ansible/roles/tools/defaults/main.yml` first

## UNIQUE STYLES
- **Watchlist scheduling**: `[daily]`, `[weekly]`, `[weekdays 10:00]` formats with automatic scheduling; manual entries require `--now` flag
- **DRM aware**: Optional CDM/WVD decryption pipeline; disabled by default; config deep-merge: `config.yaml` + `config.local.yaml` + env vars
- **Plugin postprocess**: qBittorrent post-torrent hook declared in `pyproject.toml` and wired through `PluginManager`

## COMMANDS
```bash
# Service deploy (via Ansible)
./install.sh --tags containers --limit-services '["05-media-jellyfin","04-network-traefik"]'

# Full deploy
cd ~/dev && ./install.sh

# Service health
./install.sh --tags containers --limit-services '["<svc>"]'

# Verify container health
docker exec <container> curl -fsS http://127.0.0.1:<port>/health

# Tail Traefik logs
docker logs -f traefik 2>&1 | tail -100

# Thuis CLI
./thuis.sh <command> [args]

# Thuis doctor
./thuis.sh doctor

# Run tests
cd ~/dev/06-apps-thuis-v4 && python -m pytest tests/ --tb=short -q

# Lint
ruff check src/ tests/

# Type check
mypy src/thuis/ --ignore-missing-imports

# Config
cp config.yaml.example config.local.yaml  # then edit secrets
```

## NOTES
- **TLS certificates** managed by cert-manager (Helm, `cert-manager` namespace) via Let's Encrypt HTTP-01. One `Certificate` resource (`aldof-domains`) with explicit DuckDNS domain SANs → secret `aldof-domains-tls`. All IngressRoutes use `tls.secretName: aldof-domains-tls`.
- **One shared TLS secret** — all IngressRoutes reference `aldof-domains-tls`. Do not create per-domain secrets.
- **Traefik on pi5 only** — patch deployment with `nodeSelector: kubernetes.io/hostname: pi5` + control-plane toleration. pi3 is unreliable.
- **IngressClass `traefik`** must exist with `ingressclass.kubernetes.io/is-default-class: "true"` so cert-manager's HTTP-01 solver ingresses are picked up by Traefik.
- **Verify after changes**: `openssl s_client -connect <domain>:443 -servername <domain> | openssl x509 -noout -subject -issuer` → expect `issuer=Let's Encrypt`.
- **If challenges stay `pending`**, check: (1) port 80 reachable externally, (2) IngressClass exists, (3) Traefik pod on pi5, (4) svclb-traefik DaemonSet running.
- **DAG-based init-deep**: repo measured at 1.56MB source → N_quick=4 (at DAG boundary, inline path used after auth failure). AGENTS.md hierarchy generated per init-deep skill with scoring matrix.
- **AGENTS.md history**: root file initially described only `infra/docker-compose` layout; expanded to include full Python package structure, export map, and conventions after init-deep analysis.
- **Run `./install.sh` idempotently**: re-running must produce zero changes after success.
- **Known state**: `.venv/` virtual env contains patched yt-dlp for VRT MAX; `.coverage/` is test coverage output (gitignored); `.pytest_cache/` is pytest caching (gitignored).

---
Generated: 2026-10-21
Commit: 5534983
Branch: v4/main