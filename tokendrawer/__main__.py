"""Command line: python -m tokendrawer [scan|report|compare]. Without a command: the dashboard."""

import argparse
import json
import sys
from pathlib import Path

from . import paths, report, store
from .reader import scan


def open_dashboard(db: Path, projects: Path, tray: bool) -> int:
    try:
        from .window import open_window  # only the dashboard needs pywebview
    except ModuleNotFoundError as e:
        if e.name != "webview":
            raise
        print("The dashboard needs pywebview. Install it with:\n"
              "  python -m pip install -r requirements.txt\n"
              "The scan, report and compare commands work without it.", file=sys.stderr)
        return 1
    open_window(db, projects, tray)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tokendrawer",
                                description="Claude Code token usage per project and session."
                                            " Without a command, opens the dashboard.")
    p.add_argument("--db", type=Path, default=paths.default_db_path(),
                   help="history database (default: %%LOCALAPPDATA%%\\TokenDrawer\\history.db)")
    p.add_argument("--projects", type=Path, default=paths.projects_dir(),
                   help="Claude Code projects folder (read only)")
    p.add_argument("--tray", action="store_true", help="start the dashboard as an icon next to the clock")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("scan", help="read new or changed log files into the database")
    r = sub.add_parser("report", help="scan, then print totals per project and session")
    r.add_argument("--no-scan", action="store_true", help="print from the database only")
    r.add_argument("--automated", action="store_true", help="list each automated session")
    c = sub.add_parser("compare", help="compare with the output of 'npx ccusage session --json'")
    c.add_argument("ccusage_json", type=Path)
    c.add_argument("--no-scan", action="store_true")
    args = p.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd = args.cmd
    if cmd is None:
        return open_dashboard(args.db, args.projects, args.tray)
    conn = store.connect(args.db)
    if cmd == "scan" or not getattr(args, "no_scan", False):
        st = scan(conn, args.projects)
        print(f"Scanned {args.projects}: {st.files_read} of {st.files_seen} files read,"
              f" {st.new_main} new responses, {st.new_compact} new compaction calls,"
              f" {st.repeats} repeats ignored, {st.bad_lines} unreadable lines,"
              f" {st.unknown_lines} lines of unknown type"
              + (f" ({dict(st.unknown_types)})" if st.unknown_types else "") + ".")
        if st.files_unreadable:
            print(f"{st.files_unreadable} files could not be opened and will be tried again"
                  " on the next scan.")
        print(f"Database: {args.db}")
        print()
    if cmd == "report":
        report.print_report(conn, show_automated=getattr(args, "automated", False))
    elif cmd == "compare":
        with open(args.ccusage_json, encoding="utf-8") as fh:
            report.compare_ccusage(conn, json.load(fh))
    return 0


if __name__ == "__main__":
    sys.exit(main())
