"""Sun, sky, render engine and camera rigs."""
import math

import bpy
from mathutils import Vector

from . import materials as MATS
from .builder import ROOT_NAME


def meta():
    root = bpy.data.collections.get(ROOT_NAME)
    if root is None or "rcg_meta" not in root:
        return None
    m = root["rcg_meta"].to_dict() if hasattr(root["rcg_meta"], "to_dict") else dict(root["rcg_meta"])
    return m


def solar_position(lat, day, hour):
    """Return (elevation, azimuth) in radians; azimuth clockwise from north."""
    decl = math.radians(23.44) * math.sin(2 * math.pi * (284 + day) / 365.0)
    ha = math.radians(15.0 * (hour - 12.0))
    phi = math.radians(lat)
    sin_e = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(ha)
    elev = math.asin(max(-1.0, min(1.0, sin_e)))
    az = math.atan2(-math.cos(decl) * math.sin(ha),
                    math.sin(decl) * math.cos(phi) - math.cos(decl) * math.cos(ha) * math.sin(phi))
    return elev, az % (2 * math.pi)


def set_engine(scene, engine):
    ids = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items]
    if engine == "CYCLES":
        scene.render.engine = "CYCLES"
        try:
            scene.cycles.samples = 128
            scene.cycles.use_denoising = True
        except AttributeError:
            pass
    else:
        for cand in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
            if cand in ids:
                scene.render.engine = cand
                break
    scene.view_settings.view_transform = 'AgX' if 'AgX' in [
        i.identifier for i in scene.view_settings.bl_rna.properties['view_transform'].enum_items] else 'Filmic'


def setup_lighting(context, s):
    scene = context.scene
    m = meta() or {"lat0": 35.0}
    elev, az = solar_position(m["lat0"], s.day_of_year, s.time_of_day)
    # sun object
    sun = bpy.data.objects.get("RCG_Sun")
    if sun is None:
        sd = bpy.data.lights.new("RCG_Sun", 'SUN')
        sun = bpy.data.objects.new("RCG_Sun", sd)
        root = bpy.data.collections.get(ROOT_NAME) or scene.collection
        root.objects.link(sun)
    pos = Vector((math.sin(az) * math.cos(elev), math.cos(az) * math.cos(elev), math.sin(elev)))
    sun.rotation_euler = (-pos).to_track_quat('-Z', 'Y').to_euler()
    day = max(0.0, min(1.0, (math.degrees(elev) + 2.0) / 10.0))
    night = 1.0 - max(0.0, min(1.0, (math.degrees(elev) + 6.0) / 8.0))
    sun.data.energy = 3.0 * day
    sun.data.angle = math.radians(0.6)
    warm = max(0.0, min(1.0, math.degrees(elev) / 25.0))
    sun.data.color = (1.0, 0.72 + 0.26 * warm, 0.5 + 0.45 * warm)

    # world
    world = bpy.data.worlds.get("RCG_World") or bpy.data.worlds.new("RCG_World")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    sky = nt.nodes.new("ShaderNodeTexSky")
    types = [e.identifier for e in sky.bl_rna.properties['sky_type'].enum_items]
    for t in ("MULTIPLE_SCATTERING", "NISHITA", "SINGLE_SCATTERING", "HOSEK_WILKIE"):
        if t in types:
            sky.sky_type = t
            break
    try:
        sky.sun_elevation = max(elev, math.radians(-5))
        sky.sun_rotation = (-az) % (2 * math.pi)
        sky.sun_disc = True
        sky.air_density = 1.0
        sky.aerosol_density = 1.0 + s.haze * 4.0
    except (AttributeError, TypeError):
        pass
    try:
        sky.sun_direction = pos
    except (AttributeError, TypeError):
        pass
    night_bg = nt.nodes.new("ShaderNodeBackground")
    night_bg.inputs["Color"].default_value = (0.008, 0.014, 0.035, 1)
    night_bg.inputs["Strength"].default_value = 1.0
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = night
    nt.links.new(sky.outputs[0], bg.inputs["Color"])
    # physically based skies are very bright; balance them against the sun lamp
    bg.inputs["Strength"].default_value = s.sky_strength
    nt.links.new(bg.outputs[0], mix.inputs[1])
    nt.links.new(night_bg.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    sky.location = (-600, 0)
    bg.location = (-350, 100)
    night_bg.location = (-350, -100)
    mix.location = (-150, 0)

    MATS.set_night(night)
    set_engine(scene, s.engine)
    # night: brighten exposure so lit windows and lamps read well
    scene.view_settings.exposure = s.exposure - 1.0 * (1.0 - night) + 0.5 * night
    try:
        scene.eevee.use_shadows = True
    except AttributeError:
        pass
    # mist for atmospheric haze in renders
    scene.render.film_transparent = False
    return elev, az


def show_rendered(context):
    """Switch every 3D viewport to Rendered shading (Solid shading hides sun, sky and materials)."""
    screen = context.screen
    if screen is None:
        return
    for area in screen.areas:
        if area.type == 'VIEW_3D':
            sp = area.spaces.active
            sp.shading.type = 'RENDERED'
            sp.clip_end = max(sp.clip_end, 40000)


# ---------------------------------------------------------------- cameras

def _camera(name, lens=35.0):
    cam = bpy.data.objects.get(name)
    if cam is None:
        cd = bpy.data.cameras.new(name)
        cam = bpy.data.objects.new(name, cd)
        root = bpy.data.collections.get(ROOT_NAME) or bpy.context.scene.collection
        root.objects.link(cam)
    cam.data.lens = lens
    cam.data.clip_start = 0.5
    cam.data.clip_end = 40000
    cam.constraints.clear()
    cam.parent = None
    if cam.animation_data:
        cam.animation_data_clear()
    return cam


def _look_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()


def _extent():
    m = meta()
    if m is None:
        raise RuntimeError("Generate a city first")
    x0, y0, x1, y1 = m["rect"]
    return m, (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0), m.get("ground_center", 0.0)


def _set_view(context, cam):
    context.scene.camera = cam
    for area in context.screen.areas if context.screen else []:
        if area.type == 'VIEW_3D':
            sp = area.spaces.active
            sp.clip_end = 40000
            sp.region_3d.view_perspective = 'CAMERA'


def hero_camera(context):
    m, cx, cy, size, gz = _extent()
    cam = _camera("RCG_Camera_Hero", 28)
    d = size * 0.95
    cam.location = (cx + d * 0.6, cy - d * 0.8, gz + size * 0.5 + 80)
    _look_at(cam, (cx, cy, gz))
    _set_view(context, cam)
    return cam


def orbit_camera(context, frames=480):
    m, cx, cy, size, gz = _extent()
    pivot = bpy.data.objects.get("RCG_Orbit_Pivot")
    if pivot is None:
        pivot = bpy.data.objects.new("RCG_Orbit_Pivot", None)
        (bpy.data.collections.get(ROOT_NAME) or context.scene.collection).objects.link(pivot)
    pivot.location = (cx, cy, gz)
    if pivot.animation_data:
        pivot.animation_data_clear()
    fc = pivot.driver_add("rotation_euler", 2)
    fc.driver.expression = "(frame - %d) / %d * 2 * pi" % (context.scene.frame_start, frames)
    cam = _camera("RCG_Camera_Orbit", 30)
    r = size * 0.7
    cam.location = (0, -r, size * 0.35 + 40)
    _look_at(cam, (0, 0, 0))
    cam.parent = pivot
    context.scene.frame_end = context.scene.frame_start + frames - 1
    _set_view(context, cam)
    return cam


def _top_z():
    """World-space height of the tallest building roof (0 if no buildings)."""
    ob = bpy.data.objects.get("RCG_Buildings")
    if ob is None or ob.type != 'MESH':
        return 0.0
    return max((ob.matrix_world @ Vector(c)).z for c in ob.bound_box)


def flyover_camera(context, frames=600):
    m, cx, cy, size, gz = _extent()
    root = bpy.data.collections.get(ROOT_NAME)
    pts = None
    if root is not None and "rcg_flyover" in root:
        flat = list(root["rcg_flyover"])
        pts = [(flat[i], flat[i + 1]) for i in range(0, len(flat), 2)]
    plen = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
               for i in range(len(pts) - 1)) if pts and len(pts) >= 2 else 0.0
    yaw = 0.0
    if plen < size * 0.5:
        # no long main road inside the area: swing around the city in a closing arc,
        # turned toward the centre so the city stays in frame the whole time
        pts = []
        for i in range(17):
            t = i / 16.0
            a = math.radians(-135.0 + 230.0 * t)
            r = size * (0.62 - 0.22 * t)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        yaw = math.radians(80.0)
    # fly well above the tallest building so the camera never clips through a tower
    alt = max(gz + 90.0, _top_z() + 60.0)
    cu = bpy.data.curves.get("RCG_Flyover_Path") or bpy.data.curves.new("RCG_Flyover_Path", 'CURVE')
    cu.splines.clear()
    cu.dimensions = '3D'
    sp = cu.splines.new('NURBS')
    sp.points.add(len(pts) - 1)
    for p, (x, y) in zip(sp.points, pts):
        p.co = (x, y, alt, 1.0)
    sp.order_u = 4
    sp.use_endpoint_u = True
    path = bpy.data.objects.get("RCG_Flyover_Path")
    if path is None:
        path = bpy.data.objects.new("RCG_Flyover_Path", cu)
        (root or context.scene.collection).objects.link(path)
    path.hide_render = True
    cam = _camera("RCG_Camera_Flyover", 24)
    cam.location = (0, 0, 0)
    con = cam.constraints.new('FOLLOW_PATH')
    con.target = path
    con.use_fixed_location = True
    con.use_curve_follow = True
    con.forward_axis = 'FORWARD_Y'
    con.up_axis = 'UP_Z'
    fc = con.driver_add("offset_factor")
    fc.driver.expression = "min(max((frame - %d) / %d, 0), 1)" % (context.scene.frame_start, frames)
    # the camera itself looks forward and slightly down
    cam.rotation_euler = (math.radians(62), 0, yaw)
    context.scene.frame_end = context.scene.frame_start + frames - 1
    _set_view(context, cam)
    return cam


def walk_camera(context):
    m, cx, cy, size, gz = _extent()
    cam = _camera("RCG_Camera_Walk", 24)
    w = m.get("walk")
    if w:
        x, y, z, ang = list(w)
        cam.location = (x, y, z + 1.7)
        # camera looks along -Z; with X rotated 90deg it looks along +Y, then turn to the road direction
        cam.rotation_euler = (math.radians(90), 0, ang - math.pi / 2)
    else:
        cam.location = (cx, cy, gz + 1.7)
        cam.rotation_euler = (math.radians(90), 0, 0)
    _set_view(context, cam)
    return cam
