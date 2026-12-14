# Specification: Season Detection & Season Pack Naming

## Feature Overview
Detect season and episode numbers from VRT MAX URLs and video filenames, create correct season pack torents with season-specific internal directories (e.g., `Fc De Kampioenen S01`), and prevent generic season names (e.g., just `Fc De Kampioenen`).

## User Scenarios & Testing

- **Scenario 1: Season 1 Episode Naming**
  - Given URL `f-c--de-kampioenen-s1a5/`
  - When processing
  - Then episode filename: `FC.De.Kampioenen.S01E05.1080p.WEB-DL.AAC.x264.mp4`
  - And season pack: `Fc_De_Kampioenen.Season.01.Pack.torrent`

- **Scenario 2: Season 2 Episode Naming**
  - Given season 2 download with episode number
  - When creating season pack
  - Then internal directory: `Fc De Kampioenen S02`
  - And pack filename: `Fc_De_Kampioenen.Season.02.Pack.torrent`

- **Scenario 3: Season Pack Internal Directory**
  - Given season 1 episodes processed
  - When season pack torrent is created
  - Then files inside pack have correct path: `Fc De Kampioenen S01/` (not just `Fc De Kampioenen/`)

## Functional Requirements

### 1. URL Parsing (season_detector.py)
- Parse VRT MAX URLs to extract season number from URL patterns
- Pattern: `s{season}a{episode}/` or `/{season}/` for season page
- Handle both episode URLs (`s1a5`) and season URLs (`/1/`)

### 2. Filename Parsing (filename_parser.py)
- Parse existing filenames to extract season/episode number
- Handle formats: `S01E01`, `S01E05`, `Season.01`, `Season.02`
- Support `S01` through `S99`

### 3. Season Detection Fallback (season_detector.py)
- If URL parsing fails, use DB lookup (`watchlist.db`) to find season info
- Check existing files in output directory for season patterns
- Use `local_episode_numbers()` method for fallback

### 4. Season Pack Internal Directory (torrent_uploader.py)
- Use `create_torrent_for_files()` method for pack creation
- Internal directory: `{Series} S{season:02d}` (e.g., `Fc De Kampioenen S01`)
- Filename: `{Series_underscore}.Season.{season:02d}.Pack.torrent`

### 5. File List Construction
- Gather all episode files for season from output directory
- Detect episode numbers from filenames
- Verify all expected episodes present (13 for S01)

### 6. Season-Specific Naming Enforcement
- Prevent generic names (e.g., `Fc De Kampioenen` without S01/S02)
- Ensure `S01` or `S02` always part of internal directory
- Verify season number matches URL/filename

## Success Criteria
- Season 1: All episodes named `S01E01` through `S01E13` with correct filenames
- Season pack: `Fc_De_Kampioenen.Season.01.Pack.torrent` with internal directory `Fc De Kampioenen S01`
- Season 2: `Fc_De_Kampioenen.Season.02.Pack.torrent` with internal directory `Fc De Kampioenen S02`
- No unnumbered season packs (e.g., `Fc De Kampioenen.Pack.torrent`) allowed
- Existing season packs (e.g., `FC_De_Kampioenen.Season.02.Pack.torrent`) correctly named with season number