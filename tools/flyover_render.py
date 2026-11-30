"""Render the Flyover camera animation of a generated .blend as a PNG sequence.

blender -b city.blend --python tools/flyover_render.py -- OUT_DIR HOUR FRAMES [FRAME_LIST]
FRAME_LIST (optional, e.g. "1,150,300") renders only those frames for a preview.
"""
import os
import sys
import time

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import maptocity as rcg  # noqa: E402
from maptocity import scene_setup  # noqa: E402

a = sys.argv[sys.argv.index("--") + 1:]
out_dir, hour, frames = a[0], float(a[1]), int(a[2])
only = [int(x) for x in a[3].split(",")] if len(a) > 3 else None
rcg.register()
s = bpy.context.scene.rcg
s.time_of_day = hour
scene_setup.setup_lighting(bpy.context, s)
scene_setup.flyover_camera(bpy.context, frames=frames)
sc = bpy.context.scene
sc.render.fps = 30
sc.render.resolution_x, sc.render.resolution_y = int(os.environ.get("RCG_W", "1280")), int(os.environ.get("RCG_H", "720"))
try:
    sc.eevee.taa_render_samples = int(os.environ.get("RCG_SAMPLES", "16"))
except AttributeError:
    pass
sc.render.image_settings.file_format = 'PNG'
os.makedirs(out_dir, exist_ok=True)
for f in (only or range(sc.frame_start, sc.frame_start + frames)):
    t = time.time()
    sc.frame_set(f)
    sc.render.filepath = os.path.join(out_dir, "f%04d.png" % f)
    bpy.ops.render.render(write_still=True)
    print("frame %d %.1fs" % (f, time.time() - t), flush=True)
