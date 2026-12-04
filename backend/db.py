# -*- coding: utf-8 -*-
"""WishWell SQLite 数据层。

数据库里只保存：
- 用户昵称、PIN 哈希、会话哈希
- 愿望密文 payload（AES-GCM）
- 日期、模式、预设标签、审查标记
不保存愿望明文。
"""
from __future__ import annotations

import os
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CN_TZ = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent.parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL UNIQUE,
    nickname TEXT UNIQUE COLLATE NOCASE,
    pin_salt TEXT,
    pin_hash TEXT,
    created_at INTEGER NOT NULL,
    last_seen_at INTEGER NOT NULL,
    last_wish_day TEXT,
    strikes INTEGER NOT NULL DEFAULT 0,
    banned INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    created_at INTEGER NOT NULL,
    last_seen_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS wishes (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    nickname TEXT NOT NULL,
    nickname_key TEXT NOT NULL,
    payload TEXT NOT NULL,
    day TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    flagged INTEGER NOT NULL DEFAULT 0,
    flag_reason TEXT,
    mode TEXT NOT NULL DEFAULT 'student',
    preset TEXT
);
CREATE INDEX IF NOT EXISTS idx_wishes_user_nick ON wishes(user_id, nickname_key, created_at);
CREATE INDEX IF NOT EXISTS idx_wishes_day ON wishes(day);
CREATE INDEX IF NOT EXISTS idx_wishes_flagged ON wishes(flagged, created_at);

CREATE TABLE IF NOT EXISTS moderation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    kind TEXT NOT NULL,
    reason TEXT,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    detail TEXT,
    created_at INTEGER NOT NULL
);
"""


def db_path() -> Path:
    p = Path(os.environ.get("WISHWELL_DB", str(ROOT / "data" / "wishwell.db")))
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path()), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def init_db() -> None:
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
        if "last_wish_day" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN last_wish_day TEXT")
        if "nickname" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN nickname TEXT")
        if "pin_salt" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN pin_salt TEXT")
        if "pin_hash" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN pin_hash TEXT")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_nickname ON users(nickname COLLATE NOCASE)")
        conn.commit()
    finally:
        conn.close()


def now_ms() -> int:
    return int(time.time() * 1000)


def now_cn() -> datetime:
    return datetime.now(CN_TZ)


def today_cn() -> str:
    return now_cn().strftime("%Y-%m-%d")


def next_reset_ms() -> int:
    now = now_cn()
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(tomorrow.timestamp() * 1000)


def prev_day(day_str: str) -> str:
    return (date.fromisoformat(day_str) - timedelta(days=1)).isoformat()


def row_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


# ---------------------------------------------------------------- 愿望册
def create_book(nickname: str, label: str, pin_salt: str, pin_hash: str) -> int | None:
    now = now_ms()
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO users(label, nickname, pin_salt, pin_hash, created_at, last_seen_at) "
            "VALUES(?,?,?,?,?,?)",
            (label, nickname, pin_salt, pin_hash, now, now),
        )
        conn.commit()
        return int(cur.lastrowid)
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def get_user_by_nickname(nickname: str) -> dict | None:
    conn = connect()
    try:
        return row_dict(conn.execute(
            "SELECT * FROM users WHERE nickname = ? COLLATE NOCASE", (nickname,)
        ).fetchone())
    finally:
        conn.close()


def set_pin(user_id: int, pin_salt: str, pin_hash: str) -> None:
    conn = connect()
    try:
        conn.execute("UPDATE users SET pin_salt=?, pin_hash=? WHERE id=?", (pin_salt, pin_hash, user_id))
        conn.commit()
    finally:
        conn.close()


def get_user(user_id: int) -> dict | None:
    conn = connect()
    try:
        return row_dict(conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())
    finally:
        conn.close()


def touch_user(user_id: int) -> None:
    conn = connect()
    try:
        conn.execute("UPDATE users SET last_seen_at=? WHERE id=?", (now_ms(), user_id))
        conn.commit()
    finally:
        conn.close()


def record_strike(user_id: int) -> tuple[int, int]:
    """违规次数 +1；超过 3 次自动封禁。返回 (strikes, banned)。"""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE users SET strikes=strikes+1 WHERE id=?", (user_id,))
        row = conn.execute("SELECT strikes, banned FROM users WHERE id=?", (user_id,)).fetchone()
        strikes = int(row["strikes"])
        banned = int(row["banned"])
        if strikes > 3 and not banned:
            conn.execute("UPDATE users SET banned=1 WHERE id=?", (user_id,))
            banned = 1
        conn.commit()
        return strikes, banned
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def set_banned(user_id: int, banned: bool) -> None:
    conn = connect()
    try:
        if banned:
            conn.execute("UPDATE users SET banned=1 WHERE id=?", (user_id,))
        else:
            conn.execute("UPDATE users SET banned=0, strikes=0 WHERE id=?", (user_id,))
        conn.commit()
    finally:
        conn.close()


def reset_days(user_id: int) -> None:
    conn = connect()
    try:
        conn.execute("UPDATE users SET last_wish_day=NULL WHERE id=?", (user_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- 会话
def create_session(user_id: int, token_sha: str, expires_at: int) -> None:
    now = now_ms()
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO sessions(user_id, token_hash, created_at, last_seen_at, expires_at) VALUES(?,?,?,?,?)",
            (user_id, token_sha, now, now, expires_at),
        )
        conn.commit()
    finally:
        conn.close()


def get_session(token_sha: str) -> dict | None:
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM sessions WHERE token_hash=?", (token_sha,)).fetchone()
        if not row:
            return None
        session = dict(row)
        if int(session["expires_at"]) <= now_ms():
            conn.execute("DELETE FROM sessions WHERE id=?", (session["id"],))
            conn.commit()
            return None
        conn.execute("UPDATE sessions SET last_seen_at=? WHERE id=?", (now_ms(), session["id"]))
        conn.commit()
        user = conn.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
        if not user:
            return None
        return {"session": session, "user": dict(user)}
    finally:
        conn.close()


def delete_session(token_sha: str) -> None:
    conn = connect()
    try:
        conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_sha,))
        conn.commit()
    finally:
        conn.close()


def delete_user_sessions(user_id: int) -> None:
    conn = connect()
    try:
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        conn.commit()
    finally:
        conn.close()


def cleanup_sessions() -> None:
    conn = connect()
    try:
        conn.execute("DELETE FROM sessions WHERE expires_at<=?", (now_ms(),))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- 愿望
def list_wishes(user_id: int, limit: int = 5000) -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM wishes WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]
    finally:
        conn.close()


def count_wishes(user_id: int) -> int:
    conn = connect()
    try:
        row = conn.execute("SELECT COUNT(*) AS n FROM wishes WHERE user_id=?", (user_id,)).fetchone()
        return int(row["n"])
    finally:
        conn.close()


def submit_wish(
    user_id: int,
    wish_id: str,
    payload: str,
    day: str,
    created_at: int,
    mode: str,
    preset: str,
    flagged: int,
    flag_reason: str | None,
) -> str:
    """原子提交。每本愿望册每天限一愿。"""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT banned, last_wish_day, nickname FROM users WHERE id=?", (user_id,)
        ).fetchone()
        if not row:
            conn.rollback()
            return "missing"
        if not row["nickname"]:
            conn.rollback()
            return "no_book"
        if int(row["banned"]):
            conn.rollback()
            return "banned"
        if row["last_wish_day"] == day:
            conn.rollback()
            return "locked"
        nickname = row["nickname"]
        conn.execute("UPDATE users SET last_wish_day=?, last_seen_at=? WHERE id=?",
                     (day, created_at, user_id))
        conn.execute(
            "INSERT INTO wishes(id, user_id, nickname, nickname_key, payload, day, created_at, flagged, flag_reason, mode, preset) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (wish_id, user_id, nickname, nickname.casefold(), payload, day, created_at, flagged, flag_reason, mode, preset),
        )
        conn.commit()
        return "ok"
    except sqlite3.IntegrityError:
        conn.rollback()
        return "locked"
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------- 审查 / 后台
def add_moderation_event(user_id: int | None, kind: str, reason: str | None) -> None:
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO moderation_log(user_id, kind, reason, created_at) VALUES(?,?,?,?)",
            (user_id, kind, reason, now_ms()),
        )
        conn.commit()
    finally:
        conn.close()


def add_admin_log(action: str, detail: str | None) -> None:
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO admin_log(action, detail, created_at) VALUES(?,?,?)",
            (action, detail, now_ms()),
        )
        conn.commit()
    finally:
        conn.close()


def admin_overview() -> dict:
    conn = connect()
    try:
        users = conn.execute("SELECT COUNT(*) AS n, SUM(banned) AS banned FROM users").fetchone()
        wishes = conn.execute("SELECT COUNT(*) AS n, SUM(flagged) AS flagged FROM wishes").fetchone()
        today = conn.execute("SELECT COUNT(*) AS n FROM wishes WHERE day=?", (today_cn(),)).fetchone()
        flagged_today = conn.execute(
            "SELECT COUNT(*) AS n FROM wishes WHERE day=? AND flagged=1", (today_cn(),)
        ).fetchone()
        return {
            "users": int(users["n"] or 0),
            "banned": int(users["banned"] or 0),
            "wishes": int(wishes["n"] or 0),
            "flagged": int(wishes["flagged"] or 0),
            "today": int(today["n"] or 0),
            "flagged_today": int(flagged_today["n"] or 0),
        }
    finally:
        conn.close()


def public_stats() -> dict:
    """首页展示用的公共计数，不含任何愿望内容。"""
    conn = connect()
    try:
        users = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()
        total = conn.execute("SELECT COUNT(*) AS n FROM wishes").fetchone()
        today = conn.execute("SELECT COUNT(*) AS n FROM wishes WHERE day=?", (today_cn(),)).fetchone()
        return {
            "users": int(users["n"] or 0),
            "wishes": int(total["n"] or 0),
            "today": int(today["n"] or 0),
        }
    finally:
        conn.close()


def admin_users(limit: int = 500) -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT u.id, u.label, u.nickname, u.pin_hash, u.created_at, u.last_seen_at, "
            "u.last_wish_day, u.strikes, u.banned, "
            "(SELECT COUNT(*) FROM wishes w WHERE w.user_id=u.id) AS wish_count "
            "FROM users u ORDER BY u.created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def admin_wish_rows(user_id: int | None = None, flagged: bool | None = None) -> list[dict]:
    where = []
    args: list = []
    if user_id is not None:
        where.append("w.user_id=?")
        args.append(user_id)
    if flagged is True:
        where.append("w.flagged=1")
    elif flagged is False:
        where.append("w.flagged=0")
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT w.*, u.label, u.banned FROM wishes w JOIN users u ON u.id=w.user_id"
            + clause
            + " ORDER BY w.flagged DESC, w.created_at DESC",
            args,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def admin_get_wish(wish_id: str) -> dict | None:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT w.*, u.label, u.banned FROM wishes w JOIN users u ON u.id=w.user_id WHERE w.id=?",
            (wish_id,),
        ).fetchone()
        return row_dict(row)
    finally:
        conn.close()


def admin_delete_wish(wish_id: str) -> dict | None:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT w.id, w.user_id, w.nickname, u.label FROM wishes w JOIN users u ON u.id=w.user_id WHERE w.id=?",
            (wish_id,),
        ).fetchone()
        if not row:
            return None
        info = dict(row)
        conn.execute("DELETE FROM wishes WHERE id=?", (wish_id,))
        conn.commit()
        return info
    finally:
        conn.close()


def admin_delete_user(user_id: int) -> dict | None:
    """释放一个昵称：删除用户、其全部愿望和会话。"""
    conn = connect()
    try:
        row = conn.execute("SELECT id, label FROM users WHERE id=?", (user_id,)).fetchone()
        if not row:
            return None
        info = dict(row)
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))
        conn.commit()
        return info
    finally:
        conn.close()


def admin_events(limit: int = 100) -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT 'admin' AS source, action AS action, detail AS detail, created_at FROM admin_log "
            "UNION ALL "
            "SELECT 'moderation' AS source, kind AS action, reason AS detail, created_at FROM moderation_log "
            "ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
