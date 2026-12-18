import ctypes
import math
import platform
import random
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from pynput import keyboard as pynput_kb
from pynput import mouse as pynput_mouse

from air_uia import uia

# Ensure 1:1 physical pixel coordinates under Windows DPI scaling
if platform.system() == "Windows":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

app = FastAPI(title="AI Air Mouse & Keyboard — Windows UI Automation")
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


def _min_jerk(t: float) -> float:
    """Minimum-jerk ease-in-out (human bell-shaped velocity curve)."""
    t = max(0.0, min(1.0, t))
    return t * t * t * (10.0 + t * (-15.0 + 6.0 * t))


def _sleep_until(target: float) -> None:
    """Jitter-free monotonic pacing using coarse sleep + short perf_counter spin."""
    remaining = target - time.perf_counter()
    if remaining > 0.0025:
        time.sleep(remaining - 0.0015)
    while time.perf_counter() < target:
        pass


def _catmull_rom_segment(p0, p1, p2, p3, samples: int = 16, alpha: float = 0.5):
    def tj(ti: float, pa, pb) -> float:
        d = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
        return ti + max(d, 1e-4) ** alpha

    t0 = 0.0
    t1 = tj(t0, p0, p1)
    t2 = tj(t1, p1, p2)
    t3 = tj(t2, p2, p3)
    out = []
    for i in range(samples):
        t = t1 + (t2 - t1) * (i / samples)
        a1x = (t1 - t) / (t1 - t0) * p0[0] + (t - t0) / (t1 - t0) * p1[0]
        a1y = (t1 - t) / (t1 - t0) * p0[1] + (t - t0) / (t1 - t0) * p1[1]
        a2x = (t2 - t) / (t2 - t1) * p1[0] + (t - t1) / (t2 - t1) * p2[0]
        a2y = (t2 - t) / (t2 - t1) * p1[1] + (t - t1) / (t2 - t1) * p2[1]
        a3x = (t3 - t) / (t3 - t2) * p2[0] + (t - t2) / (t3 - t2) * p3[0]
        a3y = (t3 - t) / (t3 - t2) * p2[1] + (t - t2) / (t3 - t2) * p3[1]

        b1x = (t2 - t) / (t2 - t0) * a1x + (t - t0) / (t2 - t0) * a2x
        b1y = (t2 - t) / (t2 - t0) * a1y + (t - t0) / (t2 - t0) * a2y
        b2x = (t3 - t) / (t3 - t1) * a2x + (t - t1) / (t3 - t1) * a3x
        b2y = (t3 - t) / (t3 - t1) * a2y + (t - t1) / (t3 - t1) * a3y

        cx = (t2 - t) / (t2 - t1) * b1x + (t - t1) / (t2 - t1) * b2x
        cy = (t2 - t) / (t2 - t1) * b1y + (t - t1) / (t2 - t1) * b2y
        out.append((cx, cy))
    return out


def _build_smooth_polyline(points, smooth_corners: bool = True):
    pts = [(float(p[0]), float(p[1])) for p in points]
    if len(pts) < 2:
        return pts, [0.0]
    if smooth_corners and len(pts) >= 3:
        ext = [
            (2 * pts[0][0] - pts[1][0], 2 * pts[0][1] - pts[1][1]),
            *pts,
            (2 * pts[-1][0] - pts[-2][0], 2 * pts[-1][1] - pts[-2][1]),
        ]
        dense = []
        for i in range(len(pts) - 1):
            dense.extend(_catmull_rom_segment(ext[i], ext[i + 1], ext[i + 2], ext[i + 3], samples=16))
        dense.append(pts[-1])
    else:
        dense = pts

    cum = [0.0]
    for i in range(1, len(dense)):
        cum.append(cum[-1] + math.hypot(dense[i][0] - dense[i - 1][0], dense[i][1] - dense[i - 1][1]))
    return dense, cum


def _sample_polyline(dense, cum, dist: float):
    total = cum[-1]
    if total <= 1e-6 or dist <= 0.0:
        return dense[0]
    if dist >= total:
        return dense[-1]
    lo, hi = 0, len(cum) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if cum[mid] <= dist:
            lo = mid
        else:
            hi = mid
    seg = cum[hi] - cum[lo]
    u = (dist - cum[lo]) / seg if seg > 1e-9 else 0.0
    return (
        dense[lo][0] + (dense[hi][0] - dense[lo][0]) * u,
        dense[lo][1] + (dense[hi][1] - dense[lo][1]) * u,
    )


def _smooth_move_impl(target_x: int, target_y: int, duration: float = 0.25, hz: int = 120):
    m, _ = _get_controllers()
    start_x, start_y = m.position
    dist = math.hypot(target_x - start_x, target_y - start_y)
    if dist < 1.0:
        m.position = (int(target_x), int(target_y))
        return m.position
    arc = min(22.0, dist * 0.08)
    ctrl_x = (start_x + target_x) / 2 + random.uniform(-arc, arc)
    ctrl_y = (start_y + target_y) / 2 + random.uniform(-arc, arc)
    steps = max(16, int(max(duration, 0.05) * hz))
    start_t = time.perf_counter()
    last_xy = (int(round(start_x)), int(round(start_y)))
    for i in range(1, steps + 1):
        if PAUSED:
            return m.position
        e = _min_jerk(i / steps)
        x = (1 - e) ** 2 * start_x + 2 * (1 - e) * e * ctrl_x + e ** 2 * target_x
        y = (1 - e) ** 2 * start_y + 2 * (1 - e) * e * ctrl_y + e ** 2 * target_y
        ix, iy = int(round(x)), int(round(y))
        if (ix, iy) != last_xy:
            m.position = (ix, iy)
            last_xy = (ix, iy)
        _sleep_until(start_t + duration * (i / steps))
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
    duration: Optional[float] = None
    smooth: bool = True
    hz: int = 120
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


class UIFocusReq(BaseModel):
    title: str


class UIClickReq(BaseModel):
    id: str


class UITypeReq(BaseModel):
    id: str
    text: str
    submit: bool = False
    interval: float = 0.015


class UIWaitReq(BaseModel):
    name: str
    timeout: float = 4.0
    role: Optional[str] = None


@app.get("/ui/windows")
def ui_windows():
    try:
        return uia.list_windows()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/ui/tree")
def ui_tree(
    title: Optional[str] = None,
    interactive: bool = True,
    max_elements: int = 150,
    max_depth: int = 8,
):
    try:
        return uia.inspect(
            title=title,
            interactive_only=interactive,
            max_elements=max_elements,
            max_depth=max_depth,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/ui/focus")
def ui_focus(req: UIFocusReq):
    try:
        return uia.focus_window(req.title)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/ui/click")
def ui_click(req: UIClickReq):
    require_active()
    try:
        res = uia.invoke(req.id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    if res.get("mode") == "coords":
        c = res["center"]
        def _do():
            _smooth_move_impl(int(c["x"]), int(c["y"]), 0.14)
            m, _ = _get_controllers()
            m.click(pynput_mouse.Button.left, 1)
        run_hid(_do)
    return res


@app.post("/ui/type")
def ui_type(req: UITypeReq):
    require_active()
    try:
        res = uia.set_text(req.id, req.text)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    if res.get("mode") == "focus_and_type":
        def _do():
            _, k = _get_controllers()
            for ch in req.text:
                if PAUSED:
                    break
                k.type(ch)
                if req.interval > 0:
                    time.sleep(req.interval)
        run_hid(_do)
    if req.submit:
        def _enter():
            _, k = _get_controllers()
            key_obj = resolve_key("enter")
            k.press(key_obj)
            k.release(key_obj)
        run_hid(_enter)
    return res


@app.post("/ui/wait")
def ui_wait(req: UIWaitReq):
    try:
        return uia.wait_for_element(req.name, timeout=req.timeout, role=req.role)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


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

    dense, cum = _build_smooth_polyline(req.points, smooth_corners=req.smooth)
    total_len = cum[-1]
    if req.duration is not None:
        effective_duration = max(0.08, float(req.duration))
    else:
        effective_duration = max(0.16, min(2.2, total_len / 750.0))
    hz = max(30, min(240, int(req.hz)))
    steps = max(20, int(effective_duration * hz))

    def _do():
        m, _ = _get_controllers()
        _smooth_move_impl(int(round(dense[0][0])), int(round(dense[0][1])), 0.18, hz)
        m.press(btn)
        drawn = 0
        try:
            start_t = time.perf_counter()
            last_xy = (int(round(dense[0][0])), int(round(dense[0][1])))
            for i in range(1, steps + 1):
                if PAUSED:
                    break
                frac = _min_jerk(i / steps)
                x, y = _sample_polyline(dense, cum, frac * total_len)
                ix, iy = int(round(x)), int(round(y))
                if (ix, iy) != last_xy:
                    m.position = (ix, iy)
                    last_xy = (ix, iy)
                    drawn += 1
                _sleep_until(start_t + effective_duration * (i / steps))
        finally:
            m.release(btn)
        return drawn

    drawn_pts = run_hid(_do)
    return {
        "ok": True,
        "points_drawn": drawn_pts,
        "waypoints": len(req.points),
        "smooth": req.smooth,
        "hz": hz,
        "duration": round(effective_duration, 3),
    }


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




class BatchReq(BaseModel):
    actions: List[Dict[str, Any]]
    return_ui: bool = True
    interactive: bool = True


def _wait_for_ui_change(timeout: float = 4.0) -> bool:
    """Wait locally until the Windows UI Automation tree changes (zero screenshots)."""
    return uia.wait_for_change(timeout=timeout)


def _exec_single_action(step: Dict[str, Any]):
    act = str(step.get("action", "")).lower().strip()
    m, k = _get_controllers()
    if act == "move":
        _smooth_move_impl(int(step["x"]), int(step["y"]), float(step.get("duration", 0.2)), int(step.get("hz", 120)))
    elif act == "click":
        btn = BUTTON_MAP.get(str(step.get("button", "left")).lower(), pynput_mouse.Button.left)
        if step.get("x") is not None and step.get("y") is not None:
            _smooth_move_impl(int(step["x"]), int(step["y"]), float(step.get("duration", 0.16)), int(step.get("hz", 120)))
        m.click(btn, int(step.get("clicks", 1)))
    elif act == "drag":
        btn = BUTTON_MAP.get(str(step.get("button", "left")).lower(), pynput_mouse.Button.left)
        _smooth_move_impl(int(step["from_x"]), int(step["from_y"]), 0.16)
        m.press(btn)
        try:
            _smooth_move_impl(int(step["to_x"]), int(step["to_y"]), float(step.get("duration", 0.3)))
        finally:
            m.release(btn)
    elif act == "path":
        pts = step.get("points", [])
        if len(pts) >= 2:
            btn = BUTTON_MAP.get(str(step.get("button", "left")).lower(), pynput_mouse.Button.left)
            smooth = bool(step.get("smooth", True))
            hz = max(30, min(240, int(step.get("hz", 120))))
            dense, cum = _build_smooth_polyline(pts, smooth_corners=smooth)
            total_len = cum[-1]
            dur = float(step["duration"]) if step.get("duration") is not None else max(0.14, min(2.2, total_len / 750.0))
            steps = max(20, int(dur * hz))
            _smooth_move_impl(int(round(dense[0][0])), int(round(dense[0][1])), 0.14, hz)
            m.press(btn)
            try:
                start_t = time.perf_counter()
                last_xy = (int(round(dense[0][0])), int(round(dense[0][1])))
                for i in range(1, steps + 1):
                    if PAUSED:
                        break
                    x, y = _sample_polyline(dense, cum, _min_jerk(i / steps) * total_len)
                    ix, iy = int(round(x)), int(round(y))
                    if (ix, iy) != last_xy:
                        m.position = (ix, iy)
                        last_xy = (ix, iy)
                    _sleep_until(start_t + dur * (i / steps))
            finally:
                m.release(btn)
    elif act == "scroll":
        if step.get("x") is not None and step.get("y") is not None:
            _smooth_move_impl(int(step["x"]), int(step["y"]), 0.14)
        m.scroll(int(step.get("dx", 0)), int(step.get("dy", 0)))
    elif act == "type":
        text = str(step.get("text", ""))
        interval = float(step.get("interval", 0.015))
        for ch in text:
            if PAUSED:
                break
            k.type(ch)
            if interval > 0:
                time.sleep(interval)
    elif act == "hotkey":
        keys = [resolve_key(str(x)) for x in step.get("keys", [])]
        for key_obj in keys:
            k.press(key_obj)
        for key_obj in reversed(keys):
            k.release(key_obj)
    elif act == "wait":
        time.sleep(max(0.0, min(15.0, float(step.get("seconds", 0.3)))))
    elif act == "ui_click":
        res = uia.invoke(str(step["id"]))
        if res.get("mode") == "coords":
            c = res["center"]
            _smooth_move_impl(int(c["x"]), int(c["y"]), float(step.get("duration", 0.14)))
            m.click(pynput_mouse.Button.left, 1)
    elif act == "ui_type":
        text = str(step.get("text", ""))
        res = uia.set_text(str(step["id"]), text)
        if res.get("mode") == "focus_and_type":
            interval = float(step.get("interval", 0.012))
            for ch in text:
                if PAUSED:
                    break
                k.type(ch)
                if interval > 0:
                    time.sleep(interval)
        if step.get("submit"):
            key_obj = resolve_key("enter")
            k.press(key_obj)
            k.release(key_obj)
    elif act == "ui_focus":
        uia.focus_window(str(step["title"]))
    elif act == "ui_wait":
        uia.wait_for_element(str(step["name"]), timeout=float(step.get("timeout", 4.0)), role=step.get("role"))
    elif act == "wait_for_change":
        _wait_for_ui_change(float(step.get("timeout", 4.0)))
    else:
        raise ValueError(f"Unknown batch action: {act}")


@app.post("/actions/batch")
def actions_batch(req: BatchReq):
    """Execute a full sequence of mouse/keyboard/wait actions continuously with zero LLM pauses in between."""
    require_active()
    if not req.actions:
        raise HTTPException(status_code=400, detail="actions list cannot be empty")

    def _run_all():
        completed = 0
        for step in req.actions:
            if PAUSED:
                break
            _exec_single_action(step)
            completed += 1
        return completed

    done = run_hid(_run_all)
    resp: Dict[str, Any] = {"ok": True, "completed": done, "total": len(req.actions)}
    if req.return_ui:
        try:
            resp["ui"] = uia.inspect(interactive_only=req.interactive)
        except Exception as exc:
            resp["ui"] = {
                "ok": False,
                "window": get_active_window_title(),
                "count": 0,
                "elapsed_ms": 0.0,
                "text_map": "",
                "error": str(exc),
            }
    return resp




class AgentRunReq(BaseModel):
    goal: str
    max_steps: int = 25


def _load_local_config() -> Dict[str, Any]:
    import json
    from pathlib import Path
    cfg_path = Path.home() / ".ai_air_mouse" / "config.json"
    if cfg_path.exists():
        try:
            return json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


@app.post("/agent/run")
def agent_run(req: AgentRunReq):
    """Run a full autonomous UI Automation task loop locally (zero chat round-trips, zero screenshots)."""
    import httpx
    import air_live_agent

    require_active()
    cfg = _load_local_config()
    mode = cfg.get("mode", "local_ollama")

    if mode == "byok":
        provider = cfg.get("byok_provider", "gemini")
        model = cfg.get("byok_model", "gemini-2.5-flash")
        api_key = cfg.get("byok_api_key", "").strip()
        base_url = cfg.get("byok_base_url", "https://api.openai.com/v1").strip()
    else:
        provider = "openai"
        model = cfg.get("local_model", "qwen2.5:7b")
        api_key = "ollama"
        base_url = cfg.get("local_base_url", "http://127.0.0.1:11434/v1").strip()

    if provider == "gemini" and not api_key:
        raise HTTPException(
            status_code=400,
            detail="No Gemini API key configured yet. Open AI-Air-Mouse -> API Key (BYOK) or switch to Local AI (Ollama).",
        )

    steps_log: List[Dict[str, Any]] = []
    last_status = ""
    completed = False
    http = httpx.Client(http2=False)

    try:
        for step in range(1, max(1, min(60, req.max_steps)) + 1):
            if PAUSED:
                return {"ok": False, "status": "paused", "completed": False, "steps": steps_log}
            ui_tree = uia.inspect(interactive_only=True)
            t0 = time.perf_counter()
            if provider == "gemini":
                plan = air_live_agent.decide_gemini(http, api_key, model, req.goal, ui_tree, last_status)
            else:
                plan = air_live_agent.decide_openai_compat(http, base_url, api_key, model, req.goal, ui_tree, last_status)
            think_ms = int((time.perf_counter() - t0) * 1000)

            status = str(plan.get("status", ""))
            actions = plan.get("actions", [])
            done = bool(plan.get("done", False))
            last_status = status
            steps_log.append({
                "step": step,
                "status": status,
                "actions": len(actions),
                "uia_ms": ui_tree.get("elapsed_ms", 0),
                "llm_ms": think_ms,
            })

            if done:
                completed = True
                break
            if not actions:
                time.sleep(0.15)
                continue

            def _exec_batch():
                for act in actions:
                    if PAUSED:
                        break
                    _exec_single_action(act)

            run_hid(_exec_batch)
    except Exception as exc:
        return {"ok": False, "status": "error", "error": str(exc), "steps": steps_log}
    finally:
        http.close()

    return {
        "ok": completed,
        "status": last_status or ("completed" if completed else "max_steps_reached"),
        "completed": completed,
        "total_steps": len(steps_log),
        "steps": steps_log,
    }


if __name__ == "__main__":
    start_kill_switch()
    print("AI Air Mouse & Keyboard running on http://127.0.0.1:8765 (Press F12 to pause/resume)", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
