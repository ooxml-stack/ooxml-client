"""Distribution commands: skill installation and MCP registration shapes."""

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path
from unittest.mock import patch

from ooxml_client import distribute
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


def _sha256(content):
    return hashlib.sha256(content).hexdigest()


def _installed_path(target, relative):
    return target if relative == "SKILL.md" else target.parent / relative


def _relative_files(root):
    return {str(path.relative_to(root)) for path in root.rglob("*") if path.is_file()}


class InstallSkillTests(unittest.TestCase):
    def test_explicit_target_writes_complete_skill_tree(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "nested" / "skill" / "SKILL.md"
            result = distribute.install_skill(target)
            installed = _relative_files(target.parent)
            self.assertEqual(installed, set(CANONICAL_FILES))
            self.assertEqual(result["skill"], str(target.resolve()))

    def test_installed_files_match_packaged_sha256(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            distribute.install_skill(target)
            source = files("ooxml_client.skills") / "ooxml"
            for relative in CANONICAL_FILES:
                with self.subTest(relative=relative):
                    packaged = (source / relative).read_bytes()
                    installed = _installed_path(target, relative).read_bytes()
                    self.assertEqual(_sha256(installed), _sha256(packaged))

    def test_existing_target_is_refused_before_auxiliary_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            target.write_text("old", encoding="utf-8")
            sentinel = Path(folder) / "keep.txt"
            sentinel.write_text("keep", encoding="utf-8")
            with self.assertRaises(ValueError) as error:
                distribute.install_skill(target)
            self.assertIn("skill_exists", str(error.exception))
            self.assertEqual(target.read_bytes(), b"old")
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
            self.assertFalse((Path(folder) / "references").exists())
            self.assertFalse((Path(folder) / "examples").exists())

    def test_force_overwrites_root_and_managed_assets(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            for relative in CANONICAL_FILES:
                path = _installed_path(target, relative)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"stale")
            sentinel = Path(folder) / "unrelated.txt"
            sentinel.write_bytes(b"keep")
            distribute.install_skill(target, force=True)
            source = files("ooxml_client.skills") / "ooxml"
            for relative in CANONICAL_FILES:
                with self.subTest(relative=relative):
                    self.assertEqual(
                        _installed_path(target, relative).read_bytes(),
                        (source / relative).read_bytes(),
                    )
            self.assertEqual(sentinel.read_bytes(), b"keep")

    def test_missing_root_with_partial_tree_is_refused_and_force_completes(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            partial = Path(folder) / "references" / "cli.md"
            partial.parent.mkdir(parents=True)
            partial.write_bytes(b"stale")
            with self.assertRaises(ValueError) as error:
                distribute.install_skill(target)
            self.assertIn("skill_exists", str(error.exception))
            self.assertEqual(_relative_files(Path(folder)), {"references/cli.md"})
            self.assertEqual(partial.read_bytes(), b"stale")
            distribute.install_skill(target, force=True)
            self.assertEqual(_relative_files(Path(folder)), set(CANONICAL_FILES))
            source = files("ooxml_client.skills") / "ooxml"
            self.assertEqual(partial.read_bytes(), (source / "references/cli.md").read_bytes())

    def test_target_basename_must_be_skill_md(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "nested" / "ooxml.md"
            with self.assertRaises(ValueError) as error:
                distribute.install_skill(target)
            self.assertIn("skill_target_invalid", str(error.exception))
            self.assertFalse(target.parent.exists())

    def test_default_target_requires_claude_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "no-claude" / "skills"
            with patch.object(distribute, "CLAUDE_SKILLS", missing):
                with self.assertRaises(ValueError):
                    distribute.install_skill()


class RegisterTests(unittest.TestCase):
    def _runtime(self):
        return patch.object(
            distribute,
            "runtime_command",
            return_value=["/abs/ooxml-engine", "serve", "--transport", "stdio"],
        )

    def test_claude_dry_run_prints_command_without_executing(self):
        with (
            patch.object(distribute.shutil, "which", return_value="/fake/claude"),
            patch.object(distribute, "_claude_listed", return_value=False),
            self._runtime(),
        ):
            result = distribute.register_claude(dry_run=True)
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["planned_command"][0], "/fake/claude")
        self.assertNotIn("command", result)
        self.assertNotIn("next", result)
        self.assertIn("ooxml", result["planned_command"])
        self.assertEqual(result["planned_command"][-1], "core")

    def test_runtime_python_is_carried_into_the_registration(self):
        with (
            patch.object(distribute.shutil, "which", return_value="/fake/claude"),
            patch.object(distribute, "_claude_listed", return_value=False),
            patch.object(distribute, "runtime_command", return_value=["/abs/bin/python", "-I"]),
        ):
            result = distribute.register_claude(dry_run=True, runtime_python="/abs/bin/python")
        command = result["planned_command"]
        index = command.index("--runtime-python")
        self.assertEqual(command[index + 1], "/abs/bin/python")

    def test_native_runtime_resolution_is_carried_into_registration(self):
        with (
            patch.object(distribute.shutil, "which", return_value="/fake/claude"),
            patch.object(distribute, "_claude_listed", return_value=False),
            self._runtime() as resolver,
        ):
            result = distribute.register_claude(dry_run=True)
        command = result["planned_command"]
        index = command.index("--runtime-executable")
        self.assertEqual(command[index + 1], "/abs/ooxml-engine")
        resolver.assert_called_once_with(None, None)

    def test_claude_missing_binary_fails(self):
        with patch.object(distribute.shutil, "which", return_value=None):
            with self.assertRaises(ValueError):
                distribute.register_claude(dry_run=True)

    def test_claude_existing_server_is_refused(self):
        with (
            patch.object(distribute.shutil, "which", return_value="/fake/claude"),
            patch.object(distribute, "_claude_listed", return_value=True),
        ):
            with self.assertRaises(ValueError):
                distribute.register_claude()

    def test_codex_block_escapes_windows_launchers(self):
        block = distribute._codex_block([r"C:\Users\dev\bin\ooxml.exe"])
        self.assertIn('command = "C:\\\\Users\\\\dev\\\\bin\\\\ooxml.exe"', block)
        block2 = distribute._codex_block(["/abs/bin/ooxml"])
        self.assertNotIn("\\\\", block2)

    def test_claude_listed_matches_only_the_exact_server_name(self):
        listed = distribute._claude_listed

        class Run:
            def __init__(self, stdout):
                self.stdout = stdout

        with (
            patch.object(distribute.shutil, "which", return_value="/fake/claude"),
            patch.object(distribute.subprocess, "run", return_value=Run("ooxml-foo (local)\nother-server\n")),
        ):
            self.assertFalse(listed("/fake/claude"))
        with (
            patch.object(distribute.shutil, "which", return_value="/fake/claude"),
            patch.object(distribute.subprocess, "run", return_value=Run("ooxml (local)\n")),
        ):
            self.assertTrue(listed("/fake/claude"))

    def test_codex_appends_block_and_refuses_duplicate(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config.toml"
            with (
                patch.object(distribute, "CODEX_CONFIG", config),
                patch.object(distribute.shutil, "which", return_value=None),
                self._runtime(),
            ):
                result = distribute.register_codex()
                text = config.read_text(encoding="utf-8")
                self.assertIn("[mcp_servers.ooxml]", text)
                self.assertIn("command", text)
                self.assertIn("args", text)
                self.assertEqual(result["config"], str(config))
                self.assertIn("command", result)
                self.assertEqual(
                    result["next"],
                    [
                        "Restart the Codex session to drop old stdio child processes.",
                        "Run: ooxml status && ooxml probe --profile core",
                        'Then call: ooxml_man(topic="protocol-manifest")',
                    ],
                )
                with self.assertRaises(ValueError):
                    distribute.register_codex()
                distribute.register_codex(force=True)
                self.assertEqual(text.count("[mcp_servers.ooxml]"), 1)


class CliWiringTests(unittest.TestCase):
    def test_install_skill_via_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main(["install-skill", "--target", str(target)])
            self.assertEqual(code, 0)
            self.assertEqual(_relative_files(Path(folder)), set(CANONICAL_FILES))
            self.assertEqual(json.loads(output.getvalue())["skill"], str(target.resolve()))

    def test_register_dry_run_via_cli(self):
        output = io.StringIO()
        with (
            patch.object(distribute.shutil, "which", return_value="/fake/claude"),
            patch.object(distribute, "_claude_listed", return_value=False),
            patch.object(
                distribute,
                "runtime_command",
                return_value=["/abs/ooxml-engine", "serve", "--transport", "stdio"],
            ),
            contextlib.redirect_stdout(output),
        ):
            code = main(["register", "claude", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output.getvalue())["dry_run"])

    def test_collision_exits_with_code_two(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SKILL.md"
            target.write_text("old", encoding="utf-8")
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                code = main(["install-skill", "--target", str(target)])
            self.assertEqual(code, 2)
            self.assertIn("skill_exists", errors.getvalue())
            self.assertFalse((Path(folder) / "references").exists())
            self.assertFalse((Path(folder) / "examples").exists())


class ActivateTests(unittest.TestCase):
    def test_activate_copies_license_into_place(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "acme.lic"
            source.write_text('{"licensee": "Acme"}', encoding="utf-8")
            with patch.object(distribute, "LICENSE_DIR", Path(folder) / "state"):
                result = distribute.activate(source)
            target = Path(folder) / "state" / "license.json"
            self.assertEqual(result["license"], str(target.resolve()))
            self.assertIn("Acme", target.read_text(encoding="utf-8"))

    def test_activate_refuses_missing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                distribute.activate(Path(folder) / "nope.lic")

    def test_activate_via_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "acme.lic"
            source.write_text("{}", encoding="utf-8")
            with patch.object(distribute, "LICENSE_DIR", Path(folder) / "state"):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = main(["activate", "--license", str(source)])
            self.assertEqual(code, 0)
            self.assertIn("license.json", out.getvalue())


if __name__ == "__main__":
    unittest.main()
