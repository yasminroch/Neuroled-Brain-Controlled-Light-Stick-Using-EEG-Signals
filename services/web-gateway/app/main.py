"""web-gateway: o "device control" do LED virtual.

Lê device.command.v1 (e um resumo de eeg.features.v1 para o painel) do Redis e envia
para os navegadores via WebSocket. Ele NÃO decide nada: só repassa comandos já
validados pelo decision-engine. Quando o ESP32 entrar, nasce um mqtt-gateway irmão
deste, consumindo o mesmo stream de comandos.

Endpoints:
    GET /          -> site do LED virtual
    GET /health    -> saúde (inclui ping no Redis)
    WS  /ws        -> fluxo de comandos e features
    GET /docs      -> Swagger/OpenAPI (automático do FastAPI)
"""
from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import redis.asyncio as aioredis
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse

from .config import settings
from .logging_setup import setup_logging

setup_logging("web-gateway", settings.log_level)
log = logging.getLogger("gateway")
STATIC = Path(__file__).resolve().parent.parent / "static"


class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.last_command: dict | None = None

    async def broadcast(self, message: dict):
        text = json.dumps(message)
        dead = []
        for ws in list(self.clients):
            try:
                await asyncio.wait_for(ws.send_text(text), timeout=1.0)  # cliente lento não trava os outros
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


hub = Hub()
r = aioredis.Redis.from_url(settings.redis_url, decode_responses=True)


def summarize_features(e: dict) -> dict:
    rel = e["features"]["relative_band_power"]
    return {"type": "features", "window_end_at": e["window_end_at"],
            "relative_band_power": {k: round(v, 4) for k, v in rel.items()},
            "quality": {"score": e["quality"]["score"], "usable": e["quality"]["usable"],
                        "flags": [k for k, v in e["quality"]["flags"].items() if v],
                        "poor_signal": e["quality"].get("poor_signal")}}


async def pump():
    """Lê os streams a partir de "agora" ($). Sem consumer group: cada gateway vê tudo."""
    last = {settings.stream_commands: "$", settings.stream_features: "$"}
    while True:
        try:
            resp = await r.xread(last, block=1000, count=100)
            for stream, messages in resp or []:
                for msg_id, fields in messages:
                    last[stream] = msg_id
                    e = json.loads(fields["data"])
                    if stream == settings.stream_commands:
                        msg = {"type": "command", **e}
                        hub.last_command = msg
                    else:
                        msg = summarize_features(e)
                    await hub.broadcast(msg)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("erro no pump do redis", extra={"ctx": {"error": str(exc)}})
            await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(pump())
    log.info("web-gateway pronto")
    yield
    task.cancel()
    await r.aclose()


app = FastAPI(title="NeuroTech Web Gateway", version="1.0.0", lifespan=lifespan)


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
async def health():
    try:
        await r.ping()
        return {"status": "ok", "redis": "ok", "clients": len(hub.clients)}
    except Exception as exc:
        # detalhe só no log: a resposta não expõe endereços internos
        log.warning("health: redis indisponível", extra={"ctx": {"error": str(exc)}})
        return JSONResponse(status_code=503, content={"status": "degraded", "redis": "unavailable"})


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    # WebSocket não segue CORS: sem esta checagem, qualquer site aberto no navegador leria o EEG
    origin = ws.headers.get("origin")
    if origin not in settings.allowed_origins_set:
        log.warning("conexão /ws recusada: origem não permitida", extra={"ctx": {"origin": origin}})
        await ws.close(code=1008)
        return
    await ws.accept()
    hub.clients.add(ws)
    if hub.last_command:
        await ws.send_text(json.dumps(hub.last_command))
    try:
        while True:
            await ws.receive_text()  # mantém a conexão; o site não envia comandos
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.discard(ws)
