"""
AI Air Mouse & Keyboard — Real-Time Windows UI Automation Agent (v2.0.0)

Zero screenshots, zero image uploads, zero vision-model lag:
  1. Queries GET /ui/tree (Windows IUIAutomation Accessibility Tree) in milliseconds.
  2. Sends a compact numbered element map ([e1] Button "Submit") to a fast text model
     (Gemini Flash with thinkingBudget=0, or any local OpenAI-compatible model like Ollama qwen2.5:7b).
  3. Fires multi-step action batches into POST /actions/batch using native UIA Invoke/ValuePattern.
"""

import argparse
import json
import os
import sys
import time
from typing import Any, Dict

import httpx

SERVER_URL = os.environ.get("AIR_HID_URL", "http://127.0.0.1:8765").rstrip("/")

SYSTEM_PROMPT = """You are a fast Windows desktop control agent operating via Windows UI Automation (no screenshots).
You receive the active window title and a numbered list of interactive UI elements like:
  [e1] Button "File"
  [e2] Edit "Search" value="..."

Return ONLY valid JSON matching this exact schema (no markdown, no prose):
{
  "done": false,
  "status": "brief 3-6 word status",
  "actions": [
    {"action": "ui_type", "id": "e2", "text": "hello", "submit": true},
    {"action": "wait_for_change", "timeout": 2.5}
  ]
}

Supported actions:
- ui_click: {"action":"ui_click","id":"e1"} (preferred — native Invoke/Select/Toggle without moving mouse)
- ui_type: {"action":"ui_type","id":"e2","text":"...","submit":true}
- ui_focus: {"action":"ui_focus","title":"Chrome"}
- ui_wait: {"action":"ui_wait","name":"Save","timeout":3.0}
- hotkey: {"action":"hotkey","keys":["ctrl","l"]}
- type: {"action":"type","text":"...","interval":0.01}
- scroll: {"action":"scroll","dy":-5}
- wait: {"action":"wait","seconds":0.3}
- wait_for_change: {"action":"wait_for_change","timeout":2.5}

RULES:
1. Prefer ui_click and ui_type by element ID over coordinates.
2. Batch predictable steps into ONE actions list.
3. Only use element IDs present in the latest UI tree.
4. When the goal is completed, return {"done": true, "status": "completed", "actions": []}.
"""


def fetch_ui_tree(http: httpx.Client, interactive: bool = True) -> Dict[str, Any]:
    resp = http.get(f"{SERVER_URL}/ui/tree", params={"interactive": interactive}, timeout=10.0)
    resp.raise_for_status()
    return resp.json()


def _format_prompt(goal: str, ui_tree: Dict[str, Any], last_status: str) -> str:
    return (
        f"Goal: {goal}\n"
        f"Active Window: {ui_tree.get('window', '')}\n"
        f"Previous step: {last_status or 'starting'}\n"
        f"UI Elements ({ui_tree.get('count', 0)}):\n"
        f"{ui_tree.get('text_map') or '(empty)'}\n\n"
        "Output next JSON action batch now."
    )


def decide_gemini(
    http: httpx.Client,
    api_key: str,
    model: str,
    goal: str,
    ui_tree: Dict[str, Any],
    last_status: str,
) -> Dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": _format_prompt(goal, ui_tree, last_status)}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    resp = http.post(url, json=payload, timeout=20.0)
    resp.raise_for_status()
    text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)


def decide_openai_compat(
    http: httpx.Client,
    base_url: str,
    api_key: str,
    model: str,
    goal: str,
    ui_tree: Dict[str, Any],
    last_status: str,
) -> Dict[str, Any]:
    payload = {
        "model": model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _format_prompt(goal, ui_tree, last_status)},
        ],
    }
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    resp = http.post(f"{base_url.rstrip('/')}/chat/completions", json=payload, headers=headers, timeout=25.0)
    resp.raise_for_status()
    text = resp.json()["choices"][0]["message"]["content"]
    return json.loads(text)


def main() -> None:
    parser = argparse.ArgumentParser(description="Real-time Windows UI Automation agent (zero screenshots)")
    parser.add_argument("goal", help="What you want the AI to do on your PC")
    parser.add_argument("--provider", choices=["gemini", "openai"], default="gemini")
    parser.add_argument("--model", default=None, help="Model name (default: gemini-2.5-flash or qwen2.5:7b)")
    parser.add_argument("--max-steps", type=int, default=40)
    args = parser.parse_args()

    model = args.model or ("gemini-2.5-flash" if args.provider == "gemini" else "qwen2.5:7b")
    api_key = os.environ.get("GEMINI_API_KEY", "") if args.provider == "gemini" else os.environ.get("OPENAI_API_KEY", "local")
    base_url = os.environ.get("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")

    if args.provider == "gemini" and not api_key:
        print("ERROR: Set GEMINI_API_KEY first, e.g. $env:GEMINI_API_KEY='your_key'", file=sys.stderr)
        sys.exit(1)

    http = httpx.Client(http2=False)
    try:
        h = http.get(f"{SERVER_URL}/health", timeout=2.0).json()
        print(f"Connected to AI Air Mouse & Keyboard v2 ({h.get('os')}) | UIA Mode (Zero Screenshots) | Model: {model}")
    except Exception as exc:
        print(f"ERROR: air_hid_server.py is not running on {SERVER_URL}: {exc}", file=sys.stderr)
        sys.exit(1)

    last_status = ""
    try:
        for step in range(1, args.max_steps + 1):
            health = http.get(f"{SERVER_URL}/health", timeout=2.0).json()
            if health.get("paused"):
                print("Paused (F12) — waiting to resume...")
                time.sleep(0.4)
                continue

            ui_tree = fetch_ui_tree(http, interactive=True)
            t0 = time.perf_counter()
            if args.provider == "gemini":
                plan = decide_gemini(http, api_key, model, args.goal, ui_tree, last_status)
            else:
                plan = decide_openai_compat(http, base_url, api_key, model, args.goal, ui_tree, last_status)
            think_ms = int((time.perf_counter() - t0) * 1000)

            status = str(plan.get("status", ""))
            actions = plan.get("actions", [])
            done = bool(plan.get("done", False))
            print(f"[Step {step:02d} | uia={ui_tree.get('elapsed_ms', 0)}ms | llm={think_ms}ms] {status} ({len(actions)} actions)")
            last_status = status

            if done:
                print("Goal completed!")
                break
            if not actions:
                time.sleep(0.15)
                continue

            r = http.post(f"{SERVER_URL}/actions/batch", json={"actions": actions, "return_ui": False}, timeout=30.0)
            if r.status_code == 423:
                print("Locked/Paused (F12 or corner failsafe) — stopping.")
                break
            r.raise_for_status()
    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        http.close()


if __name__ == "__main__":
    main()
