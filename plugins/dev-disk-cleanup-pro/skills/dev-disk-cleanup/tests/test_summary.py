"""Run with: /usr/bin/python3 -m unittest discover -s skills/dev-disk-cleanup/tests"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _core as c  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
