# Auto-embed subtitles for existing files missing them

## Spec

When the `thuis.sh` command downloads or processes a file, it now automatically checks for existing `.mp4` files in the output directory that are missing subtitle streams and embeds any subtitle sidecars that exist.

This addresses the gap where previously downloaded files without subtitles remain without them.

## Flow

1. Successful download is recorded in WatchlistDB (as before)
2. **NEW**: Auto-embed subtitles trigger (after DB record, before auto-upload):
   - Check if the downloaded file exists
   - Verify it has no subtitle stream with `video_has_subtitle_stream()`
   - Look for subtitle sidecars with `find_subtitle_files()` (includes .vtt, .srt, .nl.mp4)
   - If subtitle sidecars exist, call `embed_subtitles()` to embed them as mov_text
   - This preserves the "copy streams, never re-encode" behavior

3. Auto-upload plugins run on the file (if `--auto-upload` is set)

## Implementation

- Location: `src/thuis/main.py` after DB record (line 2296-2310)
- Uses existing transcoder module functions (`video_has_subtitle_stream`, `find_subtitle_files`, `embed_subtitles`)
- No new dependencies; maintains existing file format (mov_text muxing)
- Handles VRT MAX TTML-in-MP4 (.nl.mp4) via existing `_extract_ttml_to_vtt()` logic
- Failures in subtitle embedding are logged as warnings, not blocking the workflow

## Verification

1. Existing tests pass: `tests/test_subtitle_embed.py` (8/8)
2. Check `video_has_subtitle_stream()` correctly identifies files missing subtitles
3. Verify `find_subtitle_files()` detects VRT MAX TTML sidecars (required for .nl.mp4)
4. Confirm `embed_subtitles()` uses ffmpeg `-c copy -c:s mov_text` (as in transcoder line 782-786)
5. Integration test: download a file, remove subtitle stream, run command with `--auto-upload`, verify subtitles are embedded

## Backwards Compatibility

- No breaking changes
- Subtitle embedding failures logged but do not abort workflow
- Existing behavior preserved for files already containing subtitles
