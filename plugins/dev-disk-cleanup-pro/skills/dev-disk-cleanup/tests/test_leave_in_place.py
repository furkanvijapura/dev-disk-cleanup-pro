"""Run with: /usr/bin/python3 -m unittest discover -s skills/dev-disk-cleanup/tests

Covers the two ways apply can leave files in place inside a folder it moves:
`keep_if_open` (a service holds a log open) and `exclude_paths` (a nested
folder another candidate owns), plus the audit-time carving that sets
`exclude_paths` so a parent and child never count the same bytes twice."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _core as c  # noqa: E402


class TempHomeMixin:
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        (self.home / ".Trash").mkdir(parents=True)
        self.logs = self.home / "Library/Logs"
        self.coresim = self.logs / "CoreSimulator"
        (self.coresim / "device-1").mkdir(parents=True)
        (self.coresim / "CoreSimulator.log").write_text("service\n")
        (self.coresim / "device-1" / "system.log").write_text("device\n")
        (self.logs / "app.log").write_text("app\n")
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.home)

    def tearDown(self):
        os.environ["HOME"] = self._old_home
        shutil.rmtree(self.tmp)

    def apply(self, candidates, ids, open_files):
        audit = self.tmp / "audit.json"
        audit.write_text(json.dumps({"candidates": candidates}))
        opened = [str(c.canonical_path(Path(p))) for p in open_files]
        with mock.patch.object(c, "open_paths_under",
                               lambda path: [o for o in opened if c.is_within(Path(o), c.canonical_path(path))]):
            out = c.apply_cleanup(audit, ids, confirm=c.CONFIRM_PHRASE, confirm_irreversible=None)
        return {r["id"]: r for r in out["results"]}

    def cand(self, cid, path, **extra):
        base = {"id": cid, "risk": c.REGENERABLE, "action": c.ACTION_TRASH,
                "path": str(path), "fingerprint": None, "blocking_patterns": []}
        base.update(extra)
        return base


class TrashLeaveTest(TempHomeMixin, unittest.TestCase):
    def test_left_file_stays_and_the_rest_moves(self):
        log = self.coresim / "CoreSimulator.log"
        dest = c.trash(self.coresim, self.home, leave=[log])

        self.assertEqual(log.read_text(), "service\n")
        self.assertEqual(sorted(p.name for p in self.coresim.iterdir()), ["CoreSimulator.log"])
        self.assertEqual((dest / "device-1" / "system.log").read_text(), "device\n")
        self.assertFalse((dest / "CoreSimulator.log").exists())

    def test_nested_left_file_keeps_its_folders(self):
        nested = self.coresim / "device-1" / "system.log"
        (self.coresim / "device-1" / "old.log").write_text("old\n")
        dest = c.trash(self.coresim, self.home, leave=[nested])

        self.assertEqual(nested.read_text(), "device\n")
        self.assertEqual(sorted(p.name for p in (self.coresim / "device-1").iterdir()), ["system.log"])
        self.assertEqual((dest / "device-1" / "old.log").read_text(), "old\n")
        self.assertEqual((dest / "CoreSimulator.log").read_text(), "service\n")

    def test_leave_on_a_file_is_refused(self):
        log = self.coresim / "CoreSimulator.log"
        with self.assertRaises(OSError):
            c.trash(log, self.home, leave=[log])


class ApplyKeepIfOpenTest(TempHomeMixin, unittest.TestCase):
    def keep_cand(self):
        return self.cand("xcode:coresimulator-logs", self.coresim,
                         keep_if_open=[str(self.coresim / "CoreSimulator.log")])

    def test_only_the_kept_file_open_moves_everything_else(self):
        by_id = self.apply([self.keep_cand()], ["xcode:coresimulator-logs"],
                           open_files=[self.coresim / "CoreSimulator.log"])
        r = by_id["xcode:coresimulator-logs"]

        self.assertEqual(r["result"], "moved-to-trash")
        self.assertEqual([Path(p).name for p in r["left_in_place"]], ["CoreSimulator.log"])
        self.assertTrue((self.coresim / "CoreSimulator.log").exists())
        self.assertFalse((self.coresim / "device-1").exists())

    def test_another_open_file_skips_the_whole_candidate(self):
        by_id = self.apply([self.keep_cand()], ["xcode:coresimulator-logs"],
                           open_files=[self.coresim / "CoreSimulator.log",
                                       self.coresim / "device-1" / "system.log"])
        r = by_id["xcode:coresimulator-logs"]

        self.assertEqual(r["result"], "skipped")
        self.assertIn("system.log", r["reason"])
        self.assertTrue((self.coresim / "device-1" / "system.log").exists())

    def test_nothing_open_moves_the_folder_whole(self):
        by_id = self.apply([self.keep_cand()], ["xcode:coresimulator-logs"], open_files=[])
        r = by_id["xcode:coresimulator-logs"]

        self.assertEqual(r["result"], "moved-to-trash")
        self.assertNotIn("left_in_place", r)
        self.assertFalse(self.coresim.exists())

    def test_without_keep_if_open_an_open_file_still_blocks(self):
        by_id = self.apply([self.cand("plain", self.coresim)], ["plain"],
                           open_files=[self.coresim / "CoreSimulator.log"])
        self.assertEqual(by_id["plain"]["result"], "skipped")
        self.assertTrue((self.coresim / "device-1").exists())


class ApplyExcludePathsTest(TempHomeMixin, unittest.TestCase):
    def test_parent_leaves_the_child_folder_and_ignores_its_open_files(self):
        parent = self.cand("os:library-logs", self.logs, exclude_paths=[str(self.coresim)])
        by_id = self.apply([parent], ["os:library-logs"],
                           open_files=[self.coresim / "CoreSimulator.log"])
        r = by_id["os:library-logs"]

        self.assertEqual(r["result"], "moved-to-trash")
        self.assertFalse((self.logs / "app.log").exists())
        self.assertTrue((self.coresim / "device-1" / "system.log").exists())
        self.assertTrue((self.coresim / "CoreSimulator.log").exists())

    def test_parent_and_child_together(self):
        parent = self.cand("os:library-logs", self.logs, exclude_paths=[str(self.coresim)])
        child = self.cand("xcode:coresimulator-logs", self.coresim,
                          keep_if_open=[str(self.coresim / "CoreSimulator.log")])
        by_id = self.apply([parent, child], ["os:library-logs", "xcode:coresimulator-logs"],
                           open_files=[self.coresim / "CoreSimulator.log"])

        self.assertEqual(by_id["os:library-logs"]["result"], "moved-to-trash")
        self.assertEqual(by_id["xcode:coresimulator-logs"]["result"], "moved-to-trash")
        self.assertEqual(sorted(p.name for p in self.logs.iterdir()), ["CoreSimulator"])
        self.assertEqual(sorted(p.name for p in self.coresim.iterdir()), ["CoreSimulator.log"])


class CarveOutNestedTest(TempHomeMixin, unittest.TestCase):
    def make(self, cid, path):
        return c.make_candidate(id=cid, category="x", ecosystem="test", label=cid, path=path,
                                risk=c.REGENERABLE, action=c.ACTION_TRASH, reason="", evidence=[],
                                regeneration_cost="")

    def test_parent_drops_child_bytes_and_excludes_it(self):
        logs_total = c.directory_size(self.logs)
        coresim_size = c.directory_size(self.coresim)
        device_size = c.directory_size(self.coresim / "device-1")
        parent = self.make("os:library-logs", self.logs)
        child = self.make("xcode:coresimulator-logs", self.coresim)
        grandchild = self.make("device", self.coresim / "device-1")

        out = c.dedupe_by_path([parent, child, grandchild])
        by_id = {x.id: x for x in out}

        self.assertEqual(by_id["os:library-logs"].bytes, logs_total - coresim_size)
        self.assertEqual(by_id["os:library-logs"].exclude_paths, [str(self.coresim)])
        self.assertEqual(by_id["xcode:coresimulator-logs"].bytes, coresim_size - device_size)
        self.assertEqual(by_id["xcode:coresimulator-logs"].exclude_paths, [str(self.coresim / "device-1")])
        self.assertIsNone(by_id["device"].exclude_paths)
        self.assertEqual(sum(x.bytes for x in out), logs_total, "every byte counted exactly once")
        self.assertTrue(any("xcode:coresimulator-logs" in e for e in by_id["os:library-logs"].evidence))

    def test_siblings_are_untouched(self):
        a = self.make("a", self.coresim)
        b = self.make("b", self.logs / "app.log")
        before = (a.bytes, b.bytes)
        c.dedupe_by_path([a, b])
        self.assertEqual((a.bytes, b.bytes), before)
        self.assertIsNone(a.exclude_paths)


@unittest.skipUnless(shutil.which("lsof"), "needs lsof")
class OpenPathsUnderTest(unittest.TestCase):
    def test_reports_a_file_this_process_holds_open(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            held = tmp / "held.log"
            with open(held, "w") as fh:
                fh.write("x")
                fh.flush()
                found = c.open_paths_under(tmp)
            self.assertIn(str(c.canonical_path(held)), found)
            self.assertEqual(c.open_paths_under(tmp), [])
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
