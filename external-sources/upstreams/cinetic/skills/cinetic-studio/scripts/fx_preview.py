"""Preview the mechanics on original test plates. No footage or font required.

python fx_preview.py --html effects.html
python fx_preview.py --sheet FX.png
python fx_preview.py --movie FX.mp4 --width 960
python fx_preview.py --case transfer --movie points.mp4
"""
import argparse
import base64
import json
from functools import cache
from pathlib import Path

import cv2 as cv
import numpy as np

if __package__:
    from . import fx, stage
else:
    import fx
    import stage


CASES = ("coarse", "front", "split", "bands", "transfer", "rack", "stamp", "spill", "halftone")
FRAMES = 96


def phase(f, a, b):
    return min(1., max(0., (f - a) / (b - a)))


def smooth(p):
    return p * p * (3 - 2 * p)


def ramp(v, colors):
    stops = np.linspace(0, 1, len(colors))
    return np.dstack([np.interp(v, stops, c) for c in zip(*colors)]).astype(np.uint8)


def rgba(image, alpha):
    a = np.clip(alpha, 0, 1)
    return np.dstack((np.rint(image * a[..., None]), np.rint(a * 255))).astype(np.uint8)


def plates(width):
    """Build registerable, textured plates with a common optical center."""
    h, w = width * 9 // 16, width
    y, x = np.indices((h, w), dtype=np.float32)
    scale = w / 960
    u, v = (x + .5 - w / 2) / h, (y + .5 - h / 2) / h
    radius = np.hypot(u, v)
    theta = np.arctan2(v, u)
    grain = np.random.default_rng(42).normal(0, 1.65, (h, w)).astype(np.float32)
    # A scalloped aperture and the same cut reflected in two inks.
    petal = np.sin(8 * theta - radius * 9)
    field = radius - .212 - .040 * petal
    aperture = np.clip(.5 - field * h, 0, 1) * np.clip(.5 + h * (radius - .081), 0, 1)
    band = np.mod(2.5 * field + .25 * (u - v), 1)
    peach = ramp(band, [(67, 14, 53), (221, 23, 70), (254, 71, 34),
                        (255, 166, 100), (255, 222, 174), (251, 211, 176)])
    dusk = ramp((1 + np.cos(4 * theta + 6 * radius + 1.6 * v)) / 2,
                [(4, 14, 55), (24, 47, 167), (41, 103, 250), (154, 209, 250), (241, 238, 239)])
    cool = ramp(np.clip(.4 + .44*np.sin(6*u + v) - .36*v, 0, 1),
                [(3, 10, 30), (13, 30, 79), (22, 38, 112)])
    blank = np.full_like(peach, (245, 242, 235))
    ink = np.full_like(peach, (14, 16, 29))
    lemon = np.full_like(peach, (224, 255, 91))

    def paper(rgb):
        return np.rint(rgb + grain[..., None]).clip(0, 255).astype(np.uint8)

    # Offset, asymmetric visual weight helps expose registration errors.
    a = paper(fx.matte(peach, blank, aperture))
    b = paper(fx.matte(dusk, lemon, aperture))
    coral = ramp(.49 + .7*u + .95*v + .25*np.cos(5*theta + radius * 9),
                 [(110, 21, 46), (239, 31, 57), (255, 104, 49), (255, 184, 116)])
    c = paper(fx.matte(blank, coral, aperture))
    d = paper(fx.matte(cool, dusk, aperture))
    # A second distribution of ink. Retain the hole in the first silhouette.
    f = np.zeros_like(u)
    for j in range(13):
        px = (j - 6) * .049
        py = .057 * np.sin(.71 * j + .33)
        length = .035 + .112 * np.cos((j - 6) * .25) ** 2
        dist = np.hypot(u - px, np.maximum(0, np.abs(v - py) - length))
        f = np.maximum(f, np.clip(.5 - h * (dist - .017), 0, 1))
    transfer = fx.Transfer(aperture, f, count=3800, seed=3, stagger=.20,
                           spread=h * .013, bend=(h * .025, -h * .09))
    front = fx.Front.from_mask(aperture, cell=max(2, round(11 * scale)), jitter=.073, seed=7)
    noise = np.random.default_rng(7).uniform(-.06, .06, (h, w)).astype(np.float32)
    spark = fx.Front(u - .15 * v + .12 * np.cos(5 * v))
    solid = paper(fx.matte(cool, lemon, f))
    tiles = []
    size = round(132 * scale)
    ty, tx = np.indices((size, size), dtype=np.float32)
    edge = np.hypot(np.maximum(0, np.abs(tx - (size-1)/2) - size*.406),
                    np.maximum(0, np.abs(ty - (size-1)/2) - size*.406))
    rounded = np.clip(size*.09 - edge + .5, 0, 1)
    for i, plate in enumerate([a, b, d, peach, c, solid, dusk, 255 - d]):
        side = int(h * (1 if i % 2 == 0 else .70))
        crop = plate[(h-side)//2:(h-side)//2+side, (w-side)//2:(w-side)//2+side]
        tiles.append(rgba(cv.resize(crop, (size, size), interpolation=cv.INTER_AREA), rounded))

    @cache
    def press():
        screen = fx.Halftone(u + .14 * np.sin(7 * v) - .3 * v,
                             cell=max(3, round(10 * scale)), spread=.24)
        protect = 1 - smooth(np.clip((radius - .27) / .16, 0, 1))
        return screen, protect, paper(fx.matte(coral, blank, aperture))

    def frame(name, i):
        if name == "halftone":
            screen, protect, reverse = press()
            field = screen.at(phase(i, 18, 68), protect=protect)
            return fx.matte(c, reverse, field)
        if name == "coarse":
            # The last few coarse cells hand the feature to the next image.
            return fx.coarse_cut(a, b, phase(i, 34, 51), cell=max(4, round(w/15)),
                                 origin=(w//2, h//2), peak=7/17)
        if name == "front":
            return front.cut(c, b, smooth(phase(i, 22, 68)), softness=.028, width=.095, ink=lemon)
        if name == "split":
            return fx.split(b, c, phase(i, 23, 64), pivot=.5, bend=.8, roll=.42)
        if name == "bands":
            stops = [round(w * j / 24) for j in range(1, 24)]
            delays = .5 + .5 * np.sin(np.linspace(-2.2, 4.1, 24))
            return fx.bands(d, a, phase(i, 22, 68), axis="y", cuts=stops, order=delays,
                            direction=-1, lag=.54, blur=.087 * h)
        if name == "transfer":
            mask = transfer.at(phase(i, 18, 72), sigma=max(.52, 1.43 * scale))
            return fx.matte(cool, lemon, mask)
        if name == "rack":
            # Trade focus between the middle plane and its nearer edges.
            q = smooth(phase(i, 18, 49))
            center = fx.rack(rgba(coral, aperture), phase(i, 26, 58),
                             shift=(.058*w, 0), sigma=14*scale)
            out = fx.over(blank, center)
            for k, side in enumerate((-1, 1)):
                xy = (w * (.5 + side * (.25 + .22 * q)), h * (.5 - side * .17 * q))
                out = fx.stamp(out, tiles[1 + 4*k], xy, scale=1.27+.79*q, angle=-side*(6+q*12),
                               sigma=10 * scale * q)
            return out
        if name == "stamp":
            # Opposing image streams clear the read. Velocity is in px/frame.
            out = fx.matte(blank, ink, f)
            for lane in (-1, 1):
                def spot(t, lane=lane):
                    return (w * (.5 + lane * t), h * (.5 + lane * (.36 + .041 * np.sin(6 * t))))
                def offset(frame):
                    return -.69 + .0045 * frame + .27 * smooth(phase(frame, 14, 39)) + \
                        .59 * smooth(phase(frame, 55, 88))
                for j in range(8):
                    z = offset(i) - j * .165
                    xy = spot(z)
                    vel = np.subtract(spot(offset(i+.5)-j*.165), spot(offset(i-.5)-j*.165))
                    out = fx.stamp(out, tiles[(j+lane*2) % len(tiles)], xy, angle=7*np.cos(z*6),
                                   scale=1 + .11*np.sin(z*6), travel=vel, shutter=.5)
            return out
        if name == "spill":
            p = phase(i, 17, 72)
            cover, rim = spark.at(p, softness=.09, width=.115)
            core = aperture * rim
            out = fx.matte(cool, d, cover)
            out = fx.matte(out, blank, core)
            return fx.spill(out, np.clip(core*(.95+noise), 0, 1), (76, 182, 255),
                            radius=.094*h, gain=2.2)
        raise ValueError(name)
    return frame


def gallery(path, cases, width):
    """Build a seekable 60 fps sketchbook. Decode only the chosen study in the viewer."""
    template = (Path(__file__).resolve().parents[1] / "assets" / "effects.html").read_text(
        encoding="utf-8"
    )
    marker = '<script id="reel" type="application/json">[]</script>'
    if template.count(marker) != 1:
        raise ValueError("Check the effects viewer in the installed assets folder.")

    width = min(width, 640)
    height = width * 9 // 16
    draw = plates(width)
    rows = []

    def data(image, quality):
        ok, raw = cv.imencode(".webp", cv.cvtColor(image, cv.COLOR_RGB2BGR),
                              [cv.IMWRITE_WEBP_QUALITY, quality])
        if not ok:
            raise OSError("Install OpenCV with WebP support.")
        return "data:image/webp;base64," + base64.b64encode(raw).decode("ascii")

    for name in cases:
        poster = 39 if name == "coarse" else 44
        plate = np.zeros((height * 4, width * 4, 3), np.uint8)
        row = {"name": name, "width": width, "height": height, "sheets": [], "poses": []}
        last = None
        index = 0
        for f in range(FRAMES):
            picture = draw(name, f)
            if f == poster:
                row["poster"] = data(cv.resize(picture, (192, 108), interpolation=cv.INTER_AREA), 88)
            # Holds point to their original pose. Keep each sheet at most 4 × 4.
            if last is None or not np.array_equal(last, picture):
                y, x = divmod(index % 16, 4)
                plate[y*height:(y+1)*height, x*width:(x+1)*width] = picture
                index += 1
                if index % 16 == 0:
                    row["sheets"].append(data(plate, 91))
                    plate.fill(0)
                last = picture
            row["poses"].append(index - 1)
        if index % 16:
            row["sheets"].append(data(plate, 91))
        rows.append(row)
        print(f"Prepared {name} with {index} poses", flush=True)
    payload = json.dumps(rows, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    page = template.replace(marker, marker.replace("[]", payload))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--movie", type=Path, help="New .mp4 path for 60 fps silent tests")
    parser.add_argument("--sheet", type=Path, help="New .png path for a strip of each operation")
    parser.add_argument("--html", type=Path, help="Local frame player with embedded images, up to 640 px wide")
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--width", type=int, default=640)
    args = parser.parse_args()
    if not (args.movie or args.sheet or args.html) or not (160 <= args.width <= 1920 and args.width % 32 == 0):
        parser.error("Choose --html, --movie or --sheet and a multiple of 32 from 160 through 1920.")
    for dest, suffix in ((args.movie, ".mp4"), (args.sheet, ".png"), (args.html, ".html")):
        if dest and (dest.exists() or dest.suffix.lower() != suffix):
            parser.error(f"Supply a new {suffix} path")
    cv.setNumThreads(1)
    cases = (args.case,) if args.case else CASES
    if args.html:
        gallery(args.html, cases, args.width)
        if not args.movie and not args.sheet:
            return
    if args.sheet:
        frame = plates(320)
        strips = []
        for name in cases:
            times = [6, 39, 41, 45, 80] if name == "coarse" else [6, 31, 44, 54, 80]
            strips.append(np.hstack([frame(name, j) for j in times]))
        data = cv.imencode(".png", cv.cvtColor(np.vstack(strips), cv.COLOR_RGB2BGR))[1]
        args.sheet.parent.mkdir(parents=True, exist_ok=True)
        with args.sheet.open("xb") as f:
            f.write(data.tobytes())
    if args.movie:
        frame = plates(args.width)
        stage.render(lambda t, i: frame(cases[i // FRAMES], i % FRAMES), args.movie,
                     FRAMES * len(cases) / 60, width=args.width, height=args.width * 9 // 16,
                     fps=60, crf=14, threads=2)
    for n, name in enumerate(cases):
        print(f"{n * FRAMES:03d}..{(n + 1) * FRAMES - 1:03d}  {name}")


if __name__ == "__main__":
    main()
