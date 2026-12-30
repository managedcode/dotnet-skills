from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO_ROOT / "scripts" / "catalog_index.py"
SPEC = importlib.util.spec_from_file_location("catalog_index", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Failed to load catalog_index from {MODULE_PATH}")
CATALOG_INDEX = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CATALOG_INDEX)


class CatalogIndexTests(unittest.TestCase):
    def test_curated_bundles_have_no_missing_skills_after_refresh(self) -> None:
        names = {skill["name"] for skill in CATALOG_INDEX.collect_skills(include_token_counts=False)}
        for bundle in CATALOG_INDEX.CURATED_BUNDLES:
            with self.subTest(bundle=bundle["name"]):
                self.assertEqual(set(), set(bundle["skills"]) - names)

    def test_official_skills_use_their_workflow_collections(self) -> None:
        skills = {skill["name"]: skill for skill in CATALOG_INDEX.collect_skills()}
        expected = {
            "avalonia": ("Desktop & UI", "Frameworks"),
            "roslynk": (".NET Quality", "Code Quality"),
            "sql-safety-and-tuning": ("Data", "Foundations"),
            "use-igniteui-blazor": ("Web", "Frameworks"),
            "winforms-expert": ("Desktop & UI", "Frameworks"),
            "csharp-refactoring": (".NET Quality", "Code Quality"),
            "msbuild": ("MSBuild", "Build Pipelines"),
            "nuget-package-manager": ("NuGet & Publishing", "Package Management"),
            "android-tombstone-symbolication": ("Mobile & Device", "Crash Analysis"),
            "apple-crash-symbolication": ("Mobile & Device", "Crash Analysis"),
            "dump-collect": ("Diagnostics & Metrics", "Crash Analysis"),
            "migrate-xunit-to-xunit-v3": ("Upgrades & Migration", "Testing migrations"),
            "dotnet-test-runner": ("Testing", "Foundations"),
            "test-authoring": ("Testing", "Foundations"),
            "test-review": ("Testing", "Quality"),
            "ffmpeg-skill": ("Desktop & UI", "Media"),
            "game-mechanics": ("Desktop & UI", "Foundations"),
            "cinetic": ("Desktop & UI", "Media"),
            "cinetic-studio": ("Desktop & UI", "Media"),
            "test-evidence": ("Testing Research", "Experimental"),
            "create-skill": ("Governance & Delivery", "Tooling"),
            "create-custom-agent": ("AI & Agents", "Tooling"),
            "authoring-github-workflows": ("Governance & Delivery", "Delivery Workflow"),
            "agentic-workflows": ("Governance & Delivery", "Delivery Workflow"),
        }
        for name, grouping in expected.items():
            with self.subTest(skill=name):
                self.assertEqual(grouping, (skills[name]["stack"], skills[name]["lane"]))
        blazor = [skill for skill in skills.values() if skill["package"] == "Official-DotNet-Blazor"]
        self.assertTrue(blazor)
        for skill in blazor:
            with self.subTest(blazor=skill["name"]):
                self.assertEqual("Web", skill["category"])
                self.assertEqual(("Web", "Frameworks"), (skill["stack"], skill["lane"]))

    def test_data_agent_links_both_query_review_skills(self) -> None:
        agent = next(agent for agent in CATALOG_INDEX.collect_agents() if agent["name"] == "dotnet-data")
        installed = {skill["name"] for skill in CATALOG_INDEX.collect_skills()}
        for name in ("sql-safety-and-tuning", "optimizing-ef-core-queries"):
            with self.subTest(skill=name):
                self.assertIn(name, installed)
                self.assertIn(name, agent["skills"])

    def test_parse_frontmatter_keeps_nested_metadata_opaque(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root_value:
            skill_path = Path(temp_root_value) / "SKILL.md"
            source = """---
name: run-tests
metadata:
  portability: portable
  binding-revision: "1"
# A comment does not end the metadata mapping.
  name: must-not-override-name
  category: must-not-become-catalog-metadata
  nested:
    flags:
      - optional-overlay
description: >-
  Run repository-compatible tests.
license: MIT
---
# Run tests
"""
            skill_path.write_text(source, encoding="utf-8")

            metadata, body = CATALOG_INDEX.parse_frontmatter(skill_path)

            self.assertEqual(source, skill_path.read_text(encoding="utf-8"))
        self.assertEqual({"name": "run-tests", "description": "Run repository-compatible tests.", "license": "MIT"}, metadata)
        self.assertEqual("# Run tests\n", body)

    def test_parse_frontmatter_allows_comments_after_folded_block(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root_value:
            skill_path = Path(temp_root_value) / "SKILL.md"
            skill_path.write_text(
                "\n".join(
                    [
                        "---",
                        "name: find-untested-sources",
                        "description: >",
                        "  Parse source files and tests.",
                        "  Emit JSON output.",
                        "# Kept out of default model menus but still invocable by name.",
                        "disable-model-invocation: true",
                        "---",
                        "",
                        "# Find Untested Sources",
                        "",
                    ]
                ),
                encoding="utf-8",
            )

            metadata, body = CATALOG_INDEX.parse_frontmatter(skill_path)

        self.assertEqual(metadata["name"], "find-untested-sources")
        self.assertEqual(metadata["description"], "Parse source files and tests. Emit JSON output.")
        self.assertEqual(metadata["disable-model-invocation"], "true")
        self.assertIn("# Find Untested Sources", body)

    def test_validate_skill_entrypoint_links_accepts_existing_relative_links(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root_value:
            skill_dir = Path(temp_root_value)
            references_dir = skill_dir / "references"
            references_dir.mkdir()
            (references_dir / "commands.md").write_text("# Commands\n", encoding="utf-8")
            skill_path = skill_dir / "SKILL.md"

            CATALOG_INDEX.validate_skill_entrypoint_links(
                skill_path,
                "Read [commands](references/commands.md), [the docs](https://example.com), and [this section](#section).",
            )

    def test_validate_skill_entrypoint_links_rejects_missing_relative_links(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root_value:
            skill_path = Path(temp_root_value) / "SKILL.md"

            with self.assertRaisesRegex(ValueError, r"missing relative path `references/missing\.md`"):
                CATALOG_INDEX.validate_skill_entrypoint_links(
                    skill_path,
                    "Read [missing commands](references/missing.md).",
                )


if __name__ == "__main__":
    unittest.main()
