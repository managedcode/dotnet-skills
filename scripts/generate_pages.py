#!/usr/bin/env python3
"""Generate a multi-page GitHub Pages site from the skill and agent catalogs."""

from __future__ import annotations

from datetime import date
import hashlib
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
from site_patterns import add_group, pattern_path, render_pattern, story_path, write_patterns

REPO_ROOT = Path(__file__).resolve().parent.parent
README_PATH = REPO_ROOT / "README.md"
TEMPLATE_PATH = REPO_ROOT / "github-pages" / "index.html"
OUTPUT_DIR = REPO_ROOT / "artifacts" / "github-pages"
SITEMAP_PATH = OUTPUT_DIR / "sitemap.xml"
ROBOTS_PATH = OUTPUT_DIR / "robots.txt"
CNAME_PATH = OUTPUT_DIR / "CNAME"
NAVIGATION_CONFIG_PATH = REPO_ROOT / "config" / "navigation-surfaces.json"
EXTERNAL_SOURCES_ROOT = REPO_ROOT / "external-sources"

DEFAULT_SITE_URL = "https://skills.managed-code.com/"
DEFAULT_RELEASES_URL = "https://github.com/managedcode/dotnet-skills/releases/tag/"
DEFAULT_NUGET_PACKAGE_URL = "https://www.nuget.org/packages/dotnet-skills"
COPYRIGHT_START_YEAR = 2024
SOCIAL_IMAGE_PATH = "assets/social-card.png"
GITHUB_REPOSITORY_URL = "https://github.com/managedcode/dotnet-skills"
NUGET_PACKAGE_URL = "https://www.nuget.org/packages/dotnet-skills"
MANAGEDCODE_WEBSITE_URL = "https://managed-code.com/"
# Lists shorter than this fit on one screen and need no search field.
SEARCHABLE_LIST_SIZE = 10
# The skill directory opens with this many cards; one button shows the rest.
DIRECTORY_PAGE_SIZE = 24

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
    "page_author": "PAGE_AUTHOR_PLACEHOLDER",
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
    "footer_art": "FOOTER_ART_PLACEHOLDER",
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


OUTLINE_SKIPPED_HEADINGS = {"contents", "table of contents", "license"}
RELATIVE_LINK_RE = re.compile(r"\]\((?![A-Za-z][A-Za-z0-9+.-]*:|//)([^)\s]+)\)")
DESCRIPTION_LABEL_RE = re.compile(r"\b(DO NOT USE FOR|DO NOT USE WHEN|USE FOR|USE ONLY WHEN|INVOKES|LOADS REFERENCES):\s*")


def iterate_prose_lines(markdown_text: str):
    """Yield (line, is_prose) so callers can ignore fenced code."""
    fence = ""
    for line in markdown_text.splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})", line)
        if marker and not fence:
            fence = marker.group(1)
            yield line, False
        elif fence:
            if marker and marker.group(1).startswith(fence):
                fence = ""
            yield line, False
        else:
            yield line, True


def absolutize_links(markdown_text: str, document_url: str) -> str:
    """Point relative links at the source document, because skill files are not served by the site."""
    def rewrite(match: re.Match[str]) -> str:
        return f"]({urljoin(document_url, match.group(1))})"

    return "\n".join(
        RELATIVE_LINK_RE.sub(rewrite, line) if is_prose else line
        for line, is_prose in iterate_prose_lines(markdown_text)
    )


def markdown_outline(markdown_text: str) -> list[dict]:
    """Collect the top two heading levels below the title, with GitHub-compatible anchors.

    Most documents have one H1 title followed by H2 sections. Some use an H1 for every part,
    so those parts become the top level instead of being dropped.
    """
    headings: list[tuple[int, dict]] = []
    used_anchors: dict[str, int] = {}
    for line, is_prose in iterate_prose_lines(markdown_text):
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", line) if is_prose else None
        if not heading:
            continue
        title = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", heading.group(2)).replace("**", "")
        anchor = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        repeat = used_anchors.get(anchor, 0)
        used_anchors[anchor] = repeat + 1
        entry = {"title": title, "anchor": f"{anchor}-{repeat}" if repeat else anchor, "children": []}
        headings.append((len(heading.group(1)), entry))

    has_part_titles = sum(level == 1 for level, _ in headings) > 1
    if has_part_titles and headings[0][0] == 1:
        headings = headings[1:]
    top_level = 1 if has_part_titles else 2

    outline: list[dict] = []
    skipping = False
    for level, entry in headings:
        if level == top_level:
            skipping = plain_text(entry["title"]).strip().lower() in OUTLINE_SKIPPED_HEADINGS
            if not skipping:
                outline.append(entry)
        elif level == top_level + 1 and outline and not skipping:
            outline[-1]["children"].append(entry)
    return outline


def split_description(description: str) -> tuple[str, dict[str, str]]:
    """Separate the human-readable summary from the routing labels written for coding assistants."""
    parts = DESCRIPTION_LABEL_RE.split(description.strip())
    lead = parts[0].strip()
    if not lead:
        return description.strip(), {}
    return lead, {label: text.strip() for label, text in zip(parts[1::2], parts[2::2]) if text.strip()}


def plain_text(value: str) -> str:
    """Drop inline code marks where Markdown is not rendered."""
    return value.replace("`", "")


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


def page_description(item: dict) -> str:
    """Describe a page for search results and link previews, crediting the author of an import."""
    byline = f"By {item['credits']['author']}. " if item.get("credits") else ""
    return trim_text(byline + plain_text(split_description(item["description"])[0]), 156)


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


def load_upstream_sources() -> dict[str, dict]:
    """Index imported repositories by URL with their pinned revision and entrypoint locations."""
    revisions: dict[str, str] = {}
    revision = ""
    for line in read_text(EXTERNAL_SOURCES_ROOT / "vendir.lock.yml").splitlines():
        if match := re.match(r"^\s+sha: ([0-9a-f]{40})$", line):
            revision = match.group(1)
        elif match := re.match(r"^    path: (\S+)$", line):
            revisions[match.group(1)] = revision

    sources: dict[str, dict] = {}
    for config_path in sorted((EXTERNAL_SOURCES_ROOT / "imports").glob("*.json")):
        config = json.loads(read_text(config_path))
        source_root = EXTERNAL_SOURCES_ROOT / config["sourceRoot"]
        sources[config["repository"].rstrip("/").lower()] = {
            "revision": revisions.get(source_root.name, ""),
            "entrypoints": {
                hashlib.sha256(path.read_bytes()).hexdigest(): path.relative_to(source_root).as_posix()
                for pattern in ("SKILL.md", "*.agent.md")
                for path in sorted(source_root.rglob(pattern))
            },
        }
    return sources


def resolve_document_source(item: dict, document_path: Path, upstream_sources: dict[str, dict]) -> dict[str, str]:
    """Resolve where a document was written: the pinned original for imports, this catalog otherwise."""
    catalog_url = f"{GITHUB_REPOSITORY_URL}/blob/main/{item['path'].rstrip('/')}/{document_path.name}"
    repository = str(item.get("links", {}).get("repository", "")).rstrip("/")
    source = upstream_sources.get(repository.lower()) if item.get("credits") else None
    if not source or not source["revision"] or not repository.startswith("https://github.com/"):
        return {"document_url": catalog_url, "revision": "", "revision_url": ""}

    revision = source["revision"]
    entrypoint = source["entrypoints"].get(hashlib.sha256(document_path.read_bytes()).hexdigest())
    return {
        "document_url": f"{repository}/blob/{revision}/{entrypoint}" if entrypoint else catalog_url,
        "revision": revision,
        "revision_url": f"{repository}/commit/{revision}",
    }


def load_skill_documents(skills: list[dict], site_url: str) -> list[dict]:
    """Enrich skills with content extracted from their markdown source."""
    enriched: list[dict] = []
    upstream_sources = load_upstream_sources()

    for skill in skills:
        skill_slug = skill["name"]
        skill_short_name = skill_slug
        skill_path = REPO_ROOT / skill["path"] / "SKILL.md"
        raw_markdown = read_text(skill_path)
        _, body = split_frontmatter(raw_markdown)
        source = resolve_document_source(skill, skill_path, upstream_sources)
        body = absolutize_links(body, source["document_url"])
        sections = parse_markdown_sections(body)
        collection_slug = slugify(skill["stack"])
        detail_path = f"skills/{skill_slug}/"
        source_url = f"{GITHUB_REPOSITORY_URL}/tree/main/{skill['path']}"

        enriched.append(
            {
                **skill,
                **source,
                "outline": markdown_outline(body),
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
    upstream_sources = load_upstream_sources()

    for agent in agents:
        agent_slug = agent["name"]
        agent_path = REPO_ROOT / agent["path"] / "AGENT.md"
        raw_markdown = read_text(agent_path)
        _, body = split_frontmatter(raw_markdown)
        source = resolve_document_source(agent, agent_path, upstream_sources)
        body = absolutize_links(body, source["document_url"])
        sections = parse_markdown_sections(body)
        detail_path = f"agents/{agent_slug}/"
        source_url = f"{GITHUB_REPOSITORY_URL}/tree/main/{agent['path']}"

        enriched.append(
            {
                **agent,
                **source,
                "outline": markdown_outline(body),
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

    blocks: list[dict] = []
    for line in match.group(1).splitlines():
        if line.startswith("### "):
            blocks.append({"title": line[4:].strip(), "headers": [], "rows": []})
        elif blocks and line.startswith("|") and not line.startswith("|--"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if not blocks[-1]["headers"]:
                blocks[-1]["headers"] = cells
            elif len(cells) == len(blocks[-1]["headers"]):
                blocks[-1]["rows"].append(cells)

    return [block for block in blocks if block["rows"]]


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


def repository_label(url: str) -> str:
    """Name a repository as owner/name."""
    return urlparse(url).path.strip("/").removesuffix(".git")


def render_external_link(label: str, href: str) -> str:
    """Render a plain external link."""
    return f'<a href="{escape_html(href)}" target="_blank" rel="noopener noreferrer">{escape_html(label)}</a>'


def build_project_links(item: dict) -> list[tuple[str, str]]:
    """Read the links declared by the package manifest, without repeating one URL under two names."""
    links = item.get("links", {})
    if not isinstance(links, dict):
        return []

    ordered_links: list[tuple[str, str]] = []
    for key, label in (("repository", "Repository"), ("docs", "Docs"), ("nuget", "NuGet")):
        url = str(links.get(key) or "")
        if url and url.rstrip("/") not in {seen.rstrip("/") for _, seen in ordered_links}:
            ordered_links.append((label, url))
    return ordered_links


def build_reference_links(item: dict) -> list[tuple[str, str]]:
    """List repositories that the text mentions. They are neither the author nor the source."""
    seen = {url.rstrip("/").removesuffix(".git").lower() for _, url in build_project_links(item)}
    reference_links: list[tuple[str, str]] = []
    for repository in item.get("referenced_repositories", []):
        identity = repository.rstrip("/").removesuffix(".git").lower()
        if identity not in seen:
            reference_links.append((repository_label(repository), repository))
            seen.add(identity)
    return reference_links


def build_upstream_links(item: dict) -> list[tuple[str, str]]:
    """Keep manifest links first, then expose deduplicated explicit repository references."""
    return build_project_links(item) + build_reference_links(item)


def render_byline(item: dict) -> str:
    """Name who wrote the skill or agent, so an import is never presented as catalog-authored."""
    credits = item.get("credits")
    repository = str(item.get("links", {}).get("repository", ""))
    repository_link = render_external_link(repository_label(repository), repository) if repository else ""
    if credits:
        author = f'by {render_external_link(credits["author"], credits["authorUrl"])}'
        license_link = render_external_link(f'{credits["license"]} license', credits["licenseUrl"])
        source = f"Original: {repository_link}, {license_link}" if repository_link else license_link
    else:
        author = f'Maintained by {render_external_link("ManagedCode", MANAGEDCODE_WEBSITE_URL)}'
        source = f"Covers {repository_link}" if repository_link else ""
    source_html = f'<span class="byline-source">{source}</span>' if source else ""
    return f'<p class="byline"><span class="byline-author">{author}</span>{source_html}</p>'


def render_card_source(item: dict) -> str:
    """Name the author on every card, then the original repository or the project it covers."""
    credits = item.get("credits")
    repository = str(item.get("links", {}).get("repository", ""))
    if credits:
        author = render_external_link(credits["author"], credits["authorUrl"])
        prefix = ""
    else:
        author = render_external_link("ManagedCode", MANAGEDCODE_WEBSITE_URL)
        prefix = "covers "
    repository_html = (
        f'<span class="card-repository">{prefix}{render_external_link(repository_label(repository), repository)}</span>'
        if repository
        else ""
    )
    return f'<p class="card-source"><span class="card-author">by {author}</span>{repository_html}</p>'


def render_fact_list(facts: list[tuple[str, str]]) -> str:
    """Render label and HTML value pairs."""
    rows = "".join(f"<div><dt>{escape_html(label)}</dt><dd>{value}</dd></div>" for label, value in facts if value)
    return f'<dl class="fact-list">{rows}</dl>'


def render_command_text(command: str) -> str:
    """Keep options and the last part of a command together, so a narrow screen breaks the line between them."""
    parts = command.split(" ")
    return " ".join(
        f'<span class="command-name">{escape_html(part)}</span>'
        if part.startswith("--") or index == len(parts) - 1
        else escape_html(part)
        for index, part in enumerate(parts)
    )


def render_command(command: str) -> str:
    """Render a copyable command."""
    return f"""
      <div class="command-row">
        <code>{render_command_text(command)}</code>
        <button type="button" class="button" data-copy="{escape_html(command)}">Copy</button>
      </div>
    """.strip()


def render_upstream_sidebar(item: dict, label: str = "Project") -> str:
    """Render the origin of an item, then the repositories that it only mentions."""
    credits = item.get("credits")
    repository = str(item.get("links", {}).get("repository", "")).rstrip("/")
    facts: list[tuple[str, str]] = []
    if credits:
        facts.append(("Author", render_external_link(credits["author"], credits["authorUrl"])))
    for link_label, url in build_project_links(item):
        if link_label == "Repository":
            facts.append((link_label, render_external_link(repository_label(url), url)))
        elif credits and link_label == "Docs" and url.startswith(f"{repository}/"):
            facts.append(("Folder", render_external_link(url.rstrip("/").rsplit("/", 1)[-1], url)))
        else:
            facts.append((link_label, render_external_link(urlparse(url).netloc.removeprefix("www."), url)))
    if credits:
        facts.append(("License", render_external_link(credits["license"], credits["licenseUrl"])))
        if item.get("revision"):
            facts.append(("Revision", render_external_link(item["revision"][:7], item["revision_url"])))

    cards: list[str] = []
    if facts:
        note = (
            "<p>The text is copied unchanged from the author's repository and refreshed nightly.</p>"
            if credits else ""
        )
        cards.append(
            f"""
          <div class="sidebar-card">
            <h2>{escape_html("Original source" if credits else label)}</h2>
            {render_fact_list(facts)}
            {note}
          </div>
            """.strip()
        )

    references = [render_external_link(name, url) for name, url in build_reference_links(item)]
    if references:
        visible = "".join(f"<li>{link}</li>" for link in references[:6])
        hidden = "".join(f"<li>{link}</li>" for link in references[6:])
        more = f"<details><summary>{len(references) - 6} more</summary><ul class='reference-list'>{hidden}</ul></details>" if hidden else ""
        cards.append(
            f"""
          <div class="sidebar-card">
            <h2>Also mentioned</h2>
            <p>Projects that the text refers to.</p>
            <ul class="reference-list">{visible}</ul>
            {more}
          </div>
            """.strip()
        )
    return "\n".join(cards)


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
            <h2>NuGet packages</h2>
            <p><code>dotnet skills install --auto</code> picks this skill when a project references:</p>
            <div class="nuget-sidebar-list">{"".join(items)}</div>
          </div>
    """.strip()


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


def render_card_command(command: str) -> str:
    """Render the copyable install command at the bottom of a card, with the name on its own line."""
    prefix, _, name = command.rpartition(" ")
    return f"""
        <div class="card-cmd-row">
          <code class="card-cmd"><span class="card-cmd-prefix">{escape_html(prefix)}</span> <span class="card-cmd-name">{escape_html(name)}</span></code>
          {render_copy_button(command, "card-copy-btn")}
        </div>
    """.strip()


def render_copy_button(command: str, css_class: str) -> str:
    """Render an icon button that copies one command."""
    return (
        f'<button type="button" class="{css_class}" data-copy="{escape_html(command)}" '
        f'aria-label="Copy {escape_html(command)}">'
        '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">'
        '<rect x="9" y="9" width="13" height="13" rx="2"/>'
        '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg></button>'
    )


def render_action_panel(label: str, content: str, label_for: str = "") -> str:
    """Render the main thing to do on a page, right below its title."""
    label_html = (
        f'<label class="action-label" for="{escape_html(label_for)}">{escape_html(label)}</label>'
        if label_for
        else f'<h2 class="action-label">{escape_html(label)}</h2>'
    )
    return f'<div class="action-panel">{label_html}{content}</div>'


def render_install_panel(label: str, command: str, note_html: str) -> str:
    """Render the main install command of a detail page."""
    return render_action_panel(label, f'{render_command(command)}<p class="action-note">{note_html}</p>')


def render_cli_note() -> str:
    """Tell first-time visitors how to get the CLI."""
    return f"First time here? Run {render_inline_command('dotnet tool install --global dotnet-skills')} once."


def render_inline_command(command: str) -> str:
    """Render a short copyable command inside a sentence."""
    return f'<span class="inline-command"><code>{render_command_text(command)}</code>{render_copy_button(command, "inline-copy")}</span>'


def render_section_header(
    title: str, description: str = "", links: list[tuple[str, str]] | None = None, title_id: str = ""
) -> str:
    """Render a large section title on the left, with its explanation and links on the right."""
    id_attribute = f' id="{escape_html(title_id)}"' if title_id else ""
    description_html = f"<p>{description}</p>" if description else ""
    links_html = render_panel_links(links or [])
    side = f'<div class="section-side">{description_html}{links_html}</div>' if description_html or links_html else ""
    return f'<div class="section-header"><h2{id_attribute}>{escape_html(title)}</h2>{side}</div>'


def count_label(count: int, singular: str) -> str:
    """Render a number with its noun in the right form."""
    return f"{count:,} {singular if count == 1 else singular + 's'}"


def group_skills_by_author(skills: list[dict]) -> list[tuple[str, list[dict]]]:
    """Group skills by author, outside authors first and the largest contribution first."""
    groups: dict[str, list[dict]] = {}
    for skill in skills:
        groups.setdefault((skill.get("credits") or {}).get("author", ""), []).append(skill)
    return sorted(groups.items(), key=lambda group: (group[0] == "", -len(group[1]), group[0].casefold()))


def lead_with_every_author(skills: list[dict]) -> list[dict]:
    """Start the directory with one skill per author, then keep the catalog order."""
    leaders = [group[0]["name"] for _, group in group_skills_by_author(skills)]
    return sorted(skills, key=lambda skill: leaders.index(skill["name"]) if skill["name"] in leaders else len(leaders))


def render_authors_section(skills: list[dict], credits: list[dict], root_prefix: str) -> str:
    """List everyone who wrote skills in the catalog, with what they added."""
    summaries = {
        cell_text(row[1]): row[3]
        for block in credits
        if block["headers"][:2] == ["Source", "Author"] and len(block["headers"]) > 3
        for row in block["rows"]
    }
    rows = []
    for author, group in group_skills_by_author(skills):
        if author:
            name_html = render_external_link(author, group[0]["credits"]["authorUrl"])
            summary_html = render_inline_markdown(summaries.get(author, ""))
        else:
            name_html = render_external_link("ManagedCode", MANAGEDCODE_WEBSITE_URL)
            summary_html = "Skills written in this repository"
        rows.append(
            f'<li><span class="row-title">{name_html}</span><span class="row-text">{summary_html}</span>'
            f'<span class="row-count"><b>{len(group)}</b> {"skill" if len(group) == 1 else "skills"}</span></li>'
        )
    imported = sum(1 for skill in skills if skill.get("credits"))
    return f"""
      <section class="section-stack">
        {render_section_header(
            "Who wrote these skills",
            f"{imported} of the {len(skills)} skills come from outside authors. Their text is copied unchanged, and every page links to the original.",
            [("All credits", f"{root_prefix}about/#credits")],
        )}
        <ul class="row-list author-list">{"".join(rows)}</ul>
      </section>
    """.strip()


def cell_text(markdown: str) -> str:
    """Read the visible text of a Markdown table cell that holds one link."""
    match = re.match(r"\s*\[([^\]]+)\]", markdown)
    return (match.group(1) if match else markdown).strip()


def render_agent_rows_section(agents: list[dict], root_prefix: str) -> str:
    """Show a few orchestration agents as a calm list on the home page."""
    rows = "".join(
        f'<li><a class="row-title" href="{escape_html(root_prefix + agent["detail_path"])}">{render_pattern(agent_pattern(agent), "tile", root_prefix, "row-art")}{escape_html(agent["title"])}</a>'
        f'<span class="row-text">{escape_html(plain_text(preview_text(split_description(agent["description"])[0], limit=150)))}</span></li>'
        for agent in agents[:4]
    )
    return f"""
      <section class="section-stack">
        {render_section_header(
            "Agents for bigger tasks",
            "An agent takes a broad task, such as a code review or an upgrade, and picks the skills for it.",
            [(f"All {len(agents)} agents", f"{root_prefix}agents/")],
        )}
        <ul class="row-list agent-rows">{rows}</ul>
      </section>
    """.strip()


def render_collection_select(category_infos: dict[str, dict]) -> str:
    """Render the collection filter as one compact control."""
    options = "".join(
        f'<option value="{escape_html(name)}">{escape_html(name)} ({len(category_infos[name]["skills"])})</option>'
        for name in ordered_collection_names(category_infos)
    )
    return (
        '<select class="search-input" id="filter-select" aria-label="Filter by collection">'
        f'<option value="all">All collections</option>{options}</select>'
    )


def render_services_line() -> str:
    """Render the one ManagedCode services line of an index page."""
    guide = render_external_link(
        "building AI agents with .NET", "https://managed-code.com/blog-post/building-ai-agents-with-csharp-dotnet"
    )
    team = render_external_link(".NET AI agent development team", "https://managed-code.com/services/ai-agents")
    return f'<p class="services-line">From ManagedCode: read about {guide} or work with our {team}.</p>'


def render_detail_body(main_html: str, sidebar_cards: list[str]) -> str:
    """Render the text and its side cards, or a row of cards when the source has no text to show."""
    cards_html = "".join(card for card in sidebar_cards if card)
    if not main_html.strip():
        return f'<div class="detail-cards">{cards_html}</div>'
    return f"""
      <div class="detail-layout">
        <div class="article-copy">{main_html}</div>
        <aside class="sidebar-stack">{cards_html}</aside>
      </div>
    """.strip()


# Tones from github-pages/assets/css/tokens.css for the command strips.
TONES = ("violet", "pink", "blue", "yellow")
WALL_SIZE = 48


def tone_class(entry: dict) -> str:
    """Name the CSS class that colors the command strip of a catalog entry."""
    return f"tone-{TONES[int(entry.get('tone', 0)) % len(TONES)]}"


def bundle_pattern(bundle: dict) -> str:
    """A bundle often has the name of a skill, so its pattern gets a name of its own."""
    return f'{bundle["name"]} bundle'


def agent_pattern(agent: dict) -> str:
    """An agent often has the name of a skill, so its pattern gets a name of its own."""
    return f'{agent["name"]} agent'


def assign_tones(category_infos: dict[str, dict], skills: list[dict], bundles: list[dict], agents: list[dict]) -> None:
    """Give every collection its own tone and pass it to its skills and bundles."""
    for index, name in enumerate(ordered_collection_names(category_infos)):
        category_infos[name]["tone"] = index
    for skill in skills:
        skill["tone"] = category_infos[skill["stack"]]["tone"]
    for bundle in bundles:
        bundle["tone"] = bundle["skills"][0]["tone"] if bundle["skills"] else 0
    for index, agent in enumerate(agents):
        agent["tone"] = index


def pick_wall_skills(skills: list[dict]) -> list[dict]:
    """Take skills from every collection in turn, so that the home page picture shows the whole range."""
    places: dict[str, int] = {}
    ranked = []
    for skill in sorted(skills, key=lambda skill: hashlib.sha256(skill["name"].encode()).hexdigest()):
        place = places.get(skill["stack"], 0)
        places[skill["stack"]] = place + 1
        ranked.append((place, skill))
    return [skill for _, skill in sorted(ranked, key=lambda item: item[0])][:WALL_SIZE]


def render_skill_wall(skills: list[dict], root_prefix: str) -> str:
    """Show the catalog as one picture, with a tile that opens each skill."""
    tiles = "".join(
        f'<a href="{escape_html(root_prefix + skill["detail_path"])}" tabindex="-1" title="{escape_html(skill["title"])}">'
        f'{render_pattern(skill["name"], "tile", root_prefix, "wall-art")}</a>'
        for skill in pick_wall_skills(skills)
    )
    return f'<div class="skill-wall" aria-hidden="true">{tiles}</div>'


def render_hero_pattern(name: str, root_prefix: str) -> str:
    """Show the large pattern of a page with a link to the text that explains it. Phones get the wide version."""
    return (
        f'<figure class="hero-pattern"><picture><source media="(max-width: 680px)" srcset="{escape_html(root_prefix + pattern_path(name, "card"))}">'
        f'{render_pattern(name, "cover", root_prefix, "hero-art", lazy=False)}</picture>'
        f'<figcaption><a href="{escape_html(root_prefix + story_path(name, "cover"))}">Why this pattern</a></figcaption></figure>'
    )


def render_skill_card(skill: dict, root_prefix: str) -> str:
    """Render a skill card: name, author, summary, facts, install command."""
    detail_href = f"{root_prefix}{skill['detail_path']}"
    collection_href = f"{root_prefix}collections/{skill['collection_slug']}/"
    install_command = f"dotnet skills install {skill['short_name']}"
    summary = plain_text(preview_text(split_description(skill["description"])[0]))
    skill_type = skill.get("type", "Platform")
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
                (skill.get("credits") or {}).get("author", "ManagedCode"),
            ]
        )
    )
    token_count = int(skill.get("tokenCount", 0))
    return f"""
      <article class="directory-card skill-card {tone_class(skill)} is-clickable js-filter-card" data-collection="{escape_html(skill['stack'])}" data-type="{escape_html(skill_type)}" data-filtertext="{escape_html(filter_text)}" data-card-href="{escape_html(detail_href)}" tabindex="0" role="link" aria-label="Open {escape_html(skill['title'])} skill">
        {render_pattern(skill["name"], "card", root_prefix, "card-art")}
        <h3><a href="{escape_html(detail_href)}">{escape_html(skill['title'])}</a></h3>
        {render_card_source(skill)}
        <p class="card-summary">{escape_html(summary)}</p>
        <div class="card-meta">
          <a href="{escape_html(collection_href)}">{escape_html(skill['stack'])}</a>
          <span>{token_count:,} tokens</span>
        </div>
        {render_card_command(install_command)}
      </article>
    """.strip()


def render_agent_card(agent: dict, root_prefix: str, linked_skills: dict[str, dict]) -> str:
    """Render an orchestration agent card."""
    detail_href = f"{root_prefix}{agent['detail_path']}"
    install_command = f"agents install {agent['short_name']}"
    summary = plain_text(preview_text(split_description(agent["description"])[0], limit=150))
    filter_text = " ".join(
        dedupe_strings([agent["title"], agent["name"], agent["description"], *agent.get("skills", [])])
    )
    linked_count = len(agent.get("skills", []))
    meta = f'<div class="card-meta"><span>Works with {count_label(linked_count, "skill")}</span></div>' if linked_count else ""
    return f"""
      <article class="directory-card agent-card {tone_class(agent)} is-clickable js-filter-card" data-category="agents" data-filtertext="{escape_html(filter_text)}" data-card-href="{escape_html(detail_href)}" tabindex="0" role="link" aria-label="Open {escape_html(agent['title'])} agent">
        {render_pattern(agent_pattern(agent), "card", root_prefix, "card-art")}
        <h3><a href="{escape_html(detail_href)}">{escape_html(agent['title'])}</a></h3>
        {render_card_source(agent)}
        <p class="card-summary">{escape_html(summary)}</p>
        {meta}
        {render_card_command(install_command)}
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
    skill_count = len(category_info["skills"])
    return f"""
      <article class="directory-card category-card {tone_class(category_info)} is-clickable js-filter-card" data-collection="collection" data-filtertext="{escape_html(filter_text)}" data-card-href="{escape_html(detail_href)}" tabindex="0" role="link" aria-label="Open {escape_html(category_name)} collection">
        {render_pattern(category_name, "card", root_prefix, "card-art")}
        <h3><a href="{escape_html(detail_href)}">{escape_html(category_name)}</a></h3>
        <p class="card-summary">{escape_html(summary)}</p>
        <p class="card-number"><b>{skill_count}</b> {"skill" if skill_count == 1 else "skills"}</p>
      </article>
    """.strip()


def render_bundle_card(bundle: dict, root_prefix: str) -> str:
    """Render a bundle directory card."""
    detail_href = f"{root_prefix}{bundle['detail_path']}"
    summary = preview_text(bundle["description"], limit=150)
    install_command = bundle["install_command"]
    token_count = int(bundle.get("tokenCount", 0))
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
    return f"""
      <article class="directory-card bundle-card {tone_class(bundle)} is-clickable js-filter-card" data-category="{escape_html(bundle['kind'])}" data-filtertext="{escape_html(filter_text)}" data-card-href="{escape_html(detail_href)}" tabindex="0" role="link" aria-label="Open {escape_html(bundle['title'])} bundle">
        {render_pattern(bundle_pattern(bundle), "card", root_prefix, "card-art")}
        <h3><a href="{escape_html(detail_href)}">{escape_html(bundle['title'])}</a></h3>
        <p class="card-summary">{escape_html(summary)}</p>
        <div class="card-meta">
          <span>{count_label(len(bundle['skills']), "skill")}</span>
          <span>{token_count:,} tokens</span>
        </div>
        {render_card_command(install_command)}
      </article>
    """.strip()


def ordered_collection_names(category_infos: dict[str, dict]) -> list[str]:
    """Render collection names in stable taxonomy order."""
    return sorted(
        category_infos,
        key=lambda name: (category_infos[name].get("order", len(category_infos)), name.casefold(), name),
    )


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
    """Render the empty result of a search, with a way out."""
    return (
        f'<div class="empty-state is-hidden" id="listing-empty"><p>{escape_html(message)}</p>'
        '<button type="button" class="button button-ghost" data-clear-search>Clear search</button></div>'
    )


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
    root_prefix: str,
    title: str,
    description: str = "",
    *,
    empty_message: str,
) -> str:
    """Render a skill directory section. Long lists get their own search field."""
    cards_html = "\n".join(render_skill_card(skill, root_prefix) for skill in skills)
    toolbar_html = ""
    empty_state_html = ""
    if len(skills) >= SEARCHABLE_LIST_SIZE:
        toolbar_html = """
          <div class="listing-toolbar">
            <input class="search-input" id="search-input" type="search" placeholder="Search by name, author, or topic" aria-label="Search skills" autocomplete="off">
          </div>
        """.strip()
        empty_state_html = render_empty_state(empty_message)

    return f"""
      <section class="section-stack">
        {render_section_header(title, description)}
        {toolbar_html}
        <div class="directory-grid" id="listing-grid">
          {cards_html}
        </div>
        {empty_state_html}
      </section>
    """.strip()


def render_agent_listing_section(agents: list[dict], root_prefix: str, linked_skills: dict[str, dict]) -> str:
    """Render the agents that work with one collection."""
    cards_html = "\n".join(render_agent_card(agent, root_prefix, linked_skills) for agent in agents)
    return f"""
      <section class="section-stack">
        {render_section_header("Agents for this area", "An agent takes a broad task and picks the skills for it.", [("All agents", f"{root_prefix}agents/")])}
        <div class="directory-grid agent-grid">
          {cards_html}
        </div>
      </section>
    """.strip()


def render_category_listing_section(category_infos: dict[str, dict], root_prefix: str) -> str:
    """Render the collection index of the home page as names and counts."""
    items = "".join(
        f'<li><a href="{escape_html(root_prefix)}collections/{escape_html(category_infos[name]["slug"])}/">'
        f'{render_pattern(name, "tile", root_prefix, "row-art")}<span>{escape_html(name)}</span><span class="area-count">{len(category_infos[name]["skills"])}'
        f'<span class="visually-hidden"> skills</span></span></a></li>'
        for name in ordered_collection_names(category_infos)
    )
    return f"""
      <section class="section-stack">
        {render_section_header(
            "Browse by collection",
            f"{len(category_infos)} areas of .NET, with the number of skills in each.",
            [("All collections", f"{root_prefix}collections/")],
        )}
        <ul class="area-list">{items}</ul>
      </section>
    """.strip()


def render_bundle_listing_section(bundles: list[dict], total: int, root_prefix: str) -> str:
    """Render the bundle section of the home page."""
    if not bundles:
        return ""
    cards_html = "\n".join(render_bundle_card(bundle, root_prefix) for bundle in bundles)
    return f"""
      <section class="section-stack">
        {render_section_header(
            "Ready-made bundles",
            "A bundle installs a set of related skills with one command.",
            [(f"All {total} bundles", f"{root_prefix}bundles/")],
        )}
        <div class="directory-grid bundle-directory-grid">
          {cards_html}
        </div>
      </section>
    """.strip()


def render_quickstart_panel() -> str:
    """Render the quick start as three colored steps for the first screen of the home page."""
    steps = [
        ("Get the CLI, once per machine", "dotnet tool install --global dotnet-skills"),
        ("Add the skills that match your NuGet packages", "dotnet skills install --auto"),
        ("Or browse the catalog and choose yourself", "dotnet skills"),
    ]
    items = "".join(
        f'<li class="tone-{TONES[index]}">{render_pattern(command, "tile", "", "step-art", lazy=False)}'
        f'<div><p>{escape_html(label)}</p><code>{render_command_text(command)}</code></div>'
        f'{render_copy_button(command, "qs-copy")}</li>'
        for index, (label, command) in enumerate(steps)
    )
    return f"""
          <section class="quick-start" aria-labelledby="quick-start">
            <h2 class="action-label" id="quick-start">Install from your terminal</h2>
            <ol>{items}</ol>
          </section>
    """.strip()


def render_support_panel(root_prefix: str) -> str:
    """Render a compact supported-platforms panel."""
    platforms = [
        ("Agent Skills", "AS", ".agents/skills", "~/.agents/skills"),
        ("Claude Code", "CC", ".claude/skills", "~/.claude/skills"),
        ("GitHub Copilot", "GH", ".github/skills", "~/.copilot/skills"),
        ("Gemini", "GM", ".gemini/skills", "~/.gemini/skills"),
        ("Codex", "CX", ".codex/skills", "~/.codex/skills"),
        ("Junie", "JN", ".junie/skills", "~/.junie/skills"),
        ("Grok Build", "GB", ".grok/skills", "~/.grok/skills"),
    ]
    rows = "".join(
        f"""
              <tr>
                <td><span class="platform-mark" aria-hidden="true">{escape_html(mark)}</span>{escape_html(name)}</td>
                <td data-label="In a project"><code>{escape_html(project_path)}</code></td>
                <td data-label="For your user"><code>{escape_html(user_path)}</code></td>
              </tr>"""
        for name, mark, project_path, user_path in platforms
    )

    return f"""
      <section class="section-stack">
        {render_section_header(
            "Works with your coding assistant",
            "The CLI finds the platform you use and installs skills into its native folder.",
        )}
        <div class="platform-table-wrap">
          <table class="platform-table">
            <thead><tr><th>Platform</th><th>In a project</th><th>For your user</th></tr></thead>
            <tbody>{rows}
            </tbody>
          </table>
        </div>
      </section>
      {render_services_line()}
    """.strip()


def render_home_page(
    skills: list[dict],
    bundles: list[dict],
    agents: list[dict],
    category_infos: dict[str, dict],
    credits: list[dict],
    release_tag: str,
    root_prefix: str,
) -> tuple[str, dict]:
    """Render the root landing page."""
    search = f"""
        <form class="home-search" role="search" action="{root_prefix}skills/" method="get">
          <input class="search-input" id="search-input" name="q" type="search" placeholder="Try Blazor, EF Core, or performance" autocomplete="off" aria-controls="home-search-results">
          <button class="button button-primary" type="submit">Search</button>
        </form>
        <p class="action-note action-links">
          <a href="{root_prefix}skills/">All {len(skills)} skills</a>
          <a href="{root_prefix}collections/">{len(category_infos)} collections</a>
          <a href="{root_prefix}bundles/">{len(bundles)} bundles</a>
          <a href="{root_prefix}agents/">{len(agents)} agents</a>
        </p>
    """
    hero = f"""
      <section class="page-hero">
        <h1 class="page-title">{len(skills)} <mark>.NET&nbsp;skills</mark> for your AI&nbsp;coding assistant</h1>
        <div class="home-hero-grid">
          <div>
            <p class="page-lead">A skill is a set of written instructions that Claude Code, GitHub Copilot, Codex, or Gemini loads when a task needs it. Find one here, see who wrote it, and install it with one command.</p>
            {render_action_panel("Find a skill", search, "search-input")}
          </div>
          {render_quickstart_panel()}
        </div>
        <p class="release-line">
          <span>Open source, MIT</span>
          <span>Release {escape_html(release_tag)}</span>
          <a href="{escape_html(DEFAULT_NUGET_PACKAGE_URL)}" target="_blank" rel="noopener noreferrer" data-nuget-package-id="dotnet-skills">NuGet tool</a>
        </p>
      </section>
      {render_skill_wall(skills, root_prefix)}
    """

    search_results = f"""
      <section class="section-stack home-search-results" id="home-search-results" aria-labelledby="home-search-title" hidden>
        <div class="section-header">
          <h2 id="home-search-title">Search results</h2>
          <div class="section-side"><p id="listing-count" role="status"></p></div>
        </div>
        <div class="directory-grid" id="listing-grid">
          {' '.join(render_skill_card(skill, root_prefix) for skill in skills)}
        </div>
        {render_empty_state("No skills match this search. Try a framework, a package, or a topic.")}
      </section>
    """

    sections = [
        hero,
        search_results,
        render_authors_section(skills, credits, root_prefix),
        render_category_listing_section(category_infos, root_prefix),
        render_bundle_listing_section(bundles[:4], len(bundles), root_prefix),
        render_agent_rows_section(agents, root_prefix),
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


SECTION_TITLES = {
    "Trigger On": "When to use it",
    "Deliver": "What it delivers",
    "Validate": "How to check the result",
    "Load References": "References",
}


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
    labels = split_description(skill["description"])[1]
    scope = [
        f"<p><strong>{title}</strong> {escape_html(plain_text(labels[label]))}</p>"
        for title, label in (("Good for:", "USE FOR"), ("Not for:", "DO NOT USE FOR"))
        if label in labels
    ]

    for section_name in priority:
        lines = skill["sections"].get(section_name)
        if not lines:
            continue
        renderer = render_reference_links if section_name in {"References", "Load References", "Documentation"} else render_markdown_lines
        rendered.append((SECTION_TITLES.get(section_name, section_name), renderer(lines)))

    if skill["sections"].get("Trigger On"):
        # The skill lists its own triggers, so repeating them from the description adds nothing.
        scope = [line for line in scope if not line.startswith("<p><strong>Good for:")]

    if scope:
        when_to_use = SECTION_TITLES["Trigger On"]
        existing = "".join(content for title, content in rendered if title == when_to_use)
        rendered = [
            (when_to_use, existing + "".join(scope)),
            *(entry for entry in rendered if entry[0] != when_to_use),
        ]
    return rendered


def render_outline(entry_document: dict, file_name: str = "SKILL.md") -> str:
    """Show what a document covers when its headings do not follow this catalog's section names."""
    outline = entry_document.get("outline", [])
    if not outline:
        return ""

    def heading_link(entry: dict) -> str:
        return (
            f'<a href="{escape_html(entry_document["document_url"] + "#" + entry["anchor"])}" target="_blank" '
            f'rel="noopener noreferrer">{escape_html(plain_text(entry["title"]))}</a>'
        )

    items = []
    for entry in outline:
        children = "".join(f"<li>{heading_link(child)}</li>" for child in entry["children"])
        items.append(f'<li>{heading_link(entry)}{f"<ul>{children}</ul>" if children else ""}</li>')
    owner = "the original" if entry_document.get("credits") else "the full"
    return f"""
          <section>
            <h2>What's inside</h2>
            <p>Each topic opens in {owner} {escape_html(file_name)}.</p>
            <ul class="outline">{"".join(items)}</ul>
          </section>
    """.strip()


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
        rendered.append((SECTION_TITLES.get(section_name, section_name), render_markdown_lines(lines)))

    return rendered


def render_skill_bridge_cta(from_skill: str = "", imported: bool = False) -> str:
    """Render the ServicesBridge component at the footer/end of every skill page."""
    skill_attr = f' data-from-skill="{escape_html(from_skill)}"' if from_skill else ""
    claim = "ManagedCode builds production .NET systems." if imported else "These are the skills our senior team ships with."
    return f"""
          <section class="services-bridge" data-services-bridge{skill_attr}>
            <p class="services-bridge__text">{claim} Want us to build your system? <a class="services-bridge__link" href="https://managed-code.com/services/ai-agents" target="_blank" rel="noopener noreferrer" data-cta="skills-bridge"{skill_attr}>Book a 15-min call.</a></p>
          </section>
    """.strip()


def render_skill_detail_page(skill: dict, related_skills: list[dict], related_agents: list[dict], root_prefix: str) -> str:
    """Render a full skill page."""
    sections = select_skill_sections(skill)
    sections_html = "".join(f'<section><h2>{escape_html(title)}</h2>{content}</section>' for title, content in sections)
    has_guidance = any(title != SECTION_TITLES["Trigger On"] for title, _ in sections)
    outline_html = "" if has_guidance else render_outline(skill)
    related_skill_cards = "\n".join(render_skill_card(candidate, root_prefix) for candidate in related_skills[:3])
    related_agent_cards = "\n".join(
        render_agent_card(agent, root_prefix, {skill["name"]: skill for skill in related_skills + [skill]})
        for agent in related_agents[:3]
    )
    collection_href = f"{root_prefix}collections/{skill['collection_slug']}/"
    version = skill["version"]
    facts = [
        ("Collection", f'<a href="{escape_html(collection_href)}">{escape_html(skill["stack"])}</a>'),
        ("Lane", escape_html(skill.get("lane", ""))),
        ("Size", f"{int(skill.get('tokenCount', 0)):,} tokens"),
        ("Version", f'<span title="{escape_html(version)}">{escape_html(version.split("+", 1)[0])}</span>'),
        ("Full text", render_external_link("SKILL.md", skill["document_url"])),
        ("Catalog copy", render_external_link("GitHub", skill["source_url"])),
    ]
    details_card = f'<div class="sidebar-card"><h2>Details</h2>{render_fact_list(facts)}</div>'
    compatibility = escape_html(skill.get("compatibility", "Works with current .NET projects."))
    compatibility_card = f'<div class="sidebar-card"><h2>Compatibility</h2><p>{compatibility}</p></div>'
    body = render_detail_body(
        outline_html + sections_html,
        [render_upstream_sidebar(skill, "Project it covers"), details_card, compatibility_card, render_nuget_sidebar(skill)],
    )

    return f"""
      <section class="page-hero detail-hero {tone_class(skill)}">
        <div class="hero-top">
        <div>
        {render_breadcrumb([("Home", root_prefix or "./"), ("Skills", f"{root_prefix}skills/"), (skill["title"], None)])}
        <h1 class="page-title">{escape_html(skill['title'])}</h1>
        {render_byline(skill)}
        <p class="page-lead">{escape_html(plain_text(split_description(skill['description'])[0]))}</p>
        </div>
        {render_hero_pattern(skill["name"], root_prefix)}
        </div>
        {render_install_panel("Install this skill", f"dotnet skills install {skill['short_name']}", render_cli_note())}
      </section>

      {body}

      {render_related_section("Related skills", related_skill_cards, [(f"All {skill['stack']} skills", collection_href)])}
      {render_related_section("Related agents", related_agent_cards, [("All agents", f"{root_prefix}agents/")], "agent-grid")}
      {render_skill_bridge_cta(skill.get("name", ""), imported=bool(skill.get("credits")))}
    """.strip()


def render_related_section(title: str, cards_html: str, links: list[tuple[str, str]], grid_class: str = "") -> str:
    """Render related cards below a detail page."""
    if not cards_html:
        return ""
    return f"""
      <section class="section-stack">
        {render_section_header(title, links=links)}
        <div class="directory-grid {grid_class}">
          {cards_html}
        </div>
      </section>
    """.strip()


def render_agent_detail_page(agent: dict, linked_skills: list[dict], root_prefix: str) -> str:
    """Render a full orchestration agent page."""
    sections_html = "".join(
        f'<section><h2>{escape_html(title)}</h2>{content}</section>' for title, content in select_agent_sections(agent)
    ) or render_outline(agent, "AGENT.md")
    skill_cards = "\n".join(render_skill_card(skill, root_prefix) for skill in linked_skills)
    facts = [
        ("Linked skills", str(len(linked_skills)) if linked_skills else ""),
        ("Full text", render_external_link("AGENT.md", agent["document_url"])),
        ("Catalog copy", render_external_link("GitHub", agent["source_url"])),
    ]
    short_name = agent["short_name"]
    cli_command = render_inline_command("dotnet tool install --global agents")
    also_command = render_inline_command(f"dotnet agents install {short_name}")
    body = render_detail_body(
        sections_html,
        [
            render_upstream_sidebar(agent, "Project it covers"),
            f'<div class="sidebar-card"><h2>Details</h2>{render_fact_list(facts)}</div>',
        ],
    )

    return f"""
      <section class="page-hero detail-hero {tone_class(agent)}">
        <div class="hero-top">
        <div>
        {render_breadcrumb([("Home", root_prefix or "./"), ("Agents", f"{root_prefix}agents/"), (agent["title"], None)])}
        <h1 class="page-title">{escape_html(agent['title'])}</h1>
        {render_byline(agent)}
        <p class="page-lead">{escape_html(plain_text(split_description(agent['description'])[0]))}</p>
        </div>
        {render_hero_pattern(agent_pattern(agent), root_prefix)}
        </div>
        {render_install_panel("Install this agent", f"agents install {short_name}", f"First time here? Run {cli_command} once. Or run {also_command} with the dotnet-agents tool.")}
      </section>

      {body}

      {render_related_section("Linked skills", skill_cards, [("All skills", f"{root_prefix}skills/")])}
      {render_skill_bridge_cta(agent.get("name", ""), imported=bool(agent.get("credits")))}
    """.strip()


def render_category_detail_page(category_name: str, category_info: dict, root_prefix: str) -> tuple[str, dict]:
    """Render a collection landing page."""
    skills = category_info["skills"]
    agents = category_info["related_agents"]
    hero = f"""
      <section class="page-hero {tone_class(category_info)}">
        <div class="hero-top">
        <div>
        {render_breadcrumb([("Home", root_prefix or "./"), ("Collections", f"{root_prefix}collections/"), (category_name, None)])}
        <h1 class="page-title"><mark>{escape_html(category_name)}</mark> {"skills" if ".NET" in category_name else ".NET skills"}</h1>
        <p class="page-lead">{escape_html(category_info['description'])}</p>
        </div>
        {render_hero_pattern(category_name, root_prefix)}
        </div>
      </section>
    """
    related_agents_section = (
        render_agent_listing_section(agents, root_prefix, {skill["name"]: skill for skill in skills}) if agents else ""
    )
    body = "\n".join(
        [
            hero,
            render_skill_listing_section(
                skills,
                root_prefix,
                count_label(len(skills), "skill"),
                empty_message=f"No {category_name} skills match this search.",
            ),
            related_agents_section,
        ]
    )

    page_data = {
        "querySyncPath": "",
        "skills": build_skill_payload(skills, root_prefix),
    }
    return body, page_data


def render_categories_index_page(category_infos: dict[str, dict], root_prefix: str) -> str:
    """Render the collection hub page."""
    cards_html = "\n".join(
        render_category_card(name, category_infos[name], root_prefix) for name in ordered_collection_names(category_infos)
    )
    return f"""
      <section class="page-hero">
        <h1 class="page-title"><mark>{len(category_infos)}</mark> collections</h1>
        <p class="page-lead">A collection gathers the skills for one area of .NET so you can browse and compare them. To install several skills with one command, use a <a href="{root_prefix}bundles/">bundle</a>.</p>
      </section>
      <section class="section-stack">
        <h2 class="visually-hidden">All collections</h2>
        <div class="directory-grid collection-grid">
          {cards_html}
        </div>
      </section>
    """.strip()


def render_skills_index_page(skills: list[dict], category_infos: dict[str, dict], root_prefix: str) -> tuple[str, dict]:
    """Render the dedicated skill directory page."""
    controls = f"""
        <div class="search-controls">
          <input class="search-input" id="search-input" type="search" placeholder="Search by name, author, or topic" autocomplete="off">
          {render_collection_select(category_infos)}
        </div>
    """
    cards_html = "\n".join(render_skill_card(skill, root_prefix) for skill in lead_with_every_author(skills))
    author_count = len(group_skills_by_author(skills))
    body = f"""
      <section class="page-hero">
        <h1 class="page-title">All {len(skills)} skills</h1>
        {render_action_panel("Find a skill", controls, "search-input")}
      </section>
      <section class="section-stack">
        <h2 class="visually-hidden">Skills</h2>
        <p class="listing-count" id="listing-count" role="status">{len(skills)} skills from {author_count} authors and teams</p>
        <div class="directory-grid" id="listing-grid">
          {cards_html}
        </div>
        {render_empty_state("No skills match this search. Try a framework, a package, or a topic.")}
        <div class="show-all"><button type="button" class="button button-primary" id="show-all" data-page-size="{DIRECTORY_PAGE_SIZE}" hidden>Show all {len(skills)} skills</button></div>
      </section>
      {render_services_line()}
    """.strip()

    page_data = {
        "querySyncPath": "skills/",
        "skills": build_skill_payload(skills, root_prefix),
    }
    return body, page_data


def render_bundles_index_page(bundles: list[dict], root_prefix: str) -> tuple[str, dict]:
    """Render the bundle directory page."""
    cards_html = "\n".join(render_bundle_card(bundle, root_prefix) for bundle in bundles)
    body = f"""
      <section class="page-hero">
        <h1 class="page-title"><mark>{len(bundles)}</mark> bundles</h1>
        <p class="page-lead">A bundle installs a set of related skills with one command. To browse single skills by area, open <a href="{root_prefix}collections/">collections</a>.</p>
      </section>
      <section class="section-stack">
        <h2 class="visually-hidden">All bundles</h2>
        <div class="filter-tabs">{render_bundle_filter_tabs()}</div>
        <div class="directory-grid bundle-directory-grid">
          {cards_html}
        </div>
        {render_empty_state("No bundles match this filter.")}
      </section>
    """.strip()

    page_data = {
        "querySyncPath": "bundles/",
    }
    return body, page_data


def render_bundle_detail_page(bundle: dict, root_prefix: str) -> str:
    """Render a bundle detail page."""
    token_count = int(bundle.get("tokenCount", 0))
    included_skills = render_skill_listing_section(
        bundle["skills"],
        root_prefix,
        "Included skills",
        "The bundle command installs exactly these skills.",
        empty_message="No skills in this bundle match this search.",
    )

    return f"""
      <section class="page-hero detail-hero {tone_class(bundle)}">
        <div class="hero-top">
        <div>
        {render_breadcrumb([("Home", root_prefix or "./"), ("Bundles", f"{root_prefix}bundles/"), (bundle["title"], None)])}
        <h1 class="page-title">{escape_html(bundle["title"])}</h1>
        <p class="byline"><span class="byline-author">{count_label(len(bundle["skills"]), "skill")}, {token_count:,} tokens</span></p>
        <p class="page-lead">{escape_html(bundle["description"])}</p>
        </div>
        {render_hero_pattern(bundle_pattern(bundle), root_prefix)}
        </div>
        {render_install_panel("Install this bundle", bundle["install_command"], render_cli_note())}
      </section>

      {included_skills}
      {render_skill_bridge_cta(bundle.get("name", ""), imported=any(skill.get("credits") for skill in bundle["skills"]))}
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
            f'<tr class="nuget-table-row {tone_class(skill)} js-filter-card" data-filtertext="{escape_html(filter_text)}">'
            f'<td class="nuget-table-id">{render_nuget_signal_list(skill)}</td>'
            f'<td class="nuget-table-skill"><a href="{escape_html(skill_href)}">{escape_html(skill["title"])}</a></td>'
            f'<td class="nuget-table-cmd">{render_card_command(f"dotnet skills install {skill["short_name"]}")}</td>'
            f'</tr>'
        )

    rows_html = "\n".join(rows)
    search = '<input class="search-input" id="search-input" type="search" placeholder="Try xunit, Orleans, or Microsoft.EntityFrameworkCore" autocomplete="off">'

    body = f"""
      <section class="page-hero">
        <h1 class="page-title">NuGet packages</h1>
        <p class="page-lead">Run <code>dotnet skills install --auto</code> and the CLI matches the packages in your .csproj to skills. {len(skills_with_packages)} skills are linked to {package_signal_count} package names or prefixes.</p>
        {render_action_panel("Find a skill by package", search, "search-input")}
      </section>
      <section class="section-stack">
        <h2 class="visually-hidden">Packages and their skills</h2>
        <p class="listing-count" id="listing-count" role="status">{len(skills_with_packages)} skills</p>
        <div class="nuget-table-wrap">
          <table class="nuget-table">
            <thead>
              <tr>
                <th>NuGet packages or prefixes</th>
                <th>Skill</th>
                <th>Install command</th>
              </tr>
            </thead>
            <tbody id="listing-grid">
              {rows_html}
            </tbody>
          </table>
        </div>
        {render_empty_state("No skill is linked to this package yet.")}
      </section>
    """.strip()

    page_data: dict = {
        "querySyncPath": "packages/",
    }
    return body, page_data


def render_agents_index_page(agents: list[dict], skills: list[dict], root_prefix: str) -> str:
    """Render the orchestration agent hub page."""
    linked_skills = {skill["name"]: skill for skill in skills}
    cards_html = "\n".join(render_agent_card(agent, root_prefix, linked_skills) for agent in agents)
    return f"""
      <section class="page-hero">
        <h1 class="page-title"><mark>{len(agents)}</mark> agents</h1>
        <p class="page-lead">An agent takes a broad task, such as a code review or an upgrade, and picks the skills for it.</p>
      </section>
      <section class="section-stack">
        <h2 class="visually-hidden">All agents</h2>
        <div class="directory-grid agent-grid">
          {cards_html}
        </div>
      </section>
      {render_services_line()}
    """.strip()


def render_credits_blocks(credits: list[dict]) -> str:
    """Render README credits as HTML tables."""
    blocks_html = []
    for block in credits:
        headers_html = "".join(f"<th>{escape_html(header)}</th>" for header in block["headers"])
        rows_html = "".join(
            "<tr>"
            + "".join(
                f'<td data-label="{escape_html(header)}">{render_inline_markdown(cell)}</td>'
                for header, cell in zip(block["headers"], row, strict=True)
            )
            + "</tr>"
            for row in block["rows"]
        )
        blocks_html.append(
            f"""
              <div class="credits-block">
                <h3>{escape_html(block['title'])}</h3>
                <div class="credits-table-wrap">
                  <table class="credits-table">
                    <thead><tr>{headers_html}</tr></thead>
                    <tbody>{rows_html}</tbody>
                  </table>
                </div>
              </div>
            """.strip()
        )
    return f"""
      <section class="section-stack" id="credits">
        {render_section_header("Credits", "The people and projects behind the skills in this catalog.")}
        {"".join(blocks_html)}
      </section>
    """.strip()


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
      <section class="page-hero">
        <h1 class="page-title">About the <mark>dotnet-skills</mark> catalog</h1>
        <p class="page-lead">An open source catalog of .NET skills for AI coding assistants. Some skills are written here, others are imported from their authors with full credit.</p>
        <div class="metric-grid">
          {render_metric_card(str(len(skills)), "Skills")}
          {render_metric_card(str(len(bundles)), "Bundles")}
          {render_metric_card(str(len(agents)), "Agents")}
          {render_metric_card(str(len(category_infos)), "Collections")}
        </div>
        <p class="release-line"><span>Open source, MIT</span><span>Release {escape_html(release_tag)}</span></p>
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
            <h2>Who writes the skills</h2>
            <p>Skills written in this repository are marked <strong>Maintained by ManagedCode</strong>. Imported skills belong to their authors. Their pages name the author, link to the original repository and license, and show the exact revision that the catalog ships. The text is copied unchanged. See the <a href="#credits">credits</a>.</p>
          </section>
          <section>
            <h2>More commands</h2>
            <ul>
              <li><code>dotnet skills</code> opens the catalog in your terminal.</li>
              <li><code>dotnet skills install bundle quality</code> installs a set of related skills.</li>
              <li><code>dotnet skills update</code> refreshes the skills you installed.</li>
              <li><code>dotnet skills catalog tokens --catalog-root .</code> shows how many tokens each skill uses.</li>
            </ul>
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
            <p>Package manifests carry package-level metadata such as <code>links.repository</code>, <code>links.docs</code>, and <code>links.nuget</code>. Imported packages also carry <code>credits</code> with the original author and license. Skill-specific metadata such as <code>version</code>, <code>category</code>, <code>packages</code>, and <code>package_prefix</code> belongs in the nearest sibling manifest next to that <code>SKILL.md</code>. <code>SKILL.md</code> should stay focused on routing, workflow, deliverables, and validation instead of duplicating catalog metadata.</p>
          </section>
        </div>
        <aside class="sidebar-stack">
          <div class="sidebar-card">
            <h2>Explore</h2>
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
            <h2>Contribute</h2>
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


def build_authorship_json_ld(site_url: str, item: dict) -> dict:
    """Name the original author, license, and source of an import; this catalog otherwise."""
    credits = item.get("credits")
    if not credits:
        return {
            "author": {"@id": f"{site_url}#organization"},
            "license": f"{GITHUB_REPOSITORY_URL}/blob/main/LICENSE",
        }
    return {
        "author": {"@type": credits["authorType"], "name": credits["author"], "url": credits["authorUrl"]},
        "license": credits["licenseUrl"],
        "isBasedOn": item["links"]["repository"],
    }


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
            **build_authorship_json_ld(site_url, skill),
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


def bundle_stylesheets(output_assets: Path) -> None:
    """Inline the CSS modules into site.css, so a page never renders with half of its styles.

    The page links site.css with the asset version, which covers every module at once.
    """
    site_css_path = output_assets / "site.css"
    stylesheet = site_css_path.read_text(encoding="utf-8")

    def inline_module(match: re.Match[str]) -> str:
        return (output_assets / match.group(1)).read_text(encoding="utf-8").strip() + "\n"

    stylesheet = re.sub(r'@import url\("([^"?]+\.css)"\);', inline_module, stylesheet)
    site_css_path.write_text(stylesheet, encoding="utf-8")
    shutil.rmtree(output_assets / "css")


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
    assign_tones(category_infos, skills, bundles, agents)
    add_group("collections", list(category_infos))
    add_group("skills", [skill["name"] for skill in lead_with_every_author(skills)])
    add_group("bundles", [bundle_pattern(bundle) for bundle in bundles])
    add_group("agents", [agent_pattern(agent) for agent in agents])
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
        author: str = "ManagedCode",
    ) -> None:
        root_prefix = relative_root_prefix(path)
        canonical_url = build_absolute_url(site_url, path)
        root_href = "./" if not root_prefix else root_prefix
        page_html = render_page(
            template,
            {
                "page_title": escape_html(title),
                "page_description": escape_html(description),
                "page_author": escape_html(author),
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
                "footer_art": render_pattern("dotnet-skills", "strip", root_prefix, "footer-art"),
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

    root_body, root_page_data = render_home_page(skills, bundles, agents, category_infos, credits, release_tag, "")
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

    bundles_body, bundles_page_data = render_bundles_index_page(bundles, "../")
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

    categories_body = render_categories_index_page(category_infos, "../")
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
        related_skills.sort(key=lambda candidate: candidate.get("lane") != skill.get("lane"))
        related_agents = [
            agent for agent in agents if skill["name"] in set(agent.get("skills", []))
        ]
        root_prefix = "../../"
        skill_body = render_skill_detail_page(skill, related_skills, related_agents, root_prefix)
        add_page(
            path=skill["detail_path"],
            title=f"{skill['title']} skill | dotnet-skills",
            description=page_description(skill),
            author=skill.get("credits", {}).get("author", "ManagedCode"),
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
        agent_json_ld = build_article_json_ld(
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
        )
        agent_json_ld[0].update(build_authorship_json_ld(site_url, agent))
        add_page(
            path=agent["detail_path"],
            title=f"{agent['title']} agent | dotnet-skills",
            description=page_description(agent),
            author=agent.get("credits", {}).get("author", "ManagedCode"),
            keywords=["dotnet agent", agent["title"], "orchestration agent", *[skill["short_name"] for skill in linked_skills[:4]]],
            body_class="page-agents",
            main_content=agent_body,
            json_ld=agent_json_ld,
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
    bundle_stylesheets(output_assets)
    print(f"Copied assets to {output_assets}")
    print(f"Drew {write_patterns(OUTPUT_DIR)} patterns")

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
