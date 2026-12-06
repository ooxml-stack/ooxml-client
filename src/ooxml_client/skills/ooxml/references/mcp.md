# MCP reference

The client registers the engine's MCP server over stdio (local only; there is no
remote MCP). Both profiles run on the customer Mac and share one license state.

## Profiles

- default (core): the analysis/constrained-apply tool set registered as `ooxml`.
- workflow: the session workflow tool set registered as `ooxml-workflow`.

## Agent registration

- Claude Code: `ooxml register claude --scope local` (or `--scope project`).
- Codex: `ooxml register codex`.
- Re-run with `--force` to replace an existing registration; back up the previous
  configuration first (the launcher does this).

## Discovery

1. Initialize, then discover the available tools with `tools/list`.
2. Call the exact tool names returned by `tools/list` and use the exact schemas
   returned for those tools. Do not check for a local contract filename.

## Guarantees

- Execution is local: tools process documents on this Mac.
- Without an activated license the tools refuse; activate first.
- After activation the tools work offline.
