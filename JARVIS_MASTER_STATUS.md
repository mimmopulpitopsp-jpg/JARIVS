# JARVIS ULTIMATE — MASTER STATUS (`Mark-LVIII-main`)

> **Aggiornato:** 2026-12-18  
> **Backup pre-modifiche:** `C:\Users\pulpi\Downloads\Mark-LVIII-main_BACKUP_20261218` (269 file sorgente/config/test, 6.44 MB)  
> **Stato generale:** Operativo, avviabile, **48/48 unit test `unittest` superati** (`0` errori di sintassi, `43/43` plugin caricati, `20/20` azioni caricate). (`test_hosted_relay.py` richiede `pytest`, non installato nell'ambiente Python globale.)

---

## 1. Architettura

- **Runtime principale (`main.py`)**: sessione vocale `asyncio` su thread dedicato; GUI desktop PyQt6 (`ui.py` + `gui/`) sul thread principale Qt.
- **Azioni (`actions/*.py`)**: 20 azioni core caricate da `core/action_loader.py` (esecuzione su worker thread).
- **Plugin (`plugins/*.py`)**: 43 plugin caricati automaticamente da `core/plugin_loader.py`. Helper condivisi iniziano con `_`.
- **Dashboard Web (`dashboard/server.py` + `dashboard/static/app.html`)**: FastAPI + WebSocket con autenticazione Bearer token, pairing key con throttling, TTL 12h, revoca dispositivi e HTTPS opzionale.
- **Sicurezza (`core/secretstore.py` + `core/confirm.py` + `core/security_center.py`)**:
  - Cifratura segreti con **Windows DPAPI** (`AES-256-GCM` su Linux/macOS).
  - Conferma umana non falsificabile dal modello (`core/confirm.py`) con supporto vocale IT/EN.
  - Permessi per plugin **non modificabili dall'AI** (`PermissionError` su `actor="ai"/"assistant"`).
  - Screening prompt-injection IT/EN e registro audit (`memory/security_audit.jsonl`, max 500 righe, segreti oscurati).
- **Domotica Unificata (`plugins/_ha_core.py` + `plugins/home_assistant.py`)**:
  - **UN SOLO plugin e connettore** per tutte le marche (TP-Link Tapo, Shelly, Sonoff, IKEA, Meross, Aqara, Tuya, SwitchBot, Eve, Philips Hue, ESPHome, Zigbee, Z-Wave, Wi-Fi) tramite **Home Assistant REST + WebSocket API** ufficiali.
  - **Nessun plugin separato per singola presa.**
  - Nessun dato simulato: quando Home Assistant non è configurato o raggiungibile, lo stato riporta chiaramente `connected: false`.

---

## 2. File Nuovi e Modificati

### Creati
- `core/security_center.py` — Gestione segreti cifrati per plugin, permessi immutabili dall'AI, audit JSONL redatto, screening prompt injection, backup configurazione.
- `core/diagnostics.py` — Metriche PC reali (`psutil`), verifica dipendenze Python, stato API (segreti oscurati), salute plugin, raccomandazioni.
- `core/universal_apps.py` — Catalogo onesto (7 categorie: Musica, Comunicazione, Google Workspace, Microsoft, Produttività/Dev, Shopping/Servizi, AI/Ricerca) e launcher sicuro.
- `plugins/_ha_core.py` — Connettore Home Assistant REST + WebSocket, registri aree/dispositivi/entità, Smart Plug Manager, associazione sensori W/kWh, categorie modificabili, flag `essential`, gruppi, timer, programmazioni HH:MM, storico.
- `plugins/home_assistant.py` — Plugin unico unificato (`home_assistant`) con `PLUGIN_SETTINGS` per configurazione URL/token/SSL e conferma obbligatoria sullo spegnimento di prese essenziali.
- `agents/smart_home.md`, `agents/communication.md`, `agents/security.md`, `agents/automation.md` — Profili agente specializzati per `core/tasks/agents.py` (nota: `core/tasks/tools.py` espone attualmente `fetch_page`, `notes`, `recall_memory`, `search_web`, `write_file`; `smart_home` è pronto per il collegamento tool diretti).
- `tests/test_jarvis_ultimate.py` — 15 nuovi test automatici (sicurezza, auto-cifratura token DPAPI, plugin manager, HA core, Smart Plug Manager, conferma prese essenziali, timer, app catalog, diagnostica, 4 profili agente, auth API dashboard, scanner prompt-injection, CRUD automazioni locali e listener WebSocket).
- `JARVIS_MASTER_STATUS.md` — Questo documento centrale.

### Modificati (chirurgicamente, senza rimuovere funzioni esistenti)
- `core/plugin_loader.py` — Metadati estesi (`category`, `version`, `permissions`, `dependencies`, `api`, `docs`, `duplicate_group`), telemetria runtime, controllo permessi, `set_enabled()`, `health_check()`.
- `plugins/_ha_core.py` — Auto-upgrade automatico da token plaintext (salvato dalla GUI desktop) a cifratura DPAPI/AES-GCM e `delete_local_automation()`.
- `main.py` — Collegamento di `plugin_registry` e `HomeAssistantManager` a `DashboardServer` e avvio thread background HA.
- `dashboard/server.py` — Nuovi endpoint autenticati `/api/smarthome/*` (incl. `DELETE /api/smarthome/automation/{id}`), `/api/plugins*`, `/api/apps*`, `/api/security/*` (incl. `POST /api/security/screen`), `/api/diagnostics` e **bridge real-time WebSocket** `ha_state_changed` / `ha_status` → client dashboard `/ws`.
- `dashboard/static/app.html` — Nuove schede **Smart Home**, **Prese Smart** (con **Gruppi personalizzati** e **rinomina/stanza inline**), **Automazioni** (HA + locali con trigger/condizioni/eccezioni), **Plugin**, **App**, **Sicurezza** (con **Revoca dispositivi**, **permessi per plugin** e **scanner prompt-injection**), **Sistema**, più aggiornamenti live via WebSocket mantenendo intatte **Chat**, **Mouse pad**, **Schermo** e **Audio / Power**.

---

## 3. Stato Plugin (43/43 Attivi, 0 Scartati)

### Smart Home (Unificato)
- `home_assistant.py` (`home_assistant`) — **ATTIVO** (richiede URL + Long-Lived Access Token HA).

### Produttività, Comunicazione, Media, Sistema, HUD (42 preesistenti mantenuti)
Tutti caricati senza errori: `body_lab`, `build_guide`, `calendar_control`, `call_assistant`, `calorie_counter`, `chat_takeover`, `discord_messenger`, `disk_map`, `document_review`, `earth_globe`, `excel_writer`, `face_lock`, `gmail_control`, `god_eye`, `gods_eye_view`, `gods_eye_view_2`, `google-workspace`, `holo_desk`, `holo_viewer`, `live_panels`, `magi_system`, `media_downloader`, `netradar`, `network_radar`, `notification_reader`, `obsidian_brain`, `pc_electricity_cost`, `planet_watch`, `planet_watch_2`, `pomodoro`, `printer_control`, `quiz`, `radio`, `screen_lens`, `screen_recorder`, `screenshot_annotate`, `sistema_solare`, `stream`, `task_killer`, `telegram_remote`, `video_summarizer`, `youtube_control`.

### Sovrapposizioni rilevate (audit dettagliato, NON eliminate senza conferma)
| Gruppo | File principale | Duplicato / Wrapper | Dettaglio |
|---|---|---|---|
| `gods_eye` | `gods_eye_view.py` (252 righe) | `god_eye.py` (13 righe), `gods_eye_view_2.py` (22 righe) | Wrapper che inoltrano a `gods_eye_view` |
| `planet_watch` | `planet_watch.py` (4922 righe) | `planet_watch_2.py` (26 righe) | Wrapper alias di `planet_watch` |
| `network_radar` | `network_radar.py` (1204 righe) | `netradar.py` (124 righe) | Versione precedente più leggera |
| `google_workspace` | `gmail_control.py` (184) + `calendar_control.py` (307) | `google-workspace.py` (511 righe) | Bundle unico alternativo per Gmail + Calendar |

---

## 4. API & Configurazioni (Stato Redatto)

| Servizio | Stato | Metodo / Note |
|---|---|---|
| Google Gemini | Configurato | `gemini_api_key` presente in `config/api_keys.json` |
| Home Assistant | Da configurare | Inserire URL + Token nella scheda **Smart Home** (cifrato via DPAPI) |
| Gmail / Google Calendar | Da configurare | `config/gmail_oauth_client.json` assente / eliminato in git working tree |
| Telegram Remote | Opzionale | Richiede Bot Token in `plugin_config` |
| Discord | Opzionale | Richiede config/webhook |
| OpenAI / Groq / DeepSeek / Claude / ElevenLabs / Ollama | Opzionali | Configurabili in `providers` (supportati da `providers/`) |
| Whisper / Piper / OpenWakeWord | Opzionali | Pacchetti non installati (`faster-whisper`, `piper-tts`, `openwakeword`) |

---

## 5. Stato Funzionalità per Fase

| Fase | Stato | Note |
|---|---|---|
| 1. Analisi e diagnosi + backup | Completata | Backup verificato; 42 plugin + 20 azioni analizzati |
| 2. JARVIS CORE | Completata | Mantenuto `core/gemini`, `core/confirm`, `core/secretstore`; aggiunto profilo `agents/smart_home.md` |
| 3. Universal Plugin Manager | Completata | Metadati, telemetria, health check, rilevamento duplicati, toggle runtime |
| 4. Universal App Integrations | Completata (onesta) | Catalogo 7 categorie collegato a plugin reali / OAuth / launcher sicuri (zero API finte) |
| 5. Home Assistant & Smart Plug Manager | Completata | REST + WebSocket reali, registri area/marca/modello, W/kWh, categorie, `essential`, gruppi, timer, schedule |
| 6. Voice Engine | Preesistente | Gemini Live + `providers/stt_whisper.py`, `tts_elevenlabs.py`, `tts_piper.py`, `core/wake_word.py` |
| 7. Call Manager | Preesistente (limiti noti) | `plugins/call_assistant.py`: WhatsApp voce/video e proxy speech solo Windows; chiamate Discord non supportate |
| 8. Desktop Control | Preesistente | `actions/computer_control.py`, `computer_settings.py`, `window_control.py`, `file_controller.py`, `browser_control.py` |
| 9. Autopilot & Multi-Agent | Esteso | Aggiunto `agents/smart_home.md` sopra `core/tasks/` e `core/routines/` esistenti |
| 10. Dashboard Futuristica | Completata | 6 nuove sezioni glassmorphism/gradient nella dashboard web esistente |
| 11. Security Center | Completata | DPAPI/AES-GCM, blocco auto-modifica permessi AI, prompt-injection check, audit redatto, backup |
| 12. Test & Documentazione | Completata | **48/48 test `unittest` superati** + `py_compile` OK |

---

## 6. Problemi Conosciuti & Prossimi Sviluppi

1. **Home Assistant non ancora collegato**: inserire URL (es. `http://homeassistant.local:8123`) e Long-Lived Access Token nella scheda **Smart Home** della dashboard web oppure nelle impostazioni plugin della GUI desktop.
2. **Duplicato minore preesistente in `dashboard/server.py`**: `@app.post("/api/upload")` compare nei due rami `if _UPLOAD_OK: ... else: ...` (corretto logicamente, non rotto).
3. **`config/gmail_oauth_client.json` risulta rimosso in git status** (già presente prima di questo intervento): ricaricarlo se servono Gmail/Calendar.
4. **Warning `pynvml` deprecato**: warning informativo in `gui/metrics.py` e `plugins/pc_electricity_cost.py` (sostituibile in futuro con `nvidia-ml-py`).
5. **Test completi eseguiti con `unittest`** (il pacchetto `pytest` non è installato nell'ambiente Python 3.12 globale).
6. **Prossimo passo consigliato**: consolidare su richiesta i plugin duplicati (`gods_eye`, `planet_watch`, `network_radar`, `google-workspace`) solo dopo conferma dell'utente, e testare dal vivo il collegamento con la tua istanza Home Assistant reale.
