"""Workspace MCP launch, probe, and registration contracts."""

import asyncio
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ooxml_client import cli, distribute, register_workspace
from ooxml_client.errors import ClientError
from ooxml_client.probe import WORKSPACE_TOOLS, _server_env, probe
from ooxml_client.runtime import workspace_command


class _AsyncContext:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, *args):
        return None


class _ServerInfo:
    def model_dump(self, mode="json"):
        return {"name": "ooxml-workspace", "version": "0.1.66+abc"}


class _WorkspaceSession:
    tools = WORKSPACE_TOOLS

    def __init__(self, *_args):
        names = list(self.tools)
        payload = {
            "kind": "workspace_index",
            "runtime_version": "0.1.66",
            "build": {
                "id": "sha256:" + "c" * 64,
                "status": "measured",
                "scope": "engine_package_files_at_import",
            },
        }
        self.initialized = SimpleNamespace(serverInfo=_ServerInfo())
        self.listed = SimpleNamespace(tools=[SimpleNamespace(name=name) for name in names])
        self.call = SimpleNamespace(isError=False, structuredContent=payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def initialize(self):
        return self.initialized

    async def list_tools(self):
        return self.listed

    async def call_tool(self, *_args, **_kwargs):
        return self.call


class _MissingAssembleWorkspaceSession(_WorkspaceSession):
    tools = tuple(name for name in WORKSPACE_TOOLS if name != "ooxml_workspace_assemble_deck")


class WorkspaceRuntimeTests(unittest.TestCase):
    def test_native_workspace_command_uses_dedicated_entrypoint(self):
        with tempfile.TemporaryDirectory() as folder:
            engine = Path(folder) / "ooxml-engine"
            engine.symlink_to(sys.executable)
            command = workspace_command(runtime_executable=engine)
        self.assertEqual(command, [str(engine), "serve-workspace", "--transport", "stdio"])

    def test_python_workspace_command_uses_engine_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            python = Path(folder) / "python"
            python.symlink_to(sys.executable)
            command = workspace_command(runtime_python=python)
        self.assertEqual(
            command,
            [
                str(python),
                "-I",
                "-B",
                "-m",
                "ooxml_operation_engine.cli",
                "serve-workspace",
                "--transport",
                "stdio",
            ],
        )

    def test_cli_mcp_workspace_execs_without_profile_override(self):
        class Executed(Exception):
            pass

        with (
            patch.dict(os.environ, {"OOXML_MCP_PROFILE": "core"}, clear=True),
            patch("ooxml_client.cli.workspace_command", return_value=["/engine", "serve-workspace"]),
            patch("os.execv", side_effect=Executed) as execute,
        ):
            with self.assertRaises(Executed):
                cli.main(["mcp-workspace"])
        self.assertNotIn("OOXML_MCP_PROFILE", os.environ)
        self.assertEqual(execute.call_args.args[1], ["/engine", "serve-workspace"])


class WorkspaceProbeTests(unittest.TestCase):
    def test_workspace_probe_environment_is_isolated_from_client_import_path(self):
        with patch.dict(
            os.environ,
            {
                "PYTHONPATH": "/client/src",
                "OOXML_MCP_PROFILE": "core",
                "OOXML_RUNTIME_EXECUTABLE": "/engine",
            },
            clear=True,
        ):
            env = _server_env("workspace")
        self.assertNotIn("PYTHONPATH", env)
        self.assertNotIn("OOXML_MCP_PROFILE", env)
        self.assertEqual(env["OOXML_RUNTIME_EXECUTABLE"], "/engine")
        self.assertEqual(env["PYTHONUTF8"], "1")

    def test_workspace_probe_handshakes_six_tools(self):
        with (
            patch("ooxml_client.probe.workspace_command", return_value=["runtime"]),
            patch("ooxml_client.probe.stdio_client", return_value=_AsyncContext(("read", "write"))),
            patch("ooxml_client.probe.ClientSession", _WorkspaceSession),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            result = asyncio.run(probe("workspace"))
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["profile"], "workspace")
        self.assertEqual(result["tool_count"], 6)
        self.assertEqual(result["tools"], list(WORKSPACE_TOOLS))
        self.assertIn("ooxml_workspace_assemble_deck", result["tools"])
        self.assertEqual(result["runtime_version"], "0.1.66")
        self.assertTrue(result["build_id"].startswith("sha256:"))

    def test_workspace_probe_fails_closed_when_assemble_tool_is_missing(self):
        with (
            patch("ooxml_client.probe.workspace_command", return_value=["runtime"]),
            patch("ooxml_client.probe.stdio_client", return_value=_AsyncContext(("read", "write"))),
            patch("ooxml_client.probe.ClientSession", _MissingAssembleWorkspaceSession),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            result = asyncio.run(probe("workspace"))
        self.assertEqual(result["status"], "failed")
        self.assertIn("tool_count_mismatch", result["failures"])
        self.assertIn("workspace_tool_names_mismatch", result["failures"])


class WorkspaceRegistrationTests(unittest.TestCase):
    def _command(self):
        return ["/bin/ooxml", "--runtime-executable", "/engine", "mcp-workspace"]

    def test_codex_workspace_registration_preserves_core_entry(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config.toml"
            config.write_text(
                '\n[mcp_servers.ooxml]\ncommand = "/bin/ooxml"\nargs = ["mcp"]\n',
                encoding="utf-8",
            )
            with (
                patch.object(distribute, "CODEX_CONFIG", config),
                patch.object(register_workspace, "_command", return_value=self._command()),
            ):
                result = register_workspace.register_codex()
                text = config.read_text(encoding="utf-8")
        self.assertEqual(result["command"], self._command())
        self.assertIn("[mcp_servers.ooxml]", text)
        self.assertIn("[mcp_servers.ooxml-workspace]", text)
        self.assertEqual(text.count("[mcp_servers.ooxml-workspace]"), 1)

    def test_codex_workspace_force_replaces_only_workspace_entry(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config.toml"
            config.write_text(
                '\n[mcp_servers.ooxml]\ncommand = "/core"\n'
                '\n[mcp_servers.ooxml-workspace]\ncommand = "/old"\n',
                encoding="utf-8",
            )
            with (
                patch.object(distribute, "CODEX_CONFIG", config),
                patch.object(register_workspace, "_command", return_value=self._command()),
            ):
                register_workspace.register_codex(force=True)
                text = config.read_text(encoding="utf-8")
        self.assertIn('command = "/core"', text)
        self.assertNotIn('command = "/old"', text)
        self.assertEqual(text.count("[mcp_servers.ooxml-workspace]"), 1)

    def test_claude_workspace_registration_uses_separate_name(self):
        with (
            patch.object(distribute, "_claude_binary", return_value="/fake/claude"),
            patch.object(register_workspace, "_listed", return_value=False),
            patch.object(register_workspace, "_command", return_value=self._command()),
        ):
            result = register_workspace.register_claude(dry_run=True)
        command = result["planned_command"]
        index = command.index("ooxml-workspace")
        self.assertEqual(command[index - 4 : index], ["--transport", "stdio", "--scope", "local"])
        self.assertIn("ooxml-workspace", command)

    def test_workspace_command_resolves_native_and_python_flags(self):
        with (
            patch.object(
                register_workspace,
                "workspace_command",
                return_value=["/engine", "serve-workspace", "--transport", "stdio"],
            ),
        ):
            self.assertEqual(
                register_workspace._command(),
                [
                    *distribute.launcher(),
                    "--runtime-executable",
                    "/engine",
                    "mcp-workspace",
                ],
            )
        with (
            patch.object(
                register_workspace,
                "workspace_command",
                return_value=["/python", "-I", "-B", "-m", "ooxml_operation_engine.cli"],
            ),
        ):
            self.assertEqual(
                register_workspace._command(runtime_python="/python")[1:3],
                ["--runtime-python", "/python"],
            )

    def test_workspace_listing_detects_exact_server_and_handles_process_errors(self):
        class Result:
            stdout = "ooxml (local)\nooxml-workspace (local)\n"

        with patch.object(register_workspace.subprocess, "run", return_value=Result()):
            self.assertTrue(register_workspace._listed("/fake/claude"))
        with patch.object(register_workspace.subprocess, "run", side_effect=OSError("missing")):
            self.assertFalse(register_workspace._listed("/fake/claude"))

    def test_workspace_registration_rejects_existing_and_wraps_failures(self):
        with (
            patch.object(distribute, "_claude_binary", return_value="/fake/claude"),
            patch.object(register_workspace, "_listed", return_value=True),
            self.assertRaises(ValueError),
        ):
            register_workspace.register_claude()
        with (
            patch.object(distribute, "_claude_binary", return_value="/fake/claude"),
            patch.object(register_workspace, "_listed", return_value=False),
            patch.object(register_workspace, "_command", return_value=self._command()),
            patch.object(register_workspace.subprocess, "run", side_effect=OSError("failed")),
            self.assertRaises(ClientError),
        ):
            register_workspace.register_claude()
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config.toml"
            with (
                patch.object(distribute, "CODEX_CONFIG", config),
                patch.object(register_workspace, "_command", return_value=self._command()),
                patch.object(Path, "write_text", side_effect=OSError("read only")),
                self.assertRaises(ClientError),
            ):
                register_workspace.register_codex()
        with self.assertRaises(ValueError):
            register_workspace.register("other")


if __name__ == "__main__":
    unittest.main()
