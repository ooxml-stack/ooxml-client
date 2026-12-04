"""Safety contracts for complete-tree skill installation."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ooxml_client import distribute, skill_install
from ooxml_client.cli import main

CANONICAL_FILES = (
    "SKILL.md",
    "skill-manifest.json",
    "references/cli.md",
    "references/mcp.md",
    "references/boundaries.md",
    "examples/word-review.md",
    "examples/excel-decision.md",
    "examples/pptx-boundary-refusal.md",
)


def _path(target, relative):
    return target if relative == "SKILL.md" else target.parent / relative


def _files(root):
    return {str(path.relative_to(root)) for path in root.rglob("*") if path.is_file()}


def _write_atomically(source, destination):
    descriptor, temporary = tempfile.mkstemp(dir=destination.parent, prefix=f".{destination.name}.")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(Path(source).read_bytes())
        os.replace(temporary, destination)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


class InstallSkillSafetyTests(unittest.TestCase):
    def assert_invalid(self, target, force=False):
        with self.assertRaises(ValueError) as error:
            distribute.install_skill(target, force=force)
        self.assertIn("skill_target_invalid", str(error.exception))

    def test_symlinked_target_root_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "skill"
            outside = Path(folder) / "outside"
            root.symlink_to(outside, target_is_directory=True)
            self.assert_invalid(root / "SKILL.md")
            self.assertFalse(outside.exists())

    def test_symlinked_parent_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            outside = Path(folder) / "outside"
            outside.mkdir()
            skill = Path(folder) / "skill"
            skill.mkdir()
            (skill / "references").symlink_to(outside, target_is_directory=True)
            self.assert_invalid(skill / "SKILL.md", force=True)
            self.assertFalse((outside / "cli.md").exists())

    def test_symlinked_managed_file_is_rejected_without_force_and_with_force(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            outside = Path(folder) / "outside.md"
            outside.write_bytes(b"outside")
            managed = target.parent / "references" / "cli.md"
            managed.parent.mkdir()
            managed.symlink_to(outside)
            for force in (False, True):
                with self.subTest(force=force):
                    self.assert_invalid(target, force=force)
                    self.assertEqual(outside.read_bytes(), b"outside")

    def test_directory_at_managed_leaf_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            (target.parent / "examples" / "word-review.md").mkdir(parents=True)
            self.assert_invalid(target, force=True)

    def test_target_directory_with_force_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            target.mkdir()
            self.assert_invalid(target, force=True)

    def test_file_at_managed_parent_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            (target.parent / "references").write_bytes(b"not a directory")
            self.assert_invalid(target, force=True)

    def test_force_overwrites_managed_regular_files(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            for relative in CANONICAL_FILES:
                path = _path(target, relative)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"old")
            distribute.install_skill(target, force=True)
            self.assertEqual(_files(target.parent), set(CANONICAL_FILES))

    def test_force_replacement_does_not_modify_external_hard_link(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "skill" / "SKILL.md"
            outside = Path(folder) / "outside.md"
            outside.write_bytes(b"outside contents")
            outside_inode = outside.stat().st_ino
            managed = target.parent / "references" / "cli.md"
            managed.parent.mkdir(parents=True)
            os.link(outside, managed)

            distribute.install_skill(target, force=True)

            self.assertEqual(outside.read_bytes(), b"outside contents")
            self.assertEqual(outside.stat().st_ino, outside_inode)
            self.assertFalse(os.path.samefile(outside, managed))
            self.assertEqual(
                managed.read_bytes(),
                (skill_install._skill_resource() / "references" / "cli.md").read_bytes(),
            )

    def test_rollback_preserves_external_hard_link(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "skill" / "SKILL.md"
            outside = Path(folder) / "outside.md"
            outside.write_bytes(b"outside rollback contents")
            outside_inode = outside.stat().st_ino
            managed = target.parent / "references" / "cli.md"
            managed.parent.mkdir(parents=True)
            os.link(outside, managed)
            original_publish = skill_install._publish_file

            def fail_later(source, destination):
                source_path = Path(source)
                if Path(destination).name == "boundaries.md" and "__backup__" not in source_path.parts:
                    raise OSError("injected later write failure")
                return original_publish(source_path, Path(destination))

            with patch.object(skill_install, "_publish_file", side_effect=fail_later):
                with self.assertRaises(Exception):
                    distribute.install_skill(target, force=True)

            self.assertEqual(outside.read_bytes(), b"outside rollback contents")
            self.assertEqual(outside.stat().st_ino, outside_inode)
            self.assertFalse(os.path.samefile(outside, managed))
            self.assertEqual(managed.read_bytes(), b"outside rollback contents")

    def test_injected_write_failure_restores_old_complete_tree(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            for relative in CANONICAL_FILES:
                path = _path(target, relative)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"old:" + relative.encode())
            with patch.object(skill_install, "_publish_file", side_effect=self._fail_on_cli()):
                with self.assertRaises(Exception) as error:
                    distribute.install_skill(target, force=True)
            self.assertEqual(error.exception.kind, "skill_write_failed")
            for relative in CANONICAL_FILES:
                self.assertEqual(_path(target, relative).read_bytes(), b"old:" + relative.encode())

    def test_injected_failure_leaves_no_partial_new_tree(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            with patch.object(skill_install, "_publish_file", side_effect=self._fail_on_cli()):
                with self.assertRaises(Exception):
                    distribute.install_skill(target)
            self.assertEqual(_files(Path(folder)), set())

    def test_rollback_failure_is_reported_with_original_write_cause(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            for relative in CANONICAL_FILES:
                path = _path(target, relative)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"old:" + relative.encode())
            original_publish = skill_install._publish_file

            def fail_write_and_restore(source, destination):
                source_path = Path(source)
                destination_path = Path(destination)
                restoring = "__backup__" in source_path.parts
                if destination_path.name == "boundaries.md" and not restoring:
                    raise OSError("injected main write failure")
                if destination_path.name == "skill-manifest.json" and restoring:
                    raise OSError("injected restore failure")
                return original_publish(source_path, destination_path)

            with patch.object(skill_install, "_publish_file", side_effect=fail_write_and_restore):
                with self.assertRaises(Exception) as error:
                    distribute.install_skill(target, force=True)

            self.assertEqual(error.exception.kind, "skill_write_failed")
            self.assertIn("injected main write failure", str(error.exception))
            self.assertIn("rollback failed", str(error.exception))
            self.assertIn("injected restore failure", str(error.exception))
            self.assertTrue(
                any(
                    failure["action"] == "restore_backup"
                    and failure["path"].endswith("skill-manifest.json")
                    for failure in error.exception.details["rollback_failures"]
                )
            )

    def test_atomic_replace_unavailable_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            with patch.object(skill_install.os, "replace", None):
                with self.assertRaises(Exception) as error:
                    distribute.install_skill(target)
            self.assertEqual(error.exception.kind, "skill_write_failed")
            self.assertIn("atomic file replacement is unavailable", str(error.exception))
            self.assertEqual(_files(Path(folder)), set())

    def test_staging_read_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            with patch.object(skill_install, "_skill_resource", side_effect=OSError("read")):
                with self.assertRaises(Exception):
                    distribute.install_skill(target)
            self.assertFalse(target.exists())

    def test_install_help_describes_complete_tree(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit):
                main(["install-skill", "--help"])
        text = " ".join(output.getvalue().split())
        for term in ("complete managed skill tree", "manifest", "references", "examples"):
            with self.subTest(term=term):
                self.assertIn(term, text)

    @staticmethod
    def _fail_on_cli():
        def write(source, destination):
            if Path(destination).name == "cli.md":
                raise OSError("injected write failure")
            _write_atomically(source, Path(destination))

        return write


if __name__ == "__main__":
    unittest.main()
