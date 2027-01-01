"""The desktop widget: a small floating window with the plan limits."""

import ctypes
import json
import threading
from ctypes import wintypes
from pathlib import Path
from urllib.parse import urlencode

import webview

from . import settings
from .limits import CARD
from .window import (FRAME_CHANGED, NO_ACTIVATE, NO_ORDER, WM_NCLBUTTONDOWN, NativeWindow, monitor_info,
                     run_js_soon, user32)

TITLE = "TokenDrawer limits"
PAGE = Path(__file__).parent / "web" / "widget.html"
WIDTH = 290
MARGIN = 24


def height_for(hidden) -> int:
    """Two limits next to each other in every row."""
    return 72 + 52 * ((len(CARD) - len(hidden) + 1) // 2)


WM_DISPLAYCHANGE, WM_EXITSIZEMOVE = 0x7E, 0x232
CAPTION = 0x00C00000
TOOL_WINDOW, APP_WINDOW = 0x80, 0x40000  # not in, or in, the taskbar and Alt+Tab
SHOW_WITHOUT_ACTIVATING = 8
TITLE_BAR = 2

user32.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
user32.MonitorFromRect.restype = wintypes.HMONITOR
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short


def full_screen_on(monitor) -> bool:
    """Whether the window in use fills this monitor, such as a video, game or presentation."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd or user32.MonitorFromWindow(hwnd, 2) != monitor:
        return False
    if user32.GetWindowLongW(hwnd, -16) & CAPTION == CAPTION:
        return False  # only maximized
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, name, 64)
    if name.value in ("Progman", "WorkerW"):  # the desktop itself
        return False
    rect, screen = wintypes.RECT(), monitor_info(monitor).monitor
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return (rect.left <= screen.left and rect.top <= screen.top
            and rect.right >= screen.right and rect.bottom >= screen.bottom)


class Widget(NativeWindow):
    """Made when it is first shown. After that it is only hidden, until the program ends."""

    styles = CAPTION | 0x00080000  # with a system menu, but no sizing or snapping

    def __init__(self, look: dict, path: Path, dashboard, open_dashboard, on_change):
        super().__init__(look, self._send_look)
        self.window = None
        self.open_dashboard = open_dashboard
        self._path = path
        self._dashboard = dashboard
        self._on_change = on_change  # called when it is shown or hidden
        self._prefs = settings.load_widget(path)
        self._lock = threading.Lock()
        self._started = False
        self._covered = False  # hidden for a full-screen window

    @property
    def on(self) -> bool:
        return self._prefs["on"]

    def card(self) -> dict:
        return self._dashboard.limits_card(self._prefs["hidden"])

    # ---- from any thread ----

    def start(self):
        """Make the window if the widget is on and has none yet."""
        with self._lock:
            if not self.on or self._started:
                return
            self._started = True
        look = urlencode({**self.look, "blurred": int(self.blurred)})
        options = {"js_api": Api(self), "width": WIDTH, "height": height_for(self._prefs["hidden"]),
                   "min_size": (WIDTH, height_for(CARD[1:])),
                   "transparent": True, "frameless": True, "easy_drag": False}
        # pywebview only makes another window when it is asked from another thread
        threading.Thread(target=webview.create_window, args=(TITLE, f"{PAGE.as_uri()}#{look}"),
                         kwargs=options, daemon=True).start()

    def set(self, **prefs):
        """Change on, top, hidden or the place, and remember it."""
        with self._lock:
            before = self._prefs
            self._prefs = {**before, **prefs}
            settings.save(self._path, self._prefs)
        self.start()
        if self.form:
            self.run(self.update)
            if "hidden" in prefs:
                self.run(self._place)
                run_js_soon(self.window, "update()")
        if self._prefs["on"] != before["on"]:
            self._on_change()

    def set_look(self, look: dict):
        self.look = look
        if self.form:
            self.run_and_wait(self.apply)
            self._send_look()

    def _send_look(self):
        run_js_soon(self.window, f"setLook({json.dumps({**self.look, 'blurred': bool(self.blurred)})})")

    # ---- on the window's own thread ----

    def opened(self, window):
        """The page starts loading. pywebview has kept the window hidden until now."""
        self.window = window
        self.attach(window.native)
        import System.Windows.Forms as WinForms
        self._add_menu(WinForms)
        self._timer = WinForms.Timer()
        self._timer.Interval = 1000
        self._timer.Tick += lambda sender, args: self._check_full_screen()
        self._timer.Start()
        window.events.closing += self._closing
        self.update()

    def _closing(self):
        if not self.ending:  # Alt+F4 only hides it
            self.set(on=False)
            return False

    def end(self):
        self.ending = True
        if self.form:
            self._timer.Stop()
            self.form.Close()

    def attach(self, form):
        hwnd = form.Handle.ToInt32()
        user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) & ~APP_WINDOW | TOOL_WINDOW)
        super().attach(form)

    def _place(self):
        """Where it was left, or at the top right. Always completely on a screen."""
        scale = user32.GetDpiForWindow(self.hwnd) / 96
        width = round(WIDTH * scale)
        height = round(height_for(self._prefs["hidden"]) * scale)
        x, y = self._prefs["x"], self._prefs["y"]
        if x is None:
            area = monitor_info(user32.MonitorFromWindow(self.hwnd, 1)).work  # 1: the main screen if on none
            x, y = area.right - width - round(MARGIN * scale), area.top + round(MARGIN * scale)
        else:
            rect = wintypes.RECT(x, y, x + width, y + height)
            area = monitor_info(user32.MonitorFromRect(ctypes.byref(rect), 2)).work
        x, y = settings.keep_inside(x, y, width, height, (area.left, area.top, area.right, area.bottom))
        user32.SetWindowPos(self.hwnd, None, x, y, width, height, NO_ORDER | NO_ACTIVATE | FRAME_CHANGED)

    def update(self):
        """Show or hide it, and keep it above other windows or not."""
        if self.form.TopMost != self._prefs["top"]:
            self.form.TopMost = self._prefs["top"]
        show = self.on and not self._covered
        if show and not self.form.Visible:
            user32.ShowWindow(self.hwnd, SHOW_WITHOUT_ACTIVATING)
            self._show_page()
        elif not show and self.form.Visible:
            self.form.Hide()

    def _check_full_screen(self):
        covered = (self.on and self._prefs["top"]
                   and full_screen_on(user32.MonitorFromWindow(self.hwnd, 2)))
        if covered != self._covered:
            self._covered = covered
            self.update()

    def _add_menu(self, WinForms):
        self._menu = WinForms.ContextMenuStrip()

        def add(text, action):
            item = self._menu.Items.Add(text)
            item.Click += lambda sender, args: action()
            return item

        top = add("Keep on top", lambda: self.set(top=not self._prefs["top"]))
        show = WinForms.ToolStripMenuItem("Show limits")
        self._menu.Items.Add(show)
        shown = {}

        def mark():
            hidden = self._prefs["hidden"]
            for name, item in shown.items():
                item.Checked = name not in hidden
                item.Enabled = name in hidden or len(hidden) < len(CARD) - 1  # the last one stays

        def switch(name):
            hidden = self._prefs["hidden"]
            self.set(hidden=[n for n in CARD if (n in hidden) != (n == name)])
            mark()

        for name in CARD:
            shown[name] = show.DropDownItems.Add(name)
            shown[name].Click += lambda sender, args, name=name: switch(name)

        def closing(sender, args):  # stay open, to choose more than one
            if args.CloseReason == WinForms.ToolStripDropDownCloseReason.ItemClicked:
                args.Cancel = True
        show.DropDown.Closing += closing
        self._menu.Items.Add(WinForms.ToolStripSeparator())
        add("Open TokenDrawer", self.open_dashboard)
        add("Hide widget", lambda: self.set(on=False))

        def opening(sender, args):
            top.Checked = self._prefs["top"]
            mark()
        self._menu.Opening += opening

    def show_menu(self):
        import System.Windows.Forms as WinForms
        self.form.Activate()  # or a click elsewhere would not close the menu
        self._menu.Show(WinForms.Cursor.Position)

    def drag(self):
        button = 2 if user32.GetSystemMetrics(23) else 1  # 23: left and right are swapped
        if user32.GetAsyncKeyState(button) < 0:  # still held down
            user32.ReleaseCapture()
            user32.SendMessageW(self.hwnd, WM_NCLBUTTONDOWN, TITLE_BAR, 0)

    def _message(self, hwnd, message, wparam, lparam, _id, _data):
        result = super()._message(hwnd, message, wparam, lparam, _id, _data)
        if message == WM_EXITSIZEMOVE:
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            self.set(x=rect.left, y=rect.top)
        elif message == WM_DISPLAYCHANGE:  # its screen may be gone, or back
            self.run(self._place)
        return result


class Api:
    """Called from the widget's page. Every call runs in its own thread."""

    def __init__(self, widget: Widget):
        self._widget = widget

    def card(self):
        return self._widget.card()

    def drag(self):
        self._widget.run(self._widget.drag)

    def menu(self):
        self._widget.run(self._widget.show_menu)

    def open(self):
        self._widget.open_dashboard()
