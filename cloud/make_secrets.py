"""Crea secrets.json per Cloudflare: segreti di sessione e del PC, chiave Gemini.
Uso:  python make_secrets.py      poi:  npx wrangler secret bulk secrets.json      poi CANCELLA secrets.json
La chiave Gemini si scrive in un prompt nascosto: non resta nella cronologia dei comandi."""
import getpass, json, os, secrets

key = getpass.getpass("Chiave API Gemini (invio per saltare e metterla dopo): ").strip()

pc_secret = secrets.token_hex(24)
data = {
    "SESSION_SECRET": secrets.token_hex(32),
    "PC_SECRET": pc_secret,
}
if key:
    data["GEMINI_API_KEY"] = key
fd = os.open("secrets.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(data, f, indent=2)
print("\nCreato secrets.json (poi cancellalo).")
print("\nNel PC, in remote/remote_config.json aggiungi:")
print(f'  "cloud_secret": "{pc_secret}",')
print('  "cloud_url": "https://jarvis.TUO-NOME.workers.dev"   <- l\'indirizzo che ti dà Cloudflare dopo il deploy')
if not key:
    print("\nLa chiave Gemini manca: dopo il deploy esegui  npx wrangler secret put GEMINI_API_KEY")
