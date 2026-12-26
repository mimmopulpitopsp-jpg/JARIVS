"""Provision one authorized USB device. Never put a plaintext API key in adb."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

root = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root))
from dashboard import room, server

package = "it.marklviii.stanza"
folder = "/sdcard/Android/data/"+package+"/files/"
cache = root.parent/".android-jarvis"/"room"


def adb(*args,quiet=False):
    return subprocess.run(["adb","-d",*args],check=True,capture_output=quiet,timeout=120)


def provision(gemini=False,install=False):
    if install:
        adb("install","-r",cache/"Stanza.apk")
    adb("shell","am","start","-n",package+"/.Show")
    for i in range(25):
        try:
            adb("shell","test","-s",folder+"public.der",quiet=True)
            break
        except subprocess.CalledProcessError:
            time.sleep(1)
    else:
        raise SystemExit("Sblocca Android e apri JARVIS Stanza.")
    if not server._ensure_certs():
        raise SystemExit("Certificato PC non disponibile")
    certificate=x509.load_pem_x509_certificate((server.BASE_DIR/"config/certs/jarvis.crt").read_bytes())
    encoded=certificate.public_key().public_bytes(serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo)
    profile=server._wake_profile(server._local_ip())
    profile.update(port=room.PORT,key=base64.b64encode(encoded).decode("ascii"))
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)
        adb("pull",folder+"fingerprint",path/"fingerprint",quiet=True)
        digest=(path/"fingerprint").read_bytes()
        if len(digest)!=32:
            raise SystemExit("Identità Android non valida")
        if gemini:
            adb("pull",folder+"public.der",path/"public.der",quiet=True)
            key=serialization.load_der_public_key((path/"public.der").read_bytes())
            if not isinstance(key,rsa.RSAPublicKey) or key.key_size<2048:
                raise SystemExit("Chiave Android non valida")
            value=json.loads((root/"config/api_keys.json").read_text(encoding="utf-8-sig"))["gemini_api_key"]
            wrapped=key.encrypt(value.strip().encode(),padding.OAEP(
                mgf=padding.MGF1(hashes.SHA1()),algorithm=hashes.SHA256(),label=None))
            (path/"new.bin").write_bytes(wrapped)
            adb("push",path/"new.bin",folder+"new.bin",quiet=True)
        (path/"pc.json").write_text(json.dumps(profile),encoding="utf8")
        adb("push",path/"pc.json",folder+"pc.json",quiet=True)
        room.PAIR.parent.mkdir(exist_ok=True,parents=True)
        room.PAIR.write_bytes(digest)
    adb("shell","am","start","-S","-n",package+"/.Show")
    print("Configurazione completata. Avvia l’ascolto sul Samsung.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--gemini",action="store_true",help="Trasferisci la chiave Gemini cifrata al telefono")
    parser.add_argument("--install",action="store_true",help="Installa l’APK prima di abbinare")
    opts=parser.parse_args()
    provision(opts.gemini,opts.install)
