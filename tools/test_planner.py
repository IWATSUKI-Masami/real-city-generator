"""Run the download + planning pipeline outside Blender.

  python tools/test_planner.py 35.6595 139.7005 0.6 BALANCED
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from real_city_generator import osm, elevation, planner, geo  # noqa: E402


def main():
    lat, lon, size = float(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3])
    quality = sys.argv[4] if len(sys.argv) > 4 else "BALANCED"
    cache = os.path.join(ROOT, ".cache")
    bbox = geo.bbox_from_center(lat, lon, size)
    t = time.time()
    raw = osm.fetch_overpass(bbox, cache)
    d = osm.parse_osm(raw)
    print("parsed: %d nodes %d ways %d relations (%.1fs)" % (len(d.nodes), len(d.ways), len(d.relations), time.time() - t))
    t = time.time()
    sampler = elevation.ElevationSampler(bbox, cache)
    print("elevation zoom %d (%.1fs)" % (sampler.z, time.time() - t))
    t = time.time()
    p = planner.CityPlanner(d, bbox, sampler, {"quality": quality}).run()
    print("planned in %.1fs" % (time.time() - t))
    for k, m in p.meshes.items():
        assert len(m.mats) == len(m.faces)
        if m.uvs is not None:
            assert all(len(u) == len(f) for u, f in zip(m.uvs, m.faces))
        nv = len(m.verts)
        assert all(0 <= i < nv for f in m.faces for i in f), k
        print("  mesh %-13s verts=%7d faces=%7d" % (k, nv, len(m.faces)))
    for k, s in p.scatters.items():
        print("  scatter %-10s %d" % (k, len(s)))
    print({k: v for k, v in p.meta.items() if k != "flyover"})


if __name__ == "__main__":
    main()
