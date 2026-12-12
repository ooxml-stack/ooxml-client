# CLI reference

Every operation takes one JSON object via `--params '<JSON>'` (or `--params-file <path>`).
There is no `key=value` syntax. Typed flags may be combined with either source.
When a flag repeats a JSON key, values must agree; conflicts exit 2 before the
runtime starts. A valid explicit flag overrides an absent or equal JSON value.

## Reading and discovery flags

- `ooxml view ... --offset-block N --limit-blocks N` paginate DOCX text blocks.
- `ooxml view ... --offset-row N --limit-rows N` paginate XLSX text rows.
- `ooxml man --topics op1,op2 --format docx` fetches multiple operation manuals
  in one call. `--topic` is repeatable and also accepts comma-separated values.
  A conflicting `topic` or `topics` value in `--params` exits 2 before the
  runtime starts.
- `ooxml man ... --include-escape-hatches` includes escape-hatch operations.
- Negative offsets and non-positive limits are invalid arguments and exit 2.
- `mode="summary"` on `target="slides[N]"` is the compact PPTX spatial skeleton.

## Setup and diagnostics

- `ooxml --version` — CLI version.
- `ooxml status` — runtime artifact plus activation state (active / license_missing);
  when active, it also reports client version, engine executable, runtime version,
  and measured build identity.
- `ooxml probe --profile core` — real stdio MCP initialize, eight-tool list, and
  protocol-manifest call; exit 1 unless the handshake passes.
- `ooxml activate --license /abs/delivery-license.json` — install a delivery license.

## Operations

- `ooxml man` — operation catalogue (`{"topic": "operations", "output": "summary"}`).
- `ooxml inspect` — document overview; add `"view": "layout"` for PPTX layouts.
- `ooxml locate` — target paths (`{"view": "slides", "limit": 20}`); paginate with
  `limit` and `offset`.
- `ooxml view` — read a target (`mode`: `detail/summary/text/xml`); `target` may be an array.
  Use `mode="text"` with the format-specific pagination flags for long text.
- `ooxml diff` — compare two documents (`modes`: `["opc","xml","semantic"]`).
- `ooxml validate` — `{"level": "structural"}` or `"semantic"`; always validate first.
- `ooxml apply` — one constrained operation, or one atomic plan when multiple
  changes are needed, written to a distinct output file:
  `{"path": "...", "output_path": "...", "operation_id": "...", "target": "...", "params": {...}}`
  or `{"path": "...", "output_path": "...", "plan": [...]}`.
  The plan may begin with a create operation (step 0). Later plan steps may use
  `$id` aliases for objects created in earlier steps.
  Prefer one `table.set_cells` plan operation for bulk table fill. Target a DOCX
  table (`tables[N]`) or a PPTX table shape/table (`slides[N].shapes[M]` or
  `slides[N].shapes[M].table`). Params are exactly one of:
  `cells: [{"row": R, "col": C, "text": "..."}]`, or rectangular
  `rows: [["..."]]` with optional zero-based `start_row`/`start_col` (default 0).
  Duplicate, merged, out-of-bounds, or malformed coordinates fail closed before
  persistence; cell styles, runs, and table borders are preserved.
  For PPTX text frames, use one `slide.set_texts` operation targeting `slides[N]`
  with `{"updates": [{"shape": "slides[N].shapes[M]", "text": "..."}]}`. Every
  shape must be an explicit non-table text frame on the same slide. Use
  `table.set_cells` for tables, not text updates.
  XLSX apply defaults to `recalculate="affected"`. `--recalculate
  affected|all|none` selects the recalculation scope explicitly; the calculation
  engine is `python_xlsx_eval`, not native Excel.
  Plans to a distinct output are allowed by default. The default policy refuses
  in-place writes: omitting `output_path` or setting it equal to `path` requires
  explicit `--allow-in-place` or `OOXML_ALLOW_IN_PLACE=1`. `--allow-plan` remains
  only as a compatibility flag and is not required. `blocked` evidence exits
  nonzero. `inspection_only` exits 0 with a warning and remains distinguishable
  in the JSON receipt. Use `--strict-deliverable` when every evidence check must
  pass.
- Loop for one source: inspect/view → apply(plan/create + `$id`) → validate →
  render selected pages when visual evidence is needed.
- `table.set_cells` and `slide.set_texts` require an M3-capable runtime. Older
  runtimes may reject the unknown operation or params; confirm support in the
  runtime catalogue rather than inferring it from the client version.

## Multi-file workspace, sync, and batch commands

- `ooxml workspace index <root> [--glob '**/*'] [--max-files 200] [--cache-dir <dir>]`
- `ooxml workspace search <root> [--query <text>] [--kind <kind>] [--defined-name <name>] [--format <fmt>] [--limit 50]`
- `ooxml workspace audit <root> [--no-layout] [--no-formulas] [--binding-file <path>]`
- `ooxml sync check <binding.json> [--lineage-file <path>]`
- `ooxml sync apply <binding.json> --output-dir <dir> [--lineage-out <path>] [--dry-run]`
- `ooxml batch fill <template> --data <xlsx|json> --output-dir <dir> --output-pattern <pat> [--sheet <name>] [--cell-range <A1:Z9>] [--table-bindings <json>] [--dry-run]`

## Fallback rule

Prefer the registered MCP server. Use the CLI when MCP is not reachable, for
diagnostics, and for installation. Both layers share one local runtime and one
license state; there are no separate permissions.
