"""
tests/test_pipeline.py
Unit tests for zone mapping, event generation, anomaly detection.
Run with: pytest tests/ -v
"""
import pytest
import time
from unittest.mock import MagicMock, patch

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline.zone_mapper import ZoneMapper
from pipeline.tracker import ByteTracker
from pipeline.event_generator import EventGenerator
from anomaly.detector import AnomalyDetector


# ── ZoneMapper ────────────────────────────────────────────────────────────────

class TestZoneMapper:
    def setup_method(self):
        self.zm = ZoneMapper(frame_width=1280, frame_height=720)

    def test_entrance_zone(self):
        # Centre of entrance zone (top-left area)
        zone = self.zm.get_zone(100, 50)
        assert zone == "entrance"

    def test_shelf_a_zone(self):
        zone = self.zm.get_zone(100, 300)
        assert zone == "shelf_a"

    def test_checkout_zone(self):
        zone = self.zm.get_zone(200, 600)
        assert zone == "checkout"

    def test_exit_zone(self):
        zone = self.zm.get_zone(640, 680)
        assert zone == "exit"

    def test_zone_bounds_keys(self):
        bounds = self.zm.get_zone_bounds()
        assert "entrance" in bounds
        assert "checkout" in bounds
        for v in bounds.values():
            assert "x" in v and "y" in v and "w" in v and "h" in v

    def test_bbox_zone_mapping(self):
        # Person standing in shelf_a area — foot point (bottom-centre) at (80, 280)
        # shelf_a covers x:0-384, y:108-396 in 1280x720
        zone = self.zm.get_zone_from_bbox(50, 150, 110, 280)
        assert zone in ("shelf_a", "entrance", "unknown")


# ── ByteTracker ───────────────────────────────────────────────────────────────

class TestByteTracker:
    def setup_method(self):
        self.tracker = ByteTracker()

    def test_new_track_created(self):
        dets = [(100, 100, 160, 240, 0.9)]
        results = self.tracker.update(dets)
        assert len(results) == 1
        assert results[0]["track_id"] == 1 or results[0]["track_id"] > 0

    def test_track_persists_across_frames(self):
        dets = [(100, 100, 160, 240, 0.9)]
        r1 = self.tracker.update(dets)
        r2 = self.tracker.update(dets)
        assert r1[0]["track_id"] == r2[0]["track_id"]

    def test_track_removed_after_disappearing(self):
        dets = [(100, 100, 160, 240, 0.9)]
        self.tracker.update(dets)
        # Simulate max_missed frames of no detections
        for _ in range(15):
            self.tracker.update([])
        assert len(self.tracker.tracks) == 0

    def test_multiple_tracks(self):
        dets = [
            (100, 100, 160, 240, 0.9),
            (500, 200, 560, 340, 0.85),
        ]
        results = self.tracker.update(dets)
        assert len(results) == 2
        ids = {r["track_id"] for r in results}
        assert len(ids) == 2


# ── EventGenerator ────────────────────────────────────────────────────────────

class TestEventGenerator:
    def setup_method(self):
        self.gen = EventGenerator()
        self.t = time.time()

    def _make_obj(self, tid, zone):
        return {"track_id": tid, "x1": 0, "y1": 0, "x2": 50, "y2": 100,
                "conf": 0.9, "age": 0, "zone": zone}

    def test_person_entered_event(self):
        objs = [self._make_obj(1, "entrance")]
        events = self.gen.process_frame(objs, self.t)
        types = [e["event_type"] for e in events]
        assert "person_entered" in types

    def test_zone_transition_events(self):
        objs = [self._make_obj(1, "entrance")]
        self.gen.process_frame(objs, self.t)
        objs2 = [self._make_obj(1, "shelf_a")]
        events = self.gen.process_frame(objs2, self.t + 5)
        types = [e["event_type"] for e in events]
        assert "zone_exited" in types
        assert "zone_entered" in types

    def test_person_exited_event(self):
        objs = [self._make_obj(1, "exit")]
        self.gen.process_frame(objs, self.t)
        events = self.gen.process_frame([], self.t + 3)
        types = [e["event_type"] for e in events]
        assert "person_exited" in types

    def test_dwell_event_triggered(self):
        objs = [self._make_obj(1, "shelf_a")]
        self.gen.process_frame(objs, self.t)
        # Advance time past dwell threshold
        events = self.gen.process_frame(objs, self.t + 10)
        types = [e["event_type"] for e in events]
        assert "dwell_started" in types

    def test_active_count(self):
        objs = [self._make_obj(i, "shelf_a") for i in range(5)]
        self.gen.process_frame(objs, self.t)
        assert self.gen.get_active_count() == 5

    def test_zone_counts(self):
        objs = [
            self._make_obj(1, "shelf_a"),
            self._make_obj(2, "shelf_a"),
            self._make_obj(3, "checkout"),
        ]
        self.gen.process_frame(objs, self.t)
        counts = self.gen.get_zone_counts()
        assert counts.get("shelf_a", 0) == 2
        assert counts.get("checkout", 0) == 1


# ── AnomalyDetector ───────────────────────────────────────────────────────────

class TestAnomalyDetector:
    def setup_method(self):
        self.det = AnomalyDetector()

    def test_no_anomaly_normal_counts(self):
        zone_counts = {"shelf_a": 2, "checkout": 1}
        anomalies = self.det.check(zone_counts, [])
        assert len(anomalies) == 0

    def test_crowd_surge_detected(self):
        zone_counts = {"shelf_a": 10}
        # First call sets the timer
        self.det.check(zone_counts, [])
        # Force time past threshold by manipulating history
        self.det.zone_history["shelf_a"].high_since = time.time() - 60
        self.det.zone_history["shelf_a"].alerted_surge = False
        anomalies = self.det.check(zone_counts, [])
        types = [a["metadata"]["anomaly_type"] for a in anomalies]
        assert "crowd_surge" in types

    def test_loitering_escalated(self):
        events = [{
            "event_type": "loitering_detected",
            "track_id": 99,
            "zone": "entrance",
            "metadata": {"dwell_seconds": 200}
        }]
        anomalies = self.det.check({}, events)
        types = [a["metadata"]["anomaly_type"] for a in anomalies]
        assert "loitering" in types
