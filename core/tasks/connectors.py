"""Adapters for the Hermes API server."""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import requests

from core.integrations_env import get_key


def development_intent(goal):
    """Conservative fallback for tools that receive the user's verbatim goal."""
    verbs = r"\b(aggiungi|migliora|ottimizza|implementa|correggi|risolvi|modifica|aggiorna|crea|sviluppa|fix|improve|develop|refactor|build|add)\b"
    targets = r"\b(jarvis|notch|dashboard|plugin|tuo codice|tuo sistema|tua memoria|riconoscimento vocale|codice sorgente|your code|questa funzionalit[àa]|[\w-]+\.py)\b"
    if re.search(r"\b(analizza|diagnostica|verifica|audit|controlla|esamina)\b.*\b(tuo codice|prestazioni di jarvis|tuoi problemi|errori ricorrenti|problemi di prestazioni|diagnostica di jarvis)\b", goal, re.I):
        return "audit"
    text = re.sub(r"^(?:hey |ehi )?jarvis[,\s]+", "", goal.strip(), flags=re.I)
    if re.search(r"\b(controlla|verifica|scopri|capisci|indaga) (?:perch[ée]|come mai)\b", text, re.I) and re.search(targets, text, re.I):
        return "audit"
    if re.search(r"^(?:come |perché |cosa |quali |che cos|spiega|mostrami)", text, re.I):
        return ""
    if re.search(verbs, text, re.I) and re.search(targets, text, re.I):
        return "development"
    return ""


def route(goal, agent="auto"):
    if agent == "skyvern":
        raise ValueError("Agente desktop disattivato. Per le attività desktop usa OpenSkydive.")
    if agent != "auto":
        return agent
    if (re.search(r"\bcodex\b", goal, re.I)
            or (re.search(r"\b\w+\.py\b", goal, re.I) and re.search(
                r"\b(modifica|migliora|aggiorna|correggi|risolvi|refactor|fix|improve|update)\b", goal, re.I))):
        return "codex"
    if kind := development_intent(goal):
        return kind
    return "hermes"


def endpoint(agent):
    if agent == "codex":
        return "Codex CLI" if get_key("JARVIS_CODEX_ENABLED") == "1" else ""
    url = get_key(agent.upper() + "_URL").rstrip("/")
    if not url:
        return ""
    parsed = urlsplit(url)
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if (not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment
            or not (parsed.scheme == "https" or (local and parsed.scheme == "http"))):
        raise ValueError("Endpoint non valido. Usa HTTPS o un server locale.")
    return url


def execute(task, step, remaining):
    agent, url, goal = task["agent"], task["endpoint"], task["task"]
    if agent == "skyvern":
        raise ValueError("Agente desktop disattivato. Per le attività desktop usa OpenSkydive.")
    if not url:
        step("Esecuzione locale di prova")
        return f"DEMO · {agent.title()} non configurato. Nessuna richiesta inviata.\nSimulazione del piano."
    token = get_key(agent.upper() + "_API_KEY")
    if not token:
        raise ValueError(f"Manca {agent.upper()}_API_KEY.")
    headers = ({"Authorization": "Bearer " + token, "Idempotency-Key": task["id"]}
               if agent == "hermes" else {"X-API-Key": token})

    def call(method, path, body=None):
        try:
            with requests.request(method, url + path, headers=headers, json=body,
                                  timeout=min(60, remaining()),
                                  allow_redirects=False, stream=True) as response:
                if not 200 <= response.status_code < 300:
                    raise ValueError(f"{agent} · HTTP {response.status_code}")
                buf = bytearray()
                for chunk in response.iter_content(16384):
                    remaining()
                    buf.extend(chunk)
                    if len(buf) > 2_000_000:
                        raise ValueError("Risposta superiore a 2 MB.")
                return json.loads(buf)
        except requests.RequestException as exc:
            raise RuntimeError(f"{agent} non raggiungibile ({type(exc).__name__}).") from None

    if agent == "hermes":
        step("Hermes · analisi e piano")
        data = call("POST", "/v1/chat/completions", {
            "model": get_key("HERMES_MODEL", "hermes-agent"),
            "stream": False,
            "messages": [
                {"role": "system", "content": "Solo analisi, senza azioni esterne. Identifica vincoli, elabora un piano e verifica la risposta."},
                {"role": "user", "content": goal},
            ]})
        choice = data["choices"][0]
        if choice.get("finish_reason") not in (None, "stop"):
            raise RuntimeError("Hermes ha restituito una risposta incompleta.")
        return choice["message"]["content"]

