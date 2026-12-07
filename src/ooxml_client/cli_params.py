"""Register and merge typed CLI flags into runtime JSON parameters."""

from __future__ import annotations

import argparse
from typing import Any, Mapping

PASSTHROUGH_FLAGS = {
    "view": ("offset_block", "limit_blocks", "offset_row", "limit_rows"),
    "apply": ("recalculate",),
    "man": ("include_escape_hatches",),
}


class CliParamError(ValueError):
    """A typed flag conflicts with the JSON parameters supplied by the caller."""


def _flag_value(args: Any, name: str, default: Any = None) -> Any:
    return getattr(args, name, default)


def _nonnegative(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return number


def _positive(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def add_passthrough_flags(commands: Any) -> None:
    """Register typed flags on the operation subparsers."""
    view = commands.choices["view"]
    view.add_argument(
        "--offset-block", type=_nonnegative, default=None, help="DOCX text start block (zero-based)"
    )
    view.add_argument(
        "--limit-blocks", type=_positive, default=None, help="DOCX text maximum blocks to return"
    )
    view.add_argument(
        "--offset-row", type=_nonnegative, default=None, help="XLSX text start row (zero-based)"
    )
    view.add_argument("--limit-rows", type=_positive, default=None, help="XLSX text maximum rows to return")
    commands.choices["apply"].add_argument(
        "--recalculate",
        choices=["affected", "all", "none"],
        default=None,
        help="XLSX recalculation after apply (default: affected)",
    )
    commands.choices["man"].add_argument(
        "--include-escape-hatches",
        action="store_true",
        default=None,
        help="Include escape-hatch operations in the manual catalogue",
    )


def merge_cli_params(
    command: str,
    params: Mapping[str, Any],
    args: Any,
    *,
    apply_defaults: bool = False,
) -> dict[str, Any]:
    """Return runtime params with explicit flags taking precedence.

    A same-key JSON value must agree with the explicit flag. Requiring agreement
    keeps one source of truth and prevents silently ambiguous invocations.
    """
    result = dict(params)
    for name in PASSTHROUGH_FLAGS.get(command, ()):
        value = _flag_value(args, name)
        if value is None:
            continue
        if name in result and result[name] != value:
            raise CliParamError(f"--{name.replace('_', '-')} conflicts with the existing {name!r} parameter.")
        result[name] = value
    if command == "apply" and "recalculate" not in result and apply_defaults:
        result["recalculate"] = "affected"
    return result
