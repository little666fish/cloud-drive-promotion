"""SQLite 连接与建表。

时间统一存本地时区的 naive ISO 字符串（2026-12-09T14:02:11），
面板按字符串前缀切分日/月/年，无需时区换算。
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Iterator
from zoneinfo import ZoneInfo

from .config import DB_PATH, Settings

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS resources (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    keywords    TEXT NOT NULL DEFAULT '',
    share_url   TEXT NOT NULL,
    share_code  TEXT NOT NULL DEFAULT '',
    category    TEXT NOT NULL DEFAULT '',
    note        TEXT NOT NULL DEFAULT '',
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger     TEXT NOT NULL DEFAULT 'manual',
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT NOT NULL DEFAULT 'running',
    candidates  INTEGER NOT NULL DEFAULT 0,
    matched     INTEGER NOT NULL DEFAULT 0,
    drafts      INTEGER NOT NULL DEFAULT 0,
    published   INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0,
    note        TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS candidates (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      INTEGER NOT NULL,
    source      TEXT NOT NULL,
    title       TEXT NOT NULL,
    url         TEXT NOT NULL,
    summary     TEXT NOT NULL DEFAULT '',
    tags        TEXT NOT NULL DEFAULT '',
    score       REAL NOT NULL DEFAULT 0,
    resource_id INTEGER,
    created_at  TEXT NOT NULL,
    UNIQUE (source, url)
);

CREATE TABLE IF NOT EXISTS drafts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       INTEGER NOT NULL,
    candidate_id INTEGER,
    resource_id  INTEGER,
    platform     TEXT NOT NULL,
    title        TEXT NOT NULL,
    body         TEXT NOT NULL,
    hashtags     TEXT NOT NULL DEFAULT '',
    image_path   TEXT NOT NULL DEFAULT '',
    provider     TEXT NOT NULL DEFAULT '',
    model        TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'generated',
    error        TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publishes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id   INTEGER,
    platform   TEXT NOT NULL,
    channel    TEXT NOT NULL,
    target     TEXT NOT NULL DEFAULT '',
    url        TEXT NOT NULL DEFAULT '',
    status     TEXT NOT NULL DEFAULT 'success',
    error      TEXT NOT NULL DEFAULT '',
    latency_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id     INTEGER NOT NULL,
    level      TEXT NOT NULL DEFAULT 'info',
    stage      TEXT NOT NULL DEFAULT '',
    message    TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS social_posts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL,
    draft_id    INTEGER,
    platform    TEXT NOT NULL,
    forum       TEXT NOT NULL,
    status      TEXT NOT NULL,
    message     TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_drafts_created ON drafts (created_at);
CREATE INDEX IF NOT EXISTS idx_drafts_platform ON drafts (platform, created_at);
CREATE INDEX IF NOT EXISTS idx_publishes_created ON publishes (created_at);
CREATE INDEX IF NOT EXISTS idx_publishes_platform ON publishes (platform, created_at);
CREATE INDEX IF NOT EXISTS idx_candidates_run ON candidates (run_id);
CREATE INDEX IF NOT EXISTS idx_events_run ON events (run_id);
"""

_TZ = ZoneInfo("Asia/Shanghai")


def now_iso() -> str:
    return datetime.now(_TZ).replace(tzinfo=None).isoformat(timespec="seconds")


def today_str() -> str:
    return datetime.now(_TZ).strftime("%Y-%m-%d")


def connect(db_path=None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=8000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def session(db_path=None) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path=None, settings: Settings | None = None) -> None:
    with session(db_path) as conn:
        conn.executescript(SCHEMA)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
    if settings is not None:
        # 时区可配，但面板分桶依赖同一时区；v1 固定 Asia/Shanghai。
        global _TZ
        name = settings.get("schedule", "timezone", default="Asia/Shanghai")
        try:
            _TZ = ZoneInfo(name or "Asia/Shanghai")
        except Exception:
            pass
