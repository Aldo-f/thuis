"""
FFmpeg transcoding utilities for thuis.

Provides post-download transcoding to target resolution.
"""

from __future__ import annotations

import json
import subprocess
import logging
import re
from pathlib import Path
from typing import Optional, Tuple, List, Dict
from concurrent.futures import ThreadPoolExecutor, as_completed

logger = logging.getLogger(__name__)


def check_ffmpeg() -> bool:
    """Check if FFmpeg is available."""
    try:
        result = subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True,
            timeout=5,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return False


def get_video_resolution(path: Path) -> Optional[int]:
    """Get video height from file using ffprobe.

    Returns height in pixels (e.g., 1080, 720) or None on failure.
    """
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v", "quiet",
                "-print_format", "json",
                "-show_streams",
                "-select_streams", "v:0",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None

    if result.returncode != 0:
        return None

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None

    streams = data.get("streams", [])
    if not streams:
        return None

    return streams[0].get("height")


def probe_resolutions_parallel(paths: List[Path], max_workers: int = 16) -> Dict[Path, Optional[int]]:
    """Probe resolutions for multiple files in parallel.

    Much faster on network mounts than sequential calls.
    Uses filename parsing when available, falls back to ffprobe.
    """
    results: Dict[Path, Optional[int]] = {}
    # Fast path: parse resolution from filename like S01E01.1080p.WEB-DL...
    import re
    name_pattern = re.compile(r'S\d{2}E\d{2}\.(\d+)p\.', re.IGNORECASE)

    to_probe = []
    for p in paths:
        match = name_pattern.search(p.name)
        if match:
            results[p] = int(match.group(1))
        else:
            to_probe.append(p)

    if not to_probe:
        return results

    # Only probe files without resolution in filename
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_path = {executor.submit(get_video_resolution, p): p for p in to_probe}
        for future in as_completed(future_to_path):
            path = future_to_path[future]
            try:
                results[path] = future.result(timeout=30)
            except Exception:
                results[path] = None
    return results


def parse_target_height(target: str) -> int:
    """Parse target height from string like '720p' or '720'."""
    match = re.search(r"(\d+)", str(target))
    if match:
        return int(match.group(1))
    return 720


def should_transcode(
    path: Path,
    target_height: int,
    allow_upscale: bool = False,
) -> bool:
    """Check if file should be transcoded to target height.
    
    Returns True if:
    - Video resolution is higher than target (downscale)
    - Video resolution is lower than target AND allow_upscale is True (upscale)
    """
    height = get_video_resolution(path)
    if height is None:
        return False
    
    if height > target_height:
        return True  # Downscale
    
    if height < target_height and allow_upscale:
        return True  # Upscale
    
    return False  # Already at target or no upscale allowed


def transcode_to_target(
    input_path: Path,
    output_path: Path,
    target_height: int,
    preset: str = "fast",
    crf: int = 23,
    keep_original: bool = False,
) -> Tuple[bool, Optional[str]]:
    """Transcode video to target height using FFmpeg."""
    if not check_ffmpeg():
        return False, "FFmpeg not found"

    if not input_path.exists():
        return False, f"Input file not found: {input_path}"

    # Ensure output has .mp4 extension
    if output_path.suffix.lower() != ".mp4":
        output_path = output_path.with_suffix(".mp4")

    # Build FFmpeg command
    cmd = [
        "ffmpeg",
        "-y",  # Overwrite output
        "-i", str(input_path),
        "-vf", f"scale=1280:{target_height}",
        "-c:v", "libx264",
        "-preset", preset,
        "-crf", str(crf),
        "-c:a", "copy",  # Copy audio stream without re-encoding
        "-movflags", "+faststart",  # Optimize for streaming
        str(output_path),
    ]

    logger.info(f"Transcoding {input_path.name} to {target_height}p...")
    logger.debug(f"FFmpeg command: {' '.join(cmd)}")

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=3600,  # 1 hour max
        )
    except subprocess.TimeoutExpired:
        return False, "Transcoding timed out"
    except OSError as e:
        return False, f"FFmpeg execution failed: {e}"

    if result.returncode != 0:
        error_msg = result.stderr[-500:] if result.stderr else "Unknown error"
        return False, f"FFmpeg failed: {error_msg}"

    if not output_path.exists():
        return False, "Output file was not created"

    # Verify output
    out_height = get_video_resolution(output_path)
    if out_height is None or out_height != target_height:
        logger.warning(f"Output resolution unexpected: {out_height}")

    # Handle original file
    if not keep_original:
        try:
            input_path.unlink()
            logger.info(f"Removed original: {input_path.name}")
        except OSError as e:
            logger.warning(f"Could not remove original: {e}")

    logger.info(f"Transcoding complete: {output_path.name}")
    return True, None


def find_best_source_for_transcoding(
    files: List[Path],
    target_height: int,
    resolutions: Optional[Dict[Path, Optional[int]]] = None,
) -> Optional[Path]:
    """Find the best source file for transcoding to target height.

    Prefers:
    1. File with resolution closest to but higher than target (downscale)
    2. If none higher, file with highest resolution (for upscale)

    Args:
        files: List of candidate files
        target_height: Target resolution height
        resolutions: Pre-computed resolution map (optional, speeds up batch processing)
    """
    if not files:
        return None

    files_with_res = []
    for f in files:
        res = resolutions.get(f) if resolutions else get_video_resolution(f)
        if res is not None:
            files_with_res.append((f, res))

    if not files_with_res:
        return None

    # Sort by distance to target (prefer higher resolutions for downscale)
    files_with_res.sort(key=lambda x: (x[1] < target_height, abs(x[1] - target_height)))

    # Prefer files that are higher than target (for downscale)
    higher = [(f, r) for f, r in files_with_res if r > target_height]
    if higher:
        # Return the one closest to target but still higher
        higher.sort(key=lambda x: x[1])
        return higher[0][0]
    
    # No higher resolution, return highest available (for upscale)
    files_with_res.sort(key=lambda x: x[1], reverse=True)
    return files_with_res[0][0]


def transcode_file_if_needed(
    path: Path,
    keep_original: bool = False,
    target_height: int = 720,
    allow_upscale: bool = False,
) -> Tuple[bool, Optional[Path], Optional[str]]:
    """Check and transcode a file to target height if needed."""
    if not path.exists():
        return False, None, f"File not found: {path}"

    current_height = get_video_resolution(path)
    if current_height is None:
        return False, None, "Could not determine resolution"

    # Check if transcoding is needed
    if current_height == target_height:
        logger.info(f"File already at target resolution ({target_height}p): {path.name}")
        return False, path, None
    
    if current_height > target_height:
        logger.info(f"Downscaling {current_height}p to {target_height}p: {path.name}")
    elif current_height < target_height and allow_upscale:
        logger.info(f"Upscaling {current_height}p to {target_height}p: {path.name}")
    else:
        logger.info(f"File at {current_height}p, target {target_height}p, upscale not allowed: {path.name}")
        return False, path, None

    # Generate output path
    if keep_original:
        output_path = path.with_stem(f"{path.stem}_{target_height}p")
    else:
        output_path = path

    success, error = transcode_to_target(
        input_path=path,
        output_path=output_path,
        target_height=target_height,
        keep_original=keep_original,
    )

    if success:
        return True, output_path, None
    else:
        return False, None, error


def find_related_files(directory: Path, base_name: str) -> List[Path]:
    """Find all files with the same base name (different resolutions)."""
    files = []
    for ext in ['.mp4', '.mkv', '.avi', '.mov']:
        files.extend(directory.glob(f"{base_name}*{ext}"))
    return files


def find_episode_groups(files: List[Path]) -> Dict[str, List[Path]]:
    """Group files by episode identifier (SxxExx or date)."""
    import re
    groups: Dict[str, List[Path]] = {}
    
    for f in files:
        # Try SxxExx pattern first
        match = re.search(r'(S\d{2}E\d{2})', f.name, re.IGNORECASE)
        if match:
            key = match.group(1).upper()
            groups.setdefault(key, []).append(f)
            continue
        
        # Try date pattern (e.g., d20260706)
        match = re.search(r'(d\d{8})', f.name)
        if match:
            key = match.group(1)
            groups.setdefault(key, []).append(f)
            continue
        
        # Fallback: use full stem
        key = f.stem
        groups.setdefault(key, []).append(f)
    
    return groups


def scan_directory_for_videos(
    directory: Path,
    filters: List[str],
    recursive: bool = False,
) -> List[Path]:
    """Scan directory for video files, applying filters."""
    video_extensions = {'.mp4', '.mkv', '.avi', '.mov', '.m4v', '.ts', '.webm'}
    files = []
    
    if recursive:
        all_files = directory.rglob("*")
    else:
        all_files = directory.glob("*")
    
    filters_lower = [f.lower() for f in filters] if filters else []
    
    for f in all_files:
        if not f.is_file():
            continue
        if f.suffix.lower() not in {'.mp4', '.mkv', '.avi', '.mov', '.m4v', '.ts', '.webm'}:
            continue
        
        # Apply filters (case-insensitive substring match)
        if filters_lower:
            fname_lower = f.name.lower()
            if not any(filt in fname_lower for filt in filters_lower):
                continue
        
        files.append(f)
    
    return files


def transcode_worker(
    source_path: Path,
    target_path: Path,
    target_height: int,
    preset: str,
    crf: int,
    keep_original: bool,
) -> Tuple[Path, bool, Optional[str]]:
    """Worker function for parallel transcoding."""
    success, error = transcode_to_target(
        input_path=source_path,
        output_path=target_path,
        target_height=target_height,
        preset=preset,
        crf=crf,
        keep_original=keep_original,
    )
    return (source_path, success, error)


def batch_transcode_directory(
    directory: Path,
    target_height: int,
    filters: Optional[List[str]] = None,
    recursive: bool = False,
    parallel: int = 2,
    allow_upscale: bool = False,
    keep_original: bool = True,
    preset: str = "fast",
    crf: int = 23,
    dry_run: bool = False,
    max_jobs: Optional[int] = None,
) -> Dict[str, int]:
    """Batch transcode video files in a directory.
    
    Args:
        directory: Directory to scan for video files
        target_height: Target resolution height (e.g., 720)
        filters: List of filter strings (case-insensitive substring match)
        recursive: Scan subdirectories recursively
        parallel: Number of concurrent transcoding jobs
        allow_upscale: Allow upscaling lower resolutions
        keep_original: Keep original file alongside transcoded version
        preset: FFmpeg preset
        crf: FFmpeg CRF quality
        dry_run: Preview without actual transcoding
        
    Returns:
        Dictionary with stats: {total, transcoded, skipped, failed}
    """
    if not directory.exists() or not directory.is_dir():
        logger.error(f"Directory not found: {directory}")
        return {"total": 0, "transcoded": 0, "skipped": 0, "failed": 0}
    
    # Scan for video files
    filters = filters or []
    logger.info(f"Scanning {directory} (recursive={recursive})...")
    video_files = scan_directory_for_videos(directory, filters, recursive)
    logger.info(f"Found {len(video_files)} video file(s)")
    
    if not video_files:
        return {"total": 0, "transcoded": 0, "skipped": 0, "failed": 0}
    
    # Group by episode
    episode_groups = find_episode_groups(video_files)
    logger.info(f"Grouped into {len(episode_groups)} episode(s)")

    # Pre-compute resolutions for all files (parallel for speed)
    logger.info("Probing resolutions...")
    all_resolutions = probe_resolutions_parallel(video_files)

    # Plan transcoding jobs
    jobs = []
    for episode_key, group_files in episode_groups.items():
        # Check if target resolution already exists
        target_exists = False
        for f in group_files:
            current_height = all_resolutions.get(f)
            if current_height == target_height:
                logger.debug(f"Target {target_height}p already exists for {episode_key}: {f.name}")
                target_exists = True
                break

        if target_exists:
            continue

        # Find best source for transcoding
        best_source = find_best_source_for_transcoding(group_files, target_height, all_resolutions)
        if not best_source:
            logger.warning(f"No valid source for {episode_key}")
            continue

        # Determine output path
        source = best_source
        if keep_original:
            output_path = source.with_stem(f"{source.stem}_{target_height}p")
        else:
            output_path = source

        # Check if upscale is needed and allowed
        current_height = all_resolutions.get(source)
        if current_height is not None:
            if current_height < target_height and not allow_upscale:
                logger.info(f"Skipping {source.name}: {current_height}p -> {target_height}p requires upscale (not allowed)")
                continue
            if current_height == target_height:
                continue

        if max_jobs is not None and len(jobs) >= max_jobs:
            break

        jobs.append((source, target_height, keep_original))

    logger.info(f"Planned {len(jobs)} transcoding job(s)")
    
    if dry_run:
        for source, _, _ in jobs:
            logger.info(f"[DRY-RUN] Would transcode: {source.name}")
        return {"total": len(jobs), "transcoded": 0, "skipped": 0, "failed": 0}
    
    # Execute transcoding in parallel
    stats = {"total": len(jobs), "transcoded": 0, "skipped": 0, "failed": 0}
    
    with ThreadPoolExecutor(max_workers=parallel) as executor:
        future_to_source = {
            executor.submit(
                transcode_worker,
                source,
                source.with_stem(f"{source.stem}_{target_height}p"),
                target_height,
                "fast",
                23,
                True,  # keep_original for batch
            ): source
            for source, _, _ in jobs
        }
        
        for future in as_completed(future_to_source):
            source = future_to_source[future]
            try:
                source_path, success, error = future.result()
                if success:
                    stats["transcoded"] += 1
                    logger.info(f"Transcoded: {source_path.name}")
                else:
                    stats["failed"] += 1
                    logger.error(f"Failed {source_path.name}: {error}")
            except Exception as e:
                stats["failed"] += 1
                logger.error(f"Exception for {source}: {e}")
    
    stats["skipped"] = stats["total"] - stats["transcoded"] - stats["failed"]
    return stats

SUBTITLE_EXTS = (".vtt", ".srt")

# VRT MAX delivers TTML subtitles in an MP4 container (codec=ttml, tag=stpp).
# These appear as *.nl.mp4 and need extraction + conversion to VTT before muxing.
TTML_MP4_EXTS = (".mp4",)


def _extract_ttml_to_vtt(sub_mp4: Path, dry_run: bool = False) -> Path | None:
    """Extract TTML stream from an MP4 container and convert to WebVTT.

    Returns the path to the generated .vtt file, or None on failure.
    The .vtt file is created alongside the input (same stem, .vtt suffix).
    """
    if dry_run:
        return sub_mp4.with_suffix(".vtt")
    raw_ttml = sub_mp4.with_suffix(".raw.ttml")
    try:
        # Extract raw TTML stream as data (no decoding)
        r = subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-i", str(sub_mp4),
                "-map", "0:s:0", "-c", "copy",
                "-f", "data", str(raw_ttml),
            ],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode != 0 or not raw_ttml.exists():
            return None

        # Convert concatenated TTML fragments to a single valid TTML document,
        # then to WebVTT using ttconv.
        vtt_path = sub_mp4.with_suffix(".vtt")
        if not _ttml_raw_to_vtt(raw_ttml, vtt_path):
            return None
        return vtt_path
    finally:
        # Cleanup raw intermediate
        if raw_ttml.exists():
            raw_ttml.unlink(missing_ok=True)


def _ttml_raw_to_vtt(raw_ttml: Path, vtt_out: Path) -> bool:
    """Parse raw concatenated TTML fragments and write WebVTT via ttconv."""
    try:
        import xml.etree.ElementTree as ET
        from ttconv.imsc.reader import to_model
        from ttconv.vtt.writer import from_model

        raw = raw_ttml.read_bytes()
        # Split into individual <?xml ...> documents
        docs = [b"<?xml" + d for d in raw.split(b"<?xml") if d]
        if not docs:
            return False

        # Find template doc containing <head> (styling/regions)
        template = next((d for d in docs if b"<head" in d), docs[0])
        head_start = template.find(b"<head")
        head_end = template.find(b"</head>")
        if head_end == -1:
            head_end = template.find(b"</head />")
        head = template[head_start:head_end + 7] if head_end != -1 else b""

        # Extract <tt> open tag with namespaces
        tt_start = template.find(b"<tt ")
        tt_end = template.find(b">", tt_start) + 1
        tt_open = template[tt_start:tt_end] if tt_end > tt_start else b'<tt xmlns="http://www.w3.org/ns/ttml">'

        # Collect all <p> elements from all docs
        paras = []
        import re
        for d in docs:
            if b"<body>" in d:
                body = d[d.find(b"<body>") + 6 : d.find(b"</body>")]
                for m in re.finditer(rb"<p [^>]*>.*?</p>", body, re.DOTALL):
                    paras.append(m.group(0))

        if not paras:
            return False

        # Build single well-formed TTML
        merged = (
            b'<?xml version="1.0" encoding="utf-8"?>\n'
            + tt_open
            + b"\n"
            + head
            + b"\n<body>\n<div>\n"
            + b"\n".join(paras)
            + b"\n</div>\n</body>\n</tt>"
        )

        # Convert via ttconv
        tree = ET.fromstring(merged)
        # ttconv's to_model expects an ElementTree (calls .getroot() internally)
        root_elem = ET.ElementTree(tree)
        doc = to_model(root_elem)
        ctx = from_model(doc)
        vtt_out.write_text(str(ctx), encoding="utf-8")
        return True
    except Exception:
        logger.exception("TTML→VTT conversion failed for %s", raw_ttml)
        return False


def find_subtitle_files(video: Path) -> list[Path]:
    """Sibling subtitle files belonging to ``video`` (stem-scoped, sorted).

    Recognises:
      - Standard text subtitles: .vtt, .srt
      - VRT MAX TTML-in-MP4: *.nl.mp4 (and other language suffixes)
    """
    video = Path(video).resolve()
    stem = video.name[: -len(video.suffix)]
    out = []
    try:
        entries = sorted(video.parent.iterdir())
    except OSError:
        return out
    for f in entries:
        suffix = f.suffix.lower()
        base = f.name[: -len(f.suffix)]
        is_match = base == stem or base.startswith(stem + ".")
        if is_match and suffix in SUBTITLE_EXTS:
            out.append(f)
        elif is_match and suffix in TTML_MP4_EXTS:
            # Check if this MP4 is subtitle-only (no video, no audio, has subtitle stream)
            if _is_subtitle_only_mp4(f):
                out.append(f)
    return out


def _is_subtitle_only_mp4(path: Path) -> bool:
    """True if the MP4 contains only subtitle stream(s), no video/audio."""
    try:
        r = subprocess.run(
            [
                "ffprobe", "-v", "quiet", "-print_format", "json",
                "-show_streams", str(path),
            ],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode != 0:
            return False
        data = json.loads(r.stdout)
        streams = data.get("streams", [])
        has_video = any(s.get("codec_type") == "video" for s in streams)
        has_audio = any(s.get("codec_type") == "audio" for s in streams)
        has_subtitle = any(s.get("codec_type") == "subtitle" for s in streams)
        return has_subtitle and not has_video and not has_audio
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError, json.JSONDecodeError):
        return False


def video_has_subtitle_stream(video: Path) -> bool:
    """True if the container already contains at least one subtitle stream."""
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_streams", "-select_streams", "s", str(video)],
            capture_output=True, text=True, timeout=15)
        return r.returncode == 0 and len(json.loads(r.stdout).get("streams", [])) > 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError, json.JSONDecodeError):
        return False


def _probe_streams(video: Path) -> list[int]:
    """Input stream indices (video/audio only) in mux order, for explicit mapping.

    Subtitle streams already present in the input are skipped — callers check
    ``video_has_subtitle_stream`` before reaching the mux.
    """
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_streams", str(video)],
            capture_output=True, text=True, timeout=15)
        if r.returncode != 0:
            return []
        return [
            int(s["index"])
            for s in json.loads(r.stdout).get("streams", [])
            if s.get("codec_type") in ("video", "audio")
        ]
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError, json.JSONDecodeError, ValueError):
        return []


def _subtitle_lang_tag(sub: Path) -> str:
    """3-letter language tag from yt-dlp naming; 'nld' for nl, 'und' fallback."""
    name = sub.name
    # Strip known extensions
    for ext in SUBTITLE_EXTS + TTML_MP4_EXTS:
        if name.lower().endswith(ext.lower()):
            name = name[: -len(ext)]
            break
    tail = name.rsplit(".", 1)[-1]
    if re.fullmatch(r"[a-zA-Z]{2,3}(-[a-zA-Z]{2,4})?", tail):
        tag = tail.split("-")[0].lower()
        return {"nl": "nld", "en": "eng", "fr": "fra", "de": "ger"}.get(tag, tag[:3])
    return "und"


def embed_subtitles(video: Path, dry_run: bool = False) -> tuple[bool, str]:
    """Mux all sibling subtitle files into the MP4 as mov_text (toggleable).

    Video/audio are copied, never re-encoded. Atomic: writes
    ``<name>.submux.mp4`` then replaces. Returns (ok, message);
    no subtitle files is a success no-op.

    Handles:
      - Standard text subtitles: .vtt, .srt
      - VRT MAX TTML-in-MP4: *.nl.mp4 (extracted to VTT first)
    """
    video = Path(video).resolve()
    subs = find_subtitle_files(video)
    if not subs:
        return True, "no subtitle files found"
    if video_has_subtitle_stream(video):
        if not dry_run:
            for s in subs:
                s.unlink(missing_ok=True)
        return True, "subtitles already embedded"
    if not check_ffmpeg():
        return False, "ffmpeg not available"
    if dry_run:
        logger.info("[DRY-RUN] would embed %d subtitle(s) into %s", len(subs), video.name)
        return True, "dry-run"

    # Convert TTML-MP4 sidecars to VTT first
    vtt_inputs: list[Path] = []
    seen: set[Path] = set()
    for s in subs:
        if s.suffix.lower() in TTML_MP4_EXTS:
            vtt = _extract_ttml_to_vtt(s, dry_run)
            if vtt and vtt.exists():
                key = vtt.resolve()
                if key not in seen:
                    seen.add(key)
                    vtt_inputs.append(vtt)
            else:
                logger.warning("Failed to extract TTML from %s", s)
        else:
            key = s.resolve()
            if key not in seen:
                seen.add(key)
                vtt_inputs.append(s)

    if not vtt_inputs:
        return True, "no valid subtitle inputs after conversion"

    tmp_out = video.with_name(video.name + ".submux.mp4")
    # Probe the input video to get explicit stream specs so we can map each
    # output stream individually and attach per-stream metadata.  Using
    # ``-map 0`` instead copies existing ``mov_text`` tags (``und``) and the
    # ``-metadata s:s:N`` flag is silently ignored for copied streams.
    input_streams = _probe_streams(video)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video)]
    for s in vtt_inputs:
        cmd += ["-i", str(s)]
    for idx in input_streams:
        cmd += ["-map", f"0:{idx}"]
    for i in range(len(vtt_inputs)):
        cmd += ["-map", f"{i + 1}:0"]
    cmd += ["-c", "copy", "-c:s", "mov_text"]
    for i, s in enumerate(vtt_inputs):
        cmd += ["-metadata:s:%d" % (len(input_streams) + i),
                "language=%s" % _subtitle_lang_tag(s)]
    cmd.append(str(tmp_out))
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired:
        tmp_out.unlink(missing_ok=True)
        return False, "ffmpeg timed out"
    if r.returncode != 0:
        tmp_out.unlink(missing_ok=True)
        last = (r.stderr or "").strip().splitlines()
        return False, last[-1] if last else "ffmpeg failed"
    tmp_out.replace(video)
    # Clean up all subtitle sidecars (original TTML-MP4 and generated VTT)
    for s in subs:
        s.unlink(missing_ok=True)
    for v in vtt_inputs:
        if v not in subs:  # generated VTT is different file
            v.unlink(missing_ok=True)
    logger.info("Embedded %d subtitle track(s) into %s", len(vtt_inputs), video.name)
    return True, ""
