"""Select a separately installed runtime without importing its packages."""

import os
import sys
from pathlib import Path

from .errors import ClientError

MODULE = "ooxml_operation_engine.mcp_server"
CLI_MODULE = "ooxml_operation_engine.cli"
NATIVE_COMMAND = ("serve", "--transport", "stdio")
WORKSPACE_COMMAND = ("serve-workspace", "--transport", "stdio")
NATIVE_NAME = "ooxml-engine"


def _executable(value, kind):
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ClientError("runtime_not_configured", f"The {kind} must have an absolute path.")
    if not path.is_file() or not os.access(path, os.X_OK):
        raise ClientError("runtime_not_available", f"The configured {kind} is unavailable.")
    return path


def _configured_native(runtime_executable=None):
    """Return an explicitly configured native engine executable."""
    value = runtime_executable or os.environ.get("OOXML_RUNTIME_EXECUTABLE")
    return _executable(value, "runtime executable") if value else None


def _configured_python(runtime_python=None):
    """Return an explicitly configured legacy Python runtime executable."""
    value = runtime_python or os.environ.get("OOXML_RUNTIME_PYTHON")
    return _executable(value, "runtime Python executable") if value else None


def _argv0(argv0=None):
    """Return the launcher path, separately overridable by tests."""
    return Path(argv0 if argv0 is not None else sys.argv[0]).expanduser()


def _home(home=None):
    """Return the discovery home, separately overridable by tests."""
    return Path(home).expanduser() if home is not None else Path.home()


def _unique_paths(candidates):
    """Preserve candidate order while removing equivalent executable paths."""
    seen, unique = set(), []
    for candidate in candidates:
        key = candidate.resolve(strict=False)
        if key not in seen:
            seen.add(key)
            unique.append(candidate)
    return unique


def _discovery_candidates(argv0=None, home=None):
    """Return native-engine candidates in the required precedence order."""
    launcher = _argv0(argv0)
    resolved = launcher.resolve(strict=False)
    candidates = []
    if resolved.parent != launcher.parent:
        candidates.append(resolved.parent / NATIVE_NAME)
    candidates.extend(
        [
            launcher.parent / NATIVE_NAME,
            _home(home) / ".local" / "ooxml" / "bin" / NATIVE_NAME,
        ]
    )
    return _unique_paths(candidates)


def _adjacent_native(argv0=None, home=None):
    """Return the first executable native engine near the client launcher."""
    for candidate in _discovery_candidates(argv0, home):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def _selected_runtime(runtime_python=None, runtime_executable=None, *, argv0=None, home=None):
    """Return the selected native path or legacy Python path."""
    native = _configured_native(runtime_executable)
    if native is not None:
        return "native", native
    python = _configured_python(runtime_python)
    if python is not None:
        return "python", python
    adjacent = _adjacent_native(argv0, home)
    if adjacent is not None:
        return "native", adjacent
    raise ClientError(
        "runtime_not_configured",
        "Set OOXML_RUNTIME_EXECUTABLE to the native OOXML engine executable, "
        "or set OOXML_RUNTIME_PYTHON for the legacy Python runtime.",
    )


def runtime_command(
    runtime_python=None,
    runtime_executable=None,
    *,
    argv0=None,
    home=None,
):
    """Return the command that starts the selected runtime's MCP server."""
    kind, path = _selected_runtime(runtime_python, runtime_executable, argv0=argv0, home=home)
    return [str(path), *NATIVE_COMMAND] if kind == "native" else [str(path), "-I", "-B", "-m", MODULE]


def workspace_command(
    runtime_python=None,
    runtime_executable=None,
    *,
    argv0=None,
    home=None,
):
    """Return the command that starts the selected runtime's workspace MCP server."""
    kind, path = _selected_runtime(runtime_python, runtime_executable, argv0=argv0, home=home)
    if kind == "native":
        return [str(path), *WORKSPACE_COMMAND]
    return [str(path), "-I", "-B", "-m", CLI_MODULE, *WORKSPACE_COMMAND]
