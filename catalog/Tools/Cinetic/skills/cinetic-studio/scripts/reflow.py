"""Choreograph a collection while keeping one part of the frame readable.

Coordinates are (x, y) in output pixels. Cache layouts and routes outside the
frame loop. Mark real correspondences before matching interchangeable items.
Use NumPy for all operations. Layout and assignment also need SciPy.
"""

import math
import operator
from dataclasses import dataclass

import numpy as np


def _xy(points):
    a = np.asarray(points, dtype=float)
    if a.ndim != 2 or a.shape[1] != 2 or not len(a) or not np.isfinite(a).all():
        raise ValueError("Supply finite (x, y) positions for the collection.")
    return a


def _pair(start, stop):
    a, b = _xy(start), _xy(stop)
    if a.shape != b.shape:
        raise ValueError("Supply one destination for each moving item.")
    return a, b


def _spread(value, n):
    a = np.broadcast_to(np.asarray(value, dtype=float), (n,))
    if not np.isfinite(a).all() or a.min() < 0:
        raise ValueError("Supply a finite nonnegative distance per item.")
    return a


def sites(coverage, count, *, radius=0, gap=0, origin=(0, 0), seed=0):
    """Place artwork inside a silhouette, or in the space around the line.

    Pass a 0..1 crop and one enclosing radius per item (or one for all). White
    pixels at 50% coverage or more are available. The crop edges count as ink
    boundaries. Every center falls at a pixel center. Gap is additional clear
    space between items. The result is a seeded layout, not a capacity limit.
    """
    from scipy.ndimage import distance_transform_edt

    mask = np.asarray(coverage)
    n = operator.index(count)
    offset = np.asarray(origin, dtype=float)
    if (
        mask.ndim != 2
        or not mask.size
        or mask.dtype.kind not in "biuf"
        or not np.isfinite(mask).all()
        or mask.min() < 0
        or mask.max() > 1
    ):
        raise ValueError("Use one nonempty silhouette with coverage from 0 to 1.")
    if (
        n < 1
        or offset.shape != (2,)
        or not np.isfinite(offset).all()
        or not 0 <= gap < math.inf
    ):
        raise ValueError(
            "Choose a positive count, two coordinates and a nonnegative gap."
        )
    radii = _spread(radius, n)
    # Subtract half a pixel diagonal so even a diagonal edge clears the disc.
    clear = distance_transform_edt(np.pad(mask >= 0.5, 1))[1:-1, 1:-1] - math.sqrt(0.5)
    allowed = np.flatnonzero(clear >= radii.min())
    if allowed.size < n:
        raise ValueError("Use a bigger mask, fewer sites or smaller marks.")
    # Sample once. Large full-HD fields do not need an exhaustive search per mark.
    rng = np.random.default_rng(seed)
    order = rng.choice(allowed, min(len(allowed), max(18000, 48 * n)), replace=False)
    y, x = np.unravel_index(order, clear.shape)
    room = clear[y, x]
    result = np.empty((n, 2))
    for i in np.argsort(-radii, kind="stable"):
        pick = room.argmax()
        if room[pick] < radii[i]:
            raise ValueError(
                f"No clear site for item {i}. Reduce the size, gap or count."
            )
        result[i] = (x[pick], y[pick])
        dx, dy = x - x[pick], y - y[pick]
        room = np.minimum(room, np.sqrt(dx * dx + dy * dy) - radii[i] - gap)
        room[pick] = -1
    return result + 0.5 + offset


def assign(start, stop, *, pins=()):
    """Return destination indices minimizing total squared travel.

    Use only on interchangeable destinations, like positions in a grid. Set
    (start_index, stop_index) pairs to keep individual matches exact. The cost
    describes straight-line travel, before routing around a protected area.
    Group larger fields by role or region. The cost matrix grows quadratically
    and is limited to 4096 unmatched items (128 MiB at that size).
    """
    from scipy.optimize import linear_sum_assignment
    from scipy.spatial.distance import cdist

    a, b = _pair(start, stop)
    n = len(a)
    out = np.full(n, -1, dtype=int)
    free = np.ones(n, dtype=bool)
    for i, j in pins:
        i, j = operator.index(i), operator.index(j)
        if not (0 <= i < n and 0 <= j < n and out[i] == -1 and free[j]):
            raise ValueError("Supply unique, zero-based indices for each match.")
        out[i] = j
        free[j] = False
    rows, cols = np.flatnonzero(out < 0), np.flatnonzero(free)
    if len(rows) > 4096:
        raise ValueError(
            "Assign large collections in smaller groups to bound the cost matrix."
        )
    if rows.size:
        cost = cdist(a[rows], b[cols], metric="sqeuclidean")
        i, j = linear_sum_assignment(cost)
        out[rows[i]] = cols[j]
    return out


def _crosses(a, b, rect):
    """Does the open segment enter the interior of this rectangle?"""
    entry, exit_ = 0.0, 1.0
    for j in (0, 1):
        d = b[j] - a[j]
        if d == 0:
            if not rect[j] < a[j] < rect[j + 2]:
                return False
            continue
        s, t = (rect[j] - a[j]) / d, (rect[j + 2] - a[j]) / d
        entry, exit_ = max(entry, min(s, t)), min(exit_, max(s, t))
    return entry < exit_


def _route(a, b, rect, rounding):
    """Shortest legal corner route followed by bounded quadratic turns."""

    def room(p):
        return max(rect[0] - p[0], rect[1] - p[1], p[0] - rect[2], p[1] - rect[3])

    budget = min(room(a), room(b))
    if budget < 0:
        raise ValueError(
            "Both endpoints must clear the protected region, including padding."
        )
    if not _crosses(a, b, rect):
        return [a, b]
    d = min(rounding, 0.8 * budget)
    box = rect + np.array([-d, -d, d, d])
    x_min, t, x_max, bottom = box
    corners = np.array([(x_min, t), (x_max, t), (x_max, bottom), (x_min, bottom)])
    routes = []
    for i, p in enumerate(corners):
        if _crosses(a, p, box):
            continue
        if not _crosses(p, b, box):
            routes.append([a, p, b])
        for j in ((i - 1) % 4, (i + 1) % 4):
            q = corners[j]
            if not _crosses(q, b, box):
                routes.append([a, p, q, b])

    def length(path):
        return np.hypot(*np.diff(path, axis=0).T).sum()

    path = min(routes, key=length)
    if d == 0:
        return path
    # Stay within d of the center of the outer corner. Every chord of the
    # curve clears the original rectangle. Each end is tangent to its line.
    points = [a]
    for prev, corner, nxt in zip(path, path[1:], path[2:]):
        left, right = prev - corner, nxt - corner
        u, v = math.hypot(*left), math.hypot(*right)
        radius = min(d, 0.48 * u, 0.48 * v)
        if radius == 0:
            continue
        t = np.linspace(0, 1, max(5, math.ceil(math.sqrt(radius) * 2)))[:, None]
        points.extend(corner + radius * ((1 - t) ** 2 * left / u + t**2 * right / v))
    return points + [b]


class Routes:
    """One route per item with optional protection for a readable phrase.

    The protected box is (left, top, right, bottom). Pad it for the artwork's
    largest half-diagonal, any blur and desired clearance. Use one pad and
    rounding per item to separate lanes. Routes may overlap each other. Check
    encounters when the items need to stay separate during the move.
    """

    def __init__(self, start, stop, *, protect=None, pad=0.0, rounding=48.0):
        a, b = _pair(start, stop)
        n = len(a)
        pads, turns = _spread(pad, n), _spread(rounding, n)
        if protect is not None:
            box = np.asarray(protect, dtype=float)
            if (
                box.shape != (4,)
                or not np.isfinite(box).all()
                or np.any(box[:2] >= box[2:])
            ):
                raise ValueError("Give the protected area as left, top, right, bottom.")
        points, knots, length = [], [], []
        self._base = np.arange(n) * 2.0
        for i, (p, q) in enumerate(zip(a, b)):
            path = [p, q]
            if protect is not None:
                rect = box + pads[i] * np.array([-1.0, -1.0, 1.0, 1.0])
                path = _route(p, q, rect, turns[i])
            step = np.hypot(*np.diff(path, axis=0).T)
            distance = np.r_[0.0, np.cumsum(step)]
            length.append(distance[-1])
            if not distance[-1]:
                path, phase = [p, q], [0.0, 1.0]
            else:
                use = np.r_[True, np.diff(distance) > 0]
                path, phase = np.asarray(path)[use], (distance / distance[-1])[use]
            points.extend(path)
            knots.extend(self._base[i] + np.asarray(phase))
        self._xy = np.array(points)
        self._knots = np.array(knots)
        self.length = np.array(length)
        self.length.flags.writeable = False

    def at(self, progress):
        """One normalized distance per item, or one for the entire collection."""
        values = np.broadcast_to(np.asarray(progress, dtype=float), self._base.shape)
        if not np.isfinite(values).all():
            raise ValueError("Choose a finite phase per item.")
        u = self._base + np.clip(values, 0.0, 1.0)
        return np.column_stack([np.interp(u, self._knots, axis) for axis in self._xy.T])


@dataclass(frozen=True)
class Encounter:
    pair: tuple
    phase: float
    clearance: float


def encounters(start, stop, radius, *, gap=0.0):
    """Closest approaches of linearly moving discs within a requested gap.

    Use adjacent poses or shorter steps along curves. Clearance is the signed
    edge-to-edge distance in pixels. Phase is a fraction of this time step.
    Pass the maximum visible radius through the step, including any blur.
    """
    a, b = _pair(start, stop)
    if not 0 <= gap < math.inf:
        raise ValueError("Set a nonnegative gap.")
    r = _spread(radius, len(a))
    # Work in strips to keep memory bounded for large icon fields.
    hits = []
    step = max(1, 65536 // len(a))
    for k in range(0, len(a) - 1, step):
        end = min(k + step, len(a))
        i, j = np.triu_indices(end - k, 1, m=len(a) - k)
        hits.extend(_closest(a, b, r, gap, i + k, j + k))
    return hits


def _closest(a, b, r, gap, i, j):
    delta = a[i] - a[j]
    v = b[i] - b[j] - delta
    sq = np.sum(v * v, axis=1)
    t = np.divide(-np.sum(v * delta, axis=1), sq, out=np.zeros_like(sq), where=sq > 0)
    t = np.clip(t, 0.0, 1.0)
    space = np.hypot(*(delta + t[:, None] * v).T) - (r[i] + r[j])
    return [
        Encounter((int(i[k]), int(j[k])), float(t[k]), float(space[k]))
        for k in np.flatnonzero(space <= gap)
    ]
