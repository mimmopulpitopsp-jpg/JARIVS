import html, ipaddress, re, socket, urllib.parse
from jarvis.http import request, HttpError
from jarvis.plugin_base import BasePlugin, tool, PluginError


def _strip(h: str) -> str:
    h = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", h)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", h))).strip()


def _public(url: str):
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise PluginError("solo URL http/https")
    for info in socket.getaddrinfo(u.hostname, None):
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise PluginError("indirizzi locali/privati bloccati (protezione SSRF)")


class Plugin(BasePlugin):
    name = "web_research"; category = "ai"; version = "1.0.0"
    description = "Ricerca web (Brave/Tavily o DuckDuckGo) e lettura pagine"
    permissions = ["web.read"]
    apis = {}   # le chiavi sono opzionali
    docs = "Con brave_api_key o tavily_api_key la ricerca e' piu' affidabile; altrimenti fallback DuckDuckGo."

    @tool("Cerca sul web", {"query": {"type": "string"}, "count": {"type": "integer"}}, ["query"], permission="web.read", external=True)
    def search(self, query, count=5):
        if self.cfg.is_set("web_research", "brave_api_key"):
            r = request("GET", "https://api.search.brave.com/res/v1/web/search", params={"q": query, "count": count},
                        headers={"X-Subscription-Token": self.cfg.get("web_research", "brave_api_key")})
            items = [(x["title"], x["url"], x.get("description", "")) for x in r.get("web", {}).get("results", [])]
        elif self.cfg.is_set("web_research", "tavily_api_key"):
            r = request("POST", "https://api.tavily.com/search", json_body={"api_key": self.cfg.get("web_research", "tavily_api_key"), "query": query, "max_results": count})
            items = [(x["title"], x["url"], x.get("content", "")[:300]) for x in r.get("results", [])]
        else:
            page = request("GET", "https://html.duckduckgo.com/html/", params={"q": query})
            items = [(_strip(t), urllib.parse.unquote(u.split("uddg=")[-1].split("&")[0]), "")
                     for u, t in re.findall(r'class="result__a" href="([^"]+)">(.*?)</a>', page, re.S)[:count]]
        return "\n".join(f"{i+1}. {t}\n   {u}\n   {_strip(d)}" for i, (t, u, d) in enumerate(items)) or "nessun risultato"

    @tool("Scarica una pagina web e ne estrae il testo", {"url": {"type": "string"}, "max_chars": {"type": "integer"}}, ["url"], permission="web.read", external=True)
    def fetch_page(self, url, max_chars=8000):
        _public(url)
        return _strip(request("GET", url, timeout=20))[:max_chars]
