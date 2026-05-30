"""
detector.py
YOLOv8-based person detector. Returns bounding boxes per frame.
"""
from typing import List, Tuple
import numpy as np
from loguru import logger


class PersonDetector:
    def __init__(self, model_path: str = "yolov8n.pt", confidence: float = 0.4):
        self.confidence = confidence
        self.model = None
        self._load_model(model_path)

    def _load_model(self, model_path: str):
        try:
            from ultralytics import YOLO
            self.model = YOLO(model_path)
            logger.info(f"YOLOv8 model loaded: {model_path}")
        except Exception as e:
            logger.warning(f"Could not load YOLO model ({e}). Using mock detector.")
            self.model = None

    def detect(self, frame: np.ndarray) -> List[Tuple[float, float, float, float, float]]:
        """
        Returns list of (x1, y1, x2, y2, confidence) for detected persons.
        """
        if self.model is None:
            return self._mock_detect(frame)

        results = self.model(frame, classes=[0], conf=self.confidence, verbose=False)
        detections = []
        for r in results:
            for box in r.boxes:
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                conf = float(box.conf[0])
                detections.append((x1, y1, x2, y2, conf))
        return detections

    def _mock_detect(self, frame: np.ndarray) -> List[Tuple[float, float, float, float, float]]:
        """Fallback mock: returns empty list. Simulator handles demo data."""
        return []
