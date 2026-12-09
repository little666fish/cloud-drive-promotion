"""资源库增删改查与批量导入。"""

from __future__ import annotations

import csv
import io
import json
import re

from fastapi import APIRouter, HTTPException, Query

from .. import repo
from ..models import ImportIn, ResourceIn

router = APIRouter(prefix="/api", tags=["resources"])

ALIASES: dict[str, tuple[str, ...]] = {
    "title": ("title", "标题", "名称", "资源名", "资源"),
    "share_url": ("share_url", "链接", "分享链接", "url", "地址", "链接地址"),
    "share_code": ("share_code", "提取码", "密码", "password", "code"),
    "keywords": ("keywords", "关键词", "标签", "标签词"),
    "category": ("category", "分类", "类别"),
    "note": ("note", "备注", "说明"),
}


def _validate(data: dict) -> dict:
    url = str(data.get("share_url", "")).strip()
    if not re.match(r"^https?://", url, re.I):
        raise HTTPException(status_code=400, detail="分享链接必须以 http:// 或 https:// 开头")
    data["share_url"] = url
    title = str(data.get("title", "")).strip()
    if not title:
        raise HTTPException(status_code=400, detail="资源标题不能为空")
    data["title"] = title
    return data


def _canonical(header: str) -> str | None:
    key = header.strip().lower()
    for field, names in ALIASES.items():
        if key in names:
            return field
    return None


def _parse_csv(text: str) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    sample = text[:2000]
    delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        return [], ["内容为空"]

    header_map: dict[int, str] = {}
    first = rows[0]
    mapped = [_canonical(cell) for cell in first]
    if sum(1 for item in mapped if item) >= 2:
        header_map = {index: field for index, field in enumerate(mapped) if field}
        body = rows[1:]
    else:
        header_map = {0: "title", 1: "share_url", 2: "share_code", 3: "keywords"}
        body = rows

    items: list[dict] = []
    for line_no, row in enumerate(body, start=2):
        record: dict[str, str] = {}
        for index, field in header_map.items():
            if index < len(row):
                record[field] = row[index].strip()
        if not record.get("title") and not record.get("share_url"):
            continue
        if not record.get("title") or not record.get("share_url"):
            errors.append(f"第 {line_no} 行缺少标题或链接")
            continue
        items.append(record)
    return items, errors


def _parse_json(text: str) -> tuple[list[dict], list[str]]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return [], [f"JSON 解析失败：{exc}"]
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        return [], ["JSON 顶层必须是数组或对象"]
    items: list[dict] = []
    errors: list[str] = []
    for index, entry in enumerate(payload, start=1):
        if not isinstance(entry, dict):
            errors.append(f"第 {index} 项不是对象")
            continue
        record: dict[str, str] = {}
        for field, names in ALIASES.items():
            for name in names:
                if name in entry and entry[name] not in (None, ""):
                    record[field] = str(entry[name]).strip()
                    break
        if not record.get("title") or not record.get("share_url"):
            errors.append(f"第 {index} 项缺少标题或链接")
            continue
        items.append(record)
    return items, errors


@router.get("/resources")
def list_resources(q: str = Query("")) -> dict:
    return {"items": repo.list_resources(q=q)}


@router.post("/resources")
def create_resource(body: ResourceIn) -> dict:
    return repo.create_resource(_validate(body.model_dump()))


@router.put("/resources/{resource_id}")
def update_resource(resource_id: int, body: ResourceIn) -> dict:
    data = _validate(body.model_dump())
    updated = repo.update_resource(resource_id, data)
    if not updated:
        raise HTTPException(status_code=404, detail="资源不存在")
    return updated


@router.delete("/resources/{resource_id}")
def delete_resource(resource_id: int) -> dict:
    if not repo.delete_resource(resource_id):
        raise HTTPException(status_code=404, detail="资源不存在")
    return {"ok": True}


@router.post("/resources/import")
def import_resources(body: ImportIn) -> dict:
    text = body.text.strip()
    if body.format == "json" or (body.format == "auto" and text[:1] in "[{"):
        items, errors = _parse_json(text)
    else:
        items, errors = _parse_csv(text)

    created = 0
    for item in items:
        try:
            repo.create_resource(_validate(item))
            created += 1
        except HTTPException as exc:
            errors.append(f"{item.get('title', '')[:20]}：{exc.detail}")
    return {
        "ok": True,
        "created": created,
        "skipped": len(items) - created,
        "errors": errors[:20],
    }
