"""Draw the pattern picture of the README and the social card with the pinned Vizerunok tool.

Run it after a change of the tool version:

    dotnet tool restore
    python3 scripts/draw_brand_art.py

The picture shows the patterns that the site gives to these skills. The text file next to it explains every pattern.
Social networks do not show SVG files, so save the card as assets/social-card.png (1200 x 630) as well.
"""

from __future__ import annotations

import json
import re
import subprocess

from site_patterns import GENERATOR, REPO_ROOT, STYLE

COVER = "dotnet-skills"
SKILLS = ["aspire", "blazor", "orleans", "entity-framework-core", "maui", "grpc", "aspnet-core", "signalr"]
README_ART = REPO_ROOT / "docs" / "images" / "patterns.svg"
SOCIAL_CARD = REPO_ROOT / "github-pages" / "assets" / "social-card.svg"


def draw() -> list[dict]:
    """Return the cover of the project and one tile per skill. A group never repeats a kind of pattern."""
    requests = [{"id": COVER, "name": COVER, "shape": "cover", "group": "brand", **STYLE}]
    requests += [{"id": name, "name": name, "shape": "tile", "group": "brand", **STYLE} for name in SKILLS]
    result = subprocess.run(
        GENERATOR, input=json.dumps(requests), cwd=REPO_ROOT, capture_output=True, encoding="utf-8", check=True
    )
    return json.loads(result.stdout)


def place(svg: str, x: int, y: int, size: int) -> str:
    """Put one pattern into a larger picture."""
    return re.sub(r"^<svg [^>]*(viewBox=\"[^\"]+\")[^>]*>", rf'<svg x="{x}" y="{y}" width="{size}" height="{size}" \1>', svg)


def main() -> None:
    cover, *tiles = draw()
    art = place(cover["svg"], 0, 0, 400) + "".join(
        place(tile["svg"], 400 + index % 4 * 200, index // 4 * 200, 200) for index, tile in enumerate(tiles)
    )
    README_ART.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 400" role="img">'
        f"<title>Ukrainian folk patterns drawn from the names of .NET skills</title>{art}</svg>\n",
        encoding="utf-8",
    )
    README_ART.with_suffix(".txt").write_text(
        "\n\n".join(pattern["explanation"]["english"].strip() for pattern in (cover, *tiles)) + "\n", encoding="utf-8"
    )

    # The card shows the cover above two tiles, in the place of the old picture.
    card = SOCIAL_CARD.read_text(encoding="utf-8")
    art = place(cover["svg"], 780, 0, 420) + place(tiles[0]["svg"], 780, 420, 210) + place(tiles[1]["svg"], 990, 420, 210)
    card = re.sub(r"<g id=\"art\">.*?</g><!-- art -->", lambda _: f'<g id="art">{art}</g><!-- art -->', card, flags=re.S)
    SOCIAL_CARD.write_text(card, encoding="utf-8")


if __name__ == "__main__":
    main()
