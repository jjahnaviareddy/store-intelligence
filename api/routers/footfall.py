"""
routers/footfall.py
Endpoints for live and historical footfall data.
"""
from fastapi import APIRouter
from analytics.aggregator import AnalyticsAggregator

router = APIRouter()
agg = AnalyticsAggregator()


@router.get("/current")
def get_current_footfall():
    """Current number of people inside the store."""
    snap = agg.get_snapshot()
    return {
        "store_id": "store_001",
        "current_footfall": snap["footfall"],
        "updated_at": snap["updated_at"]
    }


@router.get("/total")
def get_total_visitors():
    """Total unique visitors since tracking began."""
    return {"total_visitors": agg.get_total_visitors()}


@router.get("/timeseries")
def get_footfall_timeseries():
    """Hourly footfall counts for the last 24 hours."""
    return {"timeseries": agg.get_hourly_footfall()}
