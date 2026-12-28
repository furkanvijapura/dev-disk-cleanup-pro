"""A small git project with back-dated files, in a fake home."""
import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import tidy  # noqa: E402


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        home = self.tmp / "home"
        (home / ".Trash").mkdir(parents=True)
        self.home = home
        self._env = dict(os.environ)
        os.environ.update(HOME=str(home), GIT_CONFIG_NOSYSTEM="1", XDG_CONFIG_HOME=str(home))
        self.root = self.tmp / "app"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "dev@example.com")
        self.git("config", "user.name", "Dev")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.tmp)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def write(self, rel, text=None, days=200):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"content of {len(rel)} {abs(hash(rel))}" if text is None else text)
        when = time.time() - days * 86400
        os.utime(path, (when, when))
        return path

    def commit(self, days=200):
        stamp = (dt.datetime.now() - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
        os.environ.update(GIT_COMMITTER_DATE=stamp, GIT_AUTHOR_DATE=stamp)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "setup")
        del os.environ["GIT_COMMITTER_DATE"], os.environ["GIT_AUTHOR_DATE"]

    def audit(self):
        return tidy.build_audit(self.root, self.root / ".tidy-audit", time.time())

    def ratings(self):
        return {f["rel"]: f["confidence"] for f in self.audit()["files"]}
