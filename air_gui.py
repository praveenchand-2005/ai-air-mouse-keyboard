"""
AI Air Mouse & Keyboard — Standalone Windows Desktop App (v1.0.0)

100% self-contained for PyInstaller --onefile (ZERO Python needed on end-user PCs):
  - Runs air_hid_server (120 Hz FastAPI HID engine + F12 kill-switch) in-process in a background thread
  - Runs the continuous 20 FPS live vision agent in-process in a background thread (no subprocess loops)
  - Supports `--mcp` CLI flag so `AI-Air-Mouse.exe --mcp` works directly with Claude Desktop / Gemini CLI / Cursor
  - Global `Alt+Space` hotkey shows/hides the floating command bar from any app
  - Always-visible red `STOP (F12)` pill + System Tray icon
  - All 4 user login/use modes in `Logins / Setup`:
      1. Cloud Sign-In (Google / Hosted Proxy — zero API keys)
      2. Local AI (100% Free & Offline via Ollama / LM Studio + 1-click model pull)
      3. 1-Click Connect AI Apps (Claude Desktop, Gemini CLI, Cursor — auto-configures `AI-Air-Mouse.exe --mcp`)
      4. API Key (BYOK — Gemini Flash thinking=0, OpenAI, OpenRouter)
"""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
import webbrowser

# In PyInstaller --windowed builds on Windows, sys.stdout/sys.stderr are None.
# Uvicorn's default log formatter calls .isatty() on them and crashes if left as None.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

# Handle `--mcp` mode immediately (before importing tkinter/GUI) so frozen .exe works as an MCP server!
if "--mcp" in sys.argv:
    import air_hid_mcp
    air_hid_mcp.mcp.run(transport="stdio")
    sys.exit(0)

import httpx
import uvicorn
from PIL import Image, ImageDraw
from pynput import keyboard as pynput_kb

import air_hid_server
import air_live_agent

try:
    import pystray
except Exception:
    pystray = None

CONFIG_DIR = Path.home() / ".ai_air_mouse"
CONFIG_PATH = CONFIG_DIR / "config.json"
SERVER_URL = os.environ.get("AIR_HID_URL", "http://127.0.0.1:8765").rstrip("/")

DEFAULT_CONFIG = {
    "mode": "local_ollama",  # cloud | local_ollama | byok
    "cloud_url": "",
    "cloud_token": "",
    "local_base_url": "http://127.0.0.1:11434/v1",
    "local_model": "qwen2.5vl:7b",
    "byok_provider": "gemini",  # gemini | openai
    "byok_model": "gemini-2.5-flash",
    "byok_base_url": "https://api.openai.com/v1",
    "byok_api_key": "",
}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except Exception:
            pass
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def server_is_up() -> bool:
    try:
        return httpx.get(f"{SERVER_URL}/health", timeout=0.6).status_code == 200
    except Exception:
        return False


def start_embedded_server():
    """Start air_hid_server in-process in a daemon thread (safe inside frozen .exe)."""
    if server_is_up():
        return None
    air_hid_server.start_kill_switch()
    config = uvicorn.Config(air_hid_server.app, host="127.0.0.1", port=8765, log_config=None, access_log=False)
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True, name="air-hid-uvicorn").start()
    for _ in range(30):
        if server_is_up():
            break
        time.sleep(0.15)
    return server


def register_mcp_config(target: str) -> str:
    """1-click MCP config writer; points to frozen .exe --mcp or python air_hid_mcp.py."""
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
    targets = {
        "claude": appdata / "Claude" / "claude_desktop_config.json",
        "gemini": home / ".gemini" / "settings.json",
        "cursor": home / ".cursor" / "mcp.json",
    }
    path = targets[target]
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    servers = data.setdefault("mcpServers", {})
    if getattr(sys, "frozen", False):
        servers["ai-air-mouse-keyboard"] = {"command": sys.executable, "args": ["--mcp"]}
    else:
        app_dir = Path(__file__).resolve().parent
        servers["ai-air-mouse-keyboard"] = {"command": sys.executable, "args": [str(app_dir / "air_hid_mcp.py")]}
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return str(path)


def make_tray_image() -> Image.Image:
    im = Image.new("RGBA", (64, 64), (15, 23, 42, 255))
    d = ImageDraw.Draw(im)
    d.ellipse((6, 6, 58, 58), fill=(14, 165, 233, 255))
    d.polygon([(22, 16), (22, 48), (32, 39), (40, 50), (45, 47), (37, 36), (48, 36)], fill=(248, 250, 252, 255))
    return im


class AirMouseApp:
    def __init__(self):
        self.cfg = load_config()
        self.uvicorn_server = start_embedded_server()
        self.agent_thread: threading.Thread | None = None
        self.agent_stop = threading.Event()
        self.tray_icon = None
        self.visible = True

        self.root = tk.Tk()
        self.root.title("AI Air Mouse & Keyboard")
        self.root.configure(bg="#0f172a")
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)

        w, h = 790, 96
        sw = self.root.winfo_screenwidth()
        x = max(20, (sw - w) // 2)
        self.root.geometry(f"{w}x{h}+{x}+24")

        self._build_bar()
        self._start_global_hotkey()
        self._start_tray()
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

    def _build_bar(self):
        top = tk.Frame(self.root, bg="#0f172a", padx=12, pady=10)
        top.pack(fill="x")

        tk.Label(top, text="AI Air", bg="#0f172a", fg="#38bdf8", font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 8))

        self.goal_var = tk.StringVar()
        self.entry = tk.Entry(
            top, textvariable=self.goal_var, bg="#1e293b", fg="#f8fafc",
            insertbackground="#38bdf8", relief="flat", font=("Segoe UI", 11), width=46,
        )
        self.entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
        self.entry.insert(0, "Type a task (Alt+Space to toggle bar)...")
        self.entry.bind("<FocusIn>", self._clear_placeholder)
        self.entry.bind("<Return>", lambda _e: self.run_goal())

        tk.Button(
            top, text="Run", command=self.run_goal, bg="#0284c7", fg="#ffffff",
            activebackground="#0369a1", activeforeground="#ffffff", relief="flat",
            font=("Segoe UI", 10, "bold"), padx=14, pady=5, cursor="hand2",
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            top, text="STOP (F12)", command=self.stop_all, bg="#dc2626", fg="#ffffff",
            activebackground="#b91c1c", activeforeground="#ffffff", relief="flat",
            font=("Segoe UI", 10, "bold"), padx=10, pady=5, cursor="hand2",
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            top, text="Logins / Setup", command=self.open_settings, bg="#334155", fg="#e2e8f0",
            activebackground="#475569", activeforeground="#ffffff", relief="flat",
            font=("Segoe UI", 9, "bold"), padx=10, pady=6, cursor="hand2",
        ).pack(side="left")

        bot = tk.Frame(self.root, bg="#0b1120", padx=12, pady=4)
        bot.pack(fill="x", side="bottom")
        self.status_var = tk.StringVar(value=self._mode_summary())
        tk.Label(bot, textvariable=self.status_var, bg="#0b1120", fg="#94a3b8", font=("Segoe UI", 9)).pack(side="left")
        tk.Label(bot, text="Alt+Space = Show/Hide  |  F12 = Pause  |  Top-Left = Lock", bg="#0b1120", fg="#64748b", font=("Segoe UI", 8)).pack(side="right")

    def _start_global_hotkey(self):
        try:
            hk = pynput_kb.GlobalHotKeys({"<alt>+<space>": lambda: self.root.after(0, self.toggle_bar)})
            hk.daemon = True
            hk.start()
        except Exception:
            pass

    def _start_tray(self):
        if pystray is None:
            return
        try:
            menu = pystray.Menu(
                pystray.MenuItem("Show / Hide Bar (Alt+Space)", lambda: self.root.after(0, self.toggle_bar)),
                pystray.MenuItem("Logins / Setup", lambda: self.root.after(0, self.open_settings)),
                pystray.MenuItem("Stop AI (F12)", lambda: self.root.after(0, self.stop_all)),
                pystray.MenuItem("Quit AI Air Mouse", lambda: self.root.after(0, self.quit_app)),
            )
            self.tray_icon = pystray.Icon("ai-air-mouse", make_tray_image(), "AI Air Mouse & Keyboard", menu)
            threading.Thread(target=self.tray_icon.run, daemon=True, name="air-tray").start()
        except Exception:
            self.tray_icon = None

    def toggle_bar(self):
        if self.visible:
            self.root.withdraw()
            self.visible = False
        else:
            self.root.deiconify()
            self.root.lift()
            self.entry.focus_force()
            self.visible = True

    def hide_to_tray(self):
        if self.tray_icon is not None:
            self.root.withdraw()
            self.visible = False
        else:
            self.quit_app()

    def _clear_placeholder(self, _e):
        if self.goal_var.get().startswith("Type a task ("):
            self.entry.delete(0, tk.END)

    def _mode_summary(self) -> str:
        m = self.cfg.get("mode", "local_ollama")
        if m == "cloud":
            return "Ready | Mode: Cloud Sign-In (Zero API Key)"
        if m == "byok":
            return f"Ready | Mode: {self.cfg.get('byok_provider', 'gemini').upper()} ({self.cfg.get('byok_model')})"
        return f"Ready | Mode: Local AI ({self.cfg.get('local_model')})"

    def _set_status(self, msg: str):
        self.root.after(0, lambda m=msg: self.status_var.set(m[:95]))

    def run_goal(self):
        goal = self.goal_var.get().strip()
        if not goal or goal.startswith("Type a task ("):
            messagebox.showinfo("AI Air Mouse", "Type what you want the AI to do first.")
            return
        if self.agent_thread and self.agent_thread.is_alive():
            messagebox.showinfo("AI Air Mouse", "An AI task is already running. Press STOP (F12) first.")
            return

        mode = self.cfg.get("mode", "local_ollama")
        if mode == "byok" and not self.cfg.get("byok_api_key", "").strip():
            messagebox.showwarning("API Key Missing", "Open 'Logins / Setup' to add your API key or pick Local AI.")
            self.open_settings()
            return
        if mode == "cloud" and (not self.cfg.get("cloud_url", "").strip() or not self.cfg.get("cloud_token", "").strip()):
            messagebox.showwarning("Cloud Sign-In Needed", "Open 'Logins / Setup' -> Cloud Sign-In first.")
            self.open_settings()
            return

        air_hid_server.PAUSED = False
        self.agent_stop.clear()
        self._set_status(f"Starting: {goal[:60]}...")
        self.agent_thread = threading.Thread(target=self._run_agent_loop, args=(goal,), daemon=True)
        self.agent_thread.start()

    def _run_agent_loop(self, goal: str):
        mode = self.cfg.get("mode", "local_ollama")
        if mode == "byok":
            provider = self.cfg.get("byok_provider", "gemini")
            model = self.cfg.get("byok_model", "gemini-2.5-flash")
            api_key = self.cfg.get("byok_api_key", "").strip()
            base_url = self.cfg.get("byok_base_url", "https://api.openai.com/v1").strip()
        elif mode == "cloud":
            provider = "openai"
            model = "auto"
            api_key = self.cfg.get("cloud_token", "").strip()
            base_url = self.cfg.get("cloud_url", "").strip()
        else:
            provider = "openai"
            model = self.cfg.get("local_model", "qwen2.5vl:7b")
            api_key = "ollama"
            base_url = self.cfg.get("local_base_url", "http://127.0.0.1:11434/v1").strip()

        grabber = air_live_agent.LiveFrameGrabber(fps=20, max_width=1024, quality=58)
        grabber.start()
        http = httpx.Client(http2=False)
        last_status = ""

        try:
            for step in range(1, 41):
                if self.agent_stop.is_set() or air_hid_server.PAUSED:
                    self._set_status("PAUSED & STOPPED — You have full control.")
                    break

                jpeg_bytes, sw, sh, _ = grabber.get_latest()
                t0 = time.perf_counter()
                if provider == "gemini":
                    plan = air_live_agent.decide_gemini(http, api_key, model, goal, jpeg_bytes, sw, sh, last_status)
                else:
                    plan = air_live_agent.decide_openai_compat(http, base_url, api_key, model, goal, jpeg_bytes, sw, sh, last_status)
                ms = int((time.perf_counter() - t0) * 1000)

                status = str(plan.get("status", ""))
                actions = plan.get("actions", [])
                done = bool(plan.get("done", False))
                last_status = status
                self._set_status(f"[Step {step:02d} | {ms}ms] {status} ({len(actions)} actions)")

                if done:
                    self._set_status(f"Done: {status or goal[:55]}")
                    break
                if not actions:
                    time.sleep(0.15)
                    continue

                r = http.post(f"{SERVER_URL}/actions/batch", json={"actions": actions, "return_screen": False}, timeout=30.0)
                if r.status_code == 423:
                    self._set_status("Locked/Paused (F12 or corner failsafe).")
                    break
                r.raise_for_status()
        except Exception as exc:
            self._set_status(f"Error: {str(exc)[:80]}")
        finally:
            grabber.stop()
            http.close()

    def stop_all(self):
        self.agent_stop.set()
        air_hid_server.PAUSED = True
        self._set_status("PAUSED & STOPPED — You have full control.")

    def open_settings(self):
        win = tk.Toplevel(self.root)
        win.title("AI Air Mouse — Logins & Setup")
        win.configure(bg="#0f172a")
        win.geometry("560x430")
        win.attributes("-topmost", True)

        nb = ttk.Notebook(win)
        nb.pack(fill="both", expand=True, padx=10, pady=10)

        # TAB 1: Cloud Sign-In
        t_cloud = tk.Frame(nb, bg="#1e293b", padx=14, pady=14)
        nb.add(t_cloud, text="Cloud Sign-In")
        tk.Label(t_cloud, text="Zero API Key Mode — Sign in with Google / Hosted Proxy", bg="#1e293b", fg="#38bdf8", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))
        tk.Label(t_cloud, text="Cloud Backend URL (OpenAI-compatible proxy):", bg="#1e293b", fg="#cbd5e1").pack(anchor="w")
        cloud_url_var = tk.StringVar(value=self.cfg.get("cloud_url", ""))
        tk.Entry(t_cloud, textvariable=cloud_url_var, width=56).pack(anchor="w", pady=(2, 8))
        tk.Label(t_cloud, text="Session Token (from Google Sign-In):", bg="#1e293b", fg="#cbd5e1").pack(anchor="w")
        cloud_tok_var = tk.StringVar(value=self.cfg.get("cloud_token", ""))
        tk.Entry(t_cloud, textvariable=cloud_tok_var, show="*", width=56).pack(anchor="w", pady=(2, 10))

        def open_google_login():
            url = cloud_url_var.get().strip()
            if not url:
                messagebox.showinfo("Cloud Proxy", "Enter your hosted backend URL first (e.g. https://api.yourdomain.com/v1).")
                return
            webbrowser.open(url.rstrip("/") + "/auth/google")

        tk.Button(t_cloud, text="Sign in with Google (Browser)", command=open_google_login, bg="#2563eb", fg="#fff", relief="flat", padx=12, pady=6).pack(anchor="w", pady=(0, 10))

        def save_cloud():
            self.cfg["mode"] = "cloud"
            self.cfg["cloud_url"] = cloud_url_var.get().strip()
            self.cfg["cloud_token"] = cloud_tok_var.get().strip()
            save_config(self.cfg)
            self._set_status(self._mode_summary())
            win.destroy()

        tk.Button(t_cloud, text="Use Cloud Mode", command=save_cloud, bg="#10b981", fg="#fff", relief="flat", padx=14, pady=6).pack(anchor="w")

        # TAB 2: Local AI
        t_local = tk.Frame(nb, bg="#1e293b", padx=14, pady=14)
        nb.add(t_local, text="Local AI (Free)")
        tk.Label(t_local, text="100% Free & Private Offline AI (Ollama / LM Studio)", bg="#1e293b", fg="#38bdf8", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))
        tk.Label(t_local, text="Local Endpoint URL:", bg="#1e293b", fg="#cbd5e1").pack(anchor="w")
        local_url_var = tk.StringVar(value=self.cfg.get("local_base_url", "http://127.0.0.1:11434/v1"))
        tk.Entry(t_local, textvariable=local_url_var, width=52).pack(anchor="w", pady=(2, 8))
        tk.Label(t_local, text="Vision Model Name (e.g. qwen2.5vl:7b, llama3.2-vision):", bg="#1e293b", fg="#cbd5e1").pack(anchor="w")
        local_mod_var = tk.StringVar(value=self.cfg.get("local_model", "qwen2.5vl:7b"))
        tk.Entry(t_local, textvariable=local_mod_var, width=36).pack(anchor="w", pady=(2, 10))

        def pull_ollama():
            if not shutil.which("ollama"):
                webbrowser.open("https://ollama.com/download")
                messagebox.showinfo("Install Ollama", "Ollama isn't installed yet. Download it from ollama.com, then click Pull Model.")
                return
            subprocess.Popen(["ollama", "pull", local_mod_var.get().strip()])
            messagebox.showinfo("Downloading Model", f"Pulling {local_mod_var.get().strip()} in background...")

        row_l = tk.Frame(t_local, bg="#1e293b")
        row_l.pack(anchor="w", pady=(0, 10))
        tk.Button(row_l, text="1-Click Pull Ollama Model", command=pull_ollama, bg="#7c3aed", fg="#fff", relief="flat", padx=10, pady=6).pack(side="left", padx=(0, 8))
        tk.Button(row_l, text="Get Ollama (Free)", command=lambda: webbrowser.open("https://ollama.com/download"), bg="#334155", fg="#fff", relief="flat", padx=10, pady=6).pack(side="left")

        def save_local():
            self.cfg["mode"] = "local_ollama"
            self.cfg["local_base_url"] = local_url_var.get().strip()
            self.cfg["local_model"] = local_mod_var.get().strip()
            save_config(self.cfg)
            self._set_status(self._mode_summary())
            win.destroy()

        tk.Button(t_local, text="Use Local AI Mode", command=save_local, bg="#10b981", fg="#fff", relief="flat", padx=14, pady=6).pack(anchor="w")

        # TAB 3: 1-Click Connect AI Apps
        t_mcp = tk.Frame(nb, bg="#1e293b", padx=14, pady=14)
        nb.add(t_mcp, text="Connect AI Apps")
        tk.Label(t_mcp, text="1-Click Connect to Your Existing AI Apps (No JSON Editing)", bg="#1e293b", fg="#38bdf8", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 12))

        def do_connect(app_id: str, label: str):
            try:
                p = register_mcp_config(app_id)
                messagebox.showinfo("Connected!", f"Registered AI Air Mouse in {label}!\n\nConfig updated:\n{p}\n\nRestart {label} to start using it.")
            except Exception as exc:
                messagebox.showerror("Error", str(exc))

        for aid, lbl in [("claude", "Claude Desktop"), ("gemini", "Gemini CLI"), ("cursor", "Cursor IDE")]:
            tk.Button(
                t_mcp, text=f"1-Click Connect to {lbl}",
                command=lambda a=aid, l=lbl: do_connect(a, l),
                bg="#0284c7", fg="#fff", relief="flat", font=("Segoe UI", 10, "bold"), padx=14, pady=8, width=32,
            ).pack(anchor="w", pady=5)

        # TAB 4: BYOK
        t_byok = tk.Frame(nb, bg="#1e293b", padx=14, pady=14)
        nb.add(t_byok, text="API Key (BYOK)")
        tk.Label(t_byok, text="Fastest Cloud Vision (Gemini Flash thinking=0 / OpenAI / OpenRouter)", bg="#1e293b", fg="#38bdf8", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))
        prov_var = tk.StringVar(value=self.cfg.get("byok_provider", "gemini"))
        row_p = tk.Frame(t_byok, bg="#1e293b")
        row_p.pack(anchor="w", pady=(0, 6))
        tk.Radiobutton(row_p, text="Google Gemini", variable=prov_var, value="gemini", bg="#1e293b", fg="#f8fafc", selectcolor="#0f172a").pack(side="left", padx=(0, 12))
        tk.Radiobutton(row_p, text="OpenAI / OpenRouter", variable=prov_var, value="openai", bg="#1e293b", fg="#f8fafc", selectcolor="#0f172a").pack(side="left")

        tk.Label(t_byok, text="Model Name:", bg="#1e293b", fg="#cbd5e1").pack(anchor="w")
        mod_var = tk.StringVar(value=self.cfg.get("byok_model", "gemini-2.5-flash"))
        tk.Entry(t_byok, textvariable=mod_var, width=40).pack(anchor="w", pady=(2, 6))
        tk.Label(t_byok, text="Base URL (only for OpenAI / OpenRouter):", bg="#1e293b", fg="#cbd5e1").pack(anchor="w")
        base_var = tk.StringVar(value=self.cfg.get("byok_base_url", "https://api.openai.com/v1"))
        tk.Entry(t_byok, textvariable=base_var, width=52).pack(anchor="w", pady=(2, 6))
        tk.Label(t_byok, text="API Key:", bg="#1e293b", fg="#cbd5e1").pack(anchor="w")
        key_var = tk.StringVar(value=self.cfg.get("byok_api_key", ""))
        tk.Entry(t_byok, textvariable=key_var, show="*", width=52).pack(anchor="w", pady=(2, 10))

        def save_byok():
            self.cfg["mode"] = "byok"
            self.cfg["byok_provider"] = prov_var.get()
            self.cfg["byok_model"] = mod_var.get().strip()
            self.cfg["byok_base_url"] = base_var.get().strip()
            self.cfg["byok_api_key"] = key_var.get().strip()
            save_config(self.cfg)
            self._set_status(self._mode_summary())
            win.destroy()

        tk.Button(t_byok, text="Save & Use API Key Mode", command=save_byok, bg="#10b981", fg="#fff", relief="flat", padx=14, pady=6).pack(anchor="w")

    def quit_app(self):
        self.stop_all()
        if self.uvicorn_server is not None:
            self.uvicorn_server.should_exit = True
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    AirMouseApp().run()
