"""Geographic helpers (pure Python, no bpy)."""
import math

EARTH_R = 6378137.0


class Projector:
    """Local tangent-plane projection around a center point (meters).

    X = east, Y = north. Accurate enough for areas of a few km.
    """

    def __init__(self, lat0, lon0):
        self.lat0 = lat0
        self.lon0 = lon0
        self.kx = math.cos(math.radians(lat0)) * EARTH_R * math.pi / 180.0
        self.ky = EARTH_R * math.pi / 180.0

    def to_xy(self, lat, lon):
        return ((lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky)

    def to_latlon(self, x, y):
        return (self.lat0 + y / self.ky, self.lon0 + x / self.kx)


def bbox_size_m(south, west, north, east):
    lat0 = (south + north) * 0.5
    w = (east - west) * math.cos(math.radians(lat0)) * EARTH_R * math.pi / 180.0
    h = (north - south) * EARTH_R * math.pi / 180.0
    return abs(w), abs(h)


def bbox_from_center(lat, lon, size_km):
    half = size_km * 500.0
    dlat = half / (EARTH_R * math.pi / 180.0)
    dlon = half / (math.cos(math.radians(lat)) * EARTH_R * math.pi / 180.0)
    return (lat - dlat, lon - dlon, lat + dlat, lon + dlon)


def is_left_hand_traffic(lat, lon):
    """Very rough lookup of left-hand-traffic regions."""
    boxes = [
        (49.8, -8.7, 60.9, 1.8),     # UK
        (51.3, -10.7, 55.5, -5.9),   # Ireland
        (24.0, 122.9, 45.6, 146.0),  # Japan
        (-44.0, 112.0, -10.0, 154.0),  # Australia
        (-47.5, 166.0, -34.0, 179.0),  # New Zealand
        (6.0, 68.0, 35.5, 97.5),     # India / Sri Lanka region
        (-35.0, 16.0, -22.0, 33.0),  # South Africa
        (1.1, 103.6, 1.5, 104.1),    # Singapore
        (22.1, 113.8, 22.6, 114.4),  # Hong Kong
        (0.8, 99.5, 6.8, 104.5),     # Malaysia
        (-11.0, 95.0, 6.0, 141.0),   # Indonesia
        (5.5, 97.3, 20.5, 105.7),    # Thailand
    ]
    for s, w, n, e in boxes:
        if s <= lat <= n and w <= lon <= e:
            return True
    return False


def region_of(lat, lon):
    """Return a coarse architectural region key."""
    if 24 <= lat <= 46 and 122 <= lon <= 146:
        return "japan"
    if 18 <= lat <= 54 and 73 <= lon <= 135:
        return "east_asia"
    if 35 <= lat <= 72 and -11 <= lon <= 40:
        if lat < 45:
            return "mediterranean"
        return "europe"
    if 15 <= lat <= 72 and -170 <= lon <= -50:
        return "north_america"
    if -56 <= lat < 15 and -95 <= lon <= -30:
        return "latin_america"
    if 12 <= lat <= 42 and 25 <= lon <= 63:
        return "middle_east"
    return "generic"
