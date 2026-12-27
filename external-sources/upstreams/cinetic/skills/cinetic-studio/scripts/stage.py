"""Small offline stage for a custom film. Requires NumPy and FFmpeg.
scene(time_in_seconds, integer_frame) returns an H×W×3 uint8 sRGB image.
Evaluate motion at time and latch edits, text, checkmarks and counters at integer_frame.
"""

import hashlib
import itertools
import json
import math
import re
import shutil
import subprocess as sp
import tempfile
import uuid
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import numpy as np


def frame(beat, bpm, fps=60, offset=0):
    """Absolute placement prevents the drift of adding rounded beat lengths."""
    if min(bpm, fps) <= 0:
        raise ValueError("Positive tempo and frame rate required.")
    return round((beat * 60 / bpm + offset) * fps)


def phase(t, a, b):
    if b <= a:
        raise ValueError("End must follow start.")
    return min(1.0, max(0.0, (t - a) / (b - a)))


def travel(t, a, b, power=2.15):
    x = phase(t, a, b)
    return x**power / (x**power + (1 - x) ** power)


def arrive(t, a, b):
    return 1 - (1 - phase(t, a, b)) ** 4


def settle(t, a, b):
    """For soft mechanical landings. Unity and zero velocity at the end."""
    x = phase(t, a, b)
    return 1 - (1 - x) ** 3 * math.cos(5.1 * x)


def mix(start, end, p):
    return start + (end - start) * p


def zoom(start, end, p):
    if min(start, end) <= 0:
        raise ValueError("A focal scale must stay positive.")
    return start * (end / start) ** p


def reveal_mask(coverage, order, *, cell=1, jitter=0, seed=0):
    """Precompute an effect limited to a real selection or image layer.

    Both inputs are H×W arrays in local coordinates. Coverage is antialiased
    alpha in [0,1]. Order is any scalar per pixel, e.g. time along a path,
    luminance or distance from contact. Smaller values appear first. Group
    the timing into cells only where there is a reason for discrete steps.
    cell is a pixel count or (width, height). Jitter is a fraction of the
    duration. Seed it once. Evaluate the returned function at progress 0–1.
    """
    a = np.array(coverage, dtype=np.float32, copy=True)
    key = np.asarray(order, dtype=np.float64)
    if not a.size or a.ndim != 2 or key.shape != a.shape:
        raise ValueError("Use two equally sized, nonempty H×W arrays.")
    if not np.isfinite(a).all() or a.min() < 0 or a.max() > 1 or a.max() == 0:
        raise ValueError("Provide visible coverage in [0,1].")
    pair = cell if isinstance(cell, (list, tuple)) else (cell, cell)
    if len(pair) != 2 or any(type(x) is not int or x < 1 for x in pair):
        raise ValueError("Use integer cell dimensions of at least one pixel.")
    if not 0 <= jitter <= 1:
        raise ValueError("Jitter must be in [0,1].")
    w, h = pair
    rows = np.arange(0, a.shape[0], h)
    cols = np.arange(0, a.shape[1], w)

    def totals(x):
        return np.add.reduceat(np.add.reduceat(x, rows, axis=0, dtype=np.float64), cols, axis=1)

    # Inactive pixels never pull an edge tile across time or leak outside the matte.
    if not np.isfinite(key[a > 0]).all():
        raise ValueError("Use finite timing values inside the selection.")
    mass = totals(a)
    visible = mass > 0
    values = totals(np.where(a > 0, key, 0) * a)[visible] / mass[visible]
    span = np.ptp(values)
    values = (values - values.min()) / span if span > 0 else np.full_like(values, 0.5)
    if jitter:
        values = (1 - jitter) * values + jitter * np.random.default_rng(seed).random(len(values))
    times = np.zeros(mass.shape, dtype=np.float32)
    times[visible] = values
    iy = (np.arange(a.shape[0]) // h)[:, None]
    ix = np.arange(a.shape[1]) // w

    def at(progress, feather=0.1):
        """Return float32 coverage. Feather is the fraction spent exposing each cell."""
        if not math.isfinite(progress) or not 0 <= feather <= 1:
            raise ValueError("Use finite progress and a feather in [0,1].")
        if progress <= 0:
            return np.zeros_like(a)
        if progress >= 1:
            return a.copy()
        if feather == 0:
            layer = times <= progress
        else:
            d = float(feather)
            x = np.clip((float(progress) - (1 - d) * times) / d, 0, 1)
            layer = x * x * (3 - 2 * x)
        return np.multiply(a, layer[iy, ix], dtype=np.float32)

    return at


def arc(p, start, control, end):
    return tuple(
        (1 - p) ** 2 * a + 2 * p * (1 - p) * b + p * p * c for a, b, c in zip(start, control, end)
    )


def track(t, keys):
    """Cubic Hermite through (seconds, value, velocity per second) triples in time order.
    Use the same nonzero velocity at a shared key to fly through it without a stop.
    For lenses, animate log(scale) and exponentiate. A high tangent can overshoot.
    """
    if not keys:
        raise ValueError("Provide at least one key.")
    if t < keys[0][0]:
        return keys[0][1]
    for (a, x, dx), (b, y, dy) in itertools.pairwise(keys):
        if t <= b:
            s = phase(t, a, b)
            return (
                x + (y - x) * s * s * (3 - 2 * s) + (b - a) * s * (1 - s) * ((1 - s) * dx - s * dy)
            )
    return keys[-1][1]


def pin(local_xy, screen_xy, scale, angle=0):
    """Translation that pins local_xy to screen_xy under scale and rotation in radians."""
    x, y = local_xy
    co, si = math.cos(angle) * scale, math.sin(angle) * scale
    return screen_xy[0] - x * co + y * si, screen_xy[1] - x * si - y * co


def row_offsets(intervals, gap, *, limits=None, center=None):
    """Translations for projected left/right ink edges in the intended order.

    By default, minimize squared movement while enforcing at least gap between
    neighbors. Supply center to set a packed row with exactly that gap. The
    optional (left, right) limits constrain the whole result in screen units.
    No shape is scaled. For a column, pass top and bottom instead.
    """
    if not math.isfinite(gap) or gap < 0:
        raise ValueError("Use a finite nonnegative gap.")
    offsets = []
    span = 0.0
    for left, right in intervals:
        if not (math.isfinite(left) and math.isfinite(right) and left < right):
            raise ValueError("Pass visible intervals with positive width.")
        if offsets:
            span += gap
        offsets.append(left - span)
        span += right - left
    if not math.isfinite(span) or not all(map(math.isfinite, offsets)):
        raise ValueError("Projected coordinates are too large.")
    low, high, epsilon = -math.inf, math.inf, 0.0
    if limits is not None:
        left, right = limits
        if not (math.isfinite(left) and math.isfinite(right) and right >= left):
            raise ValueError("Supply finite ordered limits.")
        low, high = left, right - span
        epsilon = math.ulp(max(abs(left), abs(right), span)) * (2 * len(offsets) + 1)
        if high < low - epsilon:
            raise ValueError("The row cannot fit within the limits at this gap.")
        high = max(low, high)
    if center is not None:
        origin = center - span / 2
        if not (math.isfinite(origin) and low - epsilon <= origin <= high + epsilon):
            raise ValueError("The requested center places the row outside its limits.")
        origin = min(high, max(low, origin))
        return tuple(origin - x for x in offsets)

    # Removing widths and gaps turns the problem into a nondecreasing fit.
    # Pool adjacent violators, then clamp the solution to the common bounds.
    blocks = []
    for value in offsets:
        n = 1
        while blocks and blocks[-1][0] > value:
            last, count = blocks.pop()
            n += count
            value = last * (count / n) + value * ((n - count) / n)
        blocks.append((value, n))
    placed = (min(high, max(low, value)) for value, n in blocks for _ in range(n))
    return tuple(a - b for a, b in zip(placed, offsets))


@dataclass(frozen=True)
class Pose:
    """A local-to-parent transform. Scale first, then rotate in radians, then translate."""

    x: float = 0.0
    y: float = 0.0
    scale: float = 1.0
    angle: float = 0.0

    def __post_init__(self):
        if self.scale <= 0 or not all(map(math.isfinite, (self.x, self.y, self.scale, self.angle))):
            raise ValueError("Finite pose and positive scale required.")

    @classmethod
    def focus(cls, local, screen, scale=1.0, angle=0.0):
        return cls(*pin(local, screen, scale, angle), scale, angle)

    @classmethod
    def match(cls, a, b, c, d):
        """Map two local anchors a,b exactly to screen anchors c,d."""
        u = complex(*b) - complex(*a)
        v = complex(*d) - complex(*c)
        if abs(u) < 1e-8 or abs(v) < 1e-8:
            raise ValueError("Use distinct anchors.")
        s = v / u
        return cls.focus(a, c, abs(s), math.atan2(s.imag, s.real))

    @classmethod
    def fit(cls, local, screen):
        """Least squares match of corresponding 2D contours. Keeps aspect ratio and handedness."""
        a, b = (np.asarray(p, dtype=float) for p in (local, screen))
        if a.shape != b.shape or a.ndim != 2 or a.shape[1] != 2 or len(a) < 2:
            raise ValueError("Use at least two corresponding pairs of (x,y) points.")
        x, y = a.mean(axis=0), b.mean(axis=0)
        u, v = ((p[:, 0] + 1j * p[:, 1]) for p in (a - x, b - y))
        norm = np.vdot(u, u).real
        if norm < 1e-12:
            raise ValueError("Use distinct points.")
        ratio = np.vdot(u, v) / norm
        return cls.focus(tuple(x), tuple(y), abs(ratio), math.atan2(ratio.imag, ratio.real))

    def point(self, p):
        co, si = math.cos(self.angle) * self.scale, math.sin(self.angle) * self.scale
        return self.x + p[0] * co - p[1] * si, self.y + p[0] * si + p[1] * co

    def corners(self, box):
        """Project all four corners of a (left, top, right, bottom) box."""
        x, y, X, Y = box
        if X < x or Y < y:
            raise ValueError("Inverted box.")
        return tuple(self.point(p) for p in ((x, y), (X, y), (X, Y), (x, Y)))

    def bounds(self, box):
        """Conservative screen bounds of a 2D transformed box, including rotation."""
        xs, ys = zip(*self.corners(box))
        return min(xs), min(ys), max(xs), max(ys)

    def child(self, local):
        return Pose(
            *self.point((local.x, local.y)), self.scale * local.scale, self.angle + local.angle
        )

    def inverse(self):
        return Pose.focus((self.x, self.y), (0.0, 0.0), 1 / self.scale, -self.angle)


def handoff(outgoing, incoming, t, fps=60):
    """Compare corresponding screen points on either side of a cut.
    Each function accepts seconds and projects the same landmarks to (x,y) pairs.
    Both functions must be defined at the transition instant. Velocities are
    one-sided quadratic estimates in pixels per frame.
    """
    if fps <= 0:
        raise ValueError("Positive playback rate required.")

    def side(fn, direction):
        p = np.asarray([fn(t + direction * i / fps) for i in (0, 1, 2)], dtype=float)
        if p.ndim != 3 or not p.shape[1] or p.shape[2] != 2 or not np.isfinite(p).all():
            raise ValueError("Project the same finite points at all three times.")
        return p[0], direction * (-3 * p[0] + 4 * p[1] - p[2]) * 0.5

    a, v = side(outgoing, -1)
    b, w = side(incoming, 1)
    if a.shape != b.shape:
        raise ValueError("The two sides need corresponding points.")
    drift = np.linalg.norm(a - b, axis=1)
    speed = np.linalg.norm(v - w, axis=1)
    return {
        "rms_px": float(np.sqrt((drift**2).mean())),
        "max_px": float(drift.max()),
        "point": int(drift.argmax()),
        "max_velocity_change": float(speed.max()),
        "velocity_point": int(speed.argmax()),
    }


def raster_passes(source, footprint, opacity=1.0, oversample=1.5):
    """Plan area-filtered draws of an opaque image at a moving projected size.

    source is the original (width, height) in pixels. footprint is the width and height in
    output pixels along the projected midlines. Draw each (width, height, alpha) in order,
    source-over into the same bounds, inside one edge mask. Cache area resizes of the original.
    For strong perspective or anisotropy prefer per-pixel texture gradients on the GPU.
    """
    w, h = source
    x, y = footprint
    if (
        any(type(d) is not int or d < 1 for d in (w, h))
        or not all(math.isfinite(v) for v in (x, y, opacity, oversample))
        or min(x, y) < 0
        or not 0 <= opacity <= 1
        or oversample <= 0
    ):
        raise ValueError("Check source pixels, projected lengths, opacity and oversampling.")
    if not opacity or not min(x, y):
        return ()
    # Half octaves keep the resize cache small. Ease across their boundaries.
    scale = oversample * math.sqrt(x / w * (y / h))
    if scale >= 1:
        return ((w, h, opacity),)
    if scale * max(w, h) <= 1:
        return ((1, 1, opacity),)
    level = -2 * math.log2(scale)
    i = math.floor(level)
    u = level - i
    u = u * u * (3 - 2 * u)

    def pixels(index):
        s = 2 ** (-index * 0.5)
        return max(1, round(w * s)), max(1, round(h * s))

    high, low = pixels(i), pixels(i + 1)
    if high == low or u <= 1e-12:
        return ((*high, opacity),)
    if u >= 1 - 1e-12:
        return ((*low, opacity),)
    # The second draw covers some of the first. Keep background transmission at 1-opacity.
    top = opacity * (1 - u)
    bottom = opacity * u / (1 - top)
    return ((*low, min(1.0, bottom)), (*high, top))


def sample_count(project, t, fps=60, shutter=0.42, spacing=2.0, cut=False):
    """Estimate exposures from travel in final pixels. project(seconds) returns screen (x,y) anchors.
    Include fast tips and corners at several depths. Keep the same anchors in the same shot.
    The estimate is uncapped. A very large answer can reveal a cut or a broken transform.
    """
    if fps <= 0 or spacing <= 0 or t < 0 or not 0 <= shutter <= 1:
        raise ValueError("Check timebase and spacing.")
    half = shutter / (2 * fps)
    mid = t + half if cut or t < half else t
    a, b, c = (tuple(project(max(0.0, q))) for q in (mid - half, mid, mid + half))
    if not a or not len(a) == len(b) == len(c):
        raise ValueError("Use consistent anchors.")
    travel = max(2 * max(math.dist(x, y), math.dist(y, z)) for x, y, z in zip(a, b, c))
    return max(1, math.ceil(travel / spacing))


def shutter_times(i, fps, n=1, shutter=0.42, cut=False):
    """Exposure centered on a frame. Open on the first frame of a cut to avoid double images."""
    if n < 1 or fps <= 0 or not 0 <= shutter <= 1:
        raise ValueError("Check samples, fps and shutter.")
    if n == 1:
        return (i / fps,)
    bias = 0 if i == 0 or cut else -0.5
    return tuple((i + shutter * ((j + 0.5) / n + bias)) / fps for j in range(n))


def expose(scene, i, fps=60, samples=1, shutter=0.42, cut=False, linear=False):
    """Accumulate a frame with constant memory. For expensive 3D shots, do this on the GPU."""
    n = int(samples(i / fps) if callable(samples) else samples)
    acc = None
    for t in shutter_times(i, fps, n, shutter, cut):
        p = np.asarray(scene(t, i))
        if p.ndim != 3 or p.shape[2] != 3 or p.dtype != np.uint8:
            raise ValueError(f"Frame {i} must be H×W×3 uint8 RGB.")
        if n == 1:
            return p
        if acc is None:
            acc = np.zeros(p.shape, dtype="f4")
        if p.shape != acc.shape:
            raise ValueError("Subframes have different dimensions.")
        acc += _light[p] if linear else p
    if linear:
        acc *= 65535 / n
        return _srgb[np.rint(acc).astype("uint16")]
    acc /= n
    np.rint(acc, out=acc)
    return acc.astype(np.uint8)


_v = np.arange(256, dtype="f4") / 255
_light = np.where(_v <= 0.04045, _v / 12.92, ((_v + 0.055) / 1.055) ** 2.4)
_v = np.arange(65536, dtype="f4") / 65535
_srgb = np.rint(
    255 * np.where(_v <= 0.0031308, 12.92 * _v, 1.055 * _v ** (1 / 2.4) - 0.055)
).astype("u1")


def render(
    scene,
    filename,
    seconds,
    width=1920,
    height=1080,
    fps=60,
    samples=1,
    shutter=0.42,
    crf=15,
    start=0,
    stop=None,
    *,
    cuts=(),
    threads=4,
    linear=False,
    check=None,
    cache=None,
    inputs=(),
    revision="",
    chunk=240,
):
    """H.264 picture. Start/stop are absolute frames, stop exclusive.
    cuts is an iterable of frames that begin a new shot. check(frame) can enforce a memory budget.
    For a resumable render set cache and supply all input files, including the scene code.
    Use revision to distinguish in-memory settings. chunk is the number of frames per part.
    """
    if (
        min(width, height, fps, seconds, threads) <= 0
        or width % 2
        or height % 2
        or not 0 <= shutter <= 1
    ):
        raise ValueError(
            "Use positive even dimensions, positive duration and a shutter fraction of 0..1."
        )
    total = round(seconds * fps)
    stop = total if stop is None else stop
    if not 0 <= start < stop <= total:
        raise ValueError("Invalid frame interval.")
    cuts = set(cuts)
    out = Path(filename)
    if out.exists():
        raise FileExistsError(out)
    out.parent.mkdir(exist_ok=True, parents=True)
    if cache is not None:
        settings = {
            "seconds": seconds,
            "width": width,
            "height": height,
            "fps": fps,
            "shutter": shutter,
            "crf": crf,
            "cuts": sorted(cuts),
            "threads": threads,
            "linear": linear,
        }
        return _parts(
            scene, out, start, stop, settings, samples, check, Path(cache), inputs, revision, chunk
        )
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        tmpfile = Path(tmp) / "picture.mp4"
        p = sp.Popen(
            [
                "ffmpeg",
                "-hide_banner",
                "-v",
                "error",
                "-n",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-video_size",
                f"{width}x{height}",
                "-framerate",
                str(fps),
                "-i",
                "pipe:0",
                "-an",
                "-filter_threads",
                "2",
                "-vf",
                "scale=in_range=full:out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
                "-color_range",
                "tv",
                "-colorspace",
                "bt709",
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-c:v",
                "libx264",
                "-threads",
                str(threads),
                "-preset",
                "fast",
                "-crf",
                str(crf),
                "-movflags",
                "+faststart",
                str(tmpfile),
            ],
            stdin=sp.PIPE,
        )
        try:
            for i in range(start, stop):
                if (i - start) % max(1, round(fps)) == 0:
                    if check:
                        check(i)
                    if shutil.disk_usage(out.parent).free < 300_000_000:
                        raise OSError("Less than 300 MB available.")
                image = expose(scene, i, fps, samples, shutter, i in cuts, linear)
                if image.shape != (height, width, 3):
                    raise ValueError(f"Expected {width}×{height} at frame {i}.")
                p.stdin.write(memoryview(np.ascontiguousarray(image)).cast("B"))
        finally:
            try:
                p.stdin.close()
            finally:
                status = p.wait()
        if status:
            raise RuntimeError("Picture encoder failed.")
        if out.exists():
            raise FileExistsError(out)
        tmpfile.rename(out)


def _digest(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for data in iter(lambda: file.read(1024 * 1024), b""):
            h.update(data)
    return h.hexdigest()


def _parts(scene, out, start, stop, settings, samples, check, cache, inputs, revision, chunk):
    """Keep immutable parts under a content key. Only finished, intact parts are reusable."""
    if not isinstance(chunk, int) or chunk < 1:
        raise ValueError("Use a positive integer chunk length in frames.")
    if isinstance(inputs, (str, Path)):
        inputs = [inputs]
    paths = [Path(p).resolve(strict=True) for p in inputs]
    if not paths or not all(p.is_file() for p in paths):
        raise ValueError("Supply the scene code and assets as input files for resumable rendering.")
    paths.append(Path(__file__).resolve())

    def stamps():
        return tuple((s.st_size, s.st_mtime_ns) for s in map(Path.stat, paths))

    before = stamps()
    fps = settings["fps"]
    counts = [int(samples(i / fps)) for i in range(start, stop)] if callable(samples) else samples
    encoder = hashlib.sha256(sp.check_output(["ffmpeg", "-version"])).hexdigest()
    recipe = [
        settings,
        start,
        stop,
        counts,
        revision,
        np.__version__,
        encoder,
        [(p.name, _digest(p)) for p in paths],
    ]
    identity = hashlib.sha256(json.dumps(recipe, sort_keys=True, default=str).encode()).hexdigest()
    folder = cache / identity[:32]
    folder.mkdir(exist_ok=True, parents=True)
    if folder.is_symlink() or folder.resolve().parent != cache.resolve():
        raise ValueError("Choose a local cache without redirected part folders.")
    parts = []
    report = []
    for first in range(start, stop, chunk):
        end = min(first + chunk, stop)
        prefix = f"{first}-{end}-"
        for part in folder.glob(prefix + "*.mp4"):
            if (
                part.is_file()
                and not part.is_symlink()
                and part.stem[len(prefix) :] == _digest(part)
            ):
                report.append((first, end, "reused"))
                break
        else:
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                rendered = Path(temp) / "take.mp4"
                render(
                    scene, rendered, start=first, stop=end, samples=samples, check=check, **settings
                )
                if stamps() != before:
                    raise RuntimeError(
                        "Inputs changed during rendering. Restart with the saved files."
                    )
                part = folder / (prefix + _digest(rendered) + ".mp4")
                if part.is_symlink():
                    raise ValueError("Unexpected link in the render cache.")
                rendered.replace(part)
                report.append((first, end, "rendered"))
        parts.append((part, end - first))
    if stamps() != before:
        raise RuntimeError("Inputs changed. Restart with the saved files.")
    _assemble(parts, folder, out, fps, stop - start)
    return report


def _shot_info(path, frames, fps):
    """Check the format of a silent shot before copying any packets."""
    entries = (
        "stream=codec_type,codec_name,width,height,pix_fmt,time_base,"
        "avg_frame_rate,nb_frames,duration,extradata_hash,profile,"
        "color_range,color_space,color_transfer,color_primaries:"
        "packet=flags,pts"
    )
    result = json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-read_intervals",
                "%+#1",
                "-show_data_hash",
                "sha256",
                "-show_entries",
                entries,
                "-of",
                "json",
                str(path.resolve()),
            ]
        )
    )
    tracks = result.get("streams", [])
    if (
        len(tracks) != 1
        or tracks[0].get("codec_type") != "video"
        or tracks[0].get("codec_name") != "h264"
    ):
        raise ValueError(f"{path.name} must be a silent H.264 picture from stage.render.")
    track = tracks[0]
    packets = result.get("packets", [])
    if (
        not packets
        or "K" not in packets[0].get("flags", "")
        or packets[0].get("pts") != 0
        or not track.get("extradata_hash")
    ):
        raise ValueError(f"{path.name} must begin on a keyframe at zero with AVC headers.")
    if track.get("nb_frames") != str(frames):
        raise ValueError(f"Expected {frames} frames in {path.name}. Check the exclusive stop.")
    if (
        not math.isclose(float(Fraction(track.get("avg_frame_rate", 0))), fps, rel_tol=1e-6)
        or abs(float(track.get("duration", 0)) * fps - frames) > 0.55
    ):
        raise ValueError(f"Check frame rate and duration in {path.name}.")
    return {k: v for k, v in track.items() if k not in ("nb_frames", "duration")}


def stitch(shots, filename, *, fps=60):
    """Join explicitly selected stage.render pictures without re-encoding.

    Pass consecutive (first, stop, path) triples starting at frame zero.
    Stop is exclusive. Use identical encoding settings. Review both sides of
    each join, then mix once with stage.finish. Nothing is selected by date.
    """
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("Use a positive frame rate.")
    out = Path(filename)
    if out.exists():
        raise FileExistsError(out)
    cursor = 0
    chosen = []
    for first, stop, source in shots:
        if type(first) is not int or type(stop) is not int or first != cursor or stop <= first:
            raise ValueError(f"Expected a nonempty shot starting at frame {cursor}.")
        src = Path(source).resolve(strict=True)
        if not src.is_file() or src.suffix.lower() != ".mp4":
            raise ValueError("Select each shot as a local MP4.")
        chosen.append((src, stop - first))
        cursor = stop
    if not chosen:
        raise ValueError("Choose at least one shot.")
    out.parent.mkdir(parents=True, exist_ok=True)
    total = sum(p.stat().st_size for p, _ in chosen)
    if shutil.disk_usage(out.parent).free < 2 * total + 10_000_000:
        raise OSError("Allow space to stage the selected shots and their assembly.")
    # Copy to a private, flat directory. The concat list needs only generated
    # ASCII names. Validate the very files that will be joined.
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp)
        spec, parts = None, []
        for n, (src, count) in enumerate(chosen):
            path = folder / f"shot-{n}.mp4"
            shutil.copyfile(src, path)
            info = _shot_info(path, count, fps)
            if spec is not None and info != spec:
                raise ValueError(
                    f"Shot {n} has different AVC headers, time base, size or color settings."
                )
            spec = info
            parts.append((path, count))
        _assemble(parts, folder, out, fps, cursor)
    return cursor


def _assemble(parts, folder, out, fps, total):
    """Keep encoded packets, preserve PTS and verify both presentation and decode clocks."""
    # A one- or two-frame final part can have less reordering delay than
    # the preceding x264 streams. Give all packets the first stream's lead.
    rate = Fraction(str(fps))
    tick = f"{rate.denominator}/({rate.numerator}*TB)"
    order = folder / (uuid.uuid4().hex + ".ffconcat")
    if shutil.disk_usage(out.parent).free < sum(p.stat().st_size for p, _ in parts) + 10_000_000:
        raise OSError("Insufficient space to assemble the picture. The parts are still saved.")
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        movie = Path(temp) / "picture.mp4"
        with order.open("x", encoding="ascii", newline="\n") as f:
            for path, count in parts:
                f.write(f"file {path.name}\nduration {float(count / fps):.9f}\n")
        try:
            sp.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-n",
                    "-f",
                    "concat",
                    "-safe",
                    "1",
                    "-auto_convert",
                    "0",
                    "-i",
                    str(order.resolve()),
                    "-map",
                    "0:v:0",
                    "-c:v",
                    "copy",
                    "-bsf:v",
                    f"setts=pts=PTS:dts=STARTDTS+N*{tick}:duration={tick}",
                    "-movflags",
                    "+faststart",
                    str(movie),
                ],
                check=True,
            )
        finally:
            order.unlink(missing_ok=True)
        info = json.loads(
            sp.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=time_base:packet=pts,dts",
                    "-of",
                    "json",
                    str(movie.resolve()),
                ]
            )
        )
        pts = sorted(int(p["pts"]) for p in info["packets"])
        dts = [int(p["dts"]) for p in info["packets"]]
        step = 1 / (Fraction(info["streams"][0]["time_base"]) * rate)
        if len(pts) != total or any(
            p != round(i * step) or dts[i] - dts[0] != p for i, p in enumerate(pts)
        ):
            raise RuntimeError("Unexpected timing at a part boundary. The parts are still saved.")
        if out.exists():
            raise FileExistsError(out)
        movie.rename(out)


RATE = 48000


def _db(db):
    return 10.0 ** (db / 20.0)


def _slice(src, start, duration):
    """Cache short effects only. Always re-decode music and revised films."""
    if start < 0 or duration <= 0 or not math.isfinite(start + duration):
        raise ValueError("Check audio trim.")
    path = Path(src).resolve()
    if duration > 4:
        return _decode(path, start, duration)
    stat = path.stat()
    return _short(path, start, duration, (stat.st_mtime_ns, stat.st_size, stat.st_ino))


@lru_cache(maxsize=12)
def _short(src, start, duration, stamp):
    return _decode(src, start, duration)


def _decode(src, start, duration):
    data = sp.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "2",
            "-ss",
            str(start),
            "-i",
            str(Path(src).resolve()),
            "-t",
            str(duration),
            "-map",
            "0:a:0",
            "-vn",
            "-f",
            "f32le",
            "-ar",
            str(RATE),
            "-ac",
            "2",
            "pipe:1",
        ]
    )
    x = np.frombuffer(data, dtype="<f4").reshape(-1, 2)
    if not len(x):
        raise ValueError(f"Trim outside recording: {src}")
    return x


def _fade(x, attack, release):
    for y, t in [(x, attack), (x[::-1], release)]:
        n = min(len(y), max(0, round(t * RATE)))
        if n > 1:
            y[:n] *= np.sin(np.linspace(0, math.pi / 2, n))[:, None] ** 2


def _meter(bus, loud):
    audio = ["-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "pipe:0"]
    pcm = bus.astype("<f4", copy=False).tobytes()
    scan = sp.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-filter_threads",
            "2",
            *audio,
            "-af",
            loud + ":print_format=json",
            "-f",
            "null",
            "-",
        ],
        input=pcm,
        stderr=sp.PIPE,
        check=True,
    )
    stats = scan.stderr.decode(errors="replace")
    v = json.loads(stats[stats.rindex("{") : stats.rindex("}") + 1])
    if not all(math.isfinite(float(v[key])) for key in ("input_i", "input_tp")):
        raise ValueError("Premix cannot be measured.")
    return v, pcm, audio


def audition(takes, output, seconds=8, *, lufs=-18, gap=0.5):
    """Make a private, level-matched WAV comparison of (local file, start seconds) pairs.

    Choose the excerpt starts to put decisive contacts at the same time. Apply
    one constant gain per excerpt, reducing the common level if needed to leave
    two dB of true-peak headroom. The arrangement and dynamics stay intact.
    """
    import wave

    dest = Path(output)
    if dest.suffix.lower() != ".wav":
        raise ValueError("Choose a fresh .wav path for the audition.")
    if dest.exists():
        raise FileExistsError(dest)
    takes = list(takes)
    if not 2 <= len(takes) <= 8 or not 1 <= seconds <= 30 or not 0 <= gap <= 5:
        raise ValueError("Compare 2–8 excerpts of 1–30 seconds, with a gap of 0–5 seconds.")
    if not -36 <= lufs <= -12:
        raise ValueError("Choose an audition level from -36 to -12 LUFS.")
    count, pause = round(seconds * RATE), round(gap * RATE)
    target, clips, report = float(lufs), [], []
    for src, start in takes:
        if not math.isfinite(start) or start < 0:
            raise ValueError("Check the excerpt start in seconds.")
        file = Path(src).resolve(strict=True)
        cut = _decode(file, start, (count + 16) / RATE)[:count].copy()
        if len(cut) != count or not np.isfinite(cut).all():
            raise ValueError(f"Incomplete excerpt from {file.name}. Move the start earlier.")
        _fade(cut, 0.008, 0.028)
        meter, _, _ = _meter(cut, "loudnorm=I=-18:TP=-2:LRA=12")
        level, peak = float(meter["input_i"]), float(meter["input_tp"])
        target = min(target, level - peak - 2)
        report.append(
            {
                "file": file.name,
                "start_s": float(start),
                "at_s": len(clips) * (count + pause) / RATE,
                "source_lufs": level,
                "source_dbtp": peak,
            }
        )
        clips.append(cut)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as file, wave.open(file, "wb") as wav:
        wav.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        for i, (clip, row) in enumerate(zip(clips, report)):
            gain = target - row["source_lufs"]
            row.update(target_lufs=round(target, 2), gain_db=round(gain, 2))
            if i:
                wav.writeframesraw(bytes(pause * 4))
            pcm = np.rint(clip * (32767 * _db(gain)))
            wav.writeframesraw(pcm.clip(-32768, 32767).astype("<i2").tobytes())
    return report


def _place(bus, clip, offset):
    k = round(offset * RATE)
    a = max(0, k)
    b = min(len(bus), k + len(clip))
    if a >= b:
        raise ValueError("Cue is entirely outside the movie.")
    bus[a:b] += clip[a - k : b - k]


def music_cut(src, edits, seconds, fps=60, overlap=0.028):
    """Edit a recording on absolute landmarks. Each pair is (destination frame, source seconds).
    The crossfade ends on the new downbeat. Leave source pre-roll for each cut after frame zero.
    """
    if not edits or edits[0][0] != 0 or overlap < 0 or min(seconds, fps) <= 0:
        raise ValueError(
            "Start at frame zero. Use nonnegative overlap and positive length and frame rate."
        )
    bus = np.zeros((round(seconds * RATE), 2), "f4")
    prev = 0
    for j, (f, t) in enumerate(edits):
        a = round(f / fps * RATE)
        b = round(edits[j + 1][0] / fps * RATE) if j + 1 < len(edits) else len(bus)
        if not 0 <= a < b <= len(bus) or t < 0:
            raise ValueError("Order all edits within the movie.")
        lead = min(a - prev, round(t * RATE), round(overlap * RATE))
        length = b - a + lead
        take = _slice(src, max(0, t - lead / RATE), (length + 32) / RATE)
        if len(take) < length - 2:
            raise ValueError(f"Music runs out in segment {j + 1}.")
        if len(take) < length:
            take = np.pad(take, ((0, length - len(take)), (0, 0)))
        if lead:
            gain = np.sin(np.linspace(0, np.pi / 2, lead, endpoint=False))[:, None] ** 2
            bus[a - lead : a] += (take[:lead] - bus[a - lead : a]) * gain
        bus[a:b] = take[lead:length]
        prev = a
    return bus


def contact(take, hit_s, before_ms=20, after_ms=35):
    """Measure an isolated 48 kHz effect against its own edit mark.

    Signed milliseconds in playback order. A positive peak_ms is late. Rise is the
    first sample within 20 dB of the peak in the selected window. This is diagnostic,
    especially on filtered stems. A music bed can hide the intended attack.
    """
    wave = np.asarray(take, dtype="f8")
    if wave.ndim == 1:
        wave = wave[:, None]
    if wave.ndim != 2 or wave.shape[1] not in (1, 2):
        raise ValueError("Supply mono or stereo sample rows.")
    if not (0 <= hit_s < len(wave) / RATE and 0 <= before_ms <= 250 and 0 <= after_ms <= 250):
        raise ValueError("Check the hit time and one-shot search window.")
    hit = round(hit_s * RATE)
    lo = max(0, hit - round(before_ms * RATE / 1000))
    hi = min(len(wave), hit + round(after_ms * RATE / 1000) + 1)
    if hit >= len(wave) or hi - lo < 8:
        raise ValueError("Choose a longer contact window inside the sound.")
    env = np.abs(wave[lo:hi]).max(axis=1)
    top = int(env.argmax())
    height = env[top]
    if not np.isfinite(env).all() or height < 1e-7:
        raise ValueError("No measurable attack at the given mark.")
    rise = int(np.argmax(env >= 0.1 * height))
    # Distinguish a second press from ringing in the same press. Require a
    # continuous quiet gap and a second peak of comparable size on the far side.
    gap = round(0.0015 * RATE)
    quiet = np.flatnonzero(env < 0.08 * height)
    gaps = quiet[: -gap + 1][(quiet[gap - 1 :] - quiet[: -gap + 1]) == gap - 1]
    left = int(gaps[gaps < top].max(initial=0))
    right = int(gaps[gaps > top].min(initial=len(env)))
    rival = max(env[:left].max(initial=0), env[right:].max(initial=0))
    status = "isolated"
    if (top < 2 and lo) or (top >= len(env) - 2 and hi < len(wave)):
        status = "edge"
    elif rival >= 0.75 * height:
        status = "multiple"
    return {
        "status": status,
        "rise_ms": round((lo + rise - hit) * 1000 / RATE, 4),
        "peak_ms": round((lo + top - hit) * 1000 / RATE, 4),
        "peak_sample": lo + top,
    }


@dataclass(frozen=True)
class Cue:
    """Recorded effect. Time points refer to the untrimmed source, even at a new speed."""

    file: str
    frame: int
    hit_ms: float
    start: float
    length: float
    db: float
    action: str = ""
    pan: float = 0.0
    speed: float = 1.0
    reverse: bool = False
    tail: float = 0.028
    pan_keys: tuple = ()

    def __post_init__(self):
        if not math.isfinite(self.pan) or abs(self.pan) > 1:
            raise ValueError("Use a pan between -1 and 1.")
        keys = tuple((float(f), float(p)) for f, p in self.pan_keys)
        if keys and self.pan:
            raise ValueError("Use either a constant pan or a screen path.")
        object.__setattr__(self, "pan_keys", keys)
        previous = -math.inf
        for f, p in keys:
            if not (math.isfinite(f) and previous < f and math.isfinite(p) and abs(p) <= 1):
                raise ValueError("Use increasing, finite frames with pan values from -1 to 1.")
            previous = f

    def follow(self, points, width, *, reach=0.65):
        """Return a new cue balanced along (absolute frame, projected x) pairs.

        Hold the first and last positions outside the path. Frame numbers can
        be fractional. reach is the maximum balance at either screen edge.
        """
        if not (math.isfinite(width) and width > 0 and 0 <= reach <= 1):
            raise ValueError("Use a positive screen width and a reach between 0 and 1.")
        keys = []
        for f, x in points:
            if not math.isfinite(x):
                raise ValueError("The projected x position must be finite.")
            balance = 2 * (min(max(x, 0), width) / width) - 1
            keys.append((float(f), float(reach * balance)))
        if not keys:
            raise ValueError("Supply at least one projected position.")
        return replace(self, pan=0.0, pan_keys=tuple(keys))

    def contact(self, before_ms=20, after_ms=35, *, fps=60):
        """Inspect the actual pitched, reversed, panned and faded dry take."""
        y, hit = self.sound(fps=fps)
        info = contact(y, hit, before_ms, after_ms)
        change = (info["peak_sample"] / RATE - hit) * round(RATE * self.speed)
        origin = round((self.hit_ms / 1000 - self.start) * RATE)
        sample = origin + round(-change if self.reverse else change)
        info["source_ms"] = round((self.start + sample / RATE) * 1000, 6)
        return info

    def at_peak(self, before_ms=20, after_ms=35, *, fps=60):
        """Explicitly aim an isolated short click at the frame. Leave this Cue untouched."""
        info = self.contact(before_ms, after_ms, fps=fps)
        if info["status"] != "isolated":
            raise ValueError("Select one complete click or mark the intended contact manually.")
        tuned = replace(self, hit_ms=info["source_ms"])
        # Rebuilding a cue can change its fades. Never silently pick a different pulse.
        check = tuned.contact(2, 2, fps=fps)
        if check["status"] != "isolated" or abs(check["peak_ms"]) > 0.125:
            raise ValueError("The peak moved after trimming. Audition and set hit_ms manually.")
        return tuned

    def sound(self, *, fps=60):
        if not 0.25 <= self.speed <= 4 or not 0 <= self.tail < math.inf:
            raise ValueError(f"Check speed and tail for {self.file}.")
        if not math.isfinite(fps) or fps <= 0:
            raise ValueError("Use a positive frame rate.")
        y = _slice(self.file, self.start, self.length).copy()
        hit = round((self.hit_ms / 1000.0 - self.start) * RATE)
        if not 0 <= hit < len(y):
            raise ValueError(f"Check transient against trim for {self.file}.")
        if self.reverse:
            y = y[::-1].copy()
            hit = len(y) - 1 - hit
        if self.speed != 1.0:
            rate = round(RATE * self.speed)
            raw = sp.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "f32le",
                    "-ar",
                    str(rate),
                    "-ac",
                    "2",
                    "-i",
                    "pipe:0",
                    "-ar",
                    str(RATE),
                    "-f",
                    "f32le",
                    "pipe:1",
                ],
                input=y.astype("<f4").tobytes(),
            )
            y = np.frombuffer(raw, "<f4").reshape(-1, 2).copy()
            hit = round(hit * RATE / rate)
        if not 0 <= hit < len(y):
            raise ValueError(f"Provide more tail for the resampled hit in {self.file}.")
        _fade(y, min(hit * 0.5 / RATE, 0.003), min(self.tail, max(0, (len(y) - 1 - hit) / RATE)))
        peak = float(np.max(np.abs(y), initial=0))
        if not math.isfinite(peak) or peak < 1.0e-6:
            raise ValueError(f"Empty effect: {self.file}")
        y *= _db(self.db) / peak
        if self.pan_keys:
            # Hit is the contact inside the edited take, after reverse and pitch.
            # Interpolate on the final film clock, even across a clipped head.
            frames, positions = zip(*self.pan_keys)
            clock = float(self.frame) + (np.arange(len(y)) - hit) * (float(fps) / RATE)
            pan = np.interp(clock, frames, positions)
            y[:, 0] *= np.sqrt(1 - pan)
            y[:, 1] *= np.sqrt(1 + pan)
        else:
            y *= np.sqrt([1 - self.pan, 1 + self.pan])
        return y, hit / RATE


def mix_audio(seconds, fps, bed, cues=(), ducks=(), fade=0.7):
    """Return stereo premix. Bed can be (file, source start seconds) or music_cut output."""
    if min(seconds, fps) <= 0 or fade < 0:
        raise ValueError("Check timebase.")
    n = round(seconds * RATE)
    bus = np.array(
        bed if isinstance(bed, np.ndarray) else _slice(*bed, seconds), dtype="f4", copy=True
    )
    if bus.shape != (n, 2):
        raise ValueError("Choose a longer stereo bed or edit the music first.")
    rms = float(np.mean(bus**2)) ** 0.5
    if rms < 1.0e-6 or not math.isfinite(rms):
        raise ValueError("Empty bed.")
    bus *= _db(-18) / rms
    _fade(bus, 0.009, fade)
    for f, lead, recovery, dip in ducks:
        if min(lead, recovery) <= 0 or not 0 <= f < round(fps * seconds):
            raise ValueError("Check envelope and frame.")
        k = round(f / fps * RATE)
        a, b = max(0, k - round(lead * RATE)), min(n, k + round(recovery * RATE))
        g = (np.arange(a, b) - k) / RATE
        bus[a:b] *= _db(
            -abs(dip) * np.cos(np.pi * 0.5 * g / np.where(g < 0, lead, recovery))[:, None] ** 2
        )
    for cue in cues:
        c = cue if isinstance(cue, Cue) else Cue(*cue)
        if not 0 <= c.frame < round(fps * seconds):
            raise ValueError(f"Frame outside the film for {c.file}.")
        y, hit = c.sound(fps=fps)
        _place(bus, y, c.frame / fps - hit)
    return bus


def find_hit(program, take, target_s, hit_s=0.0, search=0.085):
    """Locate a known take inside a mix. Both arrays are float stereo at RATE.
    target_s is picture contact. hit_s is the corresponding point in the *edited* take.
    Positive delay means the closest matching sound came later. A weak result is inconclusive.
    """
    if not (
        0 < search <= 1 and 0 <= hit_s < len(take) / RATE and 0 <= target_s < len(program) / RATE
    ):
        raise ValueError("Check hit, target and search window.")
    radius = round(search * RATE)
    contact = round(hit_s * RATE)
    lo, hi = max(0, contact - round(0.07 * RATE)), min(len(take), contact + round(0.21 * RATE))
    ref = np.asarray(take[lo:hi], dtype="f8")
    n = len(ref)
    if n < 16 or ref.shape != (n, 2) or program.shape[1:] != (2,) or radius < 4:
        raise ValueError("Use nontrivial stereo inputs and a wider search.")
    beg = round(target_s * RATE) - contact + lo - radius
    seg = np.zeros((n + 2 * radius, 2), dtype="f8")
    a, b = max(0, beg), min(len(program), beg + len(seg))
    seg[a - beg : b - beg] = program[a:b]
    if not (np.isfinite(seg).all() and np.isfinite(ref).all()):
        raise ValueError("Non-finite audio.")

    def locate(m, r):
        # Linear cross-correlation over valid offsets. Normalize by window energy
        # so the loudest nearby kick does not automatically win.
        size = 1 << (len(m) - 1).bit_length()
        cross = np.fft.rfft(m, size, axis=0) * np.fft.rfft(r, size, axis=0).conj()
        dot = np.fft.irfft(cross.sum(axis=1), size)[: 2 * radius + 1]
        power = np.r_[0.0, np.cumsum(np.sum(m * m, axis=1))]
        energy = (power[len(r) :] - power[: -len(r)]) * np.sum(r * r)
        value = np.clip(dot / np.sqrt(np.maximum(energy, 1e-20)), -1, 1)
        k = int(value.argmax())
        med = np.median(value)
        z = (value[k] - med) / max(0.002, 1.4826 * np.median(np.abs(value - med)))
        away = np.abs(np.arange(len(value)) - k) > min(radius // 2, round(0.004 * RATE))
        return k, float(value[k]), float(value[away].max(initial=0)), float(z)

    broad = locate(seg, ref)
    edge = locate(seg[1:] - 0.95 * seg[:-1], ref[1:] - 0.95 * ref[:-1])
    k, score, other, z = max((broad, edge), key=lambda q: q[3] * max(0, q[1] - q[2]) ** 0.5)
    status = "match"
    if score < 0.10 or z < 5:
        status = "weak"
    elif min(k, 2 * radius - k) < 2 or score - other < max(0.02, 0.08 * score):
        status = "ambiguous"
    return {
        "delay_ms": round((k - radius) * 1000 / RATE, 3),
        "correlation": round(score, 4),
        "next_peak": round(other, 4),
        "evidence": status,
    }


def sync_cues(movie, cues, fps=60, search=0.085):
    """Compare your local Cue objects to the delivered sound. Use the same mix clock.
    Returns a review.py-compatible list with no recording paths. Check stream starts separately.
    """
    cues = list(cues)
    if not cues:
        return []
    if fps <= 0:
        raise ValueError("Use a positive frame rate.")
    end = max(c.frame for c in cues) / fps + 0.25 + search
    program = _slice(str(movie), 0, end)
    matches = []
    for c in cues:
        take, hit = c.sound(fps=fps) if isinstance(c, Cue) else c.sound()
        result = find_hit(program, take, c.frame / fps, hit, search)
        matches.append(dict(frame=c.frame, action=c.action, **result))
    return matches


def _check_picture(picture, seconds, fps):
    """Catch wrong reel, partial preview or mixed timebases before writing a master."""
    probe = sp.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=avg_frame_rate,duration,nb_frames",
            "-of",
            "json",
            str(Path(picture).resolve()),
        ]
    )
    tracks = json.loads(probe).get("streams", [])
    if not tracks:
        raise ValueError("The picture file has no video track.")
    video = tracks[0]
    expected = round(seconds * fps)
    try:
        actual = float(Fraction(video["avg_frame_rate"]))
    except (ValueError, KeyError, ZeroDivisionError):
        actual = 0
    if not math.isclose(actual, fps, rel_tol=1.0e-5):
        raise ValueError(f"Picture is {actual:g} fps, expected {fps:g}.")
    count = video.get("nb_frames")
    duration = video.get("duration")
    if count and count != "N/A" and int(count) != expected:
        raise ValueError(f"Picture has {count} frames, expected {expected}.")
    if duration and duration != "N/A" and abs(float(duration) * fps - expected) > 0.55:
        raise ValueError(f"Picture is {duration}s, expected {seconds}s.")


def _decoded_peak(path):
    """Measure the first decoded AAC stream, using the same meter as review.py."""
    run = sp.run(
        [
            "ffmpeg", "-hide_banner", "-nostats", "-xerror", "-filter_threads", "1",
            "-i", str(path), "-map", "0:a:0", "-af",
            "ebur128=peak=true:framelog=verbose", "-f", "null", "-",
        ],
        stderr=sp.PIPE,
        check=True,
    )
    summary = run.stderr.decode("utf8", "replace").rsplit("Summary:", 1)[-1]
    peak = re.search(r"Peak:\s*(-?\d+\.?\d*)\s+dBFS", summary)
    if not peak:
        raise ValueError("No measurable true peak in the delivered audio.")
    return float(peak[1])


def finish(
    picture, output, seconds, fps, bed, cues=(), ducks=(), fade=0.7, lufs=-14.5, *, log=None,
    max_peak=-1.
):
    """Mux stereo, using a measured two-pass normalization. Cues can be Cue objects or tuples.
    Ducks are (frame, lead s, recovery s, dip dB). Optional log records contacts for review.py.
    Check true peak after AAC. If needed, lower the whole mix and remux the same
    picture from the original PCM. Return measured dBTP, trim dB and attempt count.
    """
    if Path(picture).resolve() == Path(output).resolve():
        raise ValueError("Use a new delivery path.")
    if Path(output).exists():
        raise FileExistsError(output)
    if log is not None:
        if Path(log).resolve() == Path(output).resolve():
            raise ValueError("Keep cues and video separate.")
        if Path(log).exists():
            raise FileExistsError(log)
        Path(log).parent.mkdir(exist_ok=True, parents=True)
    if min(seconds, fps) <= 0:
        raise ValueError("Use positive length and frame rate.")
    if not math.isfinite(max_peak) or not -20 <= max_peak <= 0:
        raise ValueError("Choose a decoded true peak ceiling from -20 to 0 dBTP.")
    _check_picture(picture, seconds, fps)
    output = Path(output).resolve()
    output.parent.mkdir(exist_ok=True, parents=True)
    cues = [x if isinstance(x, Cue) else Cue(*x) for x in cues]
    bus = mix_audio(seconds, fps, bed, cues, ducks, fade)
    loud = f"loudnorm=I={lufs}:TP=-1.8:LRA=10"
    v, pcm, audio = _meter(bus, loud)
    filt = (
        loud
        + ":linear=true"
        + "".join(
            ":" + a + "=" + v[b]
            for a, b in (
                ("measured_I", "input_i"),
                ("measured_TP", "input_tp"),
                ("measured_LRA", "input_lra"),
                ("measured_thresh", "input_thresh"),
                ("offset", "target_offset"),
            )
        )
    )
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        pending = Path(tmp) / output.name
        # A codec or resampler can add a peak above the PCM ceiling. Never
        # transcode the previous AAC. Keep retries local until a pass is good.
        trim = 0.
        for attempt in range(1, 5):
            chain = filt
            if trim:
                chain += f",aresample={RATE},volume={trim:.3f}dB"
            sp.run(
                [
                    "ffmpeg", "-hide_banner", "-v", "error", "-n",
                    "-i", str(Path(picture).resolve()), *audio,
                    "-filter_threads", "2", "-map", "0:v:0", "-map", "1:a:0",
                    "-af", chain, "-c:v", "copy", "-ar", str(RATE),
                    "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart",
                    str(pending),
                ],
                input=pcm,
                check=True,
            )
            peak = _decoded_peak(pending)
            if peak <= max_peak:
                break
            pending.unlink()
            trim -= peak - max_peak + .25 * attempt
        else:
            raise ValueError("AAC exceeds the peak ceiling. Lower the premix or tame its transients.")
        _check_picture(pending, seconds, fps)
        if output.exists():
            raise FileExistsError(output)
        pending.rename(output)
    if log is not None:
        with Path(log).open("x", encoding="utf8") as fp:
            json.dump([vars(c) for c in cues], fp, default=str, indent=2)
    return {"true_peak_dbtp": peak, "trim_db": round(trim, 3), "attempts": attempt}
