"""Claude's own files: rebuildable caches, and old chat history behind its own yes."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _core as c  # noqa: E402
import rec_claude  # noqa: E402

APP = "Library/Application Support/Claude"
CACHES = [
    f"{APP}/Cache.noindex",
    f"{APP}/Partitions/preview/Cache.noindex",
    f"{APP}/Partitions/preview/Code Cache.noindex",
    f"{APP}/Partitions/preview/GPUCache",
    f"{APP}/Partitions/preview/Service Worker",
    f"{APP}/simulator-builds",
    "Library/Logs/Claude",
    "Library/Caches/claude-cli-nodejs",
]
PRIVATE = [
    f"{APP}/Partitions/preview/Local Storage",
    f"{APP}/Partitions/preview/IndexedDB",
    f"{APP}/Partitions/preview/Session Storage",
    f"{APP}/Local Storage",
    f"{APP}/vm_bundles",
    f"{APP}/side-session-notes",
]


def fill(folder, size=2 * 1024 * 1024):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "blob").write_bytes(os.urandom(size))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.home = self.tmp / "home"
        (self.home / ".Trash").mkdir(parents=True)
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.home)

    def tearDown(self):
        os.environ["HOME"] = self._old_home
        shutil.rmtree(self.tmp)


class CacheTest(Base):
    def test_offers_only_cache_folders(self):
        for rel in CACHES + PRIVATE:
            fill(self.home / rel)
        found = rec_claude.inspect(self.home, [])
        self.assertEqual(sorted(x.path for x in found), sorted(str(self.home / r) for r in CACHES))
        self.assertEqual({(x.risk, x.action) for x in found}, {(c.REGENERABLE, c.ACTION_TRASH)})
        self.assertEqual(len({x.id for x in found}), len(found))
        for x in found:
            expected = None if x.path.endswith("claude-cli-nodejs") else rec_claude.CLAUDE_APP_BLOCKERS
            self.assertEqual(x.blocking_patterns, expected, x.path)

    def test_tiny_folders_are_not_listed(self):
        fill(self.home / CACHES[0], size=10)
        self.assertEqual(rec_claude.inspect(self.home, []), [])

    def test_symlinked_cache_is_skipped(self):
        fill(self.tmp / "elsewhere")
        (self.home / APP).mkdir(parents=True)
        (self.home / APP / "Cache.noindex").symlink_to(self.tmp / "elsewhere")
        self.assertEqual(rec_claude.inspect(self.home, []), [])

    def test_no_claude_folders_lists_nothing(self):
        self.assertEqual(rec_claude.inspect(self.home, []), [])


OLD = time.time() - 60 * 86400
ONE = "11111111-1111-1111-1111-111111111111"
TWO = "22222222-2222-2222-2222-222222222222"
NEW = "33333333-3333-3333-3333-333333333333"


def age(path, when=OLD):
    for child in (sorted(path.rglob("*"), reverse=True) if path.is_dir() else []):
        os.utime(child, (when, when), follow_symlinks=False)
    os.utime(path, (when, when))


class HistoryFixture(Base):
    def setUp(self):
        super().setUp()
        self.project = self.home / ".claude/projects/-Users-me-app"
        (self.project / "memory").mkdir(parents=True)
        (self.project / "memory" / "MEMORY.md").write_text("keep")
        (self.project / f"{ONE}.jsonl").write_text("old one")
        fill(self.project / ONE, size=100)
        (self.project / f"{TWO}.jsonl").write_text("old two")
        (self.project / f"{NEW}.jsonl").write_text("new")
        for name in (f"{ONE}.jsonl", ONE, f"{TWO}.jsonl", "memory"):
            age(self.project / name)

    def history(self, days=30):
        return [x for x in rec_claude.inspect(self.home, [], history_days=days) if x.risk == c.HISTORY]

    def apply(self, cand, phrase=c.CONFIRM_HISTORY_PHRASE):
        audit = self.tmp / "audit.json"
        audit.write_text(json.dumps({"candidates": [cand]}))
        with mock.patch.object(c, "open_paths_under", lambda path, **kw: []):
            out = c.apply_cleanup(audit, [cand["id"]], confirm=c.CONFIRM_PHRASE,
                                  confirm_irreversible=None, confirm_history=phrase)
        return out["results"][0]

    def names(self):
        return sorted(p.name for p in self.project.iterdir())

class HistoryTest(HistoryFixture):
    def test_old_sessions_listed_per_project(self):
        [cand] = self.history()
        self.assertEqual(cand.id, "claude:history:-Users-me-app")
        self.assertEqual(cand.action, c.ACTION_TRASH_SESSIONS)
        self.assertEqual(sorted(Path(p).name for p in cand.sidecar_paths), [ONE, f"{ONE}.jsonl", f"{TWO}.jsonl"])
        self.assertTrue(any("2 sessions" in e for e in cand.evidence), cand.evidence)

    def test_recent_session_and_memory_not_listed(self):
        listed = " ".join(self.history()[0].sidecar_paths)
        self.assertNotIn(NEW, listed)
        self.assertNotIn("memory", listed)
        self.assertEqual(self.history(days=90), [])

    def test_session_is_recent_if_its_folder_is(self):
        os.utime(self.project / ONE / "blob")
        listed = " ".join(self.history()[0].sidecar_paths)
        self.assertNotIn(ONE, listed)
        self.assertIn(TWO, listed)

    def test_apply_needs_history_phrase(self):
        cand = self.history()[0].to_dict()
        with self.assertRaises(RuntimeError):
            self.apply(cand, phrase=None)
        self.assertIn(f"{ONE}.jsonl", self.names())

    def test_apply_moves_old_sessions_and_keeps_memory(self):
        result = self.apply(self.history()[0].to_dict())
        self.assertEqual(result["result"], "moved-to-trash")
        self.assertEqual(self.names(), [f"{NEW}.jsonl", "memory"])
        self.assertEqual(len(list((self.home / ".Trash").iterdir())), 3)

    def test_resumed_session_stays(self):
        cand = self.history()[0].to_dict()
        os.utime(self.project / f"{ONE}.jsonl")
        result = self.apply(cand)
        self.assertEqual(self.names(), [ONE, f"{ONE}.jsonl", f"{NEW}.jsonl", "memory"])
        self.assertEqual(len(result["left_in_place"]), 2)

    def test_tampered_paths_are_refused(self):
        cand = self.history()[0].to_dict()
        outside = self.home / f"{TWO}.jsonl"
        outside.write_text("mine")
        age(outside)
        cand["sidecar_paths"] = [str(self.project / "memory"), str(outside),
                                 str(self.project / "memory" / ".." / "memory")]
        result = self.apply(cand)
        self.assertEqual(result["result"], "skipped")
        self.assertTrue(outside.exists())
        self.assertTrue((self.project / "memory" / "MEMORY.md").exists())

    def test_tampered_project_folder_is_refused(self):
        cand = self.history()[0].to_dict()
        other = self.home / "Documents"
        other.mkdir()
        (other / f"{ONE}.jsonl").write_text("mine")
        age(other / f"{ONE}.jsonl")
        cand.update(path=str(other), fingerprint=None, sidecar_paths=[str(other / f"{ONE}.jsonl")])
        self.assertEqual(self.apply(cand)["result"], "skipped")
        self.assertTrue((other / f"{ONE}.jsonl").exists())

    def test_symlink_session_not_offered(self):
        target = self.tmp / "elsewhere.jsonl"
        target.write_text("x")
        age(target)
        link = self.project / "44444444-4444-4444-4444-444444444444.jsonl"
        link.symlink_to(target)
        self.assertNotIn(str(link), self.history()[0].sidecar_paths)

    def test_summary_shows_history_separately(self):
        payload = c.build_audit_payload(rec_claude.inspect(self.home, []), host_notes={})
        text = "\n".join(c.summary_lines(payload))
        self.assertIn("Old chat history", text)
        self.assertIn("Safe to rebuild: 0 B", text)
        self.assertNotIn("Biggest", text)

    def test_history_days_below_one_rejected(self):
        import dev_disk_cleanup as cli
        for bad in ("0", "-1"):
            with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
                cli.build_parser().parse_args(["audit", "--output-dir", "x", "--history-days", bad])


class ReviewFixTest(HistoryFixture):
    """Gaps found in review."""

    def test_app_guard_counts_our_own_ancestors(self):
        me = os.getpid()
        app = "/Applications/Claude.app/Contents/MacOS/Claude"
        # macOS ps cuts comm to 16 characters; only args holds the whole path.
        table = [(10, 1, app[:16], app + " --flag"), (me, 10, "python3", "python3 x.py")]
        with mock.patch.object(c, "_process_table", lambda: table):
            self.assertTrue(c.blocking_processes(rec_claude.CLAUDE_APP_BLOCKERS))
            self.assertEqual(c.blocking_processes([r"/Claude\.app/"]), [])

    def test_failed_move_still_reports_what_moved(self):
        cand = self.history()[0].to_dict()
        real = c.trash

        def flaky(path, home, **kw):
            if path.name == f"{TWO}.jsonl":
                raise OSError("Operation not permitted")
            return real(path, home, **kw)

        with mock.patch.object(c, "trash", flaky):
            result = self.apply(cand)
        self.assertEqual(result["result"], "moved-to-trash")
        self.assertEqual(len(result["paths"]), 2)
        self.assertEqual(result["left_in_place"], [str(self.project / f"{TWO}.jsonl")])

    def test_result_says_where_each_chat_went(self):
        result = self.apply(self.history()[0].to_dict())
        self.assertTrue(all(str(self.home / ".Trash") in p for p in result["paths"]), result["paths"])

    def test_relabelled_risk_still_needs_phrase(self):
        cand = dict(self.history()[0].to_dict(), risk=c.REGENERABLE)
        with self.assertRaises(RuntimeError):
            self.apply(cand, phrase=None)

    def test_edited_cutoff_cannot_reach_recent_chats(self):
        cand = dict(self.history()[0].to_dict(), unchanged_since=9e12)
        os.utime(self.project / f"{ONE}.jsonl")
        self.apply(cand)
        self.assertIn(f"{ONE}.jsonl", self.names())

    def test_dot_dot_project_is_refused(self):
        (self.home / ".claude" / ONE).mkdir()
        age(self.home / ".claude" / ONE)
        sneaky = self.home / ".claude/projects/.."
        cand = dict(self.history()[0].to_dict(), path=str(sneaky), fingerprint=None,
                    sidecar_paths=[str(sneaky / ONE)])
        self.assertEqual(self.apply(cand)["result"], "skipped")
        self.assertTrue((self.home / ".claude" / ONE).exists())

    def test_running_session_is_not_offered_or_moved(self):
        cand = self.history()[0].to_dict()
        records = self.home / ".claude/sessions"
        records.mkdir()
        (records / "1.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": ONE}))
        self.assertNotIn(ONE, " ".join(self.history()[0].sidecar_paths))
        self.apply(cand)
        self.assertIn(f"{ONE}.jsonl", self.names())

    def test_finished_session_record_does_not_protect(self):
        records = self.home / ".claude/sessions"
        records.mkdir()
        (records / "1.json").write_text(json.dumps({"pid": 2 ** 22 + 1, "sessionId": ONE}))
        self.assertIn(ONE, " ".join(self.history()[0].sidecar_paths))

    def test_session_stays_when_open_files_cannot_be_checked(self):
        cand = self.history()[0].to_dict()
        audit = self.tmp / "audit.json"
        audit.write_text(json.dumps({"candidates": [cand]}))

        def no_lsof(cmd, **kw):
            raise OSError("lsof missing")

        with mock.patch.object(c, "run", no_lsof):
            out = c.apply_cleanup(audit, [cand["id"]], confirm=c.CONFIRM_PHRASE, confirm_irreversible=None,
                                  confirm_history=c.CONFIRM_HISTORY_PHRASE)
        self.assertEqual(out["results"][0]["result"], "skipped")
        self.assertIn(f"{ONE}.jsonl", self.names())

    def test_really_open_session_stays(self):
        cand = self.history()[0].to_dict()
        with open(self.project / f"{TWO}.jsonl"):
            holder = __import__("subprocess").Popen(["/usr/bin/tail", "-f", str(self.project / f"{TWO}.jsonl")],
                                                    stdout=__import__("subprocess").DEVNULL)
        try:
            time.sleep(0.5)
            audit = self.tmp / "audit.json"
            audit.write_text(json.dumps({"candidates": [cand]}))
            c.apply_cleanup(audit, [cand["id"]], confirm=c.CONFIRM_PHRASE, confirm_irreversible=None,
                            confirm_history=c.CONFIRM_HISTORY_PHRASE)
        finally:
            holder.kill()
            holder.wait()
        self.assertIn(f"{TWO}.jsonl", self.names())

    def test_user_data_folder_does_not_claim_history_stays(self):
        inner = self.history()[0]
        outer = c.make_candidate(
            id="userdata:ai-tools:.claude", category="x", ecosystem="ai-tools", label="x",
            path=self.home / ".claude", risk=c.USERDATA, action=c.ACTION_REPORT_ONLY,
            reason="x", evidence=[], regeneration_cost="x")
        c.carve_out_nested([outer, inner])
        text = " ".join(outer.evidence)
        self.assertNotIn("in place", text)
        self.assertIn("removing this whole folder removes it too", text)

    def test_report_footer_keeps_history_out_of_actionable(self):
        payload = c.build_audit_payload(rec_claude.inspect(self.home, []), host_notes={})
        self.assertEqual(payload["actionable_bytes"], 0)
        self.assertIn("Actionable candidate size: **0.0 GiB**", c.markdown_report(payload))


if __name__ == "__main__":
    unittest.main()
