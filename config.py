from pydantic_settings import BaseSettings
from typing import List, Dict, Any
import json


class Settings(BaseSettings):
    # Redis
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_stream_key: str = "store:events"
    redis_max_stream_len: int = 10000

    # Store layout — zone definitions as pixel polygons (normalized 0–1)
    # Each zone: name -> list of [x, y] points
    store_zones: str = json.dumps({
        "entrance": [[0.0, 0.0], [0.3, 0.0], [0.3, 0.15], [0.0, 0.15]],
        "shelf_a":  [[0.0, 0.15], [0.3, 0.15], [0.3, 0.55], [0.0, 0.55]],
        "shelf_b":  [[0.3, 0.15], [0.65, 0.15], [0.65, 0.55], [0.3, 0.55]],
        "shelf_c":  [[0.65, 0.15], [1.0, 0.15], [1.0, 0.55], [0.65, 0.55]],
        "checkout": [[0.0, 0.55], [0.5, 0.55], [0.5, 0.85], [0.0, 0.85]],
        "billing":  [[0.5, 0.55], [1.0, 0.55], [1.0, 0.85], [0.5, 0.85]],
        "exit":     [[0.0, 0.85], [1.0, 0.85], [1.0, 1.0], [0.0, 1.0]]
    })

    # Detection
    yolo_model: str = "yolov8n.pt"
    detection_confidence: float = 0.4
    detection_fps: int = 10
    frame_width: int = 1280
    frame_height: int = 720

    # Event thresholds
    dwell_threshold_seconds: int = 5
    loitering_threshold_seconds: int = 180
    crowd_surge_threshold: int = 8
    queue_alert_threshold: int = 5
    queue_alert_duration_seconds: int = 120

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    store_id: str = "store_001"
    camera_id: str = "cam_01"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
