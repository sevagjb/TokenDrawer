# Dashboard design

Approved on 31 December 2026. The source is `docs/design/dashboard.dc.html`. It holds the exact colors, sizes and behavior, with made-up project names. It was made for a design tool, so use it as a reference and don't ship it. The desktop picture around the window is not part of the app.

## Layout

- **Left:** "All projects", then each project with its tokens and a share bar. The list scrolls when there are many projects. Automatic sessions sit below it in their own block and are not included in the totals above.
- **Top:** Today, 7 days, 30 days, All. They change the totals, projects and sessions. In the chart, days outside the period fade.
- **Main:** total, 5-hour and weekly limits, tokens per day for the last 14 days, then the sessions, largest first.
- The version number stands next to the name, so a screenshot shows it.
- **Limits:** 5-hour and Weekly with their reset times, and smaller below them Fable, Code, Chat and Cowork, which are part of the weekly limit. Orange from 80%, red at 100%. Below that, when they were last checked.

## Appearance

- Background and corners follow the transparency slider, as tested in `docs/WINDOW-TEST.md`:
  - 0% (default): solid background, 20 px corners.
  - 5 to 30%: Windows blur, with Windows' own corners (about 8 px).
  - Moving the slider to or from 0 switches while the window is open. There is no separate button for it.
- Don't offer see-through without blur. Text is too hard to read.
- **Settings** is a folded row at the bottom left, with the appearance, **Show widget on the desktop** and, in the installed program, **Start with Windows**. Clicking it opens the theme and transparency settings. It folds again on a second click, or 0.8 seconds after the pointer leaves it.
- Theme: Windows (default), Light, Dark. "Windows" follows the system setting while the app runs.
- Transparency: 0 to 30% in steps of 5. Only the background is see-through, never the text.
- If Windows' "Transparency effects" is off or blur fails, stay solid with 20 px corners.
- Both settings are remembered.

## Desktop widget

- One card, 290 px wide, with two limits in a row: Chat and 5-hour, Code and Cowork, Weekly and Fable. Then the two reset times.
- **Show limits** in the right-click menu turns each limit on or off. The menu stays open while choosing, and the last limit can't be turned off. Fable is off at first. The others move up, and a last one alone gets the whole row. The card is 124, 176 or 228 px high for one, two or three rows.
- Same theme, transparency and corners as the window. Same limit colors: orange from 80%, red at 100%.
- When the last check is more than 15 minutes ago, the numbers and bars are grey and the text says when that was.
- It floats above other windows, but not above a full-screen one on the same screen. It isn't in the taskbar.
- Drag it anywhere. Its place is remembered, and it always opens completely on a screen. The first time it opens at the top right.
- Double-click opens TokenDrawer. Right-click: Keep on top, Show limits, Open TokenDrawer, Hide widget.
- It is off by default. **Show widget** is in Settings and in the menu of the icon next to the clock. While it is on, closing the window keeps TokenDrawer running.

## Cloud (step 3c)

- **Add from Claude** below the project list opens a window to paste a usage report, choose the project it belongs to, remove added projects and enter the receiver's address.
- With cloud usage, projects show PC, Cloud or PC + Cloud, and the line below the total splits the two.
- Report numbers without dates only count in All. The other periods say how much that is.
- The four largest projects have a color. The fourth is yellow.
- Projects in the list are 54 px apart, so more of them fit.

## Data rules

- Group worktrees (`<project>\.claude\worktrees\<name>`) under their project.
- Put tokens on the day of each response, not the day the session started.
- A session without a title shows as "Untitled session, 22 Dec".
- "Not in logs" is the unaccounted amount from the report.
- Always show the note about what isn't counted.
