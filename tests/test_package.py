"""Package and documentation contracts for the bundled OOXML skill."""

import hashlib
import json
import os
import re
import subprocess
import unittest
from importlib.resources import files
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = files("ooxml_client.skills") / "ooxml"
CANONICAL_FILES = {
    "SKILL.md",
    "skill-manifest.json",
    "references/cli.md",
    "references/mcp.md",
    "references/boundaries.md",
    "examples/word-review.md",
    "examples/excel-decision.md",
    "examples/pptx-boundary-refusal.md",
}
REFERENCES = {
    "references/cli.md",
    "references/mcp.md",
    "references/boundaries.md",
}
EXAMPLES = {
    "examples/word-review.md",
    "examples/excel-decision.md",
    "examples/pptx-boundary-refusal.md",
}
CANONICAL_SHA256 = {
    "SKILL.md": "ba04180bdc2cba2e60b9b3e3ff3c2ced20ab3aeecd7701d0a26a2e1fae223f9a",
    "skill-manifest.json": "e518fdc54d6c9d1b1e0b64983235384959ffff0dfaf20ce5049fe4bec4a248c8",
    "references/cli.md": "e7488be79cc9573eeab464b6f3b7307749c449015df1f3b53dabab259862e7b8",
    "references/mcp.md": "dd384c7a64fcd3689e465d119ce2a1c08c7054aeac6fd81a15fb1b4eed03f095",
    "references/boundaries.md": "5992a47b8f1c0a5c7990befd0a0596733be8e1df976b0ee2f7ecb285b7ee8c31",
    "examples/word-review.md": "d152620953a14a1e0a02fe9172b775c7ab4f673edf3af8cd70c40c32d9d5482c",
    "examples/excel-decision.md": "ca69c64aa2200d959567c670b0118061022a14bc09e8582145d0fca783b8a2ef",
    "examples/pptx-boundary-refusal.md": "d6f96d7db1a7ddff2fc9c342bc8bb192e11d37f3588574908ff8be428d3b7c9e",
}


def _resource_files(root=PACKAGE_ROOT, prefix=""):
    found = set()
    for item in root.iterdir():
        relative = f"{prefix}{item.name}"
        if item.is_file():
            found.add(relative)
        elif item.is_dir():
            found.update(_resource_files(item, f"{relative}/"))
    return found


def _source_root():
    configured = os.environ.get("OOXML_SKILL_SOURCE")
    if configured:
        source = Path(configured).expanduser()
        if not source.is_dir():
            raise AssertionError(f"OOXML_SKILL_SOURCE is not a directory: {source}")
        return source
    workspace_siblings = (ROOT.parent / "ooxml-agent-skill",)
    if len(ROOT.parents) > 2:
        workspace_siblings += (ROOT.parents[2] / "ooxml-agent-skill",)
    for sibling in workspace_siblings:
        if sibling.is_dir():
            return sibling
    return None


class PackageContractTests(unittest.TestCase):
    def test_exactly_one_tracked_skill_md(self):
        result = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        )
        tracked = result.stdout.decode("utf-8").split("\0")
        skill_files = {path for path in tracked if Path(path).name == "SKILL.md"}
        self.assertEqual(skill_files, {"src/ooxml_client/skills/ooxml/SKILL.md"})

    def test_canonical_resources_are_complete(self):
        actual = _resource_files()
        self.assertEqual(actual, CANONICAL_FILES)
        markdown = {path for path in actual if path.endswith(".md")}
        self.assertEqual(markdown, {"SKILL.md"} | REFERENCES | EXAMPLES)

    def test_manifest_schema(self):
        manifest = json.loads((PACKAGE_ROOT / "skill-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "ooxml")
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(manifest["version"], "0.1.0")
        self.assertEqual(manifest["requires_client"], ">=0.1.50,<0.2.0")
        self.assertEqual(manifest["requires_mcp_contract"], "1")

    def test_skill_frontmatter_and_priority(self):
        text = (PACKAGE_ROOT / "SKILL.md").read_text(encoding="utf-8")
        match = re.match(r"\A---\n(.*?)\n---\n", text, flags=re.DOTALL)
        self.assertIsNotNone(match)
        frontmatter = match.group(1)
        self.assertRegex(frontmatter, r"(?m)^name:\s*ooxml\s*$")
        self.assertIn("Default to the local MCP server", text)
        self.assertIn("Use the `ooxml` CLI", text)
        self.assertIn("never uploaded to a cloud service", text)

    def test_examples_cover_the_proven_set(self):
        actual = {path for path in _resource_files() if path.startswith("examples/")}
        self.assertEqual(actual, EXAMPLES)
        refusal = (PACKAGE_ROOT / "examples/pptx-boundary-refusal.md").read_text(encoding="utf-8")
        self.assertIn("proven", refusal)

    def test_references_present(self):
        actual = {path for path in _resource_files() if path.startswith("references/")}
        self.assertEqual(actual, REFERENCES)

    def test_no_secrets_or_internal_paths(self):
        banned = ("fly.dev", "vercel.app", "/Users/", ".delivery-evidence", ".worktrees", "token", "PEM")
        for relative in sorted(path for path in CANONICAL_FILES if path.endswith(".md")):
            text = (PACKAGE_ROOT / relative).read_text(encoding="utf-8")
            lowered = text.lower()
            for term in banned:
                with self.subTest(file=relative, term=term):
                    self.assertNotIn(term.lower(), lowered)

    def test_canonical_skill_files_match_checked_in_hashes(self):
        for relative, expected in sorted(CANONICAL_SHA256.items()):
            with self.subTest(relative=relative):
                digest = hashlib.sha256((PACKAGE_ROOT / relative).read_bytes()).hexdigest()
                self.assertEqual(digest, expected)

    def test_source_skill_files_match_when_canonical_checkout_available(self):
        source = _source_root()
        if source is None:
            self.skipTest("canonical source checkout unavailable; checked-in hashes enforce packaged bytes")
        for relative in sorted(CANONICAL_FILES):
            with self.subTest(relative=relative):
                self.assertEqual((source / relative).read_bytes(), (PACKAGE_ROOT / relative).read_bytes())

    def test_readme_documents_full_skill_install(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        required = (
            "ooxml install-skill",
            "--target",
            "SKILL.md",
            "skill-manifest.json",
            "references/",
            "examples/",
            "MCP",
            "CLI",
            "--force",
        )
        for term in required:
            with self.subTest(term=term):
                self.assertIn(term, readme)


if __name__ == "__main__":
    unittest.main()
