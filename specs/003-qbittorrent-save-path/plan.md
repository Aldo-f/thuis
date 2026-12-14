# Plan: qBittorrent Save Path Normalization (TDD)

## Problem
`_normalize_save_path_for_add` called `os.path.dirname(normalized)`, which stripped the final path component (e.g., `/tv`). This caused torrents to be seeded to `/downloads/Media` instead of `/downloads/Media/tv`.

## Goal
Fix path normalization to preserve the complete normalized path while only stripping trailing slashes.

## Tasks

### Task 1: Run Existing TDD Tests
- [x] Run: `.venv/bin/pytest tests/test_save_path_normalization.py -v`
- [ ] Initial state: RED (tests fail because code still strips path)
- [ ] File: `tests/test_save_path_normalization.py`

### Task 2: First Patch Attempt
- [x] First patch call: exact error `{"error":"path required"}` because `path` argument was omitted
- [ ] Fix: Repeated patch successfully, removed `os.path.dirname(normalized)`
- [ ] File: `qbittorrent_client.py:_normalize_save_path_for_add`

### Task 3: Final Implementation
- [x] Final implementation: normalize path, then return `normalized.rstrip("/")` except root `/` unchanged
- [ ] Code section:
  ```python
  normalized = self._normalize_save_path(save_path, host_mounts, download_prefix)
  return normalized.rstrip("/") if normalized != "/" else normalized
  ```
- [ ] File: `qbittorrent_client.py:_normalize_save_path_for_add`

### Task 4: Verify Tests Pass
- [x] Run: `.venv/bin/pytest tests/test_save_path_normalization.py -v`
- [ ] Expected: 11/11 passing
- [ ] File: `tests/test_save_path_normalization.py`

### Task 5: Production Run
- [ ] Run full-season command with correct path
- [ ] Verify torrents added to correct qBittorrent save_path
- [ ] Confirm no `/downloads/Media` regression
- [ ] File: `proc_* background run`

## Dependencies
- TDD suite was RED before fix (11 tests fail), GREEN after (11 pass)
- Must not repeat the `path required` error from earlier patch attempt
- Preserve backward compatibility for existing users

## Verification Checklist
- [ ] `/downloads/Media/tv/Fc De Kampioenen` preserved (NOT stripped to `/downloads/Media`)
- [ ] `/downloads/Media/tv` normalized to `/downloads/Media/tv` (slash only)
- [ ] `/downloads/Media/tv/` normalized to `/downloads/Media/tv` (trailing slash stripped)
- [ ] `/` stays `/` (root unchanged)
- [ ] Category `/media/tv` still applied
- [ ] Tags `seed,tv` still applied