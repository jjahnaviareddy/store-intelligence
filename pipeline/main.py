"""
main.py
Pipeline orchestrator: reads video → detects → tracks → maps zones → generates events → publishes.
"""
import asyncio
import time
import cv2
import numpy as np
from loguru import logger

from pipeline.detector import PersonDetector
from pipeline.tracker import ByteTracker
from pipeline.zone_mapper import ZoneMapper
from pipeline.event_generator import EventGenerator
from streaming.redis_publisher import RedisPublisher
from analytics.aggregator import AnalyticsAggregator
from anomaly.detector import AnomalyDetector
from config import settings


class StorePipeline:
    def __init__(self, video_source=0):
        self.video_source = video_source
        self.detector = PersonDetector(settings.yolo_model, settings.detection_confidence)
        self.tracker = ByteTracker()
        self.zone_mapper = ZoneMapper(settings.frame_width, settings.frame_height)
        self.event_gen = EventGenerator()
        self.publisher = RedisPublisher()
        self.aggregator = AnalyticsAggregator()
        self.anomaly_detector = AnomalyDetector()
        self.frame_interval = 1.0 / settings.detection_fps

    def run(self):
        logger.info(f"Starting pipeline on source: {self.video_source}")
        cap = cv2.VideoCapture(self.video_source)

        if not cap.isOpened():
            logger.error("Cannot open video source. Running in demo mode.")
            self._run_demo()
            return

        last_frame_time = 0
        try:
            while True:
                ret, frame = cap.read()
                if not ret:
                    logger.info("End of video stream.")
                    break

                now = time.time()
                if now - last_frame_time < self.frame_interval:
                    continue
                last_frame_time = now

                frame = cv2.resize(frame, (settings.frame_width, settings.frame_height))
                self._process_frame(frame)
        finally:
            cap.release()

    def _process_frame(self, frame: np.ndarray):
        # 1. Detect
        detections = self.detector.detect(frame)

        # 2. Track
        tracked = self.tracker.update(detections)

        # 3. Map zones
        for obj in tracked:
            obj["zone"] = self.zone_mapper.get_zone_from_bbox(
                obj["x1"], obj["y1"], obj["x2"], obj["y2"]
            )

        # 4. Generate events
        events = self.event_gen.process_frame(tracked)

        # 5. Anomaly detection
        zone_counts = self.event_gen.get_zone_counts()
        anomaly_events = self.anomaly_detector.check(zone_counts, events)
        events.extend(anomaly_events)

        # 6. Publish events
        for event in events:
            self.publisher.publish(event)
            self.aggregator.process_event(event)

        # 7. Update live snapshot
        self.aggregator.update_snapshot(
            footfall=self.event_gen.get_active_count(),
            zone_counts=zone_counts
        )

    def _run_demo(self):
        """Runs a simulated pipeline for demo purposes."""
        logger.info("Demo mode: import and run scripts/simulate.py instead.")


if __name__ == "__main__":
    import os
    source = os.getenv("VIDEO_SOURCE", "0")
    try:
        source = int(source)
    except ValueError:
        pass
    pipeline = StorePipeline(video_source=source)
    pipeline.run()
