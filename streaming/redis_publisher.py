"""
redis_publisher.py
Publishes store events to a Redis Stream.
Also maintains a Pub/Sub channel for live WebSocket consumers.
"""
import json
import redis
from loguru import logger
from config import settings


class RedisPublisher:
    def __init__(self):
        self.client = redis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            db=settings.redis_db,
            decode_responses=True
        )
        self._check_connection()

    def _check_connection(self):
        try:
            self.client.ping()
            logger.info("Redis connected successfully.")
        except Exception as e:
            logger.error(f"Redis connection failed: {e}")

    def publish(self, event: dict):
        """Add event to Redis Stream and broadcast via Pub/Sub."""
        try:
            payload = json.dumps(event)
            # Stream (persistent, replayable)
            self.client.xadd(
                settings.redis_stream_key,
                {"data": payload},
                maxlen=settings.redis_max_stream_len,
                approximate=True
            )
            # Pub/Sub (live push to WebSocket clients)
            self.client.publish("store:live", payload)
        except Exception as e:
            logger.error(f"Failed to publish event: {e}")

    def get_recent_events(self, count: int = 50):
        """Read last N events from stream."""
        try:
            entries = self.client.xrevrange(settings.redis_stream_key, count=count)
            events = []
            for entry_id, fields in entries:
                try:
                    events.append(json.loads(fields["data"]))
                except Exception:
                    pass
            return events
        except Exception as e:
            logger.error(f"Failed to read events: {e}")
            return []
