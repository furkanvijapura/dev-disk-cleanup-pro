"""Run with: /usr/bin/python3 -m unittest discover -s skills/dev-disk-cleanup/tests"""
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _core as c  # noqa: E402


class ProtectedDirMixin:
    """Builds <tmp>/home/.Trash and <tmp>/home/Library/Logs where Library is
    read-only, so Logs itself cannot be renamed but its contents can, which is
    how macOS treats ~/Library/Logs."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        (self.home / ".Trash").mkdir(parents=True)
        self.library = self.home / "Library"
        self.logs = self.library / "Logs"
        (self.logs / "Google").mkdir(parents=True)
        (self.logs / "app.log").write_text("log line\n")
        (self.logs / "Google" / "studio.log").write_text("studio\n")
        self.library.chmod(stat.S_IRUSR | stat.S_IXUSR)

    def tearDown(self):
        self.library.chmod(stat.S_IRWXU)
        for root, dirs, _ in os.walk(self.tmp):
            for d in dirs:
                os.chmod(os.path.join(root, d), stat.S_IRWXU)
        import shutil
        shutil.rmtree(self.tmp)


class TrashProtectedDirTest(ProtectedDirMixin, unittest.TestCase):
    def test_contents_move_to_trash_and_folder_stays(self):
        dest = c.trash(self.logs, self.home)

        self.assertTrue(self.logs.is_dir(), "protected folder itself must stay")
        self.assertEqual(list(self.logs.iterdir()), [], "its contents should be gone")
        self.assertEqual((dest / "app.log").read_text(), "log line\n")
        self.assertEqual((dest / "Google" / "studio.log").read_text(), "studio\n")

    def test_ordinary_dir_is_renamed_whole(self):
        plain = self.home / "cache"
        (plain / "x").mkdir(parents=True)
        dest = c.trash(plain, self.home)
        self.assertFalse(plain.exists())
        self.assertTrue((dest / "x").is_dir())


class ApplyIsolationTest(ProtectedDirMixin, unittest.TestCase):
    def test_os_error_on_one_item_does_not_abort_batch(self):
        locked_file = self.library / "locked.bin"  # parent read-only: cannot move
        self.library.chmod(stat.S_IRWXU)
        locked_file.write_text("x")
        self.library.chmod(stat.S_IRUSR | stat.S_IXUSR)
        ok_dir = self.home / "ok-cache"
        ok_dir.mkdir()

        def cand(cid, path):
            return {"id": cid, "risk": c.REGENERABLE, "action": c.ACTION_TRASH,
                    "path": str(path), "fingerprint": None, "blocking_patterns": []}

        audit = self.tmp / "audit.json"
        audit.write_text(json.dumps({"candidates": [cand("locked", locked_file),
                                                    cand("ok", ok_dir)]}))
        old_home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.home)
        try:
            out = c.apply_cleanup(audit, ["locked", "ok"],
                                  confirm=c.CONFIRM_PHRASE, confirm_irreversible=None)
        finally:
            os.environ["HOME"] = old_home

        by_id = {r["id"]: r for r in out["results"]}
        self.assertEqual(by_id["locked"]["result"], "skipped")
        self.assertEqual(by_id["ok"]["result"], "moved-to-trash")
        self.assertFalse(ok_dir.exists())
        self.assertTrue(locked_file.exists())


if __name__ == "__main__":
    unittest.main()
