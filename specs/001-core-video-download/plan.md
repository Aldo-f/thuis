# Plan: Core Video Download & Processing Implementation

## Phase 1: yt-dlp Integration

### Task 1: yt-dlp Dependency Setup
- [x] Add yt-dlp to pyproject.toml dependencies
- [x] Verify installation: `pip install yt-dlp`
- Location: `pyproject.toml`
- Verify: `thuis.sh --help` shows yt-dlp version

### Task 2: Video Download CLI
- [ ] Implement `--download-only` mode to test yt-dlp integration
- [ ] Command: `./thuis.sh --output-dir "/tmp/test" --download-only <url>`
- [ ] Verify downloaded file exists with correct metadata
- [ ] Add error handling for network issues

### Task 3: Episode Extraction
- [ ] Parse VRT MAX season/episode URLs
- [ ] Handle multiple URL formats:
  - Episode: `https://www.vrt.be/vrtmax/a-z/fc-de-kampioenen/1/f-c--de-kampioenen-s1a1/`
  - Season: `https://www.vrt.be/vrtmax/a-z/fc-de-kampioenen/1/`
- [ ] Extract show name, season number, episode number
- [ ] Validate URL patterns (regex)

### Task 4: Filename Pattern Testing
- [ ] Test filename generation for various formats
- [ ] Verify: `{Show}.S{season:02d}E{episode:02d}.{resolution}.{source}.{audio}.{video}.mp4`
- [ ] Test with actual VRT MAX response headers

## Phase 2: Transcoding & Post-Processing

### Task 5: Video Transcoding
- [ ] Integrate FFmpeg or python-video-processing library
- [ ] Audio: AAC codec, 192 kbps, stereo
- [ ] Video: H.264, CRF 18-22 (maintain quality)
- [ ] Resolution: 1080p max (preserve original when <1080p)
- [ ] Test with sample video files

### Task 6: Subtitle Embedding
- [ ] Support subtitle formats: WebVTT, ASS/SSA
- [ ] Convert subtitles to mov_text format for MP4
- [ ] Handle embedded vs external subtitles
- [ ] Test subtitle embedding pipeline

### Task 7: File Organization
- [ ] Create directory structure for extracted metadata
- [ ] Organize: `output_dir/{Show}/Season{season}/Ep{episode:02d}.mp4`
- [ ] Clean up temp files after successful processing

## Phase 3: Database & Deduplication

### Task 8: Database Schema Updates
- [ ] Add `watchlist` table to SQLite database
- [ ] Columns: `id`, `url`, `filename`, `downloaded_at`, `processed`, etc.
- [ ] Add `get_filename_for_url()` helper function
- [ ] Implement `any_file_for_url()` for deduplication check

### Task 9: Download Deduplication
- [ ] Implement URL hash calculation for tracking
- [ ] Add database check before download
- [ ] Log download decisions (skip vs process)
- [ ] Add migration script if needed

### Task 10: Existing File Auto-Upload
- [ ] When URL skipped, find existing file via DB
- [ ] Check if file exists on disk
- [ ] Run post-processing plugins on existing file
- [ ] Update database status

## Phase 4: Torrent Creation & qBittorrent Integration

### Task 11: Torrent Generation
- [ ] Use `libtorrent` or `python-bittorrent` for torrent creation
- [ ] Add announce URLs from config
- [ ] Set piece size appropriate for file size
- [ ] Embed metadata (show info, season/episode)

### Task 12: Season Pack Creation
- [ ] After season complete, create season pack torrent
- [ ] Include all episode files in single torrent
- [ ] Proper internal directory structure
- [ ] Torrent naming: `{Show}.Season.{season:02d}.Pack.torrent`

### Task 13: qBittorrent Integration
- [ ] Integrate `QBittorrentClient` class from `plugins/qbittorrent_client.py`
- [ ] Implement torrent upload with retry logic
- [ ] Add category/tag configuration
- [ ] Test connectivity and authentication

## Phase 5: CLI Interface & Main Orchestration

### Task 14: Main CLI Arguments
- [ ] Implement `--output-dir` option
- [ ] Add `--auto-upload` flag
- [ ] Add `--dry-run` mode
- [ ] Add `--help` documentation

### Task 15: Main Orchestration Logic
- [ ] Implement download → transcode → torrent creation → upload pipeline
- [ ] Add progress tracking and status reporting
- [ ] Implement error handling and recovery
- [ ] Add logging for troubleshooting

## Testing & Verification

### Phase 6: Test Suite
- [ ] Unit tests for URL parsing
- [ ] Integration tests for database operations
- [ ] End-to-end tests for full workflow
- [ ] Mock tests for external dependencies

### Phase 7: CI/CD Integration
- [ ] Add GitHub Actions workflow
- [ ] Configure test automation
- [ ] Set up deployment triggers
- [ ] Monitor key metrics

## Production Readiness

### Phase 8: Production Setup
- [ ] Docker configuration
- [ ] Systemd service files
- [ ] Monitoring and alerting
- [ ] Backup and recovery

### Phase 9: Documentation
- [ ] User documentation
- [ ] Developer documentation
- [ ] Architecture diagrams
- [ ] API documentation

## Dependencies & Infrastructure

### Task 10: Technology Stack
- Python 3.8+ with asyncio support
- yt-dlp for video downloading
- FFmpeg for transcoding
- SQLite for database
- qBittorrent API client
- Docker/Kubernetes for deployment (future)

### Task 11: Configuration Management
- [ ] Centralized config.yaml with defaults
- [ ] Environment-specific overrides in config.local.yaml
- [ ] Secret management for API keys
- [ ] Validation and schema checking

## Rollback Plan

### Phase 10: Contingency Planning
- [ ] Database backup strategy
- [ ] File system recovery procedures
- [ ] Service restart procedures
- [ ] Monitoring alert configurations

## Implementation Timeline

### Week 1-2: Core Integration
- [ ] yt-dlp and database setup
- [ ] Basic download pipeline
- [ ] Initial unit tests

### Week 3-4: Processing & Post-Processing
- [ ] Transcoding implementation
- [ ] Subtitle handling
- [ ] Torrent creation

### Week 5-6: Integration & Testing
- [ ] Complete pipeline integration
- [ ] Comprehensive testing
- [ ] Documentation updates

### Week 7-8: Production & Deployment
- [ ] Production configuration
- [ ] Monitoring setup
- [ ] Final testing and deployment