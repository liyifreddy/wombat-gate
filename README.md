# 🐨 wombat-gate

<p align="center">
  <img src="https://raw.githubusercontent.com/liyifreddy/wombat-gate/main/docs/img/wombat-gate-banner.jpg" width="100%"
       alt="wombat-gate banner illustration">
</p>

**One at a time through the burrow.** A commit queue for AI agents sharing one git
repository: they wait their turn, and each commits only its own files.

🌐 **English** · [Deutsch](https://github.com/liyifreddy/wombat-gate/blob/main/README.de.md) · [中文](https://github.com/liyifreddy/wombat-gate/blob/main/README.zh-CN.md)

[![PyPI](https://img.shields.io/pypi/v/wombat-gate)](https://pypi.org/project/wombat-gate/)

## 🚀 Quick start

```sh
pipx install wombat-gate

wombat-gate commit -m "fix parser" -- src/parser   # commit only these paths, in turn
wombat-gate run -- git push                        # push
wombat-gate who                                    # who is in the burrow
```

One file, Python ≥ 3.8, standard library only. Linux, macOS and WSL.

In Claude Code, install the plugin (CLI + guard hook + rules for the agent):

```
/plugin marketplace add liyifreddy/wombat-gate
/plugin install wombat-gate@wombat-gate
```

## 😩 The problem

Put a few Claude Code sessions (or any agents) in one checkout and this happens fast:

- 🧺 **Commits take other people's files.** `git add -A`, `git commit -a` or a bare
  `git commit` sweeps in whatever a neighbour has staged. It bit us twice in two days.
- 🥊 **Lock fights.** Every index write needs `.git/index.lock`; the second agent gets
  `index.lock: File exists`. In our self-test, 8 writers × 15 commits landed 1–10 of 120.
- 🐢 **Every commit checks the whole tree.** On our 22k-file repo on a WSL-mounted Windows
  drive, one commit took 30–70 s and a busy queue waited 6 minutes. When memory runs low,
  those floods of disk requests fail first and take the drive down with them.
- 💣 **Whole-tree commands.** Agents reach for `git stash`, `git reset --hard`,
  `git checkout -- .` and throw away each other's work.

<p align="center">
  <img src="https://raw.githubusercontent.com/liyifreddy/wombat-gate/main/docs/img/wombat-gate-before-after.jpg" width="100%"
       alt="Before: three robots crash into each other in the burrow and their crates break. After: the wombat at the entrance lets one robot in at a time, and it puts its crate on its own shelf while the others wait outside">
</p>
<p align="center"><sub>Before: everyone in the burrow at once. After: one at a time, each crate on its own shelf.</sub></p>

## ✨ What you get

- ✅ **Your paths, nothing else.** `wombat-gate commit -m MSG -- PATH...` commits exactly
  those paths. Whatever others staged stays put.
- ✅ **A queue, not errors.** Everyone waits for one lock and goes in turn. Self-test:
  120 of 120 commits land; median wait 0.14 s on an idle machine.
- ✅ **No whole-tree scan.** Only your paths are touched. That 22k-file repo went from
  30–70 s to 3 s on its first real commit.
- ✅ **A guard hook** that stops whole-tree git commands in Claude Code (tested on 197 commands).
- ✅ **Hands off other people's locks.** If another git process holds one, it waits and retries.
- ✅ **Cleans up after itself.** If a wombat-gate gets killed while holding `index.lock`, the next
  commit spots its own leftover and removes it. Anyone else's lock is only reported:
  `wombat-gate doctor` says how old it is, who has it open, and what to do.
- ✅ **A timing log**: queue wait, lock hold and every git step, one JSON line per commit.
- ✅ **One-line install** as a Claude Code plugin, with the hook and a skill that teaches
  the agent the rules.

## 🕳️ Why a wombat

When a wombat is chased, it dives into its burrow and plugs the hole with its bottom —
a hard plate of bone that no fox can bite through. One wombat per burrow; everyone else
waits outside. (Wombats also leave cube-shaped poo on rocks to say *mine*. We feel the
same about our directories.)

```
  agent A ──┐                                      ┌──▶ commit A's paths only
  agent B ──┼──▶ queue ──▶ take lock ──▶ write ────┤
  agent C ──┘    (wait)    (local disk)            └──▶ release ──▶ next in line
```

<p align="center">
  <img src="https://raw.githubusercontent.com/liyifreddy/wombat-gate/main/docs/img/wombat-gate-how-it-works-captioned.jpg" width="100%"
       alt="Four panels: robots queue at the burrow; one goes in with the wombat; inside it puts its crate on its own shelf; it comes out and the next one goes in">
</p>

1. **Wait in queue** — agents line up outside.
2. **Take the lock** — one goes in. The lock lives under `~/.local/state`, outside the
   repo, on a local disk (wombat-gate warns if it isn't).
3. **Commit only your own paths** — it puts down its own crate and nothing else.
4. **Release, next in line** — out it comes; the next one goes in.

<p align="center"><sub>Illustrations generated with Google Gemini and edited by the author.</sub></p>

## 🧭 Under the hood

- **No stuck locks.** If the holder dies, the kernel drops the lock. Nothing to clean up.
- **Path checks.** `.`, the repo root, globs and `:` pathspecs are refused, so nobody
  commits the whole tree by accident.
  A named directory with more than 200 changed files (`WOMBAT_MAX_DIR_FILES`) is refused
  too (a deleted directory counts, and a rename counts both ends, as in `--dry-run`).
  A human can pass `--confirm-large`; an agent (`CLAUDECODE` etc. set) cannot, as with
  `--allow-broad`, and uses `--expect-files N` with the count from a `--dry-run` review
  (plain `--dry-run` is refused too; use `--dry-run --expect-files N`). An empty path
  (an unset variable) is refused, and a path in another repository says which one it
  belongs to. `release --as NAME --` with nothing after `--` is refused instead of
  releasing everything.
- **Why it's fast.** Your paths are staged in a private copy of the index and grafted
  onto `HEAD`. The branch moves only if nobody else moved it, and git's own index lock is
  held the whole time. Every self-test run checks the result against plain `git commit`.
- **Status for your paths only**: `wombat-gate status -- PATH...`.
- **Human-only flags** (`--allow-broad`, `run --unsafe`) are refused inside agents.

The step-by-step version is in the [reference](REFERENCE.md).

## 🛠️ Usage

```sh
wombat-gate commit -m "parser: handle empty input" -- src/parser tests/test_parser.py
wombat-gate commit -n -m "..." -- src/parser   # dry run
wombat-gate commit -n -m "..." --paths-from list.txt   # paths from a file, one per line ('-' = stdin)
wombat-gate status -- src/parser               # status of your paths only
wombat-gate run -- git push                    # push, fetch, tag, log, ... (an allow-list)
wombat-gate who                                # who is in the burrow
wombat-gate log -n 50                          # recent timings (--stats: p50 / p95)
wombat-gate doctor                             # git lock files: in use, stale, or ours
wombat-gate claim --as agent-7 -- src/parser   # reserve your paths at start; overlaps are refused (exit 7)
wombat-gate claims                             # who reserved what, and the isolated worktrees
wombat-gate release --as agent-7               # hand the paths back when you are done
wombat-gate isolate --as agent-7               # your own worktree + branch beside the repo
wombat-gate integrate --as agent-7 --check 'make test' --done   # rebase, check, fast-forward, clean up
```

Set `WOMBAT_SESSION=agent-7` (or `--session` / `--as`) so `who` can tell you who is in there.

## 🔀 Three ways to work: which one to pick (0.9)

| Your situation | Use | What happens |
|---|---|---|
| Small edits, agents on different files, one shared checkout | `commit -- <paths>` only | Commits queue through one lock; each takes only its own paths. |
| Agents in parallel on **separate** parts of one checkout | `claim` at start, `release` at the end | The second agent to claim an overlapping path (same path, or a parent / child directory) is told at once who holds it and gets exit 7 — before anyone writes a line. `commit` notes paths outside your claims. |
| Agents in parallel on the **same** code | `isolate`, then `integrate --done` | Each agent gets its own worktree and branch beside the repo. Hand-in rebases onto the current target, runs your checks, fast-forwards, then removes the worktree and the merged branch. A conflict stops in that agent's worktree and lists the files. |

**Compared with "one worktree per agent"** (what OpenCode, Codex and similar tools offer): their worktrees keep agents apart while they work, and the collision shows up at merge time. wombat-gate adds three things:

1. **Overlap is reported at the start.** `claim` (and `isolate -- <paths>`) checks every live session's reservations across all worktrees of the repository, so two agents heading for the same directory find out before they start, not when merging.
2. **Hand-in is checked.** `integrate` rebases onto the target as it is *now*, runs the required checks, and fast-forwards only if the target has not moved since; if it has, it rebases and checks again (`--attempts`, default 3). The queue is held only for a moment at the start and at the fast-forward, so other agents keep committing during long checks.
3. **Clean-up is automatic and safe.** `--done` removes the worktree and deletes the branch only when the branch is merged and the worktree is clean; nothing is forced.

Reservations of a session whose agent process has exited are dropped the next time anyone looks; isolated worktrees are never dropped automatically (they may hold work) — `claims` marks their owner as gone.
Exit codes, settings and every refused command are in the [reference](REFERENCE.md).

## 🤖 With Claude Code

1. Install the plugin (see [Quick start](#-quick-start)). It brings the CLI, the guard hook
   and a skill with the rules.

2. Tell your sessions the rules, e.g. in `CLAUDE.md`:

   > Commit with `wombat-gate commit -m "..." -- <your paths>`; push with
   > `wombat-gate run -- git push`. No `git add -A`, `git commit -a` or `git stash`.

3. Mark Claude Code as an agent in `.claude/settings.json`, so the human-only flags
   (`--allow-broad`, `run --unsafe`) stay off: `{ "env": { "WOMBAT_NO_ESCAPES": "1" } }`.

Running many sessions? The [playbook](PLAYBOOK.md) covers naming, task cards, review
chains and unattended runs.

## ⚠️ Limits

- Only processes that use wombat-gate queue. Switch every agent over.
- The lock must be on a local disk. Windows-side git can't see a WSL lock.
- Commits get fast; `git status` and `git log` on a slow disk don't.
- Two agents changing the same file in one checkout: the first commit takes both changes.
  Give agents separate paths (`claim`), or separate worktrees (`isolate`).
- Claims are advisory: they warn and refuse overlapping claims, but do not stop a commit.
- One machine only.

The full list is in the [reference](REFERENCE.md#limits-in-full).

## ✅ Self-test

```sh
python3 selftest_wombat_gate.py               # 1–7 min depending on load, throw-away repos on a local disk
python3 selftest_wombat_gate.py --mutants     # 44 past bugs put back; each must turn a check red
bash hooks/selftest_guard.sh                  # 197 commands the guard must block or let through
python3 selftest_release.py                   # 0.8 regressions: deletions, renames, integrate (25)
python3 selftest_isolate.py                   # 0.9: claims, isolated worktrees, integrate without holding the queue, path guards (39)
python3 selftest_paths_from.py                # commit --paths-from: long lists, literal names, missing paths (12)
```

Every fast commit is compared with what plain `git commit` does on a copy of the repo.

## 📍 Status

- 0.9.2 — `commit --paths-from FILE` reads the paths from a file (`-` = stdin); lists of any length work, and the preview counts added / modified / deleted paths.
- 0.9.1 — refuses empty paths and large named directories, and says which repository an outside path belongs to.
- 0.9.0 — `claim` / `release` / `claims`, `isolate` worktrees with `integrate --done`, and `integrate` no longer holds the queue during rebase and checks.
- 0.8.0 — staged deletion/rename support, reviewed file counts, checked worktree integration and release checks. See [CHANGELOG](CHANGELOG.md).

- 0.7.0 — cleans up its own stale `index.lock`; `doctor`; timing p50 / p95.
- 0.6.2 — before / after picture, language switch.
- 0.6.1 — illustrated README, a tiny wombat in `--help`, pipx packaging, PyPI workflow.
- 0.6.0 — fast commits (private index + tree graft + compare-and-swap).

How it's built and why: [DESIGN.md](DESIGN.md).

## Related tools

Four small tools from the same workflow. Each works on its own.

- [wombat-gate](https://github.com/liyifreddy/wombat-gate) (this repo): queues Git commits from agents sharing one working tree, each commit limited to named paths.
- [dingo-pack](https://github.com/liyifreddy/dingo-pack): admits heavy jobs on one machine under memory limits and flags processes stuck in the kernel.
- [boobook-watch](https://github.com/liyifreddy/boobook-watch): keeps unattended GPU job chains on rented machines moving and says when one stops.
- [shepherd-dispatch](https://github.com/liyifreddy/shepherd-dispatch): runs several CLI coding agents in tmux from one operator agent, with an inbox and resume after restarts.

## 📄 License

MIT — see [LICENSE](LICENSE).

## Staged deletions, renames and reviewed counts (0.8)

Name both old and new paths for a rename, including when `git mv` or `git rm` has already staged the change. HEAD entries missing from the index are handled as deletions when the path is also absent on disk. A path still present on disk is staged from disk, as before.

```sh
wombat-gate commit -n --expect-files 2 -m 'rename notes' -- '旧目录/笔记.md' 'notes.md'
wombat-gate commit    --expect-files 2 -m 'rename notes' -- '旧目录/笔记.md' 'notes.md'
```

The preview shows one row per changed **path**, with both ends of a rename on separate rows. Filenames are JSON-quoted UTF-8, so embedded newlines cannot create extra rows. The summary `删 N / 改名 N / 改 N` means deleted paths excluding rename sources / rename pairs / other changed paths (including additions). A rename is two rows but one pair. The line above it, `新增 (added) N / 修改 (modified) N / 删除 (deleted) N; total=N`, counts plain paths: a rename is one added and one deleted. `--expect-files N` checks the count again under the queue lock and refuses mismatches (exit 2); use the number of explicitly named changed files for a move. Directories expand recursively, so use the expanded file count rather than the number of directory arguments. Without the flag, the original recursive commit API remains available. Other agents' staging stays outside the selected paths.

### Paths from a file

For a list too long for a command line (thousands of paths), put one path per line in a file; `-` reads stdin:

```sh
wombat-gate commit -n -m 'clean up notes' --paths-from list.txt                        # how many added / modified / deleted?
wombat-gate commit    -m 'clean up notes' --paths-from list.txt --expect-files 3527    # the same list, count checked
wombat-gate commit    -m 'clean up notes' --paths-from list.txt -- README.md           # plus paths on the command line
```

Lines are literal paths relative to the current directory: spaces, quotes, backslashes and non-ASCII names are taken as they are, with no unquoting (so write lists with `git -c core.quotePath=false` or `-z` converted to lines). Blank lines and lines starting with `#` are skipped; write `./#name` for such a file. A UTF-8 BOM and Windows line ends are accepted. If any path is neither on disk nor in `HEAD` (so not a deletion either), the whole list is refused with exit 2 and every such path is printed. The usual path rules apply; the 200-file limit looks only at directories in the list. `--allow-broad` cannot be combined with it.

## Integrate a worktree branch

From the **target** worktree, rebase the committed source branch onto the current target HEAD, run the named checks in the source worktree, then fast-forward:

```sh
wombat-gate integrate -n --rebase topic --check 'python3 tests/run_all.py'
wombat-gate integrate    --rebase topic --check 'python3 tests/run_all.py' --check 'python3 tests/regression.py'
wombat-gate integrate    --as agent-7   --check 'python3 tests/run_all.py' --done   # a worktree made by isolate
```

The source must already be checked out in a separate worktree and have no tracked changes or nonignored untracked files. At least one `--check` is required. Commands are split into argv without a shell: no pipes, redirection or shell expansion; `--check-timeout` defaults to 600 seconds per command. The repository's common queue is held twice, briefly: to validate and note the target, and to fast-forward once the target is confirmed unchanged. Rebase and checks run outside it, so other sessions keep committing; if the target moved meanwhile, integrate rebases and checks again, up to `--attempts` (default 3, or `WOMBAT_INTEGRATE_ATTEMPTS`). The target may have unrelated staged/unstaged work; overlapping tracked, untracked or ignored paths are refused. Ignored source files that target changes would overwrite are also refused. Checks must leave source HEAD and tracked/nonignored files unchanged.

Conflicts stop in the source worktree with the rebase state preserved; inspect it there and explicitly continue or abort before retrying. Failed checks leave the rebased source branch available and do not advance the target. Source branches containing merge commits require manual review. A target that keeps moving past the attempt limit, a target that switched branch, an in-progress operation or unsafe overlap stops integration. There is no automatic stash, force update or conflict resolution. Branches and worktrees are removed only by `--done` (or `isolate --done`), only for a worktree made by `isolate`, and only when its branch is merged and the worktree is clean; ignored files inside it (caches, build output) go with it. Only cooperating processes share the queue; ordinary Git processes still need coordination.

## Platforms and agents

| Platform | Claude Code | Codex | OpenCode |
|---|---|---|---|
| Linux | ✅ native Ubuntu 24.04 host (2026-12, Python 3.12, git 2.43): `isolate` → commit → `integrate --check --done`, two concurrent commits queued; CLI suite green on CI (Ubuntu, Python 3.8 / 3.13); the CLI does not depend on the agent | 🟡 same | 🟡 same |
| WSL2 | ✅ daily use since 2026-10 (commits, guard hook from the plugin) | ✅ 2026-11: a Codex session previewed and made a commit with `commit -n` / `commit` | ✅ 2026-10 and 2026-11: OpenCode sessions committed with `wombat-gate commit` |
| macOS | 🟡 CLI suite green on CI (macOS, Python 3.13); no real Mac | 🟡 same | 🟡 same |
| Windows (native) | ❌ needs fcntl/flock and POSIX signals; use WSL2 | ❌ | ❌ |

✅ tested (evidence) · 🟡 inferred (reason) · ❌ unsupported · ❔ not tested. “CI” means a GitHub-hosted runner, not a real machine of that kind.

All rows need Git with worktree and `merge/rebase --no-autostash` (validated locally with Git 2.43.0). A Windows Git process does not join the WSL lock: do not mix Windows Git writers with the WSL queue.

## Claude Code, Codex and OpenCode Go

The CLI works independently of a model/provider. These examples provide instructions plus explicit agent markers. Only the existing Claude Code plugin installs its guard hook; the Codex/OpenCode instructions are not a shell-enforcement hook.

**Claude Code:** install the plugin described above; add this project `.claude/settings.json` setting (merge it with existing settings), and put the commit rule in `CLAUDE.md`:

```json
{"env": {"WOMBAT_NO_ESCAPES": "1", "WOMBAT_SESSION": "claude-task"}}
```

```text
At start, claim your assigned paths with `wombat-gate claim --as <session> -- <paths>` and stop if it reports an overlap; release them when done. Commit only assigned files through wombat-gate. Preview a move with --expect-files N, name both old and new paths, and use the same count for the real commit. Stop if the file list differs. Integrate only a reviewed branch with the task's required --check commands. Ask before pushing or publishing when the task requires approval.
```

**Codex:** put that same rule in the repository's `AGENTS.md` ([official instructions guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md)). Start it with:

```sh
WOMBAT_NO_ESCAPES=1 WOMBAT_SESSION=codex-task codex
# Example command for the agent:
WOMBAT_NO_ESCAPES=1 wombat-gate commit -n --expect-files 1 -m 'fix parser' -- src/parser.py
```

**OpenCode Go:** Go is a provider plan; the local OpenCode CLI uses the same project `AGENTS.md` rule ([official rules guide](https://opencode.ai/docs/rules/)). Start your configured OpenCode client with:

```sh
WOMBAT_NO_ESCAPES=1 WOMBAT_SESSION=opencode-task opencode
# Example command for the agent:
WOMBAT_NO_ESCAPES=1 wombat-gate commit --expect-files 1 -m 'fix parser' -- src/parser.py
```

The shared [skill](skills/wombat-gate/SKILL.md) also describes the workflow. Agent instruction/configuration examples were checked against documentation; all three full interactive clients were **not** launched in this validation. CLI marker and path protections are exercised in self-tests.

Release setup and the diagnosed PyPI `invalid-publisher` failure: [publishing guide](docs/PUBLISHING.md). A maintainer must configure the matching Trusted Publisher; changing YAML alone cannot create it.
