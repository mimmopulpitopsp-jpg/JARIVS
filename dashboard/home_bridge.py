"""Outbound, authenticated Jarvis Home connection. Never proxy to network URLs."""
import asyncio
import json
import re
from urllib.parse import urlencode

import httpx
from websockets.asyncio.client import connect

from core import inputlock, phone_agenda

MAX_BODY = 9 * 1024 * 1024
SOCKETS = {"/ws", "/ws/phone-audio", "/ws/remote-screen"}
ROUTES = re.compile(
    r"/(?:dashboard-login|uploads/[^/]+|api/(?:command|wake|sleep|interrupt|logout|"
    r"agenda|wake-profile|upload|files|shelf/(?:list|put|read|delete)|diagnostics|development|revoke-devices|"
    r"(?:remote|smarthome|plugins|apps|security|integrations)(?:/[\w.-]+)*))"
)


class Bridge:
    def __init__(self, server, socket):
        self.server = server
        self.socket = socket
        self.channels = {}
        self.tasks = {}
        self.tokens = set()

    async def send(self, key, **data):
        await self.socket.send(json.dumps(dict(id=key, **data)))

    def allowed(self, token):
        return (not inputlock.held() and token in self.tokens
                and token in self.server._tokens)

    async def http(self, key, msg, body):
        path, token = msg["path"], msg.get("token", "")
        if (inputlock.held() or not ROUTES.fullmatch(path) or ".." in path
                or msg["method"] not in ("GET", "POST", "DELETE")
                or (path != "/dashboard-login" and not self.allowed(token))):
            return await self.send(key, status=423 if inputlock.held() else 403)
        headers = {"Authorization": "Bearer " + token, "Content-Type": msg["contentType"]}
        params = {"token": token} if path.startswith("/uploads/") else {}
        transport = httpx.ASGITransport(app=self.server.app, client=("home", 0))
        async with httpx.AsyncClient(transport=transport, base_url="https://home") as client:
            async with client.stream(msg["method"], path, headers=headers,
                                     params=params, content=body) as response:
                if int(response.headers.get("content-length", 0)) > MAX_BODY:
                    return await self.send(key, status=413)
                data = await response.aread()
                if len(data) > MAX_BODY:
                    return await self.send(key, status=413)
                if path == "/dashboard-login" and response.status_code == 200:
                    self.tokens.intersection_update(self.server._tokens)
                    self.tokens.add(response.json()["token"])
                if (path.startswith("/uploads/") or path=="/api/shelf/read") and response.status_code == 200:
                    await self.socket.send(key.encode() + data)
                else:
                    await self.send(key, status=response.status_code, body=data.decode("utf8"))

    async def stream(self, key, msg, queue):
        path, token = msg["path"], msg["token"]
        if path not in SOCKETS or not self.allowed(token):
            return await self.send(key, close=4001)
        scope = dict(type="websocket", scheme="wss", path=path, headers=[],
                     query_string=urlencode({"token": token}).encode(),
                     client=("home", 0), server=("home", 443), subprotocols=[])
        queue.put_nowait({"type": "websocket.connect"})

        async def send(event):
            if event["type"] == "websocket.accept" and path == "/ws" and self.allowed(token):
                await self.send(key, text='{"type":"pc_ready"}')
            elif event["type"] == "websocket.close":
                await self.send(key, close=event.get("code", 1000))
            elif event["type"] == "websocket.send":
                if not self.allowed(token):
                    raise OSError("Session ended")
                if event.get("bytes") is not None:
                    await self.socket.send(key.encode() + event["bytes"])
                else:
                    await self.send(key, text=event["text"])

        await self.server.app(scope, queue.get, send)

    async def handle(self, key, msg, body):
        stream = msg["method"] == "WS"
        try:
            if stream:
                await self.stream(key, msg, self.channels[key])
            else:
                await self.http(key, msg, body)
        except Exception as exc:
            print(f"[Jarvis Home] {type(exc).__name__}")
            if not stream:
                await self.send(key, status=502)
        finally:
            self.channels.pop(key, None)
            self.tasks.pop(key, None)
            if stream and self.socket.close_code is None:
                await self.send(key, close=1000)

    async def monitor(self):
        next_heartbeat = 0
        loop = asyncio.get_running_loop()
        while True:
            if loop.time() >= next_heartbeat:
                await self.send("heartbeat")
                next_heartbeat = loop.time() + 10
            await asyncio.sleep(.5)
            if inputlock.held() and self.tasks:
                self.tokens.clear()
                for task in list(self.tasks.values()):
                    task.cancel()

    async def run(self):
        monitor = asyncio.create_task(self.monitor())
        try:
            async for packet in self.socket:
                body = b""
                if isinstance(packet, bytes):
                    if packet.startswith(b"{"):
                        header, body = packet.split(b"\n", 1)
                        msg = json.loads(header)
                    else:
                        msg = {"id": packet[:36].decode("ascii"), "bytes": packet[36:]}
                else:
                    msg = json.loads(packet)
                key = msg["id"]
                if "method" in msg:
                    if len(self.tasks) >= 48 or key in self.tasks:
                        await self.send(key, status=429, close=1013)
                        continue
                    if msg["method"] == "WS":
                        self.channels[key] = asyncio.Queue(64)
                    self.tasks[key] = asyncio.create_task(self.handle(key, msg, body))
                elif key in self.channels:
                    queue = self.channels[key]
                    if "close" in msg or queue.full():
                        self.tasks[key].cancel()
                    else:
                        queue.put_nowait(dict(type="websocket.receive",
                                              bytes=msg.get("bytes"), text=msg.get("text")))
        finally:
            tasks = [monitor, *self.tasks.values()]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for token in self.tokens:
                self.server._tokens.pop(token, None)
                self.server._token_keys.pop(token, None)


async def run_bridge(server):
    delay = 1
    while True:
        try:
            headers = {"Authorization": "Bearer " + phone_agenda.pc_token()}
            address = phone_agenda.ORIGIN.replace("https://", "wss://") + "/api/bridge"
            async with connect(address, additional_headers=headers, max_size=MAX_BODY+8192,
                               compression=None, open_timeout=10, ping_interval=12,
                               ping_timeout=12, close_timeout=3) as socket:
                delay = 1
                await Bridge(server, socket).run()
        except Exception as exc:
            print(f"[Jarvis Home] {type(exc).__name__}, nuovo tentativo tra {delay}s")
        await asyncio.sleep(delay)
        delay = min(30, delay*2)
