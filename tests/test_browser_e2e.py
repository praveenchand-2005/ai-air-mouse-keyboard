import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent

HTML_PAGE = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <title>AI Air HID Browser Test</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: sans-serif; }
    body { background: #111827; color: #f9fafb; padding: 40px; min-height: 1600px; }
    .card { width: 640px; background: #1f2937; padding: 32px; border-radius: 12px; }
    h1 { font-size: 24px; margin-bottom: 20px; }
    input {
      display: block; width: 100%; height: 48px; font-size: 18px;
      padding: 8px 14px; margin-bottom: 18px; border-radius: 8px; border: 2px solid #4b5563;
      background: #111827; color: #fff;
    }
    button {
      width: 220px; height: 52px; font-size: 18px; font-weight: bold;
      background: #2563eb; color: #fff; border: none; border-radius: 8px; cursor: pointer;
    }
    #status { margin-top: 20px; font-size: 18px; color: #34d399; }
  </style>
</head>
<body>
  <div class="card">
    <h1>AI Air Mouse &amp; Keyboard — Live Browser Test</h1>
    <input id="title_input" placeholder="Type title here..." />
    <input id="note_input" placeholder="Type note here..." />
    <button id="submit_btn" type="button">Submit Action</button>
    <div id="status">Waiting for AI input...</div>
  </div>
  <script>
    let scrolled = 0;
    window.addEventListener("scroll", () => { scrolled = Math.max(scrolled, Math.round(window.scrollY)); });

    function centerOf(id) {
      const r = document.getElementById(id).getBoundingClientRect();
      const topChrome = window.outerHeight - window.innerHeight;
      return {
        x: Math.round(window.screenX + r.left + r.width / 2),
        y: Math.round(window.screenY + topChrome + r.top + r.height / 2)
      };
    }

    window.addEventListener("load", () => {
      setTimeout(() => {
        fetch("/layout", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({
            title_input: centerOf("title_input"),
            submit_btn: centerOf("submit_btn")
          })
        });
      }, 300);
    });

    document.getElementById("submit_btn").addEventListener("click", async () => {
      const payload = {
        title: document.getElementById("title_input").value,
        note: document.getElementById("note_input").value,
        scrolled: scrolled,
        ua: navigator.userAgent
      };
      document.getElementById("status").textContent = "SUBMITTED: " + payload.title + " | " + payload.note;
      await fetch("/result", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload)
      });
    });
  </script>
</body>
</html>
"""

layout_info = {}
received_result = {}


class TestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(HTML_PAGE.encode("utf-8"))

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        if self.path == "/layout":
            layout_info.update(body)
        elif self.path == "/result":
            received_result.update(body)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")


async def main():
    env = os.environ.copy()
    browser = env.get("CHROMIUM_BIN", "/usr/bin/chromium")

    httpd = HTTPServer(("127.0.0.1", 8788), TestHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    srv = subprocess.Popen(
        [sys.executable, str(ROOT / "air_hid_server.py")],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )

    chrome = subprocess.Popen(
        [
            browser,
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--no-first-run",
            "--no-default-browser-check",
            "--user-data-dir=/tmp/air_hid_chrome_profile",
            "--window-position=0,0",
            "--window-size=1280,720",
            "--app=http://127.0.0.1:8788/",
        ],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    try:
        for _ in range(25):
            try:
                if httpx.get("http://127.0.0.1:8765/health", timeout=1).status_code == 200:
                    break
            except Exception:
                time.sleep(0.2)

        for _ in range(40):
            if layout_info:
                break
            time.sleep(0.2)
        assert layout_info, "Chromium page did not load"
        print("[PASS] Chromium loaded; element screen coords:", layout_info)

        wid = subprocess.check_output(
            ["xdotool", "search", "--name", "AI Air HID Browser Test"],
            env=env, stderr=subprocess.DEVNULL,
        ).decode().strip().splitlines()
        if wid:
            subprocess.run(["xdotool", "windowactivate", "--sync", wid[-1]], env=env, check=False)
        time.sleep(0.3)

        server_params = StdioServerParameters(
            command=sys.executable,
            args=[str(ROOT / "air_hid_mcp.py")],
            env=env,
        )

        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                scr = await session.call_tool("air_screen", {"max_width": 1280, "quality": 75})
                is_err = getattr(scr, "is_error", getattr(scr, "isError", False))
                assert not is_err, scr
                meta = [c.text for c in scr.content if getattr(c, "type", "") == "text"][0]
                print("[PASS] Browser detected via MCP air_screen:", meta)

                p1 = layout_info["title_input"]
                await session.call_tool("air_mouse_click", {"x": p1["x"], "y": p1["y"], "button": "left", "clicks": 1})
                await session.call_tool("air_keyboard_type", {"text": "AI Air Mouse", "interval": 0.015})

                await session.call_tool("air_keyboard_hotkey", {"keys": ["tab"]})
                await session.call_tool("air_keyboard_type", {"text": "Controlled Chromium with zero code!", "interval": 0.015})

                await session.call_tool("air_mouse_scroll", {"dx": 0, "dy": -4, "x": 400, "y": 400})
                time.sleep(0.25)
                await session.call_tool("air_mouse_scroll", {"dx": 0, "dy": 4, "x": 400, "y": 400})
                time.sleep(0.25)

                pb = layout_info["submit_btn"]
                await session.call_tool("air_mouse_click", {"x": pb["x"], "y": pb["y"], "button": "left", "clicks": 1})
                time.sleep(0.6)

        assert received_result, "Chromium did not submit form!"
        print("[PASS] Real Chromium JS received:", json.dumps(received_result, indent=2))
        assert received_result["title"] == "AI Air Mouse", received_result
        assert received_result["note"] == "Controlled Chromium with zero code!", received_result
        assert received_result["scrolled"] > 0, f"Expected scroll > 0, got {received_result}"
        print("\nLIVE CHROMIUM BROWSER TEST VIA AI AIR MOUSE & KEYBOARD PASSED 100%.")
    finally:
        chrome.terminate()
        srv.terminate()
        httpd.shutdown()
        try:
            chrome.wait(timeout=4)
        except Exception:
            chrome.kill()
        try:
            srv.wait(timeout=4)
        except Exception:
            srv.kill()


if __name__ == "__main__":
    asyncio.run(main())
