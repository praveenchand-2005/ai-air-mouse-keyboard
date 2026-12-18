import os
from typing import Any, Dict, List, Optional

import httpx

try:
    from mcp.server.mcpserver import MCPServer  # mcp >= 2.x
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer  # mcp 1.x

AIR_HID_URL = os.environ.get("AIR_HID_URL", "http://127.0.0.1:8765").rstrip("/")
mcp = MCPServer("ai-air-mouse-keyboard")


def _get(path: str, params: Optional[dict] = None) -> dict:
    with httpx.Client(timeout=15.0) as client:
        resp = client.get(f"{AIR_HID_URL}{path}", params=params)
        resp.raise_for_status()
        return resp.json()


def _post(path: str, payload: Optional[dict] = None) -> dict:
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(f"{AIR_HID_URL}{path}", json=payload)
        if resp.status_code == 423:
            raise RuntimeError(resp.json().get("detail", "Air HID is paused"))
        resp.raise_for_status()
        return resp.json()


@mcp.tool()
def air_list_windows() -> dict:
    """List open visible Windows application windows and their titles/bounds."""
    return _get("/ui/windows")


@mcp.tool()
def air_inspect_ui(title: Optional[str] = None, interactive: bool = True, max_elements: int = 150) -> str:
    """Inspect the active (or named) window using Windows UI Automation (instant, zero screenshots).
    Returns a compact numbered element map like: [e1] Button "Submit"
    """
    data = _get("/ui/tree", params={"title": title, "interactive": interactive, "max_elements": max_elements})
    header = (
        f"window={data.get('window', '')!r} "
        f"count={data.get('count', 0)} "
        f"elapsed_ms={data.get('elapsed_ms', 0)} "
        f"hash={data.get('tree_hash', '')}"
    )
    return header + "\n" + (data.get("text_map") or "(no UI elements found)")


@mcp.tool()
def air_focus_window(title: str) -> dict:
    """Bring an open window matching `title` to the foreground."""
    return _post("/ui/focus", {"title": title})


@mcp.tool()
def air_click_element(element_id: str) -> dict:
    """Click a UI element by its ID from air_inspect_ui (uses native Invoke/Select/Toggle before moving mouse)."""
    return _post("/ui/click", {"id": element_id})


@mcp.tool()
def air_type_element(element_id: str, text: str, submit: bool = False, interval: float = 0.015) -> dict:
    """Set text inside a UI input element by ID (uses ValuePattern first, keyboard fallback) and optionally press Enter."""
    return _post("/ui/type", {"id": element_id, "text": text, "submit": submit, "interval": interval})


@mcp.tool()
def air_wait_element(name: str, timeout: float = 4.0, role: Optional[str] = None) -> dict:
    """Wait until a UI element matching `name` appears in the active window."""
    return _post("/ui/wait", {"name": name, "timeout": timeout, "role": role})


@mcp.tool()
def air_mouse_move(x: int, y: int, duration: float = 0.25) -> dict:
    """Smoothly move the mouse cursor to (x, y) on the screen."""
    return _post("/mouse/move", {"x": x, "y": y, "duration": duration})


@mcp.tool()
def air_mouse_click(
    x: Optional[int] = None,
    y: Optional[int] = None,
    button: str = "left",
    clicks: int = 1,
) -> dict:
    """Click the mouse (left, right, or middle) optionally moving to (x, y) first."""
    return _post("/mouse/click", {"x": x, "y": y, "button": button, "clicks": clicks})


@mcp.tool()
def air_mouse_drag(
    from_x: int,
    from_y: int,
    to_x: int,
    to_y: int,
    button: str = "left",
    duration: float = 0.35,
) -> dict:
    """Drag the mouse smoothly from (from_x, from_y) to (to_x, to_y)."""
    return _post(
        "/mouse/drag",
        {
            "from_x": from_x,
            "from_y": from_y,
            "to_x": to_x,
            "to_y": to_y,
            "button": button,
            "duration": duration,
        },
    )


@mcp.tool()
def air_mouse_draw_path(
    points: List[List[int]],
    button: str = "left",
    duration: Optional[float] = None,
    smooth: bool = True,
    hz: int = 120,
    step_delay: float = 0.008,
) -> dict:
    """Hold mouse button down and trace a smooth 120Hz minimum-jerk freehand path through [[x, y], ...] waypoints."""
    payload = {"points": points, "button": button, "smooth": smooth, "hz": hz, "step_delay": step_delay}
    if duration is not None:
        payload["duration"] = duration
    return _post("/mouse/path", payload)


@mcp.tool()
def air_mouse_scroll(dx: int = 0, dy: int = 0, x: Optional[int] = None, y: Optional[int] = None) -> dict:
    """Scroll the mouse wheel (dy > 0 up, dy < 0 down), optionally moving to (x, y) first."""
    return _post("/mouse/scroll", {"dx": dx, "dy": dy, "x": x, "y": y})


@mcp.tool()
def air_keyboard_type(text: str, interval: float = 0.02) -> dict:
    """Type text like a human with a small delay between characters."""
    return _post("/keyboard/type", {"text": text, "interval": interval})


@mcp.tool()
def air_keyboard_hotkey(keys: List[str]) -> dict:
    """Press a keyboard shortcut combo such as ['ctrl', 'c'] or ['alt', 'tab']."""
    return _post("/keyboard/hotkey", {"keys": keys})


@mcp.tool()
def air_pause() -> dict:
    """Pause AI mouse and keyboard control (same as pressing F12)."""
    return _post("/pause")


@mcp.tool()
def air_resume() -> dict:
    """Resume AI mouse and keyboard control."""
    return _post("/resume")


@mcp.tool()
def air_run_sequence(actions: List[Dict[str, Any]], return_ui: bool = True, interactive: bool = True) -> str:
    """Execute a continuous batch of UI/mouse/keyboard actions in ONE call and optionally return the updated UI tree (zero screenshots).

    Supported actions:
    - ui_click: {"action":"ui_click","id":"e12"}
    - ui_type: {"action":"ui_type","id":"e14","text":"hello","submit":true}
    - ui_focus: {"action":"ui_focus","title":"Notepad"}
    - ui_wait: {"action":"ui_wait","name":"Save","timeout":3.0}
    - move / click / drag / path / scroll / type / hotkey / wait / wait_for_change
    """
    data = _post("/actions/batch", {"actions": actions, "return_ui": return_ui, "interactive": interactive})
    header = f"Batch ok={data['ok']} ({data['completed']}/{data['total']} actions)"
    if return_ui and "ui" in data:
        ui = data["ui"]
        return (
            f"{header} | window={ui.get('window', '')!r} "
            f"count={ui.get('count', 0)} elapsed_ms={ui.get('elapsed_ms', 0)}\n"
            + (ui.get("text_map") or "(no UI elements found)")
        )
    return header




@mcp.tool()
def air_do_task(goal: str, max_steps: int = 25) -> dict:
    """PREFERRED: Hand an entire multi-step desktop task to AI-Air-Mouse in ONE call.
    Runs the continuous Windows UI Automation loop locally without bouncing back to chat
    or writing Python scripts. Only returns when the task finishes or F12 pauses it.
    """
    with httpx.Client(timeout=180.0) as client:
        resp = client.post(f"{AIR_HID_URL}/agent/run", json={"goal": goal, "max_steps": max_steps})
        if resp.status_code == 423:
            raise RuntimeError(resp.json().get("detail", "Air HID is paused"))
        if resp.status_code >= 400:
            raise RuntimeError(resp.text)
        return resp.json()


if __name__ == "__main__":
    mcp.run(transport="stdio")
