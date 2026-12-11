"""Outbound-only bridge for admin commands from the hosted portal."""

import asyncio
import time
from urllib.parse import urlparse


class HostedRelay:
    def __init__(self, base_url: str, secret: str, log):
        parsed = urlparse(base_url)
        if parsed.scheme != "https" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("The hosted relay URL must use HTTPS.")
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("The hosted relay URL is invalid.")
        if not secret:
            raise ValueError("The hosted relay secret is missing.")
        self._functions_url = base_url.rstrip("/") + "/.netlify/functions"
        self._secret = secret
        self._log = log

    async def run(self, execute) -> None:
        import httpx

        headers = {"x-jarvis-agent-secret": self._secret}
        last_error_log = 0.0
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            while True:
                try:
                    response = await client.get(
                        f"{self._functions_url}/agent-poll",
                        headers=headers,
                    )
                    if response.status_code != 200:
                        if time.monotonic() - last_error_log > 30:
                            self._log(
                                f"Hosted relay poll failed (HTTP {response.status_code})."
                            )
                            last_error_log = time.monotonic()
                        await asyncio.sleep(10)
                        continue

                    data = response.json()
                    command = data.get("command") if isinstance(data, dict) else None
                    if command is None:
                        await asyncio.sleep(30)
                        continue
                    if not isinstance(command, dict) or not isinstance(command.get("id"), str):
                        raise ValueError("The hosted relay returned an invalid command.")

                    try:
                        result = await execute(command)
                        if not isinstance(result, dict):
                            raise TypeError("Remote command handler returned an invalid result.")
                    except Exception as exc:
                        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
                        self._log(f"Hosted relay command failed: {result['error']}")

                    await self._submit_result(client, headers, command["id"], result)
                except asyncio.CancelledError:
                    raise
                except (httpx.HTTPError, ValueError, TypeError) as exc:
                    if time.monotonic() - last_error_log > 30:
                        self._log(f"Hosted relay unavailable: {type(exc).__name__}: {exc}")
                        last_error_log = time.monotonic()
                    await asyncio.sleep(10)

    async def _submit_result(self, client, headers, command_id, result) -> None:
        import httpx

        payload = {"id": command_id, "result": result}
        for attempt in range(3):
            try:
                response = await client.post(
                    f"{self._functions_url}/agent-result",
                    headers=headers,
                    json=payload,
                )
                if response.status_code == 200:
                    return
                raise httpx.HTTPStatusError(
                    f"agent-result returned HTTP {response.status_code}",
                    request=response.request,
                    response=response,
                )
            except httpx.HTTPError as exc:
                if attempt == 2:
                    self._log(f"Could not report hosted relay result: {exc}")
                    return
                await asyncio.sleep(1 + attempt)
