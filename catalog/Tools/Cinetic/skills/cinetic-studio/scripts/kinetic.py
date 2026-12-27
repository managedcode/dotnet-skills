"""Small tools for shaped, moving display text and short, local pixel exchanges.

Use one time unit throughout, and output pixels after layout. Requires lettering.py,
Skia, HarfBuzz and NumPy. Keep interactive state and creative choices in the film.
"""

import math
import operator
import re
from dataclasses import dataclass

import numpy as np
import skia as sk

import lettering as lt


def _check(*values):
    if not all(math.isfinite(v) for v in values):
        raise ValueError("Use finite coordinates and times.")


def _ease(x):
    # Fast front, long release. Continuous velocity at both ends.
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 4 * (1.0 + 4.0 * x)


def title(file, text, *, size=88, frame=(1920, 1080), center=(0.5, 0.5), margin=0.09,
          tracking=0.0, axes=None):
    """Shape and optically center one editorial line. Never shrink it silently.

    Size is in em pixels at a short edge of 1080. The center and margin are
    fractions of each dimension. For a live control use lettering.shape instead.
    """
    w, h = frame
    x, y = center
    _check(w, h, x, y, margin, size, tracking)
    if min(w, h, size) <= 0 or not 0 <= margin < 0.5 or not (0 <= x <= 1 and 0 <= y <= 1):
        raise ValueError("Check size, center, frame and safe margins.")
    line = lt.shape(file, text, tracking=tracking, axes=lt.check_face(file, axes))
    run = line.place(size * min(w, h) / 1080, w * x, h * y, align=0.5, center_ink=True)
    if not run.fits((w * margin, h * margin, w * (1 - margin), h * (1 - margin))):
        raise ValueError("Display ink leaves the safe area. Rephrase or stage two successive reads.")
    return run


def alternates(file, lines, *, prefix="", size=88, frame=(1920, 1080), center=(.5, .5),
               margin=.09, tracking=0.0, axes=None):
    """Align several readings on one baseline. Shape each complete version.

    For a shared left-to-right prefix reserve the width of the longest version.
    Align all prefixes, including a reading of the prefix alone, to one origin.
    Without a prefix, center each by its own ink.
    Return Placed runs for individual drawing, selection or Phrase construction.
    """
    if isinstance(lines, str) or not isinstance(prefix, str):
        raise ValueError("Provide separate lines and an optional common prefix.")
    choices = tuple(lines)
    if len(choices) < 2 or not all(isinstance(s, str) and s.strip() and
                                   s == s.strip() and len(s.splitlines()) == 1 for s in choices):
        raise ValueError("Provide at least two single lines, without surrounding whitespace.")
    if prefix and (prefix.strip() != prefix or
                   any(s != prefix and not s.startswith(prefix + " ") for s in choices)):
        raise ValueError("Use a shared prefix ending at a word boundary before a replacement.")
    w, h = frame
    cx, cy = center
    _check(w, h, cx, cy, margin, size, tracking)
    if not (min(w, h, size) > 0 and 0 <= margin < .5 and 0 <= cx <= 1 and 0 <= cy <= 1):
        raise ValueError("Check size, center, frame and safe margins.")
    px = size * min(w, h) / 1080
    axes = lt.check_face(file, axes)
    layouts = [lt.shape(file, text, tracking=tracking, axes=axes) for text in choices]
    probes = [line.place(px, 0, 0) for line in layouts]
    if prefix:
        marks = [p.select(prefix) for p in probes]
        # Context-dependent shaping and mixed directions can change the origin.
        a = marks[0]
        if any(abs(m.left) > .01 or abs(a.advance - m.advance) > .01 or
               a.path != m.path for m in marks):
            raise ValueError("Use a stable left-to-right prefix and shaping context.")
    left, top, right, bottom = zip(*(p.ink for p in probes))
    baseline = cy * h - .5 * (min(top) + max(bottom))
    common_x = cx * w - .5 * (min(left) + max(right))
    runs = tuple(line.place(px, common_x if prefix else cx * w - .5 * (l + r), baseline)
                 for line, l, r in zip(layouts, left, right))
    safe = w * margin, h * margin, w * (1 - margin), h * (1 - margin)
    if not all(p.fits(safe) for p in runs):
        raise ValueError("A reading leaves the safe area. Rephrase or change the shot.")
    return runs


@dataclass(frozen=True)
class Reading:
    """A full-size group already in view. Remaining motion falls from one to zero."""

    ink: lt.Ink
    dx: float
    dy: float
    remaining: float

    @property
    def box(self):
        l, t, r, b = self.ink.ink
        return l + self.dx, t + self.dy, r + self.dx, b + self.dy

    def draw(self, canvas, color, *, start_color=None, blur=0):
        """Pass ARGB inks and a local blur sigma in pixels. No scaling or masking."""
        _check(blur)
        if blur < 0:
            raise ValueError("Blur sigma must be nonnegative.")
        u = self.remaining
        if start_color is not None and u:
            channels = (24, 16, 8, 0)
            color = sum(round((1 - u) * ((int(color) >> b) & 255) +
                              u * ((int(start_color) >> b) & 255)) << b for b in channels)
        paint = sk.Paint(AntiAlias=True, Color=color)
        if blur * u > .15:
            paint.setMaskFilter(sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, blur * u))
        canvas.save()
        try:
            canvas.translate(self.dx, self.dy)
            canvas.drawPath(self.ink.path, paint)
        finally:
            canvas.restore()


def _remaining(age, half):
    # Clip the last fraction of a pixel after seven half-lives, including at the boundary.
    u = max(0., min(7., age / half))
    return (2. ** (7. - u) - 1.) / 127.


@dataclass(frozen=True)
class Word:
    """One already-shaped group, its translation and its independent arrival."""

    ink: lt.Ink
    dx: float
    phase: float

    @property
    def box(self):
        l, t, r, b = self.ink.ink
        return (l + self.dx, t, r + self.dx, b)

    def draw(self, canvas, color, *, lift=0, blur=0, accent=None, mask=False):
        """Vertical reveal in its own slot. A brief tint sharpens to the final ink.

        lift and blur sigma are output pixels at this layer's scale. Pass ARGB
        integers. Use the exposed ink and dx directly for other movement.
        """
        _check(lift, blur)
        if blur < 0:
            raise ValueError("Blur sigma must be nonnegative.")
        if self.phase <= 0:
            return
        l, t, r, b = self.ink.ink
        rem = 1 - self.phase
        sigma = blur * rem
        paint = sk.Paint(AntiAlias=True, Color=color)
        if accent is not None and rem > 0:
            edge = l + (r - l) * self.phase
            spread = max(1.0, min((r - l) * 0.45, b - t))
            edge += (self.phase * 2 - 1) * spread
            paint.setShader(sk.GradientShader.MakeLinear(
                [(edge - spread, 0), (edge + spread, 0)], [color, accent]
            ))
        if sigma > 0.15:
            paint.setMaskFilter(sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, sigma))
        canvas.save()
        try:
            canvas.translate(self.dx, 0)
            if mask:
                pad = max(2.0, 3 * sigma)
                canvas.clipRect(sk.Rect.MakeLTRB(l - pad, t - 1, r + pad, b + 1), doAntiAlias=True)
            canvas.translate(0, lift * rem)
            canvas.drawPath(self.ink.path, paint)
        finally:
            canvas.restore()


class Phrase:
    """Place words once. Animate only the space needed by each incoming group.

    groups partitions the text in reading order. Breaks must occur at word
    boundaries. Keep a single script and direction. Include punctuation.
    """
    def __init__(self, run, groups=None):
        words = run.text.split()
        grouping = words if groups is None else list(groups)
        if (not grouping or not all(isinstance(s, str) and s.strip() for s in grouping)
                or [w for s in grouping for w in s.split()] != words):
            raise ValueError("Each group must cover its words exactly once, in reading order.")
        spans = [m.span() for m in re.finditer(r"\S+", run.text)]
        parts, widths, j = [], [], 0
        center = run.anchor()[0]
        a, b = math.inf, -math.inf
        for group in grouping:
            i = j
            j += len(group.split())
            start, end = spans[i][0], spans[j - 1][1]
            path = sk.Path()
            pieces = [p for p in run.clusters if start <= p.start < end]
            if not pieces:
                raise ValueError("One of the requested groups has no ink.")
            for p in pieces:
                if p.start + len(p.text) > end:
                    raise ValueError("Keep the full shaping cluster in one group.")
                path.addPath(p.path)
            origin = min(p.left for p in pieces)
            width = max(p.left + p.advance for p in pieces) - origin
            item = lt.Ink(path, origin, run.baseline, width, run.text[start:end], start)
            parts.append(item)
            l, _, r, _ = item.ink
            a, b = min(a, l), max(b, r)
            widths.append(center - (a + b) / 2)
        self.parts, self.shifts = tuple(parts), tuple(widths[:-1] + [0.0])
        self.run = run

    def _balance(self, t, times, lead, move, half=None):
        # Summed residuals handle overlapping shifts and land exactly at zero.
        shift = 0.
        for j in range(1, len(times)):
            age = t + lead - times[j]
            remaining = _remaining(age, half) if move is None else 1 - _ease(age / move)
            shift += (self.shifts[j-1] - self.shifts[j]) * remaining
        return shift

    def read(self, t, starts, *, half, offset=(0., 0.), balance=False, lead=0., move=None):
        """Cut groups on at full size. Return only groups already present.

        By default each appears in its final slot. With balance=True, move the
        existing phrase as one unit to center the new line, starting lead time
        units early. Motion halves approximately every half units. Use one clock.
        Offset is the initial displacement of each new group in local pixels.
        With balance, supply move for an independent re-centering duration.
        This gives the line zero velocity at each isolated start and landing.
        Leave it out to use the incoming ink's half-life for both movements.
        """
        times = tuple(starts)
        x, y = offset
        _check(t, half, x, y, lead, *times)
        if (len(times) != len(self.parts) or half <= 0 or lead < 0 or
                any(b < a for a, b in zip(times, times[1:])) or lead and not balance):
            raise ValueError("Use one ordered onset per group, positive half-life and lead only with balance.")
        if move is not None:
            _check(move)
            if move <= 0 or not balance:
                raise ValueError("Use a positive move duration with balance=True.")
        shift = self._balance(t, times, lead, move, half) if balance else 0.
        visible = []
        for part, onset in zip(self.parts, times):
            if t < onset:
                break
            u = _remaining(t - onset, half)
            visible.append(Reading(part, shift + x * u, y * u, u))
        return tuple(visible)

    def at(self, t, starts, *, duration, lead=0.0, move=None):
        """Return Word objects. starts are the beginnings of visible entrances.

        Motion of the old type starts lead time units earlier. duration may be a
        scalar or a sequence, move is the re-centering duration. Overlap is valid.
        """
        count = len(self.parts)
        times = tuple(starts)
        lengths = (duration,) * count if np.isscalar(duration) else tuple(duration)
        move = max(lengths, default=0) if move is None else move
        _check(t, lead, move, *times, *lengths)
        if (len(times) != count or len(lengths) != count or move <= 0 or lead < 0
                or min(lengths) <= 0 or any(b < a for a, b in zip(times, times[1:]))):
            raise ValueError("Provide one ordered onset and positive duration per group.")
        shift = self._balance(t, times, lead, move)
        return tuple(Word(part, shift, _ease((t - a) / d))
                     for part, a, d in zip(self.parts, times, lengths))


def divide(canvas, run, paint, gap, *, origin=None, normal=(1.0, 0.0), slide=0.0):
    """Cut through ink, moving the halves along a normal and its tangent.

    Draw the next material first. Positive gap is the total perpendicular
    opening, slide the relative distance along the cut. For a gap between
    complete words lay them out individually with motion.row instead.
    """
    a, b = normal
    x, y = origin if origin is not None else run.anchor()
    _check(gap, slide, a, b, x, y)
    length = math.hypot(a, b)
    if length <= 0 or gap < 0:
        raise ValueError("Choose a nonzero normal and a nonnegative gap.")
    if gap == slide == 0:
        canvas.drawPath(run.path, paint)
        return
    a, b = a / length, b / length
    l, t, r, bottom = run.ink
    radius = math.hypot(max(abs(x - l), abs(x - r)), max(abs(y - t), abs(y - bottom))) + 4
    for sign in (-1, 1):
        clip = sk.Path()
        clip.addPoly([(x + radius * (u * a - v * b), y + radius * (u * b + v * a))
                      for u, v in ((0, -1), (sign, -1), (sign, 1), (0, 1))], True)
        canvas.save()
        try:
            canvas.translate(sign * (gap * a - slide * b) / 2,
                             sign * (gap * b + slide * a) / 2)
            canvas.clipPath(clip, doAntiAlias=True)
            canvas.drawPath(run.path, paint)
        finally:
            canvas.restore()


def roll(canvas, old, new, progress, paint, *, next_paint=None, down=False, pad=2):
    """Exchange words in one shared horizontal slot. Progress is an eased phase.

    Lay out both words around the same point or baseline. The union of the ink
    boxes is the slot. Keep other ink out of this union until the roll is done.
    """
    _check(progress, pad)
    if pad < 1:
        raise ValueError("Allow at least one pixel of antialias padding.")
    second = paint if next_paint is None else next_paint
    if progress <= 0 or progress >= 1:
        canvas.drawPath(old.path if progress <= 0 else new.path, paint if progress <= 0 else second)
        return
    l, t, r, b = old.ink
    L, T, R, B = new.ink
    x, y, X, Y = min(l, L) - pad, min(t, T) - pad, max(r, R) + pad, max(b, B) + pad
    step = (1 if down else -1) * (Y - y)
    canvas.save()
    try:
        canvas.clipRect(sk.Rect.MakeLTRB(x, y, X, Y), doAntiAlias=True)
        canvas.translate(0, step * progress)
        canvas.drawPath(old.path, paint)
        canvas.translate(0, -step)
        canvas.drawPath(new.path, second)
    finally:
        canvas.restore()


class SharedText:
    """Keep actual outlines across two shaped lines with the same letter sequence.

    Shape both lines before construction. Keep whole clusters. The kept text may
    have a different size, position, tracking or kerning in its destination. Use
    the same face and variation settings. Occurrence counts start at zero.
    """

    def __init__(self, old, new, text, *, occurrences=(0, 0)):
        i, j = (operator.index(n) for n in occurrences)
        self.old = old
        self.new = new
        self.source = old.select(text, i)
        self.target = new.select(text, j)

        def split(run, center):
            used, others = [], []
            for part in run.clusters:
                if center.start <= part.start < center.start + len(text):
                    used.append(part)
                else:
                    others.append(part)
            return tuple(used), tuple(others)

        a, self.leaving = split(old, self.source)
        b, self.entering = split(new, self.target)
        if [c.text for c in a] != [c.text for c in b] or not self.source.path.isInterpolatable(self.target.path):
            raise ValueError("The selection changes shaped outlines. Choose a stable group.")

        # A match in contour verbs alone can admit two different weights or
        # contextual forms. Compare every point after scaling to the new height.
        heights = [s.ink[3] - s.ink[1] for s in (self.source, self.target)]
        if min(heights) <= 0:
            raise ValueError("Both selections must have visible height.")
        self._ratio = heights[1] / heights[0]
        for first, last in zip(a, b):
            if not first.path.isInterpolatable(last.path):
                raise ValueError("Keep the same contours in each shaping cluster.")
            x, y = first.anchor()
            u, v = last.anchor()
            for n in range(first.path.countPoints()):
                p, q = first.path.getPoint(n), last.path.getPoint(n)
                dx = (p.x() - x) * self._ratio - (q.x() - u)
                dy = (p.y() - y) * self._ratio - (q.y() - v)
                if math.hypot(dx, dy) > max(.005, abs(self._ratio) * .005):
                    raise ValueError("The kept glyph changes shape. Check face, axes and context.")

    def path(self, progress, *, offset=(0, 0)):
        """Return one outline at this instant. Supply an eased fraction and pixel offset."""
        x, y = offset
        _check(progress, x, y)
        t = min(1., max(0., progress))
        p = sk.Path()
        if not self.source.path.interpolate(self.target.path, 1. - t, p):
            raise ValueError("The path geometry changed after layout.")
        if x or y:
            p.offset(x, y)
        return p

    def _sides(self, center, pieces):
        left, _, right, _ = center.ink
        sides = {-1: sk.Path(), 1: sk.Path()}
        for p in pieces:
            a, _, b, _ = p.ink
            if b <= left:
                sides[-1].addPath(p.path)
            elif a >= right:
                sides[1].addPath(p.path)
            else:
                raise ValueError("Ink crosses the wipe. Use path() and choreograph the other clusters.")
        return {k: v for k, v in sides.items() if not v.isEmpty()}

    def draw(self, canvas, progress, paint, *, accent=None, offset=(0, 0)):
        """A letterpress wipe. Unshared letters slide under the outside edges.

        Supply linear time from zero to one. The moving edges are from the
        shaped type. Only use this wipe where each boundary has clear space.
        The optional offset applies to the whole line at this instant.
        """
        _check(progress, *offset)
        t = min(1., max(0., progress))
        if (t == 0 or t == 1) and accent is None and tuple(offset) == (0, 0):
            canvas.drawPath(self.old.path if not t else self.new.path, paint)
            return
        before = self._sides(self.source, self.leaving)
        after = self._sides(self.target, self.entering)
        u = t * t * (3 - 2 * t)
        kept = self.path(u, offset=offset)
        current = kept.computeTightBounds()
        # Anchor each flank at the moving edge adjacent to it. Translation
        # therefore respects kerning changes inside the retained selection.
        for center, source, other, scale, at in (
            (self.source, before, after, 1 + u * (self._ratio - 1), t),
            (self.target, after, before, u + (1 - u) / self._ratio, 1 - t),
        ):
            for side, part in source.items():
                advance = min(1., at / (.50 if side in other else .78))
                if advance == 1:
                    continue
                slide = advance * advance * (3 - 2 * advance)
                edge = center.ink[0 if side < 0 else 2]
                goal = current.left() if side < 0 else current.right()
                box = part.computeTightBounds()
                far = box.left() if side < 0 else box.right()
                # Keep a share of the real side bearing through the wipe. A
                # moving stem should never touch the stationary letter beside it.
                near = box.right() if side < 0 else box.left()
                clearance = max(0., abs(edge - near) - 1. / scale)
                seam = edge + side * min(clearance, (box.height() * .047))
                left = min(far, seam)
                right = max(far, seam)
                canvas.save()
                try:
                    canvas.translate(goal, current.top())
                    canvas.scale(scale, scale)
                    canvas.translate(-edge, -center.ink[1])
                    pad = 2. / scale
                    canvas.clipRect(sk.Rect.MakeLTRB(
                        left - (pad if side < 0 else 0), box.top() - pad,
                        right + (pad if side > 0 else 0), box.bottom() + pad
                    ), doAntiAlias=True)
                    canvas.translate((seam - far) * slide, 0)
                    canvas.drawPath(part, paint)
                finally:
                    canvas.restore()
        canvas.drawPath(kept, paint if accent is None else accent)


def ink_mask(run, rect):
    """Rasterize a placed glyph group in a tight (left, top, width, height) crop.

    Returns coverage as float32 in [0,1]. Coordinates are in the placed run's
    space. A crop can include the extents of other paths that share this stage.
    """
    x, y, w, h = map(operator.index, rect)
    if min(w, h) <= 0 or not run.fits((x, y, x + w, y + h)):
        raise ValueError("Include the entire placed ink in the crop.")
    canvas = sk.Surface(w, h)
    c = canvas.getCanvas()
    c.clear(0)
    c.translate(-x, -y)
    c.drawPath(run.path, sk.Paint(AntiAlias=True, Color=0xFFFFFFFF))
    return canvas.makeImageSnapshot().toarray()[:, :, 3].astype(np.float32) / 255


def _coverage(values):
    p = np.asarray(values)
    if (p.ndim != 2 or not p.size or p.dtype.kind not in "buif"
            or not np.isfinite(p).all() or p.min() < 0 or p.max() > 1):
        raise ValueError("Use finite, nonempty 2D coverage in [0,1].")
    return p


def ink_contacts(fixed, moving, *, gap=0, threshold=1 / 16):
    """Mark moving pixels within gap of protected ink, inclusive.

    Supply two coverage masks at the same scale in a common tight crop.
    Pixels at or above threshold count. Distance is Euclidean between pixel
    centers, in whole output pixels. At zero only shared pixels count.
    The returned boolean overlay has the shape of the two inputs.
    """
    _check(threshold)
    try:
        gap = operator.index(gap)
    except TypeError as e:
        raise ValueError("Use a whole number of pixels for the clearance.") from e
    if gap < 0 or not 0 < threshold <= 1:
        raise ValueError("Use a nonnegative gap and a threshold in (0,1].")
    a = _coverage(fixed) >= threshold
    b = _coverage(moving) >= threshold
    if a.shape != b.shape:
        raise ValueError("Register the two masks to the same crop first.")
    if not gap or not a.any() or not b.any():
        return a & b
    h, w = a.shape
    if gap * gap >= (h - 1) ** 2 + (w - 1) ** 2:
        return b
    # Distance to the nearest protected pixel on the same scanline.
    # An empty row stays farther away than the diagonal of the crop.
    x = np.arange(w, dtype=np.int32)
    left = np.maximum.accumulate(np.where(a, x, -w - h), axis=1)
    right = np.minimum.accumulate(np.where(a, x, 2 * w + h)[:, ::-1], axis=1)[:, ::-1]
    near = np.minimum(x - left, right - x)
    zone = near <= gap
    for dy in range(1, min(gap + 1, h)):
        dx = math.isqrt(gap * gap - dy * dy)
        zone[dy:] |= near[:-dy] <= dx
        zone[:-dy] |= near[dy:] <= dx
    return zone & b


def ink_change(mask, rendered, without, *, scale=1.0):
    """Compare two registered RGB crops, with and without a single group of ink.

    Returns coverage in [0,1] and the signed difference in 8-bit Rec.709 luma
    code values after the same area reduction. Use the intended ink footprint,
    before occlusion. Inspect fading stems, foreground hits and changes of sign.
    This is a local check for lost contrast, not a measure of legibility.
    """
    inside = _coverage(mask)
    on, off = np.asarray(rendered), np.asarray(without)
    if (on.shape != inside.shape + (3,) or off.shape != on.shape or
            on.dtype != np.uint8 or off.dtype != np.uint8):
        raise ValueError("Supply two matching RGB uint8 crops registered to the mask.")
    _check(scale)
    if not 0 < scale <= 1:
        raise ValueError("Choose a positive output scale no larger than one.")
    # Luma is a linear combination of code values. Integrate the *signed*
    # difference so light and dark parts of the same output pixel can cancel.
    rgb = on.astype(np.float32) - off
    change = rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)
    crop = np.stack((inside, change), axis=-1).astype(np.float32, copy=False)
    for axis in (1, 0):
        src = np.moveaxis(crop, axis, 0)
        n = len(src)
        m = max(1, round(n * scale))
        if m == n:
            continue
        x = np.arange(m + 1, dtype=np.float64) * n / m
        i = np.minimum(x.astype(int), n - 1)
        total = np.zeros((n + 1, *src.shape[1:]), dtype=np.float64)
        np.cumsum(src, axis=0, dtype=np.float64, out=total[1:])
        boundary = total[i] + src[i] * (x - i)[:, None, None]
        reduced = np.diff(boundary, axis=0) * (m / n)
        crop = np.moveaxis(reduced, 0, axis)
    return np.clip(crop[..., 0], 0, 1), crop[..., 1]


class InkFlow:
    """Transport coverage between two aligned silhouettes, column by column.

    Calculate once outside the frame loop on a small region of interest. In
    each column, equal percentiles of the two ink distributions travel together.
    One band can open into two sides of a counter. The gaps remain transparent.
    An empty column opens from, or closes to, guide. Use transposed masks for
    horizontal travel. These are linear coverage masks, never color images.
    """

    def __init__(self, source, target, *, guide=None):
        self.source = _coverage(source).astype(np.float32, copy=True)
        self.target = _coverage(target).astype(np.float32, copy=True)
        if self.source.shape != self.target.shape:
            raise ValueError("Register the two masks to the same crop first.")
        h, w = self.source.shape
        y = np.broadcast_to(np.asarray(h / 2 if guide is None else guide, float), (w,))
        if not np.isfinite(y).all() or y.min() < 0 or y.max() > h:
            raise ValueError("Put the guide inside the crop, in pixel coordinates.")
        self.changed = np.flatnonzero(np.any(self.source != self.target, axis=0))
        self.ramp = np.linspace(0, 1, w)

        def strips(a):
            # Collapse constant runs. Preserve every partial edge pixel.
            ends = np.r_[0, np.flatnonzero(a[1:] != a[:-1]) + 1, h]
            density = a[ends[:-1]].astype(float)
            nz = density > 0
            x, span = ends[:-1][nz], np.diff(ends)[nz]
            total = np.r_[0., np.cumsum(density[nz] * span)]
            if total[-1] == 0:
                return None
            return x, span, total / total[-1], total[-1]

        def match(side, a, b, fallback):
            if side is None:
                z = np.full_like(a, fallback)
                return z, z, np.zeros_like(z)
            x, span, q, weight = side
            j = np.searchsorted(q, a, side="right") - 1
            step = span[j] / (q[j + 1] - q[j])
            lo = x[j] + (a - q[j]) * step
            hi = x[j] + (b - q[j]) * step
            return lo, hi, (b - a) * weight

        layers = []
        columns = []
        for pos, x in enumerate(self.changed):
            a, b = strips(self.source[:, x]), strips(self.target[:, x])
            q = np.unique(np.concatenate([s[2] for s in (a, b) if s is not None]))
            q0, q1 = q[:-1], q[1:]
            old = match(a, q0, q1, y[x])
            new = match(b, q0, q1, y[x])
            layers.append(np.stack((*old, *new), axis=0))
            columns.append(np.full(q0.size, pos, np.intp))
        if layers:
            table = np.concatenate(layers, axis=1)
            self.initial = table[:3]
            self.delta = table[3:] - self.initial
            self.index = np.concatenate(columns)
            self.offset = self.index * (h + 2)

    def at(self, progress, *, stagger=0, order=None):
        """Return a float32 mask. Stagger is the share of the move used for delays.

        Order is a value in [0,1] per column, by default left to right. Pass a
        shaped phase from a motion curve or use a linear one for even travel.
        """
        _check(progress, stagger)
        if not 0 <= stagger < 1:
            raise ValueError("Stagger must be in [0,1).")
        seq = self.ramp if order is None else np.asarray(order, dtype=float)
        if (seq.shape != self.ramp.shape or not np.isfinite(seq).all()
                or seq.min() < 0 or seq.max() > 1):
            raise ValueError("Set one finite phase in [0,1] per column.")
        if progress <= 0 or not self.changed.size:
            return self.source.copy()
        if progress >= 1:
            return self.target.copy()
        local = np.clip((progress - stagger * seq[self.changed]) / (1 - stagger), 0, 1)
        lo, hi, amount = self.initial + self.delta * local[self.index]
        size = hi - lo
        density = np.divide(amount, size, where=size > 1e-12, out=np.zeros_like(amount))
        # Integrate each constant-density span over pixel boxes, using two
        # prefix-sum impulses even for subpixel marks and separated strokes.
        h = self.source.shape[0]
        n = len(self.changed) * (h + 2)

        def edge(v):
            v = np.clip(v, 0, h)
            k = v.astype(np.intp)
            tail = (v - k) * density
            return (np.bincount(self.offset + k, density - tail, minlength=n) +
                    np.bincount(self.offset + k + 1, tail, minlength=n))

        d = (edge(lo) - edge(hi)).reshape(-1, h + 2)[:, :h]
        np.cumsum(d, axis=1, out=d)
        out = self.source.copy()
        out[:, self.changed] = np.clip(d.T, 0, 1)
        done = self.changed[local >= 1]
        ahead = self.changed[local <= 0]
        out[:, done] = self.target[:, done]
        out[:, ahead] = self.source[:, ahead]
        return out


class PixelPass:
    """A moving band of local detail loss that hands one image to the next.

    Precompute on a tight crop of two registered static plates. The field orders
    individual cells. A fixed per-cell offset keeps the front stable through
    shutter samples. RGB or premultiplied RGBA in the same working space.
    """
    def __init__(self, old, new, order, *, cell=12, jitter=0.08, seed=0):
        self.old = np.array(old, copy=True)
        self.new = np.array(new, copy=True)
        cell = operator.index(cell)
        if (self.old.shape != self.new.shape or self.old.ndim != 3 or self.old.shape[-1] not in (3, 4)
                or self.old.dtype != self.new.dtype or self.old.dtype.kind not in "uf"
                or self.old.dtype.kind == "u" and self.old.dtype.itemsize > 2
                or min(self.old.shape) < 1 or cell < 1):
            raise ValueError("Use matching, nonempty float, uint8 or uint16 RGB(A) plates and cell >= 1.")
        h, w = self.old.shape[:2]
        field = np.asarray(order, dtype=np.float64)
        if (field.shape != (h, w) or not np.isfinite(field).all() or not 0 <= jitter <= 1
                or not np.isfinite(self.old).all() or not np.isfinite(self.new).all()):
            raise ValueError("Provide finite plates, a matching 2D order field and jitter in [0,1].")
        # Sum in double precision even for 16-bit plates, including partial edges.
        self.y = np.arange(0, h, cell)
        self.x = np.arange(0, w, cell)
        area = np.outer(np.diff(np.r_[self.y, h]), np.diff(np.r_[self.x, w])).astype(np.float32)

        def grid(a):
            y = np.add.reduceat(a, self.y, axis=0, dtype=np.float64)
            z = np.add.reduceat(y, self.x, axis=1)
            if a.ndim == 2:
                return z / area
            return (z / area[..., None]).astype(np.result_type(a.dtype, np.float32))

        self.a, self.b = grid(self.old), grid(self.new)
        cells = grid(field)
        span = np.ptp(cells)
        if span:
            cells = (cells - cells.min()) / span
        else:
            cells.fill(0.5)
        if jitter:
            cells += np.random.default_rng(seed).uniform(-jitter, jitter, cells.shape)
        self.order = np.clip(cells, 0, 1).astype(np.float32)
        self.sy = np.arange(h) // cell
        self.sx = np.arange(w) // cell

    def at(self, progress, *, width=0.25):
        """Return a fresh image at phase [0,1]. Width controls the moving band."""
        _check(progress, width)
        if not 0 < width <= 1:
            raise ValueError("Use a band width in (0,1].")
        if progress <= 0:
            return self.old.copy()
        if progress >= 1:
            return self.new.copy()
        p = (progress - width * 0.5 - (1 - width) * self.order) / width
        i = self.sy[:, None], self.sx[None, :]
        dest = p >= 0
        src = np.where(dest[i][..., None], self.new, self.old)
        active = np.abs(p) < 0.5
        if not active.any():
            return src
        # The source switches once at its coarsest level. Only blend cell
        # means across the seam. The two readable images never double up.
        u = np.clip(0.5 + p[..., None] * 4, 0, 1)
        value = self.a + (self.b - self.a) * u
        amt = np.clip(1.35 - 2.7 * np.abs(p), 0, 1)
        amt *= amt * (3 - 2 * amt)
        pixel = active[i]
        m = amt[i][pixel, None]
        # Expand only cells touched by the passing band.
        py, px = np.nonzero(pixel)
        out = src[pixel] * (1 - m) + value[self.sy[py], self.sx[px]] * m
        if src.dtype.kind == "u":
            out = np.clip(np.rint(out), 0, np.iinfo(src.dtype).max)
        src[pixel] = out
        return src
