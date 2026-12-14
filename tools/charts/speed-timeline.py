"""The chart on the Optimizations page: how many times faster each feature got, change by change, from the first
version to now. One panel per feature, a line each for indexing new items, updating and calls; log scale.
Run: python3 tools/charts/speed-timeline.py docs"""
import math
import os, sys
OUT = sys.argv[1]
BG, INK, MUTED, GRID, DIM = "#110F1A", "#ECE8F7", "#A39CBD", "#322C4A", "#4A4363"
S1, S2, S3 = "#9887ef", "#e76624", "#00a888"   # validated together (dark, on BG, all pairs)
FONT = "font-family:Sora,-apple-system,'Segoe UI',Roboto,Arial,sans-serif"

PHASES = [("Indexing new items", S3), ("Updating", S2), ("Calls", S1)]
STEPS = 11  # the changes in order, then now; position 0 is the first version
# feature: {phase: [(position, times faster than before that change)]}; a phase left out had no change measured
DATA = {
    "Performers": {"Indexing new items": [(11, 1.7)], "Updating": [(10, 3.0), (11, 1.9)], "Calls": [(5, 1.18)]},
    "Search": {"Indexing new items": [(1, 2.77), (11, 2.4)], "Updating": [(11, 4.6)], "Calls": [(6, 21)]},
    "Duplicates": {"Updating": [(7, 33.6)], "Calls": [(2, 1.46), (3, 154), (4, 1.19), (11, 1.5)]},
    "Text reading": {"Indexing new items": [(8, 2.1)], "Updating": [], "Calls": [(9, 37)]},
}


def fmt(v):
    return f"{v:,.0f}×" if v >= 10 else f"{v:.1f}×"


def panel(name, phases, x0, y0, w, h):
    L, R, T, B = 44, 58, 26, 22  # inside the panel: axis labels left, end labels right
    pw, ph = w - L - R, h - T - B
    X = lambda i: x0 + L + pw * i / STEPS
    Y = lambda v: y0 + T + ph * (1 - math.log10(v) / 3)  # 1× at the bottom, 1,000× at the top
    b = [f'<text x="{x0 + L}" y="{y0 + 14}" class="b">{name}</text>']
    for v, lab in ((1, "1×"), (10, "10×"), (100, "100×"), (1000, "1,000×")):
        b.append(f'<line x1="{X(0)}" y1="{Y(v)}" x2="{X(STEPS)}" y2="{Y(v)}" stroke="{GRID}"/>'
                 f'<text x="{X(0) - 8}" y="{Y(v) + 4}" class="m s" text-anchor="end">{lab}</text>')
    b.append(f'<text x="{X(0)}" y="{y0 + h - 4}" class="m s">first version</text>'
             f'<text x="{X(STEPS)}" y="{y0 + h - 4}" class="m s" text-anchor="end">now</text>')
    ends = []
    for phase, col in PHASES:
        if phase not in phases:
            continue
        v, pts, path = 1.0, [], f"M{X(0)} {Y(1)}"
        for pos, k in phases[phase]:
            path += f" H{X(pos)}"
            v *= k
            path += f" V{Y(v)}"
            pts.append((X(pos), Y(v)))
        path += f" H{X(STEPS)}"
        b.append(f'<path d="{path}" fill="none" stroke="{col}" stroke-width="2" stroke-linejoin="round"/>')
        b += [f'<circle cx="{px}" cy="{py}" r="4" fill="{col}" stroke="{BG}" stroke-width="2"/>' for px, py in pts]
        ends.append([Y(v), fmt(v)])
    ends.sort()
    for i in range(1, len(ends)):  # keep end labels apart
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 15)
    b += [f'<text x="{X(STEPS) + 8}" y="{y + 4}" class="s b">{t}</text>' for y, t in ends]
    return b


def chart():
    W, top, ph, gap = 760, 44, 200, 18
    pw = (W - 20) // 2
    b = []
    lx = 20
    for phase, col in PHASES:
        b.append(f'<line x1="{lx}" y1="22" x2="{lx + 18}" y2="22" stroke="{col}" stroke-width="2"/>'
                 f'<circle cx="{lx + 9}" cy="22" r="4" fill="{col}"/>'
                 f'<text x="{lx + 26}" y="26" class="s">{phase}</text>')
        lx += 26 + 8 * len(phase) + 30
    for n, (name, phases) in enumerate(DATA.items()):
        b += panel(name, phases, 10 + (n % 2) * pw, top + (n // 2) * (ph + gap), pw, ph)
    H = top + 2 * ph + gap + 26
    b.append(f'<text x="{W - 20}" y="{H - 8}" class="m s" text-anchor="end">times faster than the first version, change by change; log scale</text>')
    parts = []
    for name, phases in DATA.items():
        said = []
        for phase, _ in PHASES:
            if phase in phases:
                said.append(f"{phase.lower()} {fmt(math.prod(k for _, k in phases[phase]))}")
        parts.append(f"{name}: " + ", ".join(said))
    label = "Times faster than the first version, now. " + "; ".join(parts) + "."
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{label}">',
         f'<style>text{{{FONT};fill:{INK};font-size:14px}} .m{{fill:{MUTED}}} .s{{font-size:13px}} .b{{font-weight:700}}</style>',
         f'<rect width="{W}" height="{H}" rx="10" fill="{BG}"/>'] + b + ['</svg>']
    open(os.path.join(OUT, "speed-timeline.svg"), "w").write("\n".join(s) + "\n")
    print(label)


chart()
