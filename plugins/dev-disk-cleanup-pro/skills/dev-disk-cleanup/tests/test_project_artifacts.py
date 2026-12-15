"""Run with: /usr/bin/python3 -m unittest discover -s skills/dev-disk-cleanup/tests"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _core as c  # noqa: E402
import rec_pkg_managers  # noqa: E402
import rec_project_artifacts as pa  # noqa: E402


def age_tree(root: Path, days: int) -> None:
    """Set every mtime under root (and root itself) to `days` ago, so the project looks stale."""
    old = time.time() - days * 86400
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            os.utime(os.path.join(dirpath, name), (old, old), follow_symlinks=False)
    os.utime(root, (old, old))


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})


class ProjectMixin:
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "projects"
        self.root.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def project(self, name: str, files: dict[str, str]) -> Path:
        proj = self.root / name
        for rel, text in files.items():
            path = proj / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return proj

    def ids(self, stale_days: int = 40) -> dict[str, c.Candidate]:
        age_tree(self.root, stale_days)
        return {cand.label: cand for cand in pa.inspect(self.tmp, [self.root])}


class GenericNameProofTest(ProjectMixin, unittest.TestCase):
    def test_generic_folder_outside_git_needs_a_cache_tag(self):
        self.project("web", {"package.json": "{}", "build/app.js": "x", "dist/app.js": "x"})
        (self.root / "web/dist/CACHEDIR.TAG").write_text(
            "Signature: 8a477f597d28d172789f06886806bc55\n# made by a tool\n")
        labels = self.ids()

        self.assertNotIn("web/build", labels, "a hand-made build/ outside git must not be offered")
        self.assertIn("web/dist", labels)
        self.assertTrue(any("CACHEDIR.TAG" in e for e in labels["web/dist"].evidence))

    def test_wrong_tag_signature_is_not_proof(self):
        self.project("web", {"package.json": "{}", "dist/app.js": "x", "dist/CACHEDIR.TAG": "Signature: nope\n"})
        self.assertNotIn("web/dist", self.ids())

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_generic_folder_ignored_by_git_is_offered(self):
        proj = self.project("web", {"package.json": "{}", ".gitignore": "/build\n", "build/app.js": "x"})
        git(proj, "init", "-q")
        git(proj, "add", "package.json", ".gitignore")
        git(proj, "commit", "-q", "-m", "init")
        labels = self.ids()

        self.assertIn("web/build", labels)
        self.assertTrue(any("git ignores it" in e for e in labels["web/build"].evidence))

    def test_non_generic_name_needs_no_extra_proof(self):
        self.project("web", {"package.json": "{}", ".next/cache/x": "x"})
        self.assertIn("web/.next", self.ids())


class NestedArtifactTest(ProjectMixin, unittest.TestCase):
    def test_cache_inside_node_modules_is_not_listed_twice(self):
        self.project("web", {"package.json": "{}", "node_modules/a/index.js": "x",
                             "node_modules/.cache/b": "x"})
        labels = self.ids()

        self.assertIn("web/node_modules", labels)
        self.assertNotIn("web/node_modules/.cache", labels)


class StalenessTest(ProjectMixin, unittest.TestCase):
    def test_recently_touched_project_is_skipped(self):
        self.project("web", {"package.json": "{}", "node_modules/a/index.js": "x"})
        self.assertEqual(self.ids(stale_days=2), {})


class PythonTest(ProjectMixin, unittest.TestCase):
    def test_venv_needs_pyvenv_cfg_and_is_expensive(self):
        self.project("api", {"pyproject.toml": "", ".venv/pyvenv.cfg": "home = /usr/bin\n",
                             ".venv/lib/x.py": "x", "venv/notes.txt": "not a venv"})
        labels = self.ids()

        self.assertEqual(labels["api/.venv"].risk, c.EXPENSIVE)
        self.assertIn("by hand", labels["api/.venv"].regeneration_cost)
        self.assertNotIn("api/venv", labels, "a folder named venv without pyvenv.cfg is not a virtualenv")

    def test_tool_caches_globs_and_checkpoints(self):
        self.project("lab", {"requirements.txt": "numpy\n", ".pytest_cache/v": "x", ".mypy_cache/x": "x",
                             ".ruff_cache/x": "x", "mypkg.egg-info/PKG-INFO": "x",
                             ".ipynb_checkpoints/a-checkpoint.ipynb": "{}"})
        labels = self.ids()

        for rel in (".pytest_cache", ".mypy_cache", ".ruff_cache"):
            self.assertEqual(labels[f"lab/{rel}"].risk, c.REGENERABLE)
        self.assertEqual(labels["lab/mypkg.egg-info"].risk, c.EXPENSIVE)
        self.assertEqual(labels["lab/.ipynb_checkpoints"].risk, c.DESTRUCTIVE)

    def test_dot_env_secrets_file_is_never_matched(self):
        self.project("api", {"pyproject.toml": "", ".env": "SECRET=1\n"})
        self.assertEqual(self.ids(), {})


class OtherEcosystemsTest(ProjectMixin, unittest.TestCase):
    def test_backend_and_infra_folders(self):
        self.project("shop", {"Gemfile": "", "vendor/bundle/ruby/x": "x", "tmp/cache/x": "x"})
        self.project("chat", {"mix.exs": "", "_build/dev/x": "x", "deps/x/mix.exs": "x"})
        self.project("infra", {"cdk.json": "{}", "cdk.out/asset/package.json": "{}"})
        self.project("stack", {"terragrunt.hcl": "", ".terragrunt-cache/x/main.tf": ""})
        self.project("engine", {"CMakeLists.txt": "", "cmake-build-debug/x.o": "x"})
        labels = self.ids()

        for label in ("shop/vendor/bundle", "shop/tmp/cache", "chat/_build", "chat/deps",
                      "infra/cdk.out", "stack/.terragrunt-cache", "engine/cmake-build-debug"):
            self.assertIn(label, labels)
        self.assertFalse(any(k.startswith("asset") or "deps/x" in k for k in labels),
                         "never treat a folder inside cdk.out or deps as its own project")

    def test_big_log_is_offered_in_an_active_project_small_one_is_not(self):
        proj = self.project("shop", {"Gemfile": "", "log/development.log": "x" * 200_000, "log/test.log": "x"})
        rule_arts = [pa.Art("log/development.log", always=True, min_bytes=100_000),
                     pa.Art("log/test.log", always=True, min_bytes=100_000)]
        labels = {cand.label for cand in pa._project_candidates(proj, "ruby", rule_arts, "", 14)}

        self.assertEqual(labels, {"shop/log/development.log"})


class GlobalCachesTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.home)

    def test_scala_caches_leave_credentials_alone(self):
        for rel in (".ivy2/cache/x", ".ivy2/.credentials", ".sbt/boot/x", ".sbt/1.0/global.sbt"):
            (self.home / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.home / rel).write_text("x")
        paths = {cand.path for cand in rec_pkg_managers._jvm(self.home)}

        self.assertEqual(paths, {str(self.home / ".ivy2/cache"), str(self.home / ".sbt/boot")})

    def test_conda_is_cleaned_by_its_own_command(self):
        root = self.home / "miniforge3"
        (root / "pkgs/numpy-1").mkdir(parents=True)
        (root / "bin").mkdir()
        (root / "bin/conda").write_text("#!/bin/sh\n")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CONDA_EXE", None)
            cands = rec_pkg_managers._conda(self.home)

        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].action, c.ACTION_COMMAND)
        self.assertEqual(cands[0].command, [str(root / "bin/conda"), "clean", "--all", "--yes"])
        self.assertEqual(cands[0].id, "conda:clean:miniforge3")

    def test_conda_without_its_executable_is_skipped(self):
        (self.home / "anaconda3/pkgs").mkdir(parents=True)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CONDA_EXE", None)
            self.assertEqual(rec_pkg_managers._conda(self.home), [])


if __name__ == "__main__":
    unittest.main()
