"""The Faces rows of "What didn't help" on the Accuracy page: each tried face setting (S1) against what StashNet does (S2).
Run: python3 tools/charts/accuracy-tried-faces.py docs"""
import os, sys
OUT = sys.argv[1]
BG, INK, MUTED, GRID, DIM = "#110F1A", "#ECE8F7", "#A39CBD", "#322C4A", "#4A4363"
S1, S2 = "#9887ef", "#e76624"   # S1: tried, S2: what StashNet does
FONT = "font-family:Sora,-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
CROP = 30  # the section heading names each chart, so the title row inside it is dropped

def svg(name, w, h, label, body):
    body = [x for x in body if 'class="t"' not in x]
    h -= CROP
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {CROP} {w} {h}" width="{w}" height="{h}" role="img" aria-label="{label}">',
         f'<style>text{{{FONT};fill:{INK};font-size:14px}} .m{{fill:{MUTED}}} .s{{font-size:13px}} .b{{font-weight:700}} .t{{font-size:15px;font-weight:700}}</style>',
         f'<rect y="{CROP}" width="{w}" height="{h}" rx="10" fill="{BG}"/>'] + body + ['</svg>']
    open(os.path.join(OUT, name), "w").write("\n".join(s) + "\n")

# (title, instead of, what StashNet does, tried low, tried high, printed value)
rows = [
    ("Mirrored faces, averaged with the flipped face", "instead of the face as it is", 91.1, 91.1, 91.1, "91.1%"),
    ("Each performer's best single face", "instead of their average face", 91.1, 90.1, 91.1, "90.1–91.1%"),
    ("~16 posed profile shots per performer", "instead of faces from scenes only", 89.4, 89.1, 89.1, "89.1%"),
    ("Combining buffalo_l with FaceNet512 and ArcFace", "instead of buffalo_l alone", 92.6, 90.2, 90.2, "90.2%"),
]

def faces():
    W, L, R, T, pitch = 760, 60, 50, 80, 74
    pw = W - L - R
    X = lambda v: L + pw * (v - 85) / 10
    axis_top, axis_bottom = T + 28, T + (len(rows) - 1) * pitch + 72
    H = axis_bottom + 52
    b = [f'<text x="20" y="26" class="t">Faces: tried, measured and left out</text>',
         f'<circle cx="26" cy="48" r="6" fill="{S2}"/><text x="38" y="52" class="s">What StashNet does</text>',
         f'<circle cx="200" cy="48" r="6" fill="{S1}"/><text x="212" y="52" class="s">Tried</text>']
    for v in range(85, 96, 2):
        b.append(f'<line x1="{X(v)}" y1="{axis_top}" x2="{X(v)}" y2="{axis_bottom}" stroke="{GRID}"/>')
        b.append(f'<text x="{X(v)}" y="{axis_bottom + 20}" class="m s" text-anchor="middle">{v}%</text>')
    b.append(f'<text x="{W-R}" y="{H-8}" class="m s" text-anchor="end">right performer on top, %</text>')
    for i, (title, instead, stash, lo, hi, shown) in enumerate(rows):
        y0 = T + i * pitch
        yc = y0 + 46
        b.append(f'<text x="20" y="{y0 + 6}" class="b">{title}</text>')
        b.append(f'<text x="20" y="{y0 + 24}" class="m s">{instead}</text>')
        if stash != lo:
            b.append(f'<line x1="{X(stash)}" y1="{yc}" x2="{X(lo)}" y2="{yc}" stroke="{DIM}" stroke-width="3"/>')
        if lo != hi:
            b.append(f'<rect x="{X(lo)}" y="{yc-4}" width="{X(hi)-X(lo)}" height="8" rx="4" fill="{S1}"/>')
        b.append(f'<circle cx="{X(stash)}" cy="{yc}" r="6" fill="{S2}" stroke="{BG}" stroke-width="2"/>')
        if lo == hi:
            b.append(f'<circle cx="{X(lo)}" cy="{yc}" r="6" fill="{S1}" stroke="{BG}" stroke-width="2"/>')
        b.append(f'<text x="{X(lo)-12}" y="{yc+4}" class="b s" text-anchor="end">{shown}</text>')
    label = ("Faces tried and left out, right performer on top, tried against what StashNet does: "
             "mirrored faces averaged with the flipped face 91.1% against 91.1%; "
             "each performer's best single face 90.1–91.1% against 91.1%; "
             "~16 posed profile shots per performer 89.1% against 89.4%; "
             "combining buffalo_l with FaceNet512 and ArcFace 90.2% against 92.6%.")
    svg("accuracy-tried-faces.svg", W, H, label, b)

faces()
