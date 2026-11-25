"""Server-side SVG charts (no JavaScript library, works offline, every label HTML-escaped)."""
from __future__ import annotations

import html

from markupsafe import Markup

NAVY, ROYAL, TEAL, AMBER, SLATE, INK = "#0b2545", "#1e4fd6", "#0f9a8e", "#d99a06", "#5b6b82", "#1b2a41"


def _e(s):
    return html.escape(str(s), quote=True)


def _wrap(svg: str, title: str, w: int, h: int) -> Markup:
    return Markup(f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="{_e(title)}" '
                  f'xmlns="http://www.w3.org/2000/svg"><title>{_e(title)}</title>{svg}</svg>')


def empty_chart(message: str) -> Markup:
    return Markup(f'<p class="empty-note">{_e(message)}</p>')


def hbar(items, title, fmt="{:.0f}", color=TEAL, ref=None, ref_label="", width=640, max_value=None):
    """items: [(label, value)]. Optional vertical reference line (e.g. lift = 1)."""
    items = [(l, v) for l, v in items if v is not None]
    if not items:
        return empty_chart("No data to chart yet.")
    bh, gap, left, right, top = 22, 10, 160, 70, 34
    mx = max_value or max(max(v for _, v in items), ref or 0) or 1
    h = top + len(items) * (bh + gap) + 14
    plot = width - left - right
    out = [f'<text x="0" y="16" class="ct">{_e(title)}</text>']
    for i, (lab, v) in enumerate(items):
        y = top + i * (bh + gap)
        bw = max(1.5, plot * float(v) / mx)
        out.append(f'<text x="{left - 8}" y="{y + 15}" text-anchor="end" class="cl">{_e(lab)}</text>'
                   f'<rect x="{left}" y="{y}" width="{bw:.1f}" height="{bh}" rx="3" fill="{color}"><title>{_e(lab)}: {_e(fmt.format(v))}</title></rect>'
                   f'<text x="{left + bw + 6}" y="{y + 15}" class="cv">{_e(fmt.format(v))}</text>')
    if ref is not None:
        x = left + plot * ref / mx
        out.append(f'<line x1="{x:.1f}" y1="{top - 6}" x2="{x:.1f}" y2="{h - 10}" stroke="{AMBER}" stroke-width="2" stroke-dasharray="5 4"/>'
                   f'<text x="{x + 4:.1f}" y="{top - 10}" class="cl" fill="{AMBER}">{_e(ref_label)}</text>')
    return _wrap("".join(out), title, width, h)


def grouped_hbar(labels, series: dict, title, width=640):
    """series: {name: [values 0..1]} drawn as percentages; colours cycle."""
    if not labels:
        return empty_chart("No data to chart yet.")
    colours = [ROYAL, TEAL, AMBER, SLATE]
    bh, gap, left, right, top = 14, 14, 160, 60, 40
    n = len(series)
    h = top + len(labels) * (n * (bh + 3) + gap) + 10
    plot = width - left - right
    out = [f'<text x="0" y="16" class="ct">{_e(title)}</text>']
    lx = left
    for si, name in enumerate(series):
        out.append(f'<rect x="{lx}" y="22" width="10" height="10" fill="{colours[si % 4]}"/>'
                   f'<text x="{lx + 14}" y="31" class="cl">{_e(name)}</text>')
        lx += 130
    for i, lab in enumerate(labels):
        y0 = top + i * (n * (bh + 3) + gap)
        out.append(f'<text x="{left - 8}" y="{y0 + bh}" text-anchor="end" class="cl">{_e(lab)}</text>')
        for si, (name, vals) in enumerate(series.items()):
            v = vals[i]
            if v is None:
                continue
            y = y0 + si * (bh + 3)
            bw = max(1.5, plot * float(v))
            out.append(f'<rect x="{left}" y="{y}" width="{bw:.1f}" height="{bh}" rx="2" fill="{colours[si % 4]}"><title>{_e(name)}: {100 * v:.0f}%</title></rect>'
                       f'<text x="{left + bw + 5}" y="{y + 11}" class="cv">{100 * v:.0f}%</text>')
    return _wrap("".join(out), title, width, h)


def line_chart(xs, ys, title, highlight=None, width=300, height=170, color=ROYAL):
    pts = [(x, y) for x, y in zip(xs, ys) if y is not None]
    if len(pts) < 2:
        return empty_chart("Not enough points.")
    l, r, t, b = 42, 12, 28, 28
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    yr = (y1 - y0) or 1
    sx = lambda x: l + (width - l - r) * (x - x0) / ((x1 - x0) or 1)           # noqa: E731
    sy = lambda y: height - b - (height - t - b) * (y - y0) / yr                # noqa: E731
    path = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for i, (x, y) in enumerate(pts))
    out = [f'<text x="0" y="14" class="ct">{_e(title)}</text>',
           f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2"/>']
    for x, y in pts:
        sel = highlight is not None and x == highlight
        out.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="{5 if sel else 3}" fill="{AMBER if sel else color}"><title>k={x}: {y:.3g}</title></circle>'
                   f'<text x="{sx(x):.1f}" y="{height - 10}" text-anchor="middle" class="cl">{x}</text>')
    out.append(f'<text x="{l - 4}" y="{sy(y1) + 4:.1f}" text-anchor="end" class="cl">{y1:.2g}</text>'
               f'<text x="{l - 4}" y="{sy(y0) + 4:.1f}" text-anchor="end" class="cl">{y0:.2g}</text>')
    return _wrap("".join(out), title, width, height)


def flow(edges, title, baseline=None, width=640):
    """Pathway diagram: earlier modules left, later modules right.
    edges: [{from,to,learners,confidence}]; ribbon width = learners; teal if completion >= baseline."""
    if not edges:
        return empty_chart("No sequence has enough historical learners to draw a pathway.")
    lefts = sorted({e["from"] for e in edges})
    rights = sorted({e["to"] for e in edges})
    nh, gap, top = 30, 14, 36
    rows = max(len(lefts), len(rights))
    h = top + rows * (nh + gap) + 20
    xl, xr, nw = 20, width - 120, 100
    ly = {m: top + i * (nh + gap) for i, m in enumerate(lefts)}
    ry = {m: top + i * (nh + gap) for i, m in enumerate(rights)}
    mx = max(e["learners"] for e in edges) or 1
    out = [f'<text x="0" y="16" class="ct">{_e(title)}</text>',
           f'<text x="{xl}" y="30" class="cl">Earlier module</text><text x="{xr}" y="30" class="cl">Later module</text>']
    for e in edges:
        w = 2 + 20 * e["learners"] / mx
        y1, y2 = ly[e["from"]] + nh / 2, ry[e["to"]] + nh / 2
        c = e.get("confidence")
        col = TEAL if (c is not None and baseline is not None and c >= baseline) else AMBER
        mid = (xl + nw + xr) / 2
        out.append(f'<path d="M{xl + nw},{y1:.1f} C{mid:.1f},{y1:.1f} {mid:.1f},{y2:.1f} {xr},{y2:.1f}" fill="none" '
                   f'stroke="{col}" stroke-opacity="0.6" stroke-width="{w:.1f}"><title>{_e(e["from"])} to {_e(e["to"])}: '
                   f'{e["learners"]} learners, completion {("n/a" if c is None else f"{100 * c:.0f}%")}</title></path>')
    for m, y in ly.items():
        out.append(f'<rect x="{xl}" y="{y}" width="{nw}" height="{nh}" rx="6" fill="{NAVY}"/><text x="{xl + nw / 2}" y="{y + 20}" text-anchor="middle" class="cn">{_e(m)}</text>')
    for m, y in ry.items():
        out.append(f'<rect x="{xr}" y="{y}" width="{nw}" height="{nh}" rx="6" fill="{ROYAL}"/><text x="{xr + nw / 2}" y="{y + 20}" text-anchor="middle" class="cn">{_e(m)}</text>')
    out.append(f'<rect x="{xl}" y="{h - 14}" width="10" height="10" fill="{TEAL}"/><text x="{xl + 14}" y="{h - 5}" class="cl">completion at or above average</text>'
               f'<rect x="{xl + 230}" y="{h - 14}" width="10" height="10" fill="{AMBER}"/><text x="{xl + 244}" y="{h - 5}" class="cl">below average</text>')
    return _wrap("".join(out), title, width, h + 4)
