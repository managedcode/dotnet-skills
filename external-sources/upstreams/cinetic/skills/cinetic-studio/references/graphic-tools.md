# Graphic tools

[Choose the relationship](motion-design.md#choose-the-handoff) in the film. Use the short setup below with **one** example. Every section can be tried independently. Replace the sample copy, timing, gesture and art with your own. The Python helpers are optional.

| Job | Example |
| --- | --- |
| Direct the read | [Follow a phrase](graphic-tools.md#follow-a-phrase), [give the entrance a shutter](graphic-tools.md#keep-the-word-sharp-at-rest), [stagger a movement](graphic-tools.md#vary-just-the-starts) |
| Keep the sentence continuous | [Open one slot](graphic-tools.md#make-an-opening), [rewrite two parts](graphic-tools.md#rewrite-a-line), [change the weight of a word](graphic-tools.md#let-pressure-change-one-word) |
| Animate a stroke | [Fit a line of type](graphic-tools.md#let-the-line-follow-the-subject), [correct a curve](graphic-tools.md#revise-a-stroke-while-it-is-being-drawn), [print on a ribbon](graphic-tools.md#keep-artwork-and-lettering-on-one-surface), [paint](graphic-tools.md#draw-part-of-a-textured-stroke), [unroll](graphic-tools.md#unroll-a-painting-into-a-control) |
| Carry a shape into a new image | [Match outlines](graphic-tools.md#give-a-stroke-another-job), [keep counters open](graphic-tools.md#keep-the-opening-inside-a-letter), [open a stroke](graphic-tools.md#fill-the-frame-from-a-stroke), [change two layers at one edge](graphic-tools.md#coordinate-a-crossing), [merge ink](graphic-tools.md#paint-moving-ink) |
| Move a shot through lettering | [Hold the projection](tools.md#play-footage-through-type), [change the ink in print dots](effects.md#hold-the-edge-on-type) |
| Arrange a group | [Protect the reading space](graphic-tools.md#move-a-collection-around-the-read) |
| Check a transition | [Spot collisions and covered letters](graphic-tools.md#check-a-moving-line), [measure a join](graphic-tools.md#compare-both-sides-of-a-cut) |

## Set up the drawing

Use the [local Python environment](tools.md#keep-type-sharp-through-a-camera-move) for this project. Place the installed skill’s `scripts` directory on the Python path. The drawings below use pixels on a 1920 × 1080 canvas. Supply a licensed, regular-width sans. The shared variables and imports for any one of the examples are below.

For a Skia scene, start each frame with an opaque background. Return `g.rgb(surface.makeImageSnapshot())` to `stage.render`. This reads either RGBA or BGRA directly from the CPU raster and returns a fresh, packed RGB array. Use an ordinary 8-bit sRGB drawing surface. OpenCV is optional for the channel conversion. On a shared machine, budget its worker threads along with FFmpeg's. Measure one moving shot at final size and compare a few frames pixel for pixel before changing a rendering path.

Cache shapes outside the frame loop. Substitute your own font path.

```python
import numpy as np
import skia as sk
import graphic as g
import kinetic as kt
import motion
import stage

font = "fonts/Regular.ttf"
black = sk.Paint(AntiAlias=True, Color=0xff171612)
blue = sk.Paint(AntiAlias=True, Color=0xff2746ed)
```

## Follow a phrase

Choose this when a thought benefits from forward motion. A translation, spoken quote or moving highlight can have a **destination within the line**. Set a cue where each spoken group should come into focus. Keep one group fully readable at each cue. The eye should be able to follow the words even before the next cue. Save a long horizontal pass for a purposeful accent.

```python
run = kt.title(font, "Can you hear the difference?", size=89)
speech = kt.Phrase(run, ["Can you", "hear", "the difference?"])
track = g.Follow(speech, [8, 24, 49], span=(180, 1740), holds=[5, 11, 0])

def focus(canvas, frame):
    read = track.at(frame)
    read.draw(canvas, 0xFF151617, rest=0xFF75716B, blur=1.2)
    return read.box
```

`holds` are optional durations in the same units as the marks. Here attention rests from 8 to 13, travels to 24 and stays there through 35. Keep a little travel time before each new mark. Without holds the reading point flows through the whole line.

`box` follows the visible LTRB bounds through the line. It can drive a moving selection, focus mask or opening. The letter groups stay together. For control over individual words, paint the `groups` returned at that instant. Each has a shaped `ink`, a shared `dx` and a `remaining` value from zero in focus to one at rest.

For a short line, the text stays still inside `span`. For a deliberate long pass, shape a single run with [lettering](tools.md#keep-type-sharp-through-a-camera-move) and set a narrower reading span. The whole line can then move with continuous speed between cues. The span controls the active position. Set your own clip for the surrounding words. Check the first and last word, both sides of each transfer and any clipped context. If a viewer has to chase the noun, rephrase.

## Keep the word sharp at rest

A fast entrance only needs exposure **during travel**. A long dissolve, a soft glow or several offset copies can leave the line weak even after it lands. Try a one-sided entrance under a clean edge. Translate the shaped group as one piece and expose only its actual movement.

```python
answer = kt.title(font, "One more turn", size=102, tracking=-.03)
black = sk.Paint(AntiAlias=True, Color=0xff15151d)

def placed(f):
    path = sk.Path(answer.path)
    path.offset(0, 122 * (1-stage.arrive(f, 6, 24)))
    return path

def enter(canvas, frame):
    canvas.save()
    canvas.clipRect(sk.Rect.MakeLTRB(0, 0, 1920, answer.ink[3] + 2))
    g.expose(canvas, placed, frame, black, shutter=.4, samples=12)
    canvas.restore()
```

Here `frame` is a frame number, including any fractional part. `path_at` supplies one filled path for each instant. The ink can have a stationary shader. Equal poses stay vector-sharp. The exposure buffer follows the visible crop. If one frame moves 70 pixels, a 0.4 shutter spreads ink over about 28 pixels. Try 14–28 samples locally and inspect the thinnest stems. At a cut use `cut=True` to take all samples on the incoming side.

Use an unscaled drawing canvas for a full-size title. If a parent scales up the artwork, increase `density` to match. For changing occlusion, moving paint, an animated camera or several overlapping planes, sample their **composite** with [stage](tools.md#render-and-mix). Choose one exposure for each moving layer. Applying both to the same action can leave it too soft.

## Vary just the starts

In the [fourth live study](motion-design.md#try-the-live-studies), moving the starts of nine identical jumps turns one word into a wave. Compare the **same drawing at the same time** at two different delays. The motion is the point of this particular sentence. In ordinary prose keep spoken groups together.

Shape the complete line. A pair that fits beautifully on a baseline can collide when one letter passes the other. Open only the tight gaps **before** lifting, keep that space for the whole crossing and give it back once the last letter lands. Here `step` is a nonnegative delay in frames at 60 fps.

```python
title = kt.title(font, "Everybody", size=206, tracking=-.02)
letters = title.clusters
room = stage.row_offsets([(a.ink[0], a.ink[2]) for a in letters],
                         gap=7, limits=(160, 1760))

def passes(frame, step):
    end = 38 + (len(letters)-1)*step
    opened = stage.travel(frame, 0, 10) * (1-stage.travel(frame, end, end+10))
    for i, (a, dx) in enumerate(zip(letters, room)):
        age = frame - step*i
        p = stage.phase(age, 10, 38)
        path = sk.Path(a.path)
        path.offset(dx*opened, -190 * (4*p*(1-p))**2)
        yield path

def lift(canvas, frame, step=3):
    def moving(f):
        ink = sk.Path()
        for part in passes(f, step):
            ink.addPath(part)
        return ink
    g.expose(canvas, moving, frame, black, shutter=.36, samples=8)
```

Look at frames 24 and 36 with `step=0`, then with `step=3`. Time the next change from the last arrival. For example, transfer the delay to the starts of three bands in a mark. [Check real contacts](graphic-tools.md#check-a-moving-line) with `dict(enumerate(passes(f, 3)))`. A shaping cluster can contain more than one character. For connected writing, use contiguous word groups in visual order and keep the joins intact.

## Let the line follow the subject

When an actual route, seam or bend matters, take a legible line through it. Keep the letters upright enough to read. A short ride onto the curve and a confident cut off it often work better than circling the whole picture.

```python
words = kt.title(font, "By the river", size=102, tracking=-.02)
typeway = g.TypeOnPath(words)
x = np.linspace(0, 1920, 193)

def bend(canvas, strength):
    # This profile would come from the river in the artwork.
    y = 540 + strength * 52 * np.sin((x - 960) / 270)
    river = motion.Polyline(np.column_stack((x, y)))
    canvas.drawPath(typeway.at(river), black)
```

With a straight path through its center and `strength=0`, the line returns to the original ink. Rebuild a changing curve at each exposure. For a fixed one, cache it. Advance the second argument of `at` by **distance along the curve**, in output pixels. Extend open ends far enough to hold every cluster center, including the last one as it leaves the frame. For a straight exit use `typeway.at(river, distance, extend=True)` to continue on both end tangents. Check the lettering just before the cut and on the next exposure. A closed path wraps. Use `pieces` for separate colors. It returns pairs of original ink and placed path.

For a drawn search, underline or highlight, use the same path for the pen and the ink. `river.segment(0, distance)` returns both tips and the corners between them. Place the nib at the last point. Delay the matching results until a distinctive stroke actually exists. A trailing section can start later or run backward. On a closed loop, continue past its length to cross the seam, up to one lap at a time.

Type rides the curve in shaped clusters. For connected lettering or a long word on a turn, test `g.TypeOnPath(words, groups=["By the", "river"])` to hold each group rigid. Watch the tightest inside gap. Ease the turn, increase the radius or shorten the line if letters collide. A sharp line coming home to its exact position can land on the last syllable.

### Revise a stroke while it is being drawn

A rough mark can become its approved drawing in one pass. Keep the two tips registered. Match the top of each loop, each corner or the points where a handwritten line changes direction. Advance the change with the pen. Hold a word, file address or other evidence still to show what survives the revision.

```python
rough = [(320, 580), (410, 499), (587, 413), (681, 553),
         (994, 594), (1210, 467), (1460, 500)]
clean = [(320, 580), (570, 405), (874, 590),
         (1000, 590), (1210, 441), (1460, 500)]
pair = motion.stroke_pair(rough, clean, [(2, 1), (4, 3), (5, 4)], spacing=4)
run = pair.arc()
pen = sk.Paint(Color=0xff252738, AntiAlias=True, StrokeWidth=20,
               Style=sk.Paint.kStroke_Style, StrokeCap=sk.Paint.kRound_Cap,
               StrokeJoin=sk.Paint.kRound_Join)

def correct(canvas, f):
    line = pair.at(motion.sweep(f, 10 + 28 * run, 10))
    canvas.drawPath(sk.Path().addPoly([tuple(p) for p in line], False), pen)
    if 5 < f < 33:
        # Keep the tip on the moving drawing, halfway through the local change.
        x0, y0 = (np.interp((f - 5) / 28, run, component) for component in line.T)
        canvas.drawCircle(x0, y0, 16, blue)
```

Both lines run from the first point to the last. Supply only interior pins, in increasing order for both paths. Each number is a vertex index, starting at zero. Reverse a line first if its pen travels the wrong way. `run` is fractional distance along the original. Each section retains every corner from both drawings. Check that the gesture still makes sense between pins. For an enclosed shape use [matched outlines](graphic-tools.md#give-a-stroke-another-job).

### Keep artwork and lettering on one surface

Use `TypeOnPath` when the viewer is following a route. Use `Ribbon` when the ink is **printed onto the thing that bends**. The second version distorts the actual strokes. Try both on a four-frame approach to the change, then check the longest reading hold. Use a mild bend for a long read.

```python
words = kt.title(font, "By the river", size=102, tracking=-.02)
x = np.linspace(0, 1920, 193)
printed = g.Flex(words.path, step=2)
flat = (0, 420, 1920, 660)

def turn(canvas, strength, art=None):
    y = 540 + strength * 52 * np.sin((x - 960) / 270)
    strip = g.Ribbon.along(motion.Polyline(np.column_stack((x, y))), 240)
    if art is not None:
        strip.draw(canvas, art)  # Skia image of the flat design, here 1920 by 240
    else:
        canvas.drawPath(strip.band(), blue)
    canvas.drawPath(strip.map(printed, flat), sk.Paint(Color=0xfffcfcfe, AntiAlias=True))
    return strip.at(.65, .5)  # same point on the moving illustration
```

With two independently animated edges, supply corresponding pairs to `g.Ribbon(first, second)`. A shared list of fractional `knots` places the contacts along the source. Keep every quad convex. Ease a turn or narrow the gap if edges cross. Check distant sections for overlap too. Use `band(start, stop)` to clip a section or attach a second layer. The outline, contact and image all use the same coordinates. Preserve enough detail for the largest on-screen view. Include source padding around the lettering. Compare the first and last flat frames with the original art.

### Draw part of a textured stroke

Keep a print, a handwritten correction or an animated logo attached to one moving tip. Sample the center of the stroke, its width and the instant of each pass. Use the same values for the picture, the position of the tool and a sound such as bristles pressing into paper. A pause can matter as much as a flick.

```python
def stroke_pass(image):
    a = np.linspace(-np.pi/2, 1.5*np.pi, 251)
    pen = np.column_stack((960 + 470*np.sin(a), 540 + 190*np.sin(2*a)))
    path = motion.Polyline(pen)
    band = g.Ribbon.along(path, 53 + 18*np.cos(a))
    layer = band.prepare(image, divisions=6)  # cache a painted strip, left to right
    times = (0, 9, 22, 38, 50, 76)
    distance = (0., .09, .31, .56, .56, 1.)
    def paint_stroke(canvas, frame):
        t = float(np.interp(frame, times, distance))
        layer.draw(canvas, stop=t, feather=.012)
        return band.at(t, .5)
    return paint_stroke
```

The example crosses itself. Stop halfway. Only the first pass should be visible at the crossing. At the end the second pass covers the first. A screen-space clipping path could reveal both at the first contact. The print instead reads `start` and `stop` in the **original artwork**, so every fiber stays in its own place. Start at the current tip minus a chosen distance to leave a moving tail. To shape the tip, pass a Skia shader with an alpha edge as `mask`, in the image's own pixel coordinates.

Keep the cross sections convex. For a translucent image or an intentional overlap, paint transparent padding into its long edges and set `bleed=0` to avoid extra overlap. For opaque art with a hard edge use the default bleed for a smooth silhouette. Prepare again if the actual bend changes. The example uses short linear intervals to keep the pause exact. For a hand-drawn gesture use recorded times or a dense, smoothly spaced set of samples.

### Unroll a painting into a control

A time graph can carry the actual color and thickness of a drawing. A stroke on a map can straighten into the strip used to choose a route. Give each point a place in both images. Choose a pivot the viewer already recognizes, such as a moving pen or a station. A straight blend between points can collapse a reversing segment. `Bend` interpolates the distance and direction between stations, keeping the surface continuous through a half turn.

```python
def unroll(image):
    s = np.linspace(0, 1, 121)
    x = 340 + 1240*s
    y = 520 + 166*np.sin(2*np.pi*s)
    bent = g.Ribbon.along(motion.Polyline(np.column_stack((x, y))), 86)
    width = 17 + 64*(.5 + .5*np.cos(5*np.pi*s))
    flat = g.Ribbon(np.column_stack((x, 800-width)),
                    np.column_stack((x, 800+width)), knots=bent.knots)
    bend = g.Bend(bent, flat, pivot=.5)
    def turn_page(canvas, t):
        pose = bend.at(t)
        pose.draw(canvas, image, divisions=6)
        return pose.at(.5, .5)
    return turn_page
```

By default the pivot takes a straight path between the two drawings. Pass `pin=(x, y)` to `at` to steer it explicitly. Both surfaces need the same winding and matching artwork coordinates. Choose knots carefully when time and distance differ. Try `turns=1` or `-1` on the constructor for a different rotation. Check the entire move. If the inside of a tight turn folds, first adjust the shape. If a change in width makes sense there, try `bend.at(t, narrow=True)` to limit the local width. Distant parts may still cross. Use a fixed texture with padding and check which pass should stay on top.

## Make an opening

Open a gap at the exact position of the insertion. Keep the two surviving parts of the sentence fixed on their original baseline while the words change.

```python
a = kt.title(font, "Just a minute", size=98)
b = kt.title(font, "Just half a minute", size=98)
slot = g.Slot(a, "Just", "a minute", to=b)

def draw(canvas, p, extra):
    # p is an eased phase. extra opens room for imagery in output pixels.
    view = slot.at(p, extra=extra, safe=(100, 54, 1820, 1026))
    view.draw(canvas, black)
    if p > .6:
        # The arriving word rolls through the slot on the same baseline.
        t = min(1., (p-.6)/.4)
        slot.insert(canvas, view, black, incoming=True, dy=146*(1-t),
                    clip=view.box(132))
    return view
```

`view.start` and `view.stop` follow the visible inner edges. `view.box(height, pad=…)` gives an LTRB box. Wait for enough space. Use `left_share=0` to keep expansion off the left side, or `1` to hold the right. To open and close a single line, omit `to` and animate only `extra`. For a replacement, clear the old middle, move the sides, then bring in the new middle. Pass `dy` and a `clip` box to `insert` to mask the moving insert. Omit the call for a picture. Preserve the same face, size and tracking. Keep full shaping clusters on each side.

## Rewrite a line

Suppose sharing expands from one photo to the entire album. Let the language change in the same gesture. Keep “Share” and “with” in view. Let the last group answer a fraction later. Keep the period with the final word. Shape both finished readings at their actual size.

```python
small = kt.title(font, "Share one photo with Kim.", size=78)
large = kt.title(font, "Share the album with everyone.", size=78)
share = g.Rewrite(small, large, keep=["Share", "with"])

def expand(canvas, frame):
    def ease(start, end):
        t = min(1., max(0., (frame-start)/(end-start)))
        return t*t*(3-2*t)

    held, changes = share.at(ease(0, 15))
    canvas.drawPath(held, black)
    for i, part in enumerate(changes):
        p = ease(6+5*i, 22+5*i)
        view = (part.baseline-74, part.baseline+23)
        part.draw(canvas, blue, dy=-105*p, mask=view)
        part.draw(canvas, blue, incoming=True, dy=105*(1-p), mask=view)
```

`at` sets the spacing. Each replacement has a separate clock. The two paths, `part.old` and `part.new`, already follow their moving space in the line. To use a picture instead, follow `part.start`, `part.stop` and `part.baseline`. The top and bottom of the mask are absolute. Size it for the actual accents and descenders. Without a mask the draw call checks that the ink fits.

Sizes may differ. The held forms and both replacements follow that size change. Keep the same font and weight. Try moving a headline verb to the corresponding UI control. If a departing letter appears to form a new word against the verb, mask the **whole** departing group above or below the baseline. Step through its last six frames and read what actually appears. Horizontal travel can briefly turn “draw it” into “drawit”.

For repeated words, use a tuple like `("day", 0, 1)` to take the first occurrence into the second. Resolve substring matches explicitly. Keep the same shaped forms in the same visual order. Choose another anchor or cut on the change if the letters have to cross. For fewer moving parts, retain [one short phrase](type-and-vfx.md#keep-the-letters-that-do-both-jobs).

### Let pressure change one word

A drawing tool can record pressure. Time the thickest part of the brush to a fresh impression of “hard” in the sentence “How hard did you press?” The words on either side give up exactly the space it gains. Keep the question legible through the change. Take the pressure from the gesture in the film. A second independent bounce can make it look like the hand pressed twice.

```python
import lettering as lt

question = kt.title(font, "How hard did you press?", size=94)
axes = {tag: (lo, base, hi) for tag, lo, base, hi in lt.font_report(font).axes}

def pressure(canvas, value):
    u = min(1., max(0., value))
    _, normal, high = axes.get("wght", (0, 0, 0))
    travel = min(540, high) - normal
    if travel > 32:
        style = dict(size=94, axes={"wght": normal + travel*u})
    else:
        style = dict(size=94 + 8*u)
    varied = kt.title(font, question.text, **style)
    rest, accent = g.emphasize(question, varied.select("hard"), pin=.5)
    canvas.drawPath(rest, black)
    canvas.drawPath(accent, blue)
```

With a static face the accent grows a little from its baseline. Both versions use the actual outlines and spacing. `pin=0` holds the left edge of the word. At `1` the right edge stays still. For a repeated word, pass the zero-based `occurrence` in the **original** line to `emphasize`. Select the replacement from its own complete line. Keep each ligature and attached mark together. For touching neighbors include the entire group. Check the widest frame and the tallest accent with the actual crop.

## Give a stroke another job

A text cursor can become a play button when a transcript starts speaking. Keep its left edge still. The middle of its right edge becomes the tip. Draw the final play triangle as a real path and land on the opening syllable.

```python
bar = [(910, 474), (924, 474), (924, 540), (924, 606), (910, 606)]
play = [(910, 474), (1024, 540), (910, 606)]
cursor = g.Morph(sk.Path().addPoly(bar, True), sk.Path().addPoly(play, True),
                 [(bar[0], play[0]), (bar[2], play[1]), (bar[4], play[2])])

def speak(canvas, p):
    canvas.drawPath(cursor.at(p), blue)
```

Use one closed contour per path. Match corners in screen pixels and add a pair at every change of function, such as a stem becoming a shoulder. The outline can begin anywhere and wind in either direction. The default `step=2` samples in pixels. Reduce it to refine curves. A pair must snap to actual points within `tolerance=4`. Check the first and last **moving** frames as well as the halfway pose.

For an asymmetric move, use the x or y component of `cursor.pair.start` to delay part of the change and supply a phase per vertex to `at`. Keep neighboring delays close enough to avoid folds. The endpoints at zero and one are the original paths. Pair holes separately or switch to [coverage](graphic-tools.md#paint-moving-ink) when the number of openings changes.

### Keep the opening inside a letter

A pair of loops on a sketch can become the two “o”s in a name. Retract the connecting strokes first. Give the two loops slightly different arrival times. Each must still have a hole on the last moving frame. Here is one loop becoming the first “o” in “book”.

```python
title = kt.title(font, "book", size=144)
glyph = title.select("o", 0)
inside = sorted(g.outlines(glyph.path, resolve=True), key=lambda p: p.computeTightBounds().width())
assert len(inside) == 2  # A simple o, inner edge first
turns = [g.Morph(sk.Path().addCircle(960, 448, radius), edge, "extrema")
         for radius, edge in zip((32, 54), inside, strict=True)]

def ring(canvas, phase):
    ink = sk.Path()
    ink.setFillType(sk.PathFillType.kEvenOdd)
    for turn in turns:
        ink.addPath(turn.at(phase))
    canvas.drawPath(ink, black)
```

`outlines` keeps the closed subpaths in drawing order with their Bézier controls. Some typefaces draw a hole and its outer wall with the same pen stroke. Others overlap the stem and bowl. Use `resolve=True` for the edges of the visible fill. This can change the number and order of paths. Inspect both sets before matching. Use `zip(..., strict=True)` when pairing them in Python so a missing counter never disappears silently. Sorting by width only works here because one contour sits entirely inside the other. `"extrema"` matches top, right, bottom and left. Use it for rounded shapes with four distinct sides. Give sharp or irregular shapes explicit pairs.

### Fill the frame from a stroke

Let a quote open to its source. Take a measured patch **inside the ink** of the punctuation. Grow the mark against a stationary sentence until there is room to cut. Keep the answer in view by painting it in paper color inside the mark and in ink outside. On the first fully covered frame continue in the new scene.

```python
import lettering as lt

quote = kt.title(font, "“", size=230, center=(.27, .42))
patch = lt.ink_window(quote.path)
end = patch.cover(1920 + 8, 1080 + 8)

def open_quote(canvas, p):
    # p follows the speed of the mark, from zero to one.
    x, y = patch.center
    s = stage.zoom(1, end, p)
    dx, dy = stage.mix(x, 960, p), stage.mix(y, 540, p)
    path = sk.Path()
    quote.path.transform(sk.Matrix.MakeAll(
        s, 0, dx - x * s, 0, s, dy - y * s, 0, 0, 1
    ), path)
    canvas.drawPath(path, blue)
    return path
```

Use the returned path to clip the second color or the next image. `lt.ink_window(path, aspect=16/9)` searches the visible fill, allowing for holes and separate pieces, then checks the result against the vector. To choose a particular stroke, pass just that silhouette. For a stroked path use the filled outline from `paint.getFillPath`. For the empty center of a letter use [the counter](tools.md#keep-type-sharp-through-a-camera-move) via `glyph.opening()`. Allow extra border and inspect the join at delivery resolution. Thin or intricate art may need `resolution=768`. The fitted frame is axis aligned. Finish any turn before the measured instant.

## Coordinate a crossing

Use one edge for a field change, local deformation and a sound cue. In this example a narrow shoulder pulls the letters forward only where the cut passes. All other ink stays in place.

```python
line = kt.title(font, "Through the edit", size=102)
fold = g.Flex(line.path, step=3)
cut = g.Wipe((1920, 1080), [0, 23, 50, 74, 91], bleed=90)
cream = sk.Paint(AntiAlias=True, Color=0xFFFFF8E8)
hit = cut.arrival(*line.anchor())

def cross(canvas, p):
    edge = cut.at(p)
    path = fold.pull(edge, reach=90, shift=26)
    edge.paint(canvas, cream, black, path=path, before=black, after=cream)
```

For horizontal travel, supply profile offsets from top to bottom. For `axis="y"` read left to right. `reverse=True` changes direction. Choose the profile from the subject. `bleed` at least equal to `reach` lets the original vector return outside the frame. Use a smaller `step` for fine detail. Limit displacement to half the reach.

`arrival` gives a phase. For eased travel, locate where **the eased curve** reaches that value. For a moving word or changing `relief`, locate the zero of `edge.distance(x, y)`. The signed distance follows the direction of travel. Use `edge.path()` as a clip to reveal a full composition or `edge.phase(x, y, before=20, after=60)` to time a local response. Check contrast and the actual transient in the encoded movie.

## Paint moving ink

The color study joins the words with a moving front. Both the word and the front are single-channel masks. The two samples meet without a hard seam.

```python
def join(canvas, word_mask, front_mask, radius):
    wet = g.bleed(np.maximum(word_mask, front_mask), radius)
    g.cover(canvas, wet, blue, (188, 348, 1732, 732))
```

`bleed` rounds the whole silhouette over a radius in **mask pixels**. Give a thin mark too much radius and it can vanish in a few frames. Try this as a deliberate change of state after the line has been read. Ramp from zero and release to zero. Give the masks a clear border unless the edges of the crop should extend.

To **keep the letters intact**, replace the assignment to `wet` with `wet = g.bridge(word_mask, front_mask, radius)`. Now the two masks stay separate until contact. Both keep their original coverage. Only the area near a meeting can gain ink. The interior of an “o” can still fill as the field approaches. Use two aligned 0–1 masks with identical shape. Budget extra time for the two local coverage checks. Work inside the smallest useful crop.

Compare both on the actual word and font. Use a short word, a face with basic Latin letters for the labels, and a fresh PNG path. Use the same mask resolution you will animate at. Each panel is at 1:1.

```sh
python "<S>/graphic_study.py" --font "fonts/Regular.ttf" --ink "close" --size 96 --radii 4 9 15 --sheet ink.png
```

Look at the dot on an i, the opening in the e and the closest pair of stems. Which need to remain visible? Choose the smallest radius that achieves the connection, then check it on moving frames. When converting between mask and output pixels, double the mask radius for a 2× raster.

Use [InkFlow](type-and-vfx.md#let-one-stroke-open-into-letters) for registered silhouettes. Draw coverage from `flow.at(progress)` with `g.cover(canvas, coverage, paint, (x, y, x + width, y + height))`. The destination is LTRB, even when the source mask uses `(x, y, width, height)`. A mask can carry a solid color or a shader. Return to the sharp vector at rest. Check both the counters and the spaces between letters halfway through. For ink that drifts after a word moves, try [a trail from the lettering itself](effects.md#leave-a-trail). For thick shapes or a very large change, compare a direct cut on the shape with the full transformation.

## Move a collection around the read

In a launch for a search tool the results might rearrange around the query, then clear when the chosen item takes over. Start with **actual items from the same search**. Reserve the area needed by the complete line, even while the last words are arriving. Decide which item has to stay recognizable. Test the crossing before adding depth or motion blur.

```python
import reflow

# Each image fits a 45 px radius throughout this passage.
available = np.ones((1080, 1920), bool)
available[419:661, 459:1461] = False
dest = reflow.sites(available, 22, radius=45, gap=21, seed=9)
starts = np.array([(x, y) for y in (135, 945) for x in range(160, 1761, 160)])
# Keep the selected image on the left. Other sites are interchangeable.
left = np.argmin(dest[:, 0])
order = reflow.assign(starts, dest, pins=[(0, left)])
route = reflow.Routes(starts, dest[order], protect=(485, 445, 1435, 635),
                      pad=59, rounding=80)
beats = 25 + np.arange(len(starts)) % 5 * 2

def collect(frame):
    return route.at(motion.sweep(frame, beats, 24, attack=.39))

def watch(frame):
    return reflow.encounters(collect(frame), collect(frame+1), 45, gap=4)
```

These positions stay in input order. Supply your own measured destinations when the layout has meaning. Skip `assign` when the identity of **each** destination is known. Its optional pins are pairs of zero-based indices. It minimizes squared straight-line travel. Group a large set into smaller runs by role or region. Use the same assignment through the entire passage.

`sites` and `assign` use SciPy. A white mask gives an area for art. A black mask excludes it. Try a silhouette from the scene. The optional `origin` moves the crop into output coordinates. The radius encloses the artwork even at its largest angle. A single radius or one per item works. For unequal tiles, assign within size groups or use the largest radius before shuffling.

`Routes` and `encounters` need only NumPy. Keep one protected rectangle, with room in `pad` for the item itself, shadows and exposure. Use a larger pad for one lane. Both ends must already clear the area. A straight route stays straight when possible. A tight endpoint leaves less room to round the bend. Inspect the turns for changes of direction. Sample `collect` on both sides of a shutter to get travel for [motion blur](effects.md#passing-images).

The protected line stays clear. Items can still cover **each other**. Each encounter reports the `pair`, closest `phase` within the step and signed edge `clearance` in pixels assuming straight travel over that step. Sample more finely on curves. Keep intentional overlaps in depth order. Retime a competing arrival or change its path if the chosen image gets lost. Check actual ink with [contacts](graphic-tools.md#check-a-moving-line).

## Check a moving line

When several names, symbols or paths need to stay separate, check them in the **same output coordinates** at each frame and shutter sample. Give [contacts](../scripts/graphic.py) a mapping of names to filled Skia paths. For a route drawn with a stroke, pass the outline of the stroke. Include the halos around any labels when they occupy real space.

```python
def check(frame, park_name, river_name, route, route_paint):
    route_ink = sk.Path()
    route_paint.getFillPath(route, route_ink)
    hits = g.contacts({"park": park_name, "river": river_name, "walk": route_ink}, gap=5)
    if hits:
        print(frame, hits)
```

A returned pair has foreground pixels within the gap, inclusive. Use `gap=0` for direct overlap. Only check layers meant to stay apart. An intentional crossing needs a visibility test on the composite. Inspect any flagged frame at full size and phone width. See the [contrast test](type-and-vfx.md#protect-a-line-while-something-crosses-it).

During an **intentional reveal**, sample how much of each necessary group is left uncovered. Check for a second bite out of a word that was already readable. For example, when two circular picture windows spread apart, easing the straight crop away too soon can cover the first and last letters again for two frames.

```python
def check_reveal(word_at, foreground_at, start, stop):
    times = np.arange(start, stop, .25)
    visible = np.array([g.visibility(word_at(t), foreground_at(t)) for t in times])
    loss = np.maximum.accumulate(visible) - visible
    i = loss.argmax()
    return float(times[i]), float(loss[i]), float(visible[-1])
```

Use a nonempty interval covering the reveal, ending before the planned exit. `word_at` returns the filled ink. `foreground_at` supplies one or more **opaque** paths in the same coordinates, including their real clips. A zero loss can still mean the word never became visible. Check the last value too. Repeat per letter when a small detail matters. Subpixel changes and a deliberately interrupted read call for judgment. Inspect the final composite for blur and contrast.

On an existing movie, [measure the change inside and around a line](tools.md#read-every-other-frame). Find a pair where most of the movement is off the line. Look at what the viewer is still reading. Then study a pair where the line itself changes. What visually carried the meaning across that frame?

### Compare both sides of a cut

For two shots meant to meet seamlessly, draw **both at the transition instant** in the final resolution before encoding. An eight-pixel jump in a divider can hide in a good center-of-mass match and disappear in a small proof. Compare the entire frame on an invisible join, or just the shared element. Use the same lighting, subpixel origin and sample time. Select a region around the intended match when the surrounding images should be different.

```python
def inspect_match(left, right, cut, rect, path):
    return g.seam(left(cut), right(cut), region=rect, tolerance=8, proof=path)
```

Pass functions that return opaque RGB8 images or 8-bit coverage masks. `rect` is a pixel crop `(left, top, right, bottom)`, right and bottom exclusive, or `None` for the whole picture. Use a fresh PNG path or `None`. The proof shows both crops and their absolute difference at four times strength. Read `changed` for the count above tolerance, `bounds` for their location in the output, and `max` for the largest channel difference. Small changes in edge coverage are common with separately rasterized curves. Start at zero tolerance on identical plates. Judge the difference at full size.

A perfect match can still have a hitch in velocity. Check projected landmarks with `stage.handoff`, then play the surrounding frames. For a deliberate change in color, use the opacity masks to check the shape. Check the color on the full composite.
