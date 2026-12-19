#!/usr/bin/env python3
"""Generate a multi-page GitHub Pages site from the skill and agent catalogs."""

from __future__ import annotations

from datetime import date
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urljoin, urlparse

from catalog_index import build_bundles, catalog_statistics, collect_agents, collect_skills, resolve_stack_order

REPO_ROOT = Path(__file__).resolve().parent.parent
README_PATH = REPO_ROOT / "README.md"
TEMPLATE_PATH = REPO_ROOT / "github-pages" / "index.html"
OUTPUT_DIR = REPO_ROOT / "artifacts" / "github-pages"
SITEMAP_PATH = OUTPUT_DIR / "sitemap.xml"
ROBOTS_PATH = OUTPUT_DIR / "robots.txt"
CNAME_PATH = OUTPUT_DIR / "CNAME"
NAVIGATION_CONFIG_PATH = REPO_ROOT / "config" / "navigation-surfaces.json"

DEFAULT_SITE_URL = "https://skills.managed-code.com/"
DEFAULT_RELEASES_URL = "https://github.com/managedcode/dotnet-skills/releases/tag/"
DEFAULT_NUGET_PACKAGE_URL = "https://www.nuget.org/packages/dotnet-skills"
COPYRIGHT_START_YEAR = 2024
SOCIAL_IMAGE_PATH = "assets/social-card.svg"
GITHUB_REPOSITORY_URL = "https://github.com/managedcode/dotnet-skills"
NUGET_PACKAGE_URL = "https://www.nuget.org/packages/dotnet-skills"
MANAGEDCODE_WEBSITE_URL = "https://managed-code.com/"

LEGACY_DIRECT_REDIRECTS = {
    "bundles/core/": "bundles/foundations/",
    "bundles/testing/": "bundles/testing-base/",
    "bundles/metrics/": "collections/diagnostics-metrics/",
    "bundles/data/": "collections/data/",
    "bundles/cloud/": "collections/",
    "categories/": "collections/",
    "categories/core/": "collections/net-foundations/",
    "categories/cross-platform-ui/": "collections/mobile-device/",
    "categories/testing/": "collections/testing/",
    "categories/metrics/": "collections/diagnostics-metrics/",
    "categories/desktop/": "collections/desktop-ui/",
    "packages/legacy/": "collections/legacy/",
    "skills/exp-test-gap-analysis/": "skills/test-evidence/",
    "skills/exp-assertion-quality/": "skills/test-review/",
    "skills/maui-doctor/": "skills/dotnet-maui-doctor/",
    "skills/pinvoke/": "skills/dotnet-pinvoke/",
    "skills/trace-collect/": "skills/dotnet-trace-collect/",
    "skills/test-frameworks/": "skills/dotnet-test-runner/",
    "skills/exp-dotnet-test-frameworks/": "skills/dotnet-test-runner/",
    "skills/mcp-csharp-test/": "skills/mcp/",
    "skills/libvlc/libvlc-skill.md": "skills/libvlc/",
    "agents/skills/code-testing-agent/unit-test-generation.prompt.md": "skills/test-authoring/",
    "skills/code-testing-agent/unit-test-generation.prompt.md": "skills/test-authoring/",
}

PLACEHOLDERS = {
    "page_title": "PAGE_TITLE_PLACEHOLDER",
    "page_description": "PAGE_DESCRIPTION_PLACEHOLDER",
    "page_keywords": "PAGE_KEYWORDS_PLACEHOLDER",
    "canonical_url": "CANONICAL_URL_PLACEHOLDER",
    "og_type": "OG_TYPE_PLACEHOLDER",
    "social_image": "SOCIAL_IMAGE_URL_PLACEHOLDER",
    "page_json_ld": "PAGE_JSON_LD_PLACEHOLDER",
    "page_extra_head": "PAGE_EXTRA_HEAD_PLACEHOLDER",
    "body_class": "BODY_CLASS_PLACEHOLDER",
    "root_prefix": "ROOT_PREFIX_PLACEHOLDER",
    "root_href": "ROOT_HREF_PLACEHOLDER",
    "primary_nav": "PRIMARY_NAV_PLACEHOLDER",
    "footer_browse": "FOOTER_BROWSE_PLACEHOLDER",
    "asset_version": "ASSET_VERSION_PLACEHOLDER",
    "site_url": "SITE_URL_PLACEHOLDER",
    "release_tag": "RELEASE_TAG_PLACEHOLDER",
    "release_url": "RELEASE_URL_PLACEHOLDER",
    "page_main_content": "PAGE_MAIN_CONTENT_PLACEHOLDER",
    "page_data": "PAGE_DATA_PLACEHOLDER",
    "copyright": "COPYRIGHT_YEAR_RANGE_PLACEHOLDER",
}

COLLECTION_DESCRIPTIONS = {
    ".NET Foundations": "Core .NET language, SDK, project setup, and platform guidance for modern applications.",
    ".NET Quality": "Primary .NET analyzers, formatting, and code-quality guidance without frontend tooling noise.",
    "MSBuild": "Build graphs, binlogs, modernization, and MSBuild-specific diagnostics for .NET solutions.",
    "NuGet & Publishing": "Package management, publishing, CPM, and trusted release flows for .NET packages.",
    "Templates & Scaffolding": "Template discovery, authoring, and scaffolding flows for new .NET projects.",
    "Diagnostics & Metrics": "Performance, crash analysis, static analysis, and observability signals for production .NET code.",
    "Web": "ASP.NET Core, Blazor, APIs, gRPC, SignalR, and other browser-facing or service-hosted .NET surfaces.",
    "Aspire": "Aspire-specific orchestration, AppHost, and distributed app composition guidance.",
    "Azure Functions": "Azure Functions hosting, worker-model choice, and serverless execution guidance for .NET.",
    "Background Workers": "Long-running background services, daemons, and Generic Host worker patterns.",
    "Mobile & Device": "MAUI, device-specific tooling, and mobile runtime guidance separated from desktop and web.",
    "XR & Spatial": "Mixed reality and spatial-computing guidance that does not belong inside AI or generic UI buckets.",
    "Desktop & UI": "Desktop frameworks, rich-client UI patterns, MVVM, and media-oriented application surfaces.",
    "Frontend Quality": "Linting and browser-side quality tooling that stays separate from .NET analyzers.",
    "Testing": "Mainstream .NET test frameworks, execution, and test-quality guidance for everyday delivery work.",
    "Testing Research": "Experimental, mutation, and research-oriented test analysis outside the default testing baseline.",
    "Architecture": "Architecture, visualization, and boundary design guidance for larger .NET systems.",
    "Governance & Delivery": "Code review, delivery workflow, governance, and repo-wide engineering process guidance.",
    "Data": "Persistence, data access, ingestion, and storage-oriented .NET guidance.",
    "AI & Agents": "Agent frameworks, AI composition, MCP, and provider abstractions for .NET applications.",
    "Distributed": "Distributed runtime patterns and Orleans-centered stateful .NET systems.",
    "Legacy": "Explicit legacy-only maintenance surfaces that should not leak into the default modern install path.",
    "Upgrades & Migration": "Runtime and test migration flows kept separate from active development bundles.",
}


def escape_html(text: str | None) -> str:
    """Escape HTML text safely."""
    return html.escape(text or "", quote=True)


def slugify(text: str) -> str:
    """Create stable URL slugs for pages."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "item"


def normalize_site_url(raw_url: str) -> str:
    """Normalize the configured public site URL."""
    return raw_url.rstrip("/") + "/"


def relative_root_prefix(path: str) -> str:
    """Return the relative path prefix from a page path back to the site root."""
    if not path:
        return ""

    depth = len([segment for segment in path.strip("/").split("/") if segment])
    return "../" * depth


def load_navigation_manifest() -> dict:
    """Load the shared site/CLI navigation manifest."""
    with NAVIGATION_CONFIG_PATH.open("r", encoding="utf-8") as handle:
        manifest = json.load(handle)

    surfaces = manifest.get("surfaces", [])
    manifest["surfaces_by_id"] = {surface["id"]: surface for surface in surfaces}
    return manifest


def resolve_navigation_surface(manifest: dict, surface_id: str) -> dict:
    """Resolve one navigation surface definition from the shared manifest."""
    surface = manifest.get("surfaces_by_id", {}).get(surface_id)
    if surface is None:
        raise KeyError(f"Unknown navigation surface '{surface_id}'.")
    return surface


def navigation_href(surface: dict, root_prefix: str) -> str:
    """Resolve a site-relative href for one shared navigation surface."""
    href = surface.get("href", "")
    return (root_prefix or "./") if not href else f"{root_prefix}{href}"


def render_primary_navigation(manifest: dict, root_prefix: str) -> str:
    """Render the shared primary site navigation."""
    parts = []
    for surface_id in manifest.get("sitePrimary", []):
        surface = resolve_navigation_surface(manifest, surface_id)
        parts.append(
            f'<a href="{escape_html(navigation_href(surface, root_prefix))}" '
            f'class="nav-link nav-link-{escape_html(surface["id"])}">{escape_html(surface["label"])}</a>'
        )
    return "\n".join(parts)


def render_footer_browse_navigation(manifest: dict, root_prefix: str) -> str:
    """Render the footer browse links from the shared navigation manifest."""
    parts = []
    for surface_id in manifest.get("siteFooterBrowse", []):
        surface = resolve_navigation_surface(manifest, surface_id)
        parts.append(
            f'<li><a href="{escape_html(navigation_href(surface, root_prefix))}">{escape_html(surface["label"])}</a></li>'
        )
    return "\n".join(parts)


def build_absolute_url(site_url: str, path: str) -> str:
    """Build an absolute public URL for a generated page path."""
    return urljoin(site_url, path)


def normalize_page_path(path: str) -> str:
    """Normalize a generated public path."""
    normalized = path.strip("/")
    if not normalized:
        return ""
    if Path(normalized).suffix:
        return normalized
    return normalized + "/"


def add_redirect(redirects: dict[str, str], source_path: str, target_path: str) -> None:
    """Add a redirect if it does not point to itself."""
    source = normalize_page_path(source_path)
    target = normalize_page_path(target_path)
    if not source or source == target:
        return
    redirects[source] = target


def output_file_for(path: str) -> Path:
    """Resolve the output file for a page path."""
    if not path:
        return OUTPUT_DIR / "index.html"

    return OUTPUT_DIR / path / "index.html"


def output_file_for_redirect(path: str) -> Path:
    """Resolve the exact output file for a redirect source path."""
    normalized = path.strip("/")
    if not normalized:
        return OUTPUT_DIR / "index.html"

    redirect_path = Path(normalized)
    if redirect_path.suffix:
        return OUTPUT_DIR / redirect_path

    return OUTPUT_DIR / redirect_path / "index.html"


def render_copyright_year_range() -> str:
    """Render the footer copyright year span."""
    current_year = date.today().year
    if current_year <= COPYRIGHT_START_YEAR:
        return str(COPYRIGHT_START_YEAR)

    return f"{COPYRIGHT_START_YEAR}-{current_year}"


def resolve_release_version() -> str:
    """Resolve the current release version for the public site."""
    if os.environ.get("DOTNET_SKILLS_RELEASE_VERSION"):
        return os.environ["DOTNET_SKILLS_RELEASE_VERSION"]

    try:
        result = subprocess.run(
            ["git", "tag", "--list", "catalog-v*", "--sort=-v:refname"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=5,
        )
        if result.returncode == 0:
            latest_tag = next((line.strip() for line in result.stdout.splitlines() if line.strip()), "")
            if latest_tag.startswith("catalog-v"):
                return latest_tag.removeprefix("catalog-v")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    return "0.0.0"


def resolve_release_tag(release_version: str) -> str:
    """Resolve the current release tag for the public site."""
    return os.environ.get("DOTNET_SKILLS_RELEASE_TAG") or f"catalog-v{release_version}"


def resolve_release_url(release_tag: str) -> str:
    """Resolve the current release URL for the public site."""
    return (os.environ.get("DOTNET_SKILLS_RELEASE_URL") or f"{DEFAULT_RELEASES_URL}{release_tag}").strip()


def resolve_asset_version(release_tag: str) -> str:
    """Resolve a stable cache-busting token for site assets."""
    if release_tag:
        return release_tag

    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=5,
        )
        if result.returncode == 0:
            revision = result.stdout.strip()
            if revision:
                return revision
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    return date.today().isoformat()


def get_git_last_modified(paths: list[str]) -> str:
    """Get the latest git commit date for the given repository-relative paths."""
    valid_paths = [path for path in paths if path]
    if not valid_paths:
        return date.today().isoformat()

    try:
        result = subprocess.run(
            ["git", "log", "-1", "--date=short", "--format=%cd", "--", *valid_paths],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=8,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    return date.today().isoformat()


def parse_frontmatter_value(raw_value: str) -> object:
    """Parse a simple YAML scalar used by repository frontmatter."""
    value = raw_value.strip()
    if not value:
        return ""

    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]

    lowered = value.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False

    if re.fullmatch(r"-?\d+", value):
        return int(value)

    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [parse_frontmatter_value(part) for part in inner.split(",")]

    return value


def parse_frontmatter(frontmatter_text: str) -> dict:
    """Parse the small frontmatter subset used in SKILL.md and AGENT.md files."""
    metadata: dict[str, object] = {}
    current_list_key: str | None = None

    for raw_line in frontmatter_text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()

        if not stripped or stripped.startswith("#"):
            continue

        list_match = re.match(r"^\s*-\s+(.*)$", line)
        if list_match and current_list_key:
            list_value = metadata.setdefault(current_list_key, [])
            if isinstance(list_value, list):
                list_value.append(parse_frontmatter_value(list_match.group(1)))
            continue

        current_list_key = None
        key, separator, remainder = line.partition(":")
        if not separator:
            continue

        key = key.strip()
        if not key:
            continue

        value = remainder.strip()
        if value:
            metadata[key] = parse_frontmatter_value(value)
            continue

        metadata[key] = []
        current_list_key = key

    return metadata


def split_frontmatter(markdown_text: str) -> tuple[dict, str]:
    """Split YAML frontmatter from markdown content."""
    if not markdown_text.startswith("---\n"):
        return {}, markdown_text

    match = re.match(r"^---\n(.*?)\n---\n(.*)$", markdown_text, re.DOTALL)
    if not match:
        return {}, markdown_text

    metadata = parse_frontmatter(match.group(1))
    body = match.group(2)
    return metadata, body


def parse_markdown_sections(markdown_text: str) -> dict[str, list[str]]:
    """Parse second-level markdown sections into line arrays."""
    sections: dict[str, list[str]] = {}
    current: str | None = None

    for raw_line in markdown_text.splitlines():
        line = raw_line.rstrip()
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
            continue

        if current is not None:
            sections[current].append(line)

    return sections


INLINE_TOKEN_RE = re.compile(r"`([^`]+)`|\[([^\]]+)\]\(([^)]+)\)|\*\*([^*]+)\*\*")


def render_inline_markdown(text: str) -> str:
    """Render a narrow markdown inline subset to HTML."""
    chunks: list[str] = []
    last_index = 0

    for match in INLINE_TOKEN_RE.finditer(text):
        chunks.append(escape_html(text[last_index:match.start()]))

        if match.group(1):
            chunks.append(f"<code>{escape_html(match.group(1))}</code>")
        elif match.group(2) and match.group(3):
            chunks.append(
                f'<a href="{escape_html(match.group(3))}" target="_blank" rel="noopener noreferrer">'
                f"{escape_html(match.group(2))}</a>"
            )
        elif match.group(4):
            chunks.append(f"<strong>{escape_html(match.group(4))}</strong>")

        last_index = match.end()

    chunks.append(escape_html(text[last_index:]))
    return "".join(chunks)


def render_markdown_lines(lines: list[str]) -> str:
    """Render a limited markdown subset for SKILL.md and AGENT.md sections."""
    output: list[str] = []
    index = 0

    while index < len(lines):
        line = lines[index].rstrip()

        if not line.strip():
            index += 1
            continue

        if line.startswith("```"):
            language = escape_html(line[3:].strip())
            code_lines: list[str] = []
            index += 1
            while index < len(lines) and not lines[index].startswith("```"):
                code_lines.append(lines[index])
                index += 1
            output.append(
                f'<pre class="doc-code"><code class="{language}">{escape_html(chr(10).join(code_lines))}</code></pre>'
            )
            index += 1
            continue

        if line.startswith("### "):
            output.append(f"<h3>{render_inline_markdown(line[4:].strip())}</h3>")
            index += 1
            continue

        ordered_match = re.match(r"^\d+\.\s+(.*)$", line)
        if ordered_match:
            items: list[str] = []
            while index < len(lines):
                candidate = lines[index].rstrip()
                numbered = re.match(r"^\d+\.\s+(.*)$", candidate)
                if not numbered:
                    break
                items.append(numbered.group(1))
                index += 1
            output.append(
                "<ol>" + "".join(f"<li>{render_inline_markdown(item)}</li>" for item in items) + "</ol>"
            )
            continue

        if line.startswith("- "):
            items = []
            while index < len(lines) and lines[index].startswith("- "):
                items.append(lines[index][2:].rstrip())
                index += 1
            output.append(
                "<ul>" + "".join(f"<li>{render_inline_markdown(item)}</li>" for item in items) + "</ul>"
            )
            continue

        paragraph_lines = [line]
        index += 1
        while index < len(lines):
            candidate = lines[index].rstrip()
            if not candidate.strip():
                break
            if candidate.startswith(("## ", "### ", "- ", "```")) or re.match(r"^\d+\.\s+", candidate):
                break
            paragraph_lines.append(candidate)
            index += 1

        paragraph = " ".join(part.strip() for part in paragraph_lines)
        output.append(f"<p>{render_inline_markdown(paragraph)}</p>")

    return "\n".join(output)


def render_reference_links(lines: list[str]) -> str:
    """Render reference lists as link-rich HTML when possible."""
    items: list[str] = []
    for raw_line in lines:
        line = raw_line.strip()
        if not line or not line.startswith("- "):
            continue
        items.append(f"<li>{render_inline_markdown(line[2:])}</li>")

    if not items:
        return render_markdown_lines(lines)

    return '<div class="doc-link-list"><ul>' + "".join(items) + "</ul></div>"


def trim_text(value: str, limit: int) -> str:
    """Trim text for card summaries without cutting words harshly."""
    if len(value) <= limit:
        return value

    truncated = value[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.;:")
    return truncated + "…"


def preview_text(value: str, limit: int = 180) -> str:
    """Create a calmer card preview without dumping full descriptions into list pages."""
    first_sentence = re.split(r"(?<=[.!?])\s+", value.strip(), maxsplit=1)[0].strip()
    if first_sentence and len(first_sentence) <= limit:
        return first_sentence

    return trim_text(value.strip(), limit)


def dedupe_strings(values: list[str]) -> list[str]:
    """Preserve order while removing duplicates."""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen and value:
            seen.add(value)
            result.append(value)
    return result


def read_text(path: Path) -> str:
    """Read a UTF-8 text file."""
    return path.read_text(encoding="utf-8")


def referenced_repositories(skill_dir: Path) -> list[str]:
    """Expose explicit project URLs in skill Markdown without modifying upstream content."""
    repositories: dict[str, str] = {}
    documents = [skill_dir / "SKILL.md", *sorted((skill_dir / "references").rglob("*.md"))]
    for document in documents:
        for match in re.finditer(r'https?://[^\s<>\[\]()\x60"\x27]+', read_text(document)):
            parsed = urlparse(html.unescape(match.group(0)).rstrip(".,;:!?"))
            host = (parsed.hostname or "").lower()
            parts = parsed.path.strip("/").split("/")
            if host == "raw.githubusercontent.com":
                host = "github.com"
            if host not in {"github.com", "gitlab.com", "bitbucket.org", "codeberg.org"} or len(parts) < 2:
                continue
            if host == "github.com" and parts[0].lower() in {
                "topics", "orgs", "organizations", "users", "settings", "login", "search", "marketplace", "features", "sponsors",
            }:
                continue
            if host == "gitlab.com":
                if "-" in parts:
                    parts = parts[:parts.index("-")]
            else:
                parts = parts[:2]
            if len(parts) < 2 or any(not re.fullmatch(r"[\w.-]+", part) for part in parts):
                continue
            parts[-1] = parts[-1].removesuffix(".git")
            repository = f"https://{host}/{'/'.join(parts)}"
            if repository.lower() != GITHUB_REPOSITORY_URL.lower():
                repositories.setdefault(repository.lower(), repository)
    return list(repositories.values())


def load_skill_documents(skills: list[dict], site_url: str) -> list[dict]:
    """Enrich skills with content extracted from their markdown source."""
    enriched: list[dict] = []

    for skill in skills:
        skill_slug = skill["name"]
        skill_short_name = skill_slug
        skill_path = REPO_ROOT / skill["path"] / "SKILL.md"
        raw_markdown = read_text(skill_path)
        _, body = split_frontmatter(raw_markdown)
        sections = parse_markdown_sections(body)
        collection_slug = slugify(skill["stack"])
        detail_path = f"skills/{skill_slug}/"
        source_url = f"{GITHUB_REPOSITORY_URL}/tree/main/{skill['path']}"

        enriched.append(
            {
                **skill,
                "slug": skill_slug,
                "short_name": skill_short_name,
                "collection_slug": collection_slug,
                "detail_path": detail_path,
                "detail_url": build_absolute_url(site_url, detail_path),
                "source_url": source_url,
                "source_file": f"{skill['path']}/SKILL.md",
                "repository_url": str(skill.get("links", {}).get("repository", "")),
                "referenced_repositories": referenced_repositories(skill_path.parent),
                "docs_url": str(skill.get("links", {}).get("docs", "")),
                "nuget_url": str(skill.get("links", {}).get("nuget", "")),
                "sections": sections,
                "lastmod": get_git_last_modified([f"{skill['path']}/SKILL.md", skill["path"]]),
            }
        )

    return enriched


def load_agent_documents(agents: list[dict], site_url: str) -> list[dict]:
    """Enrich agents with parsed markdown content and URLs."""
    enriched: list[dict] = []

    for agent in agents:
        agent_slug = agent["name"]
        agent_path = REPO_ROOT / agent["path"] / "AGENT.md"
        raw_markdown = read_text(agent_path)
        _, body = split_frontmatter(raw_markdown)
        sections = parse_markdown_sections(body)
        detail_path = f"agents/{agent_slug}/"
        source_url = f"{GITHUB_REPOSITORY_URL}/tree/main/{agent['path']}"

        enriched.append(
            {
                **agent,
                "slug": agent_slug,
                "short_name": agent_slug.replace("dotnet-", ""),
                "detail_path": detail_path,
                "detail_url": build_absolute_url(site_url, detail_path),
                "source_url": source_url,
                "source_file": f"{agent['path']}/AGENT.md",
                "repository_url": str(agent.get("links", {}).get("repository", "")),
                "docs_url": str(agent.get("links", {}).get("docs", "")),
                "nuget_url": str(agent.get("links", {}).get("nuget", "")),
                "sections": sections,
                "lastmod": get_git_last_modified([f"{agent['path']}/AGENT.md", agent["path"]]),
            }
        )

    return enriched


def load_bundle_documents(bundles: list[dict], skills_by_name: dict[str, dict], site_url: str) -> list[dict]:
    """Enrich bundles with linked skill data and generated URLs."""
    enriched: list[dict] = []

    for bundle in bundles:
        bundle_name = bundle["name"]
        raw_skill_names = bundle.get("skills", [])
        missing_skills = [skill_name for skill_name in raw_skill_names if skill_name not in skills_by_name]
        if missing_skills:
            raise ValueError(
                f"Bundle {bundle_name} references unknown skills: {', '.join(sorted(missing_skills))}"
            )

        linked_skills = [skills_by_name[skill_name] for skill_name in raw_skill_names]
        detail_path = f"bundles/{bundle_name}/"
        kind = bundle.get("kind", "curated")
        token_count = sum(int(skill.get("tokenCount", 0)) for skill in linked_skills)
        stack_labels = dedupe_strings(skill.get("stack", "") for skill in linked_skills)
        lane_labels = dedupe_strings(skill.get("lane", "") for skill in linked_skills)

        enriched.append(
            {
                **bundle,
                "slug": bundle_name,
                "short_name": bundle_name,
                "kind": kind,
                "kind_label": kind.replace("-", " ").title(),
                "source_category_slug": "",
                "detail_path": detail_path,
                "detail_url": build_absolute_url(site_url, detail_path),
                "skill_names": raw_skill_names,
                "skills": linked_skills,
                "tokenCount": token_count,
                "stackLabels": stack_labels,
                "laneLabels": lane_labels,
                "install_command": f"dotnet skills install bundle {bundle_name}",
                "lastmod": get_git_last_modified(
                    [skill["source_file"] for skill in linked_skills]
                    + ["scripts/generate_catalog.py", "scripts/generate_pages.py"]
                ),
            }
        )

    return enriched


def parse_credits_from_readme() -> list[dict]:
    """Parse the README credits section into structured tables."""
    readme_text = read_text(README_PATH)
    match = re.search(r"^## Credits\n(.*)$", readme_text, re.DOTALL | re.MULTILINE)
    if not match:
        return []

    credits_text = match.group(1)
    blocks: list[dict] = []
    current_title = ""
    current_rows: list[list[str]] = []

    for line in credits_text.splitlines():
        if line.startswith("### "):
            if current_title and current_rows:
                blocks.append({"title": current_title, "rows": current_rows})
            current_title = line[4:].strip()
            current_rows = []
            continue

        if line.startswith("|") and not line.startswith("|---"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) == 3 and cells[0] != "Tool/Library":
                current_rows.append(cells)

    if current_title and current_rows:
        blocks.append({"title": current_title, "rows": current_rows})

    return blocks


def render_breadcrumb(items: list[tuple[str, str | None]]) -> str:
    """Render breadcrumb navigation."""
    parts: list[str] = ['<nav class="breadcrumb" aria-label="Breadcrumb">']
    for index, (label, href) in enumerate(items):
        if href:
            parts.append(f'<a href="{escape_html(href)}">{escape_html(label)}</a>')
        else:
            parts.append(f'<span>{escape_html(label)}</span>')
        if index < len(items) - 1:
            parts.append("<span>/</span>")
    parts.append("</nav>")
    return "".join(parts)


def render_metric_card(value: str, label: str) -> str:
    """Render a metric card."""
    return (
        '<div class="metric-card">'
        f'<div class="metric-value">{escape_html(value)}</div>'
        f'<div class="metric-label">{escape_html(label)}</div>'
        "</div>"
    )


def render_button(label: str, href: str, variant: str = "ghost", external: bool = False) -> str:
    """Render a CTA button link."""
    attrs = ' target="_blank" rel="noopener noreferrer"' if external else ""
    return f'<a class="button button-{variant}" href="{escape_html(href)}"{attrs}>{escape_html(label)}</a>'


def render_external_pill_links(links: list[tuple[str, str]]) -> str:
    """Render a row of external pill links."""
    if not links:
        return ""

    html_links = "".join(
        f'<a class="pill-link" href="{escape_html(href)}" target="_blank" rel="noopener noreferrer">{escape_html(label)}</a>'
        for label, href in links
    )
    return f'<div class="sidebar-links">{html_links}</div>'


def build_upstream_links(item: dict) -> list[tuple[str, str]]:
    """Keep manifest links first, then expose deduplicated explicit repository references."""
    links = item.get("links", {})
    if not isinstance(links, dict):
        return []

    ordered_links: list[tuple[str, str]] = []
    if links.get("repository"):
        ordered_links.append(("Repository", str(links["repository"])))
    if links.get("docs"):
        ordered_links.append(("Docs", str(links["docs"])))
    if links.get("nuget"):
        ordered_links.append(("NuGet", str(links["nuget"])))
    seen = {url.rstrip("/").removesuffix(".git").lower() for _, url in ordered_links}
    for repository in item.get("referenced_repositories", []):
        identity = repository.rstrip("/").removesuffix(".git").lower()
        if identity not in seen:
            ordered_links.append((f"Repository: {urlparse(repository).path.strip('/')}", repository))
            seen.add(identity)
    return ordered_links


def render_upstream_sidebar(item: dict, label: str = "Upstream") -> str:
    """Render a sidebar card for upstream package links."""
    links = build_upstream_links(item)
    if not links:
        return ""

    return f"""
          <div class="sidebar-card">
            <div class="detail-card-label">{escape_html(label)}</div>
            {render_external_pill_links(links)}
          </div>
    """.strip()


def render_nuget_sidebar(skill: dict) -> str:
    """Render a sidebar card showing NuGet packages that trigger this skill."""
    packages = skill.get("packages", [])
    prefix = skill.get("package_prefix", "")
    if not packages and not prefix:
        return ""
    items = []
    if prefix:
        items.append(f'<span class="chip nuget-chip nuget-prefix">{escape_html(prefix.rstrip("."))}.*</span>')
    for pkg in packages:
        items.append(f'<span class="chip nuget-chip">{escape_html(pkg)}</span>')
    return f"""
          <div class="sidebar-card">
            <div class="detail-card-label">NuGet packages</div>
            <p class="nuget-sidebar-hint">Auto-detected from .csproj</p>
            <div class="nuget-sidebar-list">{"".join(items)}</div>
          </div>
    """.strip()


def render_nuget_pills(skill: dict) -> str:
    """Render NuGet package pills for a skill card or detail page."""
    return render_nuget_signal_list(skill, package_limit=3)


def render_nuget_signal_list(skill: dict, package_limit: int | None = None) -> str:
    """Render NuGet package and prefix chips for a skill."""
    packages = skill.get("packages", [])
    prefix = skill.get("package_prefix", "")
    if not packages and not prefix:
        return ""
    pills = []
    if prefix:
        pills.append(f'<span class="chip nuget-chip nuget-prefix">{escape_html(prefix.rstrip("."))}.*</span>')
    visible_packages = packages if package_limit is None else packages[:package_limit]
    for pkg in visible_packages:
        pills.append(f'<span class="chip nuget-chip">{escape_html(pkg)}</span>')
    overflow = 0 if package_limit is None else max(0, len(packages) - package_limit)
    if overflow:
        pills.append(f'<span class="chip nuget-chip nuget-more">+{overflow}</span>')
    return f'<div class="nuget-row">{"".join(pills)}</div>'


def render_skill_card(skill: dict, root_prefix: str, quick_view: bool = True) -> str:
    """Render a skill card with type indicator and gradient glow border."""
    detail_href = f"{root_prefix}{skill['detail_path']}"
    collection_href = f"{root_prefix}collections/{skill['collection_slug']}/"
    install_command = f"dotnet skills install {skill['short_name']}"
    summary = preview_text(skill["description"])
    skill_type = skill.get("type", "Platform")
    type_class = f"card-type-{skill_type.lower()}"
    filter_text = " ".join(
        dedupe_strings(
            [
                skill["title"],
                skill["name"],
                skill["description"],
                skill["stack"],
                skill.get("lane", ""),
                skill_type,
                skill.get("compatibility", ""),
                *skill.get("packages", []),
                skill.get("package_prefix", ""),
            ]
        )
    )
    nuget_pills = render_nuget_pills(skill)
    token_count = int(skill.get("tokenCount", 0))
    repository_url = skill.get("repository_url", "")
    repository_link = (
        f'<a class="card-inline-link card-source-link" href="{escape_html(repository_url)}" target="_blank" rel="noopener noreferrer">Project repository ↗</a>'
        if repository_url else ""
    )
    return f"""
      <article class="directory-card skill-card {type_class} is-clickable js-filter-card" data-collection="{escape_html(skill['stack'])}" data-type="{escape_html(skill_type)}" data-filtertext="{escape_html(filter_text)}" data-card-href="{escape_html(detail_href)}" tabindex="0" role="link" aria-label="Open {escape_html(skill['title'])} skill">
        <div class="card-head">
          <div class="card-head-top">
            <h3><a href="{escape_html(detail_href)}">{escape_html(skill['title'])}</a></h3>
            <a class="card-detail-link" href="{escape_html(detail_href)}">Details →</a>
          </div>
          <div class="card-tags">
            <span class="card-tag card-tag-type">{escape_html(skill_type)}</span>
            <a class="card-tag card-tag-category" href="{escape_html(collection_href)}">{escape_html(skill['stack'])}</a>
            <span class="card-tag card-tag-type">{token_count:,} tokens</span>
          </div>
        </div>
        <p class="card-summary">{escape_html(summary)}</p>
        {nuget_pills}
        <div class="card-footer">
          {'<div class="card-actions-inline card-project-links">' + repository_link + '</div>' if repository_link else ''}
          <div class="card-cmd-row">
            <code class="card-cmd">{escape_html(install_command)}</code>
            <button type="button" class="card-copy-btn" data-copy="{escape_html(install_command)}" aria-label="Copy command">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
            </button>
          </div>
        </div>
      </article>
    """.strip()


def render_agent_card(agent: dict, root_prefix: str, linked_skills: dict[str, dict]) -> str:
    """Render an orchestration agent card."""
    detail_href = f"{root_prefix}{agent['detail_path']}"
    install_command = f"agents install {agent['short_name']}"
    alternate_install_command = f"dotnet agents install {agent['short_name']}"
    summary = preview_text(agent["description"], limit=150)
    related_skill_chips = []
    visible_linked_skills = agent.get("skills", [])[:2]
    for skill_name in visible_linked_skills:
        skill = linked_skills.get(skill_name)
        if not skill:
            continue
        related_skill_chips.append(
            f'<a class="chip agent-skill-chip" href="{escape_html(root_prefix + skill["detail_path"])}">{escape_html(skill["short_name"])}</a>'
        )
    hidden_linked_skills = max(0, len(agent.get("skills", [])) - len(visible_linked_skills))
    if hidden_linked_skills:
        related_skill_chips.append(
            f'<span class="chip agent-skill-chip agent-skill-chip-more">+{hidden_linked_skills} more</span>'
        )

    filter_text = " ".join(
        dedupe_strings(
            [
                agent["title"],
                agent["name"],
                agent["description"],
                *agent.get("skills", []),
            ]
        )
    )

    return f"""
      <article class="directory-card agent-card is-clickable js-filter-card" data-category="agents" data-filtertext="{escape_html(filter_text)}" data-card-href="{escape_html(detail_href)}" tabindex="0" role="link" aria-label="Open {escape_html(agent['title'])} agent">
        <div class="agent-card-meta">
          <div class="card-kicker">Orchestration agent</div>
          <span class="card-version">{len(agent.get("skills", []))} linked skills</span>
        </div>
        <h3><a href="{escape_html(detail_href)}">{escape_html(agent['title'])}</a></h3>
        <p class="card-summary">{escape_html(summary)}</p>
        <div class="agent-install-row">
          <span class="chip command-chip">{escape_html(install_command)}</span>
        </div>
        <p class="card-summary">Also works: <code>{escape_html(alternate_install_command)}</code></p>
        <div class="agent-links-block">
          <div class="card-kicker agent-links-label">Routes to</div>
          <div class="chip-row agent-chip-row">
            {"".join(related_skill_chips)}
          </div>
        </div>
        <div class="card-actions card-actions-inline">
          <a class="card-inline-link" href="{escape_html(detail_href)}">Open agent page<span class="card-inline-arrow"> →</span></a>
          <a class="card-inline-link card-source-link" href="{escape_html(agent['source_url'])}" target="_blank" rel="noopener noreferrer">Source</a>
        </div>
      </article>
    """.strip()


def render_category_card(category_name: str, category_info: dict, root_prefix: str) -> str:
    """Render a collection directory card."""
    detail_href = f"{root_prefix}collections/{category_info['slug']}/"
    sample_skills = ", ".join(skill["short_name"] for skill in category_info["skills"][:3])
    summary = preview_text(category_info["description"], limit=150)
    filter_text = " ".join(
        dedupe_strings(
            [
                category_name,
                category_info["description"],
                sample_skills,
                " ".join(skill["name"] for skill in category_info["skills"]),
            ]
        )
    )

    skill_count = len(category_info['skills'])
    return f"""
      <article class="directory-card category-card is-clickable js-filter-card" data-collection="collection" data-filtertext="{escape_html(filter_text)}" data-card-href="{escape_html(detail_href)}" tabindex="0" role="link" aria-label="Open {escape_html(category_name)} collection">
        <div class="card-top">
          <div>
            <h3><a href="{escape_html(detail_href)}">{escape_html(category_name)}</a></h3>
          </div>
          <span class="card-version">{skill_count}</span>
        </div>
        <p class="card-summary">{escape_html(summary)}</p>
        <div class="card-inline-link" aria-hidden="true">
          <span>Browse {skill_count} skills</span>
          <span class="card-inline-arrow">→</span>
        </div>
      </article>
    """.strip()


def render_bundle_card(bundle: dict, root_prefix: str) -> str:
    """Render a bundle directory card."""
    detail_href = f"{root_prefix}{bundle['detail_path']}"
    summary = preview_text(bundle["description"], limit=150)
    install_command = bundle["install_command"]
    token_count = int(bundle.get("tokenCount", 0))
    area_label = " / ".join(part for part in [bundle.get("stack", ""), bundle.get("lane", "")] if part)
    filter_text = " ".join(
        dedupe_strings(
            [
                bundle["title"],
                bundle["name"],
                bundle["description"],
                bundle["kind_label"],
                bundle.get("stack", ""),
                bundle.get("lane", ""),
                " ".join(bundle.get("stackLabels", [])),
                " ".join(bundle.get("laneLabels", [])),
                " ".join(skill["name"] for skill in bundle["skills"]),
            ]
        )
    )

    skill_count = len(bundle['skills'])
    return f"""
      <article class="directory-card bundle-card is-clickable js-filter-card" data-category="{escape_html(bundle['kind'])}" data-filtertext="{escape_html(filter_text)}" data-card-href="{escape_html(detail_href)}" tabindex="0" role="link" aria-label="Open {escape_html(bundle['title'])} bundle">
        <div class="card-head">
          <div class="bundle-meta">
            <span class="bundle-kind">{escape_html(bundle['kind_label'])}</span>
            <span class="bundle-count">{skill_count} skills</span>
            <span class="bundle-count">{token_count:,} tokens</span>
            {"<span class=\"bundle-count\">" + escape_html(area_label) + "</span>" if area_label else ""}
          </div>
          <h3><a href="{escape_html(detail_href)}">{escape_html(bundle['title'])}</a></h3>
        </div>
        <p class="card-summary">{escape_html(summary)}</p>
        <div class="card-footer">
          <div class="card-cmd-row">
            <code class="card-cmd">{escape_html(install_command)}</code>
            <button type="button" class="card-copy-btn" data-copy="{escape_html(install_command)}" aria-label="Copy command">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
            </button>
          </div>
        </div>
      </article>
    """.strip()


def ordered_collection_names(category_infos: dict[str, dict]) -> list[str]:
    """Render collection names in stable taxonomy order."""
    return sorted(
        category_infos,
        key=lambda name: (category_infos[name].get("order", len(category_infos)), name.casefold(), name),
    )


def render_filter_tabs(category_infos: dict[str, dict], current_category: str = "all") -> str:
    """Render collection filter tabs."""
    buttons = [
        f'<button class="filter-tab {"is-active" if current_category == "all" else ""}" type="button" data-filter="all">All skills</button>'
    ]

    for category_name in ordered_collection_names(category_infos):
        category_info = category_infos[category_name]
        is_active = current_category == category_name
        buttons.append(
            f'<button class="filter-tab {"is-active" if is_active else ""}" type="button" '
            f'data-filter="{escape_html(category_name)}">{escape_html(category_name)} '
            f'({len(category_info["skills"])})</button>'
        )

    return "".join(buttons)


def render_bundle_filter_tabs(current_kind: str = "all") -> str:
    """Render bundle-kind filter tabs."""
    options = [
        ("all", "All bundles"),
        ("stack", "By collection"),
        ("workflow", "By workflow"),
        ("curated", "Focused bundles"),
    ]
    return "".join(
        f'<button class="filter-tab {"is-active" if current_kind == value else ""}" type="button" data-filter="{value}">{label}</button>'
        for value, label in options
    )


def render_empty_state(message: str) -> str:
    """Render a reusable empty state block."""
    return f'<div class="empty-state is-hidden" id="listing-empty"><p>{escape_html(message)}</p></div>'


def render_panel_links(links: list[tuple[str, str]]) -> str:
    """Render a small row of panel links."""
    if not links:
        return ""

    html_links = "".join(
        f'<a class="pill-link" href="{escape_html(href)}">{escape_html(label)}</a>' for label, href in links
    )
    return f'<div class="section-links">{html_links}</div>'


def render_skill_listing_section(
    skills: list[dict],
    category_infos: dict[str, dict],
    root_prefix: str,
    title: str,
    description: str,
    *,
    include_tabs: bool,
    empty_message: str,
    show_controls: bool = True,
    show_index_link: bool = False,
) -> str:
    """Render a searchable skill directory section."""
    tabs_html = render_filter_tabs(category_infos) if include_tabs else ""
    cards_html = "\n".join(render_skill_card(skill, root_prefix) for skill in skills)
    section_links = render_panel_links([("Skill directory", f"{root_prefix}skills/")]) if show_index_link else ""

    toolbar_html = ""
    empty_state_html = ""
    if show_controls:
        toolbar_html = f"""
          <div class="listing-toolbar">
            <input class="search-input" id="search-input" type="search" placeholder="Search by name, collection, or topic" autocomplete="off">
            {'<div class="filter-tabs">' + tabs_html + '</div>' if tabs_html else ''}
          </div>
        """.strip()
        empty_state_html = render_empty_state(empty_message)

    return f"""
      <section class="section-stack">
        <div class="section-header">
          <div>
            <h2>{escape_html(title)}</h2>
            <p>{escape_html(description)}</p>
          </div>
          {section_links}
        </div>
        <div class="panel">
          {toolbar_html}
          <div class="directory-grid" id="listing-grid">
            {cards_html}
          </div>
          {empty_state_html}
        </div>
      </section>
    """.strip()


def render_agent_listing_section(
    agents: list[dict], root_prefix: str, linked_skills: dict[str, dict], *, show_index_link: bool = True
) -> str:
    """Render an agent directory section."""
    cards_html = "\n".join(render_agent_card(agent, root_prefix, linked_skills) for agent in agents)
    panel_links = render_panel_links([("See all agents", f"{root_prefix}agents/")]) if show_index_link else ""
    return f"""
      <section class="section-stack">
        <div class="section-header">
          <div>
            <h2>Orchestration agents</h2>
            <p>Top-level routing agents that sit above the skill catalog and hand work to the right .NET guidance.</p>
          </div>
          {panel_links}
        </div>
        <div class="directory-grid agent-grid">
          {cards_html}
        </div>
      </section>
    """.strip()


def render_category_listing_section(category_infos: dict[str, dict], root_prefix: str) -> str:
    """Render the collection directory section."""
    cards_html = "\n".join(
        render_category_card(category_name, category_infos[category_name], root_prefix)
        for category_name in ordered_collection_names(category_infos)
    )
    return f"""
      <section class="section-stack">
        <div class="section-header">
          <div>
            <h2>Browse the catalog by collection</h2>
            <p>Each collection has its own page with related skills, linked agents, and direct paths into the catalog.</p>
          </div>
          {render_panel_links([("Collection hub", f"{root_prefix}collections/"), ("Skill directory", f"{root_prefix}skills/")])}
        </div>
        <div class="directory-grid bundle-directory-grid">
          {cards_html}
        </div>
      </section>
    """.strip()


def render_bundle_listing_section(
    bundles: list[dict],
    root_prefix: str,
    title: str,
    description: str,
    include_tabs: bool,
    empty_message: str,
    show_index_link: bool = True,
) -> str:
    """Render a bundle directory section."""
    if not bundles:
        return ""

    cards_html = "\n".join(render_bundle_card(bundle, root_prefix) for bundle in bundles)
    tabs_html = render_bundle_filter_tabs() if include_tabs else ""
    links = [("Bundles", f"{root_prefix}bundles/")] if show_index_link else []

    toolbar_html = ""
    empty_state_html = ""
    if include_tabs:
        toolbar_html = f"""
        <div class="listing-toolbar">
          <input class="search-input" id="search-input" type="search" placeholder="Search bundles by name, collection, workflow, or included skill" autocomplete="off">
          <div class="filter-tabs">
            {tabs_html}
          </div>
        </div>
        """.strip()
        empty_state_html = render_empty_state(empty_message)

    return f"""
      <section class="section-stack">
        <div class="section-header">
          <div>
            <h2>{escape_html(title)}</h2>
            <p>{escape_html(description)}</p>
          </div>
          {render_panel_links(links)}
        </div>
        {toolbar_html}
        {empty_state_html}
        <div class="directory-grid bundle-directory-grid">
          {cards_html}
        </div>
      </section>
    """.strip()


def render_quickstart_panel() -> str:
    """Render the home-page quickstart as a dark terminal-style panel."""
    steps = [
        ("Install", "dotnet tool install --global dotnet-skills", "Get the CLI onto your machine"),
        ("Open", "dotnet skills", "Launch the interactive collection/lane control center"),
        ("Detect", "dotnet skills install --auto", "Scan .csproj and match NuGet packages"),
        ("Bundle", "dotnet skills install bundle quality", "Install a focused multi-skill bundle"),
        ("Measure", "dotnet skills catalog tokens --catalog-root .", "Export per-skill token counts"),
    ]
    items = []
    for index, (label, command, hint) in enumerate(steps):
        active_class = "is-first" if index == 0 else ""
        items.append(
            f"""
              <div class="qs-row {active_class}">
                <div class="qs-index">{index + 1}</div>
                <div class="qs-content">
                  <span class="qs-label">{escape_html(label)}</span>
                  <code class="qs-cmd">{escape_html(command)}</code>
                  <button type="button" class="qs-copy" data-copy="{escape_html(command)}" aria-label="Copy command">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
                  </button>
                </div>
                <span class="qs-hint">{escape_html(hint)}</span>
              </div>
            """.strip()
        )

    return f"""
      <section class="section-stack">
        <div class="section-header">
          <div>
            <h2>Quick start</h2>
            <p>Five commands from zero to a fully skilled coding assistant.</p>
          </div>
          {render_panel_links([("NuGet package", NUGET_PACKAGE_URL), ("GitHub repository", GITHUB_REPOSITORY_URL)])}
        </div>
        <div class="qs-panel">
          <div class="qs-panel-header">
            <span class="qs-dot" style="background:#ff5f57"></span>
            <span class="qs-dot" style="background:#febc2e"></span>
            <span class="qs-dot" style="background:#28c840"></span>
            <span class="qs-panel-title">terminal</span>
          </div>
          <div class="qs-panel-body">
            {"".join(items)}
          </div>
        </div>
      </section>
    """.strip()


def render_surface_distinction_section(
    root_prefix: str,
    collection_count: int,
    bundle_count: int,
    *,
    active_surface: str | None = None,
) -> str:
    """Render the public explanation for collections vs bundles."""
    collection_button = render_button(
        "Browse collections",
        f"{root_prefix}collections/",
        "primary" if active_surface == "collections" else "ghost",
    )
    bundle_button = render_button(
        "Browse bundles",
        f"{root_prefix}bundles/",
        "primary" if active_surface == "bundles" else "ghost",
    )
    collection_active_tag = '<span class="tag tag-accent">Current page</span>' if active_surface == "collections" else ""
    bundle_active_tag = '<span class="tag tag-accent">Current page</span>' if active_surface == "bundles" else ""

    return f"""
      <section class="section-stack">
        <div class="section-header">
          <div>
            <h2>Collections browse. Bundles install.</h2>
            <p>Collections are the catalog taxonomy. Bundles are one-command grouped installs built from that taxonomy. They should stay aligned, but they are not the same surface.</p>
          </div>
        </div>
        <div class="panel-grid">
          <div class="panel surface-panel {"is-active" if active_surface == "collections" else ""}">
            <div class="card-kicker">Browse surface</div>
            <h3>Collections</h3>
            <div class="meta-row">
              <span class="tag">{collection_count} collections</span>
              <span class="tag">Collection -&gt; Lane -&gt; Skill</span>
              {collection_active_tag}
            </div>
            <p>Use collections to navigate the taxonomy, compare related skills and agents, and understand an area before you choose an install flow.</p>
            <p><strong>Best when:</strong> you want discovery, lane context, and drilldowns rather than one grouped install command.</p>
            <div class="card-actions-inline">
              {collection_button}
            </div>
          </div>
          <div class="panel surface-panel {"is-active" if active_surface == "bundles" else ""}">
            <div class="card-kicker">Install surface</div>
            <h3>Bundles</h3>
            <div class="meta-row">
              <span class="tag">{bundle_count} bundles</span>
              <span class="tag">One command per preset</span>
              {bundle_active_tag}
            </div>
            <p>Use bundles when you already know the direction and want one <code>dotnet skills install bundle ...</code> command to install a focused multi-skill set.</p>
            <p><strong>Best when:</strong> you want a ready-made grouped install instead of browsing the full taxonomy first.</p>
            <div class="card-actions-inline">
              {bundle_button}
            </div>
          </div>
        </div>
      </section>
    """.strip()


def render_support_panel(root_prefix: str) -> str:
    """Render a compact supported-platforms panel."""
    platforms = [
        ("Agent Skills", "AS", "Portable `.agents` roots shared by compatible tools for project and personal installs."),
        ("Claude Code", "CC", "Native personal and project folders for skills and agents."),
        ("GitHub Copilot", "GH", "Repository-friendly skill layouts for team workflows and check-ins."),
        ("Gemini", "GM", "Consistent directory conventions for personal and repo-local installs."),
        ("Codex", "CX", "Native `.codex` roots plus auto-detect support in the CLI."),
        ("Junie", "JN", "JetBrains-native `.junie` roots for project and personal skill and agent installs."),
        ("Grok Build", "GB", "xAI-native `.grok` roots for project and personal skill and agent installs."),
    ]

    cards = []
    for name, mark, description in platforms:
        cards.append(
            f"""
              <div class="directory-card support-card">
                <div class="support-mark" aria-hidden="true">{escape_html(mark)}</div>
                <div class="card-kicker">Supported platform</div>
                <h3>{escape_html(name)}</h3>
                <p>{escape_html(description)}</p>
              </div>
            """.strip()
        )

    return f"""
      <section class="section-stack">
        <div class="section-header">
          <div>
            <h2>One catalog, multiple coding platforms</h2>
            <p>The same installable catalog lands in Claude Code, GitHub Copilot, Gemini, Codex, and Junie without inventing a different setup flow for each one. Looking for production AI engineering? Read about <a href="https://managed-code.com/blog-post/building-ai-agents-with-csharp-dotnet" target="_blank" rel="noopener noreferrer">building AI agents with .NET</a> or work with our <a href="https://managed-code.com/services/ai-agents" target="_blank" rel="noopener noreferrer">.NET AI agent development team</a>.</p>
          </div>
          {render_panel_links([("About the catalog", f"{root_prefix}about/")])}
        </div>
        <div class="panel-grid">
          {"".join(cards)}
        </div>
      </section>
    """.strip()


def render_featured_section(
    skills: list[dict],
    agents: list[dict],
    category_infos: dict[str, dict],
    root_prefix: str,
    linked_skills: dict[str, dict],
) -> str:
    """Render combined featured skills and agents section."""
    skill_cards = "\n".join(render_skill_card(skill, root_prefix) for skill in skills)
    agent_cards = "\n".join(render_agent_card(agent, root_prefix, linked_skills) for agent in agents)

    links = render_panel_links([("Skills", f"{root_prefix}skills/"), ("Agents", f"{root_prefix}agents/")])

    return f"""
      <section class="section-stack">
        <div class="section-header">
          <div>
            <h2>Featured</h2>
            <p>A selection of skills and orchestration agents from the catalog.</p>
          </div>
          {links}
        </div>
        <h3 class="featured-subheading">Skills</h3>
        <div class="directory-grid">
          {skill_cards}
        </div>
        <h3 class="featured-subheading">Agents</h3>
        <div class="agent-grid">
          {agent_cards}
        </div>
      </section>
    """.strip()


def render_home_page(
    skills: list[dict],
    bundles: list[dict],
    agents: list[dict],
    category_infos: dict[str, dict],
    release_tag: str,
    root_prefix: str,
) -> tuple[str, dict]:
    """Render the root landing page."""
    total_tokens = sum(int(skill.get("tokenCount", 0)) for skill in skills)
    stats = catalog_statistics(skills)
    hero = f"""
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">Open source</span>
          <span class="tag tag-accent">Curated for modern .NET</span>
          <a
            class="tag tag-accent"
            href="{escape_html(DEFAULT_NUGET_PACKAGE_URL)}"
            target="_blank"
            rel="noopener noreferrer"
            data-nuget-package-id="dotnet-skills">NuGet tool</a>
          <span class="tag">{escape_html(release_tag)}</span>
        </div>
        <h1 class="page-title">{len(skills)} skills for your <span class="accent">.NET coding assistant</span></h1>
        <p class="page-lead">One of the largest .NET-focused skill collections for AI coding assistants, with {stats['skills']} skills and explicit mappings for {stats['nuget_packages']} NuGet packages. Browse by collection, install a focused bundle, or find the guidance your project needs.</p>
        <form class="home-search" role="search" action="{root_prefix}skills/" method="get">
          <label for="search-input">Find a skill</label>
          <div class="home-search-row">
            <input class="search-input" id="search-input" name="q" type="search" placeholder="Search skills, NuGet packages, or topics" autocomplete="off" aria-controls="home-search-results">
            <button class="button button-primary" type="submit">Search</button>
          </div>
        </form>
        <div class="hero-actions">
          {render_button("Browse bundles", f"{root_prefix}bundles/", "primary")}
          {render_button("Browse collections", f"{root_prefix}collections/", "ghost")}
          {render_button("Read about the catalog", f"{root_prefix}about/", "ghost")}
        </div>
        <div class="metric-grid">
          {render_metric_card(str(len(skills)), "Skills")}
          {render_metric_card(str(len(bundles)), "Bundles")}
          {render_metric_card(f"{total_tokens:,}", "Skill tokens")}
          {render_metric_card(str(len(agents)), "Agents")}
          {render_metric_card(str(len(category_infos)), "Collections")}
          {render_metric_card(str(stats['nuget_packages']), "NuGet packages")}
        </div>
      </section>
    """

    featured_section = render_featured_section(skills[:6], agents[:3], category_infos, root_prefix, {skill["name"]: skill for skill in skills})
    search_results = f"""
      <section class="section-stack home-search-results" id="home-search-results" aria-labelledby="home-search-title" hidden>
        <div class="section-header">
          <div>
            <h2 id="home-search-title">Search results</h2>
            <p id="home-search-count" role="status"></p>
          </div>
          {render_panel_links([("All skills", f"{root_prefix}skills/")])}
        </div>
        <div class="directory-grid" id="listing-grid">
          {' '.join(render_skill_card(skill, root_prefix) for skill in skills)}
        </div>
        {render_empty_state("No skills match this search. Try a framework, package, or topic.")}
      </section>
    """

    sections = [
        hero,
        search_results,
        render_surface_distinction_section(root_prefix, len(category_infos), len(bundles)),
        render_quickstart_panel(),
        featured_section,
        render_bundle_listing_section(
            bundles[:6],
            root_prefix,
            "Install ready-made bundles",
            "Use bundles when you want one command to lay down a broader, already-grouped skill set.",
            include_tabs=False,
            empty_message="",
            show_index_link=True,
        ),
        render_category_listing_section(category_infos, root_prefix),
        render_support_panel(root_prefix),
    ]

    page_data = {
        "querySyncPath": "",
        "skills": build_skill_payload(skills, root_prefix),
    }
    return "\n".join(sections), page_data


def build_skill_payload(skills: list[dict], root_prefix: str) -> list[dict]:
    """Build lightweight payloads used by the front-end modal."""
    return [
        {
            "name": skill["name"],
            "title": skill["title"],
            "description": skill["description"],
            "version": skill["version"],
            "collection": skill["stack"],
            "type": skill.get("type", "Platform"),
            "compatibility": skill.get("compatibility", ""),
            "detailUrl": f"{root_prefix}{skill['detail_path']}",
            "sourceUrl": skill["source_url"],
            "repositoryUrl": skill.get("repository_url", ""),
            "docsUrl": skill.get("docs_url", ""),
            "nugetUrl": skill.get("nuget_url", ""),
            "upstreamLinks": [{"label": label, "url": url} for label, url in build_upstream_links(skill)],
            "tokenCount": skill.get("tokenCount", 0),
            "installCommand": f"dotnet skills install {skill['short_name']}",
        }
        for skill in skills
    ]


def build_category_infos(skills: list[dict], agents: list[dict]) -> dict[str, dict]:
    """Build per-collection metadata used across multiple pages."""
    infos: dict[str, dict] = {}
    stack_order = {name: index for index, name in enumerate(resolve_stack_order(skills))}
    for skill in skills:
        category_name = skill["stack"]
        category_info = infos.setdefault(
            category_name,
            {
                "slug": skill["collection_slug"],
                "description": COLLECTION_DESCRIPTIONS.get(category_name, f"{category_name} guidance for current .NET projects."),
                "skills": [],
                "related_agents": [],
                "lastmod_paths": [],
                "order": stack_order.get(category_name, len(stack_order)),
            },
        )
        category_info["skills"].append(skill)
        category_info["lastmod_paths"].append(skill["source_file"])

    for category_info in infos.values():
        category_skill_names = {skill["name"] for skill in category_info["skills"]}
        for agent in agents:
            if category_skill_names.intersection(agent.get("skills", [])):
                category_info["related_agents"].append(agent)

    return infos


def select_skill_sections(skill: dict) -> list[tuple[str, str]]:
    """Pick the most useful sections for a skill detail page."""
    priority = [
        "Trigger On",
        "Workflow",
        "Current Guidance",
        "Selection Rules",
        "Deliver",
        "Validate",
        "Anti-Patterns",
        "Documentation",
        "References",
        "Load References",
    ]
    rendered: list[tuple[str, str]] = []

    for section_name in priority:
        lines = skill["sections"].get(section_name)
        if not lines:
            continue
        renderer = render_reference_links if section_name in {"References", "Load References", "Documentation"} else render_markdown_lines
        rendered.append((section_name, renderer(lines)))

    return rendered


def select_agent_sections(agent: dict) -> list[tuple[str, str]]:
    """Pick the most useful sections for an agent detail page."""
    priority = [
        "Role",
        "Trigger On",
        "Workflow",
        "Skill Routing",
        "Deliver",
        "Boundaries",
    ]
    rendered: list[tuple[str, str]] = []

    for section_name in priority:
        lines = agent["sections"].get(section_name)
        if not lines:
            continue
        rendered.append((section_name, render_markdown_lines(lines)))

    return rendered


def render_skill_bridge_cta(from_skill: str = "") -> str:
    """Render the ServicesBridge component at the footer/end of every skill page."""
    skill_attr = f' data-from-skill="{escape_html(from_skill)}"' if from_skill else ""
    return f"""
          <section class="services-bridge" data-services-bridge{skill_attr}>
            <div class="services-bridge__content">
              <p class="services-bridge__text">These are the skills our senior team ships with. Want us to build your system? <a class="services-bridge__link" href="https://managed-code.com/services/ai-agents" target="_blank" rel="noopener noreferrer" data-cta="skills-bridge"{skill_attr}>Book a 15-min call.</a></p>
            </div>
          </section>
    """.strip()


def render_skill_detail_page(skill: dict, related_skills: list[dict], related_agents: list[dict], root_prefix: str) -> str:
    """Render a full skill page."""
    sections_html = "".join(
        f'<section><h2>{escape_html(title)}</h2>{content}</section>' for title, content in select_skill_sections(skill)
    )
    related_skill_cards = "\n".join(render_skill_card(candidate, root_prefix, quick_view=False) for candidate in related_skills[:3])
    related_agent_cards = "\n".join(
        render_agent_card(agent, root_prefix, {skill["name"]: skill for skill in related_skills + [skill]})
        for agent in related_agents[:2]
    )

    skill_type = skill.get("type", "Platform")

    return f"""
      {render_breadcrumb([("Home", root_prefix or "./"), ("Skills", f"{root_prefix}skills/"), (skill["title"], None)])}
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">{escape_html(skill_type)}</span>
          <a class="tag" href="{escape_html(root_prefix + 'collections/' + skill['collection_slug'] + '/')}">{escape_html(skill['stack'])}</a>
          <span class="tag tag-accent">v{escape_html(skill['version'])}</span>
        </div>
        <h1 class="page-title">{escape_html(skill['title'])}</h1>
        <p class="page-lead">{escape_html(skill['description'])}</p>
      </section>

      <div class="detail-layout">
        <div class="article-copy">
          {sections_html}
          {'<section><h2>Related skills</h2><div class="directory-grid">' + related_skill_cards + '</div></section>' if related_skill_cards else ''}
          {'<section><h2>Related agents</h2><div class="directory-grid">' + related_agent_cards + '</div></section>' if related_agent_cards else ''}
          {render_skill_bridge_cta(skill.get("name", ""))}
        </div>

        <aside class="sidebar-stack">
          <div class="sidebar-card">
            <div class="detail-card-label">Install command</div>
            <div class="command-row">
              <code>dotnet skills install {escape_html(skill['short_name'])}</code>
              <button type="button" class="button button-ghost" data-copy="dotnet skills install {escape_html(skill['short_name'])}">Copy</button>
            </div>
          </div>

          <div class="sidebar-card">
            <div class="detail-card-label">Compatibility</div>
            <p>{escape_html(skill.get('compatibility', 'Works with current .NET projects.'))}</p>
          </div>

          {render_nuget_sidebar(skill)}
          {render_upstream_sidebar(skill, "Project & reference links")}

          <div class="sidebar-card">
            <div class="detail-card-label">Explore next</div>
            <div class="sidebar-links">
              <a class="pill-link" href="{escape_html(root_prefix + 'skills/')}">All skills</a>
              <a class="pill-link" href="{escape_html(root_prefix + 'collections/' + skill['collection_slug'] + '/')}">{escape_html(skill['stack'])} collection</a>
              <a class="pill-link" href="{escape_html(skill['source_url'])}" target="_blank" rel="noopener noreferrer">Catalog source</a>
            </div>
          </div>
        </aside>
      </div>
    """.strip()


def render_agent_detail_page(agent: dict, linked_skills: list[dict], root_prefix: str) -> str:
    """Render a full orchestration agent page."""
    sections_html = "".join(
        f'<section><h2>{escape_html(title)}</h2>{content}</section>' for title, content in select_agent_sections(agent)
    )
    skill_cards = "\n".join(render_skill_card(skill, root_prefix, quick_view=False) for skill in linked_skills)

    return f"""
      {render_breadcrumb([("Home", root_prefix or "./"), ("Agents", f"{root_prefix}agents/"), (agent["title"], None)])}
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">Agent page</span>
          <span class="tag tag-accent">{len(linked_skills)} linked skills</span>
        </div>
        <h1 class="page-title">{escape_html(agent['title'])}</h1>
        <p class="page-lead">{escape_html(agent['description'])}</p>
      </section>

      <div class="detail-layout">
        <div class="article-copy">
          {sections_html}
          <section>
            <h2>Linked skills</h2>
            <div class="directory-grid">
              {skill_cards}
            </div>
          </section>
          {render_skill_bridge_cta(agent.get("name", ""))}
        </div>

        <aside class="sidebar-stack">
          <div class="sidebar-card">
            <div class="detail-card-label">Install command</div>
            <div class="command-row">
              <code>agents install {escape_html(agent['short_name'])}</code>
              <button type="button" class="button button-ghost" data-copy="agents install {escape_html(agent['short_name'])}">Copy</button>
            </div>
            <p class="card-summary">Alternate command: <code>dotnet agents install {escape_html(agent['short_name'])}</code></p>
          </div>

          {render_upstream_sidebar(agent, "Package links")}

          <div class="sidebar-card">
            <div class="detail-card-label">Source</div>
            <div class="sidebar-links">
              <a class="pill-link" href="{escape_html(agent['source_url'])}" target="_blank" rel="noopener noreferrer">Catalog source</a>
              <a class="pill-link" href="{escape_html(root_prefix + 'agents/')}">All agents</a>
            </div>
          </div>
        </aside>
      </div>
    """.strip()


def render_category_detail_page(category_name: str, category_info: dict, root_prefix: str) -> tuple[str, dict]:
    """Render a collection landing page."""
    hero = f"""
      {render_breadcrumb([("Home", root_prefix or "./"), ("Collections", f"{root_prefix}collections/"), (category_name, None)])}
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">Collection page</span>
          <span class="tag tag-accent">{len(category_info['skills'])} skills</span>
          <span class="tag">{len(category_info['related_agents'])} related agents</span>
        </div>
        <h1 class="page-title">{escape_html(category_name)} <span class="accent">.NET Skills</span></h1>
        <p class="page-lead">{escape_html(category_info['description'])}</p>
      </section>
    """

    related_agents_section = ""
    if category_info["related_agents"]:
        related_agents_section = render_agent_listing_section(
            category_info["related_agents"],
            root_prefix,
            {skill["name"]: skill for skill in category_info["skills"]},
        )

    body = "\n".join(
        [
            hero,
            related_agents_section,
            render_skill_listing_section(
                category_info["skills"],
                {category_name: category_info},
                root_prefix,
                f"{category_name} skills",
                f"Browse every catalog entry grouped under {category_name}. These cards link to dedicated skill pages and still support quick-view popups.",
                include_tabs=False,
                empty_message=f"No {category_name} skills match this search.",
            ),
        ]
    )

    page_data = {
        "querySyncPath": "",
        "skills": build_skill_payload(category_info["skills"], root_prefix),
    }
    return body, page_data


def render_categories_index_page(category_infos: dict[str, dict], bundle_count: int, root_prefix: str) -> str:
    """Render the collection hub page."""
    return f"""
      {render_breadcrumb([("Home", root_prefix or "./"), ("Collections", None)])}
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">Collection hub</span>
          <span class="tag tag-accent">{len(category_infos)} collections</span>
        </div>
        <h1 class="page-title">Browse the catalog by <span class="accent">collection</span></h1>
        <p class="page-lead">Collections are the browse taxonomy of the catalog. They group related lanes, skills, and agents so you can inspect an area before choosing any install surface.</p>
      </section>
      {render_surface_distinction_section(root_prefix, len(category_infos), bundle_count, active_surface="collections")}
      {render_category_listing_section(category_infos, root_prefix)}
    """.strip()


def render_skills_index_page(skills: list[dict], category_infos: dict[str, dict], root_prefix: str) -> tuple[str, dict]:
    """Render the dedicated skill directory page."""
    body = f"""
      {render_breadcrumb([("Home", root_prefix or "./"), ("Skills", None)])}
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">Skill directory</span>
          <span class="tag tag-accent">{len(skills)} skills</span>
        </div>
        <h1 class="page-title">Search every <span class="accent">.NET skill</span></h1>
        <p class="page-lead">This is the full skill directory, with search, collection filters, and a dedicated page for every skill. For architecture blueprints and production workflows, explore <a href="https://managed-code.com/blog-post/building-ai-agents-with-csharp-dotnet" target="_blank" rel="noopener noreferrer">building AI agents with .NET</a> or partner with our <a href="https://managed-code.com/services/ai-agents" target="_blank" rel="noopener noreferrer">.NET AI agent development team</a>.</p>
      </section>
      {render_skill_listing_section(
          skills,
          category_infos,
          root_prefix,
          "All skills",
          "Use collection filters or a direct search query to narrow the catalog. Every card links to a dedicated skill page.",
          include_tabs=True,
          empty_message="No skills match this search yet."
      )}
    """.strip()

    page_data = {
        "querySyncPath": "skills/",
        "skills": build_skill_payload(skills, root_prefix),
    }
    return body, page_data


def render_bundles_index_page(bundles: list[dict], collection_count: int, root_prefix: str) -> tuple[str, dict]:
    """Render the bundle directory page."""
    body = f"""
      {render_breadcrumb([("Home", root_prefix or "./"), ("Bundles", None)])}
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">Bundle directory</span>
          <span class="tag tag-accent">{len(bundles)} bundles</span>
        </div>
        <h1 class="page-title">Install grouped <span class="accent">bundles</span></h1>
        <p class="page-lead">Bundles are install presets, not browse taxonomy pages. Every bundle expands one command into a focused multi-skill install shaped by a collection or workflow.</p>
      </section>
      {render_surface_distinction_section(root_prefix, collection_count, len(bundles), active_surface="bundles")}
      {render_bundle_listing_section(
          bundles,
          root_prefix,
          "All bundles",
          "Search bundles, inspect the exact install command, and open the included skills when you want to inspect the underlying collection taxonomy.",
          include_tabs=True,
          empty_message="No bundles match this search yet.",
          show_index_link=False,
      )}
    """.strip()

    page_data = {
        "querySyncPath": "bundles/",
    }
    return body, page_data


def render_bundle_detail_page(bundle: dict, root_prefix: str) -> str:
    """Render a bundle detail page."""
    install_command = bundle["install_command"]
    token_count = int(bundle.get("tokenCount", 0))
    area_label = " / ".join(part for part in [bundle.get("stack", ""), bundle.get("lane", "")] if part)
    lane_preview = ", ".join(bundle.get("laneLabels", [])[:4])
    related_skill_cards = render_skill_listing_section(
        bundle["skills"],
        build_category_infos(bundle["skills"], []),
        root_prefix,
        "Included skills",
        "These are the exact skills installed by this bundle command.",
        include_tabs=False,
        empty_message="No skills are currently attached to this bundle.",
    )

    return f"""
      {render_breadcrumb([("Home", root_prefix or "./"), ("Bundles", f"{root_prefix}bundles/"), (bundle["title"], None)])}
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">{escape_html(bundle["kind_label"])}</span>
          <span class="tag tag-accent">{len(bundle["skills"])} skills</span>
          <span class="tag">{token_count:,} tokens</span>
        </div>
        <h1 class="page-title">{escape_html(bundle["title"])}</h1>
        <p class="page-lead">{escape_html(bundle["description"])}</p>
        <div class="hero-actions">
          {render_button("Browse all bundles", f"{root_prefix}bundles/", "ghost")}
          {render_button("See all skills", f"{root_prefix}skills/", "ghost")}
        </div>
      </section>

      <div class="detail-layout">
        <div class="article-copy">
          <section>
            <h2>Install command</h2>
            <p>Run this command when you want the bundle to install every linked skill in one pass.</p>
            <div class="command-row">
              <code>{escape_html(install_command)}</code>
              <button type="button" class="button button-ghost" data-copy="{escape_html(install_command)}">Copy</button>
            </div>
          </section>
          <section>
            <h2>What this bundle covers</h2>
            <p>{escape_html(bundle["description"])}</p>
          </section>
          {render_skill_bridge_cta(bundle.get("name", ""))}
        </div>
        <aside class="sidebar-stack">
          <div class="sidebar-card">
            <div class="detail-card-label">Bundle info</div>
            <div class="sidebar-links">
              <span class="pill-link">{escape_html(bundle["kind_label"])}</span>
              <span class="pill-link">{len(bundle["skills"])} skills</span>
              <span class="pill-link">{token_count:,} tokens</span>
              {"<span class=\"pill-link\">" + escape_html(area_label) + "</span>" if area_label else ""}
            </div>
          </div>
          <div class="sidebar-card">
            <div class="detail-card-label">Coverage</div>
            <div class="sidebar-links">
              {"<span class=\"pill-link\">" + escape_html(lane_preview) + "</span>" if lane_preview else "<span class=\"pill-link\">Focused lane set</span>"}
            </div>
          </div>
        </aside>
      </div>

      {related_skill_cards}
    """.strip()


def build_nuget_package_index(skills: list[dict]) -> list[dict]:
    """Build an inverted index: NuGet package/prefix → skill."""
    entries: list[dict] = []
    for skill in skills:
        if skill.get("package_ecosystem", "nuget") != "nuget":
            continue
        packages = skill.get("packages", [])
        prefix = skill.get("package_prefix", "")
        if prefix:
            entries.append({
                "nuget_id": f"{prefix.rstrip('.')}.*",
                "kind": "prefix",
                "skill": skill,
            })
        for pkg in packages:
            entries.append({
                "nuget_id": pkg,
                "kind": "exact",
                "skill": skill,
            })
    entries.sort(key=lambda e: e["nuget_id"].lower())
    return entries


def render_packages_index_page(skills: list[dict], root_prefix: str) -> tuple[str, dict]:
    """Render the NuGet packages directory page."""
    skills_with_packages = [
        skill
        for skill in skills
        if skill.get("package_ecosystem", "nuget") == "nuget" and (skill.get("packages") or skill.get("package_prefix"))
    ]
    skills_with_packages.sort(
        key=lambda skill: (
            (skill.get("packages") or [f"{skill.get('package_prefix', '').rstrip('.')}.*"])[0].lower(),
            skill["title"].lower(),
        )
    )
    package_signal_count = sum(
        len(skill.get("packages", [])) + (1 if skill.get("package_prefix") else 0)
        for skill in skills_with_packages
    )

    rows = []
    for skill in skills_with_packages:
        skill_href = f"{root_prefix}{skill['detail_path']}"
        filter_text = " ".join(
            dedupe_strings(
                [
                    skill["title"],
                    skill["short_name"],
                    skill["name"],
                    *skill.get("packages", []),
                    skill.get("package_prefix", ""),
                ]
            )
        )
        rows.append(
            f'<tr class="nuget-table-row js-filter-card" data-filtertext="{escape_html(filter_text)}">'
            f'<td class="nuget-table-id">{render_nuget_signal_list(skill)}</td>'
            f'<td class="nuget-table-skill"><a href="{escape_html(skill_href)}">{escape_html(skill["title"])}</a></td>'
            f'<td class="nuget-table-cmd"><code class="card-cmd">dotnet skills install {escape_html(skill["short_name"])}</code></td>'
            f'</tr>'
        )

    breadcrumb = render_breadcrumb([("Home", root_prefix or "./"), ("Packages", None)])
    rows_html = "\n".join(rows)

    body = f"""
      {breadcrumb}
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">NuGet package index</span>
          <span class="tag tag-accent">{len(skills_with_packages)} skills</span>
        </div>
        <h1 class="page-title">NuGet <span class="accent">packages</span></h1>
        <p class="page-lead">When <code>dotnet skills install --auto</code> scans your .csproj, it matches package names and prefixes to the right skill automatically. {len(skills_with_packages)} skills are linked to {package_signal_count} package names or prefixes.</p>
      </section>
      <section class="panel">
        <div class="section-header">
          <div><h2>Skills with NuGet entry points</h2><p>Search by NuGet package name or prefix to find the matching canonical skill.</p></div>
        </div>
        <div class="toolbar">
          <input class="search-input" id="search-input" type="search" placeholder="Search by NuGet package name..." autocomplete="off">
        </div>
        <div class="nuget-table-wrap">
          <table class="nuget-table">
            <thead>
              <tr>
                <th>NuGet packages / prefixes</th>
                <th>Skill</th>
                <th>Install command</th>
              </tr>
            </thead>
            <tbody id="listing-grid">
              {rows_html}
            </tbody>
          </table>
        </div>
      </section>
    """.strip()

    page_data: dict = {
        "querySyncPath": "packages/",
    }
    return body, page_data


def render_agents_index_page(agents: list[dict], skills: list[dict], root_prefix: str) -> str:
    """Render the orchestration agent hub page."""
    return f"""
      {render_breadcrumb([("Home", root_prefix or "./"), ("Agents", None)])}
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">Agent hub</span>
          <span class="tag tag-accent">{len(agents)} agents</span>
        </div>
        <h1 class="page-title">Orchestration agents for <span class="accent">broader .NET routing</span></h1>
        <p class="page-lead">Agent pages sit above individual skills and help route architecture, review, modernization, AI, data, and build work into the right detailed guidance. Explore our complete guide on <a href="https://managed-code.com/blog-post/building-ai-agents-with-csharp-dotnet" target="_blank" rel="noopener noreferrer">building AI agents with .NET</a> or collaborate with our <a href="https://managed-code.com/services/ai-agents" target="_blank" rel="noopener noreferrer">.NET AI agent development team</a>.</p>
      </section>
      {render_agent_listing_section(agents, root_prefix, {skill["name"]: skill for skill in skills}, show_index_link=False)}
    """.strip()


def render_credits_blocks(credits: list[dict]) -> str:
    """Render README credits as HTML tables."""
    blocks_html = []
    for block in credits:
        rows_html = "".join(
            "<tr>"
            f'<td data-label="Project">{render_inline_markdown(row[0])}</td>'
            f'<td data-label="Authors">{escape_html(row[1])}</td>'
            f'<td data-label="License">{escape_html(row[2])}</td>'
            "</tr>"
            for row in block["rows"]
        )
        blocks_html.append(
            f"""
              <div class="credits-block panel">
                <div class="section-header">
                  <div>
                    <h2>{escape_html(block['title'])}</h2>
                  </div>
                </div>
                <div class="credits-table-wrap">
                  <table class="credits-table">
                    <thead>
                      <tr>
                        <th>Project</th>
                        <th>Authors</th>
                        <th>License</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows_html}
                    </tbody>
                  </table>
                </div>
              </div>
            """.strip()
        )
    return "\n".join(blocks_html)


def render_about_page(
    skills: list[dict],
    bundles: list[dict],
    agents: list[dict],
    category_infos: dict[str, dict],
    credits: list[dict],
    release_tag: str,
    root_prefix: str,
) -> str:
    """Render the about page with credits and release context."""
    hero = f"""
      {render_breadcrumb([("Home", root_prefix or "./"), ("About", None)])}
      <section class="page-hero">
        <div class="eyebrow-row">
          <span class="eyebrow">About</span>
          <span class="tag tag-accent">{escape_html(release_tag)}</span>
        </div>
        <h1 class="page-title">About the <span class="accent">dotnet-skills</span> catalog</h1>
        <p class="page-lead">A structured .NET catalog, not a marketplace. The site is organized around collections, bundles, skill pages, agent pages, and project credits.</p>
        <div class="metric-grid">
          {render_metric_card(str(len(skills)), "Skills")}
          {render_metric_card(str(len(bundles)), "Bundles")}
          {render_metric_card(str(len(agents)), "Agents")}
          {render_metric_card(str(len(category_infos)), "Collections")}
          {render_metric_card("MIT", "License")}
        </div>
      </section>
    """

    overview = f"""
      <div class="detail-layout">
        <div class="article-copy">
          <section>
            <h2>What this catalog is for</h2>
            <p>dotnet-skills packages modern .NET knowledge into installable skills and routing agents that can be consumed by Claude Code, GitHub Copilot, Gemini, Codex, and Junie. The public site mirrors that structure with dedicated pages that are easier to browse, share, and revisit.</p>
          </section>
          <section>
            <h2>How updates land</h2>
            <p>The catalog is published through a unified release workflow that produces GitHub releases, NuGet packages, and GitHub Pages output together. Upstream-watch automation monitors official releases, docs, and vendir-managed upstream repositories so the catalog can be refreshed when major guidance changes land elsewhere.</p>
          </section>
          <section>
            <h2>How catalog packages are structured</h2>
            <p>The human-maintained source of truth is the scanned <code>catalog/&lt;type&gt;/&lt;package&gt;/</code> tree. Each package owns one package-level <code>manifest.json</code>, optional package assets such as icons, one or more skills under <code>skills/&lt;skill&gt;/SKILL.md</code> with required sibling <code>manifest.json</code> files, and optional repo-owned agents under <code>agents/&lt;agent&gt;/AGENT.md</code> with their own sibling manifests when needed. Some packages are repo-authored, while official upstream packages are vendir-managed under <code>external-sources/upstreams/</code> and normalized into the same shape through overrides-only configs in <code>external-sources/imports/</code>; the importer auto-discovers upstream plugins from vendored <code>plugin.json</code> files and standalone official skills from canonical <code>.agents/skills/*/SKILL.md</code> trees.</p>
          </section>
          <section>
            <h2>What belongs in manifest.json</h2>
            <p>Package manifests carry package-level metadata such as <code>links.repository</code>, <code>links.docs</code>, and <code>links.nuget</code>. Skill-specific metadata such as <code>version</code>, <code>category</code>, <code>packages</code>, and <code>package_prefix</code> belongs in the nearest sibling manifest next to that <code>SKILL.md</code>. <code>SKILL.md</code> should stay focused on routing, workflow, deliverables, and validation instead of duplicating catalog metadata.</p>
          </section>
          <section>
            <h2>Why there are multiple page types now</h2>
            <p>Home still carries the full catalog and quick-view modal. Bundle pages provide one-command multi-skill installs, collection pages mirror the CLI taxonomy, skill pages expose real content from <code>SKILL.md</code>, agent pages explain routing behavior, and this about page captures the project context and credits.</p>
          </section>
        </div>
        <aside class="sidebar-stack">
          <div class="sidebar-card">
            <div class="detail-card-label">Explore</div>
            <div class="sidebar-links">
              <a class="pill-link" href="{escape_html(root_prefix + 'bundles/')}">Bundles</a>
              <a class="pill-link" href="{escape_html(root_prefix + 'collections/')}">Collections</a>
              <a class="pill-link" href="{escape_html(root_prefix + 'skills/')}">Skills</a>
              <a class="pill-link" href="{escape_html(root_prefix + 'agents/')}">Agents</a>
              <a class="pill-link" href="{escape_html(MANAGEDCODE_WEBSITE_URL)}" target="_blank" rel="noopener noreferrer">ManagedCode</a>
              <a class="pill-link" href="{escape_html(GITHUB_REPOSITORY_URL)}" target="_blank" rel="noopener noreferrer">GitHub</a>
            </div>
          </div>
          <div class="sidebar-card">
            <div class="detail-card-label">Contribute</div>
            <p>Want your project credited or your library represented? Add or improve a catalog package, keep package metadata in <code>manifest.json</code>, and send a pull request against the catalog.</p>
            <div class="sidebar-links">
              <a class="pill-link" href="{escape_html(GITHUB_REPOSITORY_URL + '/blob/main/CONTRIBUTING.md')}" target="_blank" rel="noopener noreferrer">Contribution guide</a>
              <a class="pill-link" href="{escape_html(GITHUB_REPOSITORY_URL + '/issues/new/choose')}" target="_blank" rel="noopener noreferrer">Issue templates</a>
            </div>
          </div>
        </aside>
      </div>
    """

    return "\n".join([hero, overview, render_credits_blocks(credits)])


def build_breadcrumb_json_ld(site_url: str, items: list[tuple[str, str]]) -> dict:
    """Build schema.org breadcrumb structured data."""
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": index,
                "name": label,
                "item": url,
            }
            for index, (label, url) in enumerate(items, start=1)
        ],
    }


def build_common_json_ld_nodes(site_url: str) -> list[dict]:
    """Build shared schema nodes that detail pages reference."""
    return [
        {
            "@context": "https://schema.org",
            "@type": "WebSite",
            "@id": f"{site_url}#website",
            "url": site_url,
            "name": "dotnet-skills",
            "description": "Shared .NET skill catalog for modern coding platforms",
            "publisher": {"@id": f"{site_url}#organization"},
            "potentialAction": {
                "@type": "SearchAction",
                "target": f"{site_url}skills/?q={{search_term_string}}",
                "query-input": "required name=search_term_string",
            },
            "inLanguage": "en-US",
        },
        {
            "@context": "https://schema.org",
            "@type": "Organization",
            "@id": f"{site_url}#organization",
            "name": "ManagedCode",
            "url": MANAGEDCODE_WEBSITE_URL,
            "logo": f"{site_url}assets/logo.svg",
            "sameAs": ["https://github.com/managedcode"],
        },
        {
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "@id": f"{site_url}#cli",
            "name": "dotnet-skills",
            "applicationCategory": "DeveloperApplication",
            "operatingSystem": "Windows, macOS, Linux",
            "downloadUrl": NUGET_PACKAGE_URL,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
            "author": {"@id": f"{site_url}#organization"},
        },
    ]


def with_common_json_ld(site_url: str, items: list[dict]) -> list[dict]:
    """Prepend shared schema nodes unless the page already defines them."""
    item_ids = {item.get("@id") for item in items if item.get("@id")}
    common_nodes = [item for item in build_common_json_ld_nodes(site_url) if item.get("@id") not in item_ids]
    return common_nodes + items


def build_root_json_ld(site_url: str, canonical_url: str, release_version: str) -> list[dict]:
    """Build JSON-LD for the home page."""
    nodes = build_common_json_ld_nodes(site_url)
    for node in nodes:
        if node.get("@id") == f"{site_url}#cli":
            node["softwareVersion"] = release_version

    return [
        *nodes,
        {
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            "@id": f"{canonical_url}#page",
            "url": canonical_url,
            "name": "dotnet-skills home",
            "description": "The home page for the dotnet-skills catalog, with bundle installs, the full .NET skill directory, and links to collection, skill, agent, and about pages.",
            "isPartOf": {"@id": f"{site_url}#website"},
        },
        {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": "What is dotnet-skills?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "dotnet-skills is a shared .NET skill catalog for coding assistants such as Claude Code, GitHub Copilot, Gemini, Codex, and Junie.",
                    },
                },
                {
                    "@type": "Question",
                    "name": "What changed on the public site?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "The public site includes dedicated pages for bundles, collections, skills, agents, and an about section so the catalog is easier to crawl and share.",
                    },
                },
            ],
        },
        build_breadcrumb_json_ld(site_url, [("Home", site_url)]),
    ]


def build_collection_json_ld(
    site_url: str,
    canonical_url: str,
    name: str,
    description: str,
    items: list[tuple[str, str]],
    breadcrumbs: list[tuple[str, str]],
) -> list[dict]:
    """Build JSON-LD for collection pages."""
    return [
        {
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            "@id": f"{canonical_url}#page",
            "url": canonical_url,
            "name": name,
            "description": description,
            "isPartOf": {"@id": f"{site_url}#website"},
            "mainEntity": {
                "@type": "ItemList",
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": index,
                        "name": label,
                        "url": url,
                    }
                    for index, (label, url) in enumerate(items, start=1)
                ],
            },
        },
        build_breadcrumb_json_ld(site_url, breadcrumbs),
    ]


def build_article_json_ld(
    site_url: str,
    canonical_url: str,
    title: str,
    description: str,
    lastmod: str,
    breadcrumbs: list[tuple[str, str]],
) -> list[dict]:
    """Build JSON-LD for detail pages."""
    return [
        {
            "@context": "https://schema.org",
            "@type": "TechArticle",
            "@id": f"{canonical_url}#article",
            "headline": title,
            "description": description,
            "url": canonical_url,
            "dateModified": lastmod,
            "inLanguage": "en-US",
            "publisher": {"@id": f"{site_url}#organization"},
            "isPartOf": {"@id": f"{site_url}#website"},
        },
        build_breadcrumb_json_ld(site_url, breadcrumbs),
    ]


def build_skill_json_ld(site_url: str, skill: dict, breadcrumbs: list[tuple[str, str]]) -> list[dict]:
    """Build structured data for a skill detail page."""
    install_command = f"dotnet skills install {skill['short_name']}"
    package_terms = [
        {"@type": "DefinedTerm", "name": package_name, "inDefinedTermSet": "NuGet packages"}
        for package_name in skill.get("packages", [])
    ]
    if skill.get("package_prefix"):
        package_terms.append(
            {
                "@type": "DefinedTerm",
                "name": f"{skill['package_prefix'].rstrip('.')}.*",
                "inDefinedTermSet": "NuGet package prefixes",
            }
        )

    items = build_article_json_ld(
        site_url,
        skill["detail_url"],
        f"{skill['title']} skill",
        skill["description"],
        skill["lastmod"],
        breadcrumbs,
    )
    article = items[0]
    article.update(
        {
            "keywords": dedupe_strings(
                [
                    "dotnet skill",
                    skill["name"],
                    skill["title"],
                    skill["stack"],
                    skill.get("lane", ""),
                    skill.get("type", ""),
                    *skill.get("packages", []),
                    skill.get("package_prefix", ""),
                ]
            ),
            "about": [
                {"@type": "Thing", "name": skill["stack"]},
                {"@type": "Thing", "name": skill["title"]},
            ],
            "teaches": dedupe_strings(
                [
                    skill["title"],
                    skill["description"],
                    f"{skill['stack']} / {skill.get('lane', '')}".strip(" /"),
                ]
            ),
            "programmingLanguage": [".NET", "C#"],
            "runtimePlatform": "Windows, macOS, Linux",
            "isAccessibleForFree": True,
            "license": f"{GITHUB_REPOSITORY_URL}/blob/main/LICENSE",
            "provider": {"@id": f"{site_url}#organization"},
            "audience": {
                "@type": "Audience",
                "audienceType": ".NET developers using AI coding assistants",
            },
        }
    )
    if package_terms:
        article["mentions"] = package_terms

    return [
        article,
        {
            "@context": "https://schema.org",
            "@type": "HowTo",
            "@id": f"{skill['detail_url']}#install",
            "name": f"Install the {skill['title']} skill",
            "description": f"Install {skill['title']} from the dotnet-skills catalog.",
            "isPartOf": {"@id": f"{skill['detail_url']}#article"},
            "tool": [{"@id": f"{site_url}#cli"}],
            "step": [
                {
                    "@type": "HowToStep",
                    "position": 1,
                    "name": "Install the skill",
                    "text": install_command,
                }
            ],
        },
        items[1],
    ]


def build_about_json_ld(site_url: str, canonical_url: str, breadcrumbs: list[tuple[str, str]]) -> list[dict]:
    """Build JSON-LD for the about page."""
    return [
        {
            "@context": "https://schema.org",
            "@type": "AboutPage",
            "@id": f"{canonical_url}#page",
            "url": canonical_url,
            "name": "About dotnet-skills",
            "description": "About the dotnet-skills catalog, its credits, and how the public site is organized.",
            "isPartOf": {"@id": f"{site_url}#website"},
        },
        build_breadcrumb_json_ld(site_url, breadcrumbs),
    ]


def render_page(template: str, context: dict) -> str:
    """Render a page from the shared HTML template."""
    output = template
    for placeholder_key, placeholder in PLACEHOLDERS.items():
        replacement = context.get(placeholder_key, "")
        output = output.replace(placeholder, replacement)
    return output


def serialize_json_ld(items: list[dict]) -> str:
    """Serialize JSON-LD as a single graph document."""
    graph = [{key: value for key, value in item.items() if key != "@context"} for item in items]
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, indent=2)


def render_sitemap(site_url: str, pages: list[dict]) -> str:
    """Render the sitemap for all generated pages."""
    entries = []
    for page in pages:
        entries.append(
            f"""  <url>
    <loc>{escape_html(page['url'])}</loc>
    <lastmod>{escape_html(page['lastmod'])}</lastmod>
    <changefreq>{escape_html(page['changefreq'])}</changefreq>
    <priority>{escape_html(page['priority'])}</priority>
  </url>"""
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(entries)
        + "\n</urlset>\n"
    )


def render_redirect_page(site_url: str, source_path: str, target_path: str) -> str:
    """Render a static redirect page for GitHub Pages-hosted legacy URLs."""
    source_url = build_absolute_url(site_url, source_path)
    target_url = build_absolute_url(site_url, target_path)
    target_json = json.dumps(target_url)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Redirecting to dotnet-skills</title>
  <meta name="robots" content="noindex, follow">
  <link rel="canonical" href="{escape_html(target_url)}">
  <meta http-equiv="refresh" content="0; url={escape_html(target_url)}">
  <script>window.location.replace({target_json});</script>
</head>
<body>
  <main>
    <h1>Redirecting</h1>
    <p>The dotnet-skills catalog moved this page to <a href="{escape_html(target_url)}">{escape_html(target_url)}</a>.</p>
    <p><small>Legacy source: {escape_html(source_url)}</small></p>
  </main>
</body>
</html>
"""


def build_legacy_redirects(
    skills: list[dict],
    bundles: list[dict],
    category_infos: dict[str, dict],
) -> dict[str, str]:
    """Build legacy URL redirects for previous public catalog routes."""
    redirects: dict[str, str] = {}
    valid_targets = {""}

    valid_targets.update(skill["detail_path"] for skill in skills)
    valid_targets.update(bundle["detail_path"] for bundle in bundles)
    valid_targets.update(
        [
            "packages/",
            "bundles/",
            "skills/",
            "collections/",
            "agents/",
            "about/",
        ]
    )
    valid_targets.update(f"collections/{category_info['slug']}/" for category_info in category_infos.values())

    for source_path, target_path in LEGACY_DIRECT_REDIRECTS.items():
        target = normalize_page_path(target_path)
        if target in valid_targets:
            add_redirect(redirects, source_path, target)

    skills_by_slug = {skill["slug"]: skill for skill in skills}
    for skill in skills:
        slug = skill["slug"]
        detail_path = skill["detail_path"]

        if not slug.startswith("dotnet-"):
            add_redirect(redirects, f"skills/dotnet-{slug}/", detail_path)

        skill_root = REPO_ROOT / skill["path"]
        for support_dir in ("references", "scripts"):
            support_root = skill_root / support_dir
            if not support_root.exists():
                continue
            for support_file in sorted(support_root.rglob("*")):
                if not support_file.is_file():
                    continue
                relative_file = support_file.relative_to(skill_root).as_posix()
                add_redirect(redirects, f"skills/{slug}/{relative_file}", detail_path)
                if not slug.startswith("dotnet-"):
                    add_redirect(redirects, f"skills/dotnet-{slug}/{relative_file}", detail_path)

    for source_slug, target_slug in {
        "maui-doctor": "dotnet-maui-doctor",
        "pinvoke": "dotnet-pinvoke",
        "trace-collect": "dotnet-trace-collect",
        "run-tests": "dotnet-test-runner",
        "mtp-hot-reload": "dotnet-test-runner",
        "coverage-analysis": "dotnet-test-runner",
        "crap-score": "dotnet-test-runner",
        "test-gap-analysis": "test-evidence",
        "test-anti-patterns": "test-review",
        "assertion-quality": "test-review",
        "writing-mstest-tests": "test-authoring",
        "code-testing-agent": "test-authoring",
        "test-frameworks": "dotnet-test-runner",
        "exp-dotnet-test-frameworks": "dotnet-test-runner",
        "exp-test-gap-analysis": "test-evidence",
        "exp-assertion-quality": "test-review",
        "mcp-csharp-test": "mcp",
    }.items():
        target_skill = skills_by_slug.get(target_slug)
        if target_skill:
            add_redirect(redirects, f"skills/{source_slug}/", target_skill["detail_path"])

    return dict(sorted(redirects.items()))


def write_redirects(site_url: str, redirects: dict[str, str], canonical_paths: set[str]) -> None:
    """Write redirect pages without adding them to the canonical sitemap."""
    written = 0
    for source_path, target_path in redirects.items():
        if normalize_page_path(source_path) in canonical_paths:
            continue
        output_path = output_file_for_redirect(source_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(render_redirect_page(site_url, source_path, target_path), encoding="utf-8")
        written += 1
    print(f"Generated {written} legacy redirect pages")


def render_robots(site_url: str) -> str:
    """Render robots.txt."""
    return f"""User-agent: *
Allow: /

Sitemap: {site_url}sitemap.xml
"""


def write_page(path: str, html_output: str) -> None:
    """Write a rendered page to disk."""
    output_path = output_file_for(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html_output, encoding="utf-8")


def maybe_write_cname(site_url: str) -> None:
    """Emit a CNAME file when the site uses a custom domain."""
    host = (urlparse(site_url).hostname or "").rstrip(".")
    if host and host != "github.io" and not host.endswith(".github.io"):
        CNAME_PATH.write_text(host + "\n", encoding="utf-8")


def cache_bust_imported_stylesheets(output_assets: Path, asset_version: str) -> None:
    """Add the current asset version to CSS modules imported by site.css."""
    site_css_path = output_assets / "site.css"
    if not site_css_path.exists():
        return

    version_token = re.sub(r"[^A-Za-z0-9._-]", "-", asset_version or date.today().isoformat())
    stylesheet = site_css_path.read_text(encoding="utf-8")

    def rewrite_import(match: re.Match[str]) -> str:
        target = match.group(1)
        if "?v=" in target:
            return match.group(0)
        return f'@import url("{target}?v={version_token}");'

    stylesheet = re.sub(r'@import url\("([^"?]+\.css)"\);', rewrite_import, stylesheet)
    site_css_path.write_text(stylesheet, encoding="utf-8")


def main() -> int:
    """Generate the public multi-page site."""
    if not TEMPLATE_PATH.exists():
        print(f"Error: Template not found at {TEMPLATE_PATH}", file=sys.stderr)
        return 1

    site_url = normalize_site_url(os.environ.get("DOTNET_SKILLS_SITE_URL", DEFAULT_SITE_URL))
    release_version = resolve_release_version()
    release_tag = resolve_release_tag(release_version)
    release_url = resolve_release_url(release_tag)
    asset_version = resolve_asset_version(release_tag)
    social_image_url = build_absolute_url(site_url, SOCIAL_IMAGE_PATH)

    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    raw_skills = collect_skills(include_token_counts=True)
    raw_bundles = build_bundles(raw_skills)
    raw_agents = collect_agents()

    skills = load_skill_documents(raw_skills, site_url)
    skills_by_name = {skill["name"]: skill for skill in skills}
    bundles = load_bundle_documents(raw_bundles, skills_by_name, site_url)
    agents = load_agent_documents(raw_agents, site_url)
    category_infos = build_category_infos(skills, agents)
    credits = parse_credits_from_readme()
    navigation_manifest = load_navigation_manifest()

    print(f"Loaded {len(skills)} skills from catalog")
    print(f"Loaded {len(bundles)} bundles from catalog")
    print(f"Loaded {len(agents)} agents from catalog")

    template = read_text(TEMPLATE_PATH)

    pages: list[dict] = []

    def add_page(
        *,
        path: str,
        title: str,
        description: str,
        keywords: list[str],
        body_class: str,
        main_content: str,
        json_ld: list[dict],
        lastmod: str,
        page_data: dict | None = None,
        og_type: str = "website",
        changefreq: str = "weekly",
        priority: str = "0.8",
        extra_head: str = "",
    ) -> None:
        root_prefix = relative_root_prefix(path)
        canonical_url = build_absolute_url(site_url, path)
        root_href = "./" if not root_prefix else root_prefix
        page_html = render_page(
            template,
            {
                "page_title": escape_html(title),
                "page_description": escape_html(description),
                "page_keywords": escape_html(", ".join(dedupe_strings(keywords))),
                "canonical_url": escape_html(canonical_url),
                "og_type": escape_html(og_type),
                "social_image": escape_html(social_image_url),
                "page_json_ld": serialize_json_ld(with_common_json_ld(site_url, json_ld)),
                "page_extra_head": extra_head,
                "body_class": escape_html(body_class),
                "root_prefix": root_prefix,
                "root_href": root_href,
                "primary_nav": render_primary_navigation(navigation_manifest, root_prefix),
                "footer_browse": render_footer_browse_navigation(navigation_manifest, root_prefix),
                "asset_version": escape_html(asset_version),
                "site_url": site_url,
                "release_tag": escape_html(release_tag),
                "release_url": escape_html(release_url),
                "page_main_content": main_content,
                "page_data": json.dumps(page_data or {}),
                "copyright": render_copyright_year_range(),
            },
        )
        write_page(path, page_html)
        pages.append(
            {
                "path": path,
                "url": canonical_url,
                "lastmod": lastmod,
                "changefreq": changefreq,
                "priority": priority,
            }
        )

    root_body, root_page_data = render_home_page(skills, bundles, agents, category_infos, release_tag, "")
    add_page(
        path="",
        title=".NET Skills for Modern Coding Platforms | dotnet-skills",
        description=f"One of the largest .NET-focused skill collections: {len(skills)} skills and {catalog_statistics(skills)['nuget_packages']} NuGet packages for Claude Code, GitHub Copilot, Gemini, Codex, and Junie.",
        keywords=["dotnet", ".NET skills", ".NET packages", "NuGet package matching", "Claude Code", "GitHub Copilot", "Gemini", "Codex", "Junie", "AI coding assistants", "skill catalog"],
        body_class="page-home",
        main_content=root_body,
        json_ld=build_root_json_ld(site_url, site_url, release_version),
        lastmod=get_git_last_modified(["scripts/generate_pages.py", "github-pages", "catalog"]),
        page_data=root_page_data,
        og_type="website",
        priority="1.0",
    )

    packages_body, packages_page_data = render_packages_index_page(skills, "../")
    add_page(
        path="packages/",
        title="NuGet Packages | dotnet-skills",
        description="Browse NuGet packages mapped to dotnet-skills. Auto-detect which skills to install based on the NuGet packages in your .csproj.",
        keywords=["nuget packages", "auto-install skills", "dotnet skills auto", "package detection", "csproj scan"],
        body_class="page-packages",
        main_content=packages_body,
        json_ld=build_collection_json_ld(
            site_url,
            build_absolute_url(site_url, "packages/"),
            "NuGet Packages",
            "NuGet package index for the dotnet-skills catalog",
            [],
            [("Home", site_url), ("Packages", build_absolute_url(site_url, "packages/"))],
        ),
        lastmod=get_git_last_modified(["scripts/generate_pages.py", "catalog"]),
        page_data=packages_page_data,
        og_type="website",
        priority="0.95",
    )

    bundles_body, bundles_page_data = render_bundles_index_page(bundles, len(category_infos), "../")
    add_page(
        path="bundles/",
        title=".NET Bundles | dotnet-skills",
        description="Browse one-command .NET bundles. Bundles are focused grouped installs built from the collection taxonomy for quality, testing, architecture, Orleans, and more.",
        keywords=["dotnet bundles", "install bundle quality", "install bundle orleans", "mcaf skill", "dotnet-skills bundles"],
        body_class="page-bundles",
        main_content=bundles_body,
        json_ld=build_collection_json_ld(
            site_url,
            build_absolute_url(site_url, "bundles/"),
            ".NET Bundles",
            "One-command bundles for the dotnet-skills catalog",
            [(bundle["title"], bundle["detail_url"]) for bundle in bundles],
            [("Home", site_url), ("Bundles", build_absolute_url(site_url, "bundles/"))],
        ),
        lastmod=get_git_last_modified(["scripts/generate_pages.py", "catalog"]),
        page_data=bundles_page_data,
        og_type="website",
        priority="0.94",
    )

    skills_body, skills_page_data = render_skills_index_page(skills, category_infos, "../")
    add_page(
        path="skills/",
        title=".NET Skills Directory | dotnet-skills",
        description="Search the full .NET skill directory, filter by collection, and open dedicated pages for each catalog skill.",
        keywords=["dotnet skill directory", "ASP.NET Core skill", "Orleans skill", "Aspire skill", "testing skill", "collection pages"],
        body_class="page-skills",
        main_content=skills_body,
        json_ld=build_collection_json_ld(
            site_url,
            build_absolute_url(site_url, "skills/"),
            ".NET Skills Directory",
            "Search the full .NET skill directory",
            [(skill["title"], skill["detail_url"]) for skill in skills],
            [("Home", site_url), ("Skills", build_absolute_url(site_url, "skills/"))],
        ),
        lastmod=get_git_last_modified(["scripts/generate_pages.py", "github-pages", "catalog"]),
        page_data=skills_page_data,
        og_type="website",
        priority="0.95",
    )

    categories_body = render_categories_index_page(category_infos, len(bundles), "../")
    add_page(
        path="collections/",
        title=".NET Skill Collections | dotnet-skills",
        description="Browse the catalog taxonomy by collection. Collections are discovery hubs for lanes, skills, and agents, not one-command install presets.",
        keywords=[".NET collections", "testing skills", "distributed .NET", "catalog collections"],
        body_class="page-collections",
        main_content=categories_body,
        json_ld=build_collection_json_ld(
            site_url,
            build_absolute_url(site_url, "collections/"),
            ".NET Skill Collections",
            "Collection landing pages for the dotnet-skills catalog",
            [
                (category_name, build_absolute_url(site_url, f"collections/{category_info['slug']}/"))
                for category_name, category_info in ((name, category_infos[name]) for name in ordered_collection_names(category_infos))
            ],
            [("Home", site_url), ("Collections", build_absolute_url(site_url, "collections/"))],
        ),
        lastmod=get_git_last_modified(["scripts/generate_pages.py", "github-pages", "catalog"]),
        page_data={"querySyncPath": "collections/"},
        og_type="website",
        priority="0.9",
    )

    agents_body = render_agents_index_page(agents, skills, "../")
    add_page(
        path="agents/",
        title=".NET Orchestration Agents | dotnet-skills",
        description="Browse orchestration agents that route work into the right .NET skills for AI, data, modernization, build, and architecture tasks.",
        keywords=[".NET agents", "orchestration agents", "AI routing", "data routing", "modernization agents"],
        body_class="page-agents",
        main_content=agents_body,
        json_ld=build_collection_json_ld(
            site_url,
            build_absolute_url(site_url, "agents/"),
            ".NET Orchestration Agents",
            "Orchestration agents that sit above the skill catalog",
            [(agent["title"], agent["detail_url"]) for agent in agents],
            [("Home", site_url), ("Agents", build_absolute_url(site_url, "agents/"))],
        ),
        lastmod=get_git_last_modified(["scripts/generate_pages.py", "github-pages", "catalog"]),
        page_data={},
        og_type="website",
        priority="0.88",
    )

    about_body = render_about_page(skills, bundles, agents, category_infos, credits, release_tag, "../")
    add_page(
        path="about/",
        title="About dotnet-skills | Credits and Catalog Structure",
        description="Learn what dotnet-skills is, how the catalog is published, and which open source projects are credited on the public site.",
        keywords=["about dotnet-skills", "catalog credits", "ManagedCode", "open source .NET catalog"],
        body_class="page-about",
        main_content=about_body,
        json_ld=build_about_json_ld(
            site_url,
            build_absolute_url(site_url, "about/"),
            [("Home", site_url), ("About", build_absolute_url(site_url, "about/"))],
        ),
        lastmod=get_git_last_modified(["README.md", "scripts/generate_pages.py", "github-pages"]),
        page_data={},
        og_type="article",
        priority="0.82",
    )

    for bundle in bundles:
        root_prefix = "../../"
        bundle_body = render_bundle_detail_page(bundle, root_prefix)
        add_page(
            path=bundle["detail_path"],
            title=f"{bundle['title']} | dotnet-skills",
            description=trim_text(bundle["description"], 156),
            keywords=["dotnet bundle", bundle["title"], bundle["name"], *[skill["short_name"] for skill in bundle["skills"][:4]]],
            body_class="page-bundles",
            main_content=bundle_body,
            json_ld=build_article_json_ld(
                site_url,
                bundle["detail_url"],
                bundle["title"],
                bundle["description"],
                bundle["lastmod"],
                [
                    ("Home", site_url),
                    ("Bundles", build_absolute_url(site_url, "bundles/")),
                    (bundle["title"], bundle["detail_url"]),
                ],
            ),
            lastmod=bundle["lastmod"],
            page_data={"skills": build_skill_payload(bundle["skills"], root_prefix)},
            og_type="article",
            priority="0.8",
        )

    for category_name in ordered_collection_names(category_infos):
        category_info = category_infos[category_name]
        root_prefix = "../../"
        category_body, category_page_data = render_category_detail_page(category_name, category_info, root_prefix)
        category_url = build_absolute_url(site_url, f"collections/{category_info['slug']}/")
        add_page(
            path=f"collections/{category_info['slug']}/",
            title=f"{category_name} collection | dotnet-skills",
            description=f"Browse {len(category_info['skills'])} skills in the {category_name} collection, plus related orchestration agents and dedicated skill pages.",
            keywords=[".NET " + category_name, category_name + " skills", "dotnet-skills", *[skill["short_name"] for skill in category_info["skills"][:4]]],
            body_class="page-collections",
            main_content=category_body,
            json_ld=build_collection_json_ld(
                site_url,
                category_url,
                f"{category_name} collection",
                category_info["description"],
                [(skill["title"], skill["detail_url"]) for skill in category_info["skills"]],
                [
                    ("Home", site_url),
                    ("Collections", build_absolute_url(site_url, "collections/")),
                    (category_name, category_url),
                ],
            ),
            lastmod=get_git_last_modified(category_info["lastmod_paths"] + ["scripts/generate_pages.py"]),
            page_data=category_page_data,
            og_type="website",
            priority="0.84",
        )

    for skill in skills:
        related_skills = [
            candidate for candidate in category_infos[skill["stack"]]["skills"] if candidate["name"] != skill["name"]
        ]
        related_agents = [
            agent for agent in agents if skill["name"] in set(agent.get("skills", []))
        ]
        root_prefix = "../../"
        skill_body = render_skill_detail_page(skill, related_skills, related_agents, root_prefix)
        add_page(
            path=skill["detail_path"],
            title=f"{skill['title']} skill | dotnet-skills",
            description=trim_text(skill["description"], 156),
            keywords=[
                "dotnet skill",
                skill["title"],
                skill["stack"],
                skill["short_name"],
                ".NET",
                *skill.get("packages", [])[:5],
            ],
            body_class="page-skills",
            main_content=skill_body,
            json_ld=build_skill_json_ld(
                site_url,
                skill,
                [
                    ("Home", site_url),
                    ("Skills", build_absolute_url(site_url, "skills/")),
                    (skill["title"], skill["detail_url"]),
                ],
            ),
            lastmod=skill["lastmod"],
            page_data={},
            og_type="article",
            priority="0.76",
        )

    for agent in agents:
        linked_skills = [skills_by_name[name] for name in agent.get("skills", []) if name in skills_by_name]
        root_prefix = "../../"
        agent_body = render_agent_detail_page(agent, linked_skills, root_prefix)
        add_page(
            path=agent["detail_path"],
            title=f"{agent['title']} agent | dotnet-skills",
            description=trim_text(agent["description"], 156),
            keywords=["dotnet agent", agent["title"], "orchestration agent", *[skill["short_name"] for skill in linked_skills[:4]]],
            body_class="page-agents",
            main_content=agent_body,
            json_ld=build_article_json_ld(
                site_url,
                agent["detail_url"],
                f"{agent['title']} agent",
                agent["description"],
                agent["lastmod"],
                [
                    ("Home", site_url),
                    ("Agents", build_absolute_url(site_url, "agents/")),
                    (agent["title"], agent["detail_url"]),
                ],
            ),
            lastmod=agent["lastmod"],
            page_data={},
            og_type="article",
            priority="0.72",
        )

    canonical_paths = {normalize_page_path(page["path"]) for page in pages}
    write_redirects(site_url, build_legacy_redirects(skills, bundles, category_infos), canonical_paths)

    assets_dir = REPO_ROOT / "github-pages" / "assets"
    output_assets = OUTPUT_DIR / "assets"
    if output_assets.exists():
        shutil.rmtree(output_assets)
    shutil.copytree(assets_dir, output_assets)
    cache_bust_imported_stylesheets(output_assets, asset_version)
    print(f"Copied assets to {output_assets}")

    SITEMAP_PATH.write_text(render_sitemap(site_url, pages), encoding="utf-8")
    print(f"Generated {SITEMAP_PATH}")

    ROBOTS_PATH.write_text(render_robots(site_url), encoding="utf-8")
    print(f"Generated {ROBOTS_PATH}")

    maybe_write_cname(site_url)
    if CNAME_PATH.exists():
        print(f"Generated {CNAME_PATH}")

    for page in pages:
        print(f"Generated {output_file_for(page['path'])}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
