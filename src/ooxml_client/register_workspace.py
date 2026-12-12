"""Register the separate workspace MCP server without touching core entries."""

import os
import subprocess
from pathlib import Path

from . import distribute
from .errors import ClientError
from .runtime import workspace_command

WORKSPACE_SERVER = "ooxml-workspace"
WORKSPACE_ARGS = ("mcp-workspace",)


def _command(runtime_python=None, runtime_executable=None):
    """Build the client invocation with the resolved engine executable."""
    resolved = workspace_command(
        runtime_python or os.environ.get("OOXML_RUNTIME_PYTHON"),
        runtime_executable or os.environ.get("OOXML_RUNTIME_EXECUTABLE"),
    )
    flag = "--runtime-executable" if resolved[1:2] == ["serve-workspace"] else "--runtime-python"
    return [*distribute.launcher(), flag, resolved[0], *WORKSPACE_ARGS]


def _listed(claude):
    """Return whether the exact ooxml-workspace server is already registered."""
    try:
        result = subprocess.run([claude, "mcp", "list"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return any(
        line.strip().split() and line.strip().split()[0].rstrip(":") == WORKSPACE_SERVER
        for line in result.stdout.splitlines()
    )


def _claude_add(claude, scope, command):
    return [
        claude,
        "mcp",
        "add",
        "--transport",
        "stdio",
        "--scope",
        scope,
        WORKSPACE_SERVER,
        "--",
        *command,
    ]


def register_claude(scope="local", force=False, dry_run=False, runtime_python=None, runtime_executable=None):
    """Register ooxml-workspace in Claude, preserving the core ooxml server."""
    claude = distribute._claude_binary()
    if not dry_run and not force and _listed(claude):
        raise distribute._exists_error(
            "server_exists",
            "An 'ooxml-workspace' MCP server already exists; use --force to replace it.",
        )
    call = _claude_add(claude, scope, _command(runtime_python, runtime_executable))
    if dry_run:
        return {"agent": "claude", "scope": scope, "planned_command": call, "dry_run": True}
    try:
        subprocess.run(call, check=True, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ClientError("register_failed", f"claude mcp add failed: {exc}") from exc
    return {"agent": "claude", "scope": scope, "command": call, "next": _next()}


def _next():
    return [
        "Restart the Claude session to drop old stdio child processes.",
        "Run: ooxml probe --profile workspace",
        "Then call: ooxml_workspace_index",
    ]


def _block(command):
    quoted = ", ".join(f'"{arg}"' for arg in command[1:])
    escaped = command[0].replace("\\", "\\\\").replace('"', '\\"')
    return f'\n[mcp_servers.{WORKSPACE_SERVER}]\ncommand = "{escaped}"\nargs = [{quoted}]\n'


def _replace_workspace_block(existing):
    """Remove only the ooxml-workspace TOML table, leaving every other table alone."""
    marker = f"[mcp_servers.{WORKSPACE_SERVER}]"
    result, skipping = [], False
    for line in existing.splitlines(keepends=True):
        if line.strip() == marker:
            skipping = True
            continue
        if skipping and not line.startswith("["):
            continue
        skipping = False
        result.append(line)
    return "".join(result)


def register_codex(force=False, dry_run=False, runtime_python=None, runtime_executable=None):
    """Append or replace only the ooxml-workspace Codex entry."""
    command = _command(runtime_python, runtime_executable)
    block = _block(command)
    path = Path(distribute.CODEX_CONFIG)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if not dry_run and not force and f"[mcp_servers.{WORKSPACE_SERVER}]" in existing:
        raise distribute._exists_error(
            "server_exists",
            f"'{WORKSPACE_SERVER}' is already configured in {path}; use --force to replace it.",
        )
    if dry_run:
        return {
            "agent": "codex",
            "config": str(path),
            "planned_command": command,
            "block": block,
            "dry_run": True,
        }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_replace_workspace_block(existing) + block, encoding="utf-8")
    except OSError as exc:
        raise ClientError("register_failed", f"Could not update {path}: {exc}") from exc
    return {"agent": "codex", "config": str(path), "command": command, "next": _codex_next()}


def _codex_next():
    return [
        "Restart the Codex session to drop old stdio child processes.",
        "Run: ooxml probe --profile workspace",
        "Then call: ooxml_workspace_index",
    ]


def register(agent, scope="local", force=False, dry_run=False, runtime_python=None, runtime_executable=None):
    """Register ooxml-workspace for Claude or Codex."""
    if agent == "claude":
        return register_claude(scope, force, dry_run, runtime_python, runtime_executable)
    if agent == "codex":
        return register_codex(force, dry_run, runtime_python, runtime_executable)
    raise distribute._exists_error("agent_unknown", f"Unknown agent {agent!r}; expected 'claude' or 'codex'.")
