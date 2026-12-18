import asyncio
import os
import re
import subprocess
import threading
import time

import httpx
import mss
import pytesseract
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image, ImageDraw, ImageOps
from pynput import mouse as pynput_mouse


def draw_cursor(im: Image.Image, x: int, y: int, scale_x: float, scale_y: float):
    cx, cy = int(x * scale_x), int(y * scale_y)
    draw = ImageDraw.Draw(im)
    poly = [
        (cx, cy), (cx, cy + 16), (cx + 4, cy + 12),
        (cx + 8, cy + 19), (cx + 11, cy + 17), (cx + 7, cy + 10), (cx + 12, cy + 10),
    ]
    draw.polygon(poly, fill=(56, 189, 248), outline=(15, 23, 42))


def ocr_data(im: Image.Image, invert=False):
    gray = im.convert("L")
    if invert:
        gray = ImageOps.invert(gray)
    gray = ImageOps.autocontrast(gray, cutoff=2)
    return pytesseract.image_to_data(gray, output_type=pytesseract.Output.DICT)


def find_text_center(im: Image.Image, needles, invert=False, y_min=0, y_max=720, exact=False):
    if isinstance(needles, str):
        needles = [needles]
    data = ocr_data(im, invert=invert)
    for needle in needles:
        nl = needle.lower()
        for i, t in enumerate(data["text"]):
            tl = t.strip().lower()
            if not tl:
                continue
            hit = (tl == nl) if exact else (nl in tl)
            if hit:
                y = data["top"][i] + data["height"][i] // 2
                if y_min <= y <= y_max:
                    x = data["left"][i] + data["width"][i] // 2
                    return (x, y, t)
    return None


def read_monkeytype_words(im: Image.Image) -> str:
    crop = im.crop((80, 365, 1200, 535)).convert("L")
    inv = ImageOps.autocontrast(ImageOps.invert(crop), cutoff=2)
    bw = inv.point(lambda p: 0 if p < 170 else 255)
    raw = pytesseract.image_to_string(bw, config="--psm 6")
    words = re.findall(r"[a-z]+", raw.lower())
    return " ".join(words)


async def main():
    env = os.environ.copy()
    env["DISPLAY"] = ":2"
    os.environ["DISPLAY"] = ":2"
    os.system("rm -rf /tmp/chrome_typing_profile")

    srv = subprocess.Popen(
        ["/tmp/air_hid_venv/bin/python", "/tmp/air_hid_test/air_hid_server.py"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    chrome = subprocess.Popen([
        "/usr/bin/google-chrome",
        "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
        "--no-first-run", "--no-default-browser-check",
        "--user-data-dir=/tmp/chrome_typing_profile",
        "--window-position=0,0", "--window-size=1280,720",
        "https://duckduckgo.com",
    ], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    stop_rec = threading.Event()
    frames = []
    mouse_reader = pynput_mouse.Controller()

    def recorder():
        mss_cls = getattr(mss, "MSS", mss.mss)
        with mss_cls() as sct:
            mon = sct.monitors[1]
            while not stop_rec.is_set():
                t0 = time.monotonic()
                raw = sct.grab(mon)
                im = Image.frombytes("RGB", raw.size, raw.rgb)
                mx, my = mouse_reader.position
                im_small = im.resize((800, 450), Image.LANCZOS)
                draw_cursor(im_small, mx, my, 800 / 1280, 450 / 720)
                frames.append(im_small.convert("P", palette=Image.ADAPTIVE, colors=96))
                dt = time.monotonic() - t0
                time.sleep(max(0.02, 0.14 - dt))

    def grab_screen():
        mss_cls = getattr(mss, "MSS", mss.mss)
        with mss_cls() as sct:
            raw = sct.grab(sct.monitors[1])
            return Image.frombytes("RGB", raw.size, raw.rgb)

    try:
        for _ in range(25):
            try:
                if httpx.get("http://127.0.0.1:8765/health", timeout=1).status_code == 200:
                    break
            except Exception:
                time.sleep(0.2)
        time.sleep(3.0)

        wids = subprocess.check_output(
            ["xdotool", "search", "--class", "google-chrome"], env=env, stderr=subprocess.DEVNULL
        ).decode().strip().splitlines()
        if wids:
            subprocess.run(["xdotool", "windowactivate", "--sync", wids[-1]], env=env, check=False)
            subprocess.run(["xdotool", "windowmove", wids[-1], "0", "0"], env=env, check=False)
            subprocess.run(["xdotool", "windowsize", wids[-1], "1280", "720"], env=env, check=False)
        time.sleep(0.5)

        rec_thread = threading.Thread(target=recorder, daemon=True)
        rec_thread.start()
        time.sleep(0.4)

        params = StdioServerParameters(
            command="/tmp/air_hid_venv/bin/python",
            args=["/tmp/air_hid_test/air_hid_mcp.py"],
            env=env,
        )

        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                # 1. Click Chrome's address bar and search "type speed tester monkeytype"
                await session.call_tool("air_mouse_click", {"x": 380, "y": 58, "button": "left", "clicks": 1})
                await session.call_tool("air_keyboard_hotkey", {"keys": ["ctrl", "a"]})
                await session.call_tool("air_keyboard_type", {"text": "https://duckduckgo.com/?q=type+speed+tester+monkeytype", "interval": 0.015})
                await session.call_tool("air_keyboard_hotkey", {"keys": ["enter"]})
                time.sleep(3.0)

                # 2. Click Monkeytype from live search results
                im = grab_screen()
                mt_pos = find_text_center(im, ["monkeytype"], invert=False, y_min=260, y_max=600)
                print("Search result hit:", mt_pos)
                assert mt_pos, "Could not find Monkeytype in search results"
                await session.call_tool("air_mouse_click", {"x": mt_pos[0], "y": mt_pos[1], "button": "left", "clicks": 1})
                time.sleep(3.5)

                # 3. Dynamically dismiss both EU Consent (left) & Cookie (right) modals by clicking bottom-most button
                def find_bottom_btn(im, words, invert=False, x_min=0, x_max=1280, y_min=480, y_max=715):
                    data = ocr_data(im, invert=invert)
                    hits = []
                    for i, t in enumerate(data["text"]):
                        tl = t.strip().lower()
                        if any(w in tl for w in words):
                            x = data["left"][i] + data["width"][i] // 2
                            y = data["top"][i] + data["height"][i] // 2
                            if x_min <= x <= x_max and y_min <= y <= y_max:
                                hits.append((x, y, t))
                    return max(hits, key=lambda h: h[1]) if hits else None

                for attempt in range(4):
                    im = grab_screen()
                    btn_r = find_bottom_btn(im, ["reject", "accept"], invert=True, x_min=720, x_max=1260, y_min=480, y_max=710)
                    btn_l = find_bottom_btn(im, ["consent"], invert=False, x_min=200, x_max=750, y_min=520, y_max=710)
                    target = btn_r or btn_l
                    if target:
                        print(f"Dismissing popup #{attempt+1}: {target}")
                        await session.call_tool("air_mouse_click", {"x": target[0], "y": target[1], "button": "left", "clicks": 1})
                        time.sleep(0.9)
                    else:
                        break

                # Close secondary "How your data is used" banner if present
                im = grab_screen()
                if find_text_center(im, ["used"], invert=False, y_min=320, y_max=440):
                    await session.call_tool("air_mouse_click", {"x": 456, "y": 374, "button": "left", "clicks": 1})
                    time.sleep(0.5)

                # 4. Switch Monkeytype to 10-word test via Esc command palette so we capture the official WPM & Accuracy screen
                await session.call_tool("air_keyboard_hotkey", {"keys": ["esc"]})
                time.sleep(0.35)
                await session.call_tool("air_keyboard_type", {"text": "words 10", "interval": 0.025})
                time.sleep(0.25)
                await session.call_tool("air_keyboard_hotkey", {"keys": ["enter"]})
                time.sleep(0.5)

                # Focus typing area
                await session.call_tool("air_mouse_click", {"x": 640, "y": 410, "button": "left", "clicks": 1})
                time.sleep(0.4)

                # 5. Read live Monkeytype words via OCR and type them!
                im = grab_screen()
                prompt_words = read_monkeytype_words(im)
                print("OCR READ WORDS:", repr(prompt_words))
                assert len(prompt_words.split()) >= 5, f"OCR words too short: {prompt_words!r}"

                t_start = time.monotonic()
                await session.call_tool("air_keyboard_type", {"text": prompt_words, "interval": 0.018})
                elapsed = time.monotonic() - t_start
                print(f"Typed {len(prompt_words)} chars in {elapsed:.2f}s")
                time.sleep(2.2)

                # 6. Capture final Monkeytype WPM & Accuracy score via OCR
                im_final = grab_screen()
                inv_final = ImageOps.autocontrast(ImageOps.invert(im_final.crop((60, 180, 1220, 640)).convert("L")), cutoff=2)
                score_text = pytesseract.image_to_string(inv_final, config="--psm 6")
                print("=== FINAL MONKEYTYPE SCORE OCR ===")
                print(score_text)

        stop_rec.set()
        rec_thread.join(timeout=4)

        out_gif = "/tmp/air_hid_test/chrome_typing_speed_proof.gif"
        durations = [140] * len(frames)
        durations[-1] = 2800
        frames[0].save(
            out_gif,
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=0,
            optimize=True,
        )
        print(f"SAVED CHROME TYPING PROOF GIF: {out_gif} | frames={len(frames)} | size={os.path.getsize(out_gif)} bytes")
    finally:
        stop_rec.set()
        chrome.terminate()
        srv.terminate()
        for p in (chrome, srv):
            try:
                p.wait(timeout=4)
            except Exception:
                p.kill()


asyncio.run(main())
