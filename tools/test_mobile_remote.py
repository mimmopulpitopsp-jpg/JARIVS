"""Run with python tools/test_mobile_remote.py, using Playwright Chromium."""
import asyncio
import socket
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import server


async def run():
    with tempfile.TemporaryDirectory() as tmp, patch.object(server, "BASE_DIR", Path(tmp)), \
            patch.object(server, "_local_ip", return_value="127.0.0.1"):
        assert server._ensure_certs() and server._ensure_certs()
        cert = Path(tmp) / "config" / "certs"
        from core import alerts
        orig_db=alerts.DB
        alerts.DB=Path(tmp)/"test.db"
        dashboard = server.DashboardServer()
        dashboard._uploads_dir=Path(tmp)/"uploads"
        dashboard._uploads_dir.mkdir()
        dashboard.trust_store()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        cfg = uvicorn.Config(dashboard.app, log_level="error", access_log=False, timeout_graceful_shutdown=2,
                             ssl_keyfile=str(cert/"jarvis.key"), ssl_certfile=str(cert/"jarvis.crt"))
        srv = dashboard._server = uvicorn.Server(cfg)
        task = asyncio.create_task(srv.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not srv.started:
                    await asyncio.sleep(.05)
            async with async_playwright() as pw:
                # Trust only the ephemeral loopback test certificate, including worker fetches.
                from cryptography import x509
                from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
                import hashlib,base64
                pub=x509.load_pem_x509_certificate((cert/"jarvis.crt").read_bytes()).public_key()
                spki=pub.public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)
                pin=base64.b64encode(hashlib.sha256(spki).digest()).decode()
                browser = await pw.chromium.launch(channel="chromium",args=["--ignore-certificate-errors-spki-list="+pin,"--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"])
                page = await browser.new_page(permissions=["microphone"],
                                              viewport={"width":390, "height":844}, is_mobile=True)
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.set_default_timeout(6000)
                url = f"https://127.0.0.1:{port}/"
                await page.goto(url+"#pair="+dashboard.new_key())
                await page.wait_for_selector("#panel")
                dashboard._tokens.clear()
                dashboard.trust_store()
                await page.reload()
                await page.wait_for_selector("#panel")
                await page.evaluate("""async()=>{
                    const sw=await navigator.serviceWorker.register('/sw.js');
                    await navigator.serviceWorker.ready;
                    if(!(await post('/api/push')).key)throw Error('Missing push key');
                }""")
                await page.click("#agenda")
                await page.fill("#minutes","2")
                await page.click("#save")
                await page.wait_for_selector("#events button")
                assert alerts.pending()[0][3]=="timer"
                if "--preview" in sys.argv:
                    await page.screenshot(path="desktop/agenda-preview.png")
                await page.click("#events button")
                await page.wait_for_selector("#events button",state="detached")
                assert not alerts.pending()
                await page.click("#closeAgenda")
                await page.click("#more")
                await page.click("#leave")
                await page.wait_for_selector("#pair")
                await page.click("summary")
                await page.fill("#pin", dashboard.new_key())
                await page.click("#login button")
                await page.wait_for_selector("#panel")
                await page.click("#more")
                await page.click("#leave")
                await page.wait_for_selector("#pair")
                assert not dashboard._device_sessions
                with patch.object(server, "SECURE_PORT", port):
                    _, code, qr, _, _, _ = dashboard.pairing()
                await page.goto(qr)
                await page.reload()
                await page.wait_for_selector("#panel")
                assert code not in dashboard._pending_keys
                assert page.url == url
                assert await page.evaluate("document.body.scrollWidth <= innerWidth")
                await page.fill("#message", "Ciao Jarvis")
                await page.click("#send .primary")
                assert await asyncio.wait_for(dashboard._command_queue.get(), 3) == "Ciao Jarvis"
                await dashboard.broadcast({"type":"log","speaker":"user","text":"Ciao Jarvis"})
                await dashboard.broadcast({"type":"log","speaker":"jarvis","text":"Ciao! Come posso aiutarti?"})
                await page.wait_for_selector(".jarvis")
                if "--preview" in sys.argv:
                    await page.screenshot(path="desktop/mobile-preview.png")
                await page.click("#mic")
                chunk = await asyncio.wait_for(dashboard._phone_audio_queue.get(), 6)
                assert len(chunk["data"]) == 640
                dashboard.queue_phone_audio(bytes(4800))
                await page.wait_for_function("voice.next > 0")
                await page.fill("#message", "Una bozza")
                async with page.expect_file_chooser() as picker:
                    await page.click("#clip")
                attachment={"name":"prova.txt","mimeType":"text/plain","buffer":b"Jarvis"}
                await (await picker.value).set_files([attachment,attachment])
                await page.wait_for_function('document.querySelectorAll("#feed .upload").length===2')
                assert page.url==url and not await page.locator("iframe").count()
                assert await page.input_value("#message")=="Una bozza"
                assert await page.evaluate("voice !== null")
                for name in ("prova.txt","prova_1.txt"):
                    assert (dashboard._uploads_dir/name).read_bytes()==b"Jarvis"
                    assert name in await asyncio.wait_for(dashboard._command_queue.get(),3)
                assert dashboard.latest_upload_path().endswith("prova_1.txt")
                if "--upload-preview" in sys.argv:
                    await page.screenshot(path="desktop/phone-uploads.png")
                await page.click("#more")
                assert await page.locator("#allTools button").count() == 11
                if "--preview" in sys.argv:
                    await page.wait_for_timeout(400)
                    await page.screenshot(path="desktop/remote-tools-preview.png")
                await page.click("#black")
                await page.click('[data-scene="sfera"]')
                await page.click("#done")
                await page.route("**/api/**", lambda route: route.fulfill(json={"width":1920,"height":1080}))
                await page.route_web_socket("**/ws/remote-screen?*", lambda ws: ws.send('{"type":"info","width":1920,"height":1080,"fps":30}'))
                await page.locator("#shortcuts button").nth(1).click()
                await page.frame_locator("iframe").locator("#mouse-page.active").wait_for()
                assert await page.evaluate("voice !== null")
                await page.click("#back")
                for tool in ("control","screen","smarthome","automations","plugs","plugins","apps","security","diag"):
                    await page.evaluate("id=>showTool(id)",tool)
                    pane=page.frame_locator("iframe").locator("#"+tool+"-page.active")
                    await pane.wait_for()
                    if tool=="screen":
                        await page.frame_locator("iframe").locator("#screen-status").filter(has_text="1920").wait_for(timeout=1500)
                    assert await page.evaluate("voice !== null")
                    await page.click("#back")
                await page.set_viewport_size({"width":320,"height":568})
                assert await page.evaluate("document.body.scrollWidth <= innerWidth")
                await page.unroute("**/api/**")
                await dashboard.disconnect_clients()
                await page.wait_for_selector("#pair")
                assert await page.evaluate("voice === null")
                assert not errors, errors
                # Serve the dashboard assets in a synthetic cloud session, keeping all traffic in this test.
                from core.phone_agenda import ORIGIN
                from urllib.parse import urlparse
                assets=Path(__file__).resolve().parents[1]/"agenda-worker"/"public"
                cloud=await browser.new_page(viewport={"width":390,"height":844},service_workers="block")
                cloud.set_default_timeout(6000)
                cloud.on("pageerror", lambda exc: errors.append(str(exc)))
                from core import phone_agenda
                ticket="12345678-0000-4000-8000-012345678901"
                profile=""
                turns=[]
                async def demo(route):
                    nonlocal profile
                    path=urlparse(route.request.url).path
                    if path=="/api/list":
                        return await route.fulfill(json={"items":[], "connected":True})
                    if path=="/api/pc-link":
                        return await route.fulfill(json={"ticket":ticket})
                    if path=="/api/bridge/dashboard-login":
                        assert route.request.post_data_json=={"ticket":ticket}
                        with patch.object(phone_agenda,"request",return_value={"ok":True}) as check:
                            import httpx
                            transport=httpx.ASGITransport(app=dashboard.app)
                            async with httpx.AsyncClient(transport=transport,base_url=url) as client:
                                response=await client.post("/dashboard-login",json={"ticket":ticket})
                            check.assert_called_once_with("pc-redeem", {"ticket":ticket})
                            return await route.fulfill(json=response.json())
                    if path=="/pc/":
                        return await route.fulfill(body="PC",content_type="text/html")
                    if path=="/api/chat":
                        turns.extend([{"role":"user","text":route.request.post_data_json["text"]},
                                      {"role":"model","text":"Prova ricevuta"}])
                        return await route.fulfill(json={"reply":turns[-1]["text"]})
                    if path=="/api/memory":
                        profile=route.request.post_data_json.get("profile",profile)
                        return await route.fulfill(json={"profile":profile,"turns":turns})
                    asset=assets/(path[1:] or "index.html")
                    if not asset.is_file():
                        return await route.abort()
                    if asset.name=="index.html":
                        policy=next(line.split(": ",1)[1] for line in (assets/"_headers").read_text().splitlines()
                                    if "Content-Security-Policy" in line)
                        return await route.fulfill(path=asset,headers={"Content-Security-Policy":policy.replace("8001",str(port))})
                    return await route.fulfill(path=asset)
                await cloud.route(ORIGIN+"/**",demo)
                await cloud.goto(ORIGIN+"/")
                await cloud.wait_for_selector("#more")
                await cloud.wait_for_timeout(800)
                if "--preview-cloud" in sys.argv:
                    await cloud.screenshot(path=str(Path(tempfile.gettempdir())/"jcloud.png"))
                await cloud.fill("#message","Prova chat")
                await cloud.click("#send")
                await cloud.get_by_text("Prova ricevuta").wait_for()
                await cloud.click("#recall")
                await cloud.locator("#saveProfile:enabled").wait_for()
                await cloud.fill("#profile","Preferisco il blu")
                await cloud.click("#saveProfile")
                await cloud.wait_for_selector("#memoryState:not(:empty)")
                await cloud.reload()
                await cloud.locator("#log .model").get_by_text("Prova ricevuta").wait_for()
                assert await cloud.locator("#log .user").inner_text()=="Prova chat"
                await cloud.click("#agenda")
                await cloud.click("[data-kind=alarm]")
                assert await cloud.locator("#add").inner_text()=="Imposta sveglia"
                await cloud.click("#planner [data-close]")
                await cloud.wait_for_function("document.getElementById('profile').value==='Preferisco il blu'")
                await cloud.click("#more")
                await cloud.wait_for_timeout(400)
                if "--preview-cloud" in sys.argv:
                    await cloud.screenshot(path=str(Path(tempfile.gettempdir())/"jtools.png"))
                await cloud.click('[data-voice="Algieba"]')
                await cloud.click("#preview")
                await cloud.get_by_text("Ferma anteprima").wait_for()
                await cloud.click("#done")
                for width in (320,375,430,810,1280):
                    await cloud.set_viewport_size({"width":width,"height":740})
                    assert await cloud.evaluate("document.body.scrollWidth <= innerWidth"),width
                await cloud.click("#connection")
                await cloud.wait_for_url(ORIGIN+"/pc/")
                assert await cloud.evaluate("!!sessionStorage.jarvis_token")
                assert not dashboard._device_sessions
                assert not errors,errors
                await dashboard.disconnect_clients()
                await cloud.close()
                await page.close()
                await asyncio.sleep(.2)
                await browser.close()
        finally:
            alerts.DB=orig_db
            srv.should_exit = True
            await asyncio.wait_for(task, 6)
            sock.close()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    asyncio.run(run())
    print("Pairing, chat, mobile PCM input and output, disconnect OK")
