"""Draws docs/duplicates-flow.svg, in the style of identify.svg and search-flow.svg. Run: python3 tools/duplicates_svg.py docs"""
import sys
OUT = sys.argv[1]
A, BG, BOX, EDGE, INK, MUT, DIM = "#ffb366", "#202b33", "#30404d", "#394b59", "#f5f8fa", "#a7b6c2", "#5c7080"
o = []; a = o.append
label = ("How duplicates are found. Look-alike videos are paired from the search index; the shorter one's first 3 seconds must appear in the longer one's "
         "first 10; pairs are checked again at 35% and 75% of the shorter one; then each group gets a keep, the longest and then the highest resolution, "
         "bitrate and file size. Copies are within 10% of its length, cuts are shorter and say where they start in keep, and markers show the same moment.")
a(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1160 480" width="1160" height="480" role="img" aria-label="{label}">')
a('''  <style>
    text{font-family:-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,'DejaVu Sans',sans-serif}
    .h{font-size:22px;font-weight:800;fill:#f5f8fa}
    .t{font-size:16px;font-weight:800;fill:#f5f8fa}
    .n{font-size:13px;font-weight:800;fill:#202b33}
    .m{font-size:13px;fill:#a7b6c2}
    .v{font-size:13px;font-weight:700;fill:#f5f8fa}
    .k{font-size:13px;font-weight:800;letter-spacing:.5px}
    .c{font-size:12px;font-family:ui-monospace,'SF Mono',Menlo,Consolas,'DejaVu Sans Mono',monospace;fill:''' + A + '''}
  </style>''')
a(f'<defs><marker id="ma" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10z" fill="{A}"/></marker></defs>')
a(f'<rect x="1" y="1" width="1158" height="478" rx="14" fill="{BG}" stroke="{EDGE}"/>')
a('<text x="24" y="44" class="h">How duplicates are found</text>')
a('<g transform="translate(0 30)">')
a(f'<text x="20" y="50" class="k" fill="{A}">FIND · duplicates</text>')
steps = [("Look-alikes", ["paired from the", "search index"], "similar stills"),
         ("Openings", ["the shorter one's first 3 s", "in the longer one's first 10 s"], "frame hashes, ≤ 10 bits"),
         ("Further in", ["checked again at 35 %", "and 75 % of the shorter"], "a shared intro isn't enough"),
         ("Group", ["the best copy is keep:", "longest, then resolution,"], "bitrate, file size")]
w, gap = 255, 30
for i, (t, lines, code) in enumerate(steps):
    x = 20 + i * (w + gap)
    hi = i == 3
    a(f'<rect x="{x}" y="70" width="{w}" height="105" rx="10" fill="{BOX}" stroke="{A if hi else EDGE}" stroke-width="{2 if hi else 1.5}"/>')
    a(f'<circle cx="{x+25}" cy="91" r="11" fill="{A}"/><text x="{x+25}" y="96" text-anchor="middle" class="n">{i+1}</text><text x="{x+44}" y="96" class="t">{t}</text>')
    for j, l in enumerate(lines): a(f'<text x="{x+14}" y="{122+19*j}" class="m">{l}</text>')
    a(f'<text x="{x+14}" y="160" class="c">{code}</text>')
    if i < 3: a(f'<path d="M{x+w} 122H{x+w+gap-2}" fill="none" stroke="{A}" stroke-width="2" marker-end="url(#ma)"/>')
a(f'<text x="20" y="215" class="k" fill="{A}">ONE GROUP</text>')
L, R = 150, 690   # the timeline: keep runs L..R
def bar(y, x1, x2, fill, opacity=1):
    a(f'<rect x="{x1}" y="{y}" width="{x2-x1}" height="20" rx="4" fill="{fill}" opacity="{opacity}"/>')
rows = [("keep", 235, L, R, A, "40 min · 1080p", "longest, then highest resolution, bitrate, size"),
        ("copies", 280, L, R - 27, DIM, "38 min · 720p", "within 10 % of the length of keep"),
        ("cuts", 325, L + 216, L + 378, DIM, "12 min", "shorter; says where it starts in keep"),
        ("markers", 370, L + 300, L + 318, DIM, "", "the same moment; never kept, it's part of its scene")]
for name, y, x1, x2, fill, inner, note in rows:
    a(f'<text x="20" y="{y+15}" class="v">{name}</text>')
    bar(y, x1, x2, fill)
    if inner: a(f'<text x="{x1+10}" y="{y+15}" class="n" fill="{BG}">{inner}</text>' if name == "keep" else f'<text x="{x1+10}" y="{y+15}" class="v">{inner}</text>')
    a(f'<text x="{R+30}" y="{y+15}" class="m">{note}</text>')
# where the cut starts in keep
cx = L + 216
a(f'<path d="M{cx} 255V323" fill="none" stroke="{A}" stroke-width="1.5" stroke-dasharray="4 3"/>')
a(f'<text x="{cx-8}" y="270" text-anchor="end" class="c">starts at 16:00</text>')
# the checks on the cut: its opening, 35 % and 75 %
for f, lab in ((0, "opening"), (0.35, "35 %"), (0.75, "75 %")):
    x = L + 216 + 162 * f
    a(f'<path d="M{x} 347V356" stroke="{A}" stroke-width="2"/>')
    if f: a(f'<text x="{x}" y="{360+8}" text-anchor="middle" class="c" style="font-size:11px">{lab}</text>')
a(f'<path d="M{L} 410H{R}" stroke="{EDGE}"/><text x="{L}" y="428" class="m">0</text><text x="{R}" y="428" text-anchor="end" class="m">40 min</text>')
a('</g></svg>')
open(f"{OUT}/duplicates-flow.svg", "w").write("\n".join(o) + "\n")
