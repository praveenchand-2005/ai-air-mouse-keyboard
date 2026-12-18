import base64
import os
from typing import Any, Dict, List, Optional

import httpx

try:
    from mcp.server.mcpserver import Image, MCPServer  # mcp >= 2.x
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer, Image  # mcp 1.x

AIR_HID_URL = os.environ.get("AIR_HID_URL", "http://127.0.0.1:8765").rstrip("/")
mcp = MCPServer("ai-air-mouse-keyboard")


def _post(path: str, payload: Optional[dict] = None) -> dict:
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(f"{AIR_HID_URL}{path}", json=payload)
        if resp.status_code == 423:
            raise RuntimeError(resp.json().get("detail", "Air HID is paused"))
        resp.raise_for_status()
        return resp.json()


@mcp.tool()
def air_screen(max_width: int = 1280, quality: int = 75):
    """Capture the live desktop screen along with resolution, cursor position, and active window title."""
    with httpx.Client(timeout=15.0) as client:
        resp = client.get(f"{AIR_HID_URL}/screen", params={"max_width": max_width, "quality": quality})
        resp.raise_for_status()
        data = resp.json()

    jpeg_bytes = base64.b64decode(data["screenshot_jpeg_b64"])
    meta = (
        f"screen={data['screen_width']}x{data['screen_height']} "
        f"image={data['image_width']}x{data['image_height']} "
        f"cursor=({data['cursor']['x']},{data['cursor']['y']}) "
        f"paused={data['paused']} "
        f"active_window={data['active_window']!r}"
    )
    return [meta, Image(data=jpeg_bytes, format="jpeg")]


@mcp.tool()
def air_mouse_move(x: int, y: int, duration: float = 0.25) -> dict:
    """Smoothly move the mouse cursor to (x, y) on the live screen."""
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
    """Hold mouse button down and trace a smooth 120Hz minimum-jerk freehand path through [[x, y], ...] waypoints (Catmull-Rom spline when smooth=True, crisp corners when smooth=False)."""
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
def air_run_sequence(actions: List[Dict[str, Any]], return_screen: bool = True, max_width: int = 1280, quality: int = 70):
    """Execute a continuous multi-step sequence of mouse/keyboard/wait actions in ONE call (eliminates per-click AI thinking pauses) and optionally return the updated screenshot.

    Each item in `actions` is a dict with `"action"` set to one of:
    - `move`: `{"action":"move","x":500,"y":300,"duration":0.2}`
    - `click`: `{"action":"click","x":500,"y":300,"button":"left","clicks":1}`
    - `drag`: `{"action":"drag","from_x":100,"from_y":100,"to_x":400,"to_y":400,"duration":0.3}`
    - `path`: `{"action":"path","points":[[100,100],[200,150],[300,100]],"smooth":true,"duration":0.4}`
    - `scroll`: `{"action":"scroll","dy":-4,"x":500,"y":400}`
    - `type`: `{"action":"type","text":"hello","interval":0.015}`
    - `hotkey`: `{"action":"hotkey","keys":["ctrl","enter"]}`
    - `wait`: `{"action":"wait","seconds":0.8}`
    - `wait_for_change`: `{"action":"wait_for_change","timeout":4.0}` (waits locally at 15Hz until screen changes)
    """
    data = _post(
        "/actions/batch",
        {"actions": actions, "return_screen": return_screen, "max_width": max_width, "quality": quality},
    )
    if return_screen and "screen" in data:
        sc = data["screen"]
        jpeg_bytes = base64.b64decode(sc["screenshot_jpeg_b64"])
        meta = (
            f"Batch ok={data['ok']} ({data['completed']}/{data['total']} actions) | "
            f"Screen: {sc['screen_width']}x{sc['screen_height']} | "
            f"Image: {sc['image_width']}x{sc['image_height']} | "
            f"Cursor: ({sc['cursor']['x']}, {sc['cursor']['y']}) | "
            f"Window: {sc['active_window']}"
        )
        return [meta, Image(data=jpeg_bytes, format="jpeg")]
    return data


if __name__ == "__main__":
    mcp.run(transport="stdio")
