"""
AI Air Mouse & Keyboard — Windows UI Automation Engine (v2.0.0)

Replaces slow screenshot capture with native OS Accessibility Tree perception:
  - Uses Windows IUIAutomation (COM) in thread-safe mode
  - Returns compact numbered element maps: [e1] Button "Submit"
  - Executes Invoke / Select / Toggle / ValuePattern directly without fighting your cursor
  - Computes UI tree diffs (SHA-1) for zero-screenshot wait_for_change
"""

from __future__ import annotations

import hashlib
import platform
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

IS_WINDOWS = platform.system() == "Windows"

auto = None
if IS_WINDOWS:
    try:
        import uiautomation as auto  # type: ignore
    except Exception:
        auto = None

INTERACTIVE_TYPES = {
    "ButtonControl",
    "EditControl",
    "DocumentControl",
    "HyperlinkControl",
    "MenuItemControl",
    "TabItemControl",
    "CheckBoxControl",
    "RadioButtonControl",
    "ComboBoxControl",
    "ListItemControl",
    "TreeItemControl",
    "SliderControl",
    "SplitButtonControl",
    "SpinnerControl",
}


@dataclass
class CachedElement:
    element_id: str
    role: str
    name: str
    automation_id: str
    value: str
    rect: Dict[str, int]
    center: Dict[str, int]
    enabled: bool
    control: Any


class WindowsUIAutomation:
    def __init__(self, max_elements: int = 150, max_depth: int = 8) -> None:
        self.max_elements = max_elements
        self.max_depth = max_depth
        self._lock = threading.Lock()
        self._cache: Dict[str, CachedElement] = {}
        self._window_title = ""

    def _require_uia(self) -> None:
        if not IS_WINDOWS:
            raise RuntimeError("Windows UI Automation is only available on Windows.")
        if auto is None:
            raise RuntimeError("uiautomation is not installed. Run: pip install uiautomation comtypes")

    def _read_value(self, ctrl: Any) -> str:
        try:
            vp = ctrl.GetValuePattern()
            if vp and vp.Value:
                val = str(vp.Value).strip().replace("\n", " ")
                return val[:120]
        except Exception:
            pass
        return ""

    def list_windows(self) -> Dict[str, Any]:
        self._require_uia()
        windows: List[Dict[str, Any]] = []
        with auto.UIAutomationInitializerInThread():
            root = auto.GetRootControl()
            for win in root.GetChildren():
                try:
                    name = (win.Name or "").strip()
                    if not name or win.IsOffscreen:
                        continue
                    r = win.BoundingRectangle
                    w = r.right - r.left
                    h = r.bottom - r.top
                    if w <= 0 or h <= 0:
                        continue
                    windows.append({
                        "title": name,
                        "class_name": (win.ClassName or "").strip(),
                        "rect": {"x": r.left, "y": r.top, "w": w, "h": h},
                    })
                except Exception:
                    continue
        return {"ok": True, "count": len(windows), "windows": windows}

    def _resolve_window(self, title: Optional[str] = None):
        if title:
            win = auto.WindowControl(searchDepth=1, SubName=title)
            if win.Exists(0.5):
                return win
        return auto.GetForegroundControl()

    def inspect(
        self,
        title: Optional[str] = None,
        interactive_only: bool = True,
        max_elements: Optional[int] = None,
        max_depth: Optional[int] = None,
    ) -> Dict[str, Any]:
        self._require_uia()
        limit = max(10, min(500, int(max_elements or self.max_elements)))
        depth_limit = max(1, min(20, int(max_depth or self.max_depth)))
        t0 = time.perf_counter()

        elements: List[Dict[str, Any]] = []
        lines: List[str] = []
        new_cache: Dict[str, CachedElement] = {}

        with auto.UIAutomationInitializerInThread():
            win = self._resolve_window(title)
            if not win:
                return {
                    "ok": True,
                    "window": "",
                    "count": 0,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "tree_hash": "",
                    "elements": [],
                    "text_map": "",
                }

            win_name = (win.Name or "").strip()
            stack = [(win, 0)]
            idx = 1

            while stack and idx <= limit:
                ctrl, depth = stack.pop(0)
                if depth > depth_limit:
                    continue

                try:
                    ctype = ctrl.ControlTypeName or ""
                    name = (ctrl.Name or "").strip()
                    auto_id = (ctrl.AutomationId or "").strip()
                    offscreen = bool(ctrl.IsOffscreen)
                    rect_obj = ctrl.BoundingRectangle
                    w = rect_obj.right - rect_obj.left
                    h = rect_obj.bottom - rect_obj.top
                except Exception:
                    continue

                if not offscreen and w > 0 and h > 0:
                    is_interactive = ctype in INTERACTIVE_TYPES
                    if is_interactive or (not interactive_only and name):
                        eid = f"e{idx}"
                        idx += 1
                        role = ctype.replace("Control", "")
                        rect = {"x": rect_obj.left, "y": rect_obj.top, "w": w, "h": h}
                        center = {"x": rect_obj.left + w // 2, "y": rect_obj.top + h // 2}
                        val = self._read_value(ctrl) if role in ("Edit", "ComboBox", "Document") else ""
                        enabled = True
                        try:
                            enabled = bool(ctrl.IsEnabled)
                        except Exception:
                            pass

                        new_cache[eid] = CachedElement(
                            element_id=eid,
                            role=role,
                            name=name,
                            automation_id=auto_id,
                            value=val,
                            rect=rect,
                            center=center,
                            enabled=enabled,
                            control=ctrl,
                        )
                        elements.append({
                            "id": eid,
                            "role": role,
                            "name": name,
                            "automation_id": auto_id,
                            "value": val,
                            "rect": rect,
                            "center": center,
                            "enabled": enabled,
                        })
                        label = f"[{eid}] {role}"
                        if name:
                            label += f' "{name}"'
                        if val:
                            label += f' value="{val}"'
                        if not enabled:
                            label += " [disabled]"
                        lines.append(label)

                if depth < depth_limit:
                    try:
                        for child in ctrl.GetChildren():
                            stack.append((child, depth + 1))
                    except Exception:
                        pass

        text_map = "\n".join(lines)
        tree_hash = hashlib.sha1(f"{win_name}\n{text_map}".encode("utf-8", errors="ignore")).hexdigest()[:16]

        with self._lock:
            self._cache = new_cache
            self._window_title = win_name

        return {
            "ok": True,
            "window": win_name,
            "count": len(elements),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            "tree_hash": tree_hash,
            "elements": elements,
            "text_map": text_map,
        }

    def focus_window(self, title: str) -> Dict[str, Any]:
        self._require_uia()
        with auto.UIAutomationInitializerInThread():
            win = auto.WindowControl(searchDepth=1, SubName=title)
            if not win.Exists(1.0):
                return {"ok": False, "error": f"Window not found: {title}"}
            try:
                win.SetActive()
            except Exception:
                win.SetFocus()
            return {"ok": True, "window": (win.Name or "").strip()}

    def _get(self, element_id: str) -> CachedElement:
        with self._lock:
            item = self._cache.get(element_id)
        if not item:
            raise KeyError(f"Unknown or stale element_id '{element_id}'. Call /ui/tree first.")
        return item

    def invoke(self, element_id: str) -> Dict[str, Any]:
        self._require_uia()
        item = self._get(element_id)
        with auto.UIAutomationInitializerInThread():
            ctrl = item.control
            for getter_name, method in (
                ("GetInvokePattern", "Invoke"),
                ("GetSelectionItemPattern", "Select"),
                ("GetTogglePattern", "Toggle"),
            ):
                getter = getattr(ctrl, getter_name, None)
                if getter:
                    try:
                        pattern = getter()
                        if pattern:
                            getattr(pattern, method)()
                            return {"ok": True, "mode": method, "id": element_id, "center": item.center}
                    except Exception:
                        pass
            return {"ok": True, "mode": "coords", "id": element_id, "center": item.center}

    def set_text(self, element_id: str, text: str) -> Dict[str, Any]:
        self._require_uia()
        item = self._get(element_id)
        with auto.UIAutomationInitializerInThread():
            ctrl = item.control
            getter = getattr(ctrl, "GetValuePattern", None)
            if getter:
                try:
                    pattern = getter()
                    if pattern:
                        pattern.SetValue(text)
                        return {"ok": True, "mode": "ValuePattern", "id": element_id, "center": item.center}
                except Exception:
                    pass
            try:
                ctrl.SetFocus()
            except Exception:
                pass
            return {"ok": True, "mode": "focus_and_type", "id": element_id, "center": item.center}

    def wait_for_change(self, timeout: float = 4.0, poll_interval: float = 0.12) -> bool:
        """Poll the UI Automation tree hash until the active window or controls change (zero screenshots)."""
        if not IS_WINDOWS or auto is None:
            time.sleep(min(0.4, max(0.05, timeout)))
            return False
        base_hash = self.inspect(interactive_only=True).get("tree_hash", "")
        deadline = time.perf_counter() + max(0.2, min(15.0, timeout))
        step = max(0.08, min(0.5, poll_interval))
        while time.perf_counter() < deadline:
            time.sleep(step)
            cur_hash = self.inspect(interactive_only=True).get("tree_hash", "")
            if cur_hash != base_hash:
                return True
        return False

    def wait_for_element(
        self,
        name: str,
        timeout: float = 4.0,
        role: Optional[str] = None,
        poll_interval: float = 0.15,
    ) -> Dict[str, Any]:
        self._require_uia()
        target = name.lower().strip()
        role_filter = role.lower().strip() if role else None
        deadline = time.perf_counter() + max(0.2, min(15.0, timeout))
        while time.perf_counter() < deadline:
            tree = self.inspect(interactive_only=False)
            for el in tree["elements"]:
                if role_filter and el["role"].lower() != role_filter:
                    continue
                if target in el["name"].lower():
                    return {"ok": True, "found": True, "element": el, "window": tree["window"]}
            time.sleep(max(0.08, poll_interval))
        return {"ok": True, "found": False, "query": name}


uia = WindowsUIAutomation()
