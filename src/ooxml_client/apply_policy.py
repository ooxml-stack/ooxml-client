"""Client-side default safety policy for ooxml_apply."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


class ApplyPolicyError(ValueError):
    """The apply request is outside the client's default safe envelope."""


def validate_apply_params(
    params: dict[str, Any],
    *,
    allow_in_place: bool = False,
    allow_plan: bool = False,
) -> None:
    """Require one operation and a distinct output unless explicitly opted out."""
    if params.get("dry_run") is True:
        return
    plan = params.get("plan")
    if plan is not None and not allow_plan:
        raise ApplyPolicyError(
            "Client safe mode refuses plan apply by default; pass --allow-plan for an explicit plan."
        )
    operation = params.get("operation_id") or params.get("operation")
    if plan is None and not operation:
        raise ApplyPolicyError("Apply requires operation_id or operation.")
    output = params.get("output_path")
    source = params.get("path")
    if not isinstance(source, str) or not source:
        raise ApplyPolicyError("Apply requires a file path.")
    if output is None:
        if _is_create_operation(operation):
            raise ApplyPolicyError("Create apply requires output_path.")
        if not allow_in_place:
            raise ApplyPolicyError(
                "Client safe mode requires output_path; pass --allow-in-place to edit the source."
            )
        return
    if not isinstance(output, str) or not output:
        raise ApplyPolicyError("output_path must be a nonempty string.")
    if _same_path(source, output) and not allow_in_place:
        raise ApplyPolicyError(
            "Client safe mode requires an output_path distinct from path; pass --allow-in-place to overwrite."
        )


def check_delivery_receipt(
    result: Any,
    *,
    allow_in_place: bool = False,
    strict: bool = False,
) -> str:
    """Return the effective delivery verdict; raise only for blocked evidence."""
    if not isinstance(result, dict):
        raise ApplyPolicyError("Apply receipt must be an object.")
    evidence = result.get("delivery_evidence")
    if not isinstance(evidence, dict):
        raise ApplyPolicyError("Apply receipt has no delivery_evidence; update the runtime.")
    checks = evidence.get("checks")
    if not isinstance(checks, dict):
        raise ApplyPolicyError("delivery_evidence.checks must be an object.")
    verdict = _effective_verdict(evidence.get("verdict"), checks, allow_in_place)
    if verdict == "blocked":
        detail = evidence.get("not_checked") or checks
        raise ApplyPolicyError(f"Apply receipt is blocked: {detail}")
    if strict and verdict != "deliverable":
        detail = evidence.get("not_checked") or checks
        raise ApplyPolicyError(f"Apply receipt is {verdict!r}, not deliverable: {detail}")
    return verdict


def flags_from_env() -> tuple[bool, bool]:
    """Return (allow_in_place, allow_plan) from explicit client env opt-ins."""
    return (
        _enabled("OOXML_ALLOW_IN_PLACE"),
        _enabled("OOXML_ALLOW_PLAN"),
    )


def _enabled(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _effective_verdict(verdict: Any, checks: dict[str, Any], allow_in_place: bool) -> str:
    if verdict != "blocked":
        return str(verdict)
    if not allow_in_place:
        return "blocked"
    remaining = {name: status for name, status in checks.items() if name != "source_hash_unchanged"}
    if any(status == "failed" for status in remaining.values()):
        return "blocked"
    if any(status == "not_checked" for status in remaining.values()):
        return "inspection_only"
    return "deliverable"


def _is_create_operation(operation: Any) -> bool:
    return operation in {"presentation.create", "workbook.create", "document.create"}


def _same_path(left: str, right: str) -> bool:
    try:
        return Path(left).resolve() == Path(right).resolve()
    except OSError:
        return False
