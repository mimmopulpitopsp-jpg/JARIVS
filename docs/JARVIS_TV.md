# JARVIS sulla TV e sul telefono

Il progetto nella cartella di lavoro è già aggiornato. L'archivio Jarvis-Agenda.zip raccoglie i file modificati per questa installazione, con i percorsi relativi alla cartella di main.py. Per riportare le modifiche su un'altra copia della stessa versione, chiudi JARVIS, conserva una copia dei file locali e confronta i file prima di sostituirli. Nel pacchetto sono inclusi i sorgenti completi dei moduli modificati e le anteprime con dati dimostrativi. Configurazioni personali, chiavi e database restano sul PC.

## Avvio

1. In Windows scegli **Estendi** con Win + P e lascia come monitor principale quello su cui lavori.
2. Avvia JARVIS come al solito, oppure esegui `python main.py` nella cartella del progetto con il suo ambiente Python. Il pannello parte a schermo intero sul primo display secondario. Se ci sono più display secondari vengono ordinati da sinistra a destra, poi dall'alto in basso. Con un solo monitor JARVIS usa quello disponibile.
3. Premi **F11** per alternare finestra e schermo intero. Premi **F4** per il microfono del PC. Seleziona **Plasma**, **Vortice** o **Sfera** in alto.
4. Chiedi «Meteo a Roma» per impostare la località del pannello. Il meteo richiede una connessione e si aggiorna circa ogni 15 minuti. I dati provengono da MET Norway.
5. Prova «Apri Blocco note sul secondo monitor» o «Sposta Blocco note sulla TV». Il controllo finestre di Windows verifica il monitor di destinazione. Alcune applicazioni gestiscono autonomamente la posizione delle finestre.

## Aspetto e animazioni

Nel pannello **Aspetto** scegli **Sfondo → Nero** per eliminare griglia e bagliore di fondo. Puoi mantenere gli altri sfondi già presenti. Scegli **Movimento → Fluido, Lento o Fermo** per regolare il movimento del nucleo. Il pannello salva la scelta sul PC. La sfera usa particelle proiettate in profondità, il vortice simula un disco inclinato e il plasma combina più strati in movimento. Il tasto destro sulla sfera flottante apre sei scorciatoie. Il clic sinistro apre il notch.

## Telefono

1. Avvia JARVIS, premi **Remote** e apri sul telefono l'indirizzo locale stabile indicato dal PC. Usa sempre lo stesso indirizzo, browser e profilo, fuori dalla navigazione privata. La risoluzione di .local dipende dalla rete. In alternativa usa l'IP locale, preferibilmente con prenotazione DHCP. Su iPhone aggiungi la pagina alla schermata Home e avviala da lì prima del collegamento.
2. Premi **Collega al PC** e approva entro 45 secondi nella finestra di JARVIS. L'autorizzazione permette il controllo del PC e rimane valida dopo il riavvio. Approva solo una richiesta appena avviata da te. I codici e il QR sono facoltativi.
3. Il browser deve riconoscere il certificato HTTPS per usare il microfono. All'avvio il server genera un certificato locale in `config/certs/jarvis.crt` se necessario. Un certificato autofirmato può richiedere la configurazione della fiducia sul telefono. Verifica la provenienza direttamente sul PC e usa solo il certificato pubblico. Mantieni privata la chiave `jarvis.key`. Puoi usare una coppia certificato e chiave già attendibile per il nome locale. Evita di esporre la porta 8001 su Internet.
4. Aggiungi la pagina iniziale alla schermata Home del telefono. Usa **Parla con Jarvis**, consenti il microfono e lascia la pagina in primo piano. **Termina voce** chiude il flusso. Il microfono si interrompe anche quando nascondi la pagina. La chat resta disponibile con il microfono spento. **Mouse**, **Schermo** e **Audio** aprono i controlli del PC. Tocca **Altro** per casa, prese, automazioni, plugin, app, sicurezza, sistema e file. Qui puoi cambiare scena, scegliere lo sfondo nero e chiedere al browser di tenere lo schermo acceso. Queste preferenze visive restano sul telefono. La graffetta apre la chat con trasferimento file.
5. **Disconnetti** sul PC revoca gli accessi locali. Se elimini i dati del browser, cambi indirizzo o revochi l'accesso, dovrai autorizzare di nuovo il telefono.

## Agenda e notifiche

Tocca la campanella sul telefono, scegli **Attiva notifiche** e consenti le notifiche del browser. Verifica che arrivi il messaggio di prova. Su iOS 16.4 e successivi usa [la web app dalla schermata Home](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/). L'HTTPS deve essere attendibile anche per il servizio in background. Le notifiche contengono il testo del promemoria, quindi verifica le impostazioni di anteprima sulla schermata di blocco.

Dalla campanella puoi anche impostare o annullare avvisi. Sul PC premi il calendario o **Agenda → Nuovo**. Le date del calendario con eventi hanno un segno sotto il giorno. Premi il meteo per cambiare città. Per un conto alla rovescia vocale puoi chiedere «Avvia un timer di 90 secondi».

Il servizio Web Push usa Internet per raggiungere il telefono anche con la pagina chiusa. Il PC deve essere acceso con JARVIS in esecuzione per inviare gli avvisi puntualmente. Il controllo remoto resta locale. Il server ritenta le consegne temporaneamente fallite per un massimo di 24 ore. Gli accessi e le sottoscrizioni sono in data/phones, da mantenere privata. L'ambiente Python del progetto richiede pywebpush, incluso in requirements.txt.

## Notch, note e guida

L'icona e il notch compaiono qualche secondo dopo l'apertura della finestra. Clicca la sfera per espandere il notch e trascinala per spostarla. Il menu con il tasto destro permette di mostrare il notch e di seguire il cursore. Le note rapide vengono salvate sul PC. Per leggere le notifiche Windows e comandare Spotify devono essere attivi i rispettivi plugin, con autorizzazioni e account configurati.

Per esempio, chiedi «Guidami a salvare questo file sul secondo monitor» e porta in primo piano la finestra interessata. La guida usa i nomi e le posizioni dei controlli accessibili, con verifiche del passaggio e indicatore animato. In modalità guida non acquisisce screenshot né usa OCR. I nomi dei controlli possono essere inviati al modello configurato. Con interfacce che non espongono i controlli può fornire indicazioni testuali o chiedere conferma. «Avanti» conferma un passo. **Esc** ferma la guida. Le azioni visive separate, come **Guarda**, possono usare immagini dello schermo.

## Chiamate su Windows

In **Notch → Chiamate → Configura** puoi disattivare il rilevamento, attivo per impostazione iniziale. Il controllo si avvia con la lente e termina quando la spegni. JARVIS cerca i pulsanti accessibili nelle finestre visibili di WhatsApp Desktop e Discord per Windows, in italiano e inglese. La versione dell'app, la lingua e le finestre nascoste possono impedire il rilevamento. Il sistema non intercetta le chiamate sullo smartphone e non usa le credenziali degli account. Non c'è risposta automatica.

Se il client espone i pulsanti adatti, JARVIS ti avvisa a voce e nel notch. Scegli con un clic.

- **Rispondi** e **Rifiuta** richiamano il pulsante corrispondente nella finestra. Se la chiamata è cambiata o il comando è ambiguo, usa i comandi nativi dell'app.
- **Delega a Jarvis** verifica prima le linee audio e la configurazione Gemini. Quando l'app mostra una chiamata attiva, Jarvis si identifica come AI e chiede il consenso a elaborare la voce con Gemini. Ascolta in cuffia e premi **Ha accettato** solo dopo un sì esplicito. Prima della conferma il canale di ascolto delegato resta chiuso.
- **Ferma Jarvis** interrompe la delega. Per chiudere la telefonata o riprenderla personalmente usa il client e ripristina i tuoi dispositivi. Con le linee virtuali selezionate, anche una risposta personale usa le periferiche scelte nel client.

### Collegamento audio per la delega

Servono due percorsi audio virtuali indipendenti e un modo per sentire in cuffia la risposta alla richiesta di consenso. Il programma non installa driver né cambia le periferiche di Windows. Le linee vanno predisposte prima della chiamata.

| Percorso | WhatsApp o Discord | Notch → Chiamate → Configura |
| --- | --- | --- |
| A, voce del chiamante | Altoparlante virtuale A | **Dal chiamante** con l'estremità di registrazione A |
| B, voce di Jarvis | Microfono virtuale B | **Verso il chiamante** con l'estremità di riproduzione B |

Lascia i dispositivi principali di JARVIS e di Windows separati da A e B. Attiva il monitoraggio di A in cuffia nel tuo mixer audio. Premi **Cerca linee audio** e **Salva**. Se mancano le linee o il microfono locale sta usando lo stesso canale, la delega viene bloccata. La voce usa il sintetizzatore di sistema. Il dialogo avviene a turni e richiede un modello Gemini capace di elaborare audio. L'assistente di chiamata non ha accesso agli strumenti del PC o alla memoria personale.

Il riepilogo progressivo resta nella scheda Chiamate per la sessione corrente. Puoi cancellarlo. JARVIS non scrive file audio della chiamata su disco. Dopo il consenso, l'audio dei turni viene elaborato dal servizio Gemini. Se il chiamante ritira il consenso, ferma subito la delega. Anche il modello può segnalare la revoca. La perdita del controllo di chiamata attiva interrompe il dialogo. Il limite è di venti turni con trenta secondi di attesa per la voce.

## Suoni e avvisi

Prova «Ricordami alle 18 di preparare lo zaino» o avvia un timer da **Timer**. I nuovi avvisi singoli vengono salvati in `data/alerts.sqlite3`. JARVIS usa un suono e la voce Live quando disponibile, con sintesi vocale di sistema come riserva. Per una pronuncia italiana anche offline, scegli una voce italiana di sistema.

Per personalizzare i suoni, crea la cartella `sounds` accanto a main.py e inserisci uno o più WAV PCM. JARVIS riproduce fino a 10 secondi per file e genera un suono se il file manca.

| File | Evento |
| --- | --- |
| `sounds/alarm.wav` | Sveglia |
| `sounds/reminder.wav` | Promemoria |
| `sounds/timer.wav` | Timer |

Per ricevere l'avviso all'orario previsto, lascia il PC acceso, con audio disponibile e JARVIS in esecuzione. Gli avvisi singoli scaduti vengono recuperati al riavvio. Il blocco degli input può posticiparli. Le vecchie attività eventualmente già pianificate in Windows restano invariate.

## Sessione e verifiche

Durante il silenzio in ingresso, Gemini Live riceve 40 ms di silenzio sintetico ogni 8 secondi. Il motore locale resta escluso. Se il servizio segnala inattività con codice 1008, il client tenta il ripristino con attese progressive da mezzo secondo a 12 secondi. Rete, limiti del provider e scadenza della sessione possono comunque interrompere la conversazione.

Per ripetere i controlli automatici nel progetto usa `python -m pytest tests -q` e `node --test tests/test_cloud_remote_auth.mjs`. Il test facoltativo `python tools/test_mobile_remote.py` richiede Playwright e Chromium. Usa HTTPS su loopback, un certificato temporaneo e un microfono simulato. Le prove da fare con hardware reale includono audio del telefono, ripristino dopo inattività prolungata, Spotify e spostamento delle finestre sulla TV con la sua scala DPI.
