"""Installs and uses TokenDrawer on a test computer. Never run this on your own computer:
it writes made-up logs into the Claude folder and installs and removes the program.
"""

import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.request
import winreg
from ctypes import wintypes
from datetime import date
from pathlib import Path

if os.environ.get("GITHUB_ACTIONS") != "true":
    sys.exit("Only for the test computers of GitHub Actions.")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import ImageGrab  # noqa: E402

from tests import made_up_logs, test_limits  # noqa: E402
from tokendrawer import background, paths  # noqa: E402

user32 = ctypes.WinDLL("user32")
user32.FindWindowW.restype = wintypes.HWND
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
APP = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "TokenDrawer"
EXE = APP / "TokenDrawer.exe"
SETUP = ROOT / "dist" / "TokenDrawer-Setup.exe"
SHOTS = ROOT / "dist" / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)
WIDGET = "TokenDrawer limits"
WIDGET_FILE = paths.default_db_path().parent / "widget.json"
RELEASED = "https://github.com/sevagjb/tokendrawer/releases/latest/download/TokenDrawer-Setup.exe"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def window(title="TokenDrawer"):
    return user32.FindWindowW(None, title)


def process():
    """The number of the running program, or 0."""
    number = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(window()), ctypes.byref(number))
    return number.value


def visible(title="TokenDrawer"):
    return bool(window(title) and user32.IsWindowVisible(window(title)))


def widget():
    return visible(WIDGET)


def place(title):
    rect = wintypes.RECT()
    user32.GetWindowRect(window(title), ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def widget_painted():
    """The background, the text and the orange bar of a limit above 80%, in light or dark."""
    image = ImageGrab.grab(place(WIDGET)).convert("RGB")
    counts = {color: n for n, color in image.getcolors(image.width * image.height)}
    widget_painted.last = f"{image.size} {sorted(counts.items(), key=lambda c: -c[1])[:5]}"
    return any(counts.get(back, 0) > 10000 and counts.get(text, 0) > 100 and counts.get(bar, 0) > 200
               for back, text, bar in (((246, 248, 250), (22, 32, 44), (180, 95, 6)),
                                       ((18, 24, 31), (238, 242, 246), (240, 160, 64))))


def mouse(flags, x, y):
    user32.SetCursorPos(x, y)
    user32.mouse_event(flags, 0, 0, 0, 0)
    time.sleep(0.15)


def menus():
    """The open menus: {window: (left, top, right, bottom)}."""
    found = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        name = ctypes.create_unicode_buffer(200)
        user32.GetClassNameW(wintypes.HWND(hwnd), name, 200)
        if (user32.IsWindowVisible(hwnd) and name.value.startswith("WindowsForms10.")
                and not user32.GetWindowTextLengthW(wintypes.HWND(hwnd))):
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            found[hwnd] = rect.left, rect.top, rect.right, rect.bottom
        return True
    user32.EnumWindows(each, 0)
    return found


def click(x, y):
    mouse(1, x, y)
    mouse(2, x, y)
    mouse(4, x, y)
    time.sleep(0.5)


def hidden_limits():
    return json.loads(WIDGET_FILE.read_text())["hidden"]


def share_limits():
    """What the Ulanzi D200 plugin writes, checked just now."""
    now = time.time()
    part = {"reset": now + 4 * 86400}
    (paths.default_db_path().parent / "limits.json").write_text(json.dumps({"checked": now, "limits": {
        "five_hour": {"percent": 42, "reset": now + 7200}, "seven_day": {"percent": 83, **part},
        "seven_day_by_claude_code": {"percent": 61, **part}, "seven_day_by_chat": {"percent": 13, **part},
        "seven_day_by_cowork": {"percent": 9, **part}}}))


def check(what, test, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            print("ok  ", what, flush=True)
            return
        time.sleep(0.5)
    shot("failed")
    sys.exit(f"FAILED: {what}")


def shot(name):
    ImageGrab.grab().save(SHOTS / f"{name}.png")


def painted():
    """Whether the page is really on the screen: the project colors, the limits and text."""
    rect = wintypes.RECT()
    user32.GetWindowRect(window(), ctypes.byref(rect))
    image = ImageGrab.grab((rect.left, rect.top, rect.right, rect.bottom)).convert("RGB")
    counts = {}
    for n, color in image.getcolors(image.width * image.height):
        counts[color] = n
    found = {name: max(counts.get(c, 0) for c in colors) for name, colors in {
        "blue": ((0x25, 0x7D, 0xE0), (0x33, 0x8C, 0xED)), "orange": ((0xF4, 0x72, 0x30), (0xE7, 0x66, 0x24)),
        "aqua": ((0, 0xB8, 0x94), (0, 0xA8, 0x88)), "text": ((0x16, 0x20, 0x2C), (0xEE, 0xF2, 0xF6))}.items()}
    painted.last = f"{image.width}x{image.height} {found}"
    return all(n > 100 for n in found.values())


def drawn(name):
    try:
        check(f"the page is drawn ({name})", painted)
    finally:
        print("     ", getattr(painted, "last", ""), flush=True)
    time.sleep(1)
    shot(name)


def close():
    user32.PostMessageW(window(), 0x10, 0, 0)


def start(*args):
    return subprocess.Popen([EXE, *args])


made_up_logs.write_all(paths.projects_dir(), date.today())
paths.claude_file().write_text(json.dumps(test_limits.state()), encoding="utf-8")
startup = background.Startup(program=str(EXE))

subprocess.run([SETUP, *SILENT], check=True)
check("installed", EXE.exists)
check("in the Start menu", (Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/TokenDrawer.lnk").exists)

app = start()
check("window opens", visible)
drawn("1-window")
check("history is written", paths.default_db_path().exists)
second = start()
check("a second start stops by itself", lambda: second.poll() is not None)
assert app.poll() is None
close()
check("closing ends the program", lambda: app.poll() is not None)

startup.set(True)
check("start with Windows is on", lambda: startup.on)
app = start("--tray")
check("tray start makes a window", window)
time.sleep(8)
assert not visible(), "tray start must not show the window"
shot("2-tray")
start()
check("starting again shows the window", visible)
drawn("3-from-tray")
close()
check("closing hides the window", lambda: window() and not visible())
assert app.poll() is None
start()
check("and it opens again", visible)
drawn("4-again")

close()
check("the window is hidden again", lambda: not visible())
startup.set(False)
start()
check("the window opens before the widget test", visible)
close()
check("closing ends the program without the widget", lambda: app.poll() is not None)

# The widget
share_limits()
WIDGET_FILE.write_text(json.dumps({"on": True}))
app = start()
check("the widget shows", widget)
check("and the window too", visible)
close()
check("closing the window keeps the widget", lambda: not visible() and widget())
assert app.poll() is None
try:
    check("the widget is drawn", widget_painted)
finally:
    print("     ", getattr(widget_painted, "last", ""), flush=True)
shot("5-widget")
style = user32.GetWindowLongW(window(WIDGET), -20)
assert style & 0x80 and style & 0x8 and not style & 0x40000, f"not in the taskbar and on top: {style:x}"
left, top, right, bottom = place(WIDGET)
x, y = (left + right) // 2, bottom - 20
mouse(2, x, y)  # left button down
for step in range(1, 21):
    mouse(1, x - 15 * step, y + 10 * step)
mouse(4, x - 300, y + 200)
check("the widget can be dragged", lambda: abs(place(WIDGET)[0] - (left - 300)) < 40 and abs(place(WIDGET)[1] - (top + 200)) < 40)
check("its place is remembered", lambda: json.loads(WIDGET_FILE.read_text()).get("x") == place(WIDGET)[0])
mouse(8, x - 300, y + 200)
mouse(16, x - 300, y + 200)
time.sleep(1)
shot("6-widget-menu")
before = place(WIDGET)
check("the widget's menu opens", lambda: len(menus()) == 1, 10)
(menu, (left, top, right, bottom)), = menus().items()
click((left + right) // 2, top + round((bottom - top) * 0.3))  # the second of five, and a line
check("the list of limits opens", lambda: len(menus()) == 2, 10)
left, top, right, bottom = next(rect for hwnd, rect in menus().items() if hwnd != menu)
chat, code = (top + round((bottom - top) * (n + 0.5) / 6) for n in (0, 2))
click((left + right) // 2, chat)
click((left + right) // 2, code)
shot("7-widget-list")
print("     ", hidden_limits(), menus(), flush=True)
check("two limits can be turned off in one visit", lambda: hidden_limits() == ["Chat", "Code", "Fable"], 10)
check("the widget gets lower", lambda: place(WIDGET)[3] - place(WIDGET)[1] == before[3] - before[1] - 52, 10)
click((left + right) // 2, chat)
check("and one on again", lambda: hidden_limits() == ["Code", "Fable"], 10)
user32.SetForegroundWindow(user32.FindWindowW("Progman", None))
click(5, 5)
check("a click elsewhere closes the menu", lambda: not menus(), 10)
full = subprocess.Popen([sys.executable, "-c", "import tkinter; t = tkinter.Tk(); t.attributes('-fullscreen', True);"
                         "t.after(500, t.focus_force); t.after(12000, t.destroy); t.mainloop()"])
check("the widget hides for a full-screen window", lambda: not widget(), 10)
full.wait()
user32.SetForegroundWindow(user32.FindWindowW("Progman", None))
check("and comes back after it", widget)
user32.PostMessageW(window(WIDGET), 0x10, 0, 0)
check("closing the widget hides it", lambda: not widget())
check("and turns it off", lambda: json.loads(WIDGET_FILE.read_text())["on"] is False)
assert app.poll() is None
start()
check("the window opens without the widget", visible)
close()
check("closing the window now ends the program", lambda: app.poll() is not None)

(paths.default_db_path().parent / "settings.json").write_text(json.dumps({"theme": "dark", "level": 15}))
WIDGET_FILE.write_text(json.dumps({"on": True, "fable": True, "x": 9000, "y": 100}))
startup.set(True)
app = start("--tray")
check("the widget comes back with Windows", widget)
time.sleep(5)
assert not visible(), "tray start must only show the widget"
assert place(WIDGET)[2] <= user32.GetSystemMetrics(0), "must be moved back onto the screen"
shot("8-widget-blur")
start()
check("the window opens next to it", visible)


def update(what, seen, with_widget):
    """Update while it runs. It must stop, and come back by itself the way it was."""
    before = process()
    subprocess.run([SETUP, *SILENT], check=True)
    check(f"an update starts it again ({what})", lambda: process() not in (0, before))
    check(f"the window is as it was ({what})", lambda: visible() == seen)
    check(f"the widget is as it was ({what})", lambda: widget() == with_widget)
    time.sleep(5)
    assert visible() == seen and widget() == with_widget, f"changed after a while: {what}"


update("window and widget", True, True)
check("the old program has ended", lambda: app.poll() is not None)
shot("9-updated")
close()
check("only the widget is left", lambda: not visible() and widget())
update("only the widget", False, True)
user32.PostMessageW(window(WIDGET), 0x10, 0, 0)
check("only the icon is left", lambda: not widget())
update("only the icon", False, False)

# The released version is the one that runs when people update to this one
subprocess.run(["taskkill", "/f", "/im", "TokenDrawer.exe"], check=True)
check("it has stopped", lambda: not window())
old = ROOT / "dist" / "released.exe"
urllib.request.urlretrieve(RELEASED, old)
subprocess.run([old, *SILENT], check=True)
start("--tray")
check("the released version runs", window)
time.sleep(8)
update("from the released version, in the background", False, False)
subprocess.run(["taskkill", "/f", "/im", "TokenDrawer.exe"], check=True)
subprocess.run([next(APP.glob("unins*.exe")), *SILENT], check=True)
check("uninstalled", lambda: not EXE.exists())


def entry():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, background.RUN_KEY) as key:
        try:
            return winreg.QueryValueEx(key, "TokenDrawer")
        except FileNotFoundError:
            return None


check("start with Windows is removed", lambda: entry() is None)
check("the history stays", paths.default_db_path().exists)
