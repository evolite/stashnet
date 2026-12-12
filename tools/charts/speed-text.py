"""The Text reading chart on the Speed Improvements page, on the docs' own dark surface.
Run: python3 tools/charts/speed-text.py docs   (writes docs/speed-text.svg)"""
import math
import os, sys
OUT = sys.argv[1]
BG, INK, MUTED, GRID, DIM = "#110F1A", "#ECE8F7", "#A39CBD", "#322C4A", "#4A4363"
S1 = "#9887ef"   # StashNet's choice / the speed-up bars, as in docs_charts.py
FONT = "font-family:Sora,-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
CROP = 30  # the section heading names the chart, so the title row inside it is dropped


def svg(name, w, h, label, body):
    body = [x for x in body if 'class="t"' not in x]
    h -= CROP
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {CROP} {w} {h}" width="{w}" height="{h}" role="img" aria-label="{label}">',
         f'<style>text{{{FONT};fill:{INK};font-size:14px}} .m{{fill:{MUTED}}} .s{{font-size:13px}} .b{{font-weight:700}} .t{{font-size:15px;font-weight:700}}</style>',
         f'<rect y="{CROP}" width="{w}" height="{h}" rx="10" fill="{BG}"/>'] + body + ['</svg>']
    open(os.path.join(OUT, name), "w").write("\n".join(s) + "\n")


def times(f):
    """1.5x, 21x, ~150x: two significant figures, and ~ where the before or after was itself approximate."""
    return f"{f:.1f}×" if f < 10 else (f"{round(f):d}×" if f < 100 else f"~{round(f, -1):.0f}×")


# Text reading: how many times faster, dots on a log scale from 1x, same layout as speed()
def text_reading():
    items = [("Find names in 13,000 texts", 10.4 / 0.28, "10.4 → 0.28 s"),
             ("Average the 5 frames", 190 / 49, "~190 → 49 ms per video"),
             ("Get the frames once", 1.5 / 0.7, "1.5 → 0.7 s per video"),
             ("Read 30 items, end to end", 90 / 43, "90 → 43 s")]
    top, ticks = 100, (1, 10)
    W, L, R, T, rh, bh = 760, 236, 150, 64, 34, 18
    pw = W - L - R
    X = lambda f: L + pw * math.log10(f) / math.log10(top)
    bottom = T + len(items) * rh - (rh - bh)
    H = bottom + 44
    b = [f'<text x="20" y="{T-16}" class="m s">times faster: before ÷ after, log scale from 1× (no change)</text>']
    for f in ticks:
        b.append(f'<line x1="{X(f)}" y1="{T-4}" x2="{X(f)}" y2="{bottom+4}" stroke="{GRID}"/><text x="{X(f)}" y="{bottom+22}" class="m s" text-anchor="middle">{f}×</text>')
    for i, (name, f, note) in enumerate(items):
        y = T + i * rh
        b.append(f'<text x="{L-14}" y="{y+14}" text-anchor="end" class="s">{name}</text>')
        w = max(X(f) - X(1), 4)
        b.append(f'<path d="M{L} {y} H{L+w-4} a4 4 0 0 1 4 4 V{y+bh-4} a4 4 0 0 1 -4 4 H{L} Z" fill="{S1}"/>')
        b.append(f'<text x="{L+w+8}" y="{y+14}" class="s" style="paint-order:stroke;stroke:{BG};stroke-width:4px"><tspan class="b">{times(f)}</tspan><tspan class="m" dx="8">{note}</tspan></text>')
    label = "Text reading, how many times faster, before divided by after: " + "; ".join(f"{n}: {times(f).replace('×', ' times')}, {note}" for n, f, note in items) + "."
    svg("speed-text.svg", W, H, label, b)


text_reading()
