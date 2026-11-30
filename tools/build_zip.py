"""Package the add-on as an installable zip (dist/real_city_generator-<version>.zip)."""
import os
import re
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "real_city_generator")

with open(os.path.join(SRC, "blender_manifest.toml"), encoding="utf-8") as f:
    version = re.search(r'^version\s*=\s*"([^"]+)"', f.read(), re.M).group(1)
os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
out = os.path.join(ROOT, "dist", "real_city_generator-%s.zip" % version)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for dp, dn, fn in os.walk(SRC):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for name in fn:
            if name.endswith(".pyc"):
                continue
            full = os.path.join(dp, name)
            z.write(full, os.path.relpath(full, SRC))
    z.write(os.path.join(ROOT, "LICENSE"), "LICENSE")
print(out)
