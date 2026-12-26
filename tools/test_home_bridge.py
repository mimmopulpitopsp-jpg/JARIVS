"""Run against wrangler dev --port 8894 --var PC_TOKEN:local-test."""
import asyncio
import io
from pathlib import Path
from unittest.mock import patch
import tempfile
import time

from playwright.async_api import async_playwright
from websockets.asyncio.client import connect

from core import phone_agenda, notch, alerts
from dashboard.server import DashboardServer
from dashboard.home_bridge import Bridge
from remote.wake_relay import respond, target


async def check(origin, auth, brave):
    server = DashboardServer()
    headers = {"Authorization": "Bearer " + auth}
    with tempfile.TemporaryDirectory() as upload_dir, \
            patch.object(notch,"ROOT",Path(upload_dir)/"shelf"), \
            patch.object(alerts,"DB",Path(upload_dir)/"data"/"alerts.sqlite3"), \
            patch.object(phone_agenda,"SECRET",Path(upload_dir)/"fake"), \
            patch.object(phone_agenda,"data_dir",return_value=Path(upload_dir)):
        phone_agenda.SECRET.touch()
        server._uploads_dir = Path(upload_dir)
        async with connect(origin.replace("http", "ws", 1)+"/api/bridge",
                           additional_headers=headers, compression=None) as socket:
            bridge = asyncio.create_task(Bridge(server, socket).run())
            try:
                async with async_playwright() as p:
                    browser = await p.chromium.launch(executable_path=brave, headless=True,
                        args=["--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"])
                    page = await browser.new_page(viewport={"width":390, "height":844}, permissions=["microphone"], has_touch=True)
                    page.set_default_timeout(7000)
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.on("response", lambda r: print(r.status, r.url.split("?")[0])
                            if r.status >= 400 else None)
                    if origin.startswith("http:"):
                        await page.add_init_script("""
                        window.WebSocket=class extends WebSocket {
                          constructor(url,...params){super(url.replace("wss://127.","ws://127."),...params)}
                        };
                        """)
                    await page.goto(origin+"/")
                    try:
                        assert await page.locator("input[type=password]").count()==0
                        await page.click("#connection")
                        await page.locator("#pcMessage").filter(has_text="Altro").wait_for()
                        grant=await asyncio.to_thread(phone_agenda.request,"launch")
                        await page.goto(origin+"/#start="+grant["grant"])
                        await page.reload()
                        await page.locator("#connection.active").wait_for()
                        assert page.url==origin+"/"
                        timer=alerts.schedule(time.time()+1.3,"Controllo scadenza","timer")
                        await asyncio.to_thread(phone_agenda.sync)
                        await page.evaluate("refresh()")
                        await page.locator("#dueNotice").filter(has_text="Controllo scadenza").wait_for()
                        await page.click("#dueNotice button")
                        alerts.cancel(timer)
                        await asyncio.to_thread(phone_agenda.sync)
                        links=[]
                        page.on("request",lambda req: links.append(req.url) if "/api/pc-link" in req.url else None)
                        await page.click("#clip")
                        await page.wait_for_selector("#shelf[open]:not([aria-busy])")
                        await page.set_input_files("#shelfPicker",{"name":"cloud.txt",
                            "mimeType":"text/plain","buffer":b"cloud test"})
                        await page.locator("#shelfItems article").first.locator("button").first.click()
                        await page.get_by_text("cloud test",exact=True).wait_for()
                        await page.get_by_text("Allega in chat",exact=True).first.click()
                        await page.locator("#attachment").filter(has_text="cloud.txt").wait_for()
                        async def answer(route):
                            body=route.request.post_data_json
                            assert body["fileId"] and body["text"]=="Riassumi"
                            await route.fulfill(json={"reply":"Analisi eseguita nel cloud"})
                        await page.route("**/api/chat",answer)
                        await page.fill("#message","Riassumi")
                        await page.click("#send")
                        await page.get_by_text("Analisi eseguita nel cloud",exact=True).wait_for()
                        await page.unroute("**/api/chat",answer)
                        await page.fill("#message","Ricordami tra 15 minuti di telefonare")
                        await page.click("#send")
                        await page.locator("#log .model").filter(has_text="Promemoria salvato").wait_for()
                        await page.get_by_text("Mouse",exact=True).first.click()
                        await page.locator("#pcMessage").filter(has_text="Premi").wait_for()
                        await page.click("#back")
                        assert not links and page.url==origin+"/" and not notch.items()
                        await page.click("#more")
                        await page.click('[data-scene="vortice"]')
                        await page.click('[data-motion="calm"]')
                        if await page.get_attribute("#sharedLook","aria-pressed")!="true":
                            await page.click("#sharedLook")
                        await page.wait_for_selector('#sharedLook[aria-pressed="true"]:enabled')
                        await page.click("#done")
                        await page.click("#connection")
                        await page.wait_for_url(origin+"/pc/")
                        await page.get_by_text("✓ PC",exact=True).wait_for()
                        await page.click("#agenda")
                        await page.locator("#events").get_by_text("telefonare").first.wait_for()
                        await page.locator("#events > div").filter(has_text="telefonare").first.locator("button").click()
                        await page.click("#closeAgenda")
                        await server.broadcast(dict(type="agenda_due",title="Sveglia",text="Avviso connesso"))
                        await page.locator("#dueNotice").filter(has_text="Avviso connesso").wait_for()
                        await page.click("#dueNotice button")
                        await page.click("#more")
                        await page.wait_for_selector('[data-scene="vortice"][aria-pressed="true"]')
                        await page.click("#shelfOpen")
                        await page.click("#cloudFiles")
                        await page.get_by_text("Al notch",exact=True).first.click()
                        await page.get_by_text("Copiato nel notch.",exact=True).wait_for()
                        await page.click("#localFiles")
                        await page.locator("#shelfItems button").first.click()
                        await page.get_by_text("cloud test",exact=True).wait_for()
                        assert notch.read(notch.items()[0]["id"])==b"cloud test"
                        await page.click("#shelfClose")
                        print("Cloud files, explicit PC link and notch transfer OK")
                        await page.fill("#message", "probe")
                        await page.locator("#send .primary").click()
                        assert await asyncio.wait_for(server._command_queue.get(), 3) == "probe"
                        await server.broadcast({"type":"log","speaker":"jarvis","text":"probe reply"})
                        await page.get_by_text("probe reply").wait_for()
                        await page.click("#mic")
                        chunk=await asyncio.wait_for(server._phone_audio_queue.get(), 5)
                        assert len(chunk["data"]) == 640
                        server.queue_phone_audio(bytes(4800))
                        async with asyncio.timeout(5):
                            while not await page.evaluate("voice.next > 0"):
                                await asyncio.sleep(.05)
                        await page.click("#mic")
                        for width in (320,375,430,810,1280,390):
                            await page.set_viewport_size({"width":width,"height":740})
                            assert await page.evaluate("document.body.scrollWidth <= innerWidth"),width
                        await page.get_by_text("Mouse",exact=True).first.click()
                        await page.frame_locator("#tool iframe").locator("#mouse-page.active").wait_for()
                        await check_pointer(page)
                        await page.click("#back")
                        await check_screen(page)
                        await page.click("#more")
                        await page.locator("#allTools").get_by_text("Sistema").click()
                        await page.frame_locator("#tool iframe").locator("#diag-page.active .usage").first.wait_for()
                        await page.click("#back")
                        await page.set_input_files("#attachments", {"name":"demo.txt",
                            "mimeType":"text/plain", "buffer":b"hello"})
                        await page.locator("#feed .upload").wait_for()
                        assert (server._uploads_dir/"demo.txt").read_bytes() == b"hello"
                        await page.get_by_text("‹ Home",exact=True).click()
                        await page.wait_for_url(origin+"/")
                        await page.locator("#connection.active").wait_for()
                        await page.click("#connection")
                        await page.get_by_text("✓ PC",exact=True).wait_for()
                        await page.get_by_text("‹ Home",exact=True).click()
                        await page.locator("#connection.active").wait_for()
                        await socket.close()
                        await page.click("#connection")
                        await page.locator("#pcMessage").filter(has_text="Apri").wait_for()
                        await page.click("#back")
                        await check_wake(page,origin)
                        assert not errors, errors
                        print("Home, PC, chat, PCM input/output, panels, file transfer and offline state OK")
                    finally:
                        print("path", await page.evaluate("location.pathname"), "errors", errors)
                        print("state", await page.evaluate("""['pcMessage','notice','status'].map(
                        id=>document.getElementById(id)?.textContent?.slice(0,100))"""))
                        print("Files", await page.locator("#shelfStatus").all_text_contents())
                        await browser.close()
            finally:
                await socket.close()
                await bridge


async def check_wake(page,origin):
    profile=dict(mac="02:00:00:00:00:02",broadcast="192.168.10.255")
    grant=await asyncio.to_thread(phone_agenda.request,"wake-config",dict(enable=True,profile=profile))
    result=await page.request.post(origin+"/api/wake-claim",data=grant)
    auth=await result.json()
    assert auth["profile"]==profile
    headers={"Authorization":"Bearer "+auth["token"]}
    async with connect(origin.replace("http","ws",1)+"/api/wake-relay",additional_headers=headers) as ws:
        with patch("remote.wake_relay.socket") as network:
            udp=network.socket.return_value.__enter__.return_value
            udp.sendto.return_value=102
            task=asyncio.create_task(respond(ws,*target(**profile)))
            try:
                await page.click(".boot")
                await page.locator("#status").filter(has_text="Segnale inviato").wait_for()
                assert udp.sendto.call_count==3
                assert udp.sendto.call_args.args[0]==bytes.fromhex("ff"*6+"020000000002"*16)
                assert page.url==origin+"/"
                print("Authenticated Android bridge, 3 mocked LAN packets and confirmed wake status OK")
            finally:
                task.cancel()
                await asyncio.gather(task,return_exceptions=True)
    await asyncio.to_thread(phone_agenda.request,"wake-config",dict(enable=False))


async def check_screen(page):
    from PIL import Image
    buf=io.BytesIO()
    Image.new("RGB",(960,540),(40,90,120)).save(buf,format="JPEG")
    frame=page.frame_locator("#tool iframe")
    with patch("dashboard.server._open_remote_screen_capture"), patch("dashboard.server._close_remote_screen_capture"), \
            patch("dashboard.server._capture_remote_screen",return_value=(buf.getvalue(),dict(width=1920,height=1080))), \
            patch("dashboard.server._remote_key") as key, patch("dashboard.server._remote_pointer") as pointer:
        await page.get_by_text("Schermo",exact=True).first.click()
        await frame.locator("#screen-status").filter(has_text="fps").wait_for()
        await page.wait_for_timeout(2100)
        print("Synthetic local stream:",await frame.locator("#screen-status").inner_text())
        await frame.locator("#screen-preview").click()
        await frame.locator("#screen-input").filter(has_text="Clic sinistro").wait_for()
        await frame.locator('#screen-page button[data-key="enter"]').click()
        await frame.locator("#screen-input").filter(has_text="Tasto inviato").wait_for()
        assert pointer.call_args_list[0].args[0]=="move" and pointer.call_args_list[1].args[0]=="left"
        key.assert_called_once_with("enter")
        await page.click("#back")
        await page.wait_for_timeout(200)


async def check_pointer(page):
    """Exercise the actual browser and relay without touching the user's cursor."""
    frame = page.frame_locator("#tool iframe")
    pad = frame.locator("#mouse-pad")
    await frame.locator("#mouse-status").filter(has_text="Desktop").wait_for()
    await pad.scroll_into_view_if_needed()
    rect = await pad.bounding_box()
    x, y = rect["x"]+50, rect["y"]+50
    requests = []
    def observe(req):
        if req.url.endswith("/api/remote/mouse"):
            requests.append(req)
    page.on("request",observe)
    with patch("dashboard.server._remote_pointer") as pointer:
        await page.mouse.move(x, y)
        await page.mouse.down()
        await page.mouse.move(x+4, y)
        await page.mouse.up()
        await page.touchscreen.tap(x, y)
        await frame.locator("#mouse-status").filter(has_text="Clic sinistro.").wait_for()
        assert [c.args[0] for c in pointer.call_args_list] == ["move_relative","left"], pointer.call_args_list
        pointer.reset_mock()
        await page.mouse.move(x, y)
        await page.mouse.down()
        await page.mouse.move(x+180, y+80, steps=20)
        await page.mouse.up()
        await frame.locator("#right-click").click()
        await frame.locator("#mouse-status").filter(has_text="Clic destro.").wait_for()
        calls = pointer.call_args_list
        assert calls[-1].args[0]=="right" and len(calls)>4
        assert all(c.args[0]=="move_relative" for c in calls[:-1])
        assert sum(c.args[1] for c in calls[:-1]) > 180/rect["width"]
        cdp = await page.context.new_cdp_session(page)
        async def swipe(delay):
            pointer.reset_mock()
            for step in range(9):
                if step:
                    await asyncio.sleep(delay)
                await cdp.send("Input.dispatchTouchEvent", {
                    "type":"touchMove" if step else "touchStart",
                    "touchPoints":[{"x":x+step*14, "y":y}]
                })
            await cdp.send("Input.dispatchTouchEvent", {"type":"touchEnd", "touchPoints":[]})
            await page.touchscreen.tap(x,y)
            async with asyncio.timeout(4):
                while not pointer.call_args or pointer.call_args.args[0]!="left":
                    await asyncio.sleep(.01)
            moves = pointer.call_args_list[:-1]
            assert moves and all(c.args[0]=="move_relative" for c in moves)
            return sum(c.args[1] for c in moves)
        slow = await swipe(.075)
        fast = await swipe(.005)
        await cdp.detach()
        assert 0 < slow < fast, (slow,fast)
        print("Touch travel for the same swipe at two speeds:", round(slow,3), round(fast,3))
        assert not requests, "Unexpected per-move HTTP request"
        print("Pointer stream:",len(calls)-1,"moves, ordered tap and click, zero HTTP requests")
        await frame.locator("#mouse-speed").fill("2.2")
        assert await page.evaluate("localStorage.jarvisMouseSpeed") == "2.2"
    page.remove_listener("request",observe)


if __name__ == "__main__":
    origin="http://127.0.0.1:8894"
    brave=r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
    with patch.object(phone_agenda, "ORIGIN", origin), patch.object(phone_agenda, "pc_token", return_value="local-test"):
        asyncio.run(check(origin, "local-test", brave))
