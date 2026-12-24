"""Locate the linked worktree and its main checkout, match ignored files with git, copy them."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


class WtcheckError(Exception):
    """Usage or environment error (exit code 2)."""


def _git(cwd: Path | str, *args: str) -> bytes:
    try:
        proc = subprocess.run(["git", "-C", os.fspath(cwd), *args], capture_output=True)
    except FileNotFoundError as exc:
        raise WtcheckError("git not found in PATH") from exc
    if proc.returncode != 0:
        lines = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        detail = lines[-1] if lines else f"exit {proc.returncode}"
        raise WtcheckError(f"git {' '.join(args)} failed: {detail}")
    return proc.stdout


def _git_text(cwd: Path | str, *args: str) -> str:
    return _git(cwd, *args).decode("utf-8", "replace").strip()


def _real(path: Path | str) -> Path:
    return Path(os.path.realpath(os.fspath(path)))


def _same_path(a: Path | str, b: Path | str) -> bool:
    return os.path.normcase(os.fspath(_real(a))) == os.path.normcase(os.fspath(_real(b)))


def _common_dir(repo_root: Path) -> Path:
    raw = _git_text(repo_root, "rev-parse", "--git-common-dir")
    path = Path(raw)
    if not path.is_absolute():
        path = repo_root / path
    return _real(path)


def find_worktree(dest: Path) -> tuple[Path, Path]:
    """Return (worktree_root, common_git_dir); DEST must be inside a linked worktree."""
    if not dest.exists():
        raise WtcheckError(f"directory not found: {dest}")
    if not dest.is_dir():
        raise WtcheckError(f"not a directory: {dest}")
    try:
        top = _git_text(dest, "rev-parse", "--show-toplevel")
    except WtcheckError as exc:
        raise WtcheckError(f"{dest} is not inside a git working tree ({exc})") from exc
    root = _real(top)
    if _git_text(root, "rev-parse", "--is-bare-repository") == "true":
        raise WtcheckError(f"{root} is a bare repository")
    git_dir = _real(_git_text(root, "rev-parse", "--absolute-git-dir"))
    common = _common_dir(root)
    if _same_path(git_dir, common):
        raise WtcheckError(f"{root} is the main checkout, not a linked worktree (create one with: git worktree add ../<name>)")
    return root, common


def _check_checkout(candidate: Path, common: Path, label: str) -> Path:
    if not candidate.is_dir():
        raise WtcheckError(f"{label}: directory not found: {candidate}")
    try:
        bare = _git_text(candidate, "rev-parse", "--is-bare-repository")
    except WtcheckError as exc:
        raise WtcheckError(f"{label}: not a git repository: {candidate}") from exc
    if bare == "true":
        raise WtcheckError(f"{label}: {candidate} is a bare repository, not a checkout")
    top = _real(_git_text(candidate, "rev-parse", "--show-toplevel"))
    if not _same_path(top, candidate):
        raise WtcheckError(f"{label}: {candidate} is not the root of a checkout (the root is {top})")
    if not _same_path(_common_dir(top), common):
        raise WtcheckError(f"{label}: {candidate} belongs to a different repository")
    return _real(candidate)


def find_main(worktree: Path, common: Path, explicit: str | None) -> Path:
    """Main checkout: --main DIR, else the parent of the common git dir."""
    del worktree
    if explicit is not None:
        return _check_checkout(Path(explicit), common, "--main")
    candidate = common.parent
    try:
        return _check_checkout(candidate, common, "main checkout")
    except WtcheckError as exc:
        raise WtcheckError(f"{exc}; pass --main DIR") from exc


@dataclass
class Entry:
    path: str
    action: str  # copied | would-copy | skipped | error
    symlink: bool = False
    reason: str = ""
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "path": self.path,
            "action": self.action,
            "symlink": self.symlink,
            "reason": self.reason,
            "warnings": self.warnings,
        }


def collect_patterns(main: Path, worktree: Path, cli_patterns: list[str]) -> tuple[list[str], str]:
    """Patterns from --pattern, else .worktreeinclude at main root, else at the worktree root."""
    if cli_patterns:
        if any(not pattern.strip() for pattern in cli_patterns):
            raise WtcheckError("empty --pattern")
        return list(cli_patterns), "argument"
    for source, folder in (("file:main", main), ("file:worktree", worktree)):
        path = folder / ".worktreeinclude"
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise WtcheckError(f"cannot read {path}: {exc}") from exc
            lines = [line[:-1] if line.endswith("\r") else line for line in text.split("\n")]
            if not any(line.strip() and not line.lstrip().startswith("#") for line in lines):
                raise WtcheckError(f"{path} contains no patterns")
            return lines, source
    raise WtcheckError("no patterns: pass --pattern GLOB or add .worktreeinclude in the main checkout or the worktree")


def active_patterns(patterns: list[str]) -> list[str]:
    return [line for line in patterns if line.strip() and not line.lstrip().startswith("#")]


def _gitlinks(main: Path) -> set[str]:
    out = _git(main, "ls-files", "-z", "--stage")
    links: set[str] = set()
    for entry in out.split(b"\0"):
        if entry.startswith(b"160000 "):
            _, _, path = entry.partition(b"\t")
            if path:
                links.add(os.fsdecode(path))
    return links


def match_ignored(main: Path, patterns: list[str]) -> list[str]:
    """Untracked files in main ignored by PATTERNS, as matched by git itself."""
    handle, exclude_file = tempfile.mkstemp(prefix="wtcheck-", suffix=".patterns")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as fh:
            for line in patterns:
                fh.write(line + "\n")
        out = _git(main, "ls-files", "-z", "--others", "--ignored", f"--exclude-from={exclude_file}")
    finally:
        try:
            os.unlink(exclude_file)
        except OSError:
            pass
    links = _gitlinks(main)
    paths: list[str] = []
    for raw in out.split(b"\0"):
        if not raw:
            continue
        path = os.fsdecode(raw)
        if path.endswith("/"):
            continue  # untracked directory (for example an embedded repository)
        if any(path == link or path.startswith(link + "/") for link in links):
            continue
        if _inside_nested_repository(main, path):
            continue
        paths.append(path)
    return sorted(set(paths))


def _inside_nested_repository(main: Path, rel: str) -> bool:
    """True when a parent directory of REL inside main has its own .git entry."""
    current = main
    for part in rel.split("/")[:-1]:
        current = current / part
        if (current / ".git").exists():
            return True
    return False


def _relative_inside(child: Path, parent: Path) -> str | None:
    """POSIX-style path of child under parent, or None when child is not inside parent."""
    try:
        rel = _real(child).relative_to(_real(parent))
        return rel.as_posix()
    except ValueError:
        c = os.path.normcase(os.fspath(_real(child)))
        p = os.path.normcase(os.fspath(_real(parent))).rstrip("\\/")
        if c.startswith(p + os.sep):
            return c[len(p) + 1 :].replace("\\", "/")
        return None


def _same_or_under(path: str, prefix: str) -> bool:
    a = os.path.normcase(path)
    b = os.path.normcase(prefix)
    return a == b or a.startswith(b + "/")


def apply(main: Path, worktree: Path, matched: list[str], copy: bool, force: bool, dry_run: bool) -> list[Entry]:
    entries: list[Entry] = []
    nested = _relative_inside(worktree, main)
    for rel in matched:
        if nested and nested != "." and _same_or_under(rel, nested):
            continue
        src = main / rel
        dst = worktree / rel
        is_link = src.is_symlink()
        warnings: list[str] = []
        if is_link:
            target = os.readlink(src)
            if os.path.isabs(target):
                warnings.append("absolute symlink target")
            if not os.path.exists(src):
                warnings.append("dangling symlink")
        if not os.path.lexists(src):
            entries.append(Entry(rel, "error", is_link, "source disappeared", warnings))
            continue
        if os.path.lexists(dst) and not force:
            entries.append(Entry(rel, "skipped", is_link, "exists in worktree; use --force to overwrite", warnings))
            continue
        if dry_run or not copy:
            entries.append(Entry(rel, "would-copy", is_link, "", warnings))
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(dst):
                if dst.is_symlink() or dst.is_file():
                    dst.unlink()
                elif dst.is_dir():
                    raise OSError("destination is a directory")
            if is_link:
                os.symlink(os.readlink(src), dst)
            else:
                shutil.copy2(src, dst, follow_symlinks=False)
            entries.append(Entry(rel, "copied", is_link, "", warnings))
        except OSError as exc:
            entries.append(Entry(rel, "error", is_link, f"copy failed: {exc}", warnings))
    return entries
