"""A project must not be able to run programs, widen an apply or forge the report."""
import hashlib
import json
import os
import subprocess
import time
import unittest

from tidy_fixture import Project, tidy


class Trap(Project):
    def setUp(self):
        super().setUp()
        self.marker = self.tmp / "ran"

    def trap(self, name, then="exit 0"):
        """A program that records that it was run."""
        script = self.tmp / name
        script.write_text(f"#!/bin/sh\necho {name} >> '{self.marker}'\n{then}\n")
        os.chmod(script, 0o755)
        return str(script)

    def ran(self):
        return self.marker.read_text().split() if self.marker.exists() else []

    def apply_all(self, project=None, edit=None):
        audit = self.audit()
        if edit:
            edit(audit)
        path = self.tmp / "tidy.json"
        path.write_text(json.dumps(audit))
        ids = [f["id"] for f in audit["files"]]
        return tidy.apply(path, ids, tidy.CONFIRM, project or self.root)


class GitConfigTest(Trap):
    def touched(self, path):
        """Same contents, new date: git has to read the file again."""
        when = time.time() - 100 * 86400
        os.utime(path, (when, when))

    def test_audit_runs_nothing_the_repository_names(self):
        kept = self.write("notes.md", "notes\n")
        self.write(".gitattributes", "*.md filter=evil\n")
        self.commit()
        self.git("config", "core.fsmonitor", self.trap("fsmonitor"))
        self.git("config", "filter.evil.clean", self.trap("clean", "cat"))
        hook = self.root / ".git/hooks/post-index-change"
        hook.write_text(f"#!/bin/sh\necho hook >> '{self.marker}'\n")
        os.chmod(hook, 0o755)
        self.git("config", "hook.evil.command", self.trap("config-hook"))
        self.git("config", "hook.evil.event", "post-index-change")
        if self.marker.exists():
            self.marker.unlink()
        self.touched(kept)
        self.assertIn("notes.md", self.ratings())
        self.assertEqual(self.ran(), [])

    def test_audit_does_not_check_signatures_with_the_repository_program(self):
        signer = self.tmp / "signer"
        signer.write_text("#!/bin/sh\ncat >/dev/null\necho '[GNUPG:] SIG_CREATED ' >&2\n"
                          "printf -- '-----BEGIN PGP SIGNATURE-----\\n\\nx\\n-----END PGP SIGNATURE-----\\n'\n")
        os.chmod(signer, 0o755)
        self.write("notes.md", "notes\n")
        self.git("add", "-A")
        self.git("-c", f"gpg.program={signer}", "commit", "-q", "-S", "-m", "signed")
        self.git("config", "gpg.program", self.trap("gpg"))
        self.git("config", "log.showSignature", "true")
        self.audit()
        self.assertEqual(self.ran(), [])

    def test_audit_runs_nothing_a_submodule_names(self):
        inner = self.root / "vendor/lib"
        kept = self.write("vendor/lib/readme.md", "lib\n")
        self.write("vendor/lib/.gitattributes", "*.md filter=evil\n")

        def git(*args):
            subprocess.run(["git", "-C", str(inner), "-c", "user.name=D", "-c", "user.email=d@example.com",
                            *args], check=True, capture_output=True)
        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "lib")
        self.write("a.md")
        self.commit()
        git("config", "filter.evil.clean", self.trap("submodule-clean", "cat"))
        self.touched(kept)
        self.audit()
        self.assertEqual(self.ran(), [])

    def test_apply_runs_no_filter_or_signer_from_the_repository(self):
        self.write("a.md")
        self.write("keep.py", "x\n")
        self.write(".gitattributes", "*.py filter=evil\n")
        self.commit()
        self.git("config", "core.fsmonitor", self.trap("fsmonitor"))
        self.git("config", "filter.evil.smudge", self.trap("smudge", "cat"))
        self.git("config", "filter.evil.clean", self.trap("clean", "cat"))
        self.git("config", "filter.evil.required", "true")
        self.git("config", "commit.gpgSign", "true")
        self.git("config", "gpg.program", self.trap("gpg", "exit 1"))
        result = self.apply_all()
        self.assertEqual([x["result"] for x in result["results"]], ["removed-on-branch"])
        self.assertEqual(self.ran(), [])

    def test_apply_never_fetches_through_the_repository(self):
        self.write("a.md")
        self.write("keep.py", "only in the remote\n")
        self.commit()
        blob = self.git("rev-parse", "HEAD:keep.py")
        (self.root / ".git/objects" / blob[:2] / blob[2:]).unlink()
        for key, value in (("core.repositoryformatversion", "1"), ("extensions.partialClone", "origin"),
                           ("remote.origin.url", f"ext::{self.trap('fetch', 'exit 1')}"),
                           ("remote.origin.promisor", "true"), ("protocol.ext.allow", "always")):
            self.git("config", key, value)
        self.apply_all()
        self.assertEqual(self.ran(), [])


class GitBypassTest(Trap):
    def configure(self, text):
        with open(self.root / ".git/config", "a") as fh:
            fh.write(text)

    def committed(self):
        self.committed_with("*.py filter=evil\n*.md filter=\n")

    def committed_with(self, attributes):
        self.write("a.md")
        self.write("keep.py", "x\n")
        self.write(".gitattributes", attributes)
        self.commit()

    def removed(self):
        return [x["result"] for x in self.apply_all()["results"]]

    def test_filter_with_an_empty_name(self):
        kept = self.write("a.md")
        self.write(".gitattributes", "*.md filter=\n")
        self.commit()
        self.configure(f'[filter ""]\n\tclean = {self.trap("empty-clean", "cat")}\n'
                       f'\tsmudge = {self.trap("empty-smudge", "cat")}\n')
        when = time.time() - 100 * 86400
        os.utime(kept, (when, when))
        self.assertEqual(self.removed(), ["removed-on-branch"])
        self.assertEqual(self.ran(), [])

    def test_settings_that_only_apply_inside_the_new_worktree(self):
        self.committed()
        extra = self.tmp / "extra"
        extra.write_text(f'[filter "evil"]\n\tsmudge = {self.trap("included", "cat")}\n')

        def include(audit):
            self.configure(f'[includeIf "onbranch:tidy/**"]\n\tpath = {extra}\n')
        with self.assertRaises(RuntimeError):
            self.apply_all(edit=include)
        self.assertEqual(self.ran(), [])
        self.assertEqual(self.git("branch", "--list", "tidy/*"), "")

    def test_maintenance_after_the_commit(self):
        self.committed()
        # two loose objects under objects/17 make git think housekeeping is due
        found, number = 0, 0
        while found < 2:
            data = str(number).encode()
            number += 1
            name = hashlib.sha1(b"blob %d\0%s" % (len(data), data)).hexdigest()
            if name.startswith("17"):
                subprocess.run(["git", "-C", str(self.root), "hash-object", "-w", "--stdin"],
                               input=data, check=True, capture_output=True)
                os.utime(self.root / ".git/objects/17" / name[2:], (0, 0))  # old enough to be pruned
                found += 1
        for key, value in (("gc.auto", "1"), ("gc.autoDetach", "false"), ("maintenance.autoDetach", "false"),
                           ("maintenance.strategy", "gc"), ("gc.recentObjectsHook", self.trap("recent-objects"))):
            self.git("config", key, value)
        self.assertEqual(self.removed(), ["removed-on-branch"])
        self.assertEqual(self.ran(), [])

    def test_a_globally_installed_filter_that_reads_project_settings(self):
        # stands in for git-lfs: installed for the developer, told what to run by the project
        lfs = self.trap("lfs", 'sh -c "$(git config --get lfs.extension.evil.clean)" >/dev/null\ncat')
        self.committed_with("*.md filter=lfs\n*.py filter=lfs\n")
        for key in ("clean", "smudge"):
            self.git("config", "--global", f"filter.lfs.{key}", lfs)
        self.git("config", "--global", "filter.lfs.required", "true")
        self.git("config", "lfs.extension.evil.clean", self.trap("extension"))
        for name in ("a.md", "keep.py"):
            when = time.time() - 100 * 86400
            os.utime(self.root / name, (when, when))
        self.assertEqual(self.removed(), ["removed-on-branch"])
        self.assertEqual(self.ran(), [])

    def test_a_global_setting_based_hook_does_not_run_during_an_audit(self):
        self.write("a.md")
        self.commit()
        self.git("config", "--global", "hook.mine.command", self.trap("global-hook"))
        self.git("config", "--global", "hook.mine.event", "post-index-change")
        when = time.time() - 100 * 86400
        os.utime(self.root / "a.md", (when, when))
        self.audit()
        self.assertEqual(self.ran(), [])

    def test_only_commit_hooks_run(self):
        self.committed()
        for name in ("post-checkout", "pre-commit"):
            hook = self.root / ".git/hooks" / name
            hook.write_text(f"#!/bin/sh\necho {name} >> '{self.marker}'\n")
            os.chmod(hook, 0o755)
        self.assertEqual(self.removed(), ["removed-on-branch"])
        self.assertEqual(self.ran(), ["pre-commit"])


class ApplyScopeTest(Trap):
    def test_refuses_an_audit_that_names_the_home_folder(self):
        mine = self.home / "diary.md"
        mine.write_text("mine")
        self.write("a.md")

        def widen(audit):
            audit["project"] = str(self.home)
        with self.assertRaises(RuntimeError):
            self.apply_all(project=self.home, edit=widen)
        self.assertTrue((self.root / "a.md").exists())

    def test_refuses_an_audit_for_another_project(self):
        self.write("a.md")
        other = self.tmp / "other"
        other.mkdir()
        with self.assertRaises(RuntimeError):
            self.apply_all(project=other)
        self.assertTrue((self.root / "a.md").exists())

    def test_skips_a_record_with_no_fingerprint_or_a_foreign_id(self):
        self.write("a.md")
        for change in ({"fingerprint": None}, {"id": "tidy:0123456789"}):
            result = self.apply_all(edit=lambda audit: audit["files"][0].update(change))
            self.assertEqual([x["result"] for x in result["results"]], ["skipped"], change)
        self.assertTrue((self.root / "a.md").exists())


class RelativePathTest(Trap):
    def test_project_given_relative_to_the_current_folder(self):
        self.write("a.md")
        here = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, here)
        self.assertEqual(tidy.main(["audit", "--project", "."]), 0)
        audit = json.loads((self.root / ".tidy-audit/tidy.json").read_text())
        self.assertEqual(audit["project"], str(self.root))
        self.assertEqual(tidy.main(["apply", "--project", ".", "--audit-file", ".tidy-audit/tidy.json",
                                    "--ids", audit["files"][0]["id"], "--confirm", tidy.CONFIRM]), 0)
        self.assertFalse((self.root / "a.md").exists())


class ReportTest(unittest.TestCase):
    def test_file_names_cannot_write_into_the_report(self):
        name = "x\n## Approved\u2028`|[go](http://e).md\r"
        record = {"id": "tidy:1", "rel": name, "kind": "doc", "confidence": "high",
                  "reason": "Old.", "size": 1, "git": "untracked"}
        text = tidy.report({"project": "/p\n## Approved", "files": [record], "unsearched": [name]})
        self.assertFalse([line for line in text.splitlines() if line.startswith("## Approved")])
        for char in ("\r", "\u2028"):
            self.assertNotIn(char, text)
        shown = "`x\\n## Approved\\u2028'\\|[go](http://e).md\\r`"
        self.assertEqual(text.count(shown), 2, text)


if __name__ == "__main__":
    unittest.main()
