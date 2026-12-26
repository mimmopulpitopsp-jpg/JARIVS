# JARVIS

Assistente AI modulare: core con tool-use, Plugin Manager, Autopilot, Security Center, dashboard web. Solo libreria standard (Python ≥ 3.11).

## Avvio rapido
```
python -m jarvis plugins          # stato di tutti i plugin e cosa manca
python -m jarvis enable tasks     # attiva un plugin (concede i suoi permessi)
python -m jarvis enable-all       # attiva quelli con dipendenze a posto
python -m jarvis serve            # dashboard su http://127.0.0.1:8787 (token in data/auth_token)
python -m jarvis ask "organizza il mio lavoro per domani"
python -m jarvis run organizza_domani
python -m jarvis diagnostics --apis --tests
python -m unittest discover -s tests -t .
```

## Tutte le API in un solo file: `config/apis.toml`
Compila solo i servizi che usi. Ogni valore si può sovrascrivere con `JARVIS_<SEZIONE>_<CHIAVE>`. Se manca una chiave, il plugin lo dice chiaramente (CLI, dashboard, diagnostica) e non simula nulla.

| Plugin | Sezione apis.toml | Note |
|---|---|---|
| Cervello / translation | `anthropic` | api_key |
| telegram | `telegram` | bot_token da @BotFather |
| whatsapp | `whatsapp` | WhatsApp Cloud API (Meta); solo contatti autorizzati |
| email_manager (Gmail) | `email` | password per le app |
| google_calendar | `google_calendar` | OAuth client + refresh_token |
| call_manager | `twilio` | webhook `/twilio/voice`, firma verificata |
| voice | `voice` | locale (pyttsx3) o ElevenLabs |
| discord | `discord` | webhook |
| web_research | `web_research` | chiavi opzionali (Brave/Tavily) |
| computer_control | `computer_control` | cartelle, app e script in allowlist |
| social_media | `instagram` | Graph API (account Business); TikTok non implementato |
| vision, code_assistant, multi_agent, meetings | `anthropic` | code_assistant: `[code_assistant].project_roots` |
| browser_automation | `browser_automation` | `pip install playwright && playwright install chromium`; domini in allowlist |
| window_control | — | `pip install pyautogui PyGetWindow`; serve un desktop (Windows) |
| tasks (con promemoria in background), contacts, notifications, memory_manager, documents (anche creazione .docx), context_awareness | — | locali, nessuna API |
| smart_home | `home_assistant` | base_url + token di accesso a lunga durata di Home Assistant |

## Smart Home (Home Assistant)
1. In Home Assistant: Profilo -> Sicurezza -> "Token di accesso a lunga durata".
2. Inserisci `base_url` e `long_lived_token` in `[home_assistant]` di `config/apis.toml`.
3. `python -m jarvis enable smart_home`, poi `python -m jarvis diagnostics --apis` per verificare la connessione.

Strumenti: `list_devices`, `get_state`, `list_sensors`, `energy_report`, `list_scenes`, `control_light`, `set_climate`, `control_cover`, `control_switch`, `activate_scene`, `call_service`.
Serrature, allarmi, garage e cancelli passano solo da `call_service` e chiedono sempre la tua conferma; servizi di sistema (riavvio, shell_command, hassio...) sono bloccati.

## Pannello "Casa" (dashboard -> scheda Casa)
Tutto a click, senza scrivere file:
- **Comandi:** luci (accendi/spegni + luminosita'), termostato (− / + e modalita'), tapparelle (▲ ■ ▼ e posizione), prese, scenari/script.
- **Configura (✎):** nome tuo e stanza per ogni dispositivo, "JARVIS puo' comandarlo" (si/no), "chiedi conferma quando lo usa l'AI". I tuoi click diretti non chiedono la conferma AI.
- **Solo dispositivi abilitati:** modalita' restrittiva: JARVIS vede e usa solo cio' che abiliti.
- **Serrature, garage, cancelli:** il click crea una richiesta in "Conferme in attesa": si apre solo se premi Approva.
- **Energia:** barre dei consumi istantanei e contatori. **Sensori:** valori in tempo reale.
- **Scenari:** "Crea scenario", spunta i dispositivi, dai un nome: salva lo stato attuale (esclusi accessi e sensori). Esegui/Elimina dalla stessa scheda.
- Test UI automatico: `cd tests/ui && npm i jsdom && node home_panel_ui.js` (dopo `python ui_server.py`).

Scenario automatico = workflow dell'Autopilot (salvalo in `data/workflows/buonanotte.json`; adatta gli entity_id):
```json
{"name": "buonanotte", "trigger": {"type": "manual"}, "steps": [
  {"tool": "smart_home.control_light", "args": {"entity_id": "light.salotto", "on": false}},
  {"tool": "smart_home.control_cover", "args": {"entity_id": "cover.tapparella_camera", "action": "close"}},
  {"tool": "smart_home.set_climate", "args": {"entity_id": "climate.casa", "temperature": 18}}]}
```
Per usare un plugin tuo diverso: `python -m jarvis install-plugin file.py` (vedi `plugins/_template.py`).

## Alexa (Echo Dot) e Home Assistant in Docker
Guida completa in `docs/ALEXA_E_HOME_ASSISTANT.md`. Home Assistant: `cd docker && docker compose up -d`. Alexa: `python -m jarvis alexa-model` (modello con i tuoi dispositivi), `python -m jarvis alexa-info` (percorso endpoint), poi `python -m jarvis serve`. Da voce le operazioni sensibili (serrature, garage) richiedono sempre l'approvazione nella dashboard.

## Note
- Gli strumenti solo locali (es. creare una riunione) funzionano anche senza chiavi API; quelli che usano il modello o un servizio esterno ti dicono cosa manca.
- Voce: `voice.start_loop` avvia l'ascolto continuo con parola di attivazione (`[voice].wake_word`); dire "basta" interrompe la risposta.
- Il code_assistant propone patch in `data/proposals/` e non le applica mai.

## Sicurezza
- Permessi per plugin (`data/permissions.json`), revoca immediata, kill switch.
- Operazioni sensibili (`sensitive=True`) richiedono approvazione esplicita: l'AI non può aggirarla (testato).
- Contenuti esterni (web, email, file) arrivano come `<contenuto_non_attendibile>`, con rilevamento di prompt injection.
- Audit log `data/audit.jsonl` con redazione dei segreti; nessuna credenziale nel codice; SSRF bloccato nella ricerca web.
- La diagnostica propone miglioramenti ma non modifica mai il codice.

## Creare un plugin
Copia `plugins/_template.py`: nome, permessi, `apis`, `dependencies` e metodi `@tool`. Viene registrato automaticamente al riavvio.
