"""
AI Air Mouse & Keyboard — Continuous Real-Time Vision Agent (v0.4.0)

Replaces slow turn-based chat MCP with a dedicated, non-stop vision-action loop:
  1. Background 20 FPS screen grabber keeps the latest JPEG frame hot in RAM (0 ms capture wait).
  2. Sends frames directly to a low-latency vision model with thinking disabled (thinking_budget=0)
     and strict JSON output (zero prose overhead).
  3. Fires multi-step action batches into air_hid_server.py (POST /actions/batch) at 120 Hz.
  4. Stops cleanly when the goal is reached, when F12 is pressed, or on Ctrl+C.

Usage (Windows PowerShell):
  $env:GEMINI_API_KEY="your_key_here"
  python air_live_agent.py "Open Chrome, go to monkeytype.com, and start a typing test"

Optional local VLM / OpenAI-compatible mode (zero cloud latency if you have a GPU):
  $env:OPENAI_BASE_URL="http://127.0.0.1:11434/v1"
  $env:OPENAI_API_KEY="ollama"
  python air_live_agent.py --provider openai --model qwen2.5vl:7b "Click the search bar"
"""

import argparse
import base64
import io
import json
import os
import sys
import threading
import time
from typing import Any, Dict, Optional, Tuple

import httpx
import mss
from PIL import Image

SERVER_URL = os.environ.get("AIR_HID_URL", "http://127.0.0.1:8765").rstrip("/")

SYSTEM_PROMPT = """You are a real-time desktop control agent operating a PC via mouse and keyboard.
You receive the live screen image and its pixel dimensions (screen_width x screen_height).
Coordinates MUST be in real screen pixels [0..screen_width, 0..screen_height].

Return ONLY valid JSON matching this exact schema (no markdown, no explanation):
{
  "done": false,
  "status": "brief 3-6 word status",
  "actions": [
    {"action": "click", "x": 500, "y": 300, "button": "left", "clicks": 1},
    {"action": "type", "text": "hello", "interval": 0.01},
    {"action": "hotkey", "keys": ["enter"]},
    {"action": "wait_for_change", "timeout": 2.5}
  ]
}

Supported actions:
- move: {"action":"move","x":int,"y":int,"duration":0.14}
- click: {"action":"click","x":int,"y":int,"button":"left|right|middle","clicks":1}
- drag: {"action":"drag","from_x":int,"from_y":int,"to_x":int,"to_y":int,"duration":0.25}
- path: {"action":"path","points":[[x,y],...],"smooth":true,"duration":0.35}
- scroll: {"action":"scroll","dy":-5,"x":int,"y":int}
- type: {"action":"type","text":"...","interval":0.01}
- hotkey: {"action":"hotkey","keys":["ctrl","c"]}
- wait: {"action":"wait","seconds":0.4}
- wait_for_change: {"action":"wait_for_change","timeout":2.5}

SPEED RULES:
1. Batch every predictable sequence into ONE `actions` list (e.g., click address bar + ctrl+a + type URL + enter + wait_for_change).
2. Keep durations snappy (0.12-0.20s for clicks/moves, 0.01s typing interval).
3. If the goal is fully achieved on screen, set "done": true and "actions": [].
"""


class LiveFrameGrabber:
    """Continuously captures the screen in a background thread so the latest frame is always hot in RAM."""

    def __init__(self, fps: int = 20, max_width: int = 1024, quality: int = 60):
        self.interval = 1.0 / max(1, min(30, fps))
        self.max_width = max_width
        self.quality = quality
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._latest_jpeg: Optional[bytes] = None
        self._screen_size: Tuple[int, int] = (1920, 1080)
        self._ts: float = 0.0
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        self._thread.start()
        deadline = time.perf_counter() + 3.0
        while self._latest_jpeg is None and time.perf_counter() < deadline:
            time.sleep(0.02)

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        mss_cls = getattr(mss, "MSS", mss.mss)
        with mss_cls() as sct:
            mon = sct.monitors[1]
            while not self._stop.is_set():
                t0 = time.perf_counter()
                raw = sct.grab(mon)
                img = Image.frombytes("RGB", raw.size, raw.rgb)
                orig_w, orig_h = img.size
                if orig_w > self.max_width:
                    scale = self.max_width / orig_w
                    img = img.resize((self.max_width, int(orig_h * scale)), Image.BILINEAR)
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=self.quality)
                with self._lock:
                    self._latest_jpeg = buf.getvalue()
                    self._screen_size = (orig_w, orig_h)
                    self._ts = time.perf_counter()
                dt = time.perf_counter() - t0
                if dt < self.interval:
                    time.sleep(self.interval - dt)

    def get_latest(self) -> Tuple[bytes, int, int, float]:
        with self._lock:
            assert self._latest_jpeg is not None, "Screen grabber has no frame yet"
            return self._latest_jpeg, self._screen_size[0], self._screen_size[1], self._ts


def decide_gemini(
    http: httpx.Client,
    api_key: str,
    model: str,
    goal: str,
    jpeg_bytes: bytes,
    sw: int,
    sh: int,
    last_status: str,
) -> Dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            f"Goal: {goal}\n"
                            f"Screen: {sw}x{sh}\n"
                            f"Previous step: {last_status or 'starting'}\n"
                            "Output next JSON action batch now."
                        )
                    },
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": base64.b64encode(jpeg_bytes).decode("ascii"),
                        }
                    },
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    resp = http.post(url, json=payload, timeout=25.0)
    resp.raise_for_status()
    data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)


def decide_openai_compat(
    http: httpx.Client,
    base_url: str,
    api_key: str,
    model: str,
    goal: str,
    jpeg_bytes: bytes,
    sw: int,
    sh: int,
    last_status: str,
) -> Dict[str, Any]:
    b64 = base64.b64encode(jpeg_bytes).decode("ascii")
    payload = {
        "model": model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": f"Goal: {goal}\nScreen: {sw}x{sh}\nPrevious step: {last_status or 'starting'}\nOutput JSON now.",
                    },
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            },
        ],
    }
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    resp = http.post(f"{base_url.rstrip('/')}/chat/completions", json=payload, headers=headers, timeout=25.0)
    resp.raise_for_status()
    text = resp.json()["choices"][0]["message"]["content"]
    return json.loads(text)


def main() -> None:
    parser = argparse.ArgumentParser(description="Continuous real-time vision agent for AI Air Mouse & Keyboard")
    parser.add_argument("goal", help="What you want the AI to do continuously on your PC")
    parser.add_argument("--provider", choices=["gemini", "openai"], default="gemini")
    parser.add_argument("--model", default=None, help="Model name (default: gemini-2.5-flash for gemini)")
    parser.add_argument("--max-steps", type=int, default=40)
    parser.add_argument("--width", type=int, default=1024, help="Frame width sent to vision model (smaller = faster)")
    parser.add_argument("--quality", type=int, default=58, help="JPEG quality (lower = faster upload)")
    args = parser.parse_args()

    model = args.model or ("gemini-2.5-flash" if args.provider == "gemini" else "qwen2.5vl:7b")
    api_key = os.environ.get("GEMINI_API_KEY", "") if args.provider == "gemini" else os.environ.get("OPENAI_API_KEY", "local")
    base_url = os.environ.get("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")

    if args.provider == "gemini" and not api_key:
        print("ERROR: Set GEMINI_API_KEY first, e.g. $env:GEMINI_API_KEY='your_key'", file=sys.stderr)
        sys.exit(1)

    http = httpx.Client(http2=False)
    # Verify local air_hid_server is running
    try:
        h = http.get(f"{SERVER_URL}/health", timeout=2.0).json()
        print(f"Connected to AI Air Mouse & Keyboard ({h.get('os')}) | Model: {model} | Press F12 to pause, Ctrl+C to stop")
    except Exception as exc:
        print(f"ERROR: air_hid_server.py is not running on {SERVER_URL}: {exc}", file=sys.stderr)
        sys.exit(1)

    grabber = LiveFrameGrabber(fps=20, max_width=args.width, quality=args.quality)
    grabber.start()
    last_status = ""

    try:
        for step in range(1, args.max_steps + 1):
            # Check if paused via F12 before calling vision model
            health = http.get(f"{SERVER_URL}/health", timeout=2.0).json()
            if health.get("paused"):
                print("Paused (F12) — waiting to resume...")
                time.sleep(0.5)
                continue

            jpeg_bytes, sw, sh, _ = grabber.get_latest()
            t0 = time.perf_counter()
            if args.provider == "gemini":
                plan = decide_gemini(http, api_key, model, args.goal, jpeg_bytes, sw, sh, last_status)
            else:
                plan = decide_openai_compat(http, base_url, api_key, model, args.goal, jpeg_bytes, sw, sh, last_status)
            think_ms = int((time.perf_counter() - t0) * 1000)

            status = str(plan.get("status", ""))
            actions = plan.get("actions", [])
            done = bool(plan.get("done", False))
            print(f"[Step {step:02d} | {think_ms:4d}ms] {status} ({len(actions)} actions)")
            last_status = status

            if done:
                print("Goal completed!")
                break
            if not actions:
                time.sleep(0.15)
                continue

            t_exec = time.perf_counter()
            r = http.post(
                f"{SERVER_URL}/actions/batch",
                json={"actions": actions, "return_screen": False},
                timeout=30.0,
            )
            if r.status_code == 423:
                print("Locked/Paused (F12 or corner failsafe) — stopping.")
                break
            r.raise_for_status()
            exec_ms = int((time.perf_counter() - t_exec) * 1000)
            print(f"          executed in {exec_ms}ms")
    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        grabber.stop()
        http.close()


if __name__ == "__main__":
    main()
