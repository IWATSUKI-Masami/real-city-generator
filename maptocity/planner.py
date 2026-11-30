"""City planner: turns OSM data + elevation into plain mesh/instance data.

Pure Python (no bpy) so it can run in a background thread and be tested
outside Blender. The Blender side only converts the result into objects.
"""
import math
import random

from . import geom as G
from .geo import Projector, region_of, is_left_hand_traffic
from .osm import iter_areas

QUALITY = {
    "DRAFT": dict(terrain_res=64, tree_cap=4000, tree_density=0.4, details=False, max_seg=30.0,
                  props=False, car_cap=600, lamp_step=45.0),
    "BALANCED": dict(terrain_res=128, tree_cap=20000, tree_density=1.0, details=True, max_seg=15.0,
                     props=True, car_cap=4000, lamp_step=32.0),
    "ULTRA": dict(terrain_res=256, tree_cap=80000, tree_density=2.0, details=True, max_seg=8.0,
                  props=True, car_cap=15000, lamp_step=25.0),
}

# highway class -> (default width, z priority offset, is_car_road)
ROAD_CLASSES = {
    "motorway": (14.0, 0.16, True), "trunk": (12.0, 0.15, True), "primary": (11.0, 0.14, True),
    "secondary": (9.5, 0.13, True), "tertiary": (8.0, 0.12, True),
    "motorway_link": (6.5, 0.11, True), "trunk_link": (6.5, 0.11, True), "primary_link": (6.5, 0.11, True),
    "secondary_link": (6.0, 0.11, True), "tertiary_link": (6.0, 0.11, True),
    "residential": (6.5, 0.10, True), "unclassified": (6.0, 0.10, True), "living_street": (5.0, 0.10, True),
    "road": (6.0, 0.10, True), "busway": (6.5, 0.10, True),
    "service": (4.0, 0.09, True), "track": (3.0, 0.07, False),
    "pedestrian": (5.0, 0.085, False), "footway": (2.0, 0.07, False), "path": (1.5, 0.07, False),
    "cycleway": (2.0, 0.07, False), "steps": (2.0, 0.07, False), "bridleway": (2.0, 0.07, False),
}
SIDEWALK_CLASSES = {"primary", "secondary", "tertiary", "residential", "unclassified", "living_street", "road"}
MAJOR_MARKING = {"motorway", "trunk", "primary", "secondary"}
MINOR_MARKING = {"tertiary", "residential", "unclassified", "road"}
FOOT_CLASSES = {"pedestrian", "footway", "path", "steps", "bridleway", "track"}

PALETTES = {
    "europe": dict(walls=[(0.86, 0.81, 0.72), (0.78, 0.71, 0.62), (0.91, 0.89, 0.83), (0.72, 0.58, 0.47),
                          (0.82, 0.80, 0.76), (0.66, 0.64, 0.60)],
                   pitched=[(0.48, 0.24, 0.17), (0.32, 0.31, 0.33), (0.55, 0.30, 0.20)],
                   flat=[(0.42, 0.42, 0.42), (0.50, 0.49, 0.47)], tower=[(0.48, 0.56, 0.62), (0.70, 0.72, 0.74)]),
    "mediterranean": dict(walls=[(0.94, 0.89, 0.78), (0.92, 0.84, 0.66), (0.88, 0.76, 0.60), (0.95, 0.93, 0.88),
                                 (0.86, 0.66, 0.52)],
                          pitched=[(0.70, 0.36, 0.22), (0.64, 0.32, 0.20)],
                          flat=[(0.80, 0.77, 0.70), (0.60, 0.58, 0.55)], tower=[(0.55, 0.62, 0.66)]),
    "north_america": dict(walls=[(0.55, 0.30, 0.22), (0.63, 0.39, 0.29), (0.76, 0.74, 0.70), (0.86, 0.83, 0.78),
                                 (0.48, 0.27, 0.21), (0.70, 0.66, 0.58)],
                          pitched=[(0.30, 0.30, 0.32), (0.40, 0.36, 0.33)],
                          flat=[(0.38, 0.38, 0.38), (0.48, 0.47, 0.45)],
                          tower=[(0.40, 0.50, 0.58), (0.55, 0.62, 0.66), (0.72, 0.73, 0.74)]),
    "japan": dict(walls=[(0.88, 0.88, 0.86), (0.80, 0.80, 0.78), (0.93, 0.91, 0.86), (0.72, 0.71, 0.69),
                         (0.84, 0.80, 0.72)],
                  pitched=[(0.28, 0.30, 0.33), (0.36, 0.36, 0.38)],
                  flat=[(0.55, 0.55, 0.54), (0.62, 0.62, 0.60)], tower=[(0.52, 0.60, 0.66), (0.75, 0.77, 0.78)]),
    "east_asia": dict(walls=[(0.85, 0.84, 0.80), (0.75, 0.74, 0.72), (0.90, 0.88, 0.82), (0.70, 0.66, 0.60)],
                      pitched=[(0.35, 0.35, 0.37), (0.55, 0.30, 0.22)],
                      flat=[(0.52, 0.52, 0.50)], tower=[(0.45, 0.55, 0.62), (0.70, 0.72, 0.74)]),
    "middle_east": dict(walls=[(0.90, 0.84, 0.70), (0.85, 0.76, 0.60), (0.95, 0.92, 0.84)],
                        pitched=[(0.60, 0.40, 0.28)], flat=[(0.82, 0.76, 0.64)], tower=[(0.55, 0.62, 0.66)]),
    "latin_america": dict(walls=[(0.93, 0.86, 0.70), (0.85, 0.55, 0.45), (0.60, 0.75, 0.78), (0.95, 0.93, 0.88),
                                 (0.88, 0.78, 0.50)],
                          pitched=[(0.66, 0.34, 0.22)], flat=[(0.62, 0.60, 0.56)], tower=[(0.55, 0.62, 0.66)]),
    "generic": dict(walls=[(0.82, 0.80, 0.75), (0.72, 0.68, 0.62), (0.88, 0.86, 0.82), (0.62, 0.45, 0.36)],
                    pitched=[(0.45, 0.28, 0.22), (0.33, 0.33, 0.35)], flat=[(0.45, 0.45, 0.45)],
                    tower=[(0.48, 0.56, 0.62)]),
}

CSS_COLORS = {
    "white": (0.95, 0.95, 0.95), "black": (0.08, 0.08, 0.08), "gray": (0.5, 0.5, 0.5), "grey": (0.5, 0.5, 0.5),
    "red": (0.65, 0.15, 0.12), "brown": (0.45, 0.28, 0.18), "yellow": (0.92, 0.82, 0.45),
    "beige": (0.90, 0.85, 0.72), "orange": (0.85, 0.50, 0.25), "blue": (0.30, 0.40, 0.60),
    "green": (0.35, 0.50, 0.35), "silver": (0.75, 0.75, 0.77), "tan": (0.82, 0.70, 0.55),
    "maroon": (0.45, 0.12, 0.12), "pink": (0.90, 0.70, 0.70), "cream": (0.95, 0.92, 0.80),
    "darkgray": (0.3, 0.3, 0.3), "darkgrey": (0.3, 0.3, 0.3), "lightgray": (0.8, 0.8, 0.8),
    "lightgrey": (0.8, 0.8, 0.8), "sandybrown": (0.85, 0.65, 0.45), "terracotta": (0.70, 0.36, 0.22),
}

GREEN_TAGS = {
    ("leisure", "park"): "Grass", ("leisure", "garden"): "Grass", ("leisure", "playground"): "Grass",
    ("leisure", "golf_course"): "Grass", ("leisure", "pitch"): "Pitch", ("leisure", "dog_park"): "Grass",
    ("leisure", "nature_reserve"): "Forest", ("leisure", "common"): "Grass",
    ("landuse", "grass"): "Grass", ("landuse", "meadow"): "Grass", ("landuse", "recreation_ground"): "Grass",
    ("landuse", "village_green"): "Grass", ("landuse", "cemetery"): "Grass", ("landuse", "allotments"): "Grass",
    ("landuse", "forest"): "Forest", ("landuse", "orchard"): "Grass", ("landuse", "vineyard"): "Grass",
    ("landuse", "farmland"): "Farmland", ("landuse", "flowerbed"): "Grass",
    ("natural", "wood"): "Forest", ("natural", "scrub"): "Forest", ("natural", "grassland"): "Grass",
    ("natural", "heath"): "Grass", ("natural", "beach"): "Sand", ("natural", "sand"): "Sand",
    ("natural", "bare_rock"): "Rock", ("amenity", "grave_yard"): "Grass",
}
TREE_FILL = {"Forest": 1.0 / 70.0, "Grass": 1.0 / 260.0}

CAR_ROAD_SET = {k for k, v in ROAD_CLASSES.items() if v[2]}


def parse_len(v):
    if not v:
        return None
    v = v.split(";")[0].strip().lower().replace(",", ".")
    try:
        if v.endswith("ft") or v.endswith("'"):
            return float(v.rstrip("ft' ")) * 0.3048
        return float(v.replace("m", "").strip())
    except ValueError:
        return None


def parse_color(v):
    if not v:
        return None
    v = v.strip().lower()
    if v.startswith("#") and len(v) in (4, 7):
        if len(v) == 4:
            v = "#" + "".join(c * 2 for c in v[1:])
        try:
            return tuple(int(v[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        except ValueError:
            return None
    return CSS_COLORS.get(v.replace(" ", "").replace("_", ""))


class MeshData:
    """Collects vertices/faces with per-face material, UVs and color attributes."""

    def __init__(self, name, materials, uv=False, attrs=()):
        self.name = name
        self.materials = list(materials)
        self.verts = []
        self.faces = []
        self.mats = []
        self.uvs = [] if uv else None
        self.attrs = {a: [] for a in attrs}

    def mat(self, name):
        return self.materials.index(name)

    def v(self, x, y, z):
        self.verts.append((x, y, z))
        return len(self.verts) - 1

    def face(self, idx, mat=0, uv=None, **attrs):
        if len(idx) < 3 or len(set(idx)) < len(idx):
            return
        self.faces.append(tuple(idx))
        self.mats.append(mat)
        if self.uvs is not None:
            self.uvs.append(uv if uv else [(0.0, 0.0)] * len(idx))
        for k, lst in self.attrs.items():
            lst.append(attrs.get(k, (1.0, 1.0, 1.0, 1.0)))

    def box(self, cx, cy, z0, z1, sx, sy, ang, mat=0, **attrs):
        c, s = math.cos(ang), math.sin(ang)
        pts = []
        for dx, dy in ((-sx, -sy), (sx, -sy), (sx, sy), (-sx, sy)):
            pts.append((cx + dx * 0.5 * c - dy * 0.5 * s, cy + dx * 0.5 * s + dy * 0.5 * c))
        self.prism(pts, z0, z1, mat, **attrs)

    def prism(self, pts, z0, z1, mat=0, top=True, **attrs):
        n = len(pts)
        b = [self.v(p[0], p[1], z0) for p in pts]
        t = [self.v(p[0], p[1], z1) for p in pts]
        for i in range(n):
            j = (i + 1) % n
            self.face([b[i], b[j], t[j], t[i]], mat, **attrs)
        if top:
            self.face(t, mat, **attrs)

    @property
    def empty(self):
        return not self.faces


class Scatter:
    def __init__(self, kind):
        self.kind = kind
        self.co = []
        self.rot = []
        self.scale = []
        self.variant = []

    def add(self, x, y, z, rot=0.0, scale=1.0, variant=0):
        self.co.append((x, y, z))
        self.rot.append(rot)
        self.scale.append(scale)
        self.variant.append(variant)

    def __len__(self):
        return len(self.co)

    def cap(self, n, rng):
        if len(self.co) <= n:
            return
        idx = sorted(rng.sample(range(len(self.co)), n))
        self.co = [self.co[i] for i in idx]
        self.rot = [self.rot[i] for i in idx]
        self.scale = [self.scale[i] for i in idx]
        self.variant = [self.variant[i] for i in idx]


class Terrain:
    def __init__(self, proj, rect, sampler, res, flat=False):
        self.rect = rect
        xmin, ymin, xmax, ymax = rect
        self.nx = res
        self.ny = max(2, int(round(res * (ymax - ymin) / max(1.0, xmax - xmin))))
        self.dx = (xmax - xmin) / self.nx
        self.dy = (ymax - ymin) / self.ny
        self.cell = max(self.dx, self.dy)
        raw = []
        for j in range(self.ny + 1):
            row = []
            y = ymin + j * self.dy
            for i in range(self.nx + 1):
                x = xmin + i * self.dx
                if flat:
                    row.append(0.0)
                else:
                    lat, lon = proj.to_latlon(x, y)
                    row.append(sampler.sample(lat, lon))
            raw.append(row)
        if not flat:
            raw = self.clean_dsm(raw, max(1, int(math.ceil(35.0 / self.cell))))
        self.raw_min = min(min(r) for r in raw)
        self.raw_max = max(max(r) for r in raw)
        self.base = self.raw_min
        self.h = [[v - self.base for v in r] for r in raw]
        self.flat = flat

    @staticmethod
    def clean_dsm(g, r):
        """Grey-scale opening (min then max filter) + blur.

        Elevation tiles in cities often include buildings/trees (surface model);
        opening removes bumps narrower than ~2r cells and keeps hills.
        """
        def filt(grid, fn, r):
            ny, nx = len(grid), len(grid[0])
            tmp = [[fn(row[max(0, i - r):i + r + 1]) for i in range(nx)] for row in grid]
            out = [[0.0] * nx for _ in range(ny)]
            for i in range(nx):
                col = [tmp[j][i] for j in range(ny)]
                for j in range(ny):
                    out[j][i] = fn(col[max(0, j - r):j + r + 1])
            return out

        def blur(grid, r):
            return filt(grid, lambda s: sum(s) / len(s), r)
        return blur(filt(filt(g, min, r), max, r), max(1, r // 2))

    def sea_z(self):
        return -self.base

    def H(self, x, y):
        xmin, ymin = self.rect[0], self.rect[1]
        fx = min(max((x - xmin) / self.dx, 0.0), self.nx - 1e-6)
        fy = min(max((y - ymin) / self.dy, 0.0), self.ny - 1e-6)
        i, j = int(fx), int(fy)
        ax, ay = fx - i, fy - j
        h = self.h
        # match the mesh triangulation (quad split along i,j -> i+1,j+1)
        if ax >= ay:
            return h[j][i] + (h[j][i + 1] - h[j][i]) * ax + (h[j + 1][i + 1] - h[j][i + 1]) * ay
        return h[j][i] + (h[j + 1][i + 1] - h[j + 1][i]) * ax + (h[j + 1][i] - h[j][i]) * ay


class Plan:
    def __init__(self):
        self.meshes = {}
        self.scatters = {}
        self.meta = {}


class CityPlanner:
    def __init__(self, osm, bbox, sampler, options, triangulate=G.py_triangulate, log=print,
                 progress=None, cancel=None, seed=1):
        self.d = osm
        self.bbox = bbox
        s, w, n, e = bbox
        self.lat0, self.lon0 = (s + n) * 0.5, (w + e) * 0.5
        self.proj = Projector(self.lat0, self.lon0)
        x0, y0 = self.proj.to_xy(s, w)
        x1, y1 = self.proj.to_xy(n, e)
        self.rect = (x0, y0, x1, y1)
        self.sampler = sampler
        self.opt = options
        self.q = QUALITY[options.get("quality", "BALANCED")]
        self.tri = triangulate
        self.log = log
        self.progress = progress or (lambda f, msg=None: None)
        self.cancel = cancel or (lambda: False)
        self.rng = random.Random(seed)
        self.region = region_of(self.lat0, self.lon0)
        self.palette = PALETTES[self.region]
        self.left_traffic = is_left_hand_traffic(self.lat0, self.lon0)
        self._xy = {}
        self.building_hash = {}
        self.building_rings = []

    # ------------------------------------------------------------ helpers
    def xy(self, nid):
        p = self._xy.get(nid)
        if p is None:
            ll = self.d.nodes.get(nid)
            if ll is None:
                return None
            p = self.proj.to_xy(ll[0], ll[1])
            self._xy[nid] = p
        return p

    def ring_xy(self, nids):
        pts = [self.xy(n) for n in nids]
        if any(p is None for p in pts):
            pts = [p for p in pts if p is not None]
        return pts

    def check(self):
        if self.cancel():
            raise RuntimeError("Cancelled")

    def drape_polygon(self, md, outers, inners, z_off, mat, flat_z=None):
        """Triangulate polygon(s), subdivide to terrain cell size and drape."""
        cell = self.terrain.cell * 1.2
        vmap = {}

        def vid(x, y):
            k = (round(x * 50), round(y * 50))
            i = vmap.get(k)
            if i is None:
                z = flat_z if flat_z is not None else self.terrain.H(x, y) + z_off
                i = md.v(x, y, z)
                vmap[k] = i
            return i

        def emit(a, b, c, depth):
            la = (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
            lb = (b[0] - c[0]) ** 2 + (b[1] - c[1]) ** 2
            lc = (c[0] - a[0]) ** 2 + (c[1] - a[1]) ** 2
            if flat_z is None and depth < 7 and max(la, lb, lc) > cell * cell:
                ab = ((a[0] + b[0]) * .5, (a[1] + b[1]) * .5)
                bc = ((b[0] + c[0]) * .5, (b[1] + c[1]) * .5)
                ca = ((c[0] + a[0]) * .5, (c[1] + a[1]) * .5)
                emit(a, ab, ca, depth + 1)
                emit(ab, b, bc, depth + 1)
                emit(ca, bc, c, depth + 1)
                emit(ab, bc, ca, depth + 1)
                return
            # ensure CCW (up-facing)
            if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) < 0:
                b, c = c, b
            md.face([vid(*a), vid(*b), vid(*c)], mat, uv=[(a[0] / 4, a[1] / 4), (b[0] / 4, b[1] / 4),
                                                         (c[0] / 4, c[1] / 4)] if md.uvs is not None else None)

        for outer in outers:
            holes = [h for h in inners if h and G.point_in_ring(h[0][0], h[0][1], outer)]
            for a, b, c in self.tri(outer, holes):
                emit(a, b, c, 0)

    def clipped_area(self, outers_n, inners_n):
        """Project and clip rings of node ids. Returns (outers, inners) in xy."""
        outs, ins = [], []
        for r in outers_n:
            pts = G.clean_ring(self.ring_xy(r))
            if len(pts) < 3:
                continue
            if not G.ring_inside_rect(pts, self.rect):
                pts = G.clean_ring(G.clip_ring(pts, self.rect))
            if len(pts) >= 3 and abs(G.signed_area(pts)) > 1.0:
                if G.signed_area(pts) < 0:
                    pts.reverse()
                outs.append(pts)
        for r in inners_n:
            pts = G.clean_ring(self.ring_xy(r))
            if len(pts) >= 3 and G.ring_inside_rect(pts, self.rect):
                if G.signed_area(pts) > 0:
                    pts.reverse()
                ins.append(pts)
        return outs, ins

    # ------------------------------------------------------------ main
    def run(self):
        plan = Plan()
        self.plan = plan
        o = self.opt
        self.progress(0.30, "Building terrain")
        self.terrain = Terrain(self.proj, self.rect, self.sampler, self.q["terrain_res"],
                               flat=not o.get("terrain", True))
        self.has_coast = any(t.get("natural") == "coastline" for _, t in self.d.ways.values())
        self.sea = False
        if self.has_coast and not self.terrain.flat:
            below = sum(1 for r in self.terrain.h for v in r if v + self.terrain.base < -1.0)
            total = (self.terrain.nx + 1) * (self.terrain.ny + 1)
            self.sea = below > total * 0.01
        elif self.has_coast:
            self.sea = False

        self.areas = list(iter_areas(self.d))
        self.check()
        self.make_terrain(plan)
        self.check()
        if o.get("buildings", True):
            self.progress(0.40, "Planning buildings")
            self.make_buildings(plan)
        self.check()
        self.trees = Scatter("trees")
        self.props = {k: Scatter(k) for k in ("lamps", "signals", "benches", "hydrants", "cars")}
        self.progress(0.60, "Planning streets")
        self.make_areas(plan)
        self.check()
        if o.get("roads", True):
            self.make_roads(plan)
        self.check()
        if o.get("railways", True):
            self.make_railways(plan)
        if o.get("water", True):
            self.make_waterways(plan)
        self.check()
        self.progress(0.80, "Placing trees and props")
        if o.get("trees", True):
            self.make_trees()
            self.trees.cap(self.q["tree_cap"], self.rng)
            plan.scatters["trees"] = self.trees
        if o.get("props", True) and self.q["props"]:
            self.make_node_props()
            for k in ("lamps", "signals", "benches", "hydrants"):
                plan.scatters[k] = self.props[k]
        if o.get("cars", True):
            self.props["cars"].cap(self.q["car_cap"], self.rng)
            plan.scatters["cars"] = self.props["cars"]
        if o.get("surroundings", True):
            self.make_surroundings(plan)
        plan.meshes = {k: v for k, v in plan.meshes.items() if not v.empty}
        plan.scatters = {k: v for k, v in plan.scatters.items() if len(v)}
        xmin, ymin, xmax, ymax = self.rect
        plan.meta.update(dict(rect=self.rect, lat0=self.lat0, lon0=self.lon0, region=self.region,
                              sea=self.sea, sea_z=self.terrain.sea_z(), base_elevation=self.terrain.base,
                              max_h=self.terrain.raw_max - self.terrain.base,
                              left_traffic=self.left_traffic))
        plan.meta["ground_center"] = self.terrain.H((xmin + xmax) / 2, (ymin + ymax) / 2)
        return plan

    # ------------------------------------------------------------ terrain
    def make_terrain(self, plan):
        t = self.terrain
        md = MeshData("Terrain", ["Ground"], uv=True)
        xmin, ymin = self.rect[0], self.rect[1]
        ids = []
        for j in range(t.ny + 1):
            row = []
            for i in range(t.nx + 1):
                row.append(md.v(xmin + i * t.dx, ymin + j * t.dy, t.h[j][i]))
            ids.append(row)
        for j in range(t.ny):
            for i in range(t.nx):
                a, b, c, d = ids[j][i], ids[j][i + 1], ids[j + 1][i + 1], ids[j + 1][i]
                uv = [(i * t.dx / 8, j * t.dy / 8), ((i + 1) * t.dx / 8, j * t.dy / 8),
                      ((i + 1) * t.dx / 8, (j + 1) * t.dy / 8), (i * t.dx / 8, (j + 1) * t.dy / 8)]
                md.face([a, b, c], 0, uv=[uv[0], uv[1], uv[2]])
                md.face([a, c, d], 0, uv=[uv[0], uv[2], uv[3]])
        plan.meshes["Terrain"] = md
        self.terrain_ids = ids

    def make_surroundings(self, plan):
        t = self.terrain
        xmin, ymin, xmax, ymax = self.rect
        far = 12000.0
        md = MeshData("Surroundings", ["Surround"], uv=True)
        border = []
        ids = self.terrain_ids
        for i in range(t.nx + 1):
            border.append((xmin + i * t.dx, ymin, t.h[0][i]))
        for j in range(1, t.ny + 1):
            border.append((xmax, ymin + j * t.dy, t.h[j][t.nx]))
        for i in range(t.nx - 1, -1, -1):
            border.append((xmin + i * t.dx, ymax, t.h[t.ny][i]))
        for j in range(t.ny - 1, 0, -1):
            border.append((xmin, ymin + j * t.dy, t.h[j][0]))
        cx, cy = (xmin + xmax) / 2, (ymin + ymax) / 2
        hx, hy = (xmax - xmin) / 2, (ymax - ymin) / 2
        inner, outer = [], []
        for x, y, z in border:
            inner.append(md.v(x, y, z - 0.02))
            sx = (x - cx) / hx
            sy = (y - cy) / hy
            k = (far + max(hx, hy)) / max(hx, hy)
            outer.append(md.v(cx + sx * hx * k, cy + sy * hy * k, z - 2.0))
        n = len(border)
        for i in range(n):
            j = (i + 1) % n
            md.face([inner[i], outer[i], outer[j], inner[j]], 0)
        plan.meshes["Surroundings"] = md
        if self.sea:
            sea = MeshData("Sea", ["Water"], uv=True)
            z = self.terrain.sea_z()
            e = far + max(hx, hy)
            q = [sea.v(cx - e, cy - e, z), sea.v(cx + e, cy - e, z), sea.v(cx + e, cy + e, z),
                 sea.v(cx - e, cy + e, z)]
            sea.face(q, 0, uv=[(0, 0), (e / 10, 0), (e / 10, e / 10), (0, e / 10)])
            plan.meshes["Sea"] = sea

    # ------------------------------------------------------------ buildings
    def make_buildings(self, plan):
        rng = self.rng
        md = MeshData("Buildings", ["Wall", "Roof", "RoofDetail"], uv=True, attrs=("bcolor", "bdata"))
        parts, outlines = [], []
        for aid, tags, outers, inners in self.areas:
            if "building:part" in tags and tags.get("building:part") != "no":
                parts.append((aid, tags, outers, inners))
            elif "building" in tags and tags.get("building") not in ("no", "construction", "demolished"):
                outlines.append((aid, tags, outers, inners))
        # outlines that contain parts are represented by their parts
        cell = 40.0
        phash = {}
        for aid, tags, outers, inners in parts:
            r = self.ring_xy(outers[0])
            if len(r) < 3:
                continue
            c = G.centroid(r)
            phash.setdefault((int(c[0] // cell), int(c[1] // cell)), []).append(c)
        todo = []
        for item in outlines:
            r = self.ring_xy(item[2][0])
            if len(r) < 3:
                continue
            if phash:
                x0, y0, x1, y1 = G.ring_bbox(r)
                covered = False
                for gx in range(int(x0 // cell), int(x1 // cell) + 1):
                    for gy in range(int(y0 // cell), int(y1 // cell) + 1):
                        for c in phash.get((gx, gy), ()):
                            if G.point_in_ring(c[0], c[1], r):
                                covered = True
                                break
                if covered:
                    continue
            todo.append((item, False))
        todo.extend((p, True) for p in parts)
        xmin, ymin, xmax, ymax = self.rect
        count = 0
        for (aid, tags, outers, inners), is_part in todo:
            for oi, outer_n in enumerate(outers):
                ring = G.clean_ring(self.ring_xy(outer_n))
                if len(ring) < 3:
                    continue
                c = G.centroid(ring)
                if not (xmin <= c[0] <= xmax and ymin <= c[1] <= ymax):
                    continue
                if abs(G.signed_area(ring)) < 4.0:
                    continue
                if G.signed_area(ring) < 0:
                    ring.reverse()
                holes = []
                if oi == 0:
                    for h in inners:
                        hr = G.clean_ring(self.ring_xy(h))
                        if len(hr) >= 3:
                            if G.signed_area(hr) > 0:
                                hr.reverse()
                            holes.append(hr)
                self.add_building(md, aid, tags, ring, holes, rng, is_part)
                count += 1
                if count % 2000 == 0:
                    self.check()
                    self.progress(0.40 + 0.18 * min(1.0, count / max(1, len(todo))),
                                  "Planning buildings (%d)" % count)
        plan.meshes["Buildings"] = md
        self.log("Buildings: %d" % count)

    def _register_building(self, ring):
        idx = len(self.building_rings)
        self.building_rings.append(ring)
        x0, y0, x1, y1 = G.ring_bbox(ring)
        for gx in range(int(x0 // 30), int(x1 // 30) + 1):
            for gy in range(int(y0 // 30), int(y1 // 30) + 1):
                self.building_hash.setdefault((gx, gy), []).append(idx)

    def in_building(self, x, y):
        for idx in self.building_hash.get((int(x // 30), int(y // 30)), ()):
            if G.point_in_ring(x, y, self.building_rings[idx]):
                return True
        return False

    def add_building(self, md, aid, tags, ring, holes, rng, is_part):
        btype = tags.get("building") or tags.get("building:part") or "yes"
        levels = parse_len(tags.get("building:levels"))
        height = parse_len(tags.get("height")) or parse_len(tags.get("est_height"))
        min_h = parse_len(tags.get("min_height"))
        if min_h is None and tags.get("building:min_level"):
            ml = parse_len(tags.get("building:min_level"))
            min_h = ml * 3.2 if ml else None
        min_h = min_h or 0.0
        roof_shape = (tags.get("roof:shape") or "").lower()
        roof_h = parse_len(tags.get("roof:height"))
        roof_levels = parse_len(tags.get("roof:levels")) or 0.0
        area = abs(G.signed_area(ring))
        houseish = btype in ("house", "detached", "semidetached_house", "bungalow", "farm", "cabin",
                             "terrace", "hut", "shed", "garage", "barn", "church", "chapel", "temple")
        if height is None:
            if levels:
                height = levels * 3.2 + (roof_levels * 2.5)
            else:
                height = {
                    "house": 7.0, "detached": 7.0, "semidetached_house": 7.0, "terrace": 8.0, "bungalow": 4.5,
                    "garage": 3.0, "garages": 3.0, "shed": 2.6, "hut": 3.0, "roof": 4.0, "carport": 3.0,
                    "apartments": 15.0, "residential": 12.0, "commercial": 14.0, "office": 20.0,
                    "retail": 7.0, "industrial": 9.0, "warehouse": 9.0, "church": 16.0, "cathedral": 30.0,
                    "school": 10.0, "hospital": 18.0, "hotel": 20.0, "university": 14.0,
                }.get(btype)
                if height is None:
                    height = 5.0 + min(area, 1500) / 1500.0 * 8.0 + rng.random() * 4.0
        if btype == "roof" and min_h == 0.0:
            min_h = max(height - 0.6, 2.4)
        height = max(height, min_h + 1.0)
        if not roof_shape and houseish and area < 400 and self.region != "middle_east":
            roof_shape = rng.choice(("gabled", "gabled", "hipped"))
        pitched = roof_shape in ("gabled", "hipped", "pyramidal", "half-hipped", "gambrel", "mansard",
                                 "dome", "onion", "cone", "skillion", "round")
        if pitched and roof_h is None:
            x0, y0, x1, y1 = G.ring_bbox(ring)
            roof_h = min(min(x1 - x0, y1 - y0) * 0.45, 6.0, (height - min_h) * 0.5)
        roof_h = roof_h if pitched and roof_h else 0.0
        roof_h = min(roof_h, (height - min_h) * 0.7)
        pal = self.palette
        tower = height > 45 and area > 300
        wall = parse_color(tags.get("building:colour") or tags.get("colour"))
        if wall is None:
            wall = rng.choice(pal["tower"] if tower else pal["walls"])
            j = (rng.random() - 0.5) * 0.08
            wall = tuple(min(1.0, max(0.0, c + j)) for c in wall)
        roof_col = parse_color(tags.get("roof:colour"))
        if roof_col is None:
            roof_col = rng.choice(pal["pitched"] if pitched else pal["flat"])
        commercial = 1.0 if (btype in ("commercial", "retail", "office", "hotel", "mixed_use", "supermarket")
                             or (height > 9 and btype in ("yes", "apartments", "residential")
                                 and rng.random() < 0.45)) else 0.0
        bcolor = (wall[0], wall[1], wall[2], 1.0)
        bdata = (commercial, rng.random(), 1.0 if tower else 0.0, 0.0 if houseish else 1.0)
        rcolor = (roof_col[0], roof_col[1], roof_col[2], 1.0)

        H = self.terrain.H
        gz = min(H(p[0], p[1]) for p in ring)
        z0 = gz + min_h if min_h > 0 else gz - 1.5
        z_wall = gz + height - roof_h
        if not is_part and min_h == 0:
            self._register_building(ring)

        def walls(r):
            n = len(r)
            u = 0.0
            for i in range(n):
                a, b = r[i], r[(i + 1) % n]
                L = math.hypot(b[0] - a[0], b[1] - a[1])
                v0 = (z0 - gz) / 3.2
                v1 = (z_wall - gz) / 3.2
                q = [md.v(a[0], a[1], z0), md.v(b[0], b[1], z0), md.v(b[0], b[1], z_wall), md.v(a[0], a[1], z_wall)]
                u1 = u + L / 3.0
                md.face(q, 0, uv=[(u, v0), (u1, v0), (u1, v1), (u, v1)], bcolor=bcolor, bdata=bdata)
                u = u1

        walls(ring)
        for h in holes:
            walls(h)

        if roof_h > 0.2 and not holes and self.add_pitched_roof(md, ring, z_wall, roof_h, roof_shape,
                                                                bcolor, bdata, rcolor):
            return
        # flat roof
        for a, b, c in self.tri(ring, holes):
            if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) < 0:
                b, c = c, b
            md.face([md.v(a[0], a[1], z_wall), md.v(b[0], b[1], z_wall), md.v(c[0], c[1], z_wall)], 1,
                    uv=[(a[0] / 5, a[1] / 5), (b[0] / 5, b[1] / 5), (c[0] / 5, c[1] / 5)],
                    bcolor=rcolor, bdata=bdata)
        if self.q["details"] and self.opt.get("details", True) and height > 10 and area > 120:
            self.add_rooftop_props(md, ring, z_wall, area, height, rng, rcolor, bdata)

    def add_pitched_roof(self, md, ring, z, rh, shape, bcolor, bdata, rcolor):
        top = z + rh
        cx, cy = G.centroid(ring)
        if shape in ("gabled", "hipped", "half-hipped", "gambrel", "mansard", "skillion", "round") and len(ring) == 4:
            p = ring
            l01 = math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1])
            l12 = math.hypot(p[2][0] - p[1][0], p[2][1] - p[1][1])
            if l12 > l01:  # make p0-p1 a long side
                p = p[1:] + p[:1]
            m12 = ((p[1][0] + p[2][0]) / 2, (p[1][1] + p[2][1]) / 2)
            m30 = ((p[3][0] + p[0][0]) / 2, (p[3][1] + p[0][1]) / 2)
            r1, r0 = m12, m30
            if shape in ("hipped", "half-hipped", "mansard"):
                short = min(l01, l12)
                L = math.hypot(r1[0] - r0[0], r1[1] - r0[1]) or 1.0
                k = min(0.45, short * 0.5 / L)
                r0, r1 = (r0[0] + (r1[0] - r0[0]) * k, r0[1] + (r1[1] - r0[1]) * k), \
                         (r1[0] + (r0[0] - r1[0]) * k, r1[1] + (r0[1] - r1[1]) * k)
            P = [md.v(q[0], q[1], z) for q in p]
            R0 = md.v(r0[0], r0[1], top)
            R1 = md.v(r1[0], r1[1], top)
            roof_uv = [(0, 0), (1, 0), (1, 1), (0, 1)]
            md.face([P[0], P[1], R1, R0], 1, uv=roof_uv, bcolor=rcolor, bdata=bdata)
            md.face([P[2], P[3], R0, R1], 1, uv=roof_uv, bcolor=rcolor, bdata=bdata)
            if shape in ("hipped", "half-hipped", "mansard"):
                md.face([P[1], P[2], R1], 1, uv=[(0, 0), (1, 0), (.5, 1)], bcolor=rcolor, bdata=bdata)
                md.face([P[3], P[0], R0], 1, uv=[(0, 0), (1, 0), (.5, 1)], bcolor=rcolor, bdata=bdata)
            else:
                md.face([P[1], P[2], R1], 0, uv=[(0, 0), (1, 0), (.5, rh / 3.2)], bcolor=bcolor, bdata=bdata)
                md.face([P[3], P[0], R0], 0, uv=[(0, 0), (1, 0), (.5, rh / 3.2)], bcolor=bcolor, bdata=bdata)
            return True
        # pyramidal / dome / fallback for any polygon
        apex = md.v(cx, cy, top)
        n = len(ring)
        for i in range(n):
            a, b = ring[i], ring[(i + 1) % n]
            md.face([md.v(a[0], a[1], z), md.v(b[0], b[1], z), apex], 1,
                    uv=[(0, 0), (1, 0), (.5, 1)], bcolor=rcolor, bdata=bdata)
        return True

    def add_rooftop_props(self, md, ring, z, area, height, rng, rcolor, bdata):
        x0, y0, x1, y1 = G.ring_bbox(ring)
        n = 1 + int(min(area, 2000) / 400)
        grey = (0.55, 0.55, 0.56, 1.0)
        for _ in range(n):
            for _try in range(6):
                x = rng.uniform(x0, x1)
                y = rng.uniform(y0, y1)
                if G.point_in_ring(x, y, ring):
                    break
            else:
                continue
            if self.region == "north_america" and 15 < height < 80 and rng.random() < 0.25:
                # wooden water tank on legs
                pts = [(x + 1.6 * math.cos(a * math.pi / 4), y + 1.6 * math.sin(a * math.pi / 4)) for a in range(8)]
                for lx, ly in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    md.box(x + lx, y + ly, z, z + 2.2, 0.2, 0.2, 0, 2, bcolor=(0.2, 0.2, 0.2, 1), bdata=bdata)
                md.prism(pts, z + 2.2, z + 5.5, 2, bcolor=(0.45, 0.33, 0.22, 1), bdata=bdata)
                apex = md.v(x, y, z + 6.6)
                tv = [md.v(p[0], p[1], z + 5.5) for p in pts]
                for i in range(8):
                    md.face([tv[i], tv[(i + 1) % 8], apex], 2, bcolor=(0.3, 0.3, 0.3, 1), bdata=bdata)
            else:
                sx, sy = rng.uniform(1.5, 4.0), rng.uniform(1.2, 3.0)
                md.box(x, y, z, z + rng.uniform(0.8, 2.2), sx, sy, rng.random() * 0.2, 2, bcolor=grey, bdata=bdata)

    # ------------------------------------------------------------ areas
    def make_areas(self, plan):
        o = self.opt
        green = MeshData("Green", ["Grass", "Forest", "Pitch", "Sand", "Rock", "Farmland"], uv=True)
        water = MeshData("Water", ["Water"], uv=True)
        paved = MeshData("Paved", ["Parking", "Plaza"], uv=True)
        self.tree_zones = []
        self.parking_lots = []
        for aid, tags, outers_n, inners_n in self.areas:
            if "building" in tags or "building:part" in tags:
                continue
            kind = None
            if (tags.get("natural") == "water" or tags.get("waterway") in ("riverbank", "dock")
                    or tags.get("landuse") in ("reservoir", "basin") or "water" in tags and
                    tags.get("natural") in (None, "water")):
                kind = "water"
            elif tags.get("amenity") == "parking" and tags.get("parking") not in ("underground", "multi-storey"):
                kind = "parking"
            elif (tags.get("highway") in ("pedestrian", "footway") and tags.get("area") == "yes") \
                    or tags.get("place") == "square" or "area:highway" in tags \
                    or tags.get("man_made") == "pier":
                kind = "plaza"
            else:
                for k in ("leisure", "landuse", "natural", "amenity"):
                    g = GREEN_TAGS.get((k, tags.get(k)))
                    if g:
                        kind = g
                        break
            if not kind:
                continue
            outs, ins = self.clipped_area(outers_n, inners_n)
            if not outs:
                continue
            if kind == "water":
                if not o.get("water", True):
                    continue
                for r in outs:
                    z = min(self.terrain.H(p[0], p[1]) for p in r) + 0.15
                    self.drape_polygon(water, [r], ins, 0, 0, flat_z=z)
            elif kind in ("parking", "plaza"):
                if not o.get("roads", True):
                    continue
                self.drape_polygon(paved, outs, ins, 0.05 if kind == "parking" else 0.06,
                                   paved.mat("Parking" if kind == "parking" else "Plaza"))
                if kind == "parking":
                    for r in outs:
                        self.parking_lots.append((r, ins))
            else:
                if not o.get("green", True):
                    continue
                self.drape_polygon(green, outs, ins, 0.04, green.mat(kind))
                dens = TREE_FILL.get(kind)
                if dens and tags.get("leisure") not in ("pitch", "golf_course", "playground"):
                    needle = tags.get("leaf_type") == "needleleaved"
                    for r in outs:
                        self.tree_zones.append((r, ins, dens, needle))
        plan.meshes["Green"] = green
        plan.meshes["Water"] = water
        plan.meshes["Paved"] = paved
        if self.opt.get("cars", True):
            self.make_parking_cars()

    def make_parking_cars(self):
        rng = self.rng
        cars = self.props["cars"]
        for ring, holes in self.parking_lots:
            # principal axis from the longest edge
            best, ang = 0, 0.0
            for i in range(len(ring)):
                a, b = ring[i], ring[(i + 1) % len(ring)]
                L = math.hypot(b[0] - a[0], b[1] - a[1])
                if L > best:
                    best, ang = L, math.atan2(b[1] - a[1], b[0] - a[0])
            c, s = math.cos(ang), math.sin(ang)
            cx, cy = G.centroid(ring)
            loc = [((p[0] - cx) * c + (p[1] - cy) * s, -(p[0] - cx) * s + (p[1] - cy) * c) for p in ring]
            x0, y0, x1, y1 = G.ring_bbox(loc)
            row = 0
            v = y0 + 3.0
            while v < y1 - 2.5:
                if row % 3 != 2:  # every third row is an aisle
                    u = x0 + 1.6
                    while u < x1 - 1.3:
                        if rng.random() < 0.6 and G.point_in_ring(u, v, loc):
                            wx = cx + u * c - v * s
                            wy = cy + u * s + v * c
                            if not any(G.point_in_ring(wx, wy, h) for h in holes):
                                z = self.terrain.H(wx, wy) + 0.05
                                cars.add(wx, wy, z, ang + math.pi / 2 + (math.pi if rng.random() < .5 else 0),
                                         1.0, rng.randrange(4))
                        u += 2.6
                    v += 5.5
                else:
                    v += 6.5
                row += 1

    # ------------------------------------------------------------ roads
    def make_roads(self, plan):
        o = self.opt
        details = self.q["details"] and o.get("details", True)
        md = MeshData("Roads", ["Asphalt", "Sidewalk", "Path", "Marking", "MarkingYellow", "Curb", "Concrete"],
                      uv=True)
        M = {n: md.mat(n) for n in md.materials}
        H = self.terrain.H
        rng = self.rng
        maxseg = min(self.q["max_seg"], self.terrain.cell)
        yellow_center = self.region in ("north_america", "latin_america", "japan")
        drive_sign = 1.0 if self.left_traffic else -1.0  # side of the travel lane relative to left normal

        # node usage and junction radius
        car_ways = []
        node_use = {}
        node_half = {}
        for wid, (nds, tags) in self.d.ways.items():
            hw = tags.get("highway")
            if hw not in ROAD_CLASSES or tags.get("area") == "yes":
                continue
            if tags.get("tunnel") not in (None, "no", "building_passage") or tags.get("covered") == "yes":
                continue
            if hw in ("footway",) and tags.get("footway") in ("crossing",):
                continue
            w = self.road_width(hw, tags)
            car_ways.append((wid, nds, tags, hw, w))
            if ROAD_CLASSES[hw][2]:
                for n in set(nds):
                    node_use[n] = node_use.get(n, 0) + 1
                    node_half[n] = max(node_half.get(n, 0.0), w / 2)
            elif hw in FOOT_CLASSES and hw != "track":
                pass
        controlled = set()
        ctrl_pts = {}
        for nid, t in self.d.node_tags.items():
            if t.get("highway") in ("traffic_signals", "stop"):
                p = self.xy(nid)
                if p:
                    ctrl_pts.setdefault((int(p[0] // 25), int(p[1] // 25)), []).append(p)

        def near_ctrl(p):
            gx, gy = int(p[0] // 25), int(p[1] // 25)
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    for q in ctrl_pts.get((gx + i, gy + j), ()):
                        if (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 < 22 * 22:
                            return True
            return False

        lamp_nodes = sum(1 for t in self.d.node_tags.values() if t.get("highway") == "street_lamp")
        total_len = 0.0
        signal_done = set()
        flyover = (0.0, None)
        walk_best = (1e18, None)
        for idx, (wid, nds, tags, hw, w) in enumerate(car_ways):
            if idx % 500 == 0:
                self.check()
            pts = [self.xy(n) for n in nds]
            if any(p is None for p in pts):
                continue
            pl = G.with_distance(pts)
            if len(pl) < 2:
                continue
            # map node index -> distance (with_distance may drop duplicates)
            dists = []
            d = 0.0
            for i, p in enumerate(pts):
                if i:
                    d += math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1])
                dists.append(d)
            Ltot = pl[-1][2]
            width, zoff, is_car = ROAD_CLASSES[hw]
            width = w
            bridge = tags.get("bridge") not in (None, "no")
            layer = parse_len(tags.get("layer")) or (1.0 if bridge else 0.0)
            if bridge:
                za = H(pl[0][0], pl[0][1])
                zb = H(pl[-1][0], pl[-1][1])
                hump = min(5.0 * max(layer, 1.0), Ltot * 0.08)

                def zf(x, y, dd, za=za, zb=zb, L=Ltot, hump=hump, zoff=zoff):
                    t = dd / L if L else 0
                    return za + (zb - za) * t + hump * math.sin(math.pi * t) + zoff + 0.1
            else:
                def zf(x, y, dd, zoff=zoff):
                    return H(x, y) + zoff

            # junction cut intervals
            cuts = []
            junctions = []
            for i, n in enumerate(nds):
                if is_car and node_use.get(n, 0) >= 2 and (0 < i < len(nds) - 1 or node_use.get(n, 0) >= 2):
                    r = node_half.get(n, w / 2) + 2.6
                    cuts.append((dists[i] - r, dists[i] + r))
                    junctions.append((dists[i], r, n, i))
            mat = M["Asphalt"] if is_car else (M["Concrete"] if hw == "pedestrian" else M["Path"])
            self.emit_band(md, pl, 0.0, Ltot, -w / 2, w / 2, zf, mat, bridge=bridge, maxseg=maxseg)
            if is_car:
                total_len += Ltot
                if not bridge and Ltot > 30:
                    mx, my = G.point_at(pl, Ltot / 2)
                    cxr, cyr = (self.rect[0] + self.rect[2]) / 2, (self.rect[1] + self.rect[3]) / 2
                    dist = math.hypot(mx - cxr, my - cyr)
                    if dist < walk_best[0]:
                        tx, ty = G.tangent_at(pl, Ltot / 2)
                        walk_best = (dist, (mx, my, H(mx, my) + zoff, math.atan2(ty, tx)))
                if hw in ("motorway", "trunk", "primary", "secondary"):
                    # roads extend beyond the city; keep the camera path over the generated area
                    x0, y0, x1, y1 = self.rect
                    mg = 0.08 * min(x1 - x0, y1 - y0)
                    for run in G.clip_polyline(pl, (x0 + mg, y0 + mg, x1 - mg, y1 - mg)):
                        rl = sum(math.hypot(run[k + 1][0] - run[k][0], run[k + 1][1] - run[k][1])
                                 for k in range(len(run) - 1))
                        rank = rl * (1.0 if hw != "secondary" else 0.6)
                        if rank > flyover[0] and len(run) >= 2:
                            flyover = (rank, [(p[0], p[1]) for p in run])
            if not is_car:
                continue
            keep = G.subtract_intervals(Ltot, cuts)
            # sidewalks
            sw_tag = tags.get("sidewalk", "")
            has_sw = (hw in SIDEWALK_CLASSES and sw_tag not in ("no", "none", "separate")) or \
                     sw_tag in ("both", "left", "right", "yes")
            if has_sw and o.get("sidewalks", True):
                sides = []
                if sw_tag in ("left",):
                    sides = [1]
                elif sw_tag in ("right",):
                    sides = [-1]
                else:
                    sides = [1, -1]
                swz = lambda x, y, dd, zf=zf: zf(x, y, dd) + 0.15
                for a, b in keep:
                    for s in sides:
                        o1, o2 = (w / 2, w / 2 + 2.6) if s > 0 else (-w / 2 - 2.6, -w / 2)
                        self.emit_band(md, pl, a, b, o1, o2, swz, M["Sidewalk"], curb=(s, w / 2, zf), maxseg=maxseg,
                                       curb_mat=M["Curb"])
            # markings
            if details and o.get("markings", True) and w >= 5.0:
                oneway = tags.get("oneway") in ("yes", "1", "-1") or hw in ("motorway", "motorway_link")
                lanes = int(parse_len(tags.get("lanes")) or (2 if not oneway else 1))
                cz = lambda x, y, dd, zf=zf: zf(x, y, dd) + 0.012
                cm = M["MarkingYellow"] if yellow_center else M["Marking"]
                for a, b in keep:
                    a2, b2 = a + 1.0, b - 1.0
                    if b2 - a2 < 1.0:
                        continue
                    if not oneway and lanes >= 2:
                        if hw in MAJOR_MARKING:
                            self.emit_band(md, pl, a2, b2, -0.22, -0.08, cz, cm, maxseg=maxseg)
                            self.emit_band(md, pl, a2, b2, 0.08, 0.22, cz, cm, maxseg=maxseg)
                        elif hw in MINOR_MARKING:
                            self.emit_dashes(md, pl, a2, b2, -0.07, 0.07, cz, cm, 3.0, 6.0, maxseg)
                    lane_w = w / max(lanes, 1)
                    if lanes >= 3 or (oneway and lanes >= 2):
                        for k in range(1, lanes):
                            off = -w / 2 + k * lane_w
                            if not oneway and abs(off) < 0.5:
                                continue
                            self.emit_dashes(md, pl, a2, b2, off - 0.07, off + 0.07, cz, M["Marking"], 3.0, 9.0,
                                             maxseg)
                    if hw in ("motorway", "trunk", "primary"):
                        self.emit_band(md, pl, a2, b2, -w / 2 + 0.3, -w / 2 + 0.45, cz, M["Marking"], maxseg=maxseg)
                        self.emit_band(md, pl, a2, b2, w / 2 - 0.45, w / 2 - 0.3, cz, M["Marking"], maxseg=maxseg)
                # stop lines
                for dj, r, n, i in junctions:
                    if not (n in self.d.node_tags and self.d.node_tags[n].get("highway") in ("traffic_signals", "stop")
                            or near_ctrl(self.xy(n))):
                        continue
                    ow = tags.get("oneway")
                    for direction in (1, -1):
                        if ow in ("yes", "1") and direction == -1:
                            continue
                        if ow == "-1" and direction == 1:
                            continue
                        ds = dj - direction * (r - 0.5)
                        d0, d1 = (ds - 0.5, ds) if direction == 1 else (ds, ds + 0.5)
                        if d0 < 0 or d1 > Ltot:
                            continue
                        side = drive_sign * direction
                        if oneway:
                            o1, o2 = -w / 2, w / 2
                        else:
                            o1, o2 = (0.1, w / 2 - 0.2) if side > 0 else (-w / 2 + 0.2, -0.1)
                        self.emit_band(md, pl, d0, d1, o1, o2, cz, M["Marking"], maxseg=maxseg)
                # zebra crossings
                for i, n in enumerate(nds):
                    t = self.d.node_tags.get(n)
                    if not t or t.get("highway") != "crossing":
                        continue
                    if t.get("crossing") in ("unmarked", "no", "informal") or node_use.get(n, 0) >= 2:
                        continue
                    dc = dists[i]
                    k = -w / 2 + 0.4
                    while k + 0.5 < w / 2 - 0.3:
                        self.emit_band(md, pl, max(0, dc - 1.6), min(Ltot, dc + 1.6), k, k + 0.5, cz, M["Marking"],
                                       maxseg=maxseg)
                        k += 1.0
            # props along road
            if self.q["props"] and o.get("props", True):
                tx_side = w / 2 + (1.6 if has_sw else 0.7)
                if lamp_nodes < len(car_ways) * 0.3:
                    if hw not in ("service", "track") and not bridge:
                        step = self.q["lamp_step"]
                        flip = 1
                        for a, b in keep:
                            dd = a + step * 0.5
                            while dd < b:
                                self.place_side(self.props["lamps"], pl, dd, tx_side * flip, zf, facing_road=True,
                                                base_off=0.15 if has_sw else 0.0)
                                flip = -flip
                                dd += step
                for i, n in enumerate(nds):
                    t = self.d.node_tags.get(n)
                    if t and t.get("highway") == "traffic_signals" and n not in signal_done:
                        signal_done.add(n)
                        dc = dists[i]
                        for s in (1, -1):
                            self.place_side(self.props["signals"], pl, min(max(dc - s * 4, 0), Ltot),
                                            tx_side * s, zf, facing_road=True, base_off=0.15 if has_sw else 0.0)
            # parked cars
            if o.get("cars", True) and hw in ("residential", "tertiary", "unclassified", "secondary", "living_street") \
                    and not bridge and w >= 6.0:
                for a, b in keep:
                    for s in (1, -1):
                        dd = a + 3.0 + rng.random() * 3
                        while dd < b - 3.0:
                            if rng.random() < 0.42:
                                px, py = G.point_at(pl, dd)
                                tx, ty = G.tangent_at(pl, dd)
                                nx, ny = -ty, tx
                                off = s * (w / 2 - 1.15)
                                x, y = px + nx * off, py + ny * off
                                if self.rect[0] < x < self.rect[2] and self.rect[1] < y < self.rect[3]:
                                    ang = math.atan2(ty, tx)
                                    # cars face the travel direction of their lane
                                    if (s > 0) != self.left_traffic:
                                        ang += math.pi
                                    self.props["cars"].add(x, y, zf(x, y, dd) + 0.0, ang, 1.0, rng.randrange(4))
                            dd += 6.2
        plan.meshes["Roads"] = md
        self.plan.meta["flyover"] = flyover[1]
        self.plan.meta["walk"] = walk_best[1]
        self.plan.meta["road_km"] = total_len / 1000.0

    def road_width(self, hw, tags):
        w = parse_len(tags.get("width"))
        if w and 1.0 < w < 60:
            return w
        lanes = parse_len(tags.get("lanes"))
        base = ROAD_CLASSES[hw][0]
        if lanes and ROAD_CLASSES[hw][2]:
            return max(base * 0.6, min(lanes * 3.3, 40.0))
        return base

    def place_side(self, sc, pl, dd, off, zf, facing_road=True, base_off=0.0):
        px, py = G.point_at(pl, dd)
        tx, ty = G.tangent_at(pl, dd)
        nx, ny = -ty, tx
        x, y = px + nx * off, py + ny * off
        xmin, ymin, xmax, ymax = self.rect
        if not (xmin < x < xmax and ymin < y < ymax) or self.in_building(x, y):
            return
        # the asset's arm points along +X; make it point at the road
        ang = math.atan2(-ny, -nx) if off > 0 else math.atan2(ny, nx)
        sc.add(x, y, self.terrain.H(x, y) + base_off + (zf(px, py, dd) - self.terrain.H(px, py)) * 0.0, ang, 1.0, 0)

    def emit_band(self, md, pl, d0, d1, o1, o2, zf, mat, bridge=False, curb=None, maxseg=10.0, curb_mat=None):
        part = G.slice_polyline(pl, d0, d1)
        if len(part) < 2:
            return
        for run in G.clip_polyline(part, self.rect):
            run = G.densify(run, maxseg)
            if len(run) < 2:
                continue
            nrm = G.polyline_normals(run)
            A, B = [], []
            for (x, y, dd), (nx, ny) in zip(run, nrm):
                A.append(md.v(x + nx * o1, y + ny * o1, zf(x + nx * o1, y + ny * o1, dd)))
                B.append(md.v(x + nx * o2, y + ny * o2, zf(x + nx * o2, y + ny * o2, dd)))
            width = abs(o2 - o1)
            for i in range(len(run) - 1):
                v0 = run[i][2] / max(width, 1.0)
                v1 = run[i + 1][2] / max(width, 1.0)
                md.face([A[i], A[i + 1], B[i + 1], B[i]], mat, uv=[(0, v0), (0, v1), (1, v1), (1, v0)])
            if bridge:
                # deck underside and sides
                th = 1.0
                Ab = [md.v(md.verts[a][0], md.verts[a][1], md.verts[a][2] - th) for a in A]
                Bb = [md.v(md.verts[b][0], md.verts[b][1], md.verts[b][2] - th) for b in B]
                cm = md.mat("Concrete")
                for i in range(len(run) - 1):
                    md.face([Ab[i], Bb[i], Bb[i + 1], Ab[i + 1]], cm)
                    md.face([A[i], Ab[i], Ab[i + 1], A[i + 1]], cm)
                    md.face([B[i + 1], Bb[i + 1], Bb[i], B[i]], cm)
                # pillars
                L = run[-1][2] - run[0][2]
                k = run[0][2] + 12.0
                while k < run[-1][2] - 8.0 and L > 25:
                    px, py = G.point_at(run, k)
                    zt = zf(px, py, k) - th
                    zg = self.terrain.H(px, py) - 0.5
                    if zt - zg > 2.5:
                        tx, ty = G.tangent_at(run, k)
                        md.box(px, py, zg, zt, 1.2, abs(o2 - o1) * 0.6, math.atan2(ty, tx), cm)
                    k += 28.0
            if curb is not None:
                s, half, rz = curb
                inner = A if s > 0 else B   # edge touching the road
                road_off = half * s
                for i in range(len(run) - 1):
                    x0, y0, d_0 = run[i]
                    x1, y1, d_1 = run[i + 1]
                    nx0, ny0 = nrm[i]
                    nx1, ny1 = nrm[i + 1]
                    lo0 = md.v(x0 + nx0 * road_off, y0 + ny0 * road_off, rz(x0, y0, d_0) - 0.02)
                    lo1 = md.v(x1 + nx1 * road_off, y1 + ny1 * road_off, rz(x1, y1, d_1) - 0.02)
                    if s > 0:
                        md.face([lo0, lo1, inner[i + 1], inner[i]], curb_mat)
                    else:
                        md.face([lo1, lo0, inner[i], inner[i + 1]], curb_mat)

    def emit_dashes(self, md, pl, a, b, o1, o2, zf, mat, on, off, maxseg):
        d = a
        while d < b:
            self.emit_band(md, pl, d, min(d + on, b), o1, o2, zf, mat, maxseg=maxseg)
            d += on + off

    # ------------------------------------------------------------ rail & waterways
    def make_railways(self, plan):
        md = MeshData("Railways", ["Ballast", "Rail", "Sleeper", "Concrete"], uv=True)
        H = self.terrain.H
        maxseg = min(self.q["max_seg"], self.terrain.cell)
        for wid, (nds, tags) in self.d.ways.items():
            rw = tags.get("railway")
            if rw not in ("rail", "light_rail", "narrow_gauge", "tram", "subway", "monorail", "preserved"):
                continue
            if tags.get("tunnel") not in (None, "no") or (rw == "subway" and tags.get("bridge") in (None, "no")):
                continue
            pts = [self.xy(n) for n in nds]
            if any(p is None for p in pts):
                continue
            pl = G.with_distance(pts)
            if len(pl) < 2:
                continue
            L = pl[-1][2]
            bridge = tags.get("bridge") not in (None, "no")
            base = 0.17 if rw == "tram" else 0.25
            if bridge:
                za, zb = H(pl[0][0], pl[0][1]), H(pl[-1][0], pl[-1][1])
                hump = min(6.0, L * 0.08)

                def zf(x, y, dd, za=za, zb=zb, L=L, hump=hump, base=base):
                    t = dd / L if L else 0
                    return za + (zb - za) * t + hump * math.sin(math.pi * t) + base
            else:
                def zf(x, y, dd, base=base):
                    return H(x, y) + base
            if rw != "tram":
                self.emit_band(md, pl, 0, L, -1.7, 1.7, zf, md.mat("Ballast"), bridge=bridge, maxseg=maxseg)
            rz = lambda x, y, dd, zf=zf: zf(x, y, dd) + 0.15
            for off in (-0.72, 0.72):
                self.emit_band(md, pl, 0, L, off - 0.04, off + 0.04, rz, md.mat("Rail"), maxseg=maxseg)
        plan.meshes["Railways"] = md

    def make_waterways(self, plan):
        md = plan.meshes.get("Water") or MeshData("Water", ["Water"], uv=True)
        H = self.terrain.H
        maxseg = min(self.q["max_seg"], self.terrain.cell)
        for wid, (nds, tags) in self.d.ways.items():
            ww = tags.get("waterway")
            if ww not in ("river", "stream", "canal", "ditch", "drain"):
                continue
            if tags.get("tunnel") not in (None, "no"):
                continue
            w = parse_len(tags.get("width")) or {"river": 18.0, "canal": 10.0, "stream": 2.5}.get(ww, 1.5)
            pts = [self.xy(n) for n in nds]
            if any(p is None for p in pts):
                continue
            pl = G.with_distance(pts)
            if len(pl) < 2:
                continue
            zf = lambda x, y, dd: H(x, y) + 0.2
            self.emit_band(md, pl, 0, pl[-1][2], -w / 2, w / 2, zf, 0, maxseg=maxseg)
        plan.meshes["Water"] = md

    # ------------------------------------------------------------ trees & props
    def make_trees(self):
        rng = self.rng
        dens_mul = self.q["tree_density"]
        H = self.terrain.H
        xmin, ymin, xmax, ymax = self.rect
        for nid, t in self.d.node_tags.items():
            if t.get("natural") == "tree":
                p = self.xy(nid)
                if p and xmin < p[0] < xmax and ymin < p[1] < ymax:
                    var = 1 if t.get("leaf_type") == "needleleaved" else rng.choice((0, 0, 2))
                    self.trees.add(p[0], p[1], H(*p), rng.random() * 6.283, rng.uniform(0.75, 1.25), var)
        # tree rows
        for wid, (nds, tags) in self.d.ways.items():
            if tags.get("natural") != "tree_row":
                continue
            pts = [self.xy(n) for n in nds]
            if any(p is None for p in pts):
                continue
            pl = G.with_distance(pts)
            if len(pl) < 2:
                continue
            d = 2.0
            while d < pl[-1][2]:
                x, y = G.point_at(pl, d)
                if xmin < x < xmax and ymin < y < ymax:
                    self.trees.add(x, y, H(x, y), rng.random() * 6.283, rng.uniform(0.8, 1.15), 0)
                d += 9.0
        # fill green zones
        budget = self.q["tree_cap"] * 3
        for ring, holes, dens, needle in self.tree_zones:
            area = abs(G.signed_area(ring))
            n = int(area * dens * dens_mul)
            if n <= 0:
                n = 1 if rng.random() < area * dens * dens_mul else 0
            n = min(n, budget)
            budget -= n
            x0, y0, x1, y1 = G.ring_bbox(ring)
            placed = tries = 0
            while placed < n and tries < n * 4:
                tries += 1
                x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
                if not G.point_in_ring(x, y, ring) or any(G.point_in_ring(x, y, h) for h in holes):
                    continue
                if self.in_building(x, y):
                    continue
                var = 1 if needle else (rng.choice((0, 0, 1, 2)) if dens > 0.01 else rng.choice((0, 0, 2)))
                self.trees.add(x, y, H(x, y), rng.random() * 6.283, rng.uniform(0.7, 1.3), var)
                placed += 1
            if budget <= 0:
                break

    def make_node_props(self):
        H = self.terrain.H
        rng = self.rng
        xmin, ymin, xmax, ymax = self.rect
        for nid, t in self.d.node_tags.items():
            p = self.xy(nid)
            if not p or not (xmin < p[0] < xmax and ymin < p[1] < ymax):
                continue
            kind = None
            if t.get("highway") == "street_lamp":
                kind = "lamps"
            elif t.get("amenity") == "bench":
                kind = "benches"
            elif t.get("emergency") == "fire_hydrant":
                kind = "hydrants"
            if kind:
                self.props[kind].add(p[0], p[1], H(*p) + 0.15, rng.random() * 6.283, 1.0, 0)
