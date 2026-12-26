"""Offline checks for the Stanza WebView. Run with Python and Playwright Chromium."""
from pathlib import Path
import tempfile
import zipfile

from playwright.sync_api import sync_playwright


ROOM = Path(__file__).resolve().parents[1]
APK = ROOM.parents[2] / ".android-jarvis" / "room" / "Stanza.apk"

BRIDGE = """
window.sample = {listening:true,pcOnline:true,pcMuted:true,phase:'idle',status:'Di’ «Jarvis»',
    alerts:[],events:[],devices:[],cook:{names:['Pizza','Carbonara']}}
window.J = {
    state:()=>JSON.stringify(sample), level:()=>.65, keepOn(){},youtubeKey(){},
    spotify(q){sample.playSpotify=q},playVideo(q){sample.playVideo=q},
    spotifySearch(q){sample.findSpotify=q},video(q){sample.findVideo=q},
    mic(){sample.listening=!sample.listening;sample.status=sample.listening?'Di’ «Jarvis»':'In pausa'},
    remind(kind,text,due){sample.alerts.push({id:'local_test',kind,label:'Timer',text,due:+due})},
    cancelAlert(){sample.alerts=[]}
}
"""


def check():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        with zipfile.ZipFile(APK) as apk:
            html = apk.read("assets/show.html").decode("utf-8")
        for file in ("show.css", "display.js"):
            assert (ROOM/file).read_text(encoding="utf-8") in html, "Ricompila Stanza.apk"
        page_path = Path(tmp)/"index.html"
        page_path.write_text(html, encoding="utf-8")
        browser = pw.chromium.launch()
        page = browser.new_page(is_mobile=True,has_touch=True)
        page.set_default_timeout(3000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.add_init_script(BRIDGE)
        page.goto(page_path.as_uri())
        page.wait_for_selector("#pc.connected", timeout=2500)
        for width,height in [(320,568),(360,800),(390,844),(412,915),(568,320),(800,360),(844,390)]:
            page.set_viewport_size(dict(width=width,height=height))
            for view in ("home","agenda","house","music","cook","settings"):
                page.evaluate("name=>view(name)",view)
                page.evaluate("()=>Promise.all(document.getAnimations().map(anim=>anim.finished))")
                overflow = page.evaluate("""()=>{const m=document.querySelector('main');
                    return [m.scrollWidth-m.clientWidth,m.scrollHeight-m.clientHeight]}""")
                assert overflow[0]<=1,(view,width,overflow)
                if view=="home":
                    assert overflow[1]<=1,(width,overflow)
        page.set_viewport_size(dict(width=360,height=800))
        page.evaluate("view('music')")
        assert page.evaluate("""()=>new Set(Array.from(document.querySelectorAll('#transport button'),
            b=>Math.round(b.getBoundingClientRect().y))).size===1""")
        page.fill("#q","  Prova Stanza  ")
        for button,prop in [("spotifyPlay","playSpotify"),("videoPlay","playVideo"),
                            ("spotifyFind","findSpotify"),("videoFind","findVideo")]:
            page.tap("#"+button)
            assert page.evaluate("key=>sample[key]",prop)=="Prova Stanza"
        page.fill("#q","https://youtu.be/0123456789A")
        page.press("#q","Enter")
        assert page.evaluate("sample.playVideo")=="https://youtu.be/0123456789A"
        page.evaluate("view('home')")
        page.tap("#mic")
        page.wait_for_selector('#mic[aria-pressed=false]')
        assert page.inner_text("#pc")=="PC · Mic spento"
        page.tap("#mic")
        page.tap("#al")
        page.tap("[data-t='5']")
        page.wait_for_selector("#allist .item")
        assert "Timer · " in page.locator("#alt").text_content()
        page.tap("#allist button")
        page.wait_for_selector("#allist .item",state="detached")
        page.evaluate("""()=>{sample.wakeAt=Date.now();sample.phase='listening';tick()}""")
        assert page.inner_text("#stage")=="Ti ascolto"
        page.evaluate("""()=>{Object.assign(sample,{heard:'Apri il browser sul PC',heardAt:Date.now(),
            phase:'speaking',status:'Risposta dal PC'});tick()}""")
        page.wait_for_timeout(500)
        assert page.inner_text("#stage")=="Risposta dal PC"
        page.evaluate("()=>{const now=Date.now;Date.now=()=>now()+20000;tick();Date.now=now}")
        assert page.is_visible("#talk")
        assert page.evaluate("document.getElementById('gl').width>50")
        page.tap("#dismiss")
        page.evaluate("tick()")
        assert not page.is_visible("#talk")
        page.evaluate("""()=>{sample.wakeAt=Date.now();sample.phase='thinking';tick()}""")
        assert page.is_visible("#talk")
        assert not errors,errors
        print("7 viewport, 6 schermate, microfono, timer e sfera verificati")
        browser.close()


if __name__=="__main__":
    check()
