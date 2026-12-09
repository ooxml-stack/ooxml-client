# Changelog

## Unreleased

- Add batched `ooxml man --topics` lookup and harden the bundled skill against
  operation-schema discovery fan-out and post-edit `view` verification fan-out.
- Consolidate the customer-facing OOXML agent skill into the client as the single
  canonical packaged skill tree, including references, examples, and manifest.
- Extend `ooxml install-skill` to install the complete skill tree with safe
  collision handling, symlink and hard-link protection, and rollback reporting.

## 0.1.0 - 2026-10-05

- Provide CLI, Python, and MCP access to the separately installed OOXML Engine.
- Add a reproducible `uv.lock`, CI, Dependabot, and OSV dependency audit.
- Publish `py.typed`, critical lint, pyright ratchet, and changed-files
  formatter gates.
