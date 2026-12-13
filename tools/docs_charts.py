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
    b = [f'<text x="20" y="26" class="t">Right performer on top, by face model</text>']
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
    svg("accuracy-model.svg", W, top + 5 * (bh + gap) + 26, "Right performer on top, by face model: buffalo_l 92.6%, buffalo_l with FaceNet512 and ArcFace 90.2%, FaceNet512 with ArcFace 81.4%, FaceNet512 79.7%, ArcFace 77.2%.", b)

# 2. Faces per performer: one line, y not from zero (a line chart may zoom), annotated where it flattens
def faces():
    pts = [(1, 81), (2, 86), (4, 88), (8, 89), (12, 89), (16, 89.3)]
    W, H, L, R, T, B = 760, 300, 60, 40, 50, 44
    pw, ph = W - L - R, H - T - B
    X = lambda n: L + pw * (n - 1) / 15
    Y = lambda v: T + ph * (95 - v) / 20
    b = [f'<text x="20" y="26" class="t">Right performer on top, by faces learned per performer</text>']
    for v in (75, 80, 85, 90, 95):
        b.append(f'<line x1="{L}" y1="{Y(v)}" x2="{W-R}" y2="{Y(v)}" stroke="{GRID}"/><text x="{L-10}" y="{Y(v)+4}" class="m s" text-anchor="end">{v}%</text>')
    for n, _ in pts:
        b.append(f'<text x="{X(n)}" y="{H-B+20}" class="m s" text-anchor="middle">{n}</text>')
    b.append(f'<text x="{W-R}" y="{H-8}" class="m s" text-anchor="end">faces per performer</text>')
    b.append(f'<rect x="{X(8)}" y="{T}" width="{X(16)-X(8)}" height="{ph}" fill="{S1}" fill-opacity=".08"/>')
    b.append(f'<text x="{(X(8)+X(16))/2}" y="{Y(94)}" class="m s" text-anchor="middle">flat after 8 · StashNet keeps up to 16</text>')
    b.append(f'<polyline points="{" ".join(f"{X(n)},{Y(v)}" for n, v in pts)}" fill="none" stroke="{S1}" stroke-width="2" stroke-linejoin="round"/>')
    for n, v in pts:
        b.append(f'<circle cx="{X(n)}" cy="{Y(v)}" r="5" fill="{S1}" stroke="{BG}" stroke-width="2"/>')
    for n, v in ((1, 81), (8, 89), (16, 89.3)):
        b.append(f'<text x="{X(n)}" y="{Y(v)+(5 if n == 1 else -12)}" class="b s" text-anchor="{"start" if n == 1 else "middle"}"{' dx="12"' if n == 1 else ""}>{v:g}%</text>')
    svg("accuracy-faces.svg", W, H, "Right performer on top, by faces learned per performer: 81% with 1, 86% with 2, 88% with 4, 89% with 8, 89% with 12, 89.3% with 16. Flat after 8; StashNet keeps up to 16.", b)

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
    b.append(f'<text x="{W-R}" y="{H-8}" class="m s" text-anchor="end">average precision on held-out items (1.0 = every tagged item first)</text>')
    for i, (g, n, a, l) in enumerate(rows):
        y = T + i * rh + 6
        b.append(f'<text x="{L-14}" y="{y+4}" text-anchor="end">{g} items</text><text x="{L-14}" y="{y+18}" text-anchor="end" class="m s">{n} tags</text>')
        b.append(f'<line x1="{X(a)}" y1="{y}" x2="{X(l)}" y2="{y}" stroke="{DIM}" stroke-width="3"/>')
        b.append(f'<circle cx="{X(a)}" cy="{y}" r="6" fill="{S2}" stroke="{BG}" stroke-width="2"/><circle cx="{X(l)}" cy="{y}" r="6" fill="{S1}" stroke="{BG}" stroke-width="2"/>')
        b.append(f'<text x="{X(l)+12}" y="{y+4}" class="b s">{l:.2f}</text>')
    svg("accuracy-tags.svg", W, H, "Search for a tag, average precision on held-out items, tag's name against learned: 30–59 tagged items 0.07 to 0.21; 60–119 0.06 to 0.16; 120–249 0.07 to 0.20; 250–499 0.09 to 0.31; 500–999 0.14 to 0.38; 1,000 or more 0.31 to 0.57.", b)

# 4. Thresholds: the trade-off, right found against wrong on top, default highlighted
def thresholds():
    # tests/eval_sources.py one 395 with SWEEP: 340 held-out scenes with a face, faces from previews, StashDB and FansDB
    pts = [("0.25 · 8 frames (default)", 7.9, 91.5, True, (-12, -10)), ("0.30 · 8 frames", 6.8, 90.0, False, (-12, 4)),
           ("0.35 · 8 frames", 3.2, 84.7, False, (12, 4)), ("0.40 · 8 frames", 1.8, 77.4, False, (12, 4)),
           ("0.25 · 1 frame", 8.5, 69.7, False, (-12, 4)), ("0.40 · 1 frame", 2.1, 60.9, False, (12, 4))]
    W, H, L, R, T, B = 760, 320, 60, 40, 50, 46
    pw, ph = W - L - R, H - T - B
    X = lambda v: L + pw * v / 10
    Y = lambda v: T + ph * (100 - v) / 42
    b = [f'<text x="20" y="26" class="t">Finding the performer against naming the wrong one</text>']
    for v in (60, 70, 80, 90):
        b.append(f'<line x1="{L}" y1="{Y(v)}" x2="{W-R}" y2="{Y(v)}" stroke="{GRID}"/><text x="{L-10}" y="{Y(v)+4}" class="m s" text-anchor="end">{v}%</text>')
    for v in (0, 2, 4, 6, 8, 10):
        b.append(f'<text x="{X(v)}" y="{H-B+20}" class="m s" text-anchor="middle">{v}%</text>')
    b.append(f'<text x="{W-R}" y="{H-8}" class="m s" text-anchor="end">wrong performer on top (lower is better)</text>')
    b.append(f'<text x="{L+6}" y="{T+14}" class="m s">right performer found (higher is better)</text>')
    for name, x, y, d, (dx, dy) in pts:
        b.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="{7 if d else 6}" fill="{S1 if d else MUTED}" stroke="{BG}" stroke-width="2"/>')
        b.append(f'<text x="{X(x)+dx}" y="{Y(y)+dy}" class="{"b " if d else ""}s" text-anchor="{"end" if dx < 0 else "start"}">{name}: found {y:g}%, wrong {x:g}%</text>')
    svg("accuracy-thresholds.svg", W, H, "Match threshold and frames read, right performer found against wrong performer on top: 0.25 with 8 frames (default) 91.5% and 7.9%; 0.30 with 8 frames 90% and 6.8%; 0.35 with 8 frames 84.7% and 3.2%; 0.40 with 8 frames 77.4% and 1.8%; 0.25 with 1 frame 69.7% and 8.5%; 0.40 with 1 frame 60.9% and 2.1%.", b)

def performance():
    hw = ["4 CPU cores", "8 CPU cores", "GPU"]
    for key, unit, vals, note, slow, fmt in [
            ("faces", "frames per second", [7.1, 11.2, 74], "~10× faster on a GPU", None, "{:g}"),
            ("search", "pictures per second", [1.9, 3.0, 90], "~45× faster on a GPU", None, "{:g}"),
            ("identify", "seconds from Stash, typical; the tick is the slowest run", [1.8, 1.5, 0.6], "lower is better", [2.3, 1.8, 0.8], "{:g} s"),
            ("search-time", "seconds from Stash, on 158,000 pictures", [0.69, 0.38, 0.35], "lower is better", None, "{:g} s"),
            ("text-reading", "seconds per item, one at a time, 30 items; OCR call median 0.27, 0.24, 0.06 s", [2.0, 1.96, 1.51], "lower is better", None, "{:g} s")]:
        W, L, top = 760, 110, 30
        b = [f'<text x="20" y="{top+20}" class="m s">{unit} · {note}</text>']
        bw = W - L - (190 if slow else 70)
        for i, v in enumerate(vals):
            y = top + 36 + i * 30
            gpu = i == 2
            b.append(f'<text x="{L-10}" y="{y+14}" text-anchor="end" class="s{" b" if gpu else " m"}">{hw[i]}</text>')
            top_v = max(slow or vals)
            w = max(bw * v / top_v, 4)
            b.append(f'<path d="M{L} {y} H{L+w-4} a4 4 0 0 1 4 4 V{y+16} a4 4 0 0 1 -4 4 H{L} Z" fill="{S1 if gpu else DIM}"/>')
            end = w
            if slow:
                sx = L + bw * slow[i] / top_v
                b.append(f'<line x1="{sx}" y1="{y-2}" x2="{sx}" y2="{y+22}" stroke="{MUTED}" stroke-width="2"/>')
                end = bw * slow[i] / top_v
            extra = f" (slowest {slow[i]:g} s)" if slow else ""
            b.append(f'<text x="{L+end+8}" y="{y+14}" class="s{" b" if gpu else " m"}">{fmt.format(v)}{extra}</text>')
        what = {"faces": "Face gallery update", "search": "Search index update", "identify": "Identify", "search-time": "Search", "text-reading": "Text reading"}[key]
        values = ", ".join(f"{h} {fmt.format(v)}" + (f" (slowest {slow[i]:g} s)" if slow else "") for i, (h, v) in enumerate(zip(hw, vals)))
        svg(f"performance-{key}.svg", W, top + 36 + 3 * 30 + 14, f"{what}, {unit}: {values}; {note.replace('×', ' times')}.", b)

def times(f):
    """1.5x, 21x, ~150x: two significant figures, and ~ where the before or after was itself approximate."""
    return f"{f:.1f}×" if f < 10 else (f"{round(f):d}×" if f < 100 else f"~{round(f, -1):.0f}×")

# 6. Speed improvements: how many times faster, dots on a log scale from 1x, grouped by feature
def speed():
    groups = [("Faces", [("Match every face in one multiply", 315 / 95, "315 → 95 ms"),
                         ("Identify a 4K clip", 1.6 / 1.1, "1.6 → 1.1 s"),
                         ("Identify a 1080p clip", 0.65 / 0.55, "0.65 → 0.55 s")]),
              ("Search", [("Index markers and clips", 951 / 344, "951 → 344 s"),
                          ("Search for a learned tag", 2.3 / 0.11, "2.3 → 0.11 s"),
                          ("Less memory per search", 4, "800 → 200 MB")]),
              ("Duplicates", [("First call, 13,000 clips", 18 * 60 / 7, "18 min → ~7 s"),
                              ("Compare 58,773 openings", 10.9 / 2.1, "10.9 → 2.1 s"),
                              ("Scenes against scenes", 42 / 16, "42 → 16 s"),
                              ("Decode only the frames compared", 1.46, "every frame → the ones compared"),
                              ("Clips against clips", 8.6 / 7.2, "8.6 → 7.2 s")])]
    ranges = {"Faces": (4, (1, 2, 3, 4)), "Search": (25, (1, 2, 5, 10, 20)), "Duplicates": (200, (1, 2, 5, 10, 20, 50, 100, 200))}
    W, L, R, T, rh, bh = 760, 236, 150, 64, 34, 18
    pw = W - L - R
    for g, items in groups:
        top, ticks = ranges[g]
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
        label = f"{g}, how many times faster, before divided by after: " + "; ".join(f"{n}: {times(f).replace('×', ' times')}, {note}" for n, f, note in items) + "."
        svg(f"speed-{g.lower()}.svg", W, H, label, b)

# 7. First update time by library size: log-log, so each setup is a straight line; worked out from measured rates
def first_update():
    setups = [("4 CPU cores", S3, 7.1, 1.9), ("8 CPU cores", S2, 11.2, 3.0), ("GPU", S1, 74, 90)]
    W, T, L, PH = 760, 30, 64, 220
    ticks_y = [(1 / 60, "1 min"), (10 / 60, "10 min"), (1, "1 h"), (10, "10 h"), (100, "100 h")]
    lo, hi = math.log10(1 / 60), math.log10(200)
    for key, unit, xt, hours, ri in [("faces", "performers", [100, 1000, 10000], lambda n, r: n * 45 / r / 3600, 2),
                                     ("search", "pictures", [10_000, 100_000, 1_000_000], lambda n, r: n / r / 3600, 3)]:
        b = []
        for i, (name, col, _, _) in enumerate(setups):
            b.append(f'<line x1="{20+i*150}" y1="{T+16}" x2="{40+i*150}" y2="{T+16}" stroke="{col}" stroke-width="3"/><text x="{46+i*150}" y="{T+20}" class="s">{name}</text>')
        x0, x1 = math.log10(xt[0]), math.log10(xt[-1])
        X = lambda n: L + (W - L - 30) * (math.log10(n) - x0) / (x1 - x0)
        Y = lambda h: T + 44 + PH * (hi - math.log10(h)) / (hi - lo)
        for h, lab in ticks_y:
            b.append(f'<line x1="{L}" y1="{Y(h)}" x2="{W-30}" y2="{Y(h)}" stroke="{GRID}"/><text x="{L-8}" y="{Y(h)+4}" class="m s" text-anchor="end">{lab}</text>')
        for n in xt:
            b.append(f'<text x="{X(n)}" y="{T+44+PH+18}" class="m s" text-anchor="middle">{n:,}</text>')
        b.append(f'<text x="{W-30}" y="{T+44+PH+36}" class="m s" text-anchor="end">{unit}, log scale · worked out from the measured rates</text>')
        said = []
        for name, col, fps, pps in setups:
            r = fps if ri == 2 else pps
            b.append(f'<line x1="{X(xt[0])}" y1="{Y(hours(xt[0], r))}" x2="{X(xt[-1])}" y2="{Y(hours(xt[-1], r))}" stroke="{col}" stroke-width="2"/>')
            h = hours(xt[1], r)
            lab = f"{h*60:.0f} min" if h < 1 else f"{h:.1f} h"
            said.append(f"{lab} on {name}")
            four = name.startswith("4")
            b.append(f'<circle cx="{X(xt[1])}" cy="{Y(h)}" r="5" fill="{col}" stroke="{BG}" stroke-width="2"/><text x="{X(xt[1])+(-10 if four else 10)}" y="{Y(h)+(-8 if four else 18)}" class="s" text-anchor="{"end" if four else "start"}">{lab}</text>')
        what = "Face gallery" if key == "faces" else "Search index"
        svg(f"first-update-{key}.svg", W, T + 44 + PH + 46, f"{what}, how long the first update takes, worked out from the measured rates: {xt[1]:,} {unit} take {', '.join(said)}.", b)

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
    for m, g, text in [(0, 2.4, "start: face models loaded, 2.4 GB"),
                       (3, 6.2, "a search loads the search model: ~6 GB, first search waits ~5–8 s"),
                       (8, 0.7, "5 idle minutes: both unloaded, 0.7 GB"),
                       (14, 2.4, "a face suggestion loads|the face models again (~1–2 s)")]:
        right, below, lift = False, m == 0, 0
        if "|" in text:
            one, two = text.split("|")
            text = f'{one}<tspan x="{X(m)+8}" dy="16">{two}</tspan>'
            lift = 0.55
        else:
            lift = 0
        b.append(f'<circle cx="{X(m)}" cy="{Y(g)}" r="5" fill="{S1}" stroke="{BG}" stroke-width="2"/><text x="{X(m)+(-8 if right else 8)}" y="{Y(g + lift)+(22 if below else -10)}" class="s" text-anchor="{"end" if right else "start"}">{text}</text>')
    b.append(f'<text x="{W-R}" y="{H-8}" class="m s" text-anchor="end">Immich ML on an AMD GPU (RX 9070 XT), measured</text>')
    svg("idle-memory.svg", W, H, "The ML server's memory over time with the default 5-minute timeout, Immich ML on an AMD GPU, measured: 2.4 GB at start with the face models loaded; about 6 GB after a search loads the search model, the first search waiting about 5 to 8 seconds; 0.7 GB after 5 idle minutes with both unloaded; back to 2.4 GB when a face suggestion loads the face models, waiting about 1 to 2 seconds.", b)

# Faces learned from previews or files, no face databases: right and wrong per run, previews in colour
def sources():
    rows = [("One scene · previews", 91.2, 6.2, True), ("One scene · files", 93.2, 3.5, False),
            ("All · previews", 92.9, 4.7, False), ("All · files", 93.2, 4.7, False)]
    W, L, top, bh, gap = 760, 190, 74, 22, 16
    p1, p2 = (L, 470), (510, 720)  # right from 80 to 100%, wrong from 0 to 10%
    b = [f'<text x="20" y="26" class="t">Faces learned from previews or files</text>',
         f'<text x="{p1[0]}" y="{top-18}" class="m s">right performer on top</text>',
         f'<text x="{p2[0]}" y="{top-18}" class="m s">wrong performer on top</text>']
    bottom = top + 4 * (bh + gap) - gap
    for v in (80, 90, 100):
        x = p1[0] + (p1[1] - p1[0]) * (v - 80) / 20
        b.append(f'<line x1="{x}" y1="{top-6}" x2="{x}" y2="{bottom+4}" stroke="{GRID}"/><text x="{x}" y="{bottom+20}" class="m s" text-anchor="middle">{v}%</text>')
    for v in (0, 5, 10):
        x = p2[0] + (p2[1] - p2[0]) * v / 10
        b.append(f'<line x1="{x}" y1="{top-6}" x2="{x}" y2="{bottom+4}" stroke="{GRID}"/><text x="{x}" y="{bottom+20}" class="m s" text-anchor="middle">{v}%</text>')
    for i, (name, right, wrong, chosen) in enumerate(rows):
        y = top + i * (bh + gap)
        colour = S1 if "previews" in name else DIM
        b.append(f'<text x="{L-12}" y="{y+16}" text-anchor="end" class="{"b" if chosen else "m"}">{name}</text>')
        for (x0, x1), w, text in ((p1, (p1[1] - p1[0]) * (right - 80) / 20, f"{right}%"), (p2, (p2[1] - p2[0]) * wrong / 10, f"{wrong}%")):
            b.append(f'<path d="M{x0} {y} H{x0+w-4} a4 4 0 0 1 4 4 V{y+bh-4} a4 4 0 0 1 -4 4 H{x0} Z" fill="{colour}"/>')
            b.append(f'<text x="{x0+w+6}" y="{y+16}" class="{"b" if chosen else "m"} s">{text}</text>')
    b.append(f'<text x="{W-20}" y="{bottom+44}" class="m s" text-anchor="end">340 held-out scenes · no face databases · previews in colour · right from 80%</text>')
    svg("accuracy-sources.svg", W, bottom + 56, "Faces learned from Stash's previews or from the files, with no face databases, right and wrong performer on top: one scene per performer from previews 91.2% right and 6.2% wrong, from files 93.2% and 3.5%; all scenes and images from previews 92.9% and 4.7%, from files 93.2% and 4.7%.", b)

# Each Faces choice as it ships: right and wrong performer on top; the chosen default in colour
def choices():
    rows = [("Face databases only", 79.7, 15.3, False), ("One scene per performer", 91.2, 6.2, True),
            ("All scenes and images", 92.9, 4.7, False), ("All, full size", 93.2, 4.7, False)]
    W, L, top, bh, gap = 760, 210, 74, 22, 16
    p1, p2 = (L, 480), (520, 720)  # right from 70 to 100%, wrong from 0 to 20%
    b = [f'<text x="20" y="26" class="t">Faces choices</text>',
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
    b.append(f'<text x="{W-20}" y="{bottom+44}" class="m s" text-anchor="end">340 held-out scenes · learned faces without face databases · recommended in colour</text>')
    svg("accuracy-choices.svg", W, bottom + 56, "Faces choices, right and wrong performer on top, 340 held-out scenes: face databases only 79.7% right and 15.3% wrong; one scene per performer 91.2% and 6.2% (recommended); all scenes and images 92.9% and 4.7%; all, full size 93.2% and 4.7%.", b)

# Each Visual search level: search quality against the GPU's first update; the recommended level in colour
def levels():
    rows = [("Quick", 95, 9, False), ("Fewer frames", 97, 14, True), ("All frames", 100, 29, False)]
    W, L, top, bh, gap = 760, 150, 74, 22, 16
    p1, p2 = (L, 400), (480, 680)  # quality from 90 to 100%, minutes from 0 to 30
    b = [f'<text x="20" y="26" class="t">Visual search levels</text>',
         f'<text x="{p1[0]}" y="{top-18}" class="m s">search quality, against All frames</text>',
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
    b.append(f'<text x="{W-20}" y="{bottom+44}" class="m s" text-anchor="end">tag search on 2,731 held-out items · quality from 90% · recommended in colour</text>')
    svg("accuracy-levels.svg", W, bottom + 56, "Visual search levels, search quality against All frames and the first update on a GPU: Quick 95% and about 9 minutes; Fewer frames 97% and about 14 minutes (recommended); All frames 100% and about 29 minutes.", b)

# Text reading from previews or files: each scene's studio right, wrong or not named, stacked to 60
def text_sources():
    rows = [("Full size", 38, 6, 16, True), ("Previews", 32, 6, 22, False)]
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
    svg("accuracy-text-sources.svg", W, bottom + 56, "Text reading, the studio of 60 scenes from the text read: full size 38 right, 6 wrong, 16 none named (recommended); previews 32 right, 6 wrong, 22 none named.", b)

model(); faces(); tags(); thresholds(); performance(); speed(); first_update(); idle_memory(); sources(); choices(); levels(); text_sources()
