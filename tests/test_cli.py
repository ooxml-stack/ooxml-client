"""CLI result handling and runtime selection boundaries."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ooxml_client.cli import main
from ooxml_client.errors import ClientError
from ooxml_client.runtime import runtime_command


class Utf8StdioTests(unittest.TestCase):
    def test_main_reconfigures_ascii_stdio_to_utf8(self):
        class Stream:
            def __init__(self):
                self.calls = []

            def reconfigure(self, **kwargs):
                self.calls.append(kwargs)

        out, err = Stream(), Stream()
        with (
            patch("sys.stdout", out),
            patch("sys.stderr", err),
            patch("ooxml_client.cli._parser", side_effect=SystemExit(0)),
        ):
            with self.assertRaises(SystemExit):
                main([])
        self.assertEqual(out.calls, [{"encoding": "utf-8", "errors": "replace"}])
        self.assertEqual(err.calls, [{"encoding": "utf-8", "errors": "replace"}])


class CliTests(unittest.TestCase):
    def test_missing_runtime_is_a_nonzero_json_error(self):
        output, errors = io.StringIO(), io.StringIO()
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("ooxml_client.runtime._discovery_candidates", return_value=[]),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            code = main(["man"])
        self.assertEqual(code, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(json.loads(errors.getvalue())["error"]["kind"], "runtime_not_configured")

    def test_params_file_and_returned_facts_are_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            params = {"path": "file with spaces.xlsx", "target": "Summary!B2"}
            path = Path(folder) / "params.json"
            path.write_text(json.dumps(params))
            output = io.StringIO()
            with patch("ooxml_client.cli.Client") as factory, contextlib.redirect_stdout(output):
                factory.return_value.call.return_value = {"value": 42, "readback": "unavailable"}
                code = main(["view", "--params-file", str(path)])
            factory.return_value.call.assert_called_once_with("ooxml_view", params)
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output.getvalue()), {"value": 42, "readback": "unavailable"})

    def test_nonobject_parameters_fail_without_launch(self):
        with patch("ooxml_client.cli.Client") as factory, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["view", "--params", "[]"]), 2)
        factory.return_value.call.assert_not_called()

    def test_strict_validate_exits_nonzero_on_failed_validation(self):
        result = {"passed": False, "status": "failed", "findings": [{}], "rules_run": 3}
        output, errors = io.StringIO(), io.StringIO()
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            factory.return_value.call.return_value = result
            code = main(["validate", "--params", '{"path": "a.docx", "level": "semantic"}', "--strict"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue()), result)
        self.assertIn("failure", errors.getvalue())

    def test_strict_validate_keeps_passing_results_at_exit_zero(self):
        result = {"passed": True, "status": "passed", "findings": [], "rules_run": 3}
        output = io.StringIO()
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            factory.return_value.call.return_value = result
            code = main(["validate", "--params", '{"path": "a.docx"}', "--strict"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue()), result)

    def test_strict_validate_failures_reported_by_status_only(self):
        result = {"status": "failed", "findings": [{}]}
        errors = io.StringIO()
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(errors),
        ):
            factory.return_value.call.return_value = result
            code = main(["validate", "--params", '{"path": "a.docx"}', "--strict"])
        self.assertEqual(code, 1)

    def test_validate_default_exits_nonzero_on_failed_result(self):
        result = {"passed": False, "status": "failed", "findings": [{}]}
        output = io.StringIO()
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            factory.return_value.call.return_value = result
            code = main(["validate", "--params", '{"path": "a.docx"}'])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue()), result)

    def test_validate_skipped_exits_nonzero_by_default(self):
        result = {"passed": False, "status": "skipped", "findings": []}
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            factory.return_value.call.return_value = result
            code = main(["validate", "--params", '{"path": "a.docx"}'])
        self.assertEqual(code, 1)

    def test_validate_passed_with_warning_exits_zero_by_default(self):
        result = {"passed": True, "status": "passed", "findings": [{"severity": "WARNING"}]}
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            factory.return_value.call.return_value = result
            code = main(["validate", "--params", '{"path": "a.docx"}'])
        self.assertEqual(code, 0)

    def test_validate_fail_on_findings_exits_nonzero_for_passed_warning(self):
        result = {"passed": True, "status": "passed", "findings": [{"severity": "WARNING"}]}
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            factory.return_value.call.return_value = result
            code = main(["validate", "--params", '{"path": "a.docx"}', "--fail-on-findings"])
        self.assertEqual(code, 1)

    def test_validate_allow_invalid_keeps_completed_call_at_zero(self):
        result = {"passed": False, "status": "failed", "findings": [{}]}
        output = io.StringIO()
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            factory.return_value.call.return_value = result
            code = main(["validate", "--params", '{"path": "a.docx"}', "--allow-invalid"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue()), result)

    def test_relative_runtime_path_is_rejected(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OOXML_RUNTIME_EXECUTABLE", None)
            os.environ.pop("OOXML_RUNTIME_PYTHON", None)
            with self.assertRaises(ClientError):
                runtime_command("python")

    def test_runtime_symlink_path_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "runtime python"
            path.symlink_to(sys.executable)
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("OOXML_RUNTIME_EXECUTABLE", None)
                command = runtime_command(path)
            self.assertEqual(command[:4], [str(path), "-I", "-B", "-m"])

    def test_native_runtime_path_is_preserved_and_uses_serve_stdio(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ooxml-engine"
            path.symlink_to(sys.executable)
            command = runtime_command(runtime_executable=path)
            self.assertEqual(command, [str(path), "serve", "--transport", "stdio"])

    def test_unconfigured_runtime_discovers_engine_beside_launcher(self):
        with tempfile.TemporaryDirectory() as folder:
            launcher = Path(folder) / "bin" / "ooxml"
            launcher.parent.mkdir()
            launcher.write_text("launcher", encoding="utf-8")
            sibling = launcher.parent / "ooxml-engine"
            sibling.symlink_to(sys.executable)
            with patch.dict(os.environ, {}, clear=True):
                command = runtime_command(argv0=str(launcher), home=folder)
        self.assertEqual(command, [str(sibling.resolve()), "serve", "--transport", "stdio"])

    def test_unconfigured_runtime_without_candidates_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = Path(folder) / "python"
            executable.write_text("launcher", encoding="utf-8")
            with (
                patch.dict(os.environ, {}, clear=True),
                self.assertRaises(ClientError) as ctx,
            ):
                runtime_command(argv0=str(executable), home=folder)
        self.assertEqual(ctx.exception.kind, "runtime_not_configured")

    def test_explicit_python_precedes_native_discovery(self):
        with tempfile.TemporaryDirectory() as folder:
            launcher = Path(folder) / "ooxml"
            launcher.write_text("launcher", encoding="utf-8")
            engine = Path(folder) / "ooxml-engine"
            engine.symlink_to(sys.executable)
            python = Path(folder) / "python"
            python.symlink_to(sys.executable)
            with patch.dict(os.environ, {}, clear=True):
                command = runtime_command(str(python), argv0=str(launcher), home=folder)
        self.assertEqual(command[:4], [str(python), "-I", "-B", "-m"])

    def test_explicit_native_precedes_python_and_environment(self):
        with tempfile.TemporaryDirectory() as folder:
            native = Path(folder) / "native"
            env_native = Path(folder) / "env-native"
            python = Path(folder) / "python"
            for path in (native, env_native, python):
                path.symlink_to(sys.executable)
            with patch.dict(
                os.environ,
                {
                    "OOXML_RUNTIME_PYTHON": str(python),
                    "OOXML_RUNTIME_EXECUTABLE": str(env_native),
                },
                clear=True,
            ):
                command = runtime_command(str(python), str(native), argv0=str(python), home=folder)
        self.assertEqual(command, [str(native), "serve", "--transport", "stdio"])

    def test_home_engine_is_last_discovery_candidate(self):
        with tempfile.TemporaryDirectory() as folder:
            launcher = Path(folder) / "bin" / "ooxml"
            launcher.parent.mkdir()
            launcher.write_text("launcher", encoding="utf-8")
            home_engine = Path(folder) / ".local" / "ooxml" / "bin" / "ooxml-engine"
            home_engine.parent.mkdir(parents=True)
            home_engine.symlink_to(sys.executable)
            with patch.dict(os.environ, {}, clear=True):
                command = runtime_command(argv0=str(launcher), home=folder)
        self.assertEqual(command[0], str(home_engine))

    def test_native_runtime_environment_is_supported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ooxml-engine"
            path.symlink_to(sys.executable)
            with patch.dict(os.environ, {"OOXML_RUNTIME_EXECUTABLE": str(path)}, clear=True):
                command = runtime_command()
            self.assertEqual(command[0], str(path))
            self.assertEqual(command[1:], ["serve", "--transport", "stdio"])

    def test_probe_uses_packaged_runtime_helper(self):
        with patch("ooxml_client.cli.run_probe", return_value={"tool_count": 8}) as probe:
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main(["probe", "--profile", "core"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue()), {"tool_count": 8})
        probe.assert_called_once()

    def test_pdf_probe_returns_stable_unavailable_contract(self):
        from ooxml_client.probe import pdf_readability_contract

        result = pdf_readability_contract()
        self.assertEqual(result["profile"], "pdf")
        self.assertIn("available", result)
        if not result["available"]:
            self.assertEqual(result["error"]["code"], "pdf_readability_unavailable")

    def test_mcp_executes_the_real_server_without_tool_reimplementation(self):
        class Executed(Exception):
            pass

        with patch.dict(os.environ, {}, clear=True), patch("os.execv", side_effect=Executed) as execute:
            with self.assertRaises(Executed):
                main(["--runtime-python", sys.executable, "mcp", "--profile", "workflow"])
            args = execute.call_args.args
            self.assertEqual(args[1], [sys.executable, "-I", "-B", "-m", "ooxml_operation_engine.mcp_server"])
            self.assertEqual(os.environ["OOXML_MCP_PROFILE"], "workflow")


if __name__ == "__main__":
    unittest.main()


class CapabilityPassthroughTests(unittest.TestCase):
    """Typed M2/M3 flags merge into runtime params before the client call."""

    def _run(self, argv, result=None):
        output, errors = io.StringIO(), io.StringIO()
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            factory.return_value.call.return_value = result or {"status": "ok"}
            try:
                code = main(argv)
            except SystemExit as exc:
                code = exc.code
        return code, factory, output.getvalue(), errors.getvalue()

    def test_view_flags_map_all_pagination_parameters(self):
        code, factory, _, _ = self._run(
            [
                "view",
                "--params",
                '{"path": "b.xlsx", "mode": "text"}',
                "--offset-block",
                "2",
                "--limit-blocks",
                "4",
                "--offset-row",
                "6",
                "--limit-rows",
                "8",
            ]
        )
        self.assertEqual(code, 0)
        factory.return_value.call.assert_called_once_with(
            "ooxml_view",
            {
                "path": "b.xlsx",
                "mode": "text",
                "offset_block": 2,
                "limit_blocks": 4,
                "offset_row": 6,
                "limit_rows": 8,
            },
        )

    def test_view_flags_work_with_params_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "params.json"
            path.write_text('{"path": "long.docx", "mode": "text"}', encoding="utf-8")
            code, factory, _, _ = self._run(
                ["view", "--params-file", str(path), "--offset-block", "3", "--limit-blocks", "5"]
            )
        self.assertEqual(code, 0)
        factory.return_value.call.assert_called_once_with(
            "ooxml_view",
            {"path": "long.docx", "mode": "text", "offset_block": 3, "limit_blocks": 5},
        )

    def test_conflicting_view_flag_fails_before_launch(self):
        code, factory, _, stderr = self._run(
            ["view", "--params", '{"path": "a.docx", "offset_block": 1}', "--offset-block", "2"]
        )
        self.assertEqual(code, 2)
        factory.assert_not_called()
        self.assertEqual(json.loads(stderr)["error"]["kind"], "client_input")
        self.assertIn("conflicts", stderr)

    def test_apply_default_recalculate_is_affected(self):
        receipt = {"success": True, "delivery_evidence": {"verdict": "deliverable", "checks": {}}}
        code, factory, _, _ = self._run(
            [
                "apply",
                "--params",
                '{"path": "a.xlsx", "output_path": "b.xlsx", "operation_id": "cell.set_value"}',
            ],
            receipt,
        )
        self.assertEqual(code, 0)
        params = factory.return_value.call.call_args.args[1]
        self.assertEqual(params["recalculate"], "affected")

    def test_apply_explicit_recalculate_overrides_default(self):
        receipt = {"success": True, "delivery_evidence": {"verdict": "deliverable", "checks": {}}}
        code, factory, _, _ = self._run(
            [
                "apply",
                "--params",
                '{"path": "a.xlsx", "output_path": "b.xlsx", "operation_id": "cell.set_value"}',
                "--recalculate",
                "none",
            ],
            receipt,
        )
        self.assertEqual(code, 0)
        self.assertEqual(factory.return_value.call.call_args.args[1]["recalculate"], "none")

    def test_apply_conflicting_recalculate_fails_before_launch(self):
        code, factory, _, stderr = self._run(
            [
                "apply",
                "--params",
                '{"path": "a.xlsx", "output_path": "b.xlsx", "operation_id": "cell.set_value", '
                '"recalculate": "all"}',
                "--recalculate",
                "none",
            ]
        )
        self.assertEqual(code, 2)
        factory.assert_not_called()
        self.assertIn("conflicts", stderr)

    def test_man_include_escape_hatches_maps_true(self):
        code, factory, _, _ = self._run(
            ["man", "--params", '{"topic": "operations"}', "--include-escape-hatches"]
        )
        self.assertEqual(code, 0)
        factory.return_value.call.assert_called_once_with(
            "ooxml_man", {"topic": "operations", "include_escape_hatches": True}
        )

    def test_man_topics_flag_maps_batch_and_format(self):
        code, factory, _, _ = self._run(
            ["man", "--topics", "text.set_container, table.set_cells", "--format", "docx"]
        )
        self.assertEqual(code, 0)
        factory.return_value.call.assert_called_once_with(
            "ooxml_man",
            {"topics": ["text.set_container", "table.set_cells"], "format": "docx"},
        )

    def test_man_topic_flag_is_repeatable_and_comma_split(self):
        code, factory, _, _ = self._run(
            ["man", "--topic", "text.set_container", "--topic", "table.set_cells,picture.add"]
        )
        self.assertEqual(code, 0)
        factory.return_value.call.assert_called_once_with(
            "ooxml_man", {"topics": ["text.set_container", "table.set_cells", "picture.add"]}
        )

    def test_man_topics_rejects_conflicting_json_topic(self):
        code, factory, _, stderr = self._run(
            ["man", "--params", '{"topic": "operations"}', "--topics", "text.set_container"]
        )
        self.assertEqual(code, 2)
        factory.assert_not_called()
        self.assertIn("'topic'", stderr)
        self.assertEqual(json.loads(stderr)["error"]["kind"], "client_input")

    def test_man_topics_rejects_conflicting_json_topics(self):
        code, factory, _, stderr = self._run(
            ["man", "--params", '{"topics": ["text.set_container"]}', "--topics", "table.set_cells"]
        )
        self.assertEqual(code, 2)
        factory.assert_not_called()
        self.assertIn("'topics'", stderr)

    def test_man_topics_accepts_equal_json_topics(self):
        code, factory, _, _ = self._run(
            ["man", "--params", '{"topics": ["text.set_container"]}', "--topics", "text.set_container"]
        )
        self.assertEqual(code, 0)
        factory.return_value.call.assert_called_once_with("ooxml_man", {"topics": ["text.set_container"]})

    def test_man_empty_topics_fails_before_launch(self):
        code, factory, _, stderr = self._run(["man", "--topics", " , "])
        self.assertEqual(code, 2)
        factory.assert_not_called()
        self.assertIn("non-empty topic", stderr)

    def test_invalid_recalculate_exits_two_before_launch(self):
        code, factory, _, stderr = self._run(["apply", "--recalculate", "sometimes"])
        self.assertEqual(code, 2)
        factory.assert_not_called()
        self.assertIn("invalid choice", stderr)

    def test_negative_offset_exits_two_before_launch(self):
        code, factory, _, stderr = self._run(["view", "--offset-row", "-1"])
        self.assertEqual(code, 2)
        factory.assert_not_called()
        self.assertIn("zero or greater", stderr)

    def test_nonpositive_limit_exits_two_before_launch(self):
        code, factory, _, stderr = self._run(["view", "--limit-blocks", "0"])
        self.assertEqual(code, 2)
        factory.assert_not_called()
        self.assertIn("greater than zero", stderr)


class ApplyExitCodeTests(unittest.TestCase):
    """A failed apply must be observable from the shell when explicitly requested."""

    def _run(self, result, extra):
        output, errors = io.StringIO(), io.StringIO()
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            factory.return_value.call.return_value = result
            code = main(
                [
                    "apply",
                    "--params",
                    '{"path": "a.pptx", "output_path": "b.pptx", "operation_id": "text.set_container"}',
                    *extra,
                ]
            )
        return code, output.getvalue(), errors.getvalue()

    def test_fail_on_failure_exits_nonzero_for_a_noop_receipt(self):
        result = {
            "success": False,
            "postconditions": {"require_change": {"passed": False, "no_op": True}},
        }
        code, stdout, stderr = self._run(result, ["--fail-on-failure"])
        self.assertEqual(code, 1)
        # The receipt is still printed so a caller can read why it failed.
        self.assertEqual(json.loads(stdout), result)
        self.assertIn("failure", stderr)

    def test_fail_on_failure_keeps_successful_applies_at_exit_zero(self):
        result = {
            "success": True,
            "save_status": "saved",
            "delivery_evidence": {"verdict": "deliverable", "checks": {}},
        }
        code, stdout, _ = self._run(result, ["--fail-on-failure"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout), result)

    def test_failed_apply_exits_nonzero_by_default(self):
        result = {"success": False}
        code, stdout, stderr = self._run(result, [])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout), result)
        self.assertIn("failure", stderr)

    def test_failed_apply_stderr_carries_first_row_error(self):
        result = {
            "success": False,
            "failures": [
                {"index": 0, "success": False, "error": "text.replace find did not match target text"}
            ],
        }
        _, _, stderr = self._run(result, [])
        self.assertIn("text.replace find did not match target text", stderr)


class ApplyPartialFailureTests(unittest.TestCase):
    """Default apply exit status must include partial plans and failed saves."""

    def _run(self, result, extra=("--fail-on-failure",)):
        output, errors = io.StringIO(), io.StringIO()
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            factory.return_value.call.return_value = result
            code = main(
                [
                    "apply",
                    "--params",
                    '{"path": "a.pptx", "output_path": "b.pptx", "operation_id": "text.set_container"}',
                    *extra,
                ]
            )
        return code, json.loads(output.getvalue()), errors.getvalue()

    def test_partial_plan_with_failed_count_exits_nonzero(self):
        code, receipt, stderr = self._run({"success": True, "failed_count": 1})
        self.assertEqual(code, 1)
        self.assertEqual(receipt["failed_count"], 1)
        self.assertIn("failure", stderr)

    def test_failed_save_exits_nonzero(self):
        code, _, stderr = self._run({"success": True, "save_status": "failed"})
        self.assertEqual(code, 1)
        self.assertIn("failure", stderr)

    def test_clean_result_exits_zero(self):
        code, _, _ = self._run(
            {
                "success": True,
                "failed_count": 0,
                "save_status": "saved",
                "verification_status": "verified",
                "validation": {"passed": True},
                "delivery_evidence": {"verdict": "deliverable", "checks": {}},
            }
        )
        self.assertEqual(code, 0)

    def test_missing_failed_count_defaults_to_zero(self):
        code, _, _ = self._run(
            {
                "success": True,
                "delivery_evidence": {"verdict": "deliverable", "checks": {}},
            }
        )
        self.assertEqual(code, 0)

    def test_failed_create_verification_exits_nonzero_after_saving(self):
        result = {
            "success": True,
            "save_status": "saved",
            "verification_status": "failed",
            "validation": {"passed": True},
            "operation_id": "presentation.create",
        }
        code, receipt, stderr = self._run(result)
        self.assertEqual(code, 1)
        self.assertEqual(receipt, result)
        self.assertIn("failure", stderr)

    def test_failed_create_validation_exits_nonzero_after_saving(self):
        result = {
            "success": True,
            "save_status": "saved",
            "verification_status": "unverified",
            "validation": {"passed": False},
            "operation_id": "presentation.create",
        }
        code, receipt, stderr = self._run(result)
        self.assertEqual(code, 1)
        self.assertEqual(receipt, result)
        self.assertIn("failure", stderr)

    def test_saved_but_unusable_create_exits_nonzero(self):
        result = {
            "success": True,
            "failed_count": 0,
            "save_status": "saved",
            "verification_status": "unverified",
            "saved_but_unusable": True,
            "operation_id": "presentation.create",
        }
        code, receipt, stderr = self._run(result)
        self.assertEqual(code, 1)
        self.assertEqual(receipt, result)
        self.assertIn("failure", stderr)

    def test_unverified_saved_create_exits_zero(self):
        result = {
            "success": True,
            "failed_count": 0,
            "save_status": "saved",
            "verification_status": "unverified",
            "saved_but_unusable": False,
            "operation_id": "presentation.create",
            "delivery_evidence": {"verdict": "deliverable", "checks": {}},
        }
        code, receipt, _ = self._run(result)
        self.assertEqual(code, 0)
        self.assertEqual(receipt, result)


class RenderExitCodeTests(unittest.TestCase):
    """A failed render must be observable from the shell exit code."""

    def _run(self, result):
        output, errors = io.StringIO(), io.StringIO()
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            factory.return_value.call.return_value = result
            code = main(["render", "--params", '{"file": "a.docx", "slides": [99]}'])
        return code, output.getvalue(), errors.getvalue()

    def test_failed_render_exits_nonzero(self):
        result = {"status": "failed", "artifacts": []}
        code, stdout, stderr = self._run(result)
        self.assertEqual(code, 1)
        # The receipt is still printed so a caller can read why it failed.
        self.assertEqual(json.loads(stdout), result)
        self.assertIn("failure", stderr)

    def test_successful_render_exits_zero(self):
        result = {"status": "ok", "artifacts": [{"path": "out.pdf", "pages": 1}]}
        code, stdout, _ = self._run(result)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout), result)

    def test_render_without_status_keeps_completed_contract(self):
        code, _, _ = self._run({"artifacts": [{"path": "out.pdf"}]})
        self.assertEqual(code, 0)


class RenderSubprocessTests(unittest.TestCase):
    """The render exit-code contract must hold at the real process boundary."""

    @classmethod
    def setUpClass(cls):
        if not (os.environ.get("OOXML_RUNTIME_EXECUTABLE") or os.environ.get("OOXML_RUNTIME_PYTHON")):
            raise unittest.SkipTest("no configured ooxml runtime on this host")
        cls.cli = shutil.which("ooxml") or str(Path.home() / ".local/ooxml-dev/OOXML/bin/ooxml")
        if not Path(cls.cli).exists():
            raise unittest.SkipTest("no installed ooxml runtime on this host")

    def test_out_of_range_page_exits_nonzero_with_failed_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            doc = Path(folder) / "one-page.docx"
            created = subprocess.run(
                [
                    self.cli,
                    "apply",
                    "--params",
                    json.dumps(
                        {
                            "path": str(doc),
                            "output_path": str(doc),
                            "operation_id": "document.create",
                            "target": "body",
                            "params": {},
                        }
                    ),
                ],
                capture_output=True,
                text=True,
                timeout=300,
            )
            self.assertEqual(created.returncode, 0, created.stderr)

            rendered = subprocess.run(
                [
                    self.cli,
                    "render",
                    "--params",
                    json.dumps(
                        {"file": str(doc), "provider": "libreoffice", "slides": [99], "output_dir": folder}
                    ),
                ],
                capture_output=True,
                text=True,
                timeout=300,
            )
            self.assertEqual(rendered.returncode, 1)
            receipt = json.loads(rendered.stdout)
            self.assertEqual(receipt.get("status"), "failed")
            self.assertEqual(receipt.get("artifacts"), [])


class VersionTests(unittest.TestCase):
    def test_reported_version_matches_installed_metadata(self):
        from ooxml_client import __version__

        try:
            from importlib.metadata import version

            installed = version("ooxml-client")
        except Exception:  # frozen environments may lack dist metadata
            self.assertTrue(__version__)
            return
        self.assertEqual(__version__, installed)
