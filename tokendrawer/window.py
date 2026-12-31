"""The dashboard window: blur, corners, and what the page can ask for.

The native code comes from the window test (docs/WINDOW-TEST.md).
"""

import ctypes
import threading
import winreg
from ctypes import wintypes
from pathlib import Path
from urllib.parse import urlencode

import webview

from . import background, paths, settings
from .dashboard import Dashboard

TITLE = "TokenDrawer"
PAGE = Path(__file__).parent / "web" / "index.html"
WIDTH, HEIGHT = 1240, 1000
MIN_SIZE = (900, 600)

# The page only uses its own files. This also blocks lookups by the browser engine. Its
# Microsoft account part has its own networking and can still connect (see README).
BROWSER_ARGUMENTS = (" --disable-background-networking --disable-component-update --disable-sync"
                     " --disable-domain-reliability --no-pings"
                     ' --host-resolver-rules="MAP * ~NOTFOUND"')

user32 = ctypes.WinDLL("user32")
gdi32 = ctypes.WinDLL("gdi32")
dwm = ctypes.WinDLL("dwmapi")
comctl = ctypes.WinDLL("comctl32")

LRESULT = ctypes.c_ssize_t
SUBCLASSPROC = ctypes.WINFUNCTYPE(
    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    ctypes.c_size_t, ctypes.c_size_t)


class BlurBehind(ctypes.Structure):
    _fields_ = [("flags", wintypes.DWORD), ("enable", wintypes.BOOL),
                ("region", wintypes.HRGN), ("on_max", wintypes.BOOL)]


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


comctl.SetWindowSubclass.argtypes = [wintypes.HWND, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
comctl.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
comctl.DefSubclassProc.restype = LRESULT
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MonitorInfo)]
gdi32.CreateRectRgn.restype = wintypes.HRGN
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwm.DwmEnableBlurBehindWindow.argtypes = [wintypes.HWND, ctypes.c_void_p]

WM_QUERYENDSESSION = 0x11
WM_SIZE, WM_NCCALCSIZE, WM_NCPAINT, WM_NCACTIVATE, WM_NCLBUTTONDOWN = 0x05, 0x83, 0x85, 0x86, 0xA1
WM_DRAWCAPTION, WM_DRAWFRAME = 0xAE, 0xAF  # undocumented, sent by the theme engine
WS_VISIBLE = 0x10000000
NO_ORDER, NO_ACTIVATE, FRAME_CHANGED = 4, 0x10, 0x20  # SetWindowPos
FRAME_STYLES = 0x00CF0000  # title bar, system menu, sizing border, minimize and maximize
HIT = {"left": 10, "right": 11, "top": 12, "top-left": 13, "top-right": 14,
       "bottom": 15, "bottom-left": 16, "bottom-right": 17}
# DwmSetWindowAttribute
FRAME, DARK, CORNERS, BORDER, BACKDROP = 2, 20, 33, 34, 38


def set_attribute(hwnd, attribute, value) -> bool:
    value = ctypes.c_uint(value)
    return dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), 4) == 0


def monitor_info(monitor) -> MonitorInfo:
    info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    return info


def transparency_effects() -> bool:
    """Windows' own "Transparency effects" setting."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "EnableTransparency")[0] != 0
    except OSError:
        return True


def run_js_soon(window, script):
    """Not on the window's thread, which has to answer the page."""
    threading.Thread(target=window.run_js, args=(script,), daemon=True).start()


class NativeWindow:
    """Owns the native side. attach, apply and _message run on the window's own thread."""

    styles = FRAME_STYLES

    def __init__(self, look: dict, on_blur_change):
        self.look = look
        self.on_blur_change = on_blur_change  # called when Windows turns blur on or off
        self.blurred = look["level"] > 0 and transparency_effects()
        self.form = None
        self.hwnd = None
        self.minimized = False
        self.ending = False  # Windows is shutting down, or Setup wants to replace the program
        self._proc = SUBCLASSPROC(self._message)  # must stay referenced

    def attach(self, form):
        self.form = form
        self.hwnd = form.Handle.ToInt32()
        from System.Drawing import Color
        form.BackColor = Color.Black  # plain black is what DWM treats as see-through
        form.webview.AllowExternalDrop = False  # a dropped file would replace the page
        # pywebview thinks the window is frameless, so it does no frame arithmetic of its own.
        # Windows gets the real styles, for snapping, animations and the taskbar menu.
        user32.SetWindowLongW(self.hwnd, -16, user32.GetWindowLongW(self.hwnd, -16) | self.styles)
        comctl.SetWindowSubclass(self.hwnd, self._proc, 1, 0)
        self.apply()
        self._place()

    def _place(self):
        """Center on the screen, no larger than fits. Also makes Windows drop the frame."""
        area = monitor_info(user32.MonitorFromWindow(self.hwnd, 2)).work
        scale = user32.GetDpiForWindow(self.hwnd) / 96
        margin = round(24 * scale)
        width = min(round(WIDTH * scale), area.right - area.left - margin)
        height = min(round(HEIGHT * scale), area.bottom - area.top - margin)
        user32.SetWindowPos(self.hwnd, None, (area.left + area.right - width) // 2,
                            (area.top + area.bottom - height) // 2, width, height,
                            NO_ORDER | NO_ACTIVATE | FRAME_CHANGED)

    def apply(self):
        """Set theme, blur and corners. Falls back to solid when blur isn't available."""
        hwnd, theme = self.hwnd, self.look["theme"]
        dark = self.form.is_dark_theme() if theme == "windows" else theme == "dark"
        set_attribute(hwnd, DARK, 1 if dark else 0)
        # An empty blur region means: use the window's own alpha, pixel by pixel
        region = gdi32.CreateRectRgn(0, 0, -1, -1)
        dwm.DwmEnableBlurBehindWindow(hwnd, ctypes.byref(BlurBehind(3, True, region, False)))
        gdi32.DeleteObject(region)
        blur = self.look["level"] > 0 and transparency_effects() and set_attribute(hwnd, BACKDROP, 3)
        if not blur:
            set_attribute(hwnd, BACKDROP, 1)
        set_attribute(hwnd, CORNERS, 2 if blur else 1)  # Windows' rounding, or drawn by the page
        set_attribute(hwnd, BORDER, 0xFFFFFFFF if blur else 0xFFFFFFFE)
        set_attribute(hwnd, FRAME, 2 if blur else 1)  # Windows' frame and shadow
        self.blurred = blur

    def theme_changed(self):
        """pywebview resets the backdrop when a Windows setting changes, so set ours again."""
        if self.hwnd:
            before = self.blurred
            self.apply()
            if self.blurred != before:
                self.on_blur_change()

    def run(self, action):
        from System import Action
        self.form.BeginInvoke(Action(action))

    def run_and_wait(self, action):
        from System import Action
        self.form.Invoke(Action(action))

    def open(self):
        """Show the window again, from the tray or from behind other windows."""
        hidden = not self.form.Visible
        self.form.Show()
        if user32.IsIconic(self.hwnd):
            user32.ShowWindow(self.hwnd, 9)
        self.form.Activate()
        if hidden:
            self._show_page()

    def _show_page(self):
        """A see-through WebView2 stays invisible after a restore until it is hidden and shown."""
        self.form.webview.Visible = False
        self.form.webview.Visible = True

    def _message(self, hwnd, message, wparam, lparam, _id, _data):
        if message == WM_QUERYENDSESSION:
            self.ending = True
        if message == WM_NCCALCSIZE and wparam:
            if user32.IsZoomed(hwnd):  # a maximized window hangs over the screen edge
                edge = user32.GetSystemMetrics(32) + user32.GetSystemMetrics(92)
                rect = wintypes.RECT.from_address(lparam)
                rect.left += edge
                rect.top += edge
                rect.right -= edge
                rect.bottom -= edge
            return 0
        if message in (WM_DRAWCAPTION, WM_DRAWFRAME) or (message == WM_NCPAINT and not self.blurred):
            return 0  # otherwise an old-style frame shows through
        if message == WM_NCACTIVATE:
            # Always say "active", to keep the blur when another window has focus. Not marked
            # as visible during the call, or Windows draws an old-style title bar.
            style = user32.GetWindowLongW(hwnd, -16)
            user32.SetWindowLongW(hwnd, -16, style & ~WS_VISIBLE)
            result = user32.DefWindowProcW(hwnd, message, 1, -1)
            user32.SetWindowLongW(hwnd, -16, style)
            return result
        result = comctl.DefSubclassProc(hwnd, message, wparam, lparam)
        if message == WM_SIZE:
            if wparam == 1:  # minimized
                self.minimized = True
            elif self.minimized:
                self.minimized = False
                self.run(self._show_page)
        return result


class Api:
    """Called from the page. Every call runs in its own thread, so the window never waits."""

    def __init__(self, dashboard: Dashboard, native: NativeWindow, settings_path: Path, set_startup, startup,
                 widget):
        self._dashboard = dashboard
        self._set_startup = set_startup
        self._startup = startup
        self._widget = widget
        self._native = native
        self._settings_path = settings_path
        self._look_lock = threading.Lock()

    def load(self):
        self._dashboard.load()

    def refresh(self):
        self._dashboard.refresh()

    def view(self, period, project):
        return self._dashboard.view(period, project)

    def cloud_info(self):
        return self._dashboard.cloud_info()

    def preview_report(self, text):
        return self._dashboard.preview_report(text)

    def add_report(self, text, target):
        return self._dashboard.add_report(text, target)

    def remove_project(self, name):
        self._dashboard.remove_project(name)

    def set_receiver(self, address):
        return self._dashboard.set_receiver(address)

    def look(self, theme, level):
        """Apply and remember the appearance. Returns whether the window is blurred."""
        with self._look_lock:
            self._native.look = settings.clean(theme, level)
            self._native.run_and_wait(self._native.apply)
            settings.save(self._settings_path, self._native.look)
            self._widget.set_look(self._native.look)
            return self._native.blurred

    def blurred(self):
        return self._native.blurred

    def startup(self):
        """Whether it starts with Windows, or None when that isn't possible."""
        return self._startup.on if self._startup.available else None

    def set_startup(self, on):
        self._set_startup(bool(on))
        return self.startup()

    def widget(self):
        return self._widget.on

    def set_widget(self, on):
        self._widget.set(on=bool(on))

    def resize(self, edge):
        def start():
            user32.ReleaseCapture()
            user32.SendMessageW(self._native.hwnd, WM_NCLBUTTONDOWN, HIT[edge], 0)
        self._native.run(start)

    def minimize(self):
        self._native.run(lambda: user32.ShowWindow(self._native.hwnd, 6))

    def maximize(self):
        self._native.run(lambda: user32.ShowWindow(
            self._native.hwnd, 9 if user32.IsZoomed(self._native.hwnd) else 3))

    def close(self):
        self._native.run(lambda: self._native.form.Close())


def open_window(db: Path, projects: Path, tray=False):
    """Show the dashboard until it is closed. With tray, start as an icon next to the clock."""
    from .widget import Widget
    only = None
    if Path(db) == paths.default_db_path():  # made-up data can be open next to the real one
        only = background.OnlyOne()
        if not only.first:
            if not tray:
                only.show_first()
            return
    startup = background.Startup()
    icon = None
    # With made-up logs, don't show the real limits next to them
    own = Path(projects) == paths.projects_dir()
    dashboard = Dashboard(db, projects, claude_file=paths.claude_file() if own else None)
    settings_path = Path(db).parent / "settings.json"
    window = None

    def show_icon():  # without it, a hidden window could not be opened or stopped
        icon.show(startup.on or widget.on or not native.form.Visible)

    def set_startup(on):
        startup.set(on)
        native.run_and_wait(show_icon)

    def widget_changed():
        native.run(show_icon)
        run_js_soon(window, f"drawWidget({str(widget.on).lower()})")

    def leave():  # from the icon's menu
        native.ending = True
        native.form.Close()

    def closing():
        if (startup.on or widget.on) and not native.ending:
            native.form.Hide()
            show_icon()
            return False
        widget.end()
        icon.remove()

    native = NativeWindow(settings.load(settings_path), lambda: run_js_soon(window, "blurChanged()"))
    widget = Widget(native.look, Path(db).parent / "widget.json", dashboard,
                    lambda: native.run(native.open), widget_changed)
    # A file address, because pywebview starts a local web server for a plain path.
    # The appearance goes along, so the page is right from the first frame.
    look = urlencode({**native.look, "blurred": int(native.blurred)})
    window = webview.create_window(
        TITLE, f"{PAGE.as_uri()}#{look}", js_api=Api(dashboard, native, settings_path, set_startup, startup, widget),
        width=WIDTH, height=HEIGHT, min_size=MIN_SIZE, transparent=True, frameless=True,
        easy_drag=False)

    from webview.platforms import edgechromium, winforms

    class OfflineBrowser(edgechromium.WebView2):
        def EnsureCoreWebView2Async(self, environment):  # pywebview has no setting for this
            self.CreationProperties.AdditionalBrowserArguments += BROWSER_ARGUMENTS
            return super().EnsureCoreWebView2Async(environment)

    edgechromium.WebView2 = OfflineBrowser
    original = winforms.BrowserView.BrowserForm.update_title_bar_theme

    def update_theme(form):
        original(form)
        for each in (native, widget):
            if each.hwnd == form.Handle.ToInt32():
                each.theme_changed()

    winforms.BrowserView.BrowserForm.update_title_bar_theme = update_theme

    # pywebview shows a see-through window as soon as the page starts loading
    show_first = edgechromium.EdgeChrome.on_navigation_start

    def navigation_start(browser, sender, args):
        if browser.pywebview_window is not window:
            widget.opened(browser.pywebview_window)
        elif not tray:
            show_first(browser, sender, args)

    edgechromium.EdgeChrome.on_navigation_start = navigation_start

    def ready():
        nonlocal icon
        native.attach(window.native)
        icon = background.TrayIcon(native.open, leave, widget)
        icon.show(startup.on or widget.on or tray)
        widget.start()
        if only:
            only.on_show(lambda: native.run(native.open))
        window.native.webview.CoreWebView2InitializationCompleted += allow_drag

    def allow_drag(sender, args):  # makes "app-region: drag" work, a real title bar drag
        if args.IsSuccess:
            sender.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True

    window.events.before_show += ready
    window.events.closing += closing
    webview.start(gui="edgechromium", icon=str(background.ICON))
