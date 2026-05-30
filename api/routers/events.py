"""
routers/events.py
Raw event stream access for debugging and audit.
"""
from fastapi import APIRouter, Query
from streaming.redis_publisher import RedisPublisher

router = APIRouter()
pub = RedisPublisher()


@router.get("/recent")
def get_recent_events(limit: int = Query(default=50, le=200)):
    """Last N events from the Redis stream."""
    return {"events": pub.get_recent_events(count=limit)}
