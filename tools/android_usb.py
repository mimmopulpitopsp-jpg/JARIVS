"""Install missing F-Droid packages on one explicitly authorized USB device."""
import hashlib
import re
import shutil
import subprocess
from pathlib import Path
from urllib.request import urlopen

# F-Droid suggested versions, checked against https://f-droid.org/repo/index-v1.jar
PACKAGES = (
    ("com.termux", 1002, "e6265a57eb5ca363808488e3b01955958bed93bc0c8a0d281849b363b11027ec"),
    ("com.termux.boot", 1000, "6f7cf9b94f539d3efd4af3544ff819947b49395275d8cfa7e5f80de14f3d9cf8"),
)
CACHE = Path(__file__).resolve().parents[2]/".android-jarvis"


def apk(name, version, digest):
    CACHE.mkdir(exist_ok=True)
    path = CACHE/f"{name}_{version}.apk"
    if not path.is_file():
        with urlopen("https://f-droid.org/repo/"+path.name, timeout=100) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest()!=digest:
            raise SystemExit("Scaricamento non verificato.")
        path.write_bytes(data)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest()!=digest:
            raise SystemExit("Verifica del pacchetto non riuscita.")
    return path


def install():
    if not shutil.which("adb"):
        raise SystemExit("Serve Android Platform Tools sul PC.")
    def adb(*args, timeout=15):
        result = subprocess.run(["adb", "-d", *args], capture_output=True, timeout=timeout,
                                text=True, errors="replace")
        if result.returncode:
            if "unauthorized" in result.stderr:
                print("Android non ha autorizzato il debug USB. Puoi procedere senza cavo con il QR.")
                raise SystemExit(2)
            if "INSTALL_FAILED" in result.stderr:
                raise SystemExit("Installazione non riuscita. Controlla la conferma sul telefono e la provenienza delle app Termux.")
            raise SystemExit("Collega un solo Android via USB e conferma il debug, poi riprova.")
        return result.stdout.strip()

    if adb("get-state")!="device":
        raise SystemExit("Android non disponibile.")
    if int(adb("shell","getprop","ro.build.version.sdk"))<24:
        raise SystemExit("Questa versione di Termux richiede Android 7 o successivo.")
    packages=adb("shell","pm","list","packages","com.termux").splitlines()
    for package, version, digest in PACKAGES:
        if "package:"+package in packages:
            print(package,"gia presente.")
            continue
        path = apk(package, version, digest)
        print("Installazione di",package,"in corso.",flush=True)
        if "Success" not in adb("install",str(path), timeout=180):
            raise SystemExit("Installazione non confermata da Android.")
    for package, _, _ in reversed(PACKAGES):
        component=adb("shell","cmd","package","resolve-activity","--brief",
                      "-a","android.intent.action.MAIN","-c","android.intent.category.LAUNCHER",
                      package).splitlines()
        if component and re.fullmatch(re.escape(package)+r"/[a-zA-Z0-9._]+",component[-1]):
            adb("shell","am","start","-n",component[-1])
    print("Apri la guida Android e copia il comando in Termux.")
    adb("shell","am","start","-a","android.intent.action.VIEW","-d",
        "https://jarvis-agenda-f94533b0.pulpitocosimoalessandro.workers.dev/android")


if __name__=="__main__":
    install()
