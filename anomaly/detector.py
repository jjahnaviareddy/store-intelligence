"""
anomaly_detector.py
Rule-based anomaly detection on live zone state and event stream.
Designed to be explainable and low-latency — no ML overhead needed here.
"""
import time
from typing import Dict, List
from dataclasses import dataclass, field
from loguru import logger
from config import settings


@dataclass
class ZoneHistory:
    zone: str
    high_since: float = 0.0
    queue_high_since: float = 0.0
    alerted_surge: bool = False
    alerted_queue: bool = False


def make_anomaly_event(anomaly_type: str, zone: str, severity: str, description: str) -> dict:
    return {
        "event_type": "anomaly_detected",
        "track_id": -1,
        "zone": zone,
        "timestamp": time.time(),
        "store_id": settings.store_id,
        "camera_id": settings.camera_id,
        "metadata": {
            "anomaly_type": anomaly_type,
            "severity": severity,
            "description": description
        }
    }


class AnomalyDetector:
    def __init__(self):
        self.zone_history: Dict[str, ZoneHistory] = {}

    def check(self, zone_counts: Dict[str, int], events: List[dict]) -> List[dict]:
        """
        zone_counts: current number of people per zone
        events: events generated this frame
        Returns list of anomaly events.
        """
        anomalies = []
        now = time.time()

        for zone, count in zone_counts.items():
            if zone not in self.zone_history:
                self.zone_history[zone] = ZoneHistory(zone=zone)
            hist = self.zone_history[zone]

            # --- Crowd Surge ---
            if count >= settings.crowd_surge_threshold:
                if hist.high_since == 0.0:
                    hist.high_since = now
                    hist.alerted_surge = False
                elif (now - hist.high_since) > 30 and not hist.alerted_surge:
                    anomalies.append(make_anomaly_event(
                        "crowd_surge", zone, "high",
                        f"Zone '{zone}' has {count} people for >30s. Capacity threshold: {settings.crowd_surge_threshold}."
                    ))
                    hist.alerted_surge = True
                    logger.warning(f"ANOMALY: Crowd surge in {zone} ({count} people)")
            else:
                hist.high_since = 0.0
                hist.alerted_surge = False

            # --- Queue Alert (checkout/billing zones) ---
            if zone in ("checkout", "billing") and count >= settings.queue_alert_threshold:
                if hist.queue_high_since == 0.0:
                    hist.queue_high_since = now
                    hist.alerted_queue = False
                elif (now - hist.queue_high_since) > settings.queue_alert_duration_seconds and not hist.alerted_queue:
                    anomalies.append(make_anomaly_event(
                        "queue_buildup", zone, "medium",
                        f"Queue in '{zone}' has {count} people for >{settings.queue_alert_duration_seconds}s. Open more counters."
                    ))
                    hist.alerted_queue = True
                    logger.warning(f"ANOMALY: Queue buildup in {zone} ({count} people)")
            elif zone in ("checkout", "billing"):
                hist.queue_high_since = 0.0
                hist.alerted_queue = False

        # --- Loitering (already emitted by event_generator, escalate here) ---
        for event in events:
            if event.get("event_type") == "loitering_detected":
                zone = event.get("zone", "unknown")
                dwell = event.get("metadata", {}).get("dwell_seconds", 0)
                anomalies.append(make_anomaly_event(
                    "loitering", zone, "low",
                    f"Track {event['track_id']} loitering in '{zone}' for {dwell:.0f}s."
                ))

        return anomalies

    def reset_zone(self, zone: str):
        if zone in self.zone_history:
            del self.zone_history[zone]
