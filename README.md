# AI Air Mouse & Keyboard

A lightweight, cross-platform **virtual mouse and keyboard for AI agents** (HTTP + MCP). It lets any AI see your live screen and operate desktop apps, browsers, 3D editors, and games **like a human**—moving the cursor smoothly, clicking, dragging, scrolling, typing, and pressing shortcuts—with **zero code generation** at runtime.

## Live Recording Proof (Real Chromium — Zero Playwright / Zero Selenium)

Recorded live on a `1280×720` X11 desktop (`63 frames`, `~10 fps`): an MCP client drives real Chromium purely through `air_mouse_move`, `air_mouse_click`, `air_keyboard_type`, `air_keyboard_hotkey` (`Tab`), and `air_mouse_scroll`, then clicks **Submit Action** and confirms the form payload directly from Chromium's JavaScript (`{"title": "AI Air Mouse", "note": "Controlled Chromium with zero code!", "scrolled": 480}`).

![AI Air Mouse & Keyboard Live Chromium Proof](docs/demo_chromium_proof.gif)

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
| `air_mouse_move` | `POST /mouse/move` | Smooth curved move to `(x, y)` |
| `air_mouse_click` | `POST /mouse/click` | Left / right / middle click (single or multi-click), optionally moving first |
| `air_mouse_drag` | `POST /mouse/drag` | Smooth press-drag-release from `(from_x, from_y)` to `(to_x, to_y)` |
| `air_mouse_scroll` | `POST /mouse/scroll` | Mouse wheel scroll (`dy > 0` up, `dy < 0` down) |
| `air_keyboard_type` | `POST /keyboard/type` | Human-paced Unicode text typing |
| `air_keyboard_hotkey` | `POST /keyboard/hotkey` | Key combinations (e.g. `["ctrl", "c"]`, `["alt", "tab"]`, `["tab"]`) |
| `air_pause` | `POST /pause` | Pause AI input (`HTTP 423 Locked` on all actions) |
| `air_resume` | `POST /resume` | Resume AI input |
| — | `GET /health` | Server status, OS, pause state, and live cursor coordinates |

---

## Verified Live End-to-End Test Results

Tested live on a `1280×720` Linux X11 desktop (`DISPLAY=:2`) against both a native X11 window and **real Chromium** (no Playwright, no Selenium, no DevTools):

- **MCP Tool Discovery:** All 9 tools discovered cleanly over `stdio` JSON-RPC.
- **Native X11 Window Test:** Verified real clicks (`clicks=4`), exact typed text (`'MCP Air HID works!'`), `Ctrl+S` hotkey delivery, and `HTTP 423 Locked` blocking while paused.
- **Live Chromium Browser Test (`tests/test_browser_e2e.py`):**
  - Detected `active_window='AI Air HID Browser Test'` via `air_screen`.
  - Clicked input #1, typed `"AI Air Mouse"`, pressed `Tab`, typed `"Controlled Chromium with zero code!"`.
  - Scrolled page (`window.scrollY` verified at `480px`) and clicked **Submit Action**.
  - Verified exact form payload returned by Chromium's own JavaScript.

Run the live Chromium E2E test yourself on Linux X11:
```bash
DISPLAY=:2 python tests/test_browser_e2e.py
```

---

## License

MIT License — see [LICENSE](LICENSE).
