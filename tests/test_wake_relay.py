import json
import time
import unittest
import uuid
from unittest.mock import patch
from remote.wake_relay import respond, target


class HelperTests(unittest.IsolatedAsyncioTestCase):
    async def test_recover_after_bad_handshake(self):
        from remote.wake_relay import run
        from websockets.exceptions import InvalidHandshake
        with patch("websockets.asyncio.client.connect",side_effect=[InvalidHandshake("offline"),KeyboardInterrupt]) as connect, \
                patch("remote.wake_relay.asyncio.sleep") as sleep:
            with self.assertRaises(KeyboardInterrupt):
                await run(dict(mac="02:00:00:00:00:01",broadcast="192.168.10.255",token="test"))
            sleep.assert_awaited_once_with(1)
            self.assertEqual(connect.call_count,2)

    def test_lan_only(self):
        for mac, broadcast in (("bad","192.168.0.255"),("01:00:00:00:00:01","192.168.0.255"),
                               ("02:00:00:00:00:01","8.8.8.8")):
            with self.assertRaises(ValueError):
                target(mac,broadcast)

    async def test_reject_stale_duplicate_and_ignored_destinations(self):
        job=str(uuid.uuid4())
        now=int(time.time()*1000)
        class Fake:
            results=[]
            async def __aiter__(self):
                for expiry in (now-1,now+60000,now+10000,now+10000):
                    yield json.dumps(dict(wake=job,expires=expiry,broadcast="1.1.1.1"))
            async def send(self,message):
                self.results.append(json.loads(message))
        with patch("remote.wake_relay.socket") as network:
            sock=network.socket.return_value.__enter__.return_value
            sock.sendto.return_value=102
            await respond(Fake(),*target("02:00:00:00:00:01","192.168.10.255"))
            self.assertEqual(Fake.results,[{"id":job,"sent":True}])
            self.assertEqual(sock.sendto.call_count,3)
            self.assertEqual(sock.sendto.call_args.args[1],("192.168.10.255",9))
