<p align="center">
  <img src="assets/banner.svg" alt="wtcheck banner" width="100%">
</p>

<h1 align="center">wtcheck</h1>

<p align="center">
  <a href="https://github.com/llnzfr/wtcheck/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/llnzfr/wtcheck/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green">
  <img alt="Dependencies: none" src="https://img.shields.io/badge/dependencies-none-brightgreen">
  <a href="https://github.com/llnzfr/wtcheck/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/llnzfr/wtcheck?style=flat&logo=github"></a>
  <a href="https://7owy.fun"><img alt="Support on 7owy.fun" src="https://img.shields.io/badge/%E2%98%95_support-7owy.fun-ff6f91"></a>
</p>

`wtcheck` is a zero-dependency Python CLI that copies git-ignored files you need
in a linked `git worktree` (`.env`, local config, certificates) from the main
checkout. Matching is done by git itself, so `.gitignore` syntax and last-match
negation behave exactly like git.

```console
$ wtcheck ../my-worktree --pattern ".env" --pattern "config/*.local" --copy
copied .env
copied config/app.local
wtcheck: matched=2 copied=2 would_copy=0 skipped=0 errors=0 warnings=0
```

## Install

```bash
pip install git+https://github.com/llnzfr/wtcheck
# or
pipx install git+https://github.com/llnzfr/wtcheck
```

Python 3.11 or newer, standard library only. Git must be in `PATH`.

## Usage

```text
usage: wtcheck [DEST] [--pattern GLOB]... [--main DIR] [--copy] [--force] [--dry-run] [--json] [--quiet]
```

- `DEST` (default `.`) is a directory inside the linked worktree. If it is not
  inside git, or inside the main checkout, or a bare repository, `wtcheck` exits 2.
  The worktree root is `git rev-parse --show-toplevel`.
- The main checkout is the parent of the common git dir
  (`git rev-parse --git-common-dir`), or `--main DIR`. It must be the root of a
  non-bare checkout of the same repository; a bare repository, a directory of
  another repository or a non-root directory is exit 2.
- Patterns come from repeated `--pattern GLOB` values; without them, from
  `.worktreeinclude` at the main checkout root, falling back to
  `.worktreeinclude` at the worktree root. `--pattern` overrides the file.
  No patterns anywhere, or a pattern file with only comments and blank lines,
  is exit 2.
- Without `--copy`, `wtcheck` only reports (`would-copy`). `--copy` copies;
  files that already exist in the worktree are skipped unless `--force`.
  `--dry-run` never writes, even with `--copy` and `--force`.

## How matching works

`wtcheck` never parses `.gitignore` and never implements a glob matcher. It
writes the patterns to a temporary exclude file and runs, in the main checkout:

```text
git ls-files -z --others --ignored --exclude-from=<patterns>
```

So:

- only untracked files are candidates (tracked files are already in the worktree);
- patterns use gitignore syntax, relative to the main checkout root, with
  last-match-wins negation (`*.env` then `!.env.example` excludes `.env.example`);
- `.gitignore`, `.git/info/exclude` and your global excludes are **not** read as
  pattern sources for this run; `.gitignore` is never a source of what to copy;
- entries that are directories (an embedded repository shows as `dir/`) are
  skipped, and gitlinks (`160000` entries in the index) and anything under them
  are skipped.

## Symlinks and nested worktrees

- A matched symlink is copied **as a symlink** with the same target. Its target
  is never read or followed.
- A dangling symlink, or a symlink with an absolute target, adds a warning
  (`dangling symlink`, `absolute symlink target`) to the entry, is listed in
  JSON, and makes the exit code 1.
- If the worktree is nested inside the main checkout (for example
  `main/.worktrees/feature`), matched paths inside that worktree subtree are
  excluded so a file is never copied onto itself.

## Output and exit codes

Text lines: `copied PATH`, `would-copy PATH`, `skipped PATH (reason)`,
`error PATH (reason)`, plus `  warning: PATH: ...` for symlink warnings, and a
summary line. With `--json`, one JSON document on stdout:

```json
{
  "worktree": "/abs/wt",
  "main": "/abs/main",
  "patterns": {"source": "argument", "count": 1},
  "copy": true,
  "dry_run": false,
  "matched": 1,
  "copied": 1,
  "would_copy": 0,
  "skipped": 0,
  "errors": 0,
  "warnings": 0,
  "entries": [
    {"path": ".env", "action": "copied", "symlink": false, "reason": "", "warnings": []}
  ]
}
```

`patterns.source` is `argument`, `file:main` or `file:worktree`. `--quiet`
prints nothing on stdout (errors still go to stderr), with or without `--json`.

Exit codes: `0` no findings; `1` at least one skipped file, copy error or
symlink warning; `2` usage or environment error.

## Limitations

- Only untracked, ignored files are matched: a tracked file is never copied, even
  if a pattern matches its name.
- `--copy` copies regular files and symlinks; directories are created as needed.
  Permissions and timestamps of regular files are kept (`shutil.copy2`).
- Windows symlink creation needs the usual privilege or Developer Mode; a
  failure is reported as an `error` entry (exit 1).

## Development

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## License

MIT

## Support this project

If this tool saves you time, you can support its development with crypto:

| Coin | Address |
| --- | --- |
| Bitcoin (BTC) | `bc1qnj5js9852vjmumhcdaha4mnhc7xts35s72cgwj` |
| Ethereum (ETH and EVM chains) | `0x4d294f2d6Aa0561c57BaBF7Bb232F51cC478Ccbe` |
| Solana (SOL) | `2td52UovFixDkG745QpEkVZaACpBnH1EdDWKej9oihLy` |

More about me at [7owy.fun](https://7owy.fun) · GitHub [@llnzfr](https://github.com/llnzfr).
