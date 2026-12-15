"""The charts on the Accuracy, Performance and Speed Improvements pages, on the docs' own dark surface.
Run: python3 tools/docs_charts.py docs"""
import math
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

# 1. Face model: horizontal bars from zero, the chosen one in colour
def model():
    rows = [("buffalo_l", 92.6, True), ("buffalo_l + FaceNet512 + ArcFace", 90.2, False), ("FaceNet512 + ArcFace", 81.4, False),
            ("FaceNet512", 79.7, False), ("ArcFace", 77.2, False)]
    W, L, R, top, bh, gap = 760, 250, 70, 44, 20, 14
    pw = W - L - R
    b = [f'<text x="20" y="26" class="t">Right performer on top, by model</text>']
    for v in (0, 25, 50, 75, 100):
        x = L + pw * v / 100
        b.append(f'<line x1="{x}" y1="{top-6}" x2="{x}" y2="{top+5*(bh+gap)-gap+4}" stroke="{GRID}"/>')
        b.append(f'<text x="{x}" y="{top+5*(bh+gap)+14}" class="m s" text-anchor="middle">{v}%</text>')
    for i, (name, v, best) in enumerate(rows):
        y = top + i * (bh + gap)
        b.append(f'<text x="{L-12}" y="{y+15}" text-anchor="end" class="{"b" if best else "m"}">{name}</text>')
        w = pw * v / 100
        b.append(f'<path d="M{L} {y} H{L+w-4} a4 4 0 0 1 4 4 V{y+bh-4} a4 4 0 0 1 -4 4 H{L} Z" fill="{S1 if best else DIM}"/>')
        b.append(f'<text x="{L+w+8}" y="{y+15}" class="{"b" if best else "m"}">{v}%</text>')
    svg("accuracy-model.svg", W, top + 5 * (bh + gap) + 26, "Right performer on top, by model: buffalo_l 92.6%, buffalo_l with FaceNet512 and ArcFace 90.2%, FaceNet512 with ArcFace 81.4%, FaceNet512 79.7%, ArcFace 77.2%.", b)

# 3. Search by your tags: dumbbells, tag name (orange) to learned (violet), per tag-size group
def tags():
    rows = [("30–59", 26, .07, .21), ("60–119", 34, .06, .16), ("120–249", 23, .07, .20), ("250–499", 31, .09, .31),
            ("500–999", 8, .14, .38), ("1,000+", 13, .31, .57)]
    W, L, R, T, rh = 760, 200, 50, 70, 34
    pw = W - L - R
    X = lambda v: L + pw * v / 0.6
    H = T + len(rows) * rh + 34
    b = [f'<text x="20" y="26" class="t">Search for a tag: its name as words, against what StashNet learned</text>',
         f'<circle cx="26" cy="48" r="6" fill="{S2}"/><text x="38" y="52" class="s">Tag\'s name</text>',
         f'<circle cx="136" cy="48" r="6" fill="{S1}"/><text x="148" y="52" class="s">Learned from your tags</text>']
    for v in (0, .2, .4, .6):
        b.append(f'<line x1="{X(v)}" y1="{T-8}" x2="{X(v)}" y2="{T+len(rows)*rh-10}" stroke="{GRID}"/><text x="{X(v)}" y="{T+len(rows)*rh+8}" class="m s" text-anchor="middle">{v:.1f}</text>')
    b.append(f'<text x="{W-R}" y="{H-8}" class="m s" text-anchor="end">average precision (1.0 = every tagged item first)</text>')
    for i, (g, n, a, l) in enumerate(rows):
        y = T + i * rh + 6
        b.append(f'<text x="{L-14}" y="{y+4}" text-anchor="end">{g} items</text><text x="{L-14}" y="{y+18}" text-anchor="end" class="m s">{n} tags</text>')
        b.append(f'<line x1="{X(a)}" y1="{y}" x2="{X(l)}" y2="{y}" stroke="{DIM}" stroke-width="3"/>')
        b.append(f'<circle cx="{X(a)}" cy="{y}" r="6" fill="{S2}" stroke="{BG}" stroke-width="2"/><circle cx="{X(l)}" cy="{y}" r="6" fill="{S1}" stroke="{BG}" stroke-width="2"/>')
        b.append(f'<text x="{X(l)+12}" y="{y+4}" class="b s">{l:.2f}</text>')
    svg("accuracy-tags.svg", W, H, "Search for a tag, average precision, tag's name against learned: 30–59 tagged items 0.07 to 0.21; 60–119 0.06 to 0.16; 120–249 0.07 to 0.20; 250–499 0.09 to 0.31; 500–999 0.14 to 0.38; 1,000 or more 0.31 to 0.57.", b)

def times(f):
    """1.5x, 21x, ~150x: two significant figures, and ~ where the before or after was itself approximate."""
    return f"{f:.1f}×" if f < 10 else (f"{round(f):d}×" if f < 100 else f"~{round(f, -1):.0f}×")

SETUPS = [("4 CPU cores", S3), ("8 CPU cores", S2), ("GPU", S1)]   # fixed order and colours for every per-setup chart

def legend(b, y, extra=()):
    """The setups' legend on one row: a dot each, then any extra (svg, name) entries."""
    x = 26
    for name, colour in SETUPS:
        b.append(f'<circle cx="{x}" cy="{y}" r="6" fill="{colour}"/><text x="{x+12}" y="{y+4}" class="s">{name}</text>')
        x += 12 + len(name) * 7.6 + 26
    x += 10 * bool(extra)   # a little apart from the setups
    for mark, name in extra:
        b.append(mark.format(x=x, y=y) + f'<text x="{x+12}" y="{y+4}" class="s">{name}</text>')

# 7. First update time by library size, three small multiples on one log scale of hours; worked out from measured rates
def first_updates():
    panels = [("Performer gallery", "performers", [100, 1000, 10000], ["7.1", "11.2", "74"], lambda n, r: n * 45 / r / 3600, "frames/s"),
              ("Search index", "pictures", [10_000, 100_000, 1_000_000], ["1.9", "3.0", "90"], lambda n, r: n / r / 3600, "pictures/s"),
              ("Text reading", "items", [100, 1000, 10000], ["2.0", "1.96", "1.51"], lambda n, r: n * r / 3600, "s per item")]
    W, L, T, PH, gap = 760, 64, 30, 200, 34
    pw = (W - L - 20 - 2 * gap) / 3
    PT = T + 66
    ticks_y = [(1 / 60, "1 min"), (10 / 60, "10 min"), (1, "1 h"), (10, "10 h"), (100, "100 h")]
    lo, hi = math.log10(0.8 / 60), math.log10(200)
    Y = lambda h: PT + PH * (hi - math.log10(h)) / (hi - lo)
    b = []
    legend(b, T + 18)
    for h, lab in ticks_y:
        b.append(f'<text x="{L-8}" y="{Y(h)+4}" class="m s" text-anchor="end">{lab}</text>')
    fmt = lambda h: f"{h*60:.0f} min" if h < 1 else f"{h:.1f} h"
    said = []
    for p, (title, unit, xt, shown, hours, rate_unit) in enumerate(panels):
        rates = [float(r) for r in shown]   # shown as written: 3.0, not 3
        px = L + p * (pw + gap)
        x0, x1 = math.log10(xt[0]), math.log10(xt[-1])
        X = lambda n: px + 10 + (pw - 20) * (math.log10(n) - x0) / (x1 - x0)
        b.append(f'<text x="{px}" y="{PT-14}" class="b s">{title}</text>')
        for h, _ in ticks_y:
            b.append(f'<line x1="{px}" y1="{Y(h)}" x2="{px+pw}" y2="{Y(h)}" stroke="{GRID}"/>')
        for n in xt:
            lab = "1M" if n == 1_000_000 else f"{n:,}"
            b.append(f'<text x="{X(n)}" y="{PT+PH+18}" class="m s" text-anchor="middle">{lab}</text>')
        b.append(f'<text x="{px+pw/2}" y="{PT+PH+38}" class="m s" text-anchor="middle">{unit}</text>')
        b.append(f'<text x="{px+pw/2}" y="{PT+PH+56}" class="m s" text-anchor="middle">{" · ".join(shown)} {rate_unit}</text>')
        vals = []
        for (name, colour), r in zip(SETUPS, rates):
            b.append(f'<line x1="{X(xt[0])}" y1="{Y(hours(xt[0], r))}" x2="{X(xt[-1])}" y2="{Y(hours(xt[-1], r))}" stroke="{colour}" stroke-width="2"/>')
            vals.append(hours(xt[1], r))
        for i, ((name, colour), h) in enumerate(zip(SETUPS, vals)):
            b.append(f'<circle cx="{X(xt[1])}" cy="{Y(h)}" r="5" fill="{colour}" stroke="{BG}" stroke-width="2"/>')
        if title == "Text reading":   # the CPU lines nearly meet: one label for both, the GPU below
            labels = [(0, f"{fmt(vals[0])} on CPU", True), (2, fmt(vals[2]), False)]
            said.append(f"{xt[1]:,} {unit} take {fmt(vals[0])} on 4 CPU cores, {fmt(vals[1])} on 8 CPU cores, {fmt(vals[2])} on GPU ({', '.join(shown)} {rate_unit})")
        else:
            labels = [(0, fmt(vals[0]), True), (1, fmt(vals[1]), False), (2, fmt(vals[2]), False)]
            said.append(f"{xt[1]:,} {unit} take " + ", ".join(f"{fmt(h)} on {n}" for (n, _), h in zip(SETUPS, vals)) + f" ({', '.join(shown)} {rate_unit})")
        for i, text, above in labels:
            b.append(f'<text x="{X(xt[1])+(-10 if above else 10)}" y="{Y(vals[i])+(-8 if above else 18)}" class="s" text-anchor="{"end" if above else "start"}">{text}</text>')
    H = PT + PH + 96
    b.append(f'<text x="{W-20}" y="{H-10}" class="m s" text-anchor="end">worked out from the measured rates · log scales</text>')
    svg("performance-first-updates.svg", W, H, "How long the first update takes on 4 CPU cores, 8 CPU cores and a GPU, worked out from the measured rates: " + "; ".join(f"{t}, {s}" for (t, *_), s in zip(panels, said)) + ".", b)

# Seconds per call on each setup, files in RAM; calls that don't use the ML server take the same on any setup
def calls():
    rows = [("Performer suggestions", 1.44, 1.21, 0.73), ("Search by text", 0.34, 0.32, 0.29),
            ("Similar items", None, None, 0.28), ("For you", None, None, 0.60),
            ("Studio of one item", None, None, 0.28), ("Text of one item", None, None, 0.14)]   # s: 4 CPU cores, 8 CPU cores, GPU
    W, L, R, T, rh = 760, 210, 170, 86, 40
    top = max(max(v for v in r[1:] if v is not None) for r in rows)
    xmax = math.ceil(top / 0.5 + 0.2) * 0.5
    pw = W - L - R
    X = lambda v: L + pw * v / xmax
    H = T + len(rows) * rh + 34
    ring = '<circle cx="{x}" cy="{y}" r="5" fill="' + BG + '" stroke="' + MUTED + '" stroke-width="2"/>'
    b = []
    legend(b, 56, [(ring, "no ML server")])
    v = 0.0
    while v <= xmax + 1e-9:
        b.append(f'<line x1="{X(v)}" y1="{T-12}" x2="{X(v)}" y2="{T+len(rows)*rh-14}" stroke="{GRID}"/><text x="{X(v)}" y="{T+len(rows)*rh+4}" class="m s" text-anchor="middle">{v:g} s</text>')
        v += 0.5
    sec = lambda v: f"{v:.2f} s" if v < 1 else f"{v:g} s"
    said = []
    for i, (name, *vals) in enumerate(rows):
        y = T + i * rh
        b.append(f'<text x="{L-14}" y="{y+5}" text-anchor="end">{name}</text>')
        if vals[0] is None:
            g = vals[2]
            b.append(ring.format(x=X(g), y=y))
            b.append(f'<text x="{X(g)+14}" y="{y+5}" class="s"><tspan class="b">{sec(g)}</tspan><tspan class="m" dx="5">no ML server: same on CPU</tspan></text>')
            said.append(f"{name} {sec(g)} on any setup (no ML server)")
            continue
        b.append(f'<line x1="{X(min(vals))}" y1="{y}" x2="{X(max(vals))}" y2="{y}" stroke="{DIM}" stroke-width="3"/>')
        for (_, colour), v in zip(SETUPS, vals):
            b.append(f'<circle cx="{X(v)}" cy="{y}" r="6" fill="{colour}" stroke="{BG}" stroke-width="2"/>')
        b.append(f'<text x="{X(max(vals))+14}" y="{y+5}" class="s">{sec(vals[0])} · {sec(vals[1])} · <tspan class="b">{sec(vals[2])}</tspan></text>')
        said.append(f"{name} " + ", ".join(f"{sec(v)} on {n}" for (n, _), v in zip(SETUPS, vals)))
    b.append(f'<text x="{W-20}" y="{H-8}" class="m s" text-anchor="end">seconds per call, files in RAM · lower is better</text>')
    svg("performance-calls.svg", W, H, "Seconds per call with the files in RAM, on 4 CPU cores, 8 CPU cores and a GPU: " + "; ".join(said) + "; lower is better.", b)

# 8. The ML server's memory over time with the default 5-minute timeout (Immich ML on an AMD GPU, measured)
def idle_memory():
    steps = [(0, 2.4), (3, 6.2), (8, 0.7), (14, 2.4), (19, 0.7), (22, 0.7)]   # minutes, GB
    W, H, L, R, T, B = 760, 320, 60, 30, 70, 46
    pw, ph = W - L - R, H - T - B
    X = lambda m: L + pw * m / 22
    Y = lambda g: T + ph * (7 - g) / 7
    b = [f'<text x="20" y="26" class="t">ML server memory, unloading after 5 idle minutes</text>']
    for g in (0, 2, 4, 6):
        b.append(f'<line x1="{L}" y1="{Y(g)}" x2="{W-R}" y2="{Y(g)}" stroke="{GRID}"/><text x="{L-10}" y="{Y(g)+4}" class="m s" text-anchor="end">{g} GB</text>')
    for m in (0, 5, 10, 15, 20):
        b.append(f'<text x="{X(m)}" y="{H-B+18}" class="m s" text-anchor="middle">{m} min</text>')
    path = f"M{X(0)} {Y(steps[0][1])}" + "".join(f" H{X(m)} V{Y(g)}" for m, g in steps[1:])
    b.append(f'<path d="{path}" fill="none" stroke="{S1}" stroke-width="2"/>')
    b.append(f'<path d="{path} V{Y(0)} H{X(0)} Z" fill="{S1}" fill-opacity=".10"/>')
    for m, g, text in [(0, 2.4, "start: performer models loaded, 2.4 GB"),
                       (3, 6.2, "a search loads the search model: ~6 GB, first search waits ~5–8 s"),
                       (8, 0.7, "5 idle minutes: both unloaded, 0.7 GB"),
                       (14, 2.4, "a performer suggestion loads|the performer models again (~1–2 s)")]:
        right, below, lift = False, m == 0, 0
        if "|" in text:
            one, two = text.split("|")
            text = f'{one}<tspan x="{X(m)+8}" dy="16">{two}</tspan>'
            lift = 0.55
        else:
            lift = 0
        b.append(f'<circle cx="{X(m)}" cy="{Y(g)}" r="5" fill="{S1}" stroke="{BG}" stroke-width="2"/><text x="{X(m)+(-8 if right else 8)}" y="{Y(g + lift)+(22 if below else -10)}" class="s" text-anchor="{"end" if right else "start"}">{text}</text>')
    b.append(f'<text x="{W-R}" y="{H-8}" class="m s" text-anchor="end">Immich ML on an AMD GPU (RX 9070 XT), measured</text>')
    svg("idle-memory.svg", W, H, "The ML server's memory over time with the default 5-minute timeout, Immich ML on an AMD GPU, measured: 2.4 GB at start with the performer models loaded; about 6 GB after a search loads the search model, the first search waiting about 5 to 8 seconds; 0.7 GB after 5 idle minutes with both unloaded; back to 2.4 GB when a performer suggestion loads the performer models, waiting about 1 to 2 seconds.", b)

# Slow disks and little RAM: each call's seconds with the files in RAM, on a slow CPU, and read from an HDD-speed disk
def slow_disks():
    rows = [("Similar, Search", .30, .63, 2.29, 250), ("For you", .70, 1.75, 2.56, 280),
            ("Performer suggestions", .78, 1.42, 1.32, 57), ("Studio of one item", .32, .41, .75, 27),
            ("Text of one item", .16, .23, .26, 5)]   # s: this PC, 4 cores at 40%, disk at 120 MB/s not cached; MB read
    W, L, R, T, rh = 760, 210, 160, 86, 40
    pw = W - L - R
    X = lambda v: L + pw * v / 3
    H = T + len(rows) * rh + 34
    b = [f'<text x="20" y="26" class="t">Seconds per call: files in RAM, a slow CPU, files read from disk</text>']
    for x, colour, name in ((26, S1, "Files in RAM"), (146, S3, "Slow CPU (40%), files in RAM"), (376, S2, "Files read from a hard disk")):
        b.append(f'<circle cx="{x}" cy="56" r="6" fill="{colour}"/><text x="{x+12}" y="60" class="s">{name}</text>')
    for v in (0, 1, 2, 3):
        b.append(f'<line x1="{X(v)}" y1="{T-12}" x2="{X(v)}" y2="{T+len(rows)*rh-14}" stroke="{GRID}"/><text x="{X(v)}" y="{T+len(rows)*rh+4}" class="m s" text-anchor="middle">{v} s</text>')
    for i, (name, ram, cpu, disk, mb) in enumerate(rows):
        y = T + i * rh
        b.append(f'<text x="{L-14}" y="{y+5}" text-anchor="end">{name}</text>')
        b.append(f'<line x1="{X(min(ram, cpu, disk))}" y1="{y}" x2="{X(max(ram, cpu, disk))}" y2="{y}" stroke="{DIM}" stroke-width="3"/>')
        for v, colour in ((cpu, S3), (ram, S1), (disk, S2)):
            b.append(f'<circle cx="{X(v)}" cy="{y}" r="6" fill="{colour}" stroke="{BG}" stroke-width="2"/>')
        b.append(f'<text x="{X(max(ram, cpu, disk))+14}" y="{y+5}" class="s"><tspan class="b">{disk:.1f} s</tspan><tspan class="m" dx="5">from disk, {mb} MB</tspan></text>')
    b.append(f'<text x="{W-20}" y="{H-8}" class="m s" text-anchor="end">17,000 items, 160,000 pictures · disk read at 120 MB/s · lower is better</text>')
    svg("performance-slow-disks.svg", W, H, "Seconds per call with StashNet's files in RAM, on a slow CPU (4 cores at 40%) with the files in RAM, and with the files read from a disk at 120 MB/s: "
        + "; ".join(f"{n} {r} s, {c} s, {d} s reading {m} MB" for n, r, c, d, m in rows) + ".", b)

# Each Performers choice as it ships: right and wrong performer on top; the chosen default in colour
def choices():
    rows = [("Indexes only", 79.7, 15.3, False), ("Low", 91.2, 6.2, True),
            ("Medium", 92.9, 4.7, False), ("High", 93.2, 4.7, False)]
    W, L, top, bh, gap = 760, 210, 74, 22, 16
    p1, p2 = (L, 480), (520, 720)  # right from 70 to 100%, wrong from 0 to 20%
    b = [f'<text x="20" y="26" class="t">Performers choices</text>',
         f'<text x="{p1[0]}" y="{top-18}" class="m s">right performer on top</text>',
         f'<text x="{p2[0]}" y="{top-18}" class="m s">wrong performer on top</text>']
    bottom = top + 4 * (bh + gap) - gap
    for v in (70, 85, 100):
        x = p1[0] + (p1[1] - p1[0]) * (v - 70) / 30
        b.append(f'<line x1="{x}" y1="{top-6}" x2="{x}" y2="{bottom+4}" stroke="{GRID}"/><text x="{x}" y="{bottom+20}" class="m s" text-anchor="middle">{v}%</text>')
    for v in (0, 10, 20):
        x = p2[0] + (p2[1] - p2[0]) * v / 20
        b.append(f'<line x1="{x}" y1="{top-6}" x2="{x}" y2="{bottom+4}" stroke="{GRID}"/><text x="{x}" y="{bottom+20}" class="m s" text-anchor="middle">{v}%</text>')
    for i, (name, right, wrong, chosen) in enumerate(rows):
        y = top + i * (bh + gap)
        colour = S1 if chosen else DIM
        b.append(f'<text x="{L-12}" y="{y+16}" text-anchor="end" class="{"b" if chosen else "m"}">{name}</text>')
        for (x0, x1), w, text in ((p1, (p1[1] - p1[0]) * (right - 70) / 30, f"{right}%"), (p2, (p2[1] - p2[0]) * wrong / 20, f"{wrong}%")):
            b.append(f'<path d="M{x0} {y} H{x0+w-4} a4 4 0 0 1 4 4 V{y+bh-4} a4 4 0 0 1 -4 4 H{x0} Z" fill="{colour}"/>')
            b.append(f'<text x="{x0+w+6}" y="{y+16}" class="{"b" if chosen else "m"} s">{text}</text>')
    b.append(f'<text x="{W-20}" y="{bottom+44}" class="m s" text-anchor="end">recommended in colour</text>')
    svg("accuracy-choices.svg", W, bottom + 56, "Performers choices, right and wrong performer on top: Indexes only 79.7% right and 15.3% wrong; Low 91.2% and 6.2% (recommended); Medium 92.9% and 4.7%; High 93.2% and 4.7%.", b)

# Each Visual search level: search quality against the GPU's first update; the recommended level in colour
def levels():
    rows = [("Low", 95, 9, False), ("Medium", 97, 14, True), ("High", 100, 29, False)]
    W, L, top, bh, gap = 760, 150, 74, 22, 16
    p1, p2 = (L, 400), (480, 680)  # quality from 90 to 100%, minutes from 0 to 30
    b = [f'<text x="20" y="26" class="t">Visual search levels</text>',
         f'<text x="{p1[0]}" y="{top-18}" class="m s">search quality, against High</text>',
         f'<text x="{p2[0]}" y="{top-18}" class="m s">first update on a GPU</text>']
    bottom = top + 3 * (bh + gap) - gap
    for v in (90, 95, 100):
        x = p1[0] + (p1[1] - p1[0]) * (v - 90) / 10
        b.append(f'<line x1="{x}" y1="{top-6}" x2="{x}" y2="{bottom+4}" stroke="{GRID}"/><text x="{x}" y="{bottom+20}" class="m s" text-anchor="middle">{v}%</text>')
    for v in (0, 15, 30):
        x = p2[0] + (p2[1] - p2[0]) * v / 30
        b.append(f'<line x1="{x}" y1="{top-6}" x2="{x}" y2="{bottom+4}" stroke="{GRID}"/><text x="{x}" y="{bottom+20}" class="m s" text-anchor="middle">{v} min</text>')
    for i, (name, quality, minutes, chosen) in enumerate(rows):
        y = top + i * (bh + gap)
        colour = S1 if chosen else DIM
        b.append(f'<text x="{L-12}" y="{y+16}" text-anchor="end" class="{"b" if chosen else "m"}">{name}</text>')
        for (x0, x1), w, text in ((p1, (p1[1] - p1[0]) * (quality - 90) / 10, f"{quality}%"), (p2, (p2[1] - p2[0]) * minutes / 30, f"~{minutes} min")):
            b.append(f'<path d="M{x0} {y} H{x0+w-4} a4 4 0 0 1 4 4 V{y+bh-4} a4 4 0 0 1 -4 4 H{x0} Z" fill="{colour}"/>')
            b.append(f'<text x="{x0+w+6}" y="{y+16}" class="{"b" if chosen else "m"} s">{text}</text>')
    b.append(f'<text x="{W-20}" y="{bottom+44}" class="m s" text-anchor="end">quality from 90% · recommended in colour</text>')
    svg("accuracy-levels.svg", W, bottom + 56, "Visual search levels, search quality against High and the first update on a GPU: Low 95% and about 9 minutes; Medium 97% and about 14 minutes (recommended); High 100% and about 29 minutes.", b)

# Text reading from previews or files: each scene's studio right, wrong or not named, stacked to 60
def text_sources():
    rows = [("High", 38, 6, 16, True), ("Low", 32, 6, 22, False)]
    W, L, R, top, bh, gap = 760, 150, 40, 74, 24, 18
    pw = W - L - R
    X = lambda n: L + pw * n / 60
    b = [f'<text x="20" y="26" class="t">Text reading: previews or files</text>',
         f'<rect x="{L}" y="{top-28}" width="12" height="12" rx="2" fill="{S1}"/><text x="{L+18}" y="{top-18}" class="s">studio right</text>',
         f'<rect x="{L+130}" y="{top-28}" width="12" height="12" rx="2" fill="{S2}"/><text x="{L+148}" y="{top-18}" class="s">wrong</text>',
         f'<rect x="{L+220}" y="{top-28}" width="12" height="12" rx="2" fill="{DIM}"/><text x="{L+238}" y="{top-18}" class="s">none named</text>']
    bottom = top + 2 * (bh + gap) - gap
    for v in (0, 20, 40, 60):
        b.append(f'<line x1="{X(v)}" y1="{top-6}" x2="{X(v)}" y2="{bottom+4}" stroke="{GRID}"/><text x="{X(v)}" y="{bottom+20}" class="m s" text-anchor="middle">{v}</text>')
    for i, (name, right, wrong, none, chosen) in enumerate(rows):
        y = top + i * (bh + gap)
        b.append(f'<text x="{L-12}" y="{y+17}" text-anchor="end" class="{"b" if chosen else "m"}">{name}</text>')
        x = 0
        for n, colour, ink in ((right, S1, BG), (wrong, S2, BG), (none, DIM, INK)):
            b.append(f'<rect x="{X(x)}" y="{y}" width="{X(x+n)-X(x)-2}" height="{bh}" fill="{colour}"/>')
            b.append(f'<text x="{(X(x)+X(x+n))/2}" y="{y+17}" class="b s" text-anchor="middle" style="fill:{ink}">{n}</text>')
            x += n
    b.append(f'<text x="{W-20}" y="{bottom+44}" class="m s" text-anchor="end">60 scenes, 46 studios · a sister studio counts as wrong · recommended in bold</text>')
    svg("accuracy-text-sources.svg", W, bottom + 56, "Text reading, the studio of 60 scenes from the text read: High 38 right, 6 wrong, 16 none named (recommended); Low (previews) 32 right, 6 wrong, 22 none named.", b)

model(); tags(); idle_memory(); choices(); levels(); text_sources(); slow_disks(); first_updates(); calls()
