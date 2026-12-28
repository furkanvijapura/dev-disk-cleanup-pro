"""Which files "tidy my project" looks at, and which it never offers."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import tidy_rules as r  # noqa: E402


class NamesTest(unittest.TestCase):
    def test_kinds(self):
        expected = {"a/notes.md": "doc", "d.json": "data", "p.PNG": "image", "x.log.3": "log",
                    "main.py.orig": "backup", "a~": "backup", "shot (1).png": "backup", "main.py": None,
                    "View 2.swift": None}
        for rel, kind in expected.items():
            self.assertEqual(r.kind_of(rel), kind, rel)

    def test_original_name(self):
        for name, original in {"a.json.bak": "a.json", "a copy.json": "a.json", "a (2).md": "a.md",
                               "a 2.png": "a.png", ".env copy": ".env", "k.pem.old~": "k.pem"}.items():
            self.assertEqual(r.original_name(name), original, name)

    def test_protected_through_backup_names(self):
        for rel in ("release.keystore.bak", "package.json.orig", ".env copy", "key.pem.old", "README.md",
                    "yarn.lock", "package-lock.json", "requirements-dev.txt", "my-service-account.json",
                    "tsconfig.base.json", "client_secret_1.json", "docs/LICENSE"):
            self.assertTrue(r.is_protected(rel), rel)
        self.assertFalse(r.is_protected("docs/old-plan.md"))


if __name__ == "__main__":
    unittest.main()
