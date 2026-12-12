"""Accuracy page, "What didn't help": search for a tag, before/after dots for the tried changes.
Run: python3 tools/charts/accuracy-tried-tags.py docs"""
import os, sys
OUT = sys.argv[1]
BG, INK, MUTED, GRID, DIM = "#110F1A", "#ECE8F7", "#A39CBD", "#322C4A", "#4A4363"
S1, S2 = "#9887ef", "#e76624"   # S2 = what StashNet does, S1 = tried
FONT = "font-family:Sora,-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
CROP = 30  # the section heading names the chart, so the title row inside it is dropped

def svg(name, w, h, label, body):
    body = [x for x in body if 'class="t"' not in x]
    h -= CROP
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {CROP} {w} {h}" width="{w}" height="{h}" role="img" aria-label="{label}">',
         f'<style>text{{{FONT};fill:{INK};font-size:14px}} .m{{fill:{MUTED}}} .s{{font-size:13px}} .b{{font-weight:700}} .t{{font-size:15px;font-weight:700}}</style>',
         f'<rect y="{CROP}" width="{w}" height="{h}" rx="10" fill="{BG}"/>'] + body + ['</svg>']
    open(os.path.join(OUT, name), "w").write("\n".join(s) + "\n")

# (name, instead of, StashNet's value, tried value)
ROWS = [("The tag's average picture", "instead of its name as words", 0.256, 0.244),
        ("Text mixed into the classifier", "instead of the classifier alone", 0.425, 0.413),
        ("Nearest neighbours, on markers", "instead of the classifier", 0.392, 0.263),
        ("Rejected suggestions as extra negatives", "simulated, up to 17,300; instead of no feedback", 0.288, 0.286)]

def tried_tags():
    W, L, R, T, rh = 760, 300, 50, 84, 62
    pw = W - L - R
    lo, hi = 0.2, 0.45
    X = lambda v: L + pw * (v - lo) / (hi - lo)
    H = T + len(ROWS) * rh + 36
    b = [f'<text x="20" y="26" class="t">Search for a tag: tried against what StashNet does</text>',
         f'<circle cx="26" cy="52" r="6" fill="{S2}"/><text x="38" y="56" class="s">What StashNet does</text>',
         f'<circle cx="186" cy="52" r="6" fill="{S1}"/><text x="198" y="56" class="s">Tried</text>']
    bottom = T + len(ROWS) * rh - 10
    for v in (0.2, 0.25, 0.3, 0.35, 0.4, 0.45):
        b.append(f'<line x1="{X(v)}" y1="{T-8}" x2="{X(v)}" y2="{bottom}" stroke="{GRID}"/>'
                 f'<text x="{X(v)}" y="{bottom+18}" class="m s" text-anchor="middle">{v:g}</text>')
    b.append(f'<text x="{W-R}" y="{H-8}" class="m s" text-anchor="end">average precision, 20 most used tags</text>')
    for i, (name, note, before, after) in enumerate(ROWS):
        y = T + i * rh + 14
        b.append(f'<text x="{L-16}" y="{y+4}" text-anchor="end" class="b s">{name}</text>'
                 f'<text x="{L-16}" y="{y+20}" text-anchor="end" class="m s">{note}</text>')
        b.append(f'<line x1="{X(after)}" y1="{y}" x2="{X(before)}" y2="{y}" stroke="{DIM}" stroke-width="3"/>')
        b.append(f'<circle cx="{X(before)}" cy="{y}" r="6" fill="{S2}" stroke="{BG}" stroke-width="2"/>'
                 f'<circle cx="{X(after)}" cy="{y}" r="6" fill="{S1}" stroke="{BG}" stroke-width="2"/>')
        b.append(f'<text x="{X(after)-12}" y="{y+4}" text-anchor="end" class="b s">{after:.3f}</text>')
    label = ("Search for a tag, average precision on the 20 most used tags, what StashNet does against what was tried: "
             + "; ".join(f"{name.lower()}, {note.split(';')[0]}: {before:.3f} against {after:.3f}" for name, note, before, after in ROWS)
             + ".")
    svg("accuracy-tried-tags.svg", W, H, label, b)

tried_tags()
