"""Text in frames: how often the text on screen named the studio, performer, tag, or a real studio's watermark on a clip site.
Run: python3 tools/charts/text-names-found.py docs
Writes docs/text-names-found.svg (style copied from tools/docs_charts.py)."""
import os, sys
OUT = sys.argv[1]
BG, INK, MUTED, GRID, DIM = "#110F1A", "#ECE8F7", "#A39CBD", "#322C4A", "#4A4363"
S1, S2, S3 = "#9887ef", "#e76624", "#00a888"
FONT = "font-family:Sora,-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
CROP = 30

def svg(name, w, h, label, body):
    body = [x for x in body if 'class="t"' not in x]
    h -= CROP
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {CROP} {w} {h}" width="{w}" height="{h}" role="img" aria-label="{label}">',
         f'<style>text{{{FONT};fill:{INK};font-size:14px}} .m{{fill:{MUTED}}} .s{{font-size:13px}} .b{{font-weight:700}} .t{{font-size:15px;font-weight:700}}</style>',
         f'<rect y="{CROP}" width="{w}" height="{h}" rx="10" fill="{BG}"/>'] + body + ['</svg>']
    open(os.path.join(OUT, name), "w").write("\n".join(s) + "\n")

# Share of items tested, horizontal bars from zero; first bar is the StashNet result (S1), the rest muted
def text_names_found():
    rows = [
        ("A studio named, right", "five frames averaged", 39, 60, "scenes", True),
        ("A performer named", "mostly fan-site handles", 7, 60, "scenes", False),
        ("A tag named", None, 2, 60, "scenes", False),
        ("A clip site stored as studio", "but a real studio's watermark on screen", 42, 300, "clips", False),
    ]
    W, L, R, top, bh, gap = 760, 270, 40, 44, 22, 26
    pw = W - L - R
    rh = bh + gap
    bottom = top + len(rows) * rh - gap
    b = [f'<text x="20" y="26" class="t">Text in frames: share of items where the text named it</text>']
    for v in (0, 25, 50, 75, 100):
        x = L + pw * v / 100
        b.append(f'<line x1="{x}" y1="{top-6}" x2="{x}" y2="{bottom+6}" stroke="{GRID}"/>')
        b.append(f'<text x="{x}" y="{bottom+24}" class="m s" text-anchor="middle">{v}%</text>')
    for i, (name, sub, n, N, unit, best) in enumerate(rows):
        y = top + i * rh
        pct = round(100 * n / N)
        head_cls = "b" if best else ""
        if sub:
            b.append(f'<text x="{L-14}" y="{y+10}" text-anchor="end" class="{head_cls}">{name}</text>')
            b.append(f'<text x="{L-14}" y="{y+26}" text-anchor="end" class="m s">{sub}</text>')
        else:
            b.append(f'<text x="{L-14}" y="{y+16}" text-anchor="end" class="{head_cls}">{name}</text>')
        w = pw * n / N
        fill = S1 if best else MUTED
        b.append(f'<path d="M{L} {y} H{L+w-4} a4 4 0 0 1 4 4 V{y+bh-4} a4 4 0 0 1 -4 4 H{L} Z" fill="{fill}"/>')
        b.append(f'<text x="{L+w+8}" y="{y+16}" class="{"b" if best else "m"}">{n} of {N} {unit} ({pct}%)</text>')
    b.append(f'<text x="{W-R}" y="{bottom+46}" class="m s" text-anchor="end">share of items tested</text>')
    H = bottom + 60
    label = ("Text in frames, share of items where the text named it: "
             "a studio named, right (five frames averaged) 39 of 60 scenes (65%); "
             "a performer named (mostly fan-site handles) 7 of 60 scenes (12%); "
             "a tag named 2 of 60 scenes (3%); "
             "a clip site stored as studio, but a real studio's watermark on screen 42 of 300 clips (14%).")
    svg("text-names-found.svg", W, H, label, b)

text_names_found()
