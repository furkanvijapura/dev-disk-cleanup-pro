"""Removing approved files: Trash for untracked, a new branch for tracked."""
import datetime as dt
import json
import os
import time
import unittest

from tidy_fixture import Project, tidy


class Apply(Project):
    def run_apply(self, *rels, confirm=tidy.CONFIRM, edit=None):
        audit = self.audit()
        if edit:
            edit(audit)
        by_rel = {f["rel"]: f["id"] for f in audit["files"]}
        path = self.tmp / "tidy.json"
        path.write_text(json.dumps(audit))
        result = tidy.apply(path, [by_rel.get(x, x) for x in rels], confirm, self.root)
        outcome = {x["id"]: x["result"] for x in result["results"]}
        return result["branch"], [outcome[by_rel.get(x, x)] for x in rels]

    def tracked(self, branch):
        return self.git("ls-tree", "-r", "--name-only", branch).splitlines()


class ApplyTest(Apply):
    def test_untracked_goes_to_trash(self):
        self.write("old [1].md")
        self.git("commit", "-q", "--allow-empty", "-m", "setup")
        self.assertEqual(self.run_apply("old [1].md"), (None, ["moved-to-trash"]))
        self.assertFalse((self.root / "old [1].md").exists())
        self.assertTrue((self.home / ".Trash/old [1].md").exists())

    def test_tracked_removed_on_new_branch(self):
        self.write("old [1].md")
        self.write("keep.py", "x")
        self.commit()
        head = self.git("rev-parse", "HEAD")
        branch, results = self.run_apply("old [1].md")
        self.assertEqual(results, ["removed-on-branch"])
        self.assertEqual(branch, f"tidy/{dt.date.today().isoformat()}")
        self.assertEqual(self.tracked(branch), ["keep.py"])
        self.assertTrue((self.root / "old [1].md").exists())
        self.assertEqual((self.git("rev-parse", "HEAD"), self.git("branch", "--show-current")), (head, "main"))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)
        self.assertEqual(self.git("log", "-1", "--format=%B|%ae", branch),
                         "chore(tidy): Remove 1 unused file\n|dev@example.com")

    def test_second_run_gets_suffixed_branch(self):
        self.write("a.md")
        self.commit()
        first, _ = self.run_apply("a.md")
        second, _ = self.run_apply("a.md")
        self.assertEqual(second, first + "-2")

    def test_changed_file_skipped_others_proceed(self):
        self.write("a.md", "1111")
        self.write("b.md")

        def touch(audit):
            (self.root / "a.md").write_text("2222")
        self.assertEqual(self.run_apply("a.md", "b.md", edit=touch)[1], ["skipped", "moved-to-trash"])
        self.assertTrue((self.root / "a.md").exists())

    def test_unknown_id_and_wrong_confirmation(self):
        self.write("a.md")
        self.assertEqual(self.run_apply("tidy:nope")[1], ["skipped"])
        with self.assertRaises(RuntimeError):
            self.run_apply("a.md", confirm="yes")

    def test_never_removes_every_duplicate(self):
        self.write("a.png", "same")
        self.write("b.png", "same")
        self.assertEqual(self.run_apply("a.png", "b.png")[1], ["skipped", "skipped"])
        self.assertEqual(self.run_apply("b.png")[1], ["moved-to-trash"])

    def test_failing_hook_removes_nothing_and_deletes_branch(self):
        self.write("a.md")
        self.commit()
        hook = self.root / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\necho no >&2\nexit 1\n")
        os.chmod(hook, 0o755)
        branch, results = self.run_apply("a.md")
        self.assertEqual((branch, results), (None, ["skipped"]))
        self.assertEqual(self.git("branch", "--list", "tidy/*"), "")
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)

    def test_repo_with_no_commits_uses_trash_and_keeps_staged(self):
        self.write("staged.md")
        self.git("add", "staged.md")
        self.write("loose.md")
        self.assertEqual(self.ratings(), {"loose.md": "low"})
        self.assertEqual(self.run_apply("loose.md"), (None, ["moved-to-trash"]))

    def test_folder_without_git(self):
        import shutil
        shutil.rmtree(self.root / ".git")
        self.write("a.md")
        self.assertEqual(self.run_apply("a.md"), (None, ["moved-to-trash"]))

    def test_edited_audit_cannot_remove_protected_or_outside_path(self):
        self.write("a.md")
        outside = self.tmp / "outside.md"
        outside.write_text("mine")
        self.write(".env", "KEY=1")
        for target in (outside, self.root / ".env"):
            def redirect(audit, target=target):
                st = target.stat()
                rel = os.path.relpath(target, self.root)
                audit["files"][0].update(path=str(target), rel=rel, id=tidy.file_id(rel),
                                         size=st.st_size, mtime_ns=st.st_mtime_ns,
                                         fingerprint={"device": st.st_dev, "inode": st.st_ino})
            rel = os.path.relpath(target, self.root)
            self.assertEqual(self.run_apply(rel, edit=redirect)[1], ["skipped"])
            self.assertTrue(target.exists())


if __name__ == "__main__":
    unittest.main()
