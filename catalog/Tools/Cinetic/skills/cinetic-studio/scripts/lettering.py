"""Measured product labels and single-line captions with Skia and HarfBuzz.

Use one horizontal script and direction per run. Shape the complete line, then
choose words or clusters to animate. Opening measurement uses NumPy. The optional
signed distance field also uses SciPy.
"""

import argparse
import math
import re
from dataclasses import dataclass
from functools import cached_property, lru_cache
from itertools import pairwise
from pathlib import Path

import skia as sk
import uharfbuzz as hb


@dataclass(frozen=True)
class FontReport:
    """Clues from the actual face. Some fonts are missing or mislabeling this metadata."""

    family: str
    verdict: str
    evidence: str
    axes: tuple
    weight: int = 0
    width: int = 0

    @property
    def blocked(self):
        return self.verdict in ("serif", "script")


def _classify(family, os2):
    # OpenType OS/2 sFamilyClass (high byte) and the first two PANOSE bytes.
    # bSerifStyle has this meaning only for Latin Text. Flared ends need a human eye.
    ibm, pan, style = (os2[30], os2[32], os2[33]) if len(os2) >= 34 else (0, 0, 0)
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", family).lower()
    name = re.sub(r"\bsans[\s-]*serif\b", "sans", name)
    if ibm == 10 or pan == 3 or re.search(r"\b(script|handwriting|cursive|calligraphy)\b", name):
        verdict = "script"
    elif (
        ibm in (1, 2, 3, 4, 5, 7)
        or pan == 2
        and 2 <= style <= 10
        or re.search(r"\b(serif|slab|didone)\b", name)
    ):
        verdict = "serif"
    elif pan == 2 and style == 14:
        verdict = "inspect"
    elif ibm == 8 or pan == 2 and style in (11, 12, 13) or re.search(r"\bsans\b", name):
        verdict = "sans"
    else:
        verdict = "inspect"
    return verdict, f"OS/2 class {ibm}, PANOSE {pan} {style}"


@lru_cache(maxsize=12)
def _load(file, stamp):
    data = Path(file).read_bytes()
    face = hb.Face(data)
    tf = sk.Typeface.MakeFromData(sk.Data.MakeWithCopy(data))
    if not tf or not face.glyph_count or face.upem != tf.getUnitsPerEm():
        raise ValueError(f"Use a readable TTF or OTF outline font: {file}")
    family = tf.getFamilyName()
    os2 = face.reference_table("OS/2").data
    verdict, evidence = _classify(family, os2)
    axes = tuple((a.tag, a.min_value, a.default_value, a.max_value) for a in face.axis_infos)
    weight = int.from_bytes(os2[4:6], "big")
    width = int.from_bytes(os2[6:8], "big")
    return face, tf, FontReport(family, verdict, evidence, axes, weight, width)


def _identity(file):
    p = Path(file).resolve(strict=True)
    stat = p.stat()
    return str(p), (stat.st_mtime_ns, stat.st_size)


def font_report(file):
    """Read the embedded family, classification signals and variable axis ranges."""
    return _load(*_identity(file))[2]


@lru_cache(maxsize=24)
def _instance(file, stamp, axes):
    face, tf, report = _load(file, stamp)
    if report.blocked:
        raise ValueError(
            f"{report.family} is flagged as {report.verdict} ({report.evidence}). "
            "Choose a sans face for all on-screen type."
        )
    font = hb.Font(face)
    if axes:
        limits = {tag: (lo, hi) for tag, lo, _, hi in report.axes}
        for tag, value in axes:
            if tag not in limits:
                raise ValueError(f"No {tag!r} axis on {report.family}. Available: {report.axes}")
            lo, hi = limits[tag]
            if not lo <= value <= hi:
                raise ValueError(f"{tag} must be in [{lo}, {hi}] on {report.family}.")
        # Both shaping advances and the drawn contours must use the same instance.
        font.set_variations(dict(axes))
        position = sk.FontArguments.VariationPosition
        coords = position.Coordinates(
            [position.Coordinate(int.from_bytes(k.encode("ascii"), "big"), v) for k, v in axes]
        )
        where = position(coords)
        args = sk.FontArguments().setVariationDesignPosition(where)
        tf = tf.makeClone(args)
        if not tf:
            raise ValueError(f"Could not instantiate {report.family} at {axes}.")
    return font, sk.Font(tf, face.upem), face.upem


@dataclass(frozen=True)
class Opening:
    """A rectangular window in local drawing coordinates through a counter or solid ink."""

    center: tuple
    width: float
    height: float

    def cover(self, width, height):
        """Uniform scale needed to clear an unrotated viewport when pinned at its center."""
        if width <= 0 or height <= 0:
            raise ValueError("Positive viewport dimensions required.")
        return max(width / self.width, height / self.height)


INK_GLSL = """
// Texture row zero maps to the top of the original path. Units match the drawing.
float inkDistance(sampler2D atlas, vec4 xywh, vec2 atPoint) {
    vec2 h = 0.5 / vec2(textureSize(atlas, 0));
    vec2 uv = (atPoint - xywh.xy) / xywh.zw;
    vec2 q = clamp(uv, h, 1.0 - h);
    float d = textureLod(atlas, q, 0.0).r;
    vec2 delta = (uv - q) * xywh.zw;
    // The padded border is positive. Compare the sampled sign explicitly.
    // Fast GPU arithmetic may give a tiny nonzero delta even in the interior.
    return d < 0.0 ? d : length(vec3(d, delta));
}

float inkSolid(float distanceXY, float z, float depth, float bevel) {
    vec2 p = vec2(distanceXY, abs(z) - depth * 0.5) + bevel;
    return min(max(p.x, p.y), 0.0) + length(max(p, 0.0)) - bevel;
}
"""


@dataclass(frozen=True)
class Field:
    """Signed distance in original drawing units. Texture row zero is the top edge."""

    data: object
    xywh: tuple
    texel: float

    def at(self, x, y):
        """Bilinear sample. Outside the texture, return a conservative positive distance."""
        import numpy as np

        h, w = self.data.shape
        ox, oy, _, _ = self.xywh
        u, v = (np.asarray(x) - ox) / self.texel - 0.5, (np.asarray(y) - oy) / self.texel - 0.5
        a, b = np.clip(u, 0, w - 1), np.clip(v, 0, h - 1)
        i, j = np.minimum(a.astype(int), w - 2), np.minimum(b.astype(int), h - 2)
        tx, ty = a - i, b - j
        d = (1 - ty) * ((1 - tx) * self.data[j, i] + tx * self.data[j, i + 1])
        d += ty * ((1 - tx) * self.data[j + 1, i] + tx * self.data[j + 1, i + 1])
        outside = self.texel * np.hypot(u - a, v - b)
        return np.where(outside > 0, np.hypot(d, outside), d)

    def solid(self, x, y, z, depth, bevel=0):
        """Distance to a symmetric extrusion. The bevel stays inside the original outline."""
        import numpy as np

        if not (0 < depth < math.inf and 0 <= bevel <= depth / 2):
            raise ValueError("Use a positive thickness and a bevel up to half that thickness.")
        a = self.at(x, y) + bevel
        b = np.abs(z) - depth / 2 + bevel
        return (
            np.hypot(np.maximum(a, 0), np.maximum(b, 0)) + np.minimum(np.maximum(a, b), 0) - bevel
        )


def field(path, resolution=768):
    """Sample the resolved boundary once. Works with a shaped path or custom vector art."""
    import numpy as np
    from scipy.spatial import cKDTree

    if not isinstance(resolution, int) or resolution < 32 or path.isInverseFillType():
        raise ValueError("Use a finite filled path and an integer resolution of at least 32.")
    outline = sk.Simplify(path)
    if not outline or outline.isEmpty() or not outline.isFinite():
        raise ValueError("No visible outline.")
    bounds = outline.computeTightBounds()
    step = max(bounds.width(), bounds.height()) / resolution
    if not math.isfinite(step) or step <= 0:
        raise ValueError("Degenerate outline.")
    ox, oy = bounds.left() - 4 * step, bounds.top() - 4 * step
    w, h = math.ceil(bounds.width() / step) + 8, math.ceil(bounds.height() / step) + 8
    m = sk.PathMeasure(outline, True, max(1, 16 / step))
    points = []
    while True:
        length = m.getLength()
        n = math.ceil(6 * length / step)
        for i in range(n):
            point, _ = m.getPosTan(i * length / n)
            points.append((point.x(), point.y()))
        if not m.nextContour():
            break
    if not points:
        raise ValueError("No boundary to sample.")
    tree = cKDTree(points)
    # Keep temporary storage bounded even for a long poster or a close-up.
    data = np.empty((h, w), dtype="f4")
    rows = max(1, 32768 // w)
    for row in range(0, h, rows):
        y, x = np.mgrid[row : min(row + rows, h), :w]
        coords = np.stack((ox + (x + 0.5) * step, oy + (y + 0.5) * step), axis=-1)
        data[row : row + rows] = tree.query(coords, workers=1)[0]
    surface = sk.Surface(w, h)
    canvas = surface.getCanvas()
    canvas.clear(0)
    canvas.scale(1 / step, 1 / step)
    canvas.translate(-ox, -oy)
    canvas.drawPath(outline, sk.Paint(Color=0xFFFFFFFF, AntiAlias=True))
    inside = surface.makeImageSnapshot().toarray()[:, :, 3] >= 128
    # Use the curve to resolve thin strokes, sharp corners and barely covered texels.
    for y, x in zip(*np.where(data < step)):
        inside[y, x] = outline.contains(ox + (x + 0.5) * step, oy + (y + 0.5) * step)
    data[inside] *= -1
    return Field(data, (ox, oy, w * step, h * step), step)


@dataclass(frozen=True)
class Ink:
    path: sk.Path
    left: float
    baseline: float
    advance: float
    text: str
    start: int

    @property
    def ink(self):
        """Actual outline bounds, excluding any added strokes, glow and shadows."""
        b = self.path.computeTightBounds()
        return b.left(), b.top(), b.right(), b.bottom()

    def fits(self, box, inset=0):
        """Box is left, top, right, bottom in the same space as the placed text."""
        l, t, r, b = box
        x, y, X, Y = self.ink
        return l + inset <= x and t + inset <= y and X <= r - inset and Y <= b - inset

    def anchor(self, u=0.5, v=0.5):
        """A point on the visible bounds. (0,0) is top left, (1,1) bottom right."""
        l, t, r, b = self.ink
        return l + u * (r - l), t + v * (b - t)

    def field(self, resolution=768):
        """Distance from the filled shape, negative inside. Build once before animation."""
        return field(self.path, resolution)

    @cached_property
    def perimeters(self):
        """Contour lengths in drawing order, in local pixels."""
        m = sk.PathMeasure(self.path, False, 4)
        lengths = [m.getLength()]
        while m.nextContour():
            lengths.append(m.getLength())
        return tuple(lengths)

    def trace(self, start=0, stop=1, *, contour=None):
        """Use as a stroke. Distances are fractions of the selected outline length.

        For a traveling highlight choose one contour. Separate outlines retain their
        own move commands, so a stroke will never draw a line across a counter.
        """
        if not 0 <= start <= stop <= 1:
            raise ValueError("Use an interval in [0,1].")
        if contour is not None and not 0 <= contour < len(self.perimeters):
            raise IndexError(contour)
        length = sum(self.perimeters) if contour is None else self.perimeters[contour]
        m = sk.PathMeasure(self.path, False, 4)
        path, pos = sk.Path(), 0.0
        for i, size in enumerate(self.perimeters):
            if contour is None or i == contour:
                a = max(0, start * length - pos)
                b = min(size, stop * length - pos)
                if b > a:
                    m.getSegment(a, b, path, True)
                pos += size
                if pos >= stop * length:
                    break
            m.nextContour()
        return path

    def opening(self, seed=None, *, aspect=16 / 9, resolution=320):
        """Measure once before rendering. Pick a point inside a counter, such as the O.

        Finds a large window with the requested aspect inside that connected region.
        The result allows for raster rounding. Check the actual shutter and bevels.
        """
        import numpy as np

        raster, l, t, scale = _raster(self.path, resolution, aspect)
        ink = raster > 0
        h, w = ink.shape
        x, y = self.anchor() if seed is None else seed
        sx, sy = math.floor((x - l) * scale + 4), math.floor((y - t) * scale + 4)
        if not (0 < sx < w - 1 and 0 < sy < h - 1) or ink[sy, sx]:
            raise ValueError("Place the seed inside the open center of the letter.")
        # Flood horizontal spans. Reject a C, an open stencil or the space between letters.
        blocked = ink.copy()
        stack = [(sx, sy)]
        while stack:
            x, y = stack.pop()
            if blocked[y, x]:
                continue
            before = np.flatnonzero(blocked[y, :x])
            after = np.flatnonzero(blocked[y, x:])
            if y == 0 or y == h - 1 or not (before.size and after.size):
                raise ValueError("That region reaches the outside of the letter.")
            a, z = before[-1] + 1, x + after[0]
            blocked[y, a:z] = True
            for row in (y - 1, y + 1):
                starts = ~blocked[row, a:z] & np.r_[True, blocked[row, a : z - 1]]
                stack.extend((a + k, row) for k in np.flatnonzero(starts))
        return _window(blocked & ~ink, aspect, scale, l, t, sx, sy)


def _raster(path, resolution, aspect):
    if (type(resolution) is not int or not 64 <= resolution <= 1024 or
            not 0.1 <= aspect <= 10):
        raise ValueError("Use resolution 64–1024 and aspect ratio 0.1–10.")
    if path.isEmpty() or path.isInverseFillType() or not path.isFinite():
        raise ValueError("Choose a finite, bounded filled path.")
    rect = path.computeTightBounds()
    l, t, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
    if r <= l or b <= t:
        raise ValueError("No visible ink.")
    scale = resolution / max(r - l, b - t)
    w, h = math.ceil((r - l) * scale) + 8, math.ceil((b - t) * scale) + 8
    surface = sk.Surface(w, h)
    canvas = surface.getCanvas()
    canvas.clear(0)
    canvas.translate(4, 4)
    canvas.scale(scale, scale)
    canvas.translate(-l, -t)
    canvas.drawPath(path, sk.Paint(AntiAlias=True, Color=0xFFFFFFFF))
    return surface.makeImageSnapshot().toarray()[:, :, 3], l, t, scale


def _window(mask, aspect, scale, l, t, sx, sy):
    import numpy as np

    h, w = mask.shape
    integral = np.pad(mask.astype(np.int32), ((1, 0), (1, 0)))
    integral = integral.cumsum(0, dtype=np.int32).cumsum(1, dtype=np.int32)
    # Binary-search the largest contained window with two extra samples at every edge.
    lo, hi, best = 1, min(h - 4, int((w - 4) / aspect)), None
    while lo <= hi:
        mid = (lo + hi) // 2
        W, H = math.ceil(mid * aspect) + 4, mid + 4
        count = integral[H:, W:] - integral[:-H, W:] - integral[H:, :-W] + integral[:-H, :-W]
        ys, xs = np.nonzero(count == W * H)
        if len(xs) == 0:
            hi = mid - 1
            continue
        cx, cy = xs + W / 2, ys + H / 2
        j = np.argmin((cx - sx) ** 2 + (cy - sy) ** 2)
        center = l + float(cx[j] - 4) / scale, t + float(cy[j] - 4) / scale
        best = Opening(center, mid * aspect / scale, mid / scale)
        lo = mid + 1
    if best is None:
        raise ValueError("The opening is too small. Try a higher resolution or a wider cut.")
    return best


def ink_window(path, *, aspect=16 / 9, resolution=320):
    """Find a large rectangular crop *inside the paint* of a glyph or solid vector.

    Use a single stroke or a whole silhouette. Measure once before drawing.
    Use .center and .cover(w, h) to let that ink occupy the entire frame.
    Compare with Ink.opening, which measures a hole between strokes.
    """
    raster, l, t, scale = _raster(path, resolution, aspect)
    h, w = raster.shape
    crop = _window(raster == 255, aspect, scale, l, t, w / 2, h / 2)
    # A thin cut could hide between samples. Check the original outline too.
    x, y = crop.center
    dx, dy = crop.width / 2, crop.height / 2
    box = sk.Path().addRect(sk.Rect.MakeLTRB(x - dx, y - dy, x + dx, y + dy))
    if not sk.Op(box, path, sk.PathOp.kDifference_PathOp).isEmpty():
        raise ValueError("The crop crosses an edge. Increase resolution or choose a wider stroke.")
    return crop


@dataclass(frozen=True)
class Placed(Ink):
    _groups: tuple
    _scale: float

    @cached_property
    def clusters(self):
        """Visible clusters in drawing order. A ligature or marked letter stays one piece."""
        s = self._scale
        transform = sk.Matrix.MakeAll(s, 0, self.left, 0, s, self.baseline, 0, 0, 1)
        items = []
        for first, last, x, advance, path in self._groups:
            if path.isEmpty():
                continue
            out = sk.Path()
            path.transform(transform, out)
            items.append(
                Ink(
                    out, self.left + x * s, self.baseline, advance * s, self.text[first:last], first
                )
            )
        return tuple(items)

    def select(self, text, occurrence=0):
        """Isolate an exact occurrence without disturbing shaping, spacing or the baseline."""
        if not text.strip() or occurrence < 0:
            raise ValueError("Select visible text and a nonnegative occurrence.")
        end = 0
        for _ in range(occurrence + 1):
            start = self.text.index(text, end)
            end = start + len(text)
        whole = [u for u in self._groups if start < u[1] and u[0] < end]
        if not whole or any(u[0] < start or u[1] > end for u in whole):
            raise ValueError("Selection splits a shaping cluster. Select the whole cluster.")
        path = sk.Path()
        for c in self.clusters:
            if start <= c.start < end:
                path.addPath(c.path)
        if path.isEmpty():
            raise ValueError("No visible outlines in the selection.")
        x = min(u[2] for u in whole)
        width = max(u[2] + u[3] for u in whole) - x
        return Ink(
            path, self.left + self._scale * x, self.baseline, width * self._scale, text, start
        )


@dataclass(frozen=True)
class Line:
    _path: sk.Path
    _em: float
    _width: float
    _bounds: tuple
    _text: str
    _groups: tuple

    def width(self, size):
        """Layout advance in pixels, including any leading and trailing spaces."""
        return self._width * size / self._em

    def place(self, size, x, y, *, align=0.0, center_ink=False):
        """By default (x,y) is on the baseline and align uses advances (0 left to 1 right).
        For a stationary title center_ink=True aligns the visible bounds at vertical center y.
        """
        if not (size > 0 and math.isfinite(size)) or not 0 <= align <= 1:
            raise ValueError("Provide a positive font size and an alignment in [0,1].")
        scale = size / self._em
        left = x - align * self.width(size)
        if center_ink:
            l, t, r, b = self._bounds
            left = x - (l + (r - l) * align) * scale
            y -= (t + b) * 0.5 * scale
        out = sk.Path()
        self._path.transform(sk.Matrix.MakeAll(scale, 0, left, 0, scale, y, 0, 0, 1), out)
        return Placed(out, left, y, self.width(size), self._text, 0, self._groups, scale)


def shape(file, text, *, tracking=0.0, features=None, axes=None):
    """Shape complete text, kern and track between clusters. Tracking is in ems.
    Optional axes use the variable font's design coordinates, e.g. {"wght": 450}.
    """
    if not text.strip() or text.splitlines() != [text] or "\t" in text:
        raise ValueError("Shape a single visible line at a time.")
    if not math.isfinite(tracking):
        raise ValueError("Use a finite tracking value.")
    opts = {"kern": True, "liga": True, **(features or {})}
    variation = tuple(sorted((k, float(v)) for k, v in (axes or {}).items()))
    return _line(*_identity(file), text, tracking, tuple(sorted(opts.items())), variation)


@lru_cache(maxsize=512)
def _line(file, stamp, text, tracking, features, axes):
    font, vector, em = _instance(file, stamp, axes)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, dict(features))
    ids = [g.codepoint for g in buf.glyph_infos]
    if 0 in ids:
        missing = buf.glyph_infos[ids.index(0)].cluster
        raise ValueError(f"{Path(file).name} has no glyph at index {missing} in {text!a}.")
    paths = vector.getPaths(ids)
    run = sk.Path()
    indices = sorted({g.cluster for g in buf.glyph_infos}) + [len(text)]
    ends = dict(pairwise(indices))
    groups = []
    pos = 0.0
    prev = None
    for glyph, offset, path in zip(buf.glyph_infos, buf.glyph_positions, paths):
        if prev is not None and glyph.cluster != prev:
            pos += em * tracking
        if glyph.cluster != prev:
            groups.append([glyph.cluster, ends[glyph.cluster], pos, 0.0, sk.Path()])
        if path is not None and not path.isEmpty():
            run.addPath(path, pos + offset.x_offset, -offset.y_offset)
            groups[-1][4].addPath(path, pos + offset.x_offset, -offset.y_offset)
        pos += offset.x_advance
        groups[-1][3] += offset.x_advance
        prev = glyph.cluster
    if run.isEmpty():
        raise ValueError("No vector outlines found. Supply a static outline font.")
    b = run.computeTightBounds()
    return Line(
        run,
        em,
        pos,
        (b.left(), b.top(), b.right(), b.bottom()),
        text,
        tuple(tuple(g) for g in groups),
    )


@lru_cache(maxsize=48)
def _caption_face(file, stamp, axes):
    """Check visible weight too. Some narrow poster faces declare themselves Regular."""
    _, _, info = _load(file, stamp)
    options = dict(axes)
    font, _, _ = _instance(file, stamp, axes)
    defaults = {k: v for k, _, v, _ in info.axes}
    weight = options.get("wght", defaults.get("wght", info.weight))
    width = options.get("wdth", defaults.get("wdth"))
    if weight and not 350 <= weight <= 550:
        raise ValueError(f"{info.family} at {weight:g}. Use regular or medium for new copy.")
    if (width is not None and not 90 <= width <= 110) or (
        width is None and info.width not in (0, 5)
    ):
        raise ValueError(f"Use a normal width face for the caption. Check {info.family}.")
    # A basic stem check on the actual outline. Never substitute a Latin glyph.
    # A face without an H needs a manual check against its own script.
    if not font.get_nominal_glyph(ord("H")):
        return
    h = _line(file, stamp, "H", 0.0, (), axes).place(512, 0, 0)
    l, t, r, b = h.ink
    height = b - t
    if height <= 0 or r - l <= 0:
        return
    ratio = (r - l) / height
    step = (r - l) / 512
    widths = [
        step * sum(h.path.contains(l + (x + 0.5) * step, t + height * v) for x in range(512))
        for v in (0.25, 0.75)
    ]
    stem = min(widths) / (2 * height)
    if ratio < 0.56 or stem > 0.19:
        raise ValueError(
            f"{info.family} looks heavy or narrow at this setting "
            f"(H width/height {ratio:.2f}, stem/height {stem:.2f}). "
            "Compare a regular text face at phone size."
        )


def check_face(file, axes=None):
    """Check weight and width for new editorial type. Inspect unfamiliar faces by eye."""
    settings = tuple(sorted((k, float(v)) for k, v in (axes or {}).items()))
    _caption_face(*_identity(file), settings)
    return dict(settings)


def caption(file, text, *, frame=(1920, 1080), size=64, y=0.5, axes=None):
    """Center a short overlay by ink. Size is relative to a 1080 px short edge.

    y sets the vertical center as a fraction of the frame. An overflow calls for
    shorter copy. For controls and a product's own typography use shape directly.
    """
    w, h = frame
    if any(not (0 < n < math.inf) for n in frame) or not 0 <= y <= 1:
        raise ValueError("Check frame dimensions and relative vertical center.")
    if not 48 <= size <= 78:
        raise ValueError("Use 48–78 px at 1080 for this overlay.")
    line = shape(file, text, axes=check_face(file, axes))
    run = line.place(size * min(w, h) / 1080, w / 2, h * y, align=0.5, center_ink=True)
    if not run.fits((0.10 * w, 0.09 * h, 0.90 * w, 0.91 * h)):
        raise ValueError("The line leaves the safe area. Shorten it or move it inward.")
    return run


def specimen(files, text, output):
    """Render a comparison from the actual outlines in input order. Reject missing glyphs."""
    files = list(files)
    if not 1 <= len(files) <= 24:
        raise ValueError("Compare between one and 24 faces at a time.")
    if Path(output).suffix.lower() != ".png":
        raise ValueError("Use a fresh .png path for the specimen.")
    rows = [(shape(f, text), font_report(f)) for f in files]
    surface = sk.Surface(1440, 252 * len(rows))
    canvas = surface.getCanvas()
    canvas.clear(0xFFF9F9F7)
    ink = sk.Paint(AntiAlias=True, Color=0xFF151617)
    size = 148
    for line, _ in rows:
        bounds = line.place(1, 0, 0).ink
        size = min(size, 1320 / (bounds[2] - bounds[0]), 158 / (bounds[3] - bounds[1]))
    for i, (line, report) in enumerate(rows):
        top = 252 * i
        indicator = 0xFF1554FA if report.verdict == "sans" else 0xFFDA7623
        canvas.drawRect(sk.Rect.MakeXYWH(0, top, 8, 251), sk.Paint(Color=indicator))
        canvas.drawPath(line.place(size, 60, top + 126, center_ink=True).path, ink)
        canvas.drawRect(sk.Rect.MakeXYWH(0, top + 251, 1440, 1), sk.Paint(Color=0xFFD8D8D6))
    png = surface.makeImageSnapshot().encodeToData(sk.kPNG, 100)
    with Path(output).open("xb") as target:
        target.write(bytes(png))


def _main():
    parser = argparse.ArgumentParser(description="Check families, variable axes and real outlines.")
    parser.add_argument("files", nargs="+", type=Path, help="Local TTF or OTF files")
    parser.add_argument("--specimen", type=Path, help="New .png for the approved and inspect rows")
    parser.add_argument("--text", default="Hh Ii 1 04:25 AV gq", help="Actual single-line sample")
    opts = parser.parse_args()
    accepted = []
    try:
        for file in opts.files:
            info = font_report(file)
            if not info.blocked:
                accepted.append(file)
            index = "x" if info.blocked else str(len(accepted))
            print(f"[{index}] {info.verdict:7} {info.family} | {info.evidence} | {file.name}")
            print(f"    OS/2 weight {info.weight}, width {info.width}")
            for tag, lo, default, hi in info.axes:
                print(f"    {tag} {lo:g} ... {hi:g} (default {default:g})")
        if accepted and opts.specimen:
            specimen(accepted, opts.text, opts.specimen)
        if len(accepted) < len(opts.files):
            parser.exit(1, "Blocked faces marked x. Select a sans replacement.\n")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    _main()
