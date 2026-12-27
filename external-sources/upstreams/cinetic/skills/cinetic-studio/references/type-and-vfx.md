# Visual effects and type

A strong effect can make the product easier to understand. It can show what survived a change, uncover a useful detail or make a relationship visible. Start with a real control, subject or result and end on a different usable state. Describe both pictures before choosing a technique. If you have an idea for a spectacular transition and cannot name either state yet, save it for another project.

[Graphic storytelling](motion-design.md) · [Reading position](type-and-vfx.md#one-place-to-read) · [An image in the line](type-and-vfx.md#let-a-small-picture-take-over) · [Depth](type-and-vfx.md#introduce-depth-around-the-line) · [Sound](type-and-vfx.md#let-a-sound-move-one-part) · [Clearance](type-and-vfx.md#protect-a-line-while-something-crosses-it) · [Geometry](type-and-vfx.md#specialist-geometry) · [Final checks](type-and-vfx.md#sign-off-on-movement)

## Decide where the eye goes

Take the last clear frame of the outgoing action and the first readable frame of the next. Mark the detail the viewer follows on both. Draw a line between them. The destination can be exactly the same point. Use a second witness to preserve orientation, like the end of a selection and one peak inside it. In 3D, project the witnesses through both cameras. Check the center of the shutter and the most oblique view.

- **Close match.** Hold the location, make a decisive scale or material change, and let the incoming detail continue the move. A visible change of texture can be enough to describe the operation.
- **Long trip.** Lead with a real edge or pointer, accelerate through the unimportant part of the frame and slow into a crisp answer. Let the audience see the approach and the outcome. Cut travel time before sacrificing either.
- **Concealed join.** Send a foreground object or real panel edge through both shots. Project its leading edge continuously. Exchange the hidden layer once. Keep moving highlights and shadows attached to the right surfaces.
- **Instant cut.** If the two frames already match, compare a direct cut on the recorded attack. Try it one frame sooner. A full-screen flash can destroy the point of reference.

For a launch, design the strongest transformations first. Each should produce something the next shot needs. Let smaller transitions and sharp, quiet cuts vary the rhythm between them. For a walkthrough, give the real interaction and its outcome the most time. The rest of the film needs variety in distance, speed and density. Avoid repeatedly tilting the same floating surface or passing through the same graphic shape.

## Choose a technique that explains the action

| Situation | Construct the shot | Check the illusion |
| --- | --- | --- |
| A small selection now belongs to a much larger project | Hold one internal feature still. Reveal the parent view by moving the camera. Let neighboring items take their real positions at slightly different times. | Does the feature still belong to exactly the same item? Do its neighbors mean something? |
| Several options need to be understood as a set | Establish the first option in context. Replace just the changing region in a short rhythm. Slow down on the selected item. | Can you identify the alternatives as variations on one decision without reading every label? |
| A calculation changes one region | Use the computed mask, difference field, luma or signed distance to order the reveal. Allow a few cells of uncertainty at its edge. | Protected pixels stay unchanged and the treatment leaves as soon as the result is visible. |
| A choice changes a physical surface | Keep mesh and camera fixed as material responds to the selected value. Cut from the working view to the same part in studio light. | Check the same seam across both renderers, including normals, shadow and reflected contacts. |
| Something crosses an interface boundary | Measure geometry in both spaces. Parent the object once and change coordinate systems behind an actual occlusion or along an identifiable contour. | A bezel can cover an edge. A transition cannot explain an extra copy or a sudden change in velocity. |
| The product edits time or sound | Show the edit where it is audible. Let the incoming sound lead the picture by a few frames when it helps recognition. | Follow the playhead against the actual edited audio, including any rate change and the first transient. |

An effect can be extremely short. A useful experiment at 60 fps is to spend frames 0–5 on the first physical response, 6–13 on a compact transfer, 14–23 resolving the last moving edge, and the next beat on the result. A sustained camera move might take the whole bar. Try a faster and slower version with identical endpoints. Preserve an easy read on entry and exit. Layer the effect inside the product, using the product's colors and true geometry. Keep every other part of the shot quiet enough to show the change.

## Put a real take on a timeline

The following example connects a close waveform to a position in an arrangement. It needs the scripts directory on the Python path as in [Working commands](tools.md), plus NumPy and Skia. Supply actual mono samples from the take being heard. The example uses a measured transient as an anchor. Set the destination from the real project.

```python
import numpy as np
import skia as sk
import stage as st

def waveform(samples, transient, columns=720):
    signal = np.asarray(samples, dtype=np.float32)
    assert signal.ndim == 1 and len(signal) >= columns and np.isfinite(signal).all()
    assert 0 <= transient < len(signal)
    edges = np.linspace(0, len(signal), columns + 1, dtype=int)
    gain = 90 / max(1e-6, float(abs(signal).max()))
    body = sk.Path()
    for x, (a, b) in enumerate(zip(edges, edges[1:])):
        block = signal[a:b]
        top = -max(0, float(block.max())) * gain
        base = -min(0, float(block.min())) * gain
        body.addRect(sk.Rect.MakeLTRB(x, top - .5, x + 1, base + .5))
    focus = (columns * transient / len(signal), 0)
    return body, focus
```

**Pin the transient.** Render the editor under the waveform at its destination. Keep the same playhead sample visible. During the move, reveal other tracks from the editor's actual background. When the shot finishes, the placed clip can replace this layer with zero positional jump. Advance playback using the same sample clock. An early sound from the next part can suggest the wider composition just before it appears.

```python
def clip_pose(t, focus):
    p = st.travel(t, .35, 1.05)
    target = st.arc(p, (960, 540), (1040, 512), (1160, 398))
    return st.Pose.focus(focus, target, st.zoom(3.2, .60, p))

def draw_transition(canvas, t, paint, body, focus):
    camera = clip_pose(t, focus)
    canvas.save()
    canvas.translate(camera.x, camera.y)
    canvas.scale(camera.scale, camera.scale)
    canvas.drawPath(body, paint)
    canvas.restore()
```

**A local reveal if the operation calls for it.** Suppose a second pass in a spectral editor unmasks a sound. Use the actual selection's antialiased alpha and a timing field from the pass. Order the response by the sweep of the playhead from the selected transient. Keep the time ordering stable between shutter samples. Precompute this on a tightly cropped region in local coordinates.

```python
def spectral_gate(selection, transient_x):
    y, x = np.indices(selection.shape)
    distance = np.abs(x - transient_x)
    gate = st.reveal_mask(selection, distance, cell=(4, 3), jitter=.08, seed=18)
    return lambda t: gate(st.phase(t, .1, .3), feather=.18)
```

This returns float32 coverage in [0,1]. It starts at zero and resolves to the exact original selection, even along its translucent edges. Apply it once to the replacement layer in the compositing space. For straight, opaque linear RGB use `before + alpha[..., None] * (after - before)`. For a softened edge with premultiplied layers, take care to avoid multiplying the same alpha twice. Keep the normal editor visible outside the selection at every instant. Scale the local cell to the source texture. At native density try a few pixels. With `cell=1` and `jitter=0` the same method follows a continuous physical field. A short regional treatment is sufficient. Leave it out if the unadorned cut works better.

## Let a sound move one part

Choose an element that could physically respond. On a struck membrane the center flexes and the rim stays fixed. Let a brief contact dent arrive with the heard strike. A second, softer response can travel outward from it after the attack. Here `x` and `y` are coordinates centered on a circular pad of unit radius and `t` is edit time in seconds. Use this for a small displacement of mesh vertices under a moving highlight. Compute the load and response once for the shot.

```python
import numpy as np
import rhythm

pad = rhythm.decode("pad.wav", rate=48000, stereo=True)
load = rhythm.pressure(pad, (620, 1080), window_ms=15, start=1.5)
skin = load.flex(hz=14, damping=.36)

def dent(x, y, t):
    r = np.hypot(x, y)
    return -.018 * np.maximum(0, 1 - r*r) * skin.at(t - .016*r)
```

Pick the audible band on your own stem. The numbers here suit one illustrative slow-motion insert. Compare a free decay, a damped return and the still frame. Restrain the effect if it shakes type, obscures the operation or reacts to background music. See [timing and measurement](tools.md#drive-a-small-motion-with-a-recording).

## Active typography

For [a live picture inside a phrase](graphic-tools.md#make-an-opening), [a continuous line with uneven accents](graphic-tools.md#follow-a-phrase) or [foreground and background changing along one edge](graphic-tools.md#coordinate-a-crossing), combine the shaped lettering here with [graphic.py](../scripts/graphic.py).

### One place to read

Use a regular or medium sans. Keep the main line short. Center its final ink, usually near the middle of the frame. A single centered line above a close view can do the same job. Without narration, read the line on mute at phone width while watching the action. If you have to choose which to look at, simplify or move their onsets apart.

At 1920 × 1080 try a visible height of 54–86 px for a central thought. Many faces land here around 76–106 em pixels. Measure the actual outlines including descenders. Check the final image at a width of 390 pixels. Keep familiar UI labels subordinate. Try a bigger emphasis against a quieter neighboring shot. Avoid thick poster faces, enormous stacked lines, far-left slogans, doubled shadows, outline trains, RGB offsets, chromatic echoes and giant 3D numerals. Keep the product’s mark intact.

The optional [kinetic.py](../scripts/kinetic.py) uses the same scripts directory, NumPy, Skia and HarfBuzz as the [lettering tools](tools.md#keep-type-sharp-through-a-camera-move). Use `kinetic.title` for a display line, `lettering.caption` for a small editorial overlay and `lettering.shape` for faithful UI type or custom geometry. Shape the complete run in its final font, size, weight, tracking and language. The first two functions check the metadata and the apparent weight of the H if available. They fit actual visible ink inside the safe area and ask for a different composition on overflow. They never resize the sentence behind your back. Inspect new faces with `lettering.py --specimen`. Unclassified fonts need a human check.

The current defaults for `title` and `alternates` are 88 em pixels on a 1080-pixel short edge. Set `size` explicitly to preserve the scale of a previous design. The same size can give very different visible heights for short lowercase words, capitals and descenders.

#### Reserve the final positions

Place each new **group** close to where it will be read. Let the interesting movement play out in the space it leaves. This example assumes a light ground, a local sans file and time in frames at 60 fps. It shows a phrase over an illustration of a change to an audio recording. Choose fresh words and timings for the film.

```python
import kinetic as kt

face = "fonts/Regular.ttf"
line = kt.title(face, "Hear the room", size=92, tracking=-.012)
phrase = kt.Phrase(line, ["Hear", "the room"])

def draw_line(canvas, f):
    for group in phrase.read(f, [0, 14], half=2.2, offset=(0, 18)):
        group.draw(canvas, 0xFF151722, start_color=0xFF647182)
```

At onset the first group is already legible, with a vertical displacement of 1.7% H. By the time the second arrives the first is effectively still. The whole line finishes centered. Make the offsets zero and omit `start_color` for a direct cut. Compare both against the same sound. To put the line on a surface, transform the whole group with the surface when it exits. Keep the type in focus while the audience reads it.

#### Balance across a short addition

When a phrase grows from a centered word, the existing group makes room as one unit. Start moving the line three frames before the new words appear. Give the shift sixteen frames to settle. The new ink can come into focus much sooner.

```python
def draw_balanced(canvas, f):
    for group in phrase.read(f, [0, 22], half=2.1, balance=True, lead=3, move=16):
        group.draw(canvas, 0xFF151722, blur=4)
```

With `balance=True`, `move` controls how long the whole line takes to re-center. Each shift starts and ends at zero speed. Here it starts at 19 and finishes at 35. Rapid, overlapping shifts add together. Omit `move` to use the half-life of the arriving ink for the shift too. [Compare two timings against the same sound](tools.md#time-a-single-line).

`Phrase.read` returns the groups in view. Each exposes its original shaped `ink`, placement offsets `dx` and `dy`, translated ink bounds `box` and residual fraction `remaining`. Use the same time units for onset, lead and half-life. The remaining distance roughly halves every `half` units, reaching exactly zero at seven half-lives. Use fractional times for exposure samples. The initial local `offset` also affects the first word. Watch fast additions on the way in, especially at the margins. An opening in the old line may be useful a few frames before an arrival. For a very long addition, reserve its place instead. The optional `blur` in `group.draw` gives that group an initial soft focus in pixels. Use it sparingly.

#### Replace only the ending

When an ending changes, center the group once using the union of the planned outlines. Hold the prefix still even when an ascender or descender changes. Use this only when successive options make a meaningful comparison.

```python
import skia as sk

reads = kt.alternates(face, ["Hear the room", "Hear the voice"],
                      prefix="Hear the", size=92, tracking=-.012)
paint = sk.Paint(AntiAlias=True, Color=0xFF151722)

def draw_choice(canvas, f):
    canvas.drawPath(reads[int(f >= 54)].path, paint)
```

`alternates` returns complete shaped runs with a common baseline. With a stable left-to-right prefix they share their origin and reserve room for the widest. You can include the prefix itself as the first reading to let an ending arrive a moment later. Without a prefix each version centers on its own ink. Use `run.select` to accent just the new word if useful. If the options vary greatly in width, compare a cut to the full new centered phrase. Keep each variant legible. Never make a viewer solve a spelling puzzle.

#### Let a small picture take over

One small shape can earn a full-screen cut. In the [waveform example](type-and-vfx.md#put-a-real-take-on-a-timeline), put a short view of the recorded sound *inside* the phrase. Give the sound a little more room as its attack approaches. On the attack, drop the words and reveal the same peak in close-up. The peak’s position matters more than a smooth ramp through every scale.

This continues the waveform example with its default 720 columns. Use the same `body`, `focus` and clock in both shots. Here the strike lands on frame 52 at 60 fps. `f` is the fractional exposure time in frames and `index` is the integer output frame. Choose the actual strike in your recording.

```python
import motion

sentence = kt.title(face, "Right on time", size=88)
before = sentence.select("Right")
after = sentence.select("on time")

def on_time(canvas, f, index, body, focus, ink, color):
    if index >= 52:
        draw_transition(canvas, (f - 52) / 60, color, body, focus)
        return
    prepare = st.travel(f, 39, 51)
    width = 218 + 82 * prepare
    a, slot, b = motion.row([before, width, after], 960, gap=29, safe=(174, 1746))
    shift = (960 - slot.center) * prepare
    for part, span in ((before, a), (after, b)):
        canvas.save()
        canvas.translate(span.dx + shift, 0)
        canvas.drawPath(part.path, ink)
        canvas.restore()
    x = slot.center + shift
    pose = st.Pose.focus(focus, (x, 540), width / 480)
    canvas.save()
    canvas.clipRect(sk.Rect.MakeXYWH(x - width / 2, 0, width, 1080))
    canvas.translate(pose.x, pose.y)
    canvas.scale(pose.scale, pose.scale)
    canvas.drawPath(body, color)
    canvas.restore()
```

Pass two fill paints to `on_time`. Select a take with enough signal on both sides of the attack. At rest the optically centered unit is the complete sentence including the sound. At frame 51 the peak is exactly in the middle. Frame 52 cuts to a much larger peak at the same point. The later camera move then has a different purpose. It shows where the sound landed in the arrangement.

Check whether the small view is still a recognizable sound at phone width. Test a cut with no preparation at all. For a different product, look for a similarly specific, legible detail. A selected color in a swatch can survive a cut to the finished print. An arbitrary picture inserted between two words usually slows the read down.

#### Introduce depth around the line

Design in three passes. Set the short line and the one result someone must understand. Next move one group of real information past it. For example, two groups of search results leave in 10 and 18 frames. The selected answer remains fully sharp in the lane between them. Finally, time the mask and local blur so the nearer group covers a previously read part of the old view while the new answer is already visible. See if the transition still feels deep on plain white with every shadow switched off.

At the halfway frame, check the actual content of each plane. A real line of code entering the diff, a colored area inside that diff and the earliest change in the preview can supply three speeds. Bringing in a modeled object to provide the third layer changes the subject. Reserve material, surface and lighting studies for briefs that require physical imagery.

Compare the last moment of legibility and the first frame of the new information. A shape can cut in one frame at speed while its preparation and recovery last half a second. Continue in the same direction. Inspect all the way through the middle. [Check clearance](type-and-vfx.md#protect-a-line-while-something-crosses-it) around the actual ink, including exposure. Return to a dry cut if the transition becomes more noticeable than the outcome.

### A phrase that makes space

The following tools offer more conspicuous interventions. Use them when the action calls for them, after testing a direct cut and the quieter treatment above.

```python
import kinetic as kt

line = kt.title("fonts/Regular.ttf", "Keep the last take", size=94, tracking=-.015)
thought = kt.Phrase(line, ["Keep", "the last", "take"])

def draw_thought(canvas, frame):
    words = thought.at(frame, [0, 20, 49], duration=[16, 13, 18], lead=7, move=19)
    for word in words:
        _, top, _, bottom = word.box
        word.draw(canvas, 0xFF151722, lift=bottom - top + 3, blur=4,
                  accent=0xFF326AF8, mask=True)
```

Time the new groups to the thought or music. Here the first word starts moving over at frame 13. The second group begins seven frames later, when the opening is already wide enough to notice. The last part gets its own delay. An early shift is useful only when the viewer still has time to read what was there. Compare against keeping the text in its final position. For that version use the original `word.ink.path` with a mask of your own.

Each `Word` exposes `ink`, a horizontal `dx`, `phase` from zero to one and the resting vertical bounds in `box` at the current horizontal position. These let a designer substitute a new drawing method. The provided painter uses a clipped rise and a traveling color front when requested. A plain cut-on can use the path directly. Give the active phrase its own texture. Keep neighboring words at normal contrast. The example is a test of the spacing, not a prescribed animation.

Use `line.select("take")` for a full word at its true position. `line.clusters` groups combining marks and ligatures. `Phrase` can group whole words into spoken units and handles repeated words. Keep joining scripts connected. Use a full layout engine for mixed directions or font fallback. Check the actual printed outlines.

### Keep the letters that do both jobs

Suppose an inbox tool can speak incoming messages. Before drawing the button, try changing “unread” into “read aloud”. The viewer can follow the four letters in the middle as their meaning shifts. Shape both full phrases. Give the shared letters one continuous exposure.

```python
import skia as sk
import kinetic as kt

waiting = kt.title("fonts/Regular.ttf", "unread", size=158)
speaking = kt.title("fonts/Regular.ttf", "read aloud", size=145, tracking=-.01)
reading = kt.SharedText(waiting, speaking, "read")
dark = sk.Paint(AntiAlias=True, Color=0xFF17191E)
voice = sk.Paint(AntiAlias=True, Color=0xFF185ADC)

def change_verb(canvas, frame):
    # Frames 23 to 42 of this 60 fps study. Keep the four letters visible.
    u = min(1., max(0., (frame - 23) / 19))
    reading.draw(canvas, u, dark, accent=voice)
```

Watch the transition with the letters the same color first. If the motion works, consider where a change of ink could help. Here, give the voice waveform the blue already held by “read”. In another brief you could put a selection around those exact letters and move them into an editable field. Break the line differently if a viewer starts reading the disappearing fragment as a separate word.

`SharedText` counts occurrences from zero. For the second “in” in one line and the first in the next, use `occurrences=(1, 0)`. Choose exact text, including case. The painter uses a wipe from the left and right edges of the retained group. It needs a gap on each side. For an overhanging glyph or a different action, draw `reading.path(eased_progress)` once. It returns an interpolated Skia path. Direct the remaining `reading.leaving` and `reading.entering` clusters yourself, keeping any joining strokes intact. The optional `offset=(dx, dy)` is in output pixels. Bring that offset to zero at both ends.

Construction compares full shaping clusters, contour verbs and points. Use the same face and variation settings. Some contextual forms and ligatures cannot be retained across the two phrases. Choose a stable piece or let its original outlines hand off to another shape. Avoid stretching unrelated letters into each other.

### Let one stroke open into letters

A drawn line has no holes. A word does. Give both shapes the same horizontal extent, then let the stroke divide where the ink of each letter needs it. In this example a proofreading underline becomes the correction itself. The right edge waits a little longer. The change is finished everywhere by frame 22.

```python
import numpy as np
import kinetic as kt

correction = kt.title("fonts/Regular.ttf", "Wednesday", size=136)
crop = (400, 400, 1120, 280)
letters = kt.ink_mask(correction, crop)
a, _, b, bottom = correction.ink
base_y = int(round(bottom - crop[1] + 9))
stroke = np.zeros_like(letters)
stroke[base_y:base_y + 5, int(a - crop[0]):int(b - crop[0])] = 1
reveal = kt.InkFlow(stroke, letters, guide=base_y + 2.5)

def proof_mask(frame):
    p = max(0, min(1, frame / 22))
    return reveal.at(p * p * (3 - 2 * p), stagger=.38)
```

Use the returned coverage to composite one ink color over the crop. Draw the finished word from the original outlines at the same coordinates for a change in camera scale. With vertical travel each column can split, close or emerge from its own guide. Supply a measured highlight or curve as an array of guide heights. Set `order` to a per-column array from zero to one when both ends need to move at once or when a particular location should lead. Transpose the two masks and the output for horizontal movement. Inspect the middle frame. If the letter shapes collapse into spikes, try a different direction, a shorter transfer or a shaped cut. A registered visual relationship is essential.

### Protect a line while something crosses it

An underline can skim a word for half a second and catch a descender for just one frame. Check separate alpha layers in the same output crop. For the “Wednesday” example, try lifting the line in small steps before its deliberate change into letters.

```python
def underline_test(lift):
    moved = np.zeros_like(stroke)
    moved[base_y - lift:base_y - lift + 5] = stroke[base_y:base_y + 5]
    return kt.ink_contacts(letters, moved, gap=4)

first_tight = next((dy for dy in range(16) if underline_test(dy).any()), None)
```

Paint the returned pixels in a contrasting proof color. Lower or shorten the line, adjust the path or start its transformation earlier. Keep the final artwork clean. Repeat the check at **each exposure sample** through the difficult movement. Two clear frame centers can conceal an overlap between them. Also check the composited blur, the decoded movie and the resized phone picture.

The masks hold coverage from 0 to 1. The default threshold of 1/16 includes antialiased edges. A gap of zero flags shared pixels. A positive integer includes pixel centers within that radius of protected ink, even diagonally. Use a small crop and the visible parts of both shapes. For finer checks increase both resolution and gap together. Run this while the objects should stay separate. Deliberate overlaps need their own visual review.

#### Keep a line clear at a change of ground

A slanted edge can transform the whole setting while the words stay put. Try setting the line in dark ink on the light surface and light ink on the dark surface. Draw each surface **with** its type. Combine the two finished plates with one coverage mask. If the camera sees the edge in motion, repeat that composite at each shutter time, then average the results. Separately blurring the background and inverting a sharp word on top can give the letters a dirty fringe. Moving the edge faster or changing its angle can clear a thin stem in less time.

Make two registered, equally graded versions of the crop. In the second one omit just the words. Keep the same grains, positions, occluders and light. In this example `letters` is the original coverage from the previous section. Supply the actual RGB images and a width appropriate to the full movie.

```python
def check_crossing(with_words, bare, width=1920):
    alpha, change = kt.ink_change(letters, with_words, bare, scale=390 / width)
    core = alpha >= .35
    if not core.any():
        raise ValueError("Inspect the type size at the viewing resolution.")
    return core & (np.abs(change) < 22)
```

Look at the indicated pixels as a temporary overlay. These example thresholds find weak parts of a stroke. A positive change means the lettering brightens the ground. A negative change means it darkens it. A brief change of sign can be deliberate. Look for an entire letter disappearing, a thin stem turning gray for several frames or a specular reflection under the type just as the viewer needs to read it. Move the hotspot, make more space or delay the next entrance before adding a text effect.

Supply tight, matching `uint8` RGB crops. The result is a pair of 2D arrays. Coverage and the signed change in luma use the same area reduction. The second array uses 8-bit code values with Rec. 709 weights. Its sign can cancel within a single reduced pixel. The crop starts its own sampling grid. Check the actual resized and encoded frame, especially when small shifts change the result. A busy background, color, unfamiliar spelling or timing can affect a read even at high contrast.

### A different job for each effect

| Intent | Construction | Failure to watch for |
| --- | --- | --- |
| A word opens a seam | Put the new material underneath. Apply `kt.divide(canvas, run, paint, gap, origin=(x,y), normal=(1,.24), slide=distance)` to the old ink. Measure the opening across the normal. Open a matching slit in the background. | At zero gap and zero slide draw the uncut path once. Keep the seam off thin stems until the read ends. For a break between complete words, use `motion.row`. |
| A control changes an object in a sentence | Use `motion.exchange` to reserve sufficient width. Align two runs on the same baseline. Pass them to `kt.roll(canvas, old, new, progress, paint)` during the exchange. Keep adjacent words outside their union until the roll ends. | Early contraction clips a wide outgoing word. The moving type stays at real scale. Use `progress` from an eased curve, then hold the new value. |
| A word reads through a moving field | Fill only its outlines with a gradient. Move a soft leading band through the stressed word. Tie the width to its cap height, remove the band and let it become a control of the same color. | Pale foreground on a bright ground costs reading time. Mark the first **legible** frame. A gradient across all text gives no emphasis. |
| A region changes resolution | Register two crops. Order the cells by distance along the acting edge, the position of a highlight or an actual data field. Build `kt.PixelPass(old, new, order, cell=11, jitter=.07, seed=13)` once. During the short change call `.at(progress, width=.32)`. | Use a tight crop, matching RGB or premultiplied RGBA arrays and a 2D order field in the crop’s coordinates. Put protected areas back with the same mask. Do not mix straight transparent RGB or unrelated images. |
| A movement releases tiny details | Sample the actual boundary by length. Give each piece the local tangent and a short outward impulse. Use drag on velocity. Stagger lifetimes and group sizes by distance from the initiating edge. Reuse area, color or direction from the thing that moved. | Pieces must disappear before the next important word, avoid the reading area and follow the same camera as their source. A few exact flecks can communicate a release. |
| A graphic becomes a product proof | Match a text selection or cut in a graphic to a measured highlight or control. Keep the point in place while the surrounding state assembles. Animate dependent controls with a small delay. | Retain recognizable landmarks. Use genuine typography, values, controls and operation order. A beautiful floating icon rarely proves the function. |

For a local pixel change, the order field sets the sequence. A narrow band briefly averages each cell before the registered plates exchange places. Only the cell averages cross at the coarsest point. Unaffected pixels stay sharp. Evaluate inside a short movement, often a fraction of a second. A larger band involves more cells simultaneously. A direct cut is preferable when the original and new edge already agree perfectly.

**Frame the proof.** For small labels, measure the original control including weight, tracking, radii, glyphs and icon strokes. Show the important label legibly from the start. Give a camera move a reason beyond making the text bigger. Avoid a detached shortcut key. Compare the proof against primary imagery at equal scale.

**Check changing data.** Fix the point of alignment. For a timecode, test the widest value, separators and instant a digit rolls. For a typed search, reveal a few final characters at a plausible pace, preserve the caret width and show what the search brings back. When a selection changes, respect which letters are highlighted and how long the host needs to respond. Let secondary type move with its parent.

## Specialist geometry

When there is a real photographed aperture, molded inset or bespoke piece of hardware, useful geometry can begin with a filled vector path. The optional helper `lettering.field(path, resolution=640)` needs SciPy. It resolves overlaps, then stores signed distance to the visible boundary in local drawing units. Inside is negative. Calculate it once. Keep several samples across a fine edge. Check the sign in openings and outside the footprint. `field.at(x,y)` and `field.solid(x,y,z,depth,bevel)` work with NumPy coordinates. Keep the bevel smaller than the thinnest half stroke. Check that the part fits its housing throughout the motion.

For a ray marcher, upload `field.data` as a linearly filtered R32F texture clamped to edges without mipmaps. Row zero corresponds to the top of the original path. Insert `lettering.INK_GLSL` after the version declaration. Pass `field.xywh` as the rectangle. Restore normals from neighboring distances, starting with offsets around one field texel. Transform the ray into the moving object's coordinates and rotate the normal back into world space. Keep scale uniform or reduce the step by the smallest axis scale.

```glsl
uniform sampler2D profileMap;
uniform vec4 profileRect;
float panelSurface(vec3 localPoint) {
    float d = inkDistance(profileMap, profileRect, localPoint.xy);
    return inkSolid(d, localPoint.z, 3.0, 0.4);
}
```

For an explicit lettering or logo construction brief, `Ink.trace(a,b,contour=i)` returns part of the selected outline by arc length. `perimeters` gives each contour's length. `Ink.opening(seed,aspect=16/9)` estimates clearance inside an enclosed region. Check the actual sidewalls, angle and bevel in the renderer. These are geometry utilities. A normal launch film rarely needs a camera flying through a letter.

## Sign off on movement

Watch on a phone without sound. Can you point to what changed in each short passage? Repeat with sound. Note the moments when something seems to happen exactly when it should. For the least convincing shot, compare the direct cut and the most ambitious treatment at equal volume. Inspect a frame on each side and a moving strip through the peak velocity. Check fine lines, color fringing, double images, text clarity, light continuity and exposure. An effect earns its place when the action reads more clearly or the result becomes extraordinary.
