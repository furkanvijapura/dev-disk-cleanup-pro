"""Cases the review of tidy mode found: each one could lose a needed file or crash."""
import io
import os
import subprocess
import unicodedata
import unittest
from contextlib import redirect_stderr
from unittest import mock

from tidy_fixture import Project, tidy


class GitAnswersTest(Project):
    """A wrong or missing answer from git must never read as "git does not keep this"."""

    def test_decomposed_name_is_still_tracked(self):
        self.git("config", "core.precomposeunicode", "true")
        name = unicodedata.normalize("NFD", "résumé.md")
        self.write(name, "one")
        self.commit()
        self.assertEqual([f["git"] for f in self.audit()["files"]], ["clean"])
        self.write(name, "edited")
        self.assertEqual(self.ratings(), {})

    def test_letter_case_difference_is_still_tracked(self):
        self.write("Notes.md", "one")
        if not (self.root / "notes.md").exists():
            self.skipTest("on this disk the two spellings are two different files")
        self.commit()
        os.rename(self.root / "Notes.md", self.root / "notes.md")
        self.write("notes.md", "edited")
        self.assertEqual(self.ratings(), {})

    def test_damaged_index_stops_the_audit(self):
        self.write("a.md")
        self.commit()
        (self.root / ".git/index").write_bytes(b"garbage")
        with self.assertRaises(RuntimeError):
            self.audit()
        with redirect_stderr(io.StringIO()):
            self.assertEqual(tidy.main(["audit", "--project", str(self.root)]), 1)

    def test_unreadable_repository_stops_the_audit(self):
        self.write("a.md")
        import shutil
        shutil.rmtree(self.root / ".git")
        (self.root / ".git").write_text("gitdir: /nowhere")
        with self.assertRaises(RuntimeError):
            self.audit()

    def test_index_damaged_after_the_audit_removes_nothing(self):
        import json
        self.write("a.md")
        self.commit()
        audit = self.audit()
        path = self.tmp / "tidy.json"
        path.write_text(json.dumps(audit))
        (self.root / ".git/index").write_bytes(b"garbage")
        result = tidy.apply(path, [audit["files"][0]["id"]], tidy.CONFIRM, self.root)
        self.assertEqual(result["results"][0]["result"], "skipped")
        self.assertTrue((self.root / "a.md").exists())


class CopyNameTest(Project):
    def test_copy_named_files_keep_the_doubts_of_their_kind(self):
        for name in ("Icon.png", "Icon 2.png", "Plan.md", "Plan 2.md", "level.json", "level (1).json"):
            self.write(name)
        self.write("same.csv", "x")
        self.write("same copy.csv", "x")
        self.write("main.swift", 'Image("Icon 2"); "Icon.png" "Plan.md" "level.json" "same.csv"')
        self.commit()
        self.assertEqual(self.ratings(), {"Icon 2.png": "low", "Plan 2.md": "low",
                                          "level (1).json": "medium", "same copy.csv": "high",
                                          "same.csv": "low"})  # mentioned, but a duplicate


class NeverOfferedTest(Project):
    def test_secrets_conventions_and_bundles_are_not_listed(self):
        for rel in ("app-firebase-adminsdk-x1.json", "token.json", "passwords.csv", "id_rsa.bak",
                    "kubeconfig.bak", "prod.tfvars.bak", "recovery-codes.txt", "secrets/prod.json",
                    "eas.json", "renovate.json", "wrangler.json", "npm-shrinkwrap.json",
                    "apple-touch-icon-precomposed.png", "app/opengraph-image.png", "My.bundle/x.json",
                    "AppIcon.icon/icon.json", "app/src/debug/res/drawable/b.png"):
            self.write(rel)
        self.commit()
        self.assertEqual(self.ratings(), {})

    def test_folder_loaded_as_a_whole_is_low(self):
        self.write("tests/data/case1.json")
        self.write("frames/f_001.png")
        self.write("loader.py", "glob('tests/data/*.json')")
        self.commit()
        self.assertEqual(self.ratings(), {"tests/data/case1.json": "low", "frames/f_001.png": "low"})


class MentionTest(Project):
    def test_mentions_in_large_bin_built_encoded_and_utf16_files(self):
        for name in ("big.png", "bin.json", "built.json", "enc.png", "wide.png", "dot.json"):
            self.write(name)
        self.write("project.pbxproj", "big.png" + " " * (3 * 1024 * 1024))
        self.write("bin/cli.js", "bin.json")
        self.write("dist/kept.js", "built.json")
        self.write("page.html", "/_next/image?url=%2Fenc.png")
        (self.root / "Strings.strings").write_bytes('"wide.png"'.encode("utf-16"))
        self.write("conf.py", "settings.dot.json")
        self.commit()
        self.assertEqual(self.ratings(), {})

    def test_files_too_big_to_search_are_named(self):
        self.write("a.md")
        self.write("huge.py", "x" * 100)
        with mock.patch.object(tidy, "MAX_SEARCH_BYTES", 50):
            audit = self.audit()
        self.assertEqual(audit["unsearched"], ["huge.py"])
        self.assertIn("huge.py", tidy.report(audit))

    def test_custom_output_folder_is_still_searched(self):
        self.write("pic.png")
        self.write("docs/guide.html", "pic.png")
        self.commit()
        audit = tidy.build_audit(self.root, self.root / "docs", __import__("time").time())
        self.assertEqual(audit["files"], [])


class RobustTest(Project):
    def test_unreadable_files_do_not_crash(self):
        for name in ("a.png", "b.png"):
            os.chmod(self.write(name, "same"), 0)
        self.assertEqual(sorted(self.ratings()), ["a.png", "b.png"])

    def test_non_utf8_name_in_the_index(self):
        self.write("a.md")
        self.commit()
        blob = self.git("hash-object", "-w", "a.md")
        subprocess.run(["git", "-C", str(self.root), "update-index", "--index-info"], check=True,
                       input=b"100644 " + blob.encode() + b"\tbad\xff.txt\n")
        self.assertEqual(tidy.main(["audit", "--project", str(self.root)]), 0)

    def test_project_typed_in_the_wrong_letter_case(self):
        self.write("a.md")
        self.commit()
        audit = tidy.build_audit(self.tmp / "APP", self.tmp / "out", __import__("time").time())
        self.assertEqual([(f["rel"], f["git"]) for f in audit["files"]], [("a.md", "clean")])

    def test_slow_git_is_an_error_not_a_crash(self):
        self.write("a.md")
        with mock.patch.object(tidy.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 1)), \
                redirect_stderr(io.StringIO()):
            self.assertEqual(tidy.main(["audit", "--project", str(self.root)]), 1)

    def test_home_folder_and_above_are_refused(self):
        for folder in (self.home, self.tmp):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(tidy.main(["audit", "--project", str(folder)]), 1, folder)
        self.assertFalse((self.home / ".tidy-audit").exists())


if __name__ == "__main__":
    unittest.main()
