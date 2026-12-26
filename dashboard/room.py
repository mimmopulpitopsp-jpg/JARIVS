"""TLS channel for the Android microphone paired over USB.

Client sends its 32-byte random credential and one mode byte (probe or
voice, or sync). After OK, voice uplink is raw 16 kHz PCM16, downlink is length-prefixed
24 kHz PCM16. Zero length interrupts playback.
"""
import asyncio
import hashlib
import hmac
import json
import re
import time
import ssl
import struct
from pathlib import Path

from core import inputlock

PORT = 8002
UPLOAD_PORT = 8003
MAX_UPLOAD_BYTES = 500 * 1024 * 1024
_UPLOAD_CHUNK_BYTES = 256 * 1024
PAIR = Path(__file__).resolve().parents[1] / "data" / "phones" / "room.sha256"


def paired():
    return PAIR.is_file()


def revoke():
    PAIR.unlink(missing_ok=True)


def _authorized(key):
    try:
        expected = PAIR.read_bytes()
    except OSError:
        return False
    return hmac.compare_digest(hashlib.sha256(key).digest(), expected)


def _clear(queue):
    while not queue.empty():
        queue.get_nowait()


def _safe_upload_name(raw):
    leaf = str(raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", leaf).strip(". ")
    return (name or "upload")[:180]


def _open_upload(directory, name):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    safe = _safe_upload_name(name)
    stem, suffix = Path(safe).stem, Path(safe).suffix
    counter = 0
    while True:
        candidate = safe if counter == 0 else f"{stem}_{counter}{suffix}"
        dest = directory / candidate
        try:
            return dest, dest.open("xb")
        except FileExistsError:
            counter += 1


async def receive_upload(reader, directory, max_bytes=MAX_UPLOAD_BYTES, is_allowed=None):
    """Receive the Android length-prefixed file stream without trusting its name or size."""
    if await reader.readexactly(1) != b"\x03":
        raise ValueError("invalid file marker")
    name_size = int.from_bytes(await reader.readexactly(4), "big")
    if not 0 < name_size <= 4096:
        raise ValueError("invalid filename length")
    name = (await reader.readexactly(name_size)).decode("utf-8")
    dest, output = _open_upload(directory, name)
    size_total = 0
    complete = False
    try:
        while True:
            if is_allowed is not None and not is_allowed():
                raise PermissionError("phone authorization revoked")
            chunk_size = int.from_bytes(await reader.readexactly(4), "big")
            if chunk_size == 0:
                break
            if chunk_size > _UPLOAD_CHUNK_BYTES:
                raise ValueError("file chunk too large")
            if size_total + chunk_size > max_bytes:
                raise ValueError("file exceeds upload limit")
            chunk = await reader.readexactly(chunk_size)
            if is_allowed is not None and not is_allowed():
                raise PermissionError("phone authorization revoked")
            await asyncio.to_thread(output.write, chunk)
            size_total += chunk_size
        if is_allowed is not None and not is_allowed():
            raise PermissionError("phone authorization revoked")
        output.flush()
        complete = True
        return dest, size_total
    finally:
        try:
            output.close()
        finally:
            if not complete:
                dest.unlink(missing_ok=True)


def snapshot(sync_memory, notes):
    """Only mirror shareable memories and future events intended for phones."""
    from core import alerts, phone_agenda
    from memory import config_manager, memory_manager
    shared = config_manager.share_dashboard_memory()
    result = {"shared": shared}
    if shared and notes:
        clean = {}
        for key, text in notes.items():
            if (isinstance(text, str) and 0 < len(text.strip()) <= 380
                    and re.fullmatch("[a-f0-9]{32}", key)
                    and not phone_agenda._PRIVATE.search(text)):
                clean["stanza_"+key] = text.strip()
        if clean:
            memory_manager.update_memory({"notes": clean})
        result["saved"] = [k[7:] for k in clean]
    if sync_memory or notes or not shared:
        result["facts"] = phone_agenda.memory_snapshot() if shared else []
    with alerts._open() as db:
        result["alerts"] = [
            [str(k),round(due*1000),kind,text[:500]]
            for k,due,text,kind in db.execute(
                "SELECT * FROM phone_queue WHERE due>? ORDER BY due LIMIT 256",(time.time(),))
            if kind in ("timer","reminder","alarm")
        ]
    return result


async def sync(reader, writer, key, mic_muted=None):
    # Keep one connection for changes, without streaming microphone audio.
    revision = None
    for i in range(300):
        size = int.from_bytes(await asyncio.wait_for(reader.readexactly(4), 10),"big")
        if not 0 < size <= 32768:
            return
        notes = json.loads(await asyncio.wait_for(reader.readexactly(size), 5))
        if not isinstance(notes,dict) or len(notes)>16 or inputlock.held() or not _authorized(key):
            return
        state = await asyncio.to_thread(snapshot, i % 10 == 0, notes)
        if inputlock.held() or not _authorized(key):
            return
        if mic_muted is not None:
            state["pcMicMuted"] = bool(mic_muted())
        if "facts" in state:
            current = hashlib.sha256(json.dumps(state["facts"]).encode()).digest()
            if current == revision:
                del state["facts"]
            revision = current
        data = json.dumps(state,ensure_ascii=False).encode()
        writer.write(struct.pack(">I",len(data))+data)
        await writer.drain()
        await asyncio.sleep(2)


async def handle(dashboard, reader, writer):
    from dashboard.server import _PHONE_AUDIO_FLUSH, _PHONE_AUDIO_MIME_TYPE

    if dashboard is not None:
        incoming = dashboard._phone_audio_queue
        outgoing = dashboard._phone_audio_out_queue

    async def receive():
        while True:
            data = await asyncio.wait_for(reader.readexactly(1280), 4)
            if inputlock.held() or dashboard.room_writer is not writer:
                return
            if incoming.full():
                incoming.get_nowait()
            incoming.put_nowait({"data": data, "mime_type": _PHONE_AUDIO_MIME_TYPE})

    async def send():
        while True:
            pcm = await outgoing.get()
            if inputlock.held() or dashboard.room_writer is not writer:
                return
            if pcm is _PHONE_AUDIO_FLUSH:
                pcm = b""
            writer.write(struct.pack(">I", len(pcm)) + pcm)
            await writer.drain()

    tasks = []
    try:
        hello = await asyncio.wait_for(reader.readexactly(33), 4)
        if not _authorized(hello[:32]) or hello[32] not in (0, 1, 2):
            return
        if inputlock.held():
            writer.write(b"L")
        elif hello[32] == 2:
            writer.write(b"K")
            await writer.drain()
            await sync(reader, writer, hello[:32], getattr(dashboard, "pc_mic_muted", None))
        elif dashboard is None:
            writer.write(b"N")
        elif not hello[32]:
            writer.write(b"K")
        elif dashboard._phone_audio_active:
            writer.write(b"B")
        else:
            dashboard.room_writer = writer
            dashboard._phone_audio_active = True
            _clear(incoming)
            _clear(outgoing)
            writer.write(b"K")
            tasks = [asyncio.create_task(receive()), asyncio.create_task(send())]
            await asyncio.wait(tasks, timeout=100, return_when=asyncio.FIRST_COMPLETED)
        await writer.drain()
    except (OSError, EOFError, TimeoutError, ValueError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        if dashboard is not None and dashboard.room_writer is writer:
            dashboard.room_writer = None
            dashboard._phone_audio_active = False
            _clear(incoming)
            _clear(outgoing)
        writer.close()
        await asyncio.gather(*tasks, return_exceptions=True)


async def serve(dashboard):
    from dashboard.server import BASE_DIR, _ensure_certs, _local_ip

    if not paired():
        return
    try:
        if not await asyncio.to_thread(_ensure_certs):
            raise RuntimeError("certificato locale assente")
        certs = BASE_DIR / "config" / "certs"
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(certs / "jarvis.crt", certs / "jarvis.key")
        server = await asyncio.start_server(
            lambda r, w: handle(dashboard, r, w), _local_ip(), PORT,
            ssl=context, ssl_handshake_timeout=5,
        )
        async with server:
            await server.serve_forever()
    except (OSError, RuntimeError) as exc:
        print(f"[JARVIS] Audio Android non disponibile: {exc}")


async def _handle_upload(dashboard, reader, writer):
    key = None
    ready = False
    try:
        hello = await asyncio.wait_for(reader.readexactly(33), 4)
        key = hello[:32]
        if not _authorized(key) or hello[32] != 3:
            return
        if inputlock.held():
            writer.write(b"L")
            await writer.drain()
            return
        if dashboard is None:
            writer.write(b"N")
            await writer.drain()
            return
        writer.write(b"K")
        await writer.drain()
        ready = True
        path, size = await receive_upload(
            reader,
            dashboard._uploads_dir,
            max_bytes=MAX_UPLOAD_BYTES,
            is_allowed=lambda: _authorized(key) and not inputlock.held(),
        )
        if not _authorized(key) or inputlock.held():
            path.unlink(missing_ok=True)
            writer.write(b"E")
            await writer.drain()
            return
        dashboard._latest_upload_path = path
        await dashboard.broadcast({
            "type": "file_received",
            "name": path.name,
            "size": size,
            "saved_to": str(dashboard._uploads_dir),
        })
        await dashboard._command_queue.put(
            f"[FILE_UPLOADED] path={path} | name={path.name} | size={size} bytes. "
            "The user has just uploaded this file from the phone. If they "
            "asked to inspect or process it, call file_processor with this "
            "exact path. Otherwise briefly confirm that it is available and "
            "ask what they would like done with it."
        )
        if dashboard._wake_callback:
            dashboard._wake_callback()
        writer.write(b"K")
        await writer.drain()
    except (OSError, EOFError, TimeoutError, ValueError, PermissionError) as exc:
        if ready:
            try:
                writer.write(b"E")
                await writer.drain()
            except OSError:
                pass
        print(f"[JARVIS] File Android non ricevuto: {type(exc).__name__}: {exc}")
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass


async def serve_uploads(dashboard):
    from dashboard.server import BASE_DIR, _ensure_certs, _local_ip

    if not paired():
        return
    try:
        if not await asyncio.to_thread(_ensure_certs):
            raise RuntimeError("certificato locale assente")
        certs = BASE_DIR / "config" / "certs"
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(certs / "jarvis.crt", certs / "jarvis.key")
        server = await asyncio.start_server(
            lambda r, w: _handle_upload(dashboard, r, w),
            _local_ip(),
            UPLOAD_PORT,
            ssl=context,
            ssl_handshake_timeout=5,
        )
        async with server:
            await server.serve_forever()
    except (OSError, RuntimeError) as exc:
        print(f"[JARVIS] Ricezione file Android non disponibile: {exc}")
