# TokenDrawer

A local Windows dashboard that shows where your Claude Code tokens go: by session, project, day and model.

> **Status:** planning. There is no app yet. See [the plan](docs/PLAN.md).

## What it will do

- Rank projects and sessions by tokens, with real names and dates
- Keep input, output, cache read and cache write tokens separate
- Separate automated sessions from your own work
- Keep its own history, so totals survive when Claude Code deletes old logs
- Show the 5-hour and weekly limits

## Privacy

TokenDrawer reads Claude Code's local logs and never changes them. It saves token counts, dates, models, and project and session names. It never saves conversations.

## What it can't show

Chats in the Claude app, cloud sessions and sessions on other computers are not in this PC's logs.

## License

[MIT](LICENSE). TokenDrawer is an independent project and is not affiliated with Anthropic.
