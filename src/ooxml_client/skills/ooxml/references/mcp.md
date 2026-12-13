# MCP reference

The client registers the engine's MCP server over stdio (local only; there is no
remote MCP). All profiles run on the customer Mac and share one license state.

## Profiles

- default (core): the analysis/constrained-apply tool set registered as `ooxml`.
- workflow: the session workflow tool set registered as `ooxml-workflow`.
- workspace: the six multi-file tools registered as `ooxml-workspace`.

## Agent registration

- Claude Code: `ooxml register claude --scope local` (or `--scope project`).
- Codex: `ooxml register codex`.
- Workspace tools: add `--workspace` to either command. This writes only the
  separate `ooxml-workspace` entry and never replaces the core `ooxml` entry.
- Re-run with `--force` to replace the selected server entry; back up the
  previous configuration first (the launcher does this).

`ooxml mcp-workspace` starts that same six-tool server over stdio. Probe it
with `ooxml probe --profile workspace`; the handshake requires exactly
`ooxml_workspace_index`, `ooxml_workspace_search`, `ooxml_workspace_audit`,
`ooxml_workspace_sync`, `ooxml_workspace_batch`, and
`ooxml_workspace_assemble_deck`, plus runtime/build identity.

The assemble tool accepts a manifest object or manifest path, an explicit output
path, optional lineage output, and dry-run mode. The equivalent CLI form is
`ooxml workspace assemble <manifest.json> --output <deck.pptx>` with optional
`--lineage-out` and `--dry-run`.

## Discovery

1. Start the installed native engine. The client uses an explicit
   `--runtime-executable` or `OOXML_RUNTIME_EXECUTABLE` first, then an explicit
   `--runtime-python` or `OOXML_RUNTIME_PYTHON`. With neither configured, it
   discovers `ooxml-engine` beside the resolved and raw launcher path, then at
   `~/.local/ooxml/bin/ooxml-engine`.
2. Initialize, then discover the available tools with `tools/list`.
3. Call the exact tool names returned by `tools/list` and use the exact schemas
   returned for those tools. Do not check for a local contract filename.
4. For core, require the eight-tool list and call
   `ooxml_man(topic="protocol-manifest")`. Verify its runtime version and build
   identity with `ooxml probe --profile core`; its `status="passed"` field is
   the release acceptance result.

## Guarantees

- Execution is local: tools process documents on this Mac.
- Without an activated license the tools refuse; activate first.
- After activation the tools work offline.
