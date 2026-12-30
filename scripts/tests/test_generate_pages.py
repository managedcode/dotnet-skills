from __future__ import annotations

import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import generate_pages


class CustomDomainTests(unittest.TestCase):
    def test_only_github_pages_hosts_skip_cname(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            cname = Path(directory) / "CNAME"
            with patch.object(generate_pages, "CNAME_PATH", cname):
                for url in ("https://github.io/", "https://ManagedCode.GitHub.io.:443/skills/"):
                    generate_pages.maybe_write_cname(url)
                    self.assertFalse(cname.exists())
                generate_pages.maybe_write_cname("https://skills-notgithub.io:443/")
                self.assertEqual("skills-notgithub.io\n", cname.read_text())


class UpstreamRepositoryRenderingTests(unittest.TestCase):
    def test_game_mechanics_links_to_the_pinned_guide_and_discloses_access(self) -> None:
        selected = [s for s in generate_pages.collect_skills() if s["name"] == "game-mechanics"]
        skill, = generate_pages.load_skill_documents(selected, "https://example.com/")
        page = generate_pages.render_skill_detail_page(skill, [], [], "../../")
        self.assertRegex(skill["document_url"], r"^https://github\.com/luisMDev/game-mechanics-skill/blob/[0-9a-f]{40}/skills/game-mechanics/SKILL\.md$")
        self.assertIn(f'href="{skill["document_url"]}"', page)
        self.assertIn("Gogna (packaged by LuisMDev)", page)
        self.assertIn("No redistribution license stated", page)
        self.assertIn("links to the original guide", page)
        self.assertNotIn("copied unchanged", page)
        self.assertNotIn("license", generate_pages.build_authorship_json_ld("https://example.com/", skill))

    def test_repositories_in_nested_references_are_exposed_without_rewriting_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            skill_dir = Path(directory)
            entrypoint = "# Skill\n[Tool](https://github.com/owner/tool/tree/main/docs)\n"
            (skill_dir / "SKILL.md").write_text(entrypoint, encoding="utf-8")
            references = skill_dir / "references" / "nested"
            references.mkdir(parents=True)
            reference = """# Sources
https://github.com/OWNER/TOOL/issues/1
[Compiler](https://raw.githubusercontent.com/dotnet/roslyn/main/README.md)
[Other](https://gitlab.com/group/subgroup/project/-/blob/main/README.md)
[Mirror](https://codeberg.org/owner/mirror.git)
[Profile](https://github.com/owner)
[Topic](https://github.com/topics/dotnet)
[Docs](https://learn.microsoft.com/dotnet/)
[Catalog](https://github.com/managedcode/dotnet-skills/tree/main/catalog)
"""
            reference_path = references / "sources.md"
            reference_path.write_text(reference, encoding="utf-8")

            repositories = generate_pages.referenced_repositories(skill_dir)

            self.assertEqual(entrypoint, (skill_dir / "SKILL.md").read_text(encoding="utf-8"))
            self.assertEqual(reference, reference_path.read_text(encoding="utf-8"))
        self.assertEqual([
            "https://github.com/owner/tool",
            "https://github.com/dotnet/roslyn",
            "https://gitlab.com/group/subgroup/project",
            "https://codeberg.org/owner/mirror",
        ], repositories)

    def test_manifest_links_remain_primary_and_reference_only_links_render(self) -> None:
        skill = {
            "links": {
                "repository": "https://github.com/Owner/Tool/",
                "docs": "https://example.com/docs",
                "nuget": "https://www.nuget.org/packages/Tool",
            },
            "referenced_repositories": ["https://github.com/owner/tool", "https://github.com/dotnet/roslyn"],
        }
        links = generate_pages.build_upstream_links(skill)
        self.assertEqual("Repository", links[0][0])
        self.assertEqual(4, len(links))
        rendered = generate_pages.render_upstream_sidebar(skill)
        for _, url in links:
            self.assertIn(f'href="{url}"', rendered)
        reference_only = generate_pages.render_upstream_sidebar({
            "referenced_repositories": ["https://github.com/dotnet/roslyn"],
        })
        self.assertIn('href="https://github.com/dotnet/roslyn"', reference_only)

    def test_roslynk_and_nuget_manager_have_original_project_links(self) -> None:
        skills = generate_pages.collect_skills()
        selected = [skill for skill in skills if skill["name"] in {"roslynk", "nuget-package-manager"}]
        documents = generate_pages.load_skill_documents(selected, "https://example.com/")
        expected = {
            "roslynk": "https://github.com/mrpmorris/Roslynk",
            "nuget-package-manager": "https://github.com/managedcode/NuGetPackageManager",
        }
        self.assertEqual(set(expected), {skill["name"] for skill in documents})
        for skill, payload in zip(documents, generate_pages.build_skill_payload(documents, "../"), strict=True):
            with self.subTest(skill=skill["name"]):
                repository = expected[skill["name"]]
                self.assertIn(f'href="{repository}"', generate_pages.render_upstream_sidebar(skill))
                self.assertIn(f'href="{repository}"', generate_pages.render_skill_card(skill, "../"))
                self.assertIn({"label": "Repository", "url": repository}, payload["upstreamLinks"])


class ImportedCreditsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        selected = [
            skill for skill in generate_pages.collect_skills() if skill["name"] in {"blazing-fast-dotnet", "aspire"}
        ]
        documents = generate_pages.load_skill_documents(selected, "https://example.com/")
        cls.skills = {skill["name"]: skill for skill in documents}

    def test_imported_page_credits_author_repository_and_license(self) -> None:
        skill = self.skills["blazing-fast-dotnet"]
        page = generate_pages.render_skill_detail_page(skill, [], [], "../../")
        byline = page.split('<p class="byline">', 1)[1].split("</p>", 1)[0]
        source_card = page.split("<h2>Original source</h2>", 1)[1].split("</div>\n", 1)[0]
        for surface in (byline, source_card):
            with self.subTest(surface=surface[:40]):
                self.assertIn(">Egor Bogatov</a>", surface)
                self.assertIn('href="https://github.com/EgorBo/BlazingFastDotnet"', surface)
                self.assertIn('href="https://github.com/EgorBo/BlazingFastDotnet/blob/main/LICENSE"', surface)
                self.assertNotIn("ManagedCode", surface)
        self.assertNotIn("our senior team ships with", page)
        self.assertIn(">Egor Bogatov</a>", generate_pages.render_skill_card(skill, "../"))

    def test_mentioned_repositories_stay_apart_from_the_source(self) -> None:
        sidebar = generate_pages.render_upstream_sidebar(self.skills["blazing-fast-dotnet"])
        source_card, mentions_card = sidebar.split("<h2>Also mentioned</h2>", 1)
        self.assertIn('href="https://github.com/dotnet/runtime"', mentions_card)
        self.assertNotIn('href="https://github.com/dotnet/runtime"', source_card)
        self.assertNotIn('href="https://github.com/EgorBo/BlazingFastDotnet"', mentions_card)

    def test_structured_data_names_the_original_author(self) -> None:
        imported = generate_pages.build_skill_json_ld("https://example.com/", self.skills["blazing-fast-dotnet"], [])[0]
        self.assertEqual(
            {"@type": "Person", "name": "Egor Bogatov", "url": "https://github.com/EgorBo"}, imported["author"]
        )
        self.assertEqual("https://github.com/EgorBo/BlazingFastDotnet", imported["isBasedOn"])
        self.assertIn("EgorBo/BlazingFastDotnet", imported["license"])
        local = generate_pages.build_skill_json_ld("https://example.com/", self.skills["aspire"], [])[0]
        self.assertEqual({"@id": "https://example.com/#organization"}, local["author"])
        self.assertNotIn("isBasedOn", local)

    def test_local_skill_is_not_credited_to_the_project_it_covers(self) -> None:
        byline = generate_pages.render_byline(self.skills["aspire"])
        self.assertIn("Maintained by", byline)
        self.assertIn(">ManagedCode</a>", byline)
        self.assertIn("Covers", byline)

    def test_every_card_names_an_author(self) -> None:
        for name, author in (("blazing-fast-dotnet", "Egor Bogatov"), ("aspire", "ManagedCode")):
            with self.subTest(skill=name):
                card = generate_pages.render_skill_card(self.skills[name], "../")
                self.assertRegex(card, rf'<span class="card-author">by <a [^>]+>{author}</a></span>')

    def test_home_lists_every_author_with_what_they_added(self) -> None:
        section = generate_pages.render_authors_section(
            list(self.skills.values()), generate_pages.parse_credits_from_readme(), ""
        )
        imported, local = section.split("<li>")[1:]
        self.assertIn(">Egor Bogatov</a>", imported)
        self.assertIn(".NET performance tuning", imported)
        self.assertIn(">ManagedCode</a>", local)
        self.assertIn("1 of the 2 skills come from outside authors", section)

    def test_directory_opens_with_one_skill_per_author(self) -> None:
        skills = [
            {"name": name, "credits": {"author": author} if author else None}
            for name, author in (("a", ""), ("b", ""), ("c", "One"), ("d", "One"), ("e", "Two"))
        ]
        ordered = [skill["name"] for skill in generate_pages.lead_with_every_author(skills)]
        self.assertEqual(["c", "e", "a", "b", "d"], ordered)

    def test_imported_outline_opens_the_pinned_original(self) -> None:
        skill = self.skills["blazing-fast-dotnet"]
        self.assertRegex(
            skill["document_url"], r"^https://github\.com/EgorBo/BlazingFastDotnet/blob/[0-9a-f]{40}/SKILL\.md$"
        )
        outline = generate_pages.render_outline(skill)
        self.assertIn(f'href="{skill["document_url"]}#aspnet-core"', outline)

    def test_readme_credits_keep_their_own_headers(self) -> None:
        blocks = {block["title"]: block for block in generate_pages.parse_credits_from_readme()}
        self.assertEqual(["Source", "Author", "License", "What it adds"], blocks["Imported skills"]["headers"])
        for title, block in blocks.items():
            with self.subTest(block=title):
                self.assertNotIn(block["headers"], block["rows"])
        rendered = generate_pages.render_credits_blocks(generate_pages.parse_credits_from_readme())
        self.assertIn('id="credits"', rendered)
        self.assertNotIn("<td data-label=\"Source\">Source", rendered)


class MarkdownPresentationTests(unittest.TestCase):
    def test_outline_groups_by_the_two_levels_below_the_title(self) -> None:
        single = "# Title\n## First\n### Child\n```bash\n# comment\n```\n## Contents\n### Hidden\n## First\n"
        self.assertEqual(
            [("First", "first", ["Child"]), ("First", "first-1", [])],
            [(e["title"], e["anchor"], [c["title"] for c in e["children"]]) for e in generate_pages.markdown_outline(single)],
        )
        parts = "# Title\n# Part A\n## One\n### Deep\n# Part B\n"
        self.assertEqual(
            [("Part A", ["One"]), ("Part B", [])],
            [(e["title"], [c["title"] for c in e["children"]]) for e in generate_pages.markdown_outline(parts)],
        )

    def test_relative_links_open_the_source_document(self) -> None:
        source = "https://github.com/o/r/blob/abc/skills/x/SKILL.md"
        text = "See [a](references/a.md), [b](https://example.com/b), and [c](#part)."
        self.assertEqual(
            "See [a](https://github.com/o/r/blob/abc/skills/x/references/a.md), "
            f"[b](https://example.com/b), and [c]({source}#part).",
            generate_pages.absolutize_links(text, source),
        )

    def test_routing_labels_are_separated_from_the_summary(self) -> None:
        lead, labels = generate_pages.split_description("Do work. USE FOR: a, b. DO NOT USE FOR: c.")
        self.assertEqual("Do work.", lead)
        self.assertEqual({"USE FOR", "DO NOT USE FOR"}, set(labels))


class PackageSignalRenderingTests(unittest.TestCase):
    def test_delimited_prefix_is_consistent_across_public_surfaces(self) -> None:
        skill = {
            "name": "avalonia",
            "short_name": "avalonia",
            "title": "Avalonia",
            "description": "Build Avalonia apps.",
            "detail_url": "skills/avalonia/",
            "lastmod": "2026-10-10",
            "path": "catalog/Frameworks/Avalonia/skills/avalonia",
            "stack": "Desktop & UI",
            "packages": ["Avalonia"],
            "package_prefix": "Avalonia.",
        }
        sidebar = generate_pages.render_nuget_sidebar(skill)
        cards = generate_pages.render_nuget_signal_list(skill)
        index = generate_pages.build_nuget_package_index([skill])
        structured = generate_pages.build_skill_json_ld("https://example.com/", skill, [])
        for rendered in [sidebar, cards, str(index), str(structured)]:
            with self.subTest(surface=rendered[:50]):
                self.assertIn("Avalonia.*", rendered)
                self.assertNotIn("Avalonia..*", rendered)
        self.assertEqual("Avalonia.", skill["package_prefix"])


if __name__ == "__main__":
    unittest.main()
