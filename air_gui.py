"""
AI Air Mouse & Keyboard — Modern Desktop App (v2.1.0)

Sleek rounded dark-mode interface inspired by modern AI desktop apps:
  - Floating command bar (Alt+Space) with live status dot, Run & STOP (F12) pills,
    and expandable real-time step timeline (never bounces back to chat)
  - Full Control Center with left sidebar navigation:
      1. Accounts & AI Apps (auto-detects Gemini CLI, Claude Desktop, Cursor + 1-click Google Sign-In)
      2. API Key (BYOK — Gemini Flash thinking=0 / OpenAI / OpenRouter)
      3. Local AI (Offline Ollama / LM Studio — zero API keys)
      4. Live UI Inspector (real-time Windows UI Automation element tree)
  - Embedded air_hid_server (120 Hz HID + Windows UI Automation + POST /agent/run)
  - Supports `--mcp` flag so Claude Desktop / Cursor can launch `AI-Air-Mouse.exe --mcp`
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

# PyInstaller --windowed sets stdout/stderr to None; redirect safely for uvicorn/httpx
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

# Headless MCP stdio mode (for Claude Desktop / Cursor / Gemini CLI)
if "--mcp" in sys.argv:
    import air_hid_mcp
    air_hid_mcp.mcp.run(transport="stdio")
    sys.exit(0)

import customtkinter as ctk
import httpx
import pystray
import uvicorn
from PIL import Image, ImageDraw
from pynput import keyboard as pynput_kb

import air_hid_server
import air_live_agent

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

SERVER_URL = "http://127.0.0.1:8765"
CONFIG_DIR = Path.home() / ".ai_air_mouse"
CONFIG_PATH = CONFIG_DIR / "config.json"

# Modern palette
BG_BASE = "#0B0F17"
BG_SIDEBAR = "#0F1623"
BG_CARD = "#141C2B"
BG_INPUT = "#0D1320"
BORDER_SUBTLE = "#233046"
ACCENT = "#3B82F6"
ACCENT_HOVER = "#2563EB"
SUCCESS = "#10B981"
DANGER = "#EF4444"
DANGER_HOVER = "#DC2626"
TEXT_PRIMARY = "#F1F5F9"
TEXT_MUTED = "#94A3B8"


def load_config() -> dict:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "mode": "local_ollama",
        "local_base_url": "http://127.0.0.1:11434/v1",
        "local_model": "qwen2.5:7b",
        "byok_provider": "gemini",
        "byok_model": "gemini-2.5-flash",
        "byok_api_key": "",
        "byok_base_url": "https://api.openai.com/v1",
    }


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def server_is_up() -> bool:
    try:
        r = httpx.get(f"{SERVER_URL}/health", timeout=0.6)
        return r.status_code == 200
    except Exception:
        return False


def start_embedded_server() -> None:
    if server_is_up():
        return
    air_hid_server.start_kill_switch()
    config = uvicorn.Config(
        air_hid_server.app,
        host="127.0.0.1",
        port=8765,
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True, name="air-hid-uvicorn").start()
    for _ in range(30):
        if server_is_up():
            break
        time.sleep(0.1)


def detect_ai_apps() -> Dict[str, bool]:
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    return {
        "gemini_cli": shutil.which("gemini") is not None,
        "claude_desktop": (appdata / "Claude").exists(),
        "cursor": (Path.home() / ".cursor").exists() or shutil.which("cursor") is not None,
    }


def register_mcp_config(target: str) -> str:
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    if target == "claude_desktop":
        cfg_file = appdata / "Claude" / "claude_desktop_config.json"
    elif target == "gemini_cli":
        cfg_file = Path.home() / ".gemini" / "settings.json"
    elif target == "cursor":
        cfg_file = Path.home() / ".cursor" / "mcp.json"
    else:
        raise ValueError(f"Unknown target: {target}")

    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if cfg_file.exists():
        bak = cfg_file.with_suffix(cfg_file.suffix + ".bak")
        shutil.copy2(cfg_file, bak)
        try:
            data = json.loads(cfg_file.read_text(encoding="utf-8"))
        except Exception:
            data = {}

    servers = data.setdefault("mcpServers", {})
    if getattr(sys, "frozen", False):
        servers["ai-air-mouse-keyboard"] = {"command": sys.executable, "args": ["--mcp"]}
    else:
        app_dir = Path(__file__).resolve().parent
        servers["ai-air-mouse-keyboard"] = {"command": sys.executable, "args": [str(app_dir / "air_hid_mcp.py")]}

    cfg_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return str(cfg_file)


def make_tray_image() -> Image.Image:
    im = Image.new("RGBA", (64, 64), (11, 15, 23, 255))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([4, 4, 60, 60], radius=16, fill=(20, 28, 43, 255), outline=(59, 130, 246, 255), width=3)
    d.polygon([(22, 16), (48, 33), (34, 36), (29, 49)], fill=(59, 130, 246, 255))
    return im


class AirMouseApp:
    def __init__(self) -> None:
        self.cfg = load_config()
        start_embedded_server()

        self.root = ctk.CTk()
        self.root.title("AI Air Mouse & Keyboard")
        self.root.configure(fg_color=BG_BASE)
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)

        # Compact floating command bar centered near top
        self.bar_w = 720
        self.bar_h = 112
        sw = self.root.winfo_screenwidth()
        x = (sw - self.bar_w) // 2
        self.root.geometry(f"{self.bar_w}x{self.bar_h}+{x}+24")

        self.agent_stop = threading.Event()
        self.agent_thread: Optional[threading.Thread] = None
        self.visible = True
        self.dashboard: Optional[ctk.CTkToplevel] = None
        self.timeline_lines: List[str] = []

        self._build_floating_bar()
        self._start_global_hotkey()
        self._start_tray()
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

    def _build_floating_bar(self) -> None:
        shell = ctk.CTkFrame(
            self.root,
            fg_color=BG_CARD,
            corner_radius=18,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        shell.pack(fill="both", expand=True, padx=10, pady=8)

        top = ctk.CTkFrame(shell, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 6))

        # Status dot + brand pill
        self.status_dot = ctk.CTkLabel(top, text="●", text_color=SUCCESS, font=("Segoe UI", 14))
        self.status_dot.pack(side="left", padx=(2, 6))

        ctk.CTkLabel(
            top,
            text="AI Air",
            text_color=TEXT_PRIMARY,
            font=("Segoe UI", 14, "bold"),
        ).pack(side="left", padx=(0, 10))

        self.entry = ctk.CTkEntry(
            top,
            placeholder_text="Ask AI to control any app...  (Alt+Space toggles bar)",
            height=38,
            corner_radius=12,
            fg_color=BG_INPUT,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_MUTED,
            font=("Segoe UI", 13),
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry.bind("<Return>", lambda _e: self.run_goal())

        ctk.CTkButton(
            top,
            text="Run",
            width=74,
            height=38,
            corner_radius=12,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            font=("Segoe UI", 12, "bold"),
            command=self.run_goal,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            top,
            text="Stop",
            width=70,
            height=38,
            corner_radius=12,
            fg_color=DANGER,
            hover_color=DANGER_HOVER,
            font=("Segoe UI", 12, "bold"),
            command=self.stop_all,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            top,
            text="Control Center",
            width=116,
            height=38,
            corner_radius=12,
            fg_color="#1E293B",
            hover_color="#293548",
            border_width=1,
            border_color=BORDER_SUBTLE,
            font=("Segoe UI", 12),
            command=self.open_dashboard,
        ).pack(side="left")

        bottom = ctk.CTkFrame(shell, fg_color="transparent")
        bottom.pack(fill="x", padx=16, pady=(0, 10))

        self.status_lbl = ctk.CTkLabel(
            bottom,
            text=self._mode_summary(),
            text_color=TEXT_MUTED,
            font=("Segoe UI", 11),
            anchor="w",
        )
        self.status_lbl.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            bottom,
            text="Windows UI Automation  ·  F12 Stop  ·  Alt+Space Toggle",
            text_color="#64748B",
            font=("Segoe UI", 10),
        ).pack(side="right")

    def _mode_summary(self) -> str:
        mode = self.cfg.get("mode", "local_ollama")
        if mode == "byok":
            return f"Ready  ·  {self.cfg.get('byok_provider', 'gemini').title()} ({self.cfg.get('byok_model', '')})"
        return f"Ready  ·  Local AI ({self.cfg.get('local_model', 'qwen2.5:7b')})"

    def _set_status(self, msg: str, color: str = TEXT_MUTED, dot_color: str = SUCCESS) -> None:
        self.root.after(0, lambda: (
            self.status_lbl.configure(text=msg, text_color=color),
            self.status_dot.configure(text_color=dot_color),
        ))

    def _start_global_hotkey(self) -> None:
        hk = pynput_kb.GlobalHotKeys({"<alt>+<space>": lambda: self.root.after(0, self.toggle_bar)})
        hk.daemon = True
        hk.start()

    def _start_tray(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem("Show / Hide Bar (Alt+Space)", lambda: self.root.after(0, self.toggle_bar)),
            pystray.MenuItem("Open Control Center", lambda: self.root.after(0, self.open_dashboard)),
            pystray.MenuItem("Stop / Pause AI (F12)", lambda: self.root.after(0, self.stop_all)),
            pystray.MenuItem("Quit", lambda: self.root.after(0, self.quit_app)),
        )
        self.tray = pystray.Icon("ai-air-mouse", make_tray_image(), "AI Air Mouse & Keyboard", menu)
        threading.Thread(target=self.tray.run, daemon=True).start()

    def toggle_bar(self) -> None:
        if self.visible:
            self.root.withdraw()
            self.visible = False
        else:
            self.root.deiconify()
            self.root.lift()
            self.entry.focus_force()
            self.visible = True

    def hide_to_tray(self) -> None:
        self.root.withdraw()
        self.visible = False

    def stop_all(self) -> None:
        self.agent_stop.set()
        air_hid_server.PAUSED = True
        self._set_status("Paused — you have full mouse & keyboard control.", color="#FCA5A5", dot_color=DANGER)

    def run_goal(self, preset_goal: Optional[str] = None) -> None:
        goal = (preset_goal if preset_goal is not None else self.entry.get()).strip()
        if not goal:
            return
        if self.agent_thread and self.agent_thread.is_alive():
            self._set_status("Already running a task — press Stop (F12) first.", color="#FCD34D", dot_color="#F59E0B")
            return

        mode = self.cfg.get("mode", "local_ollama")
        if mode == "byok" and not self.cfg.get("byok_api_key", "").strip():
            self._set_status("Add an API key in Control Center first.", color="#FCD34D", dot_color="#F59E0B")
            self.open_dashboard("byok")
            return

        air_hid_server.PAUSED = False
        self.agent_stop.clear()
        self.timeline_lines.clear()
        self._set_status(f"Running: {goal[:58]}...", color="#93C5FD", dot_color=ACCENT)
        self.agent_thread = threading.Thread(target=self._run_agent_loop, args=(goal,), daemon=True)
        self.agent_thread.start()

    def _run_agent_loop(self, goal: str) -> None:
        mode = self.cfg.get("mode", "local_ollama")
        if mode == "byok":
            provider = self.cfg.get("byok_provider", "gemini")
            model = self.cfg.get("byok_model", "gemini-2.5-flash")
            api_key = self.cfg.get("byok_api_key", "").strip()
            base_url = self.cfg.get("byok_base_url", "https://api.openai.com/v1").strip()
        else:
            provider = "openai"
            model = self.cfg.get("local_model", "qwen2.5:7b")
            api_key = "ollama"
            base_url = self.cfg.get("local_base_url", "http://127.0.0.1:11434/v1").strip()

        http = httpx.Client(http2=False)
        last_status = ""
        try:
            for step in range(1, 41):
                if self.agent_stop.is_set() or air_hid_server.PAUSED:
                    self._set_status("Stopped — you have full control.", color="#FCA5A5", dot_color=DANGER)
                    break

                ui_tree = air_live_agent.fetch_ui_tree(http, interactive=True)
                t0 = time.perf_counter()
                if provider == "gemini":
                    plan = air_live_agent.decide_gemini(http, api_key, model, goal, ui_tree, last_status)
                else:
                    plan = air_live_agent.decide_openai_compat(http, base_url, api_key, model, goal, ui_tree, last_status)
                ms = int((time.perf_counter() - t0) * 1000)

                status = str(plan.get("status", ""))
                actions = plan.get("actions", [])
                done = bool(plan.get("done", False))
                last_status = status

                line = f"[{step:02d} · uia {ui_tree.get('elapsed_ms', 0)}ms · {ms}ms] {status} ({len(actions)} actions)"
                self.timeline_lines.append(line)
                self._set_status(line, color="#93C5FD", dot_color=ACCENT)

                if done:
                    self._set_status(f"Completed: {status or goal[:50]}", color="#6EE7B7", dot_color=SUCCESS)
                    break
                if not actions:
                    time.sleep(0.15)
                    continue

                r = http.post(f"{SERVER_URL}/actions/batch", json={"actions": actions, "return_ui": False}, timeout=30.0)
                if r.status_code == 423:
                    self._set_status("Locked / Paused (F12).", color="#FCA5A5", dot_color=DANGER)
                    break
                r.raise_for_status()
        except Exception as exc:
            self._set_status(f"Error: {str(exc)[:75]}", color="#FCA5A5", dot_color=DANGER)
        finally:
            http.close()

    # ── Modern Sidebar Control Center ──────────────────────────────────
    def open_dashboard(self, initial_page: str = "accounts") -> None:
        if self.dashboard and self.dashboard.winfo_exists():
            self.dashboard.deiconify()
            self.dashboard.lift()
            return

        win = ctk.CTkToplevel(self.root)
        win.title("AI Air Mouse — Control Center")
        win.geometry("860x540")
        win.configure(fg_color=BG_BASE)
        win.attributes("-topmost", True)
        self.dashboard = win

        win.grid_columnconfigure(1, weight=1)
        win.grid_rowconfigure(0, weight=1)

        # Left Navigation Sidebar
        sidebar = ctk.CTkFrame(win, width=215, fg_color=BG_SIDEBAR, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(22, 18))
        ctk.CTkLabel(brand, text="AI Air Mouse", font=("Segoe UI", 17, "bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(brand, text="v2.1 · Zero-Screenshot UIA", font=("Segoe UI", 11), text_color=ACCENT).pack(anchor="w")

        content = ctk.CTkFrame(win, fg_color=BG_BASE, corner_radius=0)
        content.grid(row=0, column=1, sticky="nsew", padx=22, pady=20)

        pages: Dict[str, ctk.CTkFrame] = {}
        nav_btns: Dict[str, ctk.CTkButton] = {}

        def show_page(key: str) -> None:
            for k, frame in pages.items():
                frame.pack_forget()
            pages[key].pack(fill="both", expand=True)
            for k, b in nav_btns.items():
                b.configure(fg_color="#1E293B" if k == key else "transparent", text_color=TEXT_PRIMARY if k == key else TEXT_MUTED)

        nav_items = [
            ("accounts", "Accounts & AI Apps"),
            ("byok", "API Key (BYOK)"),
            ("local", "Local AI (Offline)"),
            ("inspector", "Live UI Inspector"),
        ]
        for key, label in nav_items:
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                anchor="w",
                height=38,
                corner_radius=10,
                fg_color="transparent",
                hover_color="#1A2436",
                text_color=TEXT_MUTED,
                font=("Segoe UI", 13),
                command=lambda k=key: show_page(k),
            )
            btn.pack(fill="x", padx=12, pady=3)
            nav_btns[key] = btn

        # Footer status in sidebar
        ctk.CTkLabel(
            sidebar,
            text="Single-call MCP handoff:\nair_do_task(goal)",
            justify="left",
            text_color="#64748B",
            font=("Segoe UI", 10),
        ).pack(side="bottom", anchor="w", padx=18, pady=18)

        # PAGE 1: Accounts & AI Apps (Default)
        p_acc = ctk.CTkFrame(content, fg_color="transparent")
        pages["accounts"] = p_acc
        ctk.CTkLabel(p_acc, text="Accounts & AI Apps", font=("Segoe UI", 22, "bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(
            p_acc,
            text="Connect the AI apps you already sign into with 1 click. Uses the single-call air_do_task tool.",
            font=("Segoe UI", 12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", pady=(2, 16))

        detected = detect_ai_apps()
        acc_feedback = ctk.CTkLabel(p_acc, text="", font=("Segoe UI", 12), text_color=SUCCESS)

        def make_app_card(app_id: str, title: str, subtitle: str, found: bool) -> None:
            card = ctk.CTkFrame(p_acc, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER_SUBTLE)
            card.pack(fill="x", pady=6)
            left = ctk.CTkFrame(card, fg_color="transparent")
            left.pack(side="left", fill="x", expand=True, padx=16, pady=14)
            ctk.CTkLabel(left, text=title, font=("Segoe UI", 14, "bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
            ctk.CTkLabel(left, text=subtitle, font=("Segoe UI", 11), text_color=TEXT_MUTED).pack(anchor="w", pady=(2, 0))

            right = ctk.CTkFrame(card, fg_color="transparent")
            right.pack(side="right", padx=16)

            pill_color = "#064E3B" if found else "#1E293B"
            pill_text = "Detected" if found else "Not found"
            pill_fg = "#6EE7B7" if found else TEXT_MUTED
            ctk.CTkLabel(
                right,
                text=pill_text,
                fg_color=pill_color,
                text_color=pill_fg,
                corner_radius=8,
                padx=10,
                pady=3,
                font=("Segoe UI", 10, "bold"),
            ).pack(side="left", padx=(0, 10))

            def connect() -> None:
                try:
                    path = register_mcp_config(app_id)
                    acc_feedback.configure(text=f"Connected {title} -> {path}", text_color=SUCCESS)
                except Exception as exc:
                    acc_feedback.configure(text=f"Error: {exc}", text_color=DANGER)

            ctk.CTkButton(
                right,
                text="1-Click Connect",
                width=120,
                height=34,
                corner_radius=10,
                fg_color=ACCENT,
                hover_color=ACCENT_HOVER,
                font=("Segoe UI", 12, "bold"),
                command=connect,
            ).pack(side="left")

        make_app_card("gemini_cli", "Gemini CLI (Google Sign-In)", "Official Google account login + MCP bridge", detected["gemini_cli"])
        make_app_card("claude_desktop", "Claude Desktop", "Writes claude_desktop_config.json with .bak backup", detected["claude_desktop"])
        make_app_card("cursor", "Cursor Editor", "Writes ~/.cursor/mcp.json with .bak backup", detected["cursor"])

        def launch_gemini_login() -> None:
            if shutil.which("gemini"):
                subprocess.Popen(["cmd", "/c", "start", "powershell", "-NoExit", "-Command", "gemini"])
                acc_feedback.configure(text="Opened Gemini CLI — follow the browser Google Sign-In prompt.", text_color="#93C5FD")
            else:
                subprocess.Popen(["cmd", "/c", "start", "powershell", "-NoExit", "-Command", "npm install -g @google/gemini-cli && gemini"])
                acc_feedback.configure(text="Installing official Gemini CLI for Google Sign-In...", text_color="#93C5FD")

        ctk.CTkButton(
            p_acc,
            text="Sign in with Google (via official Gemini CLI)",
            height=38,
            corner_radius=12,
            fg_color="#1E293B",
            hover_color="#293548",
            border_width=1,
            border_color=BORDER_SUBTLE,
            font=("Segoe UI", 12, "bold"),
            command=launch_gemini_login,
        ).pack(anchor="w", pady=(14, 6))
        acc_feedback.pack(anchor="w", pady=(4, 0))

        # PAGE 2: API Key (BYOK)
        p_byok = ctk.CTkFrame(content, fg_color="transparent")
        pages["byok"] = p_byok
        ctk.CTkLabel(p_byok, text="API Key (Fastest Direct Loop)", font=("Segoe UI", 22, "bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(
            p_byok,
            text="Powers both the floating bar and single-call air_do_task(goal) with zero chat pauses.",
            font=("Segoe UI", 12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", pady=(2, 16))

        b_card = ctk.CTkFrame(p_byok, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER_SUBTLE)
        b_card.pack(fill="x", pady=4)
        b_inner = ctk.CTkFrame(b_card, fg_color="transparent")
        b_inner.pack(fill="x", padx=18, pady=18)

        ctk.CTkLabel(b_inner, text="Provider", font=("Segoe UI", 12, "bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        prov_var = ctk.StringVar(value=self.cfg.get("byok_provider", "gemini"))
        ctk.CTkSegmentedButton(b_inner, values=["gemini", "openai", "openrouter"], variable=prov_var, height=34).pack(anchor="w", pady=(6, 14))

        ctk.CTkLabel(b_inner, text="Model", font=("Segoe UI", 12, "bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        byok_model = ctk.CTkEntry(b_inner, height=36, corner_radius=10, fg_color=BG_INPUT, border_color=BORDER_SUBTLE)
        byok_model.insert(0, self.cfg.get("byok_model", "gemini-2.5-flash"))
        byok_model.pack(fill="x", pady=(6, 14))

        ctk.CTkLabel(b_inner, text="API Key", font=("Segoe UI", 12, "bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        byok_key = ctk.CTkEntry(b_inner, show="*", height=36, corner_radius=10, fg_color=BG_INPUT, border_color=BORDER_SUBTLE)
        byok_key.insert(0, self.cfg.get("byok_api_key", ""))
        byok_key.pack(fill="x", pady=(6, 14))

        byok_msg = ctk.CTkLabel(b_inner, text="", font=("Segoe UI", 12), text_color=SUCCESS)

        def save_byok() -> None:
            p = prov_var.get()
            self.cfg["mode"] = "byok"
            self.cfg["byok_provider"] = "gemini" if p == "gemini" else "openai"
            self.cfg["byok_model"] = byok_model.get().strip() or "gemini-2.5-flash"
            self.cfg["byok_api_key"] = byok_key.get().strip()
            self.cfg["byok_base_url"] = "https://openrouter.ai/api/v1" if p == "openrouter" else "https://api.openai.com/v1"
            save_config(self.cfg)
            self._set_status(self._mode_summary())
            byok_msg.configure(text="Saved — floating bar & air_do_task are now active.", text_color=SUCCESS)

        ctk.CTkButton(
            b_inner,
            text="Save & Use API Key",
            height=38,
            corner_radius=10,
            fg_color=SUCCESS,
            hover_color="#059669",
            font=("Segoe UI", 12, "bold"),
            command=save_byok,
        ).pack(anchor="w")
        byok_msg.pack(anchor="w", pady=(8, 0))

        # PAGE 3: Local AI (Offline)
        p_loc = ctk.CTkFrame(content, fg_color="transparent")
        pages["local"] = p_loc
        ctk.CTkLabel(p_loc, text="Local AI (Free & Offline)", font=("Segoe UI", 22, "bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(
            p_loc,
            text="UI Automation sends tiny text trees, so any fast text model works — no heavy vision model required.",
            font=("Segoe UI", 12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", pady=(2, 16))

        l_card = ctk.CTkFrame(p_loc, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER_SUBTLE)
        l_card.pack(fill="x", pady=4)
        l_inner = ctk.CTkFrame(l_card, fg_color="transparent")
        l_inner.pack(fill="x", padx=18, pady=18)

        ctk.CTkLabel(l_inner, text="Local Endpoint (Ollama / LM Studio)", font=("Segoe UI", 12, "bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        loc_url = ctk.CTkEntry(l_inner, height=36, corner_radius=10, fg_color=BG_INPUT, border_color=BORDER_SUBTLE)
        loc_url.insert(0, self.cfg.get("local_base_url", "http://127.0.0.1:11434/v1"))
        loc_url.pack(fill="x", pady=(6, 14))

        ctk.CTkLabel(l_inner, text="Model Name", font=("Segoe UI", 12, "bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        loc_model = ctk.CTkEntry(l_inner, height=36, corner_radius=10, fg_color=BG_INPUT, border_color=BORDER_SUBTLE)
        loc_model.insert(0, self.cfg.get("local_model", "qwen2.5:7b"))
        loc_model.pack(fill="x", pady=(6, 14))

        loc_msg = ctk.CTkLabel(l_inner, text="", font=("Segoe UI", 12), text_color=SUCCESS)
        btn_row = ctk.CTkFrame(l_inner, fg_color="transparent")
        btn_row.pack(anchor="w", pady=(4, 0))

        def save_local() -> None:
            self.cfg["mode"] = "local_ollama"
            self.cfg["local_base_url"] = loc_url.get().strip() or "http://127.0.0.1:11434/v1"
            self.cfg["local_model"] = loc_model.get().strip() or "qwen2.5:7b"
            save_config(self.cfg)
            self._set_status(self._mode_summary())
            loc_msg.configure(text="Local AI mode enabled.", text_color=SUCCESS)

        def pull_model() -> None:
            m = loc_model.get().strip() or "qwen2.5:7b"
            subprocess.Popen(["cmd", "/c", "start", "powershell", "-NoExit", "-Command", f"ollama pull {m}"])
            loc_msg.configure(text=f"Pulling {m} in a PowerShell window...", text_color="#93C5FD")

        ctk.CTkButton(btn_row, text="Save & Use Local AI", height=38, corner_radius=10, fg_color=SUCCESS, hover_color="#059669", font=("Segoe UI", 12, "bold"), command=save_local).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btn_row, text="1-Click Pull Model", height=38, corner_radius=10, fg_color="#1E293B", hover_color="#293548", border_width=1, border_color=BORDER_SUBTLE, command=pull_model).pack(side="left")
        loc_msg.pack(anchor="w", pady=(8, 0))

        # PAGE 4: Live UI Inspector
        p_ins = ctk.CTkFrame(content, fg_color="transparent")
        pages["inspector"] = p_ins
        top_ins = ctk.CTkFrame(p_ins, fg_color="transparent")
        top_ins.pack(fill="x")
        ctk.CTkLabel(top_ins, text="Live UI Inspector", font=("Segoe UI", 22, "bold"), text_color=TEXT_PRIMARY).pack(side="left")

        ins_box = ctk.CTkTextbox(p_ins, fg_color=BG_CARD, border_width=1, border_color=BORDER_SUBTLE, corner_radius=12, font=("Consolas", 11))
        ins_box.pack(fill="both", expand=True, pady=(12, 0))

        def refresh_ui_tree() -> None:
            try:
                data = httpx.get(f"{SERVER_URL}/ui/tree", params={"interactive": True}, timeout=5.0).json()
                hdr = f"Window: {data.get('window', '')}  |  Elements: {data.get('count', 0)}  |  {data.get('elapsed_ms', 0)} ms\n"
                hdr += "-" * 64 + "\n"
                txt = hdr + (data.get("text_map") or data.get("error") or "(no elements)")
            except Exception as exc:
                txt = f"Error inspecting UI tree: {exc}"
            ins_box.delete("1.0", "end")
            ins_box.insert("1.0", txt)

        ctk.CTkButton(top_ins, text="Refresh Active Window", height=34, corner_radius=10, fg_color=ACCENT, hover_color=ACCENT_HOVER, command=refresh_ui_tree).pack(side="right")

        show_page(initial_page if initial_page in pages else "accounts")

    def quit_app(self) -> None:
        self.agent_stop.set()
        air_hid_server.PAUSED = True
        try:
            self.tray.stop()
        except Exception:
            pass
        self.root.destroy()
        sys.exit(0)

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    AirMouseApp().run()
