"""Model download size per feature on the requirements page: horizontal bars from 0 GB, values printed.
Run: python3 tools/charts/requirements-models.py docs"""
import os, sys
OUT = sys.argv[1]
BG, INK, MUTED, GRID, DIM = "#110F1A", "#ECE8F7", "#A39CBD", "#322C4A", "#4A4363"
S1, S2, S3 = "#9887ef", "#e76624", "#00a888"   # validated together (dark, on BG, all pairs)
FONT = "font-family:Sora,-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
CROP = 30  # the section heading names each chart, so the title row inside it is dropped

def svg(name, w, h, label, body):
    body = [x for x in body if 'class="t"' not in x]
    h -= CROP
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {CROP} {w} {h}" width="{w}" height="{h}" role="img" aria-label="{label}">',
         f'<style>text{{{FONT};fill:{INK};font-size:14px}} .m{{fill:{MUTED}}} .s{{font-size:13px}} .b{{font-weight:700}} .t{{font-size:15px;font-weight:700}}</style>',
         f'<rect y="{CROP}" width="{w}" height="{h}" rx="10" fill="{BG}"/>'] + body + ['</svg>']
    open(os.path.join(OUT, name), "w").write("\n".join(s) + "\n")

def models():
    rows = [("Performers", "buffalo_l", 0.6, "0.6 GB", S1),
            ("Visual search", "ViT-B-16-SigLIP-384__webli", 1.8, "1.8 GB", S3),
            ("Text reading", "PP-OCRv5_mobile", 0.02, "21 MB", S2)]
    W, L, R, top, bh, rh = 760, 230, 110, 40, 24, 64
    pw = W - L - R
    MAX = 2.0
    X = lambda v: L + pw * v / MAX
    bottom = top + (len(rows) - 1) * rh + bh
    H = bottom + 60
    b = []
    for v in (0, 0.5, 1.0, 1.5, 2.0):
        b.append(f'<line x1="{X(v)}" y1="{top-8}" x2="{X(v)}" y2="{bottom+8}" stroke="{GRID}"/>'
                 f'<text x="{X(v)}" y="{bottom+26}" class="m s" text-anchor="middle">{v:g} GB</text>')
    for i, (name, model_id, gb, value, col) in enumerate(rows):
        y = top + i * rh
        b.append(f'<text x="{L-14}" y="{y+10}" text-anchor="end" class="b">{name}</text>')
        b.append(f'<text x="{L-14}" y="{y+27}" text-anchor="end" class="m s">{model_id}</text>')
        w = max(X(gb) - L, 4)
        b.append(f'<path d="M{L} {y} H{L+w-4} a4 4 0 0 1 4 4 V{y+bh-4} a4 4 0 0 1 -4 4 H{L} Z" fill="{col}"/>')
        b.append(f'<text x="{L+w+8}" y="{y+17}" class="s">{value}</text>')
    b.append(f'<text x="{W-20}" y="{H-8}" class="m s" text-anchor="end">downloaded by the ML server on first use</text>')
    svg("requirements-models.svg", W, H, "Model download size by feature, GB from 0 to 2: performers, buffalo_l, 0.6 GB; visual search, ViT-B-16-SigLIP-384__webli, 1.8 GB; text reading, PP-OCRv5_mobile, 21 MB.", b)

models()
