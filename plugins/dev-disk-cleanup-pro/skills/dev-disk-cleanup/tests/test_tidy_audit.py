"""What the read-only tidy audit lists, and how sure it says it is."""
import json
import unittest

from tidy_fixture import Project, tidy


class RatingTest(Project):
    def test_docs_data_and_age(self):
        self.write("notes.md")
        self.write("data.json")
        self.commit()
        self.write("newer.json", days=30)
        self.write("fresh.json", days=5)
        self.assertEqual(self.ratings(), {"notes.md": "low", "data.json": "medium", "newer.json": "low"})

    def test_backups(self):
        self.write("a.json")
        self.write("main.py", "open('a.json'); open('c.json.bak')")
        self.write("a.json.bak", "old a")
        self.write("b.json.bak", "old b")
        self.write("c.json.bak", "old c")
        self.commit()
        self.assertEqual(self.ratings(), {"a.json.bak": "high", "b.json.bak": "medium", "c.json.bak": "low"})

    def test_copy_name_without_sibling_is_an_ordinary_file(self):
        self.write("report 2.csv")
        [f] = self.audit()["files"]
        self.assertEqual(f["kind"], "data")

    def test_untracked_log_and_convention_folder(self):
        self.write("public/x.png")
        self.commit()
        self.write("app.log", days=2)
        self.write("main.py", "app = 1")
        self.assertEqual(self.ratings(), {"public/x.png": "low", "app.log": "high"})

    def test_mentions(self):
        for name in ("logo.png", "ci.json", "env.json", "my photo.png", "Cover.PNG", "icon.png", "a.json"):
            self.write(name)
        self.write("main.py", "logo.png my%20photo.png cover.png 'icon' data.json")
        self.write(".github/workflows/ci.yml", "run: cat ci.json")
        self.write(".env", "FILE=env.json")
        self.commit()
        self.assertEqual(self.ratings(), {"icon.png": "low", "a.json": "medium"})

    def test_duplicate_of_mentioned_file(self):
        self.write("a.png", "same")
        self.write("b.png", "same")
        self.write("main.py", "a.png")
        self.commit()
        self.assertEqual(self.ratings(), {"a.png": "low", "b.png": "high"})

    def test_unicode_name_is_exact(self):
        self.write("bild ü.png")
        self.commit()
        self.assertEqual(list(self.ratings()), ["bild ü.png"])


class NeverListedTest(Project):
    def test_skipped_places_and_states(self):
        for rel in ("node_modules/p/x.json", "tests/__snapshots__/s.png", "A.xcassets/i.png",
                    "android/app/src/main/res/drawable/i.png", "build/out.json", ".vscode/s.json",
                    "package.json", "key.pem.bak", "edited.json", "src/App.swift"):
            self.write(rel)
        self.commit()
        self.write("edited.json", "changed")
        self.write("staged.json")
        self.git("add", "staged.json")
        self.write("lib/.git/HEAD", "x")
        self.write("lib/inside.json")
        self.write("real.txt", "t", days=200)
        (self.root / "link.json").symlink_to(self.root / "real.txt")
        self.assertEqual(list(self.ratings()), ["real.txt"])

    def test_report_is_written_and_never_quotes_env(self):
        self.write("old.md")
        self.write(".env", "TOKEN=hunter2 secret.json")
        out = self.root / ".tidy-audit"
        self.assertEqual(tidy.main(["audit", "--project", str(self.root)]), 0)
        report = (out / "tidy-report.md").read_text()
        self.assertIn("old.md", report)
        self.assertNotIn("hunter2", report + (out / "tidy.json").read_text())
        # a second run does not count its own report as a mention
        self.assertEqual(list(self.ratings()), ["old.md"])
        self.assertEqual(json.loads((out / "tidy.json").read_text())["files"][0]["git"], "untracked")


class SymlinkTest(Project):
    def test_symlinked_report_folder_is_refused(self):
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        (self.root / ".tidy-audit").symlink_to(elsewhere)
        self.assertEqual(tidy.main(["audit", "--project", str(self.root)]), 1)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_symlinked_report_files_are_replaced_not_followed(self):
        target = self.tmp / "zshrc"
        target.write_text("mine")
        out = self.root / ".tidy-audit"
        out.mkdir()
        for name in (".gitignore", "tidy.json", "tidy-report.md"):
            (out / name).symlink_to(target)
        self.assertEqual(tidy.main(["audit", "--project", str(self.root)]), 0)
        self.assertEqual(target.read_text(), "mine")
        self.assertEqual([x.name for x in out.iterdir() if x.is_symlink()], [])


if __name__ == "__main__":
    unittest.main()
