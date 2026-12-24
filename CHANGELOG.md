# Changelog

## 0.1.0 - 2026-12-24

First release.

- `wtcheck [DEST] [--pattern GLOB]... [--main DIR] [--copy] [--force]
  [--dry-run] [--json] [--quiet]`: copy git-ignored files into a linked git
  worktree, with matching delegated to `git ls-files --others --ignored
  --exclude-from=<patterns>`.
- Main checkout from the common git dir parent or `--main` (validated: root of a
  non-bare checkout of the same repository).
- Patterns from `--pattern`, else `.worktreeinclude` at the main root, else at
  the worktree root.
- Symlinks are matched and copied as symlinks, never followed; dangling and
  absolute targets are warnings listed in the JSON output.
- Embedded repositories, gitlinks and the nested destination worktree subtree
  are skipped.
- Existing files are skipped unless `--force` (with `--copy`); `--dry-run`
  never writes. Exit codes 0 (clean), 1 (skipped, errors, symlink warnings),
  2 (usage or environment error).
- Zero dependencies, Python 3.11+; CI on Ubuntu and Windows with Python 3.11
  and 3.14.
