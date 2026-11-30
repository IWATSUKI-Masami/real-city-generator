"""Re-light a generated .blend and render a preview.

blender -b file.blend --python tools/relight_test.py -- OUT.png HOUR SKY_STRENGTH [CAMERA]
"""
import os
import sys

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import real_city_generator as rcg  # noqa: E402
from real_city_generator import scene_setup  # noqa: E402

a = sys.argv[sys.argv.index("--") + 1:]
out, hour, sky = a[0], float(a[1]), float(a[2])
cam = a[3] if len(a) > 3 else "HERO"
rcg.register()
s = bpy.context.scene.rcg
s.time_of_day = hour
s.sky_strength = sky
scene_setup.setup_lighting(bpy.context, s)
{"HERO": scene_setup.hero_camera, "WALK": scene_setup.walk_camera, "ORBIT": scene_setup.orbit_camera}[cam](
    bpy.context)
sc = bpy.context.scene
sc.render.resolution_x, sc.render.resolution_y = 1280, 720
try:
    sc.eevee.taa_render_samples = int(os.environ.get("RCG_SAMPLES", "16"))
except AttributeError:
    pass
sc.render.filepath = out
bpy.ops.render.render(write_still=True)
