# Echo Dot (Alexa) → JARVIS → Home Assistant (Docker Desktop)

```
Echo Dot ──► Amazon (skill "Jarvis") ──► tunnel HTTPS ──► JARVIS (porta 8788, solo /alexa/<segreto>) ──► Home Assistant (Docker, porta 8123)
```
JARVIS gira sul tuo PC (consigliato: tiene il controllo di app, finestre e schermo). Home Assistant gira in Docker Desktop.
Il PC con Docker, JARVIS e il tunnel deve restare acceso, altrimenti Alexa risponde che la skill non funziona.

## Parte 1 — Home Assistant in Docker Desktop
1. Installa **Docker Desktop** (Windows con WSL2; attiva la virtualizzazione nel BIOS se richiesto).
2. Da terminale:  `cd docker`  poi  `docker compose up -d`. Apri http://localhost:8123 e crea l'account.
3. In Home Assistant: clicca il tuo nome (in basso a sinistra) → **Sicurezza** → **Token di accesso a lunga durata** → crea "JARVIS" → copialo (si vede una volta sola).
4. In `config/apis.toml`, sezione `[home_assistant]`: `base_url = "http://localhost:8123"` e `long_lived_token = "..."`.
5. `python -m jarvis enable smart_home` poi `python -m jarvis diagnostics --apis` (deve dire che l'API e' raggiungibile).
6. Aggiungi i dispositivi in Home Assistant (Impostazioni → Dispositivi e servizi), poi gestiscili da JARVIS: dashboard → scheda **Casa**.

**Limiti di Docker Desktop su Windows (importanti):**
- niente rete "host": la scoperta automatica dei dispositivi in rete locale (mDNS/SSDP) spesso non funziona. Servizi cloud e dispositivi aggiunti con il loro indirizzo IP funzionano;
- chiavette USB Zigbee/Z-Wave richiedono un passaggio extra (usbipd-win verso WSL2) o un'altra macchina che le ospiti;
- la versione "Container" non ha lo store dei componenti aggiuntivi: servizi come Mosquitto o Zigbee2MQTT vanno aggiunti come altri container.
Se l'impianto e' complesso, una macchina dedicata con Home Assistant OS e' piu' semplice: per JARVIS cambia solo `base_url`.

## Parte 2 — Alexa
### 2.1 Un indirizzo HTTPS pubblico per JARVIS
Alexa chiama un indirizzo HTTPS su Internet, quindi serve un tunnel verso la porta **8788** (mai la 8787: e' la dashboard).
- **ngrok** (gratis, dominio fisso): crea l'account, prendi il tuo dominio statico, poi
  `ngrok http 8788 --domain=TUO-NOME.ngrok-free.app`
- oppure **Cloudflare Tunnel** con un tuo dominio (`cloudflared tunnel ...` verso `http://localhost:8788`).
Un URL che cambia a ogni avvio (tunnel "rapidi") obbligherebbe a riscrivere l'endpoint nella skill ogni volta.

### 2.2 Avvia JARVIS e leggi il percorso segreto
`python -m jarvis serve`   poi in un altro terminale   `python -m jarvis alexa-info`
Ti mostra il percorso `/alexa/<segreto>`. L'URL completo e' `https://TUO-DOMINIO/alexa/<segreto>`.

### 2.3 Crea la skill (stesso account Amazon dell'Echo Dot)
1. https://developer.amazon.com/alexa/console/ask → **Create Skill** → nome "Jarvis", lingua **Italiano (IT)**, tipo **Custom**, **Provision your own**, **Start from scratch**.
2. **Interaction Model → JSON Editor**: incolla `alexa/interaction_model_it.json` → Save → **Build Model**.
   Meglio rigenerarlo con i nomi veri dei tuoi dispositivi: `python -m jarvis alexa-model` (rifallo quando aggiungi dispositivi o scenari).
   Se la console rifiuta il nome di invocazione "jarvis" (parola singola), cambia `invocationName` in `jarvis casa`.
3. **Endpoint** → HTTPS → incolla l'URL completo → certificato: *"My development endpoint is a sub-domain of a domain that has a wildcard certificate from a certificate authority"* → Save.
4. Copia lo **Skill ID** (amzn1.ask.skill...) in `config/apis.toml`, sezione `[alexa]` → `skill_id`. Riavvia `python -m jarvis serve`: deve comparire "Alexa: in ascolto...".

### 2.4 Abbina il tuo account (una volta)
Dì all'Echo: **"Alexa, apri Jarvis"**. La prima volta risponde che non e' abbinato e crea una notifica nella dashboard con il tuo **userId**. Incollalo in `[alexa] allowed_user_ids = ["amzn1.ask.account...."]` e riavvia. Da quel momento solo tu puoi usarlo.

### 2.4b Come si parla
Dì "Alexa, apri Jarvis" e poi i comandi (la sessione resta aperta per i seguiti):
- "accendi la luce del salotto" · "spegni la luce della camera" · "apri la tapparella" · "chiudi la tapparella della camera"
- "imposta la luce del salotto al 40 per cento" · "imposta il termostato a 21 gradi"
- "avvia lo scenario cinema"
- richieste libere (passano dal modello AI): "per favore cosa ho domani", "per favore organizza il mio lavoro di domani", "ricordami di chiamare Mario"
- se la risposta richiede piu' di ~6 secondi, Jarvis dice che ci sta lavorando: chiedi poi "come e' andata?"
Alexa non permette di cambiare la parola di attivazione ("Alexa"): JARVIS risponde sempre "dentro" la skill. Le richieste libere hanno bisogno di una parola iniziale (per favore, dimmi, cerca, controlla...).

## Sicurezza
- Il tunnel espone solo `/alexa/<segreto>` sulla porta 8788; la dashboard (8787) resta locale.
- Ogni richiesta e' verificata: firma e certificato Amazon, timestamp (max 150 s), Skill ID, userId autorizzato. Se manca la libreria `cryptography`, l'endpoint **non parte**.
- Da voce **non** si eseguono operazioni sensibili: serrature, garage, cancelli e dispositivi marcati "conferma AI" creano una richiesta in dashboard → scheda Casa/Dashboard → **Approva**. Le serrature non hanno comando vocale diretto.
- Privacy: Amazon registra i comandi vocali e riceve le risposte che Jarvis legge ad alta voce. Non farti leggere dati riservati (email, password, documenti).
- Per cambiare il segreto dell'URL: cancella `data/alexa_secret` (o imposta `endpoint_secret`), riavvia, aggiorna l'endpoint nella skill.

## Se qualcosa non va
- "Si e' verificato un problema con la skill": JARVIS/tunnel spenti o URL/segreto sbagliati. Guarda dashboard → Sicurezza → Registro: righe `alexa rejected` indicano il motivo (firma, timestamp, skill id).
- "Non trovo nessun dispositivo...": il nome non corrisponde a quello in Casa o il dispositivo e' disabilitato; rigenera il modello con `alexa-model`.
- Le skill in sviluppo funzionano solo sugli Echo dello stesso account Amazon.
