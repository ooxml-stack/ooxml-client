# OOXML Client

Command-line, Python and MCP access to a separately installed local OOXML
Engine. Read document facts, locate objects, apply explicit edits, validate
outputs, compare files and request rendering through the runtime's contracts.
The client uses the public MCP Python SDK and contains no Office execution
implementation or private package dependencies.

## Install the client

```sh
python -m pip install git+https://github.com/ooxml-stack/ooxml-client.git
```

Python 3.10 or newer is required for the client. Use the interpreter version
required by your Engine distribution for the Engine itself. The client depends
on the public MCP Python SDK (`mcp`); on a networked machine pip resolves it
from PyPI automatically. For an air-gapped install, build a wheelhouse first
(`pip download -d wheelhouse ./ooxml_client-*.whl`) and install with
`pip install --no-index --find-links wheelhouse ./ooxml_client-*.whl`.

Install your separately supplied Engine distribution. A native installation
that places `ooxml-engine` beside the `ooxml` launcher is discovered
automatically. Otherwise, set an explicit native executable or legacy Python
runtime path:

```sh
export OOXML_RUNTIME_EXECUTABLE=/absolute/path/to/bin/ooxml-engine
# Legacy wheel-based runtime:
export OOXML_RUNTIME_PYTHON=/absolute/path/to/installed-runtime/bin/python
```

Explicit native configuration wins over explicit Python configuration.
Auto-discovery runs only when neither is configured and checks the resolved
launcher directory, the raw launcher directory, then
`~/.local/ooxml/bin/ooxml-engine`.

The client does not download an Engine or grant a commercial runtime license.
Without an authorized runtime installation, it cannot edit documents. The
Engine distribution and its dependencies retain their own licenses.

## Connect an agent (Claude Code / Codex)

With an authorized runtime installed and `OOXML_RUNTIME_PYTHON` set, write the
agent configuration and install the complete bundled skill (one-time writes):

```sh
ooxml register claude
# or: ooxml register codex
ooxml install-skill
# or: ooxml install-skill --target <project>/.claude/skills/ooxml/SKILL.md
```

`register` carries the configured runtime into the registration and refuses an
existing `ooxml` server unless `--force` is given. The default skill target is
`~/.claude/skills/ooxml/SKILL.md`. `--target` names a `SKILL.md` file path, not a
directory; the complete skill directory is installed beside that file:

```text
<target-parent>/
  SKILL.md
  skill-manifest.json
  references/
    cli.md
    mcp.md
    boundaries.md
  examples/
    word-review.md
    excel-decision.md
    pptx-boundary-refusal.md
```

The bundled `skill-manifest.json` declares `name` `ooxml`, version `0.1.0`,
`requires_client` `>=0.1.50,<0.2.0`, and `requires_mcp_contract` `1`. The
references describe MCP and CLI behavior and the supported boundary; the
examples cover the proven Word review, Excel decision-cell, and PowerPoint
boundary-refusal workflows.

`install-skill` preflights the complete managed tree before writing. Any
existing managed path, including an auxiliary file when `SKILL.md` is missing,
is refused without `--force`. `--force` atomically replaces the directory entry
for each existing regular file in the eight managed leaf paths, so a hard-linked
external file is not modified, and unrelated siblings remain untouched.
Symlinked target roots or managed parents, symlinked managed files, directories
at managed leaves, and files at managed parents are invalid even with `--force`.
A successful install leaves the complete managed tree. If a write fails, the
installer best-effort restores managed files already replaced and removes the
managed files and directories it newly created; if cleanup or restoration
cannot complete, it reports `skill_write_failed` with rollback failure details
while retaining the original write cause. Pre-existing partial-tree content not
touched by the attempt is left as it was. The skill takes effect in your next
agent session; the registration carries `--runtime-python` so the spawned MCP
server finds the runtime without extra environment.

The skill is MCP-first: discover the local `ooxml` tools, use the CLI for
installation, diagnostics, or explicit fallback, and process documents locally
without cloud upload. Apply is constrained to one explicit operation and a new
output file; validate the saved result before delivery. If the Engine cannot
perform an operation, report the real refusal instead of inventing capability.

`--runtime-python` is a global option and must come **before** the subcommand
(`ooxml --runtime-python /path register claude`); placing it after the
subcommand is an argparse error. `register` also reads `OOXML_RUNTIME_PYTHON`
from the environment when the option is absent.

Then ask the agent: analyze /absolute/path/document.pptx

## Discover, read and edit

Parameters and results use the Engine's existing JSON contracts. Discover the
selected runtime before choosing an operation or target:

```sh
ooxml man --params '{"topic":"protocol-manifest"}'
ooxml man --params '{"topic":"operations","format":"docx"}'
ooxml locate --params '{"path":"agreement.docx"}'
ooxml view --params '{"path":"agreement.docx","target":"paragraphs[0]"}'
ooxml apply --params-file edit.json
```

For a runtime supporting `text.set_container`, `edit.json` can contain:

```json
{
  "path": "agreement.docx",
  "operation_id": "text.set_container",
  "target": "paragraphs[0]",
  "params": {"text": "The reviewed agreement."},
  "output_path": "agreement.reviewed.docx"
}
```

Choose `output_path` to preserve the original. Omitting it follows the runtime's
in-place editing behavior. Inspect the result and independently check the saved
file before accepting the edit.

Supported command names are `man`, `inspect`, `locate`, `view`, `apply`,
`validate`, `diff` and `render`. Use `--params` or `--params-file` with the exact
parameters advertised by your runtime. Format/operation support and external
renderer requirements belong to that runtime, not to this client.

## Python

```python
from ooxml_client import Client, OperationError

client = Client(timeout=120)  # reads OOXML_RUNTIME_PYTHON
facts = client.view(path="agreement.docx", target="paragraphs[0]")
try:
    receipt = client.apply(
        path="agreement.docx",
        operation_id="text.set_container",
        target="paragraphs[0]",
        params={"text": "The reviewed agreement."},
        output_path="agreement.reviewed.docx",
    )
except OperationError as error:
    print(error.error)  # unchanged runtime error, including structured details
```

You can pass `runtime_python="/absolute/path/to/runtime/bin/python"` explicitly.
An alternative runtime exposing the same Office tools over MCP stdio can use
`Client(command=["/path/to/runtime", "mcp"])`; arguments are never run through a
shell. Each core call initializes an MCP session and closes its process afterward.
Inside an async application, use `await client.acall("ooxml_view", {"path": "agreement.docx"})`.
Stateful sessions and workflow job lifetimes are not emulated by the Python client.

## Connect an agent through MCP

```json
{
  "mcpServers": {
    "ooxml": {
      "command": "/absolute/path/to/client/bin/ooxml",
      "args": ["--runtime-python", "/absolute/path/to/runtime/bin/python", "mcp"]
    }
  }
}
```

This executes the installed Engine's real MCP server over stdio. The Engine owns
its tool definitions, sessions and jobs. `mcp --profile workflow` selects its
workflow tools. No second set of Office tools is implemented here.

## Errors and privacy

The client makes no network requests and sends no telemetry. Office execution runs in the
configured local process with that process's user permissions. Your agent may
send document text to its model provider; the Engine and configured external
providers can have their own network behavior. This client is not an OS sandbox.

No operation is automatically retried. A timeout, failed process or oversized
response can leave the operation outcome unknown; check the output before
retrying an edit. JSON parameters have a 10 MiB limit and decoded MCP results have
a 16 MiB limit. The response check runs after SDK decoding; it is not a bound on
transport memory usage. The operation timeout defaults to 120 seconds and can be
changed with `--timeout` before the command. SDK process cleanup may add shutdown
time. Runtime stderr is not copied into
client JSON errors.

CLI exit 0 means the MCP tool call completed, not that every reported validation check or
business requirement passed. Read the result's findings and status. `ooxml validate --strict`
exits 1 when the validation result reports `passed=false` or `status=failed`, so scripts can
gate on the exit code; failed or skipped validation exits nonzero by default. `--allow-invalid`
restores exit 0 for a completed failed result, and `--fail-on-findings` also fails warning-only
results. Runtime and
transport errors exit 1; invalid client input exits 2. Successful results go to
stdout, client errors to stderr, and MCP inherits the runtime's exit behavior.

## Version reporting

`ooxml --version` prints the installed client package version. JSON responses
report `runtime_version` from the separately installed Engine; the two packages
release independently, so their version numbers intentionally differ. `ooxml status`
reports the serving runtime identity when a runtime is activated.

## License and verification

The client code is MIT licensed. That license does not cover or relicense the
Engine, its format libraries, third-party dependencies or your documents.
See [runtime boundary](docs/RUNTIME-BOUNDARY.md) for installation and compatibility
requirements and [verified scope](docs/COMPATIBILITY.md) for the real document
cases and their limits. The independently licensed local runtime is the selected delivery
model; a hosted service is not required by the client.

For development, install `.[dev]`, then run `make check` in the authorized test
environment. Build with `OOXML_BUILD_OUTPUT=/path/outside/checkout make build`.
Transport unit tests do not establish Office behavior. Real-runtime evidence
must identify the installed Engine, client source and the cases actually run.