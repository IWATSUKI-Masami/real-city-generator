"""Headless end-to-end test inside Blender.

blender -b --factory-startup --python tools/blender_test.py -- LAT LON SIZE_KM QUALITY OUT_PNG [HOUR]
"""
import os
import sys
import time

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import faulthandler  # noqa: E402
_fh = open(os.path.join(ROOT, ".cache", "stack.txt"), "w")
faulthandler.dump_traceback_later(45, repeat=True, file=_fh)
_log = open(os.path.join(ROOT, ".cache", "progress.txt"), "w")
_print = print


def print(*a, **k):  # noqa: A001
    _print(*a, **k)
    _log.write(" ".join(str(x) for x in a) + "\n")
    _log.flush()


import builtins  # noqa: E402
builtins.print = print
sys.path.insert(0, ROOT)

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
lat = float(argv[0]) if argv else 35.6595
lon = float(argv[1]) if len(argv) > 1 else 139.7005
size = float(argv[2]) if len(argv) > 2 else 0.6
quality = argv[3] if len(argv) > 3 else "BALANCED"
out = argv[4] if len(argv) > 4 else os.path.join(ROOT, ".cache", "render.png")
hour = float(argv[5]) if len(argv) > 5 else 15.0

import real_city_generator as rcg  # noqa: E402

rcg.register()

# clear default scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

s = bpy.context.scene.rcg
s.area_mode = 'COORDS'
s.center_lat, s.center_lon, s.size_km = lat, lon, size
s.quality = quality
s.time_of_day = hour

# online_access is read-only and False in factory/background mode: bypass the check for testing
from real_city_generator import addon  # noqa: E402

t = time.time()
op = addon.RCG_OT_generate
orig = getattr(bpy.app, "online_access", True)


class Ctx:
    pass


res = bpy.ops.rcg.generate() if orig else None
if not orig:
    # emulate execute without the online check
    import types
    self = types.SimpleNamespace(report=lambda lvl, msg: print("REPORT", lvl, msg))
    self.t0 = self.step_t0 = time.time()
    for name in ("work", "log", "prog", "finish", "status_text"):
        setattr(self, name, types.MethodType(getattr(op, name), self))
    self.opts = {k: getattr(s, k) for k in ("quality", "terrain", "buildings", "details", "roads", "sidewalks",
                                            "markings", "railways", "water", "green", "trees", "props", "cars",
                                            "surroundings")}
    self.mode, self.path, self.bbox = 'COORDS', "", s.bbox()
    self.cache = os.path.join(ROOT, ".cache")
    self.online, self.result, self.error, self.msg, self.frac, self.cancel_flag = True, None, None, "", 0, False
    self.work()
    res = self.finish(bpy.context)
print("generate:", res, "%.1fs" % (time.time() - t), s.status)

for o in bpy.data.objects:
    if o.type == 'MESH' and o.name.startswith("RCG_") and not o.name[4].isdigit():
        print("  %-24s faces=%d" % (o.name, len(o.data.polygons)))

sys.stdout.flush()
bpy.ops.wm.save_as_mainfile(filepath=os.path.splitext(out)[0] + ".blend")
print("saved blend", flush=True)
if os.environ.get("RCG_NORENDER"):
    sys.exit(0)
scene = bpy.context.scene
scene.render.resolution_x, scene.render.resolution_y = 1280, 720
scene.render.filepath = out
try:
    scene.eevee.taa_render_samples = 16
except AttributeError:
    pass
bpy.ops.render.render(write_still=True)
print("rendered", out)
bpy.ops.wm.save_as_mainfile(filepath=os.path.splitext(out)[0] + ".blend")
