# AI Air Mouse & Keyboard (v2.0.1 — Windows UI Automation)

A lightweight, cross-platform **virtual mouse, keyboard, and Windows UI Automation engine for AI agents** (HTTP + MCP). **v2.0.x removes slow screenshot capture completely** — replacing `mss` / JPEG image uploads with fast native **Windows `IUIAutomation` Accessibility Trees** (`[e1] Button "Submit"`), direct `Invoke`/`Select`/`Toggle`/`ValuePattern` actions, and continuous batch execution.

## What's New in v2.0.1
- **Zero screenshots:** Removed `mss`, `GET /screen`, `GET /stream`, `LiveFrameGrabber`, and `air_screen`.
- **Native Windows UI Automation (`air_uia.py`):** Reads visible buttons, inputs, menus, tabs, and bounds in milliseconds using thread-safe COM (`UIAutomationInitializerInThread`).
- **Direct OS actions without fighting your mouse:** Clicks via `Invoke` / `Select` / `Toggle` and types via `ValuePattern` first, falling back to the 120 Hz smooth mouse/keyboard engine only when needed.
- **Fast continuous text-only agent (`air_live_agent.py` & `air_gui.py`):** Sends tiny UI element maps to Gemini Flash (`thinkingBudget: 0`) or local text models (e.g. Ollama `qwen2.5:7b`) — no vision model required.
- **16 MCP tools (`air_hid_mcp.py`):** Tested live over real `stdio` MCP (10/10 continuous multi-step batches passed in `0.86s`–`3.93s`, pause/resume `423 Locked` verified, graceful non-Windows `return_ui` fallback verified in `v2.0.1`).

---

## Standalone Windows App (`AI-Air-Mouse.exe`)

Download the latest auto-built Windows `.exe` from [Releases (latest)](https://github.com/praveenchand-2005/ai-air-mouse-keyboard/releases/tag/latest):

```powershell
Invoke-WebRequest "https://github.com/praveenchand-2005/ai-air-mouse-keyboard/releases/download/latest/AI-Air-Mouse.exe" -OutFile "C:\AI-Air-Mouse\AI-Air-Mouse.exe"
Unblock-File "C:\AI-Air-Mouse\AI-Air-Mouse.exe"
Start-Process "C:\AI-Air-Mouse\AI-Air-Mouse.exe"
```

- **`Alt+Space`** shows/hides the floating command bar.
- **`F12`** or moving your mouse to the top-left corner `(0, 0)` immediately pauses/locks AI input (`HTTP 423 Locked`).

---

## Connecting to Any MCP Client (Claude Desktop, Cursor, Gemini CLI)

### Option A — Using the standalone `.exe` (no Python needed)
```json
{
  "mcpServers": {
    "ai-air-mouse-keyboard": {
      "command": "C:\\AI-Air-Mouse\\AI-Air-Mouse.exe",
      "args": ["--mcp"]
    }
  }
}
```

### Option B — Using Python directly
Keep `python air_hid_server.py` running, then register `air_hid_mcp.py`:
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

> Supports both **MCP Python SDK 2.x (`MCPServer`)** and **1.x (`FastMCP`)**.  
> Set `AIR_HID_URL` if your server runs on a custom port (default: `http://127.0.0.1:8765`).

---

## All 16 MCP Tools & HTTP Endpoints (v2.0.1)

| MCP Tool | HTTP Endpoint | Description |
| :--- | :--- | :--- |
| `air_list_windows` | `GET /ui/windows` | List open visible Windows application windows and bounds |
| `air_inspect_ui` | `GET /ui/tree` | Return compact numbered UI Automation map (`[e1] Button "Submit"`) with zero screenshots |
| `air_focus_window` | `POST /ui/focus` | Bring an open window matching `title` to the foreground |
| `air_click_element` | `POST /ui/click` | Click element by ID (`Invoke`/`Select`/`Toggle` first, 120 Hz mouse fallback) |
| `air_type_element` | `POST /ui/type` | Set input text by ID (`ValuePattern` first, keyboard fallback) + optional Enter |
| `air_wait_element` | `POST /ui/wait` | Wait until a named UI control appears in the active window |
| `air_run_sequence` | `POST /actions/batch` | Execute a continuous batch (`ui_click`, `ui_type`, `ui_focus`, `ui_wait`, `move`, `click`, `drag`, `path`, `scroll`, `type`, `hotkey`, `wait`, `wait_for_change`) and return updated UI tree |
| `air_mouse_move` | `POST /mouse/move` | Smooth minimum-jerk curved move to `(x, y)` |
| `air_mouse_click` | `POST /mouse/click` | Left/right/middle click (optionally moving first) |
| `air_mouse_drag` | `POST /mouse/drag` | Smooth press-drag-release between two coordinates |
| `air_mouse_draw_path` | `POST /mouse/path` | Hold button and trace a `120 Hz` Catmull-Rom spline path |
| `air_mouse_scroll` | `POST /mouse/scroll` | Mouse wheel scroll (`dy > 0` up, `dy < 0` down) |
| `air_keyboard_type` | `POST /keyboard/type` | Human-paced Unicode text typing |
| `air_keyboard_hotkey` | `POST /keyboard/hotkey` | Key combinations (e.g. `["ctrl", "c"]`, `["alt", "tab"]`) |
| `air_pause` | `POST /pause` | Pause AI input (`HTTP 423 Locked` on all actions) |
| `air_resume` | `POST /resume` | Resume AI input |
| — | `GET /health` | Server status, OS, pause state, and live cursor coordinates |

---

## Historical Live Proofs (120 Hz Input Engine)

Recorded with the same `120 Hz` minimum-jerk mouse/keyboard engine (prior to removing screenshot capture in v2.0.0):

- **10-Layer Taj Mahal at Twilight (`1280×720`, `598 frames`):** ![Taj Mahal Proof](docs/masterpiece_drawing_proof.gif)
- **Smooth Freehand Drawing + `Ctrl+Z` Undo (`262 frames`):** ![Drawing Proof](docs/drawing_proof.gif)
- **Essay Writing Speed Test (`1,404.2 WPM`, `100% accuracy`):** ![Essay Speed Proof](docs/essay_writing_speed_proof.gif)
- **Google Chrome Monkeytype Test (~`646 raw WPM`):** ![Typing Proof](docs/chrome_typing_speed_proof.gif)
- **Chromium Form & Scroll Verification:** ![Form Proof](docs/demo_chromium_proof.gif)

---

## License

MIT License — see [LICENSE](LICENSE).
