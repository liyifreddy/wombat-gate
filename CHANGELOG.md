# Changelog

## 0.9.2 — 2026-12-24

- `commit --paths-from FILE` (`-` = stdin) reads the paths to commit from a file, one literal path per line; blank lines and lines starting with `#` are skipped. It can be combined with paths on the command line. If a path is neither on disk nor in `HEAD`, the whole list is refused (exit 2) and every such path is printed.
- Lists of any length work: long path lists are split over several git commands, and the classic path hands them to `git commit` with `--pathspec-from-file` (git 2.25 or newer, only for lists over 256 KiB). Renames are still paired across the whole list.
- The preview also prints `新增 (added) N / 修改 (modified) N / 删除 (deleted) N; total=N`, above the existing summary line.
- Faster with many paths: no more path-by-path comparisons of the whole list, and on case-insensitive checkouts one git call for all deleted paths instead of one each. Messages shorten long path lists, and `commit` prints at most 20 claim notes.
- New `selftest_paths_from.py` (12 tests).

## 0.9.1 — 2026-11-18

- `commit` refuses a named directory that holds more changed files than `WOMBAT_MAX_DIR_FILES` (default 200; an unset path variable once handed a whole output tree to `git add --all` on a 9p mount). The error lists the first files; `--confirm-large` or `--expect-files N` lets it through. Applies to `--dry-run` too.
- An empty path or an empty list after `--` now says it is probably an unset shell variable.
- A path in another repository says which repository it belongs to ("not in the current repository X; it belongs to the repository Y: go there and commit it").
- Fixes from the independent review: a deleted named directory is counted too; renames count both ends, the same as `--dry-run` / `--expect-files`; the refusal says how to preview (`--dry-run --expect-files N`); an agent cannot use `--confirm-large` (human only, like `--allow-broad`; agents use `--expect-files N`); an invalid `WOMBAT_MAX_DIR_FILES` warns; the other-repo message says "run it there"; rename records are parsed by structure.
- `release --as NAME --` with no path after `--` is refused (it used to release everything the session holds); `isolate --as NAME --` with no path says nothing is claimed.
- New `PathGuardTests` in `selftest_isolate.py` (15 tests).

## 0.9.0 — 2026-11-04 (unreleased)

- Add `claim` / `release` / `claims`: sessions reserve repository-relative paths at the start of work; an overlapping claim by another session (same path, or a parent / child directory, in any worktree of the repository) is refused with the holder's name and exit 7. Claims end with the owning agent process (`$CLAUDE_PID`, `$WOMBAT_OWNER_PID`, or the nearest non-shell ancestor). `commit` notes paths outside your claims or inside someone else's, without blocking.
- Add `isolate --as NAME [-- PATH...]`: a worktree and branch `wombat/NAME` beside the repository, registered next to the queue lock; `isolate --done` / `integrate --done` remove it only when clean and merged (no force; branch deleted against its verified sha).
- `integrate` no longer holds the queue during rebase and checks (W1): it takes the queue briefly to snapshot the target and again to fast-forward; if the target moved, it rebases and checks again up to `--attempts` (default 3, `WOMBAT_INTEGRATE_ATTEMPTS`). `--as NAME` picks the isolated branch; a stopped rebase lists the conflicting files.
- `--as` is accepted as an alias of `--session`.
- New `selftest_isolate.py` (23 tests).

## 0.8.0 — 2026-11-04 (unreleased)

- Commit already-staged deletions and both ends of renames, including Unicode paths, in fast and classic modes while keeping unrelated staging.
- Preview one row per changed file path and report deletion / rename-pair / other-change counts. `--expect-files N` enforces a reviewed count under the queue lock before a real commit.
- Add `integrate --rebase BRANCH --check COMMAND`: rebase a clean source worktree under the common queue, run required checks there, then fast-forward the target worktree. Stop on conflict, dirty overlap, failed checks or changed HEAD; keep branches/worktrees.
- Add Linux/macOS CI, packaging checks, release-tag metadata validation and a separate OIDC publishing job. Document the PyPI Trusted Publisher setup required to fix `invalid-publisher`.
- Document platform status and Claude Code, Codex and OpenCode Go integration.

## 0.7.0 — 2026-10-05

- Record ownership of git index locks and reclaim only wombat-gate's own stale lock after its holder dies; preserve foreign locks.
- Add `doctor` for lock diagnostics and `log --stats` for timing percentiles.


## 0.6.2

- Add before/after illustrations and language navigation.

## 0.6.1

- Add illustrated README, CLI artwork, pipx packaging and PyPI workflow.

## 0.6.0

- Introduce fast commits using a private index, tree grafting and compare-and-swap ref updates.
