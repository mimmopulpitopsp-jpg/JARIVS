# Sviluppare JARVIS e usare OpenSkydive

## Prima richiesta

Avvia `python main.py` e apri **Attività** con **Ctrl+Shift+A**. Seleziona **Sviluppo** oppure chiedi a voce o per testo «JARVIS, aggiungi un indicatore delle attività al notch». L'orario facoltativo programma una singola esecuzione. Per una verifica senza modifiche scegli **Diagnosi** o chiedi «Analizza il tuo codice e le prestazioni». Per consultare l'indice chiedi «Quali componenti gestiscono il notch?».

1. Leggi la destinazione in **Attività** o in **Sviluppo** sul telefono. **Autorizza** consente l'invio della richiesta, dell'indice e di porzioni di codice e documentazione al provider scelto, con gli eventuali costi del servizio. Rimuovi dati privati dal progetto e dagli obiettivi. Il filtro dei segreti riconosce solo alcuni formati.
2. Segui piano, file, tentativi e test. Puoi interrompere l'attività. Una chiamata già inviata può concludersi presso il provider. Il worker scarta la risposta tardiva.
3. Controlla il confronto completo, in particolare le funzioni che leggono dati o fanno richieste di rete. Scegli **Rifiuta** o **Approva e applica**. La voce e i parametri del modello non autorizzano l'installazione.
4. Riavvia per caricare la nuova versione. All'apertura della sessione JARVIS controlla file e caricamento dei plugin modificati. Verifica anche il comportamento richiesto. Per annullare l'installazione scegli **Ripristina** e riavvia.

**Vincolo permanente sulle UI.** Conserva le interfacce desktop, notch, web e telefono. Aggiungi i controlli usando componenti, palette, font e disposizione esistenti. Un redesign significativo richiede richiesta e approvazione esplicite dell'utente. Il vincolo vive anche in `AGENTS.md` e nel prompt di ciascun provider. La conformità visiva richiede la revisione umana.

## Configurazione

- Servono Git, Python e Docker con un'immagine Linux locale autorizzata. Su questo PC è disponibile `nousresearch/hermes-agent:latest`. Il runner ne usa solo Python con le librerie già installate. Puoi indicare in `JARVIS_DEV_IMAGE` un'immagine dedicata con Python, unittest e le dipendenze del progetto, preferibilmente fissata a un digest. Il sistema evita download e installazioni. Se l'immagine o Docker manca, la verifica si ferma.
- In **Engine & Providers → Coding** scegli Gemini o un provider configurato. Per Ollama seleziona il modello e l'endpoint locale del PC. Avvia il servizio prima dell'uso. La risposta strutturata usa la [compatibilità OpenAI di Ollama](https://docs.ollama.com/api/openai-compatibility). Per lo sviluppo, un errore del provider locale non trasferisce il codice a un altro servizio.
- Per Codex installa e autentica la CLI ufficiale. Controlla `codex exec --help` e `codex login status`. L'accesso e i limiti dipendono dalle autorizzazioni dell'account. Il [modo non interattivo](https://developers.openai.com/codex/noninteractive/) viene eseguito in una cartella temporanea con `--ephemeral --ignore-user-config --sandbox read-only`. Per autorizzarne la selezione imposta `JARVIS_CODEX_ENABLED=1` nell'ambiente o in `config/jarvis_integrations.env`. `JARVIS_CODEX_MODEL` indica facoltativamente il modello per lo sviluppo multifile. Il login resta nella CLI.
- Con Codex abilitato, richieste esplicite, plugin, integrazioni e ristrutturazioni possono usare Codex. Per modifiche mirate rimane disponibile **Codex** con il nome di un singolo file Python. Se disattivato, questa modalità offre una demo su una copia. Per aggiungere provider usa `core/development/providers.py`, implementando l'adattatore e la scelta in `configured`. Gli adattatori restituiscono dati. I comandi di test e installazione restano fissi.

## Cosa viene provato

Il motore in `core/tasks/orchestrator.py` conserva coda e stato in `memory/tasks`. Le proposte multifile hanno 10 minuti predefiniti, al massimo 15 minuti, 12 passaggi e una sola correzione. La diagnosi locale valuta i campioni CPU e RAM, gli errori effettivi del registro e dei plugin, i requisiti minimi installati e gli indizi di copertura dei test. Un singolo campione alto non prova una perdita di memoria. La diagnosi produce suggerimenti e può essere programmata, senza avviare cicli di modifiche o interrogare cataloghi esterni.

Il sistema indicizza sorgenti e documenti della copia corrente, comprese le modifiche locali. Per ogni attività crea un repository Git privato con base `stable`, branch `jarvis/<id>`, commit e bundle. Non cambia l'indice Git del progetto e non pubblica su remoti. La copia comprende file di testo selezionati fino a 600 kB. Le proposte usano al massimo 12 file. Per il codice multifile sono obbligatori nuovi test `tests/test_*.py` e documentazione in `docs/`. Il confronto supporta sostituzioni esatte e nuovi file. Percorsi esterni, collegamenti, test esistenti, configurazioni, installatore, permessi, credenziali, componenti di revisione e migrazioni sono esclusi. La sostituzione di codice può rimuovere comportamenti. Controlla sempre il diff.

Docker riceve un archivio via stdin senza montaggi dell'host, rete o chiavi di configurazione. Il contenitore usa un utente senza privilegi, filesystem in sola lettura salvo aree temporanee, 512 MB di memoria, una CPU e 60 secondi. Compila i moduli principali, prova i nuovi test e le regressioni disponibili di conferma e serializzazione. Per i plugin controlla import e metadati con il caricatore reale. Una prova Linux non verifica il microfono, la grafica Windows o un servizio esterno. Per il progetto completo esegui `python -m pytest -q tests`. Imposta `JARVIS_TEST_DOCKER=1` per includere anche la prova di correzione e ripristino con Docker.

Per un plugin chiedi di usare un'API documentata e fornisci il riferimento tecnico se disponibile. Puoi salvare la documentazione locale in `docs/`. Il provider usa `plugins/_template.py`, `PLUGIN`, `PLUGIN_SETTINGS` e `run`. Configura le chiavi nel gestore dei segreti dopo l'approvazione. I file vengono scoperti al riavvio. I plugin approvati girano con i permessi di JARVIS. La prova in isolamento non certifica la sicurezza del codice installato.

## Ripristino indipendente

Alla prima installazione il componente protetto copia `recovery.py` nella cartella utente esterna al progetto, con i manifest e le versioni precedenti. Il percorso esatto appare nel rapporto. Se JARVIS non parte, chiudilo e apri PowerShell nella cartella indicata. Per ritrovarla usa `Get-ChildItem "$env:LOCALAPPDATA\JarvisDevelopment\*\recovery.py"`. Su Linux la base predefinita è `~/.local/share/JarvisDevelopment/`.

```powershell
python -I .\recovery.py list
python -I .\recovery.py rollback ID_ATTIVITA
```

Sostituisci `ID_ATTIVITA` con l'ID del manifest. Ripristina prima la versione più recente. Il programma funziona senza importare JARVIS. Verifica le impronte dei backup e dei file correnti e blocca sovrascritture di modifiche successive. Rimuove solo file aggiunti da quella versione e rimasti invariati. In caso di interruzione durante la scrittura, cerca gli stati `installing` o `restoring` e completa il rollback. Le scritture sono atomiche per file. L'installatore tenta un ripristino in caso di errore. I backup, l'indice e i bundle restano nella directory esterna. Proteggila come i sorgenti.

## Telefono e Cloud

La console accoppiata offre **Altro → Sviluppo**. Per servire la stessa versione su Jarvis Home aggiorna gli asset di `agenda-worker/public`. Mantieni `pc/index.html`, `pc/tools/index.html` e `development.js` sincronizzati con `dashboard/static/mobile.html`, `app.html` e `development.js`. Per la dashboard Cloudflare aggiorna `cloud/src/worker.js` e `cloud/web` incluso lo stesso script. Nessuna pubblicazione è automatica. La sessione Cloud con codice del PC può inviare richieste di sviluppo senza aprire mouse, schermo o chat PC. Usa **Collegati al PC** per una procedura grafica.

Il servizio opzionale permette lo sviluppo a PC spento. Serve una macchina autorizzata con copia separata del repository, dipendenze, provider e Docker locale. Esegui `python -m uvicorn tools.development_service:app --host 127.0.0.1 --port 8080 --workers 1` dietro un proxy HTTPS privato. Configura la stessa credenziale casuale di almeno 32 caratteri in `DEV_SECRET` sul servizio e nel secret store del Worker. Imposta `DEV_URL` sul Worker all'origine HTTPS del proxy senza percorso né barra finale. Mantieni credenziali e copie del repository fuori dagli asset web. Il servizio non può installare, ripristinare o usare il desktop. In **Servizio Cloud** puoi preparare, rivedere e rifiutare. Quando il PC torna disponibile scegli **Verifica sul PC**. Il PC verifica la base, ripete i test e richiede un'approvazione locale o sul telefono. Una copia divergente blocca il trasferimento.

## OpenSkydive

Il plugin pubblico è `openskydive` e inoltra l'obiettivo completo all'app OpenSkydive tramite MCP. Per richiederlo a voce o in chat usi, per esempio, «Usa OpenSkydive sulla finestra “Modulo” e inserisci LUNA nel campo Nome» oppure «Apri Calcolatrice con OpenSkydive». Anche «JARVIS Dive» e «modalità Dive» sono alias di OpenSkydive. Il driver JARVIS locale e il motore Ollama integrato non vengono avviati.

Su Windows avvii OpenSkydive e configuri un provider in **Impostazioni → Modelli**. Attivi MCP, la pausa su input e la conferma delle operazioni rischiose. JARVIS lascia intatte le conferme dell'app: richieste di conferma e ripresa si gestiscono dall'overlay di OpenSkydive. È possibile chiedere lo stato o interrompere l'attività dalla chat; il limite tecnico è di 10 minuti. Credenziali e controlli di sicurezza restano all'utente.

Dal telefono prema **Collegati al PC** e poi usi **Sviluppo** per avviare un'attività grafica. OpenSkydive deve essere già avviato sul PC e MCP attivo.
