"""Read-only browser review through a separately launched headless Chrome."""
import asyncio
import base64
import json
from pathlib import Path

import httpx
import websockets

OUTPUT = Path(__file__).resolve().parents[2] / "logs" / "premium-ui"
OUTPUT.mkdir(parents=True, exist_ok=True)


async def main():
    target = httpx.put("http://127.0.0.1:9223/json/new?about:blank").json()
    async with websockets.connect(target["webSocketDebuggerUrl"], max_size=20000000) as ws:
        seq = 0
        exceptions = []

        async def call(method, params=None):
            nonlocal seq
            seq += 1
            ident = seq
            await ws.send(json.dumps({"id": ident, "method": method, "params": params or {}}))
            while True:
                message = json.loads(await ws.recv())
                if message.get("method") == "Runtime.exceptionThrown":
                    exceptions.append(message["params"]["exceptionDetails"].get("text"))
                if message.get("id") == ident:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message.get("result", {})

        async def js(expression):
            result = await call("Runtime.evaluate", {"expression": expression, "returnByValue": True, "userGesture": True})
            return result.get("result", {}).get("value")

        async def wait_for(expression, seconds=12):
            for _ in range(int(seconds * 10)):
                if await js(expression):
                    return
                await asyncio.sleep(.1)
            raise AssertionError(expression)

        async def screenshot(name):
            result = await call("Page.captureScreenshot", {"format": "png"})
            (OUTPUT / f"{name}.png").write_bytes(base64.b64decode(result["data"]))

        await call("Page.enable")
        await call("Runtime.enable")
        await call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        await call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]})
        await call("Page.navigate", {"url": "http://127.0.0.1:3000"})
        await wait_for("document.querySelector('.launch-content.is-revealed') && !document.querySelector('.launch-intro')")
        await asyncio.sleep(2)
        await screenshot("overview-desktop")
        assert await js("document.querySelectorAll('.overview-actions a').length===2")
        await call("Emulation.setEmulatedMedia", {"features": []})
        await js("document.querySelector('.overview-actions .btn-primary').click()")
        await wait_for("location.pathname==='/screener' && document.querySelector('.workspace-location')?.textContent.includes('Screener')")
        assert await js("!document.querySelector('.launch-intro')")
        print("Workflow navigation and persistent intro passed", flush=True)

        await js("document.querySelector('.symbol-search').click()")
        await wait_for("document.querySelector('.command-dialog')?.open")
        await call("Input.insertText", {"text": "TCS"})
        await wait_for("document.querySelector('[role=option]')?.textContent.includes('TCS')")
        await call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13})
        await wait_for("location.pathname==='/stock/TCS' && !document.querySelector('.command-dialog')?.open")
        print("Keyboard symbol selection passed", flush=True)

        await call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]})
        results = []
        for path in ["/screener", "/paper-trading", "/news", "/audit", "/backtest", "/stock/RELIANCE", "/monitoring", "/settings"]:
            await call("Page.navigate", {"url": "http://127.0.0.1:3000" + path})
            await wait_for("document.querySelector('.launch-content.is-revealed') && document.querySelector('.page-header h1') && !document.querySelector('.launch-intro')")
            await asyncio.sleep(1)
            title = await js("document.querySelector('.page-header h1').innerText")
            assert await js("document.documentElement.scrollWidth<=innerWidth+1"), f"Desktop overflow: {path}"
            await screenshot(path.strip("/").replace("/", "-") + "-desktop")
            results.append({"path": path, "title": title, "desktop_overflow": False})
            if path == "/paper-trading":
                await js("document.querySelector('[data-side=SELL]').click()")
                assert await js("document.querySelector('[data-side=SELL]').getAttribute('aria-pressed')==='true'")
                assert await js("getComputedStyle(document.querySelector('[data-side=SELL]')).color==='rgb(255, 23, 68)'")
                await js("document.getElementById('paper-quantity').focus()")
                await call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "a", "code": "KeyA", "modifiers": 2, "windowsVirtualKeyCode": 65})
                await call("Input.insertText", {"text": "3"})
                await asyncio.sleep(6)
                assert await js("document.getElementById('paper-quantity').value==='3'"), "Ticket reset during polling"

        await call("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True})
        for path in ["/", "/screener", "/paper-trading", "/stock/RELIANCE"]:
            await call("Page.navigate", {"url": "http://127.0.0.1:3000" + path})
            await wait_for("document.querySelector('.launch-content.is-revealed') && !document.querySelector('.launch-intro')")
            await asyncio.sleep(.5)
            assert await js("document.documentElement.scrollWidth<=innerWidth+1"), f"Mobile overflow: {path}"
            await screenshot((path.strip("/") or "overview").replace("/", "-") + "-mobile")
        assert not exceptions, exceptions
        (OUTPUT / "review.json").write_text(json.dumps({"screens": results, "mobile_width": 390, "runtime_exceptions": exceptions, "mutating_requests_sent": False}, indent=2))
        print("Eight screens, four mobile layouts, sell-side styling, no runtime exceptions passed", flush=True)
        await call("Browser.close")


if __name__ == "__main__":
    asyncio.run(main())
