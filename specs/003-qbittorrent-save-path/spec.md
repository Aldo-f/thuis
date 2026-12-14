# Specification: qBittorrent Save Path Normalization

## Feature Overview
Ensure torrents added to qBittorrent use the correct save path hierarchy (e.g., `/downloads/Media/tv/Fc De Kampioenen`) instead of a truncated path (e.g., `/downloads/Media`). The path must be preserved in full, with only the host-mount prefix normalized and trailing slashes stripped.

## User Scenarios & Testing

- **Scenario 1: Full Path Preserved**
  - Given output dir `/mnt/HDD1/services/nextcloud/data/aldo/files/Media/tv/Fc De Kampioenen`
  - When adding a torrent to qBittorrent (host mount `/downloads`)
  - Then save_path is `/downloads/Media/tv/Fc De Kampioenen`
  - And NOT `/downloads/Media`

- **Scenario 2: Trailing Slash Handling**
  - Given save path with trailing slash `/downloads/Media/tv/`
  - When normalized
  - Then result is `/downloads/Media/tv` (slash stripped)

- **Scenario 3: Root Path Preserved**
  - Given save path `/`
  - When normalized
  - Then result is `/` (not empty string)

- **Scenario 4: Host Mount Mapping**
  - Given host path outside the mount prefix
  - When normalized
  - Then host mount prefix is replaced correctly

## Functional Requirements

### 1. Path Normalization (`_normalize_save_path`)
- Replace the host-side mount prefix with the container-visible prefix
- Host mount: `/mnt/HDD1/services/nextcloud/data/aldo/files` → container: `/downloads`
- Result: `/downloads/Media/tv/Fc De Kampioenen`

### 2. Path Preservation (`_normalize_save_path_for_add`)
- **MUST NOT** strip the final path component (this was the bug)
- **MUST** only strip trailing slashes
- Root path `/` is returned unchanged

### 3. TDD Coverage (`tests/test_save_path_normalization.py`)
- 11 tests covering: host-mount mapping, category preservation, nested paths, trailing slashes, edge cases
- All must pass (RED before fix, GREEN after)

### 4. Category & Tag Defaults (`config.local.yaml`)
- `category: "/media/tv"` — qBittorrent category for all uploads
- `default_tag: "seed,tv"` — tags applied to every added torrent

## Success Criteria
- Save path in qBittorrent is exactly `/downloads/Media/tv/Fc De Kampioenen`
- The `/tv` category directory is never lost
- 11/11 tests pass in `tests/test_save_path_normalization.py`
- Category `/media/tv` and tags `seed,tv` visible on added torrents
- Trailing slashes never produce double-slash paths
- Root path `/` never becomes empty