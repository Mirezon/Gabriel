import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location(
    "update_git_tested", Path(__file__).resolve().parents[1] / "elys" / "update_git.py"
)
update = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = update
SPEC.loader.exec_module(update)


class GitUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.remote = base / "remote.git"
        self.seed = base / "seed"
        self.root = base / "checkout"
        self.git(base, "init", "--bare", str(self.remote))
        self.git(base, "init", "-b", "main", str(self.seed))
        self.configure(self.seed)
        self.commit(self.seed, "1.2.0")
        self.git(self.seed, "remote", "add", "origin", str(self.remote))
        self.git(self.seed, "push", "-u", "origin", "main")
        self.git(base, "clone", "-b", "main", str(self.remote), str(self.root))
        self.configure(self.root)
        self.origins = patch.object(update, "ORIGINS", {str(self.remote)})
        self.origins.start()
        self.addCleanup(self.origins.stop)

    def git(self, cwd, *args):
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.check_output(
            ["git", *args], cwd=cwd, env=env, stderr=subprocess.PIPE, text=True
        ).strip()

    def configure(self, repo):
        self.git(repo, "config", "user.name", "Test")
        self.git(repo, "config", "user.email", "test@example.invalid")

    def commit(self, repo, version):
        (repo / "version.txt").write_text(version, encoding="utf-8")
        (repo / "elys").mkdir(exist_ok=True)
        parts = version.split(".")
        value = repr(tuple(map(int, parts))) if all(p.isdigit() for p in parts) else "(1, 2, 0)"
        (repo / "elys" / "version.py").write_text("__version__ = " + value, encoding="utf-8")
        self.git(repo, "add", "version.txt", "elys/version.py")
        self.git(repo, "commit", "-m", version)

    def advance(self, version):
        self.commit(self.seed, version)
        self.git(self.seed, "push", "origin", "main")

    def test_preview_and_fast_forward(self):
        self.advance("1.2.1")
        p = update.preview(self.root)
        self.assertEqual(p.branch, "main")
        self.assertEqual(p.count, 1)
        self.assertFalse(p.dirty)
        update.apply(self.root, p.branch, p.current, p.target)
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), p.target)

    def test_dirty_checkout_rejected(self):
        self.advance("1.2.1")
        p = update.preview(self.root)
        (self.root / "untracked").write_text("local", encoding="utf-8")
        self.assertTrue(update.preview(self.root).dirty)
        with self.assertRaises(update.UpdateError):
            update.apply(self.root, p.branch, p.current, p.target)

    def test_remote_moved_after_preview_rejected(self):
        self.advance("1.2.1")
        p = update.preview(self.root)
        self.advance("1.2.2")
        with self.assertRaises(update.UpdateError):
            update.apply(self.root, p.branch, p.current, p.target)

    def test_divergence_rejected(self):
        self.commit(self.root, "local")
        self.advance("1.2.1")
        with self.assertRaises(update.UpdateError):
            update.preview(self.root)

    def test_wrong_origin_rejected(self):
        self.git(self.root, "remote", "set-url", "origin", str(self.seed))
        with self.assertRaises(update.UpdateError):
            update.preview(self.root)

    def test_small_version_and_major_minor_change(self):
        self.advance("1.2.1")
        self.assertTrue(update.preview(self.root).small)
        self.advance("1.3.0")
        self.assertFalse(update.preview(self.root).small)
        self.advance("2.0.0")
        self.assertFalse(update.preview(self.root).small)

    def test_branch_switch_and_rollback_protect_local_files(self):
        self.git(self.seed, "push", "origin", "main:beta")
        update.switch_branch(self.root, "beta")
        self.assertEqual(self.git(self.root, "branch", "--show-current"), "beta")
        self.commit(self.root, "1.2.1")
        local = self.root / "version.txt"
        local.write_text("unsaved", encoding="utf-8")
        with self.assertRaises(update.UpdateError):
            update.rollback(self.root, 1)
        self.assertEqual(local.read_text(encoding="utf-8"), "unsaved")
        local.write_text("1.2.1", encoding="utf-8")
        update.rollback(self.root, 1)
        self.assertEqual(local.read_text(encoding="utf-8"), "1.2.0")

    def test_failed_fetch_does_not_apply_cached_ref(self):
        self.advance("1.2.1")
        p = update.preview(self.root)
        self.remote.rename(self.remote.with_name("offline.git"))
        with self.assertRaises(update.UpdateError):
            update.apply(self.root, *p[:3])
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), p.current)
