"""
routers/zones.py
Zone-level analytics: heatmap, dwell, current counts, queue status.
"""
from fastapi import APIRouter
from analytics.aggregator import AnalyticsAggregator
from pipeline.zone_mapper import ZoneMapper
from config import settings

router = APIRouter()
agg = AnalyticsAggregator()
zm = ZoneMapper()


@router.get("/heatmap")
def get_heatmap():
    """Dwell-time heatmap per zone (normalised 0-1 intensity)."""
    zone_data = agg.get_zone_analytics()
    max_dwell = max((v["total_dwell_seconds"] for v in zone_data.values()), default=1) or 1
    heatmap = {}
    for zone, data in zone_data.items():
        heatmap[zone] = {
            **data,
            "intensity": round(data["total_dwell_seconds"] / max_dwell, 4)
        }
    return {"heatmap": heatmap}


@router.get("/layout")
def get_zone_layout():
    """Zone bounding boxes for dashboard rendering (normalised coords)."""
    return {"zones": zm.get_zone_bounds()}


@router.get("/current")
def get_zone_current_counts():
    """Current people count per zone."""
    snap = agg.get_snapshot()
    return {"zone_counts": snap["zone_counts"]}


@router.get("/{zone}/queue")
def get_zone_queue(zone: str):
    """Current queue length for a specific zone."""
    snap = agg.get_snapshot()
    counts = snap.get("zone_counts", {})
    count = counts.get(zone, 0)
    alert = False
    if zone in ("checkout", "billing") and count >= settings.queue_alert_threshold:
        alert = True
    return {
        "zone": zone,
        "queue_length": count,
        "alert": alert,
        "threshold": settings.queue_alert_threshold
    }
