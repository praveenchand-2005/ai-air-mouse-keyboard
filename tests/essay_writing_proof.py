import asyncio
import json
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import mss
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image, ImageDraw
from pynput import mouse as pynput_mouse

ESSAY_TITLE = "Why AI Needs a Universal Air Mouse and Keyboard"

ESSAY_PARAGRAPHS = [
    "Modern software was designed for human hands and eyes. Every day, people move across browsers, spreadsheets, design suites, and native desktop tools without ever writing a single line of automation code. Yet most AI agents still rely on fragile scripts or DOM selectors that break whenever a button moves or an application lacks an API.",
    "An AI Air Mouse and Keyboard flips that model completely. Instead of generating brittle code for every task, the AI observes the live screen and operates a smooth virtual cursor and keyboard directly. Curved Bezier pointer movement, human-paced keystrokes, and native OS hotkeys allow one lightweight bridge to control any program on the desktop.",
    "With a dedicated single-thread input worker, Windows DPI awareness, and an instant F12 kill switch, human-like desktop control becomes fast, safe, and predictable. Rather than rebuilding every app for AI, we can give AI the same universal interface humans already master."
]

FULL_EXPECTED = "\n\n".join(ESSAY_PARAGRAPHS)

HTML_PAGE = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <title>AI Air HID — Essay Writing Speed Test</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; }}
    body {{ background: #0f172a; color: #f8fafc; padding: 28px 40px; }}
    .topbar {{
      display: flex; justify-content: space-between; align-items: center;
      background: #1e293b; border: 1px solid #334155; border-radius: 12px;
      padding: 14px 22px; margin-bottom: 18px;
    }}
    .brand {{ font-weight: 800; font-size: 16px; color: #38bdf8; letter-spacing: 0.03em; }}
    .stats {{ display: flex; gap: 22px; font-family: monospace; font-size: 15px; }}
    .stat span {{ color: #94a3b8; font-size: 12px; display: block; }}
    .stat b {{ color: #34d399; font-size: 18px; }}
    .paper {{
      background: #1e293b; border: 1px solid #334155; border-radius: 14px;
      padding: 26px 32px; box-shadow: 0 18px 45px rgba(0,0,0,0.35);
    }}
    #title {{
      width: 100%; background: transparent; border: none; border-bottom: 2px solid #334155;
      color: #f8fafc; font-size: 24px; font-weight: 700; padding: 6px 0 12px 0;
      margin-bottom: 16px; outline: none;
    }}
    #title:focus {{ border-bottom-color: #38bdf8; }}
    #essay {{
      width: 100%; height: 420px; background: #0f172a; color: #e2e8f0;
      border: 1px solid #334155; border-radius: 10px; padding: 18px 20px;
      font-size: 17px; line-height: 1.65; resize: none; outline: none;
    }}
    #essay:focus {{ border-color: #38bdf8; }}
    #banner {{
      margin-top: 14px; padding: 10px 16px; border-radius: 8px;
      background: #0f172a; border: 1px solid #334155; color: #94a3b8; font-size: 14px;
    }}
    #banner.done {{
      color: #34d399; border-color: #10b981; background: rgba(16,185,129,0.12); font-weight: 700;
    }}
  </style>
</head>
<body>
  <div class="topbar">
    <div class="brand">AI AIR MOUSE &amp; KEYBOARD • ESSAY WRITING SPEED TEST (GOOGLE CHROME)</div>
    <div class="stats">
      <div class="stat"><span>WORDS</span><b id="s_words">0</b></div>
      <div class="stat"><span>CHARS</span><b id="s_chars">0</b></div>
      <div class="stat"><span>TIME</span><b id="s_time">0.0s</b></div>
      <div class="stat"><span>LIVE WPM</span><b id="s_wpm">0</b></div>
    </div>
  </div>
  <div class="paper">
    <input id="title" placeholder="Essay title..." />
    <textarea id="essay" placeholder="AI will click here and write a 3-paragraph essay live..."></textarea>
    <div id="banner">Status: Waiting for AI to start writing...</div>
  </div>
  <script>
    const titleEl = document.getElementById("title");
    const essayEl = document.getElementById("essay");
    const expected = {json.dumps(FULL_EXPECTED)};
    const expectedTitle = {json.dumps(ESSAY_TITLE)};
    let startTs = null;
    let lastTs = null;

    function updateStats() {{
      const now = performance.now();
      if (startTs === null) startTs = now;
      lastTs = now;
      const text = essayEl.value;
      const words = text.trim() ? text.trim().split(/\\s+/).length : 0;
      const chars = text.length;
      const secs = Math.max(0.05, (lastTs - startTs) / 1000);
      const wpm = Math.round((chars / 5) / (secs / 60));
      document.getElementById("s_words").textContent = words;
      document.getElementById("s_chars").textContent = chars;
      document.getElementById("s_time").textContent = secs.toFixed(1) + "s";
      document.getElementById("s_wpm").textContent = wpm;
    }}

    essayEl.addEventListener("input", updateStats);

    function centerOf(id) {{
      const r = document.getElementById(id).getBoundingClientRect();
      const topChrome = window.outerHeight - window.innerHeight;
      return {{
        x: Math.round(window.screenX + r.left + r.width / 2),
        y: Math.round(window.screenY + topChrome + r.top + r.height / 2)
      }};
    }}

    window.addEventListener("load", () => {{
      setTimeout(() => {{
        fetch("/layout", {{
          method: "POST",
          headers: {{"Content-Type": "application/json"}},
          body: JSON.stringify({{
            title: centerOf("title"),
            essay: centerOf("essay")
          }})
        }});
      }}, 300);
    }});

    // Ctrl+Enter submits final metrics
    essayEl.addEventListener("keydown", async (e) => {{
      if (e.ctrlKey && e.key === "Enter") {{
        e.preventDefault();
        const text = essayEl.value;
        const secs = Math.max(0.05, (lastTs - startTs) / 1000);
        const words = text.trim() ? text.trim().split(/\\s+/).length : 0;
        const wpm = Number(((text.length / 5) / (secs / 60)).toFixed(1));
        let correct = 0;
        for (let i = 0; i < Math.min(text.length, expected.length); i++) {{
          if (text[i] === expected[i]) correct++;
        }}
        const acc = Number(((correct / expected.length) * 100).toFixed(2));
        const res = {{
          title_match: titleEl.value === expectedTitle,
          words,
          chars: text.length,
          expected_chars: expected.length,
          elapsed_sec: Number(secs.toFixed(2)),
          wpm,
          accuracy_pct: acc,
          exact_match: text === expected
        }};
        const b = document.getElementById("banner");
        b.className = "done";
        b.textContent = `COMPLETED: ${{words}} words (${{text.length}} chars) in ${{res.elapsed_sec}}s • ${{wpm}} WPM • ${{acc}}% accuracy`;
        await fetch("/result", {{
          method: "POST",
          headers: {{"Content-Type": "application/json"}},
          body: JSON.stringify(res)
        }});
      }}
    }});
  </script>
</body>
</html>
"""

layout_info = {}
result_info = {}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(HTML_PAGE.encode("utf-8"))
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        if self.path == "/layout": layout_info.update(body)
        elif self.path == "/result": result_info.update(body)
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")


def draw_cursor(im: Image.Image, x: int, y: int, sx: float, sy: float):
    cx, cy = int(x * sx), int(y * sy)
    draw = ImageDraw.Draw(im)
    poly = [
        (cx, cy), (cx, cy + 16), (cx + 4, cy + 12),
        (cx + 8, cy + 19), (cx + 11, cy + 17), (cx + 7, cy + 10), (cx + 12, cy + 10),
    ]
    draw.polygon(poly, fill=(56, 189, 248), outline=(15, 23, 42))


async def main():
    env = os.environ.copy()
    env["DISPLAY"] = ":2"
    os.environ["DISPLAY"] = ":2"
    os.system("rm -rf /tmp/chrome_essay_profile")

    httpd = HTTPServer(("127.0.0.1", 8792), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    srv = subprocess.Popen(
        ["/tmp/air_hid_venv/bin/python", "/tmp/air_hid_test/air_hid_server.py"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    chrome = subprocess.Popen([
        "/usr/bin/google-chrome", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
        "--no-first-run", "--no-default-browser-check",
        "--user-data-dir=/tmp/chrome_essay_profile",
        "--window-position=0,0", "--window-size=1280,720",
        "--app=http://127.0.0.1:8792/",
    ], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    stop_rec = threading.Event()
    frames = []
    mouse_reader = pynput_mouse.Controller()

    def recorder():
        mss_cls = getattr(mss, "MSS", mss.mss)
        with mss_cls() as sct:
            mon = sct.monitors[1]
            while not stop_rec.is_set():
                t0 = time.monotonic()
                raw = sct.grab(mon)
                im = Image.frombytes("RGB", raw.size, raw.rgb)
                mx, my = mouse_reader.position
                im_s = im.resize((800, 450), Image.LANCZOS)
                draw_cursor(im_s, mx, my, 800 / 1280, 450 / 720)
                frames.append(im_s.convert("P", palette=Image.ADAPTIVE, colors=96))
                dt = time.monotonic() - t0
                time.sleep(max(0.02, 0.16 - dt))  # ~6.25 fps keeps 14s essay GIF compact (<800KB)

    try:
        for _ in range(25):
            try:
                if httpx.get("http://127.0.0.1:8765/health", timeout=1).status_code == 200:
                    break
            except Exception:
                time.sleep(0.2)
        for _ in range(40):
            if layout_info: break
            time.sleep(0.2)
        assert layout_info, "Essay page did not load"

        wids = subprocess.check_output(
            ["xdotool", "search", "--name", "Essay Writing Speed Test"], env=env, stderr=subprocess.DEVNULL
        ).decode().strip().splitlines()
        if wids:
            subprocess.run(["xdotool", "windowactivate", "--sync", wids[-1]], env=env, check=False)
        time.sleep(0.4)

        rec_thread = threading.Thread(target=recorder, daemon=True)
        rec_thread.start()
        time.sleep(0.3)

        params = StdioServerParameters(
            command="/tmp/air_hid_venv/bin/python",
            args=["/tmp/air_hid_test/air_hid_mcp.py"],
            env=env,
        )

        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                # 1. Click title & type essay title
                pt = layout_info["title"]
                await session.call_tool("air_mouse_click", {"x": pt["x"], "y": pt["y"], "button": "left", "clicks": 1})
                await session.call_tool("air_keyboard_type", {"text": ESSAY_TITLE, "interval": 0.015})

                # 2. Click essay body & write 3 full paragraphs live
                pe = layout_info["essay"]
                await session.call_tool("air_mouse_click", {"x": pe["x"], "y": pe["y"], "button": "left", "clicks": 1})
                for idx, para in enumerate(ESSAY_PARAGRAPHS):
                    await session.call_tool("air_keyboard_type", {"text": para, "interval": 0.008})
                    if idx < len(ESSAY_PARAGRAPHS) - 1:
                        await session.call_tool("air_keyboard_hotkey", {"keys": ["enter"]})
                        await session.call_tool("air_keyboard_hotkey", {"keys": ["enter"]})

                # 3. Finish with Ctrl+Enter to compute & display final stats
                await session.call_tool("air_keyboard_hotkey", {"keys": ["ctrl", "enter"]})
                for _ in range(30):
                    if result_info: break
                    time.sleep(0.1)
                time.sleep(1.2)

        stop_rec.set()
        rec_thread.join(timeout=4)

        assert result_info, "No result received from Chrome!"
        out_gif = "/tmp/air_hid_test/essay_writing_speed_proof.gif"
        durations = [160] * len(frames)
        durations[-1] = 2800
        frames[0].save(
            out_gif,
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=0,
            optimize=True,
        )
        print("ESSAY RESULT:", json.dumps(result_info, indent=2))
        print(f"SAVED ESSAY PROOF GIF: {out_gif} | frames={len(frames)} | size={os.path.getsize(out_gif)} bytes")
    finally:
        stop_rec.set()
        chrome.terminate(); srv.terminate(); httpd.shutdown()
        for p in (chrome, srv):
            try: p.wait(timeout=4)
            except Exception: p.kill()


asyncio.run(main())
