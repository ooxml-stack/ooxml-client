"""Additional contract tests for deterministic error and coverage paths."""

import asyncio
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ooxml_client import Client, ClientError
from ooxml_client import distribute, skill_install
from ooxml_client.errors import OperationError
from ooxml_client.probe import probe, run_probe
from ooxml_client.status import status


class _AsyncContext:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, *args):
        return None


class _ServerInfo:
    def model_dump(self, mode="json"):
        return {"name": "fake", "version": "0.1.63"}


class _Session:
    def __init__(self, *_args):
        names = ["ooxml_man"] + [f"tool_{index}" for index in range(7)]
        payload = {
            "kind": "runtime_manual",
            "topic": "protocol-manifest",
            "status": "active",
            "manifest": {"kind": "runtime_protocol_manifest", "version": "1.2"},
            "runtime_version": "0.1.63",
            "build": {
                "id": "sha256:" + "b" * 64,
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


class ProbeTests(unittest.TestCase):
    def test_probe_core_and_workflow_paths(self):
        with (
            patch("ooxml_client.probe.runtime_command", return_value=["runtime"]),
            patch("ooxml_client.probe.stdio_client", return_value=_AsyncContext(("read", "write"))),
            patch("ooxml_client.probe.ClientSession", _Session),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            core = asyncio.run(probe("core"))
            workflow = asyncio.run(probe("workflow", sample="sample.pptx"))
        self.assertEqual(core["status"], "passed")
        self.assertEqual(core["tool_count"], 8)
        self.assertEqual(core["runtime_version"], "0.1.63")
        self.assertTrue(core["build_id"].startswith("sha256:"))
        self.assertEqual(core["protocol_manifest"]["version"], "1.2")
        self.assertEqual(workflow["status"], "failed")
        self.assertIn("tool_count_mismatch", workflow["failures"])

    def test_probe_rejects_invalid_and_missing_workflow_sample(self):
        with self.assertRaises(ValueError):
            asyncio.run(probe("unknown"))
        with self.assertRaises(ValueError):
            asyncio.run(probe("workflow"))

    def test_core_probe_fails_for_wrong_tools_error_or_manifest(self):
        variants = [
            (
                [SimpleNamespace(name="ooxml_man")],
                SimpleNamespace(isError=False, structuredContent=_Session().call.structuredContent),
                "tool_count_mismatch",
            ),
            (
                _Session().listed.tools,
                SimpleNamespace(isError=True, structuredContent=_Session().call.structuredContent),
                "tool_call_error",
            ),
            (
                _Session().listed.tools,
                SimpleNamespace(isError=False, structuredContent={"topic": "protocol-manifest"}),
                "manifest_payload_invalid",
            ),
        ]
        for tools, call, expected in variants:
            session = _Session()
            session.listed = SimpleNamespace(tools=tools)
            session.call = call
            with (
                self.subTest(expected=expected),
                patch("ooxml_client.probe.runtime_command", return_value=["runtime"]),
                patch("ooxml_client.probe.stdio_client", return_value=_AsyncContext(("read", "write"))),
                patch("ooxml_client.probe.ClientSession", return_value=session),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                result = asyncio.run(probe("core"))
            self.assertEqual(result["status"], "failed")
            self.assertIn(expected, result["failures"])

    def test_run_probe_delegates_pdf_contract(self):
        self.assertEqual(run_probe("pdf")["profile"], "pdf")


class StatusErrorTests(unittest.TestCase):
    def test_unreadable_license_is_inactive(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "license.json").write_text("not-json", encoding="utf-8")
            result = status(license_dir=folder)
        self.assertFalse(result["installed"])
        self.assertEqual(result["reason"], "license_unreadable")

    def test_incomplete_manifest_is_reported_without_serving(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("ooxml_client.status.runtime_command", return_value=["/abs/ooxml-engine"]),
            patch("ooxml_client.status.Client") as client,
        ):
            (Path(folder) / "license.json").write_text("{}", encoding="utf-8")
            client.return_value.man.return_value = {"runtime_version": "0.1.63"}
            result = status(license_dir=folder)
        self.assertEqual(result["serving"], "inactive")
        self.assertEqual(result["error"]["kind"], "invalid_response")

    def test_runtime_error_is_reported_without_serving(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("ooxml_client.status.runtime_command", return_value=["/abs/ooxml-engine"]),
            patch("ooxml_client.status.Client") as client,
        ):
            (Path(folder) / "license.json").write_text("{}", encoding="utf-8")
            client.return_value.man.side_effect = ClientError("runtime_unavailable", "missing")
            result = status(license_dir=folder)
        self.assertEqual(result["serving"], "inactive")
        self.assertEqual(result["error"]["kind"], "runtime_unavailable")


class DistributionErrorTests(unittest.TestCase):
    def test_unknown_agent_and_claude_listing_failure(self):
        with self.assertRaises(ValueError):
            distribute.register("other")
        with patch.object(distribute.subprocess, "run", side_effect=OSError("missing")):
            self.assertFalse(distribute._claude_listed("/fake/claude"))

    def test_claude_registration_success_and_failure(self):
        with (
            patch.object(distribute.shutil, "which", return_value="/fake/claude"),
            patch.object(distribute, "_claude_listed", return_value=False),
            patch.object(distribute, "runtime_command", return_value=["/abs/ooxml-engine"]),
            patch.object(distribute.subprocess, "run") as run,
        ):
            result = distribute.register_claude()
            self.assertEqual(result["agent"], "claude")
            self.assertIn("ooxml status && ooxml probe --profile core", result["next"][1])
            run.return_value.check_returncode.return_value = None
        with (
            patch.object(distribute.shutil, "which", return_value="/fake/claude"),
            patch.object(distribute, "_claude_listed", return_value=False),
            patch.object(distribute, "runtime_command", return_value=["/abs/ooxml-engine"]),
            patch.object(distribute.subprocess, "run", side_effect=OSError("failed")),
            self.assertRaises(ClientError),
        ):
            distribute.register_claude()

    def test_codex_dry_run_and_write_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config.toml"
            with (
                patch.object(distribute, "CODEX_CONFIG", config),
                patch.object(distribute, "runtime_command", return_value=["/abs/ooxml-engine"]),
            ):
                result = distribute.register_codex(dry_run=True)
                self.assertTrue(result["dry_run"])
                with patch.object(Path, "write_text", side_effect=OSError("read only")):
                    with self.assertRaises(ClientError):
                        distribute.register_codex()

    def test_activate_write_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "license.json"
            source.write_text("{}", encoding="utf-8")
            with (
                patch.object(distribute, "LICENSE_DIR", Path(folder) / "state"),
                patch.object(Path, "write_text", side_effect=OSError("read only")),
                self.assertRaises(ClientError),
            ):
                distribute.activate(source)


class SkillInstallerBranchTests(unittest.TestCase):
    def test_root_file_and_lower_basename_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "skill"
            root.write_bytes(b"not a directory")
            with self.assertRaises(ValueError):
                distribute.install_skill(root / "SKILL.md", force=True)
            with self.assertRaises(ValueError):
                skill_install._preflight(Path(folder) / "other.md", False)

    def test_atomic_publish_cleanup_failure_is_propagated(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source"
            source.write_bytes(b"content")
            destination = Path(folder) / "destination"
            with (
                patch.object(skill_install.os, "replace", side_effect=OSError("replace failed")),
                patch.object(Path, "unlink", side_effect=OSError("cleanup failed")),
                self.assertRaises(OSError),
            ):
                skill_install._publish_file(source, destination)

    def test_rollback_reports_remove_failures(self):
        with tempfile.TemporaryDirectory() as folder:
            created_file = Path(folder) / "created"
            created_dir = Path(folder) / "created-dir"
            with (
                patch.object(Path, "unlink", side_effect=OSError("remove failed")),
                patch.object(Path, "rmdir", side_effect=OSError("rmdir failed")),
            ):
                failures = skill_install._rollback({}, [created_file], [created_dir])
        self.assertEqual(
            {item["action"] for item in failures}, {"remove_created_file", "remove_created_directory"}
        )


class SmallContractTests(unittest.TestCase):
    def test_client_selector_conflict_and_error_details(self):
        with self.assertRaises(ValueError):
            Client(runtime_python="/one", command=["two"])
        details = ClientError("kind", "message", details={"field": "value"}).as_dict()
        self.assertEqual(details["details"]["field"], "value")
        self.assertEqual(OperationError({"message": "runtime"}).as_dict()["kind"], "runtime_error")


if __name__ == "__main__":
    unittest.main()
