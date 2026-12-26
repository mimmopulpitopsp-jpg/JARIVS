"""Build the signed personal APK with SDK 35, JDK 17 and the two Vosk models."""
import os
import sys
import json
from pathlib import Path
import secrets
import subprocess
import zipfile

src = Path(__file__).resolve().parent
cache = src.parents[2] / ".android-jarvis"
work = cache / "room"
work.mkdir(exist_ok=True)
java = next((cache/"java").glob("jdk-*/bin"))
tools = cache/"bt/android-15"
android = cache/"sdk/android-35/android.jar"
libs = [cache/name/"classes.jar" for name in ("libvosk","jna")]
libs.extend([cache/"okhttp.jar",cache/"okio.jar"])


def run(*args):
    subprocess.run(args,cwd=work,check=True)


def build():
    sys.path.insert(0,str(src.parents[1]))
    from core.voice_colour import VoiceColour, DELIVERY
    from memory.config_manager import get_voice
    from core.gemini import live_model
    profile=dict(voice=get_voice(),model=live_model(),delivery=DELIVERY)
    run(java/"javac.exe","-encoding","UTF-8","--release","8","-cp",
        os.pathsep.join(map(str,[android,*libs])),"-d",work,*src.glob("*.java"))
    run(java/"java.exe","-cp",tools/"lib/d8.jar","com.android.tools.r8.D8",
        "--min-api","26","--lib",android,"--output",work,*libs,*work.glob("it/**/*.class"))
    run(tools/"aapt2.exe","link","-I",android,"--manifest",src/"AndroidManifest.xml",
        "-o","raw.apk")
    with zipfile.ZipFile(work/"raw.apk","a",compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        z.write(work/"classes.dex","classes.dex")
        page = (src/"show.html").read_text(encoding="utf-8")
        page = page.replace('<link rel="stylesheet" href="show.css">',
                            "<style>"+(src/"show.css").read_text(encoding="utf-8")+"</style>")
        page = page.replace('<script src="display.js"></script>',
                            "<script>"+(src/"display.js").read_text(encoding="utf-8")+"</script>")
        z.writestr("assets/show.html", page)
        z.writestr("assets/voice.json",json.dumps(profile))
        z.writestr("assets/filter.bin",VoiceColour(24000).kernel.astype("<f4").tobytes())
        for clip in ("ready","timer","alarm","reminder","settimer","saved","cancelled"):
            z.write(work/(clip+".pcm"),"assets/"+clip+".pcm")
        for dep in ("libvosk","jna"):
            for lib in (cache/dep/"jni/arm64-v8a").glob("*.so"):
                z.write(lib,"lib/arm64-v8a/"+lib.name)
        for folder in ("vosk","italian"):
            root = next((cache/folder).glob("vosk-model-*"))
            for path in root.rglob("*"):
                if path.is_file():
                    z.write(path,"assets/"+folder+"/"+path.relative_to(root).as_posix())
    run(tools/"zipalign.exe","-f","4","raw.apk","aligned.apk")
    password = work/"password"
    if not password.exists():
        password.write_text(secrets.token_hex(24))
    if not (work/"local.jks").exists():
        run(java/"keytool.exe","-genkeypair","-alias","room","-keyalg","RSA","-keysize","3072",
            "-keystore","local.jks","-storepass:file",password,"-validity","8000","-dname","CN=JARVIS Stanza")
    signer = [java/"java.exe","-jar",tools/"lib/apksigner.jar"]
    run(*signer,"sign","--ks","local.jks","--ks-pass","file:password","--out","Stanza.apk","aligned.apk")
    run(*signer,"verify","--verbose","Stanza.apk")


if __name__=="__main__":
    build()
