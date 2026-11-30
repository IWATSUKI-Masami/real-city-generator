"""Blender UI: properties, panel and operators."""
import math
import os
import tempfile
import threading
import time
import traceback
import webbrowser

import bpy
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
                       StringProperty)

from . import builder, elevation, geo, mapserver, osm, planner, scene_setup

PRESETS = [
    {"name": "Tokyo - Shibuya", "lat": 35.6595, "lon": 139.7005, "km": 1.0},
    {"name": "Kyoto - Gion", "lat": 35.0037, "lon": 135.7751, "km": 1.0},
    {"name": "New York - Midtown", "lat": 40.7549, "lon": -73.9840, "km": 1.5},
    {"name": "Paris - Ile de la Cite", "lat": 48.8546, "lon": 2.3477, "km": 1.5},
    {"name": "Barcelona - Eixample", "lat": 41.3925, "lon": 2.1620, "km": 1.5},
    {"name": "San Francisco - Downtown", "lat": 37.7920, "lon": -122.4010, "km": 1.5},
    {"name": "London - Westminster", "lat": 51.5007, "lon": -0.1246, "km": 1.5},
    {"name": "Venice - San Marco", "lat": 45.4371, "lon": 12.3326, "km": 1.5},
    {"name": "Hong Kong - Central", "lat": 22.2820, "lon": 114.1588, "km": 1.5},
    {"name": "Rio de Janeiro - Copacabana", "lat": -22.9711, "lon": -43.1822, "km": 1.5},
]


def _preset_items(self, context):
    return [(str(i), p["name"], "") for i, p in enumerate(PRESETS)]


def _cache_dir():
    try:
        return bpy.utils.extension_path_user(__package__, path="cache", create=True)
    except Exception:
        d = os.path.join(tempfile.gettempdir(), "real_city_generator_cache")
        os.makedirs(d, exist_ok=True)
        return d


def _fmt_time(sec):
    sec = int(sec)
    if sec >= 3600:
        return "%d:%02d:%02d" % (sec // 3600, sec // 60 % 60, sec % 60)
    return "%d:%02d" % (sec // 60, sec % 60)


def _wrap(text, width):
    import textwrap
    return textwrap.wrap(text, width) or [""]


def _redraw():
    wm = bpy.context.window_manager
    for w in wm.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def _live_light(self, context):
    """Once Sun & Sky has been applied, update it live while sliders move."""
    if bpy.data.objects.get("RCG_Sun") is None or self.running:
        return
    try:
        scene_setup.setup_lighting(context, self)
    except Exception:
        traceback.print_exc()


class RCG_Settings(bpy.types.PropertyGroup):
    area_mode: EnumProperty(name="Area", items=[
        ('MAP', "Map", "Area picked on the browser map"),
        ('COORDS', "Coordinates", "Center coordinates and size"),
        ('FILE', ".osm File", "Local OpenStreetMap file (works offline)"),
    ], default='COORDS')
    south: FloatProperty(name="South", default=35.6550, precision=6)
    west: FloatProperty(name="West", default=139.6950, precision=6)
    north: FloatProperty(name="North", default=35.6640, precision=6)
    east: FloatProperty(name="East", default=139.7060, precision=6)
    center_lat: FloatProperty(name="Latitude", default=35.6595, min=-85, max=85, precision=6)
    center_lon: FloatProperty(name="Longitude", default=139.7005, min=-180, max=180, precision=6)
    size_km: FloatProperty(name="Size (km)", default=1.0, min=0.1, max=4.0)
    preset: EnumProperty(name="Preset", items=_preset_items)
    osm_file: StringProperty(name="OSM File", subtype='FILE_PATH')
    quality: EnumProperty(name="Quality", items=[
        ('DRAFT', "Draft", "Fast preview, coarse terrain, few trees"),
        ('BALANCED', "Balanced", "Good default"),
        ('ULTRA', "Ultra", "Dense trees, fine terrain, all details"),
    ], default='BALANCED')
    terrain: BoolProperty(name="Real Elevation", default=True)
    buildings: BoolProperty(name="Buildings", default=True)
    details: BoolProperty(name="Building Details", default=True, description="Rooftop props, storefronts")
    roads: BoolProperty(name="Streets", default=True)
    sidewalks: BoolProperty(name="Sidewalks", default=True)
    markings: BoolProperty(name="Road Markings", default=True)
    railways: BoolProperty(name="Railways", default=True)
    water: BoolProperty(name="Water", default=True)
    green: BoolProperty(name="Parks & Landuse", default=True)
    trees: BoolProperty(name="Trees", default=True)
    props: BoolProperty(name="Street Furniture", default=True)
    cars: BoolProperty(name="Parked Cars", default=True)
    surroundings: BoolProperty(name="Surroundings", default=True, description="Extend ground to the horizon")
    auto_light: BoolProperty(name="Set up Sun, Sky & Camera", default=True)
    time_of_day: FloatProperty(name="Time of Day (h)", default=15.0, min=0.0, max=24.0, update=_live_light,
                               description="Local solar time (12 = noon). Before sunrise / after sunset gives a "
                                           "night scene with lit windows and street lamps")
    day_of_year: IntProperty(name="Day of Year", default=172, min=1, max=365, update=_live_light,
                             description="Day of the year (1 = Jan 1, 172 = summer solstice, 355 = winter solstice); "
                                         "changes how high the sun climbs")
    haze: FloatProperty(name="Haze", default=0.3, min=0.0, max=1.0, update=_live_light,
                        description="Amount of dust/haze in the air: higher gives a paler, softer sky")
    sky_strength: FloatProperty(name="Sky Strength", default=0.2, min=0.0, max=5.0, update=_live_light,
                                description="Brightness of the sky light (fill light in shadows)")
    exposure: FloatProperty(name="Exposure", default=0.0, min=-10.0, max=10.0, update=_live_light,
                            description="Overall image brightness in stops (+1 = twice as bright)")
    engine: EnumProperty(name="Engine", items=[('EEVEE', "EEVEE", "Fast, real-time"),
                                               ('CYCLES', "Cycles", "Slower, path traced")],
                         default='EEVEE', update=_live_light)
    status: StringProperty(name="Status", default="")
    elapsed: StringProperty(name="Elapsed", default="")
    progress: FloatProperty(default=0.0)
    running: BoolProperty(default=False)

    def bbox(self):
        if self.area_mode == 'COORDS':
            return geo.bbox_from_center(self.center_lat, self.center_lon, self.size_km)
        return (self.south, self.west, self.north, self.east)


# ------------------------------------------------------------------ map picker

def _poll_map():
    try:
        b = mapserver.pop_selection()
        if b is not None:
            s = bpy.context.scene.rcg
            s.south, s.west, s.north, s.east = b
            s.area_mode = 'MAP'
            w, h = geo.bbox_size_m(*b)
            s.status = "Area received from map: %.2f x %.2f km" % (w / 1000, h / 1000)
            _redraw()
    except Exception:
        pass
    return 0.5


class RCG_OT_open_map(bpy.types.Operator):
    bl_idname = "rcg.open_map"
    bl_label = "Open Map"
    bl_description = "Pick the area on a map in your web browser"

    def execute(self, context):
        s = context.scene.rcg
        url = mapserver.start(PRESETS, s.bbox())
        webbrowser.open(url)
        if not bpy.app.timers.is_registered(_poll_map):
            bpy.app.timers.register(_poll_map, first_interval=0.5, persistent=True)
        self.report({'INFO'}, "Map opened at %s" % url)
        return {'FINISHED'}


class RCG_OT_apply_preset(bpy.types.Operator):
    bl_idname = "rcg.apply_preset"
    bl_label = "Use Preset"

    def execute(self, context):
        s = context.scene.rcg
        p = PRESETS[int(s.preset)]
        s.center_lat, s.center_lon, s.size_km = p["lat"], p["lon"], p["km"]
        s.area_mode = 'COORDS'
        return {'FINISHED'}


# ------------------------------------------------------------------ generation

_job = None  # the running RCG_OT_generate instance, if any


class RCG_OT_cancel(bpy.types.Operator):
    bl_idname = "rcg.cancel"
    bl_label = "Cancel"
    bl_description = "Stop the running city generation"

    def execute(self, context):
        s = context.scene.rcg
        if _job is not None and _job.thread.is_alive():
            _job.request_cancel(s)
        else:
            # nothing is actually running (e.g. the add-on was reloaded mid-run): clear the stuck state
            s.running = False
            s.progress = 0.0
            s.status = "Cancelled"
            _redraw()
        return {'FINISHED'}


class RCG_OT_generate(bpy.types.Operator):
    bl_idname = "rcg.generate"
    bl_label = "Generate City"
    bl_description = "Download map data and build the city (Esc to cancel)"

    _timer = None

    def invoke(self, context, event):
        return self.execute(context)

    def execute(self, context):
        s = context.scene.rcg
        if s.running:
            self.report({'WARNING'}, "Generation already running")
            return {'CANCELLED'}
        online = getattr(bpy.app, "online_access", True)
        if s.area_mode == 'FILE':
            path = bpy.path.abspath(s.osm_file)
            if not os.path.isfile(path):
                self.report({'ERROR'}, "OSM file not found")
                return {'CANCELLED'}
        elif not online:
            self.report({'ERROR'}, "Online access is disabled: enable it in Preferences > System > Network, "
                                   "or use a local .osm file")
            return {'CANCELLED'}
        bbox = s.bbox()
        if s.area_mode != 'FILE':
            w, h = geo.bbox_size_m(*bbox)
            if w > 4100 or h > 4100:
                self.report({'ERROR'}, "Area too large (max 4 x 4 km)")
                return {'CANCELLED'}
        self.opts = {k: getattr(s, k) for k in (
            "quality", "terrain", "buildings", "details", "roads", "sidewalks", "markings", "railways",
            "water", "green", "trees", "props", "cars", "surroundings")}
        self.mode = s.area_mode
        self.path = bpy.path.abspath(s.osm_file)
        self.bbox = bbox
        self.cache = _cache_dir()
        self.online = online
        self.result = None
        self.error = None
        self.msg = "Starting"
        self.frac = 0.0
        self.cancel_flag = False
        self.t0 = self.step_t0 = time.time()
        self.thread = threading.Thread(target=self.work, daemon=True)
        self.thread.start()
        global _job
        _job = self
        s.running = True
        s.status = "Starting..."
        s.elapsed = "0:00"
        wm = context.window_manager
        if context.window is not None:
            self._timer = wm.event_timer_add(0.25, window=context.window)
            wm.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        # background mode (no window): just wait
        self.thread.join()
        return self.finish(context)

    def log(self, m):
        # indented lines (e.g. "  failed: ...") are details of the current step
        if not m.startswith(" "):
            self.step_t0 = time.time()
        self.msg = m.strip()
        print("[RealCity] [%s]" % _fmt_time(time.time() - self.t0), m)

    def status_text(self):
        step = time.time() - self.step_t0
        if step >= 5:
            return "%s (%s)" % (self.msg, _fmt_time(step))
        return self.msg

    def prog(self, f, m=None):
        self.frac = f
        if m:
            self.log(m)

    def work(self):
        try:
            cancel = lambda: self.cancel_flag
            if self.mode == 'FILE':
                self.prog(0.05, "Reading %s" % os.path.basename(self.path))
                d = osm.parse_osm(self.path)
                bbox = d.bounds
                if bbox is None:
                    lats = [p[0] for p in d.nodes.values()]
                    lons = [p[1] for p in d.nodes.values()]
                    bbox = (min(lats), min(lons), max(lats), max(lons))
                self.bbox = bbox
            else:
                self.prog(0.05, "Downloading map data")
                raw = osm.fetch_overpass(self.bbox, self.cache, log=self.log, cancel=cancel)
                self.prog(0.18, "Parsing map data")
                d = osm.parse_osm(raw)
            if not d.ways:
                raise RuntimeError("No map data in this area")
            sampler = elevation.FlatSampler()
            if self.opts["terrain"] and self.online:
                try:
                    self.prog(0.22, "Downloading elevation")
                    sampler = elevation.ElevationSampler(self.bbox, self.cache, log=self.log, cancel=cancel)
                except Exception as e:
                    if self.cancel_flag:
                        raise
                    self.log("Elevation unavailable (%s) - using flat ground" % e)
                    self.opts["terrain"] = False
            elif self.opts["terrain"]:
                self.opts["terrain"] = False
            self.result = planner.CityPlanner(d, self.bbox, sampler, self.opts, triangulate=builder.triangulate,
                                              log=self.log, progress=self.prog, cancel=cancel).run()
            self.prog(0.9, "Creating objects")
        except Exception as e:
            self.error = str(e)
            if not self.cancel_flag:
                traceback.print_exc()

    def modal(self, context, event):
        s = context.scene.rcg
        if event.type == 'ESC' and event.value == 'PRESS':
            self.request_cancel(s)
            return {'RUNNING_MODAL'}  # consume Esc so nothing else grabs it
        if event.type == 'TIMER':
            if not self.cancel_flag:
                s.status = self.status_text()
            s.elapsed = _fmt_time(time.time() - self.t0)
            s.progress = self.frac
            _redraw()
            if not self.thread.is_alive():
                context.window_manager.event_timer_remove(self._timer)
                return self.finish(context)
        return {'PASS_THROUGH'}

    def request_cancel(self, s):
        self.cancel_flag = True
        s.status = "Cancelling..."
        _redraw()

    def finish(self, context):
        global _job
        if _job is self:
            _job = None
        s = context.scene.rcg
        s.running = False
        s.progress = 0.0
        total = _fmt_time(time.time() - self.t0)
        if self.cancel_flag:
            s.status = "Cancelled after %s" % total
            self.report({'INFO'}, s.status)
            _redraw()
            return {'CANCELLED'}
        if self.error or self.result is None:
            s.status = "Error after %s: %s" % (total, self.error or "unknown")
            self.report({'ERROR'}, s.status)
            return {'CANCELLED'}
        try:
            builder.build(self.result, context.scene, log=self.log)
            if s.auto_light:
                scene_setup.setup_lighting(context, s)
                scene_setup.hero_camera(context)
                scene_setup.show_rendered(context)
        except Exception as e:
            traceback.print_exc()
            s.status = "Error while building: %s" % e
            self.report({'ERROR'}, s.status)
            return {'CANCELLED'}
        nb = len(self.result.meshes.get("Buildings").faces) if "Buildings" in self.result.meshes else 0
        total = _fmt_time(time.time() - self.t0)
        s.status = "Done in %s. Map data (c) OpenStreetMap contributors" % total
        self.report({'INFO'}, "City generated in %s (%d building faces)" % (total, nb))
        _redraw()
        return {'FINISHED'}


class RCG_OT_lighting(bpy.types.Operator):
    bl_idname = "rcg.lighting"
    bl_label = "Apply Sun & Sky"
    bl_description = ("Set up sun, sky, haze and night lighting for the chosen time, "
                      "and switch the viewport to Rendered shading so you can see it")

    def execute(self, context):
        e, a = scene_setup.setup_lighting(context, context.scene.rcg)
        scene_setup.show_rendered(context)
        deg = math.degrees(e)
        if deg < -6:
            when = "night"
        elif deg < 0:
            when = "twilight"
        else:
            when = "day"
        self.report({'INFO'}, "Sun %.0f deg above horizon (%s). Viewport set to Rendered shading" % (deg, when))
        return {'FINISHED'}


class RCG_OT_camera(bpy.types.Operator):
    bl_idname = "rcg.camera"
    bl_label = "Camera"
    kind: EnumProperty(items=[('HERO', "Hero", ""), ('ORBIT', "Orbit", ""), ('FLYOVER', "Flyover", ""),
                              ('WALK', "Walk", "")])

    def execute(self, context):
        try:
            fn = {"HERO": scene_setup.hero_camera, "ORBIT": scene_setup.orbit_camera,
                  "FLYOVER": scene_setup.flyover_camera, "WALK": scene_setup.walk_camera}[self.kind]
            fn(context)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        if self.kind == 'WALK':
            self.report({'INFO'}, "Walk camera placed. Press Shift+` in the viewport to walk (WASD + mouse)")
        return {'FINISHED'}


class RCG_OT_clear(bpy.types.Operator):
    bl_idname = "rcg.clear"
    bl_label = "Remove City"
    bl_options = {'UNDO'}

    def execute(self, context):
        builder.remove_city(context.scene)
        return {'FINISHED'}


# ------------------------------------------------------------------ panels

class RCG_PT_main(bpy.types.Panel):
    bl_label = "Real City Generator"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Real City"

    def draw(self, context):
        s = context.scene.rcg
        L = self.layout
        box = L.box()
        box.label(text="1. Area", icon='WORLD')
        box.row().prop(s, "area_mode", expand=True)
        box.operator("rcg.open_map", icon='URL')
        if s.area_mode == 'MAP':
            col = box.column(align=True)
            col.prop(s, "north")
            row = col.row(align=True)
            row.prop(s, "west")
            row.prop(s, "east")
            col.prop(s, "south")
        elif s.area_mode == 'COORDS':
            row = box.row(align=True)
            row.prop(s, "preset", text="")
            row.operator("rcg.apply_preset", text="", icon='CHECKMARK')
            col = box.column(align=True)
            col.prop(s, "center_lat")
            col.prop(s, "center_lon")
            col.prop(s, "size_km")
        else:
            box.prop(s, "osm_file", text="")
        if s.area_mode != 'FILE':
            w, h = geo.bbox_size_m(*s.bbox())
            box.label(text="%.2f x %.2f km" % (w / 1000, h / 1000), icon='ERROR' if max(w, h) > 4100 else 'NONE')

        box = L.box()
        box.label(text="2. Generate", icon='MOD_BUILD')
        box.row().prop(s, "quality", expand=True)
        row = box.row()
        row.scale_y = 1.6
        row.enabled = not s.running
        row.operator("rcg.generate", icon='PLAY')
        if s.running:
            bar_text = "Elapsed %s" % s.elapsed
            if hasattr(box, "progress"):
                box.progress(factor=s.progress, type='BAR', text=bar_text)
            else:
                box.label(text=bar_text, icon='TIME')
            # the status can be long: wrap it over several lines
            col = box.column(align=True)
            for line in _wrap(s.status, 34):
                col.label(text=line)
            row = box.row()
            row.scale_y = 1.3
            row.operator("rcg.cancel", text="Cancel (Esc)", icon='CANCEL')
        elif s.status:
            col = box.column(align=True)
            for line in _wrap(s.status, 34):
                col.label(text=line)
        box.operator("rcg.clear", icon='TRASH')


class RCG_PT_layers(bpy.types.Panel):
    bl_label = "Layers"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Real City"
    bl_parent_id = "RCG_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        s = context.scene.rcg
        g = self.layout.grid_flow(columns=2, even_columns=True)
        for k in ("terrain", "buildings", "details", "roads", "sidewalks", "markings", "railways", "water",
                  "green", "trees", "props", "cars", "surroundings", "auto_light"):
            g.prop(s, k)


class RCG_PT_render(bpy.types.Panel):
    bl_label = "Lighting & Cameras"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Real City"
    bl_parent_id = "RCG_PT_main"

    def draw(self, context):
        s = context.scene.rcg
        L = self.layout
        col = L.column(align=True)
        col.prop(s, "time_of_day", slider=True)
        col.prop(s, "day_of_year")
        col.prop(s, "haze", slider=True)
        col.prop(s, "sky_strength")
        col.prop(s, "exposure")
        L.row().prop(s, "engine", expand=True)
        L.operator("rcg.lighting", icon='LIGHT_SUN')
        sd = context.space_data
        if sd is not None and getattr(sd, "type", "") == 'VIEW_3D' and sd.shading.type in ('SOLID', 'WIREFRAME'):
            box = L.box()
            box.label(text="Lighting is hidden in Solid view", icon='INFO')
            box.prop(sd.shading, "type", text="")
        g = L.grid_flow(columns=2, even_columns=True, align=True)
        for k, label, icon in (("HERO", "Hero", 'CAMERA_DATA'), ("ORBIT", "Orbit", 'ORIENTATION_GIMBAL'),
                               ("FLYOVER", "Flyover", 'CURVE_PATH'), ("WALK", "Walk", 'ARMATURE_DATA')):
            g.operator("rcg.camera", text=label, icon=icon).kind = k
        L.label(text="Map data (c) OpenStreetMap contributors", icon='INFO')


CLASSES = (RCG_Settings, RCG_OT_open_map, RCG_OT_apply_preset, RCG_OT_generate, RCG_OT_cancel, RCG_OT_lighting,
           RCG_OT_camera, RCG_OT_clear, RCG_PT_main, RCG_PT_layers, RCG_PT_render)


@bpy.app.handlers.persistent
def _reset_running(*_args):
    """A saved/reloaded file never has a generation running."""
    for sc in bpy.data.scenes:
        if getattr(sc, "rcg", None) is not None and sc.rcg.running and _job is None:
            sc.rcg.running = False
            sc.rcg.progress = 0.0


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.rcg = PointerProperty(type=RCG_Settings)
    bpy.app.handlers.load_post.append(_reset_running)
    # also clear a state left over from a previous version of the add-on
    bpy.app.timers.register(lambda: (_reset_running(), None)[1], first_interval=0.1)


def unregister():
    global _job
    if _job is not None:
        _job.cancel_flag = True
        _job = None
    if _reset_running in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_reset_running)
    if bpy.app.timers.is_registered(_poll_map):
        bpy.app.timers.unregister(_poll_map)
    mapserver.stop()
    del bpy.types.Scene.rcg
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
