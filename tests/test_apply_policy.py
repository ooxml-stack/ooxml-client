"""Default client apply policy keeps source files safe and requires delivery proof."""

import contextlib
import io
import json
import unittest
from unittest.mock import patch

from ooxml_client.apply_policy import (
    ApplyPolicyError,
    check_delivery_receipt,
    validate_apply_params,
)
from ooxml_client.cli import main


def _deliverable():
    return {"delivery_evidence": {"verdict": "deliverable", "checks": {}}}


class ApplyPolicyTests(unittest.TestCase):
    def test_default_requires_distinct_output(self):
        with self.assertRaises(ApplyPolicyError):
            validate_apply_params({"path": "a.docx", "operation_id": "text.set_container"})
        with self.assertRaises(ApplyPolicyError):
            validate_apply_params(
                {
                    "path": "a.docx",
                    "output_path": "a.docx",
                    "operation_id": "text.set_container",
                }
            )

    def test_explicit_in_place_opt_in_keeps_l1_capability(self):
        validate_apply_params(
            {"path": "a.docx", "operation_id": "text.set_container"},
            allow_in_place=True,
        )

    def test_default_allows_plan_to_a_distinct_output(self):
        params = {
            "path": "a.docx",
            "output_path": "b.docx",
            "plan": [{"operation_id": "text.set_container"}],
        }
        validate_apply_params(params)
        validate_apply_params(params, allow_plan=True)

    def test_plan_without_output_is_refused_by_default(self):
        with self.assertRaises(ApplyPolicyError):
            validate_apply_params({"path": "a.docx", "plan": [{"operation_id": "text.set_container"}]})

    def test_dry_run_does_not_require_output_and_is_not_delivery_checked(self):
        validate_apply_params({"path": "a.docx", "operation_id": "text.set_container", "dry_run": True})

    def test_non_blocked_receipts_are_reported_without_default_failure(self):
        self.assertEqual(check_delivery_receipt(_deliverable()), "deliverable")
        self.assertEqual(
            check_delivery_receipt({"delivery_evidence": {"verdict": "inspection_only", "checks": {}}}),
            "inspection_only",
        )
        with self.assertRaises(ApplyPolicyError):
            check_delivery_receipt({"delivery_evidence": {"verdict": "blocked", "checks": {}}})

    def test_in_place_expected_source_change_is_not_blocked(self):
        receipt = {
            "delivery_evidence": {
                "verdict": "blocked",
                "checks": {
                    "mutation_applied": "passed",
                    "output_saved": "passed",
                    "source_hash_unchanged": "failed",
                    "target_readback": "passed",
                    "structural_validation": "passed",
                },
            }
        }
        with self.assertRaises(ApplyPolicyError):
            check_delivery_receipt(receipt)
        self.assertEqual(check_delivery_receipt(receipt, allow_in_place=True), "deliverable")

    def test_in_place_unchecked_readback_stays_inspection_only(self):
        receipt = {
            "delivery_evidence": {
                "verdict": "blocked",
                "checks": {
                    "mutation_applied": "passed",
                    "output_saved": "passed",
                    "source_hash_unchanged": "failed",
                    "target_readback": "not_checked",
                    "structural_validation": "passed",
                },
            }
        }
        self.assertEqual(check_delivery_receipt(receipt, allow_in_place=True), "inspection_only")
        with self.assertRaises(ApplyPolicyError):
            check_delivery_receipt(receipt, allow_in_place=True, strict=True)

    def test_strict_mode_still_requires_complete_delivery(self):
        receipt = {"delivery_evidence": {"verdict": "inspection_only", "checks": {}}}
        with self.assertRaises(ApplyPolicyError):
            check_delivery_receipt(receipt, strict=True)

    def test_missing_delivery_evidence_fails_closed(self):
        with self.assertRaises(ApplyPolicyError):
            check_delivery_receipt({"success": True, "save_status": "saved"})


class CliSafeApplyTests(unittest.TestCase):
    def _run(self, params, result, extra=()):
        output, errors = io.StringIO(), io.StringIO()
        with (
            patch("ooxml_client.cli.Client") as factory,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            factory.return_value.call.return_value = result
            code = main(["apply", "--params", json.dumps(params), *extra])
        return code, factory, output.getvalue(), errors.getvalue()

    def test_cli_refuses_in_place_before_launch(self):
        code, factory, _, stderr = self._run(
            {"path": "a.docx", "operation_id": "text.set_container"},
            _deliverable(),
        )
        self.assertEqual(code, 2)
        factory.assert_not_called()
        self.assertEqual(json.loads(stderr)["error"]["kind"], "safe_apply_refused")

    def test_cli_allows_explicit_in_place(self):
        code, factory, stdout, _ = self._run(
            {"path": "a.docx", "operation_id": "text.set_container"},
            _deliverable(),
            ("--allow-in-place",),
        )
        self.assertEqual(code, 0)
        factory.return_value.call.assert_called_once()
        self.assertEqual(json.loads(stdout), _deliverable())

    def test_cli_allows_plan_to_distinct_output_without_allow_plan(self):
        params = {
            "path": "a.docx",
            "output_path": "b.docx",
            "plan": [{"operation_id": "text.set_container"}],
        }
        code, factory, stdout, _ = self._run(params, _deliverable())
        self.assertEqual(code, 0)
        factory.return_value.call.assert_called_once()
        self.assertEqual(json.loads(stdout), _deliverable())

    def test_cli_refuses_plan_without_output_before_launch(self):
        code, factory, _, stderr = self._run(
            {"path": "a.docx", "plan": [{"operation_id": "text.set_container"}]},
            _deliverable(),
        )
        self.assertEqual(code, 2)
        factory.assert_not_called()
        self.assertEqual(json.loads(stderr)["error"]["kind"], "safe_apply_refused")

    def test_cli_warns_but_succeeds_for_inspection_only_receipt(self):
        code, _, stdout, stderr = self._run(
            {
                "path": "a.docx",
                "output_path": "b.docx",
                "operation_id": "text.set_container",
            },
            {"delivery_evidence": {"verdict": "inspection_only", "checks": {}}},
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["delivery_evidence"]["verdict"], "inspection_only")
        self.assertIn("inspection_only", stderr)

    def test_strict_deliverable_rejects_inspection_only(self):
        code, _, stdout, stderr = self._run(
            {
                "path": "a.docx",
                "output_path": "b.docx",
                "operation_id": "text.set_container",
            },
            {"delivery_evidence": {"verdict": "inspection_only", "checks": {}}},
            ("--strict-deliverable",),
        )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout)["delivery_evidence"]["verdict"], "inspection_only")
        self.assertIn("blocked", stderr)

    def test_cli_fails_for_blocked_receipt(self):
        code, _, _, stderr = self._run(
            {
                "path": "a.docx",
                "output_path": "b.docx",
                "operation_id": "text.set_container",
            },
            {"delivery_evidence": {"verdict": "blocked", "checks": {}}},
        )
        self.assertEqual(code, 1)
        self.assertIn("blocked", stderr)

    def test_dry_run_skips_delivery_requirement(self):
        code, _, stdout, _ = self._run(
            {"path": "a.docx", "operation_id": "text.set_container", "dry_run": True},
            {"delivery_evidence": {"verdict": "inspection_only", "checks": {}}},
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["delivery_evidence"]["verdict"], "inspection_only")

    def test_allow_in_place_accepts_expected_source_change(self):
        result = {
            "delivery_evidence": {
                "verdict": "blocked",
                "checks": {
                    "mutation_applied": "passed",
                    "output_saved": "passed",
                    "source_hash_unchanged": "failed",
                    "target_readback": "passed",
                    "structural_validation": "passed",
                },
            }
        }
        code, _, stdout, _ = self._run(
            {"path": "a.docx", "operation_id": "text.set_container"},
            result,
            ("--allow-in-place",),
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout), result)

    def test_env_allow_in_place_accepts_expected_source_change(self):
        result = {
            "delivery_evidence": {
                "verdict": "blocked",
                "checks": {
                    "mutation_applied": "passed",
                    "output_saved": "passed",
                    "source_hash_unchanged": "failed",
                    "target_readback": "passed",
                    "structural_validation": "passed",
                },
            }
        }
        with patch.dict("os.environ", {"OOXML_ALLOW_IN_PLACE": "1"}):
            code, _, stdout, _ = self._run(
                {"path": "a.docx", "operation_id": "text.set_container"},
                result,
            )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout), result)


if __name__ == "__main__":
    unittest.main()
