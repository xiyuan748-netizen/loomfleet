"""Test the local Worker on loopback with temporary keys and no paid services."""

import asyncio
import json
import secrets
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import aiohttp

from loomfleet import mobile_relay as relay

folder = Path(__file__).resolve().parent


async def run(cfg):
    endpoint = "ws://127.0.0.1:49957/v1"
    room = secrets.token_hex(16)

    def auth(role, ref=room):
        return relay.ticket(cfg, ref, role)["ticket"]

    def expired():
        text = "lf1." + room + ".phone." + str(int(time.time()) - 60)
        return text + "." + relay.encode(cfg[1].sign(text.encode()))

    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=20), trust_env=False
    ) as client:

        async def status(path, code):
            async with client.get(
                endpoint[:-3].replace("ws", "http", 1) + path, allow_redirects=False
            ) as resp:
                print(path, resp.status, flush=True)
                assert resp.status == code

        async def dial(token):
            return await client.ws_connect(
                endpoint,
                headers={"Authorization": "Bearer " + token},
                compress=0,
                max_msg_size=65536,
            )

        async def reject(token):
            try:
                conn = await dial(token)
            except aiohttp.WSServerHandshakeError as exc:
                assert exc.status == 403, exc.status
                return
            await conn.close()
            raise AssertionError("unauthorized upgrade")

        async def recv(sock, n=1):
            msg = await asyncio.wait_for(sock.receive(), 8)
            assert msg.type == aiohttp.WSMsgType.BINARY, (
                msg.type,
                msg.data if isinstance(msg.data, int) else "no binary",
            )
            assert len(msg.data) == n
            return msg.data

        async def closed(sock):
            assert (await asyncio.wait_for(sock.receive(), 8)).type in (
                aiohttp.WSMsgType.CLOSE,
                aiohttp.WSMsgType.CLOSED,
            )

        await status("/", 404)
        await status("/v1", 426)
        await status("/v1?q=1", 404)
        for tok in ("bad", auth("hub").replace(".hub.", ".phone."), expired()):
            await reject(tok)
        print("invalid, wrong role, expired rejected", flush=True)
        async with (
            await dial(auth("hub")) as h,
            await dial(auth("phone", secrets.token_hex(16))) as _other,
        ):
            try:
                await asyncio.wait_for(h.receive(), 0.35)
            except TimeoutError:
                pass
            else:
                raise AssertionError("room mix")
            async with await dial(auth("phone")) as p:
                assert await recv(h) == await recv(p) == bytes([1])
                dummy = secrets.token_bytes(16384)
                await p.send_bytes(dummy)
                assert await recv(h, len(dummy)) == dummy
                await h.send_bytes(dummy)
                assert await recv(p, len(dummy)) == dummy
                print("paired; isolated; binary each direction", flush=True)
                async with await dial(auth("hub")) as h2:
                    await closed(p)
                    await closed(h)
                    async with await dial(auth("phone")) as p2:
                        assert await recv(h2) == await recv(p2) == bytes([1])
                        await p2.send_bytes(dummy)
                        assert await recv(h2, len(dummy)) == dummy
                        await p2.send_str("invalid")
                        await closed(h2)
                        await closed(p2)
                        print("reconnection replaces old; text rejected", flush=True)
        async with await dial(auth("hub")) as h, await dial(auth("phone")) as p:
            assert await recv(h) == await recv(p) == bytes([1])
            await h.send_bytes(bytes(65537))
            await closed(p)
            await closed(h)
        print("oversize rejected; tests passed", flush=True)


async def local():
    cli = shutil.which("wrangler")
    if not cli:
        raise SystemExit(
            "Install Wrangler and add it to PATH to test the local Worker."
        )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        public = relay.provision(
            root / "phone-relay.json", "wss://loomfleet-demo.example.workers.dev/v1"
        )
        app = root / "app"
        app.mkdir()
        shutil.copyfile(folder / "worker.js", app / "worker.js")
        data = json.loads((folder / "wrangler.example.jsonc").read_text())
        data["vars"]["ACCESS_PUBLIC_KEY"] = public
        (app / "wrangler.json").write_text(json.dumps(data))
        child = await asyncio.create_subprocess_exec(
            cli,
            "dev",
            "--local",
            "--ip",
            "127.0.0.1",
            "--port",
            "49957",
            "--inspector-port",
            "49958",
            "--no-show-interactive-dev-session",
            cwd=app,
            stdin=subprocess.DEVNULL,
        )
        try:
            for _ in range(50):
                if child.returncode is not None:
                    raise RuntimeError("Local Worker stopped during startup.")
                try:
                    async with (
                        aiohttp.ClientSession() as session,
                        session.get(
                            "http://127.0.0.1:49957/v1", allow_redirects=False
                        ) as res,
                    ):
                        if res.status == 426:
                            break
                except aiohttp.ClientError:
                    pass
                await asyncio.sleep(0.4)
            else:
                raise TimeoutError("Local Worker not ready")
            await run(relay.load(root))
        finally:
            if child.returncode is None:
                child.terminate()
                try:
                    await asyncio.wait_for(child.wait(), timeout=6)
                except TimeoutError:
                    child.kill()
                    await child.wait()


if __name__ == "__main__":
    asyncio.run(local())
