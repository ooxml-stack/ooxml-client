"""CLI parsing and dispatch for distribution commands."""

from __future__ import annotations

from pathlib import Path

from . import distribute
from .register_workspace import register as register_workspace


def add_distribution_parsers(commands) -> None:
    """Register MCP, probe, registration, skill, activation, and status commands."""
    _add_mcp_parsers(commands)
    _add_registration_parser(commands)
    _add_skill_activation_parsers(commands)


def _add_mcp_parsers(commands) -> None:
    mcp = commands.add_parser("mcp", help="Run the installed Engine's MCP server over stdio")
    mcp.add_argument("--profile", choices=["core", "workflow"], default="core")
    probe = commands.add_parser("probe", help="Probe an MCP profile through the packaged runtime")
    probe.add_argument("--profile", choices=["core", "workflow", "workspace", "pdf"], required=True)
    probe.add_argument("--sample", type=Path, help="Workflow probe source document")


def _add_registration_parser(commands) -> None:
    register = commands.add_parser("register", help="Register an MCP server with an agent")
    register.add_argument("agent", choices=["claude", "codex"])
    register.add_argument("--scope", choices=["local", "project"], default="local", help="claude only")
    register.add_argument("--workspace", action="store_true", help="Register only ooxml-workspace")
    register.add_argument("--force", action="store_true", help="Replace only the selected entry")
    register.add_argument("--dry-run", action="store_true", help="Print without writing")


def _add_skill_activation_parsers(commands) -> None:
    skill = commands.add_parser(
        "install-skill",
        help="Install the bundled OOXML skill tree beside a target SKILL.md file",
        description=(
            "Install the complete managed skill tree: SKILL.md, skill-manifest.json, "
            "references/, and examples/ beside the target SKILL.md."
        ),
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
    act.add_argument("--license", type=Path, required=True)
    commands.add_parser("status", help="Report activation and serving status")


def dispatch_distribution(args):
    """Dispatch a parsed distribution command to its client helper."""
    if args.command == "register":
        register = register_workspace if args.workspace else distribute.register
        return register(
            args.agent,
            scope=args.scope,
            force=args.force,
            dry_run=args.dry_run,
            runtime_python=args.runtime_python,
            runtime_executable=args.runtime_executable,
        )
    if args.command == "install-skill":
        return distribute.install_skill(args.target, force=args.force)
    if args.command == "activate":
        return distribute.activate(args.license)
    return None
