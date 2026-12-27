"""Study local motion, repeated scale changes and the closing image of a film.

Use FFmpeg, ffprobe and NumPy. Optical tracking is optional and uses OpenCV.
Results point to frames to inspect. They do not measure artistic quality.
"""

import argparse
import base64
import contextlib
import itertools
import json
import math
import subprocess as sp
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np


def metadata(path, *, start=False):
    raw = sp.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "packet=pts,duration,flags:stream=width,height,time_base:stream_side_data=rotation",
            "-of",
            "json",
            str(path),
        ]
    )
    m = json.loads(raw)
    if not m.get("streams") or not m.get("packets"):
        raise ValueError("Provide a local movie with a readable picture track.")
    st = m["streams"][0]
    w, h = int(st["width"]), int(st["height"])
    if any(int(r.get("rotation", 0)) % 180 for r in st.get("side_data_list", [])):
        w, h = h, w
    # A stream-copy trim can retain an earlier keyframe and its dependencies.
    # FFmpeg decodes that preroll but never presents packets flagged discard.
    packets = [p for p in m["packets"] if "D" not in p.get("flags", "")]
    if not all("pts" in p for p in packets):
        raise ValueError("This video needs presentation timestamps on each picture.")
    # Keep whole stream ticks until the origin has been subtracted. Subtracting
    # already rounded seconds can move a trimmed 60 Hz take one picture early.
    unit = float(Fraction(st["time_base"]))
    ticks = np.sort(np.array([int(p["pts"]) for p in packets], dtype=np.int64))
    if len(ticks) < 2 or unit <= 0 or np.any(np.diff(ticks) <= 0):
        raise ValueError("Need distinct ordered timestamps for at least two frames.")
    last = max(packets, key=lambda p: int(p["pts"]))
    tail = int(last.get("duration") or 0) or float(np.median(np.diff(ticks)))
    times = (ticks - ticks[0]) * unit
    result = ((w, h), times, float(times[-1] + tail * unit))
    return (*result, float(ticks[0] * unit)) if start else result


def read(path, size):
    """Stream in presentation order. Never store the full frame sequence."""
    w, h = size
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-threads",
        "2",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-an",
        "-filter_threads",
        "1",
        "-vf",
        f"scale={w}:{h}:flags=area,format=bgr24",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-",
    ]
    with sp.Popen(cmd, stdout=sp.PIPE) as p:
        try:
            while True:
                buf = p.stdout.read(w * h * 3)
                if not buf:
                    break
                if len(buf) != w * h * 3:
                    raise ValueError("Unexpected partial decoded frame.")
                yield np.frombuffer(buf, np.uint8).reshape((h, w, 3))
            if p.wait():
                raise RuntimeError("FFmpeg could not decode the full video.")
        finally:
            if p.poll() is None:
                p.kill()


def fit(cv, one, two):
    """Require tracked points spread over a substantial area in both dimensions."""
    a = cv.cvtColor(one, cv.COLOR_BGR2GRAY)
    b = cv.cvtColor(two, cv.COLOR_BGR2GRAY)
    h, w = a.shape
    x = cv.goodFeaturesToTrack(a, 160, 0.015, 8)
    if x is None or len(x) < 12:
        return None
    y, ok, error = cv.calcOpticalFlowPyrLK(
        a, b, x, None, winSize=(19, 19), maxLevel=2, criteria=(3, 14, 0.01)
    )
    valid = (ok[:, 0] > 0) & (error[:, 0] < 24)
    if valid.sum() < 10:
        return None
    corners = x[valid, 0]
    m, mask = cv.estimateAffinePartial2D(
        corners,
        y[valid, 0],
        method=cv.RANSAC,
        ransacReprojThreshold=2,
        maxIters=140,
        confidence=0.986,
        refineIters=7,
    )
    if m is None:
        return None
    kept = corners[mask[:, 0] > 0]
    if len(kept) < 0.47 * len(x):
        return None
    if (
        cv.contourArea(cv.convexHull(kept)) <= 0.13 * w * h
        or min(np.ptp(kept, axis=0) / (w, h)) <= 0.36
    ):
        return None
    ratio = math.hypot(*m[0, :2])
    if ratio <= 0:
        return None
    return round(ratio, 5)


def runs(samples):
    """A same-direction change over three or more tenths, excluding tiny drift."""
    result = []
    prev = start = 0
    for j in range(len(samples) + 1):
        s = samples[j]["ratio"] if j < len(samples) else None
        sign = 0 if s is None or abs(s - 1) <= 0.014 else (1 if s > 1 else -1)
        if sign != prev:
            if prev and j - start >= 3:
                factor = math.prod(x["ratio"] for x in samples[start:j])
                if abs(math.log(factor)) >= 0.073:
                    result.append(
                        {
                            "first": samples[start]["previous"],
                            "last": samples[j - 1]["frame"],
                            "ratio": round(factor, 3),
                        }
                    )
            prev, start = sign, j
    return result


def signature(image):
    """A rough union box for an isolated mark on a flat field, in preview pixels."""
    h, w = image.shape[:2]
    frame = image.astype(np.int16)
    band = max(1, round(min(h, w) * 0.04))
    rim = np.concatenate(
        [a.reshape(-1, 3) for a in (frame[:band], frame[-band:], frame[:, :band], frame[:, -band:])]
    )
    ground = np.median(rim, axis=0)
    if np.percentile(np.max(np.abs(rim - ground), axis=1), 95) > 14:
        return {"status": "complex background"}
    yy, xx = np.nonzero(np.max(np.abs(frame - ground), axis=2) > 28)
    if len(xx) < 8:
        return {"status": "no clear mark"}
    l, t, r, b = int(xx.min()), int(yy.min()), int(xx.max() + 1), int(yy.max() + 1)
    if min(l, t, w - r, h - b) < band:
        return {"status": "foreground touches outer margin"}
    return {
        "status": "inspect visible bounds",
        "box": [l, t, r, b],
        "coverage": round(len(xx) / (w * h), 5),
        "offset_percent": [round(50 * (l + r - w) / w, 2), round(50 * (t + b - h) / h, 2)],
    }


def compare(a, b):
    return float((np.max(np.abs(a.astype(np.int16) - b), axis=2) >= 22).mean())


def _nearest(times, t):
    j = int(np.searchsorted(times, t))
    if j == 0 or j == len(times):
        return min(j, len(times) - 1)
    return j - 1 if t - times[j - 1] <= times[j] - t else j


def study(path, tracking="auto"):
    path = Path(path).resolve(strict=True)
    (w, h), times, duration = metadata(path)
    cv = None
    if tracking != "off":
        try:
            import cv2 as cv

            cv.setNumThreads(1)
        except ImportError as err:
            if tracking == "on":
                raise RuntimeError(
                    "Install opencv-python-headless in the project for tracking."
                ) from err
    fac = 352 / max(w, h)
    size = tuple(max(2, round(v * fac)) for v in (w, h))
    wanted = {_nearest(times, t) for t in np.arange(0.1, duration - 0.01, 0.1)}
    samples = []
    last = first = None
    prev = 0
    changed = 0
    i = -1
    for i, pic in enumerate(read(path, size)):
        if i >= len(times):
            raise ValueError("More decoded pictures than presentation timestamps.")
        if last is None:
            first = pic
        elif compare(last, pic) > 0.001:
            changed = i
        last = pic
        if i and i in wanted:
            samples.append(
                {
                    "previous": prev,
                    "frame": i,
                    "time": round(float(times[i]), 6),
                    "area": round(compare(first, pic), 5),
                    "ratio": fit(cv, first, pic) if cv else None,
                }
            )
            first, prev = pic, i
    if i + 1 != len(times) or last is None:
        raise ValueError("Packet and picture counts differ. Inspect the source stream.")
    shared = runs(samples)
    turns = []
    for a, b in itertools.pairwise(shared):
        if times[b["first"]] - times[a["last"]] <= 1.5 and (a["ratio"] < 1) != (b["ratio"] < 1):
            turns.append([a["last"], b["first"]])
    shortlist = []
    for s in sorted(samples, key=lambda item: -item["area"]):
        j = s["frame"]
        if s["area"] < 0.015 or any(abs(times[j] - times[f]) < 0.6 for f in shortlist):
            continue
        shortlist.append(j)
        if len(shortlist) == 8:
            break
    travel = sum(float(times[m["last"]] - times[m["first"]]) for m in shared)
    return {
        "file": path.name,
        "frames": len(times),
        "seconds": round(duration, 6),
        "preview": size,
        "tracking": bool(cv),
        "tracked_fraction": round(sum(s["ratio"] is not None for s in samples) / len(samples), 4)
        if cv and samples
        else None,
        "scale_seconds": round(travel, 3) if cv else None,
        "scale_runs": shared if cv else None,
        "nearby_reversals": turns if cv else None,
        "changes": sorted(shortlist),
        "median_changed_fraction": round(float(np.median([s["area"] for s in samples])), 4)
        if samples
        else None,
        "last_detected_change": changed,
        "quiet_tail_seconds": round(duration - float(times[changed]), 3),
        "final_image": signature(last),
        "samples": samples,
    }


def _clip_audio(source, dest, first, duration):
    """Align the first output sample to the movie clock, including late track starts."""
    import wave

    streams = json.loads(sp.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
        "stream=index", "-of", "json", str(source),
    ]))
    if not streams.get("streams"):
        return None
    rate = 48000
    start, count = round(first * rate), round(duration * rate)
    if count <= 0:
        return None
    # Match the video clock even when an edit list places the first audio later.
    # first_pts trims earlier samples and inserts silence before a late track.
    raw = sp.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-copyts",
        "-i", str(source), "-vn", "-map", "0:a:0", "-filter_threads", "1",
        "-af", f"aresample={rate}:async=1:first_pts={start},atrim=end_sample={count}",
        "-ac", "2", "-ar", str(rate), "-f", "s16le", "-",
    ])
    raw = raw[:4 * count].ljust(4 * count, b"\x00")
    with wave.open(str(dest), "wb") as w:
        w.setparams((2, 2, rate, count, "NONE", "not compressed"))
        w.writeframes(raw)
    return np.frombuffer(raw, "<i2").astype(np.float32).reshape(-1, 2) / 32768


def _sample_path(times, offsets):
    """Pick the picture already on screen at each time. Retain the preceding image for comparison."""
    indices = np.searchsorted(times, offsets, side="right") - 1
    indices = np.clip(indices, 0, len(times) - 1)
    first, last = int(indices[0]), int(indices[-1])
    expected = list(range(first, last + 1))
    if np.unique(indices).tolist() != expected:
        raise ValueError("The pair would omit a presented frame.")
    return indices.tolist(), max(first - 1, 0), last


_PANELS = {"tl": (0, 0), "tr": (1, 0), "bl": (0, 1), "br": (1, 1)}
_TILE = 6


def _pair_frames(path, size, a, b, view="full", *, tiles=None):
    # Crop one panel after area reduction. Copy it so siblings are not retained.
    width, height = size
    scale = 1 if view == "full" else 2
    col, row = _PANELS.get(view, (0, 0))
    x0, y0 = col * width, row * height
    pictures = {}
    with contextlib.closing(read(path, (scale * width, scale * height))) as frames:
        for i, image in enumerate(itertools.islice(frames, a, b + 1), a):
            pictures[i] = image if scale == 1 else image[y0:y0 + height, x0:x0 + width].copy()
    if len(pictures) != b - a + 1:
        raise ValueError(f"Could not decode the selected pictures in {path.name}.")
    data = {}
    rows = np.arange(0, height, _TILE)
    columns = np.arange(0, width, _TILE)
    for i, img in pictures.items():
        center, area = None, None
        if i > a:
            delta = np.max(np.abs(img.astype(np.int16) - pictures[i - 1]), axis=2)
            mask = delta >= 22
            y, x = np.where(mask)
            area = round(len(x) / delta.size, 5)
            if len(x):
                center = [round((float(z.mean()) + .5) / wh, 4) for z, wh in zip((x, y), size)]
                # Count the actual pixels in each cell, including partial edge cells.
                # A local page can then change boxes without reading a file URL canvas.
                if tiles is not None:
                    bands = np.add.reduceat(mask, rows, axis=0, dtype=np.uint8)
                    counts = np.add.reduceat(bands, columns, axis=1, dtype=np.uint8)
                    tiles[str(i)] = base64.b64encode(counts.tobytes()).decode("ascii")
        data[i] = dict(area=area, center=center)
    return pictures, data


def _pair_boards(folder, images, rows, width, height):
    # Two columns of pairs, read left to right. Colored gutters never cover a picture.
    gutter, columns, per_sheet = 4, 2, 8
    stride, pair_w = height + 2 * gutter, (width + gutter) * 2 + gutter
    for i in range(0, len(rows), per_sheet):
        group = rows[i:i + per_sheet]
        canvas = np.full((math.ceil(len(group) / columns) * stride,
                          pair_w * columns, 3), (30, 28, 27), np.uint8)
        fn = f"frames-{i // per_sheet + 1:03d}.png"
        for j, row in enumerate(group):
            x, y = j % columns * pair_w, j // columns * stride
            if row["us"] == 0:
                canvas[y:y + stride, x:x + pair_w] = (87, 190, 251)
            row["sheet"] = fn
            for key, offset in (("a", 0), ("b", width + gutter)):
                item = row[key]
                frame = images[key][item["frame"]]
                h, w = frame.shape[:2]
                u = x + gutter + offset + (width - w) // 2
                v = y + gutter + (height - h) // 2
                canvas[v:v + h, u:u + w] = frame
                item["crop_xy"] = [u, v]
        sp.run([
            "ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "rawvideo",
            "-pix_fmt", "bgr24", "-s", f"{canvas.shape[1]}x{canvas.shape[0]}",
            "-i", "-", "-filter_threads", "1", "-frames:v", "1", "-c:v",
            "png", "-threads:v", "1", "-update", "1", str(folder / fn),
        ], input=canvas.tobytes(), check=True)


def pair(sources, frames, dest, before=.45, after=.75, sound=False, *, views=("full", "full")):
    """Hold two distinct instants together, with a common clock in microseconds.

    Local working material only. Source pictures are reduced. Sound is opt-in.
    """
    sources = [Path(p).resolve(strict=True) for p in sources]
    dest = Path(dest).resolve()
    if len(sources) != 2 or len(frames) != 2 or not all(p.is_file() for p in sources):
        raise ValueError("Choose exactly two local files and two frame numbers.")
    if dest.exists():
        raise FileExistsError("Choose a fresh output directory.")
    if not all(math.isfinite(v) and v >= 0 for v in (before, after)) or not after:
        raise ValueError("Use a nonnegative lead and a positive tail in seconds.")
    if (not isinstance(views, (tuple, list)) or len(views) != 2 or
            not all(v in ("full", *_PANELS) for v in views)):
        raise ValueError("Choose a view for each film from full, tl, tr, bl and br.")
    if before + after > 6:
        raise ValueError("Compare up to six seconds at a time.")
    lo, hi = -round(before * 1e6), round(after * 1e6)
    clocks, tracks, starts = {}, {}, {}
    for k, path, f, view in zip(("a", "b"), sources, frames, views):
        (w, h), pts, length, start = metadata(path, start=True)
        if type(f) is not int or not 0 <= f < len(pts):
            raise ValueError(f"Choose an anchor between 0 and {len(pts) - 1} in {path.name}.")
        t = np.rint(pts * 1e6).astype("int64")
        if np.any(np.diff(t) <= 0):
            raise ValueError("Timestamps are too close for this comparison.")
        times = t - t[f]
        starts[k] = start + float(pts[f])
        clocks[k] = times
        lo, hi = max(int(times[0]), lo), min(round(length * 1e6) - int(t[f]), hi)
        tracks[k] = dict(file=path.name, source=[w, h], view=view, frames=len(pts),
                         anchor=f, at=float(pts[f]), audio=None)
    if hi <= 0:
        raise ValueError("Choose a longer comparison interval.")
    events = {lo, 0}
    for clock in clocks.values():
        events.update(map(int, clock[(lo <= clock) & (clock < hi)]))
    # With six-decimal PTS, the same event can be rounded a microsecond apart.
    # Only combine adjacent instants when that loses no source picture.
    ticks = []
    for t in sorted(events):
        if ticks and 0 < t - ticks[-1] <= 2 and ticks[-1] not in (lo, 0) and t != 0:
            ticks[-1] = t
        else:
            ticks.append(t)
    rows = [dict(us=t) for t in ticks]
    images = {}
    # Use more detail for short excerpts. A portrait and landscape together
    # consume a square cell per picture in the comparison sheets.
    if len(rows) > 720:
        raise ValueError("Select a shorter interval. Compare up to 720 presentation steps.")
    for edge in (544, 512, 448, 384, 320, 256, 192):
        for track in tracks.values():
            source = track["source"]
            factor = min(edge / max(source), 1.0 if track["view"] == "full" else .5)
            track["preview"] = [max(2, round(z * factor)) for z in source]
        w, h = [max(track["preview"][j] for track in tracks.values()) for j in (0, 1)]
        if len(rows) * 2 * 3 * w * h <= 192 * 1024**2:
            break
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        out = Path(temp)
        for k, path in zip(("a", "b"), sources):
            track = tracks[k]
            pts = clocks[k]
            ids, a, b = _sample_path(pts, ticks)
            track["tiles"] = {}
            images[k], changes = _pair_frames(path, track["preview"], a, b, track["view"],
                                               tiles=track["tiles"])
            level = None
            if sound:
                target = out / (k + ".wav")
                level = _clip_audio(path, target, starts[k] + lo / 1e6, (hi - lo) / 1e6)
                if level is not None:
                    track["audio"] = target.name
            for j, (row, f) in enumerate(zip(rows, ids)):
                state = dict(frame=f, pts_us=int(pts[f]), **changes[f])
                state["held"] = bool(j and ids[j - 1] == f)
                if level is not None:
                    e = ticks[j + 1] if j + 1 < len(ticks) else hi
                    left, right = (round((q - lo) * .048) for q in (ticks[j], e))
                    peak = float(np.abs(level[left:right]).max(initial=0))
                    state["peak_dbfs"] = round(20 * math.log10(max(peak, 1e-8)), 2)
                row[k] = state
            assert ids[ticks.index(0)] == track["anchor"]
        _pair_boards(out, images, rows, w, h)
        info = dict(tracks=tracks, tile=_TILE, start_us=lo, stop_us=hi, anchor=ticks.index(0), steps=rows)
        code = json.dumps(info, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        template = (Path(__file__).resolve().parents[1] / "assets/pair.html").read_text(encoding="utf-8")
        if template.count("/*PAIR*/") != 1:
            raise ValueError("Check the installed pair template.")
        html = template.replace("/*PAIR*/", code.replace("<", r"\u003c"))
        (out / "index.html").write_bytes(html.encode())
        (out / "pair.json").write_bytes((json.dumps(info, indent=2) + "\n").encode())
        # Publish only a complete private directory. Never replace existing output.
        if dest.exists():
            raise FileExistsError(dest)
        out.rename(dest)
    return info


def _silent_sheet(dest, images, rows, side):
    # A neutral gutter is the only addition. Leave the picture untouched.
    h, w = images[rows[0]].shape[:2]
    canvas = np.full((side * (h + 3), side * (w + 3), 3), 32, "uint8")
    for slot, i in enumerate(rows):
        y, x = divmod(slot, side)
        x *= w + 3
        y *= h + 3
        canvas[y:y + h, x:x + w] = images[i]
    pic = np.ascontiguousarray(canvas[:-3, :-3])
    sp.run([
        "ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{pic.shape[1]}x{pic.shape[0]}", "-i", "-", "-filter_threads", "1",
        "-frames:v", "1", "-c:v", "png", "-threads:v", "1", "-update", "1", str(dest),
    ], input=pic.tobytes(), check=True)


def first_look(sources, dest):
    """Two private, uncaptioned sheets per movie. Sample by elapsed time, without an edit map."""
    if not sources:
        raise ValueError("Choose at least one local film.")
    dest = Path(dest).resolve()
    if dest.exists():
        raise ValueError("Choose a fresh folder for the first look.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    records = []
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        folder = Path(temp) / "sheets"
        folder.mkdir()
        for number, source in enumerate(sources, start=1):
            source = Path(source).resolve(strict=True)
            (w, h), times, duration = metadata(source)
            if not math.isfinite(duration) or duration <= times[-1]:
                raise ValueError("Check the movie length and timestamps.")
            size = tuple(max(2, round(v * 352 / max(w, h))) for v in (w, h))
            split = min(6.0, duration / 3)
            groups = []
            for part, side, a, b in (("open", 4, 0, split), ("rest", 5, split, duration)):
                # Sample the frame on screen at the midpoint of each equal time slot.
                # In a short or variable-rate edit a picture can span multiple slots.
                t = a + (np.arange(side * side) + .5) * ((b - a) / (side * side))
                picks = np.searchsorted(times, np.round(t, 6), side="right") - 1
                ids = np.clip(picks, 0, len(times) - 1).tolist()
                groups.append(dict(file=f"{number:02}-{part}.png", cols=side, frames=ids,
                                   seconds=[round(float(times[i]), 6) for i in ids]))
            keep = {i for group in groups for i in group["frames"]}
            images = {}
            n = 0
            for n, pic in enumerate(read(source, size), 1):
                if n - 1 in keep:
                    images[n - 1] = pic
            if n != len(times) or set(images) != keep:
                raise ValueError("Packet and picture counts differ. Inspect the source stream.")
            for group in groups:
                _silent_sheet(folder / group["file"], images, group["frames"], group["cols"])
            records.append(dict(number=number, frames=n, split=round(split, 6),
                                seconds=round(duration, 6), size=size, sheets=groups))
        (folder / "times.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
        folder.rename(dest)
    return records


# Captions contain only digits and a decimal point. A tiny bitmap keeps dense
# sheets usable on a headless machine without an installed font or extra package.
_DIGITS = (
    (14, 17, 17, 17, 17, 17, 14), (4, 12, 4, 4, 4, 4, 14),
    (14, 17, 1, 2, 4, 8, 31), (30, 1, 1, 14, 1, 1, 30),
    (2, 6, 10, 18, 31, 2, 2), (31, 16, 16, 30, 1, 1, 30),
    (6, 8, 16, 30, 17, 17, 14), (31, 1, 2, 4, 8, 8, 8),
    (14, 17, 17, 14, 17, 17, 14), (14, 17, 17, 15, 1, 2, 12),
    (0, 0, 0, 0, 0, 6, 6),
)
_PIXELS = (np.array(_DIGITS)[:, :, None] & np.array([16, 8, 4, 2, 1])) != 0


def _stamp(dst, text, bgr, right=False):
    x = dst.shape[1] - 7 * len(text) if right else 1
    for ch in text:
        dst[5:12, x:x + 5][_PIXELS[10 if ch == "." else int(ch)]] = bgr
        x += 7


def _preview_box(size, region):
    w, h = size
    l, t, r, b = [round(v * extent) for v, extent in zip(region, (w, h, w, h))]
    if l >= r or t >= b:
        raise ValueError("The region vanishes at preview resolution.")
    return l, t, r, b


class _Zones:
    """Compare motion under the reading area with motion around it.

    Keep two consecutive source pairs, independent of the contact sheet
    stride. The area metric uses the same channel threshold as pair.html.
    """
    def __init__(self, size, region):
        w, h = size
        self.box = _preview_box(size, region)
        l, t, r, b = self.box
        self.inner = (r - l) * (b - t)
        self.outer = w * h - self.inner
        self.inside, self.outside = [], []
        self.best = {}

    def add(self, before, now, frame):
        if before is None:
            self.inside.append(0.)
            self.outside.append(0. if self.outer else None)
            return
        l, t, r, b = self.box
        changed = np.any(np.abs(now.astype(np.int16) - before) >= 22, axis=2)
        n = np.count_nonzero(changed[t:b, l:r])
        inside = n / self.inner
        self.inside.append(round(inside, 6))
        if not self.outer:
            self.outside.append(None)
            return
        outside = (np.count_nonzero(changed) - n) / self.outer
        self.outside.append(round(outside, 6))
        diff = inside - outside
        key = "inside" if diff > 0 else "outside"
        if abs(diff) <= self.best.get(key, (0.,))[0]:
            return
        # The middle picture isolates what moved. The real pictures on
        # either side stay unmarked, including at the edge of the region.
        overlay = np.empty_like(now)
        overlay[:] = (43, 36, 27)
        overlay[t:b, l:r] = (63, 54, 46)
        overlay[changed] = (255, 180, 91)
        overlay[t:b, l:r][changed[t:b, l:r]] = (77, 188, 255)
        divider = np.full((len(now), 4, 3), (30, 28, 27), np.uint8)
        row = np.hstack((before, divider, overlay, divider, now))
        self.best[key] = (abs(diff), frame, row)

    def report(self, out, stem, times):
        frames, sheets = {}, []
        closeups = {}
        if self.best:
            w = next(iter(self.best.values()))[2].shape[1]
            h = next(iter(self.best.values()))[2].shape[0]
            board = _Contact(out, stem + "-zones", (w, h))
            # The first row shows a larger share moving inside, if present.
            board.columns, board.capacity = 1, 2
            for key in ("inside", "outside"):
                if key in self.best:
                    _, f, pic = self.best[key]
                    frames[key] = f
                    width = (pic.shape[1] - 8) // 3
                    left = (board.dx - pic.shape[1]) // 2
                    closeups[key] = [left, len(board.items) * board.dy, width + 4]
                    board.add(pic, f, times[f])
            board.flush()
            sheets = board.files
        return dict(box=list(self.box), threshold=22, inside=self.inside, outside=self.outside,
                    frames=frames, sheets=sheets, closeups=closeups)


def _ink_box(pic, band, polarity):
    """Measure simple isolated foreground, with no attempt to identify letters."""
    h, w = pic.shape[:2]
    l, t, r, b = _preview_box((w, h), band)
    crop = pic[t:b, l:r].astype(np.uint16)
    # Approximate Rec.709 luma from the decoded 8-bit BGR preview.
    y = (crop[:, :, 0] * 19 + crop[:, :, 1] * 183 + crop[:, :, 2] * 54) >> 8
    ys, xs = np.nonzero(y < 128 if polarity == "dark" else y >= 128)
    if not len(xs):
        return {"box": None}
    x0, x1 = l + int(xs.min()), l + int(xs.max()) + 1
    y0, y1 = t + int(ys.min()), t + int(ys.max()) + 1
    touches = x0 == l or x1 == r or y0 == t or y1 == b
    return {
        "box": [x0, y0, x1, y1],
        "touches_region": touches,
        "center_pct": [round((x0 + x1) * 50 / w, 3), round((y0 + y1) * 50 / h, 3)],
        "size_pct": [round((x1 - x0) * 100 / w, 3), round((y1 - y0) * 100 / h, 3)],
    }


class _Contact:
    """One bounded page for the regular samples and one for exceptions."""

    def __init__(self, path, name, size):
        self.path, self.name = path, name
        self.w, self.h = size
        self.dx, self.dy = max(136, self.w) + 4, self.h + 20
        self.columns = max(1, 1840 // self.dx)
        self.capacity = self.columns * max(1, 1310 // self.dy)
        self.items, self.files = [], []
        self.board = None

    def add(self, pic, number, t):
        k = len(self.items) % self.capacity
        if not k:
            self.files.append(f"{self.name}-{len(self.files) + 1:03}.png")
            self.board = np.full(
                (self.dy * (self.capacity // self.columns), self.dx * self.columns, 3),
                (30, 28, 27), np.uint8
            )
        col, row = k % self.columns, k // self.columns
        x, y = col * self.dx, row * self.dy
        left = x + (self.dx - self.w) // 2
        self.board[y:y + self.h, left:left + self.w] = pic
        caption = self.board[y + self.h:y + self.dy, x + 2:x + self.dx - 2]
        _stamp(caption, str(number), (241, 238, 233))
        _stamp(caption, f"{t:.3f}", (188, 180, 175), True)
        self.items.append(number)
        if k + 1 == self.capacity:
            self.flush()

    def flush(self):
        if self.board is None:
            return
        used = (len(self.items) - 1) % self.capacity + 1
        height = math.ceil(used / self.columns) * self.dy
        target = self.path / self.files[-1]
        sp.run([
            "ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "rawvideo",
            "-pix_fmt", "bgr24", "-s", f"{self.board.shape[1]}x{height}", "-i", "-",
            "-filter_threads", "1", "-frames:v", "1", "-c:v", "png", "-threads:v", "1",
            "-update", "1", str(target),
        ], input=self.board[:height].tobytes(), check=True)
        self.board = None


def _frame_change(a, b):
    return float(np.abs(a.astype(np.int16) - b).mean())


def _sequence(path, out, number, every, span, panel, region, ink):
    (w, h), times, seconds = metadata(path)
    a, b = span or (0, len(times))
    if not 0 <= a < b <= len(times):
        raise ValueError(f"Choose a nonempty interval in frames 0 through {len(times) - 1}.")
    split = 2 if panel else 1
    names = list(_PANELS) if panel == "all" else [panel or "full"]
    # A short run or a local measurement warrants the larger preview size.
    bound = 448 if region is not None or (span and b - a <= 160) else 192
    factor = min(bound / max(w, h), 1 / split)
    width, height = size = tuple(max(2, round(v * factor)) for v in (w, h))
    sheets = {}
    details, zones = {}, {}
    for key in names:
        stem = f"{number:02}-{key}"
        sheets[key] = (_Contact(out, stem, size), _Contact(out, stem + "-check", size))
        details[key] = {"motion": [], "ink": [], "isolated": []}
        if region is not None:
            zones[key] = _Zones(size, region)
    old, last, steps = {}, {}, {}
    n = 0
    with contextlib.closing(read(path, (split * width, split * height))) as frames:
        for i, image in enumerate(frames):
            if i >= len(times):
                raise ValueError("More decoded pictures than presentation timestamps.")
            if i < a:
                continue
            n += 1
            for key, (main, checks) in sheets.items():
                col, row = _PANELS.get(key, (0, 0))
                x, y = col * width, row * height
                pic = image[y:y + height, x:x + width]
                info = details[key]
                if (i - a) % every == 0:
                    main.add(pic, i, times[i])
                delta = _frame_change(last[key], pic) if i > a else 0
                info["motion"].append(round(delta, 3))
                if i > a + 1 and (i - 1 - a) % every:
                    # An isolated change can fall entirely between two samples.
                    swing = min(steps[key], delta)
                    if swing > 4 and swing > 1.3 * (_frame_change(old[key], pic) + .5):
                        checks.add(last[key], i - 1, times[i - 1])
                        info["isolated"].append(i - 1)
                if key in zones:
                    zones[key].add(last.get(key), pic, i)
                if ink:
                    info["ink"].append(_ink_box(pic, region, ink))
                old[key], last[key], steps[key] = last.get(key), pic, delta
            if span and i == b - 1:
                break
    if n != b - a:
        raise ValueError("Fewer decoded pictures than presentation timestamps.")
    for key, (main, checks) in sheets.items():
        if main.items[-1] != b - 1:
            checks.add(last[key], b - 1, times[b - 1])
        main.flush()
        checks.flush()
        if key in zones:
            details[key]["zones"] = zones[key].report(out, main.name, times)
        details[key].update(sheets=main.files, checks=checks.files, frames=main.items,
                            extra=checks.items, columns=main.columns, per_sheet=main.capacity,
                            cell=[main.dx, main.dy])
    return {
        "file": path.name, "source": [w, h], "frames": len(times), "seconds": seconds,
        "first": a, "stop": b, "every": every, "preview": size,
        "stop_time": round(float(times[b] if b < len(times) else seconds), 6),
        "times": np.round(times[a:b], 6).tolist(), "region": region, "polarity": ink,
        "views": details,
    }


def _sequence_page(records):
    """Reuse the contact sheets locally. Never inline file paths as markup."""
    asset = Path(__file__).resolve().parents[1] / "assets/sequence.html"
    code = json.dumps(records, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return asset.read_text("utf-8").replace('"__SEQUENCE__"', code.replace("<", r"\u003c"))


def sequence(sources, dest, every=2, *, span=None, panel=None, region=None, ink=None, html=False):
    """Contact sheets of whole sequences. Endpoints are zero-based, stop is exclusive."""
    if not sources or type(every) is not int or every < 1:
        raise ValueError("Give at least one local film and a positive integer stride.")
    if span is not None and (len(span) != 2 or not all(type(v) is int for v in span)):
        raise ValueError("Give two integer frame numbers for --span.")
    if panel is not None and panel not in (*_PANELS, "all"):
        raise ValueError("Choose tl, tr, bl, br or all for equal quarters.")
    if region is not None or ink is not None:
        if (ink not in (None, "light", "dark") or region is None or len(region) != 4
                or not all(0 <= v <= 1 for v in region)
                or region[0] >= region[2] or region[1] >= region[3]):
            raise ValueError("Use --region left top right bottom in 0..1. Optionally add --ink dark or light.")
    paths = [Path(p).resolve(strict=True) for p in sources]
    if not all(p.is_file() for p in paths):
        raise ValueError("Each input must be a local file.")
    dest = Path(dest).resolve()
    if dest.exists():
        raise FileExistsError("Choose a fresh output directory.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        out = Path(temp) / "sheets"
        out.mkdir()
        records = [_sequence(p, out, j, every, span, panel, region, ink)
                   for j, p in enumerate(paths, start=1)]
        with (out / "sequence.json").open("x", encoding="utf-8") as f:
            json.dump(records, f, allow_nan=False, indent=2)
            f.write("\n")
        if html:
            (out / "index.html").write_bytes(_sequence_page(records).encode("utf-8"))
        if dest.exists():
            raise FileExistsError(dest)
        out.rename(dest)
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movies", type=Path, nargs="+")
    parser.add_argument("--tracking", choices=("auto", "on", "off"), default="auto")
    parser.add_argument("--out", type=Path, help="Fresh output. Use a directory for --pair, --every or --first-look and JSON otherwise.")
    parser.add_argument("--pair", type=int, nargs=2, metavar=("A", "B"),
                        help="Align zero-based frames in two local films.")
    parser.add_argument("--views", nargs=2, choices=("full", *_PANELS), metavar=("A", "B"),
                        help="Use one panel on either side of --pair. Choose full, tl, tr, bl or br per film.")
    parser.add_argument("--before", type=float, help="Seconds before the pair, default 0.45.")
    parser.add_argument("--after", type=float, help="Seconds after the pair, default 0.75.")
    parser.add_argument("--sound", action="store_true", help="Include local audio excerpts in a pair.")
    parser.add_argument("--first-look", action="store_true",
                        help="Sample opening and remainder separately with no source labels.")
    parser.add_argument("--every", type=int, metavar="N",
                        help="Private numbered sheets in source order, every Nth picture.")
    parser.add_argument("--span", type=int, nargs=2, metavar=("FIRST", "STOP"),
                        help="Frame interval for --every. Stop is exclusive.")
    parser.add_argument("--panel", choices=("tl", "tr", "bl", "br", "all"),
                        help="Study one or all quarters of a four-up reel independently.")
    parser.add_argument("--region", type=float, nargs=4, metavar=("L", "T", "R", "B"),
                        help="Compare change inside and outside this box in fractions of the view.")
    parser.add_argument("--html", action="store_true",
                        help="Add an offline player to --every. Scrub or loop the sampled sheets.")
    parser.add_argument("--ink", choices=("dark", "light"),
                        help="Estimate isolated foreground at every position in --region.")
    args = parser.parse_args()
    if args.out and args.out.exists():
        parser.error("Choose an unused path for --out.")
    if args.views and not args.pair:
        parser.error("Use --views only with --pair.")
    if args.html and args.every is None:
        parser.error("Use --html with --every and --out.")
    if args.every is not None:
        if (not args.out or args.tracking != "auto" or args.pair or args.before is not None
                or args.after is not None or args.sound or args.first_look):
            parser.error("Use --every with --out and optional --span, --panel, --region, --ink or --html.")
        try:
            records = sequence(args.movies, args.out, args.every, span=args.span, panel=args.panel,
                               region=args.region, ink=args.ink, html=args.html)
        except (ValueError, RuntimeError, OSError, sp.CalledProcessError) as error:
            parser.error(str(error))
        for i, record in enumerate(records, 1):
            for view, layer in record["views"].items():
                print(i, view, len(layer["frames"]), "samples,", len(layer["extra"]), "checks")
        if args.html:
            print("Scrub the sampled pictures in", args.out / "index.html")
        print("Read the sheets and sequence.json together. Keep the excerpts private.")
        return
    if any(v is not None for v in (args.span, args.panel, args.region, args.ink)):
        parser.error("Use --every with --span, --panel, --region or --ink.")
    if args.first_look:
        if (not args.out or args.tracking != "auto" or args.pair or args.before is not None
                or args.after is not None or args.sound):
            parser.error("Use --first-look with local films and --out only.")
        try:
            records = first_look(args.movies, args.out)
        except (ValueError, RuntimeError, OSError, sp.CalledProcessError) as error:
            parser.error(str(error))
        print(len(records), "films. Review the numbered open sheets first. Keep both sets local.")
        return
    if args.pair:
        if len(args.movies) != 2 or not args.out or args.tracking != "auto":
            parser.error("Use --pair with two files, an output directory and no tracking option.")
        try:
            result = pair(args.movies, args.pair, args.out,
                          .45 if args.before is None else args.before,
                          .75 if args.after is None else args.after,
                          args.sound, views=args.views or ("full", "full"))
        except (ValueError, TypeError, RuntimeError, OSError, sp.CalledProcessError) as error:
            parser.error(str(error))
        print(len(result["steps"]), "steps. Keep these local excerpts private.", args.out / "index.html")
        return
    if args.before is not None or args.after is not None or args.sound:
        parser.error("Use --pair with --before, --after or --sound.")
    records = []
    for path in args.movies:
        record = study(path, args.tracking)
        records.append(record)
        print(record["file"], record["frames"], "frames,", record["seconds"], "seconds")
        print("Inspect nearby frames", record["changes"])
        if record["tracking"]:
            print("Broad scale changes", record["scale_runs"])
            print("Check direction changes", record["nearby_reversals"])
            print("Share of intervals tracked", record["tracked_fraction"])
        else:
            print("Tracking unavailable or disabled. Check camera moves manually.")
        print("Final image", record["final_image"], "in", record["preview"])
        print("Approximate quiet ending", record["quiet_tail_seconds"], "seconds")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as f:
            json.dump(records, f, indent=2, allow_nan=False)
            f.write("\n")


if __name__ == "__main__":
    main()
