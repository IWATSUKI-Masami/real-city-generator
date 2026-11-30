"""Real elevation from AWS Terrain Tiles (Terrarium encoding). Pure Python."""
import math
import os
import struct
import urllib.request
import zlib

from .osm import USER_AGENT

TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


def decode_png(data):
    """Minimal PNG decoder for 8-bit RGB/RGBA non-interlaced images."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos = 8
    idat = []
    w = h = ctype = depth = None
    while pos < len(data):
        length, ctag = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctag == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            if depth != 8 or ctype not in (2, 6) or interlace:
                raise ValueError("unsupported PNG format")
        elif ctag == b"IDAT":
            idat.append(chunk)
        elif ctag == b"IEND":
            break
    raw = zlib.decompress(b"".join(idat))
    bpp = 3 if ctype == 2 else 4
    stride = w * bpp
    out = bytearray(h * stride)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        ft = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa = abs(b - c)
                pb = abs(a - c)
                pc = abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return w, h, bpp, out


def lonlat_to_tile(lon, lat, z):
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    lr = math.radians(lat)
    y = (1.0 - math.asinh(math.tan(lr)) / math.pi) / 2.0 * n
    return x, y


def _fetch_tile(z, x, y, cache_dir):
    path = os.path.join(cache_dir, "terrarium_%d_%d_%d.png" % (z, x, y))
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    req = urllib.request.Request(TILE_URL.format(z=z, x=x, y=y), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    os.makedirs(cache_dir, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return data


class ElevationSampler:
    """Bilinear sampler over a mosaic of terrarium tiles covering a bbox."""

    def __init__(self, bbox, cache_dir, log=print, max_tiles=16, cancel=None):
        s, w, n, e = bbox
        z = 15
        while z > 8:
            x0, y0 = lonlat_to_tile(w, n, z)
            x1, y1 = lonlat_to_tile(e, s, z)
            if (int(x1) - int(x0) + 1) * (int(y1) - int(y0) + 1) <= max_tiles:
                break
            z -= 1
        self.z = z
        self.tx0, self.ty0 = int(x0), int(y0)
        ntx, nty = int(x1) - self.tx0 + 1, int(y1) - self.ty0 + 1
        self.size = 256
        self.W, self.H = ntx * 256, nty * 256
        self.grid = [0.0] * (self.W * self.H)
        log("Downloading elevation (%d tiles, zoom %d) ..." % (ntx * nty, z))
        for ty in range(nty):
            for tx in range(ntx):
                if cancel and cancel():
                    raise RuntimeError("Cancelled")
                data = _fetch_tile(z, self.tx0 + tx, self.ty0 + ty, cache_dir)
                tw, th, bpp, px = decode_png(data)
                for py in range(th):
                    row = (ty * 256 + py) * self.W + tx * 256
                    base = py * tw * bpp
                    for pxi in range(tw):
                        i = base + pxi * bpp
                        self.grid[row + pxi] = px[i] * 256.0 + px[i + 1] + px[i + 2] / 256.0 - 32768.0

    def sample(self, lat, lon):
        fx, fy = lonlat_to_tile(lon, lat, self.z)
        px = (fx - self.tx0) * 256.0 - 0.5
        py = (fy - self.ty0) * 256.0 - 0.5
        px = min(max(px, 0.0), self.W - 1.001)
        py = min(max(py, 0.0), self.H - 1.001)
        ix, iy = int(px), int(py)
        ax, ay = px - ix, py - iy
        g, W = self.grid, self.W
        i = iy * W + ix
        a = g[i] * (1 - ax) + g[i + 1] * ax
        b = g[i + W] * (1 - ax) + g[i + W + 1] * ax
        return a * (1 - ay) + b * ay


class FlatSampler:
    def sample(self, lat, lon):
        return 0.0
