import base64
import ctypes
import io
import platform
import random
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional

import mss
import uvicorn
from fastapi import FastAPI, HTTPException
from PIL import Image
from pydantic import BaseModel
from pynput import keyboard as pynput_kb
from pynput import mouse as pynput_mouse

# Ensure 1:1 physical pixel coordinates under Windows DPI scaling
if platform.system() == "Windows":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

app = FastAPI(title="AI Air Mouse & Keyboard")
PAUSED = False

# Single dedicated HID worker thread ensures thread-safe OS input (X11 & Windows)
# and prevents overlapping AI requests from interleaving clicks or keystrokes.
_hid_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="air-hid")
_mouse_ctrl = None
_kb_ctrl = None


def _get_controllers():
    global _mouse_ctrl, _kb_ctrl
    if _mouse_ctrl is None:
        _mouse_ctrl = pynput_mouse.Controller()
    if _kb_ctrl is None:
        _kb_ctrl = pynput_kb.Controller()
    return _mouse_ctrl, _kb_ctrl


def run_hid(fn, *args, **kwargs):
    return _hid_executor.submit(fn, *args, **kwargs).result()


BUTTON_MAP = {
    "left": pynput_mouse.Button.left,
    "right": pynput_mouse.Button.right,
    "middle": pynput_mouse.Button.middle,
}

SPECIAL_KEYS = {
    "ctrl": pynput_kb.Key.ctrl,
    "control": pynput_kb.Key.ctrl,
    "alt": pynput_kb.Key.alt,
    "shift": pynput_kb.Key.shift,
    "win": pynput_kb.Key.cmd,
    "cmd": pynput_kb.Key.cmd,
    "super": pynput_kb.Key.cmd,
    "enter": pynput_kb.Key.enter,
    "return": pynput_kb.Key.enter,
    "tab": pynput_kb.Key.tab,
    "esc": pynput_kb.Key.esc,
    "escape": pynput_kb.Key.esc,
    "backspace": pynput_kb.Key.backspace,
    "delete": pynput_kb.Key.delete,
    "space": pynput_kb.Key.space,
    "up": pynput_kb.Key.up,
    "down": pynput_kb.Key.down,
    "left": pynput_kb.Key.left,
    "right": pynput_kb.Key.right,
    "home": pynput_kb.Key.home,
    "end": pynput_kb.Key.end,
    "pageup": pynput_kb.Key.page_up,
    "pagedown": pynput_kb.Key.page_down,
}


def resolve_key(name: str):
    key = name.strip().lower()
    if key in SPECIAL_KEYS:
        return SPECIAL_KEYS[key]
    if len(name) == 1:
        return name
    if hasattr(pynput_kb.Key, key):
        return getattr(pynput_kb.Key, key)
    raise HTTPException(status_code=400, detail=f"Unknown key: {name}")


def get_active_window_title() -> str:
    if platform.system() == "Windows":
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            return buf.value
        except Exception:
            return ""
    try:
        out = subprocess.check_output(
            ["xdotool", "getactivewindow", "getwindowname"],
            stderr=subprocess.DEVNULL,
            timeout=1,
        )
        return out.decode("utf-8", errors="ignore").strip()
    except Exception:
        return ""


def start_kill_switch():
    """Press F12 anytime to pause/resume AI mouse & keyboard control."""
    def on_press(key):
        global PAUSED
        if key == pynput_kb.Key.f12:
            PAUSED = not PAUSED
            print(f"[AIR-HID] {'PAUSED' if PAUSED else 'ACTIVE'} (F12 toggled)", flush=True)

    listener = pynput_kb.Listener(on_press=on_press)
    listener.daemon = True
    listener.start()


def _cursor_pos():
    m, _ = _get_controllers()
    cx, cy = m.position
    return int(cx), int(cy)


def require_active():
    if PAUSED:
        raise HTTPException(status_code=423, detail="Paused by user (press F12 or POST /resume).")
    cx, cy = run_hid(_cursor_pos)
    if cx <= 1 and cy <= 1:
        raise HTTPException(status_code=423, detail="Corner failsafe triggered at (0,0).")


def _smooth_move_impl(target_x: int, target_y: int, duration: float = 0.25):
    m, _ = _get_controllers()
    start_x, start_y = m.position
    ctrl_x = (start_x + target_x) / 2 + random.randint(-25, 25)
    ctrl_y = (start_y + target_y) / 2 + random.randint(-25, 25)
    steps = max(12, int(duration * 60))
    for i in range(1, steps + 1):
        if PAUSED:
            return m.position
        t = i / steps
        e = 1 - (1 - t) ** 2
        x = (1 - e) ** 2 * start_x + 2 * (1 - e) * e * ctrl_x + e ** 2 * target_x
        y = (1 - e) ** 2 * start_y + 2 * (1 - e) * e * ctrl_y + e ** 2 * target_y
        m.position = (int(round(x)), int(round(y)))
        time.sleep(duration / steps)
    m.position = (int(target_x), int(target_y))
    return m.position


class MoveReq(BaseModel):
    x: int
    y: int
    duration: float = 0.25


class ClickReq(BaseModel):
    x: Optional[int] = None
    y: Optional[int] = None
    button: str = "left"
    clicks: int = 1


class DragReq(BaseModel):
    from_x: int
    from_y: int
    to_x: int
    to_y: int
    button: str = "left"
    duration: float = 0.35


class PathReq(BaseModel):
    points: List[List[int]]
    button: str = "left"
    step_delay: float = 0.008


class ScrollReq(BaseModel):
    dx: int = 0
    dy: int = 0
    x: Optional[int] = None
    y: Optional[int] = None


class TypeReq(BaseModel):
    text: str
    interval: float = 0.02


class HotkeyReq(BaseModel):
    keys: List[str]


@app.get("/health")
def health():
    cx, cy = run_hid(_cursor_pos)
    return {"ok": True, "paused": PAUSED, "os": platform.system(), "cursor": {"x": cx, "y": cy}}


@app.post("/pause")
def pause():
    global PAUSED
    PAUSED = True
    return {"ok": True, "paused": PAUSED}


@app.post("/resume")
def resume():
    global PAUSED
    PAUSED = False
    return {"ok": True, "paused": PAUSED}


@app.get("/screen")
def get_screen(max_width: int = 1280, quality: int = 75):
    mss_cls = getattr(mss, "MSS", mss.mss)
    with mss_cls() as sct:
        mon = sct.monitors[1]
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.rgb)

    orig_w, orig_h = img.size
    if orig_w > max_width:
        scale = max_width / orig_w
        img = img.resize((max_width, int(orig_h * scale)), Image.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    cx, cy = run_hid(_cursor_pos)
    return {
        "paused": PAUSED,
        "screen_width": orig_w,
        "screen_height": orig_h,
        "image_width": img.size[0],
        "image_height": img.size[1],
        "cursor": {"x": cx, "y": cy},
        "active_window": get_active_window_title(),
        "screenshot_jpeg_b64": base64.b64encode(buf.getvalue()).decode("ascii"),
    }


@app.post("/mouse/move")
def mouse_move(req: MoveReq):
    require_active()
    cx, cy = run_hid(_smooth_move_impl, req.x, req.y, req.duration)
    return {"ok": True, "cursor": {"x": int(cx), "y": int(cy)}}


@app.post("/mouse/click")
def mouse_click(req: ClickReq):
    require_active()
    btn = BUTTON_MAP.get(req.button.lower())
    if not btn:
        raise HTTPException(status_code=400, detail=f"Invalid button: {req.button}")

    def _do():
        m, _ = _get_controllers()
        if req.x is not None and req.y is not None:
            _smooth_move_impl(req.x, req.y, 0.2)
        m.click(btn, req.clicks)

    run_hid(_do)
    return {"ok": True}


@app.post("/mouse/drag")
def mouse_drag(req: DragReq):
    require_active()
    btn = BUTTON_MAP.get(req.button.lower())
    if not btn:
        raise HTTPException(status_code=400, detail=f"Invalid button: {req.button}")

    def _do():
        m, _ = _get_controllers()
        _smooth_move_impl(req.from_x, req.from_y, 0.2)
        m.press(btn)
        try:
            _smooth_move_impl(req.to_x, req.to_y, req.duration)
        finally:
            m.release(btn)

    run_hid(_do)
    return {"ok": True}




@app.post("/mouse/path")
def mouse_path(req: PathReq):
    require_active()
    if len(req.points) < 2:
        raise HTTPException(status_code=400, detail="points must have at least 2 [x, y] pairs")
    btn = BUTTON_MAP.get(req.button.lower())
    if not btn:
        raise HTTPException(status_code=400, detail=f"Invalid button: {req.button}")

    def _do():
        m, _ = _get_controllers()
        _smooth_move_impl(req.points[0][0], req.points[0][1], 0.15)
        m.press(btn)
        try:
            for x, y in req.points[1:]:
                if PAUSED:
                    break
                m.position = (int(x), int(y))
                if req.step_delay > 0:
                    time.sleep(req.step_delay)
        finally:
            m.release(btn)

    run_hid(_do)
    return {"ok": True, "points_drawn": len(req.points)}


@app.post("/mouse/scroll")
def mouse_scroll(req: ScrollReq):
    require_active()

    def _do():
        m, _ = _get_controllers()
        if req.x is not None and req.y is not None:
            _smooth_move_impl(req.x, req.y, 0.15)
        m.scroll(req.dx, req.dy)

    run_hid(_do)
    return {"ok": True}


@app.post("/keyboard/type")
def keyboard_type(req: TypeReq):
    require_active()

    def _do():
        _, kb = _get_controllers()
        for ch in req.text:
            if PAUSED:
                break
            kb.type(ch)
            if req.interval > 0:
                time.sleep(req.interval)

    run_hid(_do)
    return {"ok": True}


@app.post("/keyboard/hotkey")
def keyboard_hotkey(req: HotkeyReq):
    require_active()
    if not req.keys:
        raise HTTPException(status_code=400, detail="keys cannot be empty")
    resolved = [resolve_key(k) for k in req.keys]

    def _do():
        _, kb = _get_controllers()
        for k in resolved:
            kb.press(k)
        for k in reversed(resolved):
            kb.release(k)

    run_hid(_do)
    return {"ok": True}


if __name__ == "__main__":
    start_kill_switch()
    print("AI Air Mouse & Keyboard running on http://127.0.0.1:8765 (Press F12 to pause/resume)", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
