# TokenDrawer plan

## Goal

Answer one question: which sessions and projects use my Claude Code tokens?

## Starting choices

- Python, with a local SQLite database
- A separate Windows app, not part of the Ulanzi plugin
- Claude Code only by default. Other tools' logs are ignored.
- Costs, if shown, are labelled as estimates at API prices, not a bill

## Data source

Claude Code writes one JSONL file per session under `%USERPROFILE%\.claude\projects\`, or under `CLAUDE_CONFIG_DIR` if that is set. The format isn't a stable public API, so the reader must skip lines it doesn't understand and report how many it skipped.

## Steps

| Step | Work | Done when |
|---|---|---|
| 1. Check the logs | Inspect real session files and write `docs/LOG-FORMAT.md` | We know which fields hold tokens, model, project, title, date and subagents |
| 2. Reader and history | Read all logs into SQLite, counting each response once | Totals match `ccusage` for the same dates, or the difference is explained |
| 3a. Window test | Test 20 px corners and a see-through background in a small empty window, on the real PC | Done: see `docs/WINDOW-TEST.md` |
| 3b. Dashboard | Build `docs/DESIGN.md` | It matches the design, and the heaviest session can be found in a few clicks |
| 3c. Cloud | Pasted project reports, and counts from the own receiver | A cloud project shows next to the PC projects, and nothing counts twice |
| 4. Limits | 5-hour, weekly, Fable, Code, Chat and Cowork, from the Ulanzi Deck plugin or Claude Code's own file | They match `/usage` |
| 5. Windows app | An installer, a tray icon and starting with Windows | It runs without a terminal |
| 5b. Widget | A floating desktop card with the limits | It shows the same limits as the app, and stays where it was put |
| 6. Later | A "tokens today" button on the Ulanzi Deck | It shows the same number as the app |

Each step is reviewed before the next one starts. Steps 1 to 3 are the first usable version.

## Baseline (31 December 2026, `ccusage` 20.1.7)

| Claude sessions | Count | Tokens | Estimated cost |
|---|---|---|---|
| Large | 5 | 64.7 million | $34.93 |
| Automated "hi" sessions | 99 | 2.4 million | $8.42 |
| **Total** | **104** | **67.1 million** | **$43.35** |

About 95% of these tokens are cache reads. The automated sessions came from the Ulanzi plugin's login renewal, in the folders `C:\Program Files (x86)\Ulanzi Studio` and `C:\WINDOWS\system32`.

## Rules

- Never change or delete Claude Code's files.
- Never commit real logs, databases or login files. Tests use made-up samples.
- Never save or display conversation text, except session and thread titles.
