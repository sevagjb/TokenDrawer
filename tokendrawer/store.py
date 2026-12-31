"""SQLite schema for the history database.

Only numbers, dates, model names, paths, session IDs and session titles are
stored. No conversation text.
"""

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- One row per log file ever seen. Rows stay when Claude Code deletes the file.
CREATE TABLE IF NOT EXISTS files (
    path          TEXT PRIMARY KEY,
    kind          TEXT NOT NULL,          -- 'transcript' or 'record'
    size          INTEGER NOT NULL,
    mtime_ns      INTEGER NOT NULL,
    offset        INTEGER NOT NULL,       -- bytes read up to the last full line
    tail_hash     TEXT NOT NULL,          -- hash of the first and last 4 KiB before offset
    first_seen    TEXT NOT NULL,
    last_read     TEXT,
    missing_since TEXT
);

-- One row per API response. source 'main' = transcript, 'compact' = compaction
-- call from a .record file (not counted by ccusage).
CREATE TABLE IF NOT EXISTS responses (
    source         TEXT NOT NULL,
    message_id     TEXT NOT NULL,         -- '' for compact calls
    request_id     TEXT NOT NULL,
    session_id     TEXT NOT NULL,
    ts_utc         TEXT,
    local_day      TEXT,
    model          TEXT,
    input_tokens   INTEGER NOT NULL DEFAULT 0,
    output_tokens  INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    cache_write_5m INTEGER NOT NULL DEFAULT 0,
    cache_write_1h INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens  INTEGER NOT NULL DEFAULT 0,
    file_path      TEXT,
    PRIMARY KEY (source, message_id, request_id)
);
CREATE INDEX IF NOT EXISTS responses_session ON responses(session_id);
CREATE INDEX IF NOT EXISTS responses_day ON responses(local_day);

CREATE TABLE IF NOT EXISTS sessions (
    session_id     TEXT PRIMARY KEY,
    project_folder TEXT,
    cwd            TEXT,
    entrypoint     TEXT,
    custom_title   TEXT,
    ai_title       TEXT,
    agent_name     TEXT,
    derived_from   TEXT,                  -- comma-separated parent session IDs
    relocated_cwd  TEXT,
    first_ts       TEXT,
    last_ts        TEXT,
    -- last (highest) cost-state record: Claude Code's own running tally
    cs_cost_usd    REAL,
    cs_models      TEXT                   -- JSON {model: {input, output, cache_write, cache_read, cost}}
);

CREATE TABLE IF NOT EXISTS scans (
    id            INTEGER PRIMARY KEY,
    started       TEXT NOT NULL,
    finished      TEXT,
    files_seen    INTEGER,
    files_read    INTEGER,
    files_reset   INTEGER,
    files_missing INTEGER,
    lines_read    INTEGER,
    bad_lines     INTEGER,
    unknown_lines INTEGER,
    new_main      INTEGER,
    new_compact   INTEGER,
    repeats       INTEGER
);
"""


def connect(db_path) -> sqlite3.Connection:
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()
    return conn
