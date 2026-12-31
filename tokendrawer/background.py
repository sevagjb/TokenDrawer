"""One window at a time, the icon next to the clock, and starting with Windows."""

import ctypes
import sys
import threading
import winreg
from ctypes import wintypes
from pathlib import Path

NAME = "TokenDrawer"
ICON = Path(__file__).parent / "web" / "app.ico"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
ERROR_ALREADY_EXISTS = 183
INFINITE = 0xFFFFFFFF

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
user32 = ctypes.WinDLL("user32")


class OnlyOne:
    """The first TokenDrawer waits for a signal; a second one gives it and stops."""

    def __init__(self, name=NAME):
        self._event = kernel32.CreateEventW(None, False, False, f"Local\\{name}.Show")
        self.first = ctypes.get_last_error() != ERROR_ALREADY_EXISTS

    def show_first(self):
        user32.AllowSetForegroundWindow(-1)  # lets the other one come to the front
        kernel32.SetEvent(self._event)

    def on_show(self, action):
        def wait():
            while kernel32.WaitForSingleObject(self._event, INFINITE) == 0:
                action()
        threading.Thread(target=wait, daemon=True).start()


class Startup:
    """The entry in Windows' own list of programs to start, for this user only."""

    def __init__(self, name=NAME, program=None):
        self._name = name
        # From source there is no fixed program to start
        self._program = program or (sys.executable if getattr(sys, "frozen", False) else None)

    @property
    def available(self) -> bool:
        return self._program is not None

    @property
    def on(self) -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                return bool(winreg.QueryValueEx(key, self._name)[0]) and self.available
        except OSError:
            return False

    def set(self, on: bool):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if on and self.available:
                winreg.SetValueEx(key, self._name, 0, winreg.REG_SZ, f'"{self._program}" --tray')
            else:
                try:
                    winreg.DeleteValue(key, self._name)
                except FileNotFoundError:
                    pass


class TrayIcon:
    """Every method runs on the window's own thread."""

    def __init__(self, on_open, on_exit, widget):
        import System.Windows.Forms as WinForms
        from System.Drawing import Icon
        self._menu = WinForms.ContextMenuStrip()
        def toggle():
            widget.set(on=not widget.on)
        for text, action in (("Open TokenDrawer", on_open), ("Show widget", toggle), ("Exit", on_exit)):
            item = self._menu.Items.Add(text)
            item.Click += lambda sender, args, action=action: action()
        def opening(sender, args):
            self._menu.Items[1].Checked = widget.on
        self._menu.Opening += opening
        self._icon = WinForms.NotifyIcon()
        self._icon.Icon = Icon(str(ICON))
        self._icon.Text = NAME
        self._icon.ContextMenuStrip = self._menu
        def clicked(sender, args):
            if args.Button == WinForms.MouseButtons.Left:
                on_open()
        self._icon.MouseClick += clicked

    def show(self, visible: bool):
        self._icon.Visible = visible

    def remove(self):
        self._icon.Visible = False  # or it stays until the mouse passes over it
        self._icon.Dispose()
