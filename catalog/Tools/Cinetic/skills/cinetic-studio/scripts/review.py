"""Inspect a finished film with Python 3, FFmpeg and ffprobe. No project needed."""

import argparse
import json
import math
import re
import statistics
import subprocess
import sys
from fractions import Fraction
from pathlib import Path


def run(cmd):
    return subprocess.run(
        cmd, check=True, capture_output=True, text=True, encoding="utf8", errors="replace"
    )


def cadence(src, fps):
    # Packet order can differ from presentation order, especially with B-frames.
    raw = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "packet=pts_time",
            "-of",
            "json",
            str(src),
        ]
    ).stdout
    pts = sorted(float(p["pts_time"]) for p in json.loads(raw)["packets"] if "pts_time" in p)
    return [i for i in range(1, len(pts)) if abs((pts[i] - pts[i - 1]) * fps - 1) > 0.15]


def audio_curve(src, n, fps, offset=0, rate=48000):
    # Keep the original sample rate and unity gain on correlated channels.
    # FFmpeg's floating-point stereo fold can otherwise add 3 dB to center sounds.
    # The EBU meter measures true peak on the original channels separately.
    import array

    data = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "2",
            "-i",
            str(src),
            "-map",
            "0:a:0",
            "-filter_threads",
            "1",
            "-af",
            "aresample=ochl=mono:rematrix_maxval=1",
            "-ar",
            str(rate),
            "-f",
            "f32le",
            "-",
        ]
    )
    wave = array.array("f", data)
    if sys.byteorder == "big":
        wave.byteswap()

    def at(i):
        return max(0, round((i / fps - offset) * rate))

    def peak(i):
        seg = wave[at(i) : at(i + 1)]
        return 20 * math.log10(max(1e-5, max(seg, default=0), -min(seg, default=0)))

    return [peak(i) for i in range(n)]


def web_checks(video, audio, fps, offset):
    """Requirements of the optional H.264 / Rec.709 web master preset."""
    errors = []
    for stream, fields in [
        (
            video,
            {
                "codec_name": "h264",
                "pix_fmt": "yuv420p",
                "field_order": "progressive",
                "color_range": "tv",
                "color_primaries": "bt709",
                "color_space": "bt709",
                "color_transfer": "bt709",
                "sample_aspect_ratio": "1:1",
            },
        ),
        (audio, {"codec_name": "aac", "channels": 2, "sample_rate": "48000"}),
    ]:
        if not stream:
            continue
        for key, value in fields.items():
            if stream.get(key) != value:
                errors.append(
                    f"{stream.get('codec_type', 'Media').capitalize()} {key} is {stream.get(key, 'unspecified')}, expected {value}."
                )
    if audio and abs(offset) > 0.55 / fps:
        errors.append(f"Audio starts {1000 * offset:+.1f} ms from the first picture.")
    return errors


def color_headers(src, video):
    """Compare the first coded H.264 picture to the container. Return partial evidence
    if this FFmpeg lacks trace_headers or does not print individual tags.
    """
    if video.get("codec_name") != "h264":
        return {"coverage": "H.264 only"}, []
    fields = ("colour_primaries", "transfer_characteristics", "matrix_coefficients", "video_full_range_flag")
    coded, container = {}, {}
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "trace", "-threads", "1",
        "-i", str(Path(src).resolve()), "-map", "0:v:0", "-frames:v", "1",
        "-an", "-c:v", "copy", "-bsf:v", "trace_headers", "-f", "null", "-",
    ]
    # Read as a stream. Never store filenames or the rest of the media trace.
    with subprocess.Popen(
        command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace"
    ) as proc:
        for line in proc.stderr:
            if "trace_headers @" in line:
                hit = re.match(r"^\[trace_headers @ [^]]+\]\s+\d+\s+(\w+)\s+[01]+\s+=\s+(\d+)\s*$", line)
                if hit and hit[1] in fields:
                    coded.setdefault(hit[1], int(hit[2]))
            elif line.startswith("[mov,"):
                hit = re.search(r"\] (nclx|nclc): pri (\d+) trc (\d+) matrix (\d+)(?: full (\d+))?", line)
                if hit:
                    for key, raw in zip(fields, hit.groups()[1:]):
                        if raw is not None:
                            container.setdefault(key, int(raw))
        status = proc.wait()
    checks = {"container": container, "first_avc": coded}
    required = dict(zip(fields, (1, 1, 1, 0)))
    problems = []
    for side, tags in checks.items():
        wrong = [f"{k}={v}" for k, v in tags.items() if v != required[k]]
        if wrong:
            problems.append(f"Check {side} for limited Rec.709. Found {', '.join(wrong)}.")
    if status or set(coded) != set(fields) or set(container) != set(fields):
        checks["coverage"] = "Partial. Inspect any missing tags independently."
    return checks, problems


def color_only(src):
    """Run a fast test on a short picture export before committing to a render."""
    data = run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_streams", "-of", "json", str(src.resolve())])
    tracks = json.loads(data.stdout)["streams"]
    if len(tracks) != 1 or tracks[0].get("codec_name") != "h264":
        raise ValueError("Check a single H.264 video track.")
    checks, problems = color_headers(src, tracks[0])
    expected = dict(color_primaries="bt709", color_transfer="bt709", color_space="bt709", color_range="tv")
    checks["stream"] = {k: tracks[0].get(k) for k in expected}
    if checks["stream"] != expected:
        problems.append("The reported stream color tags do not specify limited Rec.709.")
    print(json.dumps({**checks, "errors": problems}, indent=2))
    return int(bool(problems))


def local_flash(a, b, c):
    # A small one-frame rectangle can be invisible in the whole-frame mean.
    # Require a 4x4 patch in which both neighbors agree and the middle stands out.
    vertical = [0] * 96
    length = 0
    for i, (before, mid, after) in enumerate(zip(a, b, c)):
        if abs(before - mid) > 15 and abs(before - after) < 9 and abs(mid - after) > 15:
            x = i % 96
            length = length + 1 if x else 1
            if length >= 4:
                vertical[x] += 1
                if vertical[x] >= 4:
                    return [round((x - 1) / 96, 3), round((i // 96 - 1) / 54, 3)]
                continue
        else:
            length = 0
        vertical[i % 96] = 0
    return None


def auto_targets(explicit, radius, flashes, jumps, events, irregular, alternating):
    """Keep requested frames and spend the remaining strips on unseen moments.

    The user might already be looking at the strongest cut or at a native detail.
    Look past it before applying each category's cap. Keep the report exhaustive.
    """
    selected = list(dict.fromkeys(explicit))
    for candidates, limit in (
        (flashes, 3),
        (jumps, 3),
        (events, 3),
        (irregular, 1),
        ((a for a, _ in alternating), 1),
    ):
        for frame in candidates:
            if all(abs(frame - other) > radius for other in selected):
                selected.append(frame)
                limit -= 1
                if limit == 0:
                    break
    return selected


def picture_sheets(src, out, n, ratio, targets, width, radius, *, native=None, edit=None):
    """Select all interesting frames in one decoding pass and tile without image dependencies."""
    import struct
    import tempfile
    import zlib
    from collections import defaultdict

    targets = sorted(set(targets))
    if any(not 0 <= f < n for f in targets):
        raise ValueError(f"Ask for frames in 0..{n - 1}.")
    shots = sorted({round(i * (n - 1) / 35) for i in range(36)})
    layout = []
    boxes = {}
    reading_rows, join_rows = {}, {}
    if native:
        full_w, full_h, points = native
        if full_w * full_h > 40_000_000:
            raise ValueError("Native detail exceeds the 40 MP frame limit.")
        width = min(full_w, width)
        h = min(full_h, max(2, round(width * 9 / 16)))
        for i, x, y in sorted(set(map(tuple, points))):
            if not (0 <= i < n and 0 <= x < full_w and 0 <= y < full_h):
                raise ValueError(f"Detail {i, x, y} outside {n} frames or {full_w}x{full_h}.")
            group = list(range(max(0, i - radius), min(n, i + radius + 1)))
            name = f"detail-{i:05}-{x}-{y}.png"
            boxes[name] = (
                min(max(0, x - width // 2), full_w - width),
                min(max(0, y - h // 2), full_h - h),
                x,
                y,
            )
            layout.append((name, group, min(5, len(group)), i))
    else:
        layout = [("overview.png", shots, min(6, len(shots)), None)]
        if edit:
            samples = [v["sample"] for v in edit["beats"]]
            for start in range(0, len(samples), 24):
                group = samples[start : start + 24]
                layout.append((f"edit-{start // 24 + 1:02}.png", group, min(4, len(group)), None))
            # A row spans the declared read, including the immediately adjacent
            # pictures. Keep duplicate frame references at the film boundaries.
            lines = edit.get("script", {}).get("lines", [])
            for start in range(0, len(lines), 5):
                group = []
                indices = list(range(start, min(start + 5, len(lines))))
                for index in indices:
                    a, z = lines[index]["first"], lines[index]["until"]
                    if not (0 <= a < z <= n):
                        raise ValueError(f"Invalid reading interval {a}..{z}.")
                    group.extend([max(0, a - 1), a, (a + z - 1) // 2, z - 1, min(n - 1, z)])
                name = f"words-{start // 5 + 1:02}.png"
                reading_rows[name] = indices
                layout.append((name, group, 5, None))
            # Hold the three consecutive contact frames together. Keep the
            # lead-in and follow-through even when they cross a beat boundary.
            joins = edit.get("joins", [])
            for start in range(0, len(joins), 4):
                group = []
                indices = list(range(start, min(start + 4, len(joins))))
                for index in indices:
                    j = joins[index]
                    a, h0, z = j["first"], j["contact"], j["last"]
                    group.extend([a, (a + h0) // 2, h0 - 1, h0, h0 + 1, (h0 + z + 1) // 2, z])
                name = f"join-{start // 4 + 1:02}.png"
                join_rows[name] = indices
                layout.append((name, group, 7, None))
        for i in targets:
            group = list(range(max(0, i - radius), min(n, i + radius + 1)))
            layout.append((f"strip-{i:05}.png", group, min(5, len(group)), i))
        h = max(2, 2 * round(width / ratio / 2))
    sheets = []
    needed = defaultdict(list)
    for name, frames, cols, center in layout:
        w = (width + 4) * cols
        height = (h + 4) * math.ceil(len(frames) / cols)
        if w * height > 52_000_000:
            raise ValueError("Reduce --width or --radius for this aspect ratio.")
        for slot, i in enumerate(frames):
            needed[i].append((name, slot, w, height))
        sheet = {"file": name, "cols": cols, "frames_in_reading_order": frames, "center": center}
        if name.startswith("edit-"):
            sheet["title"] = f"Edit · {name[5:-4]}"
        if name in reading_rows:
            indices = reading_rows[name]
            sheet["reading_rows"] = indices
            sheet["title"] = f"Words · {indices[0] + 1}–{indices[-1] + 1}"
        if name in join_rows:
            indices = join_rows[name]
            sheet["join_rows"] = indices
            sheet["title"] = f"Joins · {indices[0] + 1}–{indices[-1] + 1}"
        if native:
            left, top, x, y = boxes[name]
            sheet.update(
                crop_xywh=[left, top, width, h],
                point=[x, y],
                scan=name.replace("detail-", "scan-"),
                scan_rows_per_frame=6,
            )
        sheets.append(sheet)
    # Coalesce long consecutive selections, avoiding thousands of FFmpeg expressions.
    spans = []
    for f in sorted(needed):
        if not spans or spans[-1][1] + 1 < f:
            spans.append([f, f])
        else:
            spans[-1][1] = f
    expression = "+".join(f"between(n,{a},{b})" if a != b else f"eq(n,{a})" for a, b in spans)
    vf = f"select='{expression}',"
    if native:
        vf += "format=rgb24"
        input_w, input_h = full_w, full_h
    else:
        vf += f"scale={width}:{h}:flags=lanczos,setsar=1,format=rgb24"
        input_w, input_h = width, h

    def chunk(tag, data):
        return (
            struct.pack("!I", len(data))
            + tag
            + data
            + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    def write_png(name, w, height, pixels):
        hdr = struct.pack("!IIBBBBB", w, height, 8, 2, 0, 0, 0)
        data = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", hdr)
            + chunk(b"IDAT", zlib.compress(pixels, 2))
            + chunk(b"IEND", b"")
        )
        (out / name).write_bytes(data)

    # Stream to active sheets, flushing each on its last sample. Native detail
    # captures a fixed crop and one entire horizontal scanline through a chosen pixel.
    scans = {}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        spec = Path(tmp) / "proof.txt"
        spec.write_text(vf, encoding="utf8")
        filt = ["-vf", vf] if len(vf) < 16000 else ["-filter_script:v", str(spec)]
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-threads",
            "3",
            "-i",
            str(src),
            "-map",
            "0:v:0",
            "-filter_threads",
            "2",
            *filt,
            "-fps_mode",
            "passthrough",
            "-frames:v",
            str(len(needed)),
            "-pix_fmt",
            "rgb24",
            "-threads",
            "1",
            "-f",
            "rawvideo",
            "-",
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
        book = {s["file"]: s for s in sheets}
        # A long phrase can outlast the next phrase. The last slot in
        # reading order may be decoded before the rest of the sheet.
        remaining = {name: len(s["frames_in_reading_order"]) for name, s in book.items()}
        active = {}
        try:
            for i in sorted(needed):
                pic = proc.stdout.read(input_w * input_h * 3)
                if len(pic) != input_w * input_h * 3:
                    raise ValueError(f"Could not extract frame {i}.")
                for name, slot, w, height in needed[i]:
                    if name not in active:
                        if (
                            sum(map(len, active.values()))
                            + sum(map(len, scans.values()))
                            + w * height * 3
                            > 360_000_000
                        ):
                            raise ValueError("Request fewer overlapping strips or reduce --width.")
                        active[name] = bytearray((b"\x00" + b"\x67\x6a\x72" * w) * height)
                    dest = active[name]
                    sheet = book[name]
                    row, col = divmod(slot, sheet["cols"])
                    stride = w * 3 + 1
                    top = row * (h + 4) * stride + 1 + col * (width + 4) * 3
                    if i == sheet["center"]:
                        accent = b"\xff\xa6\x32" * (width + 4)
                        for j in range(h + 4):
                            k = top + j * stride
                            dest[k : k + len(accent)] = accent
                    a = b = 0
                    if native:
                        a, b, _, y0 = boxes[name]
                        pos = y0 * 3 * input_w
                        scans.setdefault(name, bytearray()).extend(
                            (b"\0" + pic[pos : pos + 3 * input_w]) * sheet["scan_rows_per_frame"]
                        )
                    for y in range(h):
                        k = top + (y + 2) * stride + 6
                        addr = ((y + b) * input_w + a) * 3
                        dest[k : k + 3 * width] = pic[addr : addr + 3 * width]
                    remaining[name] -= 1
                    if remaining[name] == 0:
                        write_png(name, w, height, active.pop(name))
                        if native:
                            write_png(
                                sheet["scan"],
                                input_w,
                                (slot + 1) * sheet["scan_rows_per_frame"],
                                scans.pop(name),
                            )
            if proc.wait() != 0 or any(remaining.values()):
                raise ValueError("Proof decode failed.")
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
            proc.wait()
    return sheets


def script_windows(beats, n, fps, questions):
    """Union editorial reads across cuts. Show how the script survives without pictures."""
    intervals, gaps, rows = [], [], []
    cursor = 0
    for b in beats:
        if "line" not in b:
            continue
        a, z = b["readable"], b["read_until"]
        if a > cursor:
            gaps.append([cursor, a])
        if intervals and a <= intervals[-1][1]:
            intervals[-1][1] = max(intervals[-1][1], z)
        else:
            intervals.append([a, z])
        cursor = max(cursor, z)
        words = len(b["line"].split())
        row = dict(frame=b["frame"], first=a, until=z, line=b["line"], words=words,
                   seconds=b["read_seconds"], role=b.get("role", ""))
        rows.append(row)
        if words > 1 and (z - a) * 4.5 < fps * words:
            questions.append([a, "Try this phrase on mute. Are any of its words already familiar?"])
    if cursor < n:
        gaps.append([cursor, n])
    total = sum(z - a for a, z in intervals)
    return {
        "lines": rows,
        "clear_intervals": intervals,
        "clear_frames": total,
        "clear_seconds": round(total / fps, 4),
        "gaps": gaps,
        "basis": "Author-marked editorial text. Overlapping clear frames count once.",
    }


def rehearse(plans, n, fps, *, names=None):
    """Compare visible language at one frame rate. Keep private paths out of the report."""
    if not 1 <= len(plans) <= 32:
        raise ValueError("Compare between one and 32 edit maps in a rehearsal.")
    labels = names or [p.stem if p.stem.lower() not in ("plan", "edit") else
                       p.parent.name or f"Film {i + 1}" for i, p in enumerate(plans)]
    if not len(labels) == len(plans) or any(not s.strip() or len(s.splitlines()) != 1 for s in labels):
        raise ValueError("Supply one short --name per plan, or leave all names out.")
    films, found = [], {}
    for i, (path, label) in enumerate(zip(plans, labels)):
        report = edit_plan(path, n, fps, launch=True)
        for row in report.get("script", {}).get("lines", []):
            phrase = re.findall(r"[^\W_]+", row["line"].casefold())
            if len(phrase) >= 3:
                found.setdefault(" ".join(phrase), []).append([i, row["first"]])
        films.append(dict(name=label.strip(), **report))
    shared = [dict(phrase=k, occurrences=v)
              for k, v in found.items() if len(set(j for j, _ in v)) > 1]
    return dict(
        fps=fps, frames=n, films=films, shared=shared,
        basis="Shared complete lines of at least three tokens, ignoring punctuation and case. "
              "Film numbers in occurrences start at zero. Compare concepts and movement yourself.",
    )


def script_page(data):
    """One local file. Treat every string from an edit map as untrusted text."""
    template = Path(__file__).resolve().parents[1] / "assets" / "script.html"
    raw = json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    text = template.read_text(encoding="utf-8")
    if text.count("/*SCRIPT_DATA*/") != 1:
        raise ValueError("Check the script rehearsal template.")
    return text.replace("/*SCRIPT_DATA*/", raw)


def write_script_page(data, out):
    if not any(f.get("script") for f in data["films"]):
        raise ValueError("Mark at least one visible line with line and readable to rehearse it.")
    target = out / "index.html"
    page = script_page(data)
    if target.is_symlink() or (target.exists() and
            "<!-- Cinetic script rehearsal -->" not in target.read_text(encoding="utf-8")[:180]):
        raise ValueError("Use a dedicated rehearsal directory. An unrelated index is already here.")
    out.mkdir(parents=True, exist_ok=True)
    target.write_text(page, encoding="utf-8")
    print("Script rehearsal", target, file=sys.stderr)


def choreography(beats, rows, n, fps, questions):
    """Optional focal subjects and contact frames, authored in the launch map.

    A subject is where to look. It can change while the same line reads.
    A join can start in a previous beat and end after this one. Its contact
    belongs to the named beat. All three of these specific frames are inclusive.
    """
    leads = ("type", "image", "ui", "object", "mark")
    joins, passages = [], []
    for i, (beat, row) in enumerate(zip(beats, rows)):
        f = beat["frame"]
        if "lead" in row:
            lead = row["lead"]
            if lead not in leads:
                raise ValueError(f"Choose a lead at {f} from {', '.join(leads)}.")
            beat["lead"] = lead
            if passages and passages[-1]["lead"] == lead and passages[-1]["stop"] == f:
                passages[-1]["stop"] = beat["stop"]
                passages[-1]["count"] += 1
            else:
                passages.append(dict(first=f, stop=beat["stop"], lead=lead, count=1))
        if "join" in row:
            join = row["join"]
            if (not isinstance(join, list) or len(join) != 3 or
                    not all(type(j) is int for j in join)):
                raise ValueError(f"Give join at {f} three frame numbers [first, contact, last].")
            a, h, z = join
            if not (0 <= a < h < z < n and f <= h < beat["stop"]):
                raise ValueError(f"Order the join within the movie. Put contact in [{f}, {beat['stop']}).")
            joins.append(dict(beat=i, first=a, contact=h, last=z, carry=beat["carry"],
                              motion=beat["motion"], label=beat["label"]))
            if not beat["carry"] and beat["kind"] not in ("copy", "effect"):
                questions.append([h, "What should the eye follow through this contact?"])
    for p in passages:
        p["seconds"] = round((p["stop"] - p["first"]) / fps, 4)
        if p["count"] < 3:
            continue
        if p["lead"] == "ui":
            questions.append([p["first"], "Is this a walkthrough? Could the result leave the interface?"])
        elif p["lead"] == "type":
            questions.append([p["first"], "Which of these lines changes the picture as it reads?"])
        elif p["lead"] == "object":
            questions.append([p["first"], "What idea does the object reveal with each change of view?"])
    return {**({"joins": joins} if joins else {}),
            **({"passages": passages} if passages else {})}


def join_motion(joins, change):
    """Locate picture accents, keeping the editor's contact unchanged.

    Mean absolute luma change is measured against the previous frame. It can
    peak on a cut or a background change. It says nothing about where to look.
    """
    for row in joins:
        a, h, z = row["first"], row["contact"], row["last"]
        peak = max(range(a + 1, z + 1), key=lambda k: change[k])
        row["peak_frame"] = peak if change[peak] > 0 else None
        row["peak_delta"] = round(change[peak], 4)
        row["contact_delta"] = round(change[h], 4)


def edit_plan(path, n, fps, *, launch=False):
    """Compare the editor's frame list with actual pictures. Never infer meaning from pixels."""
    if type(n) is not int or n <= 0 or not math.isfinite(fps) or fps <= 0:
        raise ValueError("Provide a positive frame count and rate.")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    kinds = ("product", "action", "result", "context", "effect", "copy", "brand")
    if not isinstance(data, list) or not data:
        raise ValueError("Provide a nonempty JSON array of edit beats.")
    if len(data) > 480:
        raise ValueError("Use up to 480 beats per edit review.")
    beats = []
    for row in data:
        if not isinstance(row, dict) or not {"frame", "kind", "label"}.issubset(row):
            raise ValueError("Each beat needs frame, kind and label.")
        f, k = row.get("frame"), row.get("kind")
        if type(f) is not int or f < 0 or f >= n or (beats and f <= beats[-1]["frame"]):
            raise ValueError("Beat frames must be increasing integers inside the movie.")
        if not beats and f != 0:
            raise ValueError("Start the edit map at frame zero.")
        if k not in kinds:
            raise ValueError(f"Unknown kind at frame {f}. Choose one of {', '.join(kinds)}.")
        label, feature = row.get("label"), row.get("feature", "")
        if not isinstance(label, str) or not label.strip() or not isinstance(feature, str):
            raise ValueError(f"Supply a visible label and optional feature name at frame {f}.")
        beat = {"frame": f, "kind": k, "label": label.strip(), "feature": feature.strip()}
        if launch:
            if "line" in row:
                if "readable" not in row:
                    raise ValueError(f"Mark the first readable frame for the line at {f}.")
                line = row["line"]
                if not isinstance(line, str) or not line.strip() or len(line.splitlines()) != 1:
                    raise ValueError(f"Supply one nonempty line of visible copy at frame {f}.")
                beat["line"] = line.strip()
            if "role" in row:
                role = row["role"]
                if "line" not in beat or not isinstance(role, str) or not role.strip():
                    raise ValueError(f"Give the on-screen line a short editorial role at {f}.")
                beat["role"] = role.strip()
            for field in ("carry", "motion"):
                value = row.get(field, "")
                if not isinstance(value, str):
                    raise ValueError(f"{field} at frame {f} needs a string.")
                beat[field] = value.strip()
        beats.append(beat)
    totals = dict.fromkeys(kinds, 0)
    window, gaps, questions = None, [], []
    seen = []
    for i, b in enumerate(beats):
        f, k = b["frame"], b["kind"]
        end = beats[i + 1]["frame"] if i + 1 < len(beats) else n
        sample = data[i].get("sample", (f + end - 1) // 2)
        if type(sample) is not int or not f <= sample < end:
            raise ValueError(f"Beat sample must be an integer from {f} through {end - 1}.")
        length = end - f
        b.update(stop=end, sample=sample, seconds=round(length / fps, 4))
        totals[k] += length
        if k in ("product", "action", "result"):
            if b["feature"] and b["feature"] not in seen:
                seen.append(b["feature"])
            if window is not None:
                gaps.append([window, f])
                window = None
        elif window is None:
            window = f
        if launch:
            if k in ("copy", "effect") and not b["carry"]:
                questions.append([f, "What visible detail links this beat to the next?"])
            if b["motion"].casefold() in {"push", "pull", "zoom"} and i:
                direction = beats[i - 1]["motion"].casefold()
                if direction in {"push", "pull", "zoom"}:
                    questions.append(
                        [f, "Try this join with a fixed camera. What does the lens add?"]
                    )
            if "read_until" in data[i] and "readable" not in data[i]:
                raise ValueError(f"Set readable before read_until at frame {f}.")
            if "readable" in data[i]:
                read = data[i]["readable"]
                if type(read) is not int or not f <= read < end:
                    raise ValueError(f"Place the first clear frame within [{f}, {end}).")
                until = data[i].get("read_until", end)
                if type(until) is not int or not read < until <= n:
                    raise ValueError(f"read_until must be a frame after {read}, at most {n}.")
                b.update(
                    readable=read, read_until=until, read_frames=until - read,
                    read_seconds=round((until - read) / fps, 4),
                )
                if k == "copy" and until - read < 0.35 * fps:
                    questions.append([read, "Do the words stay clear long enough to read?"])
            continue
        if k == "effect" and length > fps:
            questions.append([f, "Does this effect need a full second away from the task?"])
        if k == "copy":
            questions.append([f, "Could the viewer see this change happen in the product?"])
    if window is not None:
        gaps.append([window, n])
    if launch:
        last = beats[-1]
        if last["kind"] != "brand":
            questions.append([last["frame"], "Does the final frame identify the product?"])
        elif last.get("read_until", n) != n:
            questions.append([last["frame"], "Does the mark stay visible through the last frame?"])
        elif n - last.get("readable", last["frame"]) < fps:
            questions.append([last["frame"], "Check the settled mark and the last sound."])
    else:
        for a, end in gaps:
            if end - a > 2 * fps:
                questions.append([a, "What connects this stretch to the product?"])
    script = choreography(beats, data, n, fps, questions) if launch else {}
    if launch and any("line" in b for b in beats):
        script["script"] = script_windows(beats, n, fps, questions)
    return {
        **script,
        "basis": "Editor labels. Inspect the decoded samples against the intended actions.",
        "mode": "launch" if launch else "overview",
        "beats": beats,
        "features": seen,
        "frames_by_kind": totals,
        "product_frames": sum(totals[k] for k in ("product", "action", "result")),
        "away_intervals": gaps,
        "questions": sorted(questions),
    }


def marks(path, changes, curve, fps):
    import csv

    def optional(row, key):
        if row["evidence"] != "match" and row.get(key) in (None, ""):
            return None
        return float(row[key])

    if path.suffix.lower() == ".json":
        records = json.loads(path.read_text(encoding="utf-8-sig"))
    else:
        with path.open(encoding="utf-8-sig", newline="") as fp:
            records = list(csv.DictReader(fp))
    if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
        raise ValueError("Cues must be a JSON array or a CSV with a frame column.")
    result = []
    for row in records:
        if not re.fullmatch(r"[0-9]+", str(row.get("frame", "")).strip()):
            raise ValueError("Each cue needs a zero-based integer frame index.")
        i = int(row["frame"])
        if not 0 <= i < len(changes):
            raise ValueError(f"Cue {i} outside the movie.")
        a, b = max(0, i - round(0.075 * fps)), min(len(changes), i + round(0.075 * fps) + 1)
        item = {
            "frame": i,
            "action": str(row.get("action") or row.get("label") or ""),
            "largest_motion_offset": max(range(a, b), key=changes.__getitem__) - i,
        }
        if curve:
            peak = max(range(a, b), key=curve.__getitem__)
            item.update(
                peak_offset=peak - i, peak_dbfs=round(curve[peak], 1), at_dbfs=round(curve[i], 1)
            )
        if row.get("evidence") in ("match", "weak", "ambiguous"):
            try:
                delay = optional(row, "delay_ms")
                similarity = optional(row, "correlation")
            except (TypeError, ValueError, KeyError) as err:
                raise ValueError("Matched cues require delay_ms and correlation.") from err
            if (delay is not None and not math.isfinite(delay)) or (
                similarity is not None and not -1 <= similarity <= 1
            ):
                raise ValueError("Check cue match values.")
            item.update(evidence=row["evidence"], delay_ms=delay, correlation=similarity)
        result.append(item)
    return result


def cadence_windows(changes, fps):
    """Locate sustained repeated pictures during motion, including fractional pulldown.
    Distinguish near-identical, clearly moving and uncertain pairs. Require several
    complete cycles. Leave deliberate holds, stop motion and repeats to the editor.
    """
    trace = "".join("0" if v < 0.065 else "1" if v > 0.55 else "?" for v in changes)
    matches = []
    # Distinct pictures over presentation frames. At 60 Hz these include
    # 30, 20, 15, 12, 24 (2:3), 25 (2:2:3:2:3), and 50 fps.
    for distinct, period in ((1, 2), (1, 3), (1, 4), (1, 5), (2, 5), (5, 12), (5, 6)):
        pattern = "".join(
            str(((i + 1) * distinct) // period - (i * distinct) // period) for i in range(period)
        )
        window = max(3 * period, round(fps * (0.2 if distinct == 1 else 0.36)))
        repeated = pattern * (window // period + 2)
        phases = {repeated[j : j + window] for j in range(period)}
        valid = [trace[i : i + window] in phases for i in range(len(trace) - window + 1)]
        matches.extend([max(0, i - 1), j + window - 1] for i, j in runs(valid, 1))
    merged = []
    for a, b in sorted(matches):
        if merged and a <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def runs(yes, minimum):
    result, start = [], None
    for i, v in enumerate(yes + [False]):
        if v and start is None:
            start = i
        if not v and start is not None:
            if i - start >= minimum:
                result.append([start, i - 1])
            start = None
    return result


def player(src, out, report, change, peaks):
    import os
    from urllib.parse import quote

    template = Path(__file__).resolve().parents[1] / "assets" / "review.html"
    try:
        path = quote(Path(os.path.relpath(src.resolve(), out.resolve())).as_posix(), safe="/")
    except ValueError:
        path = src.resolve().as_uri()  # Different Windows volumes.
    data = {
        "movie": path,
        "report": report,
        "change": [round(x, 4) for x in change],
        "audio": [round(v, 1) for v in peaks],
    }
    # Never allow a filename or cue label to terminate the script tag.
    raw = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")
    page = template.read_text(encoding="utf8").replace("/*REVIEW_DATA*/", raw, 1)
    (out / "index.html").write_text(page, encoding="utf8")


def inspect(src, out, args):
    data = json.loads(
        run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(src)]).stdout
    )
    vids = [s for s in data["streams"] if s["codec_type"] == "video"]
    audio = [s for s in data["streams"] if s["codec_type"] == "audio"]
    if not vids:
        raise ValueError("No video stream.")
    video = vids[0]
    try:
        fps = float(Fraction(video["avg_frame_rate"]))
    except (KeyError, ZeroDivisionError, ValueError):
        fps = float(Fraction(video["r_frame_rate"]))
    if fps <= 0:
        raise ValueError("Invalid playback rate.")
    ratio = video["width"] / video["height"]
    # Grey proxy. Mean absolute frame delta and range are signals to inspect, never a taste score.
    size = 96 * 54
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-threads",
            "3",
            "-filter_threads",
            "2",
            "-i",
            str(src),
            "-map",
            "0:v:0",
            "-vf",
            "scale=96:54:flags=area,format=gray",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "gray",
            "-threads",
            "1",
            "-f",
            "rawvideo",
            "-",
        ],
        stdout=subprocess.PIPE,
    )
    prior, prev, change, solid, levels, flashes = None, None, [], [], [], {}
    while True:
        px = proc.stdout.read(size)
        if not px:
            break
        if len(px) != size:
            raise ValueError("Incomplete frame in decoder.")
        change.append(0 if prev is None else sum(abs(a - b) for a, b in zip(px, prev)) / size)
        solid.append(max(px) - min(px) < 9)
        levels.append(round(sum(px) / size, 1))
        if prior is not None:
            xy = local_flash(prior, prev, px)
            if xy:
                flashes[len(change) - 2] = xy
        prior, prev = prev, px
    if proc.wait() != 0 or not change:
        raise ValueError("Frame decode failed.")
    n = len(change)
    irregular = cadence(src, fps)
    alternating = cadence_windows(change, fps)
    jumps = []
    for i in range(3, n - 3):
        others = statistics.median(change[i - 3 : i] + change[i + 1 : i + 4])
        if change[i] > max(2.1, 4.5 * others):
            jumps.append(i)
    longest = sorted(
        runs([x < 0.075 for x in change], max(3, round(fps * 0.26))), key=lambda x: x[0] - x[1]
    )
    spikes = sorted(range(1, n), key=lambda j: -change[j])
    events = []
    for j in spikes:
        if all(abs(j - k) > 0.68 * fps for k in events):
            events.append(j)
        if len(events) >= 8:
            break
    issues = []
    offset = (
        (float(audio[0].get("start_time", 0)) - float(video.get("start_time", 0))) if audio else 0
    )
    if args.web:
        issues += web_checks(video, audio[0] if audio else None, fps, offset)
    if irregular and (args.fps or args.web):
        issues.append("Irregular presentation timestamps for a constant frame rate export.")
    if args.size and args.size.lower() != f"{video['width']}x{video['height']}":
        issues.append("Unexpected picture dimensions.")
    if args.minimum is not None and n / (args.fps or fps) + 1e-6 < args.minimum:
        issues.append("The movie is shorter than requested.")
    if args.seconds is not None and n != round(args.seconds * (args.fps or fps)):
        issues.append("Wrong number of frames for the requested running time.")
    if args.fps and abs(fps - args.fps) > 0.001:
        issues.append("Unexpected frame rate.")
    if not audio and not args.silent:
        issues.append("No audio stream. Use --silent for intentional silence.")
    if args.strict_cadence and alternating:
        issues.append("Repeated frames suggest a lower frame rate in motion.")
    report = {
        "file": src.name,
        "video_codec": video["codec_name"],
        "fps": fps,
        "frames": n,
        "pixel_format": video.get("pix_fmt"),
        "colorspace": video.get("color_space"),
        "seconds": n / fps,
        "dimensions": [video["width"], video["height"]],
        "signal": {
            k: video.get(k)
            for k in (
                "color_primaries",
                "color_transfer",
                "color_space",
                "color_range",
                "sample_aspect_ratio",
                "field_order",
            )
        },
        "inspect": {
            "irregular_timestamps": irregular[:24],
            "possible_doubled_frames": alternating[:16],
            "local_flashes_xy": dict(list(flashes.items())[:24]),
            "low_motion_runs": longest[:16],
            "near_solid_runs": runs(solid, 1),
            "isolated_spikes": jumps,
            "largest_changes": events,
        },
        "errors": issues,
    }
    if args.web and len(vids) == 1:
        report["headers"], conflicts = color_headers(src, video)
        issues.extend(conflicts)
    if audio:
        au = audio[0]
        msg = run(
            [
                "ffmpeg",
                "-hide_banner",
                "-nostats",
                "-xerror",
                "-i",
                str(src),
                "-map",
                "0:a:0",
                "-af",
                "ebur128=peak=true",
                "-f",
                "null",
                "-",
            ]
        ).stderr.split("Summary:")[-1]
        lufs = re.search(r"I:\s+([-\d.]+)\s+LUFS", msg)
        peak = re.search(r"Peak:\s+([-\d.]+)\s+dBFS", msg)
        report["audio"] = {
            "codec": au.get("codec_name"),
            "channels": au["channels"],
            "rate": au.get("sample_rate"),
            "duration": au.get("duration"),
            "offset_ms": round(offset * 1000, 3),
            "integrated_lufs": float(lufs[1]) if lufs else None,
            "true_peak_dbtp": float(peak[1]) if peak else None,
        }
        if not args.silent and (not lufs or not peak or float(lufs[1]) < -57):
            issues.append("Silent or unmeasurable audio.")
        if peak and float(peak[1]) > args.max_peak:
            issues.append(f"Decoded audio exceeds {args.max_peak:g} dBTP.")
        if "duration" in au and abs(float(au["duration"]) - n / fps) > max(0.08, 1 / fps):
            issues.append("Audio and picture differ in duration.")
    out.mkdir(parents=True, exist_ok=True)
    values = audio_curve(src, n, fps, offset, int(au.get("sample_rate") or 48000)) if audio else []
    curve = [f"{db:.2f}" for db in values] if audio else [""] * n
    if args.cues:
        report["contacts"] = marks(args.cues, change, values, fps)
    if getattr(args, "edit", None):
        report["edit"] = edit_plan(args.edit, n, fps, launch=getattr(args, "launch", False))
        join_motion(report["edit"].get("joins", []), change)
    (out / "delta.csv").write_text(
        "frame,seconds,delta,luma,mono_peak_dbfs\n"
        + "".join(
            f"{i},{i / fps:.6f},{x:.5f},{levels[i]},{curve[i]}\n" for i, x in enumerate(change)
        ),
        encoding="utf8",
    )
    targets = [round(i * fps) for i in args.at] + args.frame + [d[0] for d in args.detail]
    if args.auto:
        targets = auto_targets(targets, args.radius, flashes, jumps, events, irregular, alternating)
    sheets = picture_sheets(
        src, out, n, ratio, targets, args.width, args.radius, edit=report.get("edit")
    )
    if args.detail:
        sheets.extend(
            picture_sheets(
                src,
                out,
                n,
                ratio,
                [],
                args.width,
                args.radius,
                native=(video["width"], video["height"], args.detail),
            )
        )
    report["sheets"] = sheets
    if args.html:
        player(src, out, report, change, values)
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(
        json.dumps(
            {k: v for k, v in report.items() if k not in ("sheets", "contacts", "edit")}, indent=2
        )
    )
    if "edit" in report:
        m = report["edit"]
        print(
            "Editor marked",
            round(m["product_frames"] / fps, 2),
            "seconds of product, action or result.",
            len(m["features"]),
            "named features.",
            len(m["questions"]),
            "review questions.",
        )
    print(
        "Inspect",
        out / "overview.png",
        "and",
        len(sheets) - 1,
        "other sheet(s). Indices are in report.json.",
    )
    return int(bool(issues))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("movie", type=Path, nargs="?")
    p.add_argument(
        "--plan", type=Path, action="append", metavar="EDIT_JSON",
        help="Inspect an edit before rendering. Repeat to compare scripts. Add --fps and --seconds.",
    )
    p.add_argument(
        "--name", action="append", help="Optional display title per --plan, in the same order.",
    )
    p.add_argument(
        "--out", type=Path, help="Dedicated proof folder. Existing sheets here will be refreshed."
    )
    p.add_argument(
        "--color-only", action="store_true",
        help="Only probe Rec.709 tags on a short H.264 proof, without writing files.",
    )
    p.add_argument("--fps", type=float)
    p.add_argument("--seconds", type=float)
    p.add_argument("--minimum", type=float, help="Minimum length in seconds.")
    p.add_argument("--size", help="Expected dimensions e.g. 1920x1080")
    p.add_argument(
        "--web",
        action="store_true",
        help="Check progressive H.264 yuv420p 709 tags, square pixels, stereo AAC 48 kHz and stream alignment.",
    )
    p.add_argument(
        "--strict-cadence",
        action="store_true",
        help="Fail on a repeated picture rhythm during motion.",
    )
    p.add_argument("--max-peak", type=float, default=0, help="Maximum decoded dBTP. Default 0.")
    p.add_argument(
        "--launch",
        action="store_true",
        help="Review launch copy, motion, carry, lead and joins marked in the edit map.",
    )
    p.add_argument(
        "--edit",
        type=Path,
        help="JSON array of beat starts with frame, kind, label and optional sample and feature.",
    )
    p.add_argument(
        "--cues",
        type=Path,
        help="JSON array or CSV with zero-based frame and action. Compare each contact to nearby peaks.",
    )
    p.add_argument(
        "--html", action="store_true", help="Also build an interactive local review page."
    )
    p.add_argument("--silent", action="store_true")
    p.add_argument(
        "--auto", action="store_true", help="Also inspect isolated spikes and strongest changes."
    )
    p.add_argument("--at", type=float, nargs="+", default=[], help="Seconds to inspect.")
    p.add_argument("--frame", type=int, nargs="+", default=[], help="Exact zero-based frames.")
    p.add_argument(
        "--detail",
        type=int,
        nargs=3,
        action="append",
        default=[],
        metavar=("FRAME", "X", "Y"),
        help="Native-resolution crop at pixel X Y, plus a scanline through the same point over time. Repeatable.",
    )
    p.add_argument("--radius", type=int, default=7)
    p.add_argument("--width", type=int, default=288)
    args = p.parse_args()
    if args.name and not args.plan:
        p.error("Use --name with --plan.")
    if args.plan:
        if args.movie or args.fps is None or args.seconds is None:
            p.error("Use --plan EDIT_JSON --fps RATE --seconds LENGTH without a movie.")
        if any(s.split("=", 1)[0] not in ("--fps", "--plan", "--name", "--seconds", "--out", "--html")
               for s in sys.argv[1:] if s.startswith("--")):
            p.error("Use --plan with --fps, --seconds and optionally --name, --html and --out.")
        if args.out and not args.html:
            p.error("Use --html with --out to write a rehearsal.")
    elif not args.movie:
        p.error("Supply a movie or --plan EDIT_JSON --fps RATE --seconds LENGTH.")
    if args.launch and not args.edit:
        p.error("Supply --edit with --launch.")
    if args.radius < 0 or args.width < 32:
        p.error("Use a nonnegative radius and width >= 32.")
    if any(
        v is not None and (not math.isfinite(v) or v <= 0)
        for v in (args.minimum, args.fps, args.seconds)
    ):
        p.error("Positive duration and frame rate required.")
    try:
        if args.plan:
            positions = args.fps * args.seconds
            if not math.isfinite(positions) or positions < 0.5:
                p.error("Choose a finite duration of at least one frame.")
            count = round(positions)
            series = rehearse(args.plan, count, args.fps, names=args.name)
            if args.html:
                write_script_page(series, args.out or args.plan[0].with_suffix(".script"))
            if len(args.plan) == 1 and not args.name:
                print(json.dumps({k: v for k, v in series["films"][0].items() if k != "name"}, indent=2))
            else:
                print(json.dumps(series, indent=2))
            sys.exit(0)
        if args.color_only:
            if len(sys.argv) != 3:
                p.error("Use --color-only by itself with the movie path.")
            sys.exit(color_only(args.movie))
        sys.exit(inspect(args.movie, args.out or args.movie.with_suffix(".review"), args))
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    except subprocess.CalledProcessError as e:
        sys.exit(e.stderr or str(e))
