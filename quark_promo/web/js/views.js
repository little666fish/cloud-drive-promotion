const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export function esc(value) { return String(value ?? "").replace(/[&<>"']/g, (char) => ESCAPES[char]); }
export function linkify(value) {
  const escaped = esc(value);
  return new SafeHtml(escaped.replace(/(https?:\/\/[^\s<]+)/g, (url) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`));
}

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
const channelLabel = (key) => CHANNELS[key] || PLATFORMS[key] || key || "—";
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
const QUARK_EXPIRY = [[1, "永久"], [2, "1 天"], [3, "7 天"], [4, "30 天"], [5, "60 天"], [6, "100 天"], [7, "180 天"]];
const QUARK_IMPORT_LIMIT = 20;
function fmtBytes(value) {
  let size = Number(value) || 0;
  const units = ["B", "KB", "MB", "GB", "TB"];
  let index = 0;
  while (size >= 1024 && index < units.length - 1) { size /= 1024; index += 1; }
  return index === 0 ? `${Math.round(size)} B` : `${size.toFixed(1)} ${units[index]}`;
}
function fmtQuarkTime(value) {
  const text = String(value ?? "").trim();
  if (!text) return "—";
  if (/^\d{10,13}$/.test(text)) {
    const date = new Date(text.length === 13 ? Number(text) : Number(text) * 1000);
    if (!Number.isNaN(date.getTime())) {
      return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
    }
  }
  const normalized = text.replace("T", " ");
  return normalized.length >= 16 ? normalized.slice(0, 16) : normalized;
}
const quarkFolderIcon = () => html`<svg class="quark-folder-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>`;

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
    ${num(o.resources_active) === 0 ? html`
      <section class="notice-bar">
        <div class="notice-text">
          <strong>资源库还是空的</strong>
          <span>资源库存的是可推广的分享链接，网盘目录本身不算。去「夸克网盘」勾选文件夹生成链接，或到「资源库」手动新增。</span>
        </div>
        <div class="notice-actions">
          <a class="btn primary" href="#/quark">去生成分享链接</a>
          <a class="btn ghost" href="#/resources">手动新增</a>
        </div>
      </section>` : ""}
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
  return html`<div class="republish-result">${items.map((item) => html`<span>${channelLabel(item.channel)} ${publishChip(item.status)}${item.message ? ` · ${item.message}` : ""}</span>`)}</div>`;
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
    ${resource && SOCIAL.includes(draft.platform) ? html`<div class="detail-block"><h3>平台发布</h3>
      <button type="button" class="btn primary" data-action="social-draft">发布到${platformLabel(draft.platform)}</button>
    </div>` : ""}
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
      <div class="view-meta"><button type="button" class="btn primary" data-action="quark-import">从网盘导入</button><button type="button" class="btn ghost" data-action="import-resources">批量导入</button><button type="button" class="btn primary" data-action="new-resource">新增资源</button></div>
    </div>
    <div class="panel">
      <div class="filter-bar"><label class="search-field"><span>搜索</span><input id="resource-q" type="search" placeholder="标题 / 分类 / 关键词 / 备注" value="${query}"></label><span class="badge" id="resources-total">—</span></div>
      <div id="resources-table-shell">${tableLoading("正在加载资源库…")}</div>
    </div>`;
}
export function resourcesTable(items) {
  if (!items.length) return emptyState("资源库还是空的", "点击「新增资源」手动录入，或「批量导入」粘贴 CSV / JSON。或点『从网盘导入』从夸克网盘生成分享链接。");
  const rows = items.map((item) => html`
    <tr class="${item.active ? "" : "is-dimmed"}">
      <td><div class="cell-title">${item.title || "（无标题）"}</div>${item.note ? html`<div class="cell-preview">${item.note}</div>` : ""}</td>
      <td><span class="badge">${item.category || "未分类"}</span></td>
      <td class="muted" style="max-width:220px;white-space:normal">${item.keywords || "—"}</td>
      <td>${safeHref(item.share_url) ? html`<a href="${safeHref(item.share_url)}" target="_blank" rel="noopener noreferrer" title="${item.share_url}">${shortUrl(item.share_url)}</a>` : html`<span class="muted">无效链接</span>`}<button type="button" class="btn tiny" data-action="copy-field" data-copy="${item.share_url || ""}" data-label="链接">复制</button></td>
      <td><code class="code-tag">${item.share_code || "无"}</code>${item.share_code ? html` <button type="button" class="btn tiny" data-action="copy-field" data-copy="${item.share_code}" data-label="提取码">复制</button>` : ""}</td>
      <td><label class="switch" title="${item.active ? "点击停用" : "点击启用"}"><input type="checkbox" data-action="toggle-resource" data-id="${item.id}" ${raw(item.active ? "checked" : "")}><span class="switch-track"></span></label></td>
      <td class="cell-actions"><button type="button" class="btn tiny primary" data-action="social-resource" data-id="${item.id}">平台发布</button>
        <button type="button" class="btn tiny" data-action="edit-resource" data-id="${item.id}">编辑</button><button type="button" class="btn tiny danger" data-action="delete-resource" data-id="${item.id}">删除</button></td>
    </tr>`);
  return html`<div class="table-wrap"><table class="data-table table-wide"><thead><tr><th>标题</th><th>分类</th><th>关键词</th><th>分享链接</th><th>提取码</th><th>启用</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

/* 弹窗 */
const SOCIAL = ["tieba", "xiaohongshu", "zhihu"];
const SOCIAL_STATUS = { prepared: "已预填", saved: "已存草稿", published: "已发布", review: "审核中", unknown: "待核实", failed: "未完成" };
export function socialHistory(items) {
  if (!items.length) return "还没有平台操作记录";
  return items.map(item => html`<div class="social-row">
    <time>${fmtDateTime(item.created_at, {seconds:true})}</time>
    <span>${platformLabel(item.platform)}${item.forum ? " · " + item.forum : ""}</span>
    <strong data-status="${item.status}">${SOCIAL_STATUS[item.status] || item.status}</strong>
    <small>${item.message}</small>
  </div>`);
}
export function socialModal(resource, draft) {
  const text = draft ? [draft.body, draft.hashtags].filter(Boolean).join("\n\n")
    : [resource.title, resource.share_url, resource.share_code ? "提取码：" + resource.share_code : ""].filter(Boolean).join("\n\n");
  return html`<div class="modal-backdrop"><div class="modal wide" id="social-modal" role="dialog" aria-modal="true" aria-labelledby="social-header">
    <div class="modal-header"><h2 id="social-header">平台发布</h2><button type="button" class="icon-btn" data-action="close-modal" aria-label="关闭">×</button></div>
    <div class="modal-body">
      <div class="field-grid">
        <label class="field"><span class="field-label">发布平台</span>
          <select class="input" name="platform">${(draft ? [draft.platform] : SOCIAL).map(p => html`<option value="${p}">${platformLabel(p)}</option>`)}</select>
        </label>
        <div class="field"><span class="field-label">首次使用或切换账号</span><button class="btn" name="login" type="button">打开专用浏览器登录</button></div>
        <label class="field wide" id="social-forum"><span class="field-label">目标贴吧</span><input class="input" name="forum" maxlength="50" placeholder="输入吧名，如 测试"></label>
        <label class="field wide"><span class="field-label">标题 <span id="social-count"></span></span><input class="input" name="title" maxlength="100" value="${draft?.title || resource.title}"></label>
        <label class="field wide"><span class="field-label">正文</span><textarea class="input textarea" name="body" maxlength="20000" rows="6">${text}</textarea></label>
      </div>
      <p class="muted" id="social-note"></p>
      <div role="status" id="social-status">预填会把内容送到平台编辑器，平台可能自动存草稿。请先核对链接和提取码。</div>
      <details class="social-history"><summary>此资源最近的发布记录</summary><div id="social-log"></div></details>
    </div>
    <div class="modal-footer">
      <button type="button" class="btn primary" name="prepare">预填并核对</button>
      <button type="button" class="btn" name="save" hidden>保存草稿</button>
      <button type="button" class="btn primary" name="publish" hidden>确认公开发布</button>
    </div>
  </div></div>`;
}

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

/* 夸克网盘 */
export function quarkAccountCard(model) {
  const status = model.status;
  const statusError = model.statusError || "";
  if (!status && model.statusLoading) {
    return html`<section class="panel card quark-card" id="quark-account"><div class="loading-block">正在读取夸克账号状态…</div></section>`;
  }
  if (!status) {
    return html`<section class="panel card quark-card" id="quark-account">
      <div class="quark-account-head"><div><h2>夸克网盘账号</h2><p class="view-sub">授权后可以直接浏览网盘目录并生成分享链接</p></div><div class="view-meta"><span class="chip chip-failed">状态未知</span></div></div>
      <div class="quark-account-body"><div class="quark-alert error" style="margin:0"><div><strong>无法读取账号状态</strong><p>${statusError || "请检查本地服务后重试"}</p></div><button type="button" class="btn tiny" data-action="quark-retry">重试</button></div></div>
    </section>`;
  }
  const login = status.login || {};
  const running = login.state === "running";
  const failed = login.state === "failed";
  const installed = Boolean(status.installed);
  const logged = Boolean(status.logged_in);
  const user = status.user || {};
  const loginLabel = logged ? "已登录" : running ? "授权中" : failed ? "授权失败" : "未登录";
  const loginClass = logged ? "chip-success" : running ? "chip-running" : failed ? "chip-failed" : "chip-neutral";
  const loginMessage = running ? (login.message || "等待浏览器授权…") : failed ? (login.message || "授权未完成") : (status.message || "尚未登录夸克网盘");
  const userCells = [
    ["昵称", user.nickname || "夸克账号"],
    ["会员", user.member || "普通用户"],
  ];
  if (user.total) userCells.push(["总容量", user.total]);
  if (user.used) userCells.push(["已用容量", user.used]);
  return html`<section class="panel card quark-card" id="quark-account">
    <div class="quark-account-head">
      <div><h2>夸克网盘账号</h2><p class="view-sub">通过本机夸克 CLI 读取账号与目录，授权信息不会离开本机</p></div>
      <div class="view-meta">
        <span class="chip ${installed ? "chip-success" : "chip-failed"}">${installed ? "已安装" : "未安装"}</span>
        <span class="chip ${loginClass}">${loginLabel}</span>
        ${status.cli_version ? html`<span class="badge mono">CLI ${status.cli_version}</span>` : ""}
      </div>
    </div>
    <div class="quark-account-body">
      ${!installed ? html`
        <div class="quark-install">
          <div class="quark-install-row">
            <span class="muted">安装命令</span>
            <code class="quark-command">python scripts/install_quark_cli.py</code>
            <button type="button" class="btn tiny" data-action="copy-field" data-copy="python scripts/install_quark_cli.py" data-label="安装命令">复制命令</button>
          </div>
          <p class="quark-hint">安装完成后刷新本页即可登录授权并浏览网盘目录。</p>
        </div>` : ""}
      ${logged ? html`
        <div class="quark-user-grid">${userCells.map(([label, value]) => html`<div><span>${label}</span><b class="${label.includes("容量") ? "mono" : ""}">${value}</b></div>`)}</div>` : ""}
      ${installed && !logged ? html`
        <div class="quark-login-panel">
          <div class="quark-login-copy">
            <p class="quark-message ${failed ? "error" : ""}">${linkify(loginMessage)}</p>
            ${status.message && loginMessage !== status.message ? html`<p class="quark-message muted" style="margin-top:4px">${linkify(status.message)}</p>` : ""}
          </div>
          <button type="button" class="btn primary" data-action="quark-login" ${running ? raw("disabled") : ""}>${running ? "等待浏览器授权…" : failed ? "重新授权" : "登录夸克网盘"}</button>
        </div>` : ""}
    </div>
  </section>`;
}

function quarkLoginAlert(model) {
  const status = model.status || {};
  const login = status.login || {};
  const running = login.state === "running";
  const failed = login.state === "failed";
  const message = failed ? (login.message || "授权未完成") : (running ? (login.message || "等待浏览器授权…") : (status.message || "未登录，请先完成登录授权。"));
  return html`<div class="quark-alert">
    <div><strong>未登录夸克网盘</strong><p>${linkify(message)}</p>${failed && status.message ? html`<p class="muted">${linkify(status.message)}</p>` : ""}</div>
    <button type="button" class="btn tiny" data-action="quark-login" ${running ? raw("disabled") : ""}>${running ? "等待授权…" : "去登录"}</button>
  </div>`;
}

function quarkBreadcrumbs(crumbs) {
  const path = Array.isArray(crumbs) && crumbs.length ? crumbs : [{ fid: "0", name: "根目录" }];
  return html`<nav class="quark-breadcrumbs" aria-label="网盘目录路径">${path.map((crumb, index) => html`${index ? html`<span class="quark-crumb-sep">/</span>` : ""}<button type="button" class="quark-crumb ${index === path.length - 1 ? "is-current" : ""}" data-action="quark-crumb" data-fid="${crumb.fid}" title="${crumb.name}">${crumb.name}</button>`)}</nav>`;
}

function quarkFilesTable(model) {
  const selected = model.selected;
  const items = model.files.items || [];
  return html`<div class="table-wrap"><table class="data-table table-wide quark-files-table">
    <thead><tr><th class="quark-check-col"></th><th>名称</th><th>类型</th><th>大小</th><th>更新时间</th></tr></thead>
    <tbody>${items.map((item) => {
      const checked = selected.has(item.fid);
      return html`<tr class="${checked ? "is-selected" : ""}">
        <td class="quark-check-col"><label class="quark-row-check"><input type="checkbox" data-action="quark-select" data-fid="${item.fid}" data-name="${item.name || ""}" ${raw(checked ? "checked" : "")} aria-label="选择 ${item.name || "未命名条目"}"></label></td>
        <td>${item.is_dir
          ? html`<button type="button" class="quark-file-name is-dir" data-action="quark-open" data-fid="${item.fid}" title="进入 ${item.name || "文件夹"}">${quarkFolderIcon()}<span>${item.name || "未命名文件夹"}</span></button><span class="quark-child-count">${num(item.child_count)} 项</span>`
          : html`<span class="quark-file-name"><span>${item.name || "未命名文件"}</span></span>`}</td>
        <td><span class="badge">${item.is_dir ? "文件夹" : "文件"}</span></td>
        <td class="mono">${item.is_dir ? "—" : fmtBytes(item.size)}</td>
        <td class="mono" title="${item.updated_at || ""}">${fmtQuarkTime(item.updated_at)}</td>
      </tr>`;
    })}</tbody>
  </table></div>`;
}

function quarkFilesSection(model) {
  const status = model.status;
  const items = model.files.items || [];
  const selectedInCurrent = items.filter((item) => model.selected.has(item.fid)).length;
  const allSelected = items.length > 0 && selectedInCurrent === items.length;
  let content;
  if (!status) {
    content = model.statusLoading
      ? tableLoading("正在读取账号状态…")
      : html`<div class="quark-alert error"><div><strong>无法读取账号状态</strong><p>${model.statusError || "请先检查本地服务"}</p></div><button type="button" class="btn tiny" data-action="quark-retry">重试</button></div>`;
  } else if (!status.installed) {
    content = emptyState("尚未安装夸克网盘 CLI", "复制上方安装命令执行，完成后刷新页面。");
  } else if (!status.logged_in) {
    content = quarkLoginAlert(model);
  } else if (model.error) {
    content = html`<div class="quark-alert error"><div><strong>目录加载失败</strong><p>${model.error.message || "请稍后重试"}</p></div><button type="button" class="btn tiny" data-action="quark-login">去登录</button></div>`;
  } else if (model.filesLoading) {
    content = tableLoading("加载中…");
  } else if (!items.length) {
    content = emptyState("这个文件夹是空的", "返回上级目录，或选择其他文件夹。");
  } else {
    content = quarkFilesTable(model);
  }
  return html`<section class="panel card quark-card quark-files">
    <div class="panel-head"><div><h2>目录浏览</h2><span class="panel-sub">共 ${num(model.files.count)} 项${model.files.has_more ? " · 还有更多" : ""}</span></div></div>
    <div class="quark-dirbar">
      ${quarkBreadcrumbs(model.crumbs)}
      <div class="quark-dir-meta">
        <label class="quark-select-all"><input id="quark-select-all" type="checkbox" ${raw(allSelected ? "checked" : "")} ${raw(!status || !status.logged_in || !items.length ? "disabled" : "")}>全选当前目录</label>
        <span>已选 <b class="mono" data-quark-selected-count>${model.selected.size}</b> 项</span>
        <button type="button" class="btn tiny ghost" data-action="quark-up" ${raw(!status || !status.logged_in || !model.crumbs || model.crumbs.length <= 1 || model.filesLoading ? "disabled" : "")}>上级目录</button>
      </div>
    </div>
    ${content}
  </section>`;
}

export function quarkShareResult(result) {
  if (!result) return "";
  const created = Array.isArray(result.created) ? result.created : [];
  const failed = Array.isArray(result.failed) ? result.failed : [];
  if (result.error) return html`<div class="quark-result"><div class="quark-result-error">${result.error}</div></div>`;
  if (!created.length && !failed.length) return "";
  return html`<div class="quark-result">
    ${created.length ? html`<div class="quark-result-group">
      <div class="quark-result-title"><span class="chip chip-success">已加入资源库 ${created.length} 条</span></div>
      ${created.map((item) => {
        const url = safeHref(item.share_url);
        return html`<div class="quark-result-row">
          <div class="quark-result-main">
            <strong>${item.title || item.fid || "夸克资源"}</strong>
            ${url ? html`<a class="quark-result-link" href="${url}" target="_blank" rel="noopener noreferrer">${item.share_url}</a>` : html`<span class="muted">链接无效</span>`}
          </div>
          <div class="quark-result-actions">
            ${item.share_code ? html`<code class="code-tag">${item.share_code}</code><button type="button" class="btn tiny" data-action="copy-field" data-copy="${item.share_code}" data-label="提取码">复制提取码</button>` : ""}
            ${url ? html`<button type="button" class="btn tiny" data-action="copy-field" data-copy="${item.share_url}" data-label="链接">复制链接</button>` : ""}
          </div>
        </div>`;
      })}
    </div>` : ""}
    ${failed.length ? html`<div class="quark-result-group">
      <div class="quark-result-title"><span class="chip chip-failed">${failed.length} 项失败</span></div>
      ${failed.map((item) => html`<div class="quark-result-row failed">
        <div class="quark-result-main"><strong>${item.name || item.fid || "未命名条目"}</strong><p>${item.message || "分享失败"}</p></div>
      </div>`)}
    </div>` : ""}
  </div>`;
}

export function quarkShareSection(model) {
  const status = model.status || {};
  const logged = Boolean(status.logged_in);
  const count = model.selected.size;
  const form = model.form || {};
  const canShare = logged && count > 0 && !model.sharing;
  return html`<section class="panel card quark-card quark-share">
    <div class="panel-head"><div><h2>分享设置</h2><span class="panel-sub">已选 <b class="mono" data-quark-selected-count>${count}</b> 项 · 单次最多 20 项</span></div></div>
    <div class="quark-share-form">
      <div class="field quark-url-types">
        <span class="field-label">链接类型</span>
        <div class="quark-radio-row">
          <label class="quark-radio"><input type="radio" name="quark-url-type" value="2" ${raw(Number(form.urlType) !== 1 ? "checked" : "")}>私密链接（带提取码）</label>
          <label class="quark-radio"><input type="radio" name="quark-url-type" value="1" ${raw(Number(form.urlType) === 1 ? "checked" : "")}>公开链接</label>
        </div>
      </div>
      <label class="field"><span class="field-label">有效期</span><select class="input" id="quark-expired">${QUARK_EXPIRY.map(([value, label]) => html`<option value="${value}" ${raw(Number(form.expiredType) === value ? "selected" : "")}>${label}</option>`)}</select></label>
      <label class="field"><span class="field-label">分类</span><input class="input" id="quark-category" maxlength="64" value="${form.category || ""}" placeholder="默认：夸克网盘"></label>
      <label class="field"><span class="field-label">关键词</span><input class="input" id="quark-keywords" maxlength="300" value="${form.keywords || ""}" placeholder="留空则从文件夹名自动提取"></label>
      <button type="button" class="btn primary quark-share-btn" data-action="quark-share" ${raw(canShare ? "" : "disabled")}>${model.sharing ? "生成中…" : "生成分享链接并入库"}</button>
    </div>
    <div id="quark-share-result" class="quark-result-slot">${quarkShareResult(model.shareResult)}</div>
  </section>`;
}

/* 资源库 · 从网盘导入弹窗 */
function quarkImportItemKey(item) {
  const fid = String(item?.fid || "");
  const suffix = fid.includes("|") ? fid.slice(fid.lastIndexOf("|") + 1) : fid;
  return `${suffix}|${item?.is_dir ? "d" : "f"}|${item?.name || ""}`;
}

function quarkImportBreadcrumbs(stack) {
  const path = Array.isArray(stack) && stack.length ? stack : [{ fid: "0", name: "根目录" }];
  return html`<nav class="quark-breadcrumbs" aria-label="网盘目录路径">${path.map((crumb, index) => html`${index ? html`<span class="quark-crumb-sep">/</span>` : ""}<button type="button" class="quark-crumb ${index === path.length - 1 ? "is-current" : ""}" data-action="quark-import-crumb" data-fid="${crumb.fid}" title="${crumb.name}">${crumb.name}</button>`)}</nav>`;
}

function quarkImportStatusBlock(model) {
  if (model.statusLoading) {
    return html`<div class="quark-import-status"><span class="loading-block" style="padding:0">正在读取夸克账号状态…</span></div>`;
  }
  const status = model.status;
  if (!status) {
    return html`<div class="quark-import-status quark-import-status-error">
      <div><strong>无法读取夸克账号状态</strong><p>${model.statusError || "请检查本地服务后重试"}</p></div>
      <button type="button" class="btn tiny" data-action="quark-import-retry">重试</button>
    </div>`;
  }
  if (!status.installed) {
    return html`<div class="quark-import-status"><div><strong>尚未安装夸克 CLI</strong><p>执行 <code>python scripts/install_quark_cli.py</code> 后刷新本页。</p></div></div>`;
  }
  if (!status.logged_in) {
    const login = status.login || {};
    const message = status.message || login.message || "请先登录夸克网盘。";
    return html`<div class="quark-import-status"><div><strong>未登录夸克网盘</strong><p>${linkify(message)}</p></div><button type="button" class="btn primary tiny" data-action="quark-import-login">去登录</button></div>`;
  }
  const user = status.user || {};
  return html`<div class="quark-import-status quark-import-account">
    <div class="quark-import-account-main">
      <span class="chip chip-success">已登录</span>
      <span>账号 <b>${user.nickname || "夸克账号"}</b></span>
    </div>
    ${status.cli_version ? html`<span class="badge mono">CLI ${status.cli_version}</span>` : ""}
  </div>`;
}

function quarkImportTable(model) {
  const selected = model.selected;
  const limitReached = selected.size >= QUARK_IMPORT_LIMIT;
  return html`<div class="table-wrap"><table class="data-table quark-import-table">
    <thead><tr><th class="quark-check-col"></th><th>名称</th><th>类型</th><th>大小</th><th>更新时间</th></tr></thead>
    <tbody>${model.items.map((item) => {
      const key = quarkImportItemKey(item);
      const checked = selected.has(key);
      const disabled = limitReached && !checked;
      return html`<tr class="${checked ? "is-selected" : ""}">
        <td class="quark-check-col"><label class="quark-row-check"><input type="checkbox" data-action="quark-import-select" data-key="${key}" data-fid="${item.fid}" data-name="${item.name || ""}" data-dir="${item.is_dir ? "1" : "0"}" ${raw(checked ? "checked" : "")} ${raw(disabled ? "disabled" : "")} aria-label="选择 ${item.name || "未命名条目"}"></label></td>
        <td>${item.is_dir
          ? html`<button type="button" class="quark-file-name is-dir" data-action="quark-import-open" data-fid="${item.fid}" title="进入 ${item.name || "文件夹"}">${quarkFolderIcon()}<span>${item.name || "未命名文件夹"}</span></button><span class="quark-child-count">${num(item.child_count)} 项</span>`
          : html`<span class="quark-file-name"><span>${item.name || "未命名文件"}</span></span>`}</td>
        <td><span class="badge">${item.is_dir ? "文件夹" : "文件"}</span></td>
        <td class="mono">${item.is_dir ? "—" : fmtBytes(item.size)}</td>
        <td class="mono" title="${item.updated_at || ""}">${fmtQuarkTime(item.updated_at)}</td>
      </tr>`;
    })}</tbody>
  </table></div>`;
}

function quarkImportBrowser(model) {
  const items = model.items || [];
  const limitReached = model.selected.size >= QUARK_IMPORT_LIMIT;
  const selectedInCurrent = items.filter((item) => model.selected.has(quarkImportItemKey(item))).length;
  const allSelected = items.length > 0 && selectedInCurrent === items.length;
  let content;
  if (model.loading) {
    content = tableLoading("加载中…");
  } else if (model.error) {
    content = html`<div class="quark-import-error"><p>${model.error.message || "目录加载失败"}</p><button type="button" class="btn tiny" data-action="quark-import-login">去登录</button></div>`;
  } else if (!items.length) {
    content = emptyState("这个文件夹是空的", "返回上级目录，或选择其他文件夹。");
  } else {
    content = quarkImportTable(model);
  }
  return html`<div class="quark-import-browser">
    <div class="quark-import-dirbar">
      ${quarkImportBreadcrumbs(model.stack)}
      <div class="quark-dir-meta">
        <label class="quark-select-all"><input id="quark-import-select-all" type="checkbox" ${raw(allSelected ? "checked" : "")} ${raw(!items.length || model.loading || (limitReached && !allSelected) ? "disabled" : "")}>全选当前层</label>
        <span>已选 <b class="mono" data-quark-import-count>${model.selected.size}</b> / ${QUARK_IMPORT_LIMIT}</span>
        <button type="button" class="btn tiny ghost" data-action="quark-import-up" ${raw(!model.stack || model.stack.length <= 1 || model.loading ? "disabled" : "")}>上级目录</button>
      </div>
    </div>
    ${content}
    <p class="quark-import-warning">请只勾选你有权分享的内容。影视、破解软件、成人内容不要导入，平台会封号，也有法律风险。</p>
    <p class="quark-import-limit" data-quark-import-limit-hint ${raw(limitReached ? "" : "hidden")}>已达到 20 项上限，取消勾选后可继续添加。</p>
  </div>`;
}

function quarkImportOptions(model) {
  const options = model.options || {};
  return html`<div class="quark-import-options">
    <div class="field quark-url-types">
      <span class="field-label">链接类型</span>
      <div class="quark-radio-row">
        <label class="quark-radio"><input type="radio" name="quark-import-url-type" value="2" ${raw(Number(options.urlType) !== 1 ? "checked" : "")}>私密链接</label>
        <label class="quark-radio"><input type="radio" name="quark-import-url-type" value="1" ${raw(Number(options.urlType) === 1 ? "checked" : "")}>公开链接</label>
      </div>
    </div>
    <label class="field"><span class="field-label">有效期</span><select class="input" id="quark-import-expired">${QUARK_EXPIRY.map(([value, label]) => html`<option value="${value}" ${raw(Number(options.expiredType) === value ? "selected" : "")}>${label}</option>`)}</select></label>
    <label class="field"><span class="field-label">分类</span><input class="input" id="quark-import-category" maxlength="64" value="${options.category || ""}" placeholder="默认：夸克网盘"></label>
    <label class="field"><span class="field-label">关键词</span><input class="input" id="quark-import-keywords" maxlength="300" value="${options.keywords || ""}" placeholder="留空则自动提取"></label>
  </div>`;
}

export function quarkImportResult(result) {
  if (!result) return "";
  const created = Array.isArray(result.created) ? result.created : [];
  const failed = Array.isArray(result.failed) ? result.failed : [];
  return html`<div class="quark-import-result">
    <div class="quark-import-result-head"><strong>导入结果</strong><button type="button" class="btn tiny" data-action="quark-import-done">完成</button></div>
    ${result.error ? html`<div class="quark-result-error">${result.error}</div>` : ""}
    ${created.length ? html`<div class="quark-result-group">
      <div class="quark-result-title"><span class="chip chip-success">已加入资源库 ${created.length} 条</span></div>
      ${created.map((item) => {
        const url = safeHref(item.share_url);
        return html`<div class="quark-result-row">
          <div class="quark-result-main">
            <strong>${item.title || item.fid || "夸克资源"}</strong>
            ${url ? html`<a class="quark-result-link" href="${url}" target="_blank" rel="noopener noreferrer">${item.share_url}</a>` : html`<span class="muted">链接无效</span>`}
          </div>
          <div class="quark-result-actions">
            ${item.share_code ? html`<code class="code-tag">${item.share_code}</code><button type="button" class="btn tiny" data-action="copy-field" data-copy="${item.share_code}" data-label="提取码">复制提取码</button>` : ""}
            ${url ? html`<button type="button" class="btn tiny" data-action="copy-field" data-copy="${item.share_url}" data-label="链接">复制链接</button>` : ""}
          </div>
        </div>`;
      })}
    </div>` : ""}
    ${failed.length ? html`<div class="quark-result-group">
      <div class="quark-result-title"><span class="chip chip-failed">${failed.length} 项失败</span></div>
      ${failed.map((item) => html`<div class="quark-result-row failed"><div class="quark-result-main"><strong>${item.name || item.fid || "未命名条目"}</strong><p>${item.message || "分享失败"}</p></div></div>`)}
    </div>` : ""}
    ${!result.error && !created.length && !failed.length ? html`<p class="muted" style="margin:0;font-size:12.5px">没有生成任何分享链接。</p>` : ""}
  </div>`;
}

export function quarkImportModal(model) {
  const selected = model.selected ? model.selected.size : 0;
  const logged = Boolean(model.status && model.status.logged_in);
  const canSubmit = logged && selected > 0 && !model.submitting;
  return html`
    <div class="modal-backdrop"><div class="modal quark-import-modal" id="quark-import-modal" role="dialog" aria-modal="true" aria-labelledby="quark-import-title">
      <div class="modal-header"><h2 id="quark-import-title">从网盘导入</h2><button type="button" class="icon-btn" data-action="close-modal" aria-label="关闭">×</button></div>
      <div class="modal-body">
        ${quarkImportStatusBlock(model)}
        ${logged ? html`${quarkImportBrowser(model)}${quarkImportOptions(model)}` : ""}
        <div id="quark-import-result">${quarkImportResult(model.result)}</div>
      </div>
      <div class="modal-footer">
        <span class="muted">已选 <b class="mono" data-quark-import-count>${selected}</b> / ${QUARK_IMPORT_LIMIT}</span>
        <button type="button" class="btn ghost" data-action="close-modal">取消</button>
        <button type="button" class="btn primary" data-action="quark-import-submit" ${raw(canSubmit ? "" : "disabled")}>${model.submitting ? "生成中…" : `生成分享链接并入库（${selected}）`}</button>
      </div>
    </div></div>`;
}

export function quarkView(model) {
  return html`
    <div class="view-head">
      <div><h1>夸克网盘</h1><p class="view-sub">授权后浏览自己的网盘目录，勾选文件夹批量生成分享链接并写入资源库</p></div>
      <div class="view-meta"><a class="btn ghost tiny" href="#/resources">资源库 →</a></div>
    </div>
    <div class="quark-page">
      ${quarkAccountCard(model)}
      ${quarkFilesSection(model)}
      ${quarkShareSection(model)}
    </div>`;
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
