# Telefono, notch e voce

## Avvisi

Sul telefono apri la [Home](https://jarvis-agenda-f94533b0.pulpitocosimoalessandro.workers.dev/) e tocca la campanella. Su iPhone usa la web app aggiunta alla schermata Home. **Attiva notifiche** invia una prova. Puoi controllare la stessa iscrizione dalla vista PC. La dashboard locale su un altro indirizzo ha una registrazione separata.

Il PC invia promemoria, sveglie, timer e la prossima scadenza delle routine vocali visibili nell’editor Agenda. Mantieni acceso il PC finché leggi **Sincronizzato**. A quel punto il cloud può inviare la notifica anche quando il computer è spento. Per le routine ricorrenti Jarvis deve poter calcolare e inviare la scadenza successiva. Le modifiche e le cancellazioni fatte offline arrivano dopo la riconnessione. Il servizio ritenta gli avvisi per un’ora dopo la scadenza.

Gli avvisi compaiono anche nella vista PC aperta. Senza permesso di notifica, la Home mostra un avviso mentre è visibile. La consegna in background richiede Web Push e Internet. Per sveglie indispensabili usa anche l’app Orologio.

Puoi scrivere «Puoi ricordarmi tra 15 minuti di telefonare?» nella chat cloud. Controlla che il promemoria appaia nell’elenco della campanella. **Ultimo avviso** indica se il servizio push ha accettato l’invio e se la web app ha confermato la visualizzazione. La conferma non indica che qualcuno abbia letto la notifica. Se gli avvisi non arrivano, apri la Home sul telefono, tocca la campanella e scegli **Ripristina notifiche**. Il telefono sostituisce la registrazione e riceve una prova. Se manca il pulsante, usa **Attiva notifiche**. Controlla anche i permessi di sistema e Full immersion.

## Accensione da Termux

Apri **Configura Android.cmd** sul PC e inquadra il QR con il telefono che rimarrà a casa. Il QR apre la [guida Android](https://jarvis-agenda-f94533b0.pulpitocosimoalessandro.workers.dev/android) anche senza debug USB. Apri Termux e Termux:Boot una prima volta, copia il comando della guida e incollalo in Termux. Genera il codice solo quando il programma lo richiede. Dopo l’abbinamento premi Invio sul PC per verificare lo stato del collegamento. Se Android è già abbinato, il comando della guida aggiorna il programma e riusa la configurazione. Il PC deve supportare Wake-on-LAN e il telefono deve restare sulla stessa rete domestica.

## Echo Dot di terza generazione

In **Audio Devices** premi **Echo Dot**. Se Windows non vede l’altoparlante, si aprono le impostazioni Bluetooth. Di’ «Alexa, associa Bluetooth» e aggiungi l’Echo in Windows. Puoi usare anche la [procedura Bluetooth di Amazon](https://digprjsurvey.amazon.com/csad/help/node/GG8S76D3BYTGC424). Riapri JARVIS, premi **Echo Dot**, verifica l’uscita con **Test** e scegli **Apply**. Se ci sono più uscite Echo seleziona quella desiderata. Per parlare usa ancora il microfono del PC.

## File

- **Home → graffetta** o **Altro → File cloud** apre l’archivio della dashboard, anche a PC spento. Tocca il nome per scaricare il file o vedere l’anteprima di testi e immagini supportate. Il contenuto resta separato dalla chat.
- **Collega PC → Altro → File del notch** mostra le due raccolte. Usa **Al notch** o **Al cloud** per fare una copia. Le due copie sono indipendenti. La graffetta della chat PC continua a inviare allegati alla chat del PC.
- **PC → Impostazioni → File del notch** mostra la stessa raccolta del notch. Trascina un file sulla barra oppure apri **File** e incolla testo o file con Ctrl+V. Usa Ctrl+C o doppio clic sulla riga per copiare il testo di un file TXT o il file selezionato. Rimuovi elimina soltanto la copia nel notch.
- Ogni archivio accetta fino a 100 elementi, al massimo 8 MB ciascuno. La capienza complessiva è 64 MB nel cloud e 256 MB nel notch. I file restano disponibili ai dispositivi autorizzati finché li elimini. La revoca di un dispositivo non cancella l’archivio.
- Per ridurre il notch fai doppio clic sulla barra superiore o usa **Tasto destro → Nascondi**. Un clic sulla linguetta lo riapre.

## Spotify e aspetto

Il pannello **Spotify** usa la sessione multimediale dell’app Windows, con il plugin Spotify come alternativa se configurato. La copertina e la durata dipendono dai dati del lettore. Se il lettore non supporta Stop viene richiesta la pausa.

**Altro → Aspetto** permette di scegliere Plasma, Sfera o Vortice e la velocità delle animazioni. Attiva **Sincronizza aspetto con il PC** per applicare la scelta del telefono anche al desktop e condividere i cambi successivi. La sincronizzazione può richiedere un ciclo del PC e uno del browser. Lo sfondo e lo schermo sempre acceso restano locali.

## Microfono del PC

In **Audio Devices** premi **TEST** accanto al microfono e parla per tre secondi a volume normale. Se leggi «Suono distorto», abbassa il livello di ingresso di Windows e riprova. Se compare «Nessun segnale», verifica il tasto muto e il dispositivo selezionato.

Con **Pausa tra le parole** puoi scegliere quanto attendere prima di considerare conclusa la frase. **Bilanciata** attende 550 ms, **Breve** 460 ms, **Naturale** 760 ms e **Lunga** 1100 ms. **Automatica** usa i tempi del servizio. Conferma con **Apply**. Se stai usando il microfono remoto, fermalo dal telefono per tornare a quello del PC.

Nella conversazione vocale sul PC JARVIS può iniziare a parlare appena riceve i primi 80 ms di audio. Il tempo necessario per riconoscere la frase e produrre quella prima parte dipende dalla connessione e dal modello. Per le richieste riconosciute come azioni attende il risultato dello strumento o la fine del turno. «Stop» interrompe anche una risposta ancora in corso di generazione.

Quando registri il profilo la conversazione è in pausa. Chiudi la finestra per riprendere subito. Dopo un minuto di inattività la procedura si chiude e scarta i campioni incompleti.

## Profili e interruzione vocale

Apri **Impostazioni → Profili vocali** sul PC o pronuncia «Jarvis, iniziamo il processo di riconoscimento vocale». Inserisci il nome, scegli **Inizia riconoscimento vocale**, poi premi **Registra** per ciascuna delle tre frasi. Usa il microfono abituale e una stanza tranquilla. Con la modalità premi per parlare tieni premuto il tasto durante la prova.

Il PC usa [un modello locale](../models/speaker/NOTICE.md) e salva il profilo protetto in `data/speakers.json`. Durante la procedura l’audio di registrazione del PC resta locale e viene scartato dopo l’analisi. Puoi rimuovere un profilo dalla stessa schermata. Dopo una frase abbastanza lunga il nome riconosciuto compare in basso. È un’indicazione e non autorizza operazioni.

Per confrontare le voci scegli **Prova il riconoscimento della voce**. Poi chiudi il pannello e chiedi a turno «Jarvis, riconosci la mia voce?» o «Chi sono io?». JARVIS usa la voce recente del microfono del PC. Se il confronto è incerto, prova una frase più lunga. Pronuncia «Stop» o «Jarvis, stop» per interrompere una risposta.

Per l’avvio scegli la sensibilità in **Profili vocali** e premi **Prova due battiti**. Batti le mani due volte a mezzo secondo di distanza, poi di’ «Wake up, Daddy’s home». Se il test rileva solo la frase o perde i battiti, prova la sensibilità alta. Il test non apre programmi. **Salva e riarma** memorizza la scelta. Chiudi il pannello e ripeti il gesto per avviare saluto, introduzione, browser, Discord e Spotify. L’avvio avviene una volta per esecuzione, salvo riarmo manuale. Per disattivarlo scegli la voce corrispondente e salva. Il riconoscimento della frase usa il motore vocale di Windows, preferibilmente con la lingua inglese installata.

## Verifica tecnica

Dalla radice del progetto esegui `python -m pytest -q tests/test_pc_microphone.py tests/test_shared_home.py tests/test_iphone_agenda.py tests/test_agenda_push.py tests/test_home_startup.py tests/test_voice_barge_in.py`. In `agenda-worker` esegui `node build.mjs` e `node test.mjs`. Il test con browser usa il Worker locale e un account fittizio come descritto nel [README della Home](../agenda-worker/README.md).
