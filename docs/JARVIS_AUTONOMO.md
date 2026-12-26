# JARVIS desktop · interfaccia, voce e attività

Dalla cartella che contiene `main.py`, avvia `python main.py`. Il profilo **Vetro** mostra la **Sfera** su fondo nero. Usa il selettore in alto per passare al [Vortice](jarvis-vortice.png) o al [Plasma](jarvis-plasma.png). JARVIS ricorda la scelta al riavvio.

![Sfera e comandi di JARVIS in modalità demo](jarvis-sfera.png)

**Sistema** mostra le risorse del PC e le attività. **Registro** mostra le conversazioni e i messaggi di sistema. Premi di nuovo lo stesso pulsante per chiudere il pannello. [Vedi entrambi i pannelli aperti](jarvis-pannelli.png).

Usa **+** per allegare un file alla richiesta. Il cerchio diviso a metà nella barra inferiore apre le opzioni di aspetto. Scegli un campione di colore oppure un valore esadecimale personalizzato. Il [colore scelto](jarvis-color.png) vale sia per **Vetro** sia per **Personale** e resta attivo cambiando visualizzazione. Dall’ingranaggio puoi aprire [Memoria](jarvis-memory.png).

## Notch e Screen Lens

Il [notch](jarvis-notch.png) appare al centro del bordo superiore quando parte Screen Lens. Aprilo con un clic sul notch o sull’icona fluttuante. Puoi trascinare l’icona e nascondere il notch dal menu del tasto destro. Scrivi la richiesta e scegli **Invia** per la conversazione, **Guarda** per una risposta sullo schermo, **Disegna** per [annotazioni e schemi](jarvis-disegno.png) oppure **Guidami** per iniziare una procedura.

Durante una [guida](jarvis-guida.png) JARVIS indica il bersaglio con un anello animato. Sei tu a compiere l’azione. Lens confronta localmente immagini ridotte dello schermo principale a intervalli di circa 0,8 secondi. Se rileva un cambiamento o un clic sul bersaglio, verifica il risultato con il modello. Il passo successivo appare solo con una conferma visiva sufficientemente sicura oppure quando premi **Fatto** o dici «avanti». Anche le azioni da tastiera possono produrre un cambiamento visibile.

La guida invia al provider configurato immagini dello schermo per pianificare i passi, confrontare il prima e il dopo e verificare la conclusione. Questo può consumare quota API. Evita di mostrare contenuti privati. Il plugin mantiene i fotogrammi in memoria. Premi **Esc** o **Ferma guida** per interrompere i nuovi controlli. Una chiamata già inviata può terminare, ma il risultato viene scartato. Dopo sei verifiche automatiche per passo resta disponibile la conferma manuale. Un passo scade dopo circa tre minuti.

I [quiz di Lens](jarvis-quiz.png) mostrano il progresso, la soluzione e la spiegazione. Il [quiz desktop](jarvis-desktop-quiz.png) dispone le opzioni su due colonne. Le immagini della guida sono esempi con dati dimostrativi.

## Voce

Con Gemini Live la [trascrizione](jarvis-caption.png) appare sotto la sfera appena arrivano i frammenti di testo. Le parole più recenti si illuminano. La sincronizzazione dipende dal provider. Puoi rileggere il testo completo nel **Registro**.

Il pulsante **JARVIS** in basso a destra alterna due profili. Con Gemini Live, **JARVIS** chiede una dizione italiana misurata e un registro più grave. Un filtro locale rinforza i toni bassi e aggiunge un leggero riflesso metallico. **Naturale** disattiva sia queste indicazioni sia il filtro. Entrambi mantengono la voce di base configurata.

La scelta viene salvata. Cambiare profilo avvia una nuova conversazione Live e interrompe quella in corso. Per risolvere un problema audio usa invece la freccia circolare **Ripristina voce**, che tenta di conservare il contesto.

## Prima prova

Per sviluppare funzioni o plugin senza indicare un file scegli **Sviluppo**. Per controllare i problemi registrati scegli **Diagnosi**. Consulta la [guida a sviluppo, ripristino e OpenSkydive](sviluppo.md).

1. Apri **Attività** in alto a destra oppure premi **Ctrl+Shift+A**.
2. Scegli **Codex** e scrivi `Migliora la gestione degli errori in main.py`.
3. Lascia vuoto l’orario per partire subito. Con `14:30` il lavoro inizia alla prossima occorrenza di quell’ora locale.
4. Senza Codex attivo, la demo propone un commento di prova. **Prova su copia** scrive solo nell’area temporanea del task. **Modifica richiesta** scarta la proposta e riporta il testo nel campo di inserimento.
5. **Auto** riconosce le modifiche a JARVIS e le diagnosi. Hermes gestisce le altre deleghe di ragionamento. Per un'attività desktop chieda esplicitamente OpenSkydive; anche «JARVIS Dive» e «modalità Dive» avviano OpenSkydive.

![Confronto di prova tra due versioni di un file](jarvis-attivita.png)

## Collegare i servizi

Il desktop riusa le dipendenze in `requirements.txt`. Con una nuova installazione, esegui `python -m pip install -r requirements.txt`. Hermes è un servizio separato. Gli ZIP di riferimento non vengono importati o eseguiti da JARVIS. Il collegamento richiede un'istanza raggiungibile.

Imposta soltanto i valori dei servizi che vuoi utilizzare, nelle variabili d’ambiente o in `config/jarvis_integrations.env`. Il file di esempio è `config/jarvis_integrations.env.example`. Il caricatore dà precedenza alle variabili d’ambiente, poi alle impostazioni importate e infine al file. Mantieni le chiavi fuori dal repository.

```dotenv
HERMES_URL=http://127.0.0.1:8642
HERMES_API_KEY=
HERMES_MODEL=hermes-agent
JARVIS_CODEX_ENABLED=1
```

- **Hermes** richiede il server API abilitato e una chiave corrispondente a `API_SERVER_KEY`. JARVIS invia la richiesta a `/v1/chat/completions`. Assegna al server un profilo limitato al ragionamento. I permessi degli strumenti dipendono dalla configurazione del server.
- **OpenSkydive** viene controllato tramite MCP dall'app OpenSkydive avviata su Windows. Richiede MCP, pausa su input e conferma delle operazioni rischiose attivi nell'app. Il driver JARVIS locale e il motore Ollama integrato sono disattivati; JARVIS non modifica le conferme dell'app.
- Nella chat **Cloud** della dashboard è possibile caricare PDF, TXT, MD, CSV, PNG, JPG o WEBP fino a 10 MB. Gemini analizza il file e salva nella memoria Cloud solo una sintesi (massimo 1200 caratteri) e il nome; vengono conservate al massimo 20 sintesi e il file originale non viene conservato. Il contenuto viene inviato al provider Gemini configurato.
- **Codex** richiede una CLI autenticata nel PATH che supporti `codex exec --ephemeral --ignore-user-config --sandbox read-only`. Verifica con `codex exec --help` e `codex login status`. Usa `JARVIS_CODEX_ENABLED=0` per la demo.

Lascia vuoto l’URL per simulare Hermes. Un URL configurato con chiave mancante genera un errore esplicito. Usa HTTPS per servizi esterni. HTTP è ammesso solo per localhost o loopback.

## Consenso e ripristino

Per un servizio reale compare **Autorizza esecuzione** prima della chiamata. Con Codex ciò consente di inviare la richiesta e il sorgente del file selezionato. Controlla che il file non contenga segreti. Codex lavora in una directory temporanea, con una proposta per un singolo blocco univoco di un file Python esistente, fino a 300 kB. La proposta viene salvata in `memory/tasks/<id>/proposal.json`.

**Approva e applica** ricontrolla il confronto, le impronte e la sintassi. Riavvia JARVIS per caricare la modifica. Per tornare indietro usa **Ripristina** oppure il programma di [ripristino indipendente](sviluppo.md). Per le proposte Codex a file singolo resta anche la copia in `.jarvis_backup/<id>/<nome>.py.bak`.

## Esecuzione e limiti

Il worker desktop prosegue anche con la finestra ridotta a icona. L’app deve essere in esecuzione. La coda e gli eventi sono in `memory/tasks/`, i rapporti in `reports/`. Evita di inserire password o token negli obiettivi perché queste informazioni sono salvate localmente. Un solo task viene elaborato per volta. Le richieste di autorizzazione liberano il worker.

Per i connettori di ragionamento il limite predefinito è 3 minuti e 12 passaggi, con massimi rispettivi di 10 minuti e 30 passaggi. OpenSkydive ha un timeout tecnico di 10 minuti. Pause, ripresa e conferme delle azioni si gestiscono dall'app OpenSkydive.

Il client desktop Cloudflare utilizza ping WebSocket ogni 15 secondi e riconnessione dopo 45 secondi senza traffico. Scarta le risposte residue al cambio di sessione e respinge per 60 secondi gli ID duplicati di `remote_request` nello stesso processo. Il collegamento usa HTTPS, con eccezione dello sviluppo in loopback. Per la nuova sezione Sviluppo occorre distribuire il Worker aggiornato.

## Test

```powershell
python -m pip install pytest
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest -q tests
node --test tests/test_cloud_remote_auth.mjs
```

I test utilizzano file temporanei, una coppia di endpoint HTTP locali e risposte simulate. La prova fisica di microfono, altoparlanti, provider e telefono richiede i relativi dispositivi e servizi.
