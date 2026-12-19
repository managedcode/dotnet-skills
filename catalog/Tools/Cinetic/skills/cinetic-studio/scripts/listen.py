"""Listen to alternatives at equal loudness, or mark passages in existing films.

Private comparison copies contain the selected recordings. Never redistribute a
listening room without checking the terms for each track and image.
"""

import argparse
import json
import math
import os
import re
import shutil
import subprocess as sp
import tempfile
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np

RATE = 48000
TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "listen.html"
FF = ["ffmpeg", "-nostdin", "-v", "error", "-filter_threads", "1", "-threads", "1",
      "-protocol_whitelist", "file,pipe"]
MONITOR = "pan=stereo|c0=.5*c0+.5*c1|c1=.5*c0+.5*c1,highpass=f=280,lowpass=f=6400"


def info(file):
    if not file.is_file():
        raise ValueError(f"{file.name} must be a local media file.")
    cmd = ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe", "-show_streams", "-show_format", "-of", "json", str(file)]
    meta = json.loads(sp.check_output(cmd))
    streams = meta["streams"]
    v = next((s for s in streams if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in streams if s["codec_type"] == "audio"), None)
    # A standalone MP3 often starts at the encoder's delay (e.g. 1105
    # samples) even when its decoded PCM starts at zero. There is no other
    # clock to align in a single audio stream.
    for s in (v, a):
        if v and s and abs(float(s.get("start_time", 0))) > 0.003:
            raise ValueError(f"{file.name} must start at zero. Align the timeline before review.")
    if not (a or v):
        raise ValueError("No audio or picture.")
    field = (v or a).get("duration", meta["format"].get("duration", 0))
    duration = float(field)
    if not 0.4 <= duration <= 300:
        raise ValueError("Use a local clip between 400 ms and five minutes.")
    if a and a["channels"] not in (1, 2):
        raise ValueError("Prepare a stereo downmix of multichannel audio first.")
    if a and v and abs(float(a.get("duration", duration)) - duration) > 0.06:
        raise ValueError("Align the audio and video ends first.")
    return v, a, duration


def rate(v):
    try:
        n = float(Fraction(v["avg_frame_rate"]))
    except (ValueError, KeyError, ZeroDivisionError) as err:
        raise ValueError("Cannot determine the picture rate.") from err
    if not 1 <= n <= 240:
        raise ValueError("Use a constant frame rate from 1 to 240 fps.")
    return n


def check_picture(file, v, fps, duration):
    """Reject variable pacing before assigning the same cues to every copy."""
    cmd = ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
           "-select_streams", str(v["index"]), "-show_entries", "packet=pts_time",
           "-of", "json", str(file)]
    packets = json.loads(sp.check_output(cmd))["packets"]
    try:
        times = sorted(float(p["pts_time"]) for p in packets)
    except (ValueError, KeyError) as err:
        raise ValueError("The picture needs presentation timestamps.") from err
    if len(times) != round(duration * fps) or any(
        abs(t - i / fps) > .0011 for i, t in enumerate(times)
    ):
        raise ValueError("Use a picture starting at zero with a constant frame rate and no frame gaps.")


def meter(file, chain="anull"):
    """Read the EBU summary after the same filter graph used for audition."""
    cmd = FF + [
        "-v", "info", "-nostats", "-i", str(file), "-map", "0:a:0", "-vn",
        "-af", chain + ",ebur128=peak=true:framelog=verbose", "-f", "null", "-",
    ]
    text = sp.run(cmd, check=True, stderr=sp.PIPE).stderr.decode("utf8", "replace")
    summary = text.rsplit("Summary:", 1)[-1]
    loud = re.search(r"I:\s*(-?\d+\.?\d*)\s+LUFS", summary)
    peak = re.search(r"Peak:\s*(-?\d+\.?\d*)\s+dBFS", summary)
    if not (loud and peak) or float(loud[1]) <= -60:
        raise ValueError(f"No usable signal in {file.name}. Listen for fold-down cancellation.")
    return {"lufs": float(loud[1]), "peak": float(peak[1])}


def trace(file, duration, channels):
    """Waveform and spectral balance. RMS and peak here are not loudness or dBTP."""
    data = sp.check_output(FF + [
        "-i", str(file), "-t", str(duration), "-map", "0:a:0", "-vn", "-ar", str(RATE),
        "-ac", str(channels), "-f", "f32le", "-",
    ])
    x = np.frombuffer(data, "<f4").reshape(-1, channels)
    if abs(len(x) / RATE - duration) > 0.06 or not np.isfinite(x).all():
        raise ValueError("Check duration, timestamp gaps and invalid samples.")
    # Compare mono power to average channel power in steps of 100 ms. Silence
    # and very low-level tails would otherwise generate misleading warnings.
    block = RATE // 10
    sections = x[: len(x) // block * block].reshape(-1, block, channels)
    stereo = (sections ** 2).mean((1, 2))
    mono = (sections.mean(2) ** 2).mean(1)
    loss = 10 * np.log10((stereo + 1e-16) / (mono + 1e-16))
    eligible = np.where(stereo > max(1e-6, stereo.max() * 0.001), loss, 0)
    pos = int(np.argmax(eligible))
    fold = {"at": pos / 10, "db": round(float(eligible[pos]), 2)}
    # Hann windows with 50% overlap, pooled on a uniform grid. Use both
    # channels for the spectrum, including panned or decorrelated material.
    bins = max(120, min(2048, round(duration * 48)))
    hop = math.ceil(len(x) / bins)
    centers = ((np.arange(bins) + .5) * len(x) / bins).astype(int)
    x = np.pad(x, ((hop, hop), (0, 0)))
    window = np.hanning(hop * 2).astype("f")
    hz = np.fft.rfftfreq(len(window), 1 / RATE)
    signals = np.lib.stride_tricks.sliding_window_view(x, len(window), axis=0)
    peak, bas, air = [], [], []
    for group in range(0, bins, 64):
        slab = signals[centers[group : group + 64]]
        peaks = np.max(np.abs(slab), axis=(1, 2))
        spec = (np.abs(np.fft.rfft(slab * window)) ** 2).mean(1)
        total = spec.sum(1) + 1e-12
        peak.extend(np.clip(1 + 20 * np.log10(peaks + 1e-8) / 58, 0, 1))
        bas.extend(spec[:, hz < 180].sum(1) / total)
        air.extend(spec[:, hz >= 2500].sum(1) / total)
    bars = np.stack((peak, bas, air), axis=-1)
    return (np.clip(bars, 0, 1) * 255).round().astype("uint8").tolist(), fold


def cues(points, fps, duration):
    """Accept an edit's existing zero-based frame / action records."""
    result = []
    for p in points:
        f, label = p.get("frame"), str(p.get("action") or "").strip()
        if type(f) is not int or f < 0 or f >= round(duration * fps) or not label:
            raise ValueError("Use a zero-based frame inside the cut and an action for each cue.")
        before, after = float(p.get("before", 1.4)), float(p.get("after", 2.4))
        if not (0 <= before <= 300 and 0 < after <= 300):
            raise ValueError("Give each cue a valid window in seconds.")
        at = f / fps
        result.append(dict(
            frame=f, action=label, note=str(p.get("note", "")), at=at,
            start=max(0, at - before), end=min(duration, at + after),
        ))
    return sorted(result, key=lambda a: a["frame"])


def local(file, folder):
    rel = os.path.relpath(Path(file).resolve(strict=True), Path(folder).resolve())
    return quote(Path(rel).as_posix(), safe="/")


def track(file, folder, name, key, points=(), fps=60):
    file = Path(file).resolve(strict=True)
    v, a, seconds = info(file)
    if not a:
        raise ValueError("Listen requires a film with audio or a recording.")
    fps = rate(v) if v else fps
    if v:
        check_picture(file, v, fps, seconds)
    if not 1 <= fps <= 240:
        raise ValueError("Use a frame rate from 1 to 240 fps.")
    wave, fold = trace(file, seconds, a["channels"])
    return dict(
        id=key, src=local(file, folder), title=name, picture=bool(v), fps=fps, seconds=seconds,
        cues=cues(points, fps, seconds), wave=wave, fold=fold, **meter(file)
    )


def effects(picture, stem, output, folder, credit=""):
    """Pair a post-fader effects stem with the unmodified picture. No gain change.

    Return the optional effects field for a guide track. Supply an unused MP4
    path on the same drive as the listening room. Both must stay private.
    """
    picture, stem = [Path(p).resolve(strict=True) for p in (picture, stem)]
    output = Path(output).absolute()
    if output.suffix.lower() != ".mp4" or output.exists() or output.is_symlink():
        raise ValueError("Choose a new MP4 for the effects copy.")
    v, a, seconds = info(picture)
    sv, sa, duration = info(stem)
    if not v or not a or v["codec_name"] != "h264" or sv or not sa or not sa["codec_name"].startswith("pcm_"):
        raise ValueError("Use an H.264 film with sound and a separate PCM audio stem.")
    fps = rate(v)
    check_picture(picture, v, fps, seconds)
    if abs(duration - seconds) > 1 / fps + 1e-6 or abs(float(sa.get("start_time", 0))) > 0.003:
        raise ValueError("Line up the stem from zero to within one frame of the picture end.")
    # Preserve the stem's channel count. Export stereo to keep panning.
    # No automatic loudness matching, gain, limiting or time stretch.
    cmd = FF + [
        "-n", "-i", str(picture), "-threads", "1", "-protocol_whitelist", "file,pipe", "-i", str(stem),
        "-map", f"0:{v['index']}", "-map", "1:a:0", "-map_chapters", "-1", "-map_metadata", "-1",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", str(RATE), "-threads:a", "1",
        "-af", f"aresample={RATE},apad,atrim=duration={seconds:.9f}",
        "-movflags", "+faststart", "-movie_timescale", str(RATE),
    ]
    if credit:
        cmd += ["-metadata", "comment=" + credit]
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp) / "effects.mp4"
        sp.run(cmd + [str(dest)], check=True)
        layer = track(dest, folder, "", "effects")
        if abs(layer["seconds"] - seconds) > .001 or abs(layer["fps"] - fps) > .001:
            raise ValueError("The effects copy has a different time base. Check edit lists.")
        if layer["peak"] >= 0:
            raise ValueError("Leave more headroom on the effects bus before AAC encoding.")
        # Exclusive creation also guards against a second process choosing
        # the same filename during encoding.
        with dest.open("rb") as source, output.open("xb") as target:
            shutil.copyfileobj(source, target, 1024 * 1024)
    return dict(src=local(output, folder), **{k: layer[k] for k in ("wave", "fold", "lufs", "peak")})


def page(tracks, title="Listening room", compare=False):
    """Return one offline HTML document. Guide mode links to media in place."""
    if not tracks or len({t["id"] for t in tracks}) != len(tracks):
        raise ValueError("Provide unique, nonempty track identifiers.")
    for item in tracks:
        if not re.fullmatch(r"[a-z0-9_-]+", item["id"]):
            raise ValueError("Use short lower-case ids with digits, - or _.")
        links = [item["src"]] + [item[k] for k in ("link", "cover") if item.get(k) is not None]
        if "effects" in item:
            layer = item["effects"]
            if compare or not item["picture"] or set(layer) != {"src", "wave", "fold", "lufs", "peak"}:
                raise ValueError("Use a film guide with a measured effects copy.")
            links.append(layer["src"])
        for val in links:
            if (not isinstance(val, str) or not val or re.search(r"[:\\\x00-\x20]", val) or val.startswith("/")
            ):
                raise ValueError("Use relative local media and review links.")
    values = dict(title=title, compare=compare, tracks=tracks)
    src = TEMPLATE.read_text(encoding="utf-8")
    assert src.count("/*AUDIO*/") == 1
    return src.replace("/*AUDIO*/", json.dumps(values, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c"))


def prepare(files, picture, folder, target, speaker, points, fps):
    """Private, bar-aligned sound A/B. Apply only constant gain within each version."""
    if not 1 <= len(files) <= 8 or not -48 <= target <= -10:
        raise ValueError("Use one to eight takes and a target between -48 and -10 LUFS.")
    if len(files) == 1 and not speaker:
        raise ValueError("Give two alternatives or compare one file with --speaker.")
    if picture:
        v, _, duration = info(picture)
        if not v or v["codec_name"] != "h264":
            raise ValueError("Use an H.264 constant frame rate picture for comparison.")
        picture_index = int(v["index"])
        fps = rate(v)
        check_picture(picture, v, fps, duration)
    else:
        duration = info(files[0])[2]
    if not 1 <= fps <= 240:
        raise ValueError("Use a frame rate from 1 to 240 fps.")
    items = []
    for j, file in enumerate(files):
        v, a, seconds = info(file)
        if not a or abs(seconds - duration) > max(.024, 1.01 / fps):
            raise ValueError(f"Align {file.name} with the same start, length and edit before comparing.")
        clean = "aresample=48000"
        if a["channels"] == 1:
            clean += ",pan=stereo|c0=c0|c1=c0"
        clean += f",apad,atrim=duration={duration:.9f}"
        for small in ([False, True] if speaker else [False]):
            chain = clean + ("," + MONITOR if small else "")
            initial = meter(file, chain)
            target = min(target, initial["lufs"] - initial["peak"] - 2)
            items.append((file, chr(65 + j), small, chain, initial))
    # A single common target preserves dynamics. Recheck decoded levels, including
    # AAC true-peak growth. Keep originals and any old comparisons untouched.
    corrections = [0.0] * len(items)
    for _ in range(3):
        tracks = []
        for j, (file, letter, small, chain, initial) in enumerate(items):
            name = letter + (" · Small speaker" if small else "")
            key = letter.lower() + ("-small" if small else "")
            dst = folder / (key + (".mp4" if picture else ".wav"))
            gain = target - initial["lufs"] + corrections[j]
            cmd = FF + ["-y", "-i", str(file)]
            if picture:
                cmd += [
                    "-threads", "1", "-protocol_whitelist", "file,pipe", "-i", str(picture), "-map", f"1:{picture_index}",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart",
                ]
            else:
                cmd += ["-c:a", "pcm_s16le"]
            cmd += [
                "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
                "-af", f"{chain},volume={gain:.5f}dB", "-ar", "48000", "-threads:a", "1", str(dst)
            ]
            sp.run(cmd, check=True)
            take = track(dst, folder, name, key, points, fps)
            take.update(source=file.name, gain=round(gain, 2), small=small, original=initial)
            tracks.append(take)
        peak = max(t["peak"] for t in tracks)
        dif = max(abs(t["lufs"] - target) for t in tracks)
        if peak <= -1.0 and dif <= 0.32:
            return tracks
        # The absolute gate can move with gain. Adjust around the actual result.
        for j, t in enumerate(tracks):
            corrections[j] += target - t["lufs"]
        target -= max(0, peak + 1.4)
    raise ValueError("Could not match levels without limiting. Inspect dynamic range or supply safer mixes.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path, help="Local films, or aligned music/mix alternatives")
    parser.add_argument("--out", type=Path, required=True, help="New folder. Open its index.html locally.")
    parser.add_argument("--title", default="Listening room")
    parser.add_argument("--cues", type=Path, help="JSON list with frame, action, optional note, before and after")
    parser.add_argument("--fps", type=float, default=60, help="Frame rate of audio-only timeline")
    parser.add_argument("--compare", action="store_true", help="Make private, level-matched A/B copies")
    parser.add_argument("--effects", nargs="+", type=Path, help="Aligned post-gain PCM stems, one per H.264 film in input order")
    parser.add_argument("--picture", type=Path, help="One H.264 picture to pair with every take in --compare")
    parser.add_argument("--speaker", action="store_true", help="Include matched bandwidth-limited mono copies")
    parser.add_argument("--target", type=float, default=-18, help="Desired ceiling in LUFS for private copies")
    args = parser.parse_args()
    if args.effects and (args.compare or len(args.effects) != len(args.files)):
        parser.error("--effects needs one PCM stem per input film in guide mode")
    if not args.compare and (args.picture or args.speaker):
        parser.error("--picture and --speaker are private --compare options")
    if not 1 <= args.fps <= 240:
        parser.error("Use a frame rate from 1 to 240 fps.")
    points = json.loads(args.cues.read_text(encoding="utf-8-sig")) if args.cues else []
    if not isinstance(points, list) or not all(isinstance(p, dict) for p in points):
        parser.error("--cues expects a JSON list of cue objects")
    out = args.out.resolve()
    if out.exists():
        parser.error("Choose a new output folder.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp) / "listen"
        folder.mkdir()
        files = [p.resolve(strict=True) for p in args.files]
        if args.compare:
            data = prepare(files, args.picture.resolve(strict=True) if args.picture else None,
                           folder, args.target, args.speaker, points, args.fps)
        else:
            data = [track(f, out, f.stem, f"take-{j+1}", points, args.fps) for j, f in enumerate(files)]
            for j, stem in enumerate(args.effects or []):
                dest = folder / f"effects-{j+1}.mp4"
                data[j]["effects"] = effects(files[j], stem, dest, folder)
        (folder / "index.html").write_text(page(data, args.title, args.compare), encoding="utf-8")
        (folder / "guide.json").write_text(json.dumps(data, indent=1, allow_nan=False), encoding="utf-8")
        folder.rename(out)
    for t in data:
        print(t["title"], f'{t["lufs"]:.1f} LUFS, {t["peak"]:.1f} dBTP, {len(t["cues"])} cues')
    print(out / "index.html")


if __name__ == "__main__":
    main()
