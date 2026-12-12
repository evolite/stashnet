"""The charts on the Accuracy, Performance and Speed Improvements pages, on the docs' own dark surface.
Run: python3 tools/docs_charts.py docs"""
import math
import os, sys
OUT = sys.argv[1]
BG, INK, MUTED, GRID, DIM = "#110F1A", "#ECE8F7", "#A39CBD", "#322C4A", "#4A4363"
S1, S2 = "#9887ef", "#e76624"   # validated pair (dark, on BG): StashNet's choice / the comparison
FONT = "font-family:Sora,-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
def svg(name, w, h, label, body):
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{label}">',
         f'<style>text{{{FONT};fill:{INK};font-size:13px}} .m{{fill:{MUTED}}} .s{{font-size:12px}} .b{{font-weight:700}} .t{{font-size:15px;font-weight:700}}</style>',
         f'<rect width="{w}" height="{h}" rx="10" fill="{BG}"/>'] + body + ['</svg>']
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
        b.append(f'<text x="{X(n)}" y="{Y(v)+(22 if n == 1 else -12)}" class="b s" text-anchor="middle">{v:g}%</text>')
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
    pts = [("0.25 · 8 frames (default)", 8, 83, True, (12, -10)), ("0.25 · 1 frame", 14, 79, False, (-12, 20)),
           ("0.35 · 8 frames", 3.5, 73, False, (12, 4)), ("0.40 · 1 frame", 5, 67, False, (12, 4))]
    W, H, L, R, T, B = 760, 320, 60, 40, 50, 46
    pw, ph = W - L - R, H - T - B
    X = lambda v: L + pw * v / 16
    Y = lambda v: T + ph * (90 - v) / 30
    b = [f'<text x="20" y="26" class="t">Finding the performer against naming the wrong one</text>']
    for v in (60, 70, 80, 90):
        b.append(f'<line x1="{L}" y1="{Y(v)}" x2="{W-R}" y2="{Y(v)}" stroke="{GRID}"/><text x="{L-10}" y="{Y(v)+4}" class="m s" text-anchor="end">{v}%</text>')
    for v in (0, 4, 8, 12, 16):
        b.append(f'<text x="{X(v)}" y="{H-B+20}" class="m s" text-anchor="middle">{v}%</text>')
    b.append(f'<text x="{W-R}" y="{H-8}" class="m s" text-anchor="end">wrong performer on top →  (lower is better)</text>')
    b.append(f'<text x="{L+6}" y="{T+14}" class="m s">↑ right performer found</text>')
    for name, x, y, d, (dx, dy) in pts:
        b.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="{7 if d else 6}" fill="{S1 if d else MUTED}" stroke="{BG}" stroke-width="2"/>')
        b.append(f'<text x="{X(x)+dx}" y="{Y(y)+dy}" class="{"b " if d else ""}s" text-anchor="{"end" if dx < 0 else "start"}">{name}: {y}% · {x:g}%</text>')
    svg("accuracy-thresholds.svg", W, H, "Match threshold and frames read, right performer found against wrong performer on top: 0.25 with 8 frames (default) 83% and 8%; 0.25 with 1 frame 79% and 14%; 0.35 with 8 frames 73% and 3.5%; 0.40 with 1 frame 67% and 5%.", b)


# 5. Performance: four small panels, each with its own axis from zero, the GPU in colour
def performance():
    hw = ["Ryzen 7 3700X, 4 cores", "Ryzen 7 3700X, 8 cores", "Radeon RX 9070 XT"]
    panels = [("Face gallery update", "frames per second, higher is better", [7.1, 11.2, 74], None, "{:g}"),
              ("Search index update", "pictures per second, higher is better", [1.9, 3.0, 90], None, "{:g}"),
              ("Identify, from Stash", "seconds, typical (tick: slowest), lower is better", [1.8, 1.5, 0.6], [2.3, 1.8, 0.8], "{:g} s"),
              ("Search, 158,000 pictures", "seconds, lower is better", [0.69, 0.38, 0.35], None, "{:g} s")]
    W, PW, PH, L, gx, top = 1000, 470, 150, 170, 20, 40
    b = [f'<text x="20" y="26" class="t">Speed on CPU only and on a GPU (Immich ML)</text>']
    for k, (title, unit, vals, slow, fmt) in enumerate(panels):
        ox, oy = 20 + (k % 2) * (PW + gx), top + (k // 2) * (PH + 24)
        b.append(f'<text x="{ox}" y="{oy+16}" class="b">{title}</text><text x="{ox}" y="{oy+32}" class="m s">{unit}</text>')
        hi = max(slow or vals) * 1.12
        bw = PW - L - 50
        for i, v in enumerate(vals):
            y = oy + 46 + i * 32
            gpu = i == 2
            b.append(f'<text x="{ox+L-10}" y="{y+14}" text-anchor="end" class="s{" b" if gpu else " m"}">{hw[i]}</text>')
            w = max(bw * v / hi, 4)
            b.append(f'<path d="M{ox+L} {y} H{ox+L+w-4} a4 4 0 0 1 4 4 V{y+16} a4 4 0 0 1 -4 4 H{ox+L} Z" fill="{S1 if gpu else DIM}"/>')
            end = w
            if slow:
                sx = ox + L + bw * slow[i] / hi
                b.append(f'<line x1="{sx}" y1="{y-2}" x2="{sx}" y2="{y+22}" stroke="{MUTED}" stroke-width="2"/>')
                end = max(end, bw * slow[i] / hi)
            b.append(f'<text x="{ox+L+end+8}" y="{y+14}" class="s{" b" if gpu else " m"}">{fmt.format(v)}</text>')
    H = top + 2 * (PH + 24)
    svg("performance.svg", W, H, "Speed on CPU only and on a GPU with Immich ML. Face gallery update, frames per second: Ryzen 7 3700X with 4 cores 7.1, with 8 cores 11.2, Radeon RX 9070 XT 74. Search index update, pictures per second: 1.9, 3.0, about 90. Identify from Stash, typical and slowest: 1.8 s and 2.3 s, 1.5 s and 1.8 s, 0.6 s and 0.8 s. Search on 158,000 pictures: 0.69 s, 0.38 s, 0.35 s.", b)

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
    W, L, R, T, rh, gh = 1000, 300, 170, 56, 28, 26
    pw = W - L - R
    X = lambda f: L + pw * math.log10(f) / math.log10(200)
    rows = sum(len(g) for _, g in groups)
    H = T + rows * rh + len(groups) * gh + 34
    b = [f'<text x="20" y="26" class="t">How many times faster</text>']
    bottom = H - 40
    for f in (1, 2, 5, 10, 20, 50, 100, 200):
        b.append(f'<line x1="{X(f)}" y1="{T-8}" x2="{X(f)}" y2="{bottom}" stroke="{GRID}"/><text x="{X(f)}" y="{bottom+16}" class="m s" text-anchor="middle">{f}×</text>')
    b.append(f'<text x="{L+pw}" y="{H-6}" class="m s" text-anchor="end">before ÷ after, log scale</text>')
    y = T
    for g, items in groups:
        b.append(f'<text x="20" y="{y+4}" class="b">{g}</text>')
        y += gh - 8
        for name, f, note in items:
            b.append(f'<text x="{L-14}" y="{y+4}" text-anchor="end" class="s">{name}</text>')
            b.append(f'<line x1="{X(1)}" y1="{y}" x2="{X(f)}" y2="{y}" stroke="{DIM}" stroke-width="3"/>')
            b.append(f'<circle cx="{X(f)}" cy="{y}" r="6" fill="{S1}" stroke="{BG}" stroke-width="2"/>')
            b.append(f'<text x="{X(f)+12}" y="{y+4}" class="s"><tspan class="b">{times(f)}</tspan><tspan class="m" dx="8">{note}</tspan></text>')
            y += rh
        y += 8
    label = "How many times faster, before divided by after. " + "; ".join(f"{n}: {times(f).replace('×', ' times')}, {note}" for _, it in groups for n, f, note in it) + "."
    svg("speed.svg", W, H, label, b)

model(); faces(); tags(); thresholds(); performance(); speed()
