# TokenDrawer

A local Windows dashboard that shows where your Claude Code tokens go: by session, project, day and model.

> **Status:** step 3 of [the plan](docs/PLAN.md): the dashboard. The 5-hour and weekly limits come next.

![The dashboard with made-up data, in dark and light, at 0% and 15% transparency](docs/dashboard/variants.png)

## Usage

Windows 11 and Python 3.10 or later. The dashboard needs one package, pywebview:

```
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m tokendrawer
```

It reads new logs when it opens and every 60 seconds after that.

The other commands use only the standard library:

```
python -m tokendrawer report     # scan new or changed logs, then print totals
python -m tokendrawer scan       # scan only
python -m tokendrawer report --no-scan --automated
python -m tokendrawer compare ccusage.json   # output of: npx ccusage session --json
python -m unittest discover -s tests -t .
```

The history database is `%LOCALAPPDATA%\TokenDrawer\history.db`. It keeps
sessions after Claude Code deletes their logs. Theme and transparency are in
`settings.json` in the same folder.

To try the dashboard with made-up data:

```
python -m tests.made_up_logs demo
python -m tokendrawer --projects demo\projects --db demo\history.db
```

Totals are shown two ways: **total** includes conversation compaction calls,
**ccusage-compatible** leaves them out, as ccusage does.

## What it does

- Rank projects and sessions by tokens, with real names and dates
- Keep input, output, cache read and cache write tokens separate
- Separate automated sessions from your own work
- Keep its own history, so totals survive when Claude Code deletes old logs
- Show the 5-hour and weekly limits (step 4)

## Privacy

TokenDrawer reads Claude Code's local logs and never changes them. It saves token counts, dates, models, and project and session names. It never saves conversations.

The dashboard works offline, and the fonts are included. TokenDrawer itself makes no network requests and has no telemetry.

The window uses Microsoft Edge WebView2, a part of Windows. TokenDrawer blocks web addresses in it, but WebView2 sometimes still connects to a Microsoft server on its own. No setting was found that stops this. A firewall rule can.

## What it can't show

Chats in the Claude app, cloud sessions and sessions on other computers are not in this PC's logs.

## License

[MIT](LICENSE). The included fonts, [Inter](tokendrawer/web/fonts/Inter-LICENSE.txt) and [Space Grotesk](tokendrawer/web/fonts/SpaceGrotesk-LICENSE.txt), use the SIL Open Font License. TokenDrawer is an independent project and is not affiliated with Anthropic.
