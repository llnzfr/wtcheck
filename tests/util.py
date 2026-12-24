import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"

GITIGNORE = ".env*\nconfig/*.local\nsecrets/\n.worktreeinclude\n.worktrees/\n*.link\n*.log\n"


def run_cli(*args, cwd=None):
    env = dict(os.environ, PYTHONPATH=str(SRC))
    return subprocess.run(
        [sys.executable, "-m", "wtcheck", *args],
        capture_output=True,
        text=True,
        cwd=cwd or SRC.parent,
        env=env,
        encoding="utf-8",
        errors="replace",
    )


def git(cwd, *args):
    proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed in {cwd}: {proc.stderr}")
    return proc.stdout


def init_repo(main: Path) -> None:
    main.mkdir(parents=True, exist_ok=True)
    git(main, "init", "-q", "-b", "main")
    git(main, "config", "user.email", "t@example.com")
    git(main, "config", "user.name", "Tester")
    git(main, "config", "commit.gpgsign", "false")
    (main / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    (main / "README.md").write_text("# demo\n", encoding="utf-8")
    git(main, "add", ".gitignore", "README.md")
    git(main, "commit", "-q", "-m", "init")


def add_worktree(main: Path, wt: Path, branch: str) -> Path:
    wt.parent.mkdir(parents=True, exist_ok=True)
    git(main, "worktree", "add", "-q", str(wt), "-b", branch)
    return wt
