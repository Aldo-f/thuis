# Plan: Publish episode & season torrents to multiple torrent sites

_Saved 2026-12-15 · Rev. 3 — Tribler via Helm chart on k3s is the preferred install route (Task 4). Rev. 2 — ext.to re-included as one adapter among many (cookie-auth form upload, probe-gated); rev. 1 of this plan had dropped it. Supersedes `2026-12-15_202129-ext-to-publish.md` · Workspace: `/mnt/HDD1/dev/06-apps-thuis-v4` · For: implementer with zero context. Follow tasks in order._

## Goal

Every episode and season-pack torrent the `torrent_uploader` plugin creates is published to **several** torrent destinations — own static index site, archive.org, Tribler, ext.to, and (where probe allows) 1337x/Nyaa — exactly once per destination, with the episode/season `.md` as description, gated by per-destination config toggles.

## Candidate destinations (researched 2026-12-15)

| Destination | Upload method | Automation | Notes |
|---|---|---|---|
| **Own static index** (HTML pages + `.torrent` files on Aldo's existing domain) | Generate files locally, served as-is | ✅ Full — no account, no captcha, no API drift | Torrent already non-private + public trackers (opentracker) + DHT ⇒ peer discovery works via magnet alone. Most reliable "site". |
| **archive.org** | Real API (`internetarchive` PyPI lib / ias3 S3 API, access+secret keys from account) | ✅ Full | Upload the `.torrent` (+ optional md) as item files; IA builds its own torrent per item. Risk: takedown of copyrighted TV content. |
| **Tribler** (already in codebase) | Local REST API (`src/thuis/plugins/tribler_client.py`, port 8085) | ✅ Full | Anonymous decentralized seeding + Tribler-internal search index. Already wired for seasons behind `tribler.enabled`. Becomes one adapter among many. |
| **1337x** | Web form only (unofficial API is read-only/search) | ⚠️ Cookie-session form POST if probe shows no captcha wall on upload | Registration open. Search-first rule (dupes). Probe (Task 0) decides. |
| **Nyaa** | Web form only (open-source codebase `nyaadevs/nyaa` — field names known) | ⚠️ Cookie-session form POST if probe clears it | Anime-focused; probe must confirm live-action TV acceptance + category IDs. |
| TorrentGalaxy | Form + account review/rep system | ❌ Likely blocked | Excluded unless probe surprises. |
| EZTV | Trusted uploaders only, registration closed to uploads | ❌ | Excluded. |
| **ext.to** | Form; plain `requests` gets 403 (Cloudflare) | ⚠️ Cookie-session form POST (browser UA + exported session/`cf_clearance` cookie) — probe decides | Included per Aldo (2026-12-15): "more than just ext.to". Existing `ext_to_client.py` is the starting skeleton, reworked into the adapter (Task 6); its guessed fields/category IDs must be replaced by probe-observed ones. |

## Current context / assumptions (verified 2026-12-15)

- App: Python CLI `thuis` (`src/thuis/main.py`), venv `.venv/`, run from project root: `PYTHONPATH=src .venv/bin/python -m thuis.main …`. Config: `config.yaml` + `config.local.yaml` (secrets — **never print/commit values**).
- `metadata_enricher` plugin writes `.md` per episode (`Fc_De_Kampioenen.S01E01.md`) and per season (`Fc_De_Kampioenen.S01.md`) beside downloads in `/mnt/HDD1/services/nextcloud/data/aldo/files/Media/tv/<Show>/`, with title/S/E/resolution/TMDB/IMDb — ideal descriptions. ⚠️ Its `Torrent:` line is buggy (wrong file) — strip it when building descriptions.
- `src/thuis/plugins/torrent_uploader.py`: episode flow = create/reuse `.torrent` → qBittorrent add (never published anywhere today). Season flow additionally creates pack via `create_torrent_for_files()` → dormant ext.to block (~line 508) → optional Tribler (`tribler_client.add_torrent`, gated `tribler.enabled`, config under `plugins.torrent_uploader.tribler`).
- Torrents are **not private** (`private` unset) and announce to public trackers (`udp://tracker.opentrackr.org:1337/announce`) ⇒ DHT/PEX/magnet discovery already works for anyone holding a magnet/torrent.
- Tests live in `tests/` (`test_torrent_uploader_season.py` is the style reference). Run: `PYTHONPATH=src .venv/bin/python -m pytest tests/ -q`.
- ⚠️ A 267-episode watchlist run may still be in flight — **no backfill until it finishes** (`pgrep -f 'thuis.main.*--watchlist'` empty).

## Architecture / proposed approach

New package `src/thuis/publish/` with one adapter class per destination behind a tiny `Publisher` protocol returning a `PublishResult`; `torrent_uploader` gains one `_publish_all()` helper (episode + season flows) that fans out to all enabled adapters, records per-site state in a registry `.published.json` in the show dir keyed `infohash → site → {url, ts}`, and never lets a publish failure fail the download. A `thuis publish` CLI mode backfills existing torrents per-site with `--dry-run`/`--limit`. Phase order de-risks: own-index + Tribler first (zero external deps), then archive.org (needs keys), then form-site adapters only if the probe clears them.

---

## Task 0 — Probe matrix (no code)

For **ext.to**, **1337x** and **Nyaa** (others are settled above): in a real browser, register/login (Aldo creates accounts; logins done by human, cookies exported by implementer — names only in docs, never values), open the upload form, record: field names, category option values (esp. "TV"), CSRF mechanism, captcha presence on login/upload, duplicate-title error text, success URL pattern. For archive.org: confirm keys page reachable and `internetarchive` lib installs (`pip download` check only). Write `.hermes/plans/site-probe.md`: one section per site, verdict `FORM_OK` / `CAPTCHA_BLOCKED` / `POLICY_NO`. **Rule: an adapter is built only for `FORM_OK` sites; everything else stays config-documented as unsupported.**

**Verify:** matrix exists; each of ext.to/1337x/Nyaa has a verdict backed by observed form HTML (save sanitized HTML snippets — no cookie values). For ext.to additionally record whether a browser-exported cookie + matching UA makes plain `requests` GET `/login/` return 200 (throwaway script) — that decides cookie adapter vs stub.

## Task 1 — Framework: protocol, registry v2, magnet builder, description builder (TDD)

Create `src/thuis/publish/__init__.py`, `src/thuis/publish/base.py`:

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass
class PublishResult:
    site: str
    ok: bool
    url: str = ""
    error: str = ""
    duplicate: bool = False


class Publisher(Protocol):
    name: str

    def publish(self, torrent_path: Path, title: str, description: str, category: str = "TV") -> PublishResult:
        """Upload torrent_path to this destination. Never raises; failures return ok=False."""
        ...
```

In `src/thuis/publish/registry.py`:

```python
import json
from datetime import datetime, timezone
from pathlib import Path


def load_registry(show_dir: Path) -> dict:
    """{infohash: {site: {"url": str, "ts": str}}} persisted at <show_dir>/.published.json"""
    reg = show_dir / ".published.json"
    if reg.exists():
        try:
            data = json.loads(reg.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def mark_published(show_dir: Path, registry: dict, infohash: str, site: str, url: str) -> None:
    registry.setdefault(infohash, {})[site] = {
        "url": url,
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (show_dir / ".published.json").write_text(
        json.dumps(registry, indent=2, sort_keys=True), encoding="utf-8"
    )


def is_published(registry: dict, infohash: str, site: str) -> bool:
    return site in registry.get(infohash, {})
```

In `src/thuis/publish/meta.py` (magnet + infohash + description; `libtorrent` already a project dep):

```python
import libtorrent as lt
from pathlib import Path
from urllib.parse import quote


def infohash_of(torrent_path: Path) -> str:
    return str(lt.torrent_info(str(torrent_path)).info_hash())


def magnet_link(torrent_path: Path) -> str:
    ih = infohash_of(torrent_path)
    d = lt.bdecode(torrent_path.read_bytes())
    urls: list[str] = []
    if d.get(b"announce"):
        urls.append(d[b"announce"].decode())
    for tier in d.get(b"announce-list", []):
        for u in tier:
            urls.append(u.decode())
    params = [f"xt=urn:btih:{ih}"] + [f"tr={quote(u, safe='')}" for u in dict.fromkeys(urls)]
    return "magnet:?" + "&".join(params)


def description_from_md(md_path: Path) -> str:
    """Episode/season .md minus the buggy Torrent: line."""
    lines = [
        ln for ln in md_path.read_text(encoding="utf-8", errors="replace").splitlines()
        if not ln.strip().lower().startswith("- **torrent**")
    ]
    return "\n".join(lines).strip()
```

Tests `tests/test_publish_framework.py`: registry roundtrip + per-site independence (mark site A, assert site B unpublished); `description_from_md` strips torrent line; `magnet_link` on a tiny valid torrent fixture (build with `lt.create_torrent` over a 1-byte dummy file in tmp_path — assert starts `magnet:?xt=urn:btih:` and contains `tracker.opentrackr.org` URL-encoded). RED → implement → GREEN → commit: `git add src/thuis/publish tests/test_publish_framework.py && git commit -m "publish framework: protocol, registry, magnet/description helpers"`.

## Task 2 — Config schema (no TDD; verify by load)

Add to `config.yaml` under `plugins.torrent_uploader` (values in `config.local.yaml` only):

```yaml
  # Multi-site torrent publishing (all destinations OFF by default)
  publish:
    enabled: false            # master switch
    delay_seconds: 10         # pause between backfill uploads
    own_index:
      enabled: false
      index_dir: ""           # local dir served by web server, e.g. /srv/torrents
      base_url: ""            # public base URL, e.g. https://aldof.duckdns.org/torrents
    archive_org:
      enabled: false
      access_key: ""          # config.local.yaml ONLY
      secret_key: ""
    tribler:
      enabled: false          # reads api_port/api_key/anon_hops/safe_seeding from publish.tribler,
                              # falling back to legacy torrent_uploader.tribler keys
    ext_to:
      enabled: false
      cookie: ""              # browser session cookie (incl. cf_clearance if present); probe-gated
    x1337:
      enabled: false
      cookie: ""              # browser session cookie; built only if probe = FORM_OK
    nyaa:
      enabled: false
      cookie: ""
```

**Verify:** `PYTHONPATH=src .venv/bin/python -c "from thuis.config import get_config; print(sorted(get_config()['plugins']['torrent_uploader']['publish']))"` → `['archive_org', 'delay_seconds', 'enabled', 'ext_to', 'nyaa', 'own_index', 'tribler', 'x1337']`.

## Task 3 — Own-index adapter (TDD)

`src/thuis/publish/own_index.py`: class `OwnIndexPublisher(name="own_index", index_dir, base_url)`. `publish()`:
1. `dest_dir = index_dir / <show slug>` — show slug derived from torrent filename prefix before `.S##` (episodes) / `.Season.` (packs); if derivation fails, use torrent stem. Implement `_show_slug(torrent_path)` and test it against real names: `FC.De.Kampioenen.S01E01.1080p.WEB-DL.AAC.x264.torrent` → `fc-de-kampioenen`; `FC_De_Kampioenen.Season.02.Pack.torrent` → `fc-de-kampioenen`.
2. Copy torrent → `dest_dir/torrents/<name>` (overwrite OK — content-addressed by name).
3. Regenerate `dest_dir/index.html`: full listing rebuilt from `dest_dir/torrents/*.torrent` (idempotent): for each torrent, row with title (stem, dots→spaces), `<a href="torrents/<name>">Download .torrent</a>`, magnet link `href` from `magnet_link()`, and the description block (escape HTML via `html.escape`; description passed in). Header: show title. Minimal inline CSS, no JS.
4. Return `PublishResult(site=self.name, ok=True, url=f"{base_url}/{slug}/")`.

Tests `tests/test_publish_own_index.py`: publish 2 episode torrents + 1 pack into tmp `index_dir`; assert files copied, `index.html` contains both episode titles, a `magnet:?xt=urn:btih:` href, and the description text; republish same torrent → still exactly 1 row (regeneration dedupes by filename). RED→GREEN→commit `git commit -am "publish: own static index adapter"`.

## Task 4 — Tribler on the Pi5 + adapter (TDD, thin wrapper)

**Dual seeding — yes, by design:** qBittorrent and Tribler are independent processes on independent networks. The same `.torrent` is added to qBittorrent exactly as today *and* submitted to Tribler; both seed the same files from disk concurrently. (Today only season packs reach Tribler, via an inline block; Task 7's fan-out makes Tribler a normal adapter for episodes too.)

**Tribler on Pi5 hardware:** historically unsupported (old Pi3-era libtorrent wheel problems), but Tribler now publishes an official **ARM64 `.deb`** (tribler.net downloads) and an official Docker image (`tribler/tribler`). Verified 2026-12-15: this Pi5 is aarch64, 7.9 GiB RAM (~2.4 GiB free), and Tribler is **not installed yet** (no binary/Docker/pip/systemd).

1. **Install probe (no app code)** — preferred route is **Helm on k3s** (standing preference: k8s instance over host Docker). Try in order:
   - **(a) Helm chart (preferred):** new chart `apps/tribler` in the infra-charts monorepo (`/mnt/HDD1/infra-charts`) + a helmfile release `tribler` (values `values/pi5.yaml`). First verify the image works headless on arm64: `docker buildx imagetools inspect tribler/tribler` must list `arm64` (fallback: trial `docker run` on pi5) and its REST API must answer. Chart spec:
     - `Deployment`, replicas=1, `nodeSelector: kubernetes.io/hostname: pi5` (the media lives on pi5's HDD; pi3 is not needed), `resources.limits.memory: 1536Mi` (+ a cpu cap), image `tribler/tribler:<pinned stable tag>` (never `:latest`/unstable — upstream ships prereleases with a severe memory-bloat bug), headless core mode (`--headless` per Tribler's CLI mode, or the image's core entrypoint), `TSTATEDIR` pointing at the persistent mount.
     - State on HDD, not SD: static PV (hostPath `/mnt/HDD1/tribler/state`) + PVC. The live cluster's only StorageClass is `local-path` right now (no nfs-client/longhorn), so the chart parametrizes persistence: static-PV-on-HDD preferred, `local-path` acceptable fallback for Tribler's own small state.
     - Media read-only mount: hostPath of the thuis media root (from `config.yaml`) mounted at the **same absolute path** inside the container, so the `file://` URIs `TriblerClient` sends resolve unchanged and Tribler seeds in place.
     - Networking: `Service` ClusterIP:8085 for in-cluster callers **plus** `hostPort: 8085` on the pod, so the host-side `thuis` app reaches Tribler at `localhost:8085` with **zero client code change** (`tribler_client.py` hardcodes `localhost:{api_port}`). **No Ingress/IngressRoute** — the Tribler REST API can add downloads and must never be internet-exposed.
     - P2P behind flannel NAT: outbound DHT/PEX works, inbound accepts do not. Acceptable for our use — anonymous seeding routes over Tribler's UDP tunnel network, which is designed for NAT. Optional later: fixed libtorrent listen port + NodePort TCP/UDP mapping (chart values, default off).
   - (b) official ARM64 `.deb` native on pi5, headless core (state dir under `/mnt/HDD1`, systemd `MemoryLimit=1536M`);
   - (c) plain host Docker with `--memory=1536m --restart unless-stopped` (only if `arm64` verified);
   - (d) fallback: Tribler on Aldo's Windows laptop via SSH tunnel `ssh -N -L 8085:localhost:8085 <laptop>` (zero code change thanks to the localhost hardcode, but the laptop cannot seed files on the Pi's HDD — last resort only).
   Pin a **stable** 8.x everywhere. Record chosen route + image/package version + applied Tribler settings (anon hops / safe seeding from existing config keys) in `.hermes/plans/site-probe.md`.
2. Adapter code: `src/thuis/publish/tribler.py` — plus a config knob `publish.tribler.scope: all|packs` (default `all`); Task 7's fan-out offers episode torrents to Tribler only when scope is `all` (escape hatch if RAM pressure bites).
`src/thuis/publish/tribler.py`: `TriblerPublisher(cfg)` wraps existing `TriblerClient.add_torrent()`; result url = `""` (Tribler has no URL; registry records ts only), `ok` = client return. Tests: mock `TriblerClient.add_torrent` → True/False mapping. Also update season flow: REMOVE the inline Tribler block in `torrent_uploader.py` (replaced by Task 6 fan-out) — but only after Task 6 lands; until then leave it. Commit: `"publish: tribler adapter wrapping TriblerClient"`.

## Task 5 — archive.org adapter (TDD, mocked; needs user keys)

1. Dependency: add `internetarchive` to project deps (`pyproject.toml`/`requirements.txt` — match existing file) — confirm current dep file first with `grep -rn internetarchive pyproject.toml requirements*.txt` (expected: absent → add `internetarchive>=4`).
2. `src/thuis/publish/archive_org.py`: `ArchiveOrgPublisher(access_key, secret_key)`. `publish()`:
   - identifier: `f"thuis-{slug}-{infohash[:12]}"` (slug from Task 3 helper, shared — import it, don't copy).
   - `from internetarchive import upload` … actually use session API: `ia.get_session(access_key, secret_key)` then `session.upload(identifier, files={torrent_path.name: str(torrent_path), "description.md": <temp file with description>}, metadata={"title": title, "mediatype": "texts", "collection": <cfg collection, default "opensource">})`. Write description to a `tempfile.NamedTemporaryFile` in `index_dir`… no — system temp via `tempfile` default is fine here (not on tmpfs-critical path; file is tiny), delete after.
   - success → `url=f"https://archive.org/details/{identifier}"`; any exception → `ok=False, error=str(exc)[:200]` (never raise, never log keys).
3. Tests `tests/test_publish_archive_org.py`: patch `thuis.publish.archive_org` session factory; assert identifier shape, metadata title, files dict keys, ok/url mapping, exception→`ok=False`. Keys are Aldo-provided in `config.local.yaml` — implementer never creates an archive.org account.

Commit: `"publish: archive.org adapter"`.

## Task 6 — Form-site adapters: ext.to, 1337x, Nyaa (ONLY for Task-0 `FORM_OK` sites)

Per cleared site, one module `src/thuis/publish/extto.py` / `x1337.py` / `nyaa.py`. For ext.to this **reworks the existing `src/thuis/plugins/ext_to_client.py`** into the adapter (move logic; afterwards only one implementation may remain — delete the plugin file or leave a thin re-export, implementer's choice). All adapters use **probe-verified** fields:
- `__init__(cookie, user_agent=<browser UA from probe>)`; session with `Cookie` header; no credential login (cookie is the auth).
- `publish()`: GET upload page (fresh CSRF token each time, name from probe) → POST multipart with real field names + real category ID for TV + title + description + file field name from probe.
- Success = probe-recorded marker (redirect to torrent URL or success text); duplicate-title response → `PublishResult(ok=True, duplicate=True, url="")` so registry stops retries (same rationale as before). HTTP 403/challenge page → `ok=False, error="blocked (403) — refresh cookie"`.
- Tests with mocked session using **sanitized fixture HTML from the probe** (no real cookies/usernames in fixtures): assert field names, category value, CSRF passthrough, duplicate mapping, blocked mapping.
- If probe says `CAPTCHA_BLOCKED` for a site: do **not** build its adapter; instead add a stub class whose `publish()` logs `"<site> not automatable (see site-probe.md); manual upload: <torrent path>"` and returns `ok=False` — visibility without fake automation.

Commit per site: `"publish: x1337 form adapter (probe-verified)"`.

## Task 7 — Fan-out wiring in torrent_uploader (TDD)

In `src/thuis/plugins/torrent_uploader.py`, add module-level:

```python
def _publish_all(torrent_path: Path, title: str, md_path: Path | None, plugin_config: dict) -> dict:
    """Fan out to enabled publishers. Returns {site: PublishResult}. Never raises."""
    from thuis.publish.meta import description_from_md, infohash_of
    from thuis.publish.registry import is_published, load_registry, mark_published

    pub_cfg = (plugin_config or {}).get("publish", {}) or {}
    results = {}
    if not pub_cfg.get("enabled"):
        return results
    description = description_from_md(md_path) if md_path and md_path.exists() else title
    show_dir = torrent_path.parent
    registry = load_registry(show_dir)
    ih = infohash_of(torrent_path)
    for publisher in build_publishers(pub_cfg):  # defined in thuis/publish/__init__.py; [] when nothing enabled
        if is_published(registry, ih, publisher.name):
            logger.info("publish: %s already on %s, skipping", torrent_path.name, publisher.name)
            continue
        try:
            res = publisher.publish(torrent_path, title, description)
        except Exception as exc:  # adapters must not raise, but belt-and-braces
            res = PublishResult(site=publisher.name, ok=False, error=str(exc)[:200])
        if res.ok or res.duplicate:
            mark_published(show_dir, registry, ih, publisher.name, res.url)
        logger.info("publish[%s] %s: %s %s", publisher.name, "OK" if res.ok else "FAIL", title, res.error or res.url)
        results[publisher.name] = res
    return results
```

`build_publishers(pub_cfg)` in `src/thuis/publish/__init__.py`: instantiate adapters whose `enabled` is true (own_index needs `index_dir`+`base_url`; archive_org needs keys; tribler falls back to legacy `torrent_uploader.tribler` keys for port/keys; form sites need `cookie`) — missing required config ⇒ skip adapter with a warning log, don't crash.

Wire call sites (both wrapped `try/except Exception → logger.warning`, publish never fails postprocess):
- Episode flow: after qBittorrent-add success (~line 466). Title: reuse season-block format: `f"{series} S{season:02d}E{episode:02d} 1080p WEB-DL AAC x264"`. md: glob `*.S{season:02d}E{episode:02d}.md` in show dir (ctx.metadata keys `series`/`season`/`episode`), first match or None.
- Season flow: replace BOTH inline ext.to block (~line 508) and inline Tribler block with one call: title `f"{series} Season {season:02d} Pack 1080p WEB-DL AAC x264"`, md glob `*.S{season:02d}.md`. (legacy inline ext.to path removed from flow; ext.to publishing then happens only via the Task 6 adapter when `publish.ext_to.enabled` is on.)

Tests `tests/test_torrent_uploader_publish_all.py` (mock adapters via patching `build_publishers`):
- `publish.enabled=false` → no publisher built, no registry file.
- enabled own_index + registry hit → adapter not called.
- adapter returns ok → registry gains `{ih: {own_index: {url…}}}`.
- adapter raises → `_publish_all` returns, plugin `run()` still returns True (episode-flow test mirroring `test_torrent_uploader_season.py` fixtures).
Full suite: `PYTHONPATH=src .venv/bin/python -m pytest tests/ -q` GREEN, count ≥ previous. Commit: `"torrent_uploader: fan-out publishing to enabled sites (episodes+seasons)"`.

## Task 8 — Backfill CLI: `thuis publish` (TDD)

In `src/thuis/main.py` mirror the `--watchlist` block: `--publish` mode with `--show-dir <path>` (required), `--sites own_index,archive_org,...` (default: all enabled in config), `--dry-run`, `--limit N` (default 5). Handler in `src/thuis/publish/backfill.py`:

```python
def publish_backfill(show_dir: Path, plugin_config: dict, *, sites: list[str] | None = None,
                     dry_run: bool = False, limit: int = 5) -> dict:
    """Publish every unpublished .torrent in show_dir to the requested sites.
    Returns {"published": n, "skipped": n, "failed": n} counting per (torrent, site) ops."""
    ...
```

Reuse from Task 7: `_publish_all` per torrent (honors registry per site), title/md derivation shared helpers (`_show_slug`, `_find_sibling_md(show_dir, torrent)`, `_title_for_torrent(torrent)`) — put these in `thuis/publish/meta.py` and have Task 7's wiring use them too (refactor, don't duplicate). `delay_seconds` sleep after each *real* publish in backfill only. Dry-run: log `would publish <file> -> <sites>` per torrent, write nothing.

Tests `tests/test_publish_backfill.py`: tmp show dir (2 tiny torrents + 1 md), mock publishers; dry-run → 0 calls + no registry; `limit=1` real → exactly 1 torrent fanned out; rerun → all skipped. Commit: `"thuis publish: multi-site backfill mode"`.

## Task 9 — Rollout (verify on live destinations, in this order)

Prereq: watchlist run finished (`pgrep` check); Aldo supplies archive.org keys + any account cookies (for cleared form sites) into `config.local.yaml`; Aldo decides `publish.enabled` and which sites on.

1. **Own index:** set `own_index.enabled/index_dir/base_url`; `… --publish --show-dir "<Media/tv/Fc De Kampioenen>" --sites own_index --limit 1`. Verify: `curl -s <base_url>/fc-de-kampioenen/ | grep -c 'magnet:?'` ≥ 1; open one magnet in a client → metadata + peers found. Then `--limit 0` (unlimited) full backfill.
2. **archive.org:** keys in config; publish 1 episode; verify `https://archive.org/details/thuis-fc-de-kampioenen-<ih12>` loads with title/files. Then season pack. Then full backfill (watch rate limits; registry makes resume safe).
3. **Tribler:** enable `publish.tribler` (legacy keys OK); one publish ⇒ Tribler search (in Tribler GUI/app) finds it. Full backfill is just submits (fast, no per-site delay needed beyond small pause).
4. **Form sites (only FORM_OK ones):** one episode each; verify listing live on site (search title); then full backfill with delays. On any captcha/403 wall mid-backfill: STOP that site, leave registry as-is, report — do not add captcha-solving.
5. **Leave enabled:** `publish.enabled: true` in `config.local.yaml` so future downloads auto-publish (Task 7). Confirm next morning: `grep "publish\[" logs/$(date +%F).log | head` shows OK lines for newly downloaded episodes.
6. Final: full pytest GREEN; `git status` clean; report per-site published counts + sample URLs (own-index URL, IA details URL, 1337x/Nyaa listing URLs if any).

## Risks, tradeoffs, open questions

- **Pi5 resources:** Tribler + qBittorrent + watchlist downloads share 7.9 GiB RAM (~2.4 GiB free at planning time) ⇒ headless Tribler with hard memory cap, stable pin only, watch `free -h` during first backfills; `publish.tribler.scope: packs` is the relief valve.
- **Form sites are fragile** (captcha walls, cookie expiry, markup drift). Mitigated by probe gating + per-site `enabled` + registry; worst case a site adapter is a logging stub. No captcha-solving services — hard rule.
- **archive.org takedown risk** for VRT content; IA also rate-limits new accounts. Alternative if Aldo prefers zero third-party hosting risk: drop archive.org, own-index + Tribler + form sites suffice.
- **Own-index hosting:** needs `index_dir` inside an already-public web root on Aldo's domain (duckdns/usful.be) — **open question: which host/path?** (e.g. existing Nextcloud? a static vhost?) Plan assumes a writable dir + public URL supplied in config; implementer must not invent a new public service.
- **Legal/exposure (Aldo's call):** public listings make the home IP a public seeder for VRT broadcasts. `enabled` defaults off everywhere; Task 9 is where Aldo flips switches.
- **Cookie hygiene:** form-site cookies in `config.local.yaml` only; tests use sanitized fixtures; pre-commit check `git diff --cached | grep -i cookie` empty before each commit.
- **Out of scope:** standalone ext.to repair outside the adapter framework, EZTV/TorrentGalaxy adapters, `.md` torrent-line bug fix, DHT-crawler index (Bitmagnet — noted alternative: our torrents are already DHT-discoverable, so a future Bitmagnet instance would index them with zero publish code), title-dedup beyond infohash+site registry.

## Definition of done

- [ ] Probe matrix written; adapters exist only for cleared destinations (incl. ext.to cookie adapter or documented stub).
- [ ] Tribler running headless on Pi5 (Helm/k3s preferred; .deb / Docker / laptop-tunnel fallbacks documented); dual seeding (qBittorrent + Tribler) verified on one episode.
- [ ] `publish.enabled=false` ⇒ zero network activity (grep + one dry run prove it).
- [ ] New downloads auto-publish to all enabled sites; `.published.json` prevents duplicates per site.
- [ ] Backfill complete per enabled site (or exact failed list reported); listings verified live (own-index URL curls 200, IA page loads, form listings found in site search).
- [ ] Full test suite green; per-task commits; no secrets in git.
