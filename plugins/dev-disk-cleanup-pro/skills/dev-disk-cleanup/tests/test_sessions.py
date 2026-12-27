"""Chat folder layouts for every tool, and moving old sessions out of them."""
import time
import unittest
from unittest import mock

from test_rec_claude import Base, age, c
import _sessions as s

U1 = "11111111-1111-1111-1111-111111111111"
U2 = "22222222-2222-2222-2222-222222222222"


class SessionsBase(Base):
    def put(self, rel, old=True):
        path = self.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
        if old:
            age(path)
        return path

    def trash_all(self, kind, folder):
        paths = [p for group in s.groups(kind, folder).values() for p in group]
        cand = {"path": str(folder), "sidecar_paths": [str(p) for p in paths],
                "unchanged_since": time.time() - 30 * 86400}
        with mock.patch.object(c, "open_paths_under", lambda path, **kw: []):
            return c.trash_sessions(cand, self.home)


class LayoutTest(SessionsBase):
    def test_codex_groups_each_rollout(self):
        self.put(".codex/sessions/2026/01/02/rollout-a.jsonl")
        self.put(".codex/sessions/2026/03/04/rollout-b.jsonl")
        self.put(".codex/sessions/2026/03/04/notes.txt")
        self.assertEqual(len(s.groups("codex", self.home / ".codex/sessions")), 2)

    def test_gemini_groups_each_file(self):
        self.put(".gemini/tmp/abc/chats/one.json")
        self.assertEqual(s.chat_folders(self.home), [("gemini", self.home / ".gemini/tmp/abc/chats")])
        self.assertEqual(list(s.groups("gemini", self.home / ".gemini/tmp/abc/chats")), ["one.json"])

    def test_antigravity_group_holds_all_parts(self):
        base = ".gemini/antigravity"
        for rel in (f"conversations/{U1}.db", f"conversations/{U1}.db-wal", f"conversations/{U1}.db-shm",
                    f"annotations/{U1}.pbtxt", f"brain/{U1}/plan.md", f"knowledge/{U1}/keep.md"):
            self.put(f"{base}/{rel}")
        groups = s.groups("antigravity", self.home / base / "conversations")
        self.assertEqual(list(groups), [U1])
        self.assertEqual(sorted(p.relative_to(self.home / base).as_posix() for p in groups[U1]),
                         [f"annotations/{U1}.pbtxt", f"brain/{U1}", f"conversations/{U1}.db",
                          f"conversations/{U1}.db-shm", f"conversations/{U1}.db-wal"])

    def test_cursor_group_is_the_uuid_folder(self):
        self.put(f".cursor/projects/p/agent-transcripts/{U1}/{U1}.jsonl")
        folder = self.home / ".cursor/projects/p/agent-transcripts"
        self.assertEqual(s.groups("cursor", folder), {U1: [folder / U1]})

    def test_symlinked_folder_not_listed(self):
        (self.tmp / "elsewhere").mkdir()
        (self.home / ".codex").mkdir()
        (self.home / ".codex/sessions").symlink_to(self.tmp / "elsewhere")
        self.assertEqual(s.chat_folders(self.home), [])


class TrashTest(SessionsBase):
    def test_old_sessions_move(self):
        path = self.put(".codex/sessions/2026/01/02/rollout-a.jsonl")
        moved, _ = self.trash_all("codex", self.home / ".codex/sessions")
        self.assertEqual(len(moved), 1)
        self.assertFalse(path.exists())

    def test_recently_changed_session_stays(self):
        path = self.put(".codex/sessions/2026/01/02/rollout-a.jsonl", old=False)
        moved, _ = self.trash_all("codex", self.home / ".codex/sessions")
        self.assertEqual(moved, [])
        self.assertTrue(path.exists())

    def test_recent_wal_keeps_whole_group(self):
        db = self.put(f".gemini/antigravity/conversations/{U1}.db")
        self.put(f".gemini/antigravity/conversations/{U1}.db-wal", old=False)
        moved, _ = self.trash_all("antigravity", db.parent)
        self.assertEqual(moved, [])
        self.assertTrue(db.exists())

    def test_unknown_folder_refused(self):
        (self.home / "Documents").mkdir()
        with self.assertRaisesRegex(RuntimeError, "refusing"):
            c.trash_sessions({"path": str(self.home / "Documents"), "unchanged_since": 1.0}, self.home)


if __name__ == "__main__":
    unittest.main()
