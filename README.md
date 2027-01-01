# TokenDrawer

A local Windows dashboard that shows where your Claude Code tokens go: by session, project, day and model.

> **Status:** step 4 of [the plan](docs/PLAN.md): the dashboard, with cloud projects and plan limits. It also has a Windows installer (step 5).

![The dashboard with made-up data, in dark and light, at 0% and 15% transparency](docs/dashboard/variants.png)

## Install

Windows 11. Download `TokenDrawer-Setup.exe` from the repository's Releases page and open it. It installs for your user only and needs no administrator rights or Python. Windows can warn about an unknown publisher, because the installer isn't signed: choose **More info**, then **Run anyway**.

- To update, open the newer installer. Your history and settings stay. If TokenDrawer is running, the installer closes it and starts it again.
- **Settings**, **Start with Windows** opens TokenDrawer as an icon next to the clock. Closing the window then keeps it there. To stop it, right-click the icon and choose **Exit**.
- **Settings**, **Show widget on the desktop** shows your plan limits in a small floating card. Drag it where you want, right-click it for its options, such as **Show limits** to choose what it shows, or double-click it to open TokenDrawer.
- Uninstalling keeps the history in `%LOCALAPPDATA%\TokenDrawer`. Delete that folder to remove it too.

## Run from source

This needs Python 3.10 or later. The dashboard needs one package, pywebview:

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
`settings.json` in the same folder, and the widget's place and options in `widget.json`.

To try the dashboard with made-up data:

```
python -m tests.made_up_logs demo
python -m tokendrawer --projects demo\projects --db demo\history.db
```

Totals are shown two ways: **total** includes conversation compaction calls,
**ccusage-compatible** leaves them out, as ccusage does.

## Cloud usage

**Claude projects:** in Claude, open the project, then Project settings, Usage, and click the copy icon. In TokenDrawer, click **Add from Claude** and paste the report. Paste a newer one to update it.

- A report has no dates. The first report of a project only counts in All. What a later report adds counts on the day it was copied. The day chart leaves reports out.
- A thread that also ran on this PC counts once. TokenDrawer recognizes it by the same title and nearly the same number of tokens.

**Other cloud sessions:** these can send their token counts to your own receiver, a small Docker program in [`receiver/`](receiver/). Enter its home network address under **Add from Claude**, **Cloud sessions (receiver)**. Set these in the Claude Code cloud environment:

```
CLAUDE_CODE_ENABLE_TELEMETRY=1
OTEL_METRICS_EXPORTER=otlp
OTEL_EXPORTER_OTLP_PROTOCOL=http/json
OTEL_EXPORTER_OTLP_ENDPOINT=https://<your address>/<your secret>
OTEL_METRICS_INCLUDE_REPOSITORY=true
OTEL_METRICS_INCLUDE_ENTRYPOINT=true
```

Only port 4318 may be reachable from the internet. Port 4319 has no password and is for the home network.

Threads in Claude projects currently don't send counts ([claude-code#121629](https://github.com/anthropics/claude-code/issues/121629)), so they need the report. Once they do, TokenDrawer adds only what they send after the project's last report. This needs the last setting above.

## What it does

- Rank projects and sessions by tokens, with real names and dates
- Keep input, output, cache read and cache write tokens separate
- Separate automated sessions from your own work
- Keep its own history, so totals survive when Claude Code deletes old logs
- Show the 5-hour and weekly limits, and the weekly part of Fable, Code, Chat and Cowork

## Releases

GitHub builds the installer for every pull request, installs it on a test computer and uses it there. Merging the pull request into `main` builds it again and publishes a new release, with the pull request's title in the release notes.

- The last number of the version goes up by itself, such as 0.5.2 to 0.5.3. For a bigger step, set the version in `tokendrawer/__init__.py` in the pull request, such as `0.6.0`.
- There is no release if the program itself didn't change, for example after a change to the documentation or tests.

## Plan limits

TokenDrawer reads the limits from files on this PC and uses the newest numbers. It doesn't use your Claude login and doesn't ask a server, so it costs no tokens.

- **From the plugin for the Ulanzi D200:** the [sevagjb/ulanzideck_claude](https://github.com/sevagjb/ulanzideck_claude) version checks the limits every 5 minutes and writes the percentages to `%LOCALAPPDATA%\TokenDrawer\limits.json`. Ulanzi Studio must be running with at least one usage button. Pressing a usage button updates them right away.
- **From Claude Code:** on some PCs it keeps the last limits it received in `%USERPROFILE%\.claude.json`. That format isn't documented.

The time of the last check is shown below the limits. After a limit resets, TokenDrawer shows "–%" until there is a newer check.

## Privacy

TokenDrawer reads Claude Code's local logs and never changes them. It saves token counts, dates, models, and project and session names. It never saves conversations. From a pasted report it saves the project name, thread titles and token counts.

The dashboard works offline, and the fonts are included. TokenDrawer has no telemetry. It makes no network requests, except to your own receiver if you enter its address. The receiver keeps token counts, times, session IDs, models and repository names, and drops everything else, such as email addresses.

The window uses Microsoft Edge WebView2, a part of Windows. TokenDrawer blocks web addresses in it, but WebView2 sometimes still connects to a Microsoft server on its own. No setting was found that stops this. A firewall rule can.

## What it can't show

Normal chats in the Claude app and sessions on other computers. Cloud usage only appears after you add it as described above.

## License

[MIT](LICENSE). The included fonts, [Inter](tokendrawer/web/fonts/Inter-LICENSE.txt) and [Space Grotesk](tokendrawer/web/fonts/SpaceGrotesk-LICENSE.txt), use the SIL Open Font License. TokenDrawer is an independent project and is not affiliated with Anthropic.
