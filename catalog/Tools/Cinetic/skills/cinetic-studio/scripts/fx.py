"""Small compositing tools for short, art-directed exchanges.

Use uint8 RGB or premultiplied RGBA in matching working spaces. All operations
return a new plate. A progress of exactly 0 or 1 preserves the original pixels.
See references/effects.md for timings and examples. NumPy and OpenCV, no GPU.
"""
import math
import operator
from itertools import pairwise

import cv2 as cv
import numpy as np


def _scalar(*values):
    if not all(math.isfinite(x) for x in values):
        raise ValueError("Use finite coordinates and progress.")


def _check(a, b=None):
    if (not isinstance(a, np.ndarray) or a.dtype != np.uint8 or a.ndim != 3
            or a.shape[-1] not in (3, 4) or min(a.shape) < 1):
        raise ValueError("Use nonempty uint8 RGB or premultiplied RGBA.")
    if b is not None and (not isinstance(b, np.ndarray) or a.shape != b.shape or a.dtype != b.dtype):
        raise ValueError("Use the same dimensions, channels and depth on both plates.")
    return a.shape[:2]


def _endpoint(a, b, t):
    _scalar(t)
    return a.copy() if t <= 0 else b.copy() if t >= 1 else None


def _plane(mask, shape):
    m = np.asarray(mask, np.float32)
    if m.shape != shape or not np.isfinite(m).all() or m.min() < 0 or m.max() > 1:
        raise ValueError("Use matching 2D coverage in [0,1].")
    return m


def _smooth(x):
    y = np.clip(x, 0, 1)
    return y * y * (3 - 2 * y)


def _lerp(a, b, m):
    # Weights sum to one even at a partially covered, transparent edge.
    w = np.ascontiguousarray(m, dtype=np.float32)
    return cv.blendLinear(a, b, 1 - w, w)


def matte(a, b, coverage):
    """0 keeps a, 1 replaces with b. For an alpha over operation use over()."""
    h, w = _check(a, b)
    return _lerp(a, b, _plane(coverage, (h, w)))


def over(base, layer, xy=(0, 0)):
    """Place a premultiplied RGBA patch, clipping it at integer pixel edges."""
    h, w = _check(base)
    ih, iw = _check(layer)
    if layer.shape[2] != 4:
        raise ValueError("Use a premultiplied RGBA foreground.")
    x, y = map(operator.index, xy)
    out = base.copy()
    l, r, u, d = max(x, 0), min(w, x + iw), max(y, 0), min(h, y + ih)
    if l < r and u < d:
        src = layer[u-y:d-y, l-x:r-x].astype(np.uint16)
        dst = out[u:d, l:r]
        dst[:] = np.minimum(src[..., :base.shape[2]] +
                           (dst * (255 - src[..., 3:]) + 127) // 255, 255)
    return out


def _blocks(a, cell, origin):
    if cell <= 1:
        return a.copy()
    h, w = a.shape[:2]
    # The same grid line stays fixed while child cells subdivide a parent.
    x, y = ((-round(z)) % cell for z in origin)
    rw, rh = (w + x + cell - 1) // cell, (h + y + cell - 1) // cell
    padded = cv.copyMakeBorder(a, y, rh * cell - h - y, x, rw * cell - w - x,
                               cv.BORDER_REPLICATE | cv.BORDER_ISOLATED)
    small = cv.resize(padded, (rw, rh), interpolation=cv.INTER_AREA)
    large = cv.resize(small, (rw * cell, rh * cell), interpolation=cv.INTER_NEAREST)
    return large[y:y+h, x:x+w].copy()


def coarse_cut(a, b, t, *, cell=32, origin=(0, 0), peak=.42):
    """Remove detail, cut once at the coarsest grid, resolve the new subject.

    Grid pitch doubles around a fixed pixel origin. Only neighboring levels of
    the SAME plate mix. Use the same switch frame for all shutter samples.
    """
    h, w = _check(a, b)
    cell = operator.index(cell)
    _scalar(*origin, peak)
    if len(origin) != 2 or not (0 < peak < 1) or not (1 <= cell <= max(h, w)):
        raise ValueError("Use a pixel origin, a valid cell size and peak in (0,1).")
    end = _endpoint(a, b, t)
    if end is not None:
        return end
    src = a if t < peak else b
    u = t / peak if t < peak else (1 - t) / (1 - peak)
    scale = u * math.log2(cell)
    lo = 1 << math.floor(scale)
    hi = min(cell, lo * 2)
    if lo == hi:
        return _blocks(src, lo, origin)
    mix = float(_smooth((scale - math.log2(lo)) / math.log2(hi / lo)))
    return cv.addWeighted(_blocks(src, lo, origin), 1 - mix,
                          _blocks(src, hi, origin), mix, 0)


class Front:
    """A stable advancing edge ordered by distance, value, time or tone.

    Make once per shot. Cell groups share a mean arrival time. Fixed timing
    offsets preserve the same edge across shutter samples and random seeks.
    """
    def __init__(self, order, *, cell=1, jitter=0, seed=0):
        v = np.asarray(order, np.float32)
        cell = operator.index(cell)
        if (v.ndim != 2 or min(v.shape) < 1 or not np.isfinite(v).all()
                or not (1 <= cell <= max(v.shape)) or not 0 <= jitter <= 1):
            raise ValueError("Use a finite 2D field, a valid cell pitch and jitter in [0,1].")
        h, w = self.shape = v.shape
        self.cell = cell
        if cell > 1:
            y, x = np.arange(0, h, cell), np.arange(0, w, cell)
            areas = np.outer(np.diff(np.r_[y, h]), np.diff(np.r_[x, w]))
            v = np.add.reduceat(np.add.reduceat(v, y, axis=0, dtype=np.float64), x, axis=1) / areas
        v = v.astype(np.float64)
        span = np.ptp(v)
        v = (v - v.min()) / span if span > 0 else np.full(v.shape, .5)
        if jitter:
            v += np.random.default_rng(seed).uniform(-jitter, jitter, v.shape)
            v = (v + jitter) / (1 + jitter * 2)
        self.order = v.astype(np.float32)

    @classmethod
    def from_mask(cls, coverage, **kw):
        """Start inside a silhouette, cross its edge, expand through its holes."""
        m = np.asarray(coverage, np.float32)
        if m.ndim != 2 or not m.size:
            raise ValueError("Supply a nonempty 2D cutout.")
        k = (_plane(m, m.shape) >= .5).astype(np.uint8)
        if not (k.any() and (1 - k).any()):
            raise ValueError("The mask needs both ink and background.")
        outer = cv.distanceTransform(1 - k, cv.DIST_L2, cv.DIST_MASK_PRECISE)
        inner = cv.distanceTransform(k, cv.DIST_L2, cv.DIST_MASK_PRECISE)
        return cls(outer - inner, **kw)

    def _expand(self, x):
        if self.cell == 1:
            return x
        h, w = self.shape
        return cv.resize(x, None, fx=self.cell, fy=self.cell, interpolation=cv.INTER_NEAREST)[:h, :w].copy()

    def at(self, t, *, softness=.02, width=.055):
        """Return (new coverage, moving rim) as float32 arrays in [0,1].

        Softness and rim half-width use fractions of the order range. Both
        have cleared the crop at the endpoints. Choose width=0 for no rim.
        """
        _scalar(t, softness, width)
        if not 0 <= softness <= 1 or not 0 <= width <= 1:
            raise ValueError("Use softness and width in [0,1].")
        if t <= 0 or t >= 1:
            return np.full(self.shape, float(t >= 1), np.float32), np.zeros(self.shape, np.float32)
        margin = max(softness * .5, width)
        d = (1 + 2 * margin) * t - margin - self.order
        cover = _smooth(.5 + d / softness) if softness else (d >= 0).astype(np.float32)
        rim = _smooth(1 - np.abs(d) / width) if width else np.zeros_like(cover)
        return self._expand(cover), self._expand(rim)

    def cut(self, a, b, t, *, softness=.02, width=0, ink=None):
        """A third, registered image can appear only along the moving edge."""
        if _check(a, b) != self.shape:
            raise ValueError("The field and plates must cover the same area.")
        if ink is not None:
            _check(a, ink)
        cover, rim = self.at(t, softness=softness, width=width)
        plate = _lerp(a, b, cover)
        return _lerp(plate, ink, rim) if ink is not None else plate


class Halftone:
    """Let one color advance in dots, with a continuous edge across the read.

    Call once with a 2D order field in any units or a full-resolution Front.
    The fixed grid samples the mean arrival per cell. Advance both the paper
    and the letters with the same mask. A protected area uses the exact
    underlying order instead of dots. It still changes color.
    """

    def __init__(self, order, *, cell=12, spread=.14, softness=.001):
        front = order if isinstance(order, Front) else Front(order)
        cell = operator.index(cell)
        _scalar(spread, softness)
        h, w = self.shape = front.shape
        if front.cell != 1 or not 2 <= cell <= max(h, w):
            raise ValueError("Use a full-resolution order and a dot pitch from 2 to the longer side.")
        if not 0 < spread <= 1 or not 0 <= softness <= spread:
            raise ValueError("Use 0 < spread <= 1 and 0 <= softness <= spread.")
        self.order = front.order.copy()
        self.spread, self.softness = float(spread), float(softness)
        # Work in the same full-resolution coordinate system at any seek.
        # Edge cells can be truncated by the crop but never change pitch.
        iy, ix = np.arange(h), np.arange(w)
        y, x = iy[::cell], ix[::cell]
        times = np.add.reduceat(np.add.reduceat(self.order, y, axis=0, dtype=np.float64),
                                x, axis=1)
        times /= np.outer(np.diff(np.r_[y, h]), np.diff(np.r_[x, w]))
        cx = (ix % cell).astype(np.float32) - (cell - 1) * .5
        cy = (iy % cell).astype(np.float32) - (cell - 1) * .5
        radius = np.hypot(cy[:, None], cx)
        # A one-pixel antialias ramp starts after radius zero at odd pitches.
        span = (cell - 1) / math.sqrt(2) + 1
        self.speed = span / spread
        self.when = times.astype(np.float32)[np.ix_(iy // cell, ix // cell)]
        self.when += (radius + .5 - span * .5) / self.speed

    def at(self, t, *, protect=None):
        """Return float32 coverage. A mask value 1 keeps the edge sharp there."""
        _scalar(t)
        if protect is not None:
            protect = _plane(protect, self.shape)
        if t <= 0 or t >= 1:
            return np.full(self.shape, float(t >= 1), np.float32)
        clock = (1 + self.spread) * t - .5 * self.spread
        dots = (clock - self.when) * self.speed + .5
        np.clip(dots, 0, 1, out=dots)
        if protect is None:
            return dots
        if self.softness:
            solid = np.clip((clock - self.order) / self.softness + .5, 0, 1)
        else:
            solid = (clock >= self.order).astype(np.float32)
        return dots + protect * (solid - dots)


def _gauss(a, sigma):
    # Keep a generous kernel in preview pixels, even for long spills.
    if sigma <= 0:
        return a.copy()
    h, w = a.shape[:2]
    stride = max(1, int(sigma / 5))
    if stride > 1:
        small = cv.resize(a, (max(1, round(w / stride)), max(1, round(h / stride))),
                          interpolation=cv.INTER_AREA)
        soft = cv.GaussianBlur(small, (0, 0), sigma / stride, borderType=cv.BORDER_CONSTANT)
        return cv.resize(soft, (w, h), interpolation=cv.INTER_LINEAR)
    return cv.GaussianBlur(a, (0, 0), sigma, borderType=cv.BORDER_CONSTANT)


def spill(rgb, emitter, color, *, radius=30, gain=.8):
    """Short scatter from a moving matte. Opaque sRGB only. Add titles later."""
    h, w = _check(rgb)
    m = _plane(emitter, (h, w))
    _scalar(radius, gain)
    tint = np.asarray(color, np.float32)
    if (rgb.shape[2] != 3 or tint.shape != (3,) or not np.isfinite(tint).all()
            or tint.min() < 0 or tint.max() > 255 or gain < 0 or not 0 < radius <= max(w, h)):
        raise ValueError("Use opaque sRGB, an RGB tint in 0..255, positive radius and nonnegative gain.")
    if gain == 0 or not m.any():
        return rgb.copy()
    # Wider lobes carry less energy. The emitter does not replace the base.
    light = .40 * _gauss(m, radius * .12) + .36 * _gauss(m, radius * .38) + .24 * _gauss(m, radius)
    v = np.arange(256, dtype=np.float32) / 255
    linear = np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4)
    t = linear[np.rint(tint).astype(np.uint8)]
    out = rgb.copy()
    for c in range(3):
        if t[c] == 0:
            continue
        base = linear[rgb[..., c]]
        level = base + (1 - base) * (-np.expm1(-gain * t[c] * light))
        encoded = np.where(level <= .0031308, 12.92 * level, 1.055 * level ** (1 / 2.4) - .055)
        out[..., c] = np.rint(encoded * 255).clip(0, 255).astype(np.uint8)
    return out


def _axis(axis):
    if axis not in ("x", "y"):
        raise ValueError("Use 'x' or 'y' for axis.")


def split(a, b, t, *, axis="x", pivot=.5, bend=.24, roll=.56):
    """Separate an existing seam to expose the next image at native scale.

    Pivot is a normalized position on the chosen axis. Bend bows the leading
    edge by distance from the middle. Roll compresses the departing material
    close to the moving lip. Use on a plate after its words have been read.
    """
    h, w = _check(a, b)
    _axis(axis)
    _scalar(pivot, bend, roll)
    if not (0 <= pivot <= 1 and -1 <= bend <= 1 and 0 <= roll <= 1):
        raise ValueError("Use normalized pivot, bend in [-1,1] and roll in [0,1].")
    end = _endpoint(a, b, t)
    if end is not None:
        return end
    if axis == "y":
        h, w = w, h
        a, b = a.swapaxes(0, 1), b.swapaxes(0, 1)
    x = np.arange(w, dtype=np.float32)[None, :] + .5
    v = (np.arange(h, dtype=np.float32)[:, None] + .5) * (2 / h) - 1
    d = x - w * pivot
    phase = t + bend * t * (1 - t) * (1 - 2 * v**2)
    opening = _smooth(phase)
    left = w * pivot * opening
    right = w * (1 - pivot) * opening
    gap = np.where(d < 0, left, right).astype(np.float32)
    dist = np.abs(d) - gap
    # Squeeze only departing pixels. The reveal stays in registration.
    reach = max(1., .16 * w)
    local = np.clip(1 - dist / reach, 0, 1)
    shift = gap - np.minimum(gap, reach) * (roll * local * 4 * t * (1 - t))
    mx = x - .5 - np.where(d < 0, -shift, shift)
    my = np.broadcast_to(np.arange(h, dtype=np.float32)[:, None], (h, w))
    old = cv.remap(a, mx, my, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
    # Exact overlap with the aperture, including two lips in one pixel.
    amount = np.minimum(d + .5, right) - np.maximum(d - .5, -left)
    result = _lerp(old, b, np.clip(amount, 0, 1))
    return result.swapaxes(0, 1).copy() if axis == "y" else result


def bands(a, b, t, *, cuts, order=None, lag=.42, direction=1, axis="x", blur=0):
    """Exchange material along actual row or column boundaries.

    cuts = interior pixel edges. order = one phase per strip. direction = 1
    to move the old image right/down, -1 left/up, or a list of signs.
    blur = maximum line exposure in pixels, strongest during rapid travel.
    """
    h, w = _check(a, b)
    _axis(axis)
    _scalar(lag, blur)
    if axis == "y":
        h, w = w, h
        a, b = a.swapaxes(0, 1), b.swapaxes(0, 1)
    edges = [0, *map(operator.index, cuts), h]
    n = len(edges) - 1
    delays = np.linspace(0, 1, n) if order is None else np.asarray(order, dtype=float)
    signs = np.broadcast_to(direction, (n,))
    if (min(np.diff(edges)) <= 0 or not (0 <= lag < 1 and 0 <= blur <= w)
            or delays.shape != (n,) or not np.isfinite(delays).all()
            or delays.min() < 0 or delays.max() > 1 or not np.isin(signs, [-1, 1]).all()):
        raise ValueError("Use ordered interior cuts, one delay in [0,1] and sign per strip, lag < 1.")
    result = _endpoint(a, b, t)
    if result is None:
        result = np.empty(a.shape, np.uint8)
        for i, (top, bottom) in enumerate(pairwise(edges)):
            u = (t - lag * delays[i]) / (1 - lag)
            zone = np.s_[top:bottom]
            if u <= 0 or u >= 1:
                result[zone] = b[zone] if u >= 1 else a[zone]
                continue
            weight = u * u * (3 - 2 * u)
            right = signs[i] == 1
            plate = np.concatenate((b[zone], a[zone]) if right else (a[zone], b[zone]), axis=1)
            offset = w * ((1 - weight) if right else weight)
            radius = round(blur * 2 * u * (1 - u))
            if radius:
                plate = cv.blur(plate, (2 * radius + 1, 1), borderType=cv.BORDER_REPLICATE)
            j = math.floor(offset)
            f = offset - j
            result[zone] = (plate[:, j:j+w] if not f else
                            cv.addWeighted(plate[:, j:j+w], 1 - f, plate[:, j+1:j+w+1], f, 0))
    return result.swapaxes(0, 1).copy() if axis == "y" else result


def rack(plate, t, *, shift=(0, 14), sigma=5, shutter=.45, border="clear"):
    """Arrive into focus, moving fastest while soft. t=0 is visible.

    Work on a padded premultiplied group. Transparent padding is real space,
    so provide at least 3*sigma plus the displacement. For opaque backgrounds
    border='extend' holds edge pixels. Shift is in output pixels.
    """
    h, w = _check(plate)
    dx, dy = shift
    _scalar(t, dx, dy, sigma, shutter)
    if not (0 <= sigma <= max(h, w) and 0 <= shutter <= 1 and border in ("clear", "extend")):
        raise ValueError("Use nonnegative sigma, shutter in [0,1] and clear or extend edges.")
    if t >= 1:
        return plate.copy()
    r = (1 - max(0, t)) ** 3
    edge = cv.BORDER_CONSTANT if border == "clear" else cv.BORDER_REPLICATE
    move = math.hypot(dx, dy) * r * shutter
    # Average several close subframe positions only for this moving patch.
    count = min(17, 1 + math.ceil(move / max(1, sigma * r)))
    accum = np.zeros(plate.shape, np.float32)
    for i in range(count):
        u = r * (1 + shutter * ((i + .5) / count - .5))
        transform = np.array([[1, 0, u * dx], [0, 1, u * dy]], np.float32)
        accum += cv.warpAffine(plate, transform, (w, h), flags=cv.INTER_LINEAR, borderMode=edge)
    accum *= 1 / count
    if sigma * r > .08:
        accum = cv.GaussianBlur(accum, (0, 0), sigma * r, borderType=edge)
    return np.rint(accum).clip(0, 255).astype(np.uint8)


def stamp(base, tile, center, *, scale=1, angle=0, opacity=1, sigma=0,
          travel=(0, 0), shutter=.4):
    """Project one premultiplied RGBA tile, including the exposure of its path.

    Use absolute pixel coordinates for the center of the image rectangle.
    Positive angle is clockwise in degrees. Travel is this frame's velocity
    in output pixels per frame. Composite far to near. Keep the line separate.
    """
    h, w = _check(base)
    th, tw = _check(tile)
    cx, cy = center
    dx, dy = travel
    _scalar(cx, cy, dx, dy, angle, scale, opacity, sigma, shutter)
    if (not 0 <= opacity <= 1 or tile.shape[-1] != 4 or scale <= 0
            or not 0 <= sigma <= max(w, h) or not 0 <= shutter <= 1):
        raise ValueError("Use RGBA, positive scale, nonnegative sigma, normalized opacity and shutter.")
    if opacity == 0:
        return base.copy()
    # Restrict warps and blur to the projected crop. Pad the visible part to
    # preserve rays entering from beyond the output edge.
    if scale < .72:
        # Filter before strong minification. Premultiplication avoids dark fringes.
        tile = _gauss(tile, min(max(th, tw), .45 * math.sqrt(1 / scale**2 - 1)))
    mat = cv.getRotationMatrix2D(((tw - 1) / 2, (th - 1) / 2), -angle, scale)
    rx, ry = np.abs(mat[:, :2]) @ np.array([tw / 2, th / 2])
    pad = math.ceil(3 * sigma + scale + 2)
    rx += pad + .5 * abs(dx) * shutter
    ry += pad + .5 * abs(dy) * shutter
    if cx + rx < 0 or cy + ry < 0 or cx - rx > w or cy - ry > h:
        return base.copy()
    x, y = max(-pad, math.floor(cx - rx)), max(-pad, math.floor(cy - ry))
    width = min(w + pad, math.ceil(cx + rx)) - x
    height = min(h + pad, math.ceil(cy + ry)) - y
    mat[:, 2] += [cx - x - tw / 2, cy - y - th / 2]
    length = math.hypot(dx, dy) * shutter
    count = min(23, 1 + math.ceil(length / max(1., sigma)))
    dest = np.zeros((height, width, 4), np.float32)
    for i in range(count):
        u = shutter * ((i + .5) / count - .5)
        step = mat.copy()
        step[:, 2] += [u * dx, u * dy]
        dest += cv.warpAffine(tile, step, (width, height), flags=cv.INTER_LINEAR)
    if sigma > .08:
        dest = _gauss(dest, sigma)
    dest *= opacity / count
    return over(base, np.rint(dest).clip(0, 255).astype(np.uint8), (x, y))


def _seeds(mask, count, rng):
    """Stratified ink samples, ordered along a shared spatial subdivision."""
    y, x = np.nonzero(mask > 0)
    if not len(x):
        raise ValueError("Each ink mask needs visible coverage.")
    h, w = mask.shape
    # Interleave bits to retain neighborhoods when a run gets shorter.
    def spread(k):
        n = k.astype(np.uint32)
        n = (n | n << 8) & 0x00ff00ff
        n = (n | n << 4) & 0x0f0f0f0f
        n = (n | n << 2) & 0x33333333
        return (n | n << 1) & 0x55555555
    order = np.argsort(spread(x * 65535 // w) | (spread(y * 65535 // h) << 1), kind="stable")
    weights = np.cumsum(mask[y[order], x[order]], dtype=float)
    u = (np.arange(count) + rng.random(count)) * (weights[-1] / count)
    chosen = order[np.searchsorted(weights, u, side="left")]
    pos = np.column_stack((x[chosen], y[chosen]))
    return (pos + rng.uniform(-.45, .45, pos.shape)).astype(np.float32)


def wake(mask, length, *, axis="x", direction=1):
    """Project the actual ink behind a horizontal or vertical move.

    length is the distance over which an exposed edge fades to 1/e. Supply
    one length in pixels, or one per row (x travel) or column (y travel).
    Direction is the travel of the subject. A rightward move trails left.
    Returns coverage. Length zero restores the original mask.
    """
    if np.ndim(mask) != 2 or not np.size(mask) or axis not in ("x", "y") or direction not in (1, -1):
        raise ValueError("Use a nonempty coverage mask, x or y, and direction 1 or -1.")
    data = _plane(mask, np.shape(mask))
    cross = data.T if axis == "x" else data
    distance = np.broadcast_to(np.asarray(length, dtype=float), (cross.shape[1],))
    if not np.isfinite(distance).all() or distance.min() < 0:
        raise ValueError("Use one finite nonnegative distance per scan line.")
    decay = np.exp(-1 / np.maximum(distance, 1.e-6)).astype(np.float32)
    result = np.array(cross, order="C", copy=True)
    view = result[::direction]
    tail = view[-1].copy()
    for row in view[-2::-1]:
        np.multiply(tail, decay, out=tail)
        np.maximum(row, tail, out=tail)
        row[:] = tail
    return result.T if axis == "x" else result


def ink_points(mask, count, *, seed=0):
    """Sample a local silhouette once for a custom particle move.

    Return Nx2 (x, y) float32 pixel indices with jitter inside each pixel.
    Use the same positions throughout the move. For exchanges between
    two silhouettes, Transfer already pairs the points and lands them.
    """
    count = operator.index(count)
    if np.ndim(mask) != 2 or not np.size(mask) or not 1 <= count <= 1000000:
        raise ValueError("Use a nonempty coverage mask and 1 to 1000000 points.")
    return _seeds(_plane(mask, np.shape(mask)), count, np.random.default_rng(seed))


def deposit(points, shape, *, weight=1.):
    """Bilinear particle density at fractional pixel indices, in a (height, width) crop.

    Return float32 density, possibly above 1. Leave a margin for any travel.
    A point centered at (0, 0) falls on the first pixel. Ink leaving the crop
    falls off the image. Provide a gain per point for changing intensity.
    """
    h, w = map(operator.index, shape)
    xy = np.asarray(points)
    if (min(h, w) <= 0 or xy.ndim != 2 or xy.shape[1] != 2
            or xy.dtype.kind not in "iuf" or not np.isfinite(xy).all()):
        raise ValueError("Use finite (x, y) points in a positive (height, width) crop.")
    power = np.broadcast_to(np.asarray(weight, dtype=float), (len(xy),))
    if not np.isfinite(power).all() or (power < 0).any():
        raise ValueError("Use finite nonnegative weights.")
    inside = (xy[:, 0] > -1) & (xy[:, 1] > -1) & (xy[:, 0] < w) & (xy[:, 1] < h)
    xy = xy[inside]
    power = power[inside]
    x, y = np.floor(xy).astype(np.int32).T
    a, b = xy[:, 0] - x, xy[:, 1] - y
    plane = np.zeros((h, w), np.float32)
    for i, j, share in ((x, y, (1-a)*(1-b)), (x+1, y, a*(1-b)),
                        (x, y+1, (1-a)*b), (x+1, y+1, a*b)):
        ok = (i >= 0) & (j >= 0) & (i < w) & (j < h)
        np.add.at(plane, (j[ok], i[ok]), (power * share)[ok])
    return plane


class Transfer:
    """Break actual ink into points and land them in a second silhouette.

    The masks share a local coordinate system and use coverage in [0,1].
    Pass tight padded crops. Pull two non-matching shapes toward one another
    first, then use a brief transfer across the remaining distance.
    """
    def __init__(self, source, target, *, count=2800, seed=0, stagger=.25, bend=(0, -18), spread=5):
        h, w = np.shape(source)
        count = operator.index(count)
        _scalar(*bend, stagger, spread)
        if (min(h, w) <= 0 or not 1 <= count <= 1000000 or not 0 <= stagger < 1
                or len(bend) != 2 or spread < 0):
            raise ValueError("Provide two masks, 1..1000000 points, stagger < 1 and a pixel bend.")
        self.a = _plane(source, (h, w)).copy()
        self.b = _plane(target, (h, w)).copy()
        rng = np.random.default_rng(seed)
        self.start = _seeds(self.a, count, rng)
        self.stop = _seeds(self.b, count, rng)
        self.arc = np.array(bend, np.float32) + rng.normal(0, spread, (count, 2)).astype(np.float32)
        self.lag = stagger
        x = self.start[:, 0]
        self.delay = (stagger * (.7 * ((x - x.min()) / max(1., np.ptp(x))) +
                                  .3 * rng.random(count))).astype(np.float32)

    def points(self, t):
        """Return Nx2 fractional pixel indices for your own renderer."""
        _scalar(t)
        if t <= 0:
            return self.start.copy()
        if t >= 1:
            return self.stop.copy()
        u = _smooth((t - self.delay) / (1 - self.lag))[:, None]
        return self.start + (self.stop - self.start) * u + self.arc * (4 * u * (1 - u))

    def at(self, t, *, sigma=1.05, gain=1.25):
        """Return antialiased coverage. Exact at both ends, sparse in flight."""
        _scalar(t, sigma, gain)
        if not .25 <= sigma <= max(self.a.shape) or gain < 0:
            raise ValueError("Use a positive point size and nonnegative gain.")
        if t <= 0 or t >= 1:
            return (self.a if t <= 0 else self.b).copy()
        plane = deposit(self.points(t), self.a.shape)
        dots = np.clip(_gauss(plane, sigma) * (gain * 2 * math.pi * sigma**2), 0, 1)
        core = self.a if t < .5 else self.b
        p = float(_smooth(min(t, 1 - t) / .19))
        return core * (1 - p) + dots * p
