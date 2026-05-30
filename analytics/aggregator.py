"""
aggregator.py
Consumes events and maintains aggregated analytics in Redis.
All metrics are stored as Redis hashes/sorted sets for O(1) reads.
"""
import json
import time
import redis
from loguru import logger
from config import settings


REDIS_KEYS = {
    "snapshot":       "analytics:snapshot",
    "zone_dwell":     "analytics:zone_dwell",        # zone -> total dwell seconds
    "zone_visits":    "analytics:zone_visits",        # zone -> visit count
    "zone_current":   "analytics:zone_current",       # zone -> current people count
    "hourly_footfall":"analytics:hourly_footfall",    # hour_bucket -> count
    "daily_footfall": "analytics:daily_footfall",     # day_bucket -> count
    "anomalies":      "analytics:anomalies",          # list of recent anomaly JSON
    "conversions":    "analytics:conversions",        # shelf_visits, checkout_visits
    "total_visitors": "analytics:total_visitors",     # counter
}


class AnalyticsAggregator:
    def __init__(self):
        self.client = redis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            db=settings.redis_db,
            decode_responses=True
        )

    def process_event(self, event: dict):
        etype = event.get("event_type")
        zone = event.get("zone", "unknown")
        ts = event.get("timestamp", time.time())

        if etype == "person_entered":
            self.client.incr(REDIS_KEYS["total_visitors"])
            self._inc_hourly(ts)
            self._inc_daily(ts)

        elif etype == "zone_entered":
            self.client.hincrby(REDIS_KEYS["zone_visits"], zone, 1)
            # Track conversion funnel
            if zone in ("shelf_a", "shelf_b", "shelf_c"):
                self.client.hincrby(REDIS_KEYS["conversions"], "shelf_visits", 1)
            elif zone == "checkout":
                self.client.hincrby(REDIS_KEYS["conversions"], "checkout_visits", 1)

        elif etype == "zone_exited":
            dwell = float(event.get("metadata", {}).get("dwell_seconds", 0))
            if dwell > 0:
                self.client.hincrbyfloat(REDIS_KEYS["zone_dwell"], zone, dwell)

        elif etype == "anomaly_detected":
            anomaly_data = json.dumps({
                "timestamp": ts,
                "zone": zone,
                "type": event.get("metadata", {}).get("anomaly_type", "unknown"),
                "severity": event.get("metadata", {}).get("severity", "medium"),
                "description": event.get("metadata", {}).get("description", "")
            })
            self.client.lpush(REDIS_KEYS["anomalies"], anomaly_data)
            self.client.ltrim(REDIS_KEYS["anomalies"], 0, 99)  # Keep last 100

    def update_snapshot(self, footfall: int, zone_counts: dict):
        """Called every frame to update live snapshot."""
        snapshot = {
            "footfall": footfall,
            "zone_counts": json.dumps(zone_counts),
            "updated_at": time.time()
        }
        self.client.hset(REDIS_KEYS["snapshot"], mapping=snapshot)
        self.client.hset(REDIS_KEYS["zone_current"], mapping={k: v for k, v in zone_counts.items()})

    def get_snapshot(self) -> dict:
        raw = self.client.hgetall(REDIS_KEYS["snapshot"])
        if not raw:
            return {"footfall": 0, "zone_counts": {}, "updated_at": None}
        zone_counts = json.loads(raw.get("zone_counts", "{}"))
        return {
            "footfall": int(raw.get("footfall", 0)),
            "zone_counts": zone_counts,
            "updated_at": float(raw.get("updated_at", 0))
        }

    def get_zone_analytics(self) -> dict:
        dwell = self.client.hgetall(REDIS_KEYS["zone_dwell"])
        visits = self.client.hgetall(REDIS_KEYS["zone_visits"])
        current = self.client.hgetall(REDIS_KEYS["zone_current"])
        zones = set(list(dwell.keys()) + list(visits.keys()))
        result = {}
        for z in zones:
            v = int(visits.get(z, 0))
            d = float(dwell.get(z, 0))
            result[z] = {
                "visits": v,
                "total_dwell_seconds": round(d, 2),
                "avg_dwell_seconds": round(d / v, 2) if v > 0 else 0,
                "current_count": int(current.get(z, 0))
            }
        return result

    def get_hourly_footfall(self) -> list:
        raw = self.client.hgetall(REDIS_KEYS["hourly_footfall"])
        result = [{"hour": k, "count": int(v)} for k, v in raw.items()]
        result.sort(key=lambda x: x["hour"])
        return result[-24:]  # Last 24 hours

    def get_conversions(self) -> dict:
        raw = self.client.hgetall(REDIS_KEYS["conversions"])
        shelf = int(raw.get("shelf_visits", 0))
        checkout = int(raw.get("checkout_visits", 0))
        rate = round((checkout / shelf * 100), 2) if shelf > 0 else 0
        return {
            "shelf_visits": shelf,
            "checkout_visits": checkout,
            "conversion_rate_pct": rate
        }

    def get_anomalies(self, limit: int = 20) -> list:
        raw = self.client.lrange(REDIS_KEYS["anomalies"], 0, limit - 1)
        return [json.loads(r) for r in raw]

    def get_total_visitors(self) -> int:
        v = self.client.get(REDIS_KEYS["total_visitors"])
        return int(v) if v else 0

    def _inc_hourly(self, ts: float):
        import datetime
        dt = datetime.datetime.fromtimestamp(ts)
        bucket = dt.strftime("%Y-%m-%d %H:00")
        self.client.hincrby(REDIS_KEYS["hourly_footfall"], bucket, 1)

    def _inc_daily(self, ts: float):
        import datetime
        dt = datetime.datetime.fromtimestamp(ts)
        bucket = dt.strftime("%Y-%m-%d")
        self.client.hincrby(REDIS_KEYS["daily_footfall"], bucket, 1)
