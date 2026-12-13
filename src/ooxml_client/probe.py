"""Self-contained MCP profile probe used by native release acceptance."""

from __future__ import annotations

import asyncio
import os
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .runtime import runtime_command, workspace_command

WORKSPACE_TOOLS = (
    "ooxml_workspace_index",
    "ooxml_workspace_search",
    "ooxml_workspace_audit",
    "ooxml_workspace_sync",
    "ooxml_workspace_batch",
    "ooxml_workspace_assemble_deck",
)


def _server_env(profile):
    """Return an engine environment isolated from the client's Python import path."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("PYTHON") and key != "OOXML_MCP_PROFILE"
    }
    env["PYTHONUTF8"] = "1"
    if profile != "workspace":
        env["OOXML_MCP_PROFILE"] = profile
    return env


async def _session_probe(command, profile, sample):
    server = StdioServerParameters(command=command[0], args=command[1:], env=_server_env(profile))
    with open(os.devnull, "w", encoding="utf-8") as errors:
        async with stdio_client(server, errlog=errors) as streams:
            return await _handshake(streams, profile, sample)


async def _handshake(streams, profile, sample):
    read, write = streams
    async with ClientSession(read, write) as session:
        initialized = await session.initialize()
        listed = await session.list_tools()
        call = await _probe_call(session, profile, sample)
    server = initialized.serverInfo.model_dump(mode="json")
    return _probe_result(profile, server, listed, call)


async def _workspace_call(session):
    with tempfile.TemporaryDirectory(prefix="ooxml-workspace-probe-") as folder:
        return await session.call_tool("ooxml_workspace_index", {"root": folder})


async def _probe_call(session, profile, sample):
    if profile == "core":
        return await session.call_tool("ooxml_man", {"topic": "protocol-manifest"})
    if profile == "workspace":
        return await _workspace_call(session)
    return await session.call_tool(
        "ooxml_text_replace_plan",
        {"path": sample, "find": "DRAFT", "replace": "DRAFT"},
    )


def _manifest_evidence(payload):
    """Return compact protocol-manifest evidence and structural failures."""
    if not isinstance(payload, dict):
        return None, ["manifest_missing"]
    manifest = payload.get("manifest")
    expected = {
        "kind": "runtime_manual",
        "topic": "protocol-manifest",
        "status": "active",
    }
    failures = [name + "_invalid" for name, value in expected.items() if payload.get(name) != value]
    if not isinstance(manifest, dict):
        failures.append("manifest_payload_invalid")
        manifest = {}
    if manifest.get("kind") != "runtime_protocol_manifest":
        failures.append("manifest_kind_invalid")
    if not isinstance(manifest.get("version"), str) or not manifest["version"]:
        failures.append("protocol_version_missing")
    evidence = {
        "kind": payload.get("kind"),
        "topic": payload.get("topic"),
        "status": payload.get("status"),
        "version": manifest.get("version"),
        "manifest_kind": manifest.get("kind"),
    }
    return evidence, failures


def _identity_failures(payload):
    """Return missing or malformed runtime/build identity failures."""
    build = payload.get("build") if isinstance(payload, dict) else None
    failures = []
    if not isinstance(payload.get("runtime_version"), str) or not payload["runtime_version"]:
        failures.append("runtime_version_missing")
    if not isinstance(build, dict):
        failures.append("build_missing")
        return failures
    if not isinstance(build.get("id"), str) or not build["id"].startswith("sha256:"):
        failures.append("build_id_missing")
    for field in ("status", "scope"):
        if not isinstance(build.get(field), str) or not build[field]:
            failures.append("build_" + field + "_missing")
    return failures


def _workspace_failures(listed, payload):
    names = [tool.name for tool in listed.tools]
    failures = []
    if tuple(names) != WORKSPACE_TOOLS:
        failures.append("workspace_tool_names_mismatch")
    failures.extend(_identity_failures(payload))
    return failures


def _probe_failures(profile, server, listed, call, payload):
    """Return every failed handshake check with stable machine-readable names."""
    failures = []
    if not isinstance(server.get("version"), str) or not server["version"]:
        failures.append("server_version_missing")
    expected_count = {"core": 8, "workflow": 10, "workspace": 6}[profile]
    if len(listed.tools) != expected_count:
        failures.append("tool_count_mismatch")
    if call.isError:
        failures.append("tool_call_error")
    if profile == "core":
        _, manifest_failures = _manifest_evidence(payload)
        failures.extend(manifest_failures)
        failures.extend(_identity_failures(payload))
    elif profile == "workspace":
        failures.extend(_workspace_failures(listed, payload))
    elif not call.structuredContent:
        failures.append("structured_content_missing")
    return failures


def _probe_result(profile, server, listed, call):
    payload = call.structuredContent if isinstance(call.structuredContent, dict) else {}
    evidence, _ = _manifest_evidence(payload)
    failures = _probe_failures(profile, server, listed, call, payload)
    build = payload.get("build")
    return {
        "profile": profile,
        "status": "failed" if failures else "passed",
        "server": server,
        "server_version": server.get("version"),
        "tool_count": len(listed.tools),
        "tools": [tool.name for tool in listed.tools],
        "call_is_error": bool(call.isError),
        "call_structured": bool(call.structuredContent),
        "runtime_version": payload.get("runtime_version"),
        "build": build,
        "build_id": build.get("id") if isinstance(build, dict) else None,
        "protocol_manifest": evidence,
        "failures": failures,
    }


async def probe(
    profile: str,
    *,
    sample: str | None = None,
    runtime_python: str | None = None,
    runtime_executable: str | None = None,
) -> dict:
    if profile == "pdf":
        return pdf_readability_contract()
    if profile not in {"core", "workflow", "workspace"}:
        raise ValueError("profile must be core, workflow, workspace, or pdf")
    if profile == "workflow" and not sample:
        raise ValueError("workflow probe requires --sample")
    command = (
        workspace_command(runtime_python, runtime_executable)
        if profile == "workspace"
        else runtime_command(runtime_python, runtime_executable)
    )
    return await _session_probe(command, profile, sample)


def pdf_readability_contract() -> dict:
    try:
        import fitz  # noqa: F401
    except (ImportError, ModuleNotFoundError):
        return {
            "profile": "pdf",
            "available": False,
            "error": {
                "code": "pdf_readability_unavailable",
                "message": "PDF readability verification is unavailable in this runtime.",
                "recovery": "Use structural Office validation; do not retry an optional dependency import.",
            },
        }
    return {"profile": "pdf", "available": True, "error": None}


def run_probe(profile: str, **kwargs) -> dict:
    return asyncio.run(probe(profile, **kwargs))
