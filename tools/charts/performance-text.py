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

W, H, L, R = 760, 262, 40, 40
PW = W - L - R
END = 1.6
X = lambda sec: L + PW * sec / END      # seconds to x

# measured on 30 items, one at a time, Immich ML on the GPU: seconds per item, averaged over the 30
STEPS = [("ffmpeg gets 5 keyframes", 0.70, S1),
         ("averaged into one picture", 0.07, S3),
         ("OCR on it", 0.26, S2),
         ("frames one by one, for the 19 of 30 where the average named no studio", 0.48, DIM)]


def text_chart():
    b = []
    bt, bh = 70, 40
    a = 0.0
    for name, sec, col in STEPS:
        b.append(f'<rect x="{X(a)}" y="{bt}" width="{X(a + sec) - X(a)}" height="{bh}" fill="{col}" stroke="{BG}" stroke-width="2"/>')
        a += sec
    b.append(f'<text x="{X(a) + 8}" y="{bt + 26}" class="b">{a:.2f} s</text>')
    # a legend under the bar, one row per step
    for i, (name, sec, col) in enumerate(STEPS):
        y = bt + bh + 30 + i * 24
        b.append(f'<rect x="{L}" y="{y - 11}" width="12" height="12" rx="3" fill="{col}"/>'
                 f'<text x="{L + 20}" y="{y}" class="s">{name}, <tspan class="b">{sec:.2f} s</tspan></text>')
    return b


def axis():
    b = []
    ay = 232
    b.append(f'<text x="{W - R}" y="{ay + 18}" class="m s" text-anchor="end">seconds per item, one at a time, Immich ML on the GPU, average of 30 items</text>')
    return b


label = ("Text reading, seconds per item, one at a time, Immich ML on the GPU, average of 30 items: ffmpeg gets 5 keyframes 0.70 s; "
         "averaged into one picture 0.07 s; OCR on it 0.26 s; frames one by one, for the 19 of 30 where the average named no studio, "
         "0.48 s; 1.51 s in all.")

svg("performance-text.svg", W, H, label, text_chart() + axis())
