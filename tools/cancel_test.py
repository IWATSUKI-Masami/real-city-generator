"""Cancel test (Blender, background): blender -b --factory-startup --python tools/cancel_test.py"""
import os
import sys
import threading
import time
import types

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import real_city_generator as rcg  # noqa: E402
from real_city_generator import addon, osm  # noqa: E402

rcg.register()
s = bpy.context.scene.rcg

# 1) a download that never answers is cancelled by the Cancel button
osm.OVERPASS_URLS = ["http://10.255.255.1/api"]  # unroutable: connection hangs
op = addon.RCG_OT_generate
job = types.SimpleNamespace(report=lambda lvl, msg: print("REPORT", lvl, msg))
for name in ("work", "log", "prog", "finish", "status_text", "request_cancel"):
    setattr(job, name, types.MethodType(getattr(op, name), job))
job.opts = {k: getattr(s, k) for k in ("quality", "terrain", "buildings", "details", "roads", "sidewalks",
                                       "markings", "railways", "water", "green", "trees", "props", "cars",
                                       "surroundings")}
job.mode, job.path, job.bbox = 'COORDS', "", (1.0, 1.0, 1.002, 1.002)
job.cache = os.path.join(ROOT, ".cache", "cancel_test")
job.online, job.result, job.error, job.msg, job.frac, job.cancel_flag = True, None, None, "", 0, False
job.t0 = job.step_t0 = time.time()
job.thread = threading.Thread(target=job.work, daemon=True)
job.thread.start()
addon._job = job
s.running = True
time.sleep(2)
t = time.time()
bpy.ops.rcg.cancel()
job.thread.join(5)
print("thread stopped:", not job.thread.is_alive(), "in %.2fs" % (time.time() - t))
job.finish(bpy.context)
print("status:", s.status, "| running:", s.running, "| _job:", addon._job)

# 2) a stuck 'running' state with no job is cleared by Cancel
s.running = True
addon._job = None
bpy.ops.rcg.cancel()
print("stale state cleared:", not s.running, "| status:", s.status)
