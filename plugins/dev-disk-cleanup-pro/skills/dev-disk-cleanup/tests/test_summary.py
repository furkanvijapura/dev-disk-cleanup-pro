"""Run with: /usr/bin/python3 -m unittest discover -s skills/dev-disk-cleanup/tests"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _core as c  # noqa: E402
import rec_xcode  # noqa: E402

GIB = 1024 ** 3


def cand(cid: str, risk: str, size: int, action: str = c.ACTION_TRASH) -> dict:
    return {"id": cid, "label": f"label {cid}", "risk": risk, "action": action, "bytes": size,
            "path": f"/x/{cid}", "identifier": None, "ecosystem": "test", "category": "test"}


class SummaryTest(unittest.TestCase):
    def payload(self) -> dict:
        return {"created_at": "now", "candidates": [
            cand("derived", c.REGENERABLE, 10 * GIB),
            cand("gradle", c.EXPENSIVE, 3 * GIB),
            cand("runtime", c.IRREVERSIBLE, 7 * GIB, c.ACTION_SIMCTL_RUNTIME_DELETE),
            cand("recent", c.PRESERVE, 20 * GIB, c.ACTION_REPORT_ONLY),
            cand("models", c.USERDATA, 30 * GIB, c.ACTION_REPORT_ONLY),
        ]}

    def test_totals_split_by_how_safe_they_are(self):
        text = "\n".join(c.summary_lines(self.payload()))

        self.assertIn("Safe to rebuild: 13.0 GiB** in 2 items", text)
        self.assertIn("Needs a closer look: 7.0 GiB** in 1 item ", text)
        self.assertIn("Listed but never cleaned: 50.0 GiB in 2 items", text)

    def test_biggest_list_only_has_offered_items(self):
        lines = c.summary_lines(self.payload(), top=2)
        biggest = [line for line in lines if line[:2] in ("1.", "2.", "3.")]

        self.assertEqual(len(biggest), 2)
        self.assertIn("`derived`", biggest[0])
        self.assertIn("`runtime`", biggest[1])
        self.assertFalse(any("`models`" in line or "`recent`" in line for line in lines))

    def test_empty_audit(self):
        text = "\n".join(c.summary_lines({"created_at": "now", "candidates": []}))
        self.assertIn("Safe to rebuild: 0 B** in 0 items", text)
        self.assertNotIn("Biggest", text)

    def test_report_opens_with_the_summary(self):
        report = c.markdown_report(self.payload())
        self.assertLess(report.index("## Summary"), report.index("## All items"))

    def test_human_size(self):
        self.assertEqual(c.human_size(int(10.4 * GIB)), "10.4 GiB")
        self.assertEqual(c.human_size(512 * 1024 ** 2), "512.0 MiB")
        self.assertEqual(c.human_size(8 * 1024), "8.0 KiB")
        self.assertEqual(c.human_size(12), "12 B")


class RuntimeSizeTest(unittest.TestCase):
    """A simulator runtime has no folder to measure, so its size comes from simctl's sizeBytes."""

    def test_runtime_candidate_carries_simctl_size(self):
        runtimes = [{"platformIdentifier": "ios", "version": v, "deletable": True, "runtimeIdentifier": f"rt-{v}",
                     "buildversion": v, "sizeBytes": size} for v, size in (("17.0", 8_700_000_000), ("18.0", 8_800_000_000))]
        devices = {"devices": {"rt-18.0": [{"udid": "x"}]}}

        def fake_run(cmd, **_):
            out = runtimes if cmd[2] == "runtime" else devices
            return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

        with mock.patch.object(c, "run", side_effect=fake_run):
            cands = rec_xcode._simulator_runtimes()

        self.assertEqual([x.id for x in cands], ["runtime-stale:rt-17.0"])
        self.assertEqual(cands[0].bytes, 8_700_000_000)

    def test_label_uses_platform_name_and_build(self):
        runtimes = [{"platformIdentifier": "com.apple.platform.iphonesimulator", "version": v, "deletable": True,
                     "runtimeIdentifier": f"rt-{v}", "build": b} for v, b in (("17.0", "21A1"), ("18.0", "22A2"))]

        def fake_run(cmd, **_):
            out = runtimes if cmd[2] == "runtime" else {"devices": {}}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

        with mock.patch.object(c, "run", side_effect=fake_run):
            cands = rec_xcode._simulator_runtimes()

        self.assertEqual(cands[0].label, "iOS 17.0 simulator runtime (21A1)")

    def test_missing_or_bad_size_is_zero(self):
        self.assertEqual(rec_xcode._runtime_size({}), 0)
        self.assertEqual(rec_xcode._runtime_size({"sizeBytes": "nope"}), 0)


if __name__ == "__main__":
    unittest.main()


class AllocatedSizeTest(unittest.TestCase):
    def test_sparse_file_counts_blocks_on_disk(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            sparse = Path(tmp) / "cache" / "disk.img"
            sparse.parent.mkdir()
            with open(sparse, "wb") as fh:
                fh.truncate(64 * 1024 * 1024)
            st = sparse.stat()
            if st.st_blocks * 512 >= st.st_size:
                self.skipTest("this filesystem does not keep sparse files sparse")
            self.assertEqual(c.directory_size(sparse), st.st_blocks * 512)
            self.assertLess(c.directory_size(sparse.parent), 1024 * 1024)

    def test_ordinary_file_is_not_undercounted(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            full = Path(tmp) / "data.bin"
            full.write_bytes(b"x" * (1024 * 1024))
            self.assertGreaterEqual(c.directory_size(Path(tmp)), 1024 * 1024)
