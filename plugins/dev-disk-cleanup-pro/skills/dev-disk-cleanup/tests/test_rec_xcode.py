"""Run with: /usr/bin/python3 -m unittest discover -s skills/dev-disk-cleanup/tests"""
from __future__ import annotations

import datetime as dt
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _core as c  # noqa: E402
import rec_xcode  # noqa: E402


def write_info_plist(folder: Path, workspace: Path, last_accessed: dt.datetime | None) -> None:
    """The same shape Xcode writes: a string and a date, so plutil's JSON conversion refuses it."""
    date = ""
    if last_accessed is not None:
        stamp = last_accessed.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        date = f"<key>LastAccessedDate</key><date>{stamp}</date>"
    (folder / "info.plist").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        f'<plist version="1.0"><dict>{date}<key>WorkspacePath</key><string>{workspace}</string></dict></plist>\n'
    )


def days_ago(n: int) -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=n)


@unittest.skipUnless(Path("/usr/bin/plutil").exists(), "needs macOS plutil")
class DerivedDataTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.dd = self.tmp / "DerivedData"
        self.dd.mkdir()
        self.workspace = self.tmp / "App" / "App.xcworkspace"
        self.workspace.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def entry(self, name, workspace, last_accessed):
        folder = self.dd / name
        (folder / "Build").mkdir(parents=True)
        (folder / "Build" / "obj.o").write_text("x" * 100)
        write_info_plist(folder, workspace, last_accessed)
        return folder

    def by_id(self):
        return {cand.id: cand for cand in rec_xcode._derived_data(self.dd)}

    def test_old_build_data_for_a_live_workspace_is_offered(self):
        self.entry("App-old", self.workspace, days_ago(63))
        cand = self.by_id()["xcode:derived-stale:App-old"]

        self.assertEqual(cand.risk, c.REGENERABLE)
        self.assertEqual(cand.action, c.ACTION_TRASH)
        self.assertEqual(cand.reason, "Workspace still exists but its build data is unchanged for 63 days.")
        self.assertGreater(cand.bytes, 0)
        self.assertTrue(any("LastAccessedDate" in e for e in cand.evidence))

    def test_recent_build_data_is_report_only(self):
        self.entry("App-new", self.workspace, days_ago(3))
        cand = self.by_id()["xcode:derived-stale:App-new"]

        self.assertEqual(cand.risk, c.PRESERVE)
        self.assertEqual(cand.action, c.ACTION_REPORT_ONLY)
        self.assertIn("3 days ago", cand.reason)

    def test_exactly_at_the_threshold_is_offered(self):
        self.entry("App-edge", self.workspace, days_ago(rec_xcode.STALE_DERIVED_DAYS))
        self.assertEqual(self.by_id()["xcode:derived-stale:App-edge"].risk, c.REGENERABLE)

    def test_no_date_falls_back_to_file_times(self):
        folder = self.entry("App-nodate", self.workspace, None)
        old = time.time() - 40 * 86400
        for root, dirs, files in os.walk(folder):
            for name in dirs + files:
                os.utime(os.path.join(root, name), (old, old))
        os.utime(folder, (old, old))
        cand = self.by_id()["xcode:derived-stale:App-nodate"]

        self.assertEqual(cand.risk, c.REGENERABLE)
        self.assertIn("40 days", cand.reason)
        self.assertTrue(any("newest file" in e for e in cand.evidence))

    def test_missing_workspace_is_still_found(self):
        self.entry("Gone-x", self.tmp / "Gone" / "Gone.xcworkspace", days_ago(1))
        ids = self.by_id()
        self.assertIn("xcode:derived-missing:Gone-x", ids)
        self.assertNotIn("xcode:derived-stale:Gone-x", ids)

    def test_no_info_plist_is_still_found(self):
        (self.dd / "Pkg-x" / "SourcePackages").mkdir(parents=True)
        self.assertIn("xcode:derived-nometa:Pkg-x", self.by_id())

    def test_shared_caches_are_skipped(self):
        (self.dd / "ModuleCache.noindex").mkdir()
        self.assertEqual(self.by_id(), {})


class CoreSimulatorLogsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.logs = self.home / "Library/Logs/CoreSimulator"
        self.logs.mkdir(parents=True)
        (self.logs / "CoreSimulator.log").write_text("service\n")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_candidate_keeps_the_service_log_if_open(self):
        cands = {x.id: x for x in rec_xcode.inspect(self.home, [])}
        cand = cands["xcode:coresimulator-logs"]

        self.assertEqual(cand.risk, c.REGENERABLE)
        self.assertEqual(cand.action, c.ACTION_TRASH)
        self.assertEqual(cand.path, str(self.logs))
        self.assertEqual(cand.keep_if_open, [str(self.logs / "CoreSimulator.log")])


if __name__ == "__main__":
    unittest.main()
