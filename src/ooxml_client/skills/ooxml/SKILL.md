---
name: ooxml
description: Work with Office documents (pptx, docx, xlsx) through the local OOXML MCP
  server and CLI. Use when the user asks to analyze, inspect, locate, compare, validate
  or apply a constrained operation to an Office document, including Chinese requests
  such as 分析/检查/比对/校验/读取/定位/修改 Office 文档.
---

# OOXML document operations (customer skill)

## Priority

1. Default to the local MCP server registered as `ooxml` (tools/list first).
2. Use the `ooxml` CLI for installation, diagnostics and explicit fallback.
3. Documents are processed locally. They are never uploaded to a cloud service.

## Setup check

- `ooxml --version` — the CLI answers with its version.
- `ooxml status` — proves the installed native engine beside `ooxml` is serving
  and reports the client version, engine executable, runtime version, measured
  build identity, artifact, and activation state.
- `ooxml probe --profile core` — initializes stdio MCP, lists exactly eight core
  tools, and reads `ooxml_man(topic="protocol-manifest")`. A nonzero result is
  failed, not a degraded success.
- If any check fails, follow README.md (Install with your agent) from the product page.

## Single-file loop

Use `inspect/view -> apply(plan/create + $id) -> validate -> render selected pages`
for each source. Reuse returned target paths; do not mix snapshots.

1. Inspect and view once: call `ooxml_inspect` for structure, then `ooxml_locate`
   for target paths. Reuse the returned paths; `view.target` may be an array and
   `mode` is `detail/summary/text/xml`.
2. Catalogue only if needed: use MCP `ooxml_man` or CLI
   `ooxml man --params '{"topic": "operations", "output": "summary"}'`. When
   several operation schemas are needed, fetch them together with one
   `ooxml_man(topics=[...], format=...)` call (CLI:
   `ooxml man --topics op1,op2 --format docx`). Add
   `include_escape_hatches=true` / `--include-escape-hatches` only when the normal
   catalogue cannot express the task.
3. Write with one call: prefer one `apply(plan=[...], output_path=...)` atomic
   transaction. A create operation can be step 0; later steps may refer to the
   created object with `$id` aliases instead of a pre-existing target. Inspect
   `delivery_evidence.verdict`.
   Use one `table.set_cells` plan operation for bulk table fill. Its target is a
   DOCX table (`tables[N]`) or a PPTX table shape/table
   (`slides[N].shapes[M]` or `slides[N].shapes[M].table`). Params are exactly
   one of `cells: [{"row": R, "col": C, "text": "..."}]` or rectangular
   `rows: [["..."]]` with optional zero-based `start_row` and `start_col`
   (defaults 0). Duplicate, merged, out-of-bounds, or malformed coordinates fail
   closed; cell styles, runs, and table borders are preserved.
   For PPTX text frames, prefer one `slide.set_texts` operation with target
   `slides[N]` and params
   `{"updates": [{"shape": "slides[N].shapes[M]", "text": "..."}]}`. Every
   update must map an explicit non-table text-frame shape on that same slide.
   Use `table.set_cells` for tables.
   For DOCX multi-paragraph rich text (mixed bold/italic/color/hyperlink runs
   and paragraph styles), prefer one `text.set_paragraphs` operation on `body`,
   `cell`, or `paragraph` targets instead of rewriting runs one by one. For
   CJK or complex-script text, set explicit `east_asia_font` and `cs_font` on
   each run; `font_name` controls ascii/hAnsi only. Set reusable multi-script
   defaults with `theme.set_fonts` on a DOCX `document` or `body` target using
   `major_latin`, `minor_latin`, `major_east_asian`, `minor_east_asian`,
   `major_cs`, and `minor_cs` as needed.
4. Validate: `ooxml_validate` with level `structural` or `semantic`; always validate
   before delivering, and report findings before a result. `level="semantic"`
   returns `status="passed"` (`passed=true`) when zero `ERROR` findings exist
   while retaining all report-only `WARNING` findings and `layout_geometry_facts`
   (PPTX out-of-bounds shapes and overlapping text boxes; DOCX out-of-bounds
   tables and inline images).
5. Verify edits once: 编辑已有文件后，用 **1 次 `ooxml_diff(before, after)`**
   确认非目标部件保全与零未解释漂移；**禁止**循环调用 `ooxml_view` 逐表/逐页/
   逐 XML 扫描未修改的内容。
6. Render as needed: use `ooxml_render` for selected pages/slides when visual
   confirmation matters. Render only current output, include every physical page
   containing modified content in `slides=[...]`, and inspect `artifact_binding`
   and `render_parity` alongside the selected scope.

## Hard rules from paired benchmark

- 需要查询多个操作参数时，优先用 1 次 `ooxml_man(topics=[...], format=...)`
  批量拉取，不要逐个串行调用 `ooxml_man`。
- 编辑已有文件后，用 **1 次 `ooxml_diff(before, after)`** 确认非目标部件保全与
  零未解释漂移；**禁止**循环调用 `ooxml_view` 逐表/逐页/逐 XML 扫描未修改的内容。

## Multi-file workspace operations

For folders containing multiple DOCX/XLSX/PPTX files, prefer the runtime's
multi-file L2 commands (CLI: `ooxml workspace`, `ooxml sync`, `ooxml batch`; or
the standalone `mcp_workspace_server` tools) instead of writing custom directory
traversal or mail-merge scripts:

- `ooxml workspace index <dir>` — incrementally index Office files with an
  out-of-tree SHA-256 cache. Add `--fast` only when matching size/mtime cache
  entries are acceptable; those hits report `hash_verified: false`.
- `ooxml workspace search <dir> --query ... | --kind ... | --defined-name ...` —
  search across files and return addressable `(rel_path, snapshot_id, target)`
  coordinates for direct `ooxml_view` / `ooxml_apply` follow-up.
- `ooxml workspace audit <dir>` — check structural validity, layout geometry
  facts, XLSX formula cache health, and stale cross-document bindings.
- `ooxml sync check|apply <binding.json> [--output-dir <dir>]` — deterministically
  sync XLSX ranges into DOCX/PPTX tables, charts, and text slots with lineage
  receipts while preserving target formatting.
- `ooxml batch fill <template> --data <xlsx|json> --output-dir <dir> --output-pattern <pat>` —
  derive N documents from one template and dataset with residual placeholder and
  layout checks.
- `ooxml workspace assemble <manifest.json> --output <deck.pptx>` — assemble one
  PPTX from explicit ordered section/source-slide selections. Use `--dry-run` to
  validate and compile without writing, and `--lineage-out <lineage.json>` to
  retain the complete slide map and validation evidence.
- `ooxml mcp-workspace` — run the resolved engine's six-tool `ooxml-workspace`
  MCP server over stdio. `ooxml register codex --workspace` (or
  `ooxml register claude --workspace`) adds it beside the core `ooxml` server.

## Reading by format

- PPTX: `ooxml_view(target="slides[N]", mode="summary")` returns the compact
  spatial skeleton. Use `mode="text"` for complete slide text and `mode="detail"`
  for target facts.
- XLSX: use `mode="text"` with `offset_row` and `limit_rows` to paginate large
  sheets; offsets are zero-based and limits are positive.
- DOCX: use `mode="text"` with `offset_block` and `limit_blocks` to paginate long
  text; offsets are zero-based and limits are positive.

## Runtime capability

The bulk table and slide-text operations above require an M3-capable runtime.
Older runtimes may reject the unknown operation or params; inspect the runtime
catalogue before relying on them. Do not infer support from the client version.

## New in 0.1.69 (requires engine 0.1.72+)
PPTX `animation.add` adds entrance animations with explicit `duration_ms` and `delay_ms` (including `on_click` numeric delays and `after_previous`/`with_previous` sequencing).
PPTX `slide.set_transition` sets transition effects, `advance_time_ms`, `advance_on_click`, and optional native `.wav` sound embedding.
PPTX `shape.add_freeform` creates custom vector paths in an explicit fixed coordinate domain (`path_width`, `path_height`, `moveTo`/`lineTo`/`cubicBezTo`/`arcTo`/`close`).
XLSX `cell.set_formula` supports `dynamic_array=true` for native Excel 365 `FILTER(...)` spill arrays with `xl/metadata.xml` (`XLDAPR`), `#SPILL!` blocker collapse, and dependent recalculation.
DOCX `font.embed` embeds TTF/OTF fonts as ODTTF (`word/fonts/fontN.odttf`, `fontTable.xml`, `embedTrueTypeFonts`) with `OS/2 fsType` rights and `cmap` `required_chars` validation.

## New in 0.1.68
`ooxml workspace assemble` builds a deck from a strict manifest with explicit
section ordering, source slides, layout indices, note/background copying, and
optional retheme mappings. It validates the output before returning lineage.

## New in 0.1.66
XLSX `pivot.create` creates worksheet-source pivots.
XLSX `slicer.add` attaches one pivot or table slicer.
PPTX `shape.add_chartex` creates treemap, sunburst, waterfall, or funnel charts.
DOCX `chart.add` creates editable native charts.
DOCX `section.set_watermark` applies exactly one text, image, or clear mode.
DOCX `document.add_toc` writes a TOC field seeded with current heading text.

## XLSX recalculation

Apply defaults to `recalculate="affected"` for XLSX outputs. This recalculates
affected formula cells with the installed `python_xlsx_eval` engine, not native
Excel. Use `"all"` deliberately when the whole workbook needs recalculation;
use `"none"` only when no recalculation is intended. Native Excel calculation is
not implied.

## Habits (fail closed)

- Input is read-only: never modify the source file unless the user explicitly
  opts into in-place editing. An omitted `output_path` or one equal to `path` is
  refused by default.
- Apply is constrained to a distinct output file. Reject unconstrained change
  requests; keep multiple changes in one plan transaction rather than separate
  writes.
- Keep each plan's `snapshot_id` aligned with the previous call's returned
  snapshot when the runtime requires it.
- Treat `blocked` as failure. For `inspection_only`, report the unchecked
  evidence and do not claim full delivery.
- Report the real reason when the engine refuses; never invent an editing capability.
