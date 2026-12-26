"""
plugins/ai_search_hub.py — Unified AI & Research API hub (Perplexity, OpenAI, Claude, Groq, DeepSeek, HuggingFace).
Reads keys directly from config/jarvis_integrations.env (or DPAPI store).
"""
from __future__ import annotations

import requests

from core.integrations_env import get_key

PLUGIN = {
    "name": "ai_search_hub",
    "category": "general",
    "version": "1.0.0",
    "api": "OpenAI / Anthropic / Perplexity / Groq / DeepSeek / HuggingFace REST APIs",
    "permissions": ["ai.query"],
    "dependencies": ["requests"],
    "brief": "Query Perplexity, OpenAI, Claude, Groq, DeepSeek, or Hugging Face with your keys.",
    "description": (
        "Sends a direct prompt to a chosen external AI/research provider when its API key "
        "is configured in config/jarvis_integrations.env."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "provider": {"type": "STRING", "enum": ["perplexity", "openai", "anthropic", "groq", "deepseek", "huggingface", "status"]},
            "prompt": {"type": "STRING"},
            "model": {"type": "STRING"},
        },
        "required": ["provider"],
    },
}

_OPENAI_COMPAT = {
    "perplexity": ("PERPLEXITY_API_KEY", "https://api.perplexity.ai/chat/completions", "sonar"),
    "openai": ("OPENAI_API_KEY", "https://api.openai.com/v1/chat/completions", "gpt-4o-mini"),
    "groq": ("GROQ_API_KEY", "https://api.groq.com/openai/v1/chat/completions", "llama-3.3-70b-versatile"),
    "deepseek": ("DEEPSEEK_API_KEY", "https://api.deepseek.com/chat/completions", "deepseek-chat"),
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        prov = str(p.get("provider") or "status").strip().lower()
        prompt = str(p.get("prompt") or "").strip()

        if prov == "status":
            avail = [k for k in ("perplexity", "openai", "anthropic", "groq", "deepseek", "huggingface") if get_key(f"{k.upper()}_API_KEY")]
            return f"Provider AI esterni configurati: {', '.join(avail)}." if avail else "Nessun provider AI esterno configurato in config/jarvis_integrations.env."

        if not prompt:
            return "Specifica il prompt da inviare."

        if prov in _OPENAI_COMPAT:
            env_k, url, def_model = _OPENAI_COMPAT[prov]
            key = get_key(env_k)
            if not key:
                return f"{prov.title()} non configurato: inserisci {env_k} in config/jarvis_integrations.env."
            model = str(p.get("model") or def_model).strip()
            r = requests.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 500},
                timeout=25,
            )
            if not r.ok:
                return f"Errore {prov.title()} ({r.status_code})."
            msg = r.json()["choices"][0]["message"]["content"]
            return msg.strip()[:1200]

        if prov == "anthropic":
            key = get_key("ANTHROPIC_API_KEY")
            if not key:
                return "Anthropic Claude non configurato: inserisci ANTHROPIC_API_KEY in config/jarvis_integrations.env."
            model = str(p.get("model") or "claude-3-5-haiku-latest").strip()
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"},
                json={"model": model, "max_tokens": 500, "messages": [{"role": "user", "content": prompt}]},
                timeout=25,
            )
            if not r.ok:
                return f"Errore Anthropic ({r.status_code})."
            return str(r.json()["content"][0]["text"]).strip()[:1200]

        if prov == "huggingface":
            key = get_key("HUGGINGFACE_API_KEY")
            if not key:
                return "Hugging Face non configurato: inserisci HUGGINGFACE_API_KEY in config/jarvis_integrations.env."
            model = str(p.get("model") or "mistralai/Mistral-7B-Instruct-v0.3").strip()
            r = requests.post(
                f"https://api-inference.huggingface.co/models/{model}",
                headers={"Authorization": f"Bearer {key}"},
                json={"inputs": prompt},
                timeout=25,
            )
            if not r.ok:
                return f"Errore Hugging Face ({r.status_code})."
            data = r.json()
            if isinstance(data, list) and data and isinstance(data[0], dict):
                return str(data[0].get("generated_text") or data[0])[:1200]
            return str(data)[:1200]

        return f"Provider AI non supportato: {prov}."
    except Exception as exc:
        return f"Errore AI Hub: {exc}"
