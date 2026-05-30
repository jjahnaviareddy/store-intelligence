"""
event_generator.py
Converts raw frame-level tracking data into meaningful store events.
Maintains per-track state to detect transitions and dwell.
"""
import time
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from loguru import logger
from config import settings


@dataclass
class TrackState:
    track_id: int
    current_zone: str = "unknown"
    zone_entry_time: float = field(default_factory=time.time)
    first_seen: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    dwell_alerted: bool = False
    loiter_alerted: bool = False
    zones_visited: List[str] = field(default_factory=list)


def make_event(event_type: str, track_id: int, zone: str, metadata: Dict = None) -> Dict:
    return {
        "event_type": event_type,
        "track_id": track_id,
        "zone": zone,
        "timestamp": time.time(),
        "store_id": settings.store_id,
        "camera_id": settings.camera_id,
        "metadata": metadata or {}
    }


class EventGenerator:
    def __init__(self):
        self.track_states: Dict[int, TrackState] = {}
        self.active_track_ids: set = set()

    def process_frame(self, tracked_objects: List[Dict], current_time: float = None) -> List[Dict]:
        """
        Given tracked objects for a frame, return list of events.
        """
        if current_time is None:
            current_time = time.time()

        events = []
        current_ids = {obj["track_id"] for obj in tracked_objects}

        # Detect exits (tracks present last frame but not this one)
        for tid in (self.active_track_ids - current_ids):
            if tid in self.track_states:
                state = self.track_states[tid]
                dwell = current_time - state.zone_entry_time
                events.append(make_event("person_exited", tid, state.current_zone, {
                    "dwell_seconds": round(dwell, 2),
                    "zones_visited": state.zones_visited,
                    "session_seconds": round(current_time - state.first_seen, 2)
                }))
                del self.track_states[tid]

        # Process current detections
        for obj in tracked_objects:
            tid = obj["track_id"]
            zone = obj.get("zone", "unknown")

            if tid not in self.track_states:
                # New person
                state = TrackState(track_id=tid, current_zone=zone,
                                   zone_entry_time=current_time,
                                   first_seen=current_time,
                                   last_seen=current_time,
                                   zones_visited=[zone])
                self.track_states[tid] = state
                events.append(make_event("person_entered", tid, zone))
            else:
                state = self.track_states[tid]
                state.last_seen = current_time

                # Zone transition
                if zone != state.current_zone and zone != "unknown":
                    dwell = current_time - state.zone_entry_time
                    events.append(make_event("zone_exited", tid, state.current_zone, {
                        "dwell_seconds": round(dwell, 2)
                    }))
                    events.append(make_event("zone_entered", tid, zone))
                    state.current_zone = zone
                    state.zone_entry_time = current_time
                    state.dwell_alerted = False
                    state.loiter_alerted = False
                    if zone not in state.zones_visited:
                        state.zones_visited.append(zone)

                # Dwell detection
                dwell = current_time - state.zone_entry_time
                if dwell >= settings.dwell_threshold_seconds and not state.dwell_alerted:
                    events.append(make_event("dwell_started", tid, zone, {
                        "dwell_seconds": round(dwell, 2)
                    }))
                    state.dwell_alerted = True

                # Loitering (in entrance/exit zones too long)
                if zone in ("entrance", "exit", "unknown"):
                    if dwell >= settings.loitering_threshold_seconds and not state.loiter_alerted:
                        events.append(make_event("loitering_detected", tid, zone, {
                            "dwell_seconds": round(dwell, 2)
                        }))
                        state.loiter_alerted = True

        self.active_track_ids = current_ids
        return events

    def get_active_count(self) -> int:
        return len(self.track_states)

    def get_zone_counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for state in self.track_states.values():
            counts[state.current_zone] = counts.get(state.current_zone, 0) + 1
        return counts
