# wombat-gate reference

The details behind the [README](README.md): how a commit is made, what is refused, every setting.

## Features

| | |
|---|---|
| **Queue** | All writes to a repository go through one `flock(2)` lock on a *local* disk. Waiters wait instead of failing. If the holder dies, the kernel drops the lock — nothing stale to clean up. |
| **Your paths only** | `wombat-gate commit -m MSG -- PATH...` stages and commits *only* those paths. Whatever another agent staged elsewhere stays staged and stays out of your commit. Whole-tree pathspecs are refused. |
| **Fast on big or slow checkouts** | The commit is built in a private copy of the index and grafted onto `HEAD`'s tree, so git never stats the rest of the working tree; `HEAD` is moved with a compare-and-swap while git's own index lock is held. On a 22k-file repository on a 9p-mounted Windows drive the queue hold went from 30–70 s to a few seconds. |
| **Polite retries** | If a git process that does *not* use wombat-gate holds a git lock, wombat-gate backs off and retries. It never deletes git's lock files. |
| **Cheap status** | `wombat-gate status -- PATH...` looks at your paths only and never takes `index.lock`. |
| **Honest reports** | The commit sha and file list it prints are read from the commit it actually made, not from `HEAD` (which a neighbour may already have moved). |
| **Timing log** | One JSON line per operation: queue wait, lock hold, time per git step, retries, exit code. |

Single file, Python ≥ 3.8 standard library only, Linux / macOS / WSL.

## What exactly happens on `commit`

Inside the queue, with `GIT_LITERAL_PATHSPECS=1`, wombat-gate makes the commit
`git add -A -- PATHS && git commit -- PATHS` would make, without looking at the
working tree outside your paths:

1. it takes git's own lock on the index (creates `.git/index.lock` exactly as
   git does; if a foreign git process has it, backs off and retries). From here
   to the end no other git process can write the index — so no bare
   `git commit` can slip in between;
2. copies the index to a private file on the local disk and runs
   `git add -A -- PATHS` on the copy. Stat data comes along, so unchanged files
   are not re-read; whatever else is staged (by other agents, force-added
   files, intent-to-add entries) stays as it is;
3. `git write-tree` on the copy; only your paths are taken from that tree and
   grafted onto `HEAD`'s tree with `ls-tree` + `mktree`, one directory level at a
   time — the cost is the depth of your paths, not the size of the repository.
   Same tree as `HEAD` ⇒ exit 3. Another agent's staged files never reach your
   commit;
4. `prepare-commit-msg` and `commit-msg` hooks run (with `GIT_INDEX_FILE`
   pointing at the copy), the message gets the same cleanup as with
   `git commit -F`, `git commit-tree` writes the commit, and
   `git update-ref HEAD NEW OLD` moves the branch **only if `HEAD` is still
   `OLD`**. If something moved it anyway (plumbing, another worktree), your
   paths are grafted onto the new `HEAD` and tried again — their change stays;
5. the copy is written into `index.lock` and renamed over the index, as git
   does; then `post-commit` runs.

If anything fails before step 5 — a hook rejects the message, the message is
empty, a path you named exists nowhere, git errors, SIGTERM / SIGHUP / SIGQUIT
arrive — the lock file is removed and nothing has changed: not the branch, not
the index. (SIGKILL cannot be caught; then `.git/index.lock` stays behind, as it
does when git itself is killed.) The private copy keeps the index's timestamp,
so git's check for files rewritten within the same clock tick ("racily clean"
entries) works as usual. An unmerged entry anywhere in the index (a half-resolved
conflict) makes the whole-index `write-tree` fail; the commit then falls back to
the classic path.

Known differences from plain `git commit -- PATHS`: mode changes staged with
`git update-index --chmod` on a `core.fileMode=false` repository are committed as
staged (git re-reads the mode from `HEAD` and drops them); a path reached through
a symlinked directory is resolved and committed (git refuses it); hooks see the
private copy as `GIT_INDEX_FILE` (see Limits).

The classic path — `git add -A -- PATHS` then `git commit -- PATHS` on the
shared index, with the index restored on failure — is still there and is used
for `--allow-broad`, while a merge / cherry-pick / revert is in progress, with a
`pre-commit` hook (`--no-verify` skips it), with `commit.gpgSign` (commit-tree
would not sign), in a sparse checkout or split index, for a path spelled in a
different case than on disk in a case-insensitive checkout, and with
`WOMBAT_COMMIT_MODE=classic`. The timing log records which path ran and why.

Two agents committing the *same* path: the first takes both agents' changes,
the second gets exit 3. Give agents disjoint paths.

## Paths

`commit` and `status` take literal files or directories strictly inside the
repository. Refused: the repository root (`.`, `./`, its absolute path),
anything outside it, `*` and `?` (globs would silently match nothing in literal
mode), and any `:` pathspec magic — `:!mine` means "everything *except* mine",
the opposite of what you want here. A file named `[x].txt` is fine. A symlink is
judged by where the link lives, not where it points. Note: your git hooks inherit
`GIT_LITERAL_PATHSPECS=1`; a hook that globs (`git diff --cached -- '*.py'`) will
match nothing during a wombat-gate commit.

`commit --paths-from FILE` (`-` = stdin) adds paths from a file to those on the command line:
one literal path per line, relative to the current directory, no unquoting. Blank lines and lines
starting with `#` are skipped (write `./#name`); a UTF-8 BOM and CRLF line ends are accepted; NUL
bytes are refused. With it, every path must exist on disk or in `HEAD`; otherwise nothing is
committed, the offending paths are listed and the exit code is 2. The `WOMBAT_MAX_DIR_FILES` limit
then counts only files under listed directories. It cannot be combined with `--allow-broad`, and
only one of `--paths-from` and `-F` can read stdin. Path lists over 256 KiB are split over several
git commands; on the classic path `git commit` then needs `--pathspec-from-file` (git ≥ 2.25).

## `wombat-gate run`

An allow-list: `push`, `fetch`, `tag`, `branch`, `notes`, and read-only `log`,
`show`, `diff`, `rev-parse`, `ls-files`, `blame`. `push`, `fetch` and the
read-only commands skip the queue (a slow push should not block everyone's
commits); `tag`, `branch`, `notes` take it. Options that rewrite shared state are
refused, including git's prefix abbreviations (`--forc`, `--d`) and short-option
clusters (`-fd`): forced / deleting / mirror pushes and `+ref` / `:ref`
refspecs; `fetch --update-head-ok`, `--upload-pack`, `--refmap`, `--prune-tags`
and refspecs with `:` or `+` (plain `fetch --prune` is fine); `branch`
delete / force / move / copy / upstream changes; `tag -d` / `-f`; `--output` on
any command (it truncates the named file). Everything else — `add`, `commit`,
`stash`, `reset`, `checkout`, `switch`, `restore`, `clean`, `rm`, `mv`,
`merge`, `pull`, `gc`, … — and global options before the subcommand (`-C`,
`-c`, `--git-dir`) is refused.

## Escape hatches are for humans

`--allow-broad` (whole-repo paths) and `run --unsafe` (anything outside the
allow-list) exist for a human cleaning up. They are refused when the process
looks like an agent — `CLAUDECODE` is set (Claude Code sets it in its Bash
tool) or `WOMBAT_NO_ESCAPES=1` (set this for other agent frameworks) — unless
`WOMBAT_HUMAN_OVERRIDE=1` is set too. Doing this inside the tool covers every
shell spelling of the flags (quotes, line continuations, variables), which a
text-matching hook cannot. Option abbreviations are disabled, so `--allow` is an
error, not `--allow-broad`.

## Retries

Only git's lock-collision message (`Unable to create '….lock': File exists`)
is retried; git prints it before writing anything, so a retry is safe.
Disk-full, permission, ref-conflict and remote-rejection errors fail at once.
If `HEAD` cannot be read (an I/O error on a failing mount), wombat-gate says so
and exits 1; it does not guess that someone else moved it.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `WOMBAT_SESSION` | `pid<parent pid>` | your name in the log and in `who` |
| `WOMBAT_STATE_DIR` | `$XDG_STATE_HOME/wombat-gate` or `~/.local/state/wombat-gate` | log + locks |
| `WOMBAT_LOCK_DIR` | `$WOMBAT_STATE_DIR/locks` | lock files — **must be on a local disk** |
| `WOMBAT_LOG` | `$WOMBAT_STATE_DIR/wombat-gate.log` | timing log (JSON lines) |
| `WOMBAT_TIMEOUT` | `600` | seconds to wait in the queue (also `--timeout`, must be > 0) |
| `WOMBAT_GIT_RETRIES` | `8` | retries on a foreign git lock |
| `WOMBAT_GIT_BACKOFF` / `WOMBAT_GIT_BACKOFF_MAX` | `0.5` / `20` | first back-off and cap, seconds |
| `WOMBAT_NOTE_EVERY` | `15` | seconds between "still waiting" notes |
| `WOMBAT_COMMIT_MODE` | `fast` | `classic` = always use `git add` + `git commit` on the shared index |
| `WOMBAT_NO_ESCAPES` | unset | `1` = treat this process as an agent |
| `WOMBAT_HUMAN_OVERRIDE` | unset | `1` = a human allows the escape hatches |
| `WOMBAT_OWNER_PID` | unset | the agent process a claim / isolate belongs to (else `$CLAUDE_PID`, else the nearest non-shell ancestor) |
| `WOMBAT_ISOLATE_ROOT` | `<repo>.wombat` beside the main worktree | parent directory of isolated worktrees (also `isolate --dir`) |
| `WOMBAT_INTEGRATE_ATTEMPTS` | `3` | rebase + check rounds when the target keeps moving (also `integrate --attempts`, must be ≥ 1) |

The lock is per repository (keyed by the real path of its git common dir), so
linked worktrees of one repository share one queue.

## Stale locks (0.7)

Right after creating `.git/index.lock`, wombat-gate writes a ticket next to its queue
lock (local disk): its pid and start time, and the lock file's inode and mtime. The
ticket is removed when the commit ends, also on SIGTERM / SIGHUP / SIGINT.

If wombat-gate is killed with SIGKILL while holding the lock, the lock stays behind. The
next wombat-gate that finds `index.lock` removes it only if **all** of these hold:

1. the ticket names this exact lock path;
2. the ticket's process is dead (pid and start time checked);
3. the lock file's inode and mtime match the ticket (it is that very file);
4. the caller holds the queue lock (no other wombat-gate is inside).

This is the only lock file wombat-gate ever deletes. It logs a `stale_lock_removed` line.

Any other lock is only diagnosed by `wombat-gate doctor [--json]`: for `index.lock`,
`HEAD.lock`, `packed-refs.lock`, `config.lock` and `refs/**/*.lock` it reports the age,
which processes have it open, and whether git is running in this repository. A lock
older than 10 minutes (`WOMBAT_STALE_AFTER`) that nobody has open, with no git running,
is reported as stale with a one-line `rm` for a human. Agents must not delete it.
`doctor` exits 1 when something needs attention. It also shows who holds the queue and
the queue wait / lock hold p50 and p95 of the last 200 commits (also `log --stats`).


Exit codes: `0` ok · `1` git error · `2` usage / refused · `3` nothing to commit
under the given paths · `4` timed out waiting in the queue · `5` a foreign git
lock never cleared (or `HEAD` kept moving) · `6` committed, but writing the
index failed afterwards (a disk error) — run the same command again once the disk
is fine; it repairs the index and exits 3. · `7` another session has claimed an overlapping
path (`claim`, `isolate -- PATH...`).

## The guard hook

A `PreToolUse` hook on the Bash tool, as a second layer — either the
plugin below, or [`hooks/guard.py`](hooks/guard.py) in your own
`.claude/settings.json`. It splits each command the way a shell would
(`;`, `&&`, pipes, redirections, `bash -c`, `$(...)`, heredocs) and reads
git's real arguments, then blocks:
- whole-tree staging and committing: `git add -A` / `-u` / `.` without your
  own paths, `git commit -a`, `git commit` without paths;
- throwing work away or moving the tree: `git stash` (except `list` / `show`),
  `git reset` without `-- <paths>` or with `--hard`, whole-tree or forced
  `checkout` / `restore`, `checkout <branch>`, `switch`, whole-tree
  `clean -f` and `rm`, `pull` / `merge` / `rebase`, `commit -i` / `--amend`;
- git write commands whose paths the shell computes (`$(...)`, `$PWD`) or
  that are fed by `xargs` / `find -exec` — name your paths explicitly;
- switching off wombat-gate's agent check: setting `WOMBAT_HUMAN_OVERRIDE`,
  unsetting / un-exporting / overwriting `CLAUDECODE`, `env -i`.

Path-limited forms (`git add -A -- src/mine`, `git reset -q -- src/x.py`,
`git checkout -- src/x.py`) pass. It is a guard rail for cooperating
agents, not a sandbox: it cannot see inside scripts, git aliases or
`python -c`, and it does not look at other git commands (`cherry-pick`,
`revert`, `am`, `worktree`, …). If the guard cannot parse a command it
blocks it. `python3 hooks/guard.py --agent-only` runs only the agent-check
rules, for projects that keep their own git rules.

## Claude Code plugin

This repository is also a Claude Code plugin and a one-plugin marketplace:

```
/plugin marketplace add liyifreddy/wombat-gate
/plugin install wombat-gate@wombat-gate
```

What it brings:

| Part | File | What it does |
|---|---|---|
| CLI | `bin/wombat-gate` | plugin `bin/` directories are put on the Bash tool's `PATH`, so agents can run `wombat-gate` directly |
| Guard hook | `hooks/hooks.json` → `hooks/guard.py` | `PreToolUse` on Bash: blocks whole-tree git commands and the ways of switching off the agent check (self-test: `hooks/selftest_guard.sh`, 197 cases) |
| Skill | `skills/wombat-gate/SKILL.md` | the rules and the exit codes, in the agent's words |

**Recommended:** also mark every Claude Code process as an agent explicitly, in
your project's `.claude/settings.json`:

```json
{ "env": { "WOMBAT_NO_ESCAPES": "1" } }
```

wombat-gate also recognises `CLAUDECODE`, which Claude Code currently sets in
its Bash tool — but that variable is not part of Claude Code's documented
interface and could change. `WOMBAT_NO_ESCAPES=1` does not depend on it.

Without the plugin, use the hook directly: add to `.claude/settings.json`

```json
{
  "hooks": {
    "PreToolUse": [
      { "matcher": "Bash",
        "hooks": [ { "type": "command", "command": "python3 /path/to/wombat-gate/hooks/guard.py" } ] }
    ]
  }
}
```

## Limits in full

- **Only wombat-gate users queue.** Plain `git` does not take the lock;
  wombat-gate survives it by retrying, but plain git can still fail against
  everyone else. Migrate every agent.
- **The lock must be on a local filesystem.** `flock` on 9p / SMB / NFS / FUSE
  may silently not exclude; wombat-gate warns when it detects one. On WSL, keep
  the lock on the Linux disk even when the repository is on `/mnt/<drive>`.
  Git running on the Windows side (Windows-native git, IDEs) does not see a WSL
  lock at all.
- **Slow disks: commits get fast, the rest of git does not.** The fast commit
  path avoids stat'ing the whole tree (30–70 s per commit → a few seconds on our
  9p-mounted Windows drive), but your own `git status`, `git log`, etc. are as
  slow as before. Copying the index in and out costs one sequential read and
  write of `.git/index` per commit.
- **Git hooks run, but not exactly as git runs them.** On the fast path
  `prepare-commit-msg` and `commit-msg` see `GIT_INDEX_FILE` pointing at the
  private copy: it holds your paths as committed *plus* whatever else is staged
  in the shared index (git's own partial commit shows hooks `HEAD` + your paths
  only). `post-commit` runs after the index is written. A `pre-commit` hook
  sends the commit down the classic path. `git commit`'s automatic
  `gc --auto` is not run.
- **WSL + 9p: watch memory.** In our setup the `/mnt/<drive>` mount dropped
  (I/O errors until remounted) whenever WSL ran out of memory: 9p requests need
  64 KB of contiguous kernel memory and fail first. That is not wombat-gate's
  doing, but long git commands are the first to hit it.
- **One machine.** The lock does not span hosts.
- **The agent check follows the environment.** A command an agent starts in a
  terminal multiplexer whose server was started outside the agent (e.g.
  `tmux new -d "..."` on a server a human launched) runs without `CLAUDECODE`.
  Set `WOMBAT_NO_ESCAPES=1` in that server's environment too
  (`tmux set-environment -g WOMBAT_NO_ESCAPES 1`).
- **Same path, two agents:** the first commit takes both agents' changes. `claim`
  reports such overlaps at the start, but it is advisory: `commit` only prints a
  note for paths outside your claims, it does not refuse them.
- **Claims follow the agent process.** Without `$CLAUDE_PID` / `$WOMBAT_OWNER_PID`
  the owner is the nearest ancestor that is not a shell; a claim made from a human
  shell under tmux / ssh, or on macOS (no `/proc`), has no owner and stays until
  `release`.
- **Fairness:** waiters block in `flock(2)`; the kernel does not promise strict
  first-come-first-served, but at millisecond hold times nobody starves.
- Uses `SIGALRM` while waiting; only matters if you import it as a module.

## Self-test in full

```sh
python3 selftest_wombat_gate.py                # throw-away repos under $TMPDIR (~1 min)
python3 selftest_wombat_gate.py --mutants      # re-introduce 44 past bugs; each must turn its check red
bash hooks/selftest_guard.sh                   # 197 commands the guard must block or let through
```

The self-test refuses to run on a network / 9p mount. It includes a **negative
control** (8 concurrent plain-git writers must hit `index.lock`, otherwise the
positive test proves nothing), a **mutation control** (the queue switched off
must show overlapping lock holds), the **queue** test (8 writers × 15 commits:
zero failures, every commit touches only its writer's directory, every reported
sha is the writer's own), a **mixed** run with plain-git writers, and races
with foreign commits staged through a fake `git` on `PATH` (a neighbour commits
during our retry, sweeps our staged files, drops our staging, takes one of our
files). The single-process checks run once on each commit path. The fast path
is also checked against **real git**: 30 rounds of random edits (new, changed,
deleted files, whole directories removed, symlinks, mode changes, force-added
ignored files, intent-to-add and `rm --cached` entries, names with spaces,
brackets and non-ASCII) under several directories. Before each wombat-gate
commit the repository is copied and the copy runs `git add -A -- PATHS && git
commit -- PATHS`; commit tree, index entries under the paths and exit status
must match. Message cleanup is compared byte-for-byte with `git commit`, and a
bare `git commit` fired from inside a wombat-gate commit must be locked out.
`SELFTEST_WOMBAT_BIN=/path/to/copy` runs the suite against a modified copy of
the tool.


## 0.8 additions

`commit [-n] --expect-files N -m MESSAGE -- PATH...` verifies N changed paths, including two paths for each rename. The preview prints one row per path and the deletion / rename-pair / other-change counts. A mismatch exits 2. Directory arguments expand recursively; N is the expanded path count. Already-staged deletions need no manual reset; name both ends of a rename. The original commit API without `--expect-files` retains its recursive behavior. The dry run stages only an index copy and leaves the shared index untouched.

`integrate [-n] (--rebase BRANCH | --as NAME) --check 'COMMAND ARG...' [--check ...] [--check-timeout SECONDS] [--attempts N] [--done] [--timeout SECONDS]` runs from the target worktree. BRANCH must be a local branch checked out cleanly in another existing worktree; with `--as NAME` and no `--rebase`, it is the branch `isolate --as NAME` made. Checks are required, argv-based (no shell), executed in that source worktree, and individually limited to 600 seconds by default. The queue is held only to validate and note the target, and again to fast-forward (see [0.9 additions](#09-additions)). Target dirty overlap (including ignored files), source merge commits, operation state, conflict, failed checks, a target that switched branch or kept moving past `--attempts` stop integration. On conflict the rebase state remains in the source and the conflicting files are listed; on check failure the rebased source remains and target is not advanced. Worktrees and branches are removed only with `--done`. Exit 0 means integrated (or dry-run), 1 means stopped/error, 2 means invalid usage, 4 means queue timeout. A nonzero result does not imply that the source rebase was undone.

Platform and agent setup: [English README](README.md#platform-status). Release account setup: [publishing](docs/PUBLISHING.md). The original Linux-specific diagnostic suite is not the macOS portable regression suite.

## 0.9 additions

### Claims

```sh
wombat-gate claim   --as NAME -- PATH...      # reserve; all or nothing
wombat-gate release --as NAME [-- PATH...]    # all of NAME's claims, or the named ones (exact paths)
wombat-gate claims  [--json]                  # claims and isolated worktrees of this repository
```

- Paths go through the same guard as `commit` (literal, inside the repository, not the root) and are stored repository-relative, so every worktree of a repository sees the same claims.
- Two paths overlap when they are equal or one is a directory above the other (`src` and `src/a/f.txt`). A session never conflicts with itself; claiming again under the same name widens the claim and makes the current process its owner.
- If any requested path overlaps a live claim of another session, nothing is claimed; stderr lists each pair, who holds it, since when and its owner process. Exit **7**.
- `release` with nothing to release exits 3. `--as` is an alias of `--session`; without either, `$WOMBAT_SESSION` is used; claim / release / isolate refuse to run without a name (exit 2).
- `commit` (and `commit -n`) prints `note:` lines when the repository has live claims: a path inside another session's claim (names the session), or, if you hold claims, a path outside them. It never blocks.

### Isolated worktrees

```sh
wombat-gate isolate --as NAME [--dir PARENT] [-- PATH...]   # from the target worktree
wombat-gate isolate --as NAME --done                         # after the branch is merged
```

- Creates branch `wombat/<NAME>` at the current HEAD and a worktree at `<PARENT>/<NAME>` (default parent: `<main worktree>.wombat`, beside the repository, or `$WOMBAT_ISOLATE_ROOT`). Characters not allowed in ref names become `-`. Running it again for the same name prints the existing worktree. With paths, they are claimed first; an overlap (exit 7) means no worktree is made.
- Refuses when the branch or the directory already exists without being registered for NAME, when run from a detached HEAD or an unborn branch.
- `--done` (and `integrate --done`) removes the worktree with `git worktree remove` (no `--force`, so git re-checks it is clean) and deletes the branch with `git update-ref -d` against the sha it just verified is an ancestor of the target branch. It stops on uncommitted or untracked files, a rebase/merge in progress, or an unmerged branch (exit 1), and refuses to run from inside the worktree it removes (exit 2). Ignored files in the worktree are removed with it and listed. The session's claims are released.
- Isolated worktrees are never removed automatically. `claims` shows each with its owner process and `[worktree missing]` if the directory is gone; `isolate --done` then just clears the entry (and the branch, if merged).

### Integrate without holding the queue (W1)

1. Take the queue lock; validate both worktrees; note the target branch and sha; release.
2. Without the lock: `git rebase` the source onto the noted sha; run the checks.
3. Take the queue lock; if the target branch, its sha and its operation state are unchanged and no dirty target path overlaps the source changes, `merge --ff-only`; release.
4. If the target sha moved, print `target moved during checks (...); rebasing again (attempt k of N)` and go back to 1. After N attempts (default 3) stop with exit 1; the target is not advanced and the message carries the original source sha for `reset --hard`.

Other sessions' commits proceed during step 2. The timing log records `attempts`, `retries` (rounds caused by a moving target) and `hold_s` (both short holds added together).

### Registry files

Beside the queue lock, in `$WOMBAT_LOCK_DIR`: `<repo>-<hash>.claims.json`, `<repo>-<hash>.isolates.json` and `<repo>-<hash>.registry.lock` (a short `flock` around each read-modify-write). Each entry records the session, path or branch, time, host, and owner pid + process start time. A claim whose owner (same host) has exited, or whose pid now belongs to another process, is removed the next time any `claim` / `release` / `claims` runs, with a `cleared stale claim` note.
