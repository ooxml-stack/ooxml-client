"""Report local activation and real runtime serving status."""

import json
from pathlib import Path

from . import __version__
from .client import Client
from .distribute import LICENSE_DIR
from .errors import ClientError
from .runtime import runtime_command


def _license_state(directory):
    """Return the redacted local activation state without launching a runtime."""
    path = Path(directory) / "license.json"
    if not path.is_file():
        return None, {
            "installed": False,
            "serving": "inactive",
            "reason": "license_missing",
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, {
            "installed": False,
            "serving": "inactive",
            "reason": "license_unreadable",
        }
    return payload, None


def _active_identity(command, manifest):
    """Build identity fields or reject a manifest that cannot prove serving."""
    build = manifest.get("build") if isinstance(manifest, dict) else None
    version = manifest.get("runtime_version") if isinstance(manifest, dict) else None
    if not isinstance(version, str) or not version:
        raise ClientError("invalid_response", "Runtime manifest has no runtime_version.")
    if not isinstance(build, dict) or not isinstance(build.get("id"), str):
        raise ClientError("invalid_response", "Runtime manifest has no measured build identity.")
    return {
        "client_version": __version__,
        "executable_path": str(Path(command[0]).expanduser()),
        "runtime_version": version,
        "build": build,
    }


def status(
    runtime_python=None,
    runtime_executable=None,
    *,
    license_dir=None,
    timeout=120,
):
    """Return a redacted activation and serving status object."""
    directory = Path(license_dir) if license_dir is not None else LICENSE_DIR
    payload, inactive = _license_state(directory)
    if inactive is not None:
        return {**inactive, "client_version": __version__}
    base = {
        "installed": True,
        "license_id": payload.get("license_id"),
        "artifact_id": payload.get("artifact_id"),
        "expiry": payload.get("expiry"),
        "client_version": __version__,
    }
    try:
        command = runtime_command(runtime_python, runtime_executable)
        manifest = Client(command=command, timeout=timeout).man(topic="protocol-manifest")
        identity = _active_identity(command, manifest)
    except ClientError as exc:
        return {**base, "serving": "inactive", "error": exc.as_dict()}
    return {**base, "serving": "active", **identity}
