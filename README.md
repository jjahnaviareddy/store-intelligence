# Purplle Store Intelligence System
### AI-Powered Real-Time Store Analytics from CCTV Footage

> Round 2 submission for Purplle Tech Challenge 2026

---

## Overview

An end-to-end production-grade system that processes raw CCTV footage to deliver real-time store intelligence: footfall tracking, zone heatmaps, dwell analytics, checkout queue monitoring, anomaly detection, and a live dashboard — all streaming through a Redis-backed event pipeline.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         CCTV / Video Source                         │
└────────────────────────────────┬────────────────────────────────────┘
                                 │ frames @ 10 FPS
                                 ▼
┌─────────────────────────────────────────────────────────────────────┐
│                     Detection & Tracking Pipeline                   │
│                                                                     │
│  ┌─────────────┐    ┌──────────────┐    ┌────────────────────────┐ │
│  │ YOLOv8 nano │───▶│  ByteTracker │───▶│  Zone Mapper (Shapely) │ │
│  │ (person det)│    │ (persistent  │    │  polygon containment   │ │
│  └─────────────┘    │  track IDs)  │    └────────────┬───────────┘ │
│                     └──────────────┘                 │             │
│                                          ┌───────────▼──────────┐  │
│                                          │   Event Generator    │  │
│                                          │ (state machine per   │  │
│                                          │  track: enter/dwell/ │  │
│                                          │  exit/loiter)        │  │
│                                          └───────────┬──────────┘  │
└──────────────────────────────────────────────────────┼─────────────┘
                                                       │ events
                    ┌──────────────────────────────────┼──────────────┐
                    │           Anomaly Detector        │              │
                    │   (crowd surge / queue /          │              │
                    │    loitering — rule-based)        │              │
                    └──────────────────────────────────┼──────────────┘
                                                       │
                                                       ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      Redis (Event Bus)                              │
│                                                                     │
│   Redis Streams ──────────────────────────────▶ Persistent log     │
│   Redis Pub/Sub ──────────────────────────────▶ Live WebSocket push │
│   Redis Hashes  ──────────────────────────────▶ Aggregated metrics  │
└────────────────────────┬──────────────────────────────┬────────────┘
                         │                              │
              ┌──────────▼──────────┐       ┌──────────▼──────────┐
              │  Analytics Aggreg.  │       │    FastAPI Backend   │
              │  (real-time counters│       │                      │
              │   dwell, visits,    │       │  REST + WebSocket    │
              │   conversions)      │       │  endpoints           │
              └─────────────────────┘       └──────────┬──────────┘
                                                       │
                                            ┌──────────▼──────────┐
                                            │   Live Dashboard     │
                                            │   (HTML + Chart.js)  │
                                            └─────────────────────┘
```

---

## Components

### 1. Detection & Tracking (`pipeline/`)

| Module | Responsibility |
|---|---|
| `detector.py` | YOLOv8n person detection at configurable FPS |
| `tracker.py` | IoU-based ByteTrack-inspired multi-object tracker |
| `zone_mapper.py` | Shapely polygon containment for zone assignment |
| `event_generator.py` | Per-track state machine emitting semantic events |
| `main.py` | Pipeline orchestrator, reads video / camera |

**Why YOLOv8n?** Nano variant runs at ~120 FPS on CPU, ~400+ FPS on GPU. Accuracy tradeoff is acceptable for person detection; upgrading to YOLOv8s takes one config line change.

**Why ByteTrack over DeepSORT?** ByteTrack uses motion-only cues (no appearance embeddings), making it lighter and faster while handling occlusion comparably. No GPU required for tracking.

### 2. Event Schema

All events share a common envelope:

```json
{
  "event_type": "zone_entered",
  "track_id": 42,
  "zone": "shelf_a",
  "timestamp": 1748527800.123,
  "store_id": "store_001",
  "camera_id": "cam_01",
  "metadata": { "dwell_seconds": 23.4 }
}
```

Event types: `person_entered`, `zone_entered`, `zone_exited`, `dwell_started`, `person_exited`, `loitering_detected`, `anomaly_detected`

### 3. Event Streaming (`streaming/`)

**Why Redis Streams over Kafka?**

| Concern | Redis Streams | Kafka |
|---|---|---|
| Setup complexity | Zero (single container) | Zookeeper + broker |
| Latency | Sub-millisecond | ~2-5ms |
| Persistence | AOF on disk | Topic log |
| Consumer groups | Yes | Yes |
| Scale ceiling | ~100K events/sec | Millions/sec |

For a single-store deployment, Redis Streams is strictly better. Kafka migration is a publisher swap if needed.

### 4. Analytics Aggregator (`analytics/`)

All metrics stored in Redis hashes — O(1) reads, no DB queries on hot path:

| Redis Key | Contents |
|---|---|
| `analytics:snapshot` | Live footfall, zone counts |
| `analytics:zone_dwell` | Cumulative dwell per zone |
| `analytics:zone_visits` | Visit counts per zone |
| `analytics:hourly_footfall` | Time-bucketed entry counts |
| `analytics:conversions` | Shelf visits vs checkout visits |
| `analytics:anomalies` | Last 100 anomaly events (list) |

### 5. Anomaly Detection (`anomaly/`)

Three rule-based detectors — no ML overhead, fully explainable:

| Anomaly | Trigger | Severity |
|---|---|---|
| Crowd surge | Zone count ≥ threshold for >30s | High |
| Queue buildup | Checkout/billing ≥ threshold for >2min | Medium |
| Loitering | Person in entrance/exit for >3min | Low |

Rule-based was chosen deliberately: interpretable alerts, zero false positives from model drift, sub-millisecond detection.

### 6. REST API (`api/`)

```
GET  /api/v1/footfall/current       Current headcount
GET  /api/v1/footfall/total         Total unique visitors
GET  /api/v1/footfall/timeseries    Hourly trend (24h)
GET  /api/v1/zones/heatmap          Dwell intensity per zone
GET  /api/v1/zones/layout           Zone bounding boxes
GET  /api/v1/zones/current          Current counts per zone
GET  /api/v1/zones/{zone}/queue     Queue length + alert flag
GET  /api/v1/anomalies/recent       Recent anomaly events
GET  /api/v1/anomalies/summary      Anomaly counts by type
GET  /api/v1/analytics/summary      Full store summary
GET  /api/v1/analytics/conversions  Conversion funnel
GET  /api/v1/events/recent          Raw event log
WS   /ws/events                     Live event push
GET  /api/v1/health                 Health check
GET  /api/docs                      Swagger UI
```

### 7. Dashboard (`dashboard/index.html`)

Single-file, zero build step:
- Live footfall, queue, conversion, anomaly KPIs
- Real-time store heatmap (zone intensity by dwell time)
- Live event stream feed via WebSocket
- Footfall timeline (Chart.js)
- Zone dwell bar chart
- Anomaly panel with severity badges
- **Demo mode** — runs standalone without a backend (auto-detects WS failure)

---

## Quick Start

### With Docker (Recommended)

```bash
git clone <repo>
cd store-intelligence

# Start Redis + API
docker-compose up -d redis api

# Run the data simulator (no camera needed)
docker-compose run --rm simulator

# Open dashboard
open http://localhost:8000
```

### Local Development

```bash
pip install -r requirements.txt

# Start Redis
docker run -d -p 6379:6379 redis:7-alpine

# Start API
uvicorn api.main:app --reload --port 8000

# Run simulator in another terminal
python scripts/simulate.py --duration 600 --persons 12 --speed 5

# Open browser
open http://localhost:8000
```

### With Real Camera / Video

```bash
# Camera
VIDEO_SOURCE=0 python -m pipeline.main

# Video file
VIDEO_SOURCE=/app/videos/store.mp4 python -m pipeline.main
```

---

## Configuration

All settings via environment variables or `.env` file:

```env
REDIS_HOST=localhost
REDIS_PORT=6379
YOLO_MODEL=yolov8n.pt          # n / s / m for speed/accuracy tradeoff
DETECTION_CONFIDENCE=0.4
DETECTION_FPS=10
CROWD_SURGE_THRESHOLD=8
QUEUE_ALERT_THRESHOLD=5
DWELL_THRESHOLD_SECONDS=5
LOITERING_THRESHOLD_SECONDS=180
STORE_ID=store_001
CAMERA_ID=cam_01
```

---

## Testing

```bash
pytest tests/ -v
```

Test coverage:
- Zone polygon containment (entrance, shelf, checkout, exit)
- ByteTracker persistence, disappearance, multi-track
- Event generation (enter, zone transition, dwell, exit)
- Anomaly detection (crowd surge, loitering)

---

## Production Considerations

**Scaling to multiple cameras:**
- Each camera runs its own pipeline process
- All publish to the same Redis stream with their `camera_id`
- Analytics aggregator handles multi-camera deduplication

**Person re-identification across cameras:**
- Add appearance embedding (OSNet/torchreid) to tracker
- Match embeddings across cameras to unify track IDs
- Out of scope for single-camera setup but architecture supports it

**Model upgrade path:**
- `yolov8n` → `yolov8s` → `yolov8m` for better accuracy
- Single config line change: `YOLO_MODEL=yolov8s.pt`

**Data retention:**
- Redis stream capped at 10K events (configurable)
- For long-term storage: add a consumer that writes to PostgreSQL/TimescaleDB
- Analytics snapshots can be snapshotted to S3 hourly

---

## Project Structure

```
store-intelligence/
├── pipeline/
│   ├── detector.py          YOLOv8 person detection
│   ├── tracker.py           ByteTrack multi-object tracker
│   ├── zone_mapper.py       Polygon zone assignment
│   ├── event_generator.py   Track state → semantic events
│   └── main.py              Pipeline orchestrator
├── streaming/
│   └── redis_publisher.py   Redis Stream + Pub/Sub publisher
├── analytics/
│   └── aggregator.py        Real-time metric aggregation
├── anomaly/
│   └── detector.py          Rule-based anomaly detection
├── api/
│   ├── main.py              FastAPI app + WebSocket
│   └── routers/
│       ├── footfall.py
│       ├── zones.py
│       ├── anomalies.py
│       ├── analytics.py
│       └── events.py
├── dashboard/
│   └── index.html           Live dashboard (zero build)
├── scripts/
│   └── simulate.py          Synthetic data generator
├── tests/
│   └── test_pipeline.py     Unit tests
├── config.py                Centralised settings
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── README.md
```

---

## Tech Stack

| Layer | Choice | Rationale |
|---|---|---|
| Detection | YOLOv8n | Fast, accurate, single-line API |
| Tracking | ByteTrack (IoU) | No GPU for tracking, occlusion-robust |
| Zone mapping | Shapely | Arbitrary polygon support |
| Event streaming | Redis Streams | Zero infra, persistent, replayable |
| Live push | Redis Pub/Sub | Sub-ms latency to WebSocket clients |
| Aggregation | Redis Hashes | O(1) reads, atomic increments |
| Backend | FastAPI + uvicorn | Async, native WebSocket, auto-docs |
| Dashboard | Vanilla JS + Chart.js | No build step, runs anywhere |
| Infra | Docker Compose | One-command reproducible setup |

---

*Built for Purplle Tech Challenge 2026 — Round 2*
