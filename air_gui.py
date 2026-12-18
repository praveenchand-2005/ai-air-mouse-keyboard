"""
AI Air Mouse & Keyboard — Consumer Desktop App (v0.5.0)

Zero-terminal floating desktop app for everyday users & developers:
  - Auto-starts air_hid_server.py silently in the background
  - Floating always-on-top command bar + instant red STOP (F12) pill
  - Supports ALL 4 connection / login modes in one Settings window:
      1. Cloud Account (Sign in with Google / hosted proxy — zero API keys)
      2. Local AI (100% free & offline via Ollama / LM Studio + 1-click model pull)
      3. 1-Click Connect to existing AI apps (Claude Desktop, Gemini CLI, Cursor)
      4. Bring Your Own API Key (Gemini Flash thinking=0, OpenAI, OpenRouter)

Run directly:
  python air_gui.py
Or build a standalone Windows .exe:
  .\\build_windows_exe.ps1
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

import httpx

APP_DIR = Path(__file__).resolve().parent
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
        return httpx.get(f"{SERVER_URL}/health", timeout=0.8).status_code == 200
    except Exception:
        return False


def ensure_server_running() -> subprocess.Popen | None:
    if server_is_up():
        return None
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(
        [sys.executable, str(APP_DIR / "air_hid_server.py")],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    for _ in range(30):
        if server_is_up():
            return proc
        time.sleep(0.2)
    return proc


def register_mcp_config(target: str) -> str:
    """1-click MCP config writer (creates a .bak backup before modifying)."""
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
    servers["ai-air-mouse-keyboard"] = {
        "command": sys.executable,
        "args": [str(APP_DIR / "air_hid_mcp.py")],
    }
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return str(path)


class AirMouseApp:
    def __init__(self):
        self.cfg = load_config()
        self.server_proc = ensure_server_running()
        self.agent_proc: subprocess.Popen | None = None
        self.stop_flag = threading.Event()

        self.root = tk.Tk()
        self.root.title("AI Air Mouse & Keyboard")
        self.root.configure(bg="#0f172a")
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)

        # Position sleek floating command bar at top-center of screen
        w, h = 760, 96
        sw = self.root.winfo_screenwidth()
        x = max(20, (sw - w) // 2)
        self.root.geometry(f"{w}x{h}+{x}+24")

        self._build_bar()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_bar(self):
        top = tk.Frame(self.root, bg="#0f172a", padx=12, pady=10)
        top.pack(fill="x")

        tk.Label(
            top, text="AI Air", bg="#0f172a", fg="#38bdf8", font=("Segoe UI", 11, "bold")
        ).pack(side="left", padx=(0, 8))

        self.goal_var = tk.StringVar()
        self.entry = tk.Entry(
            top,
            textvariable=self.goal_var,
            bg="#1e293b",
            fg="#f8fafc",
            insertbackground="#38bdf8",
            relief="flat",
            font=("Segoe UI", 11),
            width=44,
        )
        self.entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
        self.entry.insert(0, "Type a task (e.g. Open Chrome and search weather)...")
        self.entry.bind("<FocusIn>", self._clear_placeholder)
        self.entry.bind("<Return>", lambda _e: self.run_goal())

        self.run_btn = tk.Button(
            top,
            text="Run",
            command=self.run_goal,
            bg="#0284c7",
            fg="#ffffff",
            activebackground="#0369a1",
            activeforeground="#ffffff",
            relief="flat",
            font=("Segoe UI", 10, "bold"),
            padx=14,
            pady=5,
            cursor="hand2",
        )
        self.run_btn.pack(side="left", padx=(0, 6))

        self.stop_btn = tk.Button(
            top,
            text="STOP (F12)",
            command=self.stop_all,
            bg="#dc2626",
            fg="#ffffff",
            activebackground="#b91c1c",
            activeforeground="#ffffff",
            relief="flat",
            font=("Segoe UI", 10, "bold"),
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.stop_btn.pack(side="left", padx=(0, 6))

        tk.Button(
            top,
            text="Logins / Setup",
            command=self.open_settings,
            bg="#334155",
            fg="#e2e8f0",
            activebackground="#475569",
            activeforeground="#ffffff",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=6,
            cursor="hand2",
        ).pack(side="left")

        bot = tk.Frame(self.root, bg="#0b1120", padx=12, pady=4)
        bot.pack(fill="x", side="bottom")
        self.status_var = tk.StringVar(value=self._mode_summary())
        tk.Label(
            bot, textvariable=self.status_var, bg="#0b1120", fg="#94a3b8", font=("Segoe UI", 9)
        ).pack(side="left")
        tk.Label(
            bot, text="F12 = Pause/Resume  |  Top-Left Corner = Emergency Lock", bg="#0b1120", fg="#64748b", font=("Segoe UI", 8)
        ).pack(side="right")

    def _clear_placeholder(self, _e):
        if self.goal_var.get().startswith("Type a task ("):
            self.entry.delete(0, tk.END)

    def _mode_summary(self) -> str:
        m = self.cfg.get("mode", "local_ollama")
        if m == "cloud":
            return "Ready | Mode: Cloud Account (Zero API Key)"
        if m == "byok":
            return f"Ready | Mode: {self.cfg.get('byok_provider', 'gemini').upper()} ({self.cfg.get('byok_model')})"
        return f"Ready | Mode: Local AI ({self.cfg.get('local_model')})"

    def run_goal(self):
        goal = self.goal_var.get().strip()
        if not goal or goal.startswith("Type a task ("):
            messagebox.showinfo("AI Air Mouse", "Type what you want the AI to do first.")
            return
        if self.agent_proc and self.agent_proc.poll() is None:
            messagebox.showinfo("AI Air Mouse", "An AI task is already running. Press STOP (F12) first.")
            return

        # Make sure server is unpaused before running
        try:
            httpx.post(f"{SERVER_URL}/resume", timeout=1.5)
        except Exception:
            pass

        env = os.environ.copy()
        cmd = [sys.executable, str(APP_DIR / "air_live_agent.py"), goal]
        mode = self.cfg.get("mode", "local_ollama")

        if mode == "byok":
            prov = self.cfg.get("byok_provider", "gemini")
            key = self.cfg.get("byok_api_key", "").strip()
            if not key:
                messagebox.showwarning("API Key Missing", "Open 'Logins / Setup' to enter your API key or switch to Local AI.")
                self.open_settings()
                return
            if prov == "gemini":
                env["GEMINI_API_KEY"] = key
                cmd += ["--provider", "gemini", "--model", self.cfg.get("byok_model", "gemini-2.5-flash")]
            else:
                env["OPENAI_API_KEY"] = key
                env["OPENAI_BASE_URL"] = self.cfg.get("byok_base_url", "https://api.openai.com/v1")
                cmd += ["--provider", "openai", "--model", self.cfg.get("byok_model", "gpt-4o-mini")]
        elif mode == "cloud":
            url = self.cfg.get("cloud_url", "").strip()
            tok = self.cfg.get("cloud_token", "").strip()
            if not url or not tok:
                messagebox.showwarning("Cloud Sign-In Needed", "Open 'Logins / Setup' -> Cloud Account to sign in first.")
                self.open_settings()
                return
            env["OPENAI_BASE_URL"] = url
            env["OPENAI_API_KEY"] = tok
            cmd += ["--provider", "openai", "--model", "auto"]
        else:
            env["OPENAI_BASE_URL"] = self.cfg.get("local_base_url", "http://127.0.0.1:11434/v1")
            env["OPENAI_API_KEY"] = "ollama"
            cmd += ["--provider", "openai", "--model", self.cfg.get("local_model", "qwen2.5vl:7b")]

        self.status_var.set(f"Running: {goal[:55]}...")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.agent_proc = subprocess.Popen(
            cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=flags
        )
        threading.Thread(target=self._watch_agent, daemon=True).start()

    def _watch_agent(self):
        proc = self.agent_proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            line = line.strip()
            if line:
                self.root.after(0, lambda msg=line: self.status_var.set(msg[:92]))
        rc = proc.wait()
        self.root.after(0, lambda: self.status_var.set(self._mode_summary() if rc == 0 else f"Stopped (code {rc})"))

    def stop_all(self):
        try:
            httpx.post(f"{SERVER_URL}/pause", timeout=1.0)
        except Exception:
            pass
        if self.agent_proc and self.agent_proc.poll() is None:
            self.agent_proc.terminate()
        self.status_var.set("PAUSED & STOPPED — You have full control.")

    def open_settings(self):
        win = tk.Toplevel(self.root)
        win.title("AI Air Mouse — Logins & Setup")
        win.configure(bg="#0f172a")
        win.geometry("560x420")
        win.attributes("-topmost", True)

        nb = ttk.Notebook(win)
        nb.pack(fill="both", expand=True, padx=10, pady=10)

        # --- TAB 1: Cloud Account (Google / Hosted Backend) ---
        t_cloud = tk.Frame(nb, bg="#1e293b", padx=14, pady=14)
        nb.add(t_cloud, text="Cloud Sign-In")
        tk.Label(
            t_cloud, text="Zero API Key Mode — Sign in with Google / Hosted Proxy",
            bg="#1e293b", fg="#38bdf8", font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(0, 8))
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
            self.status_var.set(self._mode_summary())
            win.destroy()

        tk.Button(t_cloud, text="Use Cloud Mode", command=save_cloud, bg="#10b981", fg="#fff", relief="flat", padx=14, pady=6).pack(anchor="w")

        # --- TAB 2: Local AI (100% Free & Offline) ---
        t_local = tk.Frame(nb, bg="#1e293b", padx=14, pady=14)
        nb.add(t_local, text="Local AI (Free)")
        tk.Label(
            t_local, text="100% Free & Private Offline AI (Ollama / LM Studio)",
            bg="#1e293b", fg="#38bdf8", font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(0, 8))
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
            self.status_var.set(self._mode_summary())
            win.destroy()

        tk.Button(t_local, text="Use Local AI Mode", command=save_local, bg="#10b981", fg="#fff", relief="flat", padx=14, pady=6).pack(anchor="w")

        # --- TAB 3: 1-Click Connect Existing AI Apps (MCP) ---
        t_mcp = tk.Frame(nb, bg="#1e293b", padx=14, pady=14)
        nb.add(t_mcp, text="Connect AI Apps")
        tk.Label(
            t_mcp, text="1-Click Connect to Your Existing AI Apps (No JSON Editing)",
            bg="#1e293b", fg="#38bdf8", font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(0, 12))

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
                bg="#0284c7", fg="#fff", relief="flat", font=("Segoe UI", 10, "bold"), padx=14, pady=8, width=32
            ).pack(anchor="w", pady=5)

        # --- TAB 4: Bring Your Own API Key (BYOK) ---
        t_byok = tk.Frame(nb, bg="#1e293b", padx=14, pady=14)
        nb.add(t_byok, text="API Key (BYOK)")
        tk.Label(
            t_byok, text="Fastest Cloud Vision (Gemini Flash thinking=0 / OpenAI / OpenRouter)",
            bg="#1e293b", fg="#38bdf8", font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(0, 8))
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
            self.status_var.set(self._mode_summary())
            win.destroy()

        tk.Button(t_byok, text="Save & Use API Key Mode", command=save_byok, bg="#10b981", fg="#fff", relief="flat", padx=14, pady=6).pack(anchor="w")

    def _on_close(self):
        self.stop_all()
        if self.server_proc and self.server_proc.poll() is None:
            self.server_proc.terminate()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    AirMouseApp().run()
