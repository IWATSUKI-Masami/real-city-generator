"""OpenStreetMap download and parsing (pure Python, no bpy)."""
import gzip
import os
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

USER_AGENT = "RealCityGenerator-Blender/1.0 (+https://www.openstreetmap.org/copyright)"

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]


def build_query(south, west, north, east):
    b = "%.7f,%.7f,%.7f,%.7f" % (south, west, north, east)
    parts = [
        'way["building"]', 'relation["building"]["type"="multipolygon"]',
        'way["building:part"]', 'relation["building:part"]["type"="multipolygon"]',
        'way["highway"]', 'way["railway"]', 'way["waterway"]',
        'way["natural"]', 'relation["natural"]["type"="multipolygon"]',
        'way["landuse"]', 'relation["landuse"]["type"="multipolygon"]',
        'way["leisure"]', 'relation["leisure"]["type"="multipolygon"]',
        'way["amenity"="parking"]', 'way["place"="square"]', 'way["area:highway"]',
        'way["man_made"~"bridge|pier"]',
        'node["natural"="tree"]',
        'node["highway"~"^(street_lamp|traffic_signals|crossing|stop)$"]',
        'node["amenity"="bench"]', 'node["emergency"="fire_hydrant"]',
    ]
    body = "".join("%s(%s);" % (p, b) for p in parts)
    return "[out:xml][timeout:300][maxsize:1073741824];(%s);(._;>;);out body qt;" % body


CACHE_VERSION = "v1"


def _cache_name(bbox):
    return "osm_%s_%.6f_%.6f_%.6f_%.6f.osm.gz" % ((CACHE_VERSION,) + tuple(bbox))


def find_cached(bbox, cache_dir, tol=2e-4):
    """Return a cached file whose area contains bbox (smallest one), if any."""
    s, w, n, e = bbox
    best = None
    try:
        names = os.listdir(cache_dir)
    except OSError:
        return None
    for name in names:
        if not (name.startswith("osm_%s_" % CACHE_VERSION) and name.endswith(".osm.gz")):
            continue
        try:
            cs, cw, cn, ce = [float(x) for x in name[len("osm_%s_" % CACHE_VERSION):-len(".osm.gz")].split("_")]
        except ValueError:
            continue
        if cs <= s + tol and cw <= w + tol and cn >= n - tol and ce >= e - tol:
            area = (cn - cs) * (ce - cw)
            if best is None or area < best[0]:
                best = (area, os.path.join(cache_dir, name))
    return best[1] if best else None


def fetch_overpass(bbox, cache_dir, log=print, cancel=None):
    """Download OSM data for bbox=(s,w,n,e). Returns raw XML bytes (cached)."""
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, _cache_name(bbox))
    cached = find_cached(bbox, cache_dir)
    if cached and os.path.getsize(cached) > 100:
        log("Using cached OSM data")
        with gzip.open(cached, "rb") as f:
            return f.read()
    query = build_query(*bbox)
    data = urllib.parse.urlencode({"data": query}).encode()
    last_err = None
    tries = 2
    for attempt in range(tries):
        for si, url in enumerate(OVERPASS_URLS):
            if cancel and cancel():
                raise RuntimeError("Cancelled")
            try:
                host = urllib.parse.urlparse(url).netloc
                msg = "Downloading OSM data: server %d/%d (%s), try %d/%d" % (
                    si + 1, len(OVERPASS_URLS), host, attempt + 1, tries)
                if last_err is not None:
                    msg += " - previous: %s" % _short_error(last_err)
                log(msg)
                req = urllib.request.Request(url, data=data, headers={
                    "User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
                raw = _download(req, 360, cancel)
                if b"<osm" not in raw[:2000]:
                    raise RuntimeError("Unexpected response: %r" % raw[:200])
                if b'<remark> runtime error' in raw[:5000]:
                    raise RuntimeError("Overpass runtime error (area too large or server busy)")
                with gzip.open(path, "wb") as f:
                    f.write(raw)
                log("Downloaded %.1f MB" % (len(raw) / 1e6))
                return raw
            except Exception as e:  # try next mirror
                if str(e) == "Cancelled":
                    raise
                last_err = e
                log("  failed: %s" % _short_error(e))
        if attempt < tries - 1:
            for _ in range(10):  # short pause before retrying all servers
                if cancel and cancel():
                    raise RuntimeError("Cancelled")
                time.sleep(0.5)
    raise RuntimeError("Could not download OSM data (servers busy, try again later): %s"
                       % _short_error(last_err))


def _short_error(e):
    import socket
    import urllib.error
    if isinstance(e, urllib.error.HTTPError):
        return "HTTP %d" % e.code
    reason = getattr(e, "reason", e)
    if isinstance(reason, (socket.timeout, TimeoutError)) or "timed out" in str(e):
        return "timeout"
    if isinstance(reason, ConnectionRefusedError):
        return "connection refused"
    if isinstance(reason, socket.gaierror):
        return "no internet / DNS error"
    if isinstance(e, urllib.error.URLError):
        return "connection failed"
    return str(e)[:60]


def _download(req, timeout, cancel):
    """urlopen in a helper thread so Esc (cancel) is honoured while waiting."""
    import threading
    box = {}

    def run():
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            box["raw"] = raw
        except Exception as e:
            box["err"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    while t.is_alive():
        t.join(0.5)
        if cancel and cancel():
            raise RuntimeError("Cancelled")
    if "err" in box:
        raise box["err"]
    return box["raw"]


class OSMData:
    def __init__(self):
        self.nodes = {}      # id -> (lat, lon)
        self.node_tags = {}  # id -> tags (only tagged nodes)
        self.ways = {}       # id -> (node_ids, tags)
        self.relations = {}  # id -> (members[(type, ref, role)], tags)
        self.bounds = None   # (s, w, n, e) if present


def parse_osm(source):
    """Parse OSM XML from bytes or a file path (.osm or .osm.gz)."""
    if isinstance(source, (bytes, bytearray)):
        import io
        fobj = io.BytesIO(source)
    elif str(source).endswith(".gz"):
        fobj = gzip.open(source, "rb")
    else:
        fobj = open(source, "rb")
    d = OSMData()
    try:
        cur_tags = None
        cur = None
        for event, el in ET.iterparse(fobj, events=("start", "end")):
            tag = el.tag
            if event == "start":
                if tag == "node":
                    cur = ("node", int(el.get("id")))
                    d.nodes[cur[1]] = (float(el.get("lat")), float(el.get("lon")))
                    cur_tags = {}
                elif tag == "way":
                    cur = ("way", int(el.get("id")), [])
                    cur_tags = {}
                elif tag == "relation":
                    cur = ("relation", int(el.get("id")), [])
                    cur_tags = {}
                elif tag == "nd" and cur and cur[0] == "way":
                    cur[2].append(int(el.get("ref")))
                elif tag == "member" and cur and cur[0] == "relation":
                    cur[2].append((el.get("type"), int(el.get("ref")), el.get("role") or ""))
                elif tag == "tag" and cur_tags is not None:
                    cur_tags[el.get("k")] = el.get("v")
                elif tag == "bounds":
                    try:
                        d.bounds = (float(el.get("minlat")), float(el.get("minlon")),
                                    float(el.get("maxlat")), float(el.get("maxlon")))
                    except (TypeError, ValueError):
                        pass
            else:
                if tag == "node" and cur:
                    if cur_tags:
                        d.node_tags[cur[1]] = cur_tags
                    cur, cur_tags = None, None
                elif tag == "way" and cur:
                    d.ways[cur[1]] = (cur[2], cur_tags)
                    cur, cur_tags = None, None
                elif tag == "relation" and cur:
                    d.relations[cur[1]] = (cur[2], cur_tags)
                    cur, cur_tags = None, None
                el.clear()
    finally:
        fobj.close()
    return d


def join_rings(segments):
    """Join open node-id lists into closed rings. Returns list of closed lists."""
    rings = []
    open_segs = []
    for s in segments:
        if len(s) < 2:
            continue
        if s[0] == s[-1]:
            rings.append(list(s))
        else:
            open_segs.append(list(s))
    while open_segs:
        cur = open_segs.pop()
        changed = True
        while cur[0] != cur[-1] and changed:
            changed = False
            for i, s in enumerate(open_segs):
                if s[0] == cur[-1]:
                    cur = cur + s[1:]
                elif s[-1] == cur[-1]:
                    cur = cur + s[-2::-1]
                elif s[-1] == cur[0]:
                    cur = s + cur[1:]
                elif s[0] == cur[0]:
                    cur = s[::-1] + cur[1:]
                else:
                    continue
                open_segs.pop(i)
                changed = True
                break
        if cur[0] == cur[-1] and len(cur) >= 4:
            rings.append(cur)
    return rings


def iter_areas(d):
    """Yield (id, tags, outers, inners) with rings as lists of node ids.

    Covers closed ways and multipolygon relations. Outer ways of a multipolygon
    that carry no own tags are not yielded separately.
    """
    used_as_outer = set()
    for rid, (members, tags) in d.relations.items():
        if tags.get("type") != "multipolygon":
            continue
        outer_segs = [d.ways[r][0] for t, r, role in members
                      if t == "way" and r in d.ways and role in ("outer", "")]
        inner_segs = [d.ways[r][0] for t, r, role in members
                      if t == "way" and r in d.ways and role == "inner"]
        for t, r, role in members:
            if t == "way" and role in ("outer", ""):
                used_as_outer.add(r)
        outers = join_rings(outer_segs)
        if outers:
            yield ("r%d" % rid, tags, outers, join_rings(inner_segs))
    for wid, (nds, tags) in d.ways.items():
        if len(nds) >= 4 and nds[0] == nds[-1] and tags:
            if wid in used_as_outer and not _is_area_tagged(tags):
                continue
            yield ("w%d" % wid, tags, [nds], [])


_AREA_KEYS = ("building", "building:part", "landuse", "leisure", "natural", "amenity",
              "water", "place", "area:highway", "man_made")


def _is_area_tagged(tags):
    return any(k in tags for k in _AREA_KEYS)
