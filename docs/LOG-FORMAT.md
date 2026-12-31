# Claude Code log format

Based on an inspection of real logs on 31 December 2026 (Claude Code desktop,
CLI and SDK entry points; models `claude-opus-5-5`, `claude-opus-5-6`,
`claude-haiku-5-5`). Only field names, types and counts were looked at. All
examples below are made up.

The format is not a stable public API. The reader must skip lines and record
types it does not know and report how many it skipped. In this inspection all
6,838 lines parsed and 30 distinct `type` values were seen.

## Where the files are

```
%USERPROFILE%\.claude\projects\        (or %CLAUDE_CONFIG_DIR%\projects\)
  C--Users-alex-code-demo-app\         project folder
    0b7c9e2a-....jsonl                 one file per session (main transcript)
    0b7c9e2a-...\
      subagents\model-calls\calls.jsonl.record   side calls (see below)
      tool-results\...                 ignore
  memory\...                           ignore
```

Every line is one JSON object with a `type` field.

## 1. Tokens

Tokens are in `type: "assistant"` lines, under `message.usage`:

```json
{"type": "assistant", "sessionId": "0b7c9e2a-1111-4222-8333-444455556666",
 "requestId": "req_demo01", "timestamp": "2026-12-01T09:15:02.123Z",
 "cwd": "C:\\Users\\alex\\code\\demo-app", "entrypoint": "claude-desktop",
 "isSidechain": false,
 "message": {"id": "msg_demo01", "model": "claude-opus-5-5", "type": "message",
   "usage": {"input_tokens": 4, "output_tokens": 310,
     "cache_creation_input_tokens": 1200, "cache_read_input_tokens": 45000,
     "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 1200},
     "output_tokens_details": {"thinking_tokens": 80},
     "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0},
     "iterations": [{"type": "message", "input_tokens": 4, "output_tokens": 310,
                     "cache_creation_input_tokens": 1200, "cache_read_input_tokens": 45000}]}}}
```

- **One response is written as several lines**, one per content block, and
  each line repeats the full usage. 903 assistant lines held only 430
  responses. The usage was identical on every repeat. Count each
  `(message.id, requestId)` once, across all files.
- `iterations` always had exactly one entry equal to the top-level usage.
  Ignore it.
- `message.model: "<synthetic>"` marks a locally generated error message
  (`isApiErrorMessage: true`) with zero usage. Skip it.
- The cache write split (`ephemeral_5m` vs `ephemeral_1h`) only matters for
  cost estimates.

## 2. Date, project folder and session title

| What | Where | Notes |
|---|---|---|
| Date and time | `timestamp` on each line | ISO 8601 in UTC (`...Z`). Convert to local time before grouping by day. |
| Session | `sessionId` on each line | Equal to the file name stem in every file checked. |
| Project path | `cwd` on each line | The real working directory. There was one distinct `cwd` per project folder. `gitBranch` is also present. |
| Project folder | the directory name | `cwd` with every non-letter, non-digit character replaced by `-`, e.g. `C:\Users\alex\code\demo-app` becomes `C--Users-alex-code-demo-app`. This can't be reversed, so show `cwd` and use the folder name only as a fallback. |
| Session title | separate records in the same file | `{"type": "custom-title", "customTitle": "Fix login bug"}` (set by the user or the app), `{"type": "ai-title", "aiTitle": "Debugging login flow"}` (generated), `{"type": "agent-name", "agentName": "login-fixer"}`. These can repeat, so take the last of each. Prefer custom title, then AI title, then agent name, then the first 8 characters of the session ID. Titles are the only text TokenDrawer stores. |

One session was found in two project folders, a moved session. There are also
`{"type": "relocated", "relocatedCwd": "..."}` records. This is another reason
to deduplicate responses globally rather than per file.

## 3. Recognizing automated sessions (Ulanzi "hi")

All 100 automated sessions had every one of these properties, and no other
session had any of them:

| Signal | Automated sessions | Other sessions |
|---|---|---|
| `entrypoint` | `sdk-cli` | `claude-desktop` or `cli` |
| `cwd` | `C:\Program Files (x86)\Ulanzi Studio` or `C:\WINDOWS\system32` | project folders |
| Responses in the session | exactly 1 | 3 or more |
| Length of first user prompt | 2 characters | 10 or more |
| Title records | none | usually present |

Suggested rule: a session is **automated** when `entrypoint` is `sdk-cli` and
it has at most one response. The `cwd` list is a useful hint but too specific
to rely on. The dashboard should show automated sessions as their own group
instead of hiding them, because they cost tokens. Together they used 2.4
million tokens, mostly cache reads.

## 4. Subagent and side-call usage

### Inside the main transcript

`isSidechain` was `false` on every main transcript line. No separate subagent
transcripts were found in these logs. If a future version writes subagent
responses into the main file with `isSidechain: true`, they are ordinary
`assistant` lines and are counted by the same rule.

### `subagents/model-calls/calls.jsonl.record`

Despite the folder name, every call found here was a **conversation
compaction** call:

```json
{"type": "attachment", "sessionId": "0b7c9e2a-1111-4222-8333-444455556666",
 "agentId": "a1b2c3", "isSidechain": true, "timestamp": "2026-12-01T10:02:00.000Z",
 "attachment": {"type": "model_call", "source": "compact",
   "sent": {"model": null, "max_tokens": 20000},
   "came": {"requestId": "req_demo99", "stop_reason": "end_turn",
     "usage": {"input_tokens": 9000, "output_tokens": 5000,
               "cache_creation_input_tokens": 0, "cache_read_input_tokens": 280000}}}}
```

- **Link to its session:** the `sessionId` in the record line equals the
  parent session's ID, and the file sits in a folder named after that session.
  All record lines matched an existing session.
- **Not included in the main totals:** none of the record `requestId`s appear
  in the main transcript. These tokens are extra and must be added to the
  session. On this machine that was 1.47 million tokens in 3 sessions.
- `sent.model` was always `null`, so take the model from the parent session.
- Lines without `attachment.came` carry no usage.

### `type: "cost-state"` records in the main transcript

These hold Claude Code's own running tally per session: `totalCostUSD`, which
never decreases, plus `modelUsage.<model>.{inputTokens, outputTokens,
cacheCreationInputTokens, cacheReadInputTokens, ..., costUSD}`. They are useful
as a cross-check but can't be split by day.

- They include `claude-haiku-5-5` calls, about 1.2k to 1.5k tokens per
  session, probably title generation, which appear nowhere else.
- In 102 of 105 sessions the last `cost-state` (Haiku excluded) equals the
  deduplicated transcript usage plus the `.record` usage. In 3 sessions
  `cost-state` is higher, by about 75k, 0.96M and 2.7M tokens. Those sessions
  had no compaction, no API errors, and as many `api-request` records as
  responses. **Not yet explained.**

## 5. Comparison with `ccusage` (`npx ccusage@20.1.7 session --json`)

ccusage reports 129 sessions across several tools. 105 of them are Claude
(`agent: "claude"`), keyed by session ID in `period`.

| Method | Tokens |
|---|---|
| All assistant lines, no deduplication | 164.9 M |
| Deduplicated `message.usage` | 68.53 M |
| Deduplicated + `.record` compaction calls | 70.00 M |
| ccusage, Claude only | 68.26 M |

Per session:

- **105 of 105 finished sessions match ccusage exactly** in all four fields
  (input, output, cache write, cache read) when counted as deduplicated
  `message.usage`.
- The only difference, 0.27 M, is the session that was running during the
  inspection. It kept growing after ccusage ran.
- **ccusage does not count the `.record` compaction calls** (+1.47 M) or the
  Haiku calls seen only in `cost-state`. TokenDrawer should count the `.record`
  calls and label the difference so the numbers can still be compared with
  ccusage.
- The plan's baseline of 67.1 M was taken earlier on the same day. Sessions
  grew after that, which explains the difference from 68.26 M.

## Record types to ignore

`user`, `attachment` (in the main transcript), `system`, `queue-operation`,
`last-prompt`, `atis-latch`, `file-history-snapshot`, `file-history-delta`,
`mode`, `permission-mode`, `tools-used`, `derived-from`, `api-request`,
`api-request-route`, `api-request-shape`, `api-request-blob`, `call-started`,
`data-flow-records`, `data-flow-incomplete`, `artifact-autoreact-ledger`,
`pr-link`, `bridge-session`, `denial-counts`, `session-owner`. Several of these
contain conversation text or account identifiers. Never store them.

## Rules for the reader (step 2)

1. Walk `projects\*\*.jsonl` and `projects\*\*\subagents\**\*.record`.
2. Parse each line on its own. Count and skip unparseable lines and unknown types.
3. From `assistant` lines take `message.usage` once per `(message.id, requestId)`, across all files.
4. From `.record` lines take `attachment.came.usage` once per `requestId`, add it to the parent `sessionId`, and use the parent's model. Store it as a separate source so a ccusage-compatible total can still be shown.
5. Skip `<synthetic>` responses.
6. Group days by local time from `timestamp`.
7. Keep only the newest title per session. Store no other text.
8. Mark sessions as automated when `entrypoint` is `sdk-cli` and there is at most one response.
9. Optionally store the last `cost-state` per session for checking.

## Findings from step 2 (31 December 2026)

- `.record` files also hold `type: "user"` lines: the prompt sent to the side
  call. They are text and are skipped without being stored.
- `derived-from` records hold a list of objects, not session ID strings. The
  one seen pointed to its own session.
- The reader matched `ccusage session --json` exactly for all 106 Claude
  sessions (ccusage-compatible total 70.04 M, plus 1.47 M compaction).
- **Unaccounted sessions.** Four sessions now have a higher `cost-state` than
  the logs (75 k, 0.20 M, 0.96 M, 2.69 M tokens), the fourth being a session
  from 31 December. What was checked:
  - Resumed: no. Each session has one `startTime` in every `cost-state`.
  - Forked: no. No `derived-from` points to another session, and no response
    appears in two sessions.
  - Moved: one session is in two folders and one has `relocated` records, but
    the other two have neither, and moved files are read in full.
  - Rewound: only one of the four has `file-history-delta` records.
  - Subagents: no `Agent` or `Task` tool calls in any of the four.
  - **Lead, not proven:** all four ran on `claude-opus-5-5` in auto permission
    mode. The two finished `claude-opus-5-6` sessions, also in auto mode, match
    exactly. The extra usage is in all four fields: mostly cache reads, about 5
    output tokens per tool call, and no extra thinking tokens. That looks like
    short side calls that reuse the session's prompt cache (for example
    permission checks) but are not written to the transcript. It is still an
    open question. The current `claude-opus-5-5` session, once it has a
    `cost-state`, is a way to test it.
