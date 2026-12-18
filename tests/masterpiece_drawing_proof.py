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
from PIL import Image, ImageDraw
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pynput import mouse as pynput_mouse

HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>AI Air Mouse — Masterpiece Studio</title>
<style>
  * { box-sizing: border-box; user-select: none; }
  html, body {
    margin: 0; padding: 0; width: 1280px; height: 720px; overflow: hidden;
    background: #070b14; color: #e2e8f0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  .bar {
    height: 54px; padding: 0 14px; display: flex; align-items: center; gap: 8px;
    background: #0f172a; border-bottom: 1px solid #1e293b;
  }
  .title { font-weight: 800; font-size: 14px; color: #38bdf8; margin-right: 4px; white-space: nowrap; }
  .sep { width: 1px; height: 24px; background: #334155; margin: 0 3px; }
  .swatch {
    width: 24px; height: 24px; border-radius: 50%; border: 2px solid #334155;
    cursor: pointer; flex-shrink: 0;
  }
  .swatch.active { border-color: #ffffff; transform: scale(1.16); box-shadow: 0 0 8px rgba(255,255,255,0.55); }
  .size-btn {
    padding: 4px 8px; border-radius: 6px; border: 1px solid #334155;
    background: #1e293b; color: #cbd5e1; font-size: 11px; font-weight: 700; cursor: pointer;
  }
  .size-btn.active { border-color: #38bdf8; background: #0369a1; color: #fff; }
  .stats {
    margin-left: auto; display: flex; gap: 10px; font-size: 12px; font-weight: 700; color: #94a3b8;
    white-space: nowrap;
  }
  .stats b { color: #f8fafc; }
  .stage { width: 1280px; height: 666px; display: flex; align-items: center; justify-content: center; background: #070b14; }
  canvas {
    background: linear-gradient(180deg, #0b1026 0%, #1b1740 48%, #3b2149 72%, #131c31 72%, #0a1020 100%);
    border: 1px solid #1e293b; cursor: crosshair; display: block;
  }
</style>
</head>
<body>
  <div class="bar">
    <div class="title">AI Air Studio v0.2</div>
    <div id="sw-indigo"  class="swatch" style="background:#312e81" data-c="#312e81" data-a="0.45"></div>
    <div id="sw-purple"  class="swatch" style="background:#7e22ce" data-c="#7e22ce" data-a="0.38"></div>
    <div id="sw-amber"   class="swatch" style="background:#f59e0b" data-c="#f59e0b" data-a="0.45"></div>
    <div id="sw-gold"    class="swatch" style="background:#fde047" data-c="#fde047" data-a="0.95"></div>
    <div id="sw-marble"  class="swatch active" style="background:#f8fafc" data-c="#f8fafc" data-a="0.96"></div>
    <div id="sw-cream"   class="swatch" style="background:#fef3c7" data-c="#fef3c7" data-a="0.88"></div>
    <div id="sw-shadow"  class="swatch" style="background:#94a3b8" data-c="#94a3b8" data-a="0.72"></div>
    <div id="sw-arch"    class="swatch" style="background:#1e293b" data-c="#1e293b" data-a="0.95"></div>
    <div id="sw-teal"    class="swatch" style="background:#38bdf8" data-c="#38bdf8" data-a="0.65"></div>
    <div id="sw-emerald" class="swatch" style="background:#10b981" data-c="#10b981" data-a="0.90"></div>
    <div id="sw-crimson" class="swatch" style="background:#ef4444" data-c="#ef4444" data-a="0.95"></div>
    <div class="sep"></div>
    <button id="sz-fine" class="size-btn" data-w="1.6">1.6px</button>
    <button id="sz-ink"  class="size-btn active" data-w="3.0">3px</button>
    <button id="sz-bold" class="size-btn" data-w="6.0">6px</button>
    <button id="sz-wash" class="size-btn" data-w="18.0">18px</button>
    <div class="stats">
      <span>Strokes: <b id="st-cnt">0</b></span>
      <span>Pts: <b id="pt-cnt">0</b></span>
      <span>Undos: <b id="un-cnt">0</b></span>
    </div>
  </div>
  <div class="stage">
    <canvas id="cv" width="1240" height="642"></canvas>
  </div>
<script>
  const cv = document.getElementById('cv');
  const ctx = cv.getContext('2d');
  let color = '#f8fafc', alpha = 0.96, width = 3.0;
  let drawing = false, cur = null;
  const strokes = [];
  let undoCount = 0;
  const colorsUsed = new Set();
  const sizesUsed = new Set();

  function drawBg() {
    const g = ctx.createLinearGradient(0, 0, 0, cv.height);
    g.addColorStop(0.00, '#070b1e');
    g.addColorStop(0.42, '#17153b');
    g.addColorStop(0.68, '#3b2149');
    g.addColorStop(0.73, '#5c2d4a');
    g.addColorStop(0.74, '#0c1528');
    g.addColorStop(1.00, '#060a14');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, cv.width, cv.height);
  }

  function redraw() {
    drawBg();
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    for (const s of strokes) {
      if (s.pts.length < 2) continue;
      ctx.save();
      ctx.globalAlpha = s.alpha;
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.width;
      ctx.beginPath();
      ctx.moveTo(s.pts[0][0], s.pts[0][1]);
      for (let i = 1; i < s.pts.length; i++) ctx.lineTo(s.pts[i][0], s.pts[i][1]);
      ctx.stroke();
      ctx.restore();
    }
    document.getElementById('st-cnt').textContent = strokes.length;
    document.getElementById('pt-cnt').textContent = strokes.reduce((a, s) => a + s.pts.length, 0);
    document.getElementById('un-cnt').textContent = undoCount;
  }
  drawBg();

  document.querySelectorAll('.swatch').forEach(el => {
    el.addEventListener('click', () => {
      document.querySelectorAll('.swatch').forEach(x => x.classList.remove('active'));
      el.classList.add('active');
      color = el.dataset.c;
      alpha = parseFloat(el.dataset.a);
    });
  });

  document.querySelectorAll('.size-btn').forEach(el => {
    el.addEventListener('click', () => {
      document.querySelectorAll('.size-btn').forEach(x => x.classList.remove('active'));
      el.classList.add('active');
      width = parseFloat(el.dataset.w);
    });
  });

  function rel(e) {
    const r = cv.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }

  cv.addEventListener('mousedown', e => {
    drawing = true;
    const p = rel(e);
    cur = { color, alpha, width, pts: [p] };
    strokes.push(cur);
    colorsUsed.add(color);
    sizesUsed.add(width);
    redraw();
  });

  window.addEventListener('mousemove', e => {
    if (!drawing || !cur) return;
    const p = rel(e);
    const prev = cur.pts[cur.pts.length - 1];
    if (Math.hypot(p[0] - prev[0], p[1] - prev[1]) >= 1.5) {
      cur.pts.push(p);
      ctx.save();
      ctx.globalAlpha = cur.alpha;
      ctx.strokeStyle = cur.color;
      ctx.lineWidth = cur.width;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.beginPath();
      ctx.moveTo(prev[0], prev[1]);
      ctx.lineTo(p[0], p[1]);
      ctx.stroke();
      ctx.restore();
      document.getElementById('st-cnt').textContent = strokes.length;
      document.getElementById('pt-cnt').textContent = strokes.reduce((a, s) => a + s.pts.length, 0);
    }
  });

  window.addEventListener('mouseup', () => { drawing = false; cur = null; });

  window.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
      e.preventDefault();
      if (strokes.length > 0) {
        strokes.pop();
        undoCount++;
        redraw();
      }
    }
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      fetch('/result', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          strokes: strokes.length,
          total_points: strokes.reduce((a, s) => a + s.pts.length, 0),
          undos: undoCount,
          colors_used: Array.from(colorsUsed),
          brush_sizes_used: Array.from(sizesUsed).sort((a, b) => a - b)
        })
      });
    }
  });

  window.addEventListener('load', () => {
    const r = cv.getBoundingClientRect();
    const ox = window.screenX + (window.outerWidth - window.innerWidth) / 2;
    const oy = window.screenY + (window.outerHeight - window.innerHeight);
    const swatches = {};
    document.querySelectorAll('.swatch').forEach(el => {
      const b = el.getBoundingClientRect();
      swatches[el.id.replace('sw-', '')] = { x: Math.round(ox + b.left + b.width / 2), y: Math.round(oy + b.top + b.height / 2) };
    });
    const sizes = {};
    document.querySelectorAll('.size-btn').forEach(el => {
      const b = el.getBoundingClientRect();
      sizes[el.id.replace('sz-', '')] = { x: Math.round(ox + b.left + b.width / 2), y: Math.round(oy + b.top + b.height / 2) };
    });
    fetch('/layout', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        canvas_origin: { x: Math.round(ox + r.left), y: Math.round(oy + r.top) },
        swatches,
        sizes
      })
    });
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
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(HTML.encode("utf-8"))
    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(n).decode("utf-8"))
        if self.path == "/layout":
            layout_info.update(body)
        elif self.path == "/result":
            result_info.update(body)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

def draw_cursor(im: Image.Image, x: int, y: int, sx: float, sy: float):
    d = ImageDraw.Draw(im)
    px, py = int(x * sx), int(y * sy)
    poly = [(px, py), (px, py + 15), (px + 4, py + 11), (px + 8, py + 17), (px + 10, py + 16), (px + 6, py + 10), (px + 12, py + 10)]
    d.polygon(poly, fill=(56, 189, 248), outline=(15, 23, 42))

def ogee_arch(cx, base_y, half_w, height):
    """Pointed Mughal ogee arch traced continuously left-base -> apex -> right-base."""
    return [
        (cx - half_w, base_y),
        (cx - half_w, base_y - height * 0.42),
        (cx - half_w * 0.72, base_y - height * 0.76),
        (cx - half_w * 0.22, base_y - height * 0.90),
        (cx, base_y - height),
        (cx + half_w * 0.22, base_y - height * 0.90),
        (cx + half_w * 0.72, base_y - height * 0.76),
        (cx + half_w, base_y - height * 0.42),
        (cx + half_w, base_y),
    ]

async def main():
    env = os.environ.copy()
    env["DISPLAY"] = ":2"
    httpd = HTTPServer(("127.0.0.1", 8892), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    srv = subprocess.Popen(
        ["/tmp/air_hid_venv/bin/python", "/tmp/air_hid_test/air_hid_server.py"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    chrome = subprocess.Popen(
        [
            "/usr/bin/chromium",
            "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
            "--no-first-run", "--no-default-browser-check",
            "--window-position=0,0", "--window-size=1280,720",
            "--app=http://127.0.0.1:8892/",
        ],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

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
                im_s = im.resize((720, 405), Image.LANCZOS)
                draw_cursor(im_s, mx, my, 720 / 1280, 405 / 720)
                frames.append(im_s.convert("P", palette=Image.ADAPTIVE, colors=128))
                dt = time.monotonic() - t0
                time.sleep(max(0.01, 0.08 - dt))

    try:
        for _ in range(30):
            try:
                if httpx.get("http://127.0.0.1:8765/health", timeout=1).status_code == 200:
                    break
            except Exception:
                time.sleep(0.2)
        for _ in range(40):
            if layout_info: break
            time.sleep(0.2)
        assert layout_info, "Masterpiece studio did not load"

        wids = subprocess.check_output(
            ["xdotool", "search", "--name", "Masterpiece Studio"], env=env, stderr=subprocess.DEVNULL
        ).decode().strip().splitlines()
        if wids:
            subprocess.run(["xdotool", "windowactivate", "--sync", wids[-1]], env=env, check=False)
        time.sleep(0.4)

        ox = layout_info["canvas_origin"]["x"]
        oy = layout_info["canvas_origin"]["y"]
        sw = layout_info["swatches"]
        sz = layout_info["sizes"]
        pt = lambda x, y: [int(round(ox + x)), int(round(oy + y))]
        pts = lambda arr: [pt(x, y) for x, y in arr]

        rec_thread = threading.Thread(target=recorder, daemon=True)
        rec_thread.start()
        time.sleep(0.25)

        params = StdioServerParameters(
            command="/tmp/air_hid_venv/bin/python",
            args=["/tmp/air_hid_test/air_hid_mcp.py"],
            env=env,
        )

        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                async def pick_color(name):
                    await session.call_tool("air_mouse_click", {"x": sw[name]["x"], "y": sw[name]["y"], "button": "left", "clicks": 1})

                async def pick_size(name):
                    await session.call_tool("air_mouse_click", {"x": sz[name]["x"], "y": sz[name]["y"], "button": "left", "clicks": 1})

                async def stroke(coords, duration=0.22, smooth=True):
                    await session.call_tool("air_mouse_draw_path", {"points": pts(coords), "button": "left", "duration": duration, "smooth": smooth, "hz": 120})

                cx = 620  # Center axis of Taj Mahal
                plinth_y = 466

                # === LAYER 1: TWILIGHT HORIZON GLOW (18px Wash) ===
                await pick_size("wash")
                await pick_color("purple")
                await stroke([(120, 395), (380, 365), (620, 355), (860, 365), (1120, 395)], 0.35, True)
                await pick_color("amber")
                await stroke([(180, 442), (420, 428), (620, 422), (820, 428), (1060, 442)], 0.35, True)

                # === LAYER 2: CRESCENT MOON & TWINKLING STARS ===
                await pick_size("ink")
                await pick_color("gold")
                # Crescent moon upper-left sky
                outer_arc = [(210 + 36 * math.cos(a), 115 + 36 * math.sin(a)) for a in [math.radians(d) for d in range(40, 310, 30)]]
                inner_arc = [(224 + 30 * math.cos(a), 108 + 30 * math.sin(a)) for a in [math.radians(d) for d in range(295, 55, -30)]]
                await stroke(outer_arc + inner_arc + [outer_arc[0]], 0.32, True)
                await pick_size("fine")
                for sx, sy, sr in [(130, 82, 8), (330, 68, 7), (960, 78, 9), (1085, 118, 7), (855, 112, 6), (435, 108, 6)]:
                    await stroke([(sx - sr, sy), (sx + sr, sy)], 0.09, False)
                    await stroke([(sx, sy - sr), (sx, sy + sr)], 0.09, False)

                # === LAYER 3: GRAND MARBLE PLINTH & TERRACE ===
                await pick_size("bold")
                await pick_color("marble")
                await stroke([(205, plinth_y), (1035, plinth_y), (1035, plinth_y + 24), (205, plinth_y + 24), (205, plinth_y)], 0.40, False)

                # === LAYER 4: ICONIC ONION DOME, DRUM, FINIAL & CHHATRIS ===
                await pick_size("ink")
                # Cylindrical drum
                await stroke([(cx - 82, 268), (cx - 82, 232), (cx + 82, 232), (cx + 82, 268)], 0.28, False)
                # Bulbous Onion Dome (left curve up to apex, right curve down)
                dome_left = [
                    (cx - 82, 232), (cx - 98, 206), (cx - 98, 174),
                    (cx - 72, 142), (cx - 34, 120), (cx, 100)
                ]
                dome_right = [
                    (cx, 100), (cx + 34, 120), (cx + 72, 142),
                    (cx + 98, 174), (cx + 98, 206), (cx + 82, 232)
                ]
                await stroke(dome_left, 0.34, True)
                await stroke(dome_right, 0.34, True)

                # Golden Kalasha Finial Spire on top of dome
                await pick_color("gold")
                await pick_size("fine")
                await stroke([(cx, 100), (cx, 54)], 0.14, False)
                for fy, fr in [(92, 6), (78, 4.5), (66, 3.5)]:
                    ring = [(cx + fr * math.cos(a), fy + fr * math.sin(a)) for a in [i * math.pi / 4 for i in range(9)]]
                    await stroke(ring, 0.10, True)

                # 3D Dome Volume Shading Ribs (marble shadow + cream highlight)
                await pick_color("shadow")
                for k in [-0.72, -0.38, 0.38, 0.72]:
                    rib = [
                        (cx + 80 * k, 232),
                        (cx + 95 * k, 192),
                        (cx + 68 * k, 148),
                        (cx, 104),
                    ]
                    await stroke(rib, 0.16, True)
                await pick_color("cream")
                await stroke([(cx - 56, 224), (cx - 64, 186), (cx - 42, 146), (cx - 12, 118)], 0.18, True)

                # Flanking Chhatri Pavilions (left & right mini domes)
                await pick_size("ink")
                await pick_color("marble")
                for side in (-1, 1):
                    kx = cx + side * 126
                    # Mini onion dome
                    await stroke([(kx - 28, 238), (kx - 32, 218), (kx - 16, 202), (kx, 192), (kx + 16, 202), (kx + 32, 218), (kx + 28, 238)], 0.24, True)
                    # Pillars
                    await pick_size("fine")
                    await stroke([(kx - 24, 238), (kx + 24, 238)], 0.10, False)
                    for px_off in (-18, 0, 18):
                        await stroke([(kx + px_off, 238), (kx + px_off, 268)], 0.09, False)
                    await pick_size("ink")

                # === LAYER 5: MAIN MAUSOLEUM FACADE & POINTED MUGHAL ARCHES ===
                # Central Pishtaq frame
                await stroke([(cx - 96, plinth_y), (cx - 96, 262), (cx + 96, 262), (cx + 96, plinth_y)], 0.36, False)
                # Flanking two-story wings
                await stroke([(cx - 210, plinth_y), (cx - 210, 296), (cx - 96, 296)], 0.24, False)
                await stroke([(cx + 96, 296), (cx + 210, 296), (cx + 210, plinth_y)], 0.24, False)

                # Central Grand Ogee Arch + Recessed Inner Arch
                await stroke(ogee_arch(cx, plinth_y, 70, 174), 0.34, True)
                await pick_size("fine")
                await pick_color("shadow")
                await stroke(ogee_arch(cx, plinth_y, 50, 134), 0.26, True)
                await stroke(ogee_arch(cx, plinth_y, 26, 76), 0.20, True)

                # 4 Stacked Arched Niches on Left & Right Wings (2 upper, 2 lower per side)
                await pick_color("marble")
                for side in (-1, 1):
                    nx = cx + side * 154
                    await stroke(ogee_arch(nx, 376, 30, 62), 0.20, True)
                    await stroke(ogee_arch(nx, plinth_y, 30, 74), 0.20, True)
                    # Horizontal gallery divider
                    await stroke([(cx + side * 96, 382), (cx + side * 210, 382)], 0.12, False)

                # Fine vertical plinth arcades & drum pilasters
                await pick_color("shadow")
                for ax in range(240, 1010, 52):
                    await stroke([(ax, plinth_y + 22), (ax, plinth_y + 7), (ax + 14, plinth_y + 4), (ax + 28, plinth_y + 7), (ax + 28, plinth_y + 22)], 0.09, True)

                # === LAYER 6: 4 TAPERED MINARETS WITH BALCONIES & CUPOLAS ===
                await pick_size("ink")
                await pick_color("marble")
                minarets = [
                    (242, plinth_y, 232, 16, 10),   # Far left tall
                    (998, plinth_y, 232, 16, 10),   # Far right tall
                    (360, plinth_y, 170, 11, 7),    # Inner left distant
                    (880, plinth_y, 170, 11, 7),    # Inner right distant
                ]
                for mx_pos, my_base, mh, bw, tw in minarets:
                    top_y = my_base - mh
                    # Tapered shaft
                    await stroke([(mx_pos - bw, my_base), (mx_pos - tw, top_y), (mx_pos + tw, top_y), (mx_pos + bw, my_base)], 0.24, False)
                    # Mini cupola dome
                    await stroke([(mx_pos - tw - 2, top_y), (mx_pos - tw, top_y - 16), (mx_pos, top_y - 26), (mx_pos + tw, top_y - 16), (mx_pos + tw + 2, top_y)], 0.16, True)
                    # 3 Projecting Balconies
                    await pick_size("fine")
                    for frac in (0.28, 0.56, 0.82):
                        by = my_base - mh * frac
                        w_bal = bw + (tw - bw) * frac + 6
                        await stroke([(mx_pos - w_bal, by), (mx_pos + w_bal, by)], 0.09, False)
                    await pick_size("ink")

                # === LAYER 7: SYMMETRICAL CYPRESS TREES ===
                await pick_color("emerald")
                await pick_size("ink")
                for tx in (128, 168, 1072, 1112):
                    h_tree = 115 if tx in (168, 1072) else 92
                    tree = [
                        (tx - 16, plinth_y + 22), (tx - 19, plinth_y - h_tree * 0.25),
                        (tx - 12, plinth_y - h_tree * 0.62), (tx, plinth_y - h_tree),
                        (tx + 12, plinth_y - h_tree * 0.62), (tx + 19, plinth_y - h_tree * 0.25),
                        (tx + 16, plinth_y + 22)
                    ]
                    await stroke(tree, 0.22, True)

                # === LAYER 8: REFLECTING POOL & MIRRORED WATER RIPPLES ===
                await pick_size("ink")
                await pick_color("teal")
                # Perspective pool edges
                await stroke([(538, plinth_y + 26), (410, 632)], 0.20, False)
                await stroke([(702, plinth_y + 26), (830, 632)], 0.20, False)
                # Shimmering mirrored dome silhouette in water
                await pick_size("fine")
                for i, ry in enumerate(range(505, 622, 13)):
                    half_span = max(14, int(74 * math.sin((i + 1) * math.pi / 10)))
                    wave = [(cx - half_span, ry), (cx - half_span * 0.35, ry + 2), (cx + half_span * 0.35, ry - 2), (cx + half_span, ry)]
                    await stroke(wave, 0.12, True)
                await pick_color("gold")
                for ry, span in [(524, 34), (552, 48), (584, 32), (610, 18)]:
                    await stroke([(cx - span, ry), (cx, ry + 2), (cx + span, ry)], 0.10, True)

                # === LAYER 9: INTENTIONAL STRAY MARK -> CTRL+Z UNDO ===
                await pick_size("bold")
                await pick_color("crimson")
                await stroke([(740, 82), (830, 140), (910, 95)], 0.22, True)
                time.sleep(0.32)
                await session.call_tool("air_keyboard_hotkey", {"keys": ["ctrl", "z"]})
                time.sleep(0.22)

                # === LAYER 10: CURSIVE HANDWRITTEN SIGNATURE "AI Air" ===
                await pick_size("fine")
                await pick_color("gold")
                # "A"
                await stroke([(1065, 616), (1080, 582), (1094, 616)], 0.16, False)
                await stroke([(1071, 604), (1090, 604)], 0.10, False)
                # "I"
                await stroke([(1106, 584), (1106, 616)], 0.10, False)
                # "Air" cursive
                await stroke([(1126, 616), (1138, 584), (1150, 616)], 0.16, False)
                await stroke([(1131, 604), (1146, 604)], 0.10, False)
                await stroke([(1158, 598), (1158, 616)], 0.10, False)
                await stroke([(1158, 588), (1159, 590)], 0.08, False)
                await stroke([(1168, 616), (1168, 598), (1176, 594), (1185, 598)], 0.14, True)

                # Submit final telemetry via Ctrl+Enter
                await session.call_tool("air_keyboard_hotkey", {"keys": ["ctrl", "enter"]})
                for _ in range(30):
                    if result_info: break
                    time.sleep(0.1)
                time.sleep(0.8)

        stop_rec.set()
        rec_thread.join(timeout=4)

        # Save full-res PNG of the final artwork directly from screen
        mss_cls = getattr(mss, "MSS", mss.mss)
        with mss_cls() as sct:
            raw = sct.grab(sct.monitors[1])
            Image.frombytes("RGB", raw.size, raw.rgb).save("/tmp/air_hid_test/masterpiece_drawing_final.png", optimize=True)

        assert result_info, "No drawing stats received!"
        out_gif = "/tmp/air_hid_test/masterpiece_drawing_proof.gif"
        durations = [75] * len(frames)
        durations[-1] = 3200
        frames[0].save(
            out_gif,
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=0,
            optimize=True,
        )
        print("MASTERPIECE RESULT:", json.dumps(result_info, indent=2))
        print(f"SAVED GIF: {out_gif} | frames={len(frames)} | size={os.path.getsize(out_gif)} bytes")
        print(f"SAVED PNG: /tmp/air_hid_test/masterpiece_drawing_final.png | size={os.path.getsize('/tmp/air_hid_test/masterpiece_drawing_final.png')} bytes")
    finally:
        stop_rec.set()
        chrome.terminate(); srv.terminate(); httpd.shutdown()
        for p in (chrome, srv):
            try: p.wait(timeout=4)
            except Exception: p.kill()

asyncio.run(main())
