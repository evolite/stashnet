"""The "Tried and left out" chart on the Optimizations page: what StashNet does now (in colour) against what was tried.
Run: python3 tools/charts/speed-tried.py docs"""
import os, sys
OUT = sys.argv[1]
BG, INK, MUTED, GRID, DIM = "#110F1A", "#ECE8F7", "#A39CBD", "#322C4A", "#4A4363"
S1 = "#9887ef"
FONT = "font-family:Sora,-apple-system,'Segoe UI',Roboto,Arial,sans-serif"

GROUPS = [  # title, unit, rows (label, value, value text, note, is it what StashNet does)
    ("Fewer text reads per video", "studio named right, of 66 videos", [
        ("Now", 39, "39", "3.0 reads", True),
        ("Skip frames if the average is empty", 39, "39", "2.4 reads, less text", False),
        ("Average, then frames side by side", 37, "37", "1.4 reads", False),
        ("Frames side by side", 26, "26", "1 read", False)]),
    ("Several pictures per ML call", "ms per picture, GPU", [
        ("One at a time (now)", 9.3, "9.3 ms", "", True),
        ("Batches of 8", 7.3, "7.3 ms", "2 min model build per size", False)]),
]


def chart():
    W, L, R, bh, gap = 760, 290, 230, 20, 10
    pw = W - L - R
    y, b, said = 20, [], []
    for title, unit, rows in GROUPS:
        b.append(f'<text x="20" y="{y + 14}" class="b">{title}</text><text x="{W - 20}" y="{y + 14}" class="m s" text-anchor="end">{unit}</text>')
        y += 30
        top = max(v for _, v, *_ in rows)
        for label, v, vt, note, now in rows:
            w = max(pw * v / top, 4)
            b.append(f'<text x="{L - 12}" y="{y + 15}" text-anchor="end" class="s{" b" if now else " m"}">{label}</text>')
            b.append(f'<path d="M{L} {y} H{L + w - 4} a4 4 0 0 1 4 4 V{y + bh - 4} a4 4 0 0 1 -4 4 H{L} Z" fill="{S1 if now else DIM}"/>')
            b.append(f'<text x="{L + w + 8}" y="{y + 15}" class="s b">{vt}</text>')
            if note:
                b.append(f'<text x="{L + w + 20 + 7.5 * len(vt)}" y="{y + 15}" class="s m">{note}</text>')
            y += bh + gap
        y += 16
        said.append(f"{title}, {unit}: " + "; ".join(f"{l} {vt}{', ' + n if n else ''}" for l, _, vt, n, _ in rows))
    H = y
    label = ". ".join(said) + "."
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{label}">',
         f'<style>text{{{FONT};fill:{INK};font-size:14px}} .m{{fill:{MUTED}}} .s{{font-size:13px}} .b{{font-weight:700}}</style>',
         f'<rect width="{W}" height="{H}" rx="10" fill="{BG}"/>'] + b + ['</svg>']
    open(os.path.join(OUT, "speed-tried.svg"), "w").write("\n".join(s) + "\n")
    print(label)


chart()
