"""Run on an always-on device in the same LAN as the target desktop."""
import argparse
import asyncio
import getpass
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import time
import urllib.request
import urllib.error
import uuid

ORIGIN = "wss://jarvis-agenda-f94533b0.pulpitocosimoalessandro.workers.dev"
CONFIG = Path.home() / ".jarvis-wake.json"
USER_AGENT = "JarvisWake/1.1"


def target(mac, broadcast):
    raw = re.sub("[:-]", "", mac)
    if not re.fullmatch("[0-9a-fA-F]{12}", raw):
        raise ValueError("Indirizzo MAC non valido.")
    address = bytes.fromhex(raw)
    if address[0] & 1 or not any(address):
        raise ValueError("Indica il MAC della scheda Ethernet.")
    ip = ipaddress.IPv4Address(broadcast)
    if not any(ip in ipaddress.IPv4Network(prefix) for prefix in
               ("10.0.0.0/8", "192.168.0.0/16", "172.16.0.0/12")):
        raise ValueError("Indica il broadcast della rete privata di casa.")
    return b"\xff" * 6 + address * 16, (str(ip), 9)


def setup():
    while True:
        code = re.sub(r"[\s-]", "", getpass.getpass("Codice monouso mostrato sul PC: ")).lower()
        if re.fullmatch("[a-f0-9]{12}", code):
            break
        print("Servono 12 caratteri da 0 a 9 e da A a F. Riprova.")
    request = urllib.request.Request(ORIGIN.replace("wss:", "https:")+"/api/wake-claim",
                                     data=json.dumps(dict(code=code)).encode(),
                                     headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise SystemExit("Codice errato, scaduto o già usato. Generane uno nuovo sul PC.")
        raise SystemExit(f"Servizio di abbinamento non disponibile (HTTP {exc.code}).")
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Connessione o risposta non valida: {exc}")
    profile = data.get("profile") or {}
    mac, broadcast = profile.get("mac"), profile.get("broadcast")
    while True:
        mac = mac or input("MAC Ethernet del PC: ").strip()
        broadcast = broadcast or input("Broadcast della rete di casa: ").strip()
        try:
            target(mac, broadcast)
            break
        except ValueError as exc:
            print(exc)
            mac = broadcast = None
    token = data["token"]
    if not re.fullmatch("[a-f0-9]{64}", token):
        raise ValueError("Chiave non valida.")
    tmp = CONFIG.with_suffix("."+uuid.uuid4().hex+".tmp")
    with open(tmp, "x", encoding="utf-8", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
        json.dump(dict(mac=mac, broadcast=broadcast, token=token), f)
    tmp.replace(CONFIG)


def enable_boot():
    path = Path.home()/".termux"/"boot"/"jarvis-wake"
    path.parent.mkdir(parents=True, exist_ok=True)
    import shlex
    path.write_text("#!/data/data/com.termux/files/usr/bin/sh\ntermux-wake-lock\n"
                    "exec python -u "+shlex.quote(str(Path(__file__).resolve()))+
                    ' > "$HOME/.jarvis-wake.log" 2>&1\n', encoding="utf-8")
    path.chmod(0o700)
    print("Avvio con Termux:Boot configurato.")


async def respond(ws, packet, destination):
    last = -float("inf")
    async for raw in ws:
        try:
            msg = json.loads(raw)
            job = str(uuid.UUID(msg["wake"]))
            if not 0 < msg["expires"] - time.time()*1000 <= 30000:
                continue
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if time.monotonic() - last < 10:
            continue
        last = time.monotonic()
        sent = False
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                for _ in range(3):
                    sent |= sock.sendto(packet, destination) == len(packet)
                    await asyncio.sleep(.15)
        except OSError:
            print("Errore di rete locale.", flush=True)
        await ws.send(json.dumps(dict(id=job, sent=sent)))


async def run(config):
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus
    packet, dest = target(config["mac"], config["broadcast"])
    headers = {"Authorization": "Bearer " + config["token"]}
    delay = 1
    while True:
        try:
            async with connect(ORIGIN+"/api/wake-relay", additional_headers=headers, user_agent_header=USER_AGENT,
                               max_size=512, open_timeout=10, ping_interval=20,
                               ping_timeout=12, close_timeout=3) as ws:
                print("Accensione da remoto pronta.", flush=True)
                delay = 1
                await respond(ws, packet, dest)
                # Async iteration ends normally for a clean server restart.
        except InvalidStatus as exc:
            if exc.response.status_code in (401, 403):
                raise SystemExit("Chiave rifiutata. Ripeti la configurazione.")
        except ConnectionClosed as exc:
            if exc.rcvd and exc.rcvd.code in (4002, 4003):
                raise SystemExit("Dispositivo sostituito o revocato.")
        except (OSError, TimeoutError, InvalidHandshake):
            pass
        print(f"Riconnessione tra {delay} s.", flush=True)
        await asyncio.sleep(delay)
        delay = min(delay*2, 30)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", action="store_true", help="Configura e avvia")
    parser.add_argument("--boot", action="store_true", help="Abilita Termux:Boot su Android")
    args = parser.parse_args()
    try:
        from websockets.asyncio.client import connect
    except ImportError:
        raise SystemExit('Installa la dipendenza con python -m pip install "websockets>=14,<18"')
    if args.setup or not CONFIG.exists():
        setup()
    try:
        config = json.loads(CONFIG.read_text("utf-8"))
        target(config["mac"], config["broadcast"])
        if not re.fullmatch("[a-f0-9]{64}", config["token"]):
            raise ValueError()
    except (OSError, KeyError, TypeError, ValueError):
        raise SystemExit("Configurazione non valida. Esegui python ~/jarvis-wake.py --setup --boot")
    if args.boot:
        enable_boot()
    try:
        asyncio.run(run(config))
    except KeyboardInterrupt:
        pass
