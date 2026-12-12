"""Command-line access to local Engine operations and its existing MCP server."""

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__, distribute
from .apply_policy import (
    ApplyPolicyError,
    check_delivery_receipt,
    flags_from_env,
    validate_apply_params,
)
from .cli_params import add_passthrough_flags, merge_cli_params
from .cli_workspace import (
    WORKSPACE_COMMANDS,
    add_workspace_cli_parsers,
    run_workspace_cli,
)
from .client import COMMANDS, Client
from .transport import _invalid_constant
from .errors import ClientError
from .probe import run_probe
from .runtime import runtime_command
from .status import status as runtime_status


def _operation_parsers(commands):
    for name in COMMANDS:
        command = commands.add_parser(name, help=f"Call ooxml_{name} with the runtime's JSON parameters")
        inputs = command.add_mutually_exclusive_group()
        inputs.add_argument("--params", default=None, help="JSON object of runtime parameters")
        inputs.add_argument("--params-file", type=Path, help="Read a UTF-8 JSON parameter object from a file")
    add_passthrough_flags(commands)
    commands.choices["validate"].add_argument(
        "--strict", action="store_true", help="Compatibility flag; validation failures already exit 1"
    )
    commands.choices["validate"].add_argument(
        "--allow-invalid", action="store_true", help="Exit 0 even when validation passed=false"
    )
    commands.choices["validate"].add_argument(
        "--fail-on-findings", action="store_true", help="Exit 1 when status=passed but findings exist"
    )
    commands.choices["apply"].add_argument(
        "--fail-on-failure",
        action="store_true",
        help="Compatibility flag; apply failures already exit 1 with a JSON receipt",
    )
    commands.choices["apply"].add_argument(
        "--allow-in-place",
        action="store_true",
        help="Allow output_path to equal path or be omitted",
    )
    commands.choices["apply"].add_argument(
        "--allow-plan",
        action="store_true",
        help="Compatibility flag; plans to a distinct output are allowed by default",
    )
    commands.choices["apply"].add_argument(
        "--inspect-only",
        action="store_true",
        help="Compatibility flag; non-blocked incomplete evidence already exits 0 with a warning",
    )
    commands.choices["apply"].add_argument(
        "--strict-deliverable",
        action="store_true",
        help="Exit 1 unless every delivery evidence check passed",
    )


def _distribution_parsers(commands):
    mcp = commands.add_parser("mcp", help="Run the installed Engine's MCP server over stdio")
    mcp.add_argument("--profile", choices=["core", "workflow"], default="core")
    probe = commands.add_parser("probe", help="Probe an MCP profile through the packaged runtime")
    probe.add_argument("--profile", choices=["core", "workflow", "pdf"], required=True)
    probe.add_argument("--sample", type=Path, help="Workflow probe source document")
    register = commands.add_parser("register", help="Register the MCP server with an agent application")
    register.add_argument("agent", choices=["claude", "codex"])
    register.add_argument("--scope", choices=["local", "project"], default="local", help="claude only")
    register.add_argument("--force", action="store_true", help="Replace an existing ooxml registration")
    register.add_argument("--dry-run", action="store_true", help="Print the write without performing it")
    skill = commands.add_parser(
        "install-skill",
        help="Install the bundled OOXML skill tree beside a target SKILL.md file",
    )
    skill.add_argument(
        "--target",
        type=Path,
        default=None,
        help="Target SKILL.md file; manifest, references, and examples are installed beside it",
    )
    skill.add_argument(
        "--force",
        action="store_true",
        help="Replace existing regular files in the complete managed skill tree",
    )
    act = commands.add_parser("activate", help="Install a delivery license file")
    act.add_argument("--license", type=Path, required=True, help="Path to the license file")
    commands.add_parser("status", help="Report activation and real runtime serving status")


def _parser():
    parser = argparse.ArgumentParser(
        description="Office operations using a separately installed local Engine.",
        allow_abbrev=False,
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--runtime-python", help="Absolute Python executable path inside the licensed runtime"
    )
    parser.add_argument("--runtime-executable", help="Absolute path to the native ooxml-engine executable")
    parser.add_argument(
        "--timeout", type=float, default=120, help="Per-operation timeout in seconds (default: 120)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    _operation_parsers(commands)
    _distribution_parsers(commands)
    add_workspace_cli_parsers(commands)
    return parser


def _params(args):
    raw = args.params_file.read_text(encoding="utf-8") if args.params_file else args.params
    result = {} if raw is None else json.loads(raw, parse_constant=_invalid_constant)
    if not isinstance(result, dict):
        raise ValueError("Parameters must be a JSON object.")
    return result


def _apply_failed(result):
    validation = result.get("validation")
    validation_failed = isinstance(validation, dict) and validation.get("passed") is False
    return (
        result.get("success") is False
        or result.get("failed_count", 0) > 0
        or result.get("save_status") == "failed"
        or result.get("verification_status") == "failed"
        or validation_failed
        or result.get("saved_but_unusable") is True
    )


def _apply_failure_reason(result):
    """First concrete failure detail from an apply receipt, for the CLI stderr line."""
    for item in result.get("failures") or result.get("results") or []:
        if isinstance(item, dict) and not item.get("success", True) and item.get("error"):
            return str(item["error"])[:300]
    error = result.get("error")
    if isinstance(error, dict) and error.get("message"):
        return str(error["message"])[:300]
    validation = result.get("validation")
    if isinstance(validation, dict):
        findings = validation.get("findings") or []
        if findings:
            first = findings[0]
            detail = first.get("message") or first.get("rule_id") if isinstance(first, dict) else str(first)
            return f"validation: {detail}"[:300]
    if result.get("save_status") == "failed":
        return "the runtime could not save the edited file"
    if result.get("saved_but_unusable") is True:
        return "the file was saved but failed post-save verification"
    return "no further detail in the receipt"


def _dispatch(args):
    if args.command == "register":
        return distribute.register(
            args.agent,
            scope=args.scope,
            force=args.force,
            dry_run=args.dry_run,
            runtime_python=args.runtime_python or os.environ.get("OOXML_RUNTIME_PYTHON"),
            runtime_executable=args.runtime_executable or os.environ.get("OOXML_RUNTIME_EXECUTABLE"),
        )
    if args.command == "install-skill":
        return distribute.install_skill(args.target, force=args.force)
    if args.command == "activate":
        return distribute.activate(args.license)
    if args.command == "probe":
        return run_probe(
            args.profile,
            sample=str(args.sample) if args.sample else None,
            runtime_python=args.runtime_python,
            runtime_executable=args.runtime_executable,
        )
    if args.command == "status":
        return runtime_status(args.runtime_python, args.runtime_executable, timeout=args.timeout)
    if args.command in WORKSPACE_COMMANDS:
        return run_workspace_cli(args)
    params = _runtime_params(args)
    if args.command == "apply":
        env_allow_in_place, env_allow_plan = flags_from_env()
        validate_apply_params(
            params,
            allow_in_place=args.allow_in_place or env_allow_in_place,
            allow_plan=args.allow_plan or env_allow_plan,
        )
    client = Client(
        args.runtime_python,
        runtime_executable=args.runtime_executable,
        timeout=args.timeout,
    )
    return client.call("ooxml_" + args.command, params)


def _runtime_params(args):
    return merge_cli_params(
        args.command,
        _params(args),
        args,
        apply_defaults=args.command == "apply",
    )


def _apply_delivery_failed(args, params, result) -> bool:
    if params.get("dry_run") is True or args.inspect_only:
        return False
    env_allow_in_place, _ = flags_from_env()
    try:
        verdict = check_delivery_receipt(
            result,
            allow_in_place=args.allow_in_place or env_allow_in_place,
            strict=args.strict_deliverable,
        )
    except ApplyPolicyError as exc:
        print(f"Apply delivery evidence blocked: {exc}", file=sys.stderr)
        return True
    if verdict == "inspection_only":
        print(
            "Apply saved output, but delivery evidence is inspection_only; not_checked checks remain.",
            file=sys.stderr,
        )
    return False


def _configure_stdio():
    """Keep JSON receipts UTF-8 even when the caller provides an ASCII locale."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def main(argv=None):
    """Run the command-line entry point and return its exit status."""

    _configure_stdio()
    args = _parser().parse_args(argv)
    try:
        if args.command == "mcp":
            command = runtime_command(args.runtime_python, args.runtime_executable)
            os.environ["OOXML_MCP_PROFILE"] = args.profile
            os.execv(command[0], command)
        result = _dispatch(args)
        params = _runtime_params(args) if args.command == "apply" else None
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        if args.command == "probe" and result.get("status") == "failed":
            print("MCP probe failed: " + ", ".join(result.get("failures") or []), file=sys.stderr)
            return 1
        if (
            args.command == "validate"
            and not args.allow_invalid
            and (
                result.get("status") != "passed"
                or result.get("passed") is False
                or (args.fail_on_findings and bool(result.get("findings")))
            )
        ):
            print("Validation reported failure.", file=sys.stderr)
            return 1
        if args.command == "apply" and _apply_failed(result):
            print(f"Apply reported failure: {_apply_failure_reason(result)}", file=sys.stderr)
            return 1
        if args.command == "apply" and _apply_delivery_failed(args, params, result):
            return 1
        if args.command == "render" and result.get("status") == "failed":
            print("Render reported failure.", file=sys.stderr)
            return 1
        return 0
    except ClientError as exc:
        print(json.dumps({"error": exc.as_dict()}), file=sys.stderr)
        return 1
    except ApplyPolicyError as exc:
        print(json.dumps({"error": {"kind": "safe_apply_refused", "message": str(exc)}}), file=sys.stderr)
        return 2
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": {"kind": "client_input", "message": str(exc)}}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
