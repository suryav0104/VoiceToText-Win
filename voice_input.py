"""
Whisper Voice Input — Windows System Tray
Hotkey (hold or toggle) to record and transcribe via Whisper, typing the result.
Runs on startup. Lives in the system tray.
"""

import os
import time
import json
import threading
import queue
from collections import deque
from pathlib import Path

# ── Config ────────────────────────────────────────────────────────────────────
CONFIG_PATH  = Path(__file__).parent / "config.json"
DEFAULT_CFG  = {
    "hotkey_modifier": "right ctrl",  # modifier key
    "hotkey_trigger":  "'",           # trigger key
    "hotkey_mode":     "toggle",      # "hold" | "toggle"
    "model":       "base",            # tiny / base / small / medium / large
    "samplerate":  16000,
    "auto_enter":  False,             # press Enter automatically after pasting
    "notify":      False,             # show balloon notifications
}

def load_config():
    if CONFIG_PATH.exists():
        try:
            return {**DEFAULT_CFG, **json.loads(CONFIG_PATH.read_text())}
        except Exception:
            pass
    CONFIG_PATH.write_text(json.dumps(DEFAULT_CFG, indent=2))
    return DEFAULT_CFG.copy()

CFG = load_config()
# ─────────────────────────────────────────────────────────────────────────────

import tkinter as tk
import sounddevice as sd
import numpy as np
import whisper
import keyboard
import pyperclip
import pyautogui
import pystray
from PIL import Image, ImageDraw

# ── Load Whisper once at startup ──────────────────────────────────────────────
print(f"Loading Whisper '{CFG['model']}' model…", flush=True)
_whisper = whisper.load_model(CFG["model"])
print("Ready.", flush=True)

# ── Module-level RMS level queue (audio callback → overlay) ───────────────────
_level_queue: queue.Queue = queue.Queue(maxsize=60)

# ── State ─────────────────────────────────────────────────────────────────────
_recording     = False
_audio_buf     = []
_lock          = threading.Lock()
_stream        = None
_status        = "idle"          # idle | recording | transcribing
_tray_icon     = None
_overlay       = None

# ── Icon drawing ──────────────────────────────────────────────────────────────
def make_icon(state: str) -> Image.Image:
    """
    Draw a 64x64 tray icon with transparent background.
    state: 'idle' | 'recording' | 'transcribing'
    """
    colors = {
        "idle":         "#7B9ED9",   # cornflower blue
        "recording":    "#FF6B6B",   # crayon red
        "transcribing": "#FFD166",   # crayon yellow-gold
    }
    mic_color = colors.get(state, colors["idle"])

    img  = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([22, 8, 42, 38], radius=10, fill=mic_color)
    draw.arc([14, 26, 50, 50], start=0, end=180, fill=mic_color, width=4)
    draw.line([32, 50, 32, 58], fill=mic_color, width=4)
    draw.line([24, 58, 40, 58], fill=mic_color, width=4)

    if state == "recording":
        draw.ellipse([44, 2, 62, 20], fill="#FF9F43")   # tangerine orange
    if state == "transcribing":
        draw.ellipse([44, 2, 62, 20], fill="#6BCB77")   # crayon green

    return img


# ── Audio ─────────────────────────────────────────────────────────────────────
def _audio_callback(indata, frames, time_info, status_flags):
    if _recording:
        _audio_buf.append(indata.copy())
    rms = float(np.sqrt(np.mean(indata ** 2)))
    try:
        _level_queue.put_nowait(rms)
    except queue.Full:
        pass  # overlay not polling; drop silently


def start_recording():
    global _recording, _audio_buf, _stream, _status
    with _lock:
        if _recording:
            return
        _audio_buf  = []
        _recording  = True
        _status     = "recording"
        _stream     = sd.InputStream(
            samplerate = CFG["samplerate"],
            channels   = 1,
            dtype      = "float32",
            callback   = _audio_callback,
        )
        _stream.start()
    _update_icon()
    _overlay.show("recording")
    if CFG["notify"]:
        _tray_icon.notify("Recording…", "Whisper Voice Input")


def stop_and_transcribe():
    global _recording, _stream, _status

    with _lock:
        if not _recording:
            return
        _recording = False
        if _stream:
            _stream.stop()
            _stream.close()
            _stream = None

    _status = "transcribing"
    _update_icon()
    _overlay.show("transcribing")

    threading.Thread(target=_do_transcribe, daemon=True).start()


def _do_transcribe():
    global _status

    buf = list(_audio_buf)
    if not buf:
        _status = "idle"
        _update_icon()
        return

    audio = np.concatenate(buf, axis=0).flatten()

    if np.abs(audio).max() < 0.01:
        _status = "idle"
        _update_icon()
        _overlay.hide()
        if CFG["notify"]:
            _tray_icon.notify("Nothing heard.", "Whisper Voice Input")
        return

    audio_f32 = audio.astype(np.float32)
    result = _whisper.transcribe(audio_f32, fp16=False)

    text = result["text"].strip()
    if text:
        _paste_text(text)

    _status = "idle"
    _update_icon()
    _overlay.hide()


def _paste_text(text: str):
    """Copy to clipboard and Ctrl+V into the focused window."""
    old_clip = ""
    try:
        old_clip = pyperclip.paste()
    except Exception:
        pass

    pyperclip.copy(text)
    time.sleep(0.05)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.05)

    if CFG["auto_enter"]:
        pyautogui.press("enter")

    def restore():
        time.sleep(1.5)
        try:
            pyperclip.copy(old_clip)
        except Exception:
            pass
    threading.Thread(target=restore, daemon=True).start()

    if CFG["notify"]:
        preview = text[:60] + ("…" if len(text) > 60 else "")
        _tray_icon.notify(f'"{preview}"', "Whisper transcribed")


# ── Overlay window ────────────────────────────────────────────────────────────
# Visual constants — mirrored from Mac overlay.py, scaled for 120×30 pill
_PILL_W       = 120
_PILL_H       = 30
_BAR_COUNT    = 9
_BAR_WIDTH    = 4
_BAR_GAP      = 3
_BAR_MAX_H    = 20
_BAR_MIN_H    = 2
_SILENCE      = 0.003   # RMS below this → stub bar
_EMA_ALPHA    = 0.35    # smoothing factor (higher = more reactive)
_RMS_SCALE    = 0.05    # RMS value that maps to full bar height
_SPINNER_DIAM = 16
_SPINNER_W    = 2
_BG_COLOR     = "#1f1f1f"   # dark pill fill (not pure black — keeps transparent corners)


class Overlay:
    def __init__(self):
        self._root        = None
        self._canvas      = None
        self._state       = "idle"
        self._alpha       = 0.0
        self._anim_job    = None
        self._arc_angle   = 0
        self._smoothed    = 0.0
        self._rms_history = deque([0.0] * _BAR_COUNT, maxlen=_BAR_COUNT)
        self._ready       = threading.Event()
        self._tk_thread   = threading.Thread(target=self._run_tk, daemon=True)
        self._tk_thread.start()
        self._ready.wait(timeout=3)

    def _run_tk(self):
        self._root = tk.Tk()
        self._root.overrideredirect(True)
        self._root.attributes("-topmost", True)
        self._root.attributes("-alpha", 0.0)
        self._root.configure(bg="black")
        # Pure-black pixels become transparent on Windows — pill corners disappear
        self._root.attributes("-transparentcolor", "black")

        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        x  = (sw - _PILL_W) // 2
        y  = sh - _PILL_H - 48        # 48px above bottom edge
        self._root.geometry(f"{_PILL_W}x{_PILL_H}+{x}+{y}")

        self._canvas = tk.Canvas(
            self._root, width=_PILL_W, height=_PILL_H,
            bg="black", highlightthickness=0,
        )
        self._canvas.pack()
        self._ready.set()
        self._root.mainloop()

    def _draw_pill(self):
        """Draw dark pill background; black outside = transparent via -transparentcolor."""
        self._canvas.delete("all")
        r = _PILL_H // 2
        W, H = _PILL_W, _PILL_H
        self._canvas.create_oval(0, 0, H, H, fill=_BG_COLOR, outline="")
        self._canvas.create_oval(W - H, 0, W, H, fill=_BG_COLOR, outline="")
        self._canvas.create_rectangle(r, 0, W - r, H, fill=_BG_COLOR, outline="")

    def show(self, state: str):
        self._state = state
        if state == "recording":
            self._smoothed    = 0.0
            self._rms_history = deque([0.0] * _BAR_COUNT, maxlen=_BAR_COUNT)
        elif state == "transcribing":
            self._arc_angle = 0
        if self._root:
            self._root.after(0, self._fade_in)

    def hide(self):
        if self._root:
            self._root.after(0, self._fade_out)

    def _fade_in(self):
        if self._anim_job:
            self._root.after_cancel(self._anim_job)
        self._alpha = min(self._alpha + 0.15, 0.92)
        self._root.attributes("-alpha", self._alpha)
        if self._alpha < 0.92:
            self._anim_job = self._root.after(20, self._fade_in)
        else:
            self._animate()

    def _fade_out(self):
        if self._anim_job:
            self._root.after_cancel(self._anim_job)
        self._alpha = max(self._alpha - 0.12, 0.0)
        self._root.attributes("-alpha", self._alpha)
        if self._alpha > 0:
            self._anim_job = self._root.after(20, self._fade_out)
        else:
            self._state = "idle"

    def _animate(self):
        if self._state == "idle":
            return
        self._draw_pill()
        if self._state == "recording":
            self._draw_waveform()
        elif self._state == "transcribing":
            self._draw_spinner()
        self._anim_job = self._root.after(40, self._animate)

    def _draw_waveform(self):
        # Drain level queue, average all accumulated RMS since last tick, apply EMA
        values = []
        while True:
            try:
                values.append(_level_queue.get_nowait())
            except queue.Empty:
                break
        if values:
            avg_rms = sum(values) / len(values)
            self._smoothed = _EMA_ALPHA * avg_rms + (1 - _EMA_ALPHA) * self._smoothed
        self._rms_history.append(self._smoothed)

        total_w = _BAR_COUNT * _BAR_WIDTH + (_BAR_COUNT - 1) * _BAR_GAP
        x_start = (_PILL_W - total_w) // 2
        cy      = _PILL_H // 2

        for i, v in enumerate(self._rms_history):
            if v < _SILENCE:
                h = _BAR_MIN_H
            else:
                h = max(_BAR_MIN_H + 1, int(min(v / _RMS_SCALE, 1.0) * _BAR_MAX_H))
            x = x_start + i * (_BAR_WIDTH + _BAR_GAP)
            self._canvas.create_rectangle(
                x, cy - h // 2, x + _BAR_WIDTH, cy + h // 2,
                fill="white", outline="",
            )

    def _draw_spinner(self):
        self._arc_angle = (self._arc_angle + 5) % 360
        r  = _SPINNER_DIAM // 2
        cx = _PILL_W // 2
        cy = _PILL_H // 2
        self._canvas.create_arc(
            cx - r, cy - r, cx + r, cy + r,
            start=self._arc_angle, extent=270,
            outline="white", width=_SPINNER_W, style=tk.ARC,
        )


# ── Tray icon ─────────────────────────────────────────────────────────────────
def _update_icon():
    if _tray_icon:
        _tray_icon.icon = make_icon(_status)


def _open_config(*_):
    os.startfile(str(CONFIG_PATH))


def _quit(*_):
    _tray_icon.stop()


def _build_menu():
    mode  = CFG.get("hotkey_mode", "hold")
    combo = f"{CFG['hotkey_modifier']} + {CFG['hotkey_trigger']} ({mode})"
    return pystray.Menu(
        pystray.MenuItem(f"Hotkey: {combo}", lambda *_: None, enabled=False),
        pystray.MenuItem(f"Model:  {CFG['model']}",  lambda *_: None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Edit config…", _open_config),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", _quit),
    )


# ── Hotkey ────────────────────────────────────────────────────────────────────
def _setup_hotkey():
    modifier = CFG.get("hotkey_modifier")
    trigger  = CFG.get("hotkey_trigger")
    mode     = CFG.get("hotkey_mode", "hold")

    if mode == "toggle":
        _timer_ref = [None]   # mutable container so the closure can swap the timer

        def _fire():
            if not _recording:
                start_recording()
            else:
                stop_and_transcribe()

        def _on_press(e):
            if modifier and not keyboard.is_pressed(modifier):
                return
            if _status == "transcribing":
                return  # ignore during transcription
            # Cancel any pending debounce timer, then arm a new one.
            # Rapid key-repeat bursts cancel-and-rearm until the key is released,
            # so only a single action fires 300 ms after the last press event.
            if _timer_ref[0] is not None:
                _timer_ref[0].cancel()
            t = threading.Timer(0.3, _fire)
            t.daemon = True
            t.start()
            _timer_ref[0] = t

        keyboard.on_press_key(trigger, _on_press, suppress=False)

    else:  # hold mode (press = start, release = stop)
        def _on_press(e):
            if modifier and not keyboard.is_pressed(modifier):
                return
            start_recording()

        def _on_release(e):
            if _recording:
                stop_and_transcribe()

        keyboard.on_press_key(trigger,  _on_press,   suppress=False)
        keyboard.on_release_key(trigger, _on_release, suppress=False)


# ── Entry point ───────────────────────────────────────────────────────────────
def main():
    global _tray_icon, _overlay

    _overlay = Overlay()
    _setup_hotkey()

    _tray_icon = pystray.Icon(
        name   = "whisper_voice_input",
        icon   = make_icon("idle"),
        title  = "Whisper Voice Input",
        menu   = _build_menu(),
    )

    mode  = CFG.get("hotkey_mode", "hold")
    combo = f"{CFG['hotkey_modifier']} + {CFG['hotkey_trigger']}"
    print(f"Running. [{combo}] to speak ({mode} mode). Right-click tray icon to quit.")
    _tray_icon.run()


if __name__ == "__main__":
    main()
