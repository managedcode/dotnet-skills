"""An original silent launch for Threadway, a fictional team app.

Follow the words from conversation to quote, source, task and signature.
The artwork for the speakers and the mark is here, too.

Run with --font path/to/Medium.ttf and --sheet poses.png or --movie cut.mp4.
All times are 60 fps frames. Draw from the clock, including on a reverse seek.
"""

import argparse
import math
from contextlib import contextmanager
from functools import cached_property
from pathlib import Path

import graphic as g
import kinetic as kt
import lettering as lt
import motion
import numpy as np
import skia as sk
import stage

FPS, SECONDS = 60, 14
POSES = (40, 100, 116, 135, 192, 235, 271, 315, 351, 411, 470, 529, 594, 681, 713, 820)
INK, CREAM, LIME, LILAC, APRICOT = (
    0xFF1A1031,
    0xFFFFF8EC,
    0xFFD0FA64,
    0xFFC7B1FF,
    0xFFFF9878,
)


def ease(f, a, b):
    v = max(0.0, min(1.0, (f - a) / (b - a)))
    return v * v * v * (10 + v * (6 * v - 15))


def color(a, b, p):
    return sum(
        round(stage.mix((a >> j) & 255, (b >> j) & 255, p)) << j for j in (0, 8, 16, 24)
    )


def paint(col, stroke=0):
    p = sk.Paint(AntiAlias=True, Color=col)
    if stroke:
        p.setStrokeWidth(stroke)
        p.setStyle(sk.Paint.kStroke_Style)
        p.setStrokeCap(sk.Paint.kRound_Cap)
        p.setStrokeJoin(sk.Paint.kRound_Join)
    return p


def ink(c, path, col, stroke=0):
    c.drawPath(path, paint(col, stroke))


def box(c, left, t, r, b, col, radius):
    c.drawRoundRect(sk.Rect.MakeLTRB(left, t, r, b), radius, radius, paint(col))


@contextmanager
def local(c, x=0.0, y=0.0, scale=1.0, angle=0.0):
    c.save()
    try:
        c.translate(x, y)
        c.rotate(angle)
        c.scale(*(scale if isinstance(scale, tuple) else (scale, scale)))
        yield
    finally:
        c.restore()


def strand(points):
    """A compact path for the hand-drawn art, with cubic or straight sections."""
    path = sk.Path().moveTo(*points[0])
    for p in points[1:]:
        if len(p) == 2:
            path.lineTo(*p)
        else:
            path.cubicTo(*p)
    return path


MARK = strand(
    [
        (-18, -10),
        (-13, 15, -6, 16, 2, -3),
        (8, -19, -10, -14, -2, 2),
        (4, 16, 13, 16, 18, -10),
    ]
)
MIRA = strand(
    [
        (-165, -135),
        (76, -135),
        (242, -106, 367, 32, 358, 201),
        (356, 263, 326, 297, 355, 346),
        (373, 380, 425, 427, 431, 451),
        (439, 485, 366, 473, 372, 500),
        (375, 513, 394, 520, 389, 530),
        (383, 543, 345, 542, 345, 548),
        (345, 553, 389, 553, 380, 570),
        (373, 583, 351, 585, 354, 603),
        (355, 625, 389, 684, 342, 715),
        (312, 738, 208, 705, 201, 762),
        (195, 892, 283, 925, 373, 1178),
        (320, 1300),
        (-165, 1300),
    ]
).close()
SAM = strand(
    [
        (-165, -145),
        (200, -145),
        (361, 25, 346, 175, 320, 214),
        (301, 264, 347, 412, 389, 456),
        (416, 481, 329, 488, 334, 500),
        (349, 511, 372, 515, 383, 524),
        (387, 541, 324, 534, 328, 540),
        (324, 547, 371, 544, 367, 559),
        (365, 580, 348, 581, 351, 593),
        (361, 635, 359, 712, 302, 731),
        (223, 752, 206, 739, 202, 798),
        (200, 905, 375, 913, 388, 1180),
        (-165, 1180),
    ]
).close()
FRINGE = strand(
    [
        (-165, 949),
        (177, 826, 135, 675, 135, 476),
        (10, 561, -10, 324, 136, 380),
        (218, 325, 193, 271, 193, 144),
        (203, 279, 322, 205, 405, 106),
        (453, 44, 327, -124, 222, -135),
        (-165, -150),
    ]
).close()
HAIR = strand(
    [
        (-165, 579),
        (22, 546, 47, 471, 62, 384),
        (104, 325, 156, 380, 155, 417),
        (255, 450, 190, 344, 177, 315),
        (121, 242, 151, 154, 270, 119),
        (323, 142, 398, 136, 409, 68),
        (459, 15, 431, -43, 362, -87),
        (-165, -166),
    ]
).close()
BEARD = strand(
    [
        (-165, 698),
        (-10, 703, 134, 677, 151, 524),
        (225, 614, 273, 663, 351, 622),
        (386, 722, 315, 774, 233, 780),
        (113, 792, -7, 811, -165, 782),
    ]
).close()


def eyes(c, sam, f):
    """Keep the two speakers recognizable when their portraits become avatars."""

    def line(*points, w=12):
        ink(c, strand(points), INK, w)

    if sam:
        ink(c, HAIR, INK)
        ink(c, BEARD, INK)
        line((68, 369), (161, 366, 199, 312, 217, 310), w=16)
        with local(c, 311, 316, angle=6):
            c.drawCircle(0, 0, 105, paint(LIME))
            c.drawCircle(0, 0, 106, paint(INK, 16))
            line((-58, 27), (-22, 16, 6, 18, 27, 18), w=10)
            blink = ease(f, 64, 69) - ease(f, 69, 76)
            box(c, -41, -21 + 38 * blink, -12, 20, INK, 12)
        lift = 18 * (ease(f, 5, 39) - ease(f, 96, 118))
        line((217, 180), (243, 156 - lift, 285, 156 - lift, 307, 168))
    else:
        ink(c, FRINGE, INK)
        line((208, 290), (241, 266, 281, 258, 310, 264))
        open_eye = ease(f, 12, 23) - ease(f, 75, 92)
        y = 357 - 22 * open_eye
        line((211, 337), (237, y, 277, y, 297, 344))
        box(c, 263, 347 - open_eye * 19, 284, 352 + open_eye * 20, INK, 10)
        for x in (222, 245, 268):
            line((x, y - 8), (x - 12, y + 7 - open_eye * 35), w=8)
        c.drawCircle(99, 518, 24, paint(LIME))


class Study:
    def __init__(self, font):
        lt.check_face(font)
        self.font = font
        question = self.line("What did we decide?", 95)
        self.question = kt.Phrase(question, ["What did", "we", "decide?"])
        self.bow = g.Flex(question.path)
        self.answer = self.line("Ship on Friday.", 122)
        self.words = g.TypeOnPath(self.answer)
        # Reuse the same typesetting in the portraits and in the crossing.
        self.chat = [
            "When can we ship?   Is the brief ready?   Should I post it?   New build is up.   Can we check on Monday?",
            "I’ll ask.   All set for launch.   Are we clear?   Will do.   What’s left?   Happy to take a look.   Yes!",
            "What time?   Talk to Mira.   About that file...   New version in your inbox.   Next week?   Good point.",
            "All clear.  Got it!   When do we ship?   Can’t wait.   Love it.   What do you think?   I just saw it!",
            "Monday was the plan.   Keep everyone posted.   Did anyone catch that?   It’s in the notes.   Almost there!",
            "Can we go early?   There’s one fix left.   Let me know.   The new site looks great!   Nice work.",
            "We’ve got a draft.   Please check.   What links do we need?   Is this the right file?   Thanks, Sam!",
            "Just saw the preview.   Is there still time to test it?   Should be.   I’ll ask.   New date yet?",
            "Can you check this?   The team is here.   We’re on it.   I just heard back.   It works!",
            "Did anyone catch that?   Can you ask Mira?   Eight o’clock?   Sam’s on the call now.   Ready?",
            "Thanks.   Photos are in.   Can I share the link?   I have the notes.   Let’s take a look.",
            "Any word?   Let’s check with the team.   Who’s going?   Don’t forget.   Over to you.",
            "One last fix.   Can you review?   Can I see it on my phone?   There’s a new version.   Great!",
        ]
        self.other = [g.TypeOnPath(self.line(s, 22, spacing=0)) for s in self.chat]

        # Layout once. Keep the decision alive from the speech to its original.
        left, right = self.answer.ink[::2]
        self.open_mark = self.line("“", 187, left - 78, 500)
        self.close_mark = self.line("”", 187, right + 78, 500)
        self.room = lt.ink_window(self.close_mark.path)
        self.by = self.line("Mira   10:42", 48, 0, 0, align=0, spacing=-0.02)
        self.source = motion.row([87, self.by, 36], 960, [20, 24])
        self.message = self.line(
            "Ship on Friday. Sam, post the news.", 74, 340, 540, 0, -0.027
        )
        self.decision = kt.SharedText(self.answer, self.message, self.answer.text)
        self.more = self.message.select("Sam, post the news.")
        self.moment = self.by.select("10:42")
        self.follow = [
            self.message.select(text) for text in ("Sam,", "post", "the news.")
        ]

        # Recompose the second clause. Mark only an assignment, never completion.
        self.name = self.message.select("Sam")
        clause = self.message.select("post the news")
        self.action = self.line("Post the news", 74, *clause.anchor(), spacing=-0.027)
        tail = clause.ink[2] - self.action.ink[2]
        self.action = self.line(
            "Post the news",
            74,
            self.action.anchor()[0] + tail,
            self.action.anchor()[1],
            spacing=-0.027,
        )
        self.case = kt.SharedText(self.message, self.action, "ost the news")

        def contours(ink):
            return sorted(
                g.outlines(ink.path, resolve=True),
                key=lambda p: p.computeTightBounds().width(),
            )

        small, large = (
            contours(self.message.select("p", 1)),
            contours(self.action.select("P")),
        )
        if len(small) != 2 or len(large) != 2:
            raise ValueError("Choose a sans with one closed bowl in p and P.")
        self.switch = [
            g.Morph(a, b, "extrema", step=1.5)
            for a, b in zip(small, large, strict=True)
        ]
        self.lower = g.Flex(clause.path, step=2.4)
        self.upper = g.Flex(self.action.path, step=2.4)
        self.assignee = g.Flex(self.name.path, step=2.4)
        self.person = self.name.anchor()[0]
        self.press = self.action.anchor()[0]
        self.split = (self.message.select("Sam,").ink[2] + clause.ink[0]) / 2
        self.comma = self.message.select(",")
        self.period = self.message.select(".", 1)
        width = self.action.ink[2] - self.action.ink[0]
        who = self.name.ink[2] - self.name.ink[0]
        self.row = motion.row(
            [84, width * 1.4, 116, who * 1.19], 960, [39, 132, 27], safe=(90, 1830)
        )

    def line(self, text, size, x=960, y=540, align=0.5, spacing=-0.035):
        return lt.shape(self.font, text, tracking=spacing).place(
            size, x, y, align=align, center_ink=True
        )

    @cached_property
    def chatter(self):
        # Print once on a transparent ground. The two sides move independently.
        pic = sk.Surface(864, 1420)
        c = pic.getCanvas()
        c.clear(0)
        for i in range(-27, 28):
            if i:
                row = self.line(
                    self.chat[i % len(self.chat)], 22, 428, 702 + i * 26, spacing=0
                )
                ink(c, row.path, 0x781A1031)
            else:
                row = self.line(self.answer.text, 20, 428, 702)
                ink(c, row.path, 0x781A1031)
        return pic.makeImageSnapshot()

    def portrait(self, c, sam, f, mini=False):
        x = 1920 if sam else 0
        drift = (
            0
            if mini
            else (
                15 * math.cos(f * 0.049 + sam)
                - 9
                - 505 * ease(f, 92 + 6 * sam, 141 + 9 * sam)
            )
        )
        with local(c, x, 0, (-1 if sam else 1, 1)):
            c.translate(drift, 0)
            mask = SAM if sam else MIRA
            ink(c, mask, LILAC if sam else APRICOT)
            if not mini:
                with local(c):
                    c.clipPath(mask, doAntiAlias=True)
                    if sam:
                        c.translate(426, 0)
                        c.scale(-1, 1)
                    xx = np.linspace(-130, 734, 60) - f * 0.93
                    wave = (
                        35
                        * np.sin(xx / 170 + f / 24 + sam * 2.7)
                        * (1 - ease(f, 48, 88))
                    )
                    g.Ribbon(np.c_[xx, wave - 162], np.c_[xx, 1258 - 0.55 * wave]).draw(
                        c, self.chatter, divisions=5, bleed=0
                    )
            eyes(c, sam, f)

    def lift(self, f):
        def rise(x, y):
            u = np.clip((f - 77 - (x - 440) * 0.012) / 25, 0, 1)
            t = u**3 * (10 + u * (6 * u - 15))
            return x + 22 * t, y - 680 * t

        return self.bow.map(rise)

    def reply(self, f, *, decision_only=False):
        """Straighten the decision and push the neighboring replies off screen."""
        lift = ease(f, 82, 120)
        final = ease(f, 111, 152)
        zoom = ease(f, 91, 129)
        gap = 26 + 123 * zoom
        amp = 127 * zoom**0.65 * (1 - final)
        half = gap / 2 + 647 * final
        count = 0 if decision_only else math.ceil(max(0, (560 + amp - half) / gap))
        # Sample each row in the same x coordinates. Each row moves on its
        # own clock. Draw the important one last and leave it alone to read.
        for row in [j for i in range(count, 0, -1) for j in (i, -i)] + [0]:
            dist = abs(row)
            kick = (
                10 * math.sin(dist * 0.57 + row * 2.7) ** 2 + min(dist * 0.47, 12)
                if row
                else 0
            )
            move = ease(f, 83 + kick, 120 + kick)
            if move <= 0:
                continue
            center_y = self.words.y + np.sign(row) * (half + (dist - 0.5) * gap)
            left = 119 - 405 * lift
            right = left + (2440 - left) * move + 163 * (1 - move)
            v = np.linspace(0.00001, 0.99999, 132)
            x = left + (right - left) * v
            y = center_y - amp * np.sin(x / 353 + 3.1 * lift)
            width = gap / 2 - 2 + 3 * lift if row else half + 1
            taper = np.sqrt(
                (1 - np.maximum(1 - 10 * v, 0) ** 2)
                * (1 - np.maximum(24 * v - 23, 0) ** 2)
            )
            ry = width * taper
            axis = motion.Polyline(np.c_[x, y])
            band = g.Ribbon(np.c_[x, y - ry], np.c_[x, y + ry])
            if row:
                fg = color(APRICOT, INK, 0.46 - 0.17 * zoom)
                bg = color(
                    APRICOT, LILAC, 0.175 * math.sin(1.7 * row) ** 2 * (1 - final)
                )
                at = 0.5 * axis.length + math.sin(50 * row) * 135 * lift
                tx = self.other[row % len(self.other)].at(
                    axis, at, scale=1 + 3.7 * zoom, extend=True
                )
            else:
                center = stage.mix(0.5 * (right + left), self.words.x, ease(f, 95, 141))
                at = np.interp(center, x, axis.distances)
                tx = self.words.at(
                    axis, at, scale=stage.mix(20 / 122, 1, zoom), extend=True
                )
                fg = INK
                bg = color(APRICOT, LIME, ease(f, 83, 94))
            alpha = round(255 * ease(f, 83 + kick, 88 + kick))
            yield (
                band.band(),
                (bg & 0xFFFFFF) | (alpha << 24),
                tx,
                (fg & 0xFFFFFF) | (alpha << 24),
            )

    def opening(self, c, f):
        c.clear(CREAM)
        if f < 141:
            for sam in (False, True):
                self.portrait(c, sam, f)
            if f < 77:
                for word in self.question.read(
                    f, (-8, 2, 9), half=3, offset=(13, 39), balance=True, lead=5
                ):
                    word.draw(c, INK, blur=10)
            elif f < 119:
                ink(c, self.lift(f), INK)
        if f > 83:
            for mask, ground, letters, foreground in self.reply(f):
                ink(c, mask, ground)
                with local(c):
                    c.clipPath(mask, doAntiAlias=True)
                    ink(c, letters, foreground)

    def avatar(self, c, sam, x, y, r):
        if r <= 0:
            return
        with local(c, x, y):
            c.clipPath(sk.Path().addCircle(0, 0, r), doAntiAlias=True)
            c.drawPaint(paint(LILAC if not sam else APRICOT))
            k = r / 392
            with local(c, (-1718 if sam else -196) * k, -414 * k, scale=k):
                self.portrait(c, sam, 33, True)

    def label(self, c, name, size, x, y, col, align=0.5):
        row = self.line(name, size, x, y, align, -0.022)
        ink(c, row.path, col)
        return row

    def sign(self, c, x, y, size, positive=False):
        col = INK if positive else CREAM
        row = self.line("Threadway", size, 0, 0, 0)
        spans = motion.row([40.7 * size / 37, row], x, 0.28 * size)
        with local(c, spans[0].center, y, size / 37):
            ink(c, MARK, INK if positive else LIME, 4.7)
        with local(c, spans[1].left, y):
            ink(c, row.path, col)

    def diagonal(self, c, x, y, p=1, col=INK):
        with local(c, x, y, p):
            ink(c, strand([(-14, 14), (14, -14), (-10, -14)]), col, 4)
            ink(c, strand([(14, -14), (14, 10)]), col, 4)

    def mouth(self, f):
        """Let the closing punctuation uncover the source without moving the camera."""
        p = ease(f, 236, 295)
        x, y = self.room.center
        k = stage.zoom(1, self.room.cover(1940, 1100), p)
        u = ease(f, 252, 297)
        a = stage.mix(x, 960, u) - k * x
        b = stage.mix(y, 540, u) - k * y
        mask = sk.Path()
        self.close_mark.path.transform(
            sk.Matrix.MakeAll(k, 0, a, 0, k, b, 0, 0, 1), mask
        )
        return mask

    def branding(self, c, f, positive=True):
        u = ease(f, 249, 293)
        t = ease(f, 161, 188)
        if t == 0:
            return
        x = stage.mix(960, 318, u)
        y = stage.mix(146, 101, u) - 190 * (1 - t)
        self.sign(c, x, y, 53, positive)

    def author(self, c, f, tone=INK):
        # The same sender, name and timestamp lead directly to the real message.
        p = ease(f, 260, 321)
        v = stage.settle(f, 166, 200)
        if not v:
            return
        hover = ease(f, 214, 225) - ease(f, 239, 254)
        press = ease(f, 227, 233) - ease(f, 233, 241)
        left, title, action = self.source
        y = stage.mix(386, 418, p)
        dx = stage.mix(title.left, 340, p)
        k = 1 - 0.065 * press
        with local(c, 960, y, k):
            c.translate(-960, 0)
            self.avatar(
                c, False, stage.mix(left.center, 229, p), 0, stage.mix(44, 57, p) * v
            )
            with local(c, dx, 0):
                # Reveal letters at their final size behind the speaker.
                c.clipRect(sk.Rect.MakeLTRB(-2, -45, title.width + 4, 45))
                c.translate(0, 79 * (1 - ease(f, 171, 199)))
                ink(c, self.by.path, tone)
                if f >= 261 and tone == CREAM:
                    ink(c, self.moment.path, color(tone, 0xFFA496BD, p))
                if hover:
                    box(c, 0, 31, title.width * hover, 34, tone, 2)
            arrow = stage.settle(f, 185, 208) * (1 - ease(f, 236, 250))
            if arrow:
                self.diagonal(c, action.center + 7 * hover, -7 * hover, arrow, tone)
        if 189 < f < 264:
            t = ease(f, 189, 226)
            out = ease(f, 236, 260)
            aim = (action.center + 12, 381)
            x = stage.mix(2010, aim[0], t) + 96 * out
            y = stage.mix(-92, aim[1], t) + 100 * math.sin(math.pi * t) - 158 * out
            pointer = strand(
                [(0, 0), (0, 62), (15, 47), (29, 75), (41, 69), (27, 41), (48, 41)]
            ).close()
            with local(c, x, y, (1 - 0.17 * press) * (1 - out), -20):
                ink(c, pointer, CREAM, 8)
                ink(c, pointer, INK)

    def app(self, c, f):
        """One short look at the thread. Surround the answer only after it moves."""
        muted = 0xFF9D91B3
        soft = 0xFFD7CCE7
        slide = ease(f, 282, 312)
        right = ease(f, 289, 320)
        with local(c):
            c.clipRect(sk.Rect.MakeLTRB(620, 43, 1796, 160))
            c.translate(0, -100 * (1 - slide))
            self.label(c, "# launch", 53, 960, 101, CREAM)
            with local(c, 1570, 99):
                c.drawCircle(-5, -6, 19, paint(soft, 4.6))
                ink(c, strand([(9, 7), (23, 22)]), soft, 5)
            for x in (1676, 1694, 1712):
                c.drawCircle(x, 101, 4.5, paint(soft))
        if slide > 0:
            box(c, 138, 176, 138 + 1644 * slide, 179, 0xFF473659, 1)

        if right > 0:
            with local(c):
                c.clipRect(sk.Rect.MakeLTRB(134, 191, 1730, 354))
                c.translate(0, -146 * (1 - right))
                self.avatar(c, True, 229, 278, 43)
                self.label(c, "Sam", 44, 340, 270, LILAC, 0)
                self.label(c, "10:39", 41, 465, 270, muted, 0)
                self.label(c, "Have we picked a date?", 51, 643, 270, soft, 0)
        if 294 < f:
            # Release whole words in reading order. Track the already visible
            # period until it stops and keep the original space after it.
            edge = self.decision.path(ease(f, 260, 320)).computeTightBounds().right()
            x = edge - self.decision.target.ink[2]
            for i, part in enumerate(self.follow):
                u = ease(f, 294 + 6 * i, 320 + 6 * i)
                if u > 0:
                    with local(c, x, 0):
                        c.clipRect(sk.Rect.MakeLTRB(0, 464, 1920, 582))
                        c.translate(0, 88 * (1 - u))
                        ink(c, part.path, CREAM)
        dock = ease(f, 284, 334)
        with local(c, 0, (1 - dock) * 288):
            box(c, 145, 852, 1775, 998, 0xFF33244B, 48)
            ink(c, strand([(211, 925), (255, 925)]), LILAC, 4)
            ink(c, strand([(233, 903), (233, 947)]), LILAC, 4)
            self.label(c, "Message #launch", 50, 323, 923, muted, 0)
            c.drawCircle(1690, 925, 46, paint(0xFF524169))
            ink(c, strand([(1672, 922), (1690, 904), (1708, 922)]), LILAC, 4)
            ink(c, strand([(1690, 905), (1690, 947)]), LILAC, 4)
        if f > 324:
            t = stage.settle(f, 324, 359)
            self.avatar(c, True, 229, 715, 43 * t)
            for i in range(3):
                delay = f - 335 - 6 * i
                v = stage.settle(delay, 0, 26)
                self_y = 715 - 12 * math.sin(math.pi * ease(delay, 14, 39))
                c.drawCircle(346 + 31 * i, self_y, 9 * v, paint(muted))

    def highlight(self, c, f):
        left, _, end, _ = self.decision.target.ink
        start, _, r, _ = self.more.ink
        middle = (end + start) / 2
        a = stage.mix(left - 16, middle + 2, ease(f, 365, 393))
        z = stage.mix(left - 16, middle - 2, ease(f, 321, 353))
        z = stage.mix(z, r + 16, ease(f, 356, 388))
        if z > a:
            with local(c):
                block = sk.Path().addRoundRect(sk.Rect.MakeLTRB(a, 487, z, 593), 12, 12)
                c.clipPath(block, doAntiAlias=True)
                c.drawPaint(paint(color(LIME, LILAC, ease(f, 361, 388))))
                ink(c, self.message.path, INK)

    def cite(self, c, f):
        c.clear(LIME)
        p = ease(f, 260, 320)
        decision = self.decision.path(p)
        if f >= 297:
            c.clear(INK)
            self.branding(c, f, False)
            self.author(c, f, CREAM)
            ink(c, decision, CREAM)
            self.app(c, f)
            self.highlight(c, f)
            return
        if f <= 236:
            for i, text in enumerate((self.open_mark, self.close_mark)):
                x, y = text.anchor()
                k = stage.settle(f, 154 + i * 7, 180 + i * 7)
                if k:
                    with local(c, x, y, k):
                        c.translate(-x, -y)
                        ink(c, text.path, INK)
        elif f < 297:
            k = 1 - ease(f, 236, 259)
            if k:
                x, y = self.open_mark.anchor()
                with local(c, x, y, k):
                    c.translate(-x, -y)
                    ink(c, self.open_mark.path, INK)
        self.branding(c, f)
        self.author(c, f)
        ink(c, decision, INK)
        if f > 236:
            with local(c):
                c.clipPath(self.mouth(f), doAntiAlias=True)
                c.drawPaint(paint(INK))
                self.branding(c, f, False)
                self.author(c, f, CREAM)
                ink(c, decision, CREAM)
                if f > 281:
                    self.app(c, f)
                    self.highlight(c, f)

    def verb(self, f):
        if f <= 445:
            return self.lower
        if f >= 475:
            return self.upper
        p = ease(f, 445, 475)
        result = self.case.path(p)
        result.setFillType(sk.PathFillType.kEvenOdd)
        for part in self.switch:
            result.addPath(part.at(p))
        return g.Flex(result, step=2.4)

    def transfer(self, f):
        # The origin and destination widths depend on the actual typeface.
        out = ease(f, 410, 460)
        cross = ease(f, 439, 531)
        pack = ease(f, 508, 570)
        weave = out * (1 - pack)
        pitch = 224 * weave
        extra = 1260 * ease(f, 424, 471)
        first, task, _, name = self.row
        shift = ease(f, 409, 451)
        body_x = stage.mix(stage.mix(self.press, 1214, out), task.center, cross)
        name_x = stage.mix(stage.mix(self.person, 576, out), name.center, cross)
        kname = 1 + 1.24 * out - 1.05 * pack
        kitem = 1 + 0.9 * out - 0.5 * pack
        rad = stage.mix(43, 93, shift) - 35 * pack
        left = name_x - (self.person - self.name.ink[0]) * kname
        face = stage.mix(229, left - rad - 37, shift) + 10 * pack
        # The crossings live beyond both pieces of ink, including the portrait.
        left_edge = min(body_x - kitem * self.action.advance * 0.5, face - rad)
        r = max(
            body_x + kitem * self.action.advance * 0.5,
            name_x + kname * self.name.advance * 0.5,
        )
        bow = 55 * weave
        tie = weave * ease(f, 419, 479) * (1 - ease(f, 501, 532))

        def offset(xx, side):
            v = np.clip(np.maximum(left_edge + 22 - xx, xx - r + 22) / 531, 0, 1)
            curl = v * v * (3 - 2 * v)
            return side * (pitch - 523 * tie * curl) + bow * np.sin(
                (xx - 885) / 274 + cross * 5
            )

        def belt(sam):
            if sam:
                left = (self.decision.target.ink[2] + self.more.ink[0]) / 2 + 2
                right = self.split
                base, x = self.person, name_x
                side = -1
                scale = kname
                tint = color(LILAC, APRICOT, out)
            else:
                left = self.split
                right = self.more.ink[2] + 16
                base, x = self.press, body_x
                side = 1
                scale = kitem
                tint = LILAC
            a = x + (left - base) * scale - extra
            b = x + (right - base) * scale + extra
            a = stage.mix(a, face if sam else first.center, ease(f, 494, 549))
            b = stage.mix(
                b, face if sam else first.center, ease(f, 508 + 9 * sam, 549 + 11 * sam)
            )
            mask = sk.Path()
            if b - a > 0.1:
                # Sample the ends more densely. Keep a little extra width on
                # steep bends, so the two far crossings still carry weight.
                xx = a + (b - a) * 0.5 * (1 - np.cos(np.linspace(0, math.pi, 225)))
                yy = 540 + offset(xx, side)
                h = (53 + 78 * out) * min(1, (b - a) / 211)
                r0 = min(0.44 * (b - a), 0.86 * h, 12 + 29 * out)
                z = np.clip(r0 - np.minimum(xx - a, b - xx), 0, r0)
                ha = h - r0 + np.sqrt(np.maximum(0, r0 * r0 - z * z))
                d = np.gradient(yy, xx)
                thick = ha * (1 + 0.45 * d * d / (1 + d * d))
                mask = g.Ribbon(np.c_[xx, yy - thick], np.c_[xx, yy + thick]).band()

            def tx(u, v):
                m = x + (u - base) * scale
                return m, 540 + (v - 540) * scale + offset(m, side)

            letters = (self.assignee if sam else self.verb(f)).map(tx)
            if f < 430:
                dot = self.comma if sam else self.period
                cx, cy = dot.anchor()
                k = 1 - ease(f, 414, 430)
                p = g.Flex(dot.path)
                letters.addPath(
                    p.map(lambda u, v: tx(cx + k * (u - cx), cy + k * (v - cy)))
                )
            return mask, tint, letters

        return (
            belt(True),
            belt(False),
            (face, stage.mix(715, 540 + offset(face, -1), shift), rad),
        )

    def checkbox(self, c, f):
        p = stage.settle(f, 549, 582)
        if p > 0:
            x = self.row[0].center
            with local(c, x, 540, p):
                c.translate(-x, -540)
                ink(c, self.check, LIME, 7)

    def task(self, c, f):
        c.clear(INK)
        if f >= 570:
            me, job, portrait = self.rest
            for part in (me, job):
                ink(c, part.path, CREAM)
            self.avatar(c, True, *portrait)
            self.checkbox(c, f)
            return
        if f <= 414:
            self.highlight(c, 403)
            self.avatar(c, True, 229, 715, 43)
            return
        me, job, portrait = self.transfer(f)

        def band(unit):
            mask, bg, letters = unit
            ink(c, letters, CREAM)
            with local(c):
                c.clipPath(mask, doAntiAlias=True)
                c.drawPaint(paint(bg))
                ink(c, letters, INK)

        # One overpass and one underpass. Share a clipping edge between them.
        for start, end, plates in ((-1, 960, (job, me)), (960, 1921, (me, job))):
            with local(c):
                c.clipRect(sk.Rect.MakeLTRB(start, -1, end, 1081))
                back, front = plates
                band(back)
                if 438 < f < 535:
                    # Only the lower weave receives the contact shadow.
                    with local(c):
                        c.clipPath(back[0], doAntiAlias=True)
                        c.translate(0, 26)
                        shadow = paint(0x731A1031)
                        shadow.setMaskFilter(
                            sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, 33)
                        )
                        c.drawPath(front[0], shadow)
                band(front)
        self.avatar(c, True, *portrait)
        self.checkbox(c, f)

    @cached_property
    def check(self):
        x = self.row[0].center
        return sk.Path().addRoundRect(
            sk.Rect.MakeLTRB(x - 38.5, 501.5, x + 38.5, 578.5), 12, 12
        )

    @cached_property
    def thread(self):
        # The task outline and the final pen stroke are both open at the same seam.
        x = self.row[0].center
        start = self.check

        def walk(path, count):
            tape = sk.PathMeasure(path, False, 8)
            return np.array(
                [
                    tuple(tape.getPosTan(float(s))[0])
                    for s in np.linspace(0, tape.getLength(), count)
                ]
            )

        check = walk(start, 126)
        index = np.argmin((check[:, 0] - x - 34) ** 2 + (check[:, 1] - 505) ** 2)
        check = np.roll(check[:-1], -index, axis=0)
        return motion.stroke_pair(np.vstack([check, check[0]]), walk(MARK, 242))

    @cached_property
    def signature(self):
        # Drawn bounds include the round ends of the mark.
        word = self.line("Threadway", 136, 0, 0, 0)
        k = 136 / 37
        shape = sk.Path()
        paint(LIME, 4.7).getFillPath(MARK, shape)
        a, b, d, e = shape.computeTightBounds()
        y = -(b + e) * k / 2
        left, t, r, h = a * k, b * k + y, d * k, e * k + y
        xt = r + 38
        w = word.ink
        u, v = motion.center_mark([(left, t, r, h), (xt, w[1], xt + w[2], w[3])])
        return (u, v + y), k, (xt + u, v), word

    def close(self, c, f):
        c.clear(INK)
        # Transfer both words and the person to the three colored strands.
        release = ease(f, 625, 675)
        settle = ease(f, 719, 768)
        center, k, (xt, yt), name = self.signature
        large = 27.8
        size = stage.mix(large, k, settle)
        p = self.thread.arc()
        x, y = self.row[0].center, 540
        rail = np.c_[x - 320 * release + 1752 * p, y + 64 * np.sin(p * 8 + release * 4)]
        u = np.asarray(motion.sweep(f, 680 - 14 * p, 41))
        track = self.thread.start * (1 - u[:, None]) + rail * u[:, None]
        pulse = motion.sweep(f, 693 + 14 * p, 38)
        sig = (
            self.thread.stop * size
            + (1 - settle) * np.array([960, 540])
            + settle * np.asarray(center)
        )
        track = track + (sig - track) * pulse[:, None]
        if f <= 672:
            front = track[-1, 0] - 210 * (1 - ease(f, 625, 639))
            line = track[-1, 1]
            me, job, portrait = self.rest

            def spool(x, y):
                a = np.clip((x - front) / 220, 0, 1)
                t = a * a * (3 - 2 * a)
                return (x - front) * t + front, line + (y - line) * t

            for part in (me, job):
                ink(c, part.map(spool), CREAM)
            x, y, r = portrait
            a, b = spool(x, y)
            self.avatar(c, True, a, b, r * ease(x - front, 0, 196))

        tangle = ease(f, 635, 671) * (1 - ease(f, 720, 744))
        width = stage.mix(7, 4.7 * size, ease(f, 646, 703))

        def trace(xy, col, w):
            if w <= 0.01:
                return
            ink(c, sk.Path().addPoly(list(map(tuple, xy)), False), col, w)

        if f < 768:
            layers = [(track, LIME, width * (1 - 0.63 * tangle))]
            if tangle:
                # A short secant is stable even when a loop first folds back.
                a = np.maximum(p - 0.013, 0)
                b = np.minimum(p + 0.013, 1)
                dx, dy = [np.interp(b, p, v) - np.interp(a, p, v) for v in track.T]
                n = np.c_[-dy, dx] / np.maximum(0.001, np.hypot(dx, dy))[:, None]
                twist = np.sin(p * math.pi * 5 - f * 0.077)
                distance = stage.mix(
                    (42 + width * 0.52) * twist, 0.343 * width, ease(f, 668, 706)
                )
                for side, tint in ((-1, APRICOT), (1, LILAC)):
                    xy = track + side * tangle * distance[:, None] * n
                    layers.append(
                        (xy, color(LIME, tint, tangle), width * 0.33 * tangle)
                    )
            if f == 625:
                ink(c, self.check, LIME, 7)
            else:
                for layer in layers:
                    trace(*layer)
                # Repaint the overpass in drawing order across the other arm.
                if 675 < f < 745:
                    here = (p > 0.512) & (p < 0.78)
                    for xy, tint, w in layers:
                        trace(xy[here], tint, w)
        else:
            with local(c, *center, k):
                ink(c, MARK, LIME, 4.7)
        if f > 739:
            margin = 960 + large * 20.35 - (center[0] + k * 20.35)
            with local(c, xt + (1 - settle) * margin, yt):
                if f >= 784:
                    ink(c, name.path, CREAM)
                else:
                    c.clipRect(sk.Rect.MakeLTRB(-3, -96, name.ink[2] + 3, 82))
                    # Draw the outline once. Different rasterization of single
                    # glyphs can shimmer when they settle into the full word.
                    row = sk.Path()
                    for glyph in name.clusters:
                        start = 739 + 18 * glyph.left / name.ink[2]
                        dy = 150 * (1 - ease(f, start, start + 27))
                        row.addPath(glyph.path, 0, dy)
                    ink(c, row, CREAM)

    @cached_property
    def rest(self):
        me, job, portrait = self.transfer(590)
        return g.Flex(me[2]), g.Flex(job[2]), portrait

    def draw(self, c, f):
        if f < 154:
            self.opening(c, f)
        elif f < 411:
            self.cite(c, f)
        elif f < 625:
            self.task(c, f)
        else:
            self.close(c, f)

    def image(self, f, height):
        width = height * 16 // 9
        surface = sk.Surface(width, height)
        c = surface.getCanvas()
        c.scale(height / 1080, height / 1080)
        self.draw(c, f)
        return surface.makeImageSnapshot()

    def sheet(self, path):
        surface = sk.Surface(1296, 736)
        c = surface.getCanvas()
        c.clear(0xFF747887)
        for i, f in enumerate(POSES):
            c.drawImage(self.image(f, 180), 2 + i % 4 * 324, 2 + i // 4 * 184)
        png = surface.makeImageSnapshot().encodeToData(sk.kPNG, 100)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as fp:
            fp.write(bytes(png))

    def movie(self, path, height, samples):
        def picture(t, i):
            return g.rgb(self.image(t * FPS, height))

        def exposure(t):
            # A sharp frame is enough during the quiet reads and the last hold.
            f = t * FPS
            return (
                samples
                if any(
                    a <= f <= b
                    for a, b in (
                        (0, 34),
                        (76, 151),
                        (155, 198),
                        (208, 336),
                        (359, 394),
                        (411, 574),
                        (625, 785),
                    )
                )
                else 1
            )

        stage.render(
            picture,
            path,
            SECONDS,
            width=height * 16 // 9,
            height=height,
            fps=FPS,
            samples=exposure,
            cuts=(411,),
            check=lambda i: print(f"Threadway {i // FPS} / {SECONDS} s", flush=True),
            shutter=0.34,
            threads=2,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--sheet", type=Path, help="PNG showing sixteen stages")
    parser.add_argument("--movie", type=Path, help="silent fourteen-second MP4")
    parser.add_argument(
        "--height", type=int, choices=(360, 540, 720, 1080), default=540
    )
    parser.add_argument(
        "--samples",
        type=int,
        choices=range(1, 9),
        default=2,
        help="max exposures on moving frames",
    )
    args = parser.parse_args()
    if not (args.sheet or args.movie):
        parser.error("Choose --sheet or --movie or both.")
    for dest, suffix in ((args.sheet, ".png"), (args.movie, ".mp4")):
        if dest and (dest.exists() or dest.suffix.lower() != suffix):
            parser.error(f"Choose an unused {suffix} path for {dest}.")
    try:
        study = Study(args.font)
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))
    if args.sheet:
        study.sheet(args.sheet)
    if args.movie:
        study.movie(args.movie, args.height, args.samples)


if __name__ == "__main__":
    main()
