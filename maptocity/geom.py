"""2D geometry helpers (pure Python)."""
import math


def signed_area(ring):
    a = 0.0
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
        a += x1 * y2 - x2 * y1
    return a * 0.5


def centroid(ring):
    a = signed_area(ring)
    if abs(a) < 1e-9:
        n = len(ring)
        return (sum(p[0] for p in ring) / n, sum(p[1] for p in ring) / n)
    cx = cy = 0.0
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
        f = x1 * y2 - x2 * y1
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    return (cx / (6 * a), cy / (6 * a))


def point_in_ring(x, y, ring):
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-300) + xi:
            inside = not inside
        j = i
    return inside


def ring_bbox(ring):
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def clean_ring(ring, eps=0.05):
    """Remove closing duplicate, near-duplicate and collinear points."""
    pts = [p for p in ring]
    if len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) < 1e-9 and abs(pts[0][1] - pts[-1][1]) < 1e-9:
        pts.pop()
    out = []
    for p in pts:
        if not out or (abs(p[0] - out[-1][0]) > eps or abs(p[1] - out[-1][1]) > eps):
            out.append(p)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) <= eps and abs(out[0][1] - out[-1][1]) <= eps:
        out.pop()
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            la = math.hypot(b[0] - a[0], b[1] - a[1])
            lc = math.hypot(c[0] - b[0], c[1] - b[1])
            if abs(cross) < 0.002 * la * lc + 1e-9:
                out.pop(i)
                changed = True
                break
    return out


def clip_ring(ring, rect):
    """Sutherland-Hodgman clip of a polygon against an axis aligned rect."""
    xmin, ymin, xmax, ymax = rect

    def clip(pts, inside, inter):
        res = []
        n = len(pts)
        for i in range(n):
            cur, prev = pts[i], pts[i - 1]
            ci, pi = inside(cur), inside(prev)
            if ci:
                if not pi:
                    res.append(inter(prev, cur))
                res.append(cur)
            elif pi:
                res.append(inter(prev, cur))
        return res

    def ix(a, b, x):
        t = (x - a[0]) / (b[0] - a[0])
        return (x, a[1] + t * (b[1] - a[1]))

    def iy(a, b, y):
        t = (y - a[1]) / (b[1] - a[1])
        return (a[0] + t * (b[0] - a[0]), y)

    pts = list(ring)
    for inside, inter in (
        (lambda p: p[0] >= xmin, lambda a, b: ix(a, b, xmin)),
        (lambda p: p[0] <= xmax, lambda a, b: ix(a, b, xmax)),
        (lambda p: p[1] >= ymin, lambda a, b: iy(a, b, ymin)),
        (lambda p: p[1] <= ymax, lambda a, b: iy(a, b, ymax)),
    ):
        if not pts:
            break
        pts = clip(pts, inside, inter)
    return pts


def ring_inside_rect(ring, rect):
    xmin, ymin, xmax, ymax = rect
    return all(xmin <= p[0] <= xmax and ymin <= p[1] <= ymax for p in ring)


# ---------------------------------------------------------------- polylines
# Polylines are lists of (x, y, d) where d is distance along the original way.

def with_distance(pts):
    out = []
    d = 0.0
    prev = None
    for p in pts:
        if prev is not None:
            seg = math.hypot(p[0] - prev[0], p[1] - prev[1])
            if seg < 0.01:
                continue
            d += seg
        out.append((p[0], p[1], d))
        prev = p
    return out


def slice_polyline(pl, d0, d1):
    """Return the part of a distance-annotated polyline between d0 and d1."""
    if d1 <= d0 or not pl:
        return []
    out = []
    for i in range(len(pl) - 1):
        a, b = pl[i], pl[i + 1]
        if b[2] < d0 or a[2] > d1:
            continue
        L = b[2] - a[2]

        def lerp(d):
            t = 0.0 if L <= 0 else (d - a[2]) / L
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, d)
        start = lerp(max(d0, a[2]))
        end = lerp(min(d1, b[2]))
        if not out:
            out.append(start)
        elif abs(out[-1][2] - start[2]) > 1e-6:
            out.append(start)
        out.append(end)
    dedup = []
    for p in out:
        if not dedup or p[2] - dedup[-1][2] > 0.01:
            dedup.append(p)
    return dedup if len(dedup) >= 2 else []


def clip_polyline(pl, rect):
    """Clip a distance-annotated polyline to rect. Returns a list of runs."""
    xmin, ymin, xmax, ymax = rect
    runs = []
    cur = []
    for i in range(len(pl) - 1):
        a, b = pl[i], pl[i + 1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        t0, t1 = 0.0, 1.0
        ok = True
        for p, q in ((-dx, a[0] - xmin), (dx, xmax - a[0]), (-dy, a[1] - ymin), (dy, ymax - a[1])):
            if abs(p) < 1e-12:
                if q < 0:
                    ok = False
                    break
            else:
                r = q / p
                if p < 0:
                    if r > t1:
                        ok = False
                        break
                    t0 = max(t0, r)
                else:
                    if r < t0:
                        ok = False
                        break
                    t1 = min(t1, r)
        if not ok:
            if len(cur) >= 2:
                runs.append(cur)
            cur = []
            continue
        pa = (a[0] + dx * t0, a[1] + dy * t0, a[2] + (b[2] - a[2]) * t0)
        pb = (a[0] + dx * t1, a[1] + dy * t1, a[2] + (b[2] - a[2]) * t1)
        if cur and abs(cur[-1][2] - pa[2]) > 1e-6:
            if len(cur) >= 2:
                runs.append(cur)
            cur = []
        if not cur:
            cur.append(pa)
        cur.append(pb)
        if t1 < 1.0:
            if len(cur) >= 2:
                runs.append(cur)
            cur = []
    if len(cur) >= 2:
        runs.append(cur)
    return runs


def densify(pl, maxlen):
    if not pl:
        return pl
    out = [pl[0]]
    for i in range(1, len(pl)):
        a, b = pl[i - 1], pl[i]
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        n = int(L / maxlen)
        for k in range(1, n + 1):
            t = k / (n + 1)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t))
        out.append(b)
    return out


def polyline_normals(pl):
    """Per-vertex left normals with miter scale."""
    n = len(pl)
    seg = []
    for i in range(n - 1):
        dx, dy = pl[i + 1][0] - pl[i][0], pl[i + 1][1] - pl[i][1]
        L = math.hypot(dx, dy) or 1.0
        seg.append((-dy / L, dx / L))
    res = []
    for i in range(n):
        if i == 0:
            nx, ny = seg[0]
            s = 1.0
        elif i == n - 1:
            nx, ny = seg[-1]
            s = 1.0
        else:
            ax, ay = seg[i - 1]
            bx, by = seg[i]
            nx, ny = ax + bx, ay + by
            L = math.hypot(nx, ny)
            if L < 1e-6:
                nx, ny = bx, by
                s = 1.0
            else:
                nx, ny = nx / L, ny / L
                s = 1.0 / max(0.35, nx * ax + ny * ay)
        res.append((nx * s, ny * s))
    return res


def tangent_at(pl, d):
    for i in range(len(pl) - 1):
        if pl[i][2] <= d <= pl[i + 1][2] or i == len(pl) - 2:
            dx, dy = pl[i + 1][0] - pl[i][0], pl[i + 1][1] - pl[i][1]
            L = math.hypot(dx, dy) or 1.0
            return dx / L, dy / L
    return 1.0, 0.0


def point_at(pl, d):
    for i in range(len(pl) - 1):
        a, b = pl[i], pl[i + 1]
        if a[2] <= d <= b[2]:
            L = b[2] - a[2]
            t = 0.0 if L <= 0 else (d - a[2]) / L
            return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
    p = pl[-1] if d > pl[-1][2] else pl[0]
    return p[0], p[1]


def subtract_intervals(total, cuts):
    """[0,total] minus a list of (a,b) intervals -> list of (a,b)."""
    cuts = sorted((max(0.0, a), min(total, b)) for a, b in cuts if b > 0 and a < total)
    res = []
    cur = 0.0
    for a, b in cuts:
        if a > cur:
            res.append((cur, a))
        cur = max(cur, b)
    if cur < total:
        res.append((cur, total))
    return [(a, b) for a, b in res if b - a > 0.3]


# ---------------------------------------------------------------- triangulation

def earclip(ring):
    """Simple ear clipping (no holes). Returns list of index triples."""
    n = len(ring)
    if n < 3:
        return []
    idx = list(range(n))
    if signed_area(ring) < 0:
        idx.reverse()
    tris = []

    def is_ear(i0, i1, i2, poly):
        a, b, c = ring[i0], ring[i1], ring[i2]
        if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) <= 1e-12:
            return False
        for j in poly:
            if j in (i0, i1, i2):
                continue
            p = ring[j]
            d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
            d2 = (c[0] - b[0]) * (p[1] - b[1]) - (c[1] - b[1]) * (p[0] - b[0])
            d3 = (a[0] - c[0]) * (p[1] - c[1]) - (a[1] - c[1]) * (p[0] - c[0])
            if d1 >= 0 and d2 >= 0 and d3 >= 0:
                return False
        return True

    guard = 0
    while len(idx) > 3 and guard < n * n:
        guard += 1
        m = len(idx)
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            if is_ear(i0, i1, i2, idx):
                tris.append((i0, i1, i2))
                idx.pop(k)
                break
        else:
            break
    if len(idx) == 3:
        tris.append(tuple(idx))
    elif len(idx) > 3:  # degenerate: fan the rest
        for k in range(1, len(idx) - 1):
            tris.append((idx[0], idx[k], idx[k + 1]))
    return tris


def py_triangulate(outer, holes):
    """Fallback triangulator: ignores holes. Returns list of xy triangles."""
    return [(outer[a], outer[b], outer[c]) for a, b, c in earclip(outer)]
