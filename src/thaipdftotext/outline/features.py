"""Pure-Python stdlib Stage 0 tofu gate, Stage 1 calibration, and 557-dim Hybrid feature extractor."""

from __future__ import annotations

import math
from typing import Any

_BASE_CONSONANTS = frozenset("กขคงจชดตถทนบผพฟมยรลวศสหอฮ")
_sumprod = getattr(math, "sumprod", None)


def _dot(a: list[float], b: list[float]) -> float:
    if _sumprod is not None:
        return float(_sumprod(a, b))
    return sum(x * y for x, y in zip(a, b))


def _contour_bbox(contour: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in contour]
    ys = [p[1] for p in contour]
    return min(xs), min(ys), max(xs), max(ys)


def _contour_signed_area(contour: list[tuple[float, float]]) -> float:
    area = 0.0
    for i in range(len(contour) - 1):
        x0, y0 = contour[i]
        x1, y1 = contour[i + 1]
        area += x0 * y1 - x1 * y0
    return 0.5 * area


def _is_axis_aligned_rect(contour: list[tuple[float, float]], tol: float = 0.015) -> bool:
    """Return True if contour is a 4-corner axis-aligned rectangle (possibly with collinear midpoints)."""
    if len(contour) < 4:
        return False
    x0, y0, x1, y1 = _contour_bbox(contour)
    w = x1 - x0
    h = y1 - y0
    if w <= 1e-6 or h <= 1e-6:
        return False
    for i in range(len(contour) - 1):
        ax, ay = contour[i]
        bx, by = contour[i + 1]
        dx = abs(bx - ax)
        dy = abs(by - ay)
        if math.hypot(dx, dy) < 1e-7:
            continue
        if dx > tol * w and dy > tol * h:
            return False
        on_x = abs(ax - x0) <= tol * w or abs(ax - x1) <= tol * w
        on_y = abs(ay - y0) <= tol * h or abs(ay - y1) <= tol * h
        if not (on_x or on_y):
            return False
    area = abs(_contour_signed_area(contour))
    return abs(area - w * h) <= 0.04 * (w * h)


def is_tofu_box(rec: dict[str, Any]) -> bool:
    """Deterministic Stage 0 gate for missing-glyph tofu boxes (.notdef / U+F71B).

    Matches:
    - Solid single-contour axis-aligned rectangle near baseline (y_min <= 0.15, h >= 0.35, w >= 0.15).
    - Hollow two-contour concentric axis-aligned rectangles near baseline (.notdef / Wingdings box).
    """
    contours = rec["contours"]
    nc = len(contours)
    x0, y0, x1, y1 = rec["bbox"]
    w = x1 - x0
    h = y1 - y0
    if h < 0.35 or w < 0.15 or y0 > 0.15:
        return False
    aspect = w / h if h > 0 else 0.0
    if not (0.22 <= aspect <= 1.6):
        return False
    if nc == 1:
        return _is_axis_aligned_rect(contours[0])
    if nc == 2:
        if not (_is_axis_aligned_rect(contours[0]) and _is_axis_aligned_rect(contours[1])):
            return False
        b0 = _contour_bbox(contours[0])
        b1 = _contour_bbox(contours[1])
        c0_in_c1 = b1[0] < b0[0] and b1[1] < b0[1] and b1[2] > b0[2] and b1[3] > b0[3]
        c1_in_c0 = b0[0] < b1[0] and b0[1] < b1[1] and b0[2] > b1[2] and b0[3] > b1[3]
        return c0_in_c1 or c1_in_c0
    return False


def _transform_contours(
    contours: list[list[tuple[float, float]]],
    slant_k: float = 0.0,
) -> list[list[tuple[float, float]]]:
    if abs(slant_k) < 1e-6:
        return contours
    return [[(x - slant_k * y, y) for x, y in c] for c in contours]


def count_nested_holes(contours: list[list[tuple[float, float]]]) -> int:
    """Fast bbox-based approximation of nested inner contours (loops/holes)."""
    if len(contours) <= 1:
        return 0
    bboxes = [_contour_bbox(c) for c in contours]
    holes = 0
    for i, bi in enumerate(bboxes):
        for j, bj in enumerate(bboxes):
            if i != j and bj[0] < bi[0] and bj[1] < bi[1] and bj[2] > bi[2] and bj[3] > bi[3]:
                holes += 1
                break
    return holes


def estimate_font_slant(recs: list[dict[str, Any]]) -> float:
    """Estimate italic shear k (dx/dy for near-vertical strokes) from a font's glyphs.

    Returns median dx/dy over steep segments (|dy| >= 0.04 upm, |dx/dy| <= 0.45).
    Upright fonts return 0.0; italic fonts typically return ~0.18..0.30.
    """
    slopes: list[tuple[float, float]] = []
    for rec in recs:
        _x0, y0, _x1, y1 = rec["bbox"]
        if (y1 - y0) < 0.30:
            continue
        for c in rec["contours"]:
            for i in range(len(c) - 1):
                ax, ay = c[i]
                bx, by = c[i + 1]
                dy = by - ay
                dx = bx - ax
                if abs(dy) < 0.04:
                    continue
                if dy < 0:
                    dx, dy = -dx, -dy
                slope = dx / dy
                if -0.45 <= slope <= 0.45:
                    slopes.append((slope, dy))
    if len(slopes) < 15:
        return 0.0
    slopes.sort(key=lambda t: t[0])
    total_w = sum(w for _, w in slopes)
    acc = 0.0
    med = 0.0
    for s, w in slopes:
        acc += w
        if acc >= 0.5 * total_w:
            med = s
            break
    return 0.0 if abs(med) < 0.055 else med


def estimate_font_vertical_metrics(recs: list[dict[str, Any]]) -> tuple[float, float]:
    """Estimate (baseline_y, cap_height) from clean Thai base consonants or unlabeled fallback."""
    y_mins: list[float] = []
    y_maxs: list[float] = []
    for rec in recs:
        if rec.get("char") in _BASE_CONSONANTS:
            _, y0, _, y1 = rec["bbox"]
            y_mins.append(y0)
            y_maxs.append(y1)
    if len(y_mins) < 5:
        for rec in recs:
            if not rec.get("adv_zero"):
                _, y0, _, y1 = rec["bbox"]
                if (y1 - y0) > 0.35 and y0 < 0.35:
                    y_mins.append(y0)
                    y_maxs.append(y1)
    if len(y_mins) < 3:
        for rec in recs:
            _, y0, _, y1 = rec["bbox"]
            if (y1 - y0) > 0.35 and y0 < 0.35:
                y_mins.append(y0)
                y_maxs.append(y1)
    if len(y_mins) < 3:
        return 0.0, 0.50
    y_mins.sort()
    y_maxs.sort()
    base = y_mins[len(y_mins) // 2]
    cap = y_maxs[len(y_maxs) // 2]
    return base, max(cap - base, 0.25)


def is_geom_combining(rec: dict[str, Any], y_base: float, y_cap: float) -> bool:
    """Detect above/below Thai combining marks purely from calibrated bbox."""
    _, y0, _, y1 = rec["bbox"]
    denom = max(y_cap, 0.2)
    rel_y0 = (y0 - y_base) / denom
    rel_y1 = (y1 - y_base) / denom
    return rel_y0 > 0.72 or rel_y1 < 0.12


def l2_norm(v: list[float]) -> list[float]:
    """Return L2-normalized copy of vector v."""
    n = math.sqrt(_dot(v, v)) + 1e-8
    inv = 1.0 / n
    return [x * inv for x in v]


def extract_vector_hog(
    rec: dict[str, Any],
    *,
    grid: int = 6,
    n_bins: int = 8,
    slant_k: float = 0.0,
    y_base: float = 0.0,
    y_cap: float = 0.50,
    use_rel_y: bool = False,
    metric_weight: float = 0.45,
) -> list[float]:
    """Analytical Vector-HOG + normalized typographic/topological metrics (301 dims by default).

    Uses unsigned orientations [0, pi) so output is strictly invariant to CCW contour reversal.
    """
    contours = _transform_contours(rec["contours"], slant_k)
    xs = [p[0] for c in contours for p in c]
    ys = [p[1] for c in contours for p in c]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    w = max(x1 - x0, 1e-6)
    h = max(y1 - y0, 1e-6)

    hog = [0.0] * (grid * grid * n_bins)
    inv_w = 1.0 / w
    inv_h = 1.0 / h
    pi = math.pi
    bin_scale = n_bins / pi

    for c in contours:
        for i in range(len(c) - 1):
            ax, ay = c[i]
            bx, by = c[i + 1]
            nx0 = (ax - x0) * inv_w
            ny0 = (ay - y0) * inv_h
            nx1 = (bx - x0) * inv_w
            ny1 = (by - y0) * inv_h
            dx = nx1 - nx0
            dy = ny1 - ny0
            seg_len = math.hypot(dx, dy)
            if seg_len < 1e-7:
                continue
            ang = math.atan2(dy, dx)
            if ang < 0.0:
                ang += pi
            if ang >= pi:
                ang -= pi
            fb = ang * bin_scale
            b0 = int(fb) % n_bins
            b1 = (b0 + 1) % n_bins
            wb1 = fb - int(fb)
            wb0 = 1.0 - wb1

            n_sub = max(1, int(seg_len * grid * 2.5) + 1)
            sub_len = seg_len / n_sub
            for s in range(n_sub):
                t = (s + 0.5) / n_sub
                px = nx0 + dx * t
                py = ny0 + dy * t
                fx = px * grid - 0.5
                fy = py * grid - 0.5
                ix0 = math.floor(fx)
                iy0 = math.floor(fy)
                wx1 = fx - ix0
                wy1 = fy - iy0
                wx0 = 1.0 - wx1
                wy0 = 1.0 - wy1
                for ix, wx in ((ix0, wx0), (ix0 + 1, wx1)):
                    if 0 <= ix < grid and wx > 0.0:
                        for iy, wy in ((iy0, wy0), (iy0 + 1, wy1)):
                            if 0 <= iy < grid and wy > 0.0:
                                base_idx = (iy * grid + ix) * n_bins
                                wxy = sub_len * wx * wy
                                hog[base_idx + b0] += wxy * wb0
                                hog[base_idx + b1] += wxy * wb1

    hog_norm = math.sqrt(sum(v * v for v in hog)) + 1e-8
    inv_hn = 1.0 / hog_norm
    feat = [v * inv_hn for v in hog]

    ox0, oy0, ox1, oy1 = rec["bbox"]
    ow = max(ox1 - ox0, 1e-6)
    oh = max(oy1 - oy0, 1e-6)
    if use_rel_y:
        ymin_m = (oy0 - y_base) / y_cap
        ymax_m = (oy1 - y_base) / y_cap
        h_m = oh / y_cap
        w_m = ow / y_cap
    else:
        ymin_m = oy0
        ymax_m = oy1
        h_m = oh
        w_m = ow
    ymid_m = 0.5 * (ymin_m + ymax_m)
    log_asp = math.log(max(ow / oh, 0.05)) * 0.5
    adv_zero = 1.0 if rec["adv_zero"] else 0.0
    adv_m = min(rec["adv_norm"], 1.5)
    nc = rec["nc"]
    holes = count_nested_holes(rec["contours"])

    metrics = [
        ymin_m,
        ymax_m,
        ymid_m,
        w_m,
        h_m,
        log_asp,
        adv_zero,
        adv_m,
        min(nc, 5) / 5.0,
        1.0 if nc == 1 else 0.0,
        1.0 if nc == 2 else 0.0,
        1.0 if nc >= 3 else 0.0,
        min(holes, 3) / 3.0,
    ]
    m_norm = math.sqrt(sum(v * v for v in metrics)) + 1e-8
    ms = metric_weight / m_norm
    feat.extend(v * ms for v in metrics)

    tot_norm = math.sqrt(sum(v * v for v in feat)) + 1e-8
    inv_tn = 1.0 / tot_norm
    return [v * inv_tn for v in feat]


def blur_grid(grid: list[float], size: int, passes: int = 1) -> list[float]:
    """Separable [1, 2, 1]/4 Gaussian blur in pure Python."""
    cur = grid
    for _ in range(passes):
        tmp = [0.0] * (size * size)
        for r in range(size):
            off = r * size
            for c in range(size):
                v = 2.0 * cur[off + c]
                if c > 0:
                    v += cur[off + c - 1]
                if c + 1 < size:
                    v += cur[off + c + 1]
                tmp[off + c] = 0.25 * v
        nxt = [0.0] * (size * size)
        for r in range(size):
            off = r * size
            for c in range(size):
                v = 2.0 * tmp[off + c]
                if r > 0:
                    v += tmp[off - size + c]
                if r + 1 < size:
                    v += tmp[off + size + c]
                nxt[off + c] = 0.25 * v
        cur = nxt
    return cur


def rasterize_bitmap(
    rec: dict[str, Any],
    *,
    size: int = 16,
    pad: float = 0.08,
    blur_passes: int = 1,
    slant_k: float = 0.0,
    keep_aspect: bool = False,
) -> list[float]:
    """Pure-Python exact even-odd scanline polygon rasterizer -> size*size float list."""
    contours = _transform_contours(rec["contours"], slant_k)
    xs = [p[0] for c in contours for p in c]
    ys = [p[1] for c in contours for p in c]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    w = max(x1 - x0, 1e-6)
    h = max(y1 - y0, 1e-6)

    if keep_aspect:
        s = max(w, h)
        cx = 0.5 * (x0 + x1)
        cy = 0.5 * (y0 + y1)
        x0, x1 = cx - 0.5 * s, cx + 0.5 * s
        y0, y1 = cy - 0.5 * s, cy + 0.5 * s
        w = h = s

    x0 -= w * pad
    x1 += w * pad
    y0 -= h * pad
    y1 += h * pad
    inv_w = size / (x1 - x0)
    inv_h = size / (y1 - y0)

    segs: list[tuple[float, float, float, float]] = []
    for c in contours:
        for i in range(len(c) - 1):
            ax = (c[i][0] - x0) * inv_w
            ay = (c[i][1] - y0) * inv_h
            bx = (c[i + 1][0] - x0) * inv_w
            by = (c[i + 1][1] - y0) * inv_h
            if ay == by:
                continue
            if ay > by:
                ax, ay, bx, by = bx, by, ax, ay
            segs.append((ay, by, ax, (bx - ax) / (by - ay)))

    grid = [0.0] * (size * size)
    for row in range(size):
        row_off = row * size
        for sub_y in (0.25, 0.75):
            y = row + sub_y
            xs_hit: list[float] = []
            for ay, by, ax, inv_slope in segs:
                if ay <= y < by:
                    xs_hit.append(ax + (y - ay) * inv_slope)
            if len(xs_hit) < 2:
                continue
            xs_hit.sort()
            for k in range(0, len(xs_hit) - 1, 2):
                xa = xs_hit[k]
                xb = xs_hit[k + 1]
                c_start = max(0, math.floor(xa))
                c_end = min(size - 1, math.floor(xb))
                for col in range(c_start, c_end + 1):
                    cov = min(xb, col + 1.0) - max(xa, float(col))
                    if cov > 0.0:
                        grid[row_off + col] += 0.5 * cov

    if blur_passes > 0:
        grid = blur_grid(grid, size, passes=blur_passes)
    return grid


def extract_raster_feature(
    rec: dict[str, Any],
    *,
    size: int = 16,
    blur_passes: int = 1,
    slant_k: float = 0.0,
    metric_weight: float = 0.40,
) -> list[float]:
    """L2-normalized blurred scanline bitmap + typographic metrics."""
    bmp = rasterize_bitmap(rec, size=size, blur_passes=blur_passes, slant_k=slant_k)
    bn = math.sqrt(sum(v * v for v in bmp)) + 1e-8
    feat = [v / bn for v in bmp]

    ox0, oy0, ox1, oy1 = rec["bbox"]
    ow = max(ox1 - ox0, 1e-6)
    oh = max(oy1 - oy0, 1e-6)
    metrics = [
        oy0,
        oy1,
        0.5 * (oy0 + oy1),
        ow,
        oh,
        math.log(max(ow / oh, 0.05)) * 0.5,
        1.0 if rec["adv_zero"] else 0.0,
        min(rec["adv_norm"], 1.5),
        min(rec["nc"], 5) / 5.0,
    ]
    mn = math.sqrt(sum(v * v for v in metrics)) + 1e-8
    ms = metric_weight / mn
    feat.extend(v * ms for v in metrics)

    tn = math.sqrt(sum(v * v for v in feat)) + 1e-8
    return [v / tn for v in feat]


def extract_calibrated_hybrid(
    rec: dict[str, Any],
    *,
    slant_k: float = 0.0,
    y_base: float = 0.0,
    y_cap: float = 0.50,
    use_rel_y: bool = True,
    use_raster: bool = True,
) -> list[float]:
    """Extract 557-dim calibrated Vector-HOG (301) + blurred 16x16 raster (256) feature vector."""
    vhog = extract_vector_hog(
        rec,
        slant_k=slant_k,
        y_base=y_base,
        y_cap=y_cap,
        use_rel_y=use_rel_y,
        metric_weight=0.52 if use_rel_y else 0.45,
    )
    if not use_raster:
        return vhog
    rast = extract_raster_feature(rec, size=16, blur_passes=1, slant_k=slant_k, metric_weight=0.0)
    bmp = rast[:256]
    bn = math.sqrt(_dot(bmp, bmp)) + 1e-8
    bmp = [x * (0.72 / bn) for x in bmp]
    return l2_norm(vhog + bmp)
