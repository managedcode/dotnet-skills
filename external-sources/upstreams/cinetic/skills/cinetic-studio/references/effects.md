# Effects for a moving edit

Start with two useful images. Draw the frame halfway between them. Which part could only have come from this product? Keep that part recognizable. Change the surrounding scale, density, depth or material decisively. Choose the fastest transfer that still allows the viewer to connect the two states.

## Cut for momentum

**Give the first two seconds a miniature story.** A viewer sees the specific material, an intervention, then a different state. One of those pictures can carry the name. A setup sentence on a bare field is expensive. Try opening halfway through the action. Use one clear subject and leave a path into the next image.

**Plan the busy part and the quiet part together.** Speak the copy once. Put a mark at each new idea. Between consecutive marks, draw the *additional* visual events the eye can follow without reading again. A phrase may need 1.2–1.8 s. The edit can deliver three consequential changes underneath it. For a lively passage, try an arrival within 0.25 s, a variation 0.25–0.55 s later, a full composition change within 0.8–1.4 s, then one longer payoff. Give a genuinely hard read more time. Break the pattern as soon as it becomes predictable.

**Vary the size of the change.** A useful sequence might have a tiny ink change, an edge taking the entire frame, several tightly spaced choices in a fixed location and a clean hold on an unexpected result. Alternate full-bleed motion with precise detail. Constant small movement inside a stationary panel will still feel slow. A cut can replace a second of travel when a viewer already knows the destination.

**Build an original sequence.** Choose complementary operations below. Design one central transformation specific to the brief and let other effects prepare it, finish it or answer it later. Use the actual photograph, mark, note, number, material, graph or selection as the input. Preserve the typography and interface of the product. A string of unrelated effects is easy to recognize.

## Choose a movement

These timings come from stepping through motion graphics at source cadence. They are trials at 60 fps. Scale through seconds. Use the same decisions in a different renderer if the project calls for it.

| Job | Motion to try | Tool |
| --- | --- | --- |
| Connect two views of one thing | Match an internal detail. Collapse the old view over 6–8 frames. Cut on the coarsest grid. Recover detail over the next 8–12 frames. | [Resolution cut](effects.md#resolution-cut) |
| Grow an action into a whole scene | Use the actual selection to order a broken edge. Let an accent ride just ahead of it. Settle the destination while its edge is still leaving. | [Advancing matte](effects.md#advancing-matte) |
| Let content take over a line | Open a measured gap over about 10 frames. Cut to the new item already inside it. Drive the sides apart rapidly while the item stays sharp. | [Open a seam](effects.md#open-a-seam) |
| Resolve many changes in quick succession | Start related columns or rows several frames apart. Move the longest distance at maximum blur. Let them arrive in new positions within 16–30 frames. | [Moving bands](effects.md#moving-bands) |
| Show that the same material is used again | Release actual ink from one contour. Carry it across a short distance. Resolve precisely into the new shape over 18–30 frames. | [Ink transfer](effects.md#ink-transfer) |
| Add emphasis without moving the whole sentence | Arrive at near-final size. Resolve a small shift and local softness over 6–12 frames. Let the next group start before the last one fully settles. | [Focus](effects.md#focus) |
| Present variety under a single thought | Accelerate actual examples past the edges of a protected read, one every 5–12 frames. Interrupt the flow on the choice. | [Passing images](effects.md#passing-images) |
| Make a small event travel | Charge a real contour in 3–5 frames. Start the response at contact. Let light fall off across 10–18 frames while the response continues. | [Light on contact](effects.md#light-on-contact) |
| Let a new color travel through a word | Keep its edge continuous on the letters while the margins break up into printed dots. | [Hold the edge on type](effects.md#hold-the-edge-on-type) |

### Run the toolbox

The standalone [compositor](../scripts/fx.py) takes matching NumPy `uint8` RGB or **premultiplied** RGBA crops. Supply masks as 2D float coverage in [0,1]. Use tight crops with room for travel and blur. A hold on either side gets exact source pixels. Use the unmodified letters and logo at rest. Add fixed controls or text **after** warping imagery. The examples below assume `import fx` from the skill's `scripts` folder. Build reusable objects once per shot.

Use NumPy and OpenCV (e.g. `opencv-python-headless`) to [generate a local effects player](../scripts/fx_preview.py) or a contact sheet. Add FFmpeg for a silent MP4. Use new paths. Each operation gets 96 frames at 60 fps. The long holds help compare frames. Choose your own timing for the finished film and replace the test plates with the product’s material.

Open `moves.html` in a browser. Use 1–9 to select an operation, space to pause, arrows to step or Shift and an arrow to move six frames. The buttons under the timeline jump to three useful moments. Pause to keep the current frame in the address, e.g. `#halftone/43`. The HTML includes all its frames as WebP sheets, up to 640 pixels wide per pose. For a smaller file use `--width 320` or preview just one operation with `--case transfer`.

```sh
python "<S>/fx_preview.py" --html moves.html
python "<S>/fx_preview.py" --sheet operations.png
python "<S>/fx_preview.py" --movie operations.mp4 --width 960
python "<S>/fx_preview.py" --case transfer --movie one.mp4
```

### Resolution cut

A montage can become a single image without dissolving the two pictures together. Register the detail the viewer cares about and keep the grid origin there. At frame 7 switch both the plate and the sound texture. Do not mix samples from opposite sides of the cut. For a small selection moving across one image use [a local pixel pass](type-and-vfx.md#a-different-job-for-each-effect).

```python
# i is the output frame relative to the beginning of the change.
plate = fx.coarse_cut(old, new, i / 17, origin=(cx, cy), cell=48, peak=7/17)
```

### Advancing matte

A small matrix can turn into an image, then back into one selected value. Begin in a real shape. A value field from the product can replace the silhouette. Use `fx.Front(order)` where a smaller value goes first. Use a short edge. Keep any accent in the actual palette.

```python
front = fx.Front.from_mask(selection, cell=13, jitter=.065, seed=7)
plate = front.cut(old, new, t, softness=.025, width=.055, ink=accent_plate)
# To protect pixels outside the operation, restore the original there.
plate = fx.matte(old, plate, editable_region)
```

### Hold the edge on type

The edge of a color change can break into print dots at the margins. Where it crosses lettering, keep one clean boundary. Prepare two aligned frames with the **same type** in opposite colors, then use one field on both the words and their surroundings.

```python
# Once per shot. Protect the whole vertical reach of the moving text.
y, x = np.indices((height, width), dtype=np.float32)
order = x / width + .06 * np.sin(y * 6 / height)
print_edge = fx.Halftone(order, cell=12, spread=.14)
read = np.clip((.31 - abs(y / height - .5)) / .12, 0, 1)
# At each sample. t runs from zero to one.
coverage = print_edge.at(t, protect=read)
plate = fx.matte(dark_on_light, light_on_dark, coverage)
```

A protection value of 1 keeps the original edge. Color still changes there. A value of 0 lets the dots grow freely. `cell` sets the pitch in pixels. `spread` controls how long a dot takes to fill its cell relative to the field's time range. Check the narrowest strokes on a phone and watch for moiré after encoding. [Preview this move](../scripts/fx_preview.py) with `--case halftone`.

### Open a seam

For a line of type, [reserve a real slot](tools.md#exchange-a-word-and-an-image-at-native-scale). The surrounding words begin moving first. Change the contents of that slot on a cut. Let the artwork itself open onto a large view of the same subject. Match the first exposed detail to the old position. The new image stays in register. Lower the bend for a precise mechanical joint.

```python
plate = fx.split(artwork, inside, t, pivot=.46, axis="x", bend=.32, roll=.25)
```

### Moving bands

Cut along measured edges. A chart, a contact sheet or a strip of frames can drive its own replacement. Give a lead to the selected region. The cut list holds the **interior** boundaries in pixels. With `axis="x"` use horizontal rows moving horizontally. With `axis="y"` use vertical columns moving vertically. A soft slicing sound can bridge several impacts.

```python
plate = fx.bands(old, new, t, cuts=[row1_y, row2_y, row3_y],
                 order=[.45, 0, .35, 1], lag=.43, blur=24, direction=-1)
```

### Ink transfer

Use matching padded alpha crops. Match scale and optical weight before beginning. Set the trajectory from the direction the new material needs to travel. During flight the shape may stop reading for a few frames. Avoid long stretches of unrecognizable points. Use `move.points(t)` to emit your own tiny strokes or squares. Keep points clear of adjacent copy.

```python
move = fx.Transfer(alpha_a, alpha_b, count=4400, bend=(32, -24),
                   spread=6, stagger=.24, seed=2)
plate = fx.matte(ground, foreground, move.at(t, sigma=1.35))
```

### Leave a trail

Choose one physical consequence of the action. A dragged word can leave thin streaks behind the actual strokes. A whispered syllable might shed a little of its ink as it falls silent. Keep the settled title sharp. Isolate a padded crop and reuse the same samples through the shot.

```python
import numpy as np
import fx

def weather(alpha):
    # alpha is a padded, local 0..1 mask. Set this up once.
    random = np.random.default_rng(128)
    lengths = 6 + 86 * random.random(alpha.shape[0])**3
    behind = fx.wake(alpha, lengths, direction=1)
    xy = fx.ink_points(alpha, 4000, seed=3)
    drift = random.uniform([-10, -52], [10, -4], xy.shape)

    def lift(t):
        grains = fx.deposit(xy + t*drift, alpha.shape, weight=4*t*(1-t))
        return 1 - np.exp(-grains)

    return np.maximum(behind - alpha, 0), lift
```

`wake` uses one distance per row, measured in pixels for a fall to 1/e. A single distance also works. A rightward move trails to the left. For upward motion set `axis="y", direction=-1` and use one distance per column. Travel with the moving outline and ramp the effect down as speed falls.

`ink_points` returns fractional pixel indices (x, y). The center of the upper left pixel is (0, 0). `deposit` distributes them over neighboring pixels in a (height, width) crop. Overlaps can exceed one. The example compresses that density to coverage. Use one nonnegative weight or a weight per point. Make room for drift, including any blur. Use [graphic.cover](graphic-tools.md#paint-moving-ink) for colored ink or `fx.matte` for two image plates. Check the compressed preview for flicker and lost fine detail.

### Focus

For a new word group, give its last position to the typesetter first. Bring in the grouped ink on the established baseline. Keep the rest of the line sharp. For a larger change in depth, finish the focus shift on a selection as something nearer passes out of frame. Keep the incoming layer absent until its start frame. At zero it is already visible. For a run crossing another element, [check the actual ink](type-and-vfx.md#protect-a-line-while-something-crosses-it).

```python
if frame >= arrival:
    patch = fx.rack(padded_rgba, (frame-arrival)/11, shift=(16, 0), sigma=5)
    plate = fx.over(plate, patch, (left, top))
```

### Passing images

Use actual content. Send two sets of images on separate paths at different depths. The first can accelerate while the other brakes. Vary velocity on a phrase boundary. One anchored word can stay almost completely still. Cut directly from a moving selection to the same full image. `stamp` expects centered, premultiplied tiles. Use pixel travel over **one frame**. Draw far to near and check the smallest projected gap.

```python
x, y = path(frame)
dx, dy = path(frame + .5) - path(frame - .5)  # path returns a NumPy pair
plate = fx.stamp(plate, tile, (x, y), scale=.84, angle=-4, travel=(dx, dy),
                 shutter=.42, sigma=1.3)
```

### Light on contact

Put the light where two materials touch. An edge drawn from the subject can illuminate a nearby surface. Use `spill` on an opaque sRGB plate. It spreads energy in linear light from a mask. Give the first active state a separate exposure so the light cannot obscure it. Fade the emitter completely and compare the last frame to the clean UI.

```python
coverage, rim = front.at(t, width=.06)
plate = fx.matte(old, new, coverage)
plate = fx.spill(plate, rim * silhouette, (91, 158, 255), radius=42, gain=.8)
```

## Review the weak seconds

```sh
python "<S>/tempo.py" proof.mp4 --out pace.json --tail 1.2
```

[The tempo check](../scripts/tempo.py) samples a 192-pixel preview every 100 ms using presentation timestamps. It compares frames 200 ms apart. A pixel counts if any channel changes by more than 16 code values. The reported medians describe frame area, not edit counts. `--tail` excludes the stated final hold. `--window` sets the length of the suggested review passages. The JSON includes frame numbers and a central half-width, half-height region.

Watch the two weakest windows at speed beside the strongest. Find where the viewer has already understood the shot. Cut there, start the next event underneath the read, or show a second consequence. Keep deliberate rests. Several seconds of the same structure with only a timer, caret or tiny local edit deserve a new composition. Test a rapid passage without sound too. If the words become hard to follow, shorten the sentence or give it a fixed place. A pan, noise or pulsing background can inflate motion and add no information. Inspect any flashing or repeated high-contrast reversals. The measurement is an editing aid, never a quality target.
