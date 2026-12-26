"""Torrent uploader plugin using python-libtorrent.

Creates valid .torrent files from local media files or directories.
Does NOT upload to any tracker — only generates the .torrent metadata.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

try:
    import libtorrent as lt
except ImportError:  # pragma: no cover
    lt = None  # type: ignore[assignment]


def _build_description(
    metadata: dict[str, Any],
    tmdb: dict[str, Any] | None,
    image_url: str | None = None,
) -> str:
    """Build a human-readable description from metadata + optional TMDB data.

    Format::

        Show Name (Year)
        S01E01 - Episode Title

        Overview text here...

        [![Poster](url)](url)

        Resolution: 1080p
        Codec: H.264 / AAC
    """
    lines: list[str] = []

    series = metadata.get("series") or ""
    year = ""
    overview = ""
    if tmdb:
        year = str(tmdb.get("year") or "")
        overview = tmdb.get("overview") or ""

    if year:
        lines.append(f"{series} ({year})")
    else:
        lines.append(series)

    season = metadata.get("season")
    episode = metadata.get("episode")
    title = metadata.get("title") or ""
    if season and episode:
        try:
            s = int(season)
            e = int(episode)
            ep_line = f"S{s:02d}E{e:02d}"
            if title:
                ep_line = f"{ep_line} - {title}"
            lines.append(ep_line)
        except (ValueError, TypeError):
            pass

    if overview:
        lines.append("")
        lines.append(overview)

    if image_url:
        lines.append("")
        lines.append(f"[![Poster](https://image.tmdb.org/t/p/w92{(tmdb or {}).get('poster_path') or ''})]({image_url})")

    resolution = metadata.get("height")
    vcodec = metadata.get("vcodec_label") or metadata.get("vcodec_raw") or ""
    acodec = metadata.get("acodec_label") or metadata.get("acodec_raw") or ""
    codec_parts = [p for p in (vcodec, acodec) if p]
    if resolution or codec_parts:
        if resolution:
            lines.append(f"Resolution: {resolution}p")
        if codec_parts:
            lines.append("Codec: " + " / ".join(codec_parts))

    return "\n".join(lines)


class TorrentUploader:
    """Creates .torrent files from local media using python-libtorrent."""

    def __init__(
        self,
        trackers: list[str] | None = None,
        piece_size: int = 262144,
        comment: str = "",
        source: str = "",
    ) -> None:
        if lt is None:
            raise RuntimeError(
                "python-libtorrent is not installed. "
                "Install it with: pip install libtorrent"
            )
        self._trackers: list[str] = list(trackers or [])
        self._piece_size: int = piece_size
        self._comment: str = comment
        self._source: str = source

    # ------------------------------------------------------------------
    # Configurable properties
    # ------------------------------------------------------------------

    @property
    def announce_urls(self) -> list[str]:
        """Tracker URLs configured for this uploader."""
        return list(self._trackers)

    @announce_urls.setter
    def announce_urls(self, urls: list[str]) -> None:
        self._trackers = list(urls)

    @property
    def comment(self) -> str:
        """Comment stored in the torrent info dictionary."""
        return self._comment

    @comment.setter
    def comment(self, value: str) -> None:
        self._comment = value

    @property
    def source(self) -> str:
        """Creator/source string stored in the torrent."""
        return self._source

    @source.setter
    def source(self, value: str) -> None:
        self._source = value

    @property
    def piece_size(self) -> int:
        """Piece size in bytes used when creating the torrent."""
        return self._piece_size

    @piece_size.setter
    def piece_size(self, value: int) -> None:
        if value <= 0:
            raise ValueError(f"piece_size must be positive, got {value}")
        self._piece_size = value

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def create_torrent(
        self,
        filepath: Path,
        trackers: list[str] | None = None,
        piece_size: int | None = None,
    ) -> Path:
        """Create a .torrent file and return its path.

        Parameters
        ----------
        filepath:
            Path to the source file or directory.
        trackers:
            Optional tracker URLs (overrides instance default).
        piece_size:
            Optional piece size in bytes (overrides instance default).

        Returns
        -------
        Path to the generated .torrent file. For a single file ``foo.mp4``
        the output is ``foo.torrent``; for a directory ``Show.S01`` the
        output is ``Show.S01.torrent``.

        Raises
        ------
        FileNotFoundError:
            If *filepath* does not exist.
        RuntimeError:
            If libtorrent fails to create the torrent.
        """
        path = Path(filepath)
        if not path.exists():
            raise FileNotFoundError(f"Source not found: {path}")

        # Reuse an existing .torrent for this exact file/dir instead of
        # re-hashing and overwriting it (episodes are immutable; overwriting
        # also fails on pre-existing files owned by other users).
        existing = path.parent / f"{path.name if path.is_dir() else path.stem}.torrent"
        try:
            if existing.exists() and existing.stat().st_size > 0:
                logger.info("Reusing existing .torrent: %s", existing)
                return existing
        except OSError:
            pass

        effective_trackers = trackers if trackers is not None else self._trackers
        effective_piece_size = piece_size if piece_size is not None else self._piece_size

        try:
            return self._create(
                path=path,
                trackers=effective_trackers,
                piece_size=effective_piece_size,
            )
        except FileNotFoundError:
            raise
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"Failed to create torrent: {exc}") from exc

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _create(
        self,
        *,
        path: Path,
        trackers: list[str],
        piece_size: int,
        internal_dir_name: str | None = None,
    ) -> Path:
        """Core torrent creation logic."""
        fs = lt.file_storage()

        if path.is_dir():
            lt.add_files(fs, str(path))
            # add_files includes the directory basename in every path
            # (e.g. "Show.S01/ep1.mp4"). set_piece_hashes must therefore
            # be called on the PARENT directory so it resolves to
            # <parent>/<dirname>/<file>.
            hash_root = str(path.parent)
            output_name = path.name
        else:
            lt.add_files(fs, str(path))
            # Single file: path in torrent is just the filename.
            hash_root = str(path.parent)
            output_name = path.stem

        if fs.num_files() == 0:
            raise RuntimeError(f"No files found in: {path}")

        tor = lt.create_torrent(fs, piece_size=piece_size)
        tor.set_comment(self._comment)
        tor.set_creator(self._source)

        for url in trackers:
            tor.add_tracker(url)

        logger.debug(
            "Hashing %d file(s) from %r with piece_size=%d",
            fs.num_files(),
            hash_root,
            piece_size,
        )
        lt.set_piece_hashes(tor, hash_root)

        torrent_data = lt.bencode(tor.generate())

        out_path = path.parent / f"{output_name}.torrent"
        out_path.write_bytes(torrent_data)
        logger.info(
            "Created .torrent: %s (%d bytes, %d file(s))",
            out_path,
            len(torrent_data),
            fs.num_files(),
        )
        return out_path

    def create_torrent_for_files(
        self,
        *,
        files: list[Path],
        output_dir: Path,
        torrent_name: str,
        piece_size: int = 262144,
        internal_dir_name: str | None = None,
    ) -> Path:
        """Create a .torrent file from a list of individual files.

        This is useful for season packs: collect multiple episode files and
        bundle them into a single .torrent with a custom output name and
        internal directory name.

        Args:
            files: List of file paths to bundle into the torrent.
            output_dir: Directory where the .torrent file will be written.
            torrent_name: Output filename without .torrent extension.
            piece_size: Piece size in bytes (default 262144).
            internal_dir_name: Folder name inside the torrent
                (defaults to the on-disk folder name if None).

        Returns:
            Path to the generated .torrent file.
        """
        out_path = output_dir / f"{torrent_name}.torrent"
        fs = lt.file_storage()

        # libtorrent's python binding only reliably accepts the 2-arg
        # add_files(fs, path) form (the 3-arg parent form raises
        # "'str' object is not callable"). We add files by real on-disk
        # folder/name so set_piece_hashes() resolves to actual source files,
        # then (optionally) rename the storage entries to the requested
        # internal_dir_name before generate().
        if not files:
            hash_root = "/"
            selected: list[Path] = []
            season_folder: Path | None = None
        else:
            season_folder = files[0].parent
            hash_root = str(season_folder.parent)
            selected = []
            for f in files:
                if f.suffix.lower() == ".torrent":
                    continue
                if f.parent != season_folder:
                    raise RuntimeError(
                        "All files must share the same parent directory for a season pack: "
                        f"{f} is in {f.parent}, expected {season_folder}"
                    )
                size = f.stat().st_size
                fs.add_file(f"{season_folder.name}/{f.name}", size)
                selected.append(f)

        if fs.num_files() == 0:
            raise RuntimeError(f"No files found for torrent: {files}")

        # v1_only: the default hybrid (v1+v2) create_torrent fails at
        # generate() for multi-file storages built via add_files() with
        # "the v1 and v2 file metadata does not match" (libtorrent 2.1).
        tor = lt.create_torrent(
            fs, piece_size=piece_size, flags=lt.create_torrent.v1_only
        )
        tor.set_comment(self._comment)
        tor.set_creator(self._source)
        for url in self._trackers:
            tor.add_tracker(url)

        logger.debug(
            "Hashing %d file(s) with piece_size=%d",
            fs.num_files(),
            piece_size,
        )
        lt.set_piece_hashes(tor, hash_root)

        # Honor requested internal dir name while keeping hash source paths valid.
        # Hashing resolved against the real on-disk folder name above; rename only
        # the torrent's internal paths before generating metadata.
        if season_folder is not None:
            internal_name = internal_dir_name or season_folder.name
            if internal_name != season_folder.name:
                rename_tor = getattr(tor, "rename_file", None)
                rename_fs = getattr(fs, "rename_file", None)
                for i, f in enumerate(selected):
                    new_path = f"{internal_name}/{f.name}"
                    if callable(rename_tor):
                        rename_tor(i, new_path)
                    elif callable(rename_fs):
                        rename_fs(i, new_path)
                    else:
                        logger.warning(
                            "Cannot rename torrent-internal path to %r (libtorrent rename_file unavailable); "
                            "keeping on-disk folder name %r",
                            internal_name,
                            season_folder.name,
                        )
                        break

        torrent_data = lt.bencode(tor.generate())
        out_path.write_bytes(torrent_data)
        logger.info(
            "Created .torrent: %s (%d bytes, %d file(s))",
            out_path,
            len(torrent_data),
            fs.num_files(),
        )
        return out_path


# ---------------------------------------------------------------------------
# postprocess — main entry point called by the plugin host
# ---------------------------------------------------------------------------

def postprocess(ctx: PostprocessContext) -> bool:  # type: ignore[name-defined]  # noqa: F821
    """Create a .torrent file for the downloaded media.

    Reads tracker and piece_size configuration from
    ``ctx._plugin_config`` (populated by the plugin host).
    Looks up TMDB metadata when available and embeds a
    formatted description in the torrent comment.

    Returns
    -------
    True on success, False on any failure (never raises).
    """
    filepath = Path(ctx.filepath)
    if not filepath.exists():
        logger.warning("Torrent upload skipped — file not found: %s", filepath)
        return False

    try:
        plugin_config = getattr(ctx, "_plugin_config", {}) or {}
        if not plugin_config.get("qbittorrent"):
            # Plugin host never populates _plugin_config; fall back to the
            # global config so qbittorrent credentials/trackers are found.
            try:
                from thuis.config import get_config

                plugin_config = (
                    (get_config().get("plugins", {}) or {}).get("torrent_uploader", {})
                    or plugin_config
                )
            except Exception:
                pass
        trackers = plugin_config.get("trackers")
        piece_size = plugin_config.get("piece_size") or 262144
        source = plugin_config.get("source", "thuis")
        tmdb_key = plugin_config.get("tmdb_key")
        # Category resolution: ctx.category (CLI/watchlist) > plugin config > empty
        category = ctx.category or plugin_config.get("category", "")
        # Tag resolution: ctx.default_tag (from config) > plugin config > empty
        default_tag = ctx.default_tag or plugin_config.get("default_tag", "")

        tmdb_data: dict[str, Any] | None = None
        if tmdb_key:
            from .metadata_enricher import TMDBClient
            client = TMDBClient(api_key=tmdb_key)
            series = ctx.metadata.get("series")
            season = ctx.metadata.get("season")
            episode = ctx.metadata.get("episode")
            if series:
                try:
                    s = int(season) if season else 1
                    e = int(episode) if episode else None
                except (ValueError, TypeError):
                    s, e = 1, None
                tmdb_data = client.lookup_show(series, season=s, episode=e)
                if tmdb_data:
                    logger.debug("TMDB enrichment for %s (S%ds%d)", series, s, e or 0)
                else:
                    logger.debug("No TMDB data for %s", series)

        image_url: str | None = None
        imgbb_key = plugin_config.get("imgbb_api_key")
        if imgbb_key and tmdb_data and tmdb_data.get("poster_path"):
            from .metadata_enricher import ImgBBUploader
            poster_bytes = client.fetch_poster_image(tmdb_data["poster_path"], width=500)
            if poster_bytes:
                image_url = ImgBBUploader(imgbb_key).upload(
                    poster_bytes,
                    name=f"{series}_s{season}e{episode}",
                )
                if image_url:
                    logger.info("Uploaded poster to %s", image_url)
                else:
                    logger.warning("Failed to upload poster to ImgBB")

        description = _build_description(ctx.metadata, tmdb_data, image_url)
        comment = plugin_config.get("comment", "")
        if comment:
            description = comment + "\n\n" + description

        uploader = TorrentUploader(
            trackers=trackers,
            piece_size=piece_size,
            comment=description,
            source=source,
        )

        if ctx.dry_run:
            logger.info("[dry-run] Would create .torrent for: %s", filepath)
            return True

        out_torrent = uploader.create_torrent(filepath)
        logger.info("Created .torrent: %s", out_torrent)

        # --- Upload the episode torrent to qBittorrent (with category + tags) ---
        qb_cfg = plugin_config.get("qbittorrent", {})
        if qb_cfg.get("enabled", True) and not ctx.dry_run:
            try:
                from .qbittorrent_client import QBittorrentClient
                qb_client = QBittorrentClient(
                    host=qb_cfg.get("host", "torrent.aldof.duckdns.org"),
                    username=qb_cfg.get("username", "aldo"),
                    password=qb_cfg.get("password", ""),
                    api_key=qb_cfg.get("api_key", ""),
                    socks5_proxy=qb_cfg.get("socks5_proxy"),
                )
                if qb_client.auth_log_in():
                    # Save path = parent of the show folder; the torrent's internal
                    # info["name"] already carries the show folder name.
                    save_path = str(Path(ctx.filepath).parent)
                    tags = default_tag if default_tag else ""
                    added = qb_client.add_torrent(
                        torrent_file=out_torrent,
                        save_path=save_path,
                        category=category,
                        tags=tags,
                    )
                    if added:
                        logger.info("Episode torrent added to qBittorrent: %s", out_torrent.name)
                    else:
                        logger.warning("Failed to add episode torrent to qBittorrent: %s", out_torrent.name)
                else:
                    logger.warning("qBittorrent auth failed for episode torrent")
            except Exception as exc:
                logger.warning("Episode torrent upload to qBittorrent failed: %s", exc)

        # --- Season completion check + upload ---
        season = ctx.metadata.get("season")
        series = ctx.metadata.get("series")
        if season and series and not ctx.dry_run:
            try:
                from thuis.plugins.season_detector import SeasonDetector
                detector = SeasonDetector(
                    download_dir=Path(ctx.filepath).parent,
                    show_name=series,
                    season=int(season),
                    tmdb_key=plugin_config.get("tmdb_key", ""),
                )
                is_complete, missing, expected = detector.check()
                if is_complete and expected > 0:
                    logger.info(
                        "Season %s complete (%d episodes) — creating season torrent",
                        season, expected,
                    )
                    # Collect all episode files
                    episode_files = detector.collect_files()
                    # Create season torrent from all files — include season number
                    # so the internal dir name and file name reflect the specific season
                    pack_name = f"{series.replace(' ', '_')}.Season.{int(season):02d}.Pack"
                    season_out = uploader.create_torrent_for_files(
                        files=episode_files,
                        output_dir=Path(ctx.filepath).parent,
                        torrent_name=pack_name,
                        piece_size=piece_size,
                        internal_dir_name=f"{series} S{int(season):02d}",
                    )
                    logger.info("Created season .torrent: %s", season_out)

                    # Upload to ext.to
                    ext_to_cfg = plugin_config.get("ext_to", {})
                    if ext_to_cfg.get("username") and ext_to_cfg.get("password"):
                        from thuis.plugins.ext_to_client import ExtToClient
                        ext_client = ExtToClient(
                            username=ext_to_cfg["username"],
                            password=ext_to_cfg["password"],
                        )
                        if ext_client.login():
                            season_title = f"{series}.S{int(season):02d}.1080p.WEB-DL.AAC.x264"
                            ext_client.upload_torrent(
                                torrent_path=season_out,
                                title=season_title,
                                category="TV",
                                description=description,
                            )
                        else:
                            logger.warning("ext.to login failed — season torrent not uploaded")

                    # Submit to Tribler for anonymous seeding
                    tribler_cfg = plugin_config.get("tribler", {})
                    if tribler_cfg.get("enabled", False):
                        from thuis.plugins.tribler_client import TriblerClient
                        tribler = TriblerClient(
                            api_port=tribler_cfg.get("api_port", 8085),
                            api_key=tribler_cfg.get("api_key", ""),
                            anon_hops=tribler_cfg.get("anon_hops", 3),
                            safe_seeding=tribler_cfg.get("safe_seeding", True),
                        )
                        tribler.add_torrent(season_out)
                else:
                    logger.info(
                        "Season %s not complete (%d missing) — skipping season upload",
                        season, len(missing),
                    )
            except Exception as exc:
                logger.warning("Season upload check failed: %s", exc)

        return True

    except Exception as exc:
        logger.error("Torrent uploader failed: %s", exc)
        return False
