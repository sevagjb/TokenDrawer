"""Write made-up Claude Code logs, to try or photograph the dashboard without real data.

    python -m tests.made_up_logs FOLDER [--projects 15]
    python -m tokendrawer --projects FOLDER/projects --db FOLDER/history.db
"""

import argparse
import json
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path

CODE = "C:\\Users\\alex\\code\\"
SCRATCH = "C:\\Users\\alex\\AppData\\Roaming\\Claude\\scratch-workspaces\\demo\\scratch-1"
WORKTREE = "\\.claude\\worktrees\\busy-demo-1a2b3c"
# folder, title, days ago, responses, tokens, not in logs: the same as in the design
SESSIONS = [
    (CODE + "Demo shop", "Redesign the home page", 7, 94, 24_510_000, 0),
    (CODE + "Recipe app", "Set up the project", 11, 127, 23_060_000, 2_690_000),
    (CODE + "Demo shop" + WORKTREE, None, 9, 75, 15_870_000, 0),
    (CODE + "Demo shop", "Naming rules", 11, 17, 2_310_000, 960_000),
    (CODE + "Notes app", "Add search", 0, 25, 2_130_000, 220_000),
    (CODE + "Notes app", "Fix login bug", 0, 22, 1_730_000, 199_000),
    (SCRATCH, "Quick question", 78, 6, 420_000, 76_000),
]
AUTOMATIC, AUTOMATIC_TOKENS = 99, 2_400_000
MODEL = "claude-opus-5-6"


def usage(tokens: int) -> dict:
    fresh = tokens // 100
    return {"input_tokens": fresh, "output_tokens": fresh, "cache_creation_input_tokens": fresh,
            "cache_read_input_tokens": tokens - 3 * fresh}


def session_lines(cwd, title, day: date, responses, tokens, missing, entrypoint="claude-desktop"):
    sid = str(uuid.uuid4())
    begin = datetime.combine(day, time(0, 5)).astimezone()
    lines = []
    for n in range(responses):
        part = tokens // responses + (tokens % responses if n == 0 else 0)
        stamp = datetime.fromtimestamp((begin + timedelta(minutes=n)).timestamp()).astimezone()
        lines.append({
            "type": "assistant", "sessionId": sid, "requestId": f"req_{uuid.uuid4().hex}",
            "timestamp": stamp.isoformat(), "cwd": cwd, "entrypoint": entrypoint,
            "message": {"id": f"msg_{uuid.uuid4().hex}", "model": MODEL, "type": "message",
                        "usage": usage(part)}})
    if title:
        lines.append({"type": "custom-title", "sessionId": sid, "customTitle": title})
    if missing:
        lines.append({"type": "cost-state", "sessionId": sid, "totalCostUSD": 1.0,
                      "modelUsage": {MODEL: {"inputTokens": tokens + missing}}})
    return sid, lines


def write_session(projects: Path, cwd, *args, **kw) -> str:
    sid, lines = session_lines(cwd, *args, **kw)
    folder = projects / "".join(c if c.isalnum() else "-" for c in cwd)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"{sid}.jsonl", "w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(json.dumps(x) + "\n" for x in lines)
    return sid


def write_all(projects: Path, today: date, count=4):
    for cwd, title, ago, *numbers in SESSIONS:
        write_session(projects, cwd, title, today - timedelta(days=ago), *numbers)
    for n in range(4, count):
        write_session(projects, f"{CODE}Sample project {n + 1}", f"Sample task {n + 1}",
                      today - timedelta(days=n % 14), 12, 6_000_000 // n, 0)
    for n in range(AUTOMATIC):
        tokens = AUTOMATIC_TOKENS // AUTOMATIC + (AUTOMATIC_TOKENS % AUTOMATIC if n == 0 else 0)
        write_session(projects, "C:\\WINDOWS\\system32", None, today - timedelta(days=n % 20), 1,
                      tokens, 0, entrypoint="sdk-cli")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--projects", type=int, default=4, help="number of projects (default: 4)")
    a = p.parse_args()
    write_all(a.folder / "projects", date.today(), a.projects)
    print(f"Made-up logs written to {a.folder / 'projects'}")
