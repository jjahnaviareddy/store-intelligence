"""
routers/analytics.py
High-level analytics summary and conversion funnel.
"""
from fastapi import APIRouter
from analytics.aggregator import AnalyticsAggregator

router = APIRouter()
agg = AnalyticsAggregator()


@router.get("/summary")
def get_summary():
    """Full store analytics summary."""
    snap = agg.get_snapshot()
    return {
        "current_footfall": snap["footfall"],
        "total_visitors": agg.get_total_visitors(),
        "zone_analytics": agg.get_zone_analytics(),
        "conversions": agg.get_conversions(),
        "recent_anomalies": agg.get_anomalies(limit=5),
        "updated_at": snap["updated_at"]
    }


@router.get("/conversions")
def get_conversions():
    """Shelf-to-checkout conversion funnel metrics."""
    return agg.get_conversions()
