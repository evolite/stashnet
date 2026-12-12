"""Draws docs/text-flow.svg, in the style of duplicates-flow.svg and search-flow.svg. Run: python3 tools/text_svg.py docs"""
import sys
OUT = sys.argv[1]
A, BG, BOX, EDGE, INK, MUT, DIM = "#ffb366", "#202b33", "#30404d", "#394b59", "#f5f8fa", "#a7b6c2", "#5c7080"
o = []; a = o.append
label = ("How text in frames is read and used. During Update search index, five keyframes of each scene and clip are "
         "averaged into one picture, where a watermark stays sharp while the picture blurs; PP-OCRv5 on the ML server "
         "reads it, and the five frames one by one only if it names no studio; only the text is stored. The text mode "
         "finds items by their text and the studios and performers it names, by name, alias, website or handle, never a "
         "host's. The studio mode adds the look, the studios of the 25 most alike items: a watermark wins and is sure, "
         "else the look, sure when over half the neighbours share it.")
H = 600
a(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1160 {H}" width="1160" height="{H}" role="img" aria-label="{label}">')
a('''  <style>
    text{font-family:-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,'DejaVu Sans',sans-serif}
    .h{font-size:22px;font-weight:800;fill:#f5f8fa}
    .t{font-size:16px;font-weight:800;fill:#f5f8fa}
    .n{font-size:13px;font-weight:800;fill:#202b33}
    .m{font-size:13px;fill:#a7b6c2}
    .k{font-size:13px;font-weight:800;letter-spacing:.5px}
    .c{font-size:12px;font-family:ui-monospace,'SF Mono',Menlo,Consolas,'DejaVu Sans Mono',monospace;fill:''' + A + '''}
  </style>''')
a(f'<defs><marker id="ma" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10z" fill="{A}"/></marker></defs>')
a(f'<rect x="1" y="1" width="1158" height="{H-2}" rx="14" fill="{BG}" stroke="{EDGE}"/>')
a('<text x="24" y="44" class="h">How text in frames is read and used</text>')
a('<g transform="translate(0 30)">')

W, GAP = 350, 35


def row(y, heading, steps, first=1, highlight=()):
    a(f'<text x="20" y="{y-20}" class="k" fill="{A}">{heading}</text>')
    for i, (t, lines, code) in enumerate(steps):
        x = 20 + i * (W + GAP)
        hi = i in highlight
        a(f'<rect x="{x}" y="{y}" width="{W}" height="105" rx="10" fill="{BOX}" stroke="{A if hi else EDGE}" stroke-width="{2 if hi else 1.5}"/>')
        a(f'<circle cx="{x+25}" cy="{y+21}" r="11" fill="{A}"/><text x="{x+25}" y="{y+26}" text-anchor="middle" class="n">{first+i}</text>'
          f'<text x="{x+44}" y="{y+26}" class="t">{t}</text>')
        for j, line in enumerate(lines):
            a(f'<text x="{x+14}" y="{y+52+19*j}" class="m">{line}</text>')
        a(f'<text x="{x+14}" y="{y+90}" class="c">{code}</text>')
        if i < len(steps) - 1:
            a(f'<path d="M{x+W} {y+52}H{x+W+GAP-2}" fill="none" stroke="{A}" stroke-width="2" marker-end="url(#ma)"/>')


row(70, "READ · Update search index, with Read text in frames on", [
    ("Frames", ["5 keyframes, start to end, averaged:", "the picture blurs, a watermark stays sharp"], "one OCR call per video"),
    ("OCR", ["PP-OCRv5 mobile on the ML server;", "the 5 frames too if it names no studio"], "Immich ML or stashnet-ml"),
    ("Stored", ["only the text, per scene and image;", "read again when the file changes"], "search/text.json"),
])
# from what's stored down to what's asked
x3, x1 = 20 + 2 * (W + GAP) + W / 2, 20 + W - 50
a(f'<path d="M{x3} 175V205H{x1}V243" fill="none" stroke="{A}" stroke-width="2" marker-end="url(#ma)"/>')
a(f'<text x="{(x1+x3)/2}" y="198" text-anchor="middle" class="m">no ML server needed from here: about a second for a whole library</text>')
row(265, "ASK · the text and studio modes", [
    ("Names", ["studios and performers by name, alias,", "website or handle; never a host's"], "mode: text (also item, query)"),
    ("The look", ["the studios of the 25 most", "alike items in the search index"], "hosts don't count"),
    ("Guess", ["a watermark wins and is sure; else", "the look, sure over half its neighbours"], "mode: studio"),
], first=4, highlight=(2,))

# one scene, start to end
a(f'<text x="20" y="420" class="k" fill="{A}">ONE SCENE</text>')
chips = [("read", ["BRAZZERS.COM", "OnlyFans.com/ann_rose", "SUBSCRIBE"]),
         ("found", ["studio · Brazzers (brazzers)", "performer · Ann Rose (annrose)"]),
         ("look", ["Brazzers · 14 of 25 alike scenes"])]
for n, (name, items) in enumerate(chips):
    y = 440 + n * 40
    a(f'<text x="20" y="{y+19}" class="m">{name}</text>')
    x = 90
    for item in items:
        w = 16 + 7.6 * len(item)
        a(f'<rect x="{x}" y="{y}" width="{w:.0f}" height="28" rx="6" fill="{BOX}" stroke="{EDGE}"/>'
          f'<text x="{x+8}" y="{y+19}" class="c">{item}</text>')
        x += w + 10
gx = 760
a(f'<path d="M{gx-40} 494H{gx-6}" fill="none" stroke="{A}" stroke-width="2" marker-end="url(#ma)"/>')
a(f'<rect x="{gx}" y="466" width="370" height="56" rx="10" fill="{A}"/>')
a(f'<text x="{gx+16}" y="490" class="n" style="font-size:15px">Brazzers · from its watermark · sure</text>')
a(f'<text x="{gx+16}" y="510" class="n" style="font-weight:600">the look agrees: share 0.56</text>')
a('</g></svg>')
open(f"{OUT}/text-flow.svg", "w").write("\n".join(o) + "\n")
