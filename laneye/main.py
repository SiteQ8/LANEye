"""
LANEye: the server
==================
Scans in the background, answers the REST API, and tells every WebSocket
client when a scan is done.

Author: SiteQ8 (site@hotmail.com)
License: MIT
"""

import asyncio
import ipaddress
import logging
import os
import secrets
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urlsplit

import uvicorn
import yaml
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from . import __version__
from .scanner import NetworkScanner
from .database import Database
from .notifications import NotificationManager
from .exporters import ELKExporter, PrometheusExporter

logger = logging.getLogger("laneye")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def load_config(path: Optional[str] = None) -> dict:
    """config.yaml in the current folder, or the file named in LANEYE_CONFIG."""
    path = path or os.environ.get("LANEYE_CONFIG", "config.yaml")
    if os.path.exists(path):
        with open(path) as f:
            return yaml.safe_load(f) or {}
    return {}

config = load_config()
server = config.get("server") or {}

# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class HostResponse(BaseModel):
    ip: str
    mac: str
    vendor: str
    hostname: Optional[str] = None
    status: str = "online"
    method: str = "arp"
    last_seen: str = ""
    response_time_ms: float = 0.0
    first_seen: Optional[str] = None
    notes: Optional[str] = None

class ScanRequest(BaseModel):
    subnet: Optional[str] = None

class NotificationConfig(BaseModel):
    channel: str
    enabled: bool = True
    config: dict = {}

class StatsResponse(BaseModel):
    total_hosts: int = 0
    online_hosts: int = 0
    offline_hosts: int = 0
    last_scan: Optional[str] = None
    scan_count: int = 0
    uptime_seconds: float = 0

# ---------------------------------------------------------------------------
# Globals
# ---------------------------------------------------------------------------

scanner = NetworkScanner(
    subnet=config.get("scanning", {}).get("subnet", "192.168.1.0/24"),
    interface=config.get("scanning", {}).get("interface", "eth0"),
    timeout=config.get("scanning", {}).get("timeout", 3),
)
db = Database(config.get("database", {}).get("path", "laneye.db"))
notifier = NotificationManager(config.get("notifications", {}))
elk_exporter = ELKExporter(config.get("elk", {}))
prom_exporter = PrometheusExporter()

connected_clients: List[WebSocket] = []
start_time = datetime.now(timezone.utc)
scan_task: Optional[asyncio.Task] = None

# ---------------------------------------------------------------------------
# Background scanner
# ---------------------------------------------------------------------------

def watched(ip: str) -> bool:
    """Whether the scan in the background covers this address. A scan by hand may look at another subnet."""
    try:
        return ipaddress.ip_address(ip) in ipaddress.ip_network(scanner.subnet, strict=False)
    except ValueError:  # a range that scapy reads and ipaddress does not
        return True


async def remember(hosts: List[dict]) -> List[dict]:
    """
    Writes down what a scan found and sends one message about the devices that were never seen.
    A device is known by its MAC address too: another machine may take an address that is known.
    """
    known = {h["ip"]: h["mac"] for h in await db.get_all_hosts()}
    known_macs = await db.known_macs()

    def is_new(h: dict) -> bool:
        if h["ip"] not in known:
            return True
        # a gateway found by ping alone has no MAC address to compare
        return "N/A" not in (h["mac"], known[h["ip"]]) and h["mac"] not in known_macs

    new_hosts = [h for h in hosts if is_new(h)]

    for host in hosts:
        await db.upsert_host(host)

    if new_hosts:
        msg = f"New on the network: {len(new_hosts)}\n"
        for h in new_hosts:
            msg += f"{h['ip']}, maker {h['vendor']} {h.get('hostname') or ''}".rstrip() + "\n"
        await notifier.broadcast(msg)
    return new_hosts


async def scan_once():
    hosts = await scanner.scan_network()
    previous = await db.get_all_hosts()
    seen_ips = {h["ip"] for h in hosts}

    away_hosts = [h for h in previous if h["ip"] not in seen_ips and watched(h["ip"])]
    gone_hosts = [h for h in away_hosts if h["status"] != "offline"]  # told once, when it goes

    new_hosts = await remember(hosts)
    for host in gone_hosts:
        await db.update_host_status(host["ip"], "offline")

    if gone_hosts:
        msg = f"No longer answering: {len(gone_hosts)}\n"
        for h in gone_hosts:
            msg += f"{h['ip']}\n"
        await notifier.broadcast(msg)

    # Export
    if config.get("elk", {}).get("enabled"):
        await elk_exporter.export(hosts)

    prom_exporter.update(await db.get_all_hosts())

    # Push to WebSocket clients
    payload = {
        "type": "scan_complete",
        "hosts": hosts,
        "stats": {
            "total": len(hosts),
            "online": len([h for h in hosts if h["status"] == "online"]),
            "new": len(new_hosts),
            "offline": len(away_hosts),
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    for ws in connected_clients[:]:
        try:
            await ws.send_json(payload)
        except Exception:
            connected_clients.remove(ws)


async def background_scan_loop():
    interval = config.get("scanning", {}).get("interval", 60)
    while True:
        try:
            await scan_once()
        except Exception as e:
            logger.error(f"Background scan error: {e}")

        await asyncio.sleep(interval)

# ---------------------------------------------------------------------------
# Who is answered
# ---------------------------------------------------------------------------

def is_local(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (getattr(address, "ipv4_mapped", None) or address).is_loopback


class Guard:
    """
    Answers this machine only, until server.token is set. From then on it answers
    whoever brings the token, wherever they are. A web page is answered when it comes
    from LANEye itself or from an address under server.origins, since a browser lets
    any page open a WebSocket to localhost.
    """

    OPEN = {"/", "/docs", "/openapi.json", "/health"}  # nothing about the network is in them

    def __init__(self, app):
        self.app = app

    def refuses(self, scope) -> Optional[tuple]:
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        host = headers.get("host", "")
        origin = headers.get("origin")
        if origin and origin not in (server.get("origins") or []) and urlsplit(origin).netloc != host:
            return 403, "This page may not call LANEye. Add its address to server.origins."

        token = str(server.get("token") or "")
        if not token:
            client = (scope.get("client") or ("",))[0]
            # the name is checked too: a page elsewhere can have its own name lead to 127.0.0.1
            if is_local(client) and is_local(urlsplit(f"//{host}").hostname or ""):
                return None
            return 403, "LANEye answers its own machine only, until server.token is set."

        given = headers.get("authorization", "")
        given = given[7:] if given[:7].lower() == "bearer " else ""
        if secrets.compare_digest(given.encode(), token.encode()):
            return None
        return None if scope["path"] in self.OPEN else (401, "Send the token: Authorization: Bearer ...")

    async def __call__(self, scope, receive, send):
        refusal = self.refuses(scope) if scope["type"] in ("http", "websocket") else None
        if not refusal:
            await self.app(scope, receive, send)
        elif scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1008})
        else:
            code, why = refusal
            headers = {"WWW-Authenticate": "Bearer"} if code == 401 else None
            await JSONResponse({"detail": why}, status_code=code, headers=headers)(scope, receive, send)

# ---------------------------------------------------------------------------
# App lifecycle
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    global scan_task
    await db.initialize()
    scan_task = asyncio.create_task(background_scan_loop())
    logger.info("LANEye started, scanning in the background")
    yield
    if scan_task:
        scan_task.cancel()
    logger.info("LANEye shutting down")

app = FastAPI(
    title="LANEye",
    description="Watches one subnet and reports who joins it",
    version=__version__,
    lifespan=lifespan,
)

app.add_middleware(Guard)
app.add_middleware(  # outside the guard, since a browser asks first and sends no token with it
    CORSMiddleware,
    allow_origins=server.get("origins") or [],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


def openapi():
    """The description of the API, with the token, so that /docs can send it."""
    if not app.openapi_schema:
        schema = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
        schema["components"]["securitySchemes"] = {"token": {"type": "http", "scheme": "bearer"}}
        schema["security"] = [{"token": []}]
        app.openapi_schema = schema
    return app.openapi_schema


app.openapi = openapi

# Serve frontend if available
if os.path.isdir("frontend/dist"):
    app.mount("/static", StaticFiles(directory="frontend/dist"), name="static")

# ---------------------------------------------------------------------------
# REST API
# ---------------------------------------------------------------------------

HOME = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>LANEye</title>
<style>
body{margin:0;min-height:100vh;display:grid;place-content:center;padding:24px;background:#141d45;color:#f2f5ff;
font:16px/1.6 system-ui,sans-serif}
main{max-width:30em}h1{margin:20px 0 8px;font-size:32px;line-height:1.2}p{margin:0 0 12px;color:#b9c5ee}a{color:#7ee8fa}
</style></head><body><main>
<svg width="56" height="56" viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" rx="14" fill="#1f2f6b"/><g stroke-linecap="round" stroke-linejoin="round">
<path d="M10 32c6-11 14-16 22-16s16 5 22 16c-6 11-14 16-22 16S16 43 10 32Z" fill="none" stroke="#ffffff" stroke-width="4"/>
<rect x="25" y="25" width="14" height="14" rx="2.5" fill="#7ee8fa"/>
<path d="M29 39V34H35V39Z" fill="#1f2f6b"/>
<rect x="28" y="28" width="2" height="3.5" fill="#1f2f6b"/>
<rect x="31" y="28" width="2" height="3.5" fill="#1f2f6b"/>
<rect x="34" y="28" width="2" height="3.5" fill="#1f2f6b"/>
</g></svg>
<h1>LANEye is running</h1>
<p>It scans in the background and answers through its API.</p>
<p><a href="/docs">All the calls of the API</a></p>
<p><a href="/api/hosts">The hosts seen so far</a></p>
</main></body></html>"""


@app.get("/", response_class=HTMLResponse)
async def root():
    return HOME

@app.get("/api/hosts", response_model=List[HostResponse])
async def get_hosts(
    status: Optional[str] = Query(None, description="Filter: online|offline"),
    vendor: Optional[str] = Query(None),
    sort_by: Optional[str] = Query("ip", description="Sort: ip|mac|vendor|last_seen"),
):
    hosts = await db.get_all_hosts()
    if status:
        hosts = [h for h in hosts if h.get("status") == status]
    if vendor:
        hosts = [h for h in hosts if vendor.lower() in h.get("vendor", "").lower()]
    return hosts

@app.get("/api/hosts/{ip}", response_model=HostResponse)
async def get_host(ip: str):
    host = await db.get_host(ip)
    if not host:
        raise HTTPException(status_code=404, detail="Host not found")
    return host

@app.post("/api/scan")
async def trigger_scan(req: ScanRequest = ScanRequest()):
    if scanner.scanning:
        raise HTTPException(status_code=409, detail="Scan already in progress")
    hosts = await scanner.scan_network(req.subnet)
    await remember(hosts)
    return {"status": "complete", "hosts_found": len(hosts), "hosts": hosts}

@app.get("/api/stats", response_model=StatsResponse)
async def get_stats():
    hosts = await db.get_all_hosts()
    online = [h for h in hosts if h.get("status") == "online"]
    return StatsResponse(
        total_hosts=len(hosts),
        online_hosts=len(online),
        offline_hosts=len(hosts) - len(online),
        last_scan=scanner.stats.get("last_scan"),
        scan_count=scanner.stats.get("scan_count", 0),
        uptime_seconds=(datetime.now(timezone.utc) - start_time).total_seconds(),
    )

@app.get("/api/scanner/status")
async def scanner_status():
    return scanner.stats

@app.delete("/api/hosts/{ip}")
async def delete_host(ip: str):
    await db.delete_host(ip)
    return {"status": "deleted", "ip": ip}

@app.get("/metrics")
async def prometheus_metrics():
    return HTMLResponse(
        content=prom_exporter.generate(),
        media_type="text/plain",
    )

@app.get("/api/export/{format}")
async def export_data(format: str):
    hosts = await db.get_all_hosts()
    if format == "json":
        return JSONResponse(content=hosts)
    elif format == "csv":
        lines = ["ip,mac,vendor,hostname,status,last_seen"]
        for h in hosts:
            lines.append(
                f"{h['ip']},{h['mac']},{h['vendor']},"
                f"{h.get('hostname','')},{h['status']},{h['last_seen']}"
            )
        return HTMLResponse(content="\n".join(lines), media_type="text/csv")
    raise HTTPException(status_code=400, detail="Supported formats: json, csv")

# ---------------------------------------------------------------------------
# WebSocket
# ---------------------------------------------------------------------------

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    connected_clients.append(websocket)
    logger.info(f"WebSocket client connected ({len(connected_clients)} total)")
    try:
        while True:
            data = await websocket.receive_text()
            if data == "scan":
                hosts = await scanner.scan_network()
                await websocket.send_json({"type": "scan_complete", "hosts": hosts})
            elif data == "stats":
                await websocket.send_json({"type": "stats", **scanner.stats})
    except WebSocketDisconnect:
        connected_clients.remove(websocket)
        logger.info(f"WebSocket client disconnected ({len(connected_clients)} total)")

# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "version": __version__,
        "uptime_seconds": (datetime.now(timezone.utc) - start_time).total_seconds(),
    }

# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------

def run():
    """Starts the server on the address in config.yaml. This is what `laneye` runs."""
    host, port = str(server.get("host") or "127.0.0.1"), int(server.get("port") or 8000)
    if not is_local(host) and not server.get("token"):
        sys.exit(f"server.host is {host}, which opens LANEye to the network, and server.token is empty. "
                 "Set a token, or set the host to 127.0.0.1.")
    uvicorn.run(app, host=host, port=port)
