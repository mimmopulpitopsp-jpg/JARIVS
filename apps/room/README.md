# JARVIS Stanza

App Android per il Galaxy A51 (Android 13, ARM64). Il telefono ascolta e risponde anche a PC spento. L’Echo Dot funziona come altoparlante Bluetooth. Il PC serve per i comandi Windows, i plugin desktop e le funzioni affidate al processo Windows. Il servizio Android gestisce la voce della stanza e non sostituisce la dashboard, il server di Home Assistant o il servizio cloud dell’agenda.

## Uso in Stanza 1.6

1. Apri **Stanza**, consenti microfono e notifiche, poi controlla il pulsante in alto. Quando indica **Di’ «Jarvis»**, pronuncia il nome, attendi la vibrazione e fai la richiesta. Lo stesso pulsante avvia e ferma il microfono del telefono. Puoi fermarlo anche dalla notifica.
2. Per usare il PC, tieni JARVIS desktop aperto e sbloccato sulla stessa rete del telefono abbinato. Dalla finestra desktop, il pulsante **PC** o **F4** spegne e riaccende solo il microfono Windows. Quando leggi **PC · Mic spento** su Stanza puoi comunque dire «Jarvis», poi «Apri il blocco note sul PC». I comandi Windows mantengono le normali richieste di conferma.
3. Durante la richiesta del telefono, JARVIS evita di mescolare i due ingressi e rimanda l’audio al telefono. Al termine riprende l’ingresso PC solo se era abilitato. Puoi nascondere la sfera con **×** senza interrompere la risposta. La sfera segue ascolto, attesa e risposta. La reattività della voce di riserva dipende dal motore di sintesi Android.
4. Per riprodurre le risposte sull’Echo, associalo dalle impostazioni Bluetooth del telefono e selezionalo come uscita multimediale. Il telefono continua a usare il proprio microfono.

| Esempio dopo la vibrazione | Dove viene gestito |
| --- | --- |
| Metti la radio jazz. Ricetta pizza. | Telefono |
| Metti musica jazz su Spotify. | Sessione o app Spotify del telefono |
| Fammi vedere un video di scienza. | Tenta l’apertura del primo video su YouTube |
| Cerca un video di scienza. | Mostra i risultati per la scelta manuale |
| Metti la radio sul PC. Apri il browser sul computer. | PC abbinato, anche con il microfono PC spento |
| Che ore sono? Che giorno è oggi? | PC se disponibile, altrimenti telefono |
| Come funziona un’eclissi? | PC se disponibile, altrimenti Gemini sul telefono se configurato |
| Accendi il computer. | Se il PC non è raggiungibile, il telefono usa Wake-on-LAN dalla rete di casa. Richiede un PC predisposto. |

Se un comando è già stato inviato e si perde la connessione, controlla il risultato sul PC prima di ripeterlo. Stanza evita di eseguirlo di nuovo in locale.

## Privacy e rete

- Riconoscimento offline Vosk. Il modello inglese rileva il nome e quello italiano trascrive la richiesta successiva, fino a 15 secondi. Il comando va pronunciato dopo la vibrazione. Le attivazioni errate sono possibili. Chiunque a portata di microfono può dare comandi.
- Dopo l’attivazione, Stanza prova a gestire musica e cucina sul telefono. Le richieste che nominano PC, computer, desktop o Windows hanno priorità sui comandi multimediali locali. Per le altre richieste non gestite sul telefono, invia l’audio al PC abbinato. Quando il PC non è disponibile, Stanza può gestire alcune richieste localmente e invia le altre domande come testo a Gemini se configurato. Si applicano le quote del proprio account.
- La chiave Gemini viene cifrata sul PC con la chiave pubblica generata dall’app e salvata in forma cifrata su Android. Disinstalla l’app per cancellare i dati locali. Se perdi il telefono revoca la chiave presso il fornitore e disconnetti i dispositivi dal pannello del PC.
- Il canale TCP 8002 usa TLS per voce, stato del microfono PC, avvisi e sincronizzazione dei ricordi condivisi. Il solo collegamento di sincronizzazione non trasmette audio. L’app verifica la chiave pubblica del PC e il PC verifica l’identità generata dal telefono. Non occorre esporre porte Internet. La revoca dei telefoni sul desktop revoca anche questo abbinamento. Se cambia l’IP del PC ripeti l’abbinamento USB.
- Dopo il collaudo si può scollegare il cavo e disattivare il debug USB. L’app non dipende da Termux.

## Schermata smart, musica e video

- **Ora** si adatta alla rotazione impostata su Android. Tocca il meteo per configurare la città o consultare le previsioni. Puoi aprire **Musica**, **Agenda**, **Casa** e **Cucina** dalla barra inferiore o con uno scorrimento orizzontale. In **Agenda** puoi annullare i timer locali. Gli avvisi contrassegnati con PC si gestiscono dal computer. Se Android non consente gli allarmi esatti, gli avvisi possono arrivare in ritardo.
- Lo schermo sempre acceso è attivo all’avvio; per mantenerlo sopra altre app Android chiede **Mostra sopra altre app**. Questa opzione consuma batteria: usare il telefono collegato all’alimentazione e abilitarne la protezione batteria nelle impostazioni Samsung.
- In **Musica** scrivi il titolo e tocca **Spotify** o **YouTube** per chiedere la riproduzione. Puoi anche incollare un link YouTube. **Cerca su Spotify** e **Cerca video** aprono i risultati. La radio rimane separata dai comandi Spotify.
- Accedi a Spotify sul telefono. Per copertina, posizione e controllo della sessione attiva, tocca **Collega i controlli di Spotify** e abilita l’accesso alle notifiche Android. Se la sessione permette la ricerca, Stanza invia la richiesta al lettore. Se dopo 3,5 secondi non rileva progressi, prova ad aprire l’app. Quando l’app non gestisce la richiesta, Stanza apre la ricerca Spotify o il browser. Account, dispositivo attivo e disponibilità del brano possono richiedere un tocco. Non serve JARVIS desktop per la riproduzione.
- Per i video, se è configurata la chiave YouTube Data API v3, Stanza cerca il primo video per la riproduzione oppure fino a cinque risultati incorporabili per la selezione. Senza chiave, per la riproduzione prova a identificare un video dai metadati pubblici dei risultati. La ricerca viene inviata a YouTube. Se non trova un identificativo o serve scegliere una diretta, apre i risultati nell’app o nel browser. La riproduzione rimane nel lettore YouTube. Le richieste esplicitamente destinate al PC seguono il collegamento desktop.
- La chiave YouTube viene salvata nelle impostazioni locali. Limitala alla Data API v3 e all’app quando possibile. Il player incorporato è isolato dalla schermata con il bridge Android.
- **Cucina** contiene quattro ricette guidate. Prova «ricetta pizza», «avanti» e «avvia il timer».
- L’invio degli allegati continua a usare TLS con certificato PC verificato e la stessa identità Android autorizzata dall’abbinamento USB. Il PC riceve i file sulla porta TCP 8003, li salva nella cartella JARVIS Uploads e li mostra nella dashboard; le immagini raster hanno anche un’anteprima. Il limite è 500 MB, i nomi vengono ripuliti e i file incompleti vengono rimossi.

## Home Assistant opzionale

Home Assistant è un servizio da eseguire su un host Linux/Docker/Raspberry Pi; non viene installato né mantenuto attivo su Android. Nell’app configura l’indirizzo IPv4 privato raggiungibile dalla rete locale, la porta HTTP (di norma 8123) e un token di accesso a lunga durata. Per i dispositivi HA inserisci l’entity ID completo, ad esempio `light.salone`; senza entity ID l’app usa i percorsi HTTP diretti configurati per quel dispositivo. Il traffico HTTP è consentito solo verso indirizzi RFC1918 letterali (`10/8`, `172.16/12`, `192.168/16`); nomi host e IP pubblici sono rifiutati. Conserva il token come una credenziale e revocalo se il telefono viene perso.

Per gli annunci sull’Echo configura nell’istanza HA l’integrazione ufficiale **Alexa Devices** e lo script `script.jarvis_avviso` che inoltra il campo `messaggio` a `notify.<nome_echo>_announce`. JARVIS usa l’annuncio HA se riesce; in caso contrario ripiega sulla voce locale e registra l’errore. In questo modo non ripete il messaggio via Bluetooth dopo un annuncio HA riuscito. Verifica sul dispositivo l’anello luminoso e l’assenza di doppioni; via Bluetooth da solo l’anello non è controllabile.

## Manutenzione su Windows

Dalla radice del progetto, con un solo telefono USB autorizzato, per ricompilare e reinstallare usa

```powershell
python apps/room/build.py
python -X utf8 apps/room/pair.py --install
```

Se l’abbinamento è già valido, per installare la sola app aggiornata usa `adb -d install -r ../.android-jarvis/room/Stanza.apk`. Riavvia JARVIS desktop per caricare le modifiche a Windows.

La pagina usa `show.html`, `show.css` e `display.js`. Il build incorpora i tre file nell’APK. Dopo il build, con Playwright e Chromium installati, esegui `python -X utf8 apps/room/tests/display_test.py` per controllare la pagina dell’APK con un collegamento Android simulato. `tests/RoomCommandTest.java` verifica il riconoscimento del destinatario e la misura del livello audio. `tests/MediaRequestTest.java` verifica il riconoscimento di Spotify, video, comandi PC e collegamenti YouTube senza riprodurre contenuti.

Per aggiornare solo il collegamento al PC usa `python -X utf8 apps/room/pair.py`. Aggiungi `--gemini` soltanto quando vuoi trasferire la chiave configurata. L’operazione riapre l’app e interrompe l’ascolto. Riattivalo dal telefono.

La cartella locale `../.android-jarvis` contiene gli strumenti e i modelli estratti. Conserva privatamente `room/local.jks` e `room/password` per firmare gli aggiornamenti. L’APK firmato si trova in `room/Stanza.apk` e non contiene le credenziali. Il build usa JDK Temurin 17 in `java`, SDK Android 35 in `sdk`, Build Tools 35 in `bt`, gli AAR estratti di Vosk Android 0.3.75 e JNA 5.18.1 in `libvosk` e `jna`, e i [modelli Vosk](https://alphacephei.com/vosk/models) small-en-us-0.15 e small-it-0.22 in `vosk` e `italian`.

Per verificare le code audio, il blocco, la revoca e l’uso in contemporanea esegui `python -m pytest -q tests/test_room.py tests/test_dashboard_phone_audio.py tests/test_pc_microphone.py tests/test_dashboard_sheets.py`.

Il build 1.1 include anche OkHttp 3.14.9 e Okio 1.17.6 in `../.android-jarvis/okhttp.jar` e `../.android-jarvis/okio.jar`. Il campione di prova Charon «Signore, sono operativo» è in `../.android-jarvis/room/ready.pcm` (PCM16 mono, 24 kHz). Il profilo vocale e il filtro vengono letti dal progetto desktop a ogni compilazione. Il test Java `tests/ClockReplyTest.java` verifica le richieste d’orario e la convalida della risposta.

Sul Galaxy configurato, JARVIS Stanza è tra le eccezioni al risparmio energetico di Android per favorire l’ascolto a schermo spento. Per rimuovere questa eccezione via USB usa `adb -d shell cmd deviceidle whitelist -it.marklviii.stanza`.
