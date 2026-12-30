# -*- coding: utf-8 -*-
"""Screen Power Deck - desktop helper for screen off, keep-awake and standby."""

import ctypes
import math
import os
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox

import winreg

APP_NAME = "ScreenPowerTool"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
PREF_KEY = r"Software\ScreenPowerDeck"

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002
WATCH_SEC = 2
PEAK_THRESHOLD = 0.0008

HWND_BROADCAST = 0xFFFF
WM_SYSCOMMAND = 0x0112
SC_MONITORPOWER = 0xF170
MONITOR_OFF = 2

W, H = 360, 588
MW, MH = 400, 40

BG_TOP = "#0B1220"
BG_BOT = "#101B2E"
CARD = "#141F33"
CARD_LINE = "#253652"
INK = "#EDF3FF"
MUTED = "#8397B5"
DIM = "#526582"

BLUE = "#3B82F6"
CYAN = "#06B6D4"
GREEN = "#10B981"
VIOLET = "#8B5CF6"
SLATE = "#94A3B8"
AMBER = "#F59E0B"

FONT_UI = "Microsoft YaHei UI"
FONT_NUM = "Consolas"


def enable_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def set_dark_titlebar(hwnd):
    try:
        root_hwnd = ctypes.windll.user32.GetAncestor(ctypes.c_void_p(hwnd), 2)
        value = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(root_hwnd), 20, ctypes.byref(value), ctypes.sizeof(value)
        )
    except Exception:
        pass


kernel32 = ctypes.windll.kernel32
user32 = ctypes.windll.user32
powrprof = ctypes.windll.powrprof
kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint]
kernel32.SetThreadExecutionState.restype = ctypes.c_uint
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
kernel32.CreateMutexW.restype = ctypes.c_void_p
kernel32.GetLastError.restype = ctypes.c_uint
user32.SendNotifyMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
user32.SendNotifyMessageW.restype = ctypes.c_int
powrprof.SetSuspendState.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
powrprof.SetSuspendState.restype = ctypes.c_int


def release_keep_awake():
    kernel32.SetThreadExecutionState(ES_CONTINUOUS)


def pulse_keep_awake():
    kernel32.SetThreadExecutionState(ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)


def turn_off_display():
    release_keep_awake()
    # SendNotifyMessageW broadcasts without waiting on unresponsive windows,
    # unlike SendMessageW which can block the UI thread indefinitely.
    user32.SendNotifyMessageW(
        ctypes.c_void_p(HWND_BROADCAST), WM_SYSCOMMAND, SC_MONITORPOWER, MONITOR_OFF
    )


_MUTEX_HANDLE = None


def acquire_single_instance():
    global _MUTEX_HANDLE
    _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, "Local\\ScreenPowerDeck_SingleInstance")
    return not (_MUTEX_HANDLE and kernel32.GetLastError() == 183)


def suspend_now():
    release_keep_awake()
    ok = powrprof.SetSuspendState(0, 1, 0)
    if not ok:
        subprocess.Popen(
            ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


# --- Media playback detection (WASAPI peak meter + fullscreen media window) ---
try:
    import comtypes
    import comtypes.client
    from comtypes import GUID, IUnknown, COMMETHOD, HRESULT
    from ctypes import POINTER, c_uint, c_int, c_float, c_void_p, c_wchar_p

    _CLSID_MMDeviceEnumerator = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")

    class _IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Activate",
                      (["in"], POINTER(GUID), "iid"),
                      (["in"], c_uint, "dwClsCtx"),
                      (["in"], c_void_p, "pActivationParams"),
                      (["out"], POINTER(POINTER(IUnknown)), "ppInterface")),
            COMMETHOD([], HRESULT, "OpenPropertyStore"),
            COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(c_wchar_p), "ppstrId")),
            COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_uint), "pdwState")),
        ]

    class _IMMDeviceCollection(IUnknown):
        _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_uint), "pcDevices")),
            COMMETHOD([], HRESULT, "Item",
                      (["in"], c_uint, "nDevice"),
                      (["out"], POINTER(POINTER(_IMMDevice)), "ppDevice")),
        ]

    class _IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints",
                      (["in"], c_uint, "dataFlow"),
                      (["in"], c_uint, "dwStateMask"),
                      (["out"], POINTER(POINTER(_IMMDeviceCollection)), "ppDevices")),
            COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint"),
            COMMETHOD([], HRESULT, "GetDevice"),
        ]

    class _IAudioSessionControl(IUnknown):
        _iid_ = GUID("{F4B1A599-7266-4319-A8CA-E70ACB11E8CD}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_int), "pState")),
            COMMETHOD([], HRESULT, "SetState"),
            COMMETHOD([], HRESULT, "GetDisplayName"),
            COMMETHOD([], HRESULT, "SetDisplayName"),
            COMMETHOD([], HRESULT, "GetIconPath"),
            COMMETHOD([], HRESULT, "SetIconPath"),
            COMMETHOD([], HRESULT, "GetGroupingParam"),
            COMMETHOD([], HRESULT, "SetGroupingParam"),
            COMMETHOD([], HRESULT, "RegisterAudioSessionNotification"),
            COMMETHOD([], HRESULT, "UnregisterAudioSessionNotification"),
        ]

    class _IAudioSessionControl2(_IAudioSessionControl):
        _iid_ = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetSessionIdentifier"),
            COMMETHOD([], HRESULT, "GetSessionInstanceIdentifier"),
            COMMETHOD([], HRESULT, "GetProcessId", (["out"], POINTER(c_uint), "pProcessId")),
            COMMETHOD([], HRESULT, "IsSystemSoundsSession", (["out"], POINTER(c_int), "pIsSystem")),
            COMMETHOD([], HRESULT, "SetDuckingPreference"),
        ]

    class _IAudioMeterInformation(IUnknown):
        _iid_ = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetPeakValue", (["out"], POINTER(c_float), "pfPeak")),
            COMMETHOD([], HRESULT, "GetMeteringChannelCount"),
            COMMETHOD([], HRESULT, "GetChannelsPeakValues"),
            COMMETHOD([], HRESULT, "QueryHardwareSupport"),
        ]

    class _IAudioSessionEnumerator(IUnknown):
        _iid_ = GUID("{E2F5BB07-A0A4-428C-8B50-3D748C9778AC}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_int), "pCount")),
            COMMETHOD([], HRESULT, "GetSession",
                      (["in"], c_int, "SessionCount"),
                      (["out"], POINTER(POINTER(_IAudioSessionControl)), "ppSessionControl")),
        ]

    class _IAudioSessionManager2(IUnknown):
        _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetAudioSessionControl"),
            COMMETHOD([], HRESULT, "GetSimpleAudioVolume"),
            COMMETHOD([], HRESULT, "GetSessionEnumerator",
                      (["out"], POINTER(POINTER(_IAudioSessionEnumerator)), "ppSessionEnum")),
        ]

    HAS_WASAPI = True
except Exception:
    HAS_WASAPI = False


def audio_playing():
    """True when any non-system audio session is outputting sound."""
    if not HAS_WASAPI:
        return False
    try:
        enum = comtypes.client.CreateObject(
            _CLSID_MMDeviceEnumerator, interface=_IMMDeviceEnumerator
        )
        coll = enum.EnumAudioEndpoints(0, 1)  # eRender, DEVICE_STATE_ACTIVE
        for i in range(coll.GetCount()):
            dev = coll.Item(i)
            try:
                raw = dev.Activate(_IAudioSessionManager2._iid_, 23, None)
                mgr = raw.QueryInterface(_IAudioSessionManager2)
            except Exception:
                continue
            ses = mgr.GetSessionEnumerator()
            for j in range(ses.GetCount()):
                ctrl = ses.GetSession(j)
                try:
                    if ctrl.GetState() != 1:  # AUDIOSESSIONSTATE_ACTIVE
                        continue
                    try:
                        ctrl2 = ctrl.QueryInterface(_IAudioSessionControl2)
                        if ctrl2.IsSystemSoundsSession():
                            continue
                    except Exception:
                        pass
                    try:
                        meter = ctrl.QueryInterface(_IAudioMeterInformation)
                        if meter.GetPeakValue() > PEAK_THRESHOLD:
                            return True
                    except Exception:
                        pass
                except Exception:
                    continue
    except Exception:
        return False
    return False


MEDIA_WINDOW_PROCS = {
    "msedge.exe", "chrome.exe", "firefox.exe", "vlc.exe", "potplayer.exe",
    "potplayermini64.exe", "potplayermini.exe", "mpv.exe", "wmplayer.exe",
    "smplayer.exe", "qqmusic.exe", "cloudmusic.exe", "kugou.exe", "spotify.exe",
}


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long), ("top", ctypes.c_long),
        ("right", ctypes.c_long), ("bottom", ctypes.c_long),
    ]


kernel32.OpenProcess.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_uint]
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.restype = ctypes.c_int
kernel32.QueryFullProcessImageNameW.argtypes = [
    ctypes.c_void_p, ctypes.c_uint, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_uint)
]
kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int


def fullscreen_media():
    """True when a browser/media app has a fullscreen foreground window."""
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = ctypes.c_uint()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        hproc = kernel32.OpenProcess(0x1000, False, pid.value)
        if not hproc:
            return False
        buf = ctypes.create_unicode_buffer(260)
        size = ctypes.c_uint(260)
        ok = kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size))
        kernel32.CloseHandle(hproc)
        if not ok or os.path.basename(buf.value).lower() not in MEDIA_WINDOW_PROCS:
            return False
        rc = _RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rc))
        return (rc.right - rc.left >= user32.GetSystemMetrics(0) - 2 and
                rc.bottom - rc.top >= user32.GetSystemMetrics(1) - 2)
    except Exception:
        return False


def media_playing():
    return audio_playing() or fullscreen_media()


def load_mini_mode():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PREF_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, "MiniMode")
            return bool(value)
    except OSError:
        return False


def save_mini_mode(enabled):
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, PREF_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "MiniMode", 0, winreg.REG_DWORD, 1 if enabled else 0)
        return True
    except OSError:
        return False


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(value)
    except OSError:
        return False


def set_autostart(enabled):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                exe = sys.executable
                if os.path.basename(exe).lower() == "python.exe":
                    exe = os.path.join(os.path.dirname(exe), "pythonw.exe")
                cmd = '"{}" "{}" --minimized'.format(exe, os.path.abspath(__file__))
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
            else:
                winreg.DeleteValue(key, APP_NAME)
        return True
    except OSError as exc:
        messagebox.showerror("开机自启", "无法修改自启设置：{}".format(exc))
        return False


def read_idle_minutes(subgroup, setting, default):
    """Read current power plan timeout (minutes) so UI hints stay in sync."""
    try:
        out = subprocess.check_output(
            ["powercfg", "/q", "SCHEME_CURRENT", subgroup, setting],
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).decode("utf-8", errors="ignore")
    except Exception:
        return default
    ac = re.search(r"当前交流电源设置索引:\s*0x([0-9a-fA-F]+)", out)
    dc = re.search(r"当前直流电源设置索引:\s*0x([0-9a-fA-F]+)", out)
    vals = [int(m.group(1), 16) / 60 for m in (ac, dc) if m]
    if not vals:
        return default
    return int(round(min(vals)))


def read_idle_timeouts():
    return (
        read_idle_minutes("SUB_VIDEO", "VIDEOIDLE", 10),
        read_idle_minutes("SUB_SLEEP", "STANDBYIDLE", 30),
    )


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def blend(c1, c2, t):
    a, b = hex_to_rgb(c1), hex_to_rgb(c2)
    return "#{:02X}{:02X}{:02X}".format(
        *[int(a[i] + (b[i] - a[i]) * t) for i in range(3)]
    )


def rgba_overlay(base, accent, t):
    return blend(base, accent, t)


def rounded_points(x1, y1, x2, y2, r, steps=5):
    r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
    pts = []
    corners = [
        (x2 - r, y1 + r, -90),
        (x2 - r, y2 - r, 0),
        (x1 + r, y2 - r, 90),
        (x1 + r, y1 + r, 180),
    ]
    for cx, cy, start in corners:
        for i in range(steps + 1):
            a = math.radians(start + 90.0 * i / steps)
            pts.extend([cx + r * math.cos(a), cy + r * math.sin(a)])
    return pts


def round_rect(canvas, x1, y1, x2, y2, r, fill, outline="", width=1, tags=("rr",)):
    return canvas.create_polygon(
        rounded_points(x1, y1, x2, y2, r),
        fill=fill, outline=outline, smooth=True,
        tags=tags,
    )


def draw_icon(canvas, kind, cx, cy, color, tags=()):
    """Minimal geometric glyphs centred at (cx, cy)."""
    if kind == "moon":
        canvas.create_arc(cx - 8, cy - 8, cx + 8, cy + 8,
                          start=45, extent=270, style="pieslice", fill=color,
                          outline="", tags=tags)
        canvas.create_oval(cx - 1, cy - 9, cx + 11, cy + 3, fill=CARD,
                           outline="", tags=tags)
    elif kind == "sun":
        canvas.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, fill=color,
                           outline="", tags=tags)
        for a in range(0, 360, 45):
            rad = math.radians(a)
            canvas.create_line(
                cx + 7.5 * math.cos(rad), cy + 7.5 * math.sin(rad),
                cx + 10 * math.cos(rad), cy + 10 * math.sin(rad),
                fill=color, width=1.6, tags=tags,
            )
    elif kind == "clock":
        canvas.create_oval(cx - 8, cy - 8, cx + 8, cy + 8, outline=color,
                           width=1.6, tags=tags)
        canvas.create_line(cx, cy - 5, cx, cy, fill=color, width=1.6, tags=tags)
        canvas.create_line(cx, cy, cx + 4, cy + 2, fill=color, width=1.6, tags=tags)
    elif kind == "dial":
        canvas.create_arc(cx - 8, cy - 8, cx + 8, cy + 8,
                          start=135, extent=270, style="arc", outline=color,
                          width=1.7, tags=tags)
        canvas.create_line(cx + 2, cy - 3, cx + 6, cy - 7, fill=color,
                           width=1.8, tags=tags)
        canvas.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill=color,
                           outline="", tags=tags)
    elif kind == "power":
        canvas.create_arc(cx - 8, cy - 8, cx + 8, cy + 8,
                          start=-55, extent=290, style="arc", outline=color,
                          width=1.8, tags=tags)
        canvas.create_line(cx, cy - 10, cx, cy - 1, fill=color,
                           width=1.8, tags=tags)


class DeckButton:
    def __init__(self, app, y, num, label, accent, icon, command):
        self.app = app
        self.c = app.canvas
        self.y = y
        self.num = num
        self.label = label
        self.accent = accent
        self.icon = icon
        self.command = command
        self.hover = False
        self.ids = {}
        self.tag = "btn_{}".format(num)
        self.vis_tag = "vis_{}".format(self.tag)
        self._draw(num, label, False)
        self.c.tag_bind(self.tag, "<Enter>", self._on_enter)
        self.c.tag_bind(self.tag, "<Leave>", self._on_leave)
        # Canvas dispatches <Button-1> only to the topmost item's tags, so
        # bind both the permanent hit rect and the visual items above it.
        self.c.tag_bind(self.tag, "<Button-1>", self._on_click)
        self.c.tag_bind(self.vis_tag, "<Button-1>", self._on_click)

    def _draw(self, num, label, active):
        c = self.c
        y = self.y
        x1, x2 = 16, W - 16
        # Permanent hit target: never deleted, so hover redraws cannot
        # re-trigger <Enter>/<Leave> in an infinite loop.
        if "hit" not in self.ids:
            self.ids["hit"] = c.create_rectangle(
                x1, y, x2, y + 48, fill=CARD, outline="", tags=(self.tag,)
            )

        fill = rgba_overlay(CARD, self.accent, 0.13 if active else 0.025)
        line = rgba_overlay(CARD_LINE, self.accent, 0.42 if active else 0.14)
        self.ids["bg"] = round_rect(
            c, x1, y, x2, y + 48, 12, fill, line, 1, tags=(self.vis_tag,)
        )
        self.ids["stripe"] = round_rect(
            c, x1, y + 9, x1 + 3.5, y + 39, 2,
            self.accent if active else rgba_overlay(CARD, self.accent, 0.42),
            tags=(self.vis_tag,),
        )

        icon_color = self.accent if active else rgba_overlay(MUTED, self.accent, 0.55)
        draw_icon(c, self.icon, 40, y + 24, icon_color, tags=(self.vis_tag,))

        self.ids["num"] = c.create_text(
            66, y + 24, text=num, anchor="w",
            fill=self.accent if active else rgba_overlay(DIM, self.accent, 0.6),
            font=(FONT_NUM, 10, "bold"), tags=(self.vis_tag,),
        )
        self.ids["label"] = c.create_text(
            92, y + 24, text=label, anchor="w",
            fill=INK if active else "#C7D5EA",
            font=(FONT_UI, 10, "bold"), tags=(self.vis_tag,),
        )
        self.ids["chevron"] = c.create_text(
            x2 - 16, y + 24, text="›", anchor="e",
            fill=self.accent if active else DIM,
            font=(FONT_UI, 15, "bold"), tags=(self.vis_tag,),
        )

    def _redraw(self, num, label):
        for item in self.c.find_withtag(self.vis_tag):
            self.c.delete(item)
        for key in ("bg", "stripe", "num", "label", "chevron"):
            self.ids.pop(key, None)
        self._draw(num, label, self.hover)

    def _on_enter(self, _=None):
        self.hover = True
        self._redraw(self.num, self.label)

    def _on_leave(self, _=None):
        self.hover = False
        self._redraw(self.num, self.label)

    def _on_click(self, _=None):
        self.command()


class ToggleSwitch:
    def __init__(self, app, x, y, label, initial, command):
        self.app = app
        self.c = app.canvas
        self.x = x
        self.y = y
        self.label = label
        self.value = initial
        self.command = command
        self.tag = "toggle_{}".format(label)
        self.ids = {}
        self._draw()
        self.c.tag_bind(self.tag, "<Button-1>", self._click)

    def _draw(self):
        c = self.c
        x, y = self.x, self.y
        self.ids["label"] = c.create_text(
            x, y + 10, text=self.label, anchor="w",
            fill="#C7D5EA", font=(FONT_UI, 9), tags=(self.tag,)
        )
        self.ids["track"] = round_rect(
            c, x + 40, y + 2, x + 66, y + 18, 8, "#26364F", "#334766",
            tags=(self.tag, "rr")
        )
        self.ids["knob"] = c.create_oval(
            x + 41, y + 4, x + 53, y + 16,
            fill="#FFFFFF", outline="", tags=(self.tag,)
        )
        self._apply()

    def _apply(self):
        c = self.c
        x, y = self.x, self.y
        on = self.value
        track = BLUE if on else "#26364F"
        c.itemconfigure(
            self.ids["track"],
            fill=track,
            outline=rgba_overlay(track, "#FFFFFF", 0.15) if on else "#334766",
        )
        knob_x = x + 59 if on else x + 47
        c.coords(self.ids["knob"], knob_x - 6, y + 4, knob_x + 6, y + 16)

    def _click(self, _=None):
        self.value = not self.value
        self._apply()
        self.command(self.value)

    def set(self, value):
        if self.value != value:
            self.value = value
            self._apply()


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("屏幕与待机小助手")
        self.root.geometry("+1180+90")
        self.root.resizable(False, False)
        self.root.configure(bg=BG_TOP)
        self.root.attributes("-topmost", True)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.idle_off, self.idle_sleep = read_idle_timeouts()
        self.end_time = None
        self.total_seconds = 0
        self.turn_off_at_end = False
        self.hb_stop = threading.Event()
        self.watch_wake = threading.Event()
        self.watch_thread = None
        self.media_active = False
        self.media_pause_until = 0.0
        self.buttons = []
        self.toggles = {}
        self.mini_mode = False
        self.mini_hover = None
        self.drag_origin = None

        self.canvas = tk.Canvas(root, width=W, height=H, bg=BG_TOP,
                                highlightthickness=0, bd=0)
        self.canvas.pack()
        self._build()
        self.mini_canvas = tk.Canvas(root, width=MW, height=MH, bg=BG_TOP,
                                     highlightthickness=0, bd=0)
        self._build_mini()
        root.bind("<F9>", lambda _: self.set_mini_mode(not self.mini_mode))
        self._start_media_watch()
        self.refresh()

    def _build(self):
        c = self.canvas

        # Subtle vertical gradient background
        for y in range(H):
            c.create_line(0, y, W, y, fill=blend(BG_TOP, BG_BOT, y / H))

        # Soft header glow band
        for y in range(0, 92):
            t = (1 - y / 92) ** 2
            c.create_line(0, y, W, y, fill=blend(BG_TOP, "#1A2E52", 0.55 * t))

        # Header typography
        c.create_text(20, 24, text="DESKTOP POWER DECK", anchor="w",
                      fill="#5D82C4", font=(FONT_NUM, 9, "bold"))
        c.create_text(20, 48, text="屏幕电源控制台", anchor="w",
                      fill=INK, font=(FONT_UI, 17, "bold"))
        c.create_text(20, 70, text="熄屏 · 保持亮屏 · 待机", anchor="w",
                      fill=MUTED, font=(FONT_UI, 9))

        # Status LED (native title bar handles minimize / close)
        self.led = c.create_oval(326, 46, 334, 54, fill=BLUE, outline="")
        c.create_text(318, 50, text="AUTO", anchor="e",
                      fill=DIM, font=(FONT_NUM, 9, "bold"))

        # Status card with circular countdown ring
        round_rect(c, 16, 96, W - 16, 252, 16, CARD, CARD_LINE, 1)
        c.create_text(30, 112, text="STATUS", anchor="w",
                      fill=DIM, font=(FONT_NUM, 9, "bold"))
        self.card_badge = c.create_text(
            W - 30, 112, text="AUTO OFF {:02d}:00".format(self.idle_off), anchor="e",
            fill=DIM, font=(FONT_NUM, 9, "bold")
        )

        cx, cy, r = W // 2, 168, 44
        c.create_oval(cx - 56, cy - 56, cx + 56, cy + 56,
                      outline="#1B2941", width=1)
        c.create_oval(cx - r, cy - r, cx + r, cy + r,
                      outline="#21304A", width=7)
        self.ring = c.create_arc(cx - r, cy - r, cx + r, cy + r,
                                 start=-90, extent=0, style="arc",
                                 outline=BLUE, width=7)
        self.big_text = c.create_text(cx, cy - 6, text="READY", anchor="center",
                                      fill=INK, font=(FONT_NUM, 20, "bold"))
        self.sub_text = c.create_text(
            cx, cy + 19, text="空闲 {} 分钟熄屏".format(self.idle_off),
            anchor="center", fill=MUTED, font=(FONT_UI, 9)
        )

        c.create_line(30, 232, W - 30, 232, fill="#1E2D45", width=1)
        c.create_text(
            30, 242, text="熄屏 {:02d}m  ·  待机 {:02d}m".format(self.idle_off, self.idle_sleep),
            anchor="w", fill=DIM, font=(FONT_NUM, 9)
        )
        c.create_text(W - 30, 242, text="AC POWER", anchor="e",
                      fill="#4E6B99", font=(FONT_NUM, 9, "bold"))

        # Main action buttons
        specs = [
            ("01", "马上熄屏", SLATE, "moon", self.on_screen_off),
            ("02", "保持亮屏 10 分钟", BLUE, "sun", lambda: self.start_keep_awake(10, False)),
            ("03", "保持亮屏 30 分钟", CYAN, "clock", lambda: self.start_keep_awake(30, False)),
            ("04", "自定义保持时长", GREEN, "dial", self.on_custom),
            ("05", "马上待机", VIOLET, "power", self.on_sleep),
        ]
        for i, (num, label, accent, icon, cmd) in enumerate(specs):
            y = 264 + i * 56
            self.buttons.append(DeckButton(self, y, num, label, accent, icon, cmd))

        # Bottom utility dock
        round_rect(c, 16, 548, W - 16, 580, 12, "#101A2B", "#1E2D45", 1)
        self.cancel_btn = round_rect(c, 26, 555, 110, 573, 8, "#1C2A42", "#2A3C5A", 1)
        self.cancel_text = c.create_text(68, 564, text="取消保持", anchor="center",
                                         fill=DIM, font=(FONT_UI, 9, "bold"))
        c.tag_bind(self.cancel_btn, "<Button-1>", lambda _: self.cancel_keep_awake())
        c.tag_bind(self.cancel_text, "<Button-1>", lambda _: self.cancel_keep_awake())

        self.toggles["topmost"] = ToggleSwitch(
            self, 128, 557, "置顶", True, self.toggle_topmost
        )
        self.toggles["autostart"] = ToggleSwitch(
            self, 240, 557, "自启", autostart_enabled(), self.toggle_autostart
        )

        self.mini_btn = round_rect(c, 308, 555, 344, 573, 8,
                                   "#1C2A42", "#2A3C5A", 1)
        self.mini_btn_text = c.create_text(326, 564, text="迷你", anchor="center",
                                           fill="#9FB4D4", font=(FONT_UI, 9, "bold"))
        for item in (self.mini_btn, self.mini_btn_text):
            c.tag_bind(item, "<Button-1>", lambda _: self.set_mini_mode(True))
            c.tag_bind(item, "<Enter>", self._mini_btn_enter)
            c.tag_bind(item, "<Leave>", self._mini_btn_leave)

    def _mini_btn_enter(self, _=None):
        self.canvas.itemconfigure(self.mini_btn, fill="#233756", outline=BLUE)
        self.canvas.itemconfigure(self.mini_btn_text, fill=INK)

    def _mini_btn_leave(self, _=None):
        self.canvas.itemconfigure(self.mini_btn, fill="#1C2A42", outline="#2A3C5A")
        self.canvas.itemconfigure(self.mini_btn_text, fill="#9FB4D4")

    def _build_mini(self):
        """Compact 400x40 borderless HUD bar with all five actions."""
        c = self.mini_canvas
        for y in range(MH):
            c.create_line(0, y, MW, y, fill=blend(BG_TOP, "#15243E", y / MH),
                          tags=("mini_drag",))
        # Frame accents
        c.create_line(0, 0, MW, 0, fill="#243754", tags=("mini_drag",))
        c.create_line(0, MH - 1, MW, MH - 1, fill="#1B2A42", tags=("mini_drag",))

        self.mini_led = c.create_oval(12, 16, 20, 24, fill=BLUE, outline="",
                                      tags=("mini_drag",))
        self.mini_status = c.create_text(27, 15, text="READY", anchor="w",
                                         fill=INK, font=(FONT_NUM, 11, "bold"),
                                         tags=("mini_drag",))
        self.mini_sub = c.create_text(27, 30, text="10m / 30m", anchor="w",
                                      fill=DIM, font=(FONT_NUM, 8),
                                      tags=("mini_drag",))
        c.create_line(108, 7, 108, MH - 7, fill="#243754", tags=("mini_drag",))

        specs = [
            ("01", "马上熄屏", SLATE, "moon", self.on_screen_off),
            ("02", "保持亮屏 10 分钟", BLUE, "sun", lambda: self.start_keep_awake(10, False)),
            ("03", "保持亮屏 30 分钟", CYAN, "clock", lambda: self.start_keep_awake(30, False)),
            ("04", "自定义保持时长", GREEN, "dial", self.on_custom),
            ("05", "马上待机", VIOLET, "power", self.on_sleep),
        ]
        self.mini_btns = []
        self.mini_actions = []
        for i, (num, label, accent, icon, cmd) in enumerate(specs):
            cx = 132 + i * 36
            tag = "mini_btn_{}".format(num)
            bg = round_rect(c, cx - 15, 6, cx + 15, 34, 8,
                            "#142238", "#233452", 1, tags=(tag,))
            draw_icon(c, icon, cx, MH // 2, accent, tags=(tag,))
            self.mini_actions.append(cmd)
            c.tag_bind(tag, "<Button-1>", lambda _, idx=i: self.mini_actions[idx]())
            c.tag_bind(tag, "<Enter>", lambda _, t=tag, b=bg, l=label: self._mini_hover(t, b, l))
            c.tag_bind(tag, "<Leave>", lambda _, t=tag, b=bg: self._mini_unhover(t, b))
            self.mini_btns.append((tag, bg, accent))

        c.create_line(300, 7, 300, MH - 7, fill="#243754", tags=("mini_drag",))

        self.expand_btn = round_rect(c, 308, 6, 352, 34, 8,
                                     "#1A2A44", "#2F466B", 1,
                                     tags=("mini_expand",))
        c.create_text(330, MH // 2, text="展开", anchor="center",
                      fill="#BFD2F0", font=(FONT_UI, 9, "bold"),
                      tags=("mini_expand",))
        c.tag_bind("mini_expand", "<Button-1>", lambda _: self.set_mini_mode(False))
        c.tag_bind("mini_expand", "<Enter>", lambda _: self._mini_utility_hover(self.expand_btn, True))
        c.tag_bind("mini_expand", "<Leave>", lambda _: self._mini_utility_hover(self.expand_btn, False))

        self.mini_close_btn = round_rect(c, 360, 6, 394, 34, 8,
                                         "#1B2235", "#2E3B52", 1,
                                         tags=("mini_close",))
        c.create_text(377, MH // 2, text="×", anchor="center",
                      fill=MUTED, font=(FONT_UI, 13, "bold"),
                      tags=("mini_close",))
        c.tag_bind("mini_close", "<Button-1>", lambda _: self.on_close())
        c.tag_bind("mini_close", "<Enter>", lambda _: self._mini_utility_hover(self.mini_close_btn, True))
        c.tag_bind("mini_close", "<Leave>", lambda _: self._mini_utility_hover(self.mini_close_btn, False))

        c.tag_bind("mini_drag", "<Button-1>", self._mini_drag_start)
        c.bind("<B1-Motion>", self._mini_drag_move)
        c.bind("<ButtonRelease-1>", self._mini_drag_end)

    def _mini_hover(self, tag, bg, label):
        self.mini_canvas.itemconfigure(bg, fill="#22365A", outline=BLUE)
        self.mini_hover = label
        self._update_mini_status()

    def _mini_unhover(self, tag, bg):
        self.mini_canvas.itemconfigure(bg, fill="#142238", outline="#233452")
        self.mini_hover = None
        self._update_mini_status()

    def _mini_utility_hover(self, item, active):
        if item == self.expand_btn:
            self.mini_canvas.itemconfigure(
                item, fill="#243A5E" if active else "#1A2A44",
                outline=BLUE if active else "#2F466B",
            )
        else:
            self.mini_canvas.itemconfigure(
                item, fill="#3A2434" if active else "#1B2235",
                outline="#E06C75" if active else "#2E3B52",
            )

    def _mini_drag_start(self, event):
        self.drag_origin = (event.x_root - self.root.winfo_rootx(),
                            event.y_root - self.root.winfo_rooty())

    def _mini_drag_move(self, event):
        if self.drag_origin is None or not self.mini_mode:
            return
        dx, dy = self.drag_origin
        self.root.geometry("+{}+{}".format(event.x_root - dx, event.y_root - dy))

    def _mini_drag_end(self, _=None):
        self.drag_origin = None

    def set_mini_mode(self, enabled):
        if self.mini_mode == bool(enabled):
            return
        x, y = self.root.winfo_rootx(), self.root.winfo_rooty()
        enabled = bool(enabled)
        if enabled:
            self.canvas.pack_forget()
            self.mini_canvas.pack()
            self.root.overrideredirect(True)
            self.mini_mode = True
            self.root.geometry("{}x{}+{}+{}".format(MW, MH, x, y))
        else:
            self.root.overrideredirect(False)
            self.mini_canvas.pack_forget()
            self.canvas.pack()
            self.mini_mode = False
            self.root.update_idletasks()
            self.root.geometry("{}x{}+{}+{}".format(W, H, x, y))
            self.root.update()
            set_dark_titlebar(self.root.winfo_id())
        self.root.attributes("-topmost", self.toggles["topmost"].value)
        save_mini_mode(enabled)
        self._update_mini_status()

    def _update_mini_status(self):
        if not self.mini_mode:
            return
        c = self.mini_canvas
        if self.end_time is None and self.media_active:
            status, sub, led = "MEDIA", "媒体保活 · 不熄屏", GREEN
        elif self.end_time is None:
            status, sub, led = "READY", "{}m / {}m".format(self.idle_off, self.idle_sleep), BLUE
        else:
            left = max(0, int(self.end_time - time.monotonic()))
            mins, secs = divmod(left, 60)
            status, sub, led = "{:02d}:{:02d}".format(mins, secs), "保持亮屏中", GREEN
        if self.mini_hover:
            sub = self.mini_hover
        state = (status, sub, led)
        if getattr(self, "_mini_cache", None) == state:
            return
        self._mini_cache = state
        c.itemconfigure(self.mini_status, text=status)
        c.itemconfigure(self.mini_sub, text=sub)
        c.itemconfigure(self.mini_led, fill=led)

    def _start_media_watch(self):
        """Single keeper thread: watches media playback and owns all execution-state calls."""
        def loop():
            if HAS_WASAPI:
                try:
                    comtypes.CoInitializeEx(comtypes.COINIT_APARTMENTTHREADED)
                except Exception:
                    pass
            keeping = False
            try:
                while not self.hb_stop.is_set():
                    media = (time.monotonic() >= self.media_pause_until and media_playing())
                    self.media_active = media
                    should_keep = (self.end_time is not None) or media
                    if should_keep:
                        pulse_keep_awake()
                        keeping = True
                    elif keeping:
                        release_keep_awake()
                        keeping = False
                    self.watch_wake.wait(WATCH_SEC)
                    self.watch_wake.clear()
            finally:
                if keeping:
                    release_keep_awake()
                if HAS_WASAPI:
                    try:
                        comtypes.CoUninitialize()
                    except Exception:
                        pass

        self.watch_thread = threading.Thread(target=loop, daemon=True)
        self.watch_thread.start()

    def start_keep_awake(self, minutes, turn_off_at_end):
        self.end_time = time.monotonic() + minutes * 60
        self.total_seconds = minutes * 60
        self.turn_off_at_end = turn_off_at_end
        self.watch_wake.set()
        self.refresh()

    def cancel_keep_awake(self):
        self.end_time = None
        self.turn_off_at_end = False
        self.watch_wake.set()
        self.refresh()

    def on_screen_off(self):
        self.cancel_keep_awake()
        self.media_pause_until = time.monotonic() + 30
        self.watch_wake.set()
        turn_off_display()

    def on_sleep(self):
        self.cancel_keep_awake()
        self.media_pause_until = time.monotonic() + 30
        self.watch_wake.set()
        threading.Thread(target=suspend_now, daemon=True).start()

    def toggle_topmost(self, value):
        self.root.attributes("-topmost", value)

    def toggle_autostart(self, value):
        if not set_autostart(value):
            self.toggles["autostart"].set(not value)

    def on_custom(self):
        dlg = tk.Toplevel(self.root)
        dlg.title("自定义保持时长")
        dlg.geometry("320x220+1200+300")
        dlg.resizable(False, False)
        dlg.configure(bg=BG_TOP)
        dlg.attributes("-topmost", True)
        dlg.transient(self.root)
        dlg.grab_set()

        dc = tk.Canvas(dlg, width=320, height=220, bg=BG_TOP, highlightthickness=0)
        dc.pack()
        for y in range(220):
            dc.create_line(0, y, 320, y, fill=blend(BG_TOP, BG_BOT, y / 220))
        round_rect(dc, 14, 14, 306, 206, 14, CARD, CARD_LINE, 1)
        dc.create_text(30, 38, text="CUSTOM TIMER", anchor="w",
                       fill=GREEN, font=(FONT_NUM, 9, "bold"))
        dc.create_text(30, 62, text="自定义保持亮屏时长（分钟）", anchor="w",
                       fill=INK, font=(FONT_UI, 11, "bold"))

        entry = tk.Entry(dlg, font=(FONT_NUM, 16, "bold"), bg="#0B1220", fg=INK,
                         insertbackground=GREEN, relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=CARD_LINE,
                         highlightcolor=GREEN, justify="center")
        entry.place(x=58, y=82, width=204, height=40)
        entry.insert(0, "45")
        entry.focus_set()

        off_var = tk.BooleanVar(value=False)
        tk.Checkbutton(dlg, text="到时立即熄屏（默认恢复系统 {} 分钟熄屏）".format(self.idle_off),
                       variable=off_var, bg=CARD, fg=MUTED, activebackground=CARD,
                       activeforeground="#C7D5EA", selectcolor="#0B1220",
                       font=(FONT_UI, 9)).place(x=30, y=134)

        def pill(x1, y1, x2, y2, text, fill, command):
            bg = round_rect(dc, x1, y1, x2, y2, 9, fill)
            tx = dc.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=text,
                                anchor="center", fill=INK, font=(FONT_UI, 10, "bold"))
            for item in (bg, tx):
                dc.tag_bind(item, "<Button-1>", lambda _: command())

        def confirm():
            try:
                mins = int(entry.get().strip())
            except ValueError:
                mins = 0
            if not 1 <= mins <= 1440:
                messagebox.showerror("输入无效", "请输入 1 到 1440 之间的整数分钟。", parent=dlg)
                return
            dlg.destroy()
            self.start_keep_awake(mins, off_var.get())

        pill(176, 168, 288, 196, "开始计时", GREEN, confirm)
        pill(128, 168, 168, 196, "取消", "#22324E", dlg.destroy)
        entry.bind("<Return>", lambda _: confirm())

    def refresh(self):
        c = self.canvas
        self._update_mini_status()
        if self.end_time is None and self.media_active:
            c.itemconfigure(self.ring, outline=GREEN, extent=360)
            c.itemconfigure(self.big_text, text="MEDIA", fill=INK)
            c.itemconfigure(self.sub_text, text="媒体播放中 · 不熄屏不待机", fill=GREEN)
            c.itemconfigure(self.card_badge, text="MEDIA KEEP AWAKE", fill=GREEN)
            c.itemconfigure(self.led, fill=GREEN)
            c.itemconfigure(self.cancel_btn, fill="#1C2A42", outline="#2A3C5A")
            c.itemconfigure(self.cancel_text, text="媒体保活", fill=DIM)
        elif self.end_time is None:
            c.itemconfigure(self.ring, outline=BLUE, extent=0)
            c.itemconfigure(self.big_text, text="READY", fill=INK)
            c.itemconfigure(
                self.sub_text, text="空闲 {} 分钟熄屏".format(self.idle_off), fill=MUTED
            )
            c.itemconfigure(
                self.card_badge, text="AUTO OFF {:02d}:00".format(self.idle_off), fill=DIM
            )
            c.itemconfigure(self.led, fill=BLUE)
            c.itemconfigure(self.cancel_btn, fill="#1C2A42", outline="#2A3C5A")
            c.itemconfigure(self.cancel_text, text="取消保持", fill=DIM)
        else:
            left = self.end_time - time.monotonic()
            if left <= 0:
                if self.turn_off_at_end:
                    self.cancel_keep_awake()
                    turn_off_display()
                else:
                    self.cancel_keep_awake()
                self.root.after(500, self.refresh)
                return
            ratio = max(0.0, min(1.0, left / self.total_seconds))
            mins, secs = divmod(int(left), 60)
            c.itemconfigure(self.ring, outline=GREEN, extent=360 * ratio)
            c.itemconfigure(self.big_text, text="{:02d}:{:02d}".format(mins, secs), fill=INK)
            c.itemconfigure(self.sub_text,
                            text="保持亮屏中 · 到时熄屏" if self.turn_off_at_end else "保持亮屏中",
                            fill=GREEN)
            c.itemconfigure(
                self.card_badge,
                text="KEEP AWAKE · MEDIA" if self.media_active else "KEEP AWAKE",
                fill=GREEN)
            c.itemconfigure(self.led, fill=GREEN)
            c.itemconfigure(self.cancel_btn, fill="#2A2140", outline=VIOLET)
            c.itemconfigure(self.cancel_text, text="取消保持", fill="#D8C8FF")
        self.root.after(500, self.refresh)

    def on_close(self):
        self.hb_stop.set()
        self.watch_wake.set()
        if self.watch_thread is not None:
            self.watch_thread.join(2.5)
        release_keep_awake()
        self.root.destroy()


def main():
    if not acquire_single_instance():
        return
    enable_dpi_awareness()
    root = tk.Tk()
    app = App(root)
    root.update_idletasks()
    if "--mini" in sys.argv or load_mini_mode():
        app.set_mini_mode(True)
    root.update()
    if not app.mini_mode:
        set_dark_titlebar(root.winfo_id())
    if "--minimized" in sys.argv and not app.mini_mode:
        root.iconify()
    root.mainloop()


if __name__ == "__main__":
    main()
