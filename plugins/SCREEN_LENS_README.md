# Lente sullo schermo (screen_lens)

Installa: copia la cartella `plugins/` dentro quella di JARVIS (4 file: `screen_lens.py`, `_lens_core.py`, `_screen_agent.py`, `_lens_holo.py`) e riavvia.
Dipendenze: `pip install mss pillow` (Windows non serve altro; macOS/Linux anche `pynput`). PyQt6 c'è già in JARVIS.

Uso
- Scia luminosa dietro il cursore (non blocca clic né tastiera).
- Tieni premuto **Ctrl destro** e muovi il mouse per cerchiare/sottolineare. Poi chiedi a voce o scrivi nella barra che compare.
- Risposta in un pannello vicino alla zona (con domande di approfondimento e campo per chiedere altro).
- «Fammi un quiz su questo»: quiz cliccabile con spiegazioni e punteggio.
- «Rappresentalo graficamente»: disegna sul desktop, sopra le altre app, uno schema con nodi e collegamenti; non apre il browser.
- Ologramma 3D sempre visibile a lente attiva: arancione quando parla; il tentacolo segue i disegni e i punti indicati.
- Sincronizzazione con la voce: `from plugins.screen_lens import set_speaking`, poi `set_speaking(True/False)` nel codice audio di JARVIS.
- «Guidami: come faccio a...»: cerchio pulsante + linea + fumetto numerato sul punto giusto, barra Fatto/Salta/Stop;
  al tuo clic sul cerchio passa al passo dopo rianalizzando lo schermo.
- Esc cancella tutto, F9 pausa. Tasti e colore cambiabili in Impostazioni plugin → Lente sullo schermo. Gli schemi si rimuovono con Esc.

Test: `python -m unittest tests.test_lens` (serve PyQt6 e Pillow; usa Qt offscreen).
