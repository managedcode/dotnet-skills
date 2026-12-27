"""A worked visual question, made entirely from its type. No external artwork.

Run with --font path/to/Medium.ttf --sheet proof.png or --movie proof.mp4.
Use a sans with ordinary width. A deliberate silent exercise at 60 fps.
To compare ink joins on your own type use --ink "close" --sheet ink.png.
"""

import argparse
import math
from functools import cached_property
from pathlib import Path

import graphic as g
import kinetic as kt
import numpy as np
import skia as sk
import stage

FRAME = (1920, 1080)
FPS, SECONDS = 60, 8
BLUE, INK, MILK = 0xFF5974FF, 0xFF101434, 0xFFF4F6FF
POSES = (10, 52, 96, 110, 135, 192, 230, 268, 319, 341, 385, 448)


def paint(rgb):
    return sk.Paint(AntiAlias=True, Color=rgb)


def ease(f, a, b):
    p = max(0.0, min(1.0, (f - a) / (b - a)))
    return p * p * p * (10 + p * (6 * p - 15))


class Study:
    def __init__(self, font):
        question = kt.title(
            font, "Which blue looks lighter?", size=112, tracking=-0.033
        )
        self.ask = kt.Phrase(question, ["Which", "blue", "looks lighter?"])
        self.gap = g.Slot(question, "Which", "looks lighter?")
        self.sample = self.ask.parts[1]
        x_min, _, x_max, _ = self.sample.ink
        self.scale = 584 / (x_max - x_min)
        self.split = g.Wipe(FRAME, [68, 38, -40, -68, -40, 38, 68], reverse=True)
        self.same = kt.title(font, "Same blue.", size=120, tracking=-0.03)
        last = kt.title(font, "Only the background changed.", size=91, tracking=-0.03)
        self.answer = g.Flex(last.path, step=3)
        profile = 168 * np.cos(np.linspace(0, math.pi, 65))
        self.swap = g.Wipe(FRAME, profile, axis="y", reverse=True, bleed=24)
        self.close = g.Wipe(FRAME, -profile, bleed=205)
        self.blue, self.dark, self.light = map(paint, (BLUE, INK, MILK))

    def grounds(self, c, f):
        # The field crosses the two fixed words at different instants.
        c.clear(INK)
        c.drawRect(sk.Rect.MakeXYWH(960, 0, 960, 1080), self.light)
        if f > 163:
            c.save()
            c.clipPath(self.swap.at(ease(f, 163, 219)).path(), doAntiAlias=True)
            c.drawPaint(self.light)
            c.drawRect(sk.Rect.MakeXYWH(960, 0, 960, 1080), self.dark)
            c.restore()

    @cached_property
    def pigment(self):
        # Both words live in one crop at half scale. Keep their edges aligned.
        surface = sk.Surface(772, 192)
        c = surface.getCanvas()
        c.clear(0)
        x, y = self.sample.anchor()
        for center in (146, 626):
            c.save()
            c.translate(center, 96)
            c.scale(self.scale / 2, self.scale / 2)
            c.translate(-x, -y)
            c.drawPath(self.sample.path, self.blue)
            c.restore()
        mask = surface.makeImageSnapshot().toarray()[:, :, 3].astype(float) / 255.0
        edge = 1 - np.abs(np.linspace(-1, 1, 772))
        bow = 0.24 * np.cos(np.linspace(-math.pi / 2, math.pi / 2, 192)) ** 2
        return mask, edge - bow[:, None]

    def join(self, c, f):
        # Cover the original ink. A curved leading edge joins the two samples.
        p = ease(f, 245, 286)
        ink, edge = self.pigment
        front = np.clip(0.5 + (1.54 * p - 0.27 - edge) * 386, 0, 1)
        radius = 9.5 * math.sin(math.pi * p) ** 1.25
        joined = g.bleed(np.maximum(ink, front), radius)
        g.cover(c, joined, self.blue, (188, 348, 1732, 732))

    def samples(self, c, f):
        cx, cy = self.sample.anchor()
        release = ease(f, 76, 105)
        if release < 1:
            self.gap.at(extra=2710 * release).draw(c, self.light)
        split = ease(f, 89, 123)
        size = 1 + (self.scale - 1) * ease(f, 80, 120)
        origin = cx + (480 - cx) * release
        for side in range(2):
            c.save()
            if side and split < 1:
                seam = self.split.at(0.5 * split, relief=math.sin(math.pi * split))
                c.clipPath(seam.path(), doAntiAlias=True)
                c.drawPaint(self.light)
            x = 1440 + 365 * (1 - split) if side else origin
            c.translate(x, cy + (540 - cy) * release)
            c.scale(size, size)
            c.translate(-cx, -cy)
            c.drawPath(self.sample.path, self.blue)
            c.restore()

    def compare(self, c, f):
        if f < 76:
            c.clear(INK)
            for i, word in enumerate(
                self.ask.read(
                    f, (-7, 5, 23), half=2.5, offset=(37, 22), balance=True, lead=6
                )
            ):
                word.draw(c, BLUE if i == 1 else MILK, blur=8)
            return
        if f < 123:
            c.clear(INK)
        else:
            self.grounds(c, f)
        if f <= 245:
            self.samples(c, f)
            return
        if f < 286:
            self.join(c, f)
            return

        depth = 192 + 390 * ease(f, 326, 365)
        flank = 188 * (1 - ease(f, 318, 353))
        c.drawRect(
            sk.Rect.MakeLTRB(flank, 540 - depth, 1920 - flank, 540 + depth), self.blue
        )
        dy = 320 * (1 - ease(f, 279, 308))
        c.save()
        c.clipRect(sk.Rect.MakeLTRB(0, 540 - depth, 1920, 540 + depth))
        c.translate(0, dy)
        c.drawPath(self.same.path, self.light)
        c.restore()

    def draw(self, c, f):
        if f < 358:
            self.compare(c, f)
            return
        # Let the outgoing and incoming outlines cross precisely the same edge.
        p = ease(f, 358, 412)
        edge = self.close.at(p)
        if p < 1:
            c.clear(BLUE)
            c.drawPath(self.same.path, self.light)
            c.save()
            c.clipPath(edge.path(), doAntiAlias=True)
        c.drawPaint(self.light)
        c.drawPath(self.answer.pull(edge, reach=181, shift=61), self.blue)
        if p < 1:
            c.restore()

    def image(self, f, height):
        width = height * 16 // 9
        surface = sk.Surface(width, height)
        c = surface.getCanvas()
        c.scale(height / 1080, height / 1080)
        self.draw(c, f)
        return surface.makeImageSnapshot()

    def sheet(self, path):
        surface = sk.Surface(1296, 552)
        c = surface.getCanvas()
        c.clear(0xFF747887)
        for i, f in enumerate(POSES):
            c.drawImage(self.image(f, 180), 2 + i % 4 * 324, 2 + i // 4 * 184)
        png = surface.makeImageSnapshot().encodeToData(sk.kPNG, 100)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as fp:
            fp.write(bytes(png))

    def movie(self, path, height, samples):
        def picture(t, i):
            return g.rgb(self.image(t * FPS, height))

        stage.render(
            picture,
            path,
            SECONDS,
            width=height * 16 // 9,
            height=height,
            fps=FPS,
            samples=samples,
            shutter=0.34,
            threads=2,
        )


def ink_sheet(font, text, path, *, size=96, radii=(4, 9, 15)):
    """Two treatments on the same ink. Draw one pixel per mask pixel."""
    import lettering as lt

    if not math.isfinite(size) or not 12 <= size <= 220:
        raise ValueError("Choose a type size between 12 and 220 pixels.")
    if len(radii) != 3 or not all(math.isfinite(x) and 0 < x <= 80 for x in radii):
        raise ValueError("Provide three positive radii up to 80 mask pixels.")
    line = lt.shape(font, text, tracking=-0.026, axes=lt.check_face(font))
    x_min, t, x_max, b = line.place(size, 0, 0).ink
    margin = max(30, math.ceil(2 * max(radii)) + 3)
    w = max(312, 2 * math.ceil((x_max - x_min) / 2 + margin))
    h = max(174, 2 * math.ceil((b - t) / 2 + margin + 18))
    if w > 740:
        raise ValueError(
            "Use a word or short phrase. Keep the ink inside a 740 px crop."
        )
    sample = line.place(size, w / 2, h / 2 - 9, align=0.5, center_ink=True)
    mask = kt.ink_mask(sample, (0, 0, w, h))
    # Keep one wave fixed. Only the radius and the operation change.
    y, x = np.ogrid[:h, :w]
    edge = sample.ink[3] + 1.5 + 0.39 * size * ((x + 0.5) * 2 / w - 1) ** 2
    field = np.clip(y + 1 - edge, 0, 1)
    whole = np.maximum(mask, field)
    gap, inset = 6, 32
    width = 2 * inset + 4 * w + 3 * gap
    panel = sk.Surface(width, 2 * h + 268)
    c = panel.getCanvas()
    c.clear(INK)
    light, blue = paint(MILK), paint(0xFF143EDA)
    meta = paint(0xFFB7C1E5)

    def label(value, px, x, y, color=light, align=0.0):
        phrase = lt.shape(font, value, tracking=-0.02)
        c.drawPath(phrase.place(px, x, y, align=align, center_ink=True).path, color)

    label("Ink at contact", 35, inset, 49)
    label(f"{size:g} px   /   1 : 1", 22, width - inset, 49, meta, 1)
    label("Bleed", 24, inset, 111)
    label("Bridge", 24, inset, 197 + h)
    for col, radius in enumerate((0, *radii)):
        left = inset + col * (w + gap)
        name = "Original" if not col else f"{radius:g} px"
        label(name, 19, left + w / 2, 111, meta, 0.5)
        label(name, 19, left + w / 2, 197 + h, meta, 0.5)
        for top, ink in (
            (140, g.bleed(whole, radius)),
            (226 + h, g.bridge(mask, field, radius)),
        ):
            c.drawRect(sk.Rect.MakeXYWH(left, top, w, h), light)
            g.cover(c, ink, blue, (left, top, left + w, top + h))
    png = panel.makeImageSnapshot().encodeToData(sk.kPNG, 100)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as fp:
        fp.write(bytes(png))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument(
        "--sheet", type=Path, help="PNG showing twelve stages or an ink test"
    )
    parser.add_argument(
        "--ink", metavar="WORD", help="Test the selected word against a moving edge"
    )
    parser.add_argument("--size", type=float, help="Em size for --ink, default 96 px")
    parser.add_argument(
        "--radii", type=float, nargs=3, help="Radii in mask pixels for --ink"
    )
    parser.add_argument("--movie", type=Path, help="silent eight-second MP4")
    parser.add_argument(
        "--height", type=int, choices=(360, 540, 720, 1080), default=540
    )
    parser.add_argument("--samples", type=int, choices=range(1, 9), default=2)
    args = parser.parse_args()
    if not (args.sheet or args.movie):
        parser.error("Choose --sheet or --movie or both.")
    for dest, suffix in ((args.sheet, ".png"), (args.movie, ".mp4")):
        if dest and (dest.exists() or dest.suffix.lower() != suffix):
            parser.error(f"Choose an unused {suffix} path for {dest}.")
    if args.ink is not None:
        if not args.sheet or args.movie:
            parser.error("Use --ink with a new --sheet PNG only.")
        try:
            ink_sheet(
                args.font,
                args.ink,
                args.sheet,
                size=args.size if args.size is not None else 96,
                radii=args.radii or (4, 9, 15),
            )
        except ValueError as exc:
            parser.error(str(exc))
        return
    if args.size is not None or args.radii is not None:
        parser.error("--size and --radii apply to --ink.")
    study = Study(args.font)
    if args.sheet:
        study.sheet(args.sheet)
    if args.movie:
        study.movie(args.movie, args.height, args.samples)


if __name__ == "__main__":
    main()
