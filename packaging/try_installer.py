"""Installs and uses TokenDrawer on a test computer. Never run this on your own computer:
it writes made-up logs into the Claude folder and installs and removes the program.
"""

import ctypes
import os
import subprocess
import sys
import time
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
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def window():
    return user32.FindWindowW(None, "TokenDrawer")


def visible():
    return bool(window() and user32.IsWindowVisible(window()))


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
import json  # noqa: E402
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

subprocess.run([SETUP, *SILENT], check=True)
check("an update closes the running program", lambda: app.poll() is not None)
app = start()
check("window opens after the update", visible)
drawn("5-updated")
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
