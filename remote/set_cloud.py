"""Collega il PC al tuo cloud:  python -m remote.set_cloud
Chiede l'indirizzo del sito e il segreto del PC (quello stampato da cloud/make_secrets.py, prompt nascosto)
e li scrive in remote/remote_config.json."""
import getpass, json, sys
from remote import server as S

cfg = S.load_cfg()
cur = cfg.get("cloud_url", "")
url = input(f"Indirizzo del sito cloud [{cur or 'https://jarvis.tuo-nome.workers.dev'}]: ").strip() or cur
if not url.startswith("https://"):
    sys.exit("L'indirizzo deve iniziare con https://")
secret = getpass.getpass("Segreto del PC (cloud_secret, invio per tenere quello attuale): ").strip()
if secret:
    if len(secret) < 32:
        sys.exit("Il segreto è troppo corto: copia quello stampato da make_secrets.py.")
    cfg["cloud_secret"] = secret
if not cfg.get("cloud_secret"):
    sys.exit("Manca il segreto.")
cfg["cloud_url"] = url.rstrip("/")
cfg["public_url"] = cfg["cloud_url"]
S.CFG_PATH.write_text(json.dumps(cfg, indent=2), "utf-8")
print("Fatto. Riavvia Jarvis: il PC si collega da solo al cloud.")
