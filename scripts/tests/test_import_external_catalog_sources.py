from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


REPO_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO_ROOT / "scripts" / "import_external_catalog_sources.py"
sys.path.insert(0, str(MODULE_PATH.parent))
SPEC = importlib.util.spec_from_file_location("import_external_catalog_sources", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Failed to load import_external_catalog_sources module from {MODULE_PATH}")
IMPORTER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(IMPORTER)


CREDITS = {
    "author": "Upstream Author",
    "authorType": "Person",
    "authorUrl": "https://github.com/upstream-author",
    "license": "MIT",
    "licenseUrl": "https://github.com/upstream-author/project/blob/main/LICENSE",
}


class ImportExternalCatalogSourcesTests(unittest.TestCase):
    def test_npm_ecosystem_survives_import_defaults_and_overrides(self) -> None:
        policy = {
            "category": "Web",
            "compatibility": "Requires Node.js.",
            "skillDefaults": {"packages": ["three"], "package_ecosystem": "npm"},
            "skillOverrides": {"example": {"packages": ["Example.Library"], "package_ecosystem": "nuget"}},
        }
        default = IMPORTER.resolve_skill_manifest(policy, "webgpu", "1.0.0")
        override = IMPORTER.resolve_skill_manifest(policy, "example", "1.0.0")
        self.assertEqual("npm", default["package_ecosystem"])
        self.assertEqual("nuget", override["package_ecosystem"])

    def source_config(self) -> dict:
        return {
            "id": "dotnet-skills",
            "repository": "https://github.com/dotnet/skills",
            "sourceRoot": "upstreams/dotnet-skills",
            "docsBase": "https://github.com/dotnet/skills/tree/main/plugins",
            "docsRoot": "https://github.com/dotnet/skills/tree/main",
            "standaloneVersionFile": "plugins/dotnet/plugin.json",
            "titlePrefix": "Official .NET skills",
            "managedPackagePrefix": "Official-DotNet",
            "credits": dict(CREDITS),
            "replaceSkillConflicts": True,
            "pluginDefaults": {
                "type": "Platform", "category": "Core", "compatibility": "Requires .NET.",
            },
            "pluginOverrides": {
                "dotnet-blazor": {"type": "Frameworks", "category": "Web"},
            },
        }

    def write_json(self, path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def write_skill(self, plugin_dir: Path, skill_name: str, title: str) -> None:
        skill_dir = plugin_dir / "skills" / skill_name
        skill_dir.mkdir(parents=True, exist_ok=True)
        skill_dir.joinpath("SKILL.md").write_text(
            "\n".join(
                [
                    "---",
                    f"name: {skill_name}",
                    f'description: "{title}."',
                    "---",
                    "",
                    f"# {title}",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    def test_reference_only_refresh_pins_the_original_without_packaging_it(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = "game-mechanics-skill"
            config_path = root / "imports" / f"{source}.json"
            template = REPO_ROOT / "external-sources" / "imports" / source
            shutil.copytree(template, config_path.with_suffix(""))
            config = IMPORTER.load_json(template.with_suffix(".json"))
            upstream = root / config["sourceRoot"]
            original = upstream / "skills/game-mechanics/SKILL.md"
            target = root / "catalog/Platform/Game-Mechanics/skills/game-mechanics"
            lock = root / "vendir.lock.yml"
            with (
                patch.object(IMPORTER, "ROOT", root),
                patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", root),
                patch.object(IMPORTER, "CATALOG_ROOT", root / "catalog"),
            ):
                # The config check runs on a clean checkout before vendir fetches the guide.
                IMPORTER.validate_config(config_path, config)
                self.write_skill(upstream, "game-mechanics", "Upstream only")
                (original.parent / "notes.md").write_text("Private to the upstream tree")
                versions = []
                for revision in ["a" * 40, "b" * 40]:
                    lock.write_text(f"  - git:\n      sha: {revision}\n    path: {source}\n")
                    original.write_text(original.read_text() + "More advice\n")
                    IMPORTER.import_source(config_path, config)
                    guide = (target / "SKILL.md").read_text()
                    self.assertIn(f"/{revision}/skills/game-mechanics/SKILL.md", guide)
                    self.assertIn(hashlib.sha256(original.read_bytes()).hexdigest(), guide)
                    self.assertNotIn("Upstream only", guide)
                    self.assertEqual({"manifest.json", "SKILL.md"}, {p.name for p in target.iterdir()})
                    versions.append(IMPORTER.load_json(target / "manifest.json")["version"])
                self.assertNotEqual(*versions)
                original.unlink()
                with self.assertRaisesRegex(ValueError, "Missing vendir pin or source"):
                    IMPORTER.import_source(config_path, config)
                self.assertEqual(guide, (target / "SKILL.md").read_text())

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

            metadata, body = IMPORTER.parse_markdown_frontmatter(skill_path)

        self.assertEqual(metadata["name"], "find-untested-sources")
        self.assertEqual(metadata["description"], "Parse source files and tests. Emit JSON output.")
        self.assertEqual(metadata["disable-model-invocation"], "true")
        self.assertIn("# Find Untested Sources", body)

    def test_parse_frontmatter_keeps_nested_metadata_opaque(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "SKILL.md"
            source = """---
name: real-skill
metadata:
  name: must-not-override-name
  category: must-not-become-catalog-metadata
  nested:
    flags:
      - portable
description: A portable skill.
---
# Real skill
"""
            path.write_text(source)
            metadata, _ = IMPORTER.parse_markdown_frontmatter(path)
            self.assertEqual({"name": "real-skill", "description": "A portable skill."}, metadata)
            self.assertEqual(source, path.read_text())

    def test_combined_source_automatically_discovers_refreshes_and_removes_entries(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            external = root / "external-sources"
            source = external / "upstreams" / "dotnet-skills"
            config_path = external / "imports" / "dotnet-skills.json"
            config = self.source_config()
            for plugin in ("dotnet", "dotnet-blazor"):
                directory = source / "plugins" / plugin
                self.write_json(directory / "plugin.json", {
                    "name": plugin, "version": "1.2.3", "skills": ["./skills/"],
                })
                self.write_skill(directory, f"{plugin}-first", "First skill")
            for host, skill in ((".agents", "create-skill"), (".github", "agentic-workflows")):
                self.write_skill(source / host, skill, "Standalone skill")
            self.write_skill(source / "eng" / "fixtures", "sample-skill", "Fixture only")
            reference = source / "plugins" / "dotnet-blazor" / "skills" / "dotnet-blazor-first" / "references" / "usage.md"
            reference.parent.mkdir()
            reference.write_bytes(b"# Original upstream reference\r\n")

            with (
                patch.object(IMPORTER, "ROOT", root),
                patch.object(IMPORTER, "CATALOG_ROOT", root / "catalog"),
                patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", external),
            ):
                first = IMPORTER.import_source(config_path, config)
                self.assertEqual(4, first["skills"])
                blazor = root / "catalog" / "Frameworks" / "Official-DotNet-Blazor"
                standalone = root / "catalog" / "Platform" / "Official-DotNet-Create-Skill"
                self.assertEqual(reference.read_bytes(), (blazor / "skills" / "dotnet-blazor-first" / "references" / "usage.md").read_bytes())
                self.assertEqual("1.2.3", IMPORTER.load_json(standalone / "skills" / "create-skill" / "manifest.json")["version"])
                self.assertEqual(config["docsRoot"] + "/.agents/skills/create-skill", IMPORTER.load_json(standalone / "manifest.json")["links"]["docs"])
                self.assertEqual(config["docsRoot"] + "/plugins/dotnet-blazor", IMPORTER.load_json(blazor / "manifest.json")["links"]["docs"])

                # Neither a new plugin nor a new task needs a local registry entry.
                new_plugin = source / "plugins" / "dotnet-future"
                self.write_json(new_plugin / "plugin.json", {
                    "name": "dotnet-future", "version": "2.0.0", "skills": "./skills/",
                })
                self.write_skill(new_plugin, "future-skill", "New plugin skill")
                self.write_skill(source / "plugins" / "dotnet-blazor", "new-blazor-task", "New Blazor task")
                second = IMPORTER.import_source(config_path, config)
                self.assertEqual(6, second["skills"])
                self.assertTrue((root / "catalog" / "Platform" / "Official-DotNet-Future" / "skills" / "future-skill" / "SKILL.md").is_file())
                self.assertEqual("Web", IMPORTER.load_json(blazor / "skills" / "new-blazor-task" / "manifest.json")["category"])

                # Updates must copy even when an upstream plugin version stays the same.
                self.write_skill(source / "plugins" / "dotnet-blazor", "dotnet-blazor-first", "Updated guidance")
                reference.write_bytes(b"# Updated upstream reference\n")
                shutil.rmtree(new_plugin)
                shutil.rmtree(source / ".agents" / "skills" / "create-skill")
                third = IMPORTER.import_source(config_path, config)
                self.assertEqual(4, third["skills"])
                self.assertFalse((root / "catalog" / "Platform" / "Official-DotNet-Future").exists())
                self.assertFalse(standalone.exists())
                self.assertEqual(reference.read_bytes(), (blazor / "skills" / "dotnet-blazor-first" / "references" / "usage.md").read_bytes())
                upstream_skill = reference.parents[1] / "SKILL.md"
                self.assertEqual(upstream_skill.read_bytes(), (blazor / "skills" / "dotnet-blazor-first" / "SKILL.md").read_bytes())
                self.assertFalse(list((root / "catalog").rglob("sample-skill")))

    def test_unversioned_root_skills_import_verbatim_and_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            external = root / "external-sources"
            source = external / "upstreams" / "roslynk"
            config_path = external / "imports" / "roslynk.json"
            config = self.source_config()
            config.update({
                "id": "roslynk", "sourceRoot": "upstreams/roslynk",
                "repository": "https://github.com/mrpmorris/Roslynk",
                "docsRoot": "https://github.com/mrpmorris/Roslynk/tree/master",
                "managedPackagePrefix": "Roslynk", "standaloneVersion": "1.0.0",
                "licenseFile": "LICENCE", "pluginOverrides": {},
            })
            del config["standaloneVersionFile"]
            self.write_skill(source, "roslynk", "Roslyn MCP tools")
            skill_path = source / "skills" / "roslynk" / "SKILL.md"
            reference = skill_path.parent / "references" / "tools.md"
            reference.parent.mkdir()
            reference.write_bytes(b"# Upstream tool contracts\r\n")
            license_path = source / "LICENCE"
            license_path.write_bytes(b"MIT license\nCopyright upstream author\n")
            self.write_skill(source / "fixtures", "not-a-skill", "Fixture only")
            with (
                patch.object(IMPORTER, "ROOT", root),
                patch.object(IMPORTER, "CATALOG_ROOT", root / "catalog"),
                patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", external),
            ):
                IMPORTER.validate_config(config_path, config)
                first = IMPORTER.import_source(config_path, config)
                self.assertEqual(1, first["skills"])
                installed = root / "catalog" / "Platform" / "Roslynk" / "skills" / "roslynk"
                self.assertEqual(skill_path.read_bytes(), (installed / "SKILL.md").read_bytes())
                self.assertEqual(reference.read_bytes(), (installed / "references" / "tools.md").read_bytes())
                self.assertEqual(license_path.read_bytes(), (installed / "LICENCE").read_bytes())
                version = IMPORTER.load_json(installed / "manifest.json")["version"]
                self.assertRegex(version, r"^1\.0\.0\+source\.[0-9a-f]{16}$")
                IMPORTER.import_source(config_path, config)
                self.assertEqual(version, IMPORTER.load_json(installed / "manifest.json")["version"])
                self.assertFalse(list((root / "catalog").rglob("not-a-skill")))
                reference.write_bytes(b"# Changed upstream guidance\n")
                IMPORTER.import_source(config_path, config)
                self.assertEqual(reference.read_bytes(), (installed / "references" / "tools.md").read_bytes())
                self.assertNotEqual(version, IMPORTER.load_json(installed / "manifest.json")["version"])

    def test_repository_root_skill_import_is_verbatim_bounded_and_refreshable(self) -> None:
        artifact_root = REPO_ROOT / "artifacts" / "importer-tests"
        artifact_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=artifact_root) as temporary:
            root = Path(temporary)
            external = root / "external-sources"
            source = external / "upstreams" / "root-skill"
            source.mkdir(parents=True)
            skill_path = source / "SKILL.md"
            skill_path.write_bytes(
                b"---\r\nname: root-skill\r\ndescription: Tune measured workloads.\r\n---\r\n"
                b"# Performance\r\nRead references/runtime.md when tuning the runtime.\r\n"
            )
            support_files = {
                "references/runtime.md": b"# Runtime guidance\r\nMeasure before tuning.\r\n",
                "scripts/measure.sh": b"#!/bin/sh\nprintf 'measurement\\n'\n",
                "assets/settings.json": b'{"enabled": true}\n',
            }
            for relative, content in support_files.items():
                path = source / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            readme = source / "README.md"
            readme.write_text("Repository introduction\n", encoding="utf-8")
            (source / ".git").mkdir()
            (source / ".git" / "config").write_text("Local checkout config\n", encoding="utf-8")
            self.write_skill(source / "fixtures", "test-only", "Evaluation fixture")
            config = self.source_config()
            config.update({
                "id": "root-skill", "sourceRoot": "upstreams/root-skill",
                "repository": "https://github.com/example/root-skill",
                "docsRoot": "https://github.com/example/root-skill",
                "managedPackagePrefix": "Root", "standaloneVersion": "1.0.0",
                "pluginOverrides": {},
            })
            del config["standaloneVersionFile"]
            config_path = external / "imports" / "root-skill.json"
            with (
                patch.object(IMPORTER, "ROOT", root),
                patch.object(IMPORTER, "CATALOG_ROOT", root / "catalog"),
                patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", external),
            ):
                IMPORTER.validate_config(config_path, config)
                summary = IMPORTER.import_source(config_path, config)
                self.assertEqual(1, summary["skills"])
                package = root / "catalog" / "Platform" / "Root-Skill"
                installed = package / "skills" / "root-skill"
                self.assertEqual(skill_path.read_bytes(), (installed / "SKILL.md").read_bytes())
                for relative, content in support_files.items():
                    self.assertEqual(content, (installed / relative).read_bytes())
                self.assertEqual(
                    {"SKILL.md", "manifest.json", *support_files},
                    {path.relative_to(installed).as_posix() for path in installed.rglob("*") if path.is_file()},
                )
                self.assertEqual(config["docsRoot"], IMPORTER.load_json(package / "manifest.json")["links"]["docs"])
                version = IMPORTER.load_json(installed / "manifest.json")["version"]
                self.assertRegex(version, r"^1\.0\.0\+source\.[0-9a-f]{16}$")
                readme.write_text("Changed repository introduction\n", encoding="utf-8")
                IMPORTER.import_source(config_path, config)
                self.assertEqual(version, IMPORTER.load_json(installed / "manifest.json")["version"])
                (source / "references" / "runtime.md").write_bytes(b"# Updated runtime guidance\n")
                IMPORTER.import_source(config_path, config)
                self.assertNotEqual(version, IMPORTER.load_json(installed / "manifest.json")["version"])
                self.assertEqual(
                    b"# Updated runtime guidance\n", (installed / "references" / "runtime.md").read_bytes(),
                )

    def test_media_import_tracks_payload_changes_without_upstream_version_bumps(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            external = root / "external-sources"
            for name in ("ffmpeg-skill", "cinetic"):
                shutil.copytree(REPO_ROOT / "external-sources" / "upstreams" / name, external / "upstreams" / name)

            def refresh() -> dict[str, str]:
                for name in ("ffmpeg-skill", "cinetic"):
                    path = IMPORTER.CONFIG_ROOT / f"{name}.json"
                    IMPORTER.import_source(path, IMPORTER.load_json(path))
                return {
                    path.parent.name: IMPORTER.load_json(path)["version"]
                    for path in (root / "catalog").glob("Tools/*/skills/*/manifest.json")
                }

            with (
                patch.object(IMPORTER, "ROOT", root),
                patch.object(IMPORTER, "CATALOG_ROOT", root / "catalog"),
                patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", external),
            ):
                initial = refresh()
                self.assertTrue({"ffmpeg-skill", "cinetic", "cinetic-studio"} <= initial.keys())
                upstream = external / "upstreams"
                ffmpeg = upstream / "ffmpeg-skill"
                imported = root / "catalog/Tools/FFmpeg/skills/ffmpeg-skill"
                self.assertEqual((ffmpeg / "skills/ffmpeg-skill/SKILL.md").read_bytes(), (imported / "SKILL.md").read_bytes())
                self.assertEqual((ffmpeg / "LICENSE").read_bytes(), (imported / "LICENSE").read_bytes())
                manifest = IMPORTER.load_json(imported / "manifest.json")
                self.assertEqual("npm", manifest["package_ecosystem"])
                self.assertEqual(["ffmpeg-skill"], manifest["packages"])
                for skill, version_file in (
                    ("ffmpeg-skill", "ffmpeg-skill/.claude-plugin/plugin.json"),
                    ("cinetic", "cinetic/plugin.json"),
                    ("cinetic-studio", "cinetic/plugin.json"),
                ):
                    version = IMPORTER.load_json(upstream / version_file)["version"]
                    self.assertTrue(initial[skill].startswith(version + "+source."))
                (upstream / "ffmpeg-skill" / "README.md").write_text("Repository-only change")
                self.assertEqual(initial, refresh())
                for name, relative in (
                    ("ffmpeg-skill", "ffmpeg-skill/skills/ffmpeg-skill/SKILL.md"),
                    ("cinetic", "cinetic/skills/cinetic/kit/scripts/new-film.mjs"),
                    ("cinetic-studio", "cinetic/skills/cinetic-studio/scripts/stage.py"),
                ):
                    with self.subTest(skill=name):
                        source = upstream / relative
                        source.write_bytes(source.read_bytes() + b"\n")
                        updated = refresh()
                        self.assertEqual({name}, {key for key in initial if updated[key] != initial[key]})
                        initial = updated

    def test_npm_lock_keeps_upstream_scripts_and_detects_dependency_drift(self) -> None:
        policy = IMPORTER.load_json(IMPORTER.CONFIG_ROOT / "cinetic.json")["npmLock"]
        lock = IMPORTER.CONFIG_ROOT / "cinetic/package-lock.json"
        source = REPO_ROOT / "external-sources/upstreams/cinetic/skills/cinetic/kit/package.json"
        with tempfile.TemporaryDirectory() as temporary:
            skill = Path(temporary)
            manifest = skill / "kit/package.json"
            manifest.parent.mkdir()
            package = IMPORTER.load_json(source)
            package["scripts"]["custom"] = "echo example"
            manifest.write_text(json.dumps(package))
            IMPORTER.apply_npm_lock(skill, policy, lock)
            imported = IMPORTER.load_json(manifest)
            self.assertEqual(package["scripts"], imported["scripts"])
            self.assertEqual(policy["overrides"], imported["overrides"])
            self.assertEqual(1, len({imported["dependencies"][name] for name in policy["upstreamVersions"]}))
            self.assertEqual(lock.read_bytes(), manifest.with_name("package-lock.json").read_bytes())
            package["dependencies"]["remotion"] = "5.0.0"
            manifest.write_text(json.dumps(package))
            with self.assertRaisesRegex(ValueError, "upstream changed remotion"):
                IMPORTER.apply_npm_lock(skill, policy, lock)

    def test_implicit_plugin_skills_exclude_nested_fixtures_and_respect_explicit_empty_list(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            external = root / "external-sources"
            source = external / "upstreams" / "dotnet-skills"
            config = {**self.source_config(), "pluginOverrides": {}}
            config_path = external / "imports" / "dotnet-skills.json"
            self.write_skill(source, "first", "First")
            self.write_skill(source / "skills" / "first" / "fixtures", "example", "Nested example")
            plugin = {"name": "dotnet-skills", "version": "1.2.3"}
            with (
                patch.object(IMPORTER, "ROOT", root),
                patch.object(IMPORTER, "CATALOG_ROOT", root / "catalog"),
                patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", external),
            ):
                self.write_json(source / "plugin.json", plugin)
                self.assertEqual(1, IMPORTER.import_source(config_path, config)["skills"])
                self.write_json(source / "plugin.json", {**plugin, "skills": []})
                self.assertEqual(0, IMPORTER.import_source(config_path, config)["skills"])

    def test_root_plugin_skills_are_not_imported_twice_as_standalone(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "real-plugin"
            self.write_json(source / "plugin.json", {
                "name": "real-plugin", "version": "1.2.3", "skills": ["./skills/"],
            })
            self.write_skill(source, "real-skill", "Plugin skill")
            (source / "SKILL.md").write_text("Repository notes, not a standalone skill.\n", encoding="utf-8")
            plugins = IMPORTER.discover_upstream_plugins(source)
            self.assertEqual({"real-plugin"}, set(plugins))
            self.assertEqual(source, plugins["real-plugin"][0])

    def test_explicit_standalone_version_rejects_invalid_or_ambiguous_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary)
            for invalid in (7, "", "0.0.0", "latest"):
                with self.subTest(version=invalid), self.assertRaisesRegex(ValueError, "semantic version"):
                    IMPORTER.discover_repository_version(source, version_override=invalid)
            with self.assertRaisesRegex(ValueError, "only one"):
                IMPORTER.discover_repository_version(source, "package.json", "1.0.0")

    def test_every_import_config_credits_the_original_author(self) -> None:
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        imported = readme.split("### Imported skills", 1)[1].split("\n### ", 1)[0]
        configs = sorted(IMPORTER.CONFIG_ROOT.glob("*.json"))
        self.assertTrue(configs)
        for config_path in configs:
            with self.subTest(config=config_path.name):
                config = IMPORTER.load_json(config_path)
                credits = IMPORTER.read_package_credits(config_path, config)
                self.assertTrue(credits)
                row = next(line for line in imported.splitlines() if f"]({config['repository']})" in line)
                self.assertIn(f"[{credits['author']}]({credits['authorUrl']})", row)
                self.assertIn(f"[{credits['license']}]({credits['licenseUrl']})", row)

    def test_credits_are_required_validated_and_written_to_the_package(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            external = root / "external-sources"
            source = external / "upstreams" / "dotnet-skills"
            self.write_json(source / "plugins" / "dotnet" / "plugin.json", {
                "name": "dotnet", "version": "1.2.3", "skills": ["./skills/"],
            })
            self.write_skill(source / "plugins" / "dotnet", "first", "First skill")
            config = {**self.source_config(), "pluginOverrides": {}}
            config_path = external / "imports" / "dotnet-skills.json"
            with (
                patch.object(IMPORTER, "ROOT", root),
                patch.object(IMPORTER, "CATALOG_ROOT", root / "catalog"),
                patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", external),
            ):
                for message, credits in (
                    ("must define `credits`", None),
                    ("must define exactly", {"author": "Upstream Author"}),
                    ("credits.author` must be", {**CREDITS, "author": " "}),
                    ("must be an https URL", {**CREDITS, "authorUrl": "javascript:alert(1)"}),
                    ("must be Person or Organization", {**CREDITS, "authorType": "Robot"}),
                ):
                    with self.subTest(credits=credits), self.assertRaisesRegex(ValueError, message):
                        IMPORTER.validate_config(config_path, {**config, "credits": credits})
                IMPORTER.validate_config(config_path, config)
                IMPORTER.import_source(config_path, config)
            manifests = list((root / "catalog").glob("*/*/manifest.json"))
            self.assertEqual(1, len(manifests))
            self.assertEqual(CREDITS, IMPORTER.load_json(manifests[0])["credits"])

    def test_upstream_license_must_exist_within_source_root(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            external = root / "external-sources"
            source = external / "upstreams" / "dotnet-skills"
            source.mkdir(parents=True)
            config = self.source_config()
            config_path = external / "imports" / "dotnet-skills.json"
            with patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", external):
                for invalid in ("../LICENCE", "/outside/LICENCE"):
                    config["licenseFile"] = invalid
                    with self.subTest(path=invalid), self.assertRaisesRegex(ValueError, "stay within"):
                        IMPORTER.validate_config(config_path, config)
                config["licenseFile"] = "LICENCE"
                with self.assertRaisesRegex(ValueError, "missing upstream license"):
                    IMPORTER.validate_config(config_path, config)

    def test_standalone_version_rejects_missing_or_placeholder_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaisesRegex(ValueError, "does not exist"):
                IMPORTER.discover_repository_version(root, "plugin.json")
            for invalid in (None, "", "0.0.0"):
                self.write_json(root / "plugin.json", {"version": invalid})
                with self.subTest(version=invalid), self.assertRaisesRegex(ValueError, "non-placeholder"):
                    IMPORTER.discover_repository_version(root, "plugin.json")

    def test_official_catalog_covers_every_real_upstream_skill_verbatim(self) -> None:
        source = REPO_ROOT / "external-sources" / "upstreams" / "dotnet-skills"
        upstream_paths = [
            *source.glob("plugins/*/skills/**/SKILL.md"),
            *source.glob(".agents/skills/*/SKILL.md"),
            *source.glob(".github/skills/*/SKILL.md"),
        ]
        expected = {IMPORTER.parse_markdown_frontmatter(path)[0]["name"]: path for path in upstream_paths}
        imported_paths = list((REPO_ROOT / "catalog").glob("*/Official-DotNet*/skills/*/SKILL.md"))
        actual = {IMPORTER.parse_markdown_frontmatter(path)[0]["name"]: path for path in imported_paths}
        self.assertTrue(expected)
        self.assertEqual(len(upstream_paths), len(expected), "Duplicate upstream skill names")
        self.assertEqual(len(imported_paths), len(actual), "Duplicate imported skill names")
        self.assertEqual(set(expected), set(actual))
        for name, upstream in expected.items():
            with self.subTest(skill=name):
                self.assertEqual(upstream.read_bytes(), actual[name].read_bytes())
                for support_file in upstream.parent.rglob("*"):
                    if support_file.is_file() and support_file.name != "manifest.json":
                        imported_file = actual[name].parent / support_file.relative_to(upstream.parent)
                        self.assertTrue(imported_file.is_file(), str(imported_file.relative_to(REPO_ROOT)))
                        self.assertEqual(support_file.read_bytes(), imported_file.read_bytes())

    def test_import_source_skips_excluded_skill_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root_value:
            temp_root = Path(temp_root_value)
            catalog_root = temp_root / "catalog"
            external_root = temp_root / "external-sources"
            config_root = external_root / "imports"
            plugin_dir = external_root / "upstreams" / "dotnet-skills" / "dotnet-ai"

            self.write_json(
                plugin_dir / "plugin.json",
                {
                    "name": "dotnet-ai",
                    "version": "0.1.0",
                    "description": "AI and MCP skills.",
                    "skills": ["./skills/"],
                },
            )
            self.write_skill(plugin_dir, "mcp", "MCP C# SDK for .NET")
            self.write_skill(plugin_dir, "mcp-csharp-create", "C# MCP Server Creation")

            config_path = config_root / "dotnet-skills.json"
            config = {
                "id": "dotnet-skills",
                "repository": "https://github.com/dotnet/skills",
                "sourceRoot": "upstreams/dotnet-skills",
                "docsBase": "https://github.com/dotnet/skills/tree/main/plugins",
                "titlePrefix": "Official .NET skills",
                "managedPackagePrefix": "Official-DotNet",
                "credits": dict(CREDITS),
                "pluginDefaults": {
                    "type": "Platform",
                    "category": "AI",
                    "compatibility": "Requires a .NET repository working with AI, ML, or MCP workloads.",
                },
                "pluginOverrides": {
                    "dotnet-ai": {
                        "skillOverrides": {
                            "mcp-csharp-create": {
                                "exclude": True,
                            }
                        }
                    }
                },
            }

            with (
                patch.object(IMPORTER, "ROOT", temp_root),
                patch.object(IMPORTER, "CATALOG_ROOT", catalog_root),
                patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", external_root),
                patch.object(IMPORTER, "CONFIG_ROOT", config_root),
            ):
                summary = IMPORTER.import_source(config_path, config)

            self.assertEqual(summary["skills"], 1)

            package_root = catalog_root / "Platform" / "Official-DotNet-AI" / "skills"
            self.assertTrue((package_root / "mcp" / "SKILL.md").is_file())
            self.assertFalse((package_root / "mcp-csharp-create").exists())

    def test_import_source_supports_standard_claude_plugin_layout(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root_value:
            temp_root = Path(temp_root_value)
            catalog_root = temp_root / "catalog"
            external_root = temp_root / "external-sources"
            config_root = external_root / "imports"
            plugin_dir = external_root / "upstreams" / "webgpu-claude-skill"

            self.write_json(
                plugin_dir / ".claude-plugin" / "plugin.json",
                {
                    "name": "webgpu-threejs-tsl",
                    "version": "1.0.0",
                    "description": "WebGPU-enabled Three.js development with TSL.",
                    "skills": "./skills/",
                },
            )
            self.write_skill(plugin_dir, "webgpu-threejs-tsl", "WebGPU Three.js with TSL")

            config_path = config_root / "webgpu-claude-skill.json"
            config = {
                "id": "webgpu-claude-skill",
                "repository": "https://github.com/dgreenheck/webgpu-claude-skill",
                "sourceRoot": "upstreams/webgpu-claude-skill",
                "docsBase": "https://github.com/dgreenheck/webgpu-claude-skill/tree/main/skills",
                "titlePrefix": "Three.js skills",
                "managedPackagePrefix": "ThreeJS",
                "credits": dict(CREDITS),
                "pluginDefaults": {
                    "type": "Frameworks",
                    "category": "Web",
                    "compatibility": "Requires a JavaScript or TypeScript project using Three.js WebGPU.",
                },
                "pluginOverrides": {
                    "webgpu-threejs-tsl": {
                        "package": "ThreeJS-WebGPU-TSL",
                        "title": "WebGPU Three.js with TSL",
                        "skillDefaults": {
                            "packages": ["three"],
                        },
                    }
                },
            }

            with (
                patch.object(IMPORTER, "ROOT", temp_root),
                patch.object(IMPORTER, "CATALOG_ROOT", catalog_root),
                patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", external_root),
                patch.object(IMPORTER, "CONFIG_ROOT", config_root),
            ):
                summary = IMPORTER.import_source(config_path, config)

            self.assertEqual(summary["skills"], 1)
            imported_skill = catalog_root / "Frameworks" / "ThreeJS-WebGPU-TSL" / "skills" / "webgpu-threejs-tsl"
            self.assertTrue((imported_skill / "SKILL.md").is_file())
            self.assertEqual(
                json.loads((imported_skill / "manifest.json").read_text(encoding="utf-8"))["packages"],
                ["three"],
            )

    def test_discovery_prefers_flat_manifest_over_duplicate_claude_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root_value:
            source_root = Path(temp_root_value)
            plugin_dir = source_root / "dotnet-msbuild"
            flat_manifest = {
                "name": "dotnet-msbuild",
                "version": "1.0.0",
                "description": "Flat manifest.",
                "skills": ["./skills/"],
            }
            nested_manifest = {
                **flat_manifest,
                "description": "Nested compatibility manifest.",
            }
            self.write_json(plugin_dir / "plugin.json", flat_manifest)
            self.write_json(plugin_dir / ".claude-plugin" / "plugin.json", nested_manifest)

            plugins = IMPORTER.discover_upstream_plugins(source_root)

            self.assertEqual(list(plugins), ["dotnet-msbuild"])
            self.assertEqual(plugins["dotnet-msbuild"][1]["description"], "Flat manifest.")

    def test_import_source_supports_canonical_agents_skills_layout(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root_value:
            temp_root = Path(temp_root_value)
            catalog_root = temp_root / "catalog"
            external_root = temp_root / "external-sources"
            config_root = external_root / "imports"
            source_root = external_root / "upstreams" / "astro"
            skill_dir = source_root / ".agents" / "skills" / "astro-developer"

            skill_dir.mkdir(parents=True, exist_ok=True)
            skill_dir.joinpath("SKILL.md").write_text(
                "\n".join(
                    [
                        "---",
                        "name: astro-developer",
                        'description: "Develop features and fixes in the Astro monorepo."',
                        "---",
                        "",
                        "# Astro Developer",
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            skill_dir.joinpath("architecture.md").write_text("# Architecture\n", encoding="utf-8")
            self.write_json(
                source_root / "packages" / "astro" / "package.json",
                {
                    "name": "astro",
                    "version": "7.1.3",
                },
            )

            config_path = config_root / "astro.json"
            config = {
                "id": "astro",
                "repository": "https://github.com/withastro/astro",
                "sourceRoot": "upstreams/astro",
                "docsBase": "https://github.com/withastro/astro/tree/main/.agents/skills",
                "titlePrefix": "Official Astro skills",
                "managedPackagePrefix": "Official-Astro",
                "credits": dict(CREDITS),
                "pluginDefaults": {
                    "type": "Frameworks",
                    "category": "Web",
                    "compatibility": "Requires the withastro/astro monorepo.",
                },
                "pluginOverrides": {
                    "astro-developer": {
                        "package": "Official-Astro",
                        "title": "Official Astro: Astro Developer",
                    }
                },
            }

            with (
                patch.object(IMPORTER, "ROOT", temp_root),
                patch.object(IMPORTER, "CATALOG_ROOT", catalog_root),
                patch.object(IMPORTER, "EXTERNAL_SOURCES_ROOT", external_root),
                patch.object(IMPORTER, "CONFIG_ROOT", config_root),
            ):
                summary = IMPORTER.import_source(config_path, config)

            self.assertEqual(summary["skills"], 1)
            imported_skill = catalog_root / "Frameworks" / "Official-Astro" / "skills" / "astro-developer"
            self.assertEqual(
                (imported_skill / "SKILL.md").read_text(encoding="utf-8"),
                (skill_dir / "SKILL.md").read_text(encoding="utf-8"),
            )
            self.assertTrue((imported_skill / "architecture.md").is_file())
            self.assertEqual(
                json.loads((imported_skill / "manifest.json").read_text(encoding="utf-8"))["version"],
                "7.1.3",
            )


if __name__ == "__main__":
    unittest.main()
