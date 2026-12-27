"""The disk audit must not run programs a scanned project names, and must leave
alone what git cannot vouch for."""
import json
import os
import shutil
import unittest
from dataclasses import asdict
from pathlib import Path

from test_project_artifacts import ProjectMixin, age_tree, git

import _core as c  # noqa: E402  (path set up by the import above)
import rec_git_os  # noqa: E402
import rec_project_artifacts as pa  # noqa: E402


@unittest.skipUnless(shutil.which("git"), "needs git")
class GitSafety(ProjectMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.marker = self.tmp / "ran"
        self.proj = self.project("web", {
            "package.json": "{}", ".gitignore": "/build\n", "build/app.js": "x",
            "notes.txt": "n", ".gitattributes": "*.txt filter=evil\n"})
        git(self.proj, "init", "-q")
        git(self.proj, "add", "package.json", ".gitignore", ".gitattributes", "notes.txt")
        git(self.proj, "commit", "-q", "-m", "init")

    def trap(self, name, then="exit 0"):
        script = self.tmp / name
        script.write_text(f"#!/bin/sh\necho {name} >> '{self.marker}'\n{then}\n")
        os.chmod(script, 0o755)
        return str(script)

    def hook(self, name):
        path = self.proj / ".git/hooks" / name
        path.write_text(f"#!/bin/sh\necho {name} >> '{self.marker}'\n")
        os.chmod(path, 0o755)

    def ran(self):
        return self.marker.read_text().split() if self.marker.exists() else []

    def labels(self):
        age_tree(self.root, 200)
        return {os.path.relpath(x.path, self.root) for x in pa.inspect(self.tmp, [self.root]) if x.path}

    def test_audit_runs_nothing_the_repository_names(self):
        git(self.proj, "config", "core.fsmonitor", self.trap("fsmonitor"))
        git(self.proj, "config", "filter.evil.clean", self.trap("clean", "cat"))
        self.hook("post-index-change")
        if self.marker.exists():
            self.marker.unlink()
        self.assertIn("web/build", self.labels())
        rec_git_os.inspect(self.tmp, [self.root])
        self.assertEqual(self.ran(), [])

    def test_audit_runs_nothing_a_submodule_names_and_still_sees_its_changes(self):
        inner = self.proj / "vendor/lib"
        inner.mkdir(parents=True)
        (inner / "readme.txt").write_text("lib\n")
        (inner / ".gitattributes").write_text("*.txt filter=evil\n")
        git(inner, "init", "-q")
        git(inner, "add", "-A")
        git(inner, "commit", "-q", "-m", "lib")
        git(self.proj, "add", "vendor/lib")
        git(self.proj, "commit", "-q", "-m", "sub")
        self.assertFalse(pa._git_is_active(self.proj), "a clean project is not active")
        git(inner, "config", "filter.evil.clean", self.trap("submodule-clean", "cat"))
        age_tree(self.root, 100)
        pa._git_is_active(self.proj)
        self.assertEqual(self.ran(), [])
        (inner / "readme.txt").write_text("changed\n")
        self.assertTrue(pa._git_is_active(self.proj))

    def test_committed_folder_is_kept_when_git_cannot_answer(self):
        (self.proj / ".next").mkdir()
        (self.proj / ".next/cache.js").write_text("committed")
        git(self.proj, "add", "-f", ".next/cache.js")
        git(self.proj, "commit", "-q", "-m", "next")
        (self.proj / ".git/index").write_bytes(b"damaged")
        self.assertNotIn("web/.next", self.labels())
        self.assertTrue(pa._git_is_active(self.proj))

    def test_setting_that_cannot_be_switched_off_keeps_the_project(self):
        git(self.proj, "config", "filter.a=b.clean", self.trap("odd", "cat"))
        self.assertTrue(c.git_tracks_anything_under(self.proj / "notes.txt"))
        self.assertTrue(pa._git_is_active(self.proj))
        self.assertEqual(self.ran(), [])

    def test_git_maintenance_runs_nothing_the_repository_names(self):
        git(self.proj, "config", "core.fsmonitor", self.trap("fsmonitor"))
        self.hook("reference-transaction")
        cand = c.make_candidate(
            id="git:gc:web:1", category="Git maintenance", ecosystem="git", label="web",
            path=self.proj / ".git", risk=c.REGENERABLE, action=c.ACTION_COMMAND, reason="r",
            evidence=[], regeneration_cost="None", command=["git", "-C", str(self.proj), "gc"])
        audit = self.tmp / "audit.json"
        audit.write_text(json.dumps({"candidates": [asdict(cand)]}))
        if self.marker.exists():
            self.marker.unlink()
        result = c.apply_cleanup(audit, ["git:gc:web:1"], confirm=c.CONFIRM_PHRASE, confirm_irreversible=None)
        self.assertEqual(result["results"][0]["result"], "command-run", result)
        self.assertEqual(self.ran(), [])

    def test_git_maintenance_refuses_a_repository_that_names_a_gc_program(self):
        git(self.proj, "config", "gc.recentObjectsHook", self.trap("recent"))
        done = c.run_git(self.proj, "gc")
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(self.ran(), [])


if __name__ == "__main__":
    unittest.main()
