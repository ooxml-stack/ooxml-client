"""Transactional installation of the bundled OOXML skill tree."""

import os
import shutil
import stat
import tempfile
from importlib.resources import files
from pathlib import Path

from .errors import ClientError

SKILL_FILES = (
    "SKILL.md",
    "skill-manifest.json",
    "references/cli.md",
    "references/mcp.md",
    "references/boundaries.md",
    "examples/word-review.md",
    "examples/excel-decision.md",
    "examples/pptx-boundary-refusal.md",
)


def _skill_resource():
    return files("ooxml_client.skills") / "ooxml"


def _skill_destination(root, relative):
    """Map the root skill file to the target while preserving sibling assets."""
    return root if relative == "SKILL.md" else root.parent / relative


def _exists_error(kind, message):
    """Collision and input errors exit 2, matching the CLI convention."""
    return ValueError(f"{kind}: {message}")


def _lexists(path):
    """Return true for files, directories, and broken symlinks."""
    return path.is_symlink() or path.exists()


def _invalid_target(path, reason):
    raise _exists_error("skill_target_invalid", f"Invalid skill target {path}: {reason}")


def _safe_directory(root, path):
    """Reject symlinks and files from the target root down to one managed parent."""
    if _lexists(root):
        if root.is_symlink():
            _invalid_target(root, "symlinked target root is not allowed")
        if not root.is_dir():
            _invalid_target(root, "target root is not a directory")
    current = path
    while current != root:
        if _lexists(current):
            if current.is_symlink():
                _invalid_target(current, "symlinked managed parent directory is not allowed")
            if not current.is_dir():
                _invalid_target(current, "managed parent path component is not a directory")
        current = current.parent


def _preflight(path, force):
    """Validate every managed destination before any target write occurs."""
    if path.name != "SKILL.md":
        _invalid_target(path, "target must end with SKILL.md")
    root = path.parent
    if _lexists(root) and root.is_symlink():
        _invalid_target(root, "symlinked target root is not allowed")
    _safe_directory(root, root)
    for relative in SKILL_FILES:
        destination = _skill_destination(path, relative)
        _safe_directory(root, destination.parent)
        if not _lexists(destination):
            continue
        if destination.is_symlink():
            _invalid_target(destination, "symlinked managed path is not allowed")
        if not destination.is_file():
            _invalid_target(destination, "managed leaf must be a regular file")
        if not force:
            raise _exists_error(
                "skill_exists",
                f"Managed path {destination} already exists; use --force to replace regular managed files.",
            )


def _publish_file(source, destination):
    """Atomically replace the destination entry with a complete staged file.

    The temporary file is created in the destination directory so os.replace
    stays on the same filesystem. Replacing the directory entry, rather than
    truncating it, detaches any pre-existing hard link from the managed path.
    """
    if not callable(getattr(os, "replace", None)):
        raise OSError("atomic file replacement is unavailable on this platform")
    content = source.read_bytes()
    mode = (
        stat.S_IMODE(destination.stat(follow_symlinks=False).st_mode)
        if _lexists(destination)
        else 0o644
    )
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    temporary_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary_path, mode)
        os.replace(temporary_path, destination)
    except BaseException:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _make_parents(path, created_dirs):
    missing = []
    current = path
    while not _lexists(current):
        missing.append(current)
        current = current.parent
    path.mkdir(parents=True, exist_ok=True)
    created_dirs.extend(directory for directory in reversed(missing) if directory.is_dir())


def _rollback(backups, created, created_dirs):
    """Best-effort rollback, returning every cleanup failure with its path."""
    failures = []
    for destination in reversed(created):
        try:
            destination.unlink(missing_ok=True)
        except OSError as exc:
            failures.append(_rollback_failure("remove_created_file", destination, exc))
    for destination, backup in backups.items():
        try:
            _publish_file(backup, destination)
        except OSError as exc:
            failures.append(_rollback_failure("restore_backup", destination, exc))
    for directory in reversed(created_dirs):
        try:
            directory.rmdir()
        except OSError as exc:
            failures.append(_rollback_failure("remove_created_directory", directory, exc))
    return failures


def _rollback_failure(action, path, exc):
    return {"action": action, "path": str(path), "error": f"{type(exc).__name__}: {exc}"}


def _write_error(destination, exc, rollback_failures):
    cause = f"{type(exc).__name__}: {exc}"
    message = f"Could not write {destination}: {cause}"
    if rollback_failures:
        details = "; ".join(
            f"{failure['action']} {failure['path']}: {failure['error']}"
            for failure in rollback_failures
        )
        message += f"; rollback failed: {details}"
    return ClientError(
        "skill_write_failed",
        message,
        details={
            "destination": str(destination),
            "write_failure": cause,
            "rollback_failures": rollback_failures,
        },
    )


def _publish(staging, path):
    """Publish auxiliaries first and SKILL.md last, restoring managed files on failure."""
    backups, created, created_dirs = {}, [], []
    order = tuple(relative for relative in SKILL_FILES if relative != "SKILL.md") + ("SKILL.md",)
    destination = path
    try:
        for relative in order:
            destination = _skill_destination(path, relative)
            if _lexists(destination):
                backup = staging / "__backup__" / relative
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(destination, backup)
                backups[destination] = backup
            _make_parents(destination.parent, created_dirs)
            if not _lexists(destination):
                created.append(destination)
            _publish_file(staging / relative, destination)
    except OSError as exc:
        rollback_failures = _rollback(backups, created, created_dirs)
        raise _write_error(destination, exc, rollback_failures) from exc


def install_skill(path, force):
    """Install the complete staged tree beside an already-resolved SKILL.md path."""
    _preflight(path, force)
    source = _skill_resource()
    try:
        with tempfile.TemporaryDirectory(prefix="ooxml-skill-") as folder:
            staging = Path(folder)
            for relative in SKILL_FILES:
                staged = staging / relative
                staged.parent.mkdir(parents=True, exist_ok=True)
                staged.write_bytes((source / relative).read_bytes())
            _publish(staging, path)
    except ClientError:
        raise
    except OSError as exc:
        raise ClientError("skill_write_failed", f"Could not stage bundled skill: {exc}") from exc
    return {"skill": str(path.resolve()), "next": ["The skill takes effect in your next agent session."]}
