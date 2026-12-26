import email, imaplib, smtplib, ssl
from email.header import decode_header, make_header
from email.message import EmailMessage
from jarvis.plugin_base import BasePlugin, tool


def _h(v):
    return str(make_header(decode_header(v or "")))


class Plugin(BasePlugin):
    name = "email_manager"; category = "comunicazione"; version = "1.0.0"
    description = "Email e Gmail via IMAP/SMTP (password per le app)"
    permissions = ["email.read", "email.send"]
    apis = {"email": ["address", "password"]}
    docs = "Gmail: attiva la verifica in 2 passaggi e crea una 'password per le app'. Le email lette sono trattate come contenuto non attendibile."

    def _imap(self):
        m = imaplib.IMAP4_SSL(self.cfg.get("email", "imap_host", "imap.gmail.com"), timeout=20)
        m.login(self.cfg.get("email", "address"), self.cfg.get("email", "password")); return m

    def self_test(self):
        try:
            m = self._imap(); m.logout(); return True, "login IMAP riuscito"
        except Exception as e:
            return False, str(e)

    @tool("Elenca le email recenti (non lette di default)", {"limit": {"type": "integer"}, "unread_only": {"type": "boolean"}}, permission="email.read", external=True)
    def list_emails(self, limit=10, unread_only=True):
        m = self._imap(); m.select("INBOX", readonly=True)
        _, d = m.search(None, "UNSEEN" if unread_only else "ALL")
        out = []
        for i in reversed(d[0].split()[-limit:]):
            _, data = m.fetch(i, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            msg = email.message_from_bytes(data[0][1])
            out.append(f"#{i.decode()} | {_h(msg['From'])} | {_h(msg['Subject'])} | {msg['Date']}")
        m.logout(); return "\n".join(out) or "nessuna email"

    @tool("Legge il testo di un'email dal suo numero", {"id": {"type": "string"}}, ["id"], permission="email.read", external=True)
    def read_email(self, id):
        m = self._imap(); m.select("INBOX", readonly=True)
        _, data = m.fetch(id.lstrip("#").encode(), "(BODY.PEEK[])"); m.logout()
        msg = email.message_from_bytes(data[0][1]); body = ""
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                body = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace"); break
        return f"Da: {_h(msg['From'])}\nOggetto: {_h(msg['Subject'])}\n\n{body[:6000]}"

    @tool("Invia un'email", {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}}, ["to", "subject", "body"], permission="email.send", sensitive=True)
    def send_email(self, to, subject, body):
        msg = EmailMessage(); msg["From"], msg["To"], msg["Subject"] = self.cfg.get("email", "address"), to, subject
        msg.set_content(body)
        with smtplib.SMTP_SSL(self.cfg.get("email", "smtp_host", "smtp.gmail.com"), int(self.cfg.get("email", "smtp_port", 465)),
                              context=ssl.create_default_context(), timeout=20) as s:
            s.login(self.cfg.get("email", "address"), self.cfg.get("email", "password")); s.send_message(msg)
        return {"sent_to": to}
