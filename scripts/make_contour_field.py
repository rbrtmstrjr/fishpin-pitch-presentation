"""Draw the sea backdrop's depth contours: assets/pitch/contour-field.svg.

A seeded height map (soft hills and basins) is cut into evenly spaced levels with
marching squares, the way a nautical chart draws its depth contours. The field is
2880 x 1620 (1.5 slides each way) so every slide can show its own part of it
(deck.css positions it with the slide's --gx / --gy). Two files share the lines:
contour-field.svg in the brand line blue for navy slides, contour-field-light.svg
in brand blue for the light version; deck.css sets how strong they show.

Deterministic: the same seed always gives the same lines.
Run: python scripts/make_contour_field.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.setrecursionlimit(20000)               # rdp() recurses along long smooth lines

W, H = 2880, 1620          # field size in slide pixels
STEP = 6                   # grid spacing for marching squares
LEVELS = 12                # contour lines between the 3rd and 97th percentile (fewer = calmer)
SEED = 20261211            # the national pitch date
MIN_LEN = 60               # drop crumbs shorter than this (px)
TOLERANCE = 0.7            # Ramer-Douglas-Peucker simplification (px)
OUT = Path(__file__).resolve().parents[1] / "assets" / "pitch" / "contour-field.svg"              # on navy
OUT_LIGHT = OUT.with_name("contour-field-light.svg")                                             # on paper


def height_field() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(SEED)
    xs = np.arange(0, W + STEP, STEP, dtype=float)
    ys = np.arange(0, H + STEP, STEP, dtype=float)
    X, Y = np.meshgrid(xs, ys)
    z = 0.00012 * X - 0.00008 * Y                     # a gentle shelf, so lines also run, not only ring
    for _ in range(26):                               # hills and basins, some stretched and turned
        cx, cy = rng.uniform(-200, W + 200), rng.uniform(-200, H + 200)
        sx, sy = rng.uniform(150, 430), rng.uniform(150, 430)
        a = rng.uniform(0, np.pi)
        amp = rng.choice([-1, 1]) * rng.uniform(0.5, 1.2)
        dx, dy = X - cx, Y - cy
        u = dx * np.cos(a) + dy * np.sin(a)
        v = -dx * np.sin(a) + dy * np.cos(a)
        z += amp * np.exp(-(u * u / (2 * sx * sx) + v * v / (2 * sy * sy)))
    return xs, ys, z


def marching_squares(z: np.ndarray, level: float) -> list[tuple[tuple, tuple]]:
    """Segments between cell-edge keys; each key is ('h'|'v', row, col) and maps to a point."""
    rows, cols = z.shape
    above = z > level
    segs = []
    for i in range(rows - 1):
        for j in range(cols - 1):
            tl, tr, br, bl = above[i, j], above[i, j + 1], above[i + 1, j + 1], above[i + 1, j]
            idx = (tl << 3) | (tr << 2) | (br << 1) | bl
            if idx in (0, 15):
                continue
            top, right, bottom, left = ("h", i, j), ("v", i, j + 1), ("h", i + 1, j), ("v", i, j)
            if idx in (5, 10):                        # saddle: the cell centre decides which corners join
                centre = z[i:i + 2, j:j + 2].mean() > level
                if idx == 10:                         # tl and br above
                    segs += [(top, right), (bottom, left)] if centre else [(top, left), (bottom, right)]
                else:                                 # tr and bl above
                    segs += [(top, left), (bottom, right)] if centre else [(top, right), (bottom, left)]
                continue
            edges = []
            if tl != tr: edges.append(top)
            if tr != br: edges.append(right)
            if br != bl: edges.append(bottom)
            if bl != tl: edges.append(left)
            segs.append((edges[0], edges[1]))
    return segs


def edge_point(key, z, xs, ys, level):
    kind, i, j = key
    if kind == "h":
        a, b = z[i, j], z[i, j + 1]
        t = (level - a) / (b - a)
        return xs[j] + t * STEP, ys[i]
    a, b = z[i, j], z[i + 1, j]
    t = (level - a) / (b - a)
    return xs[j], ys[i] + t * STEP


def chains(segs):
    """Join segments that share an edge key into polylines (open or closed)."""
    nbr: dict = {}
    for a, b in segs:
        nbr.setdefault(a, []).append(b)
        nbr.setdefault(b, []).append(a)
    seen = set()
    out = []
    ends = [k for k, v in nbr.items() if len(v) == 1]
    for start in ends + list(nbr):
        if start in seen:
            continue
        chain, prev, cur = [start], None, start
        seen.add(start)
        while True:
            nxt = [n for n in nbr[cur] if n != prev and n not in seen]
            if not nxt:
                if start in nbr[cur] and len(chain) > 2:
                    chain.append(start)               # closed ring
                break
            prev, cur = cur, nxt[0]
            seen.add(cur)
            chain.append(cur)
        out.append(chain)
    return out


def rdp(pts: np.ndarray, tol: float) -> np.ndarray:
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    ab = b - a
    n = np.hypot(*ab)
    d = np.abs(ab[0] * (pts[:, 1] - a[1]) - ab[1] * (pts[:, 0] - a[0])) / n if n else np.hypot(*(pts - a).T)
    k = int(np.argmax(d))
    if d[k] <= tol:
        return np.array([a, b])
    return np.vstack([rdp(pts[: k + 1], tol)[:-1], rdp(pts[k:], tol)])


def smooth_path(pts: np.ndarray) -> str:
    """Quadratic curves through the midpoints: no corners at the simplified vertices."""
    f = lambda p: f"{p[0]:.1f} {p[1]:.1f}"
    if len(pts) < 3:
        return "M" + f(pts[0]) + "L" + f(pts[-1])
    mids = (pts[:-1] + pts[1:]) / 2
    d = "M" + f(pts[0]) + "L" + f(mids[0])
    for k in range(1, len(pts) - 1):
        d += "Q" + f(pts[k]) + " " + f(mids[k])
    return d + "L" + f(pts[-1])


def main() -> None:
    xs, ys, z = height_field()
    levels = np.linspace(np.percentile(z, 3), np.percentile(z, 97), LEVELS)
    paths = []
    for level in levels:
        for chain in chains(marching_squares(z, level)):
            pts = np.array([edge_point(k, z, xs, ys, level) for k in chain])
            if np.hypot(*np.diff(pts, axis=0).T).sum() < MIN_LEN:
                continue
            paths.append(smooth_path(rdp(pts, TOLERANCE)))
    body = "".join(f'<path d="{d}"/>' for d in paths)
    # one file per theme (same lines): a background image loads over file://, where a CSS mask is blocked
    for out, colour in ((OUT, "#7DC3FF"), (OUT_LIGHT, "#147dff")):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
               f'<g fill="none" stroke="{colour}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
               + body + "</g></svg>\n")
        out.write_text(svg, encoding="utf-8")
        print(f"{out.name}: {len(paths)} lines, {len(svg) // 1024} KB")


if __name__ == "__main__":
    main()
