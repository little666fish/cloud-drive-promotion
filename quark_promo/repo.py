"""所有 SQL 的唯一出入口。

其他模块只传 dict / 模型，不直接写 SQL，避免同一份状态有多个写入者。
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from .db import now_iso, session, today_str
from .models import platform_label

Row = dict[str, Any]


def _rows(cursor) -> list[Row]:
    return [dict(row) for row in cursor.fetchall()]


def _row(cursor) -> Row | None:
    found = cursor.fetchone()
    return dict(found) if found else None


# ================================================================ 时间窗口


def parse_anchor(anchor: str | None) -> date:
    if anchor:
        try:
            return datetime.strptime(anchor.strip()[:10], "%Y-%m-%d").date()
        except ValueError:
            pass
    # 与写入 created_at 的时区一致，避免 UTC 主机跨日后漏掉新稿件。
    return date.fromisoformat(today_str())


def window_bounds(range_key: str, anchor: str | None) -> tuple[str, str, int, list[tuple[str, str]]]:
    """返回 (start_iso, end_iso, 前缀长度, [(桶键, 桶标签)])。"""
    day = parse_anchor(anchor)
    if range_key == "year":
        start = day.replace(month=1, day=1)
        end = start.replace(year=start.year + 1)
        prefix = 7
        buckets = [(f"{start.year}-{m:02d}", f"{m}月") for m in range(1, 13)]
    elif range_key == "month":
        start = day.replace(day=1)
        days = calendar.monthrange(start.year, start.month)[1]
        end = start + timedelta(days=days)
        prefix = 10
        buckets = [
            ((start + timedelta(days=i)).isoformat(), f"{i + 1}") for i in range(days)
        ]
    else:
        start = day
        end = start + timedelta(days=1)
        prefix = 13
        buckets = [(f"{start.isoformat()}T{h:02d}", f"{h:02d}") for h in range(24)]
    return start.isoformat(), end.isoformat(), prefix, buckets


def _window_label(range_key: str, anchor: str | None) -> str:
    day = parse_anchor(anchor)
    if range_key == "year":
        return f"{day.year} 年"
    if range_key == "month":
        return f"{day.year} 年 {day.month} 月"
    return day.isoformat()


# ================================================================ 资源库


def list_resources(active_only: bool = False, q: str = "") -> list[Row]:
    sql = "SELECT * FROM resources"
    where: list[str] = []
    params: list[Any] = []
    if active_only:
        where.append("active = 1")
    if q:
        where.append("(title LIKE ? OR keywords LIKE ? OR category LIKE ? OR note LIKE ?)")
        like = f"%{q}%"
        params += [like, like, like, like]
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY active DESC, id DESC"
    with session() as conn:
        return _rows(conn.execute(sql, params))


def get_resource(resource_id: int) -> Row | None:
    with session() as conn:
        return _row(conn.execute("SELECT * FROM resources WHERE id = ?", (resource_id,)))


def create_resource(data: dict[str, Any]) -> Row:
    ts = now_iso()
    with session() as conn:
        cur = conn.execute(
            """INSERT INTO resources (title, keywords, share_url, share_code, category, note,
                                      active, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                data["title"].strip(),
                data.get("keywords", "").strip(),
                data["share_url"].strip(),
                data.get("share_code", "").strip(),
                data.get("category", "").strip(),
                data.get("note", "").strip(),
                1 if data.get("active", 1) else 0,
                ts,
                ts,
            ),
        )
        new_id = int(cur.lastrowid or 0)
    return get_resource(new_id) or {}


def update_resource(resource_id: int, data: dict[str, Any]) -> Row | None:
    current = get_resource(resource_id)
    if not current:
        return None
    merged = {**current, **{k: v for k, v in data.items() if v is not None}}
    with session() as conn:
        conn.execute(
            """UPDATE resources SET title = ?, keywords = ?, share_url = ?, share_code = ?,
                                     category = ?, note = ?, active = ?, updated_at = ?
               WHERE id = ?""",
            (
                str(merged["title"]).strip(),
                str(merged.get("keywords", "")).strip(),
                str(merged["share_url"]).strip(),
                str(merged.get("share_code", "")).strip(),
                str(merged.get("category", "")).strip(),
                str(merged.get("note", "")).strip(),
                1 if merged.get("active", 1) else 0,
                now_iso(),
                resource_id,
            ),
        )
    return get_resource(resource_id)


def delete_resource(resource_id: int) -> bool:
    with session() as conn:
        cur = conn.execute("DELETE FROM resources WHERE id = ?", (resource_id,))
        return cur.rowcount > 0


def count_active_resources() -> int:
    with session() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM resources WHERE active = 1").fetchone()
        return int(row["c"]) if row else 0


# ================================================================ 运行


def create_run(trigger: str) -> int:
    with session() as conn:
        cur = conn.execute(
            "INSERT INTO runs (trigger, started_at, status) VALUES (?, ?, 'running')",
            (trigger, now_iso()),
        )
        return int(cur.lastrowid or 0)


def finish_run(
    run_id: int,
    status: str,
    *,
    candidates: int = 0,
    matched: int = 0,
    drafts: int = 0,
    published: int = 0,
    failed: int = 0,
    note: str = "",
) -> None:
    with session() as conn:
        conn.execute(
            """UPDATE runs SET finished_at = ?, status = ?, candidates = ?, matched = ?,
                               drafts = ?, published = ?, failed = ?, note = ?
               WHERE id = ?""",
            (now_iso(), status, candidates, matched, drafts, published, failed, note, run_id),
        )


def get_run(run_id: int) -> Row | None:
    with session() as conn:
        return _row(conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)))


def list_runs(limit: int = 20) -> list[Row]:
    with session() as conn:
        return _rows(
            conn.execute(
                "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (max(1, min(limit, 200)),)
            )
        )


def find_running_run() -> Row | None:
    with session() as conn:
        return _row(
            conn.execute(
                "SELECT * FROM runs WHERE status = 'running' ORDER BY id DESC LIMIT 1"
            )
        )


def add_event(run_id: int, level: str, stage: str, message: str) -> None:
    with session() as conn:
        conn.execute(
            "INSERT INTO events (run_id, level, stage, message, created_at) VALUES (?, ?, ?, ?, ?)",
            (run_id, level, stage, message[:2000], now_iso()),
        )


def list_events(run_id: int) -> list[Row]:
    with session() as conn:
        return _rows(
            conn.execute(
                "SELECT * FROM events WHERE run_id = ? ORDER BY id ASC", (run_id,)
            )
        )


def prune_events(keep_days: int = 30) -> None:
    cutoff = (datetime.now() - timedelta(days=keep_days)).isoformat(timespec="seconds")
    with session() as conn:
        conn.execute("DELETE FROM events WHERE created_at < ?", (cutoff,))


def get_meta(key: str) -> str | None:
    with session() as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else None


def set_meta(key: str, value: str) -> None:
    with session() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value)
        )


# ================================================================ 候选


def add_candidate(run_id: int, item: dict[str, Any], score: float, resource_id: int | None) -> int | None:
    """同一原文链接只入一次，重复采集返回 None。"""
    with session() as conn:
        cur = conn.execute(
            """INSERT OR IGNORE INTO candidates
               (run_id, source, title, url, summary, tags, score, resource_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run_id,
                item["source"],
                item["title"][:300],
                item["url"],
                item.get("summary", "")[:500],
                item.get("tags", ""),
                score,
                resource_id,
                now_iso(),
            ),
        )
        return int(cur.lastrowid) if cur.rowcount else None


def candidate_exists(source: str, url: str) -> bool:
    with session() as conn:
        row = conn.execute(
            "SELECT 1 FROM candidates WHERE source = ? AND url = ? LIMIT 1", (source, url)
        ).fetchone()
        return row is not None


# ================================================================ 草稿


def add_draft(data: dict[str, Any]) -> Row:
    with session() as conn:
        cur = conn.execute(
            """INSERT INTO drafts (run_id, candidate_id, resource_id, platform, title, body,
                                   hashtags, image_path, provider, model, status, error, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                data["run_id"],
                data.get("candidate_id"),
                data.get("resource_id"),
                data["platform"],
                data["title"][:300],
                data["body"],
                data.get("hashtags", ""),
                data.get("image_path", ""),
                data.get("provider", ""),
                data.get("model", ""),
                data.get("status", "generated"),
                data.get("error", "")[:1000],
                now_iso(),
            ),
        )
        draft_id = int(cur.lastrowid or 0)
        row = conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
        return dict(row) if row else {}


def get_draft(draft_id: int) -> Row | None:
    with session() as conn:
        draft = _row(conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)))
        if draft:
            draft["resource"] = _row(
                conn.execute(
                    "SELECT id, title, share_url, share_code, category FROM resources WHERE id = ?",
                    (draft.get("resource_id"),),
                )
            )
            draft["publishes"] = _rows(
                conn.execute(
                    "SELECT * FROM publishes WHERE draft_id = ? ORDER BY id DESC", (draft_id,)
                )
            )
        return draft


def list_drafts(
    range_key: str,
    anchor: str | None,
    platform: str = "",
    status: str = "",
    q: str = "",
    page: int = 1,
    size: int = 20,
) -> dict[str, Any]:
    start, end, _, _ = window_bounds(range_key, anchor)
    where = ["created_at >= ?", "created_at < ?"]
    params: list[Any] = [start, end]
    if platform:
        where.append("platform = ?")
        params.append(platform)
    if status:
        where.append("status = ?")
        params.append(status)
    if q:
        where.append("(title LIKE ? OR body LIKE ? OR hashtags LIKE ?)")
        like = f"%{q}%"
        params += [like, like, like]
    clause = " AND ".join(where)
    page = max(1, page)
    size = max(1, min(size, 100))
    with session() as conn:
        total_row = conn.execute(f"SELECT COUNT(*) AS c FROM drafts WHERE {clause}", params).fetchone()
        total = int(total_row["c"]) if total_row else 0
        items = _rows(
            conn.execute(
                f"""SELECT id, run_id, platform, title, status, image_path, provider,
                           substr(body, 1, 160) AS preview, created_at
                    FROM drafts WHERE {clause}
                    ORDER BY id DESC LIMIT ? OFFSET ?""",
                [*params, size, (page - 1) * size],
            )
        )
    for item in items:
        item["platform_label"] = platform_label(item["platform"])
    return {"items": items, "total": total, "page": page, "size": size}


def set_draft_error(draft_id: int, error: str) -> None:
    with session() as conn:
        conn.execute(
            "UPDATE drafts SET status = 'failed', error = ? WHERE id = ?",
            (error[:1000], draft_id),
        )


def set_draft_image(draft_id: int, path: str) -> None:
    with session() as conn:
        conn.execute("UPDATE drafts SET image_path = ? WHERE id = ?", (path, draft_id))


def set_draft_body(draft_id: int, title: str, body: str, hashtags: str) -> None:
    with session() as conn:
        conn.execute(
            "UPDATE drafts SET title = ?, body = ?, hashtags = ? WHERE id = ?",
            (title[:300], body, hashtags, draft_id),
        )


# ================================================================ 发布


def add_publish(data: dict[str, Any]) -> Row:
    with session() as conn:
        cur = conn.execute(
            """INSERT INTO publishes (draft_id, platform, channel, target, url, status,
                                      error, latency_ms, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                data.get("draft_id"),
                data["platform"],
                data["channel"],
                data.get("target", "")[:500],
                data.get("url", "")[:1000],
                data.get("status", "success"),
                data.get("error", "")[:1000],
                int(data.get("latency_ms", 0)),
                now_iso(),
            ),
        )
        row = conn.execute(
            "SELECT * FROM publishes WHERE id = ?", (int(cur.lastrowid or 0),)
        ).fetchone()
        return dict(row) if row else {}


def publish_exists(draft_id: int, channel: str) -> bool:
    with session() as conn:
        row = conn.execute(
            "SELECT 1 FROM publishes WHERE draft_id = ? AND channel = ? AND status IN ('success','manual') LIMIT 1",
            (draft_id, channel),
        ).fetchone()
        return row is not None


# ================================================================ 统计


def overview(range_key: str, anchor: str | None) -> dict[str, Any]:
    start, end, _, _ = window_bounds(range_key, anchor)
    with session() as conn:
        generated = conn.execute(
            "SELECT COUNT(*) AS c FROM drafts WHERE status = 'generated' AND created_at >= ? AND created_at < ?",
            (start, end),
        ).fetchone()["c"]
        draft_failed = conn.execute(
            "SELECT COUNT(*) AS c FROM drafts WHERE status = 'failed' AND created_at >= ? AND created_at < ?",
            (start, end),
        ).fetchone()["c"]
        status_rows = _rows(
            conn.execute(
                "SELECT status, COUNT(*) AS c FROM publishes WHERE created_at >= ? AND created_at < ? GROUP BY status",
                (start, end),
            )
        )
        links = conn.execute(
            """SELECT COUNT(DISTINCT d.resource_id) AS c
               FROM publishes p JOIN drafts d ON d.id = p.draft_id
               WHERE p.status IN ('success','manual') AND p.created_at >= ? AND p.created_at < ?
                 AND d.resource_id IS NOT NULL""",
            (start, end),
        ).fetchone()["c"]
        runs = conn.execute(
            "SELECT COUNT(*) AS c FROM runs WHERE started_at >= ? AND started_at < ?",
            (start, end),
        ).fetchone()["c"]
        top = _row(
            conn.execute(
                """SELECT platform, COUNT(*) AS c FROM publishes
                   WHERE created_at >= ? AND created_at < ?
                   GROUP BY platform ORDER BY c DESC LIMIT 1""",
                (start, end),
            )
        )
    by_status = {row["status"]: int(row["c"]) for row in status_rows}
    success = by_status.get("success", 0)
    failed = by_status.get("failed", 0)
    manual = by_status.get("manual", 0)
    attempts = success + failed
    return {
        "range": range_key,
        "anchor": parse_anchor(anchor).isoformat(),
        "window_label": _window_label(range_key, anchor),
        "generated": int(generated),
        "draft_failed": int(draft_failed),
        "published": success,
        "failed": failed,
        "manual": manual,
        "success_rate": round(success * 100.0 / attempts, 1) if attempts else 0.0,
        "resources_active": count_active_resources(),
        "links_reached": int(links),
        "runs": int(runs),
        "top_platform": (
            {"key": top["platform"], "label": platform_label(top["platform"]), "count": int(top["c"])}
            if top
            else None
        ),
    }


def trend(range_key: str, anchor: str | None) -> list[dict[str, Any]]:
    start, end, prefix, buckets = window_bounds(range_key, anchor)
    filled = {key: {"bucket": key, "label": label, "generated": 0, "published": 0, "failed": 0} for key, label in buckets}

    def merge(sql: str, field: str) -> None:
        with session() as conn:
            rows = _rows(conn.execute(sql, (prefix, start, end)))
        for row in rows:
            slot = filled.get(row["b"])
            if slot is not None:
                slot[field] = int(row["c"])

    merge(
        """SELECT substr(created_at, 1, ?) AS b, COUNT(*) AS c FROM drafts
           WHERE status = 'generated' AND created_at >= ? AND created_at < ?
           GROUP BY b""",
        "generated",
    )
    merge(
        """SELECT substr(created_at, 1, ?) AS b, COUNT(*) AS c FROM publishes
           WHERE status IN ('success','manual') AND created_at >= ? AND created_at < ?
           GROUP BY b""",
        "published",
    )
    merge(
        """SELECT substr(created_at, 1, ?) AS b, COUNT(*) AS c FROM publishes
           WHERE status = 'failed' AND created_at >= ? AND created_at < ?
           GROUP BY b""",
        "failed",
    )
    return list(filled.values())


def platform_stats(range_key: str, anchor: str | None) -> list[dict[str, Any]]:
    start, end, _, _ = window_bounds(range_key, anchor)
    slots: dict[str, dict[str, Any]] = {}

    def slot(key: str) -> dict[str, Any]:
        if key not in slots:
            slots[key] = {
                "key": key,
                "label": platform_label(key),
                "generated": 0,
                "published": 0,
                "failed": 0,
                "manual": 0,
            }
        return slots[key]

    with session() as conn:
        for row in _rows(
            conn.execute(
                """SELECT platform, COUNT(*) AS c FROM drafts
                   WHERE status = 'generated' AND created_at >= ? AND created_at < ?
                   GROUP BY platform""",
                (start, end),
            )
        ):
            slot(row["platform"])["generated"] = int(row["c"])
        for row in _rows(
            conn.execute(
                """SELECT platform, status, COUNT(*) AS c FROM publishes
                   WHERE created_at >= ? AND created_at < ? GROUP BY platform, status""",
                (start, end),
            )
        ):
            target = slot(row["platform"])
            status = row["status"]
            if status == "success":
                target["published"] = int(row["c"])
            elif status == "failed":
                target["failed"] = int(row["c"])
            elif status == "manual":
                target["manual"] = int(row["c"])

    result = list(slots.values())
    for item in result:
        item["total"] = item["published"] + item["failed"] + item["manual"]
    result.sort(key=lambda x: (x["total"], x["generated"]), reverse=True)
    return result


# ================================================================ 批量导入


def import_resources(rows: Iterable[dict[str, Any]]) -> int:
    created = 0
    for data in rows:
        if not data.get("title") or not data.get("share_url"):
            continue
        create_resource(data)
        created += 1
    return created
