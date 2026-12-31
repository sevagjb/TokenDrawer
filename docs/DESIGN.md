# Dashboard design

Approved on 31 December 2026. The source is `docs/design/dashboard.dc.html`. It holds the exact colors, sizes and behavior, with made-up project names. It was made for a design tool, so use it as a reference and don't ship it. The desktop picture around the window is not part of the app.

## Layout

- **Left:** "All projects", then each project with its tokens and a share bar. The list scrolls when there are many projects. Automatic sessions sit below it in their own block and are not included in the totals above.
- **Top:** Today, 7 days, 30 days, All. They change the totals, projects and sessions. In the chart, days outside the period fade.
- **Main:** total, 5-hour and weekly limits, tokens per day for the last 14 days, then the sessions, largest first.
- **Limits** show "–%" until step 4.

## Appearance

- Corners: 20 px, set by the app. If Windows can't do this cleanly, use the Windows 11 standard and say so.
- **Appearance** is a folded row at the bottom left. Clicking it opens the theme and transparency settings. It folds again on a second click, or 0.8 seconds after the pointer leaves it.
- Theme: Windows (default), Light, Dark. "Windows" follows the system setting while the app runs.
- Transparency: 0 to 30%, 15% by default. Only the background is see-through, never the text.
- If transparency isn't reliable, ship a solid background, hide the slider and leave it for later.
- Both settings are remembered.

## Data rules

- Group worktrees (`<project>\.claude\worktrees\<name>`) under their project.
- Put tokens on the day of each response, not the day the session started.
- A session without a title shows as "Untitled session, 22 Dec".
- "Not in logs" is the unaccounted amount from the report.
- Always show the note about what isn't counted.
