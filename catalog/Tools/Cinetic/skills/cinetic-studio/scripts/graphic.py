"""Motion that belongs to the sentence or the picture.

Shape whole lines with kinetic.title or lettering.shape(...).place(...).
Work in output pixels. Cache the layout, then sample it with a continuous
clock. No fonts, colors, scenes, camera moves or brand marks are built in.
"""

import math
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
import skia as sk


def _check(*values):
    if not all(math.isfinite(x) for x in values):
        raise ValueError("Use finite coordinates and phases.")


def _clamp(t):
    return min(1.0, max(0.0, t))


def _bounds(path):
    r = path.computeTightBounds()
    return r.left(), r.top(), r.right(), r.bottom()


def _move(path, x, y):
    p = sk.Path(path)
    p.offset(x, y)
    return p


def _mask(mask):
    a = np.asarray(mask)
    if (
        a.ndim != 2
        or not a.size
        or a.dtype.kind not in "buif"
        or not np.isfinite(a).all()
        or a.min() < 0
        or a.max() > 1
    ):
        raise ValueError("Use finite, nonempty 2D coverage in [0,1].")
    return a


def rgb(image):
    """Make independent, packed video RGB from an opaque 8-bit Skia raster.

    Use a standard sRGB surface. Composite alpha before calling this function,
    e.g. by clearing the canvas with an opaque color before drawing. The
    array interface exposes native channel order. Inspect it on each image.
    """
    if image.isLazyGenerated():
        image = image.makeRasterImage()
        if image is None:
            raise ValueError("Could not decode the picture.")
    mode = image.colorType()
    bgra = mode == sk.ColorType.kBGRA_8888_ColorType
    if not bgra and mode not in (
        sk.ColorType.kRGBA_8888_ColorType,
        sk.ColorType.kRGB_888x_ColorType,
    ):
        raise ValueError("Supply an 8-bit RGBA, RGBX or BGRA image in sRGB.")
    pixels = np.asarray(image)
    if pixels.dtype != np.uint8 or pixels.shape != (image.height(), image.width(), 4):
        raise ValueError(
            "Make a CPU raster snapshot before reading the color channels."
        )
    if not image.isOpaque() and pixels[..., 3].min() != 255:
        raise ValueError(
            "Flatten the picture against an opaque background before encoding."
        )
    try:
        import cv2
    except ImportError:
        out = np.empty((*pixels.shape[:2], 3), dtype=np.uint8)
        out[..., 0] = pixels[..., 2 if bgra else 0]
        out[..., 1] = pixels[..., 1]
        out[..., 2] = pixels[..., 0 if bgra else 2]
        return out
    return cv2.cvtColor(pixels, cv2.COLOR_BGRA2RGB if bgra else cv2.COLOR_RGBA2RGB)


def seam(before, after, *, region=None, tolerance=0, proof=None):
    """Match two fully rendered states at the very same instant, before encoding.

    Compare A8 masks or opaque RGB8 images. Pass an optional (left, top, right,
    bottom) integer crop in output pixels. Bounds are absolute, half-open.
    Counts use the largest absolute channel difference at each pixel. A proof
    PNG shows the selected region before, after and at four times the difference.
    """
    a, b = np.asarray(before), np.asarray(after)
    if (
        a.shape != b.shape
        or a.ndim not in (2, 3)
        or a.ndim == 3
        and a.shape[-1] != 3
        or not a.size
        or a.dtype != np.uint8
        or b.dtype != np.uint8
    ):
        raise ValueError("Compare matching, nonempty 8-bit masks or RGB frames.")
    h, w = a.shape[:2]
    region = (0, 0, w, h) if region is None else tuple(region)
    if len(region) != 4 or any(
        not isinstance(v, (int, np.integer)) or isinstance(v, bool) for v in region
    ):
        raise ValueError("Supply four integer crop edges.")
    x, y, r, s = map(int, region)
    if not (0 <= x < r <= w and 0 <= y < s <= h and 0 <= tolerance <= 255):
        raise ValueError(
            "Use a nonempty crop inside the frame and tolerance in [0,255]."
        )
    a, b = a[y:s, x:r], b[y:s, x:r]
    # Signed subtraction matters at an edge between near-black and white.
    delta = np.subtract(a, b, dtype=np.int16)
    np.abs(delta, out=delta)
    if delta.ndim == 3:
        delta = delta.max(axis=2)
    off = delta > tolerance
    n = int(off.sum())
    bounds = None
    if n:
        ys, xs = (np.flatnonzero(off.any(axis=axis)) for axis in (1, 0))
        bounds = (
            x + int(xs[0]),
            y + int(ys[0]),
            x + int(xs[-1]) + 1,
            y + int(ys[-1]) + 1,
        )
    if proof is not None:
        gray = np.minimum(delta * 4, 255).astype(np.uint8)
        row = np.empty((s - y, 3 * (r - x), 4), dtype=np.uint8)
        row[..., 3] = 255
        for canvas, data in zip(np.split(row[..., :3], 3, axis=1), (a, b, gray)):
            canvas[:] = data[..., None] if data.ndim == 2 else data
        image = sk.Image.fromarray(row, colorType=sk.ColorType.kRGBA_8888_ColorType)
        data = image.encodeToData(sk.kPNG, 100)
        if data is None:
            raise OSError("Could not encode the transition proof.")
        with open(proof, "xb") as file:
            file.write(bytes(data))
    return {
        "max": int(delta.max()),
        "mean": float(delta.mean()),
        "changed": n,
        "fraction": n / delta.size,
        "bounds": bounds,
    }


def bleed(mask, radius):
    """Round a union of nearby ink shapes in mask pixels.

    Two separable passes redistribute coverage across two adjacent silhouettes.
    A soft threshold restores the edge. Radius is continuous. Zero gives
    back the original coverage. Use locally and briefly, as thin strokes
    and counters can disappear. Leave a border unless the edges should extend.
    """
    _check(radius)
    a = _mask(mask).astype(np.float64, copy=True)
    if not 0 <= radius <= max(a.shape):
        raise ValueError("Keep the ink radius inside the size of the mask.")
    if not radius:
        return a
    a = _spread(a, radius)
    return np.clip(0.5 + (a - 0.5) * (1 + 1.6 * radius), 0.0, 1.0)


def _spread(a, radius):
    """Two fractional box passes. Border samples extend outside the mask."""
    k = int(radius)
    tail = radius - k
    for _ in range(2):
        for axis in (0, 1):
            # Two fractional end taps prevent a pop at each integer radius.
            y = a if axis == 0 else a.T
            # The taps beyond the crop repeat its end rows. Add their
            # weights analytically. A long narrow title stays a narrow array.
            n = len(y)
            i = np.arange(n)
            s = np.cumsum(y, axis=0)
            total = s[np.minimum(n - 1, i + k)]
            if k + 1 < n:
                total[k + 1 :] -= s[: -k - 1]
            extra = np.maximum(0, k - i)[:, None]
            total += extra * y[0] + extra[::-1] * y[-1]
            if tail:
                total += tail * (
                    y[np.maximum(0, i - k - 1)] + y[np.minimum(n - 1, i + k + 1)]
                )
            a = (total if axis == 0 else total.T) / (2 * radius + 1)
    return a


def bridge(first, second, radius):
    """Grow ink only near a meeting of two masks. Keep both original silhouettes.

    Use this to let a title touch a field of color without softening all its
    letters. Inputs are aligned 2D coverages in [0, 1]. Work on a close crop.
    Radius has the same units as bleed. A bridge can still fill a counter
    at contact. Check the actual word, speed and color.
    """
    a = _mask(first).astype(np.float64, copy=False)
    b = _mask(second).astype(np.float64, copy=False)
    if a.shape != b.shape:
        raise ValueError("Both ink layers need the same size and origin.")
    base = np.maximum(a, b)
    joint = bleed(base, radius)
    if not radius:
        return joint
    # Only add coverage where *both* silhouettes bring distinct ink to the
    # neighborhood. A smooth gate lets a moving stroke arrive subpixel by
    # subpixel. Full force at 5% local coverage from the smaller contributor.
    delta = a - b
    near = np.minimum(
        _spread(np.maximum(delta, 0), radius),
        _spread(np.maximum(-delta, 0), radius),
    )
    t = np.clip((near - 1e-8) * 20, 0.0, 1.0)
    return np.maximum(base, joint * (t * t * (3 - 2 * t)))


def cover(canvas, mask, paint, rect=None):
    """Paint a local 0..1 coverage mask using an ARGB or shader fill.

    The optional destination is a left, top, right, bottom rectangle in canvas
    coordinates. Use full-resolution contours for the settled words. A mask
    is useful during an InkFlow or for transferring live samples into type.
    """
    a = _mask(mask)
    if isinstance(paint, (int, np.integer)):
        paint = sk.Paint(AntiAlias=True, Color=int(paint))
    x_min, t, x_max, b = (0, 0, a.shape[1], a.shape[0]) if rect is None else rect
    _check(x_min, t, x_max, b)
    if x_max <= x_min or b <= t:
        raise ValueError("Give the mask a positive destination size.")
    data = np.ascontiguousarray(np.rint(a * 255.0), dtype=np.uint8)
    image = sk.Image.fromarray(
        data,
        colorType=sk.ColorType.kAlpha_8_ColorType,
        alphaType=sk.AlphaType.kPremul_AlphaType,
        copy=True,
    )
    canvas.drawImageRect(
        image,
        sk.Rect.MakeLTRB(x_min, t, x_max, b),
        sk.SamplingOptions(sk.FilterMode.kLinear),
        paint,
    )


def expose(
    canvas, path_at, frame, paint, *, samples=9, shutter=0.4, cut=False, density=1.0
):
    """Expose just one changing silhouette, in frames and local coordinates.

    path_at(t) returns a filled Skia path. Use one stationary ink or shader
    for the exposure. Equal samples give the original vector at rest. For a
    moving background or occlusion during exposure, use stage.expose instead.
    """
    import operator

    import stage

    _check(frame, shutter, density)
    try:
        samples = operator.index(samples)
    except TypeError as exc:
        raise ValueError("Choose a positive whole number of samples.") from exc
    if density <= 0 or samples <= 0 or not 0 <= shutter <= 1:
        raise ValueError(
            "Use positive density and samples and a shutter fraction in [0,1]."
        )
    if paint.getStyle() != sk.Paint.kFill_Style:
        raise ValueError("Convert the stroke to a filled path before exposing it.")
    times = stage.shutter_times(frame, 1, samples if shutter else 1, shutter, cut)
    # Copy on acquisition so a reusable mutable path cannot smear a later pose.
    paths = [sk.Path(path_at(t)) for t in times]
    if any(not p.isFinite() or p.isInverseFillType() for p in paths):
        raise ValueError("Supply finite paths with ordinary, bounded fills.")
    if all(p == paths[0] for p in paths):
        canvas.drawPath(paths[0], paint)
        return
    bounds = [_bounds(p) for p in paths if not p.isEmpty()]
    if not bounds:
        return
    x, y, X, Y = zip(*bounds)
    x_min, t, x_max, b = canvas.getLocalClipBounds()
    x_min = math.floor(max(x_min, min(x)) * density) - 1
    t = math.floor(max(t, min(y)) * density) - 1
    x_max = math.ceil(min(x_max, max(X)) * density) + 1
    b = math.ceil(min(b, max(Y)) * density) + 1
    if x_max <= x_min or b <= t:
        return
    w, h = x_max - x_min, b - t
    if w * h > 16777216:
        raise ValueError(
            "Crop the exposure to the action or use a lower sample density."
        )
    mask = np.empty((h, w), np.uint8)
    total = np.zeros((h, w), np.float32)
    surface = sk.Surface.MakeRasterDirect(sk.ImageInfo.MakeA8(w, h), mask, w)
    raster = surface.getCanvas()
    raster.translate(-x_min, -t)
    raster.scale(density, density)
    white = sk.Paint(AntiAlias=True, Color=0xFFFFFFFF)
    for path in paths:
        raster.clear(0)
        raster.drawPath(path, white)
        total += mask
    total /= 255 * len(paths)
    cover(
        canvas,
        total,
        paint,
        (x_min / density, t / density, x_max / density, b / density),
    )


def visibility(ink, blockers):
    """Estimate the fraction of a filled path still visible behind opaque paths.

    Work in screen coordinates. Supply one silhouette or an iterable, from
    the current frame. The result ignores color, opacity, blur and any camera
    clipping. Use kinetic.ink_change on the composite to judge those effects.
    """
    if ink.isEmpty() or ink.isInverseFillType() or not ink.isFinite():
        raise ValueError("Check a bounded, visible path.")
    x_min, t, x_max, b = _bounds(ink)
    x, y = math.floor(x_min), math.floor(t)
    w, h = math.ceil(x_max) - x, math.ceil(b) - y
    if w < 1 or h < 1 or w * h > 16777216:
        raise ValueError(
            "Crop the test to a visible group of letters or a smaller region."
        )
    mask = np.empty((h, w), np.uint8)
    surface = sk.Surface.MakeRasterDirect(sk.ImageInfo.MakeA8(w, h), mask, w)
    if not surface:
        raise RuntimeError("Could not allocate the coverage surface.")
    c = surface.getCanvas()
    c.clear(0)
    c.translate(-x, -y)
    fill = sk.Paint(AntiAlias=True, Color=0xFFFFFFFF)
    c.drawPath(ink, fill)
    full = float(mask.sum())
    if not full:
        raise ValueError("The subject has no filled pixels at this size.")
    erase = sk.Paint(AntiAlias=True, BlendMode=sk.BlendMode.kDstOut, Color=0xFFFFFFFF)
    for clip in [blockers] if isinstance(blockers, sk.Path) else blockers:
        if not clip.isFinite() or clip.isInverseFillType():
            raise ValueError("Use finite, bounded occluders.")
        c.drawPath(clip, erase)
    return float(mask.sum()) / full


def contacts(paths, *, gap=0, threshold=1 / 16):
    """Report which named filled paths touch on the output pixel grid.

    Pass a mapping in final screen coordinates. For a stroked path use the
    stroke's filled outline. Include only layers meant to stay apart. Ink
    counts above the given coverage threshold, inclusive. The gap uses the
    distance between pixel centers. Report one pair per collision in input
    order, even when several disjoint strokes touch. See kinetic.ink_contacts.
    """
    import operator
    from itertools import combinations

    import kinetic as kt

    try:
        gap = operator.index(gap)
    except TypeError as exc:
        raise ValueError("Use a whole number of pixels for the clearance.") from exc
    if gap < 0 or not 0 < threshold <= 1:
        raise ValueError("Use a nonnegative gap and a coverage threshold in (0,1].")
    labels, hits = [], []
    paint = sk.Paint(AntiAlias=True, Color=0xFFFFFFFF)
    for name, path in paths.items():
        if not path.isFinite() or path.isInverseFillType():
            raise ValueError("Supply finite paths with ordinary, bounded fills.")
        if path.isEmpty():
            continue
        labels.append((name, path, _bounds(path)))
    for (key, other, (x, y, X, Y)), (name, path, (x_min, t, x_max, b)) in combinations(
        labels, 2
    ):
        # Reject disjoint bounding boxes cheaply. A narrow common crop
        # plus the clearance on each side contains any touching pixels.
        a, z = math.floor(max(x, x_min)), math.ceil(min(X, x_max))
        c, d = math.floor(max(y, t)), math.ceil(min(Y, b))
        if a - z >= gap or c - d >= gap:
            continue
        pad = gap + 1
        w, h = z - a + 2 * pad, d - c + 2 * pad
        if w * h > 16777216:
            raise ValueError("Crop large artwork to the region under inspection.")
        surface = sk.Surface(w, h)
        canvas = surface.getCanvas()
        canvas.translate(pad - a, pad - c)

        def raster(shape, canvas=canvas, surface=surface):
            canvas.clear(0)
            canvas.drawPath(shape, paint)
            alpha = surface.makeImageSnapshot().toarray()[:, :, 3]
            return alpha >= threshold * 255

        if kt.ink_contacts(raster(other), raster(path), gap=gap).any():
            hits.append((key, name))
    return hits


def emphasize(line, word, *, occurrence=0, pin=0.5):
    """Put a restyled word on its old baseline. Return (other ink, new ink).

    Shape the full line twice. Take word from the second placement with
    .select(...). The width, contours or spacing can change naturally with
    a variable font. Keep the old neighbors and their original clearances.
    Pin selects the point across the old word that stays fixed, measured
    from the physical left. Use one script and direction. Choose a visible
    group with room on both sides, or include the touching marks.
    """
    _check(pin, word.baseline, line.baseline)
    if not 0 <= pin <= 1 or type(occurrence) is not int or occurrence < 0:
        raise ValueError("Use a pin from 0 to 1 and a nonnegative occurrence.")
    if word.path.isEmpty():
        raise ValueError("Choose a visible group of letters.")
    old = line.select(word.text, occurrence)
    a, _, b, _ = old.ink
    x_min, _, x_max, _ = word.ink
    _check(a, b, x_min, x_max)
    if b <= a or x_max <= x_min:
        raise ValueError("Use two positive ink widths.")
    change = (x_max - x_min) - (b - a)
    left = -pin * change
    right = (1 - pin) * change
    focus = _move(word.path, a + left - x_min, line.baseline - word.baseline)
    rest = sk.Path()
    for part in line.clusters:
        if old.start <= part.start < old.start + len(old.text):
            continue
        x, _, y, _ = part.ink
        if y <= a:
            dx = left
        elif x >= b:
            dx = right
        else:
            raise ValueError(
                "This word overlaps a neighbor. Keep the touching ink together."
            )
        rest.addPath(part.path, dx, 0)
    return rest, focus


def _parts(run, prefix, suffix):
    """Split after shaping. Reject changes inside a cluster, including marks."""
    a, b = len(prefix), len(run.text) - len(suffix)
    if not (
        prefix.strip()
        and suffix.strip()
        and a <= b
        and run.text.startswith(prefix)
        and run.text.endswith(suffix)
    ):
        raise ValueError("Give an exact visible prefix and suffix that do not overlap.")
    parts = [sk.Path(), sk.Path(), sk.Path()]
    for group in run.clusters:
        i, j = group.start, group.start + len(group.text)
        if i < a < j or i < b < j:
            raise ValueError("Move the break to a complete shaping cluster.")
        parts[0 if j <= a else 2 if i >= b else 1].addPath(group.path)
    if parts[0].isEmpty() or parts[2].isEmpty():
        raise ValueError("Keep visible ink on both sides.")
    # Physical order matters, including in a single right-to-left run.
    if _bounds(parts[0])[0] > _bounds(parts[2])[0]:
        parts.reverse()
    left = _bounds(parts[0])[2]
    right = _bounds(parts[2])[0]
    if left >= right:
        raise ValueError("Choose a clear break between visible shapes.")
    if not parts[1].isEmpty():
        x_min, _, x_max, _ = _bounds(parts[1])
        if x_min < left or x_max > right:
            raise ValueError("The middle overlaps its neighbors. Give it more room.")
    return parts


def _translation(start, end):
    """Require the very same ink. Contextual forms may change near a break."""
    x, y, _, _ = _bounds(start)
    X, Y, _, _ = _bounds(end)
    dx, dy = X - x, Y - y
    if not start.isInterpolatable(end) or any(
        math.hypot(
            end.getPoint(i).x() - start.getPoint(i).x() - dx,
            end.getPoint(i).y() - start.getPoint(i).y() - dy,
        )
        > 0.005
        for i in range(start.countPoints())
    ):
        raise ValueError(
            "The held text changes shape. Check size, context, face and tracking."
        )
    return dx, dy


@dataclass(frozen=True)
class Window:
    """Live positions of held ink and the space between it."""

    left: sk.Path
    right: sk.Path
    start: float
    stop: float
    baseline: float
    center_y: float

    @property
    def width(self):
        return self.stop - self.start

    @property
    def center(self):
        return (self.start + self.stop) / 2, self.center_y

    def box(self, height, *, pad=0):
        """The available LTRB box for a drawing, image, mask or live control."""
        _check(height, pad)
        if height <= 0 or pad < 0 or 2 * pad >= self.width:
            raise ValueError("Allow positive height and room for both side bearings.")
        return (
            self.start + pad,
            self.center_y - height / 2,
            self.stop - pad,
            self.center_y + height / 2,
        )

    def draw(self, canvas, paint):
        canvas.drawPath(self.left, paint)
        canvas.drawPath(self.right, paint)


class Slot:
    """Open a phrase for a picture, or replace its middle while both sides move.

    Pass complete shaped lines with the same prefix and suffix. Spaces belong
    wherever the text actually has them. The middle may be empty. Coordinates
    always follow the visible inner edges. Build once outside the frame loop.
    """

    def __init__(self, line, prefix, suffix, *, to=None):
        other = line if to is None else to
        self.left, self.old, self.right = _parts(line, prefix, suffix)
        a, self.new, b = _parts(other, prefix, suffix)
        self._deltas = (_translation(self.left, a), _translation(self.right, b))
        self._shifts = (
            other.baseline - line.baseline,
            other.anchor()[1] - line.anchor()[1],
        )
        self._start = (_bounds(self.left)[2], _bounds(self.right)[0])
        self._height = (line.baseline, line.anchor()[1])
        self._corners = (_bounds(self.left), _bounds(self.right))
        self._middle = []
        for run, ink, first, last in (
            (line, self.old, self.left, self.right),
            (other, self.new, a, b),
        ):
            origin = (_bounds(first)[2] + _bounds(last)[0]) / 2
            self._middle.append(_move(ink, -origin, -run.baseline))

    def at(
        self, progress=0.0, *, extra=0.0, left_share=0.5, move=(0.0, 0.0), safe=None
    ):
        """Use an eased progress. Extra pixels open the gap beyond that layout.

        left_share=0 pins the left side during expansion, 1 pins the right.
        Safe checks only the held ink. Inspect the insert and blur separately.
        """
        x, y = move
        _check(progress, extra, left_share, x, y)
        if extra < 0 or not 0 <= left_share <= 1:
            raise ValueError("Use nonnegative expansion and a left share in [0,1].")
        p = _clamp(progress)
        (dx, dy), (ex, ey) = self._deltas
        left_dx = x + p * dx - left_share * extra
        right_dx = x + p * ex + (1 - left_share) * extra
        u, v = y + p * dy, y + p * ey
        if safe is not None:
            X, Y, R, B = safe
            _check(X, Y, R, B)
            for (a, b, c, d), i, j in zip(self._corners, (left_dx, right_dx), (u, v)):
                if not (X <= a + i and Y <= b + j and R >= c + i and B >= d + j):
                    raise ValueError(
                        "Held text leaves the safe box. Reduce expansion or move the line."
                    )
        return Window(
            _move(self.left, left_dx, u),
            _move(self.right, right_dx, v),
            self._start[0] + left_dx,
            self._start[1] + right_dx,
            y + self._height[0] + p * self._shifts[0],
            y + self._height[1] + p * self._shifts[1],
        )

    def insert(self, canvas, window, paint, *, incoming=False, dy=0.0, clip=None):
        """Draw one insert relative to the moving baseline through an optional LTRB mask.

        Set separate exit, travel and entrance times. Use window.draw for the
        two sides. Omit insert entirely when the subject is a moving picture.
        """
        _check(dy)
        path = self._middle[int(bool(incoming))]
        if path.isEmpty():
            return
        canvas.save()
        try:
            if clip is not None:
                x_min, t, x_max, b = clip
                _check(x_min, t, x_max, b)
                if (
                    x_min >= x_max
                    or t >= b
                    or x_min < window.start
                    or x_max > window.stop
                ):
                    raise ValueError("Keep the clipping box inside the opening.")
                canvas.clipRect(sk.Rect.MakeLTRB(x_min, t, x_max, b), doAntiAlias=True)
            else:
                x_min, _, x_max, _ = _bounds(path)
                if max(-x_min, x_max) * 2 > window.width + 0.005:
                    raise ValueError(
                        "The insert does not fit yet. Use a mask or retime the swap."
                    )
            canvas.translate(window.center[0], window.baseline + dy)
            canvas.drawPath(path, paint)
        finally:
            canvas.restore()


@dataclass(frozen=True)
class Replacement:
    """One old and one new group, already placed in the moving sentence."""

    start: float
    stop: float
    baseline: float
    old: sk.Path
    new: sk.Path

    def draw(self, canvas, paint, *, incoming=False, dy=0.0, mask=None):
        """Pass a (top, bottom) mask for a cut or roll under the moving edges."""
        _check(dy)
        path = self.new if incoming else self.old
        if path.isEmpty():
            return
        canvas.save()
        try:
            if mask is None:
                a, _, b, _ = _bounds(path)
                if a < self.start - 0.005 or b > self.stop + 0.005:
                    raise ValueError(
                        "This group would cover held text. Use a mask or retime it."
                    )
            else:
                t, b = mask
                _check(t, b)
                if t >= b:
                    raise ValueError("Order the top and bottom of the mask.")
                if self.start >= self.stop:
                    return
                canvas.clipRect(
                    sk.Rect.MakeLTRB(self.start, t, self.stop, b), doAntiAlias=True
                )
            canvas.translate(0, dy)
            canvas.drawPath(path, paint)
        finally:
            canvas.restore()


class Rewrite:
    """Keep parts of a sentence while several other parts change at once.

    Shape both lines in the same face and weight, at either size.
    For repeats use (text, occurrence_in_old, occurrence_in_new), counting
    from zero. The same parts must appear in the same visual order. Choose
    breaks with clear space. Both replacements scale with the held letters.
    """

    def __init__(self, source, target, keep):
        if isinstance(keep, str):
            keep = [keep]
        import kinetic as kt

        matches = []
        for spec in keep:
            text, i, j = (spec, 0, 0) if isinstance(spec, str) else spec
            if (
                not isinstance(text, str)
                or not text.strip()
                or type(i) is not int
                or type(j) is not int
                or min(i, j) < 0
            ):
                raise ValueError(
                    "Name the held ink and use zero-based whole occurrences."
                )
            shared = kt.SharedText(source, target, text, occurrences=(i, j))
            matches.append((shared.source, shared.target, shared))
        if not matches:
            raise ValueError("Name at least one piece to keep.")
        matches.sort(key=lambda row: row[0].ink[0])

        def separate(line, anchors):
            intervals = list(
                zip(
                    [line.ink[0]] + [x.ink[2] for x in anchors],
                    [x.ink[0] for x in anchors] + [line.ink[2]],
                )
            )
            if any(x_min > x_max + 0.005 for x_min, x_max in intervals):
                raise ValueError(
                    "Keep the matched shapes separate and in the same order."
                )
            parts = [sk.Path() for _ in intervals]
            for piece in line.clusters:
                if any(a.start <= piece.start < a.start + len(a.text) for a in anchors):
                    continue
                x_min, _, x_max, _ = piece.ink
                for path, (u, v) in zip(parts, intervals):
                    if u <= x_min + 0.005 and x_max <= v + 0.005:
                        path.addPath(piece.path)
                        break
                else:
                    raise ValueError(
                        "A change crosses held ink. Move the break to a clear space."
                    )
            return list(zip(parts, intervals))

        self._anchors = [shared for _, _, shared in matches]

        def height(ink):
            return ink.ink[3] - ink.ink[1]

        a, b, _ = max(matches, key=lambda match: height(match[0]))
        self._ratio = height(b) / height(a)
        if abs(self._ratio - 1) < 1e-5:
            self._ratio = 1.0
        self._a, self._b = source.baseline, target.baseline
        old = separate(source, [a for a, _, _ in matches])
        new = separate(target, [b for _, b, _ in matches])
        self._edits = [
            (a, b) for a, b in zip(old, new) if not (a[0].isEmpty() and b[0].isEmpty())
        ]

    def at(self, progress):
        """Return the held path and replacements in left-to-right screen order."""
        _check(progress)
        p = _clamp(progress)
        kept = sk.Path()
        for anchor in self._anchors:
            kept.addPath(anchor.path(p))
        delta = self._b - self._a
        y = self._a + p * delta
        ratio = self._ratio
        scale = (1 - p) + p * ratio

        def place(path, k, dx, dy):
            if k == 1:
                return _move(path, dx, dy)
            out = sk.Path()
            path.transform(sk.Matrix.MakeAll(k, 0, dx, 0, k, dy, 0, 0, 1), out)
            return out

        edits = []
        for (old, (x_min, x_max)), (new, (a, b)) in self._edits:
            x0, x1 = x_min + p * (a - x_min), x_max + p * (b - x_max)
            cx = (x0 + x1) * 0.5
            k = scale / ratio
            edits.append(
                Replacement(
                    x0,
                    x1,
                    y,
                    place(
                        old,
                        scale,
                        cx - 0.5 * (x_min + x_max) * scale,
                        y - self._a * scale,
                    ),
                    place(new, k, cx - 0.5 * (a + b) * k, y - self._b * k),
                )
            )
        return kept, tuple(edits)


def _points(canvas_path, points, *, close=False):
    """Avoid relying on implicit array-to-Point conversions in Skia."""
    canvas_path.addPoly([sk.Point(x, y) for x, y in points.tolist()], close)


class Wipe:
    """One moving edge shared by a field change, the foreground and sound.

    profile is displacement in output pixels, sampled uniformly *across* the
    travel. For axis='x' read top to bottom. For 'y' read left to right.
    Positive values lead the cut even when reverse=True. The first and last
    phases have cleared the frame by at least bleed pixels.
    """

    def __init__(self, frame, profile=(0, 0), *, axis="x", reverse=False, bleed=0):
        w, h = frame
        _check(w, h, bleed)
        if axis not in ("x", "y") or min(w, h) <= 0 or bleed < 0:
            raise ValueError("Check the axis, frame and bleed.")
        y = np.array(profile, dtype=float, copy=True)
        if y.ndim != 1 or len(y) < 2 or not np.isfinite(y).all():
            raise ValueError("Give at least two finite displacements.")
        self.axis = axis
        self.reverse = bool(reverse)
        self.travel, span = (w, h) if axis == "x" else (h, w)
        self.u = np.linspace(0, span, len(y))
        self.v = y
        self.low = -bleed - max(0.0, y.max())
        self.length = self.travel + bleed - min(0.0, y.min()) - self.low

    def _ahead(self, x, y, relief):
        # Distance in the direction of travel from the *first* edge.
        a, b = np.broadcast_arrays(
            np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        )
        if self.axis == "y":
            a, b = b, a
        if self.reverse:
            a = self.travel - a
        return a - np.interp(b, self.u, self.v) * relief - self.low

    def arrival(self, x, y, *, relief=1.0):
        """Phase at contact for a fixed point and constant profile relief.

        With eased motion, find when the eased phase reaches this value. With
        moving targets or changing relief, cross zero on Edge.distance instead.
        """
        _check(relief)
        d = self._ahead(x, y, relief)
        if not 0 <= relief <= 1 or not np.isfinite(d).all():
            raise ValueError("Give finite positions and relief from 0 to 1.")
        return d / self.length

    def at(self, progress, *, relief=1.0):
        """Use an eased phase for travel and an independent 0..1 shape amount."""
        _check(progress, relief)
        if not 0 <= relief <= 1:
            raise ValueError("Use relief from 0 to 1.")
        return Edge(self, _clamp(progress) * self.length, relief)


@dataclass(frozen=True)
class Edge:
    wipe: Wipe
    offset: float
    relief: float

    def distance(self, x, y):
        """Travel in pixels since the edge reached (x,y). Positive behind it."""
        return self.offset - self.wipe._ahead(x, y, self.relief)

    def phase(self, x, y, *, before=0.0, after):
        """Local linear 0..1 progress, with pickup and follow-through in pixels."""
        _check(before, after)
        if min(before, after) < 0 or before + after == 0:
            raise ValueError("Give the response a positive width.")
        return np.clip((self.distance(x, y) + before) / (before + after), 0.0, 1.0)

    def path(self, *, close=True):
        """Incoming matte. close=False returns just the open crossing contour."""
        w = self.wipe
        a = self.offset + w.low + w.v * self.relief
        b = w.u
        if close:
            # Close behind the most recessed part, even while entering.
            back = min(-1.0, a.min() - 1.0)
            a = np.r_[back, a, back]
            b = np.r_[b[0], b, b[-1]]
        if w.reverse:
            a = w.travel - a
        p = sk.Path()
        _points(p, np.column_stack((a, b) if w.axis == "x" else (b, a)), close=close)
        return p

    def paint(self, canvas, outgoing, incoming, *, path=None, before=None, after=None):
        """Repaint the same foreground on both sides of a two-tone crossing.

        Use opaque fills. For complex art draw each full composition yourself
        with the incoming one clipped to edge.path(). Keep the same ink pose.
        """
        if path is not None and (before is None or after is None):
            raise ValueError("Choose a legible foreground on each side.")
        canvas.drawPaint(outgoing)
        if path is not None:
            canvas.drawPath(path, before)
        canvas.save()
        try:
            canvas.clipPath(self.path(), doAntiAlias=True)
            canvas.drawPaint(incoming)
            if path is not None:
                canvas.drawPath(path, after)
        finally:
            canvas.restore()


def _samples(pts, step, weight=None):
    """Subdivide a segment without discarding the two original corner points."""
    p = np.asarray([tuple(q) for q in pts], dtype=float)
    length = np.linalg.norm(np.diff(p, axis=0), axis=1).sum()
    n = max(1, math.ceil(length / step))
    if len(p) > 2:
        # Flatness of a polynomial arc over 1/n is bounded by max |f''| / 8n².
        d2 = np.linalg.norm(np.diff(p, n=2, axis=0), axis=1).max()
        n = max(n, math.ceil(math.sqrt(d2 * (len(p) - 1) * (len(p) - 2) / 0.64)))
    if weight is not None:
        if not math.isfinite(weight) or not 0 < weight <= 2:
            raise ValueError(
                "Convert extreme rational conics to ordinary Beziers first."
            )
        n = max(n, math.ceil(math.sqrt(12 * length)))
    if n > 100_000:
        raise ValueError("Crop the shape or increase the sampling step.")
    t = np.arange(1, n + 1, dtype=float)[:, None] / n
    s = 1 - t
    if len(p) == 2:
        return s * p[0] + t * p[1]
    if len(p) == 3:
        w = 1 if weight is None else weight
        return (s * s * p[0] + 2 * w * t * s * p[1] + t * t * p[2]) / (
            s * s + 2 * w * t * s + t * t
        )
    return s**3 * p[0] + 3 * t * s * s * p[1] + 3 * s * t * t * p[2] + t**3 * p[3]


def _contours(path, step):
    it = sk.Path.RawIter(path)
    chunks = []
    while True:
        verb, pts = it.next()
        if verb in (sk.Path.kMove_Verb, sk.Path.kClose_Verb, sk.Path.kDone_Verb):
            if chunks:
                close = verb == sk.Path.kClose_Verb
                if close and not np.array_equal(chunks[-1][-1], chunks[0][0]):
                    chunks.append(_samples((chunks[-1][-1], chunks[0][0]), step))
                yield np.concatenate(chunks), close
                chunks = []
            if verb == sk.Path.kDone_Verb:
                return
            if verb == sk.Path.kMove_Verb:
                chunks = [np.array([tuple(pts[0])], dtype=float)]
        else:
            weight = it.conicWeight() if verb == sk.Path.kConic_Verb else None
            chunks.append(_samples(pts, step, weight))


def outlines(path, *, resolve=False):
    """Split closed subpaths in drawing order, retaining the actual Béziers.

    With resolve=True, first compute the visible boundaries of the fill.
    This separates loops drawn in one pen stroke and removes overlaps, so
    the resulting curves and drawing order can change. Select one glyph at
    a time. Pair outside with outside, then hole with hole, and reassemble
    with an even-odd fill.
    """
    if path.isEmpty() or not path.isFinite() or path.isInverseFillType():
        raise ValueError("Use finite, bounded ink outlines.")
    if resolve:
        # Validate closed input before the boolean operation can close gaps.
        outlines(path)
        path = sk.Simplify(path)
        if path is None or path.isEmpty():
            raise ValueError("The fill has no visible boundaries.")
    it = sk.Path.RawIter(path)
    parts = []
    part = None
    while True:
        verb, pts = it.next()
        if verb in (sk.Path.kMove_Verb, sk.Path.kDone_Verb):
            if part is not None:
                raise ValueError("Close every subpath before separating the outlines.")
            if verb == sk.Path.kDone_Verb:
                return tuple(parts)
            part = sk.Path().moveTo(pts[0])
        elif verb == sk.Path.kClose_Verb:
            if part is None or part.countVerbs() < 2:
                raise ValueError("Remove empty outlines.")
            parts.append(part.close())
            part = None
        elif verb == sk.Path.kLine_Verb:
            part.lineTo(pts[1])
        elif verb == sk.Path.kQuad_Verb:
            part.quadTo(pts[1], pts[2])
        elif verb == sk.Path.kConic_Verb:
            part.conicTo(pts[1], pts[2], it.conicWeight())
        else:
            part.cubicTo(pts[1], pts[2], pts[3])


def _extrema(points):
    """Choose top, right, bottom and left. Prefer the middle of a flat side."""
    center = (points.min(axis=0) + points.max(axis=0)) / 2
    indices = []
    for axis, sign in ((1, -1), (0, 1), (1, 1), (0, -1)):
        d = points[:, axis] * sign
        ties = np.flatnonzero(d == d.max())
        away = np.abs(points[ties, 1 - axis] - center[1 - axis])
        indices.append(int(ties[np.argmin(away)]))
    if len(set(indices)) != 4:
        raise ValueError(
            "Extrema coincide. Supply explicit landmark pairs for this shape."
        )
    return indices


class Morph:
    """Match two single filled outlines by landmarks in screen coordinates.

    Supply (source_point, target_point) pairs. The points snap to the nearest
    corner or sampled point, within tolerance. The path can start anywhere.
    For two rounded shapes, pairs="extrema" matches their four sides. Otherwise
    follow matching shoulders, terminals or corners. Check for folds. For a changing number of holes consider kinetic.InkFlow.
    """

    def __init__(self, source, target, pairs, *, step=2.0, tolerance=4.0):
        import motion

        _check(step, tolerance)
        if step <= 0 or tolerance < 0:
            raise ValueError(
                "Choose positive sampling and nonnegative snapping distances."
            )
        auto = isinstance(pairs, str) and pairs == "extrema"
        if not auto:
            p = np.asarray(list(pairs), dtype=float)
            if (
                p.ndim != 3
                or p.shape[1:] != (2, 2)
                or not len(p)
                or not np.isfinite(p).all()
            ):
                raise ValueError(
                    "Give one or more matching pairs of finite (x, y) points."
                )

        def index(path, goals):
            if path.isEmpty() or not path.isFinite() or path.isInverseFillType():
                raise ValueError("Use finite, bounded ink outlines.")
            contours = list(_contours(path, step))
            if len(contours) != 1 or not contours[0][1]:
                raise ValueError(
                    "Use one closed contour per path. Pair any holes separately."
                )
            points = contours[0][0]
            points = points[
                np.linalg.norm(points - np.roll(points, -1, axis=0), axis=1) > 1e-8
            ]
            if len(points) < 3:
                raise ValueError("Use a nonempty filled outline.")
            if auto:
                return points, _extrema(points)
            pins = []
            for i, point in enumerate(goals):
                d = np.linalg.norm(points - point, axis=1)
                j = int(np.argmin(d))
                if d[j] > tolerance:
                    raise ValueError(
                        f"Pin {i} is {d[j]:.2f} pixels off the sampled outline."
                    )
                pins.append(j)
            return points, pins

        a, pa = index(source, None if auto else p[:, 0])
        b, pb = index(target, None if auto else p[:, 1])
        self.source = sk.Path(source)
        self.target = sk.Path(target)
        self.pair = motion.contour(a, b, tuple(sorted(zip(pa, pb))), spacing=step)
        for points in (self.pair.start, self.pair.stop):
            points.flags.writeable = False

    def at(self, phase):
        """One fraction or a phase per vertex in self.pair, exact rested ends."""
        xy = self.pair.at(phase)
        if np.all(np.asarray(phase) == 0):
            return sk.Path(self.source)
        if np.all(np.asarray(phase) == 1):
            return sk.Path(self.target)
        path = sk.Path()
        _points(path, xy, close=True)
        return path


class Flex:
    """Bend a vector along the active part of a crossing. Cache once per shape.

    Use a step in final pixels small enough to sample the shortest feature of
    the deformation. Holes, hard corners and separate strokes travel together.
    When clear of the shape, return the original curves for the final read.
    """

    def __init__(self, path, *, step=4.0):
        _check(step)
        if step <= 0 or path.isEmpty() or not path.isFinite():
            raise ValueError(
                "Use a nonempty finite vector and a positive sampling step."
            )
        self.path = sk.Path(path)
        self.step = step
        points, self.closed = zip(*_contours(path, step))
        self._breaks = np.cumsum([len(p) for p in points[:-1]], dtype=np.intp)
        self.xy = np.concatenate(points)
        self.xy.flags.writeable = False

    def map(self, transform):
        """Apply transform(x,y) -> (new_x,new_y) on arrays in output coordinates."""
        xx, yy = transform(*self.xy.T)
        xy = np.column_stack(np.broadcast_arrays(xx, yy))
        if xy.shape != self.xy.shape or not np.isfinite(xy).all():
            raise ValueError("Map each vector point to one finite position.")
        if np.allclose(xy, self.xy, rtol=0.0, atol=1e-8):
            return sk.Path(self.path)
        p = sk.Path()
        p.setFillType(self.path.getFillType())
        for pts, close in zip(np.split(xy, self._breaks), self.closed):
            _points(p, pts, close=close)
        return p

    def pull(self, edge, *, reach, shift):
        """A narrow shoulder travels with the edit. Positive shift follows travel.

        Both the offset and its first two derivatives vanish at the boundary.
        Limiting peak displacement to half the radius keeps the map monotone.
        """
        _check(reach, shift)
        if reach < 3 * self.step or abs(shift) > 0.5 * reach:
            raise ValueError(
                "Allow three sampling steps of reach. Shift by at most half the reach."
            )
        signed = -shift if edge.wipe.reverse else shift

        def deform(x, y):
            q = np.clip(edge.distance(x, y) / reach, -1, 1)
            delta = signed * (1 - q * q) ** 3
            if edge.wipe.axis == "x":
                return x + delta, y
            return x, y + delta

        return self.map(deform)


class Ribbon:
    """One pair of moving edges for an image, a vector and a foreground mask.

    Supply corresponding screen points on the two edges, in the same order.
    Positions along and across are fractions in [0, 1]. For example, at(.2, 0)
    is on the first edge, at(.2, .5) is midway across. Distances along can be
    assigned with knots. Keep both edges smooth and each quad convex.
    """

    def __init__(self, first, second, *, knots=None):
        a = np.array(first, dtype=float, copy=True)
        b = np.array(second, dtype=float, copy=True)
        if (
            a.ndim != 2
            or a.shape[1] != 2
            or a.shape != b.shape
            or len(a) < 2
            or not np.isfinite(a).all()
            or not np.isfinite(b).all()
        ):
            raise ValueError("Give each edge the same number of finite (x, y) points.")
        s = (
            np.linspace(0, 1, len(a))
            if knots is None
            else np.array(knots, dtype=float, copy=True)
        )
        if (
            s.shape != (len(a),)
            or s[0] != 0
            or s[-1] != 1
            or not np.isfinite(s).all()
            or np.min(np.diff(s)) <= 0
        ):
            raise ValueError(
                "Use one increasing knot per pair, starting at 0 and ending at 1."
            )
        # Check the four corners of each bilinear patch. Its signed area
        # derivative is affine in the two coordinates, so a sign change
        # cannot hide inside a patch whose four extrema agree.
        da, db = np.diff(a, axis=0), np.diff(b, axis=0)
        across = b - a
        signs = np.stack(
            [
                d[:, 0] * v[:, 1] - d[:, 1] * v[:, 0]
                for d in (da, db)
                for v in (across[:-1], across[1:])
            ]
        )
        ok = np.isfinite(signs) & (signs * np.sign(signs[0, 0]) > 1e-8)
        bad = np.flatnonzero(~ok.all(axis=0))
        if bad.size:
            raise ValueError(
                f"Ribbon turns inside out or collapses in section {bad[0]}. "
                "Ease the turn or narrow the gap between the edges."
            )
        self.first, self.second, self.knots = a, b, s
        for array in (a, b, s):
            array.flags.writeable = False

    @classmethod
    def along(cls, curve, width, *, footprint=None):
        """Center a band on a motion.Polyline. Width may vary by point.

        Supply enough points to follow the bend. The footprint is the span
        in path pixels used for the tangent. Closed lines include their
        repeated endpoint. For a varying width, match that seam.
        """
        s = curve.distances
        if footprint is None:
            footprint = float(np.min(np.diff(s)))
        w = np.broadcast_to(np.asarray(width, dtype=float), s.shape)
        if not np.isfinite(w).all() or np.min(w) <= 0 or curve.closed and w[0] != w[-1]:
            raise ValueError(
                "Use a positive width at every point. Match both sides of a loop."
            )
        x, y, theta = curve.pose(s, footprint).T
        across = np.column_stack((-np.sin(theta), np.cos(theta))) * (0.5 * w[:, None])
        center = np.column_stack((x, y))
        return cls(center - across, center + across, knots=s / curve.length)

    def at(self, along, across):
        """Map one pair or broadcast arrays to (x, y) screen coordinates."""
        s, t = np.broadcast_arrays(
            np.asarray(along, dtype=float), np.asarray(across, dtype=float)
        )
        if not np.all((s >= 0) & (s <= 1) & (t >= 0) & (t <= 1)):
            raise ValueError("Keep both ribbon coordinates between 0 and 1.")
        return tuple(
            (1 - t) * np.interp(s, self.knots, a) + t * np.interp(s, self.knots, b)
            for a, b in zip(self.first.T, self.second.T)
        )

    def band(self, start=0.0, stop=1.0, *, top=0.0, bottom=1.0):
        """Filled path for any section, including a static reveal at either end."""
        if not (0 <= start <= stop <= 1 and 0 <= top <= bottom <= 1):
            raise ValueError("Order the four edges within the ribbon.")
        p = sk.Path()
        if start < stop and top < bottom:
            s = np.r_[
                start, self.knots[(self.knots > start) & (self.knots < stop)], stop
            ]
            v = np.r_[
                np.column_stack(self.at(s, top)),
                np.column_stack(self.at(s[::-1], bottom)),
            ]
            _points(p, v, close=True)
        return p

    def map(self, shape, rect):
        """Wrap a graphic.Flex vector from its flat source rectangle."""
        x_min, t, x_max, b = rect
        _check(x_min, t, x_max, b)
        if not (x_min < x_max and t < b):
            raise ValueError("Supply the flat art's (left, top, right, bottom).")
        return shape.map(
            lambda x, y: self.at((x - x_min) / (x_max - x_min), (y - t) / (b - t))
        )

    def draw(self, canvas, image, *, divisions=None, bleed=1.5):
        """Lay a whole Skia image along the moving edges.

        Use a high enough source resolution. The adaptive cross-sections
        bound the triangle error of the bilinear warp to .25 local pixel.
        For a large camera move, fix divisions at the densest required setting.
        Bleed covers the antialiased boundary in local pixels. For a strip
        extending off screen, set bleed=0 to skip padding and clipping.
        """
        self.prepare(image, divisions=divisions, bleed=bleed).draw(canvas)

    def prepare(self, image, *, divisions=None, bleed=1.5):
        """Cache a fixed mesh and its ink for repeated drawing and partial reveals.

        The order follows the stroke. If it crosses itself, later stations
        print on top. See Print.draw for revealing ink in source coordinates.
        """
        delta = np.diff(self.second - self.first, axis=0)
        if divisions is None:
            divisions = max(1, math.ceil(np.hypot(*delta.T).max()))
        _check(bleed)
        if bleed < 0:
            raise ValueError("Use a nonnegative bleed in local pixels.")
        pad = 2 if bleed else 0
        if (
            type(divisions) is not int
            or divisions < 1
            or (divisions + 1 + pad) * (len(self.knots) + pad) > 65535
        ):
            raise ValueError("Use positive whole divisions and at most 65535 vertices.")
        s, t = np.meshgrid(self.knots, np.linspace(0, 1, divisions + 1))
        points = np.stack(self.at(s, t), axis=-1)
        uv = np.stack((s * image.width(), t * image.height()), axis=-1)
        if bleed:
            # The CPU triangle rasterizer has hard outside edges. Extend the
            # material just past the path, then clip to one smooth boundary.
            for axis in (0, 1):
                ends = np.take(points, [0, -1], axis=axis)
                delta = ends - np.take(points, [1, -2], axis=axis)
                length = np.linalg.norm(delta, axis=-1, keepdims=True)
                if (length < 1e-8).any():
                    raise ValueError("Use less bleed at this bend or a wider strip.")
                ends += bleed * delta / length
                points = np.concatenate(
                    (
                        np.take(ends, [0], axis=axis),
                        points,
                        np.take(ends, [1], axis=axis),
                    ),
                    axis=axis,
                )
            uv = np.pad(uv, ((1, 1), (1, 1), (0, 0)), mode="edge")
        rows, stride = points.shape[:2]
        first = np.arange(rows * stride).reshape(rows, stride)[:-1, :-1].T.ravel()
        indices = first[:, None] + np.array([0, stride, 1, 1, stride, stride + 1])
        mesh = sk.Vertices.MakeCopy(
            sk.Vertices.kTriangles_VertexMode,
            list(map(tuple, points.reshape(-1, 2).tolist())),
            list(map(tuple, uv.reshape(-1, 2).tolist())),
            None,
            indices.ravel().tolist(),
        )
        shader = image.makeShader(
            sk.TileMode.kClamp,
            sk.TileMode.kClamp,
            sk.SamplingOptions(sk.FilterMode.kLinear),
        )
        return Print(mesh, shader, self.band() if bleed else None, image.width())


class Bend:
    """Straighten or recurve a painted ribbon without collapsing a half turn.

    Interpolate lengths and continuous angles around a pivot on the spine.
    Both ribbons run the same way. Their knots identify matching stations.
    A positive whole turn adds a clockwise rotation on a y-down stage.
    """

    def __init__(self, source, target, *, pivot=0.5, turns=0):
        _check(pivot)
        if not 0 <= pivot <= 1 or type(turns) is not int:
            raise ValueError("Use a pivot along the stroke and a whole turn count.")
        self.source, self.target = source, target
        self.pivot = pivot
        # Equivalent decimal stations can differ by one rounding step
        # (e.g. .3 and the third tenth of a sampled segment). Avoid making
        # a zero-length tangent between them. Preserve the exact endpoints.
        knots = np.union1d(source.knots, target.knots)
        eps = 32 * np.finfo(float).eps
        keep = (np.diff(knots) > eps) & (knots[1:] < 1 - eps)
        self.knots = np.r_[0.0, knots[1:][keep], 1.0]
        self.knots.flags.writeable = False
        j = max(0, np.searchsorted(self.knots, pivot) - 1)

        def measure(band):
            a = np.column_stack(band.at(self.knots, 0))
            b = np.column_stack(band.at(self.knots, 1))
            arms = (b - a) * 0.5
            steps = np.diff((a + b) * 0.5, axis=0)
            along = np.unwrap(np.arctan2(steps[:, 1], steps[:, 0]))
            bearing = np.r_[along, along[-1]]
            turn = np.arctan2(arms[:, 1], arms[:, 0]) - bearing
            skew = np.arctan2(np.sin(turn), np.cos(turn))
            return (
                np.linalg.norm(steps, axis=1),
                along,
                np.linalg.norm(arms, axis=1),
                skew,
                np.asarray(band.at(pivot, 0.5)),
            )

        self._a, self._b = measure(source), measure(target)
        if np.any(self._a[3] * self._b[3] <= 0):
            raise ValueError("Match the two stroke directions before bending.")
        delta = (self._a[1][j] - self._b[1][j]) / (2 * math.pi)
        self._b[1][:] += (round(float(delta)) + turns) * 2 * math.pi

    def at(self, phase, *, pin=None, narrow=False):
        """Return a Ribbon. Optionally pin its pivot to an authored (x,y).

        Set narrow to cap the local width at a tight bend. Otherwise an
        inside-out patch raises as usual. Inspect crossings in the picture.
        """
        _check(phase)
        if not 0 <= phase <= 1:
            raise ValueError("Keep the bend phase in [0,1].")
        position = None if pin is None else np.asarray(pin, dtype=float)
        if position is not None and (
            position.shape != (2,) or not np.isfinite(position).all()
        ):
            raise ValueError("Supply one finite x, y for the pivot.")
        if phase == 0 or phase == 1:
            band = self.source if phase == 0 else self.target
            if position is None:
                return band
            offset = position - band.at(self.pivot, 0.5)
            return Ribbon(band.first + offset, band.second + offset, knots=band.knots)
        length, angle, radius, skew, point = (
            (1 - phase) * a + phase * b for a, b in zip(self._a, self._b)
        )

        def polar(a):
            return np.column_stack((np.cos(a), np.sin(a)))

        steps = length[:, None] * polar(angle)
        mid = np.vstack(((0, 0), np.cumsum(steps, axis=0)))
        center = np.array([np.interp(self.pivot, self.knots, col) for col in mid.T])
        mid += (point if position is None else position) - center
        arm_angle = np.r_[angle, angle[-1]] + skew
        if narrow:
            # At either end, both long edges must point to the same side of
            # that end's cross section. Project along its normal to bound
            # the *other* end's width. Apply both bounds at a shared knot.
            turn = np.abs(np.sin(np.diff(arm_angle)))
            scale = length / np.maximum(turn, 1e-12)
            radius[1:] = np.minimum(
                radius[1:], 0.99999 * scale * np.abs(np.sin(skew[:-1]))
            )
            radius[:-1] = np.minimum(
                radius[:-1], 0.99999 * scale * np.abs(np.sin(arm_angle[1:] - angle))
            )
        arms = radius[:, None] * polar(arm_angle)
        return Ribbon(mid - arms, mid + arms, knots=self.knots)


class Print:
    """A textured ribbon prepared once. Reuse under any canvas transform."""

    def __init__(self, mesh, shader, clip, width):
        self._mesh, self._ink, self._clip, self._width = mesh, shader, clip, width

    def draw(self, canvas, start=0.0, stop=1.0, *, feather=0.0, opacity=1.0, mask=None):
        """Print the interval [start, stop] without stretching or repainting.

        Start and stop use the same coordinates as Ribbon.at. The feather
        softens the interval on the inside, tapering to zero at either end of
        the stroke. Mask is an optional additional Skia shader whose alpha is
        evaluated in source image pixels. An opaque sample preserves the ink.
        """
        _check(start, stop, feather, opacity)
        if not (0 <= start <= stop <= 1 and 0 <= opacity <= 1 and 0 <= feather <= 1):
            raise ValueError("Order the ends and use fractions between 0 and 1.")
        if start == stop or opacity == 0:
            return
        ink = self._ink
        if start > 0 or stop < 1:
            w = self._width
            x, y = start * w, stop * w
            a = min(feather, start, (stop - start) * 0.5) * w
            b = min(feather, 1 - stop, (stop - start) * 0.5) * w
            # Repeated gradient stops express a hard cut. Avoid the endpoint
            # convention by putting them inside a wider, finite interval.
            clip = sk.GradientShader.MakeLinear(
                [(-w, 0), (2 * w, 0)],
                [0, 0, 0xFFFFFFFF, 0xFFFFFFFF, 0, 0],
                [
                    0,
                    (x + w) / (3 * w),
                    (x + w + a) / (3 * w),
                    (y + w - b) / (3 * w),
                    (y + w) / (3 * w),
                    1,
                ],
            )
            ink = sk.Shaders.Blend(sk.BlendMode.kDstIn, ink, clip)
        if mask is not None:
            ink = sk.Shaders.Blend(sk.BlendMode.kDstIn, ink, mask)
        paint = sk.Paint(Shader=ink)
        paint.setAlphaf(opacity)
        canvas.save()
        try:
            if self._clip is not None:
                canvas.clipPath(self._clip, doAntiAlias=True)
            canvas.drawVertices(self._mesh, paint, sk.BlendMode.kModulate)
        finally:
            canvas.restore()


def _tangents(t, positions):
    """C1 monotone Hermite slopes. Come to rest at either end and on a hold."""
    d = np.diff(positions, axis=0) / np.diff(t)[:, None]
    a, b = d[:-1], d[1:]
    m = np.zeros_like(positions)
    np.divide(2 * a * b, a + b, out=m[1:-1], where=(a * b > 0))
    return m


@dataclass(frozen=True)
class Focus:
    """One reading position. Speed is the shared horizontal motion in pixels per time unit."""

    dx: float
    speed: float
    box: tuple
    groups: tuple

    def draw(self, canvas, color, *, rest=None, blur=0.0):
        """Pass ARGB inks. Keep other words still and optionally defocus them."""
        for group in self.groups:
            group.draw(canvas, color, start_color=rest, blur=blur)


class TypeOnPath:
    """Let a shaped line travel along a motion.Polyline in output pixels.

    Keep each cluster rigid, or supply kinetic.Phrase groups to keep words
    together. Set one anchor in visible bounds. Its horizontal cut through
    the line follows the curve, so a gently curving path through the middle
    of the letters preserves more of the spacing than one below the feet.
    """

    def __init__(self, line, *, groups=None, anchor=(0.5, 0.5)):
        u, v = anchor
        _check(u, v)
        if not (0 <= u <= 1 and 0 <= v <= 1):
            raise ValueError("Choose a point in the visible bounds of the line.")
        if groups is None:
            self.parts = line.clusters
        else:
            import kinetic as kt

            self.parts = kt.Phrase(line, groups).parts
        if not self.parts:
            raise ValueError("Place a line with visible ink.")
        self._flat = sk.Path(line.path)
        self.x, self.y = line.anchor(u, v)
        x_min, _, x_max, _ = line.ink
        self.width = x_max - x_min
        # The bearings can be asymmetric. Keep the space that came from shaping.
        self._center = np.array(
            [
                p.left + p.advance / 2 if p.advance > 0 else p.anchor()[0]
                for p in self.parts
            ]
        )
        self._span = np.array(
            [
                p.advance if p.advance > 0 else max(p.ink[2] - p.ink[0], 1.0)
                for p in self.parts
            ]
        )
        self._center.flags.writeable = self._span.flags.writeable = False

    def pieces(self, curve, distance=None, *, scale=1.0, offset=0.0, extend=False):
        """Return (original ink, placed path) pairs for separate masks or color.

        Distance is measured from the first point, halfway by default. On an
        open path include the centers of all parts or pass extend=True to
        continue on both end tangents. Closed paths wrap. Positive offset
        shifts to the right in the direction of travel in screen space.
        """
        stops = self._poses(curve, distance, scale, offset, extend)
        return self._placed(stops, scale)

    def _poses(self, curve, distance, scale, offset, extend):
        distance = curve.length / 2 if distance is None else distance
        _check(distance, scale, offset)
        if scale <= 0 or (curve.closed and self.width * scale > curve.length):
            raise ValueError("Use a positive scale and fit the line within one lap.")
        places = distance + (self._center - self.x) * scale
        return curve.pose(places, self._span * scale, offset=offset, extend=extend)

    def _placed(self, stops, scale):
        paths = []
        for part, x0, (x, y, angle) in zip(self.parts, self._center, stops):
            a, b = scale * math.cos(angle), scale * math.sin(angle)
            matrix = sk.Matrix.MakeAll(
                a, -b, x - a * x0 + b * self.y, b, a, y - b * x0 - a * self.y, 0, 0, 1
            )
            placed = sk.Path()
            part.path.transform(matrix, placed)
            if not placed.isFinite():
                raise ValueError("Check path coordinates and scale.")
            paths.append((part, placed))
        return tuple(paths)

    def at(self, curve, distance=None, *, scale=1.0, offset=0.0, extend=False):
        """Return one vector. Check letter clearance on the sharpest turn."""
        stops = self._poses(curve, distance, scale, offset, extend)
        # Reassembling the line cluster by cluster can round an edge differently
        # on the very frame that hands it to the original, unbent drawing.
        if (
            scale == 1
            and np.all(np.abs(stops[:, 2]) < 1e-12)
            and np.all(np.abs(stops[:, 1] - self.y) < 1e-8)
            and np.all(np.abs(stops[:, 0] - self._center) < 1e-8)
        ):
            return sk.Path(self._flat)
        path = sk.Path()
        for _, piece in self._placed(stops, scale):
            path.addPath(piece)
        return path


class Follow:
    """Run a continuous line past a reading point without stopping at each word.

    Give a kinetic.Phrase and the moments its groups should be in exact focus.
    Optional holds give a duration per group before the next move starts.
    A short line holds still as attention travels. A long line moves just far
    enough to keep each active group within the horizontal span at its cue.
    The rest of the line may extend beyond the image. No clipping is applied.
    """

    def __init__(self, phrase, marks, span, *, holds=None):
        self.parts = phrase.parts
        times = tuple(marks)
        x_min, x_max = span
        _check(x_min, x_max, *times)
        if (
            x_min >= x_max
            or len(times) != len(self.parts)
            or any(j <= i for i, j in pairwise(times))
        ):
            raise ValueError("Give an ordered span and one increasing cue per group.")
        dwell = (0.0,) * len(times) if holds is None else tuple(holds)
        _check(*dwell)
        if (
            len(dwell) != len(times)
            or min(dwell) < 0
            or any(t + hold >= stop for t, hold, stop in zip(times, dwell, times[1:]))
        ):
            raise ValueError(
                "Give a nonnegative hold per group. Leave time to reach the next cue."
            )
        moments, indices = [], []
        for i, (t, hold) in enumerate(zip(times, dwell)):
            moments.append(t)
            indices.append(i)
            if hold > 0 and i + 1 < len(times):
                moments.append(t + hold)
                indices.append(i)
        self.t = np.array(moments, dtype=float)
        if np.any(~np.isfinite(self.t)) or np.any(self.t[1:] <= self.t[:-1]):
            raise ValueError("Use distinct representable cue and hold times.")
        self._indices = np.array(indices, dtype=int)
        L, _, R, _ = phrase.run.ink
        centers = []
        self._size = []
        for part in self.parts:
            x, y, X, Y = part.ink
            if X - x > x_max - x_min:
                raise ValueError("Each focus group must fit its reading span.")
            pos = (x + X) / 2
            # Lock at both ends of a long line. Center the whole short line.
            shift = (
                (x_min + x_max - L - R) / 2
                if R - L <= x_max - x_min
                else min(x_min - L, max(x_max - R, (x_min + x_max) / 2 - pos))
            )
            centers.append((shift, pos + shift))
            self._size.append(((X - x) / 2, y, Y))
        self._keys = np.asarray(centers, float)[self._indices]
        self._m = _tangents(self.t, self._keys)
        self._size = np.array(self._size, float)[self._indices]

    def at(self, t):
        """The focus box, shared translation and per-group inks on the same clock."""
        import kinetic as kt

        _check(t)
        t = min(self.t[-1], max(self.t[0], t))
        a = min(
            len(self.t) - 2, max(0, int(np.searchsorted(self.t, t, side="right")) - 1)
        )
        if a < 0:
            dx, cx = self._keys[0]
            speed = index = 0.0
            w, y, b = self._size[0]
        else:
            d = self.t[a + 1] - self.t[a]
            s = (t - self.t[a]) / d
            p = s * s * (3 - 2 * s)
            start, end = self._keys[a : a + 2]
            m, n = self._m[a : a + 2]
            dx, cx = start + (end - start) * p + d * s * (1 - s) * ((1 - s) * m - s * n)
            speed = (
                6 * s * (1 - s) / d * (end[0] - start[0])
                + (1 - s) * (1 - 3 * s) * m[0]
                + s * (3 * s - 2) * n[0]
            )
            w, y, b = (1 - p) * self._size[a] + p * self._size[a + 1]
            index = self._indices[a] + p * (self._indices[a + 1] - self._indices[a])
        groups = tuple(
            kt.Reading(item, float(dx), 0.0, min(1.0, abs(i - index)))
            for i, item in enumerate(self.parts)
        )
        return Focus(float(dx), float(speed), (cx - w, y, cx + w, b), groups)
