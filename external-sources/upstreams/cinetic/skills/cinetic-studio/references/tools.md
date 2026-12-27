# Working commands

Run these in the film project. Substitute the absolute path to this skill’s `scripts` directory for `<S>`. Quote paths that contain spaces. Python 3.10+, FFmpeg with libx264 and ffprobe are sufficient for the local audio index, grids and review. NumPy is needed for measured timing and the optional renderer and mixer. Use a project environment. Nothing needs to be installed in the skill.

For a graphic film start with [the story in the lettering](motion-design.md). The [eight-second study](motion-design.md#watch-a-complete-example) uses NumPy, skia-python and uharfbuzz. For the [effects and pace tools](effects.md) use NumPy and OpenCV for the compositor and previews. The pace check uses NumPy, FFmpeg and ffprobe.

Go directly to [source frames](tools.md#read-every-other-frame), [listening](tools.md#listen-against-one-picture), [the camera](tools.md#keep-the-camera-and-event-in-agreement), [lettering](tools.md#keep-type-sharp-through-a-camera-move), [rendering](tools.md#render-and-mix), [Canvas export](tools.md#export-a-canvas-by-frame), [the script](tools.md#read-the-script-on-its-own), [transition examples](tools.md#choreograph-a-line-and-a-change-of-shape) or [a comparison](tools.md#compare-two-moments).

## Find a score and the right take

Start with cleared files in the project or an original recording. For a new brief, `suggest` searches [70 music selections by 18 artists or ensembles and 57 sound sources](catalog.json) offline. Each result includes an editing idea and public source page. Listen to at least two musically different contenders over the same moving shot. Compare their rests, the character of the attacks and the strength of the ending. Confirm the individual recording’s current terms and keep the original file and permission record in the working project.

To compare two to eight local recordings, call `st.audition([("audio/a.wav", 9.5), ("audio/b.wav", 24.0)], "work/compare.wav", seconds=8)` after importing `stage as st` below. Each pair is a source and start time in seconds. Choose starts so that the main accent falls on the same frame of the proof. The private 48 kHz stereo WAV contains equal-length excerpts separated by half a second. Each excerpt gets a constant gain, short edge fades and the same loudness target. The target drops for all excerpts when one needs extra peak headroom. The returned list includes `at_s` for the start of each excerpt, measured levels and gains. Check playback yourself. Remove the comparison from any shared package.

Use `--match` to require all search terms. Use `--prefer` for a space-separated set of desired tags. A candidate that fits more of those tags rises in the list. With `--shortlist` the best match leads, then tag fit, different artists and different instrumentation all matter. Audition the actual recordings against the same few seconds of motion at equal perceived level.

For a series, use `--used` once per local UTF-8 credit sheet or sound library. It skips source pages linked in that file and never follows a link. This helps a second agent avoid reusing a recording that appeared under a different cue name. A shared album or genre page can exclude several tracks. A mirrored page, a different URL or a credit without a source link can miss one. Use `--avoid` once per additional title or artist, spelling the full name. Verify the final selections and their credits side by side.

Some [Loyalty Freak Music](https://loyaltyfreakmusic.com/) entries link to albums. Find the named track and confirm the license supplied with that release. For [BigSoundBank](https://bigsoundbank.com/licenses.html) use the recording page’s author credit. A collection can include work by several recordists.

The examples use local filenames. Replace them, the credits and the measured times with your recordings. For a CC BY track include the track title, artist, original link and license link and describe the edit.

```text
python <S>/sound.py suggest music --prefer "live chamber expressive counterpoint" --shortlist 4
python <S>/sound.py suggest music --prefer "harp winds cinematic" --shortlist 4
python <S>/sound.py suggest fx --prefer "bristle grain wet" --shortlist 3
python <S>/sound.py suggest music --match "synth pulse"
python <S>/sound.py suggest music --avoid "Origami" --avoid "Cold Funk" --shortlist 4
python <S>/sound.py suggest music --match "breakbeat" --shortlist 2
python <S>/sound.py suggest music --prefer "plucked mechanical" --used earlier/credits.md --shortlist 3
python <S>/sound.py suggest fx --prefer "air bird fabric" --shortlist 3
python <S>/sound.py suggest music --match "guitar brass"
python <S>/sound.py suggest music "So Good"
python <S>/sound.py suggest fx --match paper
python <S>/sound.py suggest fx --match mechanical --shortlist 3
python <S>/rhythm.py audio/score.mp3 --bpm 117 --out score
python <S>/rhythm.py audio/latch.wav --fx --frame 360
python <S>/sound.py add music theme --file audio/score.mp3 --credit "Track and artist" --terms "License and link" --source "https://example.org/track" --bpm 117 --zero .08 --tags "pulse"
python <S>/sound.py add fx latch --file audio/latch.wav --credit "Recording and creator" --terms "Recorded for this film" --hit 96 --tags "metal click"
python <S>/sound.py list fx --match click
python <S>/sound.py grid music theme --fps 60 --start .08 --seconds 40
python <S>/sound.py grid fx latch --frame 360
python <S>/sound.py verify music
python <S>/sound.py credits music theme --edits "Excerpt edited to picture, faded and mixed with sound effects."
```

The local index at `audio/library.json` keeps existing entries intact. Omit the tempo and beat for free timing. `--zero` uses seconds and `--hit` uses milliseconds. Use `--library` to choose another project index. `credits` rechecks SHA-256 first and prints only your public credit, optional source page, terms and edits. Keep private details and signed URLs out of those fields. Include just the takes in the cut. For [Scott Buckley](https://www.scottbuckley.com.au/library/using-this-music/) and [Kevin MacLeod](https://incompetech.com/music/royalty-free/licenses/) use the applicable credit form with a source and license link and describe changes in the public video description. Confirm the rights again for each destination.

Use `rhythm.py` on any decodable local excerpt. The optional `--start` is the in-point in **source seconds**. Use `--seconds` to limit the analyzed duration. `--zero` marks a confirmed beat in source seconds even when analyzing a later excerpt. Omit `--bpm` for several tempo candidates. `map.svg` and `timing.csv` separate the timing of the source from edit time, frames, nearby attack offsets, level and relative bass. Compare actual musical phrases against the grid. A strong competing phase often means an offbeat. Count half-time and double-time possibilities. Do not force a free performance onto an inaccurate pulse.

For effects, the first audible attack of the chosen sound may differ from both silence at the head and the largest peak. A single gear recording can contain an initial tick around 11 ms and a stronger latch around 96 ms. Select the one that matches the picture. Keep the lead-in that makes the impact convincing. A negative placement means trim the corresponding head if the action is at the opening. Use `--start` and `--seconds` to isolate one of several actions. The reported times are candidates. A moving air effect often reads best at its body peak.

## Drive a small motion with a recording

Use [a single load and a damped response](type-and-vfx.md#let-a-sound-move-one-part) for secondary motion. Start with a stem. `rhythm.decode(path, rate=48000, stereo=True)` keeps both channels on stereo or one on mono. `rhythm.pressure(samples, (low_hz, high_hz))` takes 48 kHz float PCM, averages channel powers after the transform, then maps the band's RMS from `floor_db` to `top_db` (default −50 to −20 dBFS) onto 0–1. Choose thresholds by ear and by inspecting the loudest and quietest intended events. This measures a band of the recording, not calibrated sound pressure in a room.

Set `start` to the edit time of the first sample. Times passed to `.at(seconds)` may be single shutter times or arrays in any order. A trailing Hann window (`window_ms=30`) adds about half its width in delay. A longer window separates nearby tones better. Leave several frequency bins in the band, each spaced 1000 / window_ms Hz. The attack and release time constants are `attack_ms=4` and `release_ms=55`. Use the actual onset for the primary contact. This later response models the material moving after the strike.

`.flex(hz=6.5, damping=.62)` returns a sampler in the same time units. It solves a driven linear oscillator for the piecewise linear load at 400 samples per second. Damping below 1 lets it ring. At 1 it returns critically damped. The output is signed and can overshoot. Keep natural frequencies comfortably below half the film rate and test the actual shutter. A time-stretched recording needs a new measurement.

## Listen against one picture

For a quick shortlist, try `st.audition` above. For complete mixes use `listen.py` with NumPy and FFmpeg including the `ebur128` filter. These are local files only. In each new output directory open `index.html` in a browser with support for the media. `guide.json` has the measurements and the recorded names.

```text
python <S>/listen.py master.mp4 --cues points.json --out work/guide
python <S>/listen.py master.mp4 --effects effects.wav --cues points.json --out work/foley
python <S>/listen.py mixes/piano.wav mixes/strings.wav --compare --picture cut.mp4 --cues points.json --out work/choices
python <S>/listen.py mixes/final.wav --compare --speaker --fps 60 --out work/translation
```

A guide links to the originals in place. Keep them on the same drive as the guide. It accepts one or more local films or recordings. To compare aligned takes use `--compare` and up to eight inputs with the same duration, edit and start. Add `--picture` for one local H.264 constant-rate cut beginning at zero. Its image replaces any pictures on the takes. Original media stays untouched. Private comparison copies hold the actual recordings and, if supplied, a copy of the picture. Keep those files out of a public release.

- To hear a sound in context, export a full-length stereo PCM effects stem from time zero with the same automation, processing and master gain as the complete mix. Preserve any sidechain response from the music. Check the stem sum against the original before encoding. With `--effects` supply one such file per H.264 film in the same order. The guide makes one private MP4 per stem, copying the picture and encoding the stem to AAC without a gain change. It checks duration to a frame. The waveform and meters follow the selected version. Loop the most important action and press **S** to switch between **Full mix** and **Effects only** at the same time. Keep these copies private.
- Prepare aligned 48 kHz WAV mixes for the strongest results. The tool supports mono and stereo from 0.4 to 300 seconds. It reads a movie’s frame rate, and uses `--fps` (default 60) for an audio timeline. A guide depends on native browser playback. In comparison mode the tool writes 48 kHz stereo WAV or, with picture, MP4 with AAC. Camera movement starts at the same frame on each take.
- Each comparison take gets one constant gain. The common loudness is adjusted down from `--target` (default −18 LUFS) if any take needs headroom. It measures the copies after encoding. Normalization is for audition only. Switch by ear, then use **Reveal recording** to see the name, original measured level and gain. The letters follow input order. Changing takes reopens media at the same timestamp and can pause briefly for decoding.
- `--speaker` adds a separately level-matched version for each take. The channels are averaged and filtered at 280 Hz and 6.4 kHz. Listen for lost pitches, phase cancellation, thin impacts, shrill attacks and competing midrange. This rough test cannot simulate the loudspeaker, room, codec or playback level of a particular phone. Check a device as well when available.
- Use `--cues` with the action list from an edit. A minimal list is `[{"frame": 149, "action": "First strike", "note": "Hear the room after the last tick.", "before": 1.2, "after": 2.4}]`. Zero-based frames, times in seconds. The note and lead-in and tail are optional. The lead-in defaults to 1.4 seconds, the tail to 2.4. Choose marks for the most important phrases. The list applies to every item, so keep frames within the shortest one.
- Pick a cue to hear its lead-in. **Loop cue** repeats the window. Space plays or pauses, brackets change takes, L loops, M mutes. Arrows move by seconds and comma or period step the paused picture. Use a frame or sample inspection tool for precision. Browser loops and seeks have scheduling error.
- The waveform shows compressed sample peaks, with relative spectral energy below 180 Hz in blue and above 2.5 kHz in warm tones. Open **Mix & controls** to read integrated loudness, true peak and the worst 100 ms drop on mono fold-down relative to average channel power, ignoring quiet regions. A wide recording can show a large drop. Listen at that time and check whether any important element disappears. Check the original before turning any part up.

With live music, locate the recording by performer, movement and source. For [Musopen’s compilation](https://archive.org/details/musopen-lossless-dvd) verify the particular file, including the movement and ensemble. The [Open Goldberg Variations](https://archive.org/details/OpenGoldbergVariations) are one specific recording. On [Freesound](https://freesound.org/) inspect the item’s own license and use permitted audio from that item. Some downloads require an account. Write down any edits even when credit is voluntary.

## Keep the camera and event in agreement

Import `stage.py` into a project script. The camera helpers use pixels and radians. Each pose maps local coordinates into its parent. In a graphics API, apply translation, rotation, then scale to the drawing context so a point encounters the scale first. Prefer vectors or the project’s native camera for the actual drawing.

```python
import sys
sys.path.insert(0, "<S>")
import stage as st

press = st.frame(12, bpm=117, fps=60)
def camera(t):
    p = st.travel(t, .8, 1.57)
    z = st.zoom(1, 4, p)
    screen = st.arc(p, (1270,680), (1000,690), (960,540))
    return st.Pose.focus((1270,680), screen, z)

# Anchor a carried label, point or mask to the same selection.
world = camera(1.2)
tip_xy = world.point((1270,680))
handle = world.child(st.Pose(x=1260, y=672, angle=.09))
moved = camera(1.4)
local_in_new_parent = moved.inverse().child(handle)
# moved.child(local_in_new_parent) still describes the same world pose.
```

Use `Pose.match(a,b,c,d)` to map the local segment a–b to screen segment c–d for a cut. Use `track(t, [(0,0,0), (.7,550,340), (1.4,730,0)])` for a position that passes through 550 pixels at 340 pixels per second. Inspect the curve for overshoot. `arrive`, `settle`, `travel`, `zoom` and `arc` take normalized progress or explicit times as shown by their signatures.

For a contour with more points, `Pose.fit(local,screen)` finds a least-squares translation, rotation and uniform scale. Use points that correspond, in the same order. Check motion at the exchange too. A perfect position match can hide an abrupt stop.

```python
# A 300 × 122 selection becomes an illustration authored at half size.
rect = (1120, 612, 1420, 734)
tile = (0, 0, 150, 61)
cut = 1.2
def outgoing(t):
    return camera(t).corners(rect)

pose = st.Pose.fit(st.Pose().corners(tile), outgoing(cut))
local = camera(cut).inverse().child(pose)
def incoming(t):
    return camera(t).child(local).corners(tile)

gap = st.handoff(outgoing, incoming, cut)
assert gap["max_px"] < .01
print(gap["max_velocity_change"])  # pixels per frame at the fastest mismatch
```

For 3D supply the projected points from each real camera to `handoff`. Evaluate both sides at the same instant, in seconds. Use `point` and `velocity_point` to locate the offenders, indexed from zero. The estimate uses the two neighboring frames on each side. Compare the result against the local speed, acceleration and feature size. A change of direction is desirable at a bounce.

### Space moving silhouettes

The same center spacing can crowd two wide shapes and leave a hole between two narrow ones. Project every outline through the current camera. Measure the visible left and right edges in pixels. Exclude padding and soft shadows. Keep the intended sequence of subjects even if the rough paths cross.

```python
import stage as st

edges = [(180, 312), (306, 482), (616, 725)]
limits = (80, 880)
during = st.row_offsets(edges, 24, limits=limits)
rest = st.row_offsets(edges, 24, center=480, limits=limits)
blend = st.travel(31, 25, 40)
dx = [st.mix(a, b, blend) for a, b in zip(during, rest)]
placed = [(left+x, right+x) for (left, right), x in zip(edges, dx)]
assert all(b[0]-a[1] >= 24-1e-6 for a, b in zip(placed, placed[1:]))
```

Each result is a **translation in screen pixels** for the corresponding subject. Without `center`, neighbors already far enough apart can continue their own movement. The solver minimizes the sum of squared shifts under the minimum gap and optional limits. With `center` it packs the row with exact, equal gaps. Both solutions preserve the widths. Their blend in the range from zero to one keeps the minimum gap when computed for the same edges.

Compute both targets from fresh projections at each sample. Using the previous frame’s corrected positions as input creates drift. For vertical travel use top and bottom instead. A 3D renderer can unproject each corrected position at its original depth before drawing the subject and its shadow. Remeasure after any perspective change. An impossible fit raises `ValueError`. Recompose the frame or stage fewer objects. Plan intentional crossings separately with their own depth order, entry and exit.

## Keep type sharp through a camera move

For a Python vector scene, the optional `lettering.py` needs `skia-python` and `uharfbuzz`. Use a local sans TTF or OTF with the actual weight and character coverage. Shape each horizontal run as a unit. Place the resulting outline inside the same transform as its surface. For multiple scripts, bidirectional paragraphs, fallback or color fonts, use a full layout engine.

Run a type check before the first storyboard. Choose a new PNG path for each comparison.

```sh
python <S>/lettering.py --specimen type.png --text "Hi 04:25 AV gq" fonts/Regular.ttf fonts/UI.ttf
```

Rows follow the terminal list. Blue indicates a sans signal, orange calls for visual inspection. A face marked x is omitted from the sheet, the command exits nonzero and `shape` raises. The check uses the embedded family, [OS/2 family class](https://learn.microsoft.com/en-us/typography/opentype/spec/ibmfc) and [PANOSE](https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-doc/6063ca18-7f12-41bf-9e6b-eaaecdc315a0). Font metadata can be wrong or incomplete. Inspect every sample, especially roman capitals, punctuation, the number one and any substitution in code or UI. Repeat with the actual copy. Record family, file, license, selected axes and visual decision. Check the final pixels in other renderers too.

**New copy.** To place a short caption over a clean part of the frame, use a measured regular face. `size` is the nominal size at a 1080 px short edge. `y` is the vertical center as a fraction of height. The helper centers the visible outline horizontally, checks for a single line and preserves 10% horizontal and 9% vertical margins. Shorten text that fails to fit. Rebuild a wide composition for portrait.

```python
from lettering import shape, caption, font_report

placed = caption("fonts/Regular.ttf", "Take two", size=62, y=.55)
assert placed.fits((192, 97, 1728, 983))

def measured_label(file, text, baseline=540):
    # A variable face may support this weight. Static versions need the real cut.
    axes = {tag: (lo, hi) for tag, lo, _, hi in font_report(file).axes}
    setting = {}
    if "wght" in axes and axes["wght"][0] <= 450 <= axes["wght"][1]:
        setting = {"wght": 450}
    line = shape(file, text, axes=setting)
    return line.place(44, 960, baseline, align=.5)
```

For a variable face `font_report(file).axes` lists the tag, minimum, default and maximum. The axis values apply to both the HarfBuzz layout and the Skia outlines. Unavailable tags and values outside the supported range fail early. The report's `weight` and `width` give the OS/2 classes. Check a static file for the desired weight. The caption helper uses regular-to-medium settings and also samples the capital H if present. Some faces need manual verification. Inspect the result at real size.

**Native text.** Use the product's exact type metrics for its own controls. To extract a shaped word without losing the spacing, use `placed.select("word")` or iterate `placed.clusters`. Each piece exposes its positioned path, text, bounds, baseline, source index and measured outlines. [Visual effects and type](type-and-vfx.md) includes a pinned move through two editor views and a local reveal made with `st.reveal_mask`.

```python
import skia as sk
from lettering import shape

# A changing value keeps the same baseline and right edge every time.
def count(canvas, text, file):
    line = shape(file, text, features={"tnum": True})
    label = line.place(70, 1260, 568, align=1)
    assert label.fits((640, 450, 1290, 620), inset=12), (text, label.ink)
    canvas.drawPath(label.path, sk.Paint(Color=0xff121212, AntiAlias=True))
```

`line.width(size)` includes advances and spaces. `placed.ink` measures the actual curves. The box is left, top, right, bottom before any outer camera move. Check all values and kern-critical pairs in advance. Verify that the font implements tabular digits, then confirm the result by eye. A long label that fails at a legible size needs a better shot. Avoid shrinking an entire UI to rescue one line.

Check the moving camera as well as static text. Pass a function that projects the same local points at each time. This example uses the earlier camera, in seconds, and a label that should stay visible for the full move.

```python
box = (1120, 612, 1420, 734)
def witnesses(t):
    return camera(t).corners(box)

def exposures(t):
    n = st.sample_count(witnesses, t, fps=60, shutter=.42, spacing=2)
    return min(n, 32)  # Check the sample spacing on every capped section.

for i in range(48, 96):
    x, y, X, Y = camera(i/60).bounds(box)
    assert min(x, y, 1920-X, 1080-Y) >= 24, (i, x, y, X, Y)
```

Use `placed.ink` for text bounds. Keep first, last and nearest-edge frames for inspection. Pass `samples=exposures` to the renderer. Include the fastest visible part of each object. At a new shot use `cut=True` in the estimate and give that frame to `render` in `cuts`. Check the result at real speed.

At a speed of 125 pixels per frame, a .36 shutter exposes 45 pixels of travel. Six samples put copies of a stem 7.5 pixels apart. Twenty-three keep them under two pixels apart. Increase samples only around the fastest frames, or reduce exposure and check the new motion at speed. For fine features, test `spacing=1`. Keep a direct cut out of any velocity estimate.

### Stabilize moving thumbnails

When a detailed image shrinks on a tilted surface, some raster paths skip the expected mip filtering. Check the decoded detail against a small reference rendered at higher resolution and reduced by area. If rails, small type or highlights shimmer, try `raster_passes`. It picks adjacent cached resolutions and blends them as the screen size changes. It returns up to two `(width, height, opacity)` draws in the order required for source-over. The opacity of the two layers together equals the requested opacity.

Measure the two projected midlines in **output pixels**. Source images must be opaque. The example uses Skia and a caller-supplied `area(w, h)` that returns a resized Skia image. Cache those exact sizes per artwork. Generate each one with an area filter from the original, such as `cv2.resize(rgb, (w, h), interpolation=cv2.INTER_AREA)` when using OpenCV.

```python
import math
import skia as sk
import stage as st

def tilt_art(canvas, source_size, area, box, opacity=1.0):
    left, top, right, bottom = box
    cx, cy = (left + right) / 2, (top + bottom) / 2
    pts = canvas.getTotalMatrix().mapPoints(
        [(left, cy), (right, cy), (cx, top), (cx, bottom)]
    )
    def length(a, b):
        return math.hypot(a.x() - b.x(), a.y() - b.y())
    size = length(pts[0], pts[1]), length(pts[2], pts[3])
    dest = sk.Rect.MakeLTRB(*box)
    sampling = sk.SamplingOptions(sk.FilterMode.kLinear)
    for w, h, alpha in st.raster_passes(source_size, size, opacity):
        brush = sk.Paint()
        brush.setAlphaf(alpha)
        canvas.drawImageRect(area(w, h), dest, sampling, brush)
```

Keep the same bounds for both draws. Apply an antialiased edge or rounded clip once to the finished group. For transparent sources, interpolate the two premultiplied samples in one shader and composite once. For a steep angle, use GPU derivatives and anisotropic filtering across the surface. Keep controls, live text and pointers separate and draw them at final resolution.

## Export a canvas by frame

A live preview can skip over the fastest moment on a busy machine. Use [canvas_movie.py](../scripts/canvas_movie.py) on a trusted local Canvas 2D film with the hook below. It draws each requested frame, including on a slow computer. It only captures the canvas at its own pixel dimensions. Put every visible layer in the drawing. Keep the player, controls and notes in the surrounding page.

For this optional route, use NumPy and Python Playwright with a local Chromium browser. Add OpenCV and FFmpeg for MP4. Pass `--channel chrome` to use an installed Chrome. Try a still, a short section and the full picture with fresh filenames.

```sh
python "<S>/canvas_movie.py" --study undo --still contact.png --frame 147
python "<S>/canvas_movie.py" --study stagger --movie jump.mp4 --range 280 410 --width 960 --samples 3
python "<S>/canvas_movie.py" "film/index.html" --movie picture.mp4 --samples 3
```

Open [the studies](../assets/studies.html) in a browser to choose a moment. The four keys for export are `palette`, `time`, `undo` and `stagger`. Exports use the initial settings of each study. A range uses absolute frame numbers and excludes its last index.

For your own project put all scripts, fonts and images inside the HTML file’s folder. The renderer opens the page in a fresh offline browser context, intercepts local requests and supplies `?cinetic=render`. Use only trusted source files. A page is executable code. Expose the object at page load. Allow an optional readiness promise for fonts and decoded images. Stop animation timers and automatic resizing in this mode.

```js
// 'screenCanvas' is the actual drawing surface. In this example the
// three-second film cuts at frame 84. Each shot paints the whole surface.
if (new URLSearchParams(location.search).get("cinetic") === "render") {
  window.cinetic = {
    canvas: screenCanvas, fps: 60, frames: 180, cuts: [84],
    ready: Promise.all([document.fonts.load("500 90px Studio"), art.decode()]),
    draw(f, n) {
      if (n < 84) drawSelection(f, n)
      else drawResult(f - 84, n - 84)
    }
  }
} else {
  startPlayer()
}
```

Use a fixed canvas with even dimensions, a positive integer frame rate and frame count. The first frame is zero. Use `n` to choose copy, counters and shots. Use the fractional frame `f` for motion. Derive each pose from its frame number, including the seed for a texture. With several samples, `--shutter .42` spans 42% of the frame interval. List the first frame of each new shot under `cuts` so samples stay on its side of the edit. The exporter averages the exposures in the browser over black. Draw an opaque background for any other matte.

A movie render first draws the middle frame, jumps to the start, then checks the middle again. If it changes appreciably, look for a clock, an asset that loads late, an uncleared buffer or a simulation depending on earlier frames. Also inspect the requested shot at normal speed. The MP4 contains silent Rec.709 picture. [Finish with the mix](tools.md#render-and-mix) on the same clock, then [review the encode](tools.md#review-a-delivered-file).

## Render and mix

Build a custom `scene(t, frame)` that returns an RGB NumPy array of shape (1080, 1920, 3) and dtype uint8. Render positions at t in seconds. Use frame for stepped data, one-frame impacts, signs and shot choice. For example, `frame >= press` stays constant across every exposure sample. Raster renditions should have proper alpha handling and anti-aliased edges. Keep text sharp on holds.

```python
# Preview a short section. Stop is exclusive and all times remain absolute.
st.render(scene, "contact.mp4", 40, start=330, stop=400, samples=3)
# Schedule more samples on demanding camera moves.
st.render(scene, "picture.mp4", 40, fps=60, cuts=[360, 1590],
          samples=lambda t: 5 if 5.2 < t < 6.7 else 2, threads=4,
          cache="work/parts", chunk=240,
          inputs=[__file__, "fonts/Regular.ttf"], revision="take 1")

hit = st.Cue("audio/latch.wav", 360, 96, 0, .24, -12, "latch", pan=.12)
print(hit.contact())  # Check the sound that will actually play.
st.finish("picture.mp4", "launch.mp4", 40, 60,
          bed=("audio/score.mp3", .08), cues=[hit],
          ducks=[(360, .16, .08, 5)], log="cues.json")
```

This small example demonstrates the calls. Author the score and place the rest of the effects around your film. Use unique names for revisions. `st.expose(scene, frame_number, samples=4)` returns one still. `linear=True` averages the exposure in linear light for bright reflections. `check(frame)` can enforce a memory or interruption policy once per second of footage. Budget a real test before committing. For complex lighting, use the same shutter logic in the project’s GPU renderer.

**Recover expensive shots.** The second call assumes you run the scene from a Python file. List all scene code, data, fonts, textures and shaders under `inputs`. Change `revision` for changes outside those files, such as a seed or imported package update. Use deterministic functions of time, including the sample count. Each 240-frame part takes four seconds on screen at 60 fps. Run the same command after interruption. Intact parts are reused by SHA-256, new parts are encoded individually and the final assembly copies their packets and checks the presentation and decoding timestamps of every packet. A completed destination is protected. Allow room for the parts and assembled picture. Omit `cache`, `chunk`, `inputs` and `revision` together for one continuous encode. Inspect grain and quality on either side of joins, where the encoder restarts.

**Keep approved shots.** When revising a single exchange, render separate silent MP4 ranges on the absolute frame clock. Stop is exclusive. Keep the same encoder settings and frame rate across all shots. Include enough of the approach and landing to cover every shutter sample affected by the new movement.

```python
# The opening [0, 360) and ending [480, 2400) are approved.
st.render(scene, "turn-03.mp4", 40, start=360, stop=480, samples=4, cuts=(412,))
st.stitch([(0, 360, "open.mp4"), (360, 480, "turn-03.mp4"),
           (480, 2400, "ending.mp4")], "approved-picture.mp4", fps=60)
```

Choose the files explicitly. `stitch` checks consecutive intervals from zero, sizes, AVC headers, packet timing and frame counts. It copies encoded picture packets with no extra compression. Allow scratch space for the parts plus the finished picture. Inspect both joins and any motion that crosses them. Finish the audio against the complete picture. If the edit changed timing, revisit the downstream cues and any affected shots first.

A `Cue` uses file, zero-based destination frame, **absolute source hit in milliseconds**, trim start and length in seconds, peak dBFS and descriptive action. Optional pan ranges from −1 to 1. `speed` changes pitch and duration together. `reverse=True` reflects the alignment within the trim. `tail` is the release fade in seconds. A duck is a tuple of action frame, lead seconds, recovery seconds and attenuation in dB. Use the same event frame for the picture and the sound.

**Inspect the click.** A take can line up perfectly with the edit while its snap lands a frame late. For example, a release marked at 3 ms can have its main pulse at 26 ms. Check both marks. In `hit.contact()`, `rise_ms` is the first sample within 20 dB of the local peak and `peak_ms` is the largest absolute sample across the two channels. Both are relative to the selected picture contact, in playback order. Positive values are late. `source_ms` locates that peak in the untrimmed source.

For a crisp isolated switch, audition `hit.at_peak()` against the original. It returns a new cue for the mix and the final check. The default window extends 20 ms before and 35 ms after the mark. If the result says `multiple`, narrow it with `before_ms` and `after_ms` to isolate the intended stroke. Widen it for `edge`. Choose by ear for rolls, wood, breaths and swells. Leave room for pre-travel when the key is visibly moving down before it stops. If you add your own filters, use `st.contact(dry, hit_s)` on the edited 48 kHz mono or stereo effect with the mark in playback seconds. Check against the final picture again.

For a score edit, pass a stereo 48 kHz array as the bed. `st.music_cut(file, [(0, first_source_time), (cut_frame, new_source_time)], seconds=40, fps=60)` aligns each source instant to the named destination frame, using an overlap before the new beat. Choose compatible phrases and leave room for the original ending. `st.mix_audio(seconds, fps, bed, cues, ducks)` returns a premix for inspection. `st.finish` measures the premix, performs a second loudness pass and muxes stereo AAC with unchanged picture. It measures the decoded true peak with FFmpeg. If that exceeds `max_peak` (default −1 dBTP), it lowers the entire mix and encodes from the original PCM again, up to four attempts in all. A failed peak check leaves the destination free. Read `true_peak_dbtp`, `trim_db` and `attempts` from the returned dictionary. Large gain reductions warrant another listen to the loudest contact. Check integrated loudness and sync again on delivery.

When the master and the effects are yours, compare known recordings against the encoded result. Use the same `Cue` objects as the mix. Keep the original cue sheet.

```python
import json
from pathlib import Path
found = st.sync_cues("launch.mp4", [hit], fps=60)
Path("matches.json").write_text(json.dumps(found, indent=2), encoding="utf8")
```

Pass `matches.json` to `review.py --cues` for the extra timing evidence. The test looks within 85 ms of contact. The delay of a strong match is positive when the take arrives late. Verify both streams start together. For a custom mix, `st.find_hit(program, take, target_s, hit_s)` accepts floating-point stereo samples at 48 kHz and times in seconds. Use the edited take after speed, reversal and filtering. A repeated loop, quiet tail, heavy processing or competing sound can produce weak, ambiguous or incorrect matches. Listen before shifting anything.

### Follow the picture in stereo

For a distinct source moving across the frame, track one physical point or the visible center of a group. Use the final screen projection after the layout and camera moves. Keep separate paths and sounds for two groups moving apart. Leave the score and any unrelated ambience in their own stereo field.

```python
import stage as st

# Absolute picture frame and x in a 1920-pixel composition.
positions = [(350, 958), (355.5, 800), (360, 568), (365, 522)]
dry = st.Cue("audio/latch.wav", 360, 96, 0, .24, -12, "Selection lands")
moving = dry.follow(positions, width=1920, reach=.6)
sound, contact_seconds = moving.sound(fps=60)
```

`follow` returns a copy. The path replaces fixed pan. `reach` sets the strongest balance at either edge, from 0 to 1. Offscreen positions stop at the edge. Frames must strictly increase. The balance interpolates between the supplied positions and holds the first and last outside that interval. Sample fast turns at subframes. Keep each trajectory inside its own continuous shot.

`mix_audio`, `finish` and `sync_cues` use the project rate. Pass that same `fps` to `sound`, `contact` and `at_peak` for isolated checks. The curve follows the edited contact, including a reverse, a rate change or a take trimmed at the start of the film. On a centered mono take the sum of channel powers stays constant. A stereo recording retains its existing left and right content. For a wide recording listen before moving it further. Compare the result in mono and at low volume.

## Check color on a short proof

Use a few representative frames and the **same pipeline** as the final movie, including its muxer. Compare a dark neutral, a pale background and the brightest brand color to your source. On a limited Rec.709 H.264 export with one video track, run

```text
python <S>/review.py proof.mp4 --color-only
```

This reads the stream and tries to separate the MP4 color box from the first AVC header. It writes no files. The expected primaries, transfer and matrix codes are all 1, with a full-range flag of 0. In particular, two unspecified codes (2, 2, 1) can hide behind a correct merged stream report. Check any partial results yourself. FFmpeg builds without `trace_headers` or individual box traces may expose only the combined tags. The full `--web` review makes the same comparison on the final export.

For full-range RGB pixels already prepared for Rec.709 display, the stage uses this FFmpeg output filter. It converts the pixels first, then marks the frames leaving the filter. Carry the same values through the encoder and inspect the muxed file.

```text
-vf "scale=in_range=full:out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709" -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv
```

Convert linear light, HDR, wide gamut or footage in another transfer function appropriately upstream. Tagging alone leaves the underlying values untouched. If a probe disagrees, check how the pixels were made before deciding whether a remux is sufficient.

## Review a delivered file

### Read the script on its own

A launch can pass a technical review while the viewer still has no idea what the product does. Before rendering, separate the actual advertising language from the editor’s descriptions and UI labels. Add `line` to any beat that introduces a visible editorial phrase, including a product demonstration or an effect. Use the actual words. Add a short optional `role` such as “promise”, “exception” or “proof”. Keep `label` as the editor's description. Set `readable` to the first legible frame for that phrase. Set `read_until` to the first frame where that read no longer holds, even if it continues into the next action. Use the actual position of the final change, not the end of the animation curve.

A short plan at 60 fps could look like this.

```json
[
  {"frame":0,"kind":"copy","label":"A selection expands","line":"Keep the last take","role":"promise","readable":40,"read_until":142,"carry":"the highlighted take"},
  {"frame":99,"kind":"action","label":"The edit closes the earlier gap","feature":"Trim","readable":122},
  {"frame":145,"kind":"effect","label":"Two waveforms meet","line":"Even the breath","role":"detail","readable":163,"read_until":236,"carry":"the quiet waveform"},
  {"frame":240,"kind":"brand","label":"The mark locks","readable":261}
]
```

```sh
python <S>/review.py --plan edit.json --seconds 6 --fps 60
```

Use the actual duration of the planned movie. This prints JSON without requiring a movie, an encoder or a network. In the `script` section, read only the lines in sequence. Check how early the purpose becomes clear. Look at the gaps. Which are useful demonstrations? Which are miniature stories about the example? Overlapping intervals count once in `clear_frames`. A dense phrase can generate a timing question based on space-separated words. It cannot determine reading difficulty in every language. No score here can establish quality.

### Time a single line

Open [Phrasing](../assets/phrasing.html) locally. Try **How do you | search | for a sound?** Speak it once and set the three starts by ear. Drag a bar or focus it and use the arrow keys. Click its words to check the arrival. The shaded interval shows how long that group takes to settle. The window is 150 frames at 60 fps.

- **Into focus** puts each group on screen at full size and resolves its lift, color and blur. **Under an edge** brings the lettering up through a mask. Choose **Lead** for how early the previous words start making room and **Centering** for how long the shift takes. Watch the right edge on long additions.
- Select your TTF or OTF to check approximate spacing. With **Add sound**, select a local mono or stereo file up to three minutes and 48 MB. **Clip start** picks the first frame of the 2.5-second loop. The recording plays at the preview speed. Slow playback lowers the pitch.
- Choose **Save A**. Change one thing, then use **Show A** or press **A** outside a field. Both takes keep the current frame and use the same audio. Try an earlier shift and listen at normal speed. Which version lets you read the last group without chasing the first?
- **Save HTML** keeps the current take as one silent, playable 1920 × 1080 shot. Change the words or typeface in Phrasing before saving. The file contains the text, timing and one transparent raster mask per group. It leaves out the font file and recording. Space plays or pauses. Use the arrow keys to step. The output works directly with [Canvas export](tools.md#export-a-canvas-by-frame). In a composite, await `window.cinetic.ready` and call `window.cinetic.words(ctx, f)` to draw just the words on a 1920 × 1080 surface. A color change or retime can use the existing masks.
- **Copy Python** gives you the shaped-line setup, in-points and draw function for [`kinetic.Phrase`](type-and-vfx.md#balance-across-a-short-addition). Set `font` to the same licensed face and call `words(canvas, f)` at 1920 × 1080 with a local frame number. It draws just the ink. Mix the selected sound separately. Use the same onset in the recording. The page runs offline. Keep the shot or code before you reset or close the page.

Keep one to eight groups on a short left-to-right line. Browser measurements can differ from the final shaping. Inspect actual spacing, crossings and hold time in the render. To check several lines together, use a map.

### Play the words before there is a movie

Rehearse with the map alone by adding `--html --out work/rehearsal`. Open the resulting `index.html` in a modern browser. Space plays or pauses on the main view. The arrows step a frame and Shift with an arrow steps a second. Choose a line to jump to its first clear frame. The repeat control isolates that read. Overlaps appear together. Empty intervals stay empty during playback. Green spans mark the union of clear intervals. The right edge of a line in the list shows its time in view. Drag the timeline to pause at a specific frame. Select the time display to keep that exact position in the address. For example, `index.html#film-2@87` opens the second script at frame 87. The link needs the same rehearsal file. A local score must be selected again after reopening.

For several ideas on a common timeline, repeat `--plan` and optionally supply one `--name` per map. Compare the same moment in each treatment by choosing the film name under **Compare timing**. Click a colored strip to try a different position. Shared lines of at least three tokens are listed for comparison. Case and punctuation are ignored. Read the opening of each film as well. A change of nouns can conceal the same script.

```sh
python <S>/review.py --plan a.json --name "Take one" --plan b.json --name "Take two" --fps 60 --seconds 45 --html --out work/read
```

**Add audio** auditions a local track against the words. It plays from zero and stops at the shorter ending. Choose a file for each film. The file stays local and is forgotten when the page closes. Rehearsal type is neutral and fitted to the screen. Check real clarity and contrast in the exported picture. Keep the output directory dedicated to this comparison.

For a real export, run the usual movie review with `--launch --edit edit.json --html`. The **Script** tab lets you isolate each marked phrase and loop its exact clear interval. **Words only** hides the picture and rehearses just those phrases at their actual times in neutral type. Turn it off to test the true font, occlusion and contrast. The script always describes cut A. In **Script**, select a line and open **Frames**. Each row of `words-*.png` shows the preceding frame, first clear frame, midpoint, last clear frame and following frame, in that order. At either end of the movie the nearest picture repeats. Select a cell to see the actual picture in cut A. Check each whole line, especially when an incoming word crosses the previous one. If a column is already blurred or a descender is still hidden, correct the interval or the motion. These sheets use the intervals you supplied. They do not recognize words or judge legibility. The **Reads** tab also includes marked nonverbal actions and results.

**Optional edit map.** Write `edit.json` as an array of the changes a viewer should notice. Add `--edit edit.json` to the review command below. This lets the editor compare a plan directly with images sampled from the actual MP4. Here is a compact example for a short demonstration. Use the real frames of your cut.

```json
[
  {"frame": 0, "kind": "product", "label": "Recognize the session", "sample": 12},
  {"frame": 48, "kind": "action", "label": "Select the second take", "feature": "Takes"},
  {"frame": 112, "kind": "result", "label": "A shorter attack", "sample": 134},
  {"frame": 154, "kind": "action", "label": "Line up the new attack", "feature": "Snap"},
  {"frame": 207, "kind": "result", "label": "Play both tracks together"}
]
```

Begin at zero. Use increasing integer frame numbers. A beat ends just before the next, with the last beat extending to the end of the file. `sample` is an optional absolute frame in that interval. Otherwise the proof shows its middle. The editor assigns a `kind` from `product`, `action`, `result`, `context`, `effect`, `copy` or `brand`. Use `effect` when the demonstration disappears into the effect. A legible working control with a subtle light response still counts as an action. Use `feature` for a recognizable capability whenever useful. Spelling matters. The review counts the first three kinds together and lists stretches away from them. It does not recognize objects or decide which shots work.

With `--html` the **Edit** tab jumps to each beat and loops the chosen interval when loop mode is enabled. **Frames** opens the corresponding sheet, with up to 24 samples per PNG. Check whether each label really describes the image. Change a misplaced sample or fix the shot. Compare `edit-01.png` against `overview.png`. A plan showing only the best frames can hide a long stretch away from the product.


```text
python <S>/review.py launch.mp4 --fps 60 --size 1920x1080 --seconds 40 --max-peak -1 --web --auto --html --cues cues.json --frame 1590 --detail 360 960 540 --width 256 --out proof
```

- Open `proof/index.html` locally. Click a change or cue, step with arrows, zoom, loop or play at quarter speed. The player references the movie by path. Keep their relative locations intact. Browsers can seek imprecisely. Use the exact decoded strips for sign-off.
- **Compare cut** opens a second local movie of the same running time. A is the reviewed export and B is the alternate. The alternate stays in this tab. Choose A or B with the buttons or the letter keys. On pause, compare at the same time. During playback with Loop on, switching replays the loop from its start. Each version plays its own audio. Use the same mix and level for a picture test. Compare with sound muted too. All graphs, timings, frame numbers, edit notes and decoded sheets refer to A. Match the cadence of the two exports to check individual poses. Remove B with × or close the tab.
- `Frames` opens the overview or a sheet at the current position. Pick a sheet and click a tile to jump. With `--detail FRAME X Y`, the native sheet centers a fixed crop on pixel X,Y, clamped to the image boundary. Use `--width` for its width. The scanline PNG stacks the full original row Y over time, six display rows per frame. The first is the earliest. Request several points in one run to share a decoding pass.
- `overview.png` samples the edit across its duration. Each `strip-*.png` shows neighboring frames in reading order. An amber border marks the requested frame. `--radius 12` gives up to 25 pictures per strip. `--at` accepts seconds. A high-resolution single frame can be extracted via FFmpeg with a `select` filter.
- `report.json` lists the exact indices, detected anomalies and technical errors. `delta.csv` pairs visual change and luma with the mono audio peak per frame. For stereo this is the peak of (left + right) / 2 at the file’s sample rate. Opposite channels can cancel. The loudness and true peak readings use the original channels. `--cues` accepts a JSON array or CSV with columns `frame,action`. Contact offsets compare nearby **mix** peaks and whole-frame change. Neither identifies a particular sound. Check the isolated take. Optionally add `evidence,delay_ms,correlation` from source matching. Use `match` with both measurements or `weak` or `ambiguous` with unavailable measurements left blank.
- `--web` optionally checks the specific delivery preset of progressive H.264, yuv420p, limited Rec.709, square pixels, constant cadence and 48 kHz stereo AAC with matching starts. Omit it for other specifications. For RGB delivery to this preset, use an explicit conversion and signal the resulting matrix, range, transfer and primaries. See [the short color check](tools.md#check-color-on-a-short-proof).
- `--minimum 40` tests a lower bound. `--strict-cadence` rejects sustained repeat patterns during clear movement, including common 24, 25, 30 and 50 fps conversions to 60. Very slow movement, blends or a moving overlay can hide duplicates. Review intentional stop motion visually. `--silent` allows an intentional silent cut. `--auto` keeps your chosen strips and looks outside them for additional events. Inspect other listed events explicitly.
- Review suggestions are distinct from technical failures. A low-motion wordmark is expected. An editor needs to decide whether a flash was an intentional cut, a moving object or a corrupt frame. Recheck the whole final mux after any repair.

### Inspect a join

Use the same edit map with `--plan` or `--launch --edit`. Add the fields only where they help. Here, frame 89 belongs to the first beat and 90 to the next. The letter lives through both.

```json
[
  {"frame":0,"kind":"copy","label":"A question about the route","lead":"type","line":"By the river?","readable":18,"read_until":96,"carry":"the bend in the sentence"},
  {"frame":90,"kind":"action","label":"The river becomes a route on the map","lead":"image","motion":"fold","carry":"the same bend","join":[72,90,116]},
  {"frame":136,"kind":"product","label":"See the chosen route","lead":"ui"}
]
```

- **lead** names what the viewer follows in that beat. Choose `type`, `image`, `ui`, `object` or `mark`. The report groups adjacent entries with the same lead in `passages`. Skipped beats break a group. A run of three text, UI or object beats prompts a question about the treatment. A long demonstration can be exactly right.
- **join** contains three zero-based frames, all **inclusive**. Mark the beginning, the authored contact and the first useful result. Put contact inside this beat. The approach or follow-through can cross several cuts. The interval is separate from the reading window, whose `read_until` is exclusive.

In the movie review with `--html`, pick **Joins**, a row, **Loop** and play. Click **Contact** to jump to the white tick at the frame you chose. **Max Δ** jumps to the largest picture change in cut A. This is the greatest average luma difference between adjacent small frames within the interval. A cut elsewhere can dominate this measure. Keep the edit aligned with the actual action and sound.

Open **Frames**. Each row gives the start, an approach frame, **the picture before contact, contact, the next picture**, the release and the result. A very short interval repeats pictures. Click any tile to inspect the decoded A cut at its frame number. Scrub or use the arrow keys to see if the same detail survives. Check the join again at playback speed.

## Choreograph a line and a change of shape

For a launch, start with [the shot method](launch.md). The optional [motion functions](../scripts/motion.py) handle exact positions on screen. They have no built-in visual style. Use the script directory as below. The type example expects a verified regular sans font. The outline example uses NumPy only.

### Exchange a word and an image at native scale

This example makes physical room for a printed image in a short line. It holds a common baseline, centers the visible group using the true ink, exchanges the middle item at frame 90 and lets the outer words release. It returns positions across the whole shutter. Replace the words and timing with the chosen material. Draw a real prepared image or animation into the returned rectangle after the cut. For a different aspect ratio, compute the height from the source width.

```python
import sys
sys.path.insert(0, "<S>")
import lettering as lt
import motion

face = "fonts/Regular.ttf"
words = [lt.shape(face, x).place(66, 0, 562) for x in ("Print", "this", "again")]
old_w = words[1].ink[2] - words[1].ink[0]


def print_exchange(canvas, paint, seconds, frame):
    switch = motion.exchange(seconds * 60, (76, 90, 108), old_w, 202, clearance=14, latch=frame)
    slots = motion.row([words[0], switch.width, words[2]], 960, gap=21, safe=(192, 1728))
    for k in (0, 2):
        canvas.save()
        canvas.translate(slots[k].dx, 0)
        canvas.drawPath(words[k].path, paint)
        canvas.restore()
    middle = slots[1].center
    if not switch.new:
        canvas.save()
        canvas.translate(middle - words[1].anchor()[0], 0)
        canvas.drawPath(words[1].path, paint)
        canvas.restore()
        return None
    y = 540 + 13 * (1 - switch.resolve)
    return middle - 101, y - 73, middle + 101, y + 73
```

Run the width test on every frame, including the widest anticipatory gap. Clip only within the intended parent. For a translating subject, write its true projected width into the layout at each subframe. The layout accepts an array of different gaps. For right-to-left copy, pass already shaped runs in visual order. Keep connected scripts and ligatures together. Design the entire line in its target language.

### Play footage through type

Make one part of a recording visible inside a word. When the letters open, let the same action continue at full size. Use a short approved take and [find its frame numbers](tools.md#read-every-other-frame). With [footage.py](../scripts/footage.py) **first is inclusive, stop is exclusive**. The take follows the source presentation timestamps, including variable frame durations. Give the exposure a fractional mask position and the picture a single held time for the whole output frame.

```python
import footage as ft
import graphic as g
import lettering as lt
import skia as sk
import stage

screen = (0, 0, 1920, 1080)
word = lt.shape("fonts/Medium.ttf", "together").place(
    333, 960, 540, align=.5, center_ink=True
).path
with ft.clip("team.mp4", 42, 108) as take:
    def shot(seconds, frame):
        surface = sk.Surface(1920, 1080)
        canvas = surface.getCanvas()
        canvas.clear(0xFF101218)
        picture = take.at(frame / 60)
        # One circular opening joins the lettering and the full frame.
        path = sk.Path(word)
        p = min(1., max(0., (seconds * 60 - 18) / 19))
        if p > 0:
            opening = sk.Path().addCircle(960, 540, 1110 * p * p * (3 - 2 * p))
            path = sk.Op(path, opening, sk.PathOp.kUnion_PathOp)
        ft.fill(canvas, picture, path, box=screen)
        return g.rgb(surface.makeImageSnapshot())

    stage.render(shot, "proof.mp4", 1, samples=3, threads=2)
```

This one-second example assumes a 60 fps source. Aim the opening at a meaningful point in the word. Use a union to preserve holes until the opening touches them. At full coverage compare the result against the same source frame with [seam](graphic-tools.md#compare-both-sides-of-a-cut). For an animated coverage mask use `g.cover(canvas, alpha, ft.paint(picture, screen))`.

- **Fixed picture.** Reuse the same box. Normalized `focus` on the source meets `pin` in the box as far as the crop allows. `zoom=1` is minimum cover. Anything that moves outside the box is clipped by `fill`.
- **Moving picture.** Omit the box to fit the picture to the changing ink bounds. Keep a fixed aspect ratio for the window if the crop should stay still.
- **Timing.** `take[57]` is absolute source frame 57. `take.at(0)` gives the first frame of the trim. For an insert at frame 600 use `take.at((frame - 600) / fps)` while that take is on screen. Outside the trim it holds the nearest end. Keep the source audio on the edit timeline.
- **Budget.** Use a trusted local opaque SDR movie with square pixels, FFmpeg and ffprobe. The temporary file takes four bytes per decoded pixel per frame, about 522 MiB here. Set `width=960` for lighter previews, `folder=...` for a scratch drive or `max_mib=...` to adjust the 1024 MiB limit per open take. Only the last requested image stays cached in memory. Exit the block to release the file.

### Let a line of type travel with the material

Suppose a strip of paper feeds through a scanner. The printed name follows the paper until the ink separates. During the bend, keep a word rigid and derive its position from the actual curved edge. The distance is in output pixels. A short physical span responds to small turns. A span near the word width lets a whole word bank gently. Shape first, then move the ink with a single pose. This preserves kerning, connected letters and the thickness of the strokes.

```python
import sys
sys.path.insert(0, "<S>")
import numpy as np
import lettering as lt
import motion
from stage import Pose

face = "fonts/Regular.ttf"
x = np.linspace(80, 1840, 481)
edge = motion.Polyline(np.column_stack((x, 560 + 69 * np.sin(x / 343))))
run = lt.shape(face, "Paper").place(62, 0, 0)
anchor = run.anchor(0.5, 1)
width = run.ink[2] - run.ink[0]


def on_paper(progress):
    px, py, theta = edge.pose(330 + progress * 1060, width, offset=-20)
    return Pose.focus(anchor, (px, py), angle=theta)


# Test projected ink against a fixed scanner control throughout the movement.
times = np.linspace(0, 1, 481)
bounds = [on_paper(float(t)).corners(run.ink) for t in times]
control = Pose().corners((1034, 702, 1196, 780))
gaps = motion.quad_gap(bounds, control)
tightest = int(gaps.argmin())
assert gaps[tightest] > 12, (times[tightest], gaps[tightest])
```

Draw with the pose translation and angle in radians. A positive offset points down for a left-to-right horizontal path. `edge.at(s)` returns the point alone. `edge.pose(s, footprint)` also accepts arrays of distances. An open path rejects travel beyond its ends by default. Give `at` or `pose` the option `extend=True` to travel on the first or last tangent as far as the shot requires. For a wheel or a continuous loop, pass `closed=True` and let distance continue through the seam. Use `np.unwrap` before interpolating a series of returned angles.

`quad_gap` checks convex projected bounds in perimeter order. Zero means contact, a negative gap means overlap and a positive value is the nearest distance. Sample the full shutter where movement is fast. Include the outer stroke, bevel or shadow when it matters. Test the interval around the tightest pose again at higher density. Keep intentional crossings explicit, with the right occlusion order. The gap describes the bounds. A counter or other transparent opening still needs an ink-level check.

### Change a printed shape into an opening

Pin real points on the outgoing contour to corresponding points on the next one. Use the same coordinates on each side of the edit, including any parent transforms. Set one to four important landmarks by their **vertex indices**. The first pair establishes a seam. The paths close automatically. A repeated last vertex matching the first is ignored.

```python
import numpy as np
import motion

label = [(760,466),(1160,466),(1160,614),(760,614)]
opening = [(817,415),(1082,415),(1136,469),(1136,665),(817,665)]
edge = motion.contour(label, opening, pins=[(0,0),(1,1),(2,3),(3,4)], spacing=4)
arrival = 2.4 + (edge.start[:, 0] - 760) / 400 * .08


def opening_at(t):
    phases = motion.sweep(t, arrival, duration=.27, attack=.36)
    return edge.at(phases)


for t in np.linspace(2, 2.55, 60):
    assert motion.area(opening_at(t)) > 0
assert np.allclose(opening_at(2.6)[list(edge.pins)], np.array(opening)[[0,1,3,4]])
```

The algorithm pairs normalized arc lengths between landmarks, keeping the vertices of each source at the endpoints. Winding is aligned automatically. An outline with holes needs a separate loop for each counter and the right fill rule. Inspect the intermediate poses. Signed area alone cannot detect self-intersections. Reposition pins, stage a covered cut or use a true solid if the intermediate form folds incorrectly. A scanned or animated material needs its own space. The outline can clip that space without stretching its contents.

### Lead with the change in material

Use actual field values, for example distance from a physically moving edge or the order in which ink reaches the surface. Precompute them outside the render loop where possible. Return coverage and an optional narrow response that disappears at both endpoints. Keep both confined to the actual subject.

```python
import motion
import numpy as np

def reveal_print(arrival_map, paper_mask, t):
    fill, front = motion.ridge(arrival_map, t, softness=1.5, band=2.2)
    return fill * paper_mask, front * paper_mask

y, x = np.indices((96, 160), dtype=np.float32)
order = np.hypot(x - 58, y - 45)
mask = (y >= 7) & (y < 89)
ink, wet_edge = reveal_print(order, mask, .52)
assert not wet_edge[0].any()
offset = motion.center_mark([(12, 5, 96, 89), (112, 16, 375, 77)], frame=(1920,1080))
```

Use floating-point masks in [0,1]. The field, softness and band width share units. For a hard cellular arrival, [stage.reveal_mask](../scripts/stage.py) applies an ordered reveal over the cells of an existing mask. Use the moving band only for a material consequence. A generic bright outline is rarely necessary. For the final signature, pass tight visible bounds to `center_mark`. Apply its returned translation to the group exactly once. Set the settled position at the last clear pose and keep it through the closing hold.

### Let the tip leave the mark

One frame of fast motion can move the tool dozens of pixels. Stamping once per frame leaves gaps. Animating a separate wipe can put the ink ahead of the tool. Use `motion.imprint` to solve when the moving tip first touches each sample. Feed the same path to the tool and the mask. For a flexing bristle, record its end after deformation. If the page moves, work in coordinates attached to the page and project the result with it.

```python
import motion

# Absolute frame, x, y and contact radius, with one list per bristle or stroke.
tips = [
    [(56, 703, 488, 2), (60, 785, 453, 8), (67, 972, 486, 0)],
    [(56, 701, 501, 1), (60, 782, 469, 3), (66, 944, 492, 0)],
]
paper = motion.imprint(tips, (300, 80), origin=(690, 435), samples=2)
ink, glint = paper.at(60.25, develop=.4, wet=3)
assert ink.shape == glint.shape == (80, 300)
assert ink.any() and glint.any() and not ink[:, -70:].any()
assert not paper.at(72, develop=.4, wet=3)[1].any()
```

Bake once. Sample `at` with the actual fractional exposure time. Coverage rises over `develop`. The second mask decays over `wet` after that. Both use the time units of the input. Mix the pigment with the first mask and let the second affect surface roughness or reflected light. The second mask already includes coverage.

Positions and radius interpolate linearly. Sample curves more densely at bends. Split the list on every lift and make a separate imprint for a new coat. Every pass over an existing mark within one imprint keeps the earliest contact. Use a tight crop. At two samples per axis the cached times alone take about 63 MiB for a full 1080p surface.

## Test the opening without a title or a soundtrack

Ask what a viewer can tell from the pictures alone. For a first impression, withhold the brief and even the filename. The [study utility](../scripts/study.py) needs Python 3.10+, NumPy and FFmpeg including ffprobe. Use local films with one timestamped packet per picture.

```sh
python <S>/study.py launch.mp4 alternate.mp4 --first-look --out work/look
```

Start with `01-open.png`. Its sixteen pictures divide the first six seconds into equal slots and show the middle of each. For films under 18 seconds the opening takes the first third. At the size of a phone, can you name the product, its promise and who might care? Write that answer down before looking at `01-rest.png`. The second grid samples the remainder in 25 slots. Does the example reinforce the promise? How does it end? Compare another film in the same order. Look for an advertising line that only makes sense if you have already seen the brief.

The numbers follow input order. `times.json` lists the zero-based frames and actual presentation times in each grid. Long holds can repeat. The grids add no filenames or annotations to the pictures. They still show the original footage. Keep them private. Sparse stills can miss a critical word or a smooth transfer. Check any concern in continuous playback at full speed before changing the edit.

## Read every other frame

Use this for a detailed motion study of a supplied film or an export of your own. The input is an existing local movie. The utility streams pictures in presentation order. It needs NumPy, FFmpeg and ffprobe. Use a fresh folder each time. **Keep the sheets private.** They include source artwork.

```sh
python <S>/study.py sample.mp4 --every 2 --out work/survey
python <S>/study.py montage.mp4 --every 2 --panel all --out work/four
python <S>/study.py montage.mp4 --every 1 --panel br --span 70 103 --out work/corner
python <S>/study.py sample.mp4 --every 2 --span 95 161 --region .22 .4 .78 .6 --html --out work/change
python <S>/study.py sample.mp4 --every 1 --span 135 145 --ink dark --region .42 .44 .64 .55 --out work/word
```

Start from an overview or a normal-speed viewing. Choose the most useful second and ask what a viewer has already seen in the preceding one. Read a sheet left to right, then top to bottom. The number under each frame is its zero-based position in the original. The reading on the right is elapsed time in seconds. Make a note of each line's first readable frame, last quiet frame and first interruption. Follow the subject through the same interval. If the words hardly move, pay attention to the space around them.

- `--every 2` shows frame zero and every second picture. `--span 70 103` starts at frame 70 and stops just before 103. `--every 1` gives every native presentation. Use it through the transfer itself. With a span of at most 160 pictures the long side can reach 448 pixels. The wider survey uses up to 192. Consecutive frames can be identical. Always compare elapsed time when the two films run at different rates.
- `--panel all` treats equal quarters independently. You can also choose `tl`, `tr`, `bl` or `br` for top left, top right, bottom left or bottom right. Each panel keeps the original frame numbers and clock. Check where each clip actually loops.
- `-check-` sheets add the last frame if needed and possible one-frame changes that fell between samples. These are candidates where two adjacent image differences are large and the pictures on either side are more alike. A tiny change in one corner or a fast moving edge can escape the test. Always inspect the actual joins.
- `sequence.json` lists the sheets and positions for each input in order. Within each view, `frames` and `extra` give the source numbers in the regular and check sheets. `motion` gives the mean absolute change across the three preview channels since the previous native picture. Times and motion both start at the requested first frame. The first difference is zero. A sequence of cuts, a camera move and an exposure change can produce similar readings.

Add **`--html`** to open the sampled sheets as a silent sequence in the output folder’s `index.html`. Use the source and panel menus, step with the arrows and press Space to play. Mark the first clear picture with **I** and the last with **O**. Playback loops between the marks. **X** clears them. The elapsed time includes both endpoints at their original timestamps. Use `--every 1` for exact choices. Larger strides hold a sampled drawing until the next available one. The chart and averages still use adjacent source frames, even between samples. Playback can skip drawings under load.

Open a range directly by adding `#in=101&out=147&at=117` to the page address. The player snaps to available pictures in the first view. A range helps compare the length of a readable phrase with the much shorter motion at a cut. The lines share a scale within a view. Check the percentages when comparing views.

To compare **a phrase with its surroundings**, use `--region` with fractional left, top, right and bottom edges. Within each view, `zones.inside` and `zones.outside` give the fraction of each area that changed from the preceding native frame. A pixel counts if any channel in the preview moves by 22 or more out of 255. The first difference is zero. When the box takes the whole view, outside values are null.

Look at the `-zones-` sheet. Each row has the previous picture, the changed pixels and the current picture. Amber shows changes inside the box. Blue shows changes around it. The printed frame number is the current picture. The sheet selects the largest positive lead on each side, even between regular samples. A side that never leads gets no row. The same pairs in the HTML player let you jump to the exact picture and step left to see the one before. See `zones.frames` for the corresponding frame numbers. Study the visual cause. A wipe over the whole scene and a word coming into focus can both make a large change in the box. This test follows fixed screen space. It cannot infer language or readability.

To measure a **single isolated word**, choose a short interval. Give `--region` as fractional left, top, right and bottom edges relative to the chosen view. Give the letters a little room on every side. Use `--ink dark` for dark type on a light field or `--ink light` for the reverse. This uses up to 448 pixels on the long side and measures every position in the interval, even when only some are printed. Inspect `ink` in `sequence.json`. Its first row corresponds to `first`. The bounding edges are preview pixels, with right and bottom exclusive. The center and size are percentages of the **whole view**. `box` is null for an empty selection. Check any `touches_region` result for clipping.

The estimate uses a luma threshold at 128 out of 255. It includes anything else of similar brightness in the selected area. A colored edge, soft focus, an added descender or another word can shift the measured center. Verify the silhouettes on the sheet. Use an actual glyph edge to judge baseline drift. For example, if the x center goes from about 52.6 to 51.3 to 50.7 percent over three pictures and height barely changes, try one full-size group with a short horizontal settle. Check the surrounding motion before committing to that interpretation.

## Compare two moments

Pick one visible event in each cut. When does a letter first clear the incoming picture? When does the tip meet the paper? Put that event at zero on both clocks. You can compare two experiments on the same brief, two passages in one film, or your proof against an admired transition.

```sh
python <S>/study.py wide.mp4 narrow.mp4 --pair 75 118 --before .45 --after .75 --out work/entrance
```

Here frame 75 in `wide.mp4` and frame 118 in `narrow.mp4` are aligned. Both are zero-based. Use a new folder for each run. You can pass the same file twice. Supply `--sound` to include private stereo excerpts from the first audio track, when present. Source files stay in place. The command creates local copies of selected pictures and optionally sound, so keep its output out of source control and published work.

For a four-up reel, add `--views br full` to take the bottom right example from the first film and the full image from the second. Use `tl`, `tr`, `bl`, `br` or `full` on either side. Each side keeps its source frame numbers. Audio still belongs to the whole reel.

Open `work/entrance/index.html` and use the arrows. Press **0** to return to the shared instant. Try muted, then with one soundtrack at a time. Look for an anticipation that begins late, a change of direction during the cut, a premature wobble or a reaction that stops too early. If both shots work on their own, try changing their order. A good transition can depend on what the audience has already learned.

**Compare the words to their surroundings.** Press **D** and drag over each image to mark two independent reading areas. Include the space the words need throughout the gesture. The graphs now show the share of pixels that changed inside each box. Press **D** again to compare what changed *around* them. A third press restores the unmarked images. Watch the scale at the right of the legend. Soon after an entrance, the line can stay almost still while the frame around it changes rapidly. Step through the source frames to identify what you could actually read.

For example, one edit lets the noun move before the illustration arrives. A later cut keeps the word still and moves the image through it. Align on the first frame where you can identify the subject. Step back to see what prepared your eye. Count the milliseconds for each letter to clear the picture. Choose a version based on legibility and the intended surprise. Copy none of the reference artwork.

- The timeline covers the overlap of both excerpts. It steps whenever either file presents a new picture. A slower or variable-rate source can hold while the other advances. Events within two microseconds can share a step when both pictures are retained. The PNG sheets show the pairs in reading order. An amber border marks the origin. `pair.json` records relative times, frame numbers, sheet positions and measurements.
- The graph and optional dot use adjacent native presentations, reduced to at most 544 pixels on the long side. Longer passages use smaller images to bound memory. The two rows of the graph share one scale. A pixel counts when any 8-bit channel changes by at least 22 levels. The dot shows the center of the changed pixels. A dissolve or two opposing motions can put it far from the subject. Check the actual moving edge in the original file.
- The boxes snap to a six-pixel grid at preview size. Each percentage uses the actual pixel count in its region, including partial cells on an edge. A box in a fixed position will also count a change of background. These values do not identify letters or measure their speed. In `pair.json` each source track has a `tiles` map by frame number. Decode a value from base64 as one unsigned byte per cell in row-major order. Missing entries mean no measured change. A held step adds none.
- The audio reading is the peak for each interval, including times when the image holds. Looping is a listening aid. A browser can skip pictures, and the track can lag behind the screen. Use [the review workflow](tools.md#review-a-delivered-file) for sound measurements and full-size details.
- Limit the comparison to one movement. The utility accepts up to six seconds and can ask for a smaller window to limit memory. It needs FFmpeg, ffprobe and NumPy. Optical tracking is optional for general study and unused here.

## Measure a motion reference

The optional [study utility](../scripts/study.py) streams frames at a maximum of 352 pixels on the long side. It reads presentation timestamps from local movies with one packet per picture. Provide Python 3.10+, NumPy and FFmpeg including ffprobe. For optical tracking also install `opencv-python-headless` in the project environment. When absent, automatic mode skips tracking and marks the result as unavailable. `--tracking on` requires it. Use a new path for the output.

```text
python <S>/study.py reference.mp4 launch.mp4 --out work/movement.json
python <S>/review.py launch.mp4 --web --fps 60 --seconds 45 --edit edit.json --launch --html --out work/launch-review
```

- `changes` lists up to eight high-change frames at least 0.6 seconds apart. Inspect nearby frames with `--frame`. Measurements every tenth of a second compare to the closest available picture. A pixel counts when any decoded channel changes by at least 22 levels. The short interval can miss a whole transition. Step through selected joins at source cadence.
- `scale_runs` lists several consecutive tenth-second intervals where a broad set of tracked points grows or shrinks in one direction. Each interval must show a change above 1.4 percent with a cumulative log-scale magnitude of at least 0.073. `nearby_reversals` lists opposite directions within 1.5 seconds, including changes on different sides of a cut. A moving object may trigger this. Textureless backgrounds or a sharp cut can defeat point tracking. `tracked_fraction` shows how often a fit was available. Treat every candidate as an invitation to look.
- `final_image` estimates the visible union on a uniform field. Offsets are percentages of full width and height, positive to the right and down. This estimate cannot recognize brand artwork or account for grain, text, compression and optical alignment. `quiet_tail_seconds` measures from the last adjacent change covering more than 0.1 percent of preview pixels. Confirm the full-size mark stays centered through the last frame. A gentle drift can fall below the threshold.
- With `--launch --edit`, optional string fields `carry` and `motion` describe the visible connection and the dominant movement. Set `readable` to the absolute frame where a new detail first becomes clear within that beat. The Edit tab displays these notes and review questions for repeated pushes and pulls (`push`, `pull` or `zoom`), an unclear connection, a short read or the last mark. Review the images. These are observations you supply.
- In the **Reads** tab, choose a row and enable Loop to test just the interval where you can read the words or recognize the result. The green line shows the stated interval. Slow down to verify both edges, then check the time at full speed. By default it ends at the next beat. If the words become hard to read early or stay clear through the next action, supply `read_until`, the first frame outside that clear interval. For a hold to the end use the total frame count. It must come after `readable`. Separate intervals may overlap. The **Edit** tab still loops the underlying action.

A compact example at 60 fps follows. Extend the map to the actual edit. Only use `readable` when the material has a clear point of arrival.

```json
[
  {"frame":0,"kind":"result","label":"A print comes off the press","motion":"feed"},
  {"frame":52,"kind":"copy","label":"Words make room","carry":"the printed image","motion":"reflow","readable":69,"read_until":123},
  {"frame":90,"kind":"effect","label":"The print takes the middle position","motion":"exchange","carry":"upper edge of the print"},
  {"frame":128,"kind":"action","label":"Adjust the crease","motion":"fold","feature":"Score"},
  {"frame":194,"kind":"brand","label":"The crease lands inside the mark","readable":224}
]
```

In this example, the picture moves in at frame 90. Both words are already clear at frame 69. The picture only covers them at frame 123. Check frames 69 through 122 as one 0.90 s interval, including the 33 frames when both actions share the stage. If the picture breaks the reading order earlier, move `read_until` back to the first interruption.
