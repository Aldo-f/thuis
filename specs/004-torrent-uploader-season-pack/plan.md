# Plan: Torrent Uploader Season Pack Creation

## Problem
Old implementation used `Path(ctx.filepath).parent` which created a season pack from the parent directory without season identification. Season 2 was just named "Fc De Kampioenen" without S02.

## Goal
Create season pack torrents with season-specific naming:
- Filename: `Fc_De_Kampioenen.Season.NN.Pack.torrent`
- Internal directory: `Fc De Kampioenen SNN`

## Tasks

### Task 1: Add `create_torrent_for_files()` Method
- [x] Added to `TorrentUploader` class in `torrent_uploader.py`
- [x] Supports explicit file list and `internal_dir_name` parameter
- [x] Preserves tracker, comment, creator metadata
- [x] Verified with `hasattr(TorrentUploader, "create_torrent_for_files")` → `True`
- File: `torrent_uploader.py`

### Task 2: Update Season Pack Creation Call Site
- [x] Changed call from `Path(ctx.filepath).parent` to explicit file list
- [x] Added `internal_dir_name=f"{series} S{season:02d}"`
- [x] Filename pattern: `f"{series_underscore}.Season.{season:02d}.Pack"`
- File: `torrent_uploader.py:402+`

### Task 3: Main.py Season Internal Directory
- [x] Changed `internal_dir_name=real_folder` to `internal_dir_name=f"{real_folder} S{season_num:02d}"`
- [x] Season 1 → `Fc De Kampioenen S01`
- [x] Season 2 → `Fc De Kampioenen S02`
- File: `src/thuis/main.py:~2473`

### Task 4: Verify Libtorrent File Storage
- [ ] Explored libtorrent APIs for file list support
- [ ] Directory add + rename approach confirmed working
- [ ] File: `torrent_uploader.py` (implementation)

### Task 5: Test Season Pack Creation
- [ ] Run full-season command
- [ ] Verify `Fc_De_Kampioenen.Season.01.Pack.torrent` created
- [ ] Inspect torrent file metadata (internal directory)
- [ ] Confirm 14 torrents total (13 episodes + 1 pack)

### Task 6: Backward Compatibility
- [ ] Existing `FC_De_Kampioenen.Season.02.Pack.torrent` remains valid
- [ ] Old packs not overwritten incorrectly
- [ ] New packs follow new naming convention

## Verification Checklist
- [ ] Season 1: pack filename `Fc_De_Kampioenen.Season.01.Pack.torrent`
- [ ] Season 1: internal directory `Fc De Kampioenen S01`
- [ ] Season 2: pack filename `Fc_De_Kampioenen.Season.02.Pack.torrent`
- [ ] Season 2: internal directory `Fc De Kampioenen S02`
- [ ] Episode files all included in pack
- [ ] Metadata (tracker, comment, creator) preserved
- [ ] 13 episode torrents + 1 season pack = 14 total