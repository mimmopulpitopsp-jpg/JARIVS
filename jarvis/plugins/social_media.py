"""Social Media Manager: Instagram (Graph API ufficiale). TikTok NON implementato (richiede app approvata da TikTok)."""
from jarvis.http import request
from jarvis.plugin_base import BasePlugin, tool, PluginError


class Plugin(BasePlugin):
    name = "social_media"; category = "comunicazione"; version = "1.0.0"
    description = "Instagram Business: pubblicazione foto e lettura dei media recenti"
    permissions = ["social.read", "social.publish"]
    apis = {"instagram": ["access_token", "ig_user_id"]}
    docs = ("Serve un account Instagram Business/Creator collegato a una Pagina Facebook e un token Graph API. "
            "L'immagine deve avere un URL pubblico https. Ogni pubblicazione richiede la tua conferma.")

    def _u(self, path):
        return f"https://graph.facebook.com/{self.cfg.get('instagram','graph_version','v20.0')}/{path}"

    def self_test(self):
        try:
            r = request("GET", self._u(self.cfg.get("instagram", "ig_user_id")), params={"fields": "username", "access_token": self.cfg.get("instagram", "access_token")})
            return True, f"account @{r.get('username')} raggiungibile"
        except Exception as e:
            return False, str(e)

    @tool("Pubblica una foto su Instagram", {"image_url": {"type": "string"}, "caption": {"type": "string"}}, ["image_url", "caption"], permission="social.publish", sensitive=True)
    def publish_photo(self, image_url, caption):
        if not image_url.startswith("https://"): raise PluginError("image_url deve essere un URL https pubblico")
        tok, uid = self.cfg.get("instagram", "access_token"), self.cfg.get("instagram", "ig_user_id")
        c = request("POST", self._u(f"{uid}/media"), form={"image_url": image_url, "caption": caption, "access_token": tok})
        p = request("POST", self._u(f"{uid}/media_publish"), form={"creation_id": c["id"], "access_token": tok})
        return {"media_id": p["id"]}

    @tool("Elenca gli ultimi media pubblicati", {"limit": {"type": "integer"}}, permission="social.read", external=True)
    def recent_media(self, limit=5):
        r = request("GET", self._u(f"{self.cfg.get('instagram','ig_user_id')}/media"), params={"fields": "id,caption,permalink,timestamp,like_count", "limit": limit, "access_token": self.cfg.get("instagram", "access_token")})
        return "\n".join(f"{m['timestamp']} | {m.get('like_count','?')} like | {m['permalink']} | {(m.get('caption') or '')[:80]}" for m in r.get("data", [])) or "nessun media"
