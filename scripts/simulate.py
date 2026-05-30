"""
simulate.py
Generates realistic synthetic tracking data and pushes it through the full pipeline.
Runs without a real camera — perfect for demos and testing.

Usage:
    python scripts/simulate.py
    python scripts/simulate.py --duration 300 --persons 12
"""
import sys
import os
import time
import random
import math
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline.zone_mapper import ZoneMapper
from pipeline.event_generator import EventGenerator
from streaming.redis_publisher import RedisPublisher
from analytics.aggregator import AnalyticsAggregator
from anomaly.detector import AnomalyDetector
from config import settings
from loguru import logger


# Realistic store journey patterns
JOURNEY_TEMPLATES = [
    ["entrance", "shelf_a", "shelf_b", "checkout", "exit"],
    ["entrance", "shelf_b", "shelf_c", "billing", "exit"],
    ["entrance", "shelf_a", "checkout", "exit"],
    ["entrance", "shelf_c", "shelf_b", "shelf_a", "checkout", "exit"],
    ["entrance", "shelf_a", "exit"],   # browsed, didn't buy
    ["entrance", "shelf_b", "shelf_c", "exit"],
    ["entrance", "checkout", "billing", "exit"],  # quick pickup
]

# Time spent in each zone type (seconds)
ZONE_DWELL = {
    "entrance":  (2, 8),
    "shelf_a":   (15, 90),
    "shelf_b":   (10, 75),
    "shelf_c":   (10, 60),
    "checkout":  (20, 120),
    "billing":   (30, 180),
    "exit":      (2, 5),
    "unknown":   (1, 3),
}

FRAME_W = settings.frame_width
FRAME_H = settings.frame_height

ZONE_CENTERS = {
    "entrance": (0.15, 0.07),
    "shelf_a":  (0.15, 0.35),
    "shelf_b":  (0.47, 0.35),
    "shelf_c":  (0.82, 0.35),
    "checkout": (0.25, 0.70),
    "billing":  (0.75, 0.70),
    "exit":     (0.5,  0.92),
}


class SimPerson:
    _id = 0

    def __init__(self, current_time: float):
        SimPerson._id += 1
        self.track_id = SimPerson._id
        self.journey = random.choice(JOURNEY_TEMPLATES)[:]
        self.step = 0
        self.zone = self.journey[0]
        cx_n, cy_n = ZONE_CENTERS.get(self.zone, (0.5, 0.5))
        self.x = cx_n * FRAME_W + random.uniform(-30, 30)
        self.y = cy_n * FRAME_H + random.uniform(-20, 20)
        dwell_range = ZONE_DWELL.get(self.zone, (5, 30))
        self.next_move_at = current_time + random.uniform(*dwell_range)
        self.done = False

    def tick(self, current_time: float):
        if self.done:
            return
        if current_time >= self.next_move_at:
            self.step += 1
            if self.step >= len(self.journey):
                self.done = True
                return
            self.zone = self.journey[self.step]
            cx_n, cy_n = ZONE_CENTERS.get(self.zone, (0.5, 0.5))
            self.x = cx_n * FRAME_W + random.uniform(-40, 40)
            self.y = cy_n * FRAME_H + random.uniform(-30, 30)
            dwell_range = ZONE_DWELL.get(self.zone, (5, 30))
            self.next_move_at = current_time + random.uniform(*dwell_range)

    def to_tracked_obj(self):
        bw, bh = 60, 140
        return {
            "track_id": self.track_id,
            "x1": self.x - bw / 2,
            "y1": self.y - bh,
            "x2": self.x + bw / 2,
            "y2": self.y,
            "conf": round(random.uniform(0.75, 0.99), 2),
            "age": self.step,
            "zone": self.zone,
        }


def run_simulation(duration: int = 600, max_persons: int = 10,
                   arrival_rate: float = 0.3, speed: float = 10.0):
    """
    duration      : simulated seconds to run
    max_persons   : max concurrent persons
    arrival_rate  : probability per second of a new person arriving
    speed         : simulation speed multiplier (10 = 10x faster than real-time)
    """
    publisher = RedisPublisher()
    event_gen = EventGenerator()
    aggregator = AnalyticsAggregator()
    anomaly_det = AnomalyDetector()

    sim_time = time.time()
    end_time = sim_time + duration
    persons: list[SimPerson] = []
    tick_interval = 1.0 / speed  # real-time sleep between ticks

    logger.info(f"Simulator started. Duration={duration}s Speed={speed}x MaxPersons={max_persons}")

    ticks = 0
    events_sent = 0

    while sim_time < end_time:
        # Advance sim clock
        sim_time += 1.0  # 1 simulated second per tick

        # Maybe spawn a new person
        if len(persons) < max_persons and random.random() < arrival_rate:
            persons.append(SimPerson(sim_time))

        # Tick all persons
        for p in persons:
            p.tick(sim_time)

        # Remove done persons
        persons = [p for p in persons if not p.done]

        # Build tracked objects
        tracked = [p.to_tracked_obj() for p in persons]

        # Generate + publish events
        events = event_gen.process_frame(tracked, current_time=sim_time)
        zone_counts = event_gen.get_zone_counts()
        anomaly_events = anomaly_det.check(zone_counts, events)
        events.extend(anomaly_events)

        for event in events:
            publisher.publish(event)
            aggregator.process_event(event)
            events_sent += 1

        aggregator.update_snapshot(
            footfall=event_gen.get_active_count(),
            zone_counts=zone_counts
        )

        ticks += 1
        if ticks % 30 == 0:
            logger.info(
                f"[t={sim_time:.0f}s] Active={len(persons)} "
                f"Footfall={event_gen.get_active_count()} Events={events_sent}"
            )

        time.sleep(tick_interval)

    logger.success(f"Simulation complete. Total events: {events_sent}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Store Intelligence Simulator")
    parser.add_argument("--duration",  type=int,   default=600,  help="Simulated seconds (default: 600)")
    parser.add_argument("--persons",   type=int,   default=10,   help="Max concurrent persons (default: 10)")
    parser.add_argument("--arrival",   type=float, default=0.3,  help="Arrival rate 0-1 (default: 0.3)")
    parser.add_argument("--speed",     type=float, default=10.0, help="Speed multiplier (default: 10)")
    args = parser.parse_args()

    run_simulation(
        duration=args.duration,
        max_persons=args.persons,
        arrival_rate=args.arrival,
        speed=args.speed
    )
