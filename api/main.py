"""
api/main.py
FastAPI application entry point. Mounts all routers and WebSocket endpoint.
"""
import json
import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import redis.asyncio as aioredis
from loguru import logger

from api.routers import footfall, zones, anomalies, analytics, events
from config import settings

app = FastAPI(
    title="Store Intelligence API",
    description="Real-time AI-powered store analytics from CCTV footage.",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount routers
app.include_router(footfall.router,  prefix="/api/v1/footfall",  tags=["Footfall"])
app.include_router(zones.router,     prefix="/api/v1/zones",     tags=["Zones"])
app.include_router(anomalies.router, prefix="/api/v1/anomalies", tags=["Anomalies"])
app.include_router(analytics.router, prefix="/api/v1/analytics", tags=["Analytics"])
app.include_router(events.router,    prefix="/api/v1/events",    tags=["Events"])

# Serve dashboard
app.mount("/static", StaticFiles(directory="dashboard"), name="static")


@app.get("/", include_in_schema=False)
async def serve_dashboard():
    return FileResponse("dashboard/index.html")


@app.get("/api/v1/health")
async def health():
    return {"status": "ok", "store_id": settings.store_id}


# ── WebSocket: live event stream ──────────────────────────────────────────────

class ConnectionManager:
    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)
        logger.info(f"WS client connected. Total: {len(self.active)}")

    def disconnect(self, ws: WebSocket):
        self.active.remove(ws)
        logger.info(f"WS client disconnected. Total: {len(self.active)}")

    async def broadcast(self, message: str):
        dead = []
        for ws in self.active:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.active.remove(ws)


manager = ConnectionManager()


@app.websocket("/ws/events")
async def websocket_events(websocket: WebSocket):
    await manager.connect(websocket)
    r = aioredis.Redis(host=settings.redis_host, port=settings.redis_port, decode_responses=True)
    pubsub = r.pubsub()
    await pubsub.subscribe("store:live")
    try:
        async for message in pubsub.listen():
            if message["type"] == "message":
                await websocket.send_text(message["data"])
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WS error: {e}")
        manager.disconnect(websocket)
    finally:
        await pubsub.unsubscribe("store:live")
        await r.aclose()
