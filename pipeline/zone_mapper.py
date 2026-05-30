"""
zone_mapper.py
Maps bounding box centroids to named store zones using polygon containment.
"""
import json
from typing import Optional, Dict, List, Tuple
from shapely.geometry import Point, Polygon
from config import settings


class ZoneMapper:
    def __init__(self, frame_width: int = 1280, frame_height: int = 720):
        self.frame_width = frame_width
        self.frame_height = frame_height
        raw_zones: Dict[str, List[List[float]]] = json.loads(settings.store_zones)

        # Convert normalised coords -> pixel polygons
        self.zones: Dict[str, Polygon] = {}
        for name, points in raw_zones.items():
            pixel_points = [
                (p[0] * frame_width, p[1] * frame_height) for p in points
            ]
            self.zones[name] = Polygon(pixel_points)

    def get_zone(self, cx: float, cy: float) -> str:
        """Return zone name for centroid (cx, cy) in pixels. Returns 'unknown' if outside all zones."""
        pt = Point(cx, cy)
        for name, poly in self.zones.items():
            if poly.contains(pt):
                return name
        return "unknown"

    def get_zone_from_bbox(self, x1: float, y1: float, x2: float, y2: float) -> str:
        """Use bottom-center of bbox as foot position."""
        cx = (x1 + x2) / 2
        cy = y2  # foot point
        return self.get_zone(cx, cy)

    def get_all_zones(self) -> List[str]:
        return list(self.zones.keys())

    def get_zone_bounds(self) -> Dict[str, Dict]:
        """Return zone bounding boxes for dashboard rendering."""
        result = {}
        for name, poly in self.zones.items():
            minx, miny, maxx, maxy = poly.bounds
            result[name] = {
                "x": minx / self.frame_width,
                "y": miny / self.frame_height,
                "w": (maxx - minx) / self.frame_width,
                "h": (maxy - miny) / self.frame_height,
                "label": name.replace("_", " ").title()
            }
        return result
