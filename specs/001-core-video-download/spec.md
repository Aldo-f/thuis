# Specification: Core Video Download & Processing (VRT MAX)

## Feature Overview
The core functionality of thuis v4: downloading VRT MAX episodes, transcoding to MP4 with AAC audio + H.264 video, embedding subtitles, and creating torrent files for qBittorrent seeding.

## User Scenarios & Testing

- **Scenario 1: Single Episode Download**
  - Given a VRT MAX episode URL (e.g., `https://www.vrt.be/vrtmax/a-z/fc-de-kampioenen/1/f-c--de-kampioenen-s1a1/`)
  - When running `./thuis.sh --auto-upload <url>`
  - Then the episode is downloaded, transcoded to 1080p MP4 (AAC/H.264), subtitles embedded, and torrent created

- **Scenario 2: Full Season Download**
  - Given a VRT MAX season URL (e.g., `https://www.vrt.be/vrtmax/a-z/fc-de-kampioenen/1`)
  - When running `./thuis.sh --auto-upload <season_url>`
  - Then all 13 episodes are processed sequentially, each producing a torrent file

- **Scenario 3: Existing File Handling (Deduplication)**
  - Given an episode already in the download database
  - When running the same command again
  - Then the file is not re-downloaded; existing file is used for torrent creation and auto-upload

## Functional Requirements

### 1. Video Download (yt-dlp)
- Use `yt-dlp` with `--format bestvideo+bestaudio/best` for highest quality
- Extract metadata: title, season, episode, resolution, codec
- Download to `output_dir` specified via `--output-dir`

### 2. Transcoding & Post-Processing
- **Video**: H.264 (libx264), 1080p max, maintain quality
- **Audio**: AAC (libfdk_aac or aac), stereo
- **Subtitles**: Embedded as soft subtitles (mov_text) in MP4 container
- **Filename pattern**: `{Show}.S{season:02d}E{episode:02d}.{resolution}.{source}.{audio}.{video}.mp4`
  - Example: `FC.De.Kampioenen.S01E01.1080p.WEB-DL.AAC.x264.mp4`

### 3. Torrent Creation
- Create `.torrent` file for each episode after successful transcode
- Torrent filename: `{Show}.S{season:02d}E{episode:02d}.{resolution}.{source}.{audio}.{video}.torrent`
- Announce URL from config (tracker list)
- Piece size: auto (based on file size)

### 4. Season Pack Creation
- After all episodes of a season are processed, create a season pack torrent
- Pack filename: `{Show}.Season.{season:02d}.Pack.torrent`
- Internal directory: `{Show} S{season:02d}` (e.g., `Fc De Kampioenen S01`)
- Includes all episode files for that season

### 5. Database Deduplication
- SQLite database (`watchlist.py:WatchlistDB`) tracks processed URLs
- On duplicate URL: skip download, use existing file path for post-processing
- Auto-upload still runs on skipped items when `--auto-upload` flag is set

### 6. Configuration
- Config loaded from `config.yaml` + `config.local.yaml` (deep merge)
- Secrets in `config.local.yaml` (never committed)
- Output directory, tracker URLs, qBittorrent credentials configured here

## Non-Functional Requirements
- Download timeout: configurable (default ~20 min per episode)
- Transcode must preserve quality (CRF ~18-22)
- Subtitle embedding must not re-encode video
- All temp files cleaned up on success/failure

## Success Criteria
- Episode downloads complete without manual intervention
- Torrent files are valid and seedable in qBittorrent
- Season pack correctly includes all episodes with proper internal directory
- Existing files are detected and re-used (no re-download)
- Filenames contain resolution/codec tags to prevent re-downloads