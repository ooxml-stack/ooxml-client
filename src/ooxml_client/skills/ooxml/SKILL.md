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
- `ooxml status` — answers with the runtime artifact and the activation state.
- If either fails, follow README.md (Install with your agent) from the product page.

## Workflow (in order)

1. Inspect and view once: call `ooxml_inspect` for structure, then `ooxml_locate`
   for target paths and `ooxml_view` for the needed details. Reuse the returned
   paths; `view.target` may be an array and `mode` is `detail/summary/text/xml`.
2. Catalogue only if needed: use MCP `ooxml_man` or CLI
   `ooxml man --params '{"topic": "operations", "output": "summary"}'` for operation
   IDs and target types.
3. Apply changes to a distinct output file: use `ooxml_apply` with one
   `operation_id`, or, when multiple changes are needed, one
   `apply(plan=[...], output_path=...)` call as a single atomic transaction.
   Inspect `delivery_evidence.verdict`.
4. Validate: `ooxml_validate` with level `structural` or `semantic`; always validate
   before delivering, and report findings before a result.

## Habits (fail closed)

- Input is read-only: never modify the source file unless the user explicitly
  opts into in-place editing. An omitted `output_path` or one equal to `path` is
  refused by default.
- Apply is constrained to a distinct output file. Reject unconstrained change
  requests; keep multiple changes in one plan transaction rather than separate
  writes.
- Treat `blocked` as failure. For `inspection_only`, report the unchecked
  evidence and do not claim full delivery.
- Report the real reason when the engine refuses; never invent an editing capability.
