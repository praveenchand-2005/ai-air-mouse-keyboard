import asyncio
import json
import math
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

HTML_PAGE = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <title>AI Air HID — Live Drawing Studio</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, sans-serif; }
    body { background: #0f172a; color: #f8fafc; padding: 18px 28px; user-select: none; }
    .toolbar {
      display: flex; justify-content: space-between; align-items: center;
      background: #1e293b; border: 1px solid #334155; border-radius: 12px;
      padding: 10px 18px; margin-bottom: 14px;
    }
    .title { font-weight: 800; font-size: 15px; color: #38bdf8; }
    .palette { display: flex; gap: 10px; align-items: center; }
    .swatch {
      width: 34px; height: 34px; border-radius: 50%; border: 3px solid #334155;
      cursor: pointer; transition: transform 0.1s;
    }
    .swatch.active { border-color: #fff; transform: scale(1.15); }
    .stats { font-family: monospace; font-size: 14px; color: #34d399; }
    canvas {
      display: block; background: #0b1220; border: 2px solid #334155;
      border-radius: 12px; cursor: crosshair;
    }
  </style>
</head>
<body>
  <div class="toolbar">
    <div class="title">AI AIR MOUSE • FREEHAND DRAWING PROOF (GOOGLE CHROME)</div>
    <div class="palette">
      <div class="swatch active" id="c_green"  data-color="#22c55e" style="background:#22c55e" title="Green"></div>
      <div class="swatch"        id="c_yellow" data-color="#facc15" style="background:#facc15" title="Yellow"></div>
      <div class="swatch"        id="c_cream"  data-color="#f8fafc" style="background:#f8fafc" title="White"></div>
      <div class="swatch"        id="c_red"    data-color="#ef4444" style="background:#ef4444" title="Red"></div>
      <div class="swatch"        id="c_brown"  data-color="#d97706" style="background:#d97706" title="Wood"></div>
      <div class="swatch"        id="c_blue"   data-color="#38bdf8" style="background:#38bdf8" title="Sky Blue"></div>
    </div>
    <div class="stats" id="stats">strokes: 0 | undos: 0 | color: #22c55e</div>
  </div>
  <canvas id="pad" width="1220" height="580"></canvas>
  <script>
    const canvas = document.getElementById("pad");
    const ctx = canvas.getContext("2d");
    let color = "#22c55e";
    let drawing = false;
    let strokes = [];
    let current = null;
    let undoCount = 0;

    function redraw() {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      for (const s of strokes) {
        if (s.pts.length < 2) continue;
        ctx.strokeStyle = s.color;
        ctx.lineWidth = s.width;
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.beginPath();
        ctx.moveTo(s.pts[0][0], s.pts[0][1]);
        for (let i = 1; i < s.pts.length; i++) ctx.lineTo(s.pts[i][0], s.pts[i][1]);
        ctx.stroke();
      }
      document.getElementById("stats").textContent = `strokes: ${strokes.length} | undos: ${undoCount} | color: ${color}`;
    }

    document.querySelectorAll(".swatch").forEach(el => {
      el.addEventListener("click", () => {
        document.querySelectorAll(".swatch").forEach(s => s.classList.remove("active"));
        el.classList.add("active");
        color = el.dataset.color;
        document.getElementById("stats").textContent = `strokes: ${strokes.length} | undos: ${undoCount} | color: ${color}`;
      });
    });

    function canvasPt(e) {
      const r = canvas.getBoundingClientRect();
      return [Math.round(e.clientX - r.left), Math.round(e.clientY - r.top)];
    }

    canvas.addEventListener("mousedown", (e) => {
      drawing = true;
      current = { color, width: 6, pts: [canvasPt(e)] };
      strokes.push(current);
    });
    canvas.addEventListener("mousemove", (e) => {
      if (!drawing || !current) return;
      current.pts.push(canvasPt(e));
      redraw();
    });
    window.addEventListener("mouseup", () => { drawing = false; current = null; redraw(); });

    window.addEventListener("keydown", async (e) => {
      if (e.ctrlKey && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (strokes.length > 0) { strokes.pop(); undoCount++; redraw(); }
      } else if (e.ctrlKey && e.key === "Enter") {
        e.preventDefault();
        const totalPts = strokes.reduce((a, s) => a + s.pts.length, 0);
        const colorsUsed = [...new Set(strokes.map(s => s.color))];
        await fetch("/result", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ strokes: strokes.length, total_points: totalPts, undos: undoCount, colors_used: colorsUsed })
        });
      }
    });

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
        const r = canvas.getBoundingClientRect();
        const topChrome = window.outerHeight - window.innerHeight;
        fetch("/layout", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({
            canvas_origin: { x: Math.round(window.screenX + r.left), y: Math.round(window.screenY + topChrome + r.top) },
            swatches: {
              green: centerOf("c_green"), yellow: centerOf("c_yellow"),
              cream: centerOf("c_cream"), red: centerOf("c_red"),
              brown: centerOf("c_brown"), blue: centerOf("c_blue")
            }
          })
        });
      }, 300);
    });
  </script>
</body>
</html>
"""

layout_info = {}
result_info = {}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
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


def interp_line(p1, p2, steps=14):
    return [
        [int(round(p1[0] + (p2[0] - p1[0]) * i / steps)),
         int(round(p1[1] + (p2[1] - p1[1]) * i / steps))]
        for i in range(steps + 1)
    ]


async def main():
    env = os.environ.copy()
    env["DISPLAY"] = ":2"
    os.environ["DISPLAY"] = ":2"
    os.system("rm -rf /tmp/chrome_draw_profile")

    httpd = HTTPServer(("127.0.0.1", 8793), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    srv = subprocess.Popen(
        ["/tmp/air_hid_venv/bin/python", "/tmp/air_hid_test/air_hid_server.py"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    chrome = subprocess.Popen([
        "/usr/bin/google-chrome", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
        "--no-first-run", "--no-default-browser-check",
        "--user-data-dir=/tmp/chrome_draw_profile",
        "--window-position=0,0", "--window-size=1280,720",
        "--app=http://127.0.0.1:8793/",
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
                time.sleep(max(0.02, 0.14 - dt))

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
        assert layout_info, "Drawing studio did not load"

        wids = subprocess.check_output(
            ["xdotool", "search", "--name", "Live Drawing Studio"], env=env, stderr=subprocess.DEVNULL
        ).decode().strip().splitlines()
        if wids:
            subprocess.run(["xdotool", "windowactivate", "--sync", wids[-1]], env=env, check=False)
        time.sleep(0.4)

        ox = layout_info["canvas_origin"]["x"]
        oy = layout_info["canvas_origin"]["y"]
        sw = layout_info["swatches"]
        pt = lambda x, y: [ox + x, oy + y]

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

                async def pick(name):
                    await session.call_tool("air_mouse_click", {"x": sw[name]["x"], "y": sw[name]["y"], "button": "left", "clicks": 1})

                async def stroke(pts, delay=0.008):
                    await session.call_tool("air_mouse_draw_path", {"points": pts, "button": "left", "step_delay": delay})

                # 1. Green rolling hills (smooth sine wave)
                await pick("green")
                hill = [pt(x, int(460 + 28 * math.sin(x / 110.0))) for x in range(40, 1181, 20)]
                await stroke(hill, 0.008)

                # 2. Yellow sun circle + 8 rays
                await pick("yellow")
                sx, sy, r = 980, 130, 52
                sun_circle = [pt(int(sx + r * math.cos(a)), int(sy + r * math.sin(a))) for a in [i * 2 * math.pi / 36 for i in range(37)]]
                await stroke(sun_circle, 0.008)
                for k in range(8):
                    ang = k * math.pi / 4
                    p_in = pt(int(sx + 68 * math.cos(ang)), int(sy + 68 * math.sin(ang)))
                    p_out = pt(int(sx + 96 * math.cos(ang)), int(sy + 96 * math.sin(ang)))
                    await stroke(interp_line(p_in, p_out, 6), 0.006)

                # 3. White/cream house box (walls)
                await pick("cream")
                house_pts = (
                    interp_line(pt(360, 260), pt(680, 260), 12)
                    + interp_line(pt(680, 260), pt(680, 460), 10)[1:]
                    + interp_line(pt(680, 460), pt(360, 460), 12)[1:]
                    + interp_line(pt(360, 460), pt(360, 260), 10)[1:]
                )
                await stroke(house_pts, 0.007)

                # 4. Red triangular roof
                await pick("red")
                roof_pts = (
                    interp_line(pt(330, 265), pt(520, 135), 12)
                    + interp_line(pt(520, 135), pt(710, 265), 12)[1:]
                    + interp_line(pt(710, 265), pt(330, 265), 14)[1:]
                )
                await stroke(roof_pts, 0.007)

                # 5. Wood brown door
                await pick("brown")
                door_pts = (
                    interp_line(pt(485, 460), pt(485, 360), 8)
                    + interp_line(pt(485, 360), pt(555, 360), 6)[1:]
                    + interp_line(pt(555, 360), pt(555, 460), 8)[1:]
                )
                await stroke(door_pts, 0.007)

                # 6. Sky blue window + 2 flying birds in sky
                await pick("blue")
                win_pts = (
                    interp_line(pt(395, 310), pt(455, 310), 6)
                    + interp_line(pt(455, 310), pt(455, 365), 6)[1:]
                    + interp_line(pt(455, 365), pt(395, 365), 6)[1:]
                    + interp_line(pt(395, 365), pt(395, 310), 6)[1:]
                )
                await stroke(win_pts, 0.007)
                # Two curved M-shaped birds
                for bx, by in [(210, 150), (290, 115)]:
                    bird = [
                        pt(bx - 30, by + 10), pt(bx - 18, by - 6), pt(bx - 6, by + 4),
                        pt(bx, by + 10), pt(bx + 8, by + 2), pt(bx + 20, by - 8), pt(bx + 34, by + 8)
                    ]
                    await stroke(bird, 0.010)

                # 7. Draw a stray red mistake scribble, then undo it with Ctrl+Z!
                await pick("red")
                mistake = interp_line(pt(100, 250), pt(260, 340), 10)
                await stroke(mistake, 0.008)
                time.sleep(0.35)
                await session.call_tool("air_keyboard_hotkey", {"keys": ["ctrl", "z"]})
                time.sleep(0.3)

                # 8. Submit final drawing stats via Ctrl+Enter
                await session.call_tool("air_keyboard_hotkey", {"keys": ["ctrl", "enter"]})
                for _ in range(30):
                    if result_info: break
                    time.sleep(0.1)
                time.sleep(1.0)

        stop_rec.set()
        rec_thread.join(timeout=4)

        assert result_info, "No drawing stats received!"
        out_gif = "/tmp/air_hid_test/drawing_proof.gif"
        durations = [140] * len(frames)
        durations[-1] = 2800
        frames[0].save(
            out_gif,
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=0,
            optimize=True,
        )
        print("DRAWING RESULT:", json.dumps(result_info, indent=2))
        print(f"SAVED DRAWING PROOF GIF: {out_gif} | frames={len(frames)} | size={os.path.getsize(out_gif)} bytes")
    finally:
        stop_rec.set()
        chrome.terminate(); srv.terminate(); httpd.shutdown()
        for p in (chrome, srv):
            try: p.wait(timeout=4)
            except Exception: p.kill()


asyncio.run(main())
