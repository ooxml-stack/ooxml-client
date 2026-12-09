"""Register and merge typed CLI flags into runtime JSON parameters."""

from __future__ import annotations

import argparse
from typing import Any, Mapping

PASSTHROUGH_FLAGS = {
    "view": ("offset_block", "limit_blocks", "offset_row", "limit_rows"),
    "apply": ("recalculate",),
    "man": ("format", "include_escape_hatches"),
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
        "--topic",
        dest="topic_topics",
        action="append",
        default=None,
        help="Operation manual topic; repeat or use comma-separated values",
    )
    commands.choices["man"].add_argument(
        "--topics",
        dest="batch_topics",
        action="append",
        default=None,
        help="Comma-separated operation manual topics fetched in one call",
    )
    commands.choices["man"].add_argument(
        "--format",
        default=None,
        help="Filter operation topics by format (for example docx, pptx, xlsx)",
    )
    commands.choices["man"].add_argument(
        "--include-escape-hatches",
        action="store_true",
        default=None,
        help="Include escape-hatch operations in the manual catalogue",
    )


def _man_topics(args: Any) -> list[str] | None:
    raw = list(_flag_value(args, "topic_topics", None) or ())
    raw.extend(_flag_value(args, "batch_topics", None) or ())
    topics = [part.strip() for value in raw for part in value.split(",") if part.strip()]
    if raw and not topics:
        raise CliParamError("--topic/--topics requires at least one non-empty topic.")
    return topics or None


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
    if command == "man":
        topics = _man_topics(args)
        if topics is not None:
            if "topic" in result:
                raise CliParamError("--topic/--topics conflicts with the existing 'topic' parameter.")
            if "topics" in result and result["topics"] != topics:
                raise CliParamError("--topic/--topics conflicts with the existing 'topics' parameter.")
            result["topics"] = topics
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
