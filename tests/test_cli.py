import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from util import add_worktree, git, init_repo, run_cli


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wtcheck-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.main = self.tmp / "main"
        init_repo(self.main)
        self.wt = add_worktree(self.main, self.tmp / "wt", "feature")
        (self.main / ".env").write_text("SECRET=1\n", encoding="utf-8")
        (self.main / ".env.local").write_text("LOCAL=1\n", encoding="utf-8")
        (self.main / ".env.keep").write_text("KEEP=1\n", encoding="utf-8")
        (self.main / "config").mkdir()
        (self.main / "config" / "app.local").write_text("cfg: 1\n", encoding="utf-8")
        (self.main / "secrets").mkdir()
        (self.main / "secrets" / "token").write_text("tok\n", encoding="utf-8")

    def run_wt(self, *args):
        return run_cli(*args, str(self.wt)) if args and args[-1].startswith("--") is False else run_cli(*args)


class DiscoveryTests(Base):
    def test_not_a_repository(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        proc = run_cli(str(empty), "--pattern", ".env")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not inside a git working tree", proc.stderr)

    def test_missing_directory(self):
        proc = run_cli(str(self.tmp / "nope"), "--pattern", ".env")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("directory not found", proc.stderr)

    def test_main_checkout_is_rejected(self):
        proc = run_cli(str(self.main), "--pattern", ".env")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not a linked worktree", proc.stderr)

    def test_no_patterns_is_an_error(self):
        proc = run_cli(str(self.wt))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no patterns", proc.stderr)

    def test_subdirectory_of_worktree_is_accepted(self):
        sub = self.wt / "sub"
        sub.mkdir()
        proc = run_cli(str(sub), "--pattern", ".env", "--copy")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((self.wt / ".env").read_text(encoding="utf-8"), "SECRET=1\n")


class CopyTests(Base):
    def test_single_pattern_report_only_by_default(self):
        proc = run_cli(str(self.wt), "--pattern", ".env")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("would-copy .env", proc.stdout)
        self.assertFalse((self.wt / ".env").exists())

    def test_copy_single_file(self):
        proc = run_cli(str(self.wt), "--pattern", ".env", "--copy")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("copied .env", proc.stdout)
        self.assertEqual((self.wt / ".env").read_text(encoding="utf-8"), "SECRET=1\n")

    def test_copy_multiple_patterns_and_create_directories(self):
        proc = run_cli(str(self.wt), "--pattern", ".env", "--pattern", "config/*.local", "--copy", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual([e["path"] for e in doc["entries"]], [".env", "config/app.local"])
        self.assertEqual((self.wt / "config" / "app.local").read_text(encoding="utf-8"), "cfg: 1\n")
        self.assertEqual(doc["copied"], 2)
        self.assertEqual(doc["patterns"], {"source": "argument", "count": 2})

    def test_negation_excludes_later(self):
        proc = run_cli(str(self.wt), "--pattern", ".env*", "--pattern", "!.env.keep", "--copy", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual([e["path"] for e in doc["entries"]], [".env", ".env.local"])
        self.assertFalse((self.wt / ".env.keep").exists())

    def test_tracked_files_are_not_copied(self):
        proc = run_cli(str(self.wt), "--pattern", "*.md", "--copy", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["matched"], 0)
        self.assertEqual(doc["entries"], [])

    def test_unmatched_pattern_reports_nothing(self):
        proc = run_cli(str(self.wt), "--pattern", "does-not-exist.*", "--copy")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("matched=0", proc.stdout)

    def test_embedded_repository_directory_is_skipped(self):
        nested = self.main / "other-repo"
        (nested / ".git").mkdir(parents=True)
        (nested / "data.bin").write_bytes(b"\x00\x01")
        proc = run_cli(str(self.wt), "--pattern", "other-repo/", "--copy", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["entries"], [])
        self.assertFalse((self.wt / "other-repo").exists())

    def test_quiet_json_prints_nothing(self):
        proc = run_cli(str(self.wt), "--pattern", ".env", "--copy", "--json", "--quiet")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertTrue((self.wt / ".env").exists())


class PatternFileTests(Base):
    def test_worktreeinclude_in_main(self):
        (self.main / ".worktreeinclude").write_text(".env\nconfig/*.local\n", encoding="utf-8")
        proc = run_cli(str(self.wt), "--copy", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["patterns"]["source"], "file:main")
        self.assertEqual([e["path"] for e in doc["entries"]], [".env", "config/app.local"])

    def test_worktreeinclude_in_worktree_fallback(self):
        (self.wt / ".worktreeinclude").write_text(".env\n", encoding="utf-8")
        proc = run_cli(str(self.wt), "--copy", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["patterns"]["source"], "file:worktree")
        self.assertEqual([e["path"] for e in doc["entries"]], [".env"])

    def test_empty_worktreeinclude_is_an_error(self):
        (self.main / ".worktreeinclude").write_text("# nothing here\n\n", encoding="utf-8")
        proc = run_cli(str(self.wt))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("contains no patterns", proc.stderr)

    def test_cli_patterns_override_the_file(self):
        (self.main / ".worktreeinclude").write_text(".env\n", encoding="utf-8")
        proc = run_cli(str(self.wt), "--pattern", "config/*.local", "--copy", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["patterns"]["source"], "argument")
        self.assertEqual([e["path"] for e in doc["entries"]], ["config/app.local"])

    def test_main_override_uses_another_checkout(self):
        other = add_worktree(self.main, self.tmp / "other", "source")
        (other / ".env").write_text("FROM-OTHER\n", encoding="utf-8")
        proc = run_cli(str(self.wt), "--pattern", ".env", "--main", str(other), "--copy", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(Path(doc["main"]), Path(os.path.realpath(other)))
        self.assertEqual((self.wt / ".env").read_text(encoding="utf-8"), "FROM-OTHER\n")

    def test_main_from_another_repository_is_rejected(self):
        other = self.tmp / "other-repo"
        init_repo(other)
        proc = run_cli(str(self.wt), "--pattern", ".env", "--main", str(other))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("different repository", proc.stderr)


class ExistingFileTests(Base):
    def test_existing_file_is_skipped_without_force(self):
        (self.wt / ".env").write_text("OLD\n", encoding="utf-8")
        proc = run_cli(str(self.wt), "--pattern", ".env", "--copy")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("skipped .env (exists in worktree; use --force to overwrite)", proc.stdout)
        self.assertEqual((self.wt / ".env").read_text(encoding="utf-8"), "OLD\n")

    def test_force_overwrites(self):
        (self.wt / ".env").write_text("OLD\n", encoding="utf-8")
        proc = run_cli(str(self.wt), "--pattern", ".env", "--copy", "--force")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("copied .env", proc.stdout)
        self.assertEqual((self.wt / ".env").read_text(encoding="utf-8"), "SECRET=1\n")

    def test_dry_run_with_force_does_not_write(self):
        (self.wt / ".env").write_text("OLD\n", encoding="utf-8")
        proc = run_cli(str(self.wt), "--pattern", ".env", "--copy", "--force", "--dry-run", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["entries"][0]["action"], "would-copy")
        self.assertEqual((self.wt / ".env").read_text(encoding="utf-8"), "OLD\n")

    def test_force_without_copy_is_a_usage_error(self):
        proc = run_cli(str(self.wt), "--pattern", ".env", "--force")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--force requires --copy", proc.stderr)


class SymlinkTests(Base):
    def _symlink(self, target, link):
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"symlinks are not available here: {exc}")

    def test_symlinks_are_preserved_not_followed(self):
        self._symlink(".env", self.main / "rel.link")
        self._symlink(str(self.main / ".env"), self.main / "abs.link")
        self._symlink("missing-target", self.main / "dangling.link")
        proc = run_cli(str(self.wt), "--pattern", "*.link", "--copy", "--json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        doc = json.loads(proc.stdout)
        by_path = {e["path"]: e for e in doc["entries"]}
        self.assertEqual(set(by_path), {"rel.link", "abs.link", "dangling.link"})
        for entry in doc["entries"]:
            self.assertTrue(entry["symlink"])
            self.assertEqual(entry["action"], "copied")
        self.assertEqual(os.readlink(self.wt / "rel.link"), ".env")
        self.assertTrue(os.path.islink(self.wt / "rel.link"))
        self.assertEqual(by_path["abs.link"]["warnings"], ["absolute symlink target"])
        self.assertEqual(by_path["dangling.link"]["warnings"], ["dangling symlink"])
        self.assertEqual(by_path["rel.link"]["warnings"], [])
        self.assertFalse((self.wt / ".env").exists())


class NestedWorktreeTests(Base):
    def test_nested_worktree_subtree_is_excluded(self):
        nested = add_worktree(self.main, self.main / ".worktrees" / "nested", "nested")
        (self.main / "app.log").write_text("log\n", encoding="utf-8")
        (nested / "extra.log").write_text("nested log\n", encoding="utf-8")
        proc = run_cli(str(nested), "--pattern", "*.log", "--copy", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual([e["path"] for e in doc["entries"]], ["app.log"])
        self.assertEqual((nested / "app.log").read_text(encoding="utf-8"), "log\n")
        self.assertEqual((nested / "extra.log").read_text(encoding="utf-8"), "nested log\n")


class UsageTests(Base):
    def test_unknown_option(self):
        proc = run_cli("--bogus")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unknown option", proc.stderr)

    def test_second_positional(self):
        proc = run_cli("a", "b")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unexpected argument", proc.stderr)

    def test_pattern_without_value(self):
        proc = run_cli("--pattern")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--pattern needs a GLOB", proc.stderr)

    def test_version_and_help(self):
        self.assertEqual(run_cli("--version").stdout.strip(), "wtcheck 0.1.0")
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("usage: wtcheck", proc.stdout)


if __name__ == "__main__":
    unittest.main()
