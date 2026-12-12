"""CLI forwarding for multi-file workspace, sync, and batch commands."""

import argparse
import json
import subprocess

from .errors import ClientError
from .runtime import CLI_MODULE, runtime_command

WORKSPACE_COMMANDS = ("workspace", "sync", "batch")


def add_workspace_cli_parsers(commands):
    """Register thin forwarding parsers for multi-file runtime subcommands."""
    for name, help_text in (
        ("workspace", "Index, search, or audit a directory of Office files"),
        ("sync", "Check or apply cross-document XLSX -> DOCX/PPTX bindings"),
        ("batch", "Batch generate Office files from a template and dataset"),
    ):
        parser = commands.add_parser(name, help=help_text, add_help=False)
        parser.add_argument("forward_args", nargs=argparse.REMAINDER)
    commands.add_parser("mcp-workspace", help="Run the installed Engine's workspace MCP server over stdio")


def runtime_cli_prefix(runtime_python=None, runtime_executable=None):
    """Build the engine CLI argv prefix from the configured runtime command."""
    cmd = runtime_command(runtime_python, runtime_executable)
    if len(cmd) >= 3 and cmd[-3:] == ["serve", "--transport", "stdio"]:
        return cmd[:-3]
    if len(cmd) >= 2 and cmd[-2] == "-m":
        return [*cmd[:-1], CLI_MODULE]
    return cmd


def run_workspace_cli(args):
    """Forward `workspace`, `sync`, or `batch` arguments to the local engine CLI."""
    prefix = runtime_cli_prefix(args.runtime_python, args.runtime_executable)
    argv = [*prefix, args.command, *(args.forward_args or [])]
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=args.timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise ClientError("runtime_timeout", f"Workspace command timed out after {args.timeout}s.") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise ClientError(
            "runtime_error",
            detail or f"Engine exited with code {completed.returncode}.",
        )
    text = completed.stdout.strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"output": text}
