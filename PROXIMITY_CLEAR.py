import os
import sys
import ctypes
import math
import random
import re
import threading
import subprocess
import webbrowser
import winsound
import urllib.request
import tempfile
import json
import socket
import winreg
import hashlib
import datetime
import zipfile
import shutil
import tkinter as tk
import customtkinter as ctk
from PIL import Image
import pystray
import psutil


CURRENT_VERSION = "1.13.0"

BUNDLED_ENGINE_VERSIONS = {
    "tg":     "1.11.1",
    "zprtx":  "1.0.1",
    "zapret": "1.10.3",
}
UPDATE_URL     = "https://raw.githubusercontent.com/shprttx/Proximity/main/update.json"
DONATE_URL     = "https://github.com/shprttx/Proximity/blob/main/supp.png"


def parse_version(v):
    try:
        parts = str(v).strip().split(".")
        parts = (parts + ["0", "0", "0"])[:3]
        return tuple(int(p) for p in parts)
    except Exception:
        return (0, 0, 0)


COLOR_MAIN      = "#00f2ff"
COLOR_SECONDARY = "#00c8d4"
COLOR_HOVER     = "#0b1c2c"
COLOR_BG        = "#050508"
COLOR_FRAME     = "#0c0d14"
COLOR_BORDER    = "#1b142c"
COLOR_ACCENT    = "#ff0844"
FONT_NAME       = "Segoe UI"
COLOR_ACCENT_HOVER = "#0b2e35"
COLOR_GLOW         = "#004455"

WINDOW_SIZE_NORMAL    = (460, 650)
WINDOW_SIZE_INSTALLER = (800, 600)

PULSE_COLORS = ["#00f2ff", "#1ae5ff", "#33d8ff", "#4dcaff", "#66bdff", "#4dcaff", "#33d8ff", "#1ae5ff"]

PATCHNOTE_TYPE_COLORS = {
    "engine_update": "#00f2ff",
    "feature":       "#7c5cff",
    "security":      "#ff0844",
    "info":          "#8a8a9a",
}
PATCHNOTE_TYPE_ICONS = {
    "engine_update": "⚙",
    "feature":       "✦",
    "security":      "⚠",
    "info":          "ℹ",
}


def get_state_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "Proximity")
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass
    return path

def get_state_path():
    return os.path.join(get_state_dir(), "state.json")

def load_local_state():
    try:
        with open(get_state_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def save_local_state(data):
    try:
        with open(get_state_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass

def get_engine_versions():
    state = load_local_state()
    versions = state.get("engine_versions")
    return versions if isinstance(versions, dict) else {}

def save_engine_version(engine_key, version, target=None):
    state = load_local_state()
    versions = state.get("engine_versions")
    if not isinstance(versions, dict):
        versions = {}
    versions[engine_key] = version
    state["engine_versions"] = versions
    if target:
        targets = state.get("engine_targets")
        if not isinstance(targets, dict):
            targets = {}
        targets[engine_key] = target
        state["engine_targets"] = targets
    save_local_state(state)

def reconcile_engine_overrides():
    state = load_local_state()
    versions = state.get("engine_versions")
    targets = state.get("engine_targets")
    if not isinstance(versions, dict) or not isinstance(targets, dict):
        return
    changed = False
    for key, bundled in BUNDLED_ENGINE_VERSIONS.items():
        recorded = versions.get(key)
        if recorded and parse_version(bundled) >= parse_version(recorded):
            sub = targets.get(key)
            if sub:
                shutil.rmtree(os.path.join(ENGINES_DIR, sub), ignore_errors=True)
            versions.pop(key, None)
            targets.pop(key, None)
            changed = True
    if changed:
        state["engine_versions"] = versions
        state["engine_targets"] = targets
        save_local_state(state)

def diff_engine_updates(remote_engines):
    if not isinstance(remote_engines, dict):
        return []
    local = get_engine_versions()
    pending = []
    for key, info in remote_engines.items():
        if not isinstance(info, dict):
            continue
        remote_v = info.get("version", "")
        if not remote_v:
            continue
        local_v = local.get(key) or BUNDLED_ENGINE_VERSIONS.get(key)
        if local_v is None:
            save_engine_version(key, remote_v)
            continue
        if parse_version(remote_v) > parse_version(local_v):
            pending.append({
                "key":     key,
                "name":    info.get("name", key),
                "version": remote_v,
                "url":     info.get("url", ""),
                "sha256":  info.get("sha256", ""),
                "target":  info.get("target", ""),
            })
    return pending

def pick_localized(value, lang):
    if isinstance(value, dict):
        key = (lang or "").lower()
        return value.get(key) or value.get("ru") or value.get("en") or ""
    return value or ""

def get_patchnotes_path():
    return os.path.join(get_state_dir(), "patchnotes.json")

def load_patchnotes_state():
    try:
        with open(get_patchnotes_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, dict):
                return {"messages": [], "read_ids": []}
            data.setdefault("messages", [])
            data.setdefault("read_ids", [])
            return data
    except Exception:
        return {"messages": [], "read_ids": []}

def save_patchnotes_state(data):
    try:
        with open(get_patchnotes_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass

def merge_remote_changelog(remote_changelog):
    if not isinstance(remote_changelog, list):
        return False
    state = load_patchnotes_state()
    known_ids = {m.get("id") for m in state["messages"] if m.get("id")}
    next_seq = max([m.get("_seq", 0) for m in state["messages"]], default=0) + 1
    changed = False
    for entry in remote_changelog:
        if not isinstance(entry, dict):
            continue
        eid = entry.get("id")
        if not eid or eid in known_ids:
            continue
        state["messages"].append({
            "id":   eid,
            "date": entry.get("date", ""),
            "type": entry.get("type", "info"),
            "title": entry.get("title", {}),
            "text":  entry.get("text", {}),
            "_seq":  next_seq,
        })
        next_seq += 1
        known_ids.add(eid)
        changed = True
    if changed:
        state["messages"].sort(key=lambda m: m.get("_seq", 0))
        save_patchnotes_state(state)
    return changed

def get_unread_patchnotes_count():
    state = load_patchnotes_state()
    read_ids = set(state.get("read_ids", []))
    return sum(1 for m in state["messages"] if m.get("id") not in read_ids)

def mark_all_patchnotes_read():
    state = load_patchnotes_state()
    all_ids = [m.get("id") for m in state["messages"] if m.get("id")]
    state["read_ids"] = all_ids
    save_patchnotes_state(state)

def _seed_test_patchnote():
    state = load_patchnotes_state()
    if state["messages"]:
        return
    now = datetime.datetime.now()
    merge_remote_changelog([{
        "id":   "test-" + now.strftime("%Y%m%d%H%M%S"),
        "date": now.strftime("%d.%m.%Y %H:%M"),
        "type": "info",
        "title": {"ru": "Тестовое сообщение", "en": "Test message"},
        "text": {
            "ru": "Это тестовая запись ленты новостей - просто проверка, что всё отображается правильно.",
            "en": "This is a test feed entry - just checking that everything renders correctly.",
        },
    }])


def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

AUTOSTART_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE    = "Proximity"

def _autostart_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return f'"{sys.executable}" "{os.path.abspath(sys.argv[0])}"'

def _ensure_autostart():
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY_PATH,
                             0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, AUTOSTART_VALUE, 0, winreg.REG_SZ, _autostart_command())
        winreg.CloseKey(key)
    except Exception:
        pass

def _remove_autostart():
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY_PATH,
                             0, winreg.KEY_SET_VALUE)
        winreg.DeleteValue(key, AUTOSTART_VALUE)
        winreg.CloseKey(key)
    except Exception:
        pass

SINGLE_INSTANCE_PORT = 51837

if not ctypes.windll.shell32.IsUserAnAdmin():
    try:
        with socket.create_connection(("127.0.0.1", SINGLE_INSTANCE_PORT), timeout=0.3) as c:
            c.sendall(b"SHOW")
        sys.exit()
    except OSError:
        pass

    ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, " ".join(sys.argv), None, 1)
    sys.exit()


def _acquire_single_instance_lock():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("127.0.0.1", SINGLE_INSTANCE_PORT))
        s.listen(5)
        return s
    except OSError:
        try:
            with socket.create_connection(("127.0.0.1", SINGLE_INSTANCE_PORT), timeout=2) as c:
                c.sendall(b"SHOW")
        except Exception:
            pass
        return None

_single_instance_lock = _acquire_single_instance_lock()
if _single_instance_lock is None:
    sys.exit()

if load_local_state().get("autostart", True):
    _ensure_autostart()

TOOLS_DIR        = resource_path("Tools")
ENGINES_DIR      = os.path.join(get_state_dir(), "engines")
CREATE_NO_WINDOW = 0x08000000
ICON_PATH        = os.path.join(TOOLS_DIR, "Proximity.ico")

def engine_dir(sub, bundled=None):
    override = os.path.join(ENGINES_DIR, sub)
    try:
        if os.path.isdir(override) and os.listdir(override):
            return override
    except OSError:
        pass
    return os.path.join(TOOLS_DIR, bundled or sub)

reconcile_engine_overrides()

SERVICE_PROCESS_NAMES = {
    "happ":  ("happ.exe",),
    "tg":    ("tgwsproxy_windows.exe",),
    "zprtx": ("winws.exe",),
    "warp":  ("cloudflare warp.exe",),
}


# ───────────────────────── НОВОГОДНЯЯ ТЕМА ─────────────────────────
NY_RED, NY_GOLD, NY_GREEN = "#ff5263", "#ffc94d", "#3ddc84"
NY_VIOLET, NY_PINK        = "#c77dff", "#ff6fb5"
NY_LIGHTS = [NY_RED, NY_GOLD, NY_GREEN, NY_VIOLET, NY_PINK]
NEW_YEAR  = False

NY_ACCENTS = {
    "happ": NY_RED, "tg": NY_GOLD, "zprtx": NY_GREEN, "warp": NY_VIOLET,
    "panic": NY_RED, "settings": NY_GREEN, "patchnotes": NY_GOLD, "lang": NY_PINK,
}

_CLASSIC_THEME = {
    "COLOR_MAIN":         COLOR_MAIN,
    "COLOR_SECONDARY":    COLOR_SECONDARY,
    "COLOR_BORDER":       COLOR_BORDER,
    "COLOR_ACCENT_HOVER": COLOR_ACCENT_HOVER,
    "COLOR_GLOW":         COLOR_GLOW,
    "PULSE_COLORS":       list(PULSE_COLORS),
}
_NEW_YEAR_THEME = {
    "COLOR_MAIN":         NY_GOLD,
    "COLOR_SECONDARY":    "#b3263a",
    "COLOR_BORDER":       "#33202a",
    "COLOR_ACCENT_HOVER": "#35270a",
    "COLOR_GLOW":         "#4d3500",
    "PULSE_COLORS":       [NY_RED, "#ff8a4d", NY_GOLD, "#a8e063",
                           NY_GREEN, NY_VIOLET, NY_PINK, NY_RED],
}
_CLASSIC_ENGINE_COLOR = PATCHNOTE_TYPE_COLORS["engine_update"]


def apply_theme(new_year):
    global NEW_YEAR
    NEW_YEAR = bool(new_year)
    theme = _NEW_YEAR_THEME if NEW_YEAR else _CLASSIC_THEME
    for name, value in theme.items():
        globals()[name] = list(value) if isinstance(value, list) else value
    PATCHNOTE_TYPE_COLORS["engine_update"] = NY_GOLD if NEW_YEAR else _CLASSIC_ENGINE_COLOR


def accent_for(key):
    return NY_ACCENTS.get(key, COLOR_MAIN) if NEW_YEAR else COLOR_MAIN


def _ru_days(n):
    if 11 <= n % 100 <= 14:
        return "дней"
    if n % 10 == 1:
        return "день"
    if 2 <= n % 10 <= 4:
        return "дня"
    return "дней"


def new_year_line(lang, today=None):
    """Строка под заголовком. Дата берётся из настроек ПК пользователя."""
    today = today or datetime.date.today()
    if today.month == 1:
        return "С Новым годом всех!" if lang == "RU" else "Happy New Year, everyone!"
    days = (datetime.date(today.year + 1, 1, 1) - today).days
    if lang == "RU":
        return f"До Нового года: {days} {_ru_days(days)}"
    return f"{days} {'day' if days == 1 else 'days'} until New Year"


def new_year_greeting(lang, today=None):
    """Поздравление в шапке настроек."""
    today = today or datetime.date.today()
    if today.month == 1:
        return f"С Новым {today.year} годом!" if lang == "RU" else f"Happy New Year {today.year}!"
    year = today.year + 1
    return f"С наступающим {year}!" if lang == "RU" else f"Season's greetings! {year} is coming"


def color_fade(c1, c2, steps):
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    return [
        f"#{int(r1+(r2-r1)*i/(steps-1)):02x}"
        f"{int(g1+(g2-g1)*i/(steps-1)):02x}"
        f"{int(b1+(b2-b1)*i/(steps-1)):02x}"
        for i in range(steps)
    ]

def get_running_service_keys():
    running_names = set()
    for proc in psutil.process_iter(["name"]):
        try:
            name = (proc.info.get("name") or "").strip().lower()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
        if name:
            running_names.add(name)

    detected = set()
    for key, proc_names in SERVICE_PROCESS_NAMES.items():
        if any(pn in running_names for pn in proc_names):
            detected.add(key)
    return detected

def play_ui_sound(sound_type):
    sound_map = {
        "click":   "click.wav",
        "switch":  "toggle.wav",
        "startup": "welcome.wav",
        "master":  "master.wav",
        "warning": "warning.wav",
    }
    name = sound_map.get(sound_type, "")
    path = resource_path(os.path.join("sounds", name))
    if NEW_YEAR and name:
        festive = resource_path(os.path.join("sounds", "newyear", name))
        if os.path.exists(festive):
            path = festive
    if os.path.exists(path):
        threading.Thread(target=winsound.PlaySound, args=(path, winsound.SND_FILENAME), daemon=True).start()


NOTES_WHEEL_STEP = 90     # пикселей ленты новостей на один щелчок колеса


def wheel_scroll(canvas, delta):
    """Прокрутка на заметный шаг, независимо от yscrollincrement холста."""
    box = canvas.bbox("all")
    if not box or not delta:
        return
    total = box[3] - box[1]
    if total <= canvas.winfo_height():
        return
    step = delta / 120 * NOTES_WHEEL_STEP * max(1.0, canvas.winfo_fpixels("1i") / 96.0)
    canvas.yview_moveto(max(0.0, canvas.yview()[0] - step / total))


class NotesScrollFrame(ctk.CTkScrollableFrame):
    """Лента новостей с быстрой прокруткой колесом."""

    def _mouse_wheel_all(self, event):
        w = event.widget
        while w is not None and not isinstance(w, str):
            if w is self._parent_canvas:
                wheel_scroll(self._parent_canvas, event.delta)
                return
            w = getattr(w, "master", None)


_NOTE_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_NAV_KEYS = {
    "Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next",
    "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
    "Caps_Lock", "Num_Lock", "ISO_Left_Tab",
}


def _note_url_at(inner, index):
    for tag in inner.tag_names(index):
        if tag.startswith("url"):
            ranges = inner.tag_ranges(tag)
            if ranges:
                return inner.get(ranges[0], ranges[1])
    return None


def _copy_to_clipboard(widget, text):
    if not text:
        return
    try:
        widget.clipboard_clear()
        widget.clipboard_append(text)
        widget.update_idletasks()
    except Exception:
        pass


def attach_selectable_note_text(parent, text, lang, width=460, on_fit=None):
    box = ctk.CTkTextbox(
        parent,
        width=width,
        height=36,
        font=("Segoe UI Emoji", 11),
        fg_color="#15151c",
        text_color="#aaaabb",
        border_width=0,
        corner_radius=0,
        border_spacing=0,
        activate_scrollbars=False,
        wrap="word",
        insertwidth=0,
        padx=0,
        pady=0,
        undo=False,
    )
    box.pack(fill="x", pady=(4, 0))
    box.insert("1.0", text)
    inner = box._textbox
    inner.configure(cursor="xterm", insertofftime=0)
    inner.tag_configure("link", foreground=COLOR_MAIN, underline=True)

    press = {"x": 0, "y": 0}

    def on_link_press(event):
        press["x"] = event.x
        press["y"] = event.y

    def on_link_release(event, url):
        if abs(event.x - press["x"]) < 5 and abs(event.y - press["y"]) < 5:
            play_ui_sound("click")
            webbrowser.open(url)

    for match in _NOTE_URL_RE.finditer(text):
        url = match.group(0).rstrip(".,;:!?)]}\"'>")
        if not url:
            continue
        start = f"1.0+{match.start()}c"
        end = f"1.0+{match.start() + len(url)}c"
        tag = f"url{match.start()}"
        inner.tag_add("link", start, end)
        inner.tag_add(tag, start, end)
        inner.tag_bind(tag, "<Button-1>", on_link_press)
        inner.tag_bind(tag, "<ButtonRelease-1>", lambda e, u=url: on_link_release(e, u))
        inner.tag_bind(tag, "<Enter>", lambda e: inner.configure(cursor="hand2"))
        inner.tag_bind(tag, "<Leave>", lambda e: inner.configure(cursor="xterm"))

    def readonly_key(event):
        if event.keysym in _NAV_KEYS:
            return
        if bool(event.state & 0x4) and event.keysym.lower() in ("c", "a", "insert"):
            return
        return "break"

    def select_all(_event=None):
        inner.tag_add("sel", "1.0", "end-1c")
        inner.mark_set("insert", "1.0")
        return "break"

    def copy_sel(_event=None):
        try:
            sel = inner.get("sel.first", "sel.last")
        except Exception:
            return "break"
        _copy_to_clipboard(inner, sel)
        return "break"

    inner.bind("<Key>", readonly_key)
    inner.bind("<Control-a>", select_all)
    inner.bind("<Control-A>", select_all)
    inner.bind("<Control-c>", copy_sel)
    inner.bind("<Control-C>", copy_sel)

    menu = tk.Menu(inner, tearoff=0)

    def show_menu(event):
        index = inner.index(f"@{event.x},{event.y}")
        url = _note_url_at(inner, index)
        menu.delete(0, "end")
        loc = LOCALES.get(lang, LOCALES["RU"])
        if url:
            menu.add_command(label=loc["open_link"], command=lambda u=url: webbrowser.open(u))
            menu.add_command(label=loc["copy_link"], command=lambda u=url: _copy_to_clipboard(inner, u))
        try:
            sel = inner.get("sel.first", "sel.last")
        except Exception:
            sel = ""
        menu.add_command(
            label=loc["copy"],
            command=lambda: _copy_to_clipboard(inner, sel or inner.get("1.0", "end-1c")),
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    inner.bind("<Button-3>", show_menu)

    def forward_wheel(event):
        w = parent
        canvas = None
        while w is not None:
            canvas = getattr(w, "_parent_canvas", None)
            if canvas is not None:
                break
            w = getattr(w, "master", None)
        if canvas is not None:
            wheel_scroll(canvas, event.delta)
        return "break"

    inner.bind("<MouseWheel>", forward_wheel)

    fit = {"w": 0, "h": 0, "job": None}

    def widget_scale():
        # CTkTextbox.configure(height=...) takes LOGICAL pixels and multiplies by the
        # DPI scale itself, while Text.count(...) returns PHYSICAL pixels.
        try:
            return float(box._get_widget_scaling()) or 1.0
        except Exception:
            pass
        try:
            return max(1.0, inner.winfo_fpixels("1i") / 96.0)
        except Exception:
            return 1.0

    def fit_height():
        fit["job"] = None
        try:
            if not inner.winfo_exists():
                return
            inner.update_idletasks()
            # Not laid out yet: wrapping would be computed for a tiny width.
            # <Configure> fires again once the real width is known.
            if inner.winfo_width() < 80:
                return
            counted = inner.count("1.0", "end", "ypixels")
            px = counted[0] if counted else 0
            if px <= 0:
                return
            new_h = max(24, int(math.ceil(px / widget_scale())) + 6)
            if new_h != fit["h"]:
                fit["h"] = new_h
                box.configure(height=new_h)
                if on_fit is not None:
                    try:
                        box.after(10, on_fit)
                    except Exception:
                        pass
        except Exception:
            pass

    def schedule_fit(delay=15):
        if fit["job"] is not None:
            try:
                box.after_cancel(fit["job"])
            except Exception:
                pass
        try:
            fit["job"] = box.after(delay, fit_height)
        except Exception:
            fit["job"] = None

    def on_text_configure(event):
        # Only re-measure when the WIDTH changed (height changes come from us).
        if event.width != fit["w"]:
            fit["w"] = event.width
            schedule_fit()

    inner.bind("<Configure>", on_text_configure, add="+")

    # Safety passes: fonts (emoji fallback) may finish loading after the first layout.
    for delay in (60, 250, 700):
        box.after(delay, schedule_fit)
    return box


LOCALES = {
    "EN": {
        "lang_btn":        "RU",
        "header":          "PROXIMITY",
        "sw_happ":         "Happ",
        "sw_tg":           "TG Proxy",
        "sw_zprtx":        "YouTube + Discord ZPRTX",
        "sw_warp":         "Cloudflare WARP",
        "btn_installer":   "SETUP WIZARD",
        "btn_pdf":         "Happ + Cloudflare WARP Manual",
        "btn_about":       "GITHUB",
        "installer_title": "SETUP WIZARD",
        "installer_label": "Select what you want to install",
        "installer_happ":  "INSTALL HAPP",
        "installer_warp":  "INSTALL CLOUDFLARE WARP",
        "installer_close": "Close Setup Wizard",
        "installer_pick_hint":   "Select a tool from the list\nto see details and install it",
        "installer_install_btn": "Install",
        "installer_happ_title":  "Happ VPN",
        "installer_warp_title":  "Cloudflare WARP",
        "info_happ":       "Happ VPN is an advanced routing tool.\n\nDevelopers: Flyfrog LLC\n\nPlease read the instructions\n\nbefore installing!",
        "info_tg":         "Telegram Proxy creates a secure WebSocket tunnel.\n\nDeveloper: Flowseal",
        "info_zprtx":      "DPI bypass engine.\nModifies packets at the driver level to unblock websites.",
        "info_warp":       "Cloudflare WARP is a utility that combines VPN features with a secure DNS resolver.\n\nIt speeds up website loading and provides access to AI models [Gemini, Claude, GPT, etc.].\n\nDevelopers: Cloudflare, Inc.",
        "warn_title":      "⚠️ WARNING",
        "warn_msg_bold":   "Are you sure you want to close the application?",
        "warn_msg_norm":   "Active toggles will be disabled after restart.\nRe-enabling toggles for an already active service\nmay cause system bugs.",
        "btn_yes":         "Yes",
        "btn_no":          "No",
        "tray_show":       "Open",
        "tray_panic":      "Turn all OFF",
        "tray_exit":       "Exit",
        "upd_title":       "UPDATE AVAILABLE",
        "upd_msg":         "A new version of the application is available.\nPlease update to ensure stable performance.\nThe changelog is available on GitHub.",
        "upd_warn":        "After Auto-Update, you may encounter the error\n'Failed to load Python DLL (module not found)'.\nClick OK.\nAfter the error, your app will update\nto the latest version anyway. version.\nThis error will not affect operation.",
        "btn_upd_site":    "Instant Download",
        "btn_upd_gh":      "Changelog",
        "upd_auto_btn":         "Auto-Update",
        "upd_auto_win_title":   "UPDATING",
        "upd_auto_downloading": "Downloading update…",
        "upd_auto_restarting":  "Installing update, restarting…",
        "upd_auto_error":       "Auto-update failed. Please use Instant Download instead.",
        "upd_auto_devmode":     "Auto-Update only works in the compiled .exe version. Please use Instant Download instead.",
        "notice_title_default": "WARNING",
        "notice_close":          "Ok",
        "launcher_title":    "Choose what to launch",
        "launcher_question": "What do you want to launch?",
        "launcher_zprtx_btn":  "ZPRTX",
        "launcher_zprtx_sub":  "by author shprot",
        "launcher_zapret_btn": "ZAPRET",
        "launcher_zapret_sub": "by author Flowseal",
        "settings_title":            "SETTINGS",
        "settings_section_theme":    "APPEARANCE",
        "settings_newyear":          "New Year theme",
        "settings_newyear_hint":     "Snow, garland, fir trees and a New Year countdown",
        "settings_close":            "Close",
        "settings_section_app":      "APPLICATION",
        "settings_autostart":        "Launch on Windows startup",
        "settings_start_minimized":  "Start minimized to tray",
        "settings_confirm_close":    "Warn before closing active services",
        "settings_section_auto":     "AUTO-LAUNCH SERVICES",
        "settings_section_auto_sub": "Automatically turn these on every time Proximity starts",
        "settings_auto_happ":        "Happ",
        "settings_auto_tg":          "TG Proxy",
        "settings_auto_zprtx":       "YouTube + Discord ZPRTX",
        "settings_auto_warp":        "Cloudflare WARP",
        "settings_auto_zprtx_hint":  "Pick a tool below. If none is picked, the choice window appears as usual",
        "patchnotes_title":   "NEWS",
        "patchnotes_close":   "Menu",
        "patchnotes_empty":   "No updates yet.\nWe'll post news about engine\nupdates and features here.",
        "patchnotes_issue":   "SOMETHING'S NOT WORKING",
        "patchnotes_donate":  "SUPPORT THE AUTHOR",
        "copy":               "Copy",
        "copy_link":          "Copy link",
        "open_link":          "Open link",
        "eng_upd_title":       "TOOLS UPDATE",
        "eng_upd_msg":         "New versions of built-in tools are available. Update them to keep everything running smoothly.",
        "eng_upd_btn":         "UPDATE NOW",
        "eng_upd_later":       "Later",
        "eng_upd_downloading": "Downloading...",
    },
    "RU": {
        "lang_btn":        "EN",
        "header":          "PROXIMITY",
        "sw_happ":         "Happ",
        "sw_tg":           "TG Прокси",
        "sw_zprtx":        "Ютуб + Дискорд",
        "sw_warp":         "Cloudflare WARP",
        "btn_installer":   "МАСТЕР УСТАНОВКИ",
        "btn_pdf":         "Инструкция Happ + Cloudflare WARP",
        "btn_about":       "GITHUB",
        "installer_title": "МАСТЕР УСТАНОВКИ",
        "installer_label": "Выберите что хотите установить",
        "installer_happ":  "УСТАНОВИТЬ HAPP",
        "installer_warp":  "УСТАНОВИТЬ CLOUDFLARE WARP",
        "installer_close": "Закрыть Мастер установки",
        "installer_pick_hint":   "Выберите утилиту из списка слева,\nчтобы увидеть описание и установить",
        "installer_install_btn": "Установить",
        "installer_happ_title":  "Happ VPN",
        "installer_warp_title":  "Cloudflare WARP",
        "info_happ":       "Happ vpn - это продвинутый инструмент маршрутизации.\n\nРазработчики - Flyfrog LLC\n\nПеред тем как установить\n\nпрочтите инструкцию!\n\nТРЕБУЕТСЯ УСТАНОВКА В Мастер установки!",
        "info_tg":         "Telegram Proxy создает защищенный WebSocket туннель\n\nРазработчик - Flowseal",
        "info_zprtx":      "Движок обхода DPI.\nМодифицирует пакеты на уровне драйвера для разблокировки сайтов.",
        "info_warp":       "Cloudflare WARP - утилита объединяющий функции VPN и безопасного DNS-резолвера.\n\nУскоряет загрузку сайтов, дотуп к нейросетям [Gemini, Claude, GPT и др]\n\nРазработчики- Cloudflare, Inc.\n\nТРЕБУЕТСЯ УСТАНОВКА В Мастер установки!",
        "warn_title":      "⚠️ ВНИМАНИЕ",
        "warn_msg_bold":   "Вы уверены, что хотите закрыть приложение?",
        "warn_msg_norm":   "Включенные ползунки будут отключены после перезапуска,\nПовторное включение ползунков уже активного сервиса\nможет привести к возможным багам в системе.",
        "btn_yes":         "Да",
        "btn_no":          " Нет",
        "tray_show":       "Открыть",
        "tray_panic":      "Выключить всё",
        "tray_exit":       "Выход",
        "upd_title":       "ДОСТУПНО ОБНОВЛЕНИЕ",
        "upd_msg":         "Вышло новое обновление приложения.\nПожалуйста, обновитесь для стабильной работы.\nСписок изменений доступен на GitHub.",
        "upd_warn":        "После Автообновления вы можете столкнуться с ошибкой\n'Failed to load Python DLL (не найден модуль)',\nпрожмите ОК,\nпосле ошибки все равно ваше приложение\nобновится до актуальной версии.\nОшибка не повлияет на работу.",
        "btn_upd_site":    "Мгновенное скачивание",
        "btn_upd_gh":      "Список изменений",
        "upd_auto_btn":         "Автообновление",
        "upd_auto_win_title":   "ОБНОВЛЕНИЕ",
        "upd_auto_downloading": "Скачивание обновления…",
        "upd_auto_restarting":  "Установка обновления, перезапуск…",
        "upd_auto_error":       "Не удалось обновиться автоматически. Воспользуйтесь Мгновенным скачиванием.",
        "upd_auto_devmode":     "Автообновление работает только в собранной .exe версии. Воспользуйтесь Мгновенным скачиванием.",
        "notice_title_default": "ВНИМАНИЕ",
        "notice_close":          "Ок",
        "launcher_title":    "Выбор запуска",
        "launcher_question": "Что запустить?",
        "launcher_zprtx_btn":  "ZPRTX",
        "launcher_zprtx_sub":  "от автор. shprot",
        "launcher_zapret_btn": "ZAPRET",
        "launcher_zapret_sub": "от автор. Flowseal",
        "settings_title":            "НАСТРОЙКИ",
        "settings_section_theme":    "ОФОРМЛЕНИЕ",
        "settings_newyear":          "Новогодняя тема",
        "settings_newyear_hint":     "Снег, гирлянда, ёлочки и отсчёт до Нового года",
        "settings_close":            "Закрыть",
        "settings_section_app":      "ПРИЛОЖЕНИЕ",
        "settings_autostart":        "Запуск вместе с Windows",
        "settings_start_minimized":  "Запускать свёрнутым в трей",
        "settings_confirm_close":    "Предупреждать при закрытии с активными сервисами",
        "settings_section_auto":     "АВТОЗАПУСК УТИЛИТ",
        "settings_section_auto_sub": "Включать эти утилиты автоматически при каждом запуске Proximity",
        "settings_auto_happ":        "Happ",
        "settings_auto_tg":          "TG Прокси",
        "settings_auto_zprtx":       "ZPRTX",
        "settings_auto_warp":        "Cloudflare WARP",
        "settings_auto_zprtx_hint":  "Выберите утилиту ниже. Без выбора появится окно выбора, как обычно",
        "patchnotes_title":   "НОВОСТИ",
        "patchnotes_close":   "В меню",
        "patchnotes_empty":   "Пока нет обновлений.\nЗдесь будут новости об апдейтах\nи новых функциях.",
        "patchnotes_issue":   "ЧТО ТО НЕ РАБОТАЕТ",
        "patchnotes_donate":  "ПОДДЕРЖАТЬ АВТОРА",
        "copy":               "Копировать",
        "copy_link":          "Копировать ссылку",
        "open_link":          "Открыть ссылку",
        "eng_upd_title":       "ОБНОВЛЕНИЕ УТИЛИТ",
        "eng_upd_msg":         "Доступны новые версии встроенных утилит. Обновите их, чтобы всё работало стабильно.",
        "eng_upd_btn":         "ОБНОВИТЬ СЕЙЧАС",
        "eng_upd_later":       "Позже",
        "eng_upd_downloading": "Загрузка...",
    },
}


def draw_tree(canvas, x, base_y, h, tags="deco"):
    """Ёлка с игрушками и звездой. x — центр, base_y — низ ствола, h — высота."""
    w = h * 0.72
    canvas.create_rectangle(x - h*0.06, base_y - h*0.14, x + h*0.06, base_y,
                            fill="#5a3b28", outline="", tags=tags)
    for top, bottom, half, color in ((0.46, 0.12, 0.50, "#146b43"),
                                     (0.66, 0.32, 0.40, "#1a8250"),
                                     (0.86, 0.52, 0.29, "#22995f")):
        canvas.create_polygon(x, base_y - h*top,
                              x + w*half, base_y - h*bottom,
                              x - w*half, base_y - h*bottom,
                              fill=color, outline="", tags=tags)
    r = max(1.5, h * 0.045)
    for i, (dx, dy) in enumerate(((-0.20, 0.20), (0.18, 0.23), (0.04, 0.40),
                                  (-0.10, 0.55), (0.11, 0.62))):
        bx, by = x + w*dx, base_y - h*dy
        canvas.create_oval(bx-r, by-r, bx+r, by+r,
                           fill=NY_LIGHTS[i % len(NY_LIGHTS)], outline="", tags=tags)
    sy, sr = base_y - h*0.89, h * 0.11
    points = []
    for i in range(10):
        radius = sr if i % 2 == 0 else sr * 0.45
        angle = -math.pi/2 + i * math.pi/5
        points += [x + radius*math.cos(angle), sy + radius*math.sin(angle)]
    canvas.create_polygon(points, fill=NY_GOLD, outline="", tags=tags)


class FestiveCanvas(ctk.CTkCanvas):
    """Холст со снегом, гирляндой и ёлками. Все размеры задаются в логических пикселях."""
    FRAME_MS = 33

    def __init__(self, master, height, width=100, bg=None, snow=0, garland=False,
                 trees=(), ground=False):
        try:
            scale = float(ctk.ScalingTracker.get_widget_scaling(master)) or 1.0
        except Exception:
            scale = 1.0
        self.s = scale
        super().__init__(master, width=int(width*scale), height=int(height*scale),
                         bg=bg or COLOR_FRAME, highlightthickness=0, bd=0)
        self._snow_count = snow
        self._garland    = garland
        self._trees      = trees          # (доля ширины, высота ёлки)
        self._ground     = ground
        self._flakes     = []
        self._bulbs      = []
        self._burst      = []
        self._cw = self._ch = 0
        self._frame_no   = 0
        self._job        = None
        self.bind("<Configure>", self._layout)
        self._job = self.after(self.FRAME_MS, self._tick)

    def destroy(self):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        super().destroy()

    # ── построение ──
    def _layout(self, event):
        if (event.width, event.height) == (self._cw, self._ch):
            return
        self._cw, self._ch = event.width, event.height
        self.delete("deco", "snow")
        self._flakes, self._bulbs = [], []
        s = self.s

        for _ in range(self._snow_count):
            r = random.uniform(0.8, 2.3) * s
            x = random.uniform(0, self._cw)
            y = random.uniform(0, self._ch)
            item = self.create_oval(x-r, y-r, x+r, y+r, outline="", tags="snow",
                                    fill=random.choice(["#ffffff", "#dfe6ee", "#9fa6b2"]))
            self._flakes.append([item, x, y, r, random.uniform(0.25, 0.8)*s,
                                 random.uniform(0, 6.3)])

        if self._ground:
            h, w = self._ch, self._cw
            self.create_polygon(0, h, 0, h - 9*s, w*0.12, h - 14*s, w*0.30, h - 6*s,
                                w*0.50, h - 5*s, w*0.70, h - 6*s, w*0.88, h - 14*s,
                                w, h - 8*s, w, h, smooth=True,
                                fill="#dfeaf5", outline="", tags="deco")

        for relx, tree_h in self._trees:
            draw_tree(self, self._cw * relx, self._ch - 5*s, tree_h * s)

        if self._garland:
            self._draw_garland()
        self.on_layout()

    def _draw_garland(self):
        s, w = self.s, self._cw
        spans = max(1, round(w / (130*s)))
        step = w / spans
        top, sag = 2*s, 8*s
        n = 0
        for i in range(spans):
            x0 = i * step
            wire = []
            for k in range(11):
                t = k / 10
                wire += [x0 + step*t, top + 4*sag*t*(1-t)]
            self.create_line(wire, fill="#4a5a4a", width=max(1, s), tags="deco")
            for t in (0.14, 0.38, 0.62, 0.86):
                x = x0 + step*t
                y = top + 4*sag*t*(1-t)
                color = NY_LIGHTS[n % len(NY_LIGHTS)]
                item = self.create_oval(x - 3*s, y, x + 3*s, y + 8*s,
                                        fill=color, outline="", tags="deco")
                self._bulbs.append((item, color, color_fade(color, COLOR_BG, 5)[2]))
                n += 1

    def on_layout(self):
        """Для наследников: дорисовать своё после построения."""

    def on_frame(self, frame_no):
        """Для наследников: своя анимация."""

    def burst(self, x, y, count=60):
        """Снежный взрыв из точки (x, y)."""
        s = self.s
        for _ in range(count):
            angle = random.uniform(0, 2*math.pi)
            speed = random.uniform(2, 9) * s
            r = random.uniform(1.2, 3.2) * s
            item = self.create_oval(x-r, y-r, x+r, y+r, fill="#ffffff", outline="", tags="burst")
            self._burst.append([item, speed*math.cos(angle), speed*math.sin(angle),
                                random.randint(18, 34)])

    # ── анимация ──
    def _tick(self):
        try:
            if not self.winfo_exists():
                return
            if not self.winfo_viewable():          # окно в трее — не тратим процессор
                self._job = self.after(500, self._tick)
                return
            self._frame_no += 1
            for flake in self._flakes:
                item, x, y, r, speed, phase = flake
                y += speed
                x += math.sin(y / (18*self.s) + phase) * 0.35
                if y > self._ch + r:
                    y, x = -r, random.uniform(0, self._cw)
                flake[1], flake[2] = x, y
                self.coords(item, x-r, y-r, x+r, y+r)
            if self._frame_no % 14 == 0:
                shift = (self._frame_no // 14) % 2
                for i, (item, bright, dim) in enumerate(self._bulbs):
                    self.itemconfig(item, fill=bright if i % 2 == shift else dim)
            for p in self._burst[:]:
                item, vx, vy, life = p
                self.move(item, vx, vy)
                p[1], p[2], p[3] = vx*0.92, vy*0.92 + 0.15*self.s, life - 1
                if p[3] <= 0:
                    self.delete(item)
                    self._burst.remove(p)
            self.on_frame(self._frame_no)
            self._job = self.after(self.FRAME_MS, self._tick)
        except tk.TclError:
            self._job = None


class NewYearHeader(FestiveCanvas):
    """Шапка главного экрана: гирлянда, снег, заголовок и отсчёт."""

    def __init__(self, master, lang):
        super().__init__(master, height=128, width=386, snow=28, garland=True)
        self.lang = lang
        self._pulse = 0

    def on_layout(self):
        cx, s = self._cw / 2, self.s
        self.delete("title", "sub", "count")
        self.create_text(cx, 57*s, text="PROXIMITY", fill=PULSE_COLORS[self._pulse],
                         font=(FONT_NAME, -int(34*s), "bold"), tags="title")
        self.create_text(cx, 87*s, text="A G G R E G A T O R", fill="#6c6c7d",
                         font=(FONT_NAME, -int(11*s), "bold"), tags="sub")
        self.create_text(cx, 112*s, text=new_year_line(self.lang), fill="#ffffff",
                         font=(FONT_NAME, -int(14*s), "bold"), tags="count")

    def on_frame(self, frame_no):
        if frame_no % 4 == 0:
            self._pulse = (self._pulse + 1) % len(PULSE_COLORS)
            self.itemconfig("title", fill=PULSE_COLORS[self._pulse])
        if frame_no % 30 == 0:                     # дата могла смениться
            self.itemconfig("count", text=new_year_line(self.lang))

    def set_lang(self, lang):
        self.lang = lang
        self.itemconfig("count", text=new_year_line(lang))


class NewYearFooter(FestiveCanvas):
    """Низ главного экрана: сугроб, ёлки и подпись."""

    def __init__(self, master):
        super().__init__(master, height=48, width=382, snow=14, ground=True,
                         trees=((0.08, 40), (0.18, 28), (0.82, 28), (0.92, 40)))

    def on_layout(self):
        self.create_text(self._cw / 2, self._ch - 25*self.s, text="by shprot", fill="#8a8a9c",
                         font=(FONT_NAME, -int(11*self.s), "italic"), tags="deco")


def tree_strip(parent, bg, height=38):
    """Три маленькие ёлки для шапок и подвалов окон."""
    return FestiveCanvas(parent, height=height, width=140, bg=bg,
                         trees=((0.27, height*0.60), (0.50, height*0.80), (0.73, height*0.60)))


NY_POPUP_HEAD  = 33     # гирлянда сверху всплывающего окна
NY_POPUP_FOOT  = 35     # сугроб с ёлками снизу
NY_POPUP_EXTRA = NY_POPUP_HEAD + NY_POPUP_FOOT


def popup_extra():
    """Насколько выше делать всплывающее окно, чтобы поместились украшения."""
    return NY_POPUP_EXTRA if NEW_YEAR else 0


def decorate_popup(frame):
    """Гирлянда, снег и ёлки в рамке окна. Вызывать до упаковки остального содержимого."""
    if not NEW_YEAR:
        return
    FestiveCanvas(frame, height=28, width=280, snow=16, garland=True
                  ).pack(side="top", fill="x", padx=14, pady=(5, 0))
    FestiveCanvas(frame, height=30, width=280, snow=10, ground=True,
                  trees=((0.10, 27), (0.21, 19), (0.79, 19), (0.90, 27))
                  ).pack(side="bottom", fill="x", padx=14, pady=(0, 5))


def popup_intro_canvas(window, width, height):
    """Холст для вступительной анимации окна; в новогодней теме — со снегом и ёлками."""
    if NEW_YEAR:
        return FestiveCanvas(window, height=height, width=width, bg=COLOR_BG, snow=45,
                             garland=True, ground=True,
                             trees=((0.09, 52), (0.21, 36), (0.79, 36), (0.91, 52)))
    return ctk.CTkCanvas(window, bg=COLOR_BG, highlightthickness=0, width=width, height=height)


class BubbleBackground(ctk.CTkCanvas):
    def __init__(self, master, **kwargs):
        super().__init__(master, bg=COLOR_BG, highlightthickness=0, **kwargs)
        self.bubbles   = []
        self.animating = False
        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, event):
        self.width  = event.width
        self.height = event.height
        if not self.bubbles:
            self._fill()

    def _fill(self):
        for _ in range(90 if NEW_YEAR else 30):
            self._spawn(init=True)

    def reset(self):
        """Перестроить фон после смены темы."""
        self.delete("all")
        self.bubbles.clear()
        self._fill()

    def _spawn(self, init=False):
        if NEW_YEAR:
            r = random.randint(1, 4)
            x = random.randint(0, max(100, getattr(self, "width", 300)))
            y = random.randint(0, getattr(self, "height", 500)) if init else -random.randint(5, 60)
            color = random.choice(["#ffffff", "#ffffff", "#dfe6ee", "#a9b0bc"])
            core_id = self.create_oval(x-r, y-r, x+r, y+r, fill=color, outline="")
            self.bubbles.append({
                "glow_id": None, "core_id": core_id, "x": x, "y": y, "r": r,
                "speed": -random.uniform(0.4, 0.5 + r*0.35),   # минус — падает вниз
                "color": color, "swing_offset": random.uniform(0, 10),
                "push_x": 0.0, "push_y": 0.0,
            })
            return
        size  = random.randint(12, 30)
        x     = random.randint(10, max(100, getattr(self, "width",  300) - 10))
        y     = random.randint(10, getattr(self, "height", 500)) if init else getattr(self, "height", 500) + random.randint(10, 60)
        r     = size // 2
        color = random.choice([COLOR_MAIN, COLOR_SECONDARY, "#00c8d4"])

        glow_id = self.create_oval(x-r-2, y-r-2, x+r+2, y+r+2, outline=color, width=1)
        core_id = self.create_oval(x-r,   y-r,   x+r,   y+r,   fill="#0c0d14", outline="")

        self.bubbles.append({
            "glow_id":      glow_id,
            "core_id":      core_id,
            "x": x, "y": y, "r": r,
            "speed":        random.uniform(0.3, 1.0),
            "color":        color,
            "swing_offset": random.uniform(0, 10),
            "push_x":       0.0,
            "push_y":       0.0,
        })

    def start_animation(self):
        if not self.animating:
            self.animating = True
            self._loop()

    def stop_animation(self):
        self.animating = False

    def _loop(self):
        if not self.animating:
            return
        for b in self.bubbles[:]:
            b["y"] -= b["speed"]
            b["x"] += math.sin(b["y"] / 40.0 + b["swing_offset"]) * 0.25

            if b["push_x"] or b["push_y"]:
                b["x"] += b["push_x"]
                b["y"] += b["push_y"]
                b["push_x"] *= 0.82
                b["push_y"] *= 0.82
                if abs(b["push_x"]) < 0.05: b["push_x"] = 0.0
                if abs(b["push_y"]) < 0.05: b["push_y"] = 0.0

            r = b["r"]
            if b["glow_id"] is not None:
                self.coords(b["glow_id"], b["x"]-r-2, b["y"]-r-2, b["x"]+r+2, b["y"]+r+2)
            self.coords(b["core_id"], b["x"]-r,   b["y"]-r,   b["x"]+r,   b["y"]+r)
            snow_gone = b["glow_id"] is None and b["y"] > getattr(self, "height", 500) + r
            bubble_gone = b["glow_id"] is not None and b["y"] < -r * 2
            if snow_gone or bubble_gone:
                if b["glow_id"] is not None:
                    self.delete(b["glow_id"])
                self.delete(b["core_id"])
                self.bubbles.remove(b)
                self._spawn(init=False)
        self.after(16, self._loop)

    def trigger_shockwave(self, origin_x=None, origin_y=None):
        if origin_x is None:
            origin_x = getattr(self, "width", 400) - 40
        if origin_y is None:
            origin_y = 40

        wave_color = "#ffffff" if NEW_YEAR else COLOR_ACCENT
        ring_id  = self.create_oval(origin_x, origin_y, origin_x, origin_y,
                                    outline=wave_color, width=3)
        colors   = color_fade(wave_color, COLOR_BG, 24)
        MAX_R    = 620
        SPEED    = 26
        state    = {"r": 0, "hit": set()}

        def step():
            try:
                if not self.winfo_exists():
                    return
            except Exception:
                return

            state["r"] += SPEED
            r = state["r"]
            fade_idx = min(23, int((r / MAX_R) * 23))
            try:
                self.coords(ring_id, origin_x-r, origin_y-r, origin_x+r, origin_y+r)
                self.itemconfig(ring_id, outline=colors[fade_idx])
            except Exception:
                return

            for b in self.bubbles:
                bid = id(b)
                if bid in state["hit"]:
                    continue
                dx, dy = b["x"] - origin_x, b["y"] - origin_y
                dist = math.hypot(dx, dy)
                if dist <= r:
                    state["hit"].add(bid)
                    if dist > 1:
                        nx, ny = dx / dist, dy / dist
                    else:
                        nx, ny = random.uniform(-1, 1), random.uniform(-1, 1)
                    b["push_x"] += nx * 30
                    b["push_y"] += ny * 30

            if r < MAX_R:
                self.after(16, step)
            else:
                try:
                    self.delete(ring_id)
                except Exception:
                    pass
        step()


class UpdateNotificationWindow(ctk.CTkToplevel):
    def __init__(self, parent, lang, update_data):
        super().__init__(parent)
        self.title(LOCALES[lang]["upd_title"])

        WIN_W, WIN_H = 380, 340 + popup_extra()
        self.geometry(f"{WIN_W}x{WIN_H}")
        self.configure(fg_color=COLOR_BG)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.attributes("-alpha", 0.0)

        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width()  - WIN_W) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - WIN_H) // 2
        self.geometry(f"+{x}+{y}")

        if os.path.exists(ICON_PATH):
            self.after(200, lambda: self.iconbitmap(ICON_PATH))

        release_url  = update_data.get("release_url",  "https://github.com/shprttx/Proximity/releases")
        download_url = update_data.get("download_url", release_url)
        expected_sha256 = update_data.get("sha256", "")

        self._canvas = popup_intro_canvas(self, WIN_W, WIN_H)
        self._canvas.place(x=0, y=0, relwidth=1, relheight=1)

        self._content = ctk.CTkFrame(self, fg_color=COLOR_FRAME, corner_radius=16,
                                     border_color=COLOR_MAIN, border_width=2)
        decorate_popup(self._content)

        ctk.CTkLabel(self._content, text=LOCALES[lang]["upd_title"],
                     font=(FONT_NAME, 18, "bold"), text_color=COLOR_MAIN
                     ).pack(pady=(18, 4))

        ctk.CTkLabel(self._content, text=LOCALES[lang]["upd_msg"],
                     font=(FONT_NAME, 13, "bold"), justify="center", text_color="#e0e0e0"
                     ).pack(pady=(0, 4))

        ctk.CTkLabel(self._content, text=LOCALES[lang]["upd_warn"],
                     font=(FONT_NAME, 11, "bold"), justify="center", text_color="#ffffff"
                     ).pack(pady=(0, 12))

        btn_auto = ctk.CTkButton(
            self._content, text=LOCALES[lang]["upd_auto_btn"],
            fg_color="transparent", border_width=2, border_color=COLOR_MAIN,
            hover_color=COLOR_ACCENT_HOVER, corner_radius=10, text_color=COLOR_MAIN,
            font=(FONT_NAME, 12, "bold"), height=34,
            command=lambda u=download_url, h=expected_sha256: [play_ui_sound("click"), self.destroy(), parent._launch_auto_update(u, h)]
        )
        btn_auto.bind("<Enter>", lambda e: btn_auto.configure(text_color="#ffffff"))
        btn_auto.bind("<Leave>", lambda e: btn_auto.configure(text_color=COLOR_MAIN))
        btn_auto.pack(pady=(0, 8), fill="x", padx=30)

        btn_site = ctk.CTkButton(
            self._content, text=LOCALES[lang]["btn_upd_site"],
            fg_color="transparent", border_width=2, border_color=COLOR_MAIN,
            hover_color=COLOR_ACCENT_HOVER, corner_radius=10, text_color=COLOR_MAIN,
            font=(FONT_NAME, 12, "bold"), height=34,
            command=lambda u=download_url: [play_ui_sound("click"), webbrowser.open(u)]
        )
        btn_site.bind("<Enter>", lambda e: btn_site.configure(text_color="#ffffff"))
        btn_site.bind("<Leave>", lambda e: btn_site.configure(text_color=COLOR_MAIN))
        btn_site.pack(pady=3, fill="x", padx=30)

        btn_gh = ctk.CTkButton(
            self._content, text=LOCALES[lang]["btn_upd_gh"],
            fg_color="#12121e", border_width=1, border_color=COLOR_BORDER,
            hover_color=COLOR_SECONDARY, corner_radius=10, text_color="#ffffff",
            font=(FONT_NAME, 12, "bold"), height=34,
            command=lambda u=release_url: [play_ui_sound("click"), webbrowser.open(u)]
        )
        btn_gh.pack(pady=3, fill="x", padx=30)

        self._pulse_colors = PULSE_COLORS
        self._pulse_step   = 0
        self._pulsing      = False
        self.after(80, self._fade_in)


    def _fade_in(self, alpha=0.0):
        alpha = min(alpha + 0.07, 1.0)
        self.attributes("-alpha", alpha)
        if alpha < 1.0:
            self.after(14, lambda: self._fade_in(alpha))
        else:
            self._anim_line()

    def _anim_line(self):
        cx, cy = 190, 150 + popup_extra() // 2
        line   = self._canvas.create_line(cx, cy, cx, cy, fill=COLOR_MAIN, width=2)
        self._line_id = line
        def grow(w=0):
            if not self._alive(): return
            if w < 130:
                self._canvas.coords(line, cx-w, cy, cx+w, cy)
                self.after(8, lambda: grow(w+7))
            else:
                self._canvas.coords(line, cx-130, cy, cx+130, cy)
                self._fade_title()
        grow()

    def _fade_title(self):
        self._pulsing = True
        self._pulse_loop()
        cx, cy = 190, 150 + popup_extra() // 2
        colors = color_fade(COLOR_BG, COLOR_MAIN, 28)
        glows  = color_fade(COLOR_BG, COLOR_GLOW, 28)
        def step(i=0):
            if not self._alive(): return
            if i < len(colors):
                self._canvas.delete("upd_title")
                for dx, dy in [(-1,0),(1,0),(0,-1),(0,1)]:
                    self._canvas.create_text(cx+dx, cy-24+dy, text="UPDATE", fill=glows[i],
                                             font=(FONT_NAME, 24, "bold"), tags="upd_title")
                self._canvas.create_text(cx, cy-24, text="UPDATE", fill=colors[i],
                                         font=(FONT_NAME, 24, "bold"), tags="upd_title")
                self.after(14, lambda: step(i+1))
            else:
                self._fade_subtitle()
        step()

    def _fade_subtitle(self):
        cx, cy = 190, 150 + popup_extra() // 2
        colors = color_fade(COLOR_BG, "#ffffff", 25)
        def step(i=0):
            if not self._alive(): return
            if i < len(colors):
                self._canvas.delete("upd_sub")
                self._canvas.create_text(cx, cy+24, text="AVAILABLE", fill=colors[i],
                                         font=(FONT_NAME, 14, "bold"), tags="upd_sub")
                self.after(14, lambda: step(i+1))
            else:
                self.after(1200, self._fade_out_and_show_content)
        step()

    def _pulse_loop(self):
        if not self._pulsing or not self._alive(): return
        cx, cy = 190, 150 + popup_extra() // 2
        self._pulse_step = (self._pulse_step + 1) % len(self._pulse_colors)
        color = self._pulse_colors[self._pulse_step]
        glow  = color_fade(color, COLOR_BG, 5)[1]
        try:
            self._canvas.delete("upd_title")
            for dx, dy in [(-1,0),(1,0),(0,-1),(0,1)]:
                self._canvas.create_text(cx+dx, cy-24+dy, text="UPDATE", fill=glow,
                                         font=(FONT_NAME, 24, "bold"), tags="upd_title")
            self._canvas.create_text(cx, cy-24, text="UPDATE", fill=color,
                                     font=(FONT_NAME, 24, "bold"), tags="upd_title")
        except Exception:
            pass
        self.after(140, self._pulse_loop)

    def _fade_out_and_show_content(self):
        self._pulsing = False
        cx, cy  = 190, 150 + popup_extra() // 2
        color   = self._pulse_colors[self._pulse_step]
        c_title = color_fade(color,     COLOR_BG, 22)
        c_sub   = color_fade("#ffffff", COLOR_BG, 22)
        c_line  = color_fade(COLOR_MAIN,COLOR_BG, 22)
        def step(i=0):
            if not self._alive(): return
            if i < 22:
                glow = color_fade(color, COLOR_BG, 5)[1]
                self._canvas.delete("upd_title")
                for dx, dy in [(-1,0),(1,0),(0,-1),(0,1)]:
                    self._canvas.create_text(cx+dx, cy-24+dy, text="UPDATE", fill=glow,
                                             font=(FONT_NAME, 24, "bold"), tags="upd_title")
                self._canvas.create_text(cx, cy-24, text="UPDATE", fill=c_title[i],
                                         font=(FONT_NAME, 24, "bold"), tags="upd_title")
                self._canvas.delete("upd_sub")
                self._canvas.create_text(cx, cy+24, text="AVAILABLE", fill=c_sub[i],
                                         font=(FONT_NAME, 14, "bold"), tags="upd_sub")
                self._canvas.itemconfig(self._line_id, fill=c_line[i])
                self.after(14, lambda: step(i+1))
            else:
                self._canvas.place_forget()
                self._content.place(x=0, y=0, relwidth=1, relheight=1)
        step()

    def _alive(self):
        try:
            return self.winfo_exists()
        except Exception:
            return False


class EngineUpdateWindow(ctk.CTkToplevel):
    def __init__(self, parent, lang, engines):
        super().__init__(parent)
        self.title(LOCALES[lang]["eng_upd_title"])

        WIN_W, WIN_H = 380, 320 + popup_extra()
        self.geometry(f"{WIN_W}x{WIN_H}")
        self.configure(fg_color=COLOR_BG)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.attributes("-alpha", 0.0)

        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width()  - WIN_W) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - WIN_H) // 2
        self.geometry(f"+{x}+{y}")

        if os.path.exists(ICON_PATH):
            self.after(200, lambda: self.iconbitmap(ICON_PATH))

        content = ctk.CTkFrame(self, fg_color=COLOR_FRAME, corner_radius=16,
                               border_color=COLOR_MAIN, border_width=2)
        content.pack(fill="both", expand=True, padx=12, pady=12)
        decorate_popup(content)

        ctk.CTkLabel(content, text=LOCALES[lang]["eng_upd_title"],
                     font=(FONT_NAME, 17, "bold"), text_color=COLOR_MAIN
                     ).pack(pady=(16, 4))

        ctk.CTkLabel(content, text=LOCALES[lang]["eng_upd_msg"],
                     font=(FONT_NAME, 12), justify="center", text_color="#cccccc",
                     wraplength=300
                     ).pack(pady=(0, 10))

        list_frame = ctk.CTkFrame(content, fg_color="#12121e", corner_radius=10)
        list_frame.pack(fill="x", padx=24, pady=(0, 14))
        for engine in engines:
            row = ctk.CTkFrame(list_frame, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=6)
            ctk.CTkLabel(row, text=engine["name"], font=(FONT_NAME, 12, "bold"),
                        text_color="#e8e8e8", anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=f"v{engine['version']}", font=(FONT_NAME, 11),
                        text_color=COLOR_MAIN, anchor="e").pack(side="right")

        btn_update = ctk.CTkButton(
            content, text=LOCALES[lang]["eng_upd_btn"],
            fg_color="transparent", border_width=2, border_color=COLOR_MAIN,
            hover_color=COLOR_ACCENT_HOVER, corner_radius=10, text_color=COLOR_MAIN,
            font=(FONT_NAME, 12, "bold"), height=34,
            command=lambda: [play_ui_sound("click"), self.destroy(), parent._launch_engine_updates(engines)]
        )
        btn_update.bind("<Enter>", lambda e: btn_update.configure(text_color="#ffffff"))
        btn_update.bind("<Leave>", lambda e: btn_update.configure(text_color=COLOR_MAIN))
        btn_update.pack(pady=(0, 8), fill="x", padx=30)

        btn_later = ctk.CTkButton(
            content, text=LOCALES[lang]["eng_upd_later"],
            fg_color="#12121e", border_width=1, border_color=COLOR_BORDER,
            hover_color=COLOR_SECONDARY, corner_radius=10, text_color="#999aaa",
            font=(FONT_NAME, 11), height=30,
            command=lambda: [play_ui_sound("click"), self.destroy()]
        )
        btn_later.pack(pady=(0, 2), fill="x", padx=30)

        self.after(80, self._fade_in)

    def _fade_in(self, alpha=0.0):
        alpha = min(alpha + 0.07, 1.0)
        try:
            self.attributes("-alpha", alpha)
        except Exception:
            return
        if alpha < 1.0:
            self.after(14, lambda: self._fade_in(alpha))


class EngineUpdateProgressWindow(ctk.CTkToplevel):
    def __init__(self, parent, lang, engines):
        super().__init__(parent)
        self._lang = lang
        self.title(LOCALES[lang]["eng_upd_title"])
        WIN_W, WIN_H = 360, 190 + popup_extra()
        self.geometry(f"{WIN_W}x{WIN_H}")
        self.configure(fg_color=COLOR_BG)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", lambda: None)

        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width()  - WIN_W) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - WIN_H) // 2
        self.geometry(f"+{x}+{y}")

        if os.path.exists(ICON_PATH):
            self.after(200, lambda: self.iconbitmap(ICON_PATH))

        frame = ctk.CTkFrame(self, fg_color=COLOR_FRAME, corner_radius=16,
                             border_color=COLOR_MAIN, border_width=2)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        decorate_popup(frame)

        ctk.CTkLabel(frame, text=LOCALES[lang]["eng_upd_title"],
                     font=(FONT_NAME, 15, "bold"), text_color=COLOR_MAIN
                     ).pack(pady=(18, 10))

        self._status_label = ctk.CTkLabel(
            frame, text=LOCALES[lang]["eng_upd_downloading"],
            font=(FONT_NAME, 12), text_color="#cccccc")
        self._status_label.pack(pady=(0, 14))

        self._bar = ctk.CTkProgressBar(frame, progress_color=COLOR_MAIN,
                                       fg_color="#12121e", height=14, corner_radius=7,
                                       mode="indeterminate")
        self._bar.pack(fill="x", padx=30)
        self._bar.start()

    def set_status(self, index, total, name):
        try:
            self._status_label.configure(
                text=f"{LOCALES[self._lang]['eng_upd_downloading']} ({index+1}/{total}) — {name}")
        except Exception:
            pass

    def finish(self, success):
        try:
            self._bar.stop()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
        if success:
            play_ui_sound("click")
        else:
            play_ui_sound("warning")


class NoticeWindow(ctk.CTkToplevel):
    def __init__(self, parent, lang, notice_data, on_dismiss=None, on_close_show_next=None):
        super().__init__(parent)
        self._on_dismiss         = on_dismiss
        self._on_close_show_next = on_close_show_next

        title = pick_localized(notice_data.get("title"), lang) or LOCALES[lang]["notice_title_default"]
        body  = pick_localized(notice_data.get("text"),  lang)

        self.title(title)
        accent = NY_RED if NEW_YEAR else COLOR_ACCENT
        self._accent = accent
        WIN_W, WIN_H = 380, 260 + popup_extra()
        self.geometry(f"{WIN_W}x{WIN_H}")
        self.configure(fg_color=COLOR_BG)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.attributes("-alpha", 0.0)

        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width()  - WIN_W) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - WIN_H) // 2
        self.geometry(f"+{x}+{y}")

        if os.path.exists(ICON_PATH):
            self.after(200, lambda: self.iconbitmap(ICON_PATH))

        self._canvas = popup_intro_canvas(self, WIN_W, WIN_H)
        self._canvas.place(x=0, y=0, relwidth=1, relheight=1)

        self._content = ctk.CTkFrame(self, fg_color=COLOR_FRAME, corner_radius=16,
                                     border_color=accent, border_width=2)
        decorate_popup(self._content)

        ctk.CTkLabel(self._content, text=title, font=(FONT_NAME, 17, "bold"),
                     text_color=accent, wraplength=320, justify="center"
                     ).pack(pady=(22, 8), padx=20)

        ctk.CTkLabel(self._content, text=body, font=(FONT_NAME, 12), justify="center",
                     text_color="#e0e0e0", wraplength=320
                     ).pack(pady=(0, 10), padx=20)

        btn_ok = ctk.CTkButton(
            self._content, text=LOCALES[lang]["notice_close"],
            fg_color="transparent", border_width=2, border_color=accent,
            hover_color="#3a0b16", corner_radius=10, text_color=accent,
            font=(FONT_NAME, 12, "bold"), height=34,
            command=self._close
        )
        btn_ok.bind("<Enter>", lambda e: btn_ok.configure(text_color="#ffffff"))
        btn_ok.bind("<Leave>", lambda e: btn_ok.configure(text_color=accent))
        btn_ok.pack(pady=(4, 20), fill="x", padx=30, side="bottom")

        self._pulse_colors = NY_LIGHTS if NEW_YEAR else ["#ff0844", "#ff2f5c", "#ff4d74", "#ff2f5c"]
        self._pulse_step   = 0
        self._pulsing      = False
        self.after(80, self._fade_in)


    def _fade_in(self, alpha=0.0):
        alpha = min(alpha + 0.14, 1.0)
        self.attributes("-alpha", alpha)
        if alpha < 1.0:
            self.after(14, lambda: self._fade_in(alpha))
        else:
            self._anim_line()

    def _anim_line(self):
        cx, cy = 190, 120 + popup_extra() // 2
        line = self._canvas.create_line(cx, cy, cx, cy, fill=self._accent, width=2)
        self._line_id = line
        def grow(w=0):
            if not self._alive(): return
            if w < 65:
                self._canvas.coords(line, cx-w, cy, cx+w, cy)
                self.after(8, lambda: grow(w+7))
            else:
                self._canvas.coords(line, cx-65, cy, cx+65, cy)
                self._fade_mark()
        grow()

    def _fade_mark(self):
        self._pulsing = True
        self._pulse_loop()
        cx, cy = 190, 120 + popup_extra() // 2
        colors = color_fade(COLOR_BG, self._accent, 14)
        glows  = color_fade(COLOR_BG, "#550018", 14)
        def step(i=0):
            if not self._alive(): return
            if i < len(colors):
                self._canvas.delete("notice_mark")
                for dx, dy in [(-1,0),(1,0),(0,-1),(0,1)]:
                    self._canvas.create_text(cx+dx, cy-24+dy, text="!", fill=glows[i],
                                             font=(FONT_NAME, 30, "bold"), tags="notice_mark")
                self._canvas.create_text(cx, cy-24, text="!", fill=colors[i],
                                         font=(FONT_NAME, 30, "bold"), tags="notice_mark")
                self.after(14, lambda: step(i+1))
            else:
                self.after(600, self._fade_out_and_show_content)
        step()

    def _pulse_loop(self):
        if not self._pulsing or not self._alive(): return
        cx, cy = 190, 120 + popup_extra() // 2
        self._pulse_step = (self._pulse_step + 1) % len(self._pulse_colors)
        color = self._pulse_colors[self._pulse_step]
        glow  = color_fade(color, COLOR_BG, 5)[1]
        try:
            self._canvas.delete("notice_mark")
            for dx, dy in [(-1,0),(1,0),(0,-1),(0,1)]:
                self._canvas.create_text(cx+dx, cy-24+dy, text="!", fill=glow,
                                         font=(FONT_NAME, 30, "bold"), tags="notice_mark")
            self._canvas.create_text(cx, cy-24, text="!", fill=color,
                                     font=(FONT_NAME, 30, "bold"), tags="notice_mark")
        except Exception:
            pass
        self.after(140, self._pulse_loop)

    def _fade_out_and_show_content(self):
        self._pulsing = False
        cx, cy  = 190, 120 + popup_extra() // 2
        color   = self._pulse_colors[self._pulse_step]
        c_mark  = color_fade(color,      COLOR_BG, 11)
        c_line  = color_fade(self._accent, COLOR_BG, 11)
        def step(i=0):
            if not self._alive(): return
            if i < 11:
                glow = color_fade(color, COLOR_BG, 5)[1]
                self._canvas.delete("notice_mark")
                for dx, dy in [(-1,0),(1,0),(0,-1),(0,1)]:
                    self._canvas.create_text(cx+dx, cy-24+dy, text="!", fill=glow,
                                             font=(FONT_NAME, 30, "bold"), tags="notice_mark")
                self._canvas.create_text(cx, cy-24, text="!", fill=c_mark[i],
                                         font=(FONT_NAME, 30, "bold"), tags="notice_mark")
                self._canvas.itemconfig(self._line_id, fill=c_line[i])
                self.after(14, lambda: step(i+1))
            else:
                self._canvas.place_forget()
                self._content.place(x=0, y=0, relwidth=1, relheight=1)
        step()

    def _alive(self):
        try:
            return self.winfo_exists()
        except Exception:
            return False

    def _close(self):
        play_ui_sound("click")
        if self._on_dismiss:
            try:
                self._on_dismiss()
            except Exception:
                pass
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()
        if self._on_close_show_next:
            try:
                self._on_close_show_next()
            except Exception:
                pass


class CustomWarningWindow(ctk.CTkToplevel):
    def __init__(self, parent, lang, callback_yes, callback_no):
        super().__init__(parent)
        self.title(LOCALES[lang]["warn_title"])
        win_h = 240 + popup_extra()
        self.geometry(f"420x{win_h}")
        self.configure(fg_color=COLOR_BG)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width()  - 420) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - win_h) // 2
        self.geometry(f"+{x}+{y}")

        if os.path.exists(ICON_PATH):
            self.after(200, lambda: self.iconbitmap(ICON_PATH))

        frame = ctk.CTkFrame(self, fg_color=COLOR_FRAME, corner_radius=16,
                             border_color=COLOR_MAIN, border_width=2)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        decorate_popup(frame)

        ctk.CTkLabel(frame, text=LOCALES[lang]["warn_msg_bold"],
                     font=(FONT_NAME, 14, "bold"), text_color=COLOR_MAIN
                     ).pack(pady=(15, 6))

        ctk.CTkLabel(frame, text=LOCALES[lang]["warn_msg_norm"],
                     font=(FONT_NAME, 11), justify="center", text_color="#cccccc"
                     ).pack(pady=(0, 15))

        btn_yes = ctk.CTkButton(
            frame, text=LOCALES[lang]["btn_yes"],
            fg_color="transparent", border_width=2, border_color=COLOR_MAIN,
            hover_color=COLOR_ACCENT_HOVER, corner_radius=10, text_color=COLOR_MAIN,
            font=(FONT_NAME, 11, "bold"), height=32,
            command=callback_yes
        )
        btn_yes.bind("<Enter>", lambda e: btn_yes.configure(text_color="#ffffff"))
        btn_yes.bind("<Leave>", lambda e: btn_yes.configure(text_color=COLOR_MAIN))
        btn_yes.pack(pady=4, fill="x", padx=30)

        btn_no = ctk.CTkButton(
            frame, text=LOCALES[lang]["btn_no"],
            fg_color="#12121e", border_width=1, border_color=COLOR_BORDER,
            hover_color=COLOR_SECONDARY, corner_radius=10, text_color="#ffffff",
            font=(FONT_NAME, 11), height=32,
            command=callback_no
        )
        btn_no.pack(pady=4, fill="x", padx=30)

class ZprtxLauncherWindow(ctk.CTkToplevel):
    _SHIMMER_COLORS = ["#ff0844", "#ff2f5c", "#ff4d74", "#ff2f5c"]

    def __init__(self, parent, lang, callback_zprtx, callback_zapret, callback_cancel=None):
        super().__init__(parent)
        self.title(LOCALES[lang]["launcher_title"])
        WIN_W, WIN_H = 360, 148 + popup_extra()
        self.geometry(f"{WIN_W}x{WIN_H}")
        self.configure(fg_color=COLOR_BG)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width()  - WIN_W) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - WIN_H) // 2
        self.geometry(f"+{x}+{y}")

        if os.path.exists(ICON_PATH):
            self.after(200, lambda: self.iconbitmap(ICON_PATH))

        accent = NY_GREEN if NEW_YEAR else COLOR_ACCENT
        if NEW_YEAR:
            self._SHIMMER_COLORS = NY_LIGHTS
        self._resolved   = False
        self._shimmering = True
        self.protocol("WM_DELETE_WINDOW", lambda: self._on_close(callback_cancel))

        frame = ctk.CTkFrame(self, fg_color=COLOR_FRAME, corner_radius=16,
                             border_color=accent, border_width=2)
        frame.pack(fill="both", expand=True, padx=10, pady=10)
        decorate_popup(frame)
        self._frame_border_step = 0
        self._frame = frame

        ctk.CTkLabel(frame, text=LOCALES[lang]["launcher_question"],
                     font=(FONT_NAME, 13, "bold"), text_color=accent
                     ).pack(pady=(14, 10))

        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(pady=(0, 14))

        self._choice_borders = []

        def _make_choice(main_text, sub_text, callback, phase):
            wrap = ctk.CTkFrame(row, fg_color="transparent")
            wrap.pack(side="left", padx=10)

            def _run():
                self._resolved = True
                self._shimmering = False
                self.destroy()
                if callback:
                    callback()

            btn = ctk.CTkButton(
                wrap, text=main_text, width=108,
                fg_color="transparent", border_width=2, border_color=accent,
                hover_color=COLOR_ACCENT_HOVER if NEW_YEAR else "#3a0b16", corner_radius=10, text_color=accent,
                font=(FONT_NAME, 13, "bold"), height=34,
                command=_run
            )
            btn.bind("<Enter>", lambda e: btn.configure(text_color="#ffffff"))
            btn.bind("<Leave>", lambda e: btn.configure(text_color=accent))
            btn.pack()
            self._choice_borders.append((btn, phase))

            ctk.CTkLabel(wrap, text=sub_text, font=(FONT_NAME, 9),
                         text_color="#888899").pack(pady=(3, 0))

        _make_choice(LOCALES[lang]["launcher_zprtx_btn"],  LOCALES[lang]["launcher_zprtx_sub"],  callback_zprtx, 0)
        _make_choice(LOCALES[lang]["launcher_zapret_btn"], LOCALES[lang]["launcher_zapret_sub"], callback_zapret, 2)

        self._shimmer_loop()

    def _shimmer_loop(self):
        if not self._shimmering or not self.winfo_exists():
            return
        n = len(self._SHIMMER_COLORS)
        self._frame_border_step = (self._frame_border_step + 1) % n
        try:
            self._frame.configure(border_color=self._SHIMMER_COLORS[self._frame_border_step])
            for btn, phase in self._choice_borders:
                idx = (self._frame_border_step + phase) % n
                btn.configure(border_color=self._SHIMMER_COLORS[idx])
        except Exception:
            pass
        self.after(160, self._shimmer_loop)

    def _on_close(self, callback_cancel):
        self._shimmering = False
        self.destroy()
        if not self._resolved and callback_cancel:
            callback_cancel()

class AutoUpdateWindow(ctk.CTkToplevel):
    def __init__(self, parent, lang):
        super().__init__(parent)
        self.title(LOCALES[lang]["upd_auto_win_title"])
        WIN_W, WIN_H = 360, 190 + popup_extra()
        self.geometry(f"{WIN_W}x{WIN_H}")
        self.configure(fg_color=COLOR_BG)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", lambda: None)

        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width()  - WIN_W) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - WIN_H) // 2
        self.geometry(f"+{x}+{y}")

        if os.path.exists(ICON_PATH):
            self.after(200, lambda: self.iconbitmap(ICON_PATH))

        frame = ctk.CTkFrame(self, fg_color=COLOR_FRAME, corner_radius=16,
                             border_color=COLOR_MAIN, border_width=2)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        decorate_popup(frame)

        ctk.CTkLabel(frame, text=LOCALES[lang]["upd_auto_win_title"],
                     font=(FONT_NAME, 15, "bold"), text_color=COLOR_MAIN
                     ).pack(pady=(18, 10))

        self._status_label = ctk.CTkLabel(
            frame, text=LOCALES[lang]["upd_auto_downloading"],
            font=(FONT_NAME, 12), text_color="#cccccc")
        self._status_label.pack(pady=(0, 14))

        self._bar = ctk.CTkProgressBar(frame, progress_color=COLOR_MAIN,
                                       fg_color="#12121e", height=14, corner_radius=7)
        self._bar.set(0.0)
        self._bar.pack(fill="x", padx=30)

        self._pct_label = ctk.CTkLabel(frame, text="0%",
                     font=(FONT_NAME, 11, "bold"), text_color=COLOR_MAIN)
        self._pct_label.pack(pady=(8, 0))

    def set_progress(self, fraction):
        try:
            fraction = max(0.0, min(1.0, fraction))
            self._bar.set(fraction)
            self._pct_label.configure(text=f"{int(fraction * 100)}%")
        except Exception:
            pass

    def set_status(self, text):
        try:
            self._status_label.configure(text=text)
        except Exception:
            pass

class SimpleInfoWindow(ctk.CTkToplevel):
    def __init__(self, parent, lang, title, message, accent=None):
        super().__init__(parent)
        accent = accent or COLOR_MAIN
        if NEW_YEAR and accent == COLOR_ACCENT:
            accent = NY_RED
        self.title(title)
        WIN_W, WIN_H = 380, 210 + popup_extra()
        self.geometry(f"{WIN_W}x{WIN_H}")
        self.configure(fg_color=COLOR_BG)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width()  - WIN_W) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - WIN_H) // 2
        self.geometry(f"+{x}+{y}")

        if os.path.exists(ICON_PATH):
            self.after(200, lambda: self.iconbitmap(ICON_PATH))

        frame = ctk.CTkFrame(self, fg_color=COLOR_FRAME, corner_radius=16,
                             border_color=accent, border_width=2)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        decorate_popup(frame)

        ctk.CTkLabel(frame, text=title, font=(FONT_NAME, 14, "bold"),
                     text_color=accent, wraplength=320, justify="center"
                     ).pack(pady=(18, 6), padx=16)

        ctk.CTkLabel(frame, text=message, font=(FONT_NAME, 11), justify="center",
                     text_color="#cccccc", wraplength=320).pack(pady=(0, 16), padx=16)

        btn_ok = ctk.CTkButton(
            frame, text=LOCALES[lang]["notice_close"],
            fg_color="transparent", border_width=2, border_color=accent,
            hover_color=COLOR_ACCENT_HOVER, corner_radius=10, text_color=accent,
            font=(FONT_NAME, 11, "bold"), height=32,
            command=self.destroy
        )
        btn_ok.bind("<Enter>", lambda e: btn_ok.configure(text_color="#ffffff"))
        btn_ok.bind("<Leave>", lambda e: btn_ok.configure(text_color=accent))
        btn_ok.pack(pady=4, fill="x", padx=30, side="bottom")


class ProximityApp(ctk.CTk):

    def __init__(self):
        super().__init__()
        self.current_lang = "RU"
        self.title("Proximity")
        self.configure(fg_color=COLOR_BG)
        self.resizable(False, False)

        self.pulse_step = 0

        if os.path.exists(ICON_PATH):
            self.after(200, lambda: self.iconbitmap(ICON_PATH))

        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.bind("<Unmap>", self._on_minimize)

        try:
            already_running = get_running_service_keys()
        except Exception:
            already_running = set()

        self.var_happ  = ctk.StringVar(value="on" if "happ"  in already_running else "off")
        self.var_tg    = ctk.StringVar(value="on" if "tg"    in already_running else "off")
        self.var_zprtx = ctk.StringVar(value="on" if "zprtx" in already_running else "off")
        self.var_warp  = ctk.StringVar(value="on" if "warp"  in already_running else "off")

        self.open_buttons   = {}
        self.switch_widgets = {}
        self.tray_icon      = None
        self.update_data    = None
        self.pending_notice = None
        self.pending_engine_updates = []
        self._auto_update_win = None
        self._engine_update_win = None
        self._popup_shown   = False
        self._ready_for_popup = False
        self._zprtx_proc    = None
        self._zapret_proc   = None
        self._panic_running = False

        _state = load_local_state()
        if _state.get("lang") in LOCALES:
            self.current_lang = _state["lang"]
        self.ny_header = None
        self.settings = {
            "newyear_theme":   _state.get("newyear_theme", True),
            "autostart":       _state.get("autostart", True),
            "start_minimized": _state.get("start_minimized", False),
            "confirm_close":   _state.get("confirm_close", True),
            "auto_launch":     _state.get("auto_launch", []),
            "auto_zprtx_choice": _state.get("auto_zprtx_choice", ""),   # "", "zprtx" или "zapret"
        }
        self.var_choice = {
            tool: ctk.StringVar(value="on" if self.settings["auto_zprtx_choice"] == tool else "off")
            for tool in ("zprtx", "zapret")
        }
        self._choice_switches = []
        apply_theme(self.settings["newyear_theme"])
        self.var_newyear        = ctk.StringVar(value="on" if self.settings["newyear_theme"]   else "off")
        self.var_autostart      = ctk.StringVar(value="on" if self.settings["autostart"]       else "off")
        self.var_start_min      = ctk.StringVar(value="on" if self.settings["start_minimized"] else "off")
        self.var_confirm_close  = ctk.StringVar(value="on" if self.settings["confirm_close"]   else "off")

        _auto_launch_set = set(self.settings["auto_launch"])
        self.var_auto_happ  = ctk.StringVar(value="on" if "happ"  in _auto_launch_set else "off")
        self.var_auto_tg    = ctk.StringVar(value="on" if "tg"    in _auto_launch_set else "off")
        self.var_auto_zprtx = ctk.StringVar(value="on" if "zprtx" in _auto_launch_set else "off")
        self.var_auto_warp  = ctk.StringVar(value="on" if "warp"  in _auto_launch_set else "off")

        _seed_test_patchnote()
        self._check_for_updates()

        w0, h0 = WINDOW_SIZE_NORMAL
        sw0, sh0 = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w0}x{h0}+{(sw0-w0)//2}+{(sh0-h0)//2}")
        self.attributes("-alpha", 0.0)
        self.deiconify()
        self._show_splash()


    def _check_for_updates(self):
        def fetch():
            try:
                req = urllib.request.Request(UPDATE_URL, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=8) as r:
                    data = json.loads(r.read().decode("utf-8"))
                    remote_version = data.get("app_version")
                    if remote_version and parse_version(remote_version) > parse_version(CURRENT_VERSION):
                        self.update_data = data

                    notice = data.get("notice")
                    if isinstance(notice, dict) and notice.get("id"):
                        state = load_local_state()
                        if state.get("last_seen_notice_id") != notice.get("id"):
                            self.pending_notice = notice

                    merge_remote_changelog(data.get("changelog"))

                    self.pending_engine_updates = diff_engine_updates(data.get("engines"))
            except Exception:
                pass
            finally:
                self.after(0, self._maybe_show_startup_popup)
                self.after(0, self._refresh_patchnotes_badge)
        threading.Thread(target=fetch, daemon=True).start()

    def _maybe_show_startup_popup(self):
        if self._popup_shown:
            return
        if not self._ready_for_popup:
            return
        if not (self.pending_notice or self.update_data or self.pending_engine_updates):
            return

        if self.tray_icon is not None or self.state() != "normal":
            self._bring_to_front()
            self.update_idletasks()

        if self.pending_notice:
            self._popup_shown = True
            NoticeWindow(self, self.current_lang, self.pending_notice,
                        on_dismiss=self._mark_notice_seen,
                        on_close_show_next=self._show_next_popup if (self.update_data or self.pending_engine_updates) else None)
        elif self.update_data:
            self._popup_shown = True
            UpdateNotificationWindow(self, self.current_lang, self.update_data)
        elif self.pending_engine_updates:
            self._popup_shown = True
            EngineUpdateWindow(self, self.current_lang, self.pending_engine_updates)

    def _show_next_popup(self):
        if self.update_data:
            UpdateNotificationWindow(self, self.current_lang, self.update_data)
        elif self.pending_engine_updates:
            EngineUpdateWindow(self, self.current_lang, self.pending_engine_updates)

    def _mark_notice_seen(self):
        notice = self.pending_notice
        if not notice:
            return
        state = load_local_state()
        state["last_seen_notice_id"] = notice.get("id")
        save_local_state(state)
        self.pending_notice = None


    def _launch_auto_update(self, download_url, expected_sha256=""):
        if not getattr(sys, "frozen", False):
            SimpleInfoWindow(self, self.current_lang,
                             LOCALES[self.current_lang]["upd_auto_win_title"],
                             LOCALES[self.current_lang]["upd_auto_devmode"],
                             accent=COLOR_ACCENT)
            return

        self._auto_update_win = AutoUpdateWindow(self, self.current_lang)
        threading.Thread(target=self._auto_update_worker,
                         args=(download_url, expected_sha256), daemon=True).start()

    def _auto_update_worker(self, download_url, expected_sha256=""):
        try:
            temp_dir = os.path.join(os.environ.get("TEMP") or tempfile.gettempdir(), "Proximity_update")
            os.makedirs(temp_dir, exist_ok=True)
            new_exe_path = os.path.join(temp_dir, "Proximity_new.exe")

            req = urllib.request.Request(download_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                total = int(resp.headers.get("Content-Length", 0) or 0)
                downloaded = 0
                chunk_size = 262144
                with open(new_exe_path, "wb") as f:
                    while True:
                        chunk = resp.read(chunk_size)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            pct = downloaded / total
                            self.after(0, lambda p=pct: self._auto_update_progress(p))


            if not os.path.exists(new_exe_path) or os.path.getsize(new_exe_path) < 1_000_000:
                raise RuntimeError("downloaded file looks invalid")

            expected = (expected_sha256 or "").strip().lower()
            digest = hashlib.sha256()
            with open(new_exe_path, "rb") as f:
                for chunk in iter(lambda: f.read(1048576), b""):
                    digest.update(chunk)
            if not expected or digest.hexdigest().lower() != expected:
                try:
                    os.remove(new_exe_path)
                except OSError:
                    pass
                raise RuntimeError("sha256 mismatch or missing -- refusing to install")


            try:
                os.remove(new_exe_path + ":Zone.Identifier")
            except OSError:
                pass

            lang = self.current_lang
            self.after(0, lambda: self._auto_update_status(LOCALES[lang]["upd_auto_restarting"]))
            self.after(400, lambda: self._finish_auto_update(new_exe_path))
        except Exception:
            self.after(0, self._auto_update_failed)

    def _auto_update_progress(self, fraction):
        if self._auto_update_win is not None:
            self._auto_update_win.set_progress(fraction)

    def _auto_update_status(self, text):
        if self._auto_update_win is not None:
            self._auto_update_win.set_status(text)

    def _finish_auto_update(self, new_exe_path):
        current_exe = os.path.abspath(sys.executable)
        pid = os.getpid()
        temp_dir = os.path.dirname(new_exe_path)
        bat_path = os.path.join(temp_dir, "apply_update.bat")

        bat_contents = (
            "@echo off\r\n"
            ":wait_loop\r\n"
            f'tasklist /FI "PID eq {pid}" 2>NUL | find "{pid}" >NUL\r\n'
            "if not errorlevel 1 (\r\n"
            "    timeout /t 1 /nobreak >NUL\r\n"
            "    goto wait_loop\r\n"
            ")\r\n"
            "\r\n"
            "for /l %%i in (1,1,15) do (\r\n"
            f'    move /Y "{new_exe_path}" "{current_exe}" >NUL 2>&1\r\n'
            "    if not errorlevel 1 goto done\r\n"
            "    timeout /t 1 /nobreak >NUL\r\n"
            ")\r\n"
            "\r\n"
            ":done\r\n"
            "timeout /t 2 /nobreak >NUL\r\n"
            f'start "" "{current_exe}"\r\n'
            'del "%~f0"\r\n'
        )

        try:
            with open(bat_path, "w", encoding="utf-8") as f:
                f.write(bat_contents)
            subprocess.Popen(["cmd.exe", "/c", bat_path], cwd=temp_dir,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        except Exception:
            self._auto_update_failed()
            return

        self._auto_update_exit_now()

    def _auto_update_exit_now(self):
        if self.var_happ.get()  == "on": self.toggle_happ (ctk.StringVar(value="off"))
        if self.var_tg.get()    == "on": self.toggle_tg   (ctk.StringVar(value="off"))
        if self.var_zprtx.get() == "on": self.toggle_zprtx(ctk.StringVar(value="off"))
        if self.var_warp.get()  == "on": self.toggle_warp (ctk.StringVar(value="off"))
        try:
            self.bg_canvas.stop_animation()
        except Exception:
            pass
        self.quit()

    def _auto_update_failed(self):
        if self._auto_update_win is not None:
            try:
                self._auto_update_win.destroy()
            except Exception:
                pass
            self._auto_update_win = None
        play_ui_sound("warning")
        SimpleInfoWindow(self, self.current_lang,
                         LOCALES[self.current_lang]["upd_auto_win_title"],
                         LOCALES[self.current_lang]["upd_auto_error"],
                         accent=COLOR_ACCENT)

    def _launch_engine_updates(self, engines):
        self._engine_update_win = EngineUpdateProgressWindow(self, self.current_lang, engines)
        threading.Thread(target=self._engine_update_worker, args=(engines,), daemon=True).start()

    def _stop_engine_for_update(self, key):
        if key == "tg":
            subprocess.run("taskkill /IM TgWsProxy_windows.exe /F", shell=True,
                           creationflags=CREATE_NO_WINDOW,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif key in ("zprtx", "zapret"):
            self._stop_zprtx()

    def _install_engine(self, engine):
        url = engine.get("url", "")
        expected = (engine.get("sha256") or "").strip().lower()
        if not url or not expected:
            return False

        temp_dir = os.path.join(os.environ.get("TEMP") or tempfile.gettempdir(), "Proximity_engine_update")
        os.makedirs(temp_dir, exist_ok=True)
        archive_path = os.path.join(temp_dir, f"{engine['key']}.zip")

        target_sub = engine.get("target") or engine["key"]
        target_dir = os.path.join(ENGINES_DIR, target_sub)
        staging    = target_dir + "_new"

        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                with open(archive_path, "wb") as f:
                    while True:
                        chunk = resp.read(262144)
                        if not chunk:
                            break
                        f.write(chunk)

            digest = hashlib.sha256()
            with open(archive_path, "rb") as f:
                for chunk in iter(lambda: f.read(1048576), b""):
                    digest.update(chunk)
            if digest.hexdigest().lower() != expected:
                return False

            shutil.rmtree(staging, ignore_errors=True)
            os.makedirs(staging, exist_ok=True)
            with zipfile.ZipFile(archive_path, "r") as zf:
                zf.extractall(staging)

            self._stop_engine_for_update(engine["key"])
            shutil.rmtree(target_dir, ignore_errors=True)
            os.replace(staging, target_dir)

            save_engine_version(engine["key"], engine["version"], target=target_sub)
            return True
        except Exception:
            return False
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            try:
                os.remove(archive_path)
            except OSError:
                pass

    def _engine_update_worker(self, engines):
        total = len(engines)
        updated = []
        failed = False
        try:
            for idx, engine in enumerate(engines):
                self.after(0, lambda i=idx, e=engine: self._engine_update_status(i, total, e["name"]))
                if self._install_engine(engine):
                    updated.append(engine["key"])
                else:
                    failed = True
        except Exception:
            failed = True
        self.after(0, lambda: self._engine_update_finished(not failed, updated))

    def _engine_update_status(self, index, total, name):
        if self._engine_update_win is not None:
            self._engine_update_win.set_status(index, total, name)

    def _engine_update_finished(self, success, updated=()):
        self.pending_engine_updates = []
        switch_for = {"tg": "tg", "zprtx": "zprtx", "zapret": "zprtx"}
        vars_by_key = {"tg": self.var_tg, "zprtx": self.var_zprtx}
        for key in updated:
            ui_key = switch_for.get(key)
            if ui_key and vars_by_key[ui_key].get() == "on":
                self._panic_mark_off(ui_key)
        if self._engine_update_win is not None:
            self._engine_update_win.finish(success)
            self._engine_update_win = None

    def _show_splash(self):
        W, H = 480, 300
        splash = ctk.CTkToplevel(self)
        splash.geometry(f"{W}x{H}")
        splash.overrideredirect(True)
        splash.configure(fg_color=COLOR_BG)
        splash.attributes("-topmost", True)

        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        splash.geometry(f"+{(sw-W)//2}+{(sh-H)//2}")
        splash.lift()
        splash.focus_force()

        if os.path.exists(ICON_PATH):
            splash.after(200, lambda: splash.iconbitmap(ICON_PATH))

        if NEW_YEAR:
            canvas = FestiveCanvas(splash, height=H, width=W, bg=COLOR_BG, snow=55, garland=True,
                                   trees=((0.08, 80), (0.18, 52), (0.82, 52), (0.92, 80)))
        else:
            canvas = ctk.CTkCanvas(splash, bg=COLOR_BG, highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        self.splash_canvas = canvas

        play_ui_sound("startup")

        cx, cy = W // 2, H // 2
        try:
            user = os.getlogin().title()
        except Exception:
            user = os.environ.get("USERNAME", "USER").title()
        welcome_text = f"WELCOME, {user.upper()}"

        line_id           = canvas.create_line(cx, cy, cx, cy, fill=COLOR_MAIN, width=2)
        pulse_step        = [0]
        current_state     = ["none"]

        def pulse_tick():
            try:
                if not splash.winfo_exists(): return
            except Exception:
                return
            if current_state[0] == "prox":
                pulse_step[0] = (pulse_step[0] + 1) % len(PULSE_COLORS)
                color = PULSE_COLORS[pulse_step[0]]
                glow  = color_fade(color, COLOR_BG, 5)[1]
                try:
                    canvas.delete("text_prox")
                    for dx, dy in [(-1,0),(1,0),(0,-1),(0,1)]:
                        canvas.create_text(cx+dx, cy-30+dy, text="PROXIMITY", fill=glow,
                                           font=(FONT_NAME, 26, "bold"), tags="text_prox")
                    canvas.create_text(cx, cy-30, text="PROXIMITY", fill=color,
                                       font=(FONT_NAME, 26, "bold"), tags="text_prox")
                except Exception:
                    pass
            splash.after(140, pulse_tick)

        def grow_line(w=0):
            try:
                if not splash.winfo_exists(): return
            except Exception:
                return
            if w < 150:
                canvas.coords(line_id, cx-w, cy, cx+w, cy)
                splash.after(10, lambda: grow_line(w+8))
            else:
                fade_in_prox()

        def fade_in_prox():
            colors = color_fade(COLOR_BG, COLOR_MAIN, 30)
            glows  = color_fade(COLOR_BG, COLOR_GLOW, 30)
            def step(i=0):
                try:
                    if not splash.winfo_exists(): return
                except Exception:
                    return
                if i < len(colors):
                    canvas.delete("text_prox")
                    for dx, dy in [(-1,0),(1,0),(0,-1),(0,1)]:
                        canvas.create_text(cx+dx, cy-30+dy, text="PROXIMITY", fill=glows[i],
                                           font=(FONT_NAME, 26, "bold"), tags="text_prox")
                    canvas.create_text(cx, cy-30, text="PROXIMITY", fill=colors[i],
                                       font=(FONT_NAME, 26, "bold"), tags="text_prox")
                    splash.after(16, lambda: step(i+1))
                else:
                    current_state[0] = "prox"
                    fade_in_welc()
            step()

        def fade_in_welc():
            colors = color_fade(COLOR_BG, "#ffffff", 30)
            def step(i=0):
                try:
                    if not splash.winfo_exists(): return
                except Exception:
                    return
                if i < len(colors):
                    canvas.delete("text_welc")
                    canvas.create_text(cx, cy+30, text=welcome_text, fill=colors[i],
                                       font=(FONT_NAME, 14, "bold"), tags="text_welc")
                    splash.after(16, lambda: step(i+1))
                else:
                    splash.after(1500, fade_out_all)
            step()

        def fade_out_all():
            current_state[0] = "none"
            cur_color  = PULSE_COLORS[pulse_step[0]]
            c_prox = color_fade(cur_color,  COLOR_BG, 25)
            c_glow = color_fade(color_fade(cur_color, COLOR_BG, 5)[1], COLOR_BG, 25)
            c_welc = color_fade("#ffffff",  COLOR_BG, 25)
            c_line = color_fade(COLOR_MAIN, COLOR_BG, 25)
            def step(i=0):
                try:
                    if not splash.winfo_exists(): return
                except Exception:
                    return
                if i < 25:
                    canvas.delete("text_prox", "text_welc")
                    for dx, dy in [(-1,0),(1,0),(0,-1),(0,1)]:
                        canvas.create_text(cx+dx, cy-30+dy, text="PROXIMITY", fill=c_glow[i],
                                           font=(FONT_NAME, 26, "bold"), tags="text_prox")
                    canvas.create_text(cx, cy-30, text="PROXIMITY", fill=c_prox[i],
                                       font=(FONT_NAME, 26, "bold"), tags="text_prox")
                    canvas.create_text(cx, cy+30, text=welcome_text, fill=c_welc[i],
                                       font=(FONT_NAME, 14, "bold"), tags="text_welc")
                    canvas.itemconfig(line_id, fill=c_line[i])
                    splash.after(16, lambda: step(i+1))
                else:
                    finish()
            step()

        def finish():
            try:
                splash.destroy()
            except Exception:
                pass
            self.update_idletasks()
            w, h = WINDOW_SIZE_NORMAL
            sw2, sh2 = self.winfo_screenwidth(), self.winfo_screenheight()
            self.geometry(f"{w}x{h}+{(sw2-w)//2}+{(sh2-h)//2}")
            self._build_main_ui()
            self._run_auto_launch_services()
            if self.settings.get("start_minimized"):
                self.attributes("-alpha", 1.0)
                self.withdraw()
                self._ready_for_popup = True
                threading.Thread(target=self._create_tray, daemon=True).start()
                self.after(300, self._maybe_show_startup_popup)
            else:
                self.deiconify()
                self._fade_in()

        pulse_tick()
        splash.after(200, grow_line)

    def _fade_in(self, alpha=0.0):
        alpha += 0.35
        self.attributes("-alpha", min(alpha, 1.0))
        if alpha < 1.0:
            self.after(5, lambda: self._fade_in(alpha))
        else:
            self._ready_for_popup = True
            self.after(200, self._maybe_show_startup_popup)

    def _animate_resize_to(self, target_w, target_h, on_done=None):
        self.update_idletasks()
        cur_x, cur_y = self.winfo_x(), self.winfo_y()
        cur_w, cur_h = self.winfo_width(), self.winfo_height()
        center_x = cur_x + cur_w // 2
        center_y = cur_y + cur_h // 2

        overlay = ctk.CTkFrame(self, fg_color="#000000", corner_radius=0, border_width=0)
        overlay.place(x=0, y=0, relwidth=1, relheight=1)
        overlay.lift()
        self.update_idletasks()

        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        new_x = center_x - target_w // 2
        new_y = center_y - target_h // 2
        new_x = max(0, min(new_x, sw - target_w))
        new_y = max(0, min(new_y, sh - target_h))
        self.geometry(f"{target_w}x{target_h}+{new_x}+{new_y}")
        self.update_idletasks()
        if on_done:
            on_done()
        self.update_idletasks()
        overlay.lift()
        self.after(60, overlay.destroy)


    def _build_main_ui(self):
        self.bg_canvas = BubbleBackground(self)
        self.bg_canvas.pack(fill="both", expand=True)
        self.bg_canvas.start_animation()

        self.main_container = ctk.CTkFrame(self, fg_color=COLOR_FRAME, corner_radius=20,
                                           border_width=1, border_color=COLOR_BORDER)
        self.main_container.place(relx=0.05, rely=0.04, relwidth=0.90, relheight=0.92)
        self.main_container.lift()

        self._populate_main_screen()

    def _populate_main_screen(self):
        for w in self.main_container.winfo_children():
            w.destroy()

        if NEW_YEAR:
            self.header = None
            self.ny_header = NewYearHeader(self.main_container, self.current_lang)
            self.ny_header.pack(padx=14, pady=(5, 0))
        else:
            self.ny_header = None
            self.header = ctk.CTkLabel(self.main_container,
                                       text=LOCALES[self.current_lang]["header"],
                                       font=(FONT_NAME, 34, "bold"), text_color=COLOR_MAIN)
            self.header.pack(pady=(40, 15))

            self.subheader = ctk.CTkLabel(self.main_container, text="A G G R E G A T O R",
                                          font=(FONT_NAME, 11, "bold"), text_color="#555566")
            self.subheader.pack(pady=(0, 4))

            self._animate_header()

        scroll_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        scroll_frame.pack(pady=10, padx=20, fill="both")

        self.sw_happ_widget  = self._create_switch(scroll_frame, LOCALES[self.current_lang]["sw_happ"],  self.toggle_happ,  self.var_happ,  "info_happ",  "happ")
        self.sw_tg_widget    = self._create_switch(scroll_frame, LOCALES[self.current_lang]["sw_tg"],    self.toggle_tg,    self.var_tg,    "info_tg",    "tg")
        self.sw_zprtx_widget = self._create_switch(scroll_frame, LOCALES[self.current_lang]["sw_zprtx"], self.toggle_zprtx, self.var_zprtx, "info_zprtx", "zprtx")
        self.sw_warp_widget  = self._create_switch(scroll_frame, LOCALES[self.current_lang]["sw_warp"],  self.toggle_warp,  self.var_warp,  "info_warp",  "warp")


        self._sync_open_buttons()

        self.btn_installer = self._create_button(self.main_container, LOCALES[self.current_lang]["btn_installer"], self.open_installer_window, is_accent=True, sound=None,
                                                 color=NY_GREEN if NEW_YEAR else None)
        self.btn_inst      = self._create_button(self.main_container, LOCALES[self.current_lang]["btn_pdf"],       self.open_instructions,
                                                 color=NY_RED if NEW_YEAR else None)
        self.btn_about     = self._create_button(self.main_container, LOCALES[self.current_lang]["btn_about"],     self.open_about,
                                                 color=NY_GOLD if NEW_YEAR else None)

        if NEW_YEAR:
            NewYearFooter(self.main_container).pack(side="bottom", padx=16, pady=(0, 6))
        else:
            ctk.CTkLabel(self.main_container, text="by shprot",
                         font=(FONT_NAME, 11, "italic"), text_color="#444455"
                         ).pack(side="bottom", pady=12)

        self.btn_lang = ctk.CTkButton(
            self.main_container, text=LOCALES[self.current_lang]["lang_btn"],
            width=34, height=24, fg_color="#12121e", border_color=COLOR_BORDER,
            border_width=1, hover_color=COLOR_SECONDARY, corner_radius=8,
            text_color=accent_for("lang"), font=(FONT_NAME, 10, "bold"),
            command=self.toggle_language
        )
        self.btn_lang.place(relx=0.96, rely=0.03, anchor="ne")

        self.btn_panic = self._create_panic_button(self.main_container)
        self.btn_panic.place(relx=0.96, rely=0.03, anchor="ne", x=-40)

        self.btn_settings = self._create_settings_button(self.main_container)
        self.btn_settings.place(relx=0.04, rely=0.03, anchor="nw")

        self.btn_patchnotes = self._create_patchnotes_button(self.main_container)
        self.btn_patchnotes.place(relx=0.04, rely=0.03, anchor="nw", x=40)
        self._refresh_patchnotes_badge()

    def _sync_open_buttons(self):
        mapping = {
            "happ":  self.var_happ,
            "tg":    self.var_tg,
            "zprtx": self.var_zprtx,
            "warp":  self.var_warp,
        }
        for key, var in mapping.items():
            btn = self.open_buttons.get(key)
            if btn is None:
                continue
            if var.get() == "on":
                btn.configure(state="normal", fg_color=accent_for(key),
                              border_color=accent_for(key), text_color="#000000")
            else:
                btn.configure(state="disabled", fg_color="transparent",
                              border_color="#222230", text_color="#555566")

    def _animate_header(self):
        token = self.header
        def tick():
            if self.header is not token:
                return
            try:
                self.header.configure(text_color=PULSE_COLORS[self.pulse_step])
                self.pulse_step = (self.pulse_step + 1) % len(PULSE_COLORS)
                self.after(140, tick)
            except Exception:
                pass
        tick()


    def _create_panic_button(self, parent):
        ICON_SIZE = 16
        IDLE_BG    = "#12121e"

        frame = ctk.CTkFrame(parent, width=34, height=24,
                             fg_color=IDLE_BG, corner_radius=8,
                             border_width=1, border_color=COLOR_BORDER,
                             cursor="hand2")
        frame.pack_propagate(False)

        canvas = ctk.CTkCanvas(frame, width=ICON_SIZE, height=ICON_SIZE,
                               bg=IDLE_BG, highlightthickness=0, cursor="hand2")
        canvas.pack(expand=True)

        def draw(color):
            canvas.delete("all")
            cx = cy = ICON_SIZE / 2
            r = ICON_SIZE * 0.32
            canvas.create_arc(cx - r, cy - r + 1.5, cx + r, cy + r + 1.5,
                              start=125, extent=290, style="arc",
                              outline=color, width=1.6)
            canvas.create_line(cx, cy - r - 1.5, cx, cy + 1, fill=color, width=1.6)

        draw(accent_for("panic"))

        def on_enter(_e=None):
            frame.configure(border_color=accent_for("panic"), fg_color=COLOR_SECONDARY)
            canvas.configure(bg=COLOR_SECONDARY)
            draw("#ffffff")

        def on_leave(_e=None):
            frame.configure(border_color=COLOR_BORDER, fg_color=IDLE_BG)
            canvas.configure(bg=IDLE_BG)
            draw(accent_for("panic"))

        def on_click(_e=None):
            play_ui_sound("click")
            try:
                ox = frame.winfo_rootx() - self.bg_canvas.winfo_rootx() + frame.winfo_width()  // 2
                oy = frame.winfo_rooty() - self.bg_canvas.winfo_rooty() + frame.winfo_height() // 2
                self.bg_canvas.trigger_shockwave(ox, oy)
            except Exception:
                self.bg_canvas.trigger_shockwave()
            if self.ny_header is not None:
                try:
                    hx = frame.winfo_rootx() - self.ny_header.winfo_rootx() + frame.winfo_width()  // 2
                    hy = frame.winfo_rooty() - self.ny_header.winfo_rooty() + frame.winfo_height() // 2
                    self.ny_header.burst(hx, max(0, hy))
                except Exception:
                    pass
            self._panic_kill_all()

        for widget in (frame, canvas):
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", on_click)

        return frame


    def _create_settings_button(self, parent):
        ICON_SIZE = 16
        IDLE_BG    = "#12121e"

        frame = ctk.CTkFrame(parent, width=34, height=24,
                             fg_color=IDLE_BG, corner_radius=8,
                             border_width=1, border_color=COLOR_BORDER,
                             cursor="hand2")
        frame.pack_propagate(False)

        canvas = ctk.CTkCanvas(frame, width=ICON_SIZE, height=ICON_SIZE,
                               bg=IDLE_BG, highlightthickness=0, cursor="hand2")
        canvas.pack(expand=True)

        def draw(color):
            canvas.delete("all")
            cx = cy = ICON_SIZE / 2
            r_outer   = ICON_SIZE * 0.28
            r_inner   = ICON_SIZE * 0.12
            tooth_len = ICON_SIZE * 0.13
            teeth     = 8
            for i in range(teeth):
                angle = math.radians(i * (360 / teeth))
                x1 = cx + r_outer * math.cos(angle)
                y1 = cy + r_outer * math.sin(angle)
                x2 = cx + (r_outer + tooth_len) * math.cos(angle)
                y2 = cy + (r_outer + tooth_len) * math.sin(angle)
                canvas.create_line(x1, y1, x2, y2, fill=color, width=1.5)
            canvas.create_oval(cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer,
                               outline=color, width=1.4)
            canvas.create_oval(cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner,
                               outline=color, width=1.4)

        draw(accent_for("settings"))

        def on_enter(_e=None):
            frame.configure(border_color=accent_for("settings"), fg_color=COLOR_SECONDARY)
            canvas.configure(bg=COLOR_SECONDARY)
            draw("#ffffff")

        def on_leave(_e=None):
            frame.configure(border_color=COLOR_BORDER, fg_color=IDLE_BG)
            canvas.configure(bg=IDLE_BG)
            draw(accent_for("settings"))

        def on_click(_e=None):
            play_ui_sound("click")
            w, h = WINDOW_SIZE_INSTALLER
            self._animate_resize_to(w, h, on_done=self.show_settings_screen)

        for widget in (frame, canvas):
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", on_click)

        return frame

    def _create_patchnotes_button(self, parent):
        ICON_SIZE = 16
        IDLE_BG    = "#12121e"

        frame = ctk.CTkFrame(parent, width=34, height=24,
                             fg_color=IDLE_BG, corner_radius=8,
                             border_width=1, border_color=COLOR_BORDER,
                             cursor="hand2")
        frame.pack_propagate(False)

        canvas = ctk.CTkCanvas(frame, width=ICON_SIZE, height=ICON_SIZE,
                               bg=IDLE_BG, highlightthickness=0, cursor="hand2")
        canvas.pack(expand=True)

        def draw(color):
            canvas.delete("all")
            w, h = ICON_SIZE, ICON_SIZE
            bx0, by0 = w * 0.14, h * 0.18
            bx1, by1 = w * 0.86, h * 0.68
            canvas.create_rectangle(bx0, by0, bx1, by1, outline=color, width=1.4)
            tail_x = w * 0.30
            canvas.create_line(tail_x, by1, tail_x - w * 0.10, by1 + h * 0.18,
                               fill=color, width=1.4)
            canvas.create_line(tail_x - w * 0.10, by1 + h * 0.18, tail_x + w * 0.12, by1,
                               fill=color, width=1.4)
            ly = by0 + (by1 - by0) * 0.36
            canvas.create_line(bx0 + w * 0.10, ly, bx1 - w * 0.10, ly,
                               fill=color, width=1.2)
            ly2 = by0 + (by1 - by0) * 0.64
            canvas.create_line(bx0 + w * 0.10, ly2, bx1 - w * 0.28, ly2,
                               fill=color, width=1.2)

        draw(accent_for("patchnotes"))

        badge = ctk.CTkLabel(frame, text="1", width=14, height=14,
                             fg_color=COLOR_ACCENT, text_color="#ffffff",
                             font=(FONT_NAME, 8, "bold"), corner_radius=7)

        def on_enter(_e=None):
            frame.configure(border_color=accent_for("patchnotes"), fg_color=COLOR_SECONDARY)
            canvas.configure(bg=COLOR_SECONDARY)
            draw("#ffffff")

        def on_leave(_e=None):
            frame.configure(border_color=COLOR_BORDER, fg_color=IDLE_BG)
            canvas.configure(bg=IDLE_BG)
            draw(accent_for("patchnotes"))

        def on_click(_e=None):
            play_ui_sound("click")
            w, h = WINDOW_SIZE_INSTALLER
            self._animate_resize_to(w, h, on_done=self.show_patchnotes_screen)

        for widget in (frame, canvas):
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", on_click)

        frame._patchnotes_badge = badge
        return frame

    def _refresh_patchnotes_badge(self):
        btn = getattr(self, "btn_patchnotes", None)
        if btn is None or not btn.winfo_exists():
            return
        badge = btn._patchnotes_badge
        count = get_unread_patchnotes_count()
        if count > 0:
            badge.configure(text=str(count) if count < 10 else "9+")
            badge.place(relx=1.0, rely=0.0, anchor="ne", x=3, y=-4)
        else:
            badge.place_forget()

    def show_settings_screen(self):
        lang = self.current_lang
        for w in self.main_container.winfo_children():
            w.destroy()

        hdr = ctk.CTkFrame(self.main_container, fg_color="#161618", corner_radius=0, height=48)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text=LOCALES[lang]["settings_title"],
                     font=(FONT_NAME, 13, "bold"), text_color="#e8e8e8", anchor="w"
                     ).place(x=16, rely=0.5, anchor="w")
        if NEW_YEAR:
            ctk.CTkLabel(hdr, text=new_year_greeting(lang),
                         font=(FONT_NAME, 14, "bold"), text_color=NY_GOLD
                         ).place(relx=0.5, rely=0.5, anchor="center")
        ctk.CTkLabel(hdr, text="PROXIMITY",
                     font=(FONT_NAME, 10), text_color="#444455", anchor="e"
                     ).place(relx=1.0, x=-16, rely=0.5, anchor="e")

        sep_h = 2
        sep = ctk.CTkCanvas(self.main_container, height=sep_h, bg="#161618", highlightthickness=0)
        sep.pack(fill="x")

        def shimmer_tick(offset=[0]):
            try:
                if not sep.winfo_exists():
                    return
                width = sep.winfo_width() or 800
            except Exception:
                return
            sep.delete("shimmer")
            n = len(PULSE_COLORS)
            seg_w = max(24, width // (n * 2))
            offset[0] = (offset[0] + 4) % seg_w
            cx = -seg_w - offset[0]
            i = 0
            while cx < width + seg_w:
                color = PULSE_COLORS[i % n]
                sep.create_line(cx, sep_h/2, cx + seg_w, sep_h/2,
                                fill=color, width=sep_h, tags="shimmer")
                cx += seg_w
                i += 1
            self.main_container.after(45, shimmer_tick)

        self.main_container.after(30, shimmer_tick)

        if NEW_YEAR:
            FestiveCanvas(self.main_container, height=34, snow=40, garland=True
                          ).pack(fill="x", padx=14, pady=(2, 0))

        body = ctk.CTkScrollableFrame(self.main_container, fg_color="transparent",
                                      corner_radius=0, scrollbar_button_color="#2a2a35",
                                      scrollbar_button_hover_color=COLOR_MAIN)
        body.pack(fill="both", expand=True, padx=16, pady=(12, 0))
        body.update_idletasks()

        ROW_TEXT_WRAP = 640

        def make_section_label(parent, text, subtitle=None, color=None):
            wrap = ctk.CTkFrame(parent, fg_color="transparent")
            wrap.pack(fill="x", pady=(16, 8))
            row = ctk.CTkFrame(wrap, fg_color="transparent")
            row.pack(fill="x")
            ctk.CTkLabel(row, text=text, font=(FONT_NAME, 12, "bold"),
                        text_color=color or COLOR_MAIN, anchor="w").pack(side="left")
            line = ctk.CTkFrame(row, fg_color="#242432", height=1)
            line.pack(side="left", fill="x", expand=True, padx=(8, 0))
            if subtitle:
                ctk.CTkLabel(wrap, text=subtitle, font=(FONT_NAME, 11),
                            text_color="#777788", anchor="w", justify="left",
                            wraplength=700).pack(fill="x", pady=(4, 0))

        def make_toggle_row(parent, label_text, var, command, hint=None, first=False, color=None):
            row = ctk.CTkFrame(parent, fg_color="#15151c", corner_radius=0,
                               border_width=1, border_color="#242432")
            row.pack(fill="x")
            if first:
                row.configure(corner_radius=10)

            row.grid_columnconfigure(0, weight=1)
            row.grid_columnconfigure(1, weight=0)

            label_wrap = ctk.CTkFrame(row, fg_color="transparent")
            label_wrap.grid(row=0, column=0, sticky="w", padx=(14, 8), pady=10)
            ctk.CTkLabel(label_wrap, text=label_text, font=(FONT_NAME, 13),
                        text_color="#e0e0e8", anchor="w", justify="left",
                        wraplength=ROW_TEXT_WRAP
                        ).pack(anchor="w")
            if hint:
                ctk.CTkLabel(label_wrap, text=hint, font=(FONT_NAME, 10),
                            text_color="#6a6a7a", anchor="w", justify="left",
                            wraplength=ROW_TEXT_WRAP
                            ).pack(anchor="w", pady=(2, 0))

            sw = ctk.CTkSwitch(
                row, text="", variable=var, onvalue="on", offvalue="off", width=40,
                command=lambda: [play_ui_sound("switch"), command(var)],
                progress_color=color or COLOR_MAIN, button_color="#ffffff",
                button_hover_color=color or COLOR_MAIN,
            )
            sw.grid(row=0, column=1, sticky="e", padx=14)
            return sw

        def make_choice_rows(parent):
            """Два подползунка под автозапуском ZPRTX; включённым может быть только один."""
            self._choice_switches = []
            for tool in ("zprtx", "zapret"):
                ctk.CTkFrame(parent, fg_color="#242432", height=1).pack(fill="x")
                row = ctk.CTkFrame(parent, fg_color="#101016", corner_radius=0,
                                   border_width=1, border_color="#242432")
                row.pack(fill="x")
                row.grid_columnconfigure(0, weight=1)
                label = ctk.CTkLabel(
                    row, font=(FONT_NAME, 12), anchor="w",
                    text=f"└  {tool.upper()}   ·   {LOCALES[lang][f'launcher_{tool}_sub']}")
                label.grid(row=0, column=0, sticky="w", padx=(34, 8), pady=6)
                color = NY_GREEN if NEW_YEAR else COLOR_MAIN
                sw = ctk.CTkSwitch(
                    row, text="", variable=self.var_choice[tool], onvalue="on", offvalue="off",
                    width=40, progress_color=color, button_color="#ffffff",
                    button_hover_color=color,
                    command=lambda t=tool: [play_ui_sound("switch"), self.toggle_zprtx_choice(t)],
                )
                sw.grid(row=0, column=1, sticky="e", padx=14)
                self._choice_switches.append((sw, label))
            self._sync_choice_rows()

        def make_group(parent, rows, extra_after=None):
            card = ctk.CTkFrame(parent, fg_color="transparent")
            card.pack(fill="x")
            for i, (label, var, command, hint) in enumerate(rows):
                make_toggle_row(card, label, var, command, hint=hint, first=(i == 0),
                                color=NY_LIGHTS[i % len(NY_LIGHTS)] if NEW_YEAR else None)
                if extra_after and i in extra_after:
                    extra_after[i](card)
                if i < len(rows) - 1:
                    sep_line = ctk.CTkFrame(card, fg_color="#242432", height=1)
                    sep_line.pack(fill="x")


        make_section_label(body, LOCALES[lang]["settings_section_theme"],
                           color=NY_RED if NEW_YEAR else None)
        make_group(body, [
            (LOCALES[lang]["settings_newyear"], self.var_newyear, self.toggle_newyear_theme,
             LOCALES[lang]["settings_newyear_hint"]),
        ])

        make_section_label(body, LOCALES[lang]["settings_section_app"],
                           color=NY_GREEN if NEW_YEAR else None)
        make_group(body, [
            (LOCALES[lang]["settings_autostart"],       self.var_autostart,     self.toggle_autostart,       None),
            (LOCALES[lang]["settings_start_minimized"], self.var_start_min,     self.toggle_start_minimized, None),
            (LOCALES[lang]["settings_confirm_close"],   self.var_confirm_close, self.toggle_confirm_close,   None),
        ])


        make_section_label(body, LOCALES[lang]["settings_section_auto"],
                           subtitle=LOCALES[lang]["settings_section_auto_sub"])
        make_group(body, [
            (LOCALES[lang]["settings_auto_happ"],  self.var_auto_happ,  lambda v: self.toggle_auto_launch("happ",  v), None),
            (LOCALES[lang]["settings_auto_tg"],    self.var_auto_tg,    lambda v: self.toggle_auto_launch("tg",    v), None),
            (LOCALES[lang]["settings_auto_zprtx"], self.var_auto_zprtx, lambda v: self.toggle_auto_launch("zprtx", v), LOCALES[lang]["settings_auto_zprtx_hint"]),
            (LOCALES[lang]["settings_auto_warp"],  self.var_auto_warp,  lambda v: self.toggle_auto_launch("warp",  v), None),
        ], extra_after={2: make_choice_rows})

        ctk.CTkFrame(body, fg_color="transparent", height=10).pack()

        footer = ctk.CTkFrame(self.main_container, fg_color="#161618", corner_radius=0, height=44)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        ctk.CTkLabel(footer, text=f"Proximity v{CURRENT_VERSION}",
                     font=(FONT_NAME, 11), text_color="#666677", anchor="w"
                     ).place(x=16, rely=0.5, anchor="w")

        if NEW_YEAR:
            tree_strip(footer, "#161618").place(relx=0.5, rely=0.5, anchor="center")

        btn_close = ctk.CTkButton(
            footer, text=LOCALES[lang]["settings_close"],
            width=130, height=26, corner_radius=3,
            fg_color="#252530", border_width=1, border_color="#333344",
            hover_color="#2e2e3d", text_color="#999aaa", font=(FONT_NAME, 11),
            command=self._close_settings_screen
        )
        btn_close.place(relx=1.0, x=-16, rely=0.5, anchor="e")

    def show_patchnotes_screen(self):
        lang = self.current_lang
        for w in self.main_container.winfo_children():
            w.destroy()

        mark_all_patchnotes_read()
        self._refresh_patchnotes_badge()

        if NEW_YEAR:
            FestiveCanvas(self.main_container, height=26, snow=30, garland=True
                          ).pack(fill="x", padx=16, pady=(5, 0))

        top = ctk.CTkFrame(self.main_container, fg_color="transparent")
        top.pack(fill="x", padx=20, pady=(2, 8) if NEW_YEAR else (18, 10))
        ctk.CTkLabel(top, text=LOCALES[lang]["patchnotes_title"],
                     font=(FONT_NAME, 20, "bold"), text_color=COLOR_MAIN, anchor="w"
                     ).pack(side="left")
        ctk.CTkLabel(top, text="PROXIMITY",
                     font=(FONT_NAME, 10), text_color="#444455", anchor="e"
                     ).pack(side="right")
        if NEW_YEAR:
            tree_strip(top, COLOR_FRAME, height=28).place(relx=0.5, rely=0.5, anchor="center")

        body = NotesScrollFrame(self.main_container, fg_color="transparent",
                                      corner_radius=0, scrollbar_button_color="#2a2a35",
                                      scrollbar_button_hover_color=COLOR_MAIN)
        body.pack(fill="both", expand=True, padx=20, pady=(0, 12))

        state = load_patchnotes_state()
        messages = sorted(state["messages"], key=lambda m: m.get("_seq", 0))

        if not messages:
            empty_wrap = ctk.CTkFrame(body, fg_color="transparent")
            empty_wrap.pack(fill="both", expand=True, pady=60)
            ctk.CTkLabel(empty_wrap, text=LOCALES[lang]["patchnotes_empty"],
                        font=(FONT_NAME, 12), text_color="#666677",
                        justify="center").pack()
        else:
            # While bubbles are still settling to their real height (first ~1.5 s),
            # keep the feed pinned to the newest message; after that the user is in control.
            autoscroll = {"on": True}

            def stick_to_bottom():
                if not autoscroll["on"]:
                    return
                try:
                    body.update_idletasks()
                    body._parent_canvas.yview_moveto(1.0)
                except Exception:
                    pass

            body.after(1500, lambda: autoscroll.update(on=False))
            for entry in messages:
                self._render_patchnote_bubble(body, entry, lang, on_fit=stick_to_bottom)

        footer = ctk.CTkFrame(self.main_container, fg_color="transparent", height=70)
        footer.pack(fill="x", side="bottom", padx=20, pady=(0, 16))
        footer.pack_propagate(False)

        action_row = ctk.CTkFrame(footer, fg_color="transparent")
        action_row.pack(fill="x", pady=(0, 10))

        btn_issue = ctk.CTkButton(
            action_row, text=LOCALES[lang]["patchnotes_issue"],
            height=30, corner_radius=8,
            fg_color="#1c1c26", border_width=1, border_color="#2e2e40",
            hover_color="#242432", text_color="#d0d0e0", font=(FONT_NAME, 11, "bold"),
            command=lambda: [play_ui_sound("click"), webbrowser.open("https://github.com/shprttx/Proximity/issues")]
        )
        btn_issue.pack(side="left", fill="x", expand=True, padx=(0, 6))

        btn_donate = ctk.CTkButton(
            action_row, text=LOCALES[lang]["patchnotes_donate"],
            height=30, corner_radius=8,
            fg_color="#12121e", border_width=1, border_color=COLOR_MAIN,
            hover_color=COLOR_ACCENT_HOVER, text_color=COLOR_MAIN, font=(FONT_NAME, 11, "bold"),
            command=lambda: [play_ui_sound("click"), webbrowser.open(DONATE_URL)]
        )
        btn_donate.pack(side="left", fill="x", expand=True, padx=(6, 0))

        btn_close = ctk.CTkButton(
            footer, text=LOCALES[lang]["patchnotes_close"],
            height=28, corner_radius=3,
            fg_color="#252530", border_width=1, border_color="#333344",
            hover_color="#2e2e3d", text_color="#999aaa", font=(FONT_NAME, 11),
            command=self._close_patchnotes_screen
        )
        btn_close.pack(fill="x")

        body.update_idletasks()
        body._parent_canvas.yview_moveto(1.0)

    def _render_patchnote_bubble(self, parent, entry, lang, on_fit=None):
        mtype = entry.get("type", "info")
        accent = PATCHNOTE_TYPE_COLORS.get(mtype, PATCHNOTE_TYPE_COLORS["info"])
        icon = PATCHNOTE_TYPE_ICONS.get(mtype, PATCHNOTE_TYPE_ICONS["info"])
        title = pick_localized(entry.get("title"), lang)
        text = pick_localized(entry.get("text"), lang)
        date = entry.get("date", "")

        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=(0, 14), anchor="w")

        avatar = ctk.CTkFrame(row, width=32, height=32, fg_color="#0c0d14",
                              corner_radius=16, border_width=1, border_color=accent)
        avatar.pack(side="left", anchor="n")
        avatar.pack_propagate(False)
        ctk.CTkLabel(avatar, text=icon, font=(FONT_NAME, 13),
                    text_color=accent).place(relx=0.5, rely=0.5, anchor="center")

        msg_col = ctk.CTkFrame(row, fg_color="transparent")
        msg_col.pack(side="left", anchor="n", padx=(8, 0))

        tail = ctk.CTkCanvas(msg_col, width=8, height=8, bg="#0c0d14",
                             highlightthickness=0)
        tail.place(x=-2, y=8)
        tail.create_polygon(8, 0, 8, 8, 0, 8, fill="#15151c", outline="#242432")

        bubble = ctk.CTkFrame(msg_col, fg_color="#15151c", corner_radius=10,
                              border_width=1, border_color="#242432")
        bubble.pack(anchor="w")

        content = ctk.CTkFrame(bubble, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=(12, 12), pady=(8, 9))

        top_row = ctk.CTkFrame(content, fg_color="transparent")
        top_row.pack(fill="x")
        if title:
            ctk.CTkLabel(top_row, text=title, font=("Segoe UI Emoji", 12, "bold"),
                        text_color="#e8e8e8", anchor="w").pack(side="left")
        if date:
            ctk.CTkLabel(top_row, text=date, font=(FONT_NAME, 9),
                        text_color="#5a5a6a", anchor="e").pack(side="left", padx=(10, 0))

        if text:
            attach_selectable_note_text(content, text, lang, on_fit=on_fit)

    def _close_patchnotes_screen(self):
        play_ui_sound("click")
        w, h = WINDOW_SIZE_NORMAL
        self._animate_resize_to(w, h, on_done=self.show_main_screen)

    def _save_setting(self, key, value):
        self.settings[key] = value
        state = load_local_state()
        state[key] = value
        save_local_state(state)

    def toggle_newyear_theme(self, var):
        on = var.get() == "on"
        self._save_setting("newyear_theme", on)
        apply_theme(on)

        def refresh():
            self.main_container.configure(border_color=COLOR_BORDER)
            self.bg_canvas.reset()
            self.show_settings_screen()

        self.after(150, refresh)    # даём переключателю доиграть, потом перерисовываем

    def toggle_autostart(self, var):
        on = var.get() == "on"
        self._save_setting("autostart", on)
        if on:
            _ensure_autostart()
        else:
            _remove_autostart()

    def toggle_start_minimized(self, var):
        self._save_setting("start_minimized", var.get() == "on")

    def toggle_confirm_close(self, var):
        self._save_setting("confirm_close", var.get() == "on")

    def toggle_auto_launch(self, key, var):
        current = set(self.settings.get("auto_launch", []))
        if var.get() == "on":
            current.add(key)
        else:
            current.discard(key)
        ordered = [k for k in ("happ", "tg", "zprtx", "warp") if k in current]
        self._save_setting("auto_launch", ordered)
        if key == "zprtx":
            self._sync_choice_rows()

    def toggle_zprtx_choice(self, tool):
        if self.var_choice[tool].get() == "on":
            other = "zapret" if tool == "zprtx" else "zprtx"
            self.var_choice[other].set("off")
            self._save_setting("auto_zprtx_choice", tool)
        else:
            self._save_setting("auto_zprtx_choice", "")

    def _sync_choice_rows(self):
        """Подползунки активны только при включённом автозапуске ZPRTX."""
        enabled = self.var_auto_zprtx.get() == "on"
        for sw, label in self._choice_switches:
            try:
                sw.configure(state="normal" if enabled else "disabled")
                label.configure(text_color="#c8c8d4" if enabled else "#55555f")
            except Exception:
                pass

    def _run_auto_launch_services(self):
        to_launch = [k for k in ("happ", "tg", "zprtx", "warp")
                     if k in self.settings.get("auto_launch", [])]
        if not to_launch:
            return

        mapping = {
            "happ":  (self.var_happ,  self.toggle_happ),
            "tg":    (self.var_tg,    self.toggle_tg),
            "zprtx": (self.var_zprtx, self.toggle_zprtx),
            "warp":  (self.var_warp,  self.toggle_warp),
        }

        def launch_one(i=0):
            if i >= len(to_launch):
                return
            key = to_launch[i]
            var, toggle_fn = mapping[key]
            if var.get() != "on":
                var.set("on")
                switch = self.switch_widgets.get(key)
                if switch is not None:
                    try:
                        switch.select()
                    except Exception:
                        pass
                choice = self.settings.get("auto_zprtx_choice")
                if key == "zprtx" and choice in ("zprtx", "zapret"):
                    self.toggle_zprtx(var, preset=choice)
                else:
                    toggle_fn(var)
            self.after(600, lambda: launch_one(i + 1))

        self.after(700, launch_one)

    def _panic_kill_all(self):
        if self._panic_running:
            return
        self._panic_running = True
        threading.Thread(target=self._panic_sequence, daemon=True).start()

    def _panic_sequence(self):
        steps = (
            ("happ",  self.var_happ,  self._panic_stop_happ),
            ("tg",    self.var_tg,    self._panic_stop_tg),
            ("warp",  self.var_warp,  self._panic_stop_warp),
            ("zprtx", self.var_zprtx, self._panic_stop_zprtx),
        )
        for key, var, stop_fn in steps:
            if var.get() == "on":
                try:
                    stop_fn()
                except Exception:
                    pass
                self.after(0, lambda k=key: self._panic_mark_off(k))
        self.after(0, self._panic_sequence_done)

    def _panic_stop_happ(self):
        subprocess.run("taskkill /IM Happ.exe /F", shell=True, creationflags=CREATE_NO_WINDOW)

    def _panic_stop_tg(self):
        subprocess.run("taskkill /IM TgWsProxy_windows.exe /F",
                       shell=True, creationflags=CREATE_NO_WINDOW)

    def _panic_stop_warp(self):
        subprocess.run('taskkill /IM "Cloudflare WARP.exe" /F',
                       shell=True, creationflags=CREATE_NO_WINDOW)

    def _panic_stop_zprtx(self):
        self._stop_zprtx()

    def _panic_mark_off(self, key):
        var = {"happ": self.var_happ, "tg": self.var_tg,
               "warp": self.var_warp, "zprtx": self.var_zprtx}[key]
        var.set("off")
        switch = self.switch_widgets.get(key)
        if switch is not None:
            try:
                switch.deselect()
            except Exception:
                pass
        btn = self.open_buttons.get(key)
        if btn is not None:
            btn.configure(state="disabled", fg_color="transparent",
                          border_color="#222230", text_color="#555566")
        if self.tray_icon is not None:
            try:
                self.tray_icon.update_menu()
            except Exception:
                pass

    def _panic_sequence_done(self):
        self._panic_running = False


    def _create_switch(self, parent, text, command, var, info_key, id_key):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(pady=10 if NEW_YEAR else 12, fill="x")

        sw = ctk.CTkSwitch(
            row, text=text, variable=var, onvalue="on", offvalue="off",
            command=lambda: [play_ui_sound("switch"), command(var)],
            progress_color=accent_for(id_key), font=(FONT_NAME, 14, "bold"),
            text_color="#ffffff", button_color="#ffffff", button_hover_color=accent_for(id_key),
        )
        sw.pack(side="left")
        self.switch_widgets[id_key] = sw

        btn_info = ctk.CTkButton(
            row, text="?", width=28, height=28, corner_radius=14,
            fg_color="#12121e", border_color=COLOR_BORDER, border_width=1,
            hover_color=accent_for(id_key), text_color="#888899", font=(FONT_NAME, 12, "bold"),
            command=lambda k=info_key: self.show_info_screen(k)
        )
        btn_info.pack(side="right", padx=(5, 0))
        btn_info.bind("<Enter>", lambda e: btn_info.configure(fg_color=accent_for(id_key), text_color="#000000"))
        btn_info.bind("<Leave>", lambda e: btn_info.configure(fg_color="#12121e",  text_color="#888899"))

        btn_open = ctk.CTkButton(
            row, text="↗", width=28, height=28, corner_radius=14,
            state="disabled", fg_color="transparent", border_width=1,
            border_color="#222230", text_color="#555566",
            hover_color=accent_for(id_key), font=(FONT_NAME, 14, "bold"),
            command=lambda k=id_key: self._open_app_window(k)
        )
        btn_open.pack(side="right")
        self.open_buttons[id_key] = btn_open

        return sw

    def _create_button(self, master, text, command, is_accent=False, sound="click", color=None):
        main_color = color or COLOR_MAIN
        idle_border = color or COLOR_BORDER
        def _cmd():
            if sound:
                play_ui_sound(sound)
            command()

        if is_accent:
            btn = ctk.CTkButton(
                master, text=text, command=_cmd,
                fg_color="transparent", border_width=2, border_color=main_color,
                hover_color=COLOR_ACCENT_HOVER, corner_radius=14, text_color=main_color,
                font=(FONT_NAME, 13, "bold"), height=46,
            )
            btn.bind("<Enter>", lambda e: btn.configure(text_color="#ffffff"))
            btn.bind("<Leave>", lambda e: btn.configure(text_color=main_color))
        else:
            btn = ctk.CTkButton(
                master, text=text, command=_cmd,
                fg_color="#12121e", border_width=1, border_color=idle_border,
                hover_color=COLOR_SECONDARY, corner_radius=14, text_color="#ffffff",
                font=(FONT_NAME, 13, "bold"), height=46,
            )
            btn.bind("<Enter>", lambda e: btn.configure(border_color=main_color))
            btn.bind("<Leave>", lambda e: btn.configure(border_color=idle_border))

        btn.pack(pady=8, fill="x", padx=30)
        return btn


    def _launch_happ(self):
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        candidates = [
            os.path.join(desktop, "Happ.lnk"),
            os.path.join(desktop, "Happ.lnk"),
            os.path.join(os.environ.get("ProgramFiles",      "C:\\Program Files"),        "Happ", "Happ.exe"),
            os.path.join(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)"),  "Happ", "Happ.exe"),
            os.path.join(os.environ.get("LocalAppData", ""), "Programs", "Happ", "Happ.exe"),
            os.path.join(os.environ.get("LocalAppData", ""), "Happ", "Happ.exe"),
            os.path.join(os.environ.get("AppData",      ""), "Happ", "Happ.exe"),
        ]
        target = next((p for p in candidates if os.path.exists(p)), None)
        if target:
            target_dir = os.path.dirname(target) if os.path.isfile(target) else TOOLS_DIR
            try:
                subprocess.Popen(f'start "" /d "{target_dir}" "{target}"', shell=True)
                return True
            except Exception:
                return False
        return False

    def _launch_warp(self):
        target = os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"),
                              "Cloudflare", "Cloudflare WARP", "Cloudflare WARP.exe")
        if os.path.exists(target):
            try:
                subprocess.Popen(f'start "" /d "{os.path.dirname(target)}" "{target}"', shell=True)
                return True
            except Exception:
                return False
        return False

    def _open_app_window(self, id_key):
        play_ui_sound("click")
        if id_key == "happ":
            self._launch_happ()
        elif id_key == "warp":
            self._launch_warp()
        elif id_key == "tg":
            webbrowser.open("https://github.com/Flowseal/tg-ws-proxy")
        elif id_key == "zprtx":
            self._open_zprtx_launcher()


    def _on_minimize(self, event):
        if event.widget == self and str(self.state()) == "iconic":
            self.withdraw()
            threading.Thread(target=self._create_tray, daemon=True).start()

    def _create_tray(self):
        if self.tray_icon is not None:
            return
        image = (Image.open(ICON_PATH).convert("RGBA")
                 if os.path.exists(ICON_PATH)
                 else Image.new("RGB", (64, 64), color=COLOR_MAIN))
        l = LOCALES[self.current_lang]

        def make_tray_toggle(key):
            return lambda icon, item: self.after(0, lambda: self._tray_toggle_service(key))

        def make_checked(var):
            return lambda item: var.get() == "on"

        menu = pystray.Menu(
            pystray.MenuItem(l["tray_show"], self._tray_show, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(l["sw_happ"],  make_tray_toggle("happ"),
                             checked=make_checked(self.var_happ),  radio=False),
            pystray.MenuItem(l["sw_tg"],    make_tray_toggle("tg"),
                             checked=make_checked(self.var_tg),    radio=False),
            pystray.MenuItem(l["sw_zprtx"], make_tray_toggle("zprtx"),
                             checked=make_checked(self.var_zprtx), radio=False),
            pystray.MenuItem(l["sw_warp"],  make_tray_toggle("warp"),
                             checked=make_checked(self.var_warp),  radio=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(l["tray_panic"], lambda icon, item: self.after(0, self._panic_kill_all)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(l["tray_exit"], self._tray_exit),
        )
        self.tray_icon = pystray.Icon("Proximity", image, "Proximity", menu)
        if self.state() == "normal":
            self.tray_icon = None
            return
        self.tray_icon.run()

    def _tray_toggle_service(self, key):
        mapping = {
            "happ":  (self.var_happ,  self.toggle_happ),
            "tg":    (self.var_tg,    self.toggle_tg),
            "zprtx": (self.var_zprtx, self.toggle_zprtx),
            "warp":  (self.var_warp,  self.toggle_warp),
        }
        var, toggle_fn = mapping[key]
        new_state = "off" if var.get() == "on" else "on"
        var.set(new_state)
        switch = self.switch_widgets.get(key)
        if switch is not None:
            try:
                switch.select() if new_state == "on" else switch.deselect()
            except Exception:
                pass
        toggle_fn(var)
        if self.tray_icon is not None:
            try:
                self.tray_icon.update_menu()
            except Exception:
                pass

    def _tray_show(self, icon, item):
        self.tray_icon.stop()
        self.tray_icon = None
        self.after(0, self._restore_window)

    def _tray_exit(self, icon, item):
        self.tray_icon.stop()
        self.tray_icon = None
        self.after(0, self.on_closing)

    def _restore_window(self):
        self.deiconify()
        self.state("normal")


    def _start_single_instance_listener(self, lock_socket):
        def serve():
            while True:
                try:
                    conn, _ = lock_socket.accept()
                except OSError:
                    break
                try:
                    conn.recv(16)
                except Exception:
                    pass
                finally:
                    try:
                        conn.close()
                    except Exception:
                        pass
                self.after(0, self._bring_to_front)
        threading.Thread(target=serve, daemon=True).start()

    def _bring_to_front(self):
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None
        self._restore_window()
        self.lift()
        self.focus_force()


    def toggle_language(self):
        self.current_lang = "RU" if self.current_lang == "EN" else "EN"
        self._save_setting("lang", self.current_lang)
        if self.ny_header is not None and self.ny_header.winfo_exists():
            self.ny_header.set_lang(self.current_lang)
        l = LOCALES[self.current_lang]
        safe = lambda fn: (lambda: None)() if True else None

        def try_cfg(widget, **kw):
            try: widget.configure(**kw)
            except Exception: pass

        try_cfg(self.btn_lang,                    text=l["lang_btn"])
        try_cfg(self.header,                       text=l["header"])
        try_cfg(self.switch_widgets.get("happ"),   text=l["sw_happ"])
        try_cfg(self.switch_widgets.get("tg"),     text=l["sw_tg"])
        try_cfg(self.switch_widgets.get("zprtx"),  text=l["sw_zprtx"])
        try_cfg(self.switch_widgets.get("warp"),   text=l["sw_warp"])
        try_cfg(self.btn_installer,                text=l["btn_installer"])
        try_cfg(self.btn_inst,                     text=l["btn_pdf"])
        try_cfg(self.btn_about,                    text=l["btn_about"])


    def on_closing(self):
        if self.settings.get("confirm_close", True) and "on" in (
                self.var_happ.get(), self.var_tg.get(),
                self.var_zprtx.get(), self.var_warp.get()):
            play_ui_sound("warning")
            CustomWarningWindow(self, self.current_lang,
                                callback_yes=self._force_close,
                                callback_no=self._dismiss_warning)
        else:
            self._force_close()

    def _dismiss_warning(self):
        for w in self.winfo_children():
            if isinstance(w, ctk.CTkToplevel):
                w.grab_release()
                w.destroy()

        self._sync_open_buttons()

    def _force_close(self):
        if self.var_happ.get()  == "on": self.toggle_happ (ctk.StringVar(value="off"))
        if self.var_tg.get()    == "on": self.toggle_tg   (ctk.StringVar(value="off"))
        if self.var_zprtx.get() == "on": self.toggle_zprtx(ctk.StringVar(value="off"))
        if self.var_warp.get()  == "on": self.toggle_warp (ctk.StringVar(value="off"))
        self.bg_canvas.stop_animation()
        self.quit()


    def show_main_screen(self):
        self._populate_main_screen()

    def show_installer_screen(self):
        lang = self.current_lang
        for w in self.main_container.winfo_children():
            w.destroy()

        hdr = ctk.CTkFrame(self.main_container, fg_color="#161618", corner_radius=0, height=48)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text=LOCALES[lang]["installer_title"],
                     font=(FONT_NAME, 13, "bold"), text_color="#e8e8e8", anchor="w"
                     ).place(x=16, rely=0.5, anchor="w")
        ctk.CTkLabel(hdr, text="PROXIMITY",
                     font=(FONT_NAME, 10), text_color="#444455", anchor="e"
                     ).place(relx=1.0, x=-16, rely=0.5, anchor="e")

        sep_h = 2
        sep = ctk.CTkCanvas(self.main_container, height=sep_h, bg="#161618", highlightthickness=0)
        sep.pack(fill="x")

        def shimmer_tick(offset=[0]):
            try:
                if not sep.winfo_exists():
                    return
                width = sep.winfo_width() or 800
            except Exception:
                return
            sep.delete("shimmer")
            n = len(PULSE_COLORS)
            seg_w = max(24, width // (n * 2))
            offset[0] = (offset[0] + 4) % seg_w
            cx = -seg_w - offset[0]
            i = 0
            while cx < width + seg_w:
                color = PULSE_COLORS[i % n]
                sep.create_line(cx, sep_h/2, cx + seg_w, sep_h/2,
                                fill=color, width=sep_h, tags="shimmer")
                cx += seg_w
                i += 1
            self.main_container.after(45, shimmer_tick)

        self.main_container.after(30, shimmer_tick)

        body = ctk.CTkFrame(self.main_container, fg_color="transparent", corner_radius=0)
        body.pack(fill="both", expand=True, padx=20, pady=16)

        left = ctk.CTkFrame(body, fg_color="transparent", width=260)
        left.pack(side="left", fill="y", padx=(0, 16))
        left.pack_propagate(False)

        ctk.CTkLabel(left, text=LOCALES[lang]["installer_label"],
                     font=(FONT_NAME, 11), text_color="#888899", anchor="w"
                     ).pack(anchor="w", pady=(0, 12), fill="x")

        right = ctk.CTkFrame(body, fg_color="#0c0d14", corner_radius=12,
                             border_width=1, border_color=COLOR_BORDER)
        right.pack(side="left", fill="both", expand=True)

        placeholder = ctk.CTkLabel(
            right, text=LOCALES[lang]["installer_pick_hint"],
            font=(FONT_NAME, 12), text_color="#555566", justify="center", wraplength=420)
        placeholder.pack(expand=True)

        self._installer_selected_key = None
        self._installer_right_widgets = {"placeholder": placeholder, "panel": None}

        def render_details(key, title, info_text, install_cb):
            self._installer_selected_key = key
            for w in right.winfo_children():
                w.destroy()

            top_line = ctk.CTkCanvas(right, height=2, bg="#0c0d14", highlightthickness=0)
            top_line.pack(fill="x")
            top_line.create_line(0, 1, 520, 1, fill=COLOR_MAIN, width=2)

            ctk.CTkLabel(right, text=title, font=(FONT_NAME, 16, "bold"),
                        text_color=COLOR_MAIN, anchor="w"
                        ).pack(anchor="w", padx=20, pady=(16, 6))

            text_scroll = ctk.CTkFrame(right, fg_color="transparent")
            text_scroll.pack(fill="both", expand=True, padx=20)
            ctk.CTkLabel(text_scroll, text=info_text, font=(FONT_NAME, 12),
                        text_color="#d0d0d8", justify="left", anchor="nw",
                        wraplength=460
                        ).pack(anchor="nw", fill="both", expand=True)

            btn_install = ctk.CTkButton(
                right, text=LOCALES[lang]["installer_install_btn"],
                fg_color="transparent", border_width=2, border_color=COLOR_MAIN,
                hover_color=COLOR_ACCENT_HOVER, corner_radius=10, text_color=COLOR_MAIN,
                font=(FONT_NAME, 13, "bold"), height=42,
                command=lambda: [play_ui_sound("click"), install_cb()]
            )
            btn_install.bind("<Enter>", lambda e: btn_install.configure(text_color="#ffffff"))
            btn_install.bind("<Leave>", lambda e: btn_install.configure(text_color=COLOR_MAIN))
            btn_install.pack(fill="x", padx=20, pady=(10, 20), side="bottom")

        def make_row(parent, key, label, title, info_text, install_cb):
            row = ctk.CTkFrame(parent, fg_color="#16161a", corner_radius=4,
                               border_width=1, border_color="#2a2a35", height=44)
            row.pack(fill="x", pady=4)
            row.pack_propagate(False)

            inner = ctk.CTkFrame(row, fg_color="transparent", corner_radius=0)
            inner.place(relx=0, rely=0, relwidth=1, relheight=1)

            lbl   = ctk.CTkLabel(inner, text=label, font=(FONT_NAME, 12),
                                  text_color="#c8c8d0", anchor="w")
            lbl.place(x=14, rely=0.5, anchor="w")

            arrow = ctk.CTkLabel(inner, text="›", font=(FONT_NAME, 16), text_color="#444455")
            arrow.place(relx=1.0, x=-14, rely=0.5, anchor="e")

            def refresh_selected_style():
                is_sel = self._installer_selected_key == key
                row.configure(fg_color="#1a2a30" if is_sel else "#16161a",
                             border_color=COLOR_MAIN if is_sel else "#2a2a35")
                lbl.configure(text_color="#ffffff" if is_sel else "#c8c8d0")
                arrow.configure(text_color=COLOR_MAIN if is_sel else "#444455")

            def on_enter(e):
                if self._installer_selected_key != key:
                    row.configure(fg_color="#1e1e28", border_color=COLOR_MAIN)
                    lbl.configure(text_color="#ffffff")
                    arrow.configure(text_color=COLOR_MAIN)
            def on_leave(e):
                refresh_selected_style()
            def on_click(e):
                play_ui_sound("click")
                for refresh in row_refreshers:
                    refresh()
                render_details(key, title, info_text, install_cb)

            for widget in (row, inner, lbl, arrow):
                widget.bind("<Enter>",    on_enter)
                widget.bind("<Leave>",    on_leave)
                widget.bind("<Button-1>", on_click)

            row_refreshers.append(refresh_selected_style)

        row_refreshers = []
        make_row(left, "happ", LOCALES[lang]["installer_happ"],
                LOCALES[lang]["installer_happ_title"], LOCALES[lang]["info_happ"],
                self._install_happ)
        make_row(left, "warp", LOCALES[lang]["installer_warp"],
                LOCALES[lang]["installer_warp_title"], LOCALES[lang]["info_warp"],
                self._install_warp)

        footer = ctk.CTkFrame(self.main_container, fg_color="#161618", corner_radius=0, height=44)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        btn_close = ctk.CTkButton(
            footer, text=LOCALES[lang]["installer_close"],
            width=130, height=26, corner_radius=3,
            fg_color="#252530", border_width=1, border_color="#333344",
            hover_color="#2e2e3d", text_color="#999aaa", font=(FONT_NAME, 11),
            command=self._close_installer_wizard
        )
        btn_close.place(relx=1.0, x=-16, rely=0.5, anchor="e")

    def show_info_screen(self, info_key):
        lang = self.current_lang
        text = LOCALES[lang][info_key]

        for w in self.main_container.winfo_children():
            w.destroy()

        top_line = ctk.CTkCanvas(self.main_container, height=2, bg=COLOR_FRAME, highlightthickness=0)
        top_line.pack(fill="x")
        top_line.create_line(0, 1, 460, 1, fill=COLOR_MAIN, width=2)

        ctk.CTkLabel(self.main_container, text="// INFO",
                     font=(FONT_NAME, 11, "bold"), text_color=COLOR_MAIN, anchor="w"
                     ).pack(anchor="w", padx=24, pady=(14, 0))

        text_frame = ctk.CTkFrame(self.main_container, fg_color="#0c0d14",
                                  corner_radius=12, border_width=1, border_color=COLOR_BORDER)
        text_frame.pack(fill="both", expand=True, padx=20, pady=(8, 0))

        text_label = ctk.CTkLabel(text_frame, text="", font=(FONT_NAME, 12),
                                  text_color="#e0e0e8", justify="left",
                                  anchor="nw", wraplength=360)
        text_label.pack(fill="both", expand=True, padx=16, pady=14)

        chars     = list(text)
        displayed = [""]
        def type_char(i=0):
            if i < len(chars):
                displayed[0] += chars[i]
                text_label.configure(text=displayed[0])
                delay = 8 if chars[i] not in ("\n", " ") else 4
                self.main_container.after(delay, lambda: type_char(i+1))
        self.main_container.after(120, lambda: type_char(0))

        footer = ctk.CTkFrame(self.main_container, fg_color="transparent")
        footer.pack(fill="x", side="bottom", pady=16, padx=20)

        back_text = "← Back" if lang == "EN" else "← Назад"
        btn_back  = ctk.CTkButton(
            footer, text=back_text,
            fg_color="transparent", border_width=2, border_color=COLOR_MAIN,
            hover_color=COLOR_ACCENT_HOVER, corner_radius=10, text_color=COLOR_MAIN,
            font=(FONT_NAME, 12, "bold"), height=38,
            command=self.show_main_screen
        )
        btn_back.bind("<Enter>", lambda e: btn_back.configure(text_color="#ffffff"))
        btn_back.bind("<Leave>", lambda e: btn_back.configure(text_color=COLOR_MAIN))
        btn_back.pack(fill="x")


    def open_installer_window(self):
        play_ui_sound("master")
        w, h = WINDOW_SIZE_INSTALLER
        self._animate_resize_to(w, h, on_done=self.show_installer_screen)

    def _close_installer_wizard(self):
        play_ui_sound("click")
        w, h = WINDOW_SIZE_NORMAL
        self._animate_resize_to(w, h, on_done=self.show_main_screen)

    def _close_settings_screen(self):
        play_ui_sound("click")
        w, h = WINDOW_SIZE_NORMAL
        self._animate_resize_to(w, h, on_done=self.show_main_screen)

    def _install_happ(self):
        path = os.path.join(TOOLS_DIR, "Happinstallation", "setup-Happ.x64.exe")
        if os.path.exists(path): os.startfile(path)

    def _install_warp(self):
        path = os.path.join(TOOLS_DIR, "warpinstall", "CloudflareWARP.msi")
        if os.path.exists(path): os.startfile(path)

    def open_instructions(self):
        path = os.path.join(TOOLS_DIR, "INST.pdf")
        if os.path.exists(path): os.startfile(path)

    def open_about(self):
        webbrowser.open("https://github.com/shprttx/Proximity")


    def toggle_happ(self, var):
        if var.get() == "on":
            self.open_buttons["happ"].configure(state="normal", fg_color=accent_for("happ"),
                                                border_color=accent_for("happ"), text_color="#000000")
            if not self._launch_happ():
                var.set("off")
                self.switch_widgets["happ"].deselect()
                self.open_buttons["happ"].configure(state="disabled", fg_color="transparent",
                                                    border_color="#222230", text_color="#555566")
        else:
            self.open_buttons["happ"].configure(state="disabled", fg_color="transparent",
                                                border_color="#222230", text_color="#555566")
            subprocess.run("taskkill /IM Happ.exe /F", shell=True, creationflags=CREATE_NO_WINDOW)

    def toggle_tg(self, var):
        t_path = os.path.join(engine_dir("TG"), "TgWsProxy_windows.exe")
        if var.get() == "on":
            self.open_buttons["tg"].configure(state="normal", fg_color=accent_for("tg"),
                                              border_color=accent_for("tg"), text_color="#000000")
            if os.path.exists(t_path):
                subprocess.Popen(t_path, creationflags=CREATE_NO_WINDOW)
            else:
                var.set("off")
                self.switch_widgets["tg"].deselect()
                self.open_buttons["tg"].configure(state="disabled", fg_color="transparent",
                                                  border_color="#222230", text_color="#555566")
        else:
            self.open_buttons["tg"].configure(state="disabled", fg_color="transparent",
                                              border_color="#222230", text_color="#555566")
            subprocess.run("taskkill /IM TgWsProxy_windows.exe /F",
                           shell=True, creationflags=CREATE_NO_WINDOW)

    def _start_zprtx(self):
        z_dir    = os.path.abspath(engine_dir("Zprtx"))
        full_bat = os.path.join(z_dir, "MAIN.bat")
        if not os.path.exists(full_bat):
            return False
        try:
            self._zprtx_proc = subprocess.Popen(
                ["cmd.exe", "/c", "MAIN.bat"],
                cwd=z_dir,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
            return True
        except Exception:
            self._zprtx_proc = None
            return False

    def _start_zapret(self):
        z_dir    = os.path.abspath(engine_dir("zapret", bundled="zapret_1.10.3"))
        full_bat = os.path.join(z_dir, "service.bat")
        if not os.path.exists(full_bat):
            return False
        try:
            self._zapret_proc = subprocess.Popen(
                ["cmd.exe", "/c", "service.bat"],
                cwd=z_dir,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
            return True
        except Exception:
            self._zapret_proc = None
            return False

    def _stop_zprtx(self):
        for cmd in (
            "net stop zprtx",
            "sc delete zprtx",
            "net stop zapret",
            "sc delete zapret",
            "taskkill /IM winws.exe /F",
            "net stop WinDivert",
            "sc delete WinDivert",
            "net stop WinDivert14",
            "sc delete WinDivert14",
        ):
            try:
                subprocess.run(cmd, shell=True, creationflags=CREATE_NO_WINDOW,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass

        for attr in ("_zprtx_proc", "_zapret_proc"):
            proc = getattr(self, attr, None)
            if proc is not None:
                try:
                    if proc.poll() is None:
                        subprocess.run(f"taskkill /PID {proc.pid} /F",
                                       shell=True, creationflags=CREATE_NO_WINDOW,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception:
                    pass
                setattr(self, attr, None)

    def _zprtx_revert_off(self):
        self.var_zprtx.set("off")
        self.switch_widgets["zprtx"].deselect()
        self.open_buttons["zprtx"].configure(state="disabled", fg_color="transparent",
                                             border_color="#222230", text_color="#555566")

    def _open_zprtx_launcher(self, on_result=None, on_cancel=None):
        if self.tray_icon is not None or self.state() != "normal":
            self._bring_to_front()
            self.update_idletasks()

        def choose_zprtx():
            ok = self._start_zprtx()
            if on_result:
                on_result(ok)

        def choose_zapret():
            ok = self._start_zapret()
            if on_result:
                on_result(ok)

        ZprtxLauncherWindow(self, self.current_lang, choose_zprtx, choose_zapret, on_cancel)

    def toggle_zprtx(self, var, preset=None):
        if var.get() == "on":
            self.open_buttons["zprtx"].configure(state="normal", fg_color=accent_for("zprtx"),
                                                 border_color=accent_for("zprtx"), text_color="#000000")

            def on_result(ok):
                if not ok:
                    self._zprtx_revert_off()

            if preset == "zprtx":              # выбрано в настройках — окно не нужно
                on_result(self._start_zprtx())
            elif preset == "zapret":
                on_result(self._start_zapret())
            else:
                self._open_zprtx_launcher(on_result=on_result, on_cancel=self._zprtx_revert_off)
        else:
            self.open_buttons["zprtx"].configure(state="disabled", fg_color="transparent",
                                                 border_color="#222230", text_color="#555566")

            if self.var_warp.get() == "on":
                self.var_warp.set("off")
                self.switch_widgets["warp"].deselect()
                self.open_buttons["warp"].configure(state="disabled", fg_color="transparent",
                                                    border_color="#222230", text_color="#555566")
                subprocess.run('taskkill /IM "Cloudflare WARP.exe" /F',
                               shell=True, creationflags=CREATE_NO_WINDOW)
            self._stop_zprtx()

    def toggle_warp(self, var):
        if var.get() == "on":
            if self.var_zprtx.get() == "off":
                self.switch_widgets["zprtx"].select()
                self.var_zprtx.set("on")
                self.toggle_zprtx(self.var_zprtx)
            self.open_buttons["warp"].configure(state="normal", fg_color=accent_for("warp"),
                                                border_color=accent_for("warp"), text_color="#000000")
            if not self._launch_warp():
                var.set("off")
                self.switch_widgets["warp"].deselect()
                self.open_buttons["warp"].configure(state="disabled", fg_color="transparent",
                                                    border_color="#222230", text_color="#555566")
        else:
            self.open_buttons["warp"].configure(state="disabled", fg_color="transparent",
                                                border_color="#222230", text_color="#555566")
            subprocess.run('taskkill /IM "Cloudflare WARP.exe" /F',
                           shell=True, creationflags=CREATE_NO_WINDOW)


if __name__ == "__main__":
    app = ProximityApp()
    app._start_single_instance_listener(_single_instance_lock)
    app.mainloop()
