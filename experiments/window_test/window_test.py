"""Step 3a: can a pywebview window be rounded, see-through and blurred?

Run: .venv\\Scripts\\python experiments\\window_test\\window_test.py [blur|clear|solid] [dwm|region|css]

Not part of the app. It only shows sample text.
"""

import ctypes
import os
import sys
from ctypes import wintypes

import webview

HERE = os.path.dirname(os.path.abspath(__file__))
TITLE = "TokenDrawer window test"
RADIUS = 20
WIDTH, HEIGHT = 900, 640

user32 = ctypes.WinDLL("user32")
gdi32 = ctypes.WinDLL("gdi32")
dwm = ctypes.WinDLL("dwmapi")
comctl = ctypes.WinDLL("comctl32")

LRESULT = ctypes.c_ssize_t
SUBCLASSPROC = ctypes.WINFUNCTYPE(
    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    ctypes.c_size_t, ctypes.c_size_t)
comctl.SetWindowSubclass.argtypes = [wintypes.HWND, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
comctl.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
comctl.DefSubclassProc.restype = LRESULT
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
gdi32.CreateRoundRectRgn.restype = wintypes.HRGN
gdi32.CreateRectRgn.restype = wintypes.HRGN
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwm.DwmEnableBlurBehindWindow.argtypes = [wintypes.HWND, ctypes.c_void_p]

WM_SIZE, WM_NCCALCSIZE, WM_NCPAINT, WM_NCACTIVATE, WM_NCLBUTTONDOWN = 0x05, 0x83, 0x85, 0x86, 0xA1
WM_DRAWCAPTION, WM_DRAWFRAME = 0xAE, 0xAF  # undocumented, sent by the theme engine
FRAME_STYLES = 0x00CF0000  # title bar, system menu, sizing border, minimize and maximize
HIT = {"left": 10, "right": 11, "top": 12, "top-left": 13, "top-right": 14,
       "bottom": 15, "bottom-left": 16, "bottom-right": 17}


class BlurBehind(ctypes.Structure):
    _fields_ = [("flags", wintypes.DWORD), ("enable", wintypes.BOOL),
                ("region", wintypes.HRGN), ("on_max", wintypes.BOOL)]


def set_attribute(hwnd, attribute, value):
    value = ctypes.c_uint(value)
    return dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), 4)


class TestWindow:
    """Owns the native side. Everything here runs on the window's own thread."""

    def __init__(self, material, corners):
        self.material = material  # blur: Windows acrylic, clear: see-through, solid
        self.corners = corners  # dwm: Windows' own, region: cut to 20 px, css: drawn by the page
        self.form = None
        self.hwnd = None
        self.minimized = False
        self._proc = SUBCLASSPROC(self._message)  # must stay referenced

    def attach(self, form):
        self.form = form
        self.hwnd = form.Handle.ToInt32()
        from System.Drawing import Color
        form.BackColor = Color.Black  # plain black is what DWM treats as see-through
        # pywebview thinks the window is frameless, so it does no frame arithmetic of its own.
        # Windows gets the real styles, for snapping, animations and the taskbar menu.
        user32.SetWindowLongW(self.hwnd, -16, user32.GetWindowLongW(self.hwnd, -16) | FRAME_STYLES)
        comctl.SetWindowSubclass(self.hwnd, self._proc, 1, 0)
        self.apply()
        # Recalculate the frame, now that _message removes it, and restore the size that
        # pywebview reduced by the width of the old frame
        scale = user32.GetDpiForWindow(self.hwnd) / 96
        user32.SetWindowPos(self.hwnd, None, 0, 0, round(WIDTH * scale), round(HEIGHT * scale), 0x36)

    def apply(self):
        hwnd = self.hwnd
        blur = self.material == "blur"
        native = blur or self.corners == "dwm"
        # An empty blur region means: use the window's own alpha, pixel by pixel
        region = gdi32.CreateRectRgn(0, 0, -1, -1)
        dwm.DwmEnableBlurBehindWindow(hwnd, ctypes.byref(BlurBehind(3, True, region, False)))
        gdi32.DeleteObject(region)
        set_attribute(hwnd, 38, 3 if blur else 1)  # backdrop: acrylic or none
        set_attribute(hwnd, 33, 2 if self.corners == "dwm" else 1)  # Windows' rounding on or off
        set_attribute(hwnd, 34, 0xFFFFFFFF if native else 0xFFFFFFFE)  # border colour
        set_attribute(hwnd, 2, 2 if native else 1)  # Windows' frame and shadow
        self.cut()

    def run(self, action):
        from System import Action
        self.form.BeginInvoke(Action(action))

    def show_page(self):
        """A see-through WebView2 stays invisible after a restore until it is hidden and shown."""
        self.form.webview.Visible = False
        self.form.webview.Visible = True

    def cut(self):
        region = None
        if self.corners == "region" and not user32.IsZoomed(self.hwnd):
            rect = wintypes.RECT()
            user32.GetClientRect(self.hwnd, ctypes.byref(rect))
            size = round(2 * RADIUS * user32.GetDpiForWindow(self.hwnd) / 96)
            region = gdi32.CreateRoundRectRgn(0, 0, rect.right + 1, rect.bottom + 1, size, size)
        user32.SetWindowRgn(self.hwnd, region, True)

    def _message(self, hwnd, message, wparam, lparam, _id, _data):
        if message == WM_NCCALCSIZE and wparam:
            if user32.IsZoomed(hwnd):  # a maximized window hangs over the screen edge
                edge = user32.GetSystemMetrics(32) + user32.GetSystemMetrics(92)
                rect = wintypes.RECT.from_address(lparam)
                rect.left += edge
                rect.top += edge
                rect.right -= edge
                rect.bottom -= edge
            return 0
        if message in (WM_DRAWCAPTION, WM_DRAWFRAME) or (message == WM_NCPAINT and self.corners != "dwm"):
            return 0  # otherwise an old-style frame shows through
        if message == WM_NCACTIVATE:  # keep the blur when another window has focus
            return user32.DefWindowProcW(hwnd, message, 1, -1)
        result = comctl.DefSubclassProc(hwnd, message, wparam, lparam)
        if message == WM_SIZE:
            if self.corners == "region":
                self.cut()
            if wparam == 1:  # minimized
                self.minimized = True
            elif self.minimized:
                self.minimized = False
                self.run(self.show_page)
        return result


class Api:
    """Called from the page."""

    def __init__(self, native):
        self._native = native

    def state(self):
        return {"material": self._native.material, "corners": self._native.corners}

    def look(self, material, corners):
        def change():
            self._native.material, self._native.corners = material, corners
            self._native.apply()
        self._native.run(change)

    def resize(self, edge):
        def start():
            user32.ReleaseCapture()
            user32.SendMessageW(self._native.hwnd, WM_NCLBUTTONDOWN, HIT[edge], 0)
        self._native.run(start)

    def minimize(self):
        self._native.run(lambda: user32.ShowWindow(self._native.hwnd, 6))

    def maximize(self):
        self._native.run(lambda: user32.ShowWindow(self._native.hwnd, 9 if user32.IsZoomed(self._native.hwnd) else 3))

    def close(self):
        self._native.run(lambda: self._native.form.Close())


def main():
    material = sys.argv[1] if len(sys.argv) > 1 else "blur"
    corners = sys.argv[2] if len(sys.argv) > 2 else ("dwm" if material == "blur" else "css")
    native = TestWindow(material, corners)
    window = webview.create_window(
        TITLE, os.path.join(HERE, "window_test.html"), js_api=Api(native),
        width=WIDTH, height=HEIGHT, min_size=(480, 360), transparent=True, frameless=True, easy_drag=False)

    from webview.platforms import winforms
    original = winforms.BrowserView.BrowserForm.update_title_bar_theme

    def update_theme(form):  # pywebview resets the backdrop here, so set ours again
        original(form)
        if native.hwnd:
            native.apply()

    winforms.BrowserView.BrowserForm.update_title_bar_theme = update_theme

    def ready():
        native.attach(window.native)
        window.native.webview.CoreWebView2InitializationCompleted += allow_drag

    def allow_drag(sender, _args):  # makes "app-region: drag" work, a real title bar drag
        sender.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True

    window.events.before_show += ready
    webview.start(gui="edgechromium")


if __name__ == "__main__":
    main()
