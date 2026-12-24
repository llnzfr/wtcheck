"""Command line interface for wtcheck."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from . import core
from .core import WtcheckError

USAGE = "usage: wtcheck [DEST] [--pattern GLOB]... [--main DIR] [--copy] [--force] [--dry-run] [--json] [--quiet]"

HELP = f"""{USAGE}

Copy git-ignored files into a linked git worktree. DEST (default: .) is inside
the linked worktree; the main checkout is the parent of its common git dir,
or --main DIR.

  --pattern GLOB   gitignore-syntax pattern (repeatable); overrides the pattern file
  --main DIR       main checkout to copy from
  --copy           copy the matched files (default: report only)
  --force          overwrite files that already exist in the worktree (with --copy)
  --dry-run        report without copying, even with --copy
  --json           print one JSON document on stdout
  --quiet          no stdout output (errors still go to stderr)
  --version, -h

Pattern source: --pattern, else .worktreeinclude at the main root, else at the
worktree root. Exit codes: 0 no findings, 1 skipped files, errors or symlink
warnings, 2 usage or environment error."""


class UsageError(Exception):
    pass


@dataclass
class Options:
    dest: str = "."
    patterns: list[str] = field(default_factory=list)
    main: str | None = None
    copy: bool = False
    force: bool = False
    dry_run: bool = False
    json_out: bool = False
    quiet: bool = False
    show_help: bool = False
    show_version: bool = False


def parse_args(argv: list[str]) -> Options:
    opts = Options()
    have_dest = False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--pattern":
            if i + 1 >= len(argv):
                raise UsageError("--pattern needs a GLOB")
            opts.patterns.append(argv[i + 1])
            i += 2
        elif arg.startswith("--pattern="):
            opts.patterns.append(arg.split("=", 1)[1])
            i += 1
        elif arg == "--main":
            if i + 1 >= len(argv):
                raise UsageError("--main needs a DIR")
            opts.main = argv[i + 1]
            i += 2
        elif arg.startswith("--main="):
            opts.main = arg.split("=", 1)[1]
            i += 1
        elif arg == "--copy":
            opts.copy = True
            i += 1
        elif arg == "--force":
            opts.force = True
            i += 1
        elif arg == "--dry-run":
            opts.dry_run = True
            i += 1
        elif arg == "--json":
            opts.json_out = True
            i += 1
        elif arg == "--quiet":
            opts.quiet = True
            i += 1
        elif arg in ("-h", "--help"):
            opts.show_help = True
            i += 1
        elif arg == "--version":
            opts.show_version = True
            i += 1
        elif arg.startswith("-") and arg != "-":
            raise UsageError(f"unknown option {arg}")
        else:
            if have_dest:
                raise UsageError(f"unexpected argument {arg}")
            opts.dest = arg
            have_dest = True
            i += 1
    if opts.force and not opts.copy:
        raise UsageError("--force requires --copy")
    return opts


def _text_report(opts: Options, worktree: Path, main: Path, entries: list[core.Entry], pattern_info: dict) -> None:
    if not opts.quiet:
        for entry in entries:
            line = f"{entry.action} {entry.path}"
            if entry.reason:
                line += f" ({entry.reason})"
            if entry.symlink:
                line += " [symlink]"
            print(line)
            for warning in entry.warnings:
                print(f"  warning: {entry.path}: {warning}")
    if opts.quiet:
        return
    counts = _counts(entries)
    summary = (
        f"wtcheck: matched={len(entries)} copied={counts['copied']} would_copy={counts['would-copy']} "
        f"skipped={counts['skipped']} errors={counts['error']} warnings={counts['warnings']}"
    )
    print(summary)
    del worktree, main, pattern_info


def _counts(entries: list[core.Entry]) -> dict:
    return {
        "copied": sum(1 for e in entries if e.action == "copied"),
        "would-copy": sum(1 for e in entries if e.action == "would-copy"),
        "skipped": sum(1 for e in entries if e.action == "skipped"),
        "error": sum(1 for e in entries if e.action == "error"),
        "warnings": sum(len(e.warnings) for e in entries),
    }


def emit(opts: Options, worktree: Path, main: Path, entries: list[core.Entry], patterns: list[str], source: str) -> int:
    counts = _counts(entries)
    findings = counts["skipped"] + counts["error"] + counts["warnings"]
    code = 1 if findings else 0
    if opts.quiet:
        return code
    if opts.json_out:
        document = {
            "worktree": str(worktree),
            "main": str(main),
            "patterns": {"source": source, "count": len(core.active_patterns(patterns))},
            "copy": opts.copy,
            "dry_run": opts.dry_run,
            "matched": len(entries),
            "copied": counts["copied"],
            "would_copy": counts["would-copy"],
            "skipped": counts["skipped"],
            "errors": counts["error"],
            "warnings": counts["warnings"],
            "entries": [entry.as_dict() for entry in entries],
        }
        print(json.dumps(document))
        return code
    for entry in entries:
        line = f"{entry.action} {entry.path}"
        if entry.reason:
            line += f" ({entry.reason})"
        if entry.symlink:
            line += " [symlink]"
        print(line)
        for warning in entry.warnings:
            print(f"  warning: {entry.path}: {warning}")
    print(
        f"wtcheck: matched={len(entries)} copied={counts['copied']} would_copy={counts['would-copy']} "
        f"skipped={counts['skipped']} errors={counts['error']} warnings={counts['warnings']}"
    )
    return code


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        opts = parse_args(argv)
    except UsageError as exc:
        print(f"wtcheck: {exc}\n{USAGE}", file=sys.stderr)
        return 2
    if opts.show_help:
        print(HELP)
        return 0
    if opts.show_version:
        print(f"wtcheck {__version__}")
        return 0
    try:
        worktree, common = core.find_worktree(Path(opts.dest))
        main = core.find_main(worktree, common, opts.main)
        patterns, source = core.collect_patterns(main, worktree, opts.patterns)
        matched = core.match_ignored(main, patterns)
        entries = core.apply(main, worktree, matched, copy=opts.copy, force=opts.force, dry_run=opts.dry_run)
    except WtcheckError as exc:
        print(f"wtcheck: {exc}", file=sys.stderr)
        return 2
    return emit(opts, worktree, main, entries, patterns, source)
