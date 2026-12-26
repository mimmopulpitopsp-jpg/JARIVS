JARVIS REMOTO — come funziona e come si installa
================================================

Il risultato
  • Un solo link fisso. Lo apri da dove vuoi, scrivi la password e sei dentro.
  • Se il PC è spento vedi il tasto di accensione: lo premi, il PC si accende, Windows parte,
    Jarvis parte e il sito si collega da solo. Poi parli o scrivi a Jarvis da fuori casa.
  • La dashboard ha lo stesso stile liquid glass dell'interfaccia e gli stessi personaggi
    (ARC, PALLA, SFERA, VORTICE, UMANO) che reagiscono alla voce di Jarvis.

Perché serve un dispositivo sempre acceso (il «gateway»)
  Un PC spento non può servire un sito. Il sito vive su un piccolo dispositivo di casa che resta
  acceso (Raspberry Pi, NAS, vecchio telefono con Termux, mini PC): fa da porta, controlla la password,
  manda il «pacchetto di accensione» (Wake-on-LAN) al PC e, quando Jarvis è su, gli passa i comandi.
  Consuma 2–4 W. Senza un dispositivo così, da fuori casa non c'è modo di accendere il PC.

────────────────────────────────────────────────────────
A. SUL PC (una volta sola)
  1. Copia la cartella «remote» nella cartella di Jarvis (accanto a gui, core, plugins).
  2. Tasto destro su remote\setup_pc.ps1 > Esegui con PowerShell (amministratore).
     Attiva l'accensione da rete, disattiva l'avvio rapido, apre la porta 8765 solo alla tua rete,
     scrive MAC e IP in remote\remote_config.json.
     Se vuoi anche l'avvio di Jarvis con Windows:  -Launcher "C:\...\avvia_jarvis.bat"
  3. Nel BIOS/UEFI: attiva «Wake on LAN» (o «Power on by PCI-E») e disattiva «ErP/EuP».
     Il PC deve stare col cavo di rete (il Wi-Fi di solito non si sveglia).
  4. Lo sblocco resta in Windows. Usa Windows Hello o il PIN personale sul PC.
     Jarvis può partire all’accesso da Impostazioni → Avvio automatico.

  5. Con un iPhone sulla rete Wi-Fi di casa puoi anche usare Wake Me Up.
     In Remote → Altro → Accensione PC trovi i valori da copiare nel profilo Jarvis.
     Crea il comando rapido «Accendi PC» con l’azione di risveglio di Wake Me Up per Jarvis.
     Avvialo dal pulsante Accendi PC nell’Agenda iPhone.
     Prova prima dalla sospensione. L’avvio da spento dipende da scheda e firmware.
     Nessuna credenziale di Windows va inserita nel profilo.

B. SUL GATEWAY (Raspberry / NAS / ...)
  1. Installa Python 3 (nessun altro pacchetto).
  2. Copia lì la cartella «remote» E il file remote_config.json creato dal PC
     (contiene il segreto condiviso con Jarvis; trattalo come una credenziale privata).
  3. Configura la password sul gateway, usando l'inserimento nascosto e la conferma:
       python3 -m remote.server --set-password
     Poi ricopia remote_config.json dal gateway al PC per mantenere la configurazione sincronizzata.
  4. Avvia:   python3 -m remote.server --mode gateway          (porta 8080)
     Sempre attivo: vedi jarvis-gateway.service (systemd).
  5. Prova da casa:  http://IP-DEL-GATEWAY:8080  → password → «Accendi PC».

C. IL LINK FISSO (due modi gratuiti, scegline uno)
  • Tailscale Funnel (non serve un dominio): installa Tailscale sul gateway, attiva Funnel dal pannello
    di Tailscale, poi   tailscale funnel --bg 8080   → ottieni un indirizzo https://….ts.net che non cambia.
  • Cloudflare Tunnel (se hai un dominio): cloudflared tunnel create jarvis; cloudflared tunnel route dns jarvis
    jarvis.tuodominio.it; in config.yml  ingress: - hostname: jarvis.tuodominio.it  service: http://localhost:8080
  Quando il tunnel è attivo, apri remote\remote_config.json sul PC e imposta
  "public_url": "https://il-tuo-indirizzo-pubblico". Se hai già copiato la configurazione
  sul gateway, aggiornala anche lì. Non usare l'IP privato del PC come public_url.
  Il tunnel offre https: la password viaggia cifrata. Non aprire la porta 8080 del router direttamente.

LA PASSWORD
  Non esiste una password predefinita. Il gateway non parte finché non ne configuri una
  con il comando interattivo --set-password; sono richiesti almeno 16 caratteri.
  Non inserire la password come argomento del comando. Nel file resta solo la sua impronta
  (PBKDF2), mai in chiaro. Dopo un aggiornamento da una versione precedente, riconfigura
  la password: le configurazioni preesistenti non vengono considerate verificate.
  Dopo 5 errori il sito blocca quell'indirizzo per 1 minuto, poi 2, 4… fino a 1 ora.
  Dopo il primo accesso il dispositivo resta riconosciuto 30 giorni e si collega da solo.

PROVA RAPIDA SENZA GATEWAY (PC già acceso)
  python -m remote.server --mode direct   → http://IP-DEL-PC:8080 (senza tasto di accensione).

SE QUALCOSA NON VA
  • Il PC non si accende: prova da un altro PC di casa   python -m remote.server --wake   (usa lo stesso config).
    Se nemmeno così parte, è BIOS o cavo di rete. L'indirizzo broadcast deve essere quello di casa (es. 192.168.1.255).
  • Windows parte ma Jarvis no: verifica di aver effettuato l’accesso e controlla l’avvio automatico di Jarvis.
  • «PC non raggiungibile»: IP del PC cambiato → prenota l'IP nel router e aggiorna pc_host.
