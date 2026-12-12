"""The duplicate-clips timings on the Performance page: first time against after that, log time axis.
Run: python3 tools/charts/performance-duplicates.py docs"""
import math
import os, sys
OUT = sys.argv[1]
BG, INK, MUTED, GRID, DIM = "#110F1A", "#ECE8F7", "#A39CBD", "#322C4A", "#4A4363"
S1, S2, S3 = "#9887ef", "#e76624", "#00a888"   # StashNet's choice / the "after"; S2 the "first time"
FONT = "font-family:Sora,-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
CROP = 30  # the section heading names the chart, so the title row inside it is dropped

def svg(name, w, h, label, body):
    body = [x for x in body if 'class="t"' not in x]
    h -= CROP
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {CROP} {w} {h}" width="{w}" height="{h}" role="img" aria-label="{label}">',
         f'<style>text{{{FONT};fill:{INK};font-size:14px}} .m{{fill:{MUTED}}} .s{{font-size:13px}} .b{{font-weight:700}} .t{{font-size:15px;font-weight:700}}</style>',
         f'<rect y="{CROP}" width="{w}" height="{h}" rx="10" fill="{BG}"/>'] + body + ['</svg>']
    open(os.path.join(OUT, name), "w").write("\n".join(s) + "\n")

# Paired horizontal bars, log time axis in seconds (1 s to 1,000 s), first time against after that
def duplicates():
    rows = [  # label lines, first time (s), first-time text, after that (s), after-that text, note inside first bar
        (["Clips against clips"], 900, "~15 min", "during Update search index", 7, "~7 s"),
        (["Clips against clips,", "scenes and markers"], 78, "78 s", None, 9, "~9 s"),
        (["Scenes against scenes"], 120, "~2 min", None, 16, "~16 s"),
    ]
    W, L, R, T = 760, 230, 70, 80
    pw = W - L - R
    bh, gap, pitch = 20, 8, 80
    X = lambda s: L + pw * math.log10(s) / 3   # 1 s at the left edge, 1,000 s at the right
    bottom = T + (len(rows) - 1) * pitch + 2 * bh + gap
    b = [f'<rect x="20" y="40" width="14" height="14" rx="3" fill="{S2}"/><text x="42" y="52" class="s">First time</text>',
         f'<rect x="130" y="40" width="14" height="14" rx="3" fill="{S1}"/><text x="152" y="52" class="s">After that</text>']
    for s, lab in ((1, "1 s"), (10, "10 s"), (60, "1 min"), (600, "10 min")):
        b.append(f'<line x1="{X(s)}" y1="{T-6}" x2="{X(s)}" y2="{bottom+4}" stroke="{GRID}"/>'
                 f'<text x="{X(s)}" y="{bottom+24}" class="m s" text-anchor="middle">{lab}</text>')
    for i, (lines, first, first_txt, note, after, after_txt) in enumerate(rows):
        y = T + i * pitch
        if len(lines) == 1:
            b.append(f'<text x="{L-14}" y="{y+bh+ (bh+gap)/2 + 5 - 0}" text-anchor="end">{lines[0]}</text>')
        else:
            b.append(f'<text x="{L-14}" y="{y+15}" text-anchor="end">{lines[0]}</text>'
                     f'<text x="{L-14}" y="{y+31}" text-anchor="end">{lines[1]}</text>')
        for j, (s, txt, col) in enumerate(((first, first_txt, S2), (after, after_txt, S1))):
            by = y + j * (bh + gap)
            w = pw * math.log10(s) / 3
            b.append(f'<path d="M{L} {by} H{L+w-4} a4 4 0 0 1 4 4 V{by+bh-4} a4 4 0 0 1 -4 4 H{L} Z" fill="{col}"/>')
            if j == 0 and note:
                b.append(f'<text x="{L+10}" y="{by+14}" class="s" style="fill:{BG}">{note}</text>')
            b.append(f'<text x="{L+w+8}" y="{by+14}" class="{"b" if j == 1 else "b"} s">{txt}</text>')
    b.append(f'<text x="{W-20}" y="{bottom+50}" class="m s" text-anchor="end">on 13,000 clips, 795 scenes, 2,768 markers; log scale</text>')
    label = ("Duplicate clips, time on 13,000 clips, 795 scenes, 2,768 markers, log scale. "
             "Clips against clips: first time ~15 minutes, during Update search index; after that ~7 s. "
             "Clips against clips, scenes and markers: first time 78 s; after that ~9 s. "
             "Scenes against scenes: first time ~2 minutes; after that ~16 s.")
    svg("performance-duplicates.svg", W, bottom + 66, label, b)

duplicates()
