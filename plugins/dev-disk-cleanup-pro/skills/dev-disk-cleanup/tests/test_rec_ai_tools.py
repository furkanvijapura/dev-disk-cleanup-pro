"""Codex, Cursor, Gemini and Antigravity: caches, and old chats behind their own yes."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from test_rec_claude import Base, age, c, fill
import rec_ai_tools

U1 = "11111111-1111-1111-1111-111111111111"
CUR = "Library/Application Support/Cursor"
ANTI = "Library/Application Support/Antigravity"
BACKUP = f"{CUR}/User/globalStorage/state.vscdb.backup"
DB = f"{CUR}/User/globalStorage/state.vscdb"
CACHES = [".codex/log", f"{CUR}/DawnWebGPUCache", f"{CUR}/Partitions/browser/Cache",
          f"{CUR}/Partitions/browser/Code Cache", f"{ANTI}/Cache", f"{ANTI}/Partitions/hub/GPUCache"]
CHATS = [".codex/sessions/2026/01/02/rollout-a.jsonl", ".gemini/tmp/abc/chats/one.json",
         f".cursor/projects/p/agent-transcripts/{U1}/{U1}.jsonl", f".gemini/antigravity/conversations/{U1}.db"]
PRIVATE = [".codex/auth.json", ".codex/config.toml", ".codex/memories/m.md", ".gemini/antigravity/knowledge/k.md",
           ".cursor/extensions/e/x", ".cursor/worktrees/w/x", ".cursor/mcp.json", f"{CUR}/Local Storage/x",
           f"{CUR}/Partitions/browser/IndexedDB/x"]


class AiBase(Base):
    def build(self, *rels, old=True):
        for rel in rels:
            path = self.home / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
            if old:
                age(path.parent if "agent-transcripts" in rel else path)  # a Cursor session is its folder

    def find(self, **kw):
        return {x.id: x for x in rec_ai_tools.inspect(self.home, [], **kw)}

    def apply(self, cand, history=c.CONFIRM_HISTORY_PHRASE, busy=()):
        audit = self.tmp / "audit.json"
        audit.write_text(json.dumps({"candidates": [cand.to_dict()]}))
        with mock.patch.object(c, "open_paths_under", lambda path, **kw: []), \
                mock.patch.object(c, "blocking_processes", lambda patterns: list(busy)):
            return c.apply_cleanup(audit, [cand.id], confirm=c.CONFIRM_PHRASE,
                                   confirm_irreversible=None, confirm_history=history)["results"][0]


class OfferTest(AiBase):
    def test_offers_only_the_listed_paths(self):
        for rel in CACHES:
            fill(self.home / rel)
        self.build(*CHATS, *PRIVATE, BACKUP, DB)
        found = self.find()
        expected = CACHES + [BACKUP, ".codex/sessions", ".gemini/tmp/abc/chats",
                             ".cursor/projects/p/agent-transcripts", ".gemini/antigravity/conversations"]
        self.assertEqual(sorted(x.path for x in found.values()), sorted(str(self.home / r) for r in expected))
        for x in found.values():
            self.assertEqual(x.risk, c.REGENERABLE if ":cache:" in x.id else c.HISTORY, x.id)

    def test_nothing_there_lists_nothing(self):
        self.assertEqual(self.find(), {})

    def test_app_blockers(self):
        self.build(*CHATS)
        found = self.find()
        self.assertEqual(found["cursor:history:p"].blocking_patterns, c.CURSOR_BLOCKERS)
        self.assertEqual(found["antigravity:history:antigravity"].blocking_patterns, c.ANTIGRAVITY_BLOCKERS)
        self.assertIsNone(found["codex:history:sessions"].blocking_patterns)


class ApplyTest(AiBase):
    def test_history_respects_age(self):
        self.build(CHATS[0], old=False)
        age(self.home / CHATS[0], os.stat(self.home / CHATS[0]).st_mtime - 10 * 86400)
        self.assertEqual(self.find(), {})
        self.assertIn("codex:history:sessions", self.find(history_days=7))

    def test_history_needs_its_own_confirmation(self):
        self.build(CHATS[0], BACKUP, DB)
        for cand in self.find().values():
            with self.assertRaises(RuntimeError):
                self.apply(cand, history=None)

    def test_old_chats_move(self):
        self.build(CHATS[0])
        self.assertEqual(self.apply(self.find()["codex:history:sessions"])["result"], "moved-to-trash")
        self.assertFalse((self.home / CHATS[0]).exists())

    def test_backup_moves_and_database_stays(self):
        self.build(BACKUP, DB)
        self.assertEqual(self.apply(self.find()["cursor:history:database-backup"])["result"], "moved-to-trash")
        self.assertTrue((self.home / DB).exists())

    def test_backup_needs_live_database(self):
        self.build(BACKUP)
        self.assertEqual(self.find(), {})
        self.build(DB)
        cand = self.find()["cursor:history:database-backup"]
        (self.home / DB).unlink()
        self.assertEqual(self.apply(cand)["result"], "skipped")
        self.assertTrue((self.home / BACKUP).exists())

    def test_backup_stays_when_the_live_database_is_empty(self):
        self.build(DB)
        (self.home / BACKUP).write_text("x" * 1000)
        (self.home / DB).write_text("")
        self.assertEqual(self.find(), {})
        (self.home / DB).write_text("y" * 1000)
        cand = self.find()["cursor:history:database-backup"]
        (self.home / DB).write_text("")
        self.assertEqual(self.apply(cand)["result"], "skipped")

    def test_parent_cursor_opened_on_a_folder_counts(self):
        exe = "/Applications/Cursor.app/Contents/MacOS/Cursor"
        table = [(10, 1, "Cursor", f"{exe} /Users/me/app"), (os.getpid(), 10, "python3", "python3 x.py")]
        with mock.patch.object(c, "_process_table", lambda: table):
            self.assertTrue(c.blocking_processes(c.CURSOR_BLOCKERS))

    def test_running_app_skips(self):
        self.build(BACKUP, DB)
        result = self.apply(self.find()["cursor:history:database-backup"], busy=["1  Cursor"])
        self.assertEqual(result["result"], "skipped")

    def test_parent_app_counts_as_running(self):
        for name, patterns in (("Cursor", c.CURSOR_BLOCKERS), ("Antigravity", c.ANTIGRAVITY_BLOCKERS)):
            exe = f"/Applications/{name}.app/Contents/MacOS/{name}"
            table = [(10, 1, exe, exe), (os.getpid(), 10, "python3", "python3 x.py")]
            with mock.patch.object(c, "_process_table", lambda: table):
                self.assertTrue(c.blocking_processes(patterns), name)


if __name__ == "__main__":
    unittest.main()
