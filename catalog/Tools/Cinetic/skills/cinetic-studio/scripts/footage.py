"""Keep a recorded action moving as type or artwork opens around it.

Use a short, local, opaque SDR take. Prepare just the selected frames once.
The shot clock belongs to the cut. The mask can move between frame centers.
"""

import contextlib
import math
import operator
import shutil
import subprocess as sp
import tempfile
from pathlib import Path

import numpy as np
import skia as sk

if __package__:
    from .study import metadata
else:
    from study import metadata


class _Frames:
    def __init__(self, file, size, times, duration, first):
        self.size = size
        self.first = first
        self.stop = first + len(times)
        self.duration = duration
        self._file = file
        self._times = np.asarray(times, dtype=np.float64)
        self._bytes = math.prod(size) * 4
        self._last = None
        self._view = None

    def index(self, seconds):
        """Absolute source frame at local seconds. Outside the trim hold its nearest end."""
        if not math.isfinite(seconds):
            raise ValueError("Supply finite seconds.")
        # A local timestamp can be the difference of two long absolute times.
        # Allow roundoff at the cut without rounding the PTS to whole microseconds.
        t = max(0.0, min(float(seconds), self.duration)) + 1e-10
        return self.first + int(np.searchsorted(self._times, t, side="right")) - 1

    def at(self, seconds):
        """Sample local time, including the original variable frame durations."""
        return self[self.index(seconds)]

    def __getitem__(self, frame):
        """One opaque Skia image by absolute, zero-based source frame number."""
        if isinstance(frame, (bool, np.bool_)):
            raise IndexError("Supply the absolute integer source frame.")
        try:
            frame = operator.index(frame)
        except TypeError as exc:
            raise IndexError("Supply the absolute integer source frame.") from exc
        if not self.first <= frame < self.stop:
            raise IndexError(f"Choose an integer in [{self.first}, {self.stop}).")
        if self._file.closed:
            raise ValueError("Use the take inside its with block.")
        if frame != self._last:
            self._file.seek((frame - self.first) * self._bytes)
            data = self._file.read(self._bytes)
            if len(data) != self._bytes:
                raise OSError("Incomplete frame in the working file.")
            self._view = sk.Image.frombytes(
                data,
                self.size,
                sk.ColorType.kRGB_888x_ColorType,
                sk.AlphaType.kOpaque_AlphaType,
            )
            self._last = frame
        return self._view


@contextlib.contextmanager
def clip(path, first, stop, *, width=None, folder=None, max_mib=1024):
    """Decode [first, stop) in display order. Audio remains with the editor.

    Frame numbers start at zero. Use square pixels. Only downsize. The limit
    applies to the temporary raw file per open take. No network URLs.
    """
    src = Path(path).resolve(strict=True)
    if not src.is_file():
        raise ValueError("Provide a local file.")
    if (
        any(type(n) is not int for n in (first, stop, max_mib))
        or not 0 <= first < stop
        or max_mib <= 0
    ):
        raise ValueError("Check the frame range and positive integer MiB budget.")
    (w, h), pts, total = metadata(src)
    if stop > len(pts):
        raise ValueError(f"Last available frame is {len(pts) - 1}.")
    if width is None:
        width = w
    if type(width) is not int or not 0 < width <= w:
        raise ValueError(f"Choose a width in [1, {w}].")
    size = width, max(1, round(h * width / w))
    byte_count = math.prod(size) * (stop - first) * 4
    if byte_count > max_mib * 2**20:
        raise ValueError(
            f"Trim needs {math.ceil(byte_count / 2**20)} MiB. Shorten it, downsize or adjust max_mib."
        )
    root = Path(tempfile.gettempdir() if folder is None else folder).resolve(
        strict=True
    )
    if not root.is_dir() or shutil.disk_usage(root).free < byte_count + 64 * 2**20:
        raise ValueError("Choose a temporary folder with room for this trim.")
    end = pts[stop] if stop < len(pts) else total
    with tempfile.TemporaryFile(dir=root) as raw:
        # Keep presentation order even through B frames, edit lists and VFR.
        # Trim in frames so decoding doesn't start on a nearby key frame.
        filters = (
            f"trim=start_frame={first}:end_frame={stop},"
            f"scale={width}:{size[1]}:flags=area+accurate_rnd+full_chroma_int,format=rgb0"
        )
        sp.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-threads",
                "2",
                "-i",
                str(src),
                "-map",
                "0:v:0",
                "-an",
                "-sn",
                "-dn",
                "-filter_threads",
                "1",
                "-vf",
                filters,
                "-fps_mode",
                "passthrough",
                "-frames:v",
                str(stop - first),
                "-threads:v",
                "1",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            stdout=raw,
            check=True,
        )
        if raw.seek(0, 2) != byte_count:
            raise ValueError("The decoded trim and its presentation times disagree.")
        yield _Frames(
            raw, size, pts[first:stop] - pts[first], float(end - pts[first]), first
        )


def framing(size, box, *, focus=(0.5, 0.5), pin=(0.5, 0.5), zoom=1):
    """Uniform scale, left and top of an image that covers box (L,T,R,B).

    Aim the normalized point focus on the image at pin in the box. Slide
    only far enough to avoid revealing empty space. Zoom 1 is minimum cover.
    """
    w, h = size
    l, t, r, b = box
    fx, fy = focus
    x, y = pin
    if (
        not all(math.isfinite(z) for z in (w, h, l, t, r, b, zoom))
        or min(w, h, r - l, b - t) <= 0
        or zoom < 1
        or not all(0 <= z <= 1 for z in (fx, fy, x, y))
    ):
        raise ValueError("Check image size, box, normalized points and zoom >= 1.")
    k = max((r - l) / w, (b - t) / h) * zoom
    return (
        k,
        min(l, max(r - w * k, l + (r - l) * x - w * k * fx)),
        min(t, max(b - h * k, t + (b - t) * y - h * k * fy)),
    )


def paint(image, box, *, focus=(0.5, 0.5), pin=(0.5, 0.5), zoom=1):
    """Project the picture over a drawing box. Keep the mask inside the box."""
    k, x, y = framing(
        (image.width(), image.height()), box, focus=focus, pin=pin, zoom=zoom
    )
    m = sk.Matrix()
    m.setScaleTranslate(k, k, x, y)
    sampling = sk.SamplingOptions(sk.FilterMode.kLinear, sk.MipmapMode.kLinear)
    tile = sk.TileMode.kClamp
    shader = image.makeShader(tile, tile, sampling, m)
    return sk.Paint(AntiAlias=True, Shader=shader)


def fill(canvas, image, path, *, box=None, focus=(0.5, 0.5), pin=(0.5, 0.5), zoom=1):
    """Paint one moving image through the entire path, respecting its holes.

    By default the picture travels with the ink. For a fixed projection pass
    the same box across the sequence. Ink can escape it without dragging
    out edge pixels. Use local, untransformed coordinates.
    """
    if not path.isFinite() or path.isInverseFillType():
        raise ValueError("Supply a finite, non-inverted path.")
    if path.isEmpty():
        return
    bounds = path.computeTightBounds()
    if bounds.isEmpty():
        return
    if box is None:
        box = tuple(bounds)
    paintbrush = paint(image, box, focus=focus, pin=pin, zoom=zoom)
    projection = sk.Rect.MakeLTRB(*box)
    if projection.contains(bounds):
        canvas.drawPath(path, paintbrush)
        return
    canvas.save()
    try:
        canvas.clipRect(projection, doAntiAlias=True)
        canvas.drawPath(path, paintbrush)
    finally:
        canvas.restore()
