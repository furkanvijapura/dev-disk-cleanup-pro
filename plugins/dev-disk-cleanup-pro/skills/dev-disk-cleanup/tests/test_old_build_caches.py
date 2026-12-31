"""Old per-build Flutter caches are offered even while a project is in use."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _core as c  # noqa: E402
import rec_project_artifacts as pa  # noqa: E402

CACHES = ".dart_tool/flutter_build"


def age(path: Path, days: int) -> None:
    when = time.time() - days * 86400
    for child in sorted(path.rglob("*"), reverse=True):
        os.utime(child, (when, when), follow_symlinks=False)
    os.utime(path, (when, when))


class OldBuildCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.home = self.tmp / "home"
        (self.home / ".Trash").mkdir(parents=True)
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.home)
        self.app = self.tmp / "projects/app"
        self.app.mkdir(parents=True)
        (self.app / "pubspec.yaml").write_text("name: app")  # just written, so the project is in use
        for name, days in (("aaa", 60), ("bbb", 45), ("new", 2)):
            self.cache(name, days)

    def tearDown(self):
        os.environ["HOME"] = self._old_home
        shutil.rmtree(self.tmp)

    def cache(self, name: str, days: int) -> Path:
        folder = self.app / CACHES / name
        folder.mkdir(parents=True)
        (folder / "app.dill").write_bytes(os.urandom(4096))
        age(folder, days)
        return folder

    def found(self, **kwargs) -> list[c.Candidate]:
        return [x for x in pa.inspect(self.home, [self.tmp / "projects"], **kwargs)
                if x.action == c.ACTION_TRASH_OLD_BUILDS]

    def names(self) -> list[str]:
        return sorted(p.name for p in (self.app / CACHES).iterdir())

    def apply(self, cand: dict, open_paths: list[str] | None = None) -> dict:
        audit = self.tmp / "audit.json"
        audit.write_text(json.dumps({"candidates": [cand]}))
        with mock.patch.object(c, "open_paths_under", lambda path, **kw: open_paths or []):
            out = c.apply_cleanup(audit, [cand["id"]], confirm=c.CONFIRM_PHRASE, confirm_irreversible=None)
        return out["results"][0]

    def test_only_old_caches_are_listed_in_a_project_in_use(self):
        [cand] = self.found()

        self.assertEqual(cand.path, str(self.app / CACHES))
        self.assertEqual(sorted(Path(p).name for p in cand.sidecar_paths), ["aaa", "bbb"])
        self.assertEqual(cand.risk, c.REGENERABLE)
        self.assertEqual(cand.bytes, sum(c.directory_size(Path(p)) for p in cand.sidecar_paths))
        self.assertTrue(any("2 of 3" in e for e in cand.evidence), cand.evidence)

    def test_age_limit_can_be_changed(self):
        self.assertEqual([Path(p).name for p in self.found(cache_days=50)[0].sidecar_paths], ["aaa"])
        self.assertEqual(self.found(cache_days=90), [])

    def test_a_cache_with_one_new_file_is_in_use(self):
        (self.app / CACHES / "aaa" / "app.dill").write_bytes(b"rebuilt")
        self.assertEqual([Path(p).name for p in self.found()[0].sidecar_paths], ["bbb"])

    def test_idle_project_lists_the_whole_tool_folder_instead(self):
        age(self.app, 60)
        everything = pa.inspect(self.home, [self.tmp / "projects"])

        self.assertIn(str(self.app / ".dart_tool"), [x.path for x in everything])
        self.assertEqual(self.found(), [])

    def test_caches_git_keeps_are_not_listed(self):
        for args in (["init", "-q"], ["add", "-f", f"{CACHES}/aaa/app.dill"]):
            subprocess.run(["git", "-C", str(self.app), *args], check=True, capture_output=True)
        self.assertEqual(self.found(), [])

    def test_symlinks_are_not_followed(self):
        shutil.move(str(self.app / CACHES), str(self.tmp / "elsewhere"))
        (self.app / CACHES).symlink_to(self.tmp / "elsewhere")
        self.assertEqual(self.found(), [])

    def test_apply_moves_only_the_listed_old_caches(self):
        result = self.apply(self.found()[0].to_dict())

        self.assertEqual(result["result"], "moved-to-trash")
        self.assertEqual(self.names(), ["new"])
        self.assertEqual(sorted(Path(p).name for p in result["paths"]), ["aaa", "bbb"])

    def test_cache_rebuilt_since_the_audit_stays(self):
        cand = self.found()[0].to_dict()
        (self.app / CACHES / "aaa" / "app.dill").write_bytes(b"rebuilt")
        result = self.apply(cand)

        self.assertEqual(self.names(), ["aaa", "new"])
        self.assertEqual(result["left_in_place"], [str(self.app / CACHES / "aaa")])

    def test_cache_a_process_has_open_stays(self):
        cand = self.found()[0].to_dict()
        self.apply(cand, open_paths=[str(self.app / CACHES / "aaa" / "app.dill")])
        self.assertEqual(self.names(), ["aaa", "new"])

    def test_open_cache_stays_when_the_project_is_reached_through_a_link(self):
        (self.tmp / "link").symlink_to(self.tmp / "projects")
        cand = next(x for x in pa.inspect(self.home, [self.tmp / "link"])
                    if x.action == c.ACTION_TRASH_OLD_BUILDS).to_dict()
        # lsof names the real file, not the path through the link
        self.apply(cand, open_paths=[str(self.app / CACHES / "aaa" / "app.dill")])
        self.assertEqual(self.names(), ["aaa", "new"])

    def test_nothing_moves_when_open_files_cannot_be_checked(self):
        cand = self.found()[0].to_dict()
        audit = self.tmp / "audit.json"
        audit.write_text(json.dumps({"candidates": [cand]}))

        def no_lsof(cmd, **kw):
            raise OSError("lsof missing")

        with mock.patch.object(c, "run", no_lsof):
            out = c.apply_cleanup(audit, [cand["id"]], confirm=c.CONFIRM_PHRASE, confirm_irreversible=None)
        self.assertEqual(out["results"][0]["result"], "skipped")
        self.assertEqual(self.names(), ["aaa", "bbb", "new"])

    def test_edited_audit_cannot_point_elsewhere(self):
        real = self.found()[0].to_dict()
        other = self.tmp / "keep"
        other.mkdir()
        age(other, 60)
        traversal = str(self.app / CACHES / "..")
        for change in ({"sidecar_paths": [str(other), traversal]},
                       {"path": str(self.tmp), "sidecar_paths": [str(other)]}):
            result = self.apply({**real, **change})
            self.assertNotEqual(result["result"], "moved-to-trash", change)
        self.assertTrue(other.is_dir())
        self.assertEqual(self.names(), ["aaa", "bbb", "new"])

    def test_edited_age_cannot_move_a_cache_changed_today(self):
        cand = self.found()[0].to_dict()
        cand["unchanged_since"] = time.time() + 86400
        cand["sidecar_paths"] = [str(self.cache("today", 0))]
        self.apply(cand)
        self.assertIn("today", self.names())


if __name__ == "__main__":
    unittest.main()
