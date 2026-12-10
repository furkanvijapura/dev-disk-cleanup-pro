"""Run with: /usr/bin/python3 -m unittest discover -s skills/dev-disk-cleanup/tests"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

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


def write_binary_plist(path: Path, body: str) -> None:
    """XML plist body (the inside of the top-level <dict>), saved as a binary plist like Xcode writes."""
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        f'<plist version="1.0"><dict>{body}</dict></plist>\n'
    )
    c.run(["/usr/bin/plutil", "-convert", "binary1", str(path)])


@unittest.skipUnless(Path("/usr/bin/plutil").exists(), "needs macOS plutil")
class ReadPlistTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_dates_and_data_come_back_as_text_at_any_depth(self):
        plist = self.tmp / "Info.plist"
        write_binary_plist(plist,
                           "<key>CreationDate</key><date>2026-12-08T19:31:36Z</date>"
                           "<key>Blob</key><data>aGk=</data>"
                           "<key>Distributions</key><array><dict>"
                           "<key>date</key><date>2026-12-09T08:00:00Z</date>"
                           "</dict></array>"
                           "<key>Name</key><string>Hello &lt;date&gt;</string>")
        data = c.read_plist(plist)

        self.assertEqual(data["CreationDate"], "2026-12-08T19:31:36Z")
        self.assertEqual(data["Blob"], "aGk=")
        self.assertEqual(data["Distributions"][0]["date"], "2026-12-09T08:00:00Z")
        self.assertEqual(data["Name"], "Hello <date>")
        self.assertIsNotNone(c.parse_iso_timestamp(data["CreationDate"]))

    def test_plain_plist_and_missing_file(self):
        plist = self.tmp / "plain.plist"
        write_binary_plist(plist, "<key>A</key><integer>2</integer>")
        self.assertEqual(c.read_plist(plist), {"A": 2})
        self.assertIsNone(c.read_plist(self.tmp / "nope.plist"))


@unittest.skipUnless(Path("/usr/bin/plutil").exists(), "needs macOS plutil")
class ArchivesTest(unittest.TestCase):
    """Every real .xcarchive Info.plist holds CreationDate, which used to make every archive unreadable."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.day = self.home / "Library/Developer/Xcode/Archives/2026-12-01"
        self.day.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def archive(self, name, build, distributed=False):
        arc = self.day / f"{name}.xcarchive"
        arc.mkdir()
        dist = ("<key>Distributions</key><array><dict><key>date</key>"
                "<date>2026-12-02T10:00:00Z</date></dict></array>") if distributed else ""
        write_binary_plist(arc / "Info.plist",
                           "<key>ApplicationProperties</key><dict>"
                           "<key>CFBundleIdentifier</key><string>net.example.app</string>"
                           f"<key>CFBundleVersion</key><string>{build}</string></dict>"
                           "<key>ArchiveVersion</key><integer>2</integer>"
                           f"<key>CreationDate</key><date>2026-12-01T10:00:00Z</date>{dist}")
        return arc

    def test_older_never_shipped_archive_is_offered(self):
        self.archive("App 1", "9")
        self.archive("App 2", "10")
        self.archive("App 0", "8", distributed=True)
        ids = {cand.id: cand for cand in rec_xcode._archives(self.home)}

        self.assertEqual(list(ids), ["archive-orphan:2026-12-01:App 1.xcarchive"])
        self.assertEqual(ids["archive-orphan:2026-12-01:App 1.xcarchive"].risk, c.DESTRUCTIVE)

    def test_a_single_archive_is_never_offered(self):
        self.archive("App 1", "9")
        self.assertEqual(rec_xcode._archives(self.home), [])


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
        with mock.patch.object(rec_xcode, "_simctl_json", return_value=None):
            cands = {x.id: x for x in rec_xcode.inspect(self.home, [])}
        cand = cands["xcode:coresimulator-logs"]

        self.assertEqual(cand.risk, c.REGENERABLE)
        self.assertEqual(cand.action, c.ACTION_TRASH)
        self.assertEqual(cand.path, str(self.logs))
        self.assertEqual(cand.keep_if_open, [str(self.logs / "CoreSimulator.log")])


class SimctlFailureTest(unittest.TestCase):
    """simctl can be slow (a cold CoreSimulatorService took over 60 s on a CI Mac) or missing."""

    def test_timeout_or_missing_xcrun_means_no_simulator_items(self):
        for error in (subprocess.TimeoutExpired(["xcrun"], 60), FileNotFoundError("xcrun")):
            with mock.patch.object(c, "run", side_effect=error):
                self.assertIsNone(rec_xcode._simctl_json(["list", "devices", "-j"]))
                self.assertEqual(rec_xcode._simulator_runtimes(), [])
                self.assertEqual(rec_xcode._simulator_devices(), [])

    def test_no_runtime_is_offered_without_the_device_list(self):
        runtimes = [{"platformIdentifier": "ios", "version": v, "deletable": True,
                     "runtimeIdentifier": f"rt-{v}", "buildversion": v} for v in ("17.0", "18.0")]

        def fake(args):
            return runtimes if args[0] == "runtime" else None  # device list unavailable

        with mock.patch.object(rec_xcode, "_simctl_json", side_effect=fake):
            self.assertEqual(rec_xcode._simulator_runtimes(), [])

    def test_unused_older_runtime_is_offered_when_both_lists_load(self):
        runtimes = [{"platformIdentifier": "ios", "version": v, "deletable": True,
                     "runtimeIdentifier": f"rt-{v}", "buildversion": v} for v in ("17.0", "18.0")]

        def fake(args):
            return runtimes if args[0] == "runtime" else {"devices": {"rt-18.0": [{"udid": "x"}]}}

        with mock.patch.object(rec_xcode, "_simctl_json", side_effect=fake):
            self.assertEqual([x.id for x in rec_xcode._simulator_runtimes()], ["runtime-stale:rt-17.0"])


if __name__ == "__main__":
    unittest.main()
