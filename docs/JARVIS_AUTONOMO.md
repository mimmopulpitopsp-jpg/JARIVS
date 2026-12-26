# JARVIS desktop · interfaccia, voce e attività

Avvia `python main.py` dalla cartella del progetto. La [demo di 15 secondi](jarvis-demo.mp4) mostra l’interfaccia desktop con dati di esempio e trascrizioni simulate. È senza audio.

![JARVIS in ascolto e in conversazione](console-home.png)

In **Assistente** trovi la barra laterale e tre widget interattivi per Agenda, Sistema e Attività. Nelle finestre strette la barra mostra solo le icone. I widget si nascondono quando manca spazio o durante una ricerca o un quiz. Per allegare un file usa **+**. Per mostrare gli strumenti premi **Ctrl+,** o l’icona dei cursori in alto a destra.

Apri **Aspetto** nella barra laterale. Seleziona **Flusso** per la sfera dell’anteprima oppure prova **Sfera** e **Vortice**. In Flusso puoi scegliere separatamente **Colore** e **Riflesso**. Guarda [l’esempio in viola e menta](console-color.png). Puoi regolare anche movimento e sfondo. Le scelte vengono salvate sul PC.

Premi **F11** per la [modalità immersiva](console-immersive.png) a schermo intero. I comandi si nascondono dopo circa due secondi di inattività e ricompaiono quando muovi il mouse. Restano visibili mentre scrivi. Premi di nuovo **F11** per tornare alla schermata normale.

**Oggi** raccoglie agenda, meteo, stato delle attività e risorse del PC. Da qui puoi aprire **Sistema**, **Registro**, **Riposo** e **Attività**. La scorciatoia **Ctrl+Maiusc+A** apre le attività anche dalla schermata principale. La [ricerca compatta](console-globe.png) nasconde le righe delle fonti. Premi l’icona di espansione per leggere tutto.

## Animazioni e report

Le particelle reagiscono alla voce e alle trascrizioni delle risposte. Parole chiave e titoli degli strumenti attivano forme temporanee, come il globo per la ricerca web o una busta per la posta. Puoi cambiare manualmente forma. Il modello può anche chiamare il plugin `visual_scene` durante una spiegazione, se il provider permette gli strumenti e il plugin è attivo. Un grafico accetta da due a sei valori non negativi con etichette. Per tracciare una curva il modello fornisce da 3 a 64 punti tridimensionali. Il motore disegna le forme localmente e accetta solo dati.

Scrivi **report** oppure prova a dire «Jarvis, fammi il report di oggi». La [presentazione](console-report.png) passa ogni sette secondi tra attività, comunicazioni, archivio e sistema. Trascina per ruotare, premi **Pausa** per fermare l’avanzamento o seleziona un capitolo. Se hai disattivato il movimento, la presentazione aspetta il comando **Riproduci**. I conteggi derivano dalle fonti disponibili sul PC. Se una fonte ha problemi, consulta gli avvisi nella vista Agente.

## Agente personale

Scrivi **idea** seguito dal testo o usa il campo in fondo alla [vista Agente](console-agent.png). **File** usa lo stesso archivio del notch. Vengono elencati solo i file aggiunti lì. **Da rivedere**, **Chiudi** e **Riapri** cambiano lo stato nell’elenco locale. **Tra 1 ora** imposta un promemoria locale generico e segna l’elemento da rivedere.

Le fonti facoltative partono disattivate. **Gmail** richiede il plugin Gmail collegato e legge mittente e oggetto delle ultime 15 email non lette nella posta in arrivo. **Notifiche e messaggi** richiede il plugin delle notifiche e il permesso di Windows. Importa fino a 60 notifiche visibili, inclusi gli estratti dei messaggi mostrati dalle app. Il contenuto delle chat complete rimane nelle app di origine.

**In mia assenza** controlla ogni cinque minuti mentre il programma è aperto. Le parole che indicano possibili urgenze o scadenze fanno entrare l’elemento in revisione. Puoi correggere le decisioni e il controllo successivo conserverà la scelta. Le fonti abilitate vengono lette anche all’avvio, con **Aggiorna** e all’apertura di un report. Se un aggiornamento fallisce, l’ultima lettura può rimanere visibile.

**Bozza** propone un testo modificabile e **Copia** lo porta negli appunti. Le bozze restano in memoria durante la sessione finché è presente la relativa comunicazione. La vista Agente non invia risposte e non modifica lo stato delle mail. Nel database locale `data/personal.sqlite3` questa funzione salva le idee, le opzioni e le decisioni associate a identificativi ricavati tramite hash. I testi delle mail e delle notifiche non vengono scritti in questo database.


## Notch e Screen Lens

Al primo clic sulla [barra compatta](console-notch-compact.png) si apre **Oggi**. I tre riquadri permettono di passare alla chat, aprire **Sistema** sul desktop e impostare un timer. La barra inferiore collega otto sezioni (Oggi, Chat, Avvisi, Note, Timer, Spotify, Chiamate e File) e sei scorciatoie per Sistema, dispositivi, Agenda, Report 3D, Agente e aggiunta di file. Un clic sulla sfera flottante apre direttamente la [chat del notch](console-notch-chat.png), con le scorciatoie **Report 3D** e **Agente**.

L’icona del grafico in alto attiva le [metriche compatte](console-notch-metrics.png) con CPU, GPU, RAM, rete e ora. Trovi la stessa opzione nel menu del tasto destro. Quando copi qualcosa, la notifica nel notch indica il tipo di contenuto.

Il [notch](console-notch.png) appare al centro del bordo superiore quando parte Screen Lens. Aprilo con un clic sul notch o sull’icona fluttuante. Puoi trascinare l’icona e nascondere il notch dal menu del tasto destro. Scrivi la richiesta e scegli **Invia** per la conversazione, **Guarda** per una risposta sullo schermo, **Disegna** per [annotazioni e schemi](jarvis-disegno.png) oppure **Guidami** per iniziare una procedura.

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
