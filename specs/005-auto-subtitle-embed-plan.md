Plan: Auto-embed subtitles for existing files missing them

## Status
- ✅ All features implemented per spec
- ✅ Code verified running (_embed_subtitles_for at main.py:562, called from auto-upload paths)
- ✅ No new regressions

Context (from AGENTS.md): The thuis v4 flow includes subtitle embedding via `transcoder.embed_subtitles()` which uses `find_subtitle_files()` (scans siblings like .vtt or .nl.mp4) and `video_has_subtitle_stream()` to check if subtitles are already present.

Current gap: `embed_subtitles()` works when called explicitly, but isn't automatically triggered for existing MP4 files that are missing subtitles (e.g. files downloaded before subtitle extraction was enabled, or files that lost subtitle streams).

Feature spec:
1. Before any download/postprocess or when `--auto-upload` is used, scan the target directory for existing `.mp4` files.
2. For each existing `.mp4`, check `video_has_subtitle_stream()`.
3. If no subtitle stream exists, check `find_subtitle_files()` for sibling subtitle sources (from MPD: `.nl.mp4`, `.vtt`, `.srt`).
4. If subtitle files exist, call `embed_subtitles()` to embed them as `mov_text` using ffmpeg (copy streams, never re-encode video/audio).
5. This applies to the command flow: `thuis.sh URL --auto-upload --output-dir DIR` should embed subtitles on existing files before uploading.

Verification:
- Run existing tests (`tests/test_subtitle_embed.py`) to confirm no regressions.
- Check that `embed_subtitles()` handles `.nl.mp4` TTML sources via `_extract_ttml_to_vtt()`.
- Confirm `ffmpeg -c copy -c:s mov_text` is used (as shown in transcoder.py line 782-786).

Dependencies:
- No new packages; uses existing `subprocess`, `pathlib`, `transcoder` module.
- `opencode` will implement the automatic trigger.
