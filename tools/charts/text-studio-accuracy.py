"""Studio from the text, 60 scenes with a known studio: stacked bars, right / wrong / nothing.
Run: python3 tools/charts/text-studio-accuracy.py docs"""
import os, sys
OUT = sys.argv[1]
BG, INK, MUTED, GRID, DIM = "#110F1A", "#ECE8F7", "#A39CBD", "#322C4A", "#4A4363"
S1, S2, S3 = "#9887ef", "#e76624", "#00a888"   # validated together (dark, on BG, all pairs): StashNet's choice / comparisons
FONT = "font-family:Sora,-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
CROP = 30  # the section heading names each chart, so the title row inside it is dropped

def svg(name, w, h, label, body):
    body = [x for x in body if 'class="t"' not in x]
    h -= CROP
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {CROP} {w} {h}" width="{w}" height="{h}" role="img" aria-label="{label}">',
         f'<style>text{{{FONT};fill:{INK};font-size:14px}} .m{{fill:{MUTED}}} .s{{font-size:13px}} .b{{font-weight:700}} .t{{font-size:15px;font-weight:700}}</style>',
         f'<rect y="{CROP}" width="{w}" height="{h}" rx="10" fill="{BG}"/>'] + body + ['</svg>']
    open(os.path.join(OUT, name), "w").write("\n".join(s) + "\n")

# Studio named in the text, 60 scenes: right / wrong / nothing, stacked
def studio_text():
    W, H, L, R = 760, 388, 250, 30
    pw = W - L - R
    X = lambda n: L + pw * n / 60
    top, pitch, bh = 92, 60, 26
    b = [f'<defs><pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
         f'<rect width="8" height="8" fill="{DIM}"/><line x1="0" y1="0" x2="0" y2="8" stroke="{MUTED}" stroke-width="3"/></pattern></defs>']
    # legend
    lx = L
    for col, name in ((S1, "Right"), (S2, "Wrong"), (DIM, "Nothing")):
        b.append(f'<rect x="{lx}" y="47" width="14" height="14" rx="3" fill="{col}"/><text x="{lx+20}" y="59" class="s">{name}</text>')
        lx += 100
    # gridlines and axis
    for n in (0, 20, 40, 60):
        b.append(f'<line x1="{X(n)}" y1="84" x2="{X(n)}" y2="326" stroke="{GRID}"/>'
                 f'<text x="{X(n)}" y="342" class="m s" text-anchor="middle">{n}</text>')
    b.append(f'<text x="{W-R}" y="370" class="m s" text-anchor="end">scenes out of 60, studio named from the text</text>')
    rows = [
        (["The middle frame"], 32, 0, 28, False),
        (["Five frames averaged", "what StashNet does"], 39, 0, 21, True),
        (["Five frames, one by one"], 41, 0, 19, False),
        (["Averaged + the look", "where no watermark was read"], 50, None, 10, False),
    ]
    for i, (lines, right, wrong, nothing, hi) in enumerate(rows):
        y = top + i * pitch
        for j, line in enumerate(lines):
            cls = "b" if (hi and j == 0) else ("m s" if j > 0 else "")
            ty = y + 17 if len(lines) == 1 else y + 11 + j * 16
            b.append(f'<text x="{L-14}" y="{ty}" text-anchor="end" class="{cls}">{line}</text>')
        if wrong is None:
            # the look alone: 50 right; the other 10 are not known separately
            b.append(f'<rect x="{X(0)}" y="{y}" width="{X(right)-X(0)}" height="{bh}" fill="{S1}"/>')
            b.append(f'<text x="{(X(0)+X(right))/2}" y="{y+18}" text-anchor="middle" class="b" style="fill:{BG}">{right}</text>')
            b.append(f'<rect x="{X(right)}" y="{y}" width="{X(60)-X(right)}" height="{bh}" fill="url(#hatch)"/>')
            b.append(f'<text x="{X(60)}" y="{y+bh+16}" text-anchor="end" class="m s">10 wrong or nothing</text>')
            continue
        segs = [(0, right, S1, BG), (right, right + wrong, S2, BG), (right + wrong, 60, DIM, INK)]
        for start, end, col, txt in segs:
            n = end - start
            if n == 0:
                continue
            x0, x1 = X(start), X(end)
            b.append(f'<rect x="{x0}" y="{y}" width="{x1-x0}" height="{bh}" fill="{col}"/>')
            count = {S1: right, S2: wrong, DIM: nothing}[col]
            b.append(f'<text x="{(x0+x1)/2}" y="{y+18}" text-anchor="middle" class="b" style="fill:{txt}">{count}</text>')
        if wrong == 0:
            b.append(f'<text x="{X(right)}" y="{y-7}" text-anchor="middle" class="s" style="fill:{S2};font-weight:700">0 wrong</text>')
    label = ("Studio named in the text, 60 scenes with a known studio, scenes out of 60: "
             "the middle frame 32 right, 0 wrong, 28 nothing; "
             "five frames averaged 39 right, 0 wrong, 21 nothing; "
             "five frames one by one 41 right, 0 wrong, 19 nothing; "
             "averaged plus the look where no watermark was read 50 right, 10 wrong or nothing.")
    svg("text-studio-accuracy.svg", W, H, label, b)

studio_text()
