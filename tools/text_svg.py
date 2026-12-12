"""Draws docs/text-flow.svg (how text is read and asked for) and docs/studio-flow.svg (how a studio is guessed), in
the style of duplicates-flow.svg and search-flow.svg. Run: python3 tools/text_svg.py docs"""
import sys
OUT = sys.argv[1]
A, BG, BOX, EDGE, INK, MUT, DIM = "#ffb366", "#202b33", "#30404d", "#394b59", "#f5f8fa", "#a7b6c2", "#5c7080"
STYLE = '''  <style>
    text{font-family:-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,'DejaVu Sans',sans-serif}
    .h{font-size:22px;font-weight:800;fill:#f5f8fa}
    .t{font-size:16px;font-weight:800;fill:#f5f8fa}
    .n{font-size:13px;font-weight:800;fill:#202b33}
    .m{font-size:13px;fill:#a7b6c2}
    .k{font-size:13px;font-weight:800;letter-spacing:.5px}
    .c{font-size:12px;font-family:ui-monospace,'SF Mono',Menlo,Consolas,'DejaVu Sans Mono',monospace;fill:''' + A + '''}
  </style>'''
W, GAP = 350, 35


class Svg:
    def __init__(self, title, label, height):
        self.o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1160 {height}" width="1160" height="{height}" '
                  f'role="img" aria-label="{label}">', STYLE,
                  f'<defs><marker id="ma" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" '
                  f'orient="auto"><path d="M0 0L10 5L0 10z" fill="{A}"/></marker></defs>',
                  f'<rect x="1" y="1" width="1158" height="{height-2}" rx="14" fill="{BG}" stroke="{EDGE}"/>',
                  f'<text x="24" y="44" class="h">{title}</text>', '<g transform="translate(0 30)">']

    def add(self, line):
        self.o.append(line)

    def row(self, y, heading, steps, first=1, highlight=(), arrows=True):
        """Boxes of (title, [two lines], code), numbered from `first`, joined by arrows when `arrows`."""
        self.add(f'<text x="20" y="{y-20}" class="k" fill="{A}">{heading}</text>')
        for i, (t, lines, code) in enumerate(steps):
            x = 20 + i * (W + GAP)
            hi = i in highlight
            self.add(f'<rect x="{x}" y="{y}" width="{W}" height="105" rx="10" fill="{BOX}" '
                     f'stroke="{A if hi else EDGE}" stroke-width="{2 if hi else 1.5}"/>')
            self.add(f'<circle cx="{x+25}" cy="{y+21}" r="11" fill="{A}"/><text x="{x+25}" y="{y+26}" '
                     f'text-anchor="middle" class="n">{first+i}</text><text x="{x+44}" y="{y+26}" class="t">{t}</text>')
            for j, line in enumerate(lines):
                self.add(f'<text x="{x+14}" y="{y+52+19*j}" class="m">{line}</text>')
            self.add(f'<text x="{x+14}" y="{y+90}" class="c">{code}</text>')
            if arrows and i < len(steps) - 1:
                self.add(f'<path d="M{x+W} {y+52}H{x+W+GAP-2}" fill="none" stroke="{A}" stroke-width="2" '
                         f'marker-end="url(#ma)"/>')

    def chips(self, y, heading, rows, x0=110):
        """A worked example: rows of (name, [chips])."""
        self.add(f'<text x="20" y="{y-20}" class="k" fill="{A}">{heading}</text>')
        for n, (name, items) in enumerate(rows):
            top = y + n * 40
            self.add(f'<text x="20" y="{top+19}" class="m">{name}</text>')
            x = x0
            for item in items:
                w = 16 + 7.6 * len(item)
                self.add(f'<rect x="{x}" y="{top}" width="{w:.0f}" height="28" rx="6" fill="{BOX}" stroke="{EDGE}"/>'
                         f'<text x="{x+8}" y="{top+19}" class="c">{item}</text>')
                x += w + 10

    def answer(self, x, y, big, small, arrow_from=None):
        if arrow_from is not None:
            self.add(f'<path d="M{arrow_from} {y+28}H{x-6}" fill="none" stroke="{A}" stroke-width="2" marker-end="url(#ma)"/>')
        self.add(f'<rect x="{x}" y="{y}" width="{1140-x}" height="56" rx="10" fill="{A}"/>')
        self.add(f'<text x="{x+16}" y="{y+24}" class="n" style="font-size:15px">{big}</text>')
        self.add(f'<text x="{x+16}" y="{y+44}" class="n" style="font-weight:600">{small}</text>')

    def save(self, name):
        open(f"{OUT}/{name}", "w").write("\n".join(self.o + ["</g></svg>"]) + "\n")


text = Svg("How text in frames is read and found",
           "How text in frames is read and found. During Update search index, five keyframes of each scene and clip "
           "are averaged into one picture, where a watermark stays sharp while the picture blurs; PP-OCRv5 on the ML "
           "server reads it, and the five frames one by one only if it names no studio; only the text is stored. The "
           "text mode then answers from what's stored: one item's text and account handles, the items whose text "
           "contains some words (case, spaces and punctuation ignored), or the studios and performers each item names, "
           "by name, alias, website or handle, never a host's.", 600)
text.row(70, "READ · Update search index, with Read text in frames on", [
    ("Frames", ["5 keyframes, start to end, averaged:", "the picture blurs, a watermark stays sharp"], "one OCR call per video"),
    ("OCR", ["PP-OCRv5 mobile on the ML server;", "each frame too if the average names no studio"], "Immich ML or stashnet-ml"),
    ("Stored", ["only the text, per scene and image;", "read again when the file changes"], "search/text.json"),
])
x3, x2 = 20 + 2 * (W + GAP) + W / 2, 20 + (W + GAP) + W / 2
text.add(f'<path d="M{x3} 175V205H{x2}V243" fill="none" stroke="{A}" stroke-width="2" marker-end="url(#ma)"/>')
text.add(f'<text x="{(x2+x3)/2}" y="198" text-anchor="middle" class="m">no ML server needed from here</text>')
text.row(265, "ASK · the text mode, any of", [
    ("One item", ["the text read in a scene or image,", "and the account handles in it"], "item"),
    ("Words", ["the items whose text contains them;", "case, spaces and punctuation ignored"], "query: 'northlight.com'"),
    ("Names", ["studios and performers by name, alias,", "website or handle; never a host's"], "names: ['studio', 'performer']"),
], first=4, highlight=(2,), arrows=False)
text.chips(440, "ONE CLIP", [("read", ["NORTHLIGHT.COM", "instagram.com/ann_rose", "FOLLOW"]),
                             ("query", ["'northlight.com' finds it", "'ann rose' finds it", "'brightwave' doesn't"]),
                             ("names", ["studio · Northlight (northlight)", "performer · Ann Rose (annrose)"])])
text.save("text-flow.svg")

studio = Svg("How a studio is guessed",
             "How a studio is guessed. The watermark: a studio named in the text read in the item, never a host such as "
             "Instagram or a clip site. The look: the studios of the 25 most alike items in the search index, hosts left "
             "out, which needs no text. The guess: a watermark wins and is sure; else the look, sure when over half "
             "the neighbours share its studio, otherwise with its share to judge by.", 420)
studio.row(70, "GUESS · the studio mode", [
    ("Watermark", ["a studio named in the text:", "name, alias or website; never a host"], "with Read text in frames"),
    ("The look", ["the studios of the 25 most alike", "items in the search index; no hosts"], "needs no text"),
    ("Guess", ["a watermark wins and is sure; else", "the look, sure over half its neighbours"], "{ id, name, how, sure, share }"),
], highlight=(2,))
studio.chips(245, "ONE SCENE", [("text", ["BRIGHTWAVE.TV", "FOLLOW"]),
                                ("watermark", ["Brightwave (brightwave)"]),
                                ("look", ["Brightwave · 14 of 25 alike scenes"])], x0=120)
studio.answer(790, 271, "Brightwave · from its watermark · sure", "the look agrees: share 0.56", arrow_from=750)
studio.save("studio-flow.svg")


# the home page: the idea in one picture
home = Svg("How StashNet reads what's on screen",
           "How StashNet reads what's on screen. Five frames of a video differ, but its watermark is in the same place "
           "in each; averaged into one picture, the picture blurs and the watermark stays sharp, so OCR reads it in "
           "one go. Only the text is kept, such as NORTHLIGHT.COM and instagram.com/ann_rose. From it StashNet finds scenes "
           "by their words, names the studios and performers they mention, and suggests a studio.", 400)
home.add('<defs><filter id="blur" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="5"/></filter>'
         '<clipPath id="big"><rect x="300" y="95" width="240" height="150" rx="8"/></clipPath></defs>')
SCENES = [("#5c3d2e", [("#d9a066", 60, 70, 34), ("#8f563b", 110, 40, 22)]),
          ("#1f4e5f", [("#48aff0", 40, 40, 30), ("#d9a066", 120, 75, 26)]),
          ("#3d2e5c", [("#c274c2", 90, 55, 38), ("#f5f8fa", 40, 80, 14)]),
          ("#2e5c3d", [("#7ab87a", 60, 45, 30), ("#d9a066", 125, 70, 20)]),
          ("#5c2e3d", [("#e06c75", 100, 50, 32), ("#ffb366", 45, 75, 18)])]


def frame(x, y, w, h, bg, blobs, scale=1.0, opacity=1.0):
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{bg}" opacity="{opacity}"/>']
    out += [f'<circle cx="{x+cx*scale:.0f}" cy="{y+cy*scale:.0f}" r="{r*scale:.0f}" fill="{c}" opacity="{opacity}"/>'
            for c, cx, cy, r in blobs]
    return "".join(out)


def mark(x, y, size=11):
    return f'<text x="{x}" y="{y}" text-anchor="end" style="font-size:{size}px;font-weight:800;fill:#f5f8fa;letter-spacing:.5px">NORTHLIGHT.COM</text>'


# five frames, fanned out
for n, (bg, blobs) in enumerate(SCENES):
    x, y = 24 + n * 14, 85 + n * 18
    home.add(frame(x, y, 160, 100, bg, blobs) + f'<rect x="{x}" y="{y}" width="160" height="100" rx="6" fill="none" stroke="{EDGE}"/>' + mark(x + 152, y + 92))
home.add(f'<text x="24" y="300" class="m">5 frames of a video:</text><text x="24" y="318" class="m">each different, the watermark the same</text>')
home.add(f'<path d="M250 170H292" fill="none" stroke="{A}" stroke-width="2" marker-end="url(#ma)"/>')
# averaged: everything blurs, the watermark doesn't
blurred = "".join(frame(300, 95, 240, 150, bg, blobs, 1.5, 0.35) for bg, blobs in SCENES)
home.add(f'<g clip-path="url(#big)"><rect x="300" y="95" width="240" height="150" fill="#2b2b33"/><g filter="url(#blur)">{blurred}</g></g>')
home.add(f'<rect x="300" y="95" width="240" height="150" rx="8" fill="none" stroke="{EDGE}"/>' + mark(530, 234, 15))
home.add(f'<rect x="390" y="218" width="144" height="22" rx="4" fill="none" stroke="{A}" stroke-width="2"/>')
home.add(f'<text x="300" y="300" class="m">averaged: the picture blurs,</text><text x="300" y="318" class="m">the watermark stays sharp</text>')
home.add(f'<path d="M548 170H600" fill="none" stroke="{A}" stroke-width="2" marker-end="url(#ma)"/><text x="574" y="160" text-anchor="middle" class="k" fill="{A}">OCR</text>')
# the text kept
for n, chip in enumerate(["NORTHLIGHT.COM", "instagram.com/ann_rose"]):
    y = 135 + n * 44
    home.add(f'<rect x="608" y="{y}" width="{16 + 7.6 * len(chip):.0f}" height="30" rx="6" fill="{BOX}" stroke="{EDGE}"/><text x="616" y="{y+20}" class="c">{chip}</text>')
home.add(f'<text x="608" y="300" class="m">only the text is kept</text>')
home.add(f'<path d="M790 170H826" fill="none" stroke="{A}" stroke-width="2" marker-end="url(#ma)"/>')
# what it's for
for n, (t, sub) in enumerate([("Find by words", "scenes that show 'northlight.com'"),
                              ("Name who's mentioned", "Northlight, and Ann Rose from a handle"),
                              ("Suggest a studio", "with the scenes that look alike")]):
    y = 85 + n * 62
    home.add(f'<rect x="834" y="{y}" width="302" height="52" rx="10" fill="{BOX}" stroke="{A if n == 2 else EDGE}" stroke-width="{2 if n == 2 else 1.5}"/>'
             f'<text x="850" y="{y+22}" class="t" style="font-size:15px">{t}</text><text x="850" y="{y+41}" class="m">{sub}</text>')
home.save("ocr-home.svg")
