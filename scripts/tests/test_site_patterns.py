from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import generate_pages
import site_patterns


class SitePatternTests(unittest.TestCase):
    def setUp(self) -> None:
        for state in (site_patterns._requested, site_patterns._groups):
            patcher = mock.patch.dict(state, clear=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_picture_and_story_stand_next_to_each_other(self) -> None:
        drawn = {"svg": "<svg/>", "explanation": {"english": "Why", "ukrainian": "Чому"}}

        def generator(command, **options):
            items = json.loads(options["input"])
            self.assertEqual([("aspire", "card")], [(item["name"], item["shape"]) for item in items])
            return subprocess.CompletedProcess(command, 0, json.dumps([{"id": items[0]["id"], **drawn}]), "")

        image = site_patterns.render_pattern("aspire", "card", "../", "card-art")
        self.assertIn('src="../assets/patterns/aspire-card.svg"', image)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(subprocess, "run", generator):
            self.assertEqual(1, site_patterns.write_patterns(Path(folder)))
            self.assertEqual("<svg/>", (Path(folder) / "assets/patterns/aspire-card.svg").read_text())
            self.assertEqual("Why\n", (Path(folder) / site_patterns.story_path("aspire", "card")).read_text())

    def test_entries_that_stand_together_are_sent_as_a_group_in_page_order(self) -> None:
        site_patterns.add_group("collection", ["Web", "Aspire"])
        for name in ("footer", "Aspire", "Web"):
            site_patterns.pattern_path(name, "tile")
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "")) as run:
            self.assertRaises(RuntimeError, site_patterns.write_patterns, Path("unused"))
        sent = json.loads(run.call_args.kwargs["input"])
        self.assertEqual([("Web", "collection"), ("Aspire", "collection"), ("footer", None)], [(item["name"], item.get("group")) for item in sent])

    def test_failed_or_missing_patterns_stop_the_build(self) -> None:
        site_patterns.pattern_path("aspire", "card")
        for result in (subprocess.CompletedProcess([], 1, "", "no tool"), subprocess.CompletedProcess([], 0, "[]", "")):
            with mock.patch.object(subprocess, "run", return_value=result), self.assertRaises(RuntimeError):
                site_patterns.write_patterns(Path("unused"))

    def test_different_names_never_share_a_file(self) -> None:
        names = ("azure-functions", "Azure Functions", "C#", "C", "c")
        self.assertEqual(len(names), len({site_patterns.pattern_path(name, "tile") for name in names}))

    def test_skills_and_bundles_use_the_tone_of_their_collection(self) -> None:
        skills = [{"stack": "Web"}, {"stack": "Testing"}]
        infos = {"Web": {"order": 0}, "Testing": {"order": 1}}
        bundles = [{"skills": [skills[1]]}]
        generate_pages.assign_tones(infos, skills, bundles, [])
        self.assertEqual(["tone-violet", "tone-pink"], [generate_pages.tone_class(skill) for skill in skills])
        self.assertEqual("tone-pink", generate_pages.tone_class(bundles[0]))

    def test_the_wall_takes_skills_from_every_collection(self) -> None:
        skills = [{"name": f"web-{n}", "stack": "Web"} for n in range(100)] + [{"name": "nunit", "stack": "Testing"}]
        wall = generate_pages.pick_wall_skills(skills)
        self.assertEqual(generate_pages.WALL_SIZE, len(wall))
        self.assertIn("nunit", [skill["name"] for skill in wall])


if __name__ == "__main__":
    unittest.main()
