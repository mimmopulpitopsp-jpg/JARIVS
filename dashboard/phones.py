"""Trusted browsers and pending Web Push deliveries, stored beside the app."""
import base64
import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager
from urllib.parse import urlsplit


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def validate(subscription):
    url = urlsplit(subscription["endpoint"])
    host = url.hostname or ""
    if (url.scheme != "https" or url.port not in (443,None) or url.username or
        not (host in {"fcm.googleapis.com","updates.push.services.mozilla.com","web.push.apple.com"}
             or host.endswith((".push.apple.com",".notify.windows.com",".push.services.mozilla.com")))):
        raise ValueError("Servizio push non supportato")
    for field in ("auth","p256dh"):
        if not isinstance(subscription["keys"][field],str) or not subscription["keys"][field]:
            raise ValueError("Chiavi mancanti")


class Phones:
    def __init__(self, base):
        self.base = base / "data" / "phones"
        self.key = self.base / "vapid.pem"

    @contextmanager
    def db(self):
        self.base.mkdir(parents=True,exist_ok=True)
        db = sqlite3.connect(self.base/"devices.db")
        try:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS phones(id TEXT PRIMARY KEY, session TEXT UNIQUE, sub TEXT)")
                db.execute("CREATE TABLE IF NOT EXISTS deliveries(id TEXT, tag TEXT, payload TEXT, expiry REAL, retry REAL, PRIMARY KEY(id,tag))")
                yield db
        finally:
            db.close()

    def load(self):
        with self.db() as db:
            return {i:{"session_key":s} for i,s in db.execute("SELECT id,session FROM phones")}

    def remember(self, device, session):
        with self.db() as db:
            db.execute("INSERT INTO phones VALUES(?,?,NULL)",(device,session))

    def forget(self, device=None):
        with self.db() as db:
            for table in ("phones","deliveries"):
                db.execute(f"DELETE FROM {table} WHERE ? IS NULL OR id=?",(device,device))

    def public_key(self):
        from py_vapid import Vapid
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        self.base.mkdir(parents=True,exist_ok=True)
        if not self.key.exists():
            v = Vapid()
            v.generate_keys()
            v.save_key(str(self.key))
        v = Vapid.from_file(str(self.key))
        raw = v.public_key.public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    def subscribe(self, session, sub):
        if sub:
            validate(sub)
        with self.db() as db:
            if not db.execute("UPDATE phones SET sub=? WHERE session=?",
                              (json.dumps(sub) if sub else None,session)).rowcount:
                raise ValueError("Telefono non associato")
            if not sub:
                db.execute("DELETE FROM deliveries WHERE id IN (SELECT id FROM phones WHERE session=?)",(session,))

    def enqueue(self, tag, title, body, session=None):
        payload=json.dumps(dict(title=title,body=body,tag=tag),ensure_ascii=False)
        with self.db() as db:
            db.execute("""INSERT OR IGNORE INTO deliveries SELECT id,?,?,?,0 FROM phones
                          WHERE sub IS NOT NULL AND (? IS NULL OR session=?)""",
                       (tag,payload,time.time()+86400,session,session))

    def flush(self):
        now=time.time()
        with self.db() as db:
            db.execute("DELETE FROM deliveries WHERE expiry<?",(now,))
            row=db.execute("""SELECT id,tag,payload,sub FROM deliveries JOIN phones USING(id)
                             WHERE payload IS NOT NULL AND retry<=? AND sub IS NOT NULL ORDER BY retry LIMIT 1""",(now,)).fetchone()
            if not row:
                return
            device,tag,payload,sub=row
            db.execute("UPDATE deliveries SET retry=? WHERE id=? AND tag=?",(now+60,device,tag))
        try:
            from pywebpush import webpush
            subscription=json.loads(sub)
            validate(subscription)
            webpush(subscription_info=subscription,data=payload,vapid_private_key=str(self.key),
                    vapid_claims={"sub":"mailto:jarvis@localhost.local"},ttl=86400,timeout=8,
                    headers={"Urgency":"high"})
        except Exception as exc:
            code=getattr(getattr(exc,"response",None),"status_code",0)
            if code not in (404,410):
                print(f"[Push] {type(exc).__name__} {code}, nuovo tentativo tra un minuto")
                return
            with self.db() as db:
                db.execute("UPDATE phones SET sub=NULL WHERE id=? AND sub=?",(device,sub))
        with self.db() as db:
            db.execute("UPDATE deliveries SET payload=NULL WHERE id=? AND tag=?",(device,tag))
