"""Text reading on the Performance page: one video's reading time, split into its steps, plus the OCR call spread.
Run: python3 tools/charts/performance-text.py docs"""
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

W, H, L, R = 760, 366, 40, 40
PW = W - L - R
X = lambda sec: L + PW * sec            # seconds to x, 0 s at L, 1 s at the right end

def text_chart():
    b = []
    bt, bh = 100, 40                    # the stacked bar: top, height
    b.append(f'<text x="20" y="60" class="b">Reading one video, ~1 s</text>')
    # steps as segments (ffmpeg 0.70, numpy 0.05, OCR 0.07, rest to 1.00); a BG gap separates them
    steps = [(0.0, 0.70, S1), (0.70, 0.75, S1), (0.75, 0.82, S1), (0.82, 1.00, DIM)]
    for a, c, col in steps:
        b.append(f'<rect x="{X(a)}" y="{bt}" width="{X(c) - X(a)}" height="{bh}" fill="{col}" stroke="{BG}" stroke-width="2"/>')
    # labels: numpy above its segment; ffmpeg and OCR under the bar on tier 1; the rest on tier 2 with a leader
    t1, t2 = bt + bh + 20, bt + bh + 44
    b.append(f'<text x="{X(0.75)}" y="{bt - 12}" text-anchor="end">Average them into one picture (numpy), <tspan class="b">~0.05 s</tspan></text>')
    b.append(f'<text x="{X(0)}" y="{t1}">ffmpeg gets 5 keyframes, <tspan class="b">~0.7 s</tspan></text>')
    b.append(f'<text x="{X(0.82)}" y="{t1}" text-anchor="end">OCR on the averaged picture, <tspan class="b">~0.07 s</tspan></text>')
    mid = (X(0.82) + X(1.0)) / 2
    b.append(f'<line x1="{mid}" y1="{bt + bh}" x2="{mid}" y2="{t2 - 14}" stroke="{MUTED}" stroke-width="1"/>')
    b.append(f'<text x="{X(1.0)}" y="{t2}" text-anchor="end" class="m">rest, incl. one-by-one reading when needed</text>')
    return b

def spread_rows():
    b = []
    rows = [("Median OCR call", 0.05, 0.07, "0.05–0.07 s", 222),
            ("Slowest 10% of OCR calls", 0.27, 0.45, "0.27–0.45 s", 266)]
    for name, lo, hi, val, y in rows:
        b.append(f'<text x="{X(0)}" y="{y}" class="m s">{name}</text>')
        by = y + 6
        b.append(f'<rect x="{X(lo)}" y="{by}" width="{max(X(hi) - X(lo), 3)}" height="14" rx="4" fill="{S1}"/>')
        b.append(f'<text x="{X(hi) + 12}" y="{by + 12}" class="b s">{val}</text>')
    return b

def axis():
    b = []
    ay = 312
    b.append(f'<line x1="{X(0)}" y1="{ay}" x2="{X(1)}" y2="{ay}" stroke="{GRID}"/>')
    for sec in (0, 0.2, 0.4, 0.6, 0.8, 1.0):
        lab = f"{sec:g} s" if sec else "0 s"
        b.append(f'<line x1="{X(sec)}" y1="{ay}" x2="{X(sec)}" y2="{ay + 5}" stroke="{GRID}"/>')
        b.append(f'<text x="{X(sec)}" y="{ay + 20}" class="m s" text-anchor="middle">{lab}</text>')
    b.append(f'<text x="{X(1)}" y="{ay + 44}" class="m s" text-anchor="end">seconds, measured on 30 items</text>')
    return b

label = ("Text reading, one video, about 1 second: ffmpeg gets 5 keyframes, about 0.7 s; averaging them into one picture (numpy), "
         "about 0.05 s; OCR on the averaged picture, about 0.07 s; the rest, up to about 1 s, is other steps and one-by-one reading "
         "when the average names no studio. OCR call spread: median 0.05 to 0.07 s, slowest 10% 0.27 to 0.45 s.")

svg("performance-text.svg", W, H, label, text_chart() + spread_rows() + axis())
