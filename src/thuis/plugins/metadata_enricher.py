"""TMDB metadata enrichment plugin.

Provides :class:`TMDBClient` for querying The Movie Database (TMDB) API v3
and :class:`ImgBBUploader` for hosting poster images.
Used as a postprocess plugin to enrich downloaded files with metadata
(titles, overviews, poster paths, and season/episode information).

Also provides the on-disk enrichment used by the main pipeline after each
download: :func:`enrich_episode` writes a per-episode ``.md`` info file plus
a poster image next to the video, and :func:`enrich_season_pack` writes the
season-level ``.md`` when the season pack is created. TMDB/IMDB lookups are
best-effort: with no API key the link fields are simply omitted, matching
the legacy markdown files.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)


class TMDBClient:
    """Thin wrapper around the TMDB API v3."""

    BASE_URL = "https://api.themoviedb.org/3"
    IMAGE_BASE = "https://image.tmdb.org/t/p"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._session = requests.Session()
        self._session.params = {"api_key": api_key}
        self._session.headers.update({"Accept": "application/json"})

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_json(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Perform a GET request to *endpoint* and return the parsed JSON body.

        Returns ``None`` on any error (network failure, HTTP error, or
        malformed JSON).
        """
        try:
            resp = self._session.get(f"{self.BASE_URL}/{endpoint}", params=params)
            resp.raise_for_status()
            return resp.json()
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def lookup_show(
        self,
        series: str,
        season: int = 1,
        episode: int | None = None,
    ) -> dict[str, Any] | None:
        """Search for a TV series and return enriched metadata.

        Parameters
        ----------
        series:
            Show name to search for.
        season:
            Season number to look up (default ``1``).
        episode:
            Optional episode number. When provided, the result dict
            will also contain an ``episodes`` key with the matching
            episode detail(s).

        Returns
        -------
        dict or None
            Keys: ``title``, ``year``, ``overview``, ``poster_path``,
            ``seasons``. Also ``episodes`` when *episode* is given.
            Returns ``None`` on any error or when the show is not found.
        """
        try:
            search_data = self._get_json("search/tv", params={"query": series})
            if search_data is None:
                return None

            results = search_data.get("results", [])
            if not results:
                return None

            show_id = results[0].get("id")
            if show_id is None:
                return None

            tv_data = self._get_json(f"tv/{show_id}")
            if tv_data is None:
                return None

            year = self._parse_year(tv_data.get("first_air_date"))
            overview = tv_data.get("overview") or ""
            poster_path = tv_data.get("poster_path")
            seasons_list = tv_data.get("seasons") or []
            total_seasons = len(seasons_list)

            result: dict[str, Any] = {
                "id": show_id,
                "title": tv_data.get("name"),
                "year": year,
                "overview": overview,
                "poster_path": poster_path,
                "seasons": total_seasons,
            }

            if episode is not None:
                ep_data = self._get_json(
                    f"tv/{show_id}/season/{season}/episode/{episode}"
                )
                if ep_data is not None:
                    result["episodes"] = [ep_data]
                else:
                    # Fallback: fetch entire season and filter by episode number.
                    season_data = self._get_json(f"tv/{show_id}/season/{season}")
                    if season_data is not None:
                        filtered = [
                            e for e in season_data.get("episodes", [])
                            if e.get("episode_number") == episode
                        ]
                        if filtered:
                            result["episodes"] = filtered

            return result

        except Exception:
            return None

    def get_season_episode_count(
        self, series: str, season: int = 1
    ) -> int | None:
        """Return the number of episodes in a season for a TV series.

        Uses TMDB API: search/tv → tv/{id}/season/{season}.

        Parameters
        ----------
        series:
            Show name to search for.
        season:
            Season number (default 1).

        Returns
        -------
        int or None
            Episode count for the season, or None on any error.
        """
        try:
            search_data = self._get_json("search/tv", params={"query": series})
            if search_data is None:
                return None
            results = search_data.get("results", [])
            if not results:
                return None
            show_id = results[0].get("id")
            if show_id is None:
                return None
            season_data = self._get_json(f"tv/{show_id}/season/{season}")
            if season_data is None:
                return None
            # TMDB returns episodes list — count is len(episodes)
            episodes = season_data.get("episodes", [])
            return len(episodes) if episodes else None
        except Exception:
            return None

    def get_imdb_id(self, show_id: int, media_type: str = "tv") -> str | None:
        """Fetch the IMDB id for a show/movie via TMDB external ids.

        Parameters
        ----------
        show_id:
            TMDB numeric id (from :meth:`lookup_show` / :meth:`lookup_movie`).
        media_type:
            ``"tv"`` or ``"movie"`` (default ``"tv"``).

        Returns
        -------
        str or None
            The IMDB id (e.g. ``"tt1300959"``), or None on any error.
        """
        try:
            data = self._get_json(f"{media_type}/{show_id}/external")
            if data is None:
                return None
            return data.get("imdb_id") or None
        except Exception:
            return None

    def lookup_movie(
        self,
        title: str,
        year: int | None = None,
    ) -> dict[str, Any] | None:
        """Search for a movie and return enriched metadata.

        Parameters
        ----------
        title:
            Movie title to search for.
        year:
            Optional release year for filtering.

        Returns
        -------
        dict or None
            Keys: ``title``, ``year``, ``overview``, ``poster_path``,
            ``seasons`` (always ``0`` for movies).
            Returns ``None`` on any error or when the movie is not found.
        """
        try:
            params: dict[str, Any] = {"query": title}
            if year is not None:
                params["year"] = year

            search_data = self._get_json("search/movie", params=params)
            if search_data is None:
                return None

            results = search_data.get("results", [])
            if not results:
                return None

            movie_id = results[0].get("id")
            if movie_id is None:
                return None

            movie_data = self._get_json(f"movie/{movie_id}")
            if movie_data is None:
                return None

            return {
                "title": movie_data.get("title"),
                "year": self._parse_year(movie_data.get("release_date")),
                "overview": movie_data.get("overview") or "",
                "poster_path": movie_data.get("poster_path"),
                "seasons": 0,
            }

        except Exception:
            return None

    def fetch_poster_image(
        self,
        poster_path: str,
        width: int = 500,
    ) -> bytes | None:
        """Fetch a poster image from the TMDB CDN.

        Parameters
        ----------
        poster_path:
            The ``poster_path`` value returned by a lookup call
            (e.g. ``"/abc123.jpg"``).
        width:
            Target width in pixels (default ``500``).

        Returns
        -------
        bytes or None
            Raw image bytes, or ``None`` on any error.
        """
        if not poster_path:
            return None

        url = f"{self.IMAGE_BASE}/w{width}{poster_path}"
        try:
            resp = self._session.get(url)
            resp.raise_for_status()
            return resp.content
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Static helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_year(date_str: str | None) -> int | None:
        """Extract a 4-digit year from an ISO date string."""
        if not date_str or not isinstance(date_str, str):
            return None
        try:
            return int(date_str[:4])
        except (ValueError, IndexError):
            return None


class ImgBBUploader:
    """Uploads images to ImgBB and returns public URLs."""

    UPLOAD_URL = "https://api.imgbb.com/1/upload"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def upload(self, image_bytes: bytes, name: str = "") -> str | None:
        """Upload *image_bytes* to ImgBB and return the direct image URL.

        Returns ``None`` on any error (network failure, HTTP error, or
        missing URL in response).
        """
        if not image_bytes:
            return None
        try:
            resp = requests.post(
                self.UPLOAD_URL,
                data={"key": self._api_key, "name": name},
                files={"image": ("upload.jpg", image_bytes, "image/jpeg")},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            if not data.get("success"):
                logger.warning("ImgBB upload failed: %s", data.get("error", {}).get("message", "unknown"))
                return None
            return data["data"]["display_url"] or data["data"]["url"]
        except Exception:
            return None


# ---------------------------------------------------------------------------
# On-disk enrichment (legacy .md / poster restoration)
# ---------------------------------------------------------------------------

# Matches file names like "Fc.De.Kampioenen.S01E01.1080p.WEB-DL.AAC.x264.mp4"
_EPISODE_RE = re.compile(
    r"^(?P<base>.+?)\.S(?P<season>\d{1,2})E(?P<episode>\d{1,3})",
    re.IGNORECASE,
)
_RESOLUTION_RE = re.compile(r"\b\d{3,4}p\b")


def _parse_episode_filename(stem: str) -> dict[str, Any] | None:
    """Extract show/season/episode from a standard video file stem.

    Returns ``None`` when the stem does not follow the
    ``<show>.S<nn>E<nn>...`` convention.
    """
    m = _EPISODE_RE.match(stem)
    if not m:
        return None
    base = m.group("base")
    season = int(m.group("season"))
    episode = int(m.group("episode"))
    show_display = base.replace(".", " ").strip()
    show_underscore = re.sub(r"\s+", "_", show_display)
    return {
        "show": show_display,
        "show_underscore": show_underscore,
        "season": season,
        "episode": episode,
        "token": f"S{season:02d}E{episode:02d}",
        "rest": stem[m.end():].lstrip("."),
    }


def _probe_media_info(path: Path) -> dict[str, Any]:
    """Best-effort ffprobe of codec/resolution facts for a video file.

    Returns a dict with any of ``resolution``, ``video``, ``audio``;
    an empty dict when ffprobe is unavailable or the file has no streams.
    """
    if not shutil.which("ffprobe"):
        return {}
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_streams", str(path)],
            capture_output=True, text=True, timeout=30,
        )
        data = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except Exception:
        return {}
    info: dict[str, Any] = {}
    for stream in data.get("streams", []):
        ctype = stream.get("codec_type")
        if ctype == "video" and "video" not in info:
            width = int(stream.get("width") or 0)
            height = int(stream.get("height") or 0)
            if width and height:
                info["resolution"] = (
                    f"{width}x{height}" if width <= 1920
                    else f"{width}x{height} (4K)"
                )
            parts: list[str] = []
            if stream.get("codec_name"):
                parts.append(stream["codec_name"])
            if stream.get("profile"):
                parts.append(f"{stream['profile']} profile")
            bit_rate = stream.get("bit_rate") or stream.get("bitrate")
            if bit_rate:
                try:
                    parts.append(f"~{max(1, int(bit_rate) // 1_000_000)} Mbps bitrate")
                except ValueError:
                    pass
            if parts:
                info["video"] = ", ".join(parts)
        elif ctype == "audio" and "audio" not in info:
            parts = []
            codec = stream.get("codec_name")
            if codec:
                parts.append(codec.upper() if codec == "aac" else codec)
            channels = stream.get("channels")
            if channels:
                parts.append(f"{channels} channels")
            if parts:
                info["audio"] = ", ".join(parts)
    return info


def _resolution_from_filename(rest: str, probed: dict[str, Any]) -> str | None:
    """Prefer the probed resolution, fall back to the '<n>p' filename tag."""
    if probed.get("resolution"):
        return probed["resolution"]
    m = _RESOLUTION_RE.search(rest)
    return m.group(0).upper() if m else None


def _sibling_torrent(filepath: Path) -> str | None:
    """Find a .torrent file next to the video (same stem preferred)."""
    t = filepath.parent / f"{filepath.stem}.torrent"
    if t.exists():
        return t.name
    for cand in filepath.parent.glob("*.torrent"):
        return cand.name
    return None


def _write_poster(client: TMDBClient, info: dict[str, Any], dest: Path) -> Path | None:
    """Fetch the TMDB poster (if any) and save it to *dest*."""
    poster_path = info.get("poster_path")
    if not poster_path:
        return None
    try:
        data = client.fetch_poster_image(poster_path)
    except Exception:
        data = None
    if not data:
        return None
    dest.write_bytes(data)
    logger.info("Wrote poster image: %s", dest)
    return dest


def enrich_episode(
    filepath: Path,
    tmdb_key: str = "",
    category: str = "TV",
    dry_run: bool = False,
) -> Path | None:
    """Write the legacy per-episode ``.md`` info file + poster next to the video.

    Parses the ``S##E##`` file name, probes codec/resolution facts with
    ffprobe (best-effort), and — when *tmdb_key* is set — adds TMDB/IMDB
    links, the episode title and a short overview, and saves the poster.
    All lookups are best-effort: an empty key or a failed lookup just omits
    the corresponding fields, exactly like the legacy files.

    Returns the written ``.md`` path, or ``None`` (dry run, unparseable
    name, or no file).
    """
    if dry_run or not filepath.exists():
        return None
    parsed = _parse_episode_filename(filepath.stem)
    if parsed is None:
        logger.debug("enrich_episode: unparseable file name %s", filepath.name)
        return None

    show, season, ep_token = parsed["show"], parsed["season"], parsed["token"]
    episode_num = parsed["episode"]
    out_dir = filepath.parent
    probed = _probe_media_info(filepath)

    lines: list[str] = [f"# {show} {ep_token}", ""]
    lines.append(f"**Episode**: {ep_token}")
    lines.append(f"**Season**: {season}")
    resolution = _resolution_from_filename(parsed["rest"], probed)
    if resolution:
        lines.append(f"**Resolution**: {resolution}")
    if probed.get("video"):
        lines.append(f"**Video**: {probed['video']}")
    if probed.get("audio"):
        lines.append(f"**Audio**: {probed['audio']}")
    lines.append("**Genre**: TV" if category == "TV" else f"**Genre**: {category}")
    lines.append(f"**Category**: {category}")
    lines.append("")
    lines.append("**Metadata**")

    info: dict[str, Any] = {}
    imdb_id: str | None = None
    client: TMDBClient | None = None
    if tmdb_key:
        try:
            client = TMDBClient(api_key=tmdb_key)
            info = client.lookup_show(show, season, episode_num) or {}
        except Exception:
            info = {}
        show_id = info.get("id")
        if client and show_id:
            try:
                imdb_id = client.get_imdb_id(show_id, "tv")
            except Exception:
                imdb_id = None
            lines.append(
                f"- **TMDB**: "
                f"https://www.themoviedb.org/tv/{show_id}/season/{season:02d}/episode/{episode_num}"
            )
        if imdb_id:
            lines.append(f"- **IMDB**: https://www.imdb.com/title/{imdb_id}/")

    torrent = _sibling_torrent(filepath)
    if torrent:
        lines.append(f"- **Torrent**: {torrent}")

    poster = (
        _write_poster(client, info, out_dir / f"{parsed['show_underscore']}.{ep_token}.png")
        if client and info
        else None
    )
    if poster:
        lines.append(f"- **Poster**: {poster}")

    eps = info.get("episodes") or []
    ep_name = eps[0].get("name") if eps else None
    if ep_name:
        lines.append("")
        lines.append(f"**Episode Title**: {ep_name}")
    overview = (info.get("overview") or "").strip()
    if overview:
        lines.append("")
        lines.append(f"**Overview**: {overview[:400]}")

    md_path = out_dir / f"{parsed['show_underscore']}.{ep_token}.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    logger.info("Wrote metadata file: %s", md_path)
    return md_path


def enrich_season_pack(
    output_dir: Path,
    show: str,
    season: int,
    expected: int,
    missing: list,
    torrent_name: str,
    tmdb_key: str = "",
    category: str = "TV",
    dry_run: bool = False,
) -> Path | None:
    """Write the legacy season-level ``.md`` when the pack is created.

    Lists the episodes found on disk (falling back to the expected range),
    probes codec/resolution facts from the first episode file, adds
    TMDB/IMDB links + poster when *tmdb_key* is set, and records the pack
    torrent name plus any missing episodes.
    """
    if dry_run or not output_dir.is_dir():
        return None
    show_underscore = re.sub(r"\s+", "_", show)
    season_token = f"S{season:02d}"
    prefix = f"{show_underscore}.{season_token}"

    ep_files = sorted(
        p for p in output_dir.glob(f"{prefix}E*.mp4")
        if not p.name.endswith((".part", ".part-Frag", ".corrupt.mp4"))
        and ".ytdl" not in p.name
    )
    ep_numbers = [
        n["episode"]
        for p in ep_files
        if (n := _parse_episode_filename(p.stem)) is not None and n["season"] == season
    ]
    if ep_numbers:
        lo, hi = min(ep_numbers), max(ep_numbers)
        found = len(ep_numbers)
        range_line = f"{season_token}E{lo:02d} – {season_token}E{hi:02d} ({found} episodes)"
    else:
        range_line = f"{season_token}E01 – {season_token}E{expected} ({expected} episodes)"

    probed: dict[str, Any] = {}
    resolution: str | None = None
    if ep_files:
        probed = _probe_media_info(ep_files[0])
        resolution = _resolution_from_filename(ep_files[0].stem, probed)

    lines: list[str] = [f"# {show} {season_token} (Season {season})", ""]
    lines.append(f"**Title**: {show}")
    lines.append(f"**Season**: {season}")
    lines.append(f"**Episodes**: {range_line}")
    if resolution:
        lines.append(f"**Resolution**: {resolution}")
    if probed.get("video"):
        lines.append(f"**Video**: {probed['video']}")
    if probed.get("audio"):
        lines.append(f"**Audio**: {probed['audio']}")
    lines.append("**Genre**: TV" if category == "TV" else f"**Genre**: {category}")
    lines.append(f"**Category**: {category}")
    lines.append("")
    lines.append("**Metadata**")

    tmdb_id: int | None = None
    imdb_id: str | None = None
    info: dict[str, Any] = {}
    if tmdb_key:
        try:
            client = TMDBClient(api_key=tmdb_key)
            info = client.lookup_show(show, season, 1) or {}
            tmdb_id = info.get("id")
            if tmdb_id:
                imdb_id = client.get_imdb_id(tmdb_id, "tv")
        except Exception:
            info, tmdb_id = {}, None
    if tmdb_id:
        lines.append(f"- **TMDB**: https://www.themoviedb.org/tv/{tmdb_id}/season/{season:02d}")
    if imdb_id:
        lines.append(f"- **IMDB**: https://www.imdb.com/title/{imdb_id}/")
    if torrent_name:
        lines.append(f"- **Torrent**: {torrent_name}")

    poster: Path | None = None
    if tmdb_key:
        try:
            client = TMDBClient(api_key=tmdb_key)
            poster = _write_poster(client, info, output_dir / f"{prefix}.png")
        except Exception:
            poster = None
    if poster:
        lines.append(f"- **Poster**: {poster}")

    lines.append("")
    lines.append("**Episodes**")
    lines.append(f"- {season_token}E01 – {season_token}E{expected} (all {expected} episodes included)")
    for m in missing:
        lines.append(f"- Missing: {m}")

    md_path = output_dir / f"{prefix}.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    logger.info("Wrote season metadata file: %s", md_path)
    return md_path
