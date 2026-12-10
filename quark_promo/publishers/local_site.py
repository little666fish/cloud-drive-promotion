"""自建资源搜索站：把资源库渲染成 public/ 下的静态站点。

整站零外链（CSS 与 JS 全部内联），断网或直接双击 index.html 都能用。
所有用户内容先 HTML 转义再拼进模板；内联给脚本的数据用 JSON 编码并把
`<` 转义成 `\\u003c`，既保住 json.dumps 的类型保证，也不会提前闭合 script。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

from ..config import PUBLIC_DIR, Settings
from ..models import CHANNEL_LABELS, PUBLISH_FAILED, PUBLISH_SUCCESS, PublishResult
from .base import BasePublisher, as_text, relative_path, safe_url, timed

_KEYWORD_SPLIT = re.compile(r"[,，;；、\s]+")
_MAX_TAGS = 8

_EMPTY_STATE = """<div class="empty">
        <strong>资源库还是空的</strong>
        在面板里添加资源后，刷新本页就会出现卡片。
      </div>"""


_PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><!--TITLE--></title>
<style>
:root {
  --bg: #f4f6fb;
  --panel: #ffffff;
  --ink: #101828;
  --muted: #667085;
  --line: #e4e7ec;
  --brand: #1a73e8;
  --brand-dark: #0f4fc4;
  --brand-soft: #e8f0fe;
  --radius: 16px;
  --shadow: 0 1px 2px rgba(16, 24, 40, .06), 0 8px 24px rgba(16, 24, 40, .06);
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 15px/1.65 -apple-system, "Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif;
}
a { color: var(--brand); text-decoration: none; }
.wrap { width: min(1120px, calc(100% - 40px)); margin: 0 auto; }
.hero {
  background: linear-gradient(135deg, #1a73e8 0%, #0b3ea8 100%);
  color: #fff;
  padding: 46px 0 38px;
}
.eyebrow { margin: 0 0 8px; font-size: 13px; letter-spacing: .18em; opacity: .75; }
.hero h1 { margin: 0; font-size: clamp(26px, 4vw, 36px); line-height: 1.25; }
.sub { margin: 10px 0 0; font-size: 16px; opacity: .9; }
.meta { margin: 18px 0 0; font-size: 13px; opacity: .78; }
.meta strong { font-size: 15px; }
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
  justify-content: space-between;
  margin: 26px 0 10px;
}
.search { position: relative; flex: 1 1 280px; max-width: 420px; }
.search svg {
  position: absolute;
  left: 14px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--muted);
}
.search input {
  width: 100%;
  padding: 11px 14px 11px 40px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--panel);
  font: inherit;
  color: inherit;
  outline: none;
  box-shadow: var(--shadow);
}
.search input:focus { border-color: var(--brand); box-shadow: 0 0 0 3px rgba(26, 115, 232, .16); }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  border: 1px solid var(--line);
  background: var(--panel);
  color: var(--muted);
  padding: 7px 14px;
  border-radius: 999px;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
  transition: .15s;
}
.chip:hover { color: var(--brand); border-color: #c7d7fb; }
.chip.is-active { background: var(--brand); border-color: var(--brand); color: #fff; }
.result-line { margin: 14px 2px 0; min-height: 20px; font-size: 13px; color: var(--muted); }
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 18px;
  margin: 14px 0 40px;
}
.card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  transition: transform .16s, box-shadow .16s;
}
.card:hover { transform: translateY(-2px); box-shadow: 0 2px 4px rgba(16, 24, 40, .06), 0 14px 32px rgba(16, 24, 40, .1); }
.card[hidden] { display: none; }
.cat {
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--brand-soft);
  color: var(--brand-dark);
  font-size: 12px;
}
.card-title { margin: 0; font-size: 17px; line-height: 1.45; }
.note {
  margin: 0;
  font-size: 13px;
  color: var(--muted);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.tags { display: flex; flex-wrap: wrap; gap: 6px; margin: 0; padding: 0; list-style: none; }
.tag { padding: 2px 8px; border-radius: 6px; background: #f2f4f7; color: var(--muted); font-size: 12px; }
.card-actions { display: flex; gap: 10px; margin-top: auto; }
.copy, .open {
  flex: 1;
  padding: 9px 12px;
  border: 1px solid transparent;
  border-radius: 10px;
  text-align: center;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.copy { background: var(--brand-soft); color: var(--brand-dark); }
.copy:hover { background: #dbe8fd; }
.copy.done { background: #e7f6ec; color: #157347; }
.open { background: var(--brand); color: #fff; }
.open:hover { background: var(--brand-dark); }
.copy.is-off, .open.is-off { background: #f2f4f7; color: #98a2b3; cursor: default; }
.empty {
  grid-column: 1 / -1;
  padding: 60px 20px;
  border: 1px dashed #d0d5dd;
  border-radius: var(--radius);
  background: var(--panel);
  color: var(--muted);
  text-align: center;
}
.empty strong { display: block; margin-bottom: 6px; color: var(--ink); font-size: 18px; }
.foot { padding: 0 0 46px; color: #98a2b3; font-size: 12px; }
@media (max-width: 560px) {
  .hero { padding: 34px 0 28px; }
  .grid { grid-template-columns: 1fr; }
}
</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <p class="eyebrow">夸克网盘 · 资源合集</p>
    <h1><!--TITLE--></h1>
    <p class="sub"><!--SUBTITLE--></p>
    <p class="meta">共 <strong><!--COUNT--></strong> 条资源 · 更新于 <!--UPDATED--></p>
  </div>
</header>
<main class="wrap">
  <div class="toolbar">
    <label class="search">
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false"><circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" stroke-width="2"></circle><path d="M16.5 16.5 21 21" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"></path></svg>
      <input id="q" type="search" placeholder="搜索标题、关键词、分类" autocomplete="off" aria-label="搜索资源">
    </label>
    <div class="chips" id="chips"><!--CHIPS--></div>
  </div>
  <p class="result-line" id="result-line"></p>
  <section class="grid" id="grid"><!--CARDS--></section>
</main>
<footer class="wrap foot">资源均来自公开分享，仅供个人学习交流，请于下载后 24 小时内删除。</footer>
<script id="site-data" type="application/json"><!--DATA--></script>
<script>
(function () {
  "use strict";
  var data = {};
  var dataEl = document.getElementById("site-data");
  if (dataEl) {
    try { data = JSON.parse(dataEl.textContent); } catch (err) { data = {}; }
  }
  var grid = document.getElementById("grid");
  var cards = Array.prototype.slice.call(grid.querySelectorAll(".card"));
  var chips = Array.prototype.slice.call(document.querySelectorAll(".chip"));
  var search = document.getElementById("q");
  var line = document.getElementById("result-line");
  var activeCat = "*";
  var total = Array.isArray(data.resources) ? data.resources.length : cards.length;

  function apply() {
    var query = search ? search.value.trim().toLowerCase() : "";
    var shown = 0;
    cards.forEach(function (card) {
      var sameCat = activeCat === "*" || card.getAttribute("data-cat") === activeCat;
      var hitQuery = !query || (card.getAttribute("data-search") || "").indexOf(query) !== -1;
      var visible = sameCat && hitQuery;
      card.hidden = !visible;
      if (visible) { shown += 1; }
    });
    if (line) {
      line.textContent = total ? "显示 " + shown + " / " + total + " 条资源" : "暂无资源，先去面板添加吧";
    }
  }

  chips.forEach(function (chip) {
    chip.addEventListener("click", function () {
      activeCat = chip.getAttribute("data-cat") || "*";
      chips.forEach(function (other) { other.classList.toggle("is-active", other === chip); });
      apply();
    });
  });

  if (search) { search.addEventListener("input", apply); }

  function legacyCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "-1000px";
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
    document.body.removeChild(area);
    return ok;
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(function () { return true; }, function () { return legacyCopy(text); });
    }
    return Promise.resolve(legacyCopy(text));
  }

  if (grid) {
    grid.addEventListener("click", function (event) {
      var target = event.target;
      var button = target && target.closest ? target.closest(".copy") : null;
      if (!button || button.classList.contains("is-off")) { return; }
      var code = button.getAttribute("data-code") || "";
      if (!code) { return; }
      copyText(code).then(function (ok) {
        button.textContent = ok ? "已复制 " + code : "复制失败，请手动选中";
        button.classList.toggle("done", ok);
        window.setTimeout(function () {
          button.textContent = "复制提取码";
          button.classList.remove("done");
        }, 1600);
      });
    });
  }

  apply();
})();
</script>
</body>
</html>
"""

# 模板与样式一旦改动就会改变指纹，调度运行才会重建站点。
_TEMPLATE_HASH = hashlib.sha1((_PAGE + _EMPTY_STATE).encode("utf-8")).hexdigest()[:12]


class LocalSitePublisher(BasePublisher):
    name = "local_site"
    label = CHANNEL_LABELS["local_site"]
    requires: list[str] = []
    platforms = ["site"]

    def supports(self, platform: str) -> bool:
        # 资源站按整站重建投放，不接单篇稿件，所以任何平台都返回 False。
        return False

    def rebuild(self, resources: list[dict[str, Any]], settings: Settings) -> PublishResult:
        """整站重建入口，runner 每轮调用一次（空列表也要生成可用页面）。"""
        return timed(self._rebuild, label=self.label, resources=resources, settings=settings)

    def _rebuild(
        self, *, resources: list[dict[str, Any]], settings: Settings
    ) -> PublishResult:
        title, subtitle, items = _content(resources, settings)
        payload = _payload(title=title, subtitle=subtitle, items=items)
        page = _render_page(payload)
        data_text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

        PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
        _write_atomic(PUBLIC_DIR / "index.html", page)
        _write_atomic(PUBLIC_DIR / "data.json", data_text)
        return PublishResult(
            status=PUBLISH_SUCCESS,
            target=relative_path(PUBLIC_DIR / "index.html"),
            message=f"已生成 {len(items)} 条资源卡片",
        )

    def _execute(
        self,
        *,
        draft: dict[str, Any],
        resource: dict[str, Any] | None,
        settings: Settings,
    ) -> PublishResult:
        # 契约要求 publish 存在；这里明确拒绝，避免 runner 把单稿误算成已投放。
        return PublishResult(
            status=PUBLISH_FAILED,
            message="自建资源站按整站重建投放，请改用 rebuild(resources, settings)",
        )


# ---------------------------------------------------------------- 渲染


def _content(
    resources: list[dict[str, Any]] | None, settings: Settings
) -> tuple[str, str, list[dict[str, Any]]]:
    """渲染用的归一化内容：站点标题 + 副标题 + 资源卡片字段。"""
    cfg = settings.channel("local_site")
    title = as_text(cfg.get("title")) or "夸克资源速递"
    subtitle = as_text(cfg.get("subtitle")) or "每日更新，点开即存"
    items = _collect(resources)
    return title, subtitle, items


def fingerprint(resources: list[dict[str, Any]] | None, settings: Settings) -> str:
    """资源站内容指纹：渲染用的归一化内容 + 模板指纹，无变化则跳过重建。"""
    title, subtitle, items = _content(resources, settings)
    blob = json.dumps(
        {"template": _TEMPLATE_HASH, "title": title, "subtitle": subtitle, "items": items},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


def _collect(resources: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """把资源库行压成页面需要的最小字段，顺手挡掉未启用和无效链接。"""
    items: list[dict[str, Any]] = []
    for raw in resources or []:
        if not isinstance(raw, dict):
            continue
        if "active" in raw and not raw.get("active"):
            continue
        title = as_text(raw.get("title"))
        if not title:
            continue
        items.append(
            {
                "id": raw.get("id"),
                "title": title,
                "category": as_text(raw.get("category")),
                "keywords": _split_keywords(raw.get("keywords")),
                "note": as_text(raw.get("note")),
                "share_url": safe_url(raw.get("share_url")),
                "share_code": as_text(raw.get("share_code")),
            }
        )
    return items


def _split_keywords(value: Any) -> list[str]:
    seen: list[str] = []
    for part in _KEYWORD_SPLIT.split(as_text(value)):
        part = part.strip()
        if part and part not in seen:
            seen.append(part)
        if len(seen) >= _MAX_TAGS:
            break
    return seen


def _payload(*, title: str, subtitle: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "title": title,
        "subtitle": subtitle,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "count": len(items),
        "resources": items,
    }


def _render_page(payload: dict[str, Any]) -> str:
    chips = ['<button class="chip is-active" type="button" data-cat="*">全部</button>']
    categories: list[str] = []
    for item in payload["resources"]:
        label = item["category"] or "未分类"
        if label not in categories:
            categories.append(label)
    for label in categories:
        safe_label = escape(label, quote=True)
        chips.append(
            f'<button class="chip" type="button" data-cat="{safe_label}">{safe_label}</button>'
        )

    cards = "".join(_render_card(item) for item in payload["resources"]) or _EMPTY_STATE

    # 占位符只会被替换一次，且插入值都经过转义（不含 "<"），不会互相污染。
    return (
        _PAGE.replace("<!--TITLE-->", escape(payload["title"]))
        .replace("<!--SUBTITLE-->", escape(payload["subtitle"]))
        .replace("<!--COUNT-->", str(payload["count"]))
        .replace("<!--UPDATED-->", escape(payload["generated_at"]))
        .replace("<!--CHIPS-->", "".join(chips))
        .replace("<!--CARDS-->", cards)
        .replace("<!--DATA-->", _json_for_script(payload))
    )


def _render_card(item: dict[str, Any]) -> str:
    category = item["category"] or "未分类"
    blob = " ".join(
        [item["title"], item["category"], " ".join(item["keywords"]), item["note"]]
    ).lower()
    tags = "".join(f'<li class="tag">{escape(tag)}</li>' for tag in item["keywords"])
    tags_html = f'<ul class="tags">{tags}</ul>' if tags else ""
    note_html = f'<p class="note">{escape(item["note"])}</p>' if item["note"] else ""
    if item["share_code"]:
        code = escape(item["share_code"], quote=True)
        copy_html = f'<button class="copy" type="button" data-code="{code}">复制提取码</button>'
    else:
        copy_html = '<span class="copy is-off">无需提取码</span>'
    if item["share_url"]:
        link = escape(item["share_url"], quote=True)
        open_html = (
            f'<a class="open" href="{link}" target="_blank" '
            'rel="noopener noreferrer">打开夸克网盘</a>'
        )
    else:
        open_html = '<span class="open is-off">链接待补</span>'
    return f"""<article class="card" data-cat="{escape(category, quote=True)}" data-search="{escape(blob, quote=True)}">
        <div class="card-head"><span class="cat">{escape(category)}</span></div>
        <h2 class="card-title">{escape(item["title"])}</h2>
        {note_html}
        {tags_html}
        <div class="card-actions">{copy_html}{open_html}</div>
      </article>"""


def _json_for_script(payload: dict[str, Any]) -> str:
    # \u003c 同时覆盖 </script> 与 <!--，数据块既不会提前闭合，也不会进入注释态。
    return json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")


def _write_atomic(path: Path, text: str) -> None:
    """先写临时文件再替换，页面不会出现改到一半的状态。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
