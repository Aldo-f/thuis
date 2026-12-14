# Specification: Torrent Uploader - Season Pack Creation

## Feature Overview
Create season pack torrents with correct season numbering and internal directories (e.g., `Fc De Kampioenen S01` instead of just `Fc De Kampioenen`). Use explicit file list so season-specific directory can be controlled independently.

## User Scenarios & Testing

- **Scenario 1: Season 1 Pack**
  - Given season 1 (13 episodes) completed
  - When season pack created
  - Then filename: `Fc_De_Kampioenen.Season.01.Pack.torrent`
  - And internal directory: `Fc De Kampioenen S01`

- **Scenario 2: Season 2 Pack**
  - Given season 2 episodes
  - When season pack created
  - Then filename: `Fc_De_Kampioenen.Season.02.Pack.torrent`
  - And internal directory: `Fc De Kampioenen S02`

- **Scenario 3: File List Construction**
  - Given explicit episode file list from output directory
  - When creating pack torrent
  - Then all episodes included in single torrent
  - And internal directory based on series name + season number

## Functional Requirements

### 1. Season Pack Creation (`torrent_uploader.py:402+`)
- Method: `create_torrent_for_files()`
- Required parameters: explicit file list, season number
- Internal directory: `{Series} S{season:02d}`
- Filename: `{Series_underscore}.Season.{season:02d}.Pack.torrent`

### 2. File List Construction
- Scan output directory for episode files
- Extract episode numbers from filenames (regex `S\d{2}E\d{2}`)
- Build list of all episodes for given season
- Verify expected count (13 for S01, etc.)

### 3. Metadata Preservation
- Tracker URLs from config
- Comment metadata
- Creator info
- Must NOT lose existing metadata when switching to `create_torrent_for_files()`

### 4. Season Detection Integration
- Use `season_detector.py` to determine season number
- Fallback if URL doesn't specify season
- Cross-reference with DB for existing season info

### 5. Return to Updated Implementation
- Original: `Path(ctx.filepath).parent` (lost season identity)
- New: Explicit file list + `create_torrent_for_files()`
- Added: `internal_dir_name` parameter
- Must retain: tracker, comment, creator metadata

## Success Criteria
- Season 1 pack: `Fc_De_Kampioenen.Season.01.Pack.torrent`
- Internal dir `Fc De Kampioenen S01` (not just `Fc De Kampioenen`)
- Season 2 pack: `Fc_De_Kampioenen.Season.02.Pack.torrent`
- Internal dir `Fc De Kampioenen S02`
- All episode files included in season pack
- Metadata (tracker, comment, creator) preserved
- Old season pack naming preserved for existing files
  - `FC_De_Kampioenen.Season.02.Pack.torrent` should remain if already existing