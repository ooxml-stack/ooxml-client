"""Tests for multi-file workspace, sync, and batch CLI forwarding."""

import io
import json
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest import mock

from ooxml_client import cli
from ooxml_client.cli_workspace import runtime_cli_prefix


class WorkspaceCliForwardingTests(unittest.TestCase):
    def test_runtime_cli_prefix_strips_serve_args_for_native_binary(self):
        with mock.patch(
            "ooxml_client.cli_workspace.runtime_command",
            return_value=["/opt/ooxml/bin/ooxml-engine", "serve", "--transport", "stdio"],
        ):
            self.assertEqual(runtime_cli_prefix(), ["/opt/ooxml/bin/ooxml-engine"])

    def test_runtime_cli_prefix_switches_module_for_python_runtime(self):
        with mock.patch(
            "ooxml_client.cli_workspace.runtime_command",
            return_value=["/opt/venv/bin/python", "-I", "-B", "-m", "ooxml_operation_engine.mcp_server"],
        ):
            self.assertEqual(
                runtime_cli_prefix(),
                ["/opt/venv/bin/python", "-I", "-B", "-m", "ooxml_operation_engine.cli"],
            )

    def test_workspace_sync_and_batch_forward_arguments_and_print_json(self):
        seen = []

        def fake_run(argv, capture_output, text, timeout):
            seen.append(argv)
            return subprocess.CompletedProcess(
                argv, 0, stdout=json.dumps({"ok": True, "cmd": argv[1]}), stderr=""
            )

        with (
            mock.patch(
                "ooxml_client.cli_workspace.runtime_command",
                return_value=["/opt/ooxml/bin/ooxml-engine", "serve", "--transport", "stdio"],
            ),
            mock.patch("ooxml_client.cli_workspace.subprocess.run", side_effect=fake_run),
        ):
            for argv in (
                ["workspace", "index", "/tmp/ws", "--max-files", "50"],
                ["sync", "check", "/tmp/ws/.ooxml-bind.json"],
                [
                    "batch",
                    "fill",
                    "/tmp/ws/t.docx",
                    "--data",
                    "/tmp/ws/d.xlsx",
                    "--output-dir",
                    "/tmp/out",
                    "--output-pattern",
                    "{id}.docx",
                ],
            ):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = cli.main(argv)
                self.assertEqual(code, 0)
                payload = json.loads(buf.getvalue())
                self.assertTrue(payload["ok"])
        self.assertEqual(
            seen[0], ["/opt/ooxml/bin/ooxml-engine", "workspace", "index", "/tmp/ws", "--max-files", "50"]
        )
        self.assertEqual(
            seen[1], ["/opt/ooxml/bin/ooxml-engine", "sync", "check", "/tmp/ws/.ooxml-bind.json"]
        )
        self.assertEqual(seen[2][1:3], ["batch", "fill"])

    def test_workspace_nonzero_exit_returns_client_error(self):
        with (
            mock.patch(
                "ooxml_client.cli_workspace.runtime_command",
                return_value=["/opt/ooxml/bin/ooxml-engine", "serve", "--transport", "stdio"],
            ),
            mock.patch(
                "ooxml_client.cli_workspace.subprocess.run",
                return_value=subprocess.CompletedProcess([], 2, stdout="", stderr="bad root"),
            ),
        ):
            code = cli.main(["workspace", "audit", "/missing"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
