# AI Air Mouse & Keyboard

A lightweight, cross-platform **virtual mouse and keyboard for AI agents** (HTTP + MCP). It lets any AI see your live screen and operate desktop apps, browsers, 3D editors, and games **like a human**—moving the cursor smoothly, clicking, dragging, drawing freehand paths, scrolling, typing, and pressing shortcuts—with **zero code generation** at runtime.

## Live Proof #1: Complex 10-Layer Architectural Illustration — Taj Mahal at Twilight (120 Hz Spline + Multi-Brush)

Recorded live in a real Chromium window (`1280×720`, `598 frames`, `120 Hz` minimum-jerk + Catmull-Rom spline motion, zero Playwright / zero Selenium / zero DOM injection — script: [`tests/masterpiece_drawing_proof.py`](tests/masterpiece_drawing_proof.py)):

- **Full artistic workflow via real mouse & keyboard:** Physically clicked **10 palette colors** and **4 brush sizes (`1.6px`, `3px`, `6px`, `18px`)** to paint twilight horizon washes, crescent moon & 4-point stars, grand marble plinth with arched arcades, cylindrical drum, bulbous onion dome with **3D curved shading ribs**, golden kalasha finial spire, flanking chhatri pavilions, pointed Mughal ogee arches, 4 stacked wing niches, **4 tapered minarets with 3 projecting balconies each**, symmetrical cypress trees, perspective reflecting pool with shimmering ripples, an intentional stray crimson mark erased via **`Ctrl+Z`**, and a cursive `"AI Air"` signature.

![AI Air Mouse & Keyboard — Live 10-Layer Taj Mahal Architectural Drawing Proof](docs/masterpiece_drawing_proof.gif)

**Final 1280×720 Artwork Drawn Live by the Virtual Cursor:**

![AI Air Mouse & Keyboard — Final Taj Mahal at Twilight Artwork](docs/masterpiece_drawing_final.png)

---

## Live Proof #2: Smooth 120 Hz Freehand Drawing & `Ctrl+Z` Undo in Google Chrome (16 Strokes • 6 Colors • 324 Points)

Recorded live on **Google Chrome 159** (`1280×720`, `262 frames` at `20 FPS`, `120 Hz` minimum-jerk + Catmull-Rom spline motion, zero Playwright / zero Selenium / zero DOM injection — script: [`tests/drawing_proof.py`](tests/drawing_proof.py)):

- Clicked color swatches in an HTML5 `<canvas>` Drawing Studio (`air_mouse_click`), traced continuous freehand strokes (`air_mouse_draw_path` / `POST /mouse/path`), and drew a full multi-color scene: green rolling hills, yellow sun with 8 radiating rays, cream house walls, red triangular roof, brown wooden door, sky-blue window, and 2 flying birds.
- Intentionally drew a stray red slash and immediately erased it with a real **`Ctrl+Z`** hotkey (`air_keyboard_hotkey`), then pressed **`Ctrl+Enter`** to log final canvas telemetry.
- **Measured live in Chrome:** **`16 strokes` • `324 traced points` • `6/6 palette colors` • `1 Ctrl+Z undo`**.

![AI Air Mouse & Keyboard — Live Google Chrome Freehand Drawing Proof](docs/drawing_proof.gif)

---

## Live Proof #3: Essay Writing Speed Test in Google Chrome (1,404.2 WPM • 100% Accuracy)

Recorded live on **Google Chrome 159** (`1280×720`, `73 frames`, zero Playwright / zero Selenium / zero DOM injection — script: [`tests/essay_writing_proof.py`](tests/essay_writing_proof.py)):

- Clicked the title field, typed `"Why AI Needs a Universal Air Mouse and Keyboard"`.
- Clicked the essay editor and typed a full **3-paragraph essay (150 words / 957 characters)** with `Enter` paragraph breaks, then pressed `Ctrl+Enter` to submit metrics.
- **Measured live in Chrome:** **`8.18 seconds` • `1,404.2 WPM` • `100% accuracy`** (`exact_match: true`, `title_match: true`, zero dropped characters).

![AI Air Mouse & Keyboard — Live Google Chrome Essay Writing Speed Test](docs/essay_writing_speed_proof.gif)

---

## Live Proof #4: Real Google Chrome — Address Bar Search & Monkeytype Typing Speed Test

Recorded live on **Google Chrome 159** (`1280×720`, `142 frames` — script: [`tests/chrome_typing_proof.py`](tests/chrome_typing_proof.py)):

1. Opened real **Google Chrome** and moved the cursor to the **Chrome address bar** (`(380, 58)`).
2. Searched **`type speed tester monkeytype`** and clicked **Monkeytype** from the live search results.
3. Dismissed both EU cookie/consent popups via real mouse clicks (`reject`, `consent`).
4. Switched to **10-word mode** via `Esc` → `words 10` → `Enter`.
5. Read the live prompt words straight off the screen via OCR and typed **49 characters in 0.95 seconds** (~**646 raw WPM** on Monkeytype's result chart).

![AI Air Mouse & Keyboard — Live Google Chrome Typing Speed Test Proof](docs/chrome_typing_speed_proof.gif)

---

## Live Proof #5: Form Entry, Scroll & Submit Verification

A controlled local web page test verifying exact mouse click coordinates, `Tab` field navigation, wheel scrolling (`480px`), and exact form payload returned by browser JavaScript (`{"title": "AI Air Mouse", "note": "Controlled Chromium with zero code!", "scrolled": 480}`).

![AI Air Mouse & Keyboard — Form & Scroll Verification](docs/demo_chromium_proof.gif)

---

## Why This Exists (The Inspiration)

Most AI desktop automation tools try to control a computer by **writing and executing brittle code on the fly**—generating Python scripts, PowerShell one-liners, or fragile Playwright/Selenium DOM selectors for every task. That approach breaks constantly in real life:

- **No DOM or API:** 3D viewports (Blender, Three.js), canvas editors, native desktop apps, and games don't expose clean HTML selectors or REST APIs.
- **Fragile scripting:** One renamed button, shifted window, or DPI scaling mismatch breaks generated scripts.
- **Unnecessary complexity:** Humans don't write code to click a button, drag a slider, or fill out a form. We look at the screen, move a mouse, and type on a keyboard.

**AI Air Mouse & Keyboard** was inspired by a simple idea: give AIs the exact same universal interface humans already use—a **virtual "air" mouse and keyboard paired with live screen vision**—so any AI model or MCP client can control *any* software directly without writing automation scripts.

---

## How It Works

```mermaid
flowchart LR
    AI["AI Agent / MCP Client<br/>(Claude, Gemini, OpenClaw, Custom)"] -->|"MCP stdio tools"| MCP["air_hid_mcp.py<br/>(MCP Wrapper)"]
    MCP -->|"Local HTTP JSON<br/>(127.0.0.1:8765)"| SRV["air_hid_server.py<br/>(FastAPI + Single HID Thread)"]
    SRV -->|"pynput (Bezier mouse + Unicode keys)"| OS["Live OS Desktop<br/>(Windows / Linux X11)"]
    OS -->|"mss live JPEG + active window + cursor"| SRV
```

### Key Architectural Details

1. **Human-Like Cursor Motion (Ease-Out Quadratic Bezier):**  
   Instead of teleporting the pointer from `(x1, y1)` to `(x2, y2)`, `_smooth_move_impl` computes a subtle randomized quadratic Bezier curve with ease-out deceleration so hover menus, drag-and-drop gestures, and canvas tools respond naturally.
2. **Single Dedicated HID Worker Thread:**  
   All mouse and keyboard actions run sequentially inside a single-thread `ThreadPoolExecutor(max_workers=1)`. This prevents OS thread-affinity bugs (especially on X11) and guarantees that overlapping AI tool calls can never interleave clicks or keystrokes.
3. **Live Visual Feedback (`GET /screen` / `air_screen`):**  
   Uses `mss.MSS()` to grab the live framebuffer, optionally scales and JPEG-compresses it, and returns the image alongside real screen dimensions, scaled image dimensions, live cursor coordinates, pause status, and the active window title.
4. **Windows DPI Awareness:**  
   Calls `SetProcessDpiAwareness(2)` on Windows so screen coordinates map 1:1 to physical pixels even when display scaling (125%, 150%, etc.) is enabled.
5. **Pure `pynput` Input (No `pyautogui` / `tkinter`):**  
   Uses `pynput` for both mouse and keyboard control—supporting full Unicode typing, hotkeys, and a global kill-switch listener with minimal dependencies.
6. **Built-In Safety & Instant Human Takeover:**  
   - **Global `F12` Kill Switch:** Press `F12` at any moment to pause or resume AI input.
   - **Top-Left Corner Failsafe:** Slam your physical mouse to `(0, 0)` to lock AI input immediately (`HTTP 423 Locked`).
   - **Localhost-Only Binding:** Binds strictly to `127.0.0.1:8765` so external machines cannot send input.

---

## Quick Start (Windows & Linux)

### 1. Clone & Install

```powershell
git clone https://github.com/praveenchand-2005/ai-air-mouse-keyboard.git
cd ai-air-mouse-keyboard
pip install -r requirements.txt
```

### 2. Start the AI Air Mouse & Keyboard Server

```powershell
python air_hid_server.py
```

You'll see:
```text
AI Air Mouse & Keyboard running on http://127.0.0.1:8765 (Press F12 to pause/resume)
```

### 3. Quick Smoke Test (PowerShell)

```powershell
# Check health & live cursor position
Invoke-RestMethod http://127.0.0.1:8765/health

# Smoothly move mouse to (600, 400)
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/mouse/move `
  -ContentType "application/json" `
  -Body '{"x":600,"y":400,"duration":0.35}'
```

---

## Desktop App for Everyday Users (`air_gui.py` & Windows `.exe`)

No terminal commands or JSON editing required. Launch the floating desktop bar:

```powershell
python air_gui.py
```

Or build a standalone Windows **`.exe`** (`dist\AI-Air-Mouse.exe`):

```powershell
.\build_windows_exe.ps1
```

Includes a floating **command bar**, an always-visible red **`STOP (F12)`** button, auto-started background server, and **all 4 login/use modes** under **Logins / Setup**:
1. **Cloud Sign-In** (Google Sign-In / hosted proxy — zero API keys)
2. **Local AI (Free & Offline)** (Ollama / LM Studio + 1-click vision model download)
3. **1-Click Connect AI Apps** (auto-configures Claude Desktop, Gemini CLI, or Cursor with `.bak` safety backup)
4. **API Key (BYOK)** (Google Gemini Flash `thinking=0`, OpenAI, or OpenRouter)

---

## Continuous Real-Time Mode (`air_live_agent.py` — No Chat MCP Pauses)

Chat-based MCP clients (Claude Desktop, Cursor, Gemini CLI) are turn-based, so they pause between tool calls. For **continuous live screen monitoring + rapid multi-step decisions**, run `air_live_agent.py` directly alongside `air_hid_server.py`:

- Captures your screen continuously at **20 FPS in a background thread** (latest frame is always hot in RAM — 0 ms capture wait).
- Calls **`gemini-2.5-flash` with `thinkingBudget: 0`** and strict JSON output (no reasoning delay, no prose), or a **local VLM** via Ollama / LM Studio (`--provider openai`).
- Fires full multi-step batches into `POST /actions/batch` at 120 Hz.

```powershell
# Terminal 1: Start the Air Mouse & Keyboard server
python air_hid_server.py

# Terminal 2: Run the continuous real-time agent (Gemini Flash, thinking=0)
$env:GEMINI_API_KEY="your_api_key_here"
python air_live_agent.py "Open Chrome, go to monkeytype.com, and complete a typing test"

# Or with a local VLM (Ollama / LM Studio) for zero cloud round-trip:
python air_live_agent.py --provider openai --model qwen2.5vl:7b "Click the search bar"
```

---

## Connecting to Any MCP Client (Zero-Code AI Control)

Keep `python air_hid_server.py` running in the background, then register `air_hid_mcp.py` in your MCP client config (Claude Desktop, Gemini CLI, Cursor, OpenClaw, etc.):

```json
{
  "mcpServers": {
    "ai-air-mouse-keyboard": {
      "command": "python",
      "args": ["C:\\path\\to\\ai-air-mouse-keyboard\\air_hid_mcp.py"]
    }
  }
}
```

> `air_hid_mcp.py` automatically supports both **MCP Python SDK 2.x (`MCPServer`)** and **1.x (`FastMCP`)**.  
> Set `AIR_HID_URL` in the environment if your server runs on a custom port.

---

## Available MCP Tools & HTTP Endpoints

| MCP Tool | HTTP Endpoint | Description |
| :--- | :--- | :--- |
| `air_screen` | `GET /screen` | Live JPEG screenshot + screen/image size + cursor `(x, y)` + active window title |
| `air_run_sequence` | `POST /actions/batch` | **Continuous multi-step execution:** run a chain of clicks, typing, hotkeys, paths, and `wait_for_change` in ONE call + auto-return final screenshot |
| — | `GET /stream` | Continuous live MJPEG screen stream (`?fps=12`) for real-time vision runners |
| `air_mouse_move` | `POST /mouse/move` | Smooth curved move to `(x, y)` |
| `air_mouse_click` | `POST /mouse/click` | Left / right / middle click (single or multi-click), optionally moving first |
| `air_mouse_drag` | `POST /mouse/drag` | Smooth press-drag-release from `(from_x, from_y)` to `(to_x, to_y)` |
| `air_mouse_draw_path` | `POST /mouse/path` | Hold mouse button down and trace a `120 Hz` minimum-jerk freehand path (`smooth=True` Catmull-Rom spline or `smooth=False` crisp corners) |
| `air_mouse_scroll` | `POST /mouse/scroll` | Mouse wheel scroll (`dy > 0` up, `dy < 0` down) |
| `air_keyboard_type` | `POST /keyboard/type` | Human-paced Unicode text typing |
| `air_keyboard_hotkey` | `POST /keyboard/hotkey` | Key combinations (e.g. `["ctrl", "c"]`, `["ctrl", "z"]`, `["alt", "tab"]`) |
| `air_pause` | `POST /pause` | Pause AI input (`HTTP 423 Locked` on all actions) |
| `air_resume` | `POST /resume` | Resume AI input |
| — | `GET /health` | Server status, OS, pause state, and live cursor coordinates |

---

## License

MIT License — see [LICENSE](LICENSE).
