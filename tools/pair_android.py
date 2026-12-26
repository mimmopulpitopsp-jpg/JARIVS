"""Pair a wake-only helper from the owner's desktop, without opening a PC session."""
from core.phone_agenda import ORIGIN, request
from dashboard.server import _local_ip, _wake_profile
from remote.wake_relay import target


def issue_code():
    profile = _wake_profile(_local_ip())
    target(profile["mac"], profile["broadcast"])
    result = request("wake-config", {"enable": True, "profile": {
        "mac": profile["mac"], "broadcast": profile["broadcast"]}})
    return result["code"]


def show_code():
    """Keep the one-time pairing QR in memory and off the console."""
    import time
    import tkinter as tk
    import qrcode
    from PIL import ImageTk
    root = tk.Tk()
    root.withdraw()
    root.configure(bg="#091522")
    root.attributes("-topmost", True)
    root.title("JARVIS - Abbinamento Termux")
    def label(text, size, color="#dbeefb"):
        widget = tk.Label(root, text=text, font=("Consolas",size,"bold"),
                          bg="#091522", fg=color)
        widget.pack(padx=18, pady=5)
        return widget
    expires = time.monotonic() + 300
    code = issue_code()
    label("JARVIS  /  CODICE MONOUSO", 16)
    label("In Termux esegui prima", 12)
    label("python ~/jarvis-wake.py --setup --boot", 14, "#60e9ff")
    image = ImageTk.PhotoImage(qrcode.make(code, box_size=7).get_image())
    tk.Label(root, image=image, borderwidth=0).pack(pady=5)
    label(code, 31, "#60e9ff")
    label("Copia solo i 12 caratteri del QR.\nIncollali quando Termux chiede il codice.", 12)
    timer = label("", 11)
    def tick():
        left = int(expires-time.monotonic())
        if left <= 0:
            root.destroy()
            return
        timer.config(text=f"Scade tra {left//60}:{left%60:02d} - Non condividerlo")
        root.after(500,tick)
    tick()
    root.update_idletasks()
    x = max(0,(root.winfo_screenwidth()-root.winfo_reqwidth())//2)
    y = max(0,(root.winfo_screenheight()-root.winfo_reqheight())//2)
    root.geometry(f"+{x}+{y}")
    root.deiconify()
    root.lift()
    root.mainloop()


def relay_status():
    status = request("wake-status")
    if status.get("relay"):
        return "Android collegato al cloud. Il programma di accensione e' online."
    if status.get("configured"):
        return "Dispositivo abbinato ma offline. Prima prova a riavviare il programma in Termux."
    return "Nessun dispositivo abbinato."


def show_guide():
    url = ORIGIN + "/android"
    print("Apri sull'Android di casa", url)
    print("Il QR apre solo la guida. Non serve il debug USB.")
    import qrcode
    import tempfile
    import os
    from pathlib import Path
    # No setup secret in the image. Only the public installation page.
    path = Path(tempfile.gettempdir()) / "jarvis-guida-android.png"
    qrcode.make(url).save(path)
    os.startfile(str(path))


if __name__ == "__main__":
    import sys
    if "--code" in sys.argv:
        show_code()
        raise SystemExit
    try:
        print(relay_status())
    except (OSError, RuntimeError, ValueError):
        print("Stato del dispositivo non disponibile.")
    try:
        show_guide()
    except (ImportError, OSError, AttributeError):
        print("Usa l'indirizzo indicato sopra.")
    input("Quando Termux chiede il codice, premi Invio. Se e' gia online, chiudi questa finestra. ")
    try:
        print("\nCodice monouso per Termux (5 minuti):", issue_code())
        print("Non condividerlo. Al completamento sostituisce il dispositivo precedente.")
        input("Dopo il messaggio 'Accensione da remoto pronta', premi Invio per verificare. ")
        print(relay_status())
    except (ValueError, KeyError, RuntimeError, OSError):
        raise SystemExit("Verifica Ethernet, accesso a Internet e configurazione di Jarvis Home.")
