"""Small renderer-independent primitives for an original launch film.

Use output pixels for layout, matching units for time and flat vector paths for
contour changes. NumPy is the only dependency. No presets or built-in assets.
"""

import math
import operator
from dataclasses import dataclass
from itertools import pairwise

import numpy as np


def _finite(*items):
    if not all(math.isfinite(x) for x in items):
        raise ValueError("Use finite coordinates and times.")


def _ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * x * (10 + x * (6 * x - 15))


@dataclass(frozen=True)
class Span:
    """Visible horizontal bounds and the translation to apply to the original ink."""

    left: float
    right: float
    dx: float

    @property
    def center(self):
        return (self.left + self.right) / 2

    @property
    def width(self):
        return self.right - self.left


def row(items, center, gap=0, *, safe=None):
    """Fit measured runs and image widths on one axis. Keep the existing baseline.

    Each item is a width or an object's four .ink bounds (e.g. lettering.Placed).
    A tuple (left, top, right, bottom) is also accepted. Use separate widths for
    apertures. gap can be a number or one value per space. Pass safe=(left,right)
    to reject overflows. Return a Span for each item, in the supplied visual order.
    """
    bounds = []
    for item in items:
        v = getattr(item, "ink", item)
        if np.isscalar(v):
            a, b = 0.0, float(v)
        else:
            a, _, b, _ = map(float, v)
        _finite(a, b)
        if a > b:
            raise ValueError("Ink bounds are inverted.")
        bounds.append((a, b))
    if not bounds:
        raise ValueError("Supply at least one width or visible run.")
    gaps = [float(gap)] * (len(bounds) - 1) if np.isscalar(gap) else list(map(float, gap))
    _finite(center, *gaps)
    if len(gaps) != len(bounds) - 1 or any(g < 0 for g in gaps):
        raise ValueError("Supply one nonnegative gap for each adjacent pair.")
    width = math.fsum([b - a for a, b in bounds] + gaps)
    pos = center - width / 2
    if safe is not None:
        lo, hi = safe
        _finite(lo, hi)
        if pos < lo - 1e-6 or pos + width > hi + 1e-6:
            raise ValueError("The row overflows. Shorten the line or revise the image size.")
    result = []
    for (a, b), delta in zip(bounds, gaps + [0.0]):
        result.append(Span(pos, pos + (b - a), pos - a))
        pos = result[-1].right + delta
    return tuple(result)


@dataclass(frozen=True)
class Exchange:
    """An available width, discrete content switch and independent entry and exit progress."""

    width: float
    new: bool
    prepare: float
    resolve: float


def exchange(t, times, old, new, *, clearance=0.0, latch=None):
    """Change one item without horizontally squashing it or overlapping its neighbors.

    times=(start,contact,finish). The available space grows to accommodate both
    states before the cut and releases afterward. The old/new decision can use
    an integer shutter center (latch) while the layout uses the subframe time.
    """
    a, b, c = times
    latch = t if latch is None else latch
    _finite(a, b, c, t, latch, old, new, clearance)
    if not a < b < c or min(old, new, clearance) < 0:
        raise ValueError("Order start < contact < finish and use nonnegative widths.")
    peak = max(old, new) + clearance
    before, after = _ease((t - a) / (b - a)), _ease((t - b) / (c - b))
    w = old + (peak - old) * before + (new - peak) * after
    return Exchange(max(w, new if latch >= b else old), latch >= b, before, after)


def sweep(t, arrivals, duration, *, attack=0.5):
    """Independent phases at specified arrival times, with controllable peak speed.

    Phase is zero until arrival minus duration, one from arrival onward.
    The two quadratic segments share velocity at the peak. Times may be arrays.
    """
    stops = np.asarray(arrivals, dtype=float)
    length = np.asarray(duration, dtype=float)
    _finite(t, attack)
    if (
        not 0 < attack < 1
        or not np.isfinite(stops).all()
        or not np.isfinite(length).all()
        or (length <= 0).any()
    ):
        raise ValueError("Choose finite arrivals, positive durations and an interior peak.")
    x = np.clip(1 + (t - stops) / length, 0.0, 1.0)
    return np.where(x < attack, x * x / attack, 1 - (1 - x) ** 2 / (1 - attack))


class Polyline:
    """Move by distance along a drawn edge. Cache once for a fixed path.

    Use a sampled curve in output pixels. Preserve the true corners. For a curve
    that changes shape, rebuild from the evaluated geometry at each shutter time.
    """

    def __init__(self, points, *, closed=False):
        pts = np.array(points, dtype=float, copy=True)
        if pts.ndim != 2 or pts.shape[1] != 2 or not np.isfinite(pts).all():
            raise ValueError("Supply finite (x, y) pairs.")
        if closed and len(pts) > 1 and np.array_equal(pts[0], pts[-1]):
            pts = pts[:-1]
        if len(pts) < (3 if closed else 2):
            raise ValueError("Give an open line two points or a closed loop at least three.")
        self.closed = bool(closed)
        self.points = np.vstack((pts, pts[0])) if closed else pts
        self.points.setflags(write=False)
        delta = np.diff(self.points, axis=0)
        step = np.hypot(delta[:, 0], delta[:, 1])
        self.distances = np.r_[0.0, np.cumsum(step)]
        if not np.isfinite(self.distances).all() or (np.diff(self.distances) < 1e-8).any():
            raise ValueError("Remove zero length edges and check the coordinate scale.")
        self.distances.setflags(write=False)
        self.length = float(self.distances[-1])

    def at(self, distance, *, extend=False):
        """Return (x, y) points. Only loops wrap. Extend along open end tangents on request."""
        s = np.asarray(distance, dtype=float)
        if not np.isfinite(s).all():
            raise ValueError("Distances must be finite.")
        if self.closed:
            s = s % self.length
        elif not extend and ((s < -1e-8).any() or (s > self.length + 1e-8).any()):
            raise ValueError("Extend the path or keep the anchor inside its length.")
        points = np.stack([np.interp(s, self.distances, x) for x in self.points.T], axis=-1)
        if extend and not self.closed:
            # Release lettering beyond the last point without stacking its
            # clusters there. Keep the same pixels per unit outside the path.
            for i, j, tail in ((0, 1, np.minimum(s, 0.)),
                               (-2, -1, np.maximum(s - self.length, 0.))):
                delta = self.points[j] - self.points[i]
                points += tail[..., None] * (delta / np.hypot(*delta))
            if not np.isfinite(points).all():
                raise ValueError("Check path coordinates and travel distance.")
        return points

    def segment(self, start, stop, *, extend=False):
        """Draw by distance, keeping the endpoints and every corner in between.

        Coordinates in the returned (n, 2) array follow the requested direction.
        Equal distances give a single point. For a loop, request up to one lap.
        Cross its seam by continuing the distance beyond the length of the path.
        """
        _finite(start, stop)
        if stop < start:
            return self.segment(stop, start, extend=extend)[::-1].copy()
        ends = self.at([start, stop], extend=extend)
        if stop == start:
            return ends[:1].copy()
        if self.closed:
            if stop - start > self.length + 1e-8:
                raise ValueError("Use a segment of at most one lap.")
            left = start % self.length
            right = left + min(stop - start, self.length)
        else:
            left, right = start, stop
            if not extend:
                left = max(0., left)
                right = min(right, self.length)
                if left >= right:
                    return ends[:1].copy()

        i = self.distances.searchsorted(left + 1e-9, side="right")
        j = self.distances.searchsorted(right - 1e-9)
        inside = [self.points[i:j]]
        if self.closed and right > self.length:
            k = self.distances.searchsorted(right - self.length - 1e-9)
            inside.append(self.points[1:k])
        return np.vstack((ends[0], *inside, ends[1]))

    def pose(self, distance, footprint, *, offset=0, extend=False):
        """Return (..., 3) positions and headings, in pixels and radians.

        The angle spans a physical width on the curve, clipped at open ends
        unless extend=True continues both ends in a straight line.
        Positive offsets are on the right when moving forward in screen space.
        Distances, widths and offsets can broadcast. Re-evaluate the angle for
        each exposure or unwrap a sequence before interpolating its rotations.
        """
        s, w, d = np.broadcast_arrays(
            *[np.asarray(a, dtype=float) for a in (distance, footprint, offset)]
        )
        if not np.isfinite(w).all() or (w <= 0).any() or not np.isfinite(d).all():
            raise ValueError("Use finite offsets and positive finite footprints.")
        if self.closed and (w >= self.length).any():
            raise ValueError("Choose a footprint shorter than one lap.")
        origin = self.at(s, extend=extend)
        a, b = s - w / 2, s + w / 2
        if not self.closed and not extend:
            a = np.maximum(0, a)
            b = np.minimum(self.length, b)
        chord = self.at(b, extend=extend) - self.at(a, extend=extend)
        x, y = chord[..., 0], chord[..., 1]
        norm = np.hypot(x, y)
        if (norm < 1e-8).any():
            raise ValueError("The footprint doubles back on itself. Choose a smaller span.")
        return np.stack(
            (origin[..., 0] - d * y / norm, origin[..., 1] + d * x / norm, np.arctan2(y, x)),
            axis=-1,
        )


def quad_gap(one, two):
    """Signed separation of convex projected bounds. Positive is clear, negative is overlap.

    Each argument is (..., 4, 2) in perimeter order, e.g. stage.Pose.corners().
    Returns the Euclidean clearance or the negative minimum translation needed
    to separate the two boxes. Checks geometry, not the transparency of the ink.
    """
    a, b = (np.asarray(q, dtype=float) for q in (one, two))
    for q in (a, b):
        if q.shape[-2:] != (4, 2) or not np.isfinite(q).all():
            raise ValueError("Use four finite screen points per shape.")
        d = np.roll(q, -1, axis=-2) - q
        e = np.roll(d, -1, axis=-2)
        turn = d[..., 0] * e[..., 1] - d[..., 1] * e[..., 0]
        if not ((turn > 1e-10).all(axis=-1) | (turn < -1e-10).all(axis=-1)).all():
            raise ValueError("Provide convex quadrilaterals in perimeter order.")
    a, b = np.broadcast_arrays(a, b)
    # Edge normals cover intersection and vertex-to-edge distance. A shortest
    # segment between two corners may have a direction parallel to neither.
    lines = np.concatenate(
        [np.roll(q, -1, axis=-2) - q for q in (a, b)], axis=-2
    )
    normals = lines[..., ::-1] * [-1, 1]
    between = (a[..., :, None, :] - b[..., None, :, :]).reshape(a.shape[:-2] + (16, 2))
    axes = np.concatenate((normals, between), axis=-2)
    lengths = np.hypot(axes[..., 0], axes[..., 1])
    axes = axes / np.where(lengths > 0, lengths, 1)[..., None]
    origin = a[..., :1, :]
    pa, pb = ((q - origin) @ axes.swapaxes(-1, -2) for q in (a, b))
    gap = np.maximum(
        pa.min(axis=-2) - pb.max(axis=-2),
        pb.min(axis=-2) - pa.max(axis=-2),
    )
    return np.max(np.where(lengths > 0, gap, -np.inf), axis=-1)


def _poly(path):
    p = np.asarray(path, dtype=float)
    if p.ndim != 2 or p.shape[1] != 2 or not np.isfinite(p).all():
        raise ValueError("Give each outline as finite (x, y) pairs.")
    if len(p) > 1 and np.array_equal(p[0], p[-1]):
        p = p[:-1]
    if len(p) < 3 or (np.linalg.norm(p - np.roll(p, 1, axis=0), axis=1) < 1e-8).any():
        raise ValueError("Use at least three distinct corners, with no zero-length edges.")
    return p


def area(points):
    """Signed area of one closed loop. Screen and mathematical winding have opposite signs."""
    p = np.asarray(points, dtype=float)
    q = np.roll(p, -1, axis=0)
    return float((p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]).sum()) * 0.5


def _walk(p, pins, direction):
    """Build sectors including both endpoints. A single seam traverses the whole outline."""
    steps = [((j - i) * direction) % len(p) for i, j in zip(pins, pins[1:] + pins[:1])]
    if len(steps) == 1:
        steps = [len(p)]
    if not steps or min(steps) < 1 or sum(steps) != len(p):
        raise ValueError("Visit the pins once, in contour order, in both outlines.")
    return [p[(i + direction * np.arange(n + 1)) % len(p)] for i, n in zip(pins, steps)]


def _dist(p):
    u = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    return u / u[-1]


@dataclass(frozen=True)
class Contour:
    """Corresponding vertices of a closed outline or an open stroke."""

    start: np.ndarray
    stop: np.ndarray
    pins: tuple
    closed: bool = True

    def at(self, phase):
        """One float in [0,1] or per-vertex phases, for a traveling change."""
        p = np.asarray(phase, dtype=float)
        if (
            (p.ndim and p.shape != (len(self.start),))
            or not np.isfinite(p).all()
            or (p < 0).any()
            or (p > 1).any()
        ):
            raise ValueError("Use a phase in [0,1], shared or one per vertex.")
        return (1 - p[..., None]) * self.start + p[..., None] * self.stop

    def arc(self):
        """Normalized distance on the start contour for assigning a phase delay."""
        if self.closed:
            return _dist(np.vstack((self.start, self.start[0])))[:-1]
        return _dist(self.start)


def contour(start, stop, pins=((0, 0),), *, spacing=None):
    """Pair two simple flat outlines at authored landmarks, retaining all corners.

    pins are (start vertex, stop vertex) pairs listed in start traversal order.
    A reversed destination is walked backwards automatically. Each pin partitions
    the contours into matched arcs. Optional maximum sample spacing is in pixels.
    Use separate contours for holes. Check for self-intersection in intermediate poses.
    """
    a, b = _poly(start), _poly(stop)
    aa, bb = area(a), area(b)
    if min(abs(aa), abs(bb)) < 1e-8:
        raise ValueError("Use loops with nonzero area.")
    pins = tuple((operator.index(i), operator.index(j)) for i, j in pins)
    if not pins or any(not 0 <= i < len(a) or not 0 <= j < len(b) for i, j in pins):
        raise ValueError("Provide at least one valid pair of landmark indices.")
    if spacing is not None and not 0 < spacing < math.inf:
        raise ValueError("Use positive sample spacing.")
    one = _walk(a, [i for i, _ in pins], 1)
    two = _walk(b, [j for _, j in pins], 1 if aa * bb > 0 else -1)
    return _paired_vertices(one, two, spacing, closed=True)


def stroke_pair(start, stop, pins=(), *, spacing=None):
    """Match two open centerlines with optional interior landmark pairs.

    Supply (n, 2) point arrays in the intended drawing direction. The two
    endpoints are paired automatically. Interior pins are zero-based vertex
    indices, increasing in both paths. Each interval retains the original
    corners of both lines. Use spacing in pixels to sample long straight runs.
    """
    a, b = Polyline(start).points, Polyline(stop).points
    if spacing is not None and not 0 < spacing < math.inf:
        raise ValueError("Use positive sample spacing.")
    try:
        pairs = [(operator.index(i), operator.index(j)) for i, j in pins]
    except (ValueError, TypeError) as err:
        raise ValueError("Supply pairs of integer vertex indices.") from err
    keys = [(0, 0), *pairs, (len(a) - 1, len(b) - 1)]
    one, two = [], []
    for (i, j), (k, m) in pairwise(keys):
        if k <= i or m <= j:
            raise ValueError("Pair interior vertices once, in drawing order.")
        one.append(a[i : k + 1])
        two.append(b[j : m + 1])
    return _paired_vertices(one, two, spacing, closed=False)


def _paired_vertices(one, two, spacing, *, closed):
    start_pts, stop_pts, offsets = [], [], []
    count = 0
    for p, q in zip(one, two):
        offsets.append(count)
        ua, ub = _dist(p), _dist(q)
        knots = np.unique(np.r_[ua, ub])
        if spacing is not None:
            longest = max(np.linalg.norm(np.diff(v, axis=0), axis=1).sum() for v in (p, q))
            n = math.ceil(longest / spacing)
            if n > 1_000_000:
                raise ValueError("Use coarser spacing.")
            knots = np.unique(np.r_[knots, np.linspace(0, 1, n + 1)])

        # Each sector's last point is the next sector's first point.
        def sample(v, u, targets):
            return np.stack([np.interp(targets, u, x) for x in v.T], axis=1)

        # Fractions computed along nearly identical paths can be a few ulps apart.
        cuts = knots[:-1][np.diff(knots) > 1e-12]
        start_pts.append(sample(p, ua, cuts))
        stop_pts.append(sample(q, ub, cuts))
        count += len(cuts)
    if not closed:
        offsets.append(count)
        start_pts.append(one[-1][-1:])
        stop_pts.append(two[-1][-1:])
    return Contour(np.vstack(start_pts), np.vstack(stop_pts), tuple(offsets), closed=closed)


def center_mark(rectangles, frame=(1920, 1080), *, optical=(0, 0), margin=0.08):
    """Return a single translation for the visible union of the entire final lockup.

    Use tight ink bounds including final transforms, excluding transparent artboard
    padding. Each rectangle is left, top, right, bottom. margin is a fraction of
    each frame dimension. optical applies to the whole group after centering.
    """
    boxes = np.asarray(list(rectangles), dtype=float)
    w, h = frame
    x, y = optical
    _finite(w, h, x, y, margin)
    if (
        min(w, h) <= 0
        or not 0 <= margin < 0.5
        or boxes.ndim != 2
        or len(boxes) < 1
        or boxes.shape[1] != 4
        or not np.isfinite(boxes).all()
        or (boxes[:, 2:] <= boxes[:, :2]).any()
    ):
        raise ValueError("Use positive visible rectangles, frame size and valid margins.")
    lo, hi = boxes[:, :2].min(axis=0), boxes[:, 2:].max(axis=0)
    size = np.array([w, h], dtype=float)
    shift = (size - hi - lo) * 0.5 + np.array((x, y))
    if (lo + shift < size * margin - 1e-6).any() or (hi + shift > size * (1 - margin) + 1e-6).any():
        raise ValueError("The mark would cross the specified safe area.")
    return tuple(map(float, shift))


def ridge(field, progress, *, softness=1.0, band=0.0):
    """Coverage and a temporary leading band for a reveal tied to the actual subject.

    field holds a finite *arrival order*, such as measured distance along an
    engraved surface or the output of a simulation. softness and band use those
    same units. At progress 0 and 1 the band is exactly empty. No wraparound.
    """
    a = np.asarray(field, np.float32)
    _finite(progress, softness, band)
    if a.ndim != 2 or not a.size or not np.isfinite(a).all() or softness <= 0 or band < 0:
        raise ValueError("Use a finite 2D field, positive softness and nonnegative band.")
    if progress <= 0:
        return np.zeros_like(a), np.zeros_like(a)
    if progress >= 1:
        return np.ones_like(a), np.zeros_like(a)
    first, last = float(a.min()), float(a.max())
    level = (first - softness) + (last - first + 2 * softness + band) * progress
    u = np.clip((level - a) / softness + 0.5, 0, 1)
    fill = u * u * (3 - 2 * u)
    if band == 0:
        return fill, np.zeros_like(fill)
    v = np.clip((level - band - a) / softness + 0.5, 0, 1)
    return fill, np.maximum(0, fill - v * v * (3 - 2 * v))


@dataclass(frozen=True)
class Imprint:
    """First contact on a surface. Unvisited samples have infinite arrival time."""

    first: np.ndarray
    samples: int

    def at(self, t, *, develop=0.0, wet=0.0):
        """Return lasting coverage and a temporary wet layer at absolute time t.

        develop is the interval from contact to full coverage. wet is the time
        until the highlight dries after full coverage. A return pass does not
        re-wet a dry mark. Use separate imprints for separate coats.
        """
        _finite(t, develop, wet)
        if min(develop, wet) < 0:
            raise ValueError("Use nonnegative development and drying times.")
        s = self.samples
        h, w = self.first.shape
        fill = np.empty((h // s, w // s), np.float32)
        shine = np.zeros_like(fill)

        def smooth(x):
            u = np.clip(x, 0, 1)
            return u * u * (3 - 2 * u)

        def store(dst, i, v):
            if s > 1:
                v = v.reshape(len(v) // s, s, w // s, s).mean(axis=(1, 3))
            dst[i:i + len(v)] = v

        for i in range(0, len(fill), 64):
            first = self.first[i * s:(i + 64) * s]
            age = t - first
            ink = smooth(age / develop) if develop else (age >= 0)
            store(fill, i, ink)
            if wet:
                store(shine, i, ink * (1 - smooth((age - develop) / wet)))
        return fill, shine


def imprint(strokes, frame, *, origin=(0, 0), samples=1):
    """Bake continuous first contact of moving round tips on a fixed 2D surface.

    Pass one list of (time, x, y, radius) rows per uninterrupted stroke. Between
    rows the tip moves linearly in position and radius. A one-row stroke stamps
    once. The result is independent of playback order and output frame rate.
    For a moving surface, send points in its local coordinates before projection.
    frame=(width,height) can be a tight crop whose top-left corner is origin.
    samples subdivisions per pixel axis trade memory for smoother silhouettes.
    """
    w, h = map(operator.index, frame)
    s = operator.index(samples)
    ox, oy = origin
    _finite(ox, oy)
    if min(w, h, s) < 1:
        raise ValueError("Use positive integer dimensions and sampling.")
    first = np.full((h * s, w * s), np.inf)
    seen = False
    for line in strokes:
        line = np.asarray(line, dtype=float)
        if (line.ndim != 2 or line.shape[1] != 4 or not len(line)
                or not np.isfinite(line).all() or (line[:, 3] < 0).any()
                or (np.diff(line[:, 0]) <= 0).any()):
            raise ValueError("Supply finite tips with increasing time and nonnegative radius.")
        seen = True
        for p, q in zip(line, line[1:] if len(line) > 1 else line):
            t, x, y, r = p
            dt, vx, vy, dr = q - p
            # The extrema of a linearly changing disc occur at its two endpoints.
            left = max(0, math.floor((min(x - r, q[1] - q[3]) - ox) * s))
            top = max(0, math.floor((min(y - r, q[2] - q[3]) - oy) * s))
            right = min(w * s, math.ceil((max(x + r, q[1] + q[3]) - ox) * s))
            bottom = min(h * s, math.ceil((max(y + r, q[2] + q[3]) - oy) * s))
            if right <= left or bottom <= top:
                continue
            # Earliest root of A*u² - 2*B*u + C = 0 on the unit interval.
            # C <= 0 was inside at the start. Use the conjugate form for
            # cancellation near the tip, including the linear limit A == 0.
            a = vx * vx + vy * vy - dr * dr
            dx = (np.arange(left, right) + 0.5) / s + ox - x
            for i in range(top, bottom, 64):
                j = min(bottom, i + 64)
                dy = ((np.arange(i, j) + 0.5) / s + oy - y)[:, None]
                b = dx * vx + dy * vy + r * dr
                c = dx * dx + dy * dy - r * r
                disc = b * b - a * c
                root = np.sqrt(np.maximum(0, disc))
                part = np.full_like(root, np.inf)
                denom = b + root
                np.divide(c, denom, out=part, where=(disc >= 0) & (denom > 0))
                if a < 0:
                    np.divide(b - root, a, out=part, where=b < 0)
                part[c <= 0] = 0
                target = first[i:j, left:right]
                mask = (part >= 0) & (part <= 1 + 1e-12)
                arrival = t + dt * np.minimum(1, part)
                np.minimum(target, arrival, out=target, where=mask)
    if not seen:
        raise ValueError("Supply at least one tip path.")
    first.setflags(write=False)
    return Imprint(first, s)
