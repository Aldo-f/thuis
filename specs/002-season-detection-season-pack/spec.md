# Specification: Season Detection & Season Pack Naming

## Feature Overview
Detect season and episode numbers from VRT MAX URLs and video filenames. Create season pack torrents with season-specific internal directories (e.g., `Fc De Kampioenen S01`) rather than generic names.

## User Scenarios & Testing

- **Scenario 1: Season 1 Episode Naming**
  - Given URL `f-c--de-kampioenen-s1a5/`
  - When processing
  - Then episode filename: `FC.De.Kampioenen.S01E05.1080p.WEB-DL.AAC.x264.mp4`

- **Scenario 2: Season Pack Internal Directory**
  - Given season 1 episodes processed
  - When season pack torrent is created
  - Then internal directory: `Fc De Kampioenen S01` (with S01)
  - And pack filename: `Fc_De_Kampioenen.Season.01.Pack.torrent`

- **Scenario 3: Season 2 Naming**
  - Given season 2 episodes
  - When season pack created
  - Then internal directory: `Fc De Kampioenen S02`

## Functional Requirements

### 1. URL Parsing (season_detector.py)
- Extract season number from VRT MAX URLs
- Pattern: `s{season}a{episode}/` or `/{season}/` for season page
- Detect season from episode numbering

### 2. Season Pack Internal Directory (torrent_uploader.py)
- Internal directory: `{Series} S{season:02d}` (e.g., `Fc De Kampioenen S01`)
- Prevent generic names without season number
- Verify season number matches URL/filename

### 3. File List Construction
- Gather all episode files for season from output directory
- Detect episode numbers from filenames
- Verify expected episode count (13 for S01)

## Success Criteria
- Season 1: episodes named `S01E01`–`S01E13`, pack: `Fc De Kampioenen S01`
- Season pack: `Fc_De_Kampioenen.Season.NN.Pack.torrent`
- No unnumbered season packs allowed