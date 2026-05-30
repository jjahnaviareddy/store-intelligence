"""
routers/anomalies.py
Anomaly event endpoints.
"""
from fastapi import APIRouter, Query
from analytics.aggregator import AnalyticsAggregator

router = APIRouter()
agg = AnalyticsAggregator()


@router.get("/recent")
def get_recent_anomalies(limit: int = Query(default=20, le=100)):
    """Most recent anomaly events."""
    return {"anomalies": agg.get_anomalies(limit=limit)}


@router.get("/summary")
def get_anomaly_summary():
    """Count of anomalies grouped by type."""
    anomalies = agg.get_anomalies(limit=100)
    summary: dict = {}
    for a in anomalies:
        atype = a.get("type", "unknown")
        summary[atype] = summary.get(atype, 0) + 1
    return {"summary": summary, "total": len(anomalies)}
