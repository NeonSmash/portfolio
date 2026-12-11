"""Local-only infrastructure monitor. No trading integrations or external telemetry."""
import asyncio
import os
import re
import subprocess
import time
from collections import deque
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path

import psutil
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

BASE = Path(__file__).resolve().parent
INTERVAL = 15
HISTORY = deque(maxlen=240)
EVENTS = deque(maxlen=80)
ACTIVE = {}
LATEST = None
PREV_NET = None
SERVICES = tuple(dict.fromkeys(
    s.strip() for s in os.getenv("MONITOR_SERVICES", "ssh.service,cron.service").split(",")
    if re.fullmatch(r"[A-Za-z0-9_.@:-]+\.service", s.strip()) and not s.strip().startswith("-")
))[:12]

def stamp():
    return datetime.now(timezone.utc).isoformat()

def service_status(unit):
    try:
        p = subprocess.run(["systemctl", "show", "--property=LoadState,ActiveState",
                            "--", unit], capture_output=True, text=True, timeout=2, check=False)
        fields = dict(line.split("=", 1) for line in p.stdout.splitlines() if "=" in line)
        if p.returncode != 0 or fields.get("LoadState") != "loaded":
            return "unknown"
        return fields.get("ActiveState", "unknown")
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"

def event(level, message):
    EVENTS.appendleft({"time": stamp(), "level": level, "message": message})

def track(key, bad, message):
    previous = ACTIVE.get(key, False)
    ACTIVE[key] = bad
    if bad and not previous:
        event("warning", message)
    elif previous and not bad:
        event("info", key + " recovered")

def collect():
    global PREV_NET, LATEST
    cpu = psutil.cpu_percent(interval=0.2)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    net = psutil.net_io_counters()
    now = time.monotonic()
    rx = tx = 0.0
    if PREV_NET:
        old_time, old_rx, old_tx = PREV_NET
        elapsed = max(now - old_time, 0.001)
        rx = max(0, net.bytes_recv - old_rx) / elapsed / 1024
        tx = max(0, net.bytes_sent - old_tx) / elapsed / 1024
    PREV_NET = now, net.bytes_recv, net.bytes_sent
    services = [{"name": s, "state": service_status(s)} for s in SERVICES]
    for key, value, limit in [("CPU", cpu, 85), ("Memory", mem.percent, 85), ("Disk", disk.percent, 90)]:
        track(key, value >= limit, f"{key} usage is {value:.0f}% (limit {limit}%)")
    for s in services:
        track(s["name"], s["state"] != "active", f'{s["name"]}: {s["state"]}')
    point = {"time": stamp(), "cpu": round(cpu,1), "memory": round(mem.percent,1),
             "disk": round(disk.percent,1), "rx": round(rx,1), "tx": round(tx,1)}
    HISTORY.append(point)
    LATEST = {"mode": "live", "sample": point, "history": list(HISTORY), "events": list(EVENTS),
              "services": services, "uptime": max(0,int(time.time()-psutil.boot_time())),
              "memory_total_gib": round(mem.total/1024**3,1), "disk_total_gib": round(disk.total/1024**3,1),
              "alerts": sum(ACTIVE.values()), "interval": INTERVAL}

async def sampler():
    while True:
        try:
            await asyncio.to_thread(collect)
        except Exception:
            event("warning", "Metric collection failed")
        await asyncio.sleep(INTERVAL)

@asynccontextmanager
async def lifespan(app):
    event("info", "Monitoring started")
    task = asyncio.create_task(sampler())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

app = FastAPI(title="Infrastructure Monitor", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(BASE / "index.html", headers={"Cache-Control": "no-store"})

@app.get("/api/metrics")
def metrics():
    if LATEST is None:
        raise HTTPException(503, "Collecting first sample")
    return LATEST

@app.get("/health")
def health():
    if LATEST is None:
        raise HTTPException(503, "No metric sample")
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(LATEST["sample"]["time"])).total_seconds()
    if age > INTERVAL * 4:
        raise HTTPException(503, "Metric sample is stale")
    return {"status": "ok"}
