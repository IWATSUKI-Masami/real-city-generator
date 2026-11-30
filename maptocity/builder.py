"""Turns a planner.Plan into Blender objects."""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.geometry import tessellate_polygon

from . import materials as MATS

ROOT_NAME = "MapToCity"
ASSETS_NAME = "RCG_Assets"


def triangulate(outer, holes):
    """Planner triangulator using Blender's scanfill (handles holes)."""
    loops = [[(p[0], p[1], 0.0) for p in outer]] + [[(p[0], p[1], 0.0) for p in h] for h in holes]
    flat = [p for loop in loops for p in loop]
    try:
        tris = tessellate_polygon(loops)
    except Exception:
        return []
    return [((flat[a][0], flat[a][1]), (flat[b][0], flat[b][1]), (flat[c][0], flat[c][1])) for a, b, c in tris]


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


# ---------------------------------------------------------------- collections

def ensure_collection(name, parent):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
    if col.name not in parent.children:
        parent.children.link(col)
    return col


def remove_city(scene):
    root = bpy.data.collections.get(ROOT_NAME)
    if root is None:
        return
    def purge(col):
        for c in list(col.children):
            if c.name == ASSETS_NAME:
                continue
            purge(c)
            bpy.data.collections.remove(c)
        for o in list(col.objects):
            data = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if data is not None and getattr(data, "users", 1) == 0:
                if isinstance(data, bpy.types.Mesh):
                    bpy.data.meshes.remove(data)
    purge(root)


# ---------------------------------------------------------------- meshes

def mesh_object(md, collection, M):
    me = bpy.data.meshes.new("RCG_" + md.name)
    me.from_pydata(md.verts, [], md.faces)
    for name in md.materials:
        me.materials.append(M[name])
    me.polygons.foreach_set("material_index", md.mats)
    if md.uvs is not None:
        uvl = me.uv_layers.new(name="UVMap")
        uvl.data.foreach_set("uv", [c for f in md.uvs for uv in f for c in uv])
    for name, vals in md.attrs.items():
        attr = me.color_attributes.new(name, 'FLOAT_COLOR', 'CORNER')
        flat = []
        for f, col in zip(md.faces, vals):
            lin = (srgb_to_linear(col[0]), srgb_to_linear(col[1]), srgb_to_linear(col[2]), col[3]) \
                if name == "bcolor" else col
            flat.extend(lin * len(f))
        attr.data.foreach_set("color", flat)
    me.update()
    obj = bpy.data.objects.new("RCG_" + md.name, me)
    collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------- assets

def _bm_part(bm, op, mat_index, **kw):
    before = set(bm.faces)
    op(bm, **kw)
    for f in set(bm.faces) - before:
        f.material_index = mat_index


def _cyl(bm, mi, r1, r2, depth, loc, segs=8, rot=None):
    m = Matrix.Translation(loc)
    if rot is not None:
        m = m @ rot
    _bm_part(bm, bmesh.ops.create_cone, mi, cap_ends=True, segments=segs, radius1=r1, radius2=r2,
             depth=depth, matrix=m)


def _box(bm, mi, size, loc):
    m = Matrix.Translation(loc) @ Matrix.Diagonal((*size, 1.0))
    _bm_part(bm, bmesh.ops.create_cube, mi, size=1.0, matrix=m)


def _ico(bm, mi, r, loc, scale=(1, 1, 1), subdiv=2):
    m = Matrix.Translation(loc) @ Matrix.Diagonal((*scale, 1.0))
    _bm_part(bm, bmesh.ops.create_icosphere, mi, subdivisions=subdiv, radius=r, matrix=m)


def _asset(name, mats, build, collection):
    obj = bpy.data.objects.get(name)
    if obj is not None:
        if obj.name not in collection.objects:
            collection.objects.link(obj)
        return obj
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    build(bm)
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    for p in me.polygons:
        p.use_smooth = False
    obj = bpy.data.objects.new(name, me)
    collection.objects.link(obj)
    return obj


def make_assets(root, M):
    assets = ensure_collection(ASSETS_NAME, root)
    kinds = {}

    def kind(k):
        c = ensure_collection("RCG_Asset_" + k, assets)
        kinds[k] = c
        return c

    # trees: 0 deciduous, 1 conifer, 2 small round
    c = kind("trees")

    def tree0(bm):
        _cyl(bm, 0, 0.22, 0.16, 3.2, (0, 0, 1.6))
        _ico(bm, 1, 2.6, (0, 0, 4.8), (1, 1, 1.05))
        _ico(bm, 1, 1.8, (1.1, 0.5, 5.9))
        _ico(bm, 1, 1.7, (-1.0, -0.6, 5.6))

    def tree1(bm):
        _cyl(bm, 0, 0.2, 0.15, 2.0, (0, 0, 1.0))
        for i, (r, z, h) in enumerate(((2.4, 3.2, 3.5), (1.9, 5.2, 3.2), (1.3, 7.1, 2.8))):
            _cyl(bm, 1, r, 0.05, h, (0, 0, z), segs=9)

    def tree2(bm):
        _cyl(bm, 0, 0.14, 0.1, 2.0, (0, 0, 1.0))
        _ico(bm, 1, 1.5, (0, 0, 3.0), (1, 1, 1.15))

    _asset("RCG_0_Tree", [M["Bark"], M["Leaves"]], tree0, c)
    _asset("RCG_1_Conifer", [M["Bark"], M["Needles"]], tree1, c)
    _asset("RCG_2_SmallTree", [M["Bark"], M["Leaves"]], tree2, c)

    c = kind("lamps")

    def lamp(bm):
        _cyl(bm, 0, 0.09, 0.07, 7.0, (0, 0, 3.5))
        _box(bm, 0, (1.6, 0.1, 0.1), (0.8, 0, 7.0))
        _box(bm, 0, (0.7, 0.3, 0.15), (1.6, 0, 6.95))
        _box(bm, 1, (0.55, 0.22, 0.04), (1.6, 0, 6.86))

    _asset("RCG_0_Lamp", [M["Metal"], M["Bulb"]], lamp, c)

    c = kind("signals")

    def signal(bm):
        _cyl(bm, 0, 0.1, 0.1, 5.5, (0, 0, 2.75))
        _box(bm, 0, (3.0, 0.12, 0.12), (1.5, 0, 5.4))
        _box(bm, 0, (0.4, 0.35, 1.1), (2.9, 0, 4.9))
        _box(bm, 1, (0.2, 0.37, 0.2), (2.9, 0, 5.25))
        _box(bm, 2, (0.2, 0.37, 0.2), (2.9, 0, 4.6))

    _asset("RCG_0_Signal", [M["Metal"], M["SignalRed"], M["SignalGreen"]], signal, c)

    c = kind("benches")

    def bench(bm):
        _box(bm, 1, (1.8, 0.45, 0.06), (0, 0, 0.45))
        _box(bm, 1, (1.8, 0.06, 0.4), (0, -0.22, 0.7))
        for x in (-0.8, 0.8):
            _box(bm, 0, (0.06, 0.45, 0.45), (x, 0, 0.22))

    _asset("RCG_0_Bench", [M["Metal"], M["Wood"]], bench, c)

    c = kind("hydrants")

    def hydrant(bm):
        _cyl(bm, 0, 0.13, 0.13, 0.7, (0, 0, 0.35))
        _ico(bm, 0, 0.14, (0, 0, 0.72), subdiv=1)
        _cyl(bm, 0, 0.06, 0.06, 0.4, (0, 0, 0.45), rot=Matrix.Rotation(math.pi / 2, 4, 'X'))

    _asset("RCG_0_Hydrant", [M["Hydrant"]], hydrant, c)

    c = kind("cars")
    wheel_rot = Matrix.Rotation(math.pi / 2, 4, 'X')
    for i in range(4):
        def car(bm, i=i):
            L = 4.4 if i != 3 else 4.9
            _box(bm, 0, (L, 1.8, 0.7), (0, 0, 0.68))
            _box(bm, 1, (L * 0.52, 1.62, 0.55), (-0.15, 0, 1.3))
            _box(bm, 3, (0.05, 1.5, 0.15), (L / 2, 0, 0.8))
            for x in (-L * 0.32, L * 0.32):
                for y in (-0.82, 0.82):
                    _cyl(bm, 2, 0.34, 0.34, 0.24, (x, y, 0.34), segs=10, rot=wheel_rot)
        _asset("RCG_%d_Car" % i, [M["CarPaint%d" % i], M["CarGlass"], M["Tire"], M["Headlight"]], car, c)

    # hide the asset templates
    for vl in bpy.context.scene.view_layers:
        lc = _find_layer_collection(vl.layer_collection, ASSETS_NAME)
        if lc:
            lc.exclude = True
    assets.hide_render = True
    return kinds


def _find_layer_collection(lc, name):
    if lc.collection.name == name:
        return lc
    for ch in lc.children:
        r = _find_layer_collection(ch, name)
        if r:
            return r
    return None


# ---------------------------------------------------------------- scatter via geometry nodes

def scatter_node_group():
    ng = bpy.data.node_groups.get("RCG_Scatter")
    if ng is not None:
        return ng, ng["rcg_col_id"]
    ng = bpy.data.node_groups.new("RCG_Scatter", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    cs = ng.interface.new_socket("Collection", in_out='INPUT', socket_type='NodeSocketCollection')
    ng.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput")
    go = N.new("NodeGroupOutput")
    ci = N.new("GeometryNodeCollectionInfo")
    ci.transform_space = 'ORIGINAL'
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = True
    L.new(gi.outputs["Collection"], ci.inputs["Collection"])

    def named(name, dtype):
        n = N.new("GeometryNodeInputNamedAttribute")
        n.data_type = dtype
        n.inputs["Name"].default_value = name
        return n.outputs["Attribute"]

    comb = N.new("ShaderNodeCombineXYZ")
    L.new(named("rot", 'FLOAT'), comb.inputs["Z"])
    iop = N.new("GeometryNodeInstanceOnPoints")
    L.new(gi.outputs["Geometry"], iop.inputs["Points"])
    L.new(ci.outputs[0], iop.inputs["Instance"])
    iop.inputs["Pick Instance"].default_value = True
    L.new(named("var", 'INT'), iop.inputs["Instance Index"])
    L.new(comb.outputs[0], iop.inputs["Rotation"])
    L.new(named("scl", 'FLOAT'), iop.inputs["Scale"])
    L.new(iop.outputs[0], go.inputs[0])
    for i, n in enumerate((gi, ci, comb, iop, go)):
        n.location = (i * 220, 0)
    ng["rcg_col_id"] = cs.identifier
    return ng, cs.identifier


def scatter_object(name, sc, asset_col, collection):
    me = bpy.data.meshes.new("RCG_" + name)
    n = len(sc.co)
    me.vertices.add(n)
    me.vertices.foreach_set("co", [c for p in sc.co for c in p])
    a = me.attributes.new("rot", 'FLOAT', 'POINT')
    a.data.foreach_set("value", sc.rot)
    a = me.attributes.new("scl", 'FLOAT', 'POINT')
    a.data.foreach_set("value", sc.scale)
    a = me.attributes.new("var", 'INT', 'POINT')
    nvar = max(1, len(asset_col.objects))
    a.data.foreach_set("value", [v % nvar for v in sc.variant])
    me.update()
    obj = bpy.data.objects.new("RCG_" + name, me)
    collection.objects.link(obj)
    ng, sock = scatter_node_group()
    mod = obj.modifiers.new("Scatter", 'NODES')
    mod.node_group = ng
    set_modifier_input(mod, sock, asset_col)
    return obj


def set_modifier_input(mod, identifier, value):
    """Blender 5.x: mod.properties.inputs.<id>.value; 4.x: mod[id]."""
    props = getattr(mod, "properties", None)
    if props is not None and hasattr(props, "inputs"):
        getattr(props.inputs, identifier).value = value
    else:
        mod[identifier] = value


# ---------------------------------------------------------------- entry

LAYER_ORDER = ["Terrain", "Surroundings", "Sea", "Water", "Green", "Paved", "Roads", "Railways", "Buildings"]


def build(plan, scene, log=print):
    root = bpy.data.collections.get(ROOT_NAME)
    if root is None:
        root = bpy.data.collections.new(ROOT_NAME)
    if root.name not in scene.collection.children:
        scene.collection.children.link(root)
    remove_city(scene)
    M = MATS.get_all()
    kinds = make_assets(root, M)
    geo = ensure_collection("RCG_City", root)
    objs = {}
    for name in LAYER_ORDER + [k for k in plan.meshes if k not in LAYER_ORDER]:
        md = plan.meshes.get(name)
        if md is None:
            continue
        objs[name] = mesh_object(md, geo, M)
        log("Created %s (%d faces)" % (name, len(md.faces)))
    if "Surroundings" in objs:
        objs["Surroundings"].visible_shadow = False
    inst = ensure_collection("RCG_Instances", root)
    for name, sc in plan.scatters.items():
        if name in kinds:
            objs[name] = scatter_object(name, sc, kinds[name], inst)
            log("Placed %d %s" % (len(sc), name))
    # store metadata for cameras/lighting
    root["rcg_meta"] = {
        "rect": list(plan.meta["rect"]), "lat0": plan.meta["lat0"], "lon0": plan.meta["lon0"],
        "max_h": plan.meta["max_h"], "ground_center": plan.meta["ground_center"],
        "sea": bool(plan.meta["sea"]), "region": plan.meta["region"],
    }
    if plan.meta.get("walk"):
        root["rcg_meta"]["walk"] = list(plan.meta["walk"])
    fly = plan.meta.get("flyover")
    if fly:
        root["rcg_flyover"] = [c for p in fly for c in p]
    return objs
