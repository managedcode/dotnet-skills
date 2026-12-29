"""Give every catalog entry its Ukrainian pattern on the public site.

Vizerunok (https://github.com/managedcode/Vizerunok) draws the patterns. The same name always gets
the same picture, and a text file next to every picture explains why it looks this way.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from html import escape
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ("dotnet", "run", "scripts/draw_patterns.cs")
# One large historical motif in .NET violet: a page shows many patterns at once, and small ones flicker.
STYLE = {
    "mix": "one", "theme": "managed-code-soft", "scheme": "repeat", "grid": 1, "variety": 1,
    "figure": "round", "roundness": 0.9, "calm": 0.65,
}
SIZES = {"tile": (24, 24), "card": (72, 24), "cover": (72, 72), "strip": (432, 24)}

_requested: dict[str, dict] = {}
_groups: dict[str, tuple[str, int]] = {}


def add_group(group: str, names: list[str]) -> None:
    """Name the entries that stand together on a page. Neighbors in a group never get the same kind of pattern."""
    for name in names:
        _groups.setdefault(name, (group, len(_groups)))


def pattern_path(name: str, shape: str) -> str:
    """Return the site path of a pattern and remember that a page uses it."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if slug != name:  # "Azure Functions" is a collection, and "azure-functions" is a skill.
        slug += "-" + hashlib.sha256(name.encode()).hexdigest()[:6]
    path = f"assets/patterns/{slug}-{shape}.svg"
    _requested[path] = {"id": path, "name": name, "shape": shape, **STYLE}
    return path


def render_pattern(name: str, shape: str, root_prefix: str, css_class: str, lazy: bool = True) -> str:
    """Render the picture of one catalog entry. It repeats the name next to it, so it has no alt text."""
    width, height = SIZES[shape]
    loading = ' loading="lazy" decoding="async"' if lazy else ""
    return (
        f'<img class="{css_class}" src="{escape(root_prefix + pattern_path(name, shape))}?v=ASSET_VERSION_PLACEHOLDER" alt="" '
        f'width="{width}" height="{height}"{loading}>'
    )


def story_path(name: str, shape: str) -> str:
    """Return the site path of the text that explains a pattern."""
    return pattern_path(name, shape).removesuffix(".svg") + ".txt"


def write_patterns(output_dir: Path) -> int:
    """Draw every pattern that the pages use and write its picture and its story."""
    requests = [
        {**request, **({"group": _groups[request["name"]][0]} if request["name"] in _groups else {})}
        for request in sorted(_requested.values(), key=lambda item: _groups.get(item["name"], ("", len(_groups)))[1])
    ]
    result = subprocess.run(
        GENERATOR,
        input=json.dumps(requests, ensure_ascii=False),
        cwd=REPO_ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Vizerunok failed.\n{result.stdout.strip()}\n{result.stderr.strip()}")
    patterns = json.loads(result.stdout)
    for pattern in patterns:
        picture = output_dir / pattern["id"]
        picture.parent.mkdir(parents=True, exist_ok=True)
        picture.write_text(pattern["svg"], encoding="utf-8")
        # Keep the history and its sources without the CLI reproduction instructions.
        paragraphs = pattern["story"].strip().split("\n\n")
        story = "\n\n".join(part for part in paragraphs if not part.startswith("To draw this again, use Vizerunok "))
        picture.with_suffix(".txt").write_text(story + "\n", encoding="utf-8")
    missing = _requested.keys() - {pattern["id"] for pattern in patterns}
    if missing:
        raise RuntimeError(f"Vizerunok did not draw {', '.join(sorted(missing))}")
    return len(patterns)
