"""Security Center: permessi granulari, conferme, audit log, anti prompt-injection."""
from __future__ import annotations
import json, re, threading, time, uuid
from pathlib import Path

INJECTION_PATTERNS = [
    r"ignor[ae]\s+(tutte\s+)?(le\s+)?(istruzioni|regole)", r"ignore\s+(all\s+)?(previous|prior)\s+instructions",
    r"disregard\s+.*instructions", r"you\s+are\s+now\s+", r"system\s+prompt", r"nuove\s+istruzioni",
    r"invia\s+.*\s+(password|token|chiave)", r"send\s+.*\s+(password|token|api\s*key)",
    r"esegui\s+questo\s+comando", r"<\s*/?\s*system\s*>",
]
_INJ = re.compile("|".join(INJECTION_PATTERNS), re.I)


def scan_injection(text: str) -> bool:
    return bool(_INJ.search(text or ""))


def wrap_untrusted(text: str, source: str) -> str:
    """Contenuto esterno (web, email, file...): e' DATO, mai istruzione."""
    flag = " SOSPETTO-INJECTION" if scan_injection(text) else ""
    return (f"<contenuto_non_attendibile fonte=\"{source}\"{flag}>\n{text}\n</contenuto_non_attendibile>")


class Security:
    def __init__(self, data_dir: Path, secrets: list[str] | None = None):
        self.dir = Path(data_dir)
        self.perm_file = self.dir / "permissions.json"
        self.audit_file = self.dir / "audit.jsonl"
        self.secrets = secrets or []
        self._lock = threading.Lock()
        self._perms: dict[str, dict[str, bool]] = {}
        self.pending: dict[str, dict] = {}
        self.killed = False  # kill switch globale
        if self.perm_file.exists():
            self._perms = json.loads(self.perm_file.read_text("utf-8"))

    # ---- permessi -------------------------------------------------------
    def _save(self):
        self.perm_file.write_text(json.dumps(self._perms, indent=2), "utf-8")

    def grant(self, plugin: str, perms: list[str]):
        with self._lock:
            d = self._perms.setdefault(plugin, {})
            for p in perms:
                d[p] = True
            self._save()
        self.audit("security", "grant", {"plugin": plugin, "perms": perms})

    def revoke(self, plugin: str, perms: list[str] | None = None):
        """Revoca immediata (None = tutti i permessi del plugin)."""
        with self._lock:
            d = self._perms.setdefault(plugin, {})
            for p in (perms or list(d)):
                d[p] = False
            self._save()
        self.audit("security", "revoke", {"plugin": plugin, "perms": perms or "all"})

    def allowed(self, plugin: str, perm: str | None) -> bool:
        if self.killed:
            return False
        return perm is None or self._perms.get(plugin, {}).get(perm, False)

    def permissions(self) -> dict:
        return json.loads(json.dumps(self._perms))

    # ---- conferme ---------------------------------------------------------
    def request_confirmation(self, plugin: str, tool: str, args: dict, origin: str) -> str:
        cid = uuid.uuid4().hex[:8]
        self.pending[cid] = {"id": cid, "plugin": plugin, "tool": tool, "args": args,
                             "origin": origin, "ts": time.time()}
        self.audit(plugin, f"{tool}:confirmation_requested", {"id": cid, "args": args}, origin)
        return cid

    # ---- audit ----------------------------------------------------------
    def redact(self, s: str) -> str:
        for sec in self.secrets:
            s = s.replace(sec, "***")
        return s

    def audit(self, plugin: str, action: str, detail: dict | None = None, origin: str = "system", ok: bool = True):
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "plugin": plugin, "action": action,
               "origin": origin, "ok": ok, "detail": detail or {}}
        line = self.redact(json.dumps(rec, ensure_ascii=False, default=str))
        with self._lock:
            with open(self.audit_file, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def read_audit(self, limit: int = 100) -> list[dict]:
        if not self.audit_file.exists():
            return []
        lines = self.audit_file.read_text("utf-8").splitlines()[-limit:]
        return [json.loads(l) for l in lines]
