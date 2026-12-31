"""Decides the version of the next release and writes it into tokendrawer/__init__.py.

Prints nothing if the program hasn't changed since the last release.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "tokendrawer" / "__init__.py"
PROGRAM = ["tokendrawer", "packaging/setup.iss", "packaging/start.py", "requirements.txt"]
LINE = re.compile(r'(?m)^__version__ = "(\d+)\.(\d+)\.(\d+)"')


def released(tags):
    """The highest released version, from tags such as v1.2.3."""
    found = [re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", tag) for tag in tags]
    return max((tuple(map(int, m.groups())) for m in found if m), default=None)


def next_version(current, last):
    """A version raised by hand is used as it is. Otherwise the last number goes up by one."""
    if last is None or current > last:
        return current
    return (*last[:2], last[2] + 1)


def text(version):
    return ".".join(map(str, version))


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout


def main():
    last = released(git("tag", "--list").split())
    if last and not git("diff", "--name-only", f"v{text(last)}", "HEAD", "--", *PROGRAM):
        return
    source = FILE.read_bytes().decode()
    version = next_version(tuple(map(int, LINE.search(source).groups())), last)
    FILE.write_bytes(LINE.sub(f'__version__ = "{text(version)}"', source).encode())
    print(text(version))


if __name__ == "__main__":
    main()
