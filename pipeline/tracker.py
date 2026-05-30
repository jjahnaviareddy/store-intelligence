"""
tracker.py
Lightweight multi-object tracker using IoU-based matching (ByteTrack-inspired).
Falls back gracefully if full ByteTrack unavailable.
"""
from typing import List, Tuple, Dict
import numpy as np
from loguru import logger


def iou(boxA: np.ndarray, boxB: np.ndarray) -> float:
    xA = max(boxA[0], boxB[0])
    yA = max(boxA[1], boxB[1])
    xB = min(boxA[2], boxB[2])
    yB = min(boxA[3], boxB[3])
    interArea = max(0, xB - xA) * max(0, yB - yA)
    if interArea == 0:
        return 0.0
    areaA = (boxA[2] - boxA[0]) * (boxA[3] - boxA[1])
    areaB = (boxB[2] - boxB[0]) * (boxB[3] - boxB[1])
    return interArea / float(areaA + areaB - interArea)


class Track:
    _id_counter = 0

    def __init__(self, bbox: np.ndarray):
        Track._id_counter += 1
        self.track_id = Track._id_counter
        self.bbox = bbox
        self.missed_frames = 0
        self.age = 0

    def update(self, bbox: np.ndarray):
        self.bbox = bbox
        self.missed_frames = 0
        self.age += 1


class ByteTracker:
    """
    Simplified IoU-based tracker. For production, replace with:
        pip install bytetracker
    and use bytetracker.BYTETracker directly.
    """

    def __init__(self, iou_threshold: float = 0.3, max_missed: int = 10):
        self.iou_threshold = iou_threshold
        self.max_missed = max_missed
        self.tracks: List[Track] = []

    def update(self, detections: List[Tuple[float, float, float, float, float]]) -> List[Dict]:
        """
        detections: list of (x1, y1, x2, y2, conf)
        Returns: list of {track_id, x1, y1, x2, y2, conf}
        """
        det_boxes = np.array([[d[0], d[1], d[2], d[3]] for d in detections]) if detections else np.empty((0, 4))
        det_confs = [d[4] for d in detections]

        matched_track_ids = set()
        matched_det_ids = set()

        if len(self.tracks) > 0 and len(det_boxes) > 0:
            iou_matrix = np.zeros((len(self.tracks), len(det_boxes)))
            for ti, track in enumerate(self.tracks):
                for di, det in enumerate(det_boxes):
                    iou_matrix[ti, di] = iou(track.bbox, det)

            # Greedy matching by highest IoU
            while True:
                max_val = iou_matrix.max()
                if max_val < self.iou_threshold:
                    break
                ti, di = np.unravel_index(iou_matrix.argmax(), iou_matrix.shape)
                self.tracks[ti].update(det_boxes[di])
                matched_track_ids.add(ti)
                matched_det_ids.add(di)
                iou_matrix[ti, :] = 0
                iou_matrix[:, di] = 0

        # Increment missed for unmatched tracks
        for ti, track in enumerate(self.tracks):
            if ti not in matched_track_ids:
                track.missed_frames += 1

        # Remove stale tracks
        self.tracks = [t for t in self.tracks if t.missed_frames <= self.max_missed]

        # Create new tracks for unmatched detections
        for di, det in enumerate(det_boxes):
            if di not in matched_det_ids:
                self.tracks.append(Track(det))

        # Build result
        results = []
        for track in self.tracks:
            x1, y1, x2, y2 = track.bbox.tolist()
            results.append({
                "track_id": track.track_id,
                "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                "conf": det_confs[0] if det_confs else 0.9,
                "age": track.age
            })
        return results

    def reset(self):
        self.tracks = []
        Track._id_counter = 0
