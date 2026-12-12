import * as api from "./api.js";
import * as charts from "./charts.js";
import * as views from "./views.js";
const ROUTES = ["overview", "drafts", "runs", "resources", "quark", "settings"];
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const viewEl = document.getElementById("view");
const toastsEl = document.getElementById("toasts");
const drawerRoot = document.getElementById("drawer-root");
const modalRoot = document.getElementById("modal-root");
const anchorInput = document.getElementById("anchor-input");
const refreshBtn = document.getElementById("refresh-btn");
const runBtn = document.getElementById("run-now-btn");
const schedPill = document.getElementById("sched-pill");
const pad = (value) => String(value).padStart(2, "0");
const todayISO = () => `${new Date().getFullYear()}-${pad(new Date().getMonth() + 1)}-${pad(new Date().getDate())}`;
const errorText = (error) => (error && error.message ? error.message : "操作失败");
const number = (value) => Number(value) || 0;
const QUARK_IMPORT_LIMIT = 20;
function createQuarkImportState(open = false) {
  return {
    open, seq: 0, status: null, statusLoading: false, statusError: "",
    stack: [{ fid: "0", name: "根目录" }], items: [], count: 0, hasMore: false,
    loading: false, error: null, selected: new Map(),
    options: { urlType: 2, expiredType: 1, category: "", keywords: "" },
    result: null, submitting: false,
  };
}
function quarkImportItemKey(item) {
  const fid = String(item && item.fid ? item.fid : "");
  const suffix = fid.includes("|") ? fid.slice(fid.lastIndexOf("|") + 1) : fid;
  return `${suffix}|${item && item.is_dir ? "d" : "f"}|${(item && item.name) || ""}`;
}
function quarkImportInputKey(input) {
  if (input.dataset.key) return input.dataset.key;
  const suffix = String(input.dataset.fid || "").split("|").pop();
  return `${suffix}|${input.dataset.dir === "1" ? "d" : "f"}|${input.dataset.name || ""}`;
}
const state = {
  route: "overview", range: "day", anchor: todayISO(), health: null, healthFailed: false,
  scheduler: null, overview: null, runs: [], runDetails: {}, pendingExpandRun: null,
  resources: [], resourceQuery: "", settingsData: null, channelsData: [], settingsJsonDirty: false,
  draftFilters: { platform: "", status: "", q: "" }, draftPage: 1, draftSize: 20,
  drawerId: null, drawerDraft: null, republish: null, modalConfirm: null,
  seqs: { overview: 0, drafts: 0, runs: 0, resources: 0, settings: 0 },
  loading: { overview: false, drafts: false, runs: false, resources: false, settings: false },
  draftQTimer: null, resourceQTimer: null, toastTimes: {},
  quark: {
    status: null, statusLoading: false, statusError: "",
    files: { parent_fid: "0", count: 0, has_more: false, items: [] },
    filesLoaded: false, filesLoading: false, filesSeq: 0, error: null,
    crumbs: [{ fid: "0", name: "根目录" }], selected: new Map(),
    form: { urlType: 2, expiredType: 1, category: "", keywords: "" },
    shareResult: null, sharing: false, loginPolling: false, loginTimer: null,
  },
  quarkImport: createQuarkImportState(),
};
function currentRoute() {
  const hash = location.hash.replace(/^#\/?/, "").split("?")[0];
  return ROUTES.includes(hash) ? hash : "overview";
}
function markNav(route) {
  document.querySelectorAll("[data-nav]").forEach((link) => {
    const active = link.dataset.nav === route; link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");
  });
}
function syncRangeButtons() {
  document.querySelectorAll("[data-range]").forEach((button) => {
    const active = button.dataset.range === state.range;
    button.classList.toggle("is-active", active); button.setAttribute("aria-pressed", String(active));
  });
}
/* Toast */
function toast(message, kind = "info") {
  const text = String(message || "操作失败");
  const key = `${kind}:${text}`;
  const now = Date.now();
  if (state.toastTimes[key] && now - state.toastTimes[key] < 8000) return;
  state.toastTimes[key] = now;
  const node = document.createElement("div");
  node.className = `toast toast-${kind}`;
  const icon = document.createElement("span");
  icon.className = "toast-icon";
  icon.textContent = kind === "success" ? "✓" : kind === "error" ? "!" : "i";
  const body = document.createElement("span");
  body.className = "toast-msg";
  views.render(body, views.linkify(text));
  node.append(icon, body);
  toastsEl.append(node);
  while (toastsEl.children.length > 5) toastsEl.firstElementChild.remove();
  window.setTimeout(() => {
    node.classList.add("leaving");
    window.setTimeout(() => node.remove(), 220);
  }, 4200);
}
/* 剪贴板 */
function legacyCopy(text) {
  const area = document.createElement("textarea");
  area.value = text;
  area.style.cssText = "position:fixed;opacity:0";
  document.body.appendChild(area);
  area.select();
  const ok = document.execCommand("copy");
  area.remove();
  if (!ok) throw new Error("copy failed");
}
async function copyText(text, label = "内容") {
  if (!text) return toast("没有可复制的内容", "info");
  try {
    if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(text);
    else legacyCopy(text);
    toast(`${label}已复制`, "success");
  } catch (error) {
    try { legacyCopy(text); toast(`${label}已复制`, "success"); }
    catch (fallbackError) { toast("复制失败，请手动选择文本", "error"); }
  }
}
function copyFromAction(element) {
  if (element.dataset.copy !== undefined) return copyText(element.dataset.copy, element.dataset.label || "内容");
  const field = element.dataset.field;
  const draft = state.drawerDraft;
  const source = ["share_url", "share_code"].includes(field) ? draft && draft.resource : draft;
  const labels = { body: "正文", hashtags: "话题标签", share_url: "链接", share_code: "提取码", title: "标题" };
  copyText(source ? source[field] : "", labels[field] || "内容");
}
/* 调度 */
function updateSchedulerPill() {
  if (!schedPill) return;
  const overviewFallback = state.overview
    ? { enabled: state.overview.schedule_enabled, running: state.overview.schedule_enabled, next_run: state.overview.next_run }
    : null;
  const scheduler = (state.health && state.health.scheduler) || state.scheduler || overviewFallback;
  if (!scheduler) {
    views.render(schedPill, views.schedulerPill({ known: false }));
    schedPill.className = "sched-pill unknown";
    schedPill.title = "调度状态未知";
    return;
  }
  const enabled = scheduler.enabled !== undefined ? Boolean(scheduler.enabled) : Boolean(overviewFallback && overviewFallback.enabled);
  const running = scheduler.running !== undefined ? Boolean(scheduler.running) : enabled;
  const nextRun = scheduler.next_run || (state.overview && state.overview.next_run) || "";
  const jobs = Array.isArray(scheduler.jobs) ? scheduler.jobs : [];
  views.render(schedPill, views.schedulerPill({ known: true, enabled, running, nextRun, jobs }));
  schedPill.className = `sched-pill ${enabled && running ? "ok" : "stopped"}`;
  schedPill.title = jobs.length ? jobs.map((job) => `${job.time || "?"} → ${job.next_run || "未排期"}`).join("\n") : "调度状态";
}
async function refreshHealth({ notify = true } = {}) {
  try {
    state.health = await api.health();
    state.healthFailed = false;
    updateSchedulerPill();
  } catch (error) {
    state.health = null;
    updateSchedulerPill();
    if (notify && !state.healthFailed) { state.healthFailed = true; toast(errorText(error), "error"); }
  }
}
/* 总览 */
const stamp = () => `${pad(new Date().getHours())}:${pad(new Date().getMinutes())}:${pad(new Date().getSeconds())}`;
async function loadOverview({ silent = false, notify = false } = {}) {
  const seq = ++state.seqs.overview;
  state.loading.overview = true;
  if (!silent) views.render(viewEl, views.loadingView("正在汇总监控数据…"));
  try {
    const results = await Promise.allSettled([
      api.overview(state.range, state.anchor), api.trend(state.range, state.anchor),
      api.platforms(state.range, state.anchor), api.runs(5),
    ]);
    if (seq !== state.seqs.overview || state.route !== "overview") return;
    const [overviewResult, trendResult, platformsResult, runsResult] = results;
    if (overviewResult.status === "rejected") throw overviewResult.reason;
    [trendResult, platformsResult, runsResult].forEach((result) => {
      if (result.status === "rejected") toast(errorText(result.reason), "error");
    });
    state.overview = overviewResult.value;
    const trend = trendResult.status === "fulfilled" ? trendResult.value : null;
    const platforms = platformsResult.status === "fulfilled" ? platformsResult.value : null;
    const runs = runsResult.status === "fulfilled" ? runsResult.value : null;
    views.render(viewEl, views.overviewView({
      overview: overviewResult.value, platformItems: (platforms && platforms.items) || [],
      runs: (runs && runs.items) || [], updatedAt: stamp(),
    }));
    const trendHost = document.getElementById("trend-chart");
    if (trendHost) trendHost.replaceChildren(charts.trendChart(trend ? trend.buckets : []));
    const donutHost = document.getElementById("platform-donut");
    if (donutHost) donutHost.replaceChildren(charts.donutChart(platforms ? platforms.items : []));
    updateSchedulerPill();
    if (notify) toast("总览已刷新", "success");
  } catch (error) {
    if (seq !== state.seqs.overview) return;
    toast(errorText(error), "error");
    if (!silent) views.render(viewEl, views.errorView(`总览加载失败：${errorText(error)}`));
  } finally {
    if (seq === state.seqs.overview) state.loading.overview = false;
  }
}
/* 内容明细 */
function enterDrafts() {
  views.render(viewEl, views.draftsView({ filters: state.draftFilters }));
  return loadDrafts({ silent: true });
}
async function loadDrafts({ silent = false, notify = false } = {}) {
  const seq = ++state.seqs.drafts;
  state.loading.drafts = true;
  const shell = document.getElementById("drafts-table-shell");
  if (!shell) return (state.loading.drafts = false);
  if (!silent) views.render(shell, views.tableLoading("正在加载内容…"));
  try {
    const result = await api.drafts({
      range: state.range, anchor: state.anchor, platform: state.draftFilters.platform,
      status: state.draftFilters.status, q: state.draftFilters.q,
      page: state.draftPage, size: state.draftSize,
    });
    if (seq !== state.seqs.drafts || state.route !== "drafts") return;
    const pages = Math.max(1, Math.ceil(number(result.total) / number(result.size || state.draftSize)));
    if (state.draftPage > pages) { state.draftPage = pages; return loadDrafts({ silent, notify }); }
    views.render(shell, views.draftsTable(result));
    const total = document.getElementById("drafts-total");
    if (total) total.textContent = `共 ${number(result.total)} 条`;
    if (notify) toast("内容明细已刷新", "success");
  } catch (error) {
    if (seq !== state.seqs.drafts) return;
    toast(errorText(error), "error");
    if (shell) views.render(shell, views.tableError(errorText(error)));
  } finally {
    if (seq === state.seqs.drafts) state.loading.drafts = false;
  }
}
function resetDraftFilters() {
  state.draftFilters = { platform: "", status: "", q: "" };
  state.draftPage = 1;
  if (state.route !== "drafts") return;
  views.render(viewEl, views.draftsView({ filters: state.draftFilters }));
  return loadDrafts({ silent: true });
}
/* 运行日志 */
function renderRuns() {
  if (state.route === "runs") views.render(viewEl, views.runsView(state.runs, state.runDetails));
}
async function loadRuns({ silent = false, notify = false } = {}) {
  const seq = ++state.seqs.runs;
  state.loading.runs = true;
  if (!silent) views.render(viewEl, views.loadingView("正在加载运行日志…"));
  try {
    const result = await api.runs(20);
    if (seq !== state.seqs.runs || state.route !== "runs") return;
    state.runs = result.items || [];
    renderRuns();
    if (state.pendingExpandRun) { const id = state.pendingExpandRun; state.pendingExpandRun = null; await expandRun(id); }
    if (notify) toast("运行日志已刷新", "success");
  } catch (error) {
    toast(errorText(error), "error");
    if (!silent && seq === state.seqs.runs) views.render(viewEl, views.errorView(`运行日志加载失败：${errorText(error)}`));
  } finally {
    if (seq === state.seqs.runs) state.loading.runs = false;
  }
}
async function fetchRunEvents(id) {
  const detail = state.runDetails[id];
  if (!detail) return;
  detail.loading = true;
  detail.error = "";
  renderRuns();
  try {
    const result = await api.run(id);
    detail.run = result.run || { id };
    detail.events = result.events || [];
  } catch (error) {
    detail.error = errorText(error);
    toast(errorText(error), "error");
  } finally {
    detail.loading = false;
    renderRuns();
  }
}
async function expandRun(id) {
  if (!state.runDetails[id]) state.runDetails[id] = { open: true };
  const detail = state.runDetails[id];
  detail.open = true;
  renderRuns();
  if (!detail.events && !detail.loading) await fetchRunEvents(id);
}
function toggleRun(id) {
  const detail = state.runDetails[id];
  if (detail && detail.open) { detail.open = false; renderRuns(); return; }
  return expandRun(id);
}
function jumpToRun(id) {
  state.pendingExpandRun = id;
  if (state.route === "runs") expandRun(id); else window.location.hash = "#/runs";
}
/* 资源库 */
function enterResources() {
  views.render(viewEl, views.resourcesView({ query: state.resourceQuery }));
  return loadResources({ silent: true });
}
async function loadResources({ silent = false, notify = false } = {}) {
  const seq = ++state.seqs.resources;
  state.loading.resources = true;
  const shell = document.getElementById("resources-table-shell");
  if (!shell) return (state.loading.resources = false);
  if (!silent) views.render(shell, views.tableLoading("正在加载资源库…"));
  try {
    const result = await api.resources(state.resourceQuery);
    if (seq !== state.seqs.resources || state.route !== "resources") return;
    state.resources = result.items || [];
    views.render(shell, views.resourcesTable(state.resources));
    const total = document.getElementById("resources-total");
    if (total) total.textContent = `共 ${state.resources.length} 条`;
    if (notify) toast("资源库已刷新", "success");
  } catch (error) {
    toast(errorText(error), "error");
    if (shell) views.render(shell, views.tableError(errorText(error)));
  } finally {
    if (seq === state.seqs.resources) state.loading.resources = false;
  }
}
async function toggleResource(id, checked, input) {
  input.disabled = true;
  try {
    await api.updateResource(id, { active: checked ? 1 : 0 });
    toast(checked ? "资源已启用" : "资源已停用", "success");
    await loadResources({ silent: true });
  } catch (error) {
    input.checked = !checked;
    input.disabled = false;
    toast(errorText(error), "error");
  }
}
/* 夸克网盘 */
const QUARK_ROOT = { fid: "0", name: "根目录" };
const QUARK_SELECT_LIMIT = 20;

function renderQuark() {
  if (state.route !== "quark") return;
  views.render(viewEl, views.quarkView(state.quark));
  syncQuarkSelectionUI();
}

function patchQuarkAccount() {
  if (state.route !== "quark") return;
  const node = document.getElementById("quark-account");
  if (node) views.render(node, views.quarkAccountCard(state.quark));
}

function syncQuarkSelectionUI() {
  const q = state.quark;
  document.querySelectorAll('[data-action="quark-select"]').forEach((input) => {
    const checked = q.selected.has(input.dataset.fid);
    input.checked = checked;
    const row = input.closest("tr");
    if (row) row.classList.toggle("is-selected", checked);
  });
  const items = q.files.items || [];
  const currentSelected = items.filter((item) => q.selected.has(item.fid)).length;
  const master = document.getElementById("quark-select-all");
  if (master) {
    master.checked = items.length > 0 && currentSelected === items.length;
    master.indeterminate = currentSelected > 0 && currentSelected < items.length;
    master.disabled = !items.length || !(q.status && q.status.logged_in);
  }
  document.querySelectorAll("[data-quark-selected-count]").forEach((node) => { node.textContent = String(q.selected.size); });
  const button = document.querySelector('[data-action="quark-share"]');
  if (button) {
    button.disabled = !q.selected.size || !(q.status && q.status.logged_in) || q.sharing;
    if (!q.sharing) button.textContent = "生成分享链接并入库";
  }
}

async function loadQuarkStatus() {
  const q = state.quark;
  try {
    q.status = await api.quarkStatus();
    q.statusError = "";
    return true;
  } catch (error) {
    q.statusError = errorText(error);
    toast(errorText(error), "error");
    return false;
  }
}

async function goToQuarkDir(fid, crumbs, { notify = false } = {}) {
  const q = state.quark;
  const seq = ++q.filesSeq;
  q.filesLoading = true;
  q.error = null;
  renderQuark();
  try {
    const result = await api.quarkFiles(fid);
    if (seq !== q.filesSeq || state.route !== "quark") return false;
    q.files = { ...result, items: Array.isArray(result.items) ? result.items : [] };
    q.crumbs = crumbs && crumbs.length ? crumbs : [QUARK_ROOT];
    q.filesLoaded = true;
    if (notify) toast("目录已刷新", "success");
    return true;
  } catch (error) {
    if (seq !== q.filesSeq) return false;
    q.error = { message: errorText(error), status: error.status || 0 };
    toast(errorText(error), "error");
    return false;
  } finally {
    if (seq === q.filesSeq) { q.filesLoading = false; renderQuark(); }
  }
}

async function enterQuark() {
  const q = state.quark;
  q.statusLoading = true;
  renderQuark();
  const ok = await loadQuarkStatus();
  q.statusLoading = false;
  if (!ok) { renderQuark(); return; }
  if (q.status && q.status.login && q.status.login.state === "running") startQuarkLoginPolling();
  if (q.status && q.status.logged_in && !q.filesLoaded && !q.filesLoading && !q.error) {
    const crumb = q.crumbs[q.crumbs.length - 1] || QUARK_ROOT;
    await goToQuarkDir(crumb.fid, q.crumbs);
    return;
  }
  renderQuark();
}

async function refreshQuark({ notify = false } = {}) {
  const q = state.quark;
  const ok = await loadQuarkStatus();
  if (!ok) { renderQuark(); return false; }
  if (q.status && q.status.login && q.status.login.state === "running") startQuarkLoginPolling();
  if (q.status && q.status.logged_in) {
    const crumb = q.crumbs[q.crumbs.length - 1] || QUARK_ROOT;
    const loaded = await goToQuarkDir(crumb.fid, q.crumbs);
    if (notify && loaded) toast("夸克网盘已刷新", "success");
    return loaded;
  }
  renderQuark();
  if (notify) toast("夸克网盘已刷新", "success");
  return true;
}

function openQuarkFolder(fid) {
  const q = state.quark;
  if (!(q.status && q.status.logged_in)) return;
  const item = (q.files.items || []).find((entry) => String(entry.fid) === String(fid));
  if (!item || !item.is_dir) return;
  goToQuarkDir(item.fid, [...q.crumbs, { fid: item.fid, name: item.name || "未命名文件夹" }]);
}

function openQuarkCrumb(fid) {
  const q = state.quark;
  if (!(q.status && q.status.logged_in)) return;
  const index = q.crumbs.findIndex((crumb) => String(crumb.fid) === String(fid));
  if (index < 0) return;
  const crumbs = q.crumbs.slice(0, index + 1);
  goToQuarkDir(crumbs[index].fid, crumbs);
}

function quarkGoUp() {
  const q = state.quark;
  if (!(q.status && q.status.logged_in) || !q.crumbs || q.crumbs.length <= 1) return;
  const crumbs = q.crumbs.slice(0, -1);
  goToQuarkDir(crumbs[crumbs.length - 1].fid, crumbs);
}

function toggleQuarkSelect(input) {
  const q = state.quark;
  const fid = input.dataset.fid;
  if (!fid) return;
  if (input.checked) {
    if (!q.selected.has(fid) && q.selected.size >= QUARK_SELECT_LIMIT) {
      input.checked = false;
      toast(`单次最多选择 ${QUARK_SELECT_LIMIT} 项`, "info");
      return;
    }
    q.selected.set(fid, { fid, name: input.dataset.name || "夸克资源" });
  } else {
    q.selected.delete(fid);
  }
  syncQuarkSelectionUI();
}

function toggleQuarkSelectAll(checked) {
  const q = state.quark;
  const items = q.files.items || [];
  let skipped = false;
  if (checked) {
    for (const item of items) {
      if (q.selected.size >= QUARK_SELECT_LIMIT && !q.selected.has(item.fid)) { skipped = true; continue; }
      q.selected.set(item.fid, { fid: item.fid, name: item.name || "夸克资源" });
    }
  } else {
    for (const item of items) q.selected.delete(item.fid);
  }
  syncQuarkSelectionUI();
  if (checked && skipped) toast(`单次最多选择 ${QUARK_SELECT_LIMIT} 项`, "info");
}

async function shareQuarkSelected() {
  const q = state.quark;
  if (q.sharing || !q.selected.size || !(q.status && q.status.logged_in)) return;
  q.sharing = true;
  const button = document.querySelector('[data-action="quark-share"]');
  if (button) { button.disabled = true; button.textContent = "生成中…"; }
  try {
    const result = await api.quarkShare({
      items: [...q.selected.values()].map((item) => ({ fid: item.fid, name: String(item.name || "").slice(0, 200) })),
      url_type: Number(q.form.urlType) === 1 ? 1 : 2,
      expired_type: Number(q.form.expiredType) || 1,
      category: (q.form.category || "").trim(),
      keywords: (q.form.keywords || "").trim(),
    });
    q.shareResult = result;
    const created = Array.isArray(result.created) ? result.created.length : 0;
    const failed = Array.isArray(result.failed) ? result.failed.length : 0;
    if (created) toast(`已加入资源库 ${created} 条`, "success");
    if (failed) toast(`有 ${failed} 项分享失败`, created ? "info" : "error");
    if (!created && !failed) toast("没有生成任何分享链接", "info");
  } catch (error) {
    q.shareResult = { created: [], failed: [], error: errorText(error) };
    toast(errorText(error), "error");
  } finally {
    q.sharing = false;
    const slot = document.getElementById("quark-share-result");
    if (slot) views.render(slot, views.quarkShareResult(q.shareResult));
    const shareButton = document.querySelector('[data-action="quark-share"]');
    if (shareButton) {
      shareButton.textContent = "生成分享链接并入库";
      shareButton.disabled = !q.selected.size || !(q.status && q.status.logged_in);
    }
  }
}

function stopQuarkLoginPolling() {
  const q = state.quark;
  q.loginPolling = false;
  if (q.loginTimer) { window.clearTimeout(q.loginTimer); q.loginTimer = null; }
}

async function finishQuarkLogin() {
  const q = state.quark;
  const ok = await loadQuarkStatus();
  if (ok && q.status && q.status.logged_in) {
    q.filesLoaded = false;
    q.error = null;
    await goToQuarkDir("0", [{ ...QUARK_ROOT }]);
  } else {
    renderQuark();
  }
}

async function startQuarkLogin() {
  const q = state.quark;
  if (!q.status || !q.status.installed) { toast("请先安装夸克网盘 CLI", "error"); return; }
  if (q.status.login && q.status.login.state === "running") { startQuarkLoginPolling(); return; }
  q.status = { ...q.status, login: { ...(q.status.login || {}), state: "running", message: "正在打开浏览器授权页…" } };
  renderQuark();
  try {
    const result = await api.quarkLogin();
    q.status.login = { ...(q.status.login || {}), state: result.state || "running", message: result.message || "" };
    if (result.state === "done") {
      stopQuarkLoginPolling();
      toast("授权成功", "success");
      await finishQuarkLogin();
      return;
    }
    toast(result.message || "已打开浏览器，请完成授权", "info");
    renderQuark();
    startQuarkLoginPolling();
  } catch (error) {
    q.status.login = { ...(q.status.login || {}), state: "failed", message: errorText(error) };
    toast(errorText(error), "error");
    renderQuark();
  }
}

function startQuarkLoginPolling() {
  const q = state.quark;
  if (state.route !== "quark" || q.loginPolling) return;
  q.loginPolling = true;
  const tick = async () => {
    q.loginTimer = null;
    if (!q.loginPolling) return;
    if (state.route !== "quark") { stopQuarkLoginPolling(); return; }
    let status;
    try {
      status = await api.quarkStatus();
    } catch (error) {
      stopQuarkLoginPolling();
      q.status = { ...(q.status || {}), login: { ...((q.status && q.status.login) || {}), state: "failed", message: errorText(error) } };
      toast(errorText(error), "error");
      renderQuark();
      return;
    }
    if (state.route !== "quark") { stopQuarkLoginPolling(); return; }
    q.status = status;
    patchQuarkAccount();
    const login = status.login || {};
    if (status.logged_in || login.state === "done") {
      stopQuarkLoginPolling();
      toast("授权成功", "success");
      await finishQuarkLogin();
      return;
    }
    if (login.state === "failed") {
      stopQuarkLoginPolling();
      toast(login.message || "授权失败", "error");
      renderQuark();
      return;
    }
    if (login.state !== "running") { stopQuarkLoginPolling(); renderQuark(); return; }
    q.loginTimer = window.setTimeout(tick, 2000);
  };
  q.loginTimer = window.setTimeout(tick, 2000);
}

/* 弹窗 */
function closeModal() {
  if (state.quarkImport && state.quarkImport.open) state.quarkImport = createQuarkImportState();
  modalRoot.innerHTML = "";
  state.modalConfirm = null;
  if (!state.drawerId) document.body.classList.remove("no-scroll");
}
function focusFirst(selector) {
  window.setTimeout(() => { const node = document.querySelector(selector); if (node) node.focus(); }, 30);
}
function openModal(markup, bind, focusSelector) {
  state.modalConfirm = null;
  views.render(modalRoot, markup);
  document.body.classList.add("no-scroll");
  if (bind) bind();
  focusFirst(focusSelector);
}
function openSocial(resource, draft = null) {
  if (!resource) return;
  openModal(views.socialModal(resource, draft), null, '#social-modal [name="platform"]');
  const root = document.getElementById("social-modal");
  const field = name => root.querySelector(`[name="${name}"]`);
  const platform = field("platform");
  const status = root.querySelector("#social-status");
  let token = "";
  function show(message, kind = "") {
    status.dataset.status = kind;
    status.textContent = message;
  }
  async function history() {
    const box = root.querySelector("#social-log");
    try {
      const result = await api.socialHistory(resource.id);
      views.render(box, views.socialHistory(result.items));
    } catch (e) { box.textContent = errorText(e); }
  }
  function refresh() {
    const p = platform.value;
    const limit = { tieba: 31, xiaohongshu: 20, zhihu: 100 }[p];
    const size = Array.from(field("title").value.trim()).length;
    root.querySelector("#social-count").textContent = `（${size}/${limit}）`;
    root.querySelector("#social-forum").hidden = p !== "tieba";
    root.querySelector("#social-note").textContent = {
      tieba: "贴吧发送文字帖，标题 5–31 字。登录百度后请保持专用窗口打开，并检查分区和内容声明。",
      xiaohongshu: "程序会上传一张 3:4 卡片。请核对图片。草稿保存在专用浏览器本机，清除浏览器数据会删除草稿。",
      zhihu: "知乎使用文章编辑器自动保存。请在专用窗口检查署名、话题和必要声明。",
    }[p];
    field("prepare").hidden = Boolean(token);
    field("publish").hidden = !token;
    field("save").hidden = !token || p === "tieba";
    field("save").textContent = p === "zhihu" ? "检查自动保存" : "保存草稿";
    field("prepare").disabled = !size || size > limit || !field("body").value.trim() ||
      (p === "tieba" && (size < 5 || !field("forum").value.trim()));
  }
  root.addEventListener("input", () => {
    if (token) show("内容已改变，需重新预填。");
    token = "";
    refresh();
  });
  async function perform(action) {
    const p = platform.value;
    const forum = p === "tieba" ? field("forum").value.trim() : "";
    const target = platform.selectedOptions[0].textContent + (forum ? " · " + forum + "吧" : "");
    if (action === "publish" && !window.confirm(`确认用专用窗口中的账号公开发布到${target}？\n\n${field("title").value}\n\n请核对正文、链接、提取码和图片。提交后可能立即公开。`)) return;
    const controls = root.querySelectorAll("input,textarea,select,button[name]");
    controls.forEach(el => { el.disabled = true; });
    show("正在操作平台编辑器，请稍候…");
    try {
      let result;
      if (action === "login") result = await api.socialLogin(p);
      else if (action === "prepare") result = await api.socialPrepare({
        platform: p, forum, resource_id: resource.id, draft_id: draft?.id || null,
        title: field("title").value.trim(), body: field("body").value.trim(),
      });
      else result = await api.socialFinish(token, action);
      token = result.token || "";
      show(result.message, result.status);
      if (!root.isConnected) toast(result.message, result.status === "failed" ? "error" : "info");
      if (draft && result.status === "published" && state.drawerId === draft.id) await loadDrawer(draft.id);
    } catch (e) {
      token = "";
      show(errorText(e) + (action === "publish" ? " 请先在平台核对，勿重复提交。" : ""), "failed");
    } finally {
      controls.forEach(el => { el.disabled = false; });
      refresh();
      history();
    }
  }
  for (const action of ["login", "prepare", "save", "publish"]) field(action).onclick = () => perform(action);
  refresh();
  history();
}

function openResourceModal(resource) {
  openModal(views.resourceModal(resource), () => {
    const form = document.getElementById("resource-form");
    if (form) form.addEventListener("submit", submitResourceForm);
  }, '#resource-form input[name="title"]');
}
function openImportModal() {
  openModal(views.importModal(), () => {
    const form = document.getElementById("import-form");
    if (form) form.addEventListener("submit", submitImportForm);
  }, "#import-format");
}

/* 资源库 · 从网盘导入 */
function openQuarkImportModal() {
  state.quarkImport = createQuarkImportState(true);
  const qi = state.quarkImport;
  qi.statusLoading = true;
  openModal(views.quarkImportModal(qi), null, "#quark-import-modal .modal-header .icon-btn");
  loadQuarkImportStatus(qi);
}

function renderQuarkImport() {
  const qi = state.quarkImport;
  if (!qi.open) return;
  views.render(modalRoot, views.quarkImportModal(qi));
  syncQuarkImportSelection();
}

async function loadQuarkImportStatus(qi = state.quarkImport) {
  if (!qi.open) return;
  qi.statusLoading = true;
  qi.statusError = "";
  renderQuarkImport();
  try {
    const status = await api.quarkStatus();
    if (qi !== state.quarkImport || !qi.open) return;
    qi.status = status;
    qi.statusLoading = false;
    if (status.logged_in) {
      await loadQuarkImportDir("0", [{ fid: "0", name: "根目录" }], qi);
      return;
    }
    renderQuarkImport();
  } catch (error) {
    if (qi !== state.quarkImport || !qi.open) return;
    qi.statusLoading = false;
    qi.statusError = errorText(error);
    toast(errorText(error), "error");
    renderQuarkImport();
  }
}

async function loadQuarkImportDir(fid, stack, qi = state.quarkImport) {
  if (!qi.open) return;
  const seq = ++qi.seq;
  qi.loading = true;
  qi.error = null;
  renderQuarkImport();
  try {
    const result = await api.quarkFiles(fid);
    if (qi !== state.quarkImport || !qi.open || seq !== qi.seq) return;
    const items = Array.isArray(result.items) ? result.items : [];
    for (const item of items) {
      const selected = qi.selected.get(quarkImportItemKey(item));
      if (selected) {
        selected.fid = item.fid;
        selected.name = item.name || selected.name;
        selected.key = quarkImportItemKey(item);
      }
    }
    qi.items = items;
    qi.count = number(result.count);
    qi.hasMore = Boolean(result.has_more);
    qi.stack = stack && stack.length ? stack : [{ fid: "0", name: "根目录" }];
    qi.loading = false;
    renderQuarkImport();
  } catch (error) {
    if (qi !== state.quarkImport || !qi.open || seq !== qi.seq) return;
    qi.loading = false;
    qi.error = { message: errorText(error), status: error.status || 0 };
    toast(errorText(error), "error");
    renderQuarkImport();
  }
}

function syncQuarkImportSelection() {
  const qi = state.quarkImport;
  if (!qi.open) return;
  const limitReached = qi.selected.size >= QUARK_IMPORT_LIMIT;
  document.querySelectorAll('#quark-import-modal [data-action="quark-import-select"]').forEach((input) => {
    const checked = qi.selected.has(quarkImportInputKey(input));
    input.checked = checked;
    input.disabled = limitReached && !checked;
    const row = input.closest("tr");
    if (row) row.classList.toggle("is-selected", checked);
  });
  const items = qi.items || [];
  const selectedInCurrent = items.filter((item) => qi.selected.has(quarkImportItemKey(item))).length;
  const allSelected = items.length > 0 && selectedInCurrent === items.length;
  const master = document.getElementById("quark-import-select-all");
  if (master) {
    master.checked = allSelected;
    master.indeterminate = selectedInCurrent > 0 && selectedInCurrent < items.length;
    master.disabled = !items.length || qi.loading || (limitReached && !allSelected);
  }
  document.querySelectorAll("[data-quark-import-count]").forEach((node) => { node.textContent = String(qi.selected.size); });
  const hint = document.querySelector("[data-quark-import-limit-hint]");
  if (hint) hint.hidden = !limitReached;
  const submit = document.querySelector('#quark-import-modal [data-action="quark-import-submit"]');
  if (submit) {
    submit.disabled = qi.selected.size === 0 || qi.submitting || !(qi.status && qi.status.logged_in);
    if (!qi.submitting) submit.textContent = `生成分享链接并入库（${qi.selected.size}）`;
  }
}

function toggleQuarkImportSelect(input) {
  const qi = state.quarkImport;
  if (!qi.open) return;
  const key = quarkImportInputKey(input);
  if (!key) return;
  if (input.checked) {
    if (!qi.selected.has(key) && qi.selected.size >= QUARK_IMPORT_LIMIT) {
      input.checked = false;
      toast(`最多选择 ${QUARK_IMPORT_LIMIT} 项`, "info");
      syncQuarkImportSelection();
      return;
    }
    qi.selected.set(key, { key, fid: input.dataset.fid, name: input.dataset.name || "夸克资源" });
  } else {
    qi.selected.delete(key);
  }
  syncQuarkImportSelection();
}

function toggleQuarkImportSelectAll(checked) {
  const qi = state.quarkImport;
  if (!qi.open) return;
  const items = qi.items || [];
  let skipped = false;
  if (checked) {
    for (const item of items) {
      const key = quarkImportItemKey(item);
      if (qi.selected.size >= QUARK_IMPORT_LIMIT && !qi.selected.has(key)) { skipped = true; continue; }
      qi.selected.set(key, { key, fid: item.fid, name: item.name || "夸克资源" });
    }
  } else {
    for (const item of items) qi.selected.delete(quarkImportItemKey(item));
  }
  syncQuarkImportSelection();
  if (checked && skipped) toast(`最多选择 ${QUARK_IMPORT_LIMIT} 项`, "info");
}

function openQuarkImportFolder(fid) {
  const qi = state.quarkImport;
  if (!qi.open || qi.loading) return;
  const item = (qi.items || []).find((entry) => String(entry.fid) === String(fid));
  if (!item || !item.is_dir) return;
  loadQuarkImportDir(item.fid, [...qi.stack, { fid: item.fid, name: item.name || "未命名文件夹" }], qi);
}

function openQuarkImportCrumb(fid) {
  const qi = state.quarkImport;
  if (!qi.open || qi.loading) return;
  const index = qi.stack.findIndex((crumb) => String(crumb.fid) === String(fid));
  if (index < 0) return;
  const stack = qi.stack.slice(0, index + 1);
  loadQuarkImportDir(stack[index].fid, stack, qi);
}

function quarkImportUp() {
  const qi = state.quarkImport;
  if (!qi.open || qi.loading || qi.stack.length <= 1) return;
  const stack = qi.stack.slice(0, -1);
  loadQuarkImportDir(stack[stack.length - 1].fid, stack, qi);
}

function quarkImportGoLogin() {
  closeModal();
  if (location.hash !== "#/quark") window.location.hash = "#/quark";
}

async function submitQuarkImport() {
  const qi = state.quarkImport;
  if (!qi.open || qi.submitting || !qi.selected.size || !(qi.status && qi.status.logged_in)) return;
  qi.submitting = true;
  qi.result = null;
  const slot = document.getElementById("quark-import-result");
  if (slot) slot.innerHTML = "";
  syncQuarkImportSelection();
  const button = document.querySelector('#quark-import-modal [data-action="quark-import-submit"]');
  if (button) { button.disabled = true; button.textContent = "生成中…"; }
  try {
    const result = await api.quarkShare({
      items: [...qi.selected.values()].map((item) => ({ fid: item.fid, name: String(item.name || "").slice(0, 200) })),
      url_type: Number(qi.options.urlType) === 1 ? 1 : 2,
      expired_type: Number(qi.options.expiredType) || 1,
      category: (qi.options.category || "").trim(),
      keywords: (qi.options.keywords || "").trim(),
    });
    if (qi !== state.quarkImport || !qi.open) return;
    qi.result = result;
    const created = Array.isArray(result.created) ? result.created.length : 0;
    const failed = Array.isArray(result.failed) ? result.failed.length : 0;
    if (created) toast(`已加入资源库 ${created} 条`, "success");
    if (failed) toast(`有 ${failed} 项分享失败`, created ? "info" : "error");
    if (!created && !failed) toast("没有生成任何分享链接", "info");
    if (created) await loadResources({ silent: true });
  } catch (error) {
    if (qi !== state.quarkImport || !qi.open) return;
    qi.result = { created: [], failed: [], error: errorText(error) };
    toast(errorText(error), "error");
  } finally {
    if (qi !== state.quarkImport || !qi.open) return;
    qi.submitting = false;
    const resultSlot = document.getElementById("quark-import-result");
    if (resultSlot) {
      views.render(resultSlot, views.quarkImportResult(qi.result));
      resultSlot.scrollIntoView({ block: "nearest" });
    }
    syncQuarkImportSelection();
  }
}

function onQuarkImportChange(event) {
  const qi = state.quarkImport;
  if (!qi.open) return;
  const target = event.target;
  if (target.dataset.action === "quark-import-select") { toggleQuarkImportSelect(target); return; }
  if (target.id === "quark-import-select-all") { toggleQuarkImportSelectAll(target.checked); return; }
  if (target.name === "quark-import-url-type") { qi.options.urlType = Number(target.value) === 1 ? 1 : 2; return; }
  if (target.id === "quark-import-expired") qi.options.expiredType = Number(target.value) || 1;
}

function onQuarkImportInput(event) {
  const qi = state.quarkImport;
  if (!qi.open) return;
  if (event.target.id === "quark-import-category") qi.options.category = event.target.value;
  else if (event.target.id === "quark-import-keywords") qi.options.keywords = event.target.value;
}

async function submitResourceForm(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const values = new FormData(form);
  const payload = {
    title: String(values.get("title") || "").trim(),
    keywords: String(values.get("keywords") || "").trim(),
    share_url: String(values.get("share_url") || "").trim(),
    share_code: String(values.get("share_code") || "").trim(),
    category: String(values.get("category") || "").trim(),
    note: String(values.get("note") || "").trim(),
    active: form.elements.active && form.elements.active.checked ? 1 : 0,
  };
  if (!payload.title) return toast("请填写资源标题", "error");
  if (!/^https?:\/\//i.test(payload.share_url)) return toast("分享链接必须以 http:// 或 https:// 开头", "error");
  const id = form.dataset.id;
  const submit = form.querySelector('[type="submit"]');
  if (submit) submit.disabled = true;
  try {
    if (id) await api.updateResource(id, payload);
    else await api.createResource(payload);
    closeModal();
    toast(id ? "资源已更新" : "资源已创建", "success");
    if (state.route === "resources") await loadResources({ silent: true });
  } catch (error) {
    toast(errorText(error), "error");
    if (submit) submit.disabled = false;
  }
}
async function submitImportForm(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const text = String(form.elements.text.value || "").trim();
  if (!text) return toast("请粘贴要导入的 CSV 或 JSON", "error");
  const submit = form.querySelector('[type="submit"]');
  if (submit) submit.disabled = true;
  try {
    const result = await api.importResources(text, form.elements.format.value);
    const errors = Array.isArray(result.errors) ? result.errors.length : 0;
    const box = document.getElementById("import-result");
    if (box) views.render(box, views.importResult(result));
    toast(`导入完成：新增 ${number(result.created)}，跳过 ${number(result.skipped)}${errors ? `，错误 ${errors}` : ""}`, errors ? "info" : "success");
    await loadResources({ silent: true });
  } catch (error) {
    toast(errorText(error), "error");
  } finally {
    if (submit) submit.disabled = false;
  }
}
function requestDeleteResource(id) {
  const resource = state.resources.find((item) => Number(item.id) === Number(id));
  if (!resource) return;
  state.modalConfirm = async () => {
    await api.deleteResource(id);
    toast("资源已删除", "success");
    await loadResources({ silent: true });
  };
  views.render(modalRoot, views.confirmModal({
    message: `确定删除「${resource.title}」？删除后不可恢复，历史草稿与发布记录不受影响。`, confirmLabel: "删除资源",
  }));
  document.body.classList.add("no-scroll");
}
async function runConfirm() {
  const action = state.modalConfirm;
  if (!action) return;
  const button = document.getElementById("confirm-action");
  if (button) { button.disabled = true; button.textContent = "处理中…"; }
  try {
    await action();
    closeModal();
  } catch (error) {
    toast(errorText(error), "error");
    if (button) { button.disabled = false; button.textContent = "重试"; }
  }
}
/* 抽屉 */
function closeDrawer() {
  drawerRoot.innerHTML = "";
  state.drawerId = null;
  state.drawerDraft = null;
  state.republish = null;
  if (!modalRoot.firstChild) document.body.classList.remove("no-scroll");
}
async function loadDrawer(id) {
  const body = document.getElementById("drawer-body");
  const sub = document.getElementById("drawer-sub");
  try {
    const draft = await api.draft(id);
    if (state.drawerId !== id) return;
    state.drawerDraft = draft;
    if (sub) sub.textContent = `#${draft.id} · ${draft.platform || ""}`;
    if (body) {
      const republish = state.republish && state.republish.draftId === id ? state.republish : null;
      views.render(body, views.draftDrawer(draft, republish));
    }
  } catch (error) {
    toast(errorText(error), "error");
    if (body && state.drawerId === id) views.render(body, views.errorView(`草稿加载失败：${errorText(error)}`));
  }
}
async function openDrawer(id) {
  state.drawerId = id;
  state.drawerDraft = null;
  state.republish = null;
  views.render(drawerRoot, views.drawerShell());
  document.body.classList.add("no-scroll");
  await loadDrawer(id);
}
async function republishDraft() {
  const id = state.drawerId;
  if (!id) return;
  const button = drawerRoot.querySelector('[data-action="republish"]');
  const box = document.getElementById("republish-result");
  if (button) { button.disabled = true; button.textContent = "投放中…"; }
  try {
    const result = await api.republish(id, []);
    const items = result.results || [];
    const failed = items.filter((item) => item.status === "failed").length;
    state.republish = { draftId: id, results: items };
    const manual = items.filter((item) => item.status === "manual").length;
    const sent = items.filter((item) => item.status === "success").length;
    toast(`渠道成功 ${sent}，待人工发布 ${manual}，失败 ${failed}`, failed ? "info" : "success");
    await loadDrawer(id);
  } catch (error) {
    toast(errorText(error), "error");
    if (box) views.render(box, views.republishResult({ error: errorText(error) }));
    if (button) { button.disabled = false; button.textContent = "按启用渠道重新投放"; }
  }
}
/* 设置 */
function collectSettingsPayload() {
  if (!state.settingsJsonDirty) return views.collectSettingsForm(state.settingsData);
  const textarea = document.getElementById("advanced-json");
  return views.parseSettingsObject(textarea ? textarea.value : "");
}
function syncJsonFromForm() {
  const error = views.rebuildSettingsJson(state.settingsData);
  if (error) toast(error, "error");
  else state.settingsJsonDirty = false;
}
async function saveSettings() {
  let payload;
  try { payload = collectSettingsPayload(); }
  catch (error) { toast(errorText(error), "error"); views.setSettingsJsonStatus(errorText(error), "invalid"); return; }
  const buttons = Array.from(document.querySelectorAll('[data-action="save-settings"]'));
  buttons.forEach((button) => { button.disabled = true; });
  try {
    const result = await api.saveSettings(payload);
    toast("设置已保存，调度已重建", "success");
    state.settingsJsonDirty = false;
    if (result && result.scheduler) state.scheduler = result.scheduler;
    await refreshHealth({ notify: false });
    await loadSettings({ silent: true });
  } catch (error) {
    toast(errorText(error), "error");
    buttons.forEach((button) => { button.disabled = false; });
  }
}
async function loadSettings({ silent = false, notify = false } = {}) {
  const seq = ++state.seqs.settings;
  state.loading.settings = true;
  if (!silent) views.render(viewEl, views.loadingView("正在读取设置…"));
  try {
    const results = await Promise.allSettled([api.settings(), api.channels()]);
    if (seq !== state.seqs.settings || state.route !== "settings") return;
    const [settingsResult, channelsResult] = results;
    if (settingsResult.status === "rejected") throw settingsResult.reason;
    if (channelsResult.status === "fulfilled") state.channelsData = channelsResult.value.items || [];
    else { state.channelsData = []; toast(errorText(channelsResult.reason), "error"); }
    state.settingsData = settingsResult.value.settings || {};
    state.scheduler = settingsResult.value.scheduler || null;
    state.settingsJsonDirty = false;
    views.render(viewEl, views.settingsView({ settings: state.settingsData, scheduler: state.scheduler, channels: state.channelsData }));
    updateSchedulerPill();
    if (notify) toast("设置已刷新", "success");
  } catch (error) {
    toast(errorText(error), "error");
    if (!silent) views.render(viewEl, views.errorView(`设置加载失败：${errorText(error)}`));
  } finally {
    if (seq === state.seqs.settings) state.loading.settings = false;
  }
}
/* 路由 */
async function renderRoute() {
  const route = currentRoute();
  if (state.route === "quark" && route !== "quark") stopQuarkLoginPolling();
  state.route = route;
  document.body.dataset.route = route;
  markNav(route);
  if (route === "overview") return loadOverview();
  const enter = { drafts: enterDrafts, runs: () => loadRuns(), resources: enterResources, quark: enterQuark, settings: () => loadSettings() }[route];
  return enter && enter();
}
async function reloadStats() {
  state.draftPage = 1;
  if (state.route === "overview") return loadOverview();
  if (state.route === "drafts") return loadDrafts({ silent: true });
}
async function setRange(range) {
  if (state.range === range) return;
  state.range = range; syncRangeButtons(); await reloadStats();
}
async function setAnchor(value) {
  if (!DATE_RE.test(value)) return;
  state.anchor = value; await reloadStats();
}
const ROUTE_LOADERS = { overview: loadOverview, drafts: loadDrafts, runs: loadRuns, resources: loadResources, quark: refreshQuark, settings: loadSettings };
function reloadRoute(options = {}) {
  const loader = ROUTE_LOADERS[state.route];
  return loader ? loader(options) : Promise.resolve();
}
function reloadDataRoute() {
  if (["overview", "drafts", "runs"].includes(state.route)) return reloadRoute({ silent: true });
}
async function triggerRunNow() {
  runBtn.disabled = true;
  runBtn.classList.add("is-busy");
  try {
    const result = await api.runNow();
    if (result.already_running) toast(`已有运行 #${result.run_id} 正在执行`, "info");
    else toast(`已触发运行 #${result.run_id}`, "success");
    window.setTimeout(async () => { await refreshHealth({ notify: false }); await reloadDataRoute(); }, 4000);
    window.setTimeout(async () => { await refreshHealth({ notify: false }); await reloadDataRoute(); }, 15000);
  } catch (error) {
    toast(errorText(error), "error");
  } finally {
    runBtn.disabled = false;
    runBtn.classList.remove("is-busy");
  }
}
async function handleRefresh() {
  refreshBtn.disabled = true;
  refreshBtn.classList.add("is-busy");
  try {
    await refreshHealth({ notify: false });
    await reloadRoute({ silent: true, notify: true });
  } finally {
    refreshBtn.disabled = false;
    window.setTimeout(() => refreshBtn.classList.remove("is-busy"), 350);
  }
}
/* 事件 */
function onViewClick(event) {
  const target = event.target.closest("[data-action]");
  if (!target) return;
  const id = target.dataset.id ? Number(target.dataset.id) : null;
  switch (target.dataset.action) {
    case "retry": renderRoute(); break;
    case "open-draft": openDrawer(id); break;
    case "page": {
      const page = Number(target.dataset.page);
      if (!Number.isFinite(page) || page < 1) break;
      state.draftPage = page;
      loadDrafts({ silent: true });
      break;
    }
    case "reset-draft-filters": resetDraftFilters(); break;
    case "toggle-run": toggleRun(id); break;
    case "retry-run": state.runDetails[id] = { open: true }; expandRun(id); break;
    case "jump-run": jumpToRun(id); break;
    case "new-resource": openResourceModal(null); break;
    case "social-resource": openSocial(state.resources.find(item => Number(item.id) === id)); break;
    case "edit-resource": {
      const resource = state.resources.find((item) => Number(item.id) === id);
      if (resource) openResourceModal(resource);
      break;
    }
    case "delete-resource": requestDeleteResource(id); break;
    case "import-resources": openImportModal(); break;
    case "quark-import": openQuarkImportModal(); break;
    case "copy-field": copyFromAction(target); break;
    case "quark-login": startQuarkLogin(); break;
    case "quark-retry": enterQuark(); break;
    case "quark-open": openQuarkFolder(target.dataset.fid); break;
    case "quark-crumb": openQuarkCrumb(target.dataset.fid); break;
    case "quark-up": quarkGoUp(); break;
    case "quark-share": shareQuarkSelected(); break;
    case "save-settings": saveSettings(); break;
    case "sync-json": syncJsonFromForm(); break;
    case "reset-settings": loadSettings({ silent: true }); toast("已还原为已保存配置", "info"); break;
    default: break;
  }
}
function onViewChange(event) {
  const target = event.target;
  if (target.dataset.action === "quark-select") { toggleQuarkSelect(target); return; }
  if (target.id === "quark-select-all") { toggleQuarkSelectAll(target.checked); return; }
  if (target.name === "quark-url-type") { state.quark.form.urlType = Number(target.value) === 1 ? 1 : 2; return; }
  if (target.id === "quark-expired") { state.quark.form.expiredType = Number(target.value) || 1; return; }
  if (target.dataset.filter === "drafts-platform" || target.dataset.filter === "drafts-status") {
    state.draftFilters[target.dataset.filter === "drafts-platform" ? "platform" : "status"] = target.value;
    state.draftPage = 1;
    loadDrafts();
    return;
  }
  const toggle = target.closest('[data-action="toggle-resource"]');
  if (toggle) toggleResource(Number(toggle.dataset.id), toggle.checked, toggle);
}
function onViewInput(event) {
  const target = event.target;
  if (target.id === "quark-category") { state.quark.form.category = target.value; return; }
  if (target.id === "quark-keywords") { state.quark.form.keywords = target.value; return; }
  if (target.id === "drafts-q") {
    window.clearTimeout(state.draftQTimer);
    const value = target.value.trim();
    state.draftQTimer = window.setTimeout(() => {
      if (state.route !== "drafts") return;
      state.draftFilters.q = value;
      state.draftPage = 1;
      loadDrafts();
    }, 350);
  } else if (target.id === "resource-q") {
    window.clearTimeout(state.resourceQTimer);
    const value = target.value.trim();
    state.resourceQTimer = window.setTimeout(() => {
      if (state.route !== "resources") return;
      state.resourceQuery = value;
      loadResources();
    }, 300);
  } else if (target.id === "advanced-json") {
    state.settingsJsonDirty = true;
    views.validateSettingsJsonEditor();
  }
}
function onViewKeydown(event) {
  if (event.key !== "Enter") return;
  const target = event.target;
  if (target.id === "drafts-q") {
    event.preventDefault();
    window.clearTimeout(state.draftQTimer);
    state.draftFilters.q = target.value.trim();
    state.draftPage = 1;
    loadDrafts();
  } else if (target.id === "resource-q") {
    event.preventDefault();
    window.clearTimeout(state.resourceQTimer);
    state.resourceQuery = target.value.trim();
    loadResources();
  } else if (target.matches('tr[data-action]')) {
    event.preventDefault();
    target.click();
  }
}
function onDrawerClick(event) {
  if (state.drawerId === null) return;
  if (event.target.classList.contains("drawer-backdrop")) return closeDrawer();
  const target = event.target.closest("[data-action]");
  if (!target) return;
  if (target.dataset.action === "close-drawer") closeDrawer();
  else if (target.dataset.action === "copy-field") copyFromAction(target);
  else if (target.dataset.action === "republish") republishDraft();
  else if (target.dataset.action === "social-draft") openSocial(state.drawerDraft.resource, state.drawerDraft);
  else if (target.dataset.action === "retry") loadDrawer(state.drawerId);
}
function onModalClick(event) {
  const target = event.target.closest("[data-action]");
  if (event.target.classList.contains("modal-backdrop") || (target && target.dataset.action === "close-modal")) return closeModal();
  if (event.target.id === "confirm-action") return runConfirm();
  if (!target) return;
  switch (target.dataset.action) {
    case "copy-field": copyFromAction(target); break;
    case "quark-import-open": openQuarkImportFolder(target.dataset.fid); break;
    case "quark-import-crumb": openQuarkImportCrumb(target.dataset.fid); break;
    case "quark-import-up": quarkImportUp(); break;
    case "quark-import-login": quarkImportGoLogin(); break;
    case "quark-import-submit": submitQuarkImport(); break;
    case "quark-import-done": closeModal(); break;
    case "quark-import-retry": loadQuarkImportStatus(); break;
    default: break;
  }
}
function bindChrome() {
  document.querySelectorAll("[data-range]").forEach((button) => button.addEventListener("click", () => setRange(button.dataset.range)));
  anchorInput.addEventListener("change", () => setAnchor(anchorInput.value));
  refreshBtn.addEventListener("click", handleRefresh);
  runBtn.addEventListener("click", triggerRunNow);
  const viewHandlers = { click: onViewClick, change: onViewChange, input: onViewInput, keydown: onViewKeydown };
  Object.keys(viewHandlers).forEach((type) => viewEl.addEventListener(type, viewHandlers[type]));
  viewEl.addEventListener("submit", (event) => { event.preventDefault(); if (event.target.id === "settings-form") saveSettings(); });
  drawerRoot.addEventListener("click", onDrawerClick);
  modalRoot.addEventListener("click", onModalClick);
  modalRoot.addEventListener("change", (event) => { if (event.target.closest("#quark-import-modal")) onQuarkImportChange(event); });
  modalRoot.addEventListener("input", (event) => { if (event.target.closest("#quark-import-modal")) onQuarkImportInput(event); });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (modalRoot.firstChild) closeModal(); else if (state.drawerId !== null) closeDrawer();
  });
  window.addEventListener("hashchange", renderRoute);
}
function init() {
  anchorInput.value = state.anchor; syncRangeButtons(); bindChrome(); updateSchedulerPill(); refreshHealth(); renderRoute();
  window.setInterval(() => {
    if (state.route === "overview" && !document.hidden && !state.loading.overview) loadOverview({ silent: true });
  }, 30000);
  window.setInterval(() => { if (!document.hidden) refreshHealth({ notify: false }); }, 60000);
}
init();
