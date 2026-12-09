const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export function esc(value) { return String(value ?? "").replace(/[&<>"']/g, (char) => ESCAPES[char]); }

class SafeHtml {
  constructor(text) { this.text = text; }
  toString() { return this.text; }
}
function toHtml(value) {
  if (value === null || value === undefined || value === false) return "";
  if (value instanceof SafeHtml) return value.text;
  if (Array.isArray(value)) return value.map(toHtml).join("");
  return esc(value);
}
export function html(strings, ...values) {
  let out = strings[0];
  for (let i = 0; i < values.length; i += 1) out += toHtml(values[i]) + strings[i + 1];
  return new SafeHtml(out);
}
export function raw(text) { return new SafeHtml(String(text)); }
export function render(element, value) { element.innerHTML = toHtml(value); }

const PLATFORMS = { wechat_mp: "微信公众号", zhihu: "知乎", tieba: "百度贴吧", xiaohongshu: "小红书", csdn: "CSDN", bilibili: "B站专栏" };
const CHANNELS = { local_site: "自建资源站", export: "本地导出打包", webhook: "Webhook 推送", wechat_mp: "公众号官方接口" };
const DRAFT_STATUS = { generated: "已生成", failed: "生成失败" };
const RUN_STATUS = { running: "运行中", success: "成功", partial: "部分成功", failed: "失败" };
const PUBLISH_STATUS = { success: "成功", failed: "失败", manual: "手动" };
const TRIGGERS = { manual: "手动", schedule: "定时" };

const pad = (value) => String(value).padStart(2, "0");
export function fmtDateTime(value, { seconds = false } = {}) {
  const text = String(value ?? "").replace("T", " ");
  return text ? text.slice(0, seconds ? 19 : 16) : "—";
}
function fmtClock(value) {
  const text = String(value ?? "").replace("T", " ");
  return text.length >= 19 ? text.slice(11, 19) : text || "—";
}
function nextRunText(value) {
  const text = String(value ?? "");
  const time = text.slice(11, 16);
  if (!time) return text;
  const now = new Date();
  const today = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  return text.slice(0, 10) === today ? `今日 ${time}` : `${text.slice(5, 10)} ${time}`;
}
const num = (value) => Number(value) || 0;
const money = (value) => num(value).toLocaleString("zh-CN");
function rate(value) {
  const parsed = Number(value) || 0;
  return Number.isInteger(parsed) ? `${parsed}%` : `${parsed.toFixed(1)}%`;
}
const platformLabel = (key) => PLATFORMS[key] || key || "—";
const channelLabel = (key) => CHANNELS[key] || key || "—";
const triggerLabel = (key) => TRIGGERS[key] || key || "—";
function statusChip(status, labels) {
  const cls = ["success", "failed", "manual", "running", "partial", "generated"].includes(status) ? status : "neutral";
  return html`<span class="chip chip-${cls}">${labels[status] || status || "未知"}</span>`;
}
const draftChip = (status) => statusChip(status, DRAFT_STATUS);
const runChip = (status) => statusChip(status, RUN_STATUS);
const publishChip = (status) => statusChip(status, PUBLISH_STATUS);
function providerCell(provider, model) {
  if (!provider) return html`<span class="muted">—</span>`;
  const ai = provider !== "template";
  return html`<span class="prov ${ai ? "ai" : "tpl"}">${ai ? "AI 生成" : "模板兜底"}</span>${model ? html`<span class="prov-model">${model}</span>` : ""}`;
}
function safeHref(value) {
  const text = String(value ?? "").trim();
  return /^https?:\/\//i.test(text) ? text : "";
}
function shortUrl(value) {
  const text = String(value ?? "").replace(/^https?:\/\//i, "");
  return text.length > 42 ? `${text.slice(0, 42)}…` : text || "—";
}
function mediaUrl(path) {
  const text = String(path ?? "").trim();
  if (!text) return "";
  if (/^https?:\/\//i.test(text)) return text;
  if (text.startsWith("/")) return text;
  const name = text.split(/[\\/]/).pop();
  return name ? `/media/cards/${encodeURIComponent(name)}` : "";
}
const emptyState = (title, text) => html`<div class="empty-state"><strong>${title}</strong><p>${text}</p></div>`;

export function loadingView(message = "正在加载…") {
  return html`
    <div class="loading-view" aria-busy="true">
      <div class="skeleton skeleton-line w40"></div>
      <div class="skeleton skeleton-cards"><span></span><span></span><span></span><span></span></div>
      <div class="skeleton skeleton-block"></div>
      <p class="loading-block">${message}</p>
    </div>`;
}
export function errorView(message) {
  return html`<div class="error-state" style="margin:40px auto;max-width:560px"><p>${message}</p><button type="button" class="btn tiny" data-action="retry">重新加载</button></div>`;
}
export const tableLoading = (text = "正在加载…") => html`<div class="loading-block">${text}</div>`;
export const tableError = (message) => html`<div class="error-state"><p>加载失败：${message}</p><button type="button" class="btn tiny" data-action="retry">重试</button></div>`;

export function schedulerPill({ known = false, enabled = false, running = false, nextRun = "", jobs = [] } = {}) {
  if (!known) return html`<span class="pill-dot"></span><span class="pill-state">状态未知</span>`;
  const active = enabled && running !== false;
  const next = nextRun ? nextRunText(nextRun) : "";
  const title = Array.isArray(jobs) && jobs.length ? jobs.map((job) => `${job.time || "?"} → ${job.next_run || "未排期"}`).join("\n") : "调度状态";
  return html`<span class="pill-dot"></span><span class="pill-state">${active ? "运行中" : "已停止"}</span>${next ? html`<span class="pill-next">下次 ${next}</span>` : ""}<span class="sr-only">${title}</span>`;
}

const platformOptions = (selected) => html`<option value="">全部平台</option>${Object.entries(PLATFORMS).map(([key, label]) => html`<option value="${key}" ${raw(key === selected ? "selected" : "")}>${label}</option>`)}`;
const statusOptions = (selected) => html`<option value="">全部状态</option>${Object.entries(DRAFT_STATUS).map(([key, label]) => html`<option value="${key}" ${raw(key === selected ? "selected" : "")}>${label}</option>`)}`;

/* 总览 */
export function overviewView({ overview, platformItems = [], runs = [], updatedAt = "" }) {
  const o = overview;
  const top = o.top_platform;
  const attempts = num(o.published) + num(o.failed);
  const cards = [
    { label: "AI 生成内容", value: money(o.generated), sub: `生成失败 ${money(o.draft_failed)}`, tone: "accent" },
    { label: "发布成功", value: money(o.published), sub: `失败 ${money(o.failed)} · 手动待投 ${money(o.manual)}`, tone: "ok" },
    { label: "成功率", value: rate(o.success_rate), sub: `${money(o.published)} 成功 / ${money(attempts)} 次尝试`, tone: "ok" },
    { label: "覆盖推广链接", value: money(o.links_reached), sub: "已成功投放的不同资源", tone: "accent" },
    { label: "运行次数", value: money(o.runs), sub: `窗口 ${o.window_label || "—"}`, tone: "" },
    { label: "活跃资源", value: money(o.resources_active), sub: `主力平台 ${top ? top.label : "—"}`, tone: "warn" },
  ];
  const runRows = runs.map((run) => html`
    <tr data-action="jump-run" data-id="${run.id}" title="查看运行 #${run.id}">
      <td class="mono">#${run.id}</td><td>${triggerLabel(run.trigger)}</td><td>${runChip(run.status)}</td>
      <td class="mono">${fmtDateTime(run.started_at)}</td><td class="mono">${money(run.drafts)}</td>
      <td class="mono">${money(run.published)}</td><td class="mono">${money(run.failed)}</td>
    </tr>`);
  return html`
    <div class="view-head">
      <div><h1>运行总览</h1><p class="view-sub">窗口 ${o.window_label || "—"}${updatedAt ? html` · 更新于 ${updatedAt}` : ""}</p></div>
      <div class="view-meta">
        <span class="chip ${o.schedule_enabled ? "chip-success" : "chip-neutral"}">${o.schedule_enabled ? "自动调度已开启" : "自动调度已关闭"}</span>
        ${top ? html`<span class="badge">主力 ${top.label} · ${money(top.count)} 次</span>` : ""}
      </div>
    </div>
    <section class="metric-grid">
      ${cards.map((card) => html`<article class="metric-card ${card.tone}"><span class="metric-label">${card.label}</span><strong class="metric-value">${card.value}</strong><span class="metric-sub">${card.sub}</span></article>`)}
    </section>
    <div class="overview-grid">
      <section class="panel chart-panel">
        <header class="panel-head"><h2>发布趋势</h2><span class="panel-sub">按${o.range === "year" ? "月" : o.range === "month" ? "日" : "小时"}分桶</span></header>
        <div id="trend-chart" class="chart-slot"><div class="chart-empty">图表加载中…</div></div>
      </section>
      <section class="panel chart-panel">
        <header class="panel-head"><h2>平台发布分布</h2><span class="panel-sub">成功 + 失败 + 手动</span></header>
        <div id="platform-donut" class="chart-slot"><div class="chart-empty">图表加载中…</div></div>
      </section>
    </div>
    <section class="panel recent-panel">
      <div class="recent-head"><h2>最近运行</h2><a href="#/runs">查看全部 →</a></div>
      ${runs.length ? html`<div class="table-wrap"><table class="mini-table"><thead><tr><th>运行</th><th>触发</th><th>状态</th><th>开始</th><th>草稿</th><th>发布</th><th>失败</th></tr></thead><tbody>${runRows}</tbody></table></div>` : emptyState("还没有运行记录", "点击右上角「立即执行」跑第一轮，或等待定时调度。")}
    </section>`;
}

/* 内容明细 */
export function draftsView({ filters }) {
  return html`
    <div class="view-head"><div><h1>内容明细</h1><p class="view-sub">AI 生成的稿件、卡片图与投放状态</p></div><div class="view-meta"><span class="badge" id="drafts-total">—</span></div></div>
    <div class="panel">
      <div class="filter-bar">
        <label class="select-field"><span>平台</span><select data-filter="drafts-platform">${platformOptions(filters.platform)}</select></label>
        <label class="select-field"><span>状态</span><select data-filter="drafts-status">${statusOptions(filters.status)}</select></label>
        <label class="search-field"><span>搜索</span><input id="drafts-q" type="search" placeholder="标题 / 正文 / 话题标签" value="${filters.q}"></label>
        <button type="button" class="btn ghost" data-action="reset-draft-filters">重置筛选</button>
      </div>
      <div id="drafts-table-shell">${tableLoading("正在加载内容…")}</div>
    </div>`;
}
export function draftsTable(data) {
  const items = data.items || [];
  const total = num(data.total);
  const page = num(data.page) || 1;
  const size = num(data.size) || 20;
  const pages = Math.max(1, Math.ceil(total / size));
  if (!items.length) return html`${emptyState("没有符合条件的草稿", "调整筛选条件，或点击右上角「立即执行」生成新内容。")}<div class="pager"><span class="pager-info">共 <b class="mono">${total}</b> 条</span></div>`;
  const rows = items.map((item) => html`
    <tr class="clickable" data-action="open-draft" data-id="${item.id}" tabindex="0">
      <td class="mono nowrap" title="${item.created_at}">${fmtDateTime(item.created_at)}</td>
      <td><span class="badge">${item.platform_label || platformLabel(item.platform)}</span></td>
      <td><div class="cell-title">${item.title || "（无标题）"}</div><div class="cell-preview">${item.preview || ""}</div></td>
      <td>${providerCell(item.provider, item.model)}</td>
      <td>${draftChip(item.status)}</td>
      <td class="cell-actions"><button type="button" class="btn tiny" data-action="open-draft" data-id="${item.id}">详情</button></td>
    </tr>`);
  return html`
    <div class="table-wrap"><table class="data-table table-wide"><thead><tr><th>时间</th><th>平台</th><th>标题</th><th>生成方式</th><th>状态</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="pager">
      <span class="pager-info">共 <b class="mono">${total}</b> 条 · 第 <b class="mono">${page}</b> / ${pages} 页</span>
      <div class="pager-btns">
        <button type="button" class="btn tiny" data-action="page" data-page="${page - 1}" ${raw(page <= 1 ? "disabled" : "")}>上一页</button>
        <button type="button" class="btn tiny" data-action="page" data-page="${page + 1}" ${raw(page >= pages ? "disabled" : "")}>下一页</button>
      </div>
    </div>`;
}

/* 抽屉 */
export function drawerShell() {
  return html`
    <div class="drawer-backdrop"><aside class="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title">
      <header class="drawer-header"><h2 id="drawer-title">草稿详情 <span class="drawer-sub" id="drawer-sub"></span></h2><button type="button" class="icon-btn" data-action="close-drawer" aria-label="关闭详情">×</button></header>
      <div class="drawer-body" id="drawer-body">${tableLoading("正在读取草稿详情…")}</div>
    </aside></div>`;
}
function hashtagList(value) {
  const tags = String(value ?? "").split(/[,，\s]+/).filter(Boolean);
  return tags.length ? html`<div class="hashtag-row">${tags.map((tag) => html`<span class="hashtag">${tag.startsWith("#") ? tag : `#${tag}`}</span>`)}</div>` : html`<span class="muted">—</span>`;
}
function publishesTable(publishes) {
  if (!Array.isArray(publishes) || !publishes.length) return html`<p class="muted" style="margin:0;font-size:12.5px">还没有投放记录。</p>`;
  return html`
    <div class="table-wrap"><table class="publish-table"><thead><tr><th>渠道</th><th>目标</th><th>状态</th><th>耗时</th><th>时间</th></tr></thead><tbody>
      ${publishes.map((publish) => {
        const url = safeHref(publish.url);
        return html`<tr>
          <td>${channelLabel(publish.channel)}</td>
          <td>${url ? html`<a href="${url}" target="_blank" rel="noopener noreferrer">${publish.target || shortUrl(publish.url)}</a>` : (publish.target || "—")}${publish.error ? html`<div class="publish-error">${publish.error}</div>` : ""}</td>
          <td>${publishChip(publish.status)}</td><td class="mono">${num(publish.latency_ms)}ms</td><td class="mono">${fmtDateTime(publish.created_at, { seconds: true })}</td>
        </tr>`;
      })}
    </tbody></table></div>`;
}
export function republishResult(result) {
  if (!result) return "";
  if (result.error) return html`<div class="republish-result"><span class="bad">${result.error}</span></div>`;
  const items = result.results || [];
  if (!items.length) return html`<div class="republish-result muted">没有渠道回执。</div>`;
  return html`<div class="republish-result">${items.map((item) => html`<span class="${item.status === "failed" ? "bad" : "ok"}">${channelLabel(item.channel)}：${item.status === "failed" ? "失败" : "成功"}${item.message ? ` · ${item.message}` : ""}</span>`)}</div>`;
}
export function draftDrawer(draft, republish = null) {
  const resource = draft.resource;
  const image = mediaUrl(draft.image_path);
  const shareUrl = resource ? safeHref(resource.share_url) : "";
  const providerLabel = !draft.provider || draft.provider === "template" ? "模板兜底" : draft.provider;
  const modelLabel = draft.model && draft.model !== draft.provider && draft.model !== "template" ? draft.model : "";
  return html`
    <div class="detail-meta">
      <span>平台 <b>${platformLabel(draft.platform)}</b></span><span>状态 ${draftChip(draft.status)}</span>
      <span>生成方式 <b>${providerLabel}</b>${modelLabel ? html` · <b>${modelLabel}</b>` : ""}</span>
      <span>创建 <b>${fmtDateTime(draft.created_at, { seconds: true })}</b></span><span>运行 <b>#${draft.run_id}</b></span>
    </div>
    ${draft.status === "failed" && draft.error ? html`<div class="error-state" style="margin:0">${draft.error}</div>` : ""}
    <div class="detail-block"><h3>标题</h3><p class="detail-title">${draft.title || "（无标题）"}</p></div>
    <div class="detail-block"><h3>正文 <button type="button" class="btn tiny" data-action="copy-field" data-field="body">复制正文</button></h3><pre class="body-text">${draft.body || "（正文为空）"}</pre></div>
    <div class="detail-block"><h3>话题标签${draft.hashtags ? html` <button type="button" class="btn tiny" data-action="copy-field" data-field="hashtags">复制标签</button>` : ""}</h3>${hashtagList(draft.hashtags)}</div>
    <div class="detail-block"><h3>卡片图</h3>${image ? html`<a class="card-image" href="${image}" target="_blank" rel="noopener noreferrer"><img src="${image}" alt="草稿卡片图" loading="lazy"></a>` : html`<p class="muted" style="margin:0;font-size:12.5px">未生成卡片图。</p>`}</div>
    <div class="detail-block"><h3>关联资源</h3>
      ${resource ? html`<div class="resource-box">
        <div class="resource-row"><span class="muted">标题</span><span>${resource.title || "—"}</span></div>
        <div class="resource-row"><span class="muted">分类</span><span>${resource.category || "—"}</span></div>
        <div class="resource-row"><span class="muted">链接</span>${shareUrl ? html`<a href="${shareUrl}" target="_blank" rel="noopener noreferrer">${shortUrl(resource.share_url)}</a>` : html`<span class="muted">无效链接</span>`}<button type="button" class="btn tiny" data-action="copy-field" data-field="share_url">复制链接</button></div>
        <div class="resource-row"><span class="muted">提取码</span><code class="code-tag">${resource.share_code || "无"}</code>${resource.share_code ? html`<button type="button" class="btn tiny" data-action="copy-field" data-field="share_code">复制提取码</button>` : ""}</div>
      </div>` : html`<p class="muted" style="margin:0;font-size:12.5px">该草稿没有关联资源。</p>`}
    </div>
    <div class="detail-block"><h3>发布记录</h3>${publishesTable(draft.publishes)}</div>
    <div class="detail-block"><h3>重新投放</h3>
      <div class="republish-bar"><button type="button" class="btn ghost tiny" data-action="republish">按启用渠道重新投放</button><span class="muted" style="font-size:11.5px">会再次写入发布记录，不会重复生成正文。</span></div>
      <div id="republish-result">${republishResult(republish)}</div>
    </div>`;
}

/* 运行日志 */
function runDetail(detail) {
  if (!detail) return "";
  if (detail.loading) return tableLoading("正在加载事件流…");
  if (detail.error) return tableError(detail.error);
  const run = detail.run || {};
  const events = detail.events || [];
  return html`
    <div class="run-meta">
      <div>开始<b>${fmtDateTime(run.started_at, { seconds: true })}</b></div><div>结束<b>${run.finished_at ? fmtDateTime(run.finished_at, { seconds: true }) : "—"}</b></div>
      <div>候选<b>${money(run.candidates)}</b></div><div>匹配<b>${money(run.matched)}</b></div><div>草稿<b>${money(run.drafts)}</b></div>
      <div>发布 / 失败<b>${money(run.published)} / ${money(run.failed)}</b></div>${run.note ? html`<div style="grid-column:1/-1">备注<b>${run.note}</b></div>` : ""}
    </div>
    ${events.length ? html`<ul class="event-list">${events.map((event) => {
      const level = String(event.level || "info").replace(/[^a-z]/g, "") || "info";
      return html`<li class="event-row level-${level}"><span class="event-time mono">${fmtClock(event.created_at)}</span><span class="event-stage">${event.stage || "—"}</span><span class="event-level">${level}</span><span class="event-msg">${event.message || ""}</span></li>`;
    })}</ul>` : emptyState("本轮没有事件", "事件会在采集、生成、投放阶段写入这里。")}`;
}
export function runsView(runs, details = {}) {
  if (!runs.length) return html`<div class="view-head"><div><h1>运行日志</h1><p class="view-sub">每一轮采集、生成与投放的事件流</p></div></div>${emptyState("暂无运行记录", "点击右上角「立即执行」或等待定时调度。")}`;
  return html`
    <div class="view-head"><div><h1>运行日志</h1><p class="view-sub">最近 ${runs.length} 轮 · 点击展开事件流</p></div></div>
    <div class="run-list">${runs.map((run) => {
      const detail = details[run.id];
      const open = Boolean(detail && detail.open);
      return html`<article class="run-card ${open ? "open" : ""}">
        <button type="button" class="run-head" data-action="toggle-run" data-id="${run.id}" aria-expanded="${open ? "true" : "false"}">
          <span class="run-chevron"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg></span>
          <span class="run-id">#${run.id}</span><span class="badge">${triggerLabel(run.trigger)}</span>${runChip(run.status)}
          <span class="run-when">${fmtDateTime(run.started_at)}</span>
          <span class="run-stats">草稿 ${money(run.drafts)} · 发布 ${money(run.published)} · 失败 ${money(run.failed)}</span>
        </button>
        ${open ? html`<div class="run-detail">${runDetail(detail)}</div>` : ""}
      </article>`;
    })}</div>`;
}

/* 资源库 */
export function resourcesView({ query }) {
  return html`
    <div class="view-head">
      <div><h1>资源库</h1><p class="view-sub">每个资源是一条推广链接，AI 会围绕它生成内容</p></div>
      <div class="view-meta"><button type="button" class="btn" data-action="import-resources">批量导入</button><button type="button" class="btn primary" data-action="new-resource">新增资源</button></div>
    </div>
    <div class="panel">
      <div class="filter-bar"><label class="search-field"><span>搜索</span><input id="resource-q" type="search" placeholder="标题 / 分类 / 关键词 / 备注" value="${query}"></label><span class="badge" id="resources-total">—</span></div>
      <div id="resources-table-shell">${tableLoading("正在加载资源库…")}</div>
    </div>`;
}
export function resourcesTable(items) {
  if (!items.length) return emptyState("资源库还是空的", "点击「新增资源」手动录入，或「批量导入」粘贴 CSV / JSON。");
  const rows = items.map((item) => html`
    <tr class="${item.active ? "" : "is-dimmed"}">
      <td><div class="cell-title">${item.title || "（无标题）"}</div>${item.note ? html`<div class="cell-preview">${item.note}</div>` : ""}</td>
      <td><span class="badge">${item.category || "未分类"}</span></td>
      <td class="muted" style="max-width:220px;white-space:normal">${item.keywords || "—"}</td>
      <td>${safeHref(item.share_url) ? html`<a href="${safeHref(item.share_url)}" target="_blank" rel="noopener noreferrer" title="${item.share_url}">${shortUrl(item.share_url)}</a>` : html`<span class="muted">无效链接</span>`}<button type="button" class="btn tiny" data-action="copy-field" data-copy="${item.share_url || ""}" data-label="链接">复制</button></td>
      <td><code class="code-tag">${item.share_code || "无"}</code>${item.share_code ? html` <button type="button" class="btn tiny" data-action="copy-field" data-copy="${item.share_code}" data-label="提取码">复制</button>` : ""}</td>
      <td><label class="switch" title="${item.active ? "点击停用" : "点击启用"}"><input type="checkbox" data-action="toggle-resource" data-id="${item.id}" ${raw(item.active ? "checked" : "")}><span class="switch-track"></span></label></td>
      <td class="cell-actions"><button type="button" class="btn tiny" data-action="edit-resource" data-id="${item.id}">编辑</button><button type="button" class="btn tiny danger" data-action="delete-resource" data-id="${item.id}">删除</button></td>
    </tr>`);
  return html`<div class="table-wrap"><table class="data-table table-wide"><thead><tr><th>标题</th><th>分类</th><th>关键词</th><th>分享链接</th><th>提取码</th><th>启用</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

/* 弹窗 */
export function resourceModal(resource) {
  const r = resource || {};
  const editing = Boolean(r.id);
  return html`
    <div class="modal-backdrop"><div class="modal" role="dialog" aria-modal="true" aria-labelledby="resource-modal-title">
      <div class="modal-header"><h2 id="resource-modal-title">${editing ? "编辑资源" : "新增资源"}</h2><button type="button" class="icon-btn" data-action="close-modal" aria-label="关闭">×</button></div>
      <form id="resource-form" data-id="${r.id || ""}" autocomplete="off">
        <div class="modal-body"><div class="field-grid">
          <label class="field wide"><span class="field-label">标题 *</span><input class="input" name="title" required maxlength="200" value="${r.title || ""}" placeholder="例如：2026 AI 工具合集"></label>
          <label class="field"><span class="field-label">分类</span><input class="input" name="category" maxlength="64" value="${r.category || ""}" placeholder="工具 / 教程 / 素材"></label>
          <label class="field"><span class="field-label">提取码</span><input class="input mono" name="share_code" maxlength="32" value="${r.share_code || ""}" placeholder="可留空"></label>
          <label class="field wide"><span class="field-label">分享链接 *</span><input class="input mono" name="share_url" required maxlength="2000" value="${r.share_url || ""}" placeholder="https://pan.quark.cn/s/..."></label>
          <label class="field wide"><span class="field-label">关键词</span><input class="input" name="keywords" value="${r.keywords || ""}" placeholder="逗号分隔，帮助 AI 匹配候选内容"></label>
          <label class="field wide"><span class="field-label">备注</span><textarea class="input textarea" name="note" rows="3" maxlength="500" placeholder="可选">${r.note || ""}</textarea></label>
          <label class="switch-field wide"><span class="switch"><input type="checkbox" name="active" ${raw(editing ? (r.active ? "checked" : "") : "checked")}><span class="switch-track"></span></span><span class="switch-text">启用该资源<small>停用后不会被自动推广任务选中</small></span></label>
        </div></div>
        <div class="modal-footer"><button type="button" class="btn ghost" data-action="close-modal">取消</button><button type="submit" class="btn primary">${editing ? "保存修改" : "创建资源"}</button></div>
      </form>
    </div></div>`;
}
export function importModal() {
  return html`
    <div class="modal-backdrop"><div class="modal" role="dialog" aria-modal="true" aria-labelledby="import-modal-title">
      <div class="modal-header"><h2 id="import-modal-title">批量导入资源</h2><button type="button" class="icon-btn" data-action="close-modal" aria-label="关闭">×</button></div>
      <form id="import-form" autocomplete="off">
        <div class="modal-body">
          <p class="import-hint">粘贴 CSV（首行表头 <code>title,keywords,share_url,share_code,category,note</code>）或 JSON 数组。空标题或空链接会被跳过。</p>
          <div class="field"><label class="field-label" for="import-format">格式</label><select class="input" id="import-format" name="format"><option value="auto">自动识别</option><option value="csv">CSV</option><option value="json">JSON 数组</option></select></div>
          <div style="height:12px"></div>
          <textarea class="input textarea mono" name="text" rows="12" required placeholder="title,keywords,share_url,share_code,category,note&#10;AI 工具合集,AI,https://pan.quark.cn/s/xxxx,abcd,工具,每日更新"></textarea>
          <div id="import-result"></div>
        </div>
        <div class="modal-footer"><button type="button" class="btn ghost" data-action="close-modal">关闭</button><button type="submit" class="btn primary">开始导入</button></div>
      </form>
    </div></div>`;
}
export function importResult(result) {
  if (!result) return "";
  const errors = Array.isArray(result.errors) ? result.errors : [];
  return html`<div class="import-result"><p>新增 <b class="mono">${money(result.created)}</b> 条，跳过 <b class="mono">${money(result.skipped)}</b> 条${errors.length ? html`，错误 <b class="mono">${errors.length}</b> 条` : ""}</p>${errors.length ? html`<ul>${errors.map((error) => html`<li>${typeof error === "string" ? error : JSON.stringify(error)}</li>`)}</ul>` : ""}</div>`;
}
export function confirmModal({ message, confirmLabel = "确认" }) {
  return html`
    <div class="modal-backdrop"><div class="modal" role="dialog" aria-modal="true" aria-labelledby="confirm-modal-title">
      <div class="modal-header"><h2 id="confirm-modal-title">请确认</h2><button type="button" class="icon-btn" data-action="close-modal" aria-label="关闭">×</button></div>
      <div class="modal-body"><p style="margin:0;line-height:1.8">${message}</p></div>
      <div class="modal-footer"><button type="button" class="btn ghost" data-action="close-modal">取消</button><button type="button" class="btn danger" id="confirm-action">${confirmLabel}</button></div>
    </div></div>`;
}

/* 设置 */
function field(label, path, value, { type = "text", step = "", min = "", max = "", placeholder = "", wide = false, mono = false } = {}) {
  const attrs = [step !== "" ? `step="${esc(step)}"` : "", min !== "" ? `min="${esc(min)}"` : "", max !== "" ? `max="${esc(max)}"` : "", placeholder ? `placeholder="${esc(placeholder)}"` : ""].filter(Boolean).join(" ");
  return html`<label class="field${wide ? " wide" : ""}"><span class="field-label">${label}</span><input class="input${mono ? " mono" : ""}" type="${type}" data-path="${path}" value="${value ?? ""}" ${raw(attrs)}></label>`;
}
function area(label, path, value, { rows = 3, lines = false, wide = true } = {}) {
  return html`<label class="field${wide ? " wide" : ""}"><span class="field-label">${label}</span><textarea class="input textarea mono" data-path="${path}" rows="${rows}" ${raw(lines ? 'data-format="lines"' : "")}>${value ?? ""}</textarea></label>`;
}
function switchField(label, path, checked, hint = "") {
  return html`<label class="switch-field"><span class="switch"><input type="checkbox" data-path="${path}" ${raw(checked ? "checked" : "")}><span class="switch-track"></span></span><span class="switch-text">${label}${hint ? html`<small>${hint}</small>` : ""}</span></label>`;
}
function channelHead(name, label, hint, checked) {
  return html`<div class="channel-head"><div class="channel-title">${label}<small>${hint || "—"}</small></div><label class="switch" title="启用或停用该渠道"><input type="checkbox" data-path="channels.${name}.enabled" aria-label="启用 ${label}" ${raw(checked ? "checked" : "")}><span class="switch-track"></span></label></div>`;
}
function channelParams(name, config) {
  const cfg = config || {};
  switch (name) {
    case "local_site": return html`<div class="channel-params">${field("站点标题", "channels.local_site.title", cfg.title ?? "")}${field("副标题", "channels.local_site.subtitle", cfg.subtitle ?? "")}</div>`;
    case "export": return html`<div class="channel-params">${field("导出目录", "channels.export.dir", cfg.dir ?? "output", { mono: true })}</div>`;
    case "webhook": return html`<div class="channel-params">${field("超时（秒）", "channels.webhook.timeout", cfg.timeout ?? 15, { type: "number", min: "1", step: "1" })}${area("推送地址（每行一个）", "channels.webhook.urls", (cfg.urls || []).join("\n"), { rows: 3, lines: true })}</div>`;
    case "wechat_mp": return html`<div class="channel-params">${field("AppID", "channels.wechat_mp.appid", cfg.appid ?? "", { mono: true })}${field("AppSecret", "channels.wechat_mp.secret", cfg.secret ?? "", { type: "password" })}${field("作者", "channels.wechat_mp.author", cfg.author ?? "", { wide: true })}</div>`;
    default: return html`<p class="muted" style="font-size:11.5px;margin:0">该渠道没有可视参数，请在下方高级 JSON 中编辑。</p>`;
  }
}
function settingsSection(title, hint, body) {
  return html`<section class="panel settings-section"><h3>${title}</h3><p class="section-hint">${hint}</p>${body}</section>`;
}
export function settingsView({ settings, scheduler, channels = [] }) {
  const s = settings || {};
  const schedule = s.schedule || {};
  const llm = s.llm || {};
  const times = Array.isArray(schedule.times) ? schedule.times : [];
  const activePlatforms = Array.isArray(s.content_platforms) ? s.content_platforms : [];
  const channelConfig = s.channels || {};
  const compliance = s.compliance || {};
  const metaByName = new Map((Array.isArray(channels) ? channels : []).map((item) => [item.name, item]));
  const knownOrder = ["local_site", "export", "webhook", "wechat_mp"];
  const channelNames = [...knownOrder.filter((name) => channelConfig[name] || metaByName.has(name)), ...Object.keys(channelConfig).filter((name) => !knownOrder.includes(name))];
  const platformKeys = [...Object.keys(PLATFORMS), ...activePlatforms.filter((key) => !PLATFORMS[key])];
  const schedulerText = scheduler ? `${scheduler.enabled ? "调度开启" : "调度关闭"}${scheduler.next_run ? ` · 下次 ${nextRunText(scheduler.next_run)}` : ""}` : "调度状态未知";
  const channelCards = channelNames.map((name) => {
    const cfg = channelConfig[name] || {};
    const meta = metaByName.get(name) || {};
    const label = meta.label || CHANNELS[name] || name;
    const requires = Array.isArray(meta.requires) ? meta.requires.join(" / ") : (meta.requires || "");
    const platforms = Array.isArray(meta.platforms) ? meta.platforms.join(" / ") : (meta.platforms || "");
    const hint = requires ? `前置条件：${requires}` : platforms ? `适用平台：${platforms}` : "";
    return html`<div class="channel-card ${cfg.enabled ? "" : "off"}">${channelHead(name, label, hint, Boolean(cfg.enabled))}${channelParams(name, cfg)}</div>`;
  });
  return html`
    <div class="view-head">
      <div><h1>设置</h1><p class="view-sub">保存后写入 config.json 并立即重建调度</p></div>
      <div class="view-meta"><span class="chip ${scheduler && scheduler.enabled ? "chip-success" : "chip-neutral"}">${schedulerText}</span><button type="button" class="btn primary" data-action="save-settings">保存设置</button></div>
    </div>
    <form id="settings-form" class="settings-form" autocomplete="off">
      ${settingsSection("定时调度", "到点自动执行一轮采集、生成与投放。最多三个时间点。", html`
        ${switchField("启用定时调度", "schedule.enabled", Boolean(schedule.enabled), "关闭后仍可手动立即执行")}
        <div style="height:14px"></div>
        <div class="field-grid">${[0, 1, 2].map((index) => field(`时间 ${index + 1}`, `schedule.times[${index}]`, times[index] || "", { type: "time" }))}${field("时区", "schedule.timezone", schedule.timezone ?? "Asia/Shanghai", { mono: true })}</div>`)}
      ${settingsSection("AI 生成", "OpenAI 兼容接口。无 Key 或调用失败时自动降级为模板写作。", html`
        <div class="field-grid">
          ${field("Base URL", "llm.base_url", llm.base_url ?? "", { mono: true, wide: true, placeholder: "https://api.deepseek.com" })}
          ${field("模型", "llm.model", llm.model ?? "", { mono: true })}${field("Temperature", "llm.temperature", llm.temperature ?? 0.8, { type: "number", step: "0.1", min: "0", max: "2" })}
          ${field("API Key", "llm.api_key", llm.api_key ?? "", { type: "password", wide: true, placeholder: "留空或保留 **** 掩码即可" })}
        </div>`)}
      ${settingsSection("内容平台", "选中的平台会为每条匹配资源各生成一篇对应风格的稿件。", html`
        <div class="check-grid">${platformKeys.map((key) => html`<label class="check"><input type="checkbox" name="content-platform" value="${key}" ${raw(activePlatforms.includes(key) ? "checked" : "")}><span>${PLATFORMS[key] || key}</span></label>`)}</div>`)}
      ${settingsSection("投放渠道", "渠道决定稿件如何送达。关闭的渠道不会参与投放。", html`
        <div class="channel-grid">${channelCards.length ? channelCards : html`<p class="muted">没有配置渠道。</p>`}</div>`)}
      ${settingsSection("合规与采集", "命中的域名会被丢弃；摘要只保留前 N 个字符，规避版权风险。", html`
        <div class="field-grid">${area("域名黑名单（每行一个）", "compliance.blocked_domains", (compliance.blocked_domains || []).join("\n"), { rows: 8, lines: true })}${field("摘要截取字数", "compliance.summary_chars", compliance.summary_chars ?? 200, { type: "number", min: "0", step: "1" })}</div>`)}
      <details class="panel advanced" id="advanced-settings">
        <summary>高级 JSON（完整配置）</summary>
        <div class="advanced-body">
          <p class="import-hint">直接编辑完整配置。保存前会校验 JSON；密钥显示为掩码时保持原样即可。</p>
          <textarea id="advanced-json" class="input textarea mono" rows="18" spellcheck="false">${JSON.stringify(s, null, 2)}</textarea>
          <div class="json-actions"><span id="json-status" class="json-status">未修改</span><button type="button" class="btn tiny" data-action="sync-json">从表单重新生成</button></div>
        </div>
      </details>
      <div class="settings-actions"><button type="button" class="btn ghost" data-action="reset-settings">放弃修改</button><button type="button" class="btn primary" data-action="save-settings">保存设置</button></div>
    </form>`;
}

/* 设置表单读写：表单结构由本模块渲染，收集与校验也放在这里 */
function setByPath(target, path, value) {
  const parts = path.replace(/\[(\d+)\]/g, ".$1").split(".").filter(Boolean);
  let node = target;
  for (let i = 0; i < parts.length - 1; i += 1) {
    const key = parts[i];
    if (node[key] === null || typeof node[key] !== "object") node[key] = {};
    node = node[key];
  }
  node[parts[parts.length - 1]] = value;
}
function validateSettingsPayload(payload) {
  const schedule = payload.schedule || {};
  const times = schedule.times;
  if (schedule.enabled && (!Array.isArray(times) || !times.length)) throw new Error("启用调度时至少需要一个执行时间");
  if (Array.isArray(times)) {
    for (const time of times) if (!/^\d{2}:\d{2}$/.test(String(time))) throw new Error(`调度时间格式无效：${time}`);
  }
  const temperature = payload.llm ? payload.llm.temperature : undefined;
  if (temperature !== null && temperature !== undefined && (typeof temperature !== "number" || Number.isNaN(temperature) || temperature < 0 || temperature > 2)) {
    throw new Error("LLM 温度需在 0 到 2 之间");
  }
  if (payload.llm && payload.llm.base_url && !/^https?:\/\//i.test(String(payload.llm.base_url))) {
    throw new Error("LLM Base URL 需以 http:// 或 https:// 开头");
  }
}
export function collectSettingsForm(settings) {
  const payload = settings ? JSON.parse(JSON.stringify(settings)) : {};
  const form = document.getElementById("settings-form");
  if (!form) return payload;
  form.querySelectorAll("[data-path]").forEach((input) => {
    let value;
    if (input.type === "checkbox") value = input.checked;
    else if (input.dataset.format === "lines") value = String(input.value).split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
    else if (input.type === "number") value = input.value === "" ? null : Number(input.value);
    else value = input.value;
    setByPath(payload, input.dataset.path, value);
  });
  payload.content_platforms = Array.from(form.querySelectorAll('input[name="content-platform"]:checked')).map((input) => input.value);
  if (payload.schedule && Array.isArray(payload.schedule.times)) {
    payload.schedule.times = payload.schedule.times.filter((time) => typeof time === "string" && time.trim()).slice(0, 3);
  }
  validateSettingsPayload(payload);
  return payload;
}
export function parseSettingsObject(text) {
  let parsed;
  try { parsed = JSON.parse(text); }
  catch (error) { throw new Error(`高级 JSON 解析失败：${error.message}`); }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("高级 JSON 必须是一个配置对象");
  validateSettingsPayload(parsed);
  return parsed;
}
export function setSettingsJsonStatus(text, kind) {
  const status = document.getElementById("json-status");
  if (!status) return;
  status.textContent = text;
  status.className = `json-status ${kind || ""}`.trim();
}
export function validateSettingsJsonEditor() {
  const textarea = document.getElementById("advanced-json");
  if (!textarea) return;
  try { parseSettingsObject(textarea.value); setSettingsJsonStatus("JSON 有效", "valid"); }
  catch (error) { setSettingsJsonStatus(error.message, "invalid"); }
}
export function rebuildSettingsJson(settings) {
  try {
    const payload = collectSettingsForm(settings);
    const textarea = document.getElementById("advanced-json");
    if (textarea) textarea.value = JSON.stringify(payload, null, 2);
    setSettingsJsonStatus("已从表单同步", "valid");
    return "";
  } catch (error) {
    setSettingsJsonStatus(error.message, "invalid");
    return error.message;
  }
}
