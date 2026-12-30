#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

from catalog_index import read_package_credits, read_vendir_revisions


ROOT = Path(__file__).resolve().parents[1]
CATALOG_ROOT = ROOT / "catalog"
EXTERNAL_SOURCES_ROOT = ROOT / "external-sources"
CONFIG_ROOT = EXTERNAL_SOURCES_ROOT / "imports"
ROOT_SKILL_CONTENT_NAMES = {"SKILL.md", "references", "scripts", "assets"}

ALLOWED_TYPES = {"Frameworks", "Libraries", "Tools", "Testing", "Platform"}
ALLOWED_SKILL_MANIFEST_KEYS = {"version", "category", "compatibility", "packages", "package_prefix", "package_ecosystem"}
ALLOWED_SKILL_OVERRIDE_KEYS = ALLOWED_SKILL_MANIFEST_KEYS | {"exclude"}
ALLOWED_PLUGIN_DEFAULT_KEYS = {"type", "category", "compatibility"}
ALLOWED_PLUGIN_OVERRIDE_KEYS = {
    "type",
    "package",
    "title",
    "category",
    "compatibility",
    "skillDefaults",
    "skillOverrides",
}

TOKEN_CASE_OVERRIDES = {
    "ai": "AI",
    "aspnet": "ASPNet",
    "dotnet": "DotNet",
    "maui": "MAUI",
    "msbuild": "MSBuild",
    "nuget": "NuGet",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Import vendored external skill sources into catalog packages.")
    parser.add_argument("--validate-config", action="store_true", help="Validate source config and upstream layout without writing files.")
    return parser.parse_args()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_markdown_frontmatter(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"{path} is missing YAML frontmatter")

    raw_frontmatter, body = match.groups()
    return parse_simple_yaml_mapping(path, raw_frontmatter), body


def parse_simple_yaml_mapping(path: Path, raw_frontmatter: str) -> dict:
    data: dict[str, object] = {}
    lines = raw_frontmatter.splitlines()
    index = 0

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            index += 1
            continue

        if ":" not in line:
            raise ValueError(f"{path} has malformed frontmatter line: {line}")

        key, raw_value = line.split(":", 1)
        key = key.strip()
        value = raw_value.strip()

        if key == "metadata":
            index += 1
            while index < len(lines) and (
                not lines[index].strip() or lines[index][0].isspace() or lines[index].lstrip().startswith("#")
            ):
                index += 1
            continue

        if re.fullmatch(r"[>|][+-]?", value):
            index += 1
            block_lines: list[str] = []
            while index < len(lines):
                candidate = lines[index]
                if candidate.startswith("  ") or candidate.startswith("\t"):
                    block_lines.append(candidate.lstrip())
                    index += 1
                    continue
                if not candidate.strip():
                    block_lines.append("")
                    index += 1
                    continue
                break
            data[key] = " ".join(part for part in (segment.strip() for segment in block_lines) if part)
            continue

        if not value:
            index += 1
            items: list[str] = []
            while index < len(lines):
                candidate = lines[index]
                if candidate.startswith("  - "):
                    items.append(candidate[4:].strip())
                    index += 1
                    continue
                if not candidate.strip():
                    index += 1
                    continue
                break
            data[key] = items
            continue

        index += 1
        continuation_lines: list[str] = []
        while index < len(lines):
            candidate = lines[index]
            if candidate.startswith("  ") or candidate.startswith("\t"):
                continuation_lines.append(candidate.strip())
                index += 1
                continue
            if not candidate.strip():
                index += 1
                continue
            break

        scalar_value = unquote(value)
        if continuation_lines:
            scalar_value = normalize_text(" ".join([scalar_value, *continuation_lines]))
        data[key] = scalar_value

    return data


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def normalize_text(value: object) -> str:
    return " ".join(str(value).split())


def format_slug_token(value: str) -> str:
    token = value.strip()
    if not token:
        return token

    lowered = token.lower()
    if lowered in TOKEN_CASE_OVERRIDES:
        return TOKEN_CASE_OVERRIDES[lowered]

    return token.capitalize()


def titleize_slug(value: str) -> str:
    words = [part for part in re.split(r"[-_]+", value.strip()) if part]
    return " ".join(format_slug_token(word) for word in words) or value


def remove_path(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def copy_directory_contents(
    source_dir: Path, destination_dir: Path, *, skip_names: set[str], include_names: set[str] | None = None,
) -> None:
    destination_dir.mkdir(parents=True, exist_ok=True)
    for child in source_dir.iterdir():
        if child.name in skip_names or (include_names is not None and child.name not in include_names):
            continue

        target = destination_dir / child.name
        if child.is_dir():
            shutil.copytree(child, target, dirs_exist_ok=True)
        else:
            shutil.copy2(child, target)


def resolve_source_root(source_root_value: str) -> Path:
    return EXTERNAL_SOURCES_ROOT / source_root_value


def discover_repository_version(
    source_root: Path, version_file: str | None = None, version_override: str | None = None,
) -> str:
    if version_override is not None:
        if version_file is not None:
            raise ValueError("Use only one of standaloneVersion and standaloneVersionFile")
        if not isinstance(version_override, str) or not re.fullmatch(
            r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?", version_override.strip(),
        ) or version_override.strip() == "0.0.0":
            raise ValueError("standaloneVersion must define a non-placeholder semantic version")
        return version_override.strip()

    if version_file is not None:
        version_path = source_root / version_file
        if not version_path.is_file():
            raise ValueError(f"Standalone skill version file does not exist: {version_path}")
        version = load_json(version_path).get("version")
        if not isinstance(version, str) or not version.strip() or version.strip() == "0.0.0":
            raise ValueError(f"{version_path} must define a non-placeholder version for standalone skills")
        return version.strip()

    package_paths = [
        source_root / "packages" / source_root.name / "package.json",
        source_root / "package.json",
    ]
    package_paths.extend(sorted((source_root / "packages").glob("*/package.json")))

    seen: set[Path] = set()
    for package_path in package_paths:
        if package_path in seen or not package_path.is_file():
            continue
        seen.add(package_path)

        version = load_json(package_path).get("version")
        if isinstance(version, str) and version.strip() and version.strip() != "0.0.0":
            return version.strip()

    raise ValueError(
        f"No non-placeholder package version was found for standalone skills under {source_root}. "
        "Vendor the authoritative package.json alongside the skill source."
    )


def discover_standalone_skill_plugins(
    source_root: Path, version_file: str | None = None, version_override: str | None = None,
    *, include_root_skills: bool = True,
) -> dict[str, tuple[Path, dict]]:
    skill_roots = [source_root / host / "skills" for host in (".agents", ".github")]
    if include_root_skills:
        skill_roots.append(source_root / "skills")
    skill_manifest_paths = sorted(
        path for skill_root in skill_roots for path in skill_root.glob("*/SKILL.md")
    )
    if include_root_skills and (source_root / "SKILL.md").is_file():
        skill_manifest_paths.append(source_root / "SKILL.md")
    if not skill_manifest_paths:
        return {}

    version = discover_repository_version(source_root, version_file, version_override)
    plugins: dict[str, tuple[Path, dict]] = {}
    for skill_manifest_path in skill_manifest_paths:
        skill_dir = skill_manifest_path.parent
        metadata, _ = parse_markdown_frontmatter(skill_manifest_path)
        skill_name = normalize_text(metadata.get("name"))
        description = normalize_text(metadata.get("description"))
        if not skill_name or not description:
            raise ValueError(f"{skill_manifest_path} must define non-empty name and description")
        if skill_name in plugins:
            raise ValueError(f"Duplicate standalone upstream skill name detected: {skill_name}")

        plugins[skill_name] = (
            skill_dir,
            {
                "name": skill_name,
                "version": version,
                "description": description,
                "skills": ["SKILL.md"],
            },
        )

    return plugins


def discover_upstream_plugins(
    source_root: Path, standalone_version_file: str | None = None, standalone_version: str | None = None,
) -> dict[str, tuple[Path, dict]]:
    plugins: dict[str, tuple[Path, dict]] = {}

    plugin_manifest_paths = {
        *source_root.glob("*/plugin.json"),
        *source_root.glob("*/.claude-plugin/plugin.json"),
        *(source_root / "plugins").glob("*/plugin.json"),
        *(source_root / "plugins").glob("*/.claude-plugin/plugin.json"),
    }
    for candidate in (source_root / "plugin.json", source_root / ".claude-plugin" / "plugin.json"):
        if candidate.is_file():
            plugin_manifest_paths.add(candidate)

    for plugin_manifest_path in sorted(
        plugin_manifest_paths,
        key=lambda path: (path.parent.name == ".claude-plugin", str(path)),
    ):
        is_claude_plugin_layout = plugin_manifest_path.parent.name == ".claude-plugin"
        plugin_dir = plugin_manifest_path.parent.parent if is_claude_plugin_layout else plugin_manifest_path.parent
        plugin_manifest = load_json(plugin_manifest_path)
        plugin_name = normalize_text(plugin_manifest.get("name", plugin_dir.name))

        if not plugin_name:
            raise ValueError(f"{plugin_manifest_path} must define a non-empty plugin name")
        if not is_claude_plugin_layout and plugin_name != plugin_dir.name:
            raise ValueError(f"{plugin_manifest_path} name {plugin_name!r} must match directory name {plugin_dir.name!r}")
        if plugin_name in plugins and plugins[plugin_name][0] == plugin_dir:
            continue
        if plugin_name in plugins:
            raise ValueError(f"Duplicate upstream plugin name detected: {plugin_name}")

        plugins[plugin_name] = (plugin_dir, plugin_manifest)

    for name, standalone in discover_standalone_skill_plugins(
        source_root, standalone_version_file, standalone_version, include_root_skills=not plugins,
    ).items():
        if name in plugins:
            raise ValueError(f"Standalone skill {name!r} conflicts with an upstream plugin name")
        plugins[name] = standalone

    if not plugins:
        raise ValueError(
            f"No upstream plugins or canonical standalone skill entries were found under {source_root}"
        )

    return plugins


def validate_scalar_string(config_path: Path, field_name: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{config_path} must define a non-empty {field_name}")
    return value


def validate_plugin_metadata_block(config_path: Path, plugin_name: str, block_name: str, block: object) -> None:
    if block is None:
        return
    if not isinstance(block, dict):
        raise ValueError(f"{config_path} plugin {plugin_name!r} field {block_name} must be an object")

    if block_name == "skillDefaults":
        unknown = sorted(set(block) - (ALLOWED_SKILL_MANIFEST_KEYS - {"version", "category"}))
        if unknown:
            raise ValueError(f"{config_path} plugin {plugin_name!r} field skillDefaults has unsupported keys: {', '.join(unknown)}")
        return

    for skill_name, skill_override in block.items():
        if not isinstance(skill_override, dict):
            raise ValueError(f"{config_path} plugin {plugin_name!r} skill override {skill_name!r} must be an object")
        unknown = sorted(set(skill_override) - ALLOWED_SKILL_OVERRIDE_KEYS)
        if unknown:
            raise ValueError(
                f"{config_path} plugin {plugin_name!r} skill override {skill_name!r} has unsupported keys: {', '.join(unknown)}"
            )
        exclude = skill_override.get("exclude")
        if exclude is not None and not isinstance(exclude, bool):
            raise ValueError(
                f"{config_path} plugin {plugin_name!r} skill override {skill_name!r} field exclude must be a boolean"
            )


def validate_plugin_defaults(config_path: Path, defaults: object) -> None:
    if defaults is None:
        return
    if not isinstance(defaults, dict):
        raise ValueError(f"{config_path} field pluginDefaults must be an object")

    unknown = sorted(set(defaults) - ALLOWED_PLUGIN_DEFAULT_KEYS)
    if unknown:
        raise ValueError(f"{config_path} field pluginDefaults has unsupported keys: {', '.join(unknown)}")

    package_type = defaults.get("type")
    if package_type is not None and package_type not in ALLOWED_TYPES:
        raise ValueError(f"{config_path} field pluginDefaults.type has unsupported type {package_type!r}")

    for field_name in ("category", "compatibility"):
        value = defaults.get(field_name)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"{config_path} field pluginDefaults.{field_name} must be a non-empty string")


def validate_plugin_override(config_path: Path, plugin_name: str, override: object) -> None:
    if not isinstance(override, dict):
        raise ValueError(f"{config_path} plugin override {plugin_name!r} must be an object")

    unknown = sorted(set(override) - ALLOWED_PLUGIN_OVERRIDE_KEYS)
    if unknown:
        raise ValueError(f"{config_path} plugin override {plugin_name!r} has unsupported keys: {', '.join(unknown)}")

    package_type = override.get("type")
    if package_type is not None and package_type not in ALLOWED_TYPES:
        raise ValueError(f"{config_path} plugin override {plugin_name!r} has unsupported type {package_type!r}")

    for field_name in ("package", "title", "category", "compatibility"):
        value = override.get(field_name)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"{config_path} plugin override {plugin_name!r} field {field_name} must be a non-empty string")

    validate_plugin_metadata_block(config_path, plugin_name, "skillDefaults", override.get("skillDefaults"))
    validate_plugin_metadata_block(config_path, plugin_name, "skillOverrides", override.get("skillOverrides"))


def format_package_suffix(value: str) -> str:
    parts = [part for part in re.split(r"[-_]+", value.strip()) if part]
    return "-".join(format_slug_token(part) for part in parts) or titleize_slug(value).replace(" ", "-")


def derive_package_name(managed_prefix: str, plugin_name: str) -> str:
    normalized_plugin_name = plugin_name.strip().lower()
    prefix_tail = re.split(r"[-_]+", managed_prefix.strip())[-1].lower()

    if normalized_plugin_name == prefix_tail:
        return managed_prefix

    if normalized_plugin_name.startswith(f"{prefix_tail}-"):
        suffix = plugin_name[len(prefix_tail) + 1 :]
    else:
        suffix = plugin_name

    return f"{managed_prefix}-{format_package_suffix(suffix)}"


def resolve_plugin_policy(config_path: Path, config: dict, plugin_name: str) -> dict[str, object]:
    managed_prefix = str(config["managedPackagePrefix"])
    title_prefix = str(config["titlePrefix"])
    plugin_defaults = config.get("pluginDefaults", {})
    plugin_override = config.get("pluginOverrides", {}).get(plugin_name, {})

    validate_plugin_override(config_path, plugin_name, plugin_override)

    policy: dict[str, object] = {
        "package": derive_package_name(managed_prefix, plugin_name),
        "title": f"{title_prefix}: {plugin_name}",
    }

    if isinstance(plugin_defaults, dict):
        for key in ("type", "category", "compatibility"):
            value = plugin_defaults.get(key)
            if value is not None:
                policy[key] = value

    if isinstance(plugin_override, dict):
        for key in ("type", "package", "title", "category", "compatibility", "skillDefaults", "skillOverrides"):
            value = plugin_override.get(key)
            if value is not None:
                policy[key] = value

    package_type = policy.get("type")
    if package_type not in ALLOWED_TYPES:
        raise ValueError(
            f"{config_path} plugin {plugin_name!r} must resolve to a supported type. "
            "Set pluginDefaults.type or pluginOverrides.<plugin>.type."
        )

    for field_name in ("package", "title", "category", "compatibility"):
        value = policy.get(field_name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{config_path} plugin {plugin_name!r} must resolve a non-empty {field_name}")

    validate_plugin_metadata_block(config_path, plugin_name, "skillDefaults", policy.get("skillDefaults"))
    validate_plugin_metadata_block(config_path, plugin_name, "skillOverrides", policy.get("skillOverrides"))
    return policy


def import_root(config_path: Path, config: dict) -> Path:
    # Reference-only entries publish a local guide. Never copy their upstream tree.
    if config.get("referenceOnly"):
        return config_path.with_suffix("")
    return resolve_source_root(config["sourceRoot"])


def render_reference(config: dict, template: Path, relative_path: Path, skill_name: str) -> str:
    source_root = resolve_source_root(config["sourceRoot"])
    original = source_root / relative_path
    revision = read_vendir_revisions(EXTERNAL_SOURCES_ROOT / "vendir.lock.yml").get(source_root.name)
    if not revision or not original.is_file():
        raise ValueError(f"Missing vendir pin or source for {original}. Run scripts/sync_external_catalog_sources.sh")
    metadata, _ = parse_markdown_frontmatter(original)
    if metadata.get("name") != skill_name or not metadata.get("description"):
        raise ValueError(f"{original} must still describe the referenced skill {skill_name!r}")
    repository = config["repository"].removeprefix("https://github.com/")
    url = f"https://raw.githubusercontent.com/{repository}/{revision}/{relative_path.as_posix()}"
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    text = template.read_text(encoding="utf-8")
    if "{{source_url}}" not in text or "{{source_sha256}}" not in text:
        raise ValueError(f"{template} must reference the pinned source URL and SHA-256")
    return text.replace("{{source_url}}", url).replace("{{source_sha256}}", digest)


def validate_config(config_path: Path, config: dict) -> None:
    validate_scalar_string(config_path, "id", config.get("id"))
    validate_scalar_string(config_path, "repository", config.get("repository"))
    validate_scalar_string(config_path, "sourceRoot", config.get("sourceRoot"))
    validate_scalar_string(config_path, "docsBase", config.get("docsBase"))
    validate_scalar_string(config_path, "managedPackagePrefix", config.get("managedPackagePrefix"))
    validate_scalar_string(config_path, "titlePrefix", config.get("titlePrefix"))
    for field_name in ("standaloneVersionFile", "standaloneVersion", "docsRoot"):
        if field_name in config:
            validate_scalar_string(config_path, field_name, config[field_name])

    if not isinstance(config.get("referenceOnly", False), bool):
        raise ValueError(f"{config_path} referenceOnly must be a boolean")
    if config.get("referenceOnly") and (
        not config.get("fingerprintSkills") or not config["repository"].startswith("https://github.com/")
    ):
        raise ValueError(f"{config_path} referenceOnly requires fingerprintSkills and a GitHub repository")
    plugin_root = import_root(config_path, config)
    if not plugin_root.is_dir():
        raise ValueError(f"{config_path} points to a missing vendored source root: {plugin_root}")

    if not isinstance(config.get("fingerprintSkills", False), bool):
        raise ValueError(f"{config_path} fingerprintSkills must be a boolean")
    extras = config.get("rootSkillExtras", [])
    if not isinstance(extras, list) or any(
        not isinstance(name, str) or not name or name.startswith(".") or Path(name).name != name
        or not (plugin_root / name).exists() for name in extras
    ):
        raise ValueError(f"{config_path} rootSkillExtras must list existing top-level payload names")

    if not read_package_credits(config_path, config):
        raise ValueError(f"{config_path} must define `credits` for the original author")

    if "licenseFile" in config:
        license_value = validate_scalar_string(config_path, "licenseFile", config["licenseFile"])
        license_path = Path(license_value)
        if license_path.is_absolute() or ".." in license_path.parts:
            raise ValueError(f"{config_path} licenseFile must stay within the vendored source root")
        if not (plugin_root / license_path).is_file():
            raise ValueError(f"{config_path} points to a missing upstream license: {license_value}")

    validate_plugin_defaults(config_path, config.get("pluginDefaults", {}))

    overrides = config.get("pluginOverrides", {})
    if overrides is None:
        overrides = {}
    if not isinstance(overrides, dict):
        raise ValueError(f"{config_path} field pluginOverrides must be an object")

    plugins = discover_upstream_plugins(plugin_root, config.get("standaloneVersionFile"), config.get("standaloneVersion"))
    unknown_override_names = sorted(set(overrides) - set(plugins))
    if unknown_override_names:
        raise ValueError(
            f"{config_path} declares overrides for unknown upstream plugins: {', '.join(unknown_override_names)}"
        )

    for plugin_name in sorted(overrides):
        validate_plugin_override(config_path, plugin_name, overrides[plugin_name])

    for plugin_name in sorted(plugins):
        resolve_plugin_policy(config_path, config, plugin_name)


def resolve_skill_manifest(plugin_policy: dict, skill_name: str, plugin_version: str) -> dict[str, object]:
    manifest: dict[str, object] = {
        "version": plugin_version,
        "category": plugin_policy["category"],
        "compatibility": normalize_text(plugin_policy["compatibility"]),
    }

    skill_defaults = plugin_policy.get("skillDefaults", {})
    if isinstance(skill_defaults, dict):
        for key in ("packages", "package_prefix", "package_ecosystem"):
            if key in skill_defaults:
                manifest[key] = skill_defaults[key]

    skill_overrides = plugin_policy.get("skillOverrides", {})
    if isinstance(skill_overrides, dict) and isinstance(skill_overrides.get(skill_name), dict):
        override = skill_overrides[skill_name]
        for key in ("version", "category", "compatibility", "packages", "package_prefix", "package_ecosystem"):
            if key in override:
                manifest[key] = override[key]
    return manifest


def is_skill_excluded(plugin_policy: dict, skill_name: str) -> bool:
    skill_overrides = plugin_policy.get("skillOverrides", {})
    if not isinstance(skill_overrides, dict):
        return False

    override = skill_overrides.get(skill_name)
    return isinstance(override, dict) and override.get("exclude") is True


def validate_skill_manifest(manifest_path: Path, manifest: dict[str, object]) -> None:
    version = manifest.get("version")
    category = manifest.get("category")
    compatibility = manifest.get("compatibility")
    if not isinstance(version, str) or not version.strip():
        raise ValueError(f"{manifest_path} field version must be a non-empty string")
    if not isinstance(category, str) or not category.strip():
        raise ValueError(f"{manifest_path} field category must be a non-empty string")
    if not isinstance(compatibility, str) or not compatibility.strip():
        raise ValueError(f"{manifest_path} field compatibility must be a non-empty string")

    packages = manifest.get("packages")
    if "package_ecosystem" in manifest and manifest["package_ecosystem"] not in ("nuget", "npm"):
        raise ValueError(f"{manifest_path} field package_ecosystem must be nuget or npm")
    if packages is not None:
        if not isinstance(packages, list) or any(not isinstance(item, str) or not item.strip() for item in packages):
            raise ValueError(f"{manifest_path} field packages must be a list of non-empty strings")

    package_prefix = manifest.get("package_prefix")
    if package_prefix is not None and (not isinstance(package_prefix, str) or not package_prefix.strip()):
        raise ValueError(f"{manifest_path} field package_prefix must be a non-empty string")


def content_guidance_version(base_version: str, skill_dir: Path, *, include_names: set[str] | None = None) -> str:
    fingerprint = hashlib.sha256()
    for path in sorted(item for item in skill_dir.rglob("*") if item.is_file()):
        if include_names is not None and path.relative_to(skill_dir).parts[0] not in include_names:
            continue
        relative = path.relative_to(skill_dir).as_posix().encode("utf-8")
        content = path.read_bytes()
        fingerprint.update(len(relative).to_bytes(8, "big") + relative)
        fingerprint.update(len(content).to_bytes(8, "big") + content)
    return f"{base_version.split('+', 1)[0]}+source.{fingerprint.hexdigest()[:16]}"


def collect_existing_entries(kind: str, excluded_package_dirs: set[Path]) -> dict[str, list[Path]]:
    pattern = "catalog/*/*/skills/*/SKILL.md" if kind == "skill" else "catalog/*/*/agents/*/AGENT.md"
    entries: dict[str, list[Path]] = {}

    for path in ROOT.glob(pattern):
        package_dir = path.parents[2]
        if package_dir in excluded_package_dirs:
            continue

        metadata, _ = parse_markdown_frontmatter(path)
        name = normalize_text(metadata.get("name"))
        if not name:
            continue
        entries.setdefault(name, []).append(path)

    return entries


def cleanup_empty_package_dirs() -> None:
    for package_dir in sorted(CATALOG_ROOT.glob("*/*")):
        if not package_dir.is_dir():
            continue
        skills_dir = package_dir / "skills"
        agents_dir = package_dir / "agents"
        has_skills = skills_dir.is_dir() and any(child.is_dir() for child in skills_dir.iterdir())
        has_agents = agents_dir.is_dir() and any(child.is_dir() for child in agents_dir.iterdir())
        if not has_skills and not has_agents:
            remove_path(package_dir)


def expand_plugin_entries(plugin_dir: Path, entries: object, *, pattern: str, entry_label: str) -> list[Path]:
    if entries is None:
        return []
    if isinstance(entries, str):
        entries = [entries]
    if not isinstance(entries, list) or any(not isinstance(entry, str) or not entry.strip() for entry in entries):
        raise ValueError(
            f"{plugin_dir / 'plugin.json'} field {entry_label} must be a non-empty string or a list of non-empty strings"
        )

    discovered: list[Path] = []
    for entry in entries:
        entry_path = plugin_dir / entry
        if entry_path.is_dir():
            discovered.extend(sorted(path for path in entry_path.rglob(pattern) if path.is_file()))
            continue
        if entry_path.is_file():
            discovered.append(entry_path)
            continue
        raise ValueError(f"{plugin_dir / 'plugin.json'} points to a missing {entry_label} path: {entry_path}")

    unique_paths: list[Path] = []
    seen: set[Path] = set()
    for path in discovered:
        if path in seen:
            continue
        seen.add(path)
        unique_paths.append(path)
    return unique_paths


def apply_npm_lock(skill_dir: Path, policy: dict, lock_path: Path) -> None:
    """Apply reviewed dependency changes without overwriting new upstream scripts or metadata."""
    relative = Path(policy["directory"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("npmLock directory must stay inside the skill")
    manifest = skill_dir / relative / "package.json"
    package = load_json(manifest)
    locked = load_json(lock_path)["packages"][""]
    for name, previous in policy["upstreamVersions"].items():
        target = locked["dependencies"][name]
        if package["dependencies"].get(name) not in (previous, target):
            raise ValueError(f"Review the npm lock for {manifest}: upstream changed {name}")
        package["dependencies"][name] = target
    for field in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        if package.get(field, {}) != locked.get(field, {}):
            raise ValueError(f"Review the npm lock for {manifest}: upstream changed {field}")
    package.setdefault("overrides", {}).update(policy["overrides"])
    manifest.write_text(json.dumps(package, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    shutil.copy2(lock_path, manifest.with_name("package-lock.json"))


def import_source(config_path: Path, config: dict) -> dict[str, int]:
    validate_config(config_path, config)

    plugin_root = import_root(config_path, config)
    docs_base = str(config["docsBase"]).rstrip("/")
    repository = str(config["repository"]).rstrip("/")
    managed_prefix = str(config["managedPackagePrefix"])
    plugins = discover_upstream_plugins(plugin_root, config.get("standaloneVersionFile"), config.get("standaloneVersion"))
    resolved_policies = {plugin_name: resolve_plugin_policy(config_path, config, plugin_name) for plugin_name in plugins}

    target_package_dirs = {
        CATALOG_ROOT / str(policy["type"]) / str(policy["package"])
        for policy in resolved_policies.values()
    }

    existing_skills = collect_existing_entries("skill", target_package_dirs)
    existing_agents = collect_existing_entries("agent", target_package_dirs)

    if config.get("replaceSkillConflicts", False):
        managed_names = {
            path.name
            for path in CATALOG_ROOT.glob("*/*")
            if path.is_dir() and path.name.startswith(managed_prefix)
        }
        for package_dir in CATALOG_ROOT.glob("*/*"):
            if package_dir.is_dir() and package_dir.name in managed_names:
                remove_path(package_dir)

    imported_skill_count = 0
    imported_agent_count = 0
    removed_conflicts = 0

    for plugin_name, (plugin_dir, plugin_manifest) in sorted(plugins.items()):
        plugin_policy = resolved_policies[plugin_name]
        package_dir = CATALOG_ROOT / str(plugin_policy["type"]) / str(plugin_policy["package"])
        temp_package_dir = package_dir.parent / f".{package_dir.name}.tmp-import"
        pending_skill_conflicts: set[Path] = set()
        pending_agent_conflicts: set[Path] = set()

        remove_path(temp_package_dir)
        try:
            (temp_package_dir / "skills").mkdir(parents=True, exist_ok=True)

            docs_url = f"{docs_base}/{plugin_name}"
            if config.get("docsRoot"):
                relative_dir = plugin_dir.relative_to(plugin_root).as_posix()
                docs_url = str(config["docsRoot"]).rstrip("/")
                if relative_dir != ".":
                    docs_url += f"/{relative_dir}"

            package_manifest = {
                "name": plugin_name,
                "title": plugin_policy["title"],
                "description": normalize_text(plugin_manifest.get("description", "")),
                "links": {
                    "repository": repository,
                    "docs": docs_url,
                },
            }
            package_credits = read_package_credits(config_path, config)
            if package_credits:
                package_manifest["credits"] = package_credits
            (temp_package_dir / "manifest.json").write_text(json.dumps(package_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

            if "skills" in plugin_manifest:
                skill_paths = expand_plugin_entries(plugin_dir, plugin_manifest["skills"], pattern="SKILL.md", entry_label="skills")
            else:
                # Plugins with implicit discovery ship direct children of skills/ only.
                skill_paths = sorted((plugin_dir / "skills").glob("*/SKILL.md"))
            for upstream_skill_md in skill_paths:
                upstream_skill_dir = upstream_skill_md.parent
                metadata, _ = parse_markdown_frontmatter(upstream_skill_md)
                skill_name = normalize_text(metadata.get("name"))
                description = normalize_text(metadata.get("description"))
                if not skill_name or not description:
                    raise ValueError(f"{upstream_skill_md} must define non-empty name and description")
                if is_skill_excluded(plugin_policy, skill_name):
                    continue

                conflicts = existing_skills.get(skill_name, [])
                if conflicts:
                    if not config.get("replaceSkillConflicts", False):
                        conflict_text = ", ".join(str(path) for path in conflicts)
                        raise ValueError(f"Imported skill {skill_name!r} conflicts with existing skills: {conflict_text}")
                    pending_skill_conflicts.update(conflicts)
                    existing_skills.pop(skill_name, None)

                local_skill_dir = temp_package_dir / "skills" / skill_name
                local_skill_dir.mkdir(parents=True, exist_ok=True)
                include_names = None
                if upstream_skill_dir == plugin_root:
                    include_names = ROOT_SKILL_CONTENT_NAMES.union(config.get("rootSkillExtras", []))
                copy_directory_contents(
                    upstream_skill_dir, local_skill_dir, skip_names={"SKILL.md"}, include_names=include_names,
                )
                if config.get("referenceOnly"):
                    guide = render_reference(config, upstream_skill_md, upstream_skill_md.relative_to(plugin_root), skill_name)
                    (local_skill_dir / "SKILL.md").write_text(guide, encoding="utf-8")
                else:
                    shutil.copy2(upstream_skill_md, local_skill_dir / "SKILL.md")
                npm_lock = config.get("npmLock")
                if npm_lock and npm_lock["skill"] == skill_name:
                    apply_npm_lock(local_skill_dir, npm_lock, config_path.with_suffix("") / "package-lock.json")
                if config.get("licenseFile"):
                    license_path = plugin_root / str(config["licenseFile"])
                    shutil.copy2(license_path, local_skill_dir / license_path.name)
                    notice = license_path.with_name("NOTICE.md")
                    if notice.is_file() and not (local_skill_dir / notice.name).exists():
                        shutil.copy2(notice, local_skill_dir / notice.name)

                manifest = resolve_skill_manifest(plugin_policy, skill_name, normalize_text(plugin_manifest["version"]))
                if config.get("fingerprintSkills"):
                    manifest["version"] = content_guidance_version(str(manifest["version"]), local_skill_dir)
                elif config.get("standaloneVersion"):
                    manifest["version"] = content_guidance_version(
                        str(manifest["version"]), upstream_skill_dir, include_names=include_names,
                    )
                validate_skill_manifest(local_skill_dir / "manifest.json", manifest)
                (local_skill_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

                imported_skill_count += 1

            agent_paths = expand_plugin_entries(plugin_dir, plugin_manifest.get("agents", []), pattern="*.agent.md", entry_label="agents")
            for upstream_agent_md in agent_paths:
                metadata, _ = parse_markdown_frontmatter(upstream_agent_md)
                agent_name = normalize_text(metadata.get("name"))
                description = normalize_text(metadata.get("description"))
                if not agent_name or not description:
                    raise ValueError(f"{upstream_agent_md} must define non-empty name and description")

                conflicts = existing_agents.get(agent_name, [])
                if conflicts:
                    if not config.get("replaceAgentConflicts", False):
                        conflict_text = ", ".join(str(path) for path in conflicts)
                        raise ValueError(f"Imported agent {agent_name!r} conflicts with existing agents: {conflict_text}")
                    pending_agent_conflicts.update(conflicts)
                    existing_agents.pop(agent_name, None)

                local_agent_dir = temp_package_dir / "agents" / agent_name
                local_agent_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(upstream_agent_md, local_agent_dir / "AGENT.md")
                imported_agent_count += 1

            for conflict_path in sorted(pending_skill_conflicts | pending_agent_conflicts):
                remove_path(conflict_path.parent)
                removed_conflicts += 1

            remove_path(package_dir)
            temp_package_dir.rename(package_dir)
        finally:
            remove_path(temp_package_dir)

    cleanup_empty_package_dirs()
    return {
        "skills": imported_skill_count,
        "agents": imported_agent_count,
        "removed_conflicts": removed_conflicts,
    }


def main() -> int:
    args = parse_args()

    config_paths = sorted(CONFIG_ROOT.glob("*.json"))
    if not config_paths:
        raise SystemExit("No external catalog source configs were found under external-sources/imports/")

    if args.validate_config:
        for path in config_paths:
            validate_config(path, load_json(path))
        print(f"Validated {len(config_paths)} external catalog source config(s).")
        return 0

    total_skills = 0
    total_agents = 0
    total_removed = 0
    for path in config_paths:
        summary = import_source(path, load_json(path))
        total_skills += summary["skills"]
        total_agents += summary["agents"]
        total_removed += summary["removed_conflicts"]

    print(f"Imported {total_skills} external skills and {total_agents} external agents.")
    print(f"Removed {total_removed} conflicting local entries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
