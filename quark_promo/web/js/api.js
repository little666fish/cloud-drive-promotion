const JSON_HEADERS = { "Content-Type": "application/json" };

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function query(params = {}) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

async function request(path, options = {}) {
  const init = { method: options.method || "GET", cache: "no-store", headers: {} };
  if (options.body !== undefined) {
    init.headers = { ...JSON_HEADERS };
    init.body = JSON.stringify(options.body);
  }

  if (path.startsWith("/api/social/")) init.headers["X-Promo-Action"] = "social";
  let response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    throw new ApiError("无法连接本地服务，请确认后端已启动", 0);
  }

  const type = response.headers.get("content-type") || "";
  let data = null;
  if (type.includes("application/json")) {
    try {
      data = await response.json();
    } catch (error) {
      data = null;
    }
  } else {
    data = await response.text().catch(() => "");
  }

  if (!response.ok) {
    const rawDetail = data && (data.detail || data.error || data.message);
    const detail = Array.isArray(rawDetail)
      ? rawDetail.map((item) => item.msg || item.message || JSON.stringify(item)).join("；")
      : rawDetail && typeof rawDetail === "object"
        ? JSON.stringify(rawDetail)
        : rawDetail || (typeof data === "string" && data.trim()) || `请求失败（HTTP ${response.status}）`;
    throw new ApiError(String(detail), response.status);
  }

  if (data && typeof data === "object" && data.ok === false && !options.allowOkFalse) {
    throw new ApiError(
      String(data.detail || data.error || data.message || "操作失败"),
      response.status,
    );
  }
  return data;
}

const rangeQuery = (range, anchor) => query({ range, anchor });

export function health() {
  return request("/api/health");
}

export function overview(range, anchor) {
  return request(`/api/stats/overview${rangeQuery(range, anchor)}`);
}

export function trend(range, anchor) {
  return request(`/api/stats/trend${rangeQuery(range, anchor)}`);
}

export function platforms(range, anchor) {
  return request(`/api/stats/platforms${rangeQuery(range, anchor)}`);
}

export function drafts(params) {
  return request(`/api/drafts${query(params)}`);
}

export function draft(id) {
  return request(`/api/drafts/${id}`);
}

export function republish(id, channels = []) {
  return request(`/api/drafts/${id}/republish`, {
    method: "POST",
    body: { channels },
  });
}

export function runs(limit = 20) {
  return request(`/api/runs${query({ limit })}`);
}

export function run(id) {
  return request(`/api/runs/${id}`);
}

export function runNow() {
  return request("/api/run-now", { method: "POST" });
}

export function resources(q = "") {
  return request(`/api/resources${query({ q })}`);
}

export function createResource(payload) {
  return request("/api/resources", { method: "POST", body: payload });
}

export function updateResource(id, payload) {
  return request(`/api/resources/${id}`, { method: "PUT", body: payload });
}

export function deleteResource(id) {
  return request(`/api/resources/${id}`, { method: "DELETE" });
}

export function importResources(text, format = "auto") {
  return request("/api/resources/import", {
    method: "POST",
    body: { text, format },
  });
}

export function settings() {
  return request("/api/settings");
}

export function saveSettings(payload) {
  return request("/api/settings", { method: "PUT", body: { payload } });
}

export function channels() {
  return request("/api/channels");
}

export const socialHistory = id => request(`/api/social/history/${id}`);
export const socialLogin = platform => request(`/api/social/login/${platform}`, { method: "POST" });
export const socialPrepare = body => request("/api/social/prepare", { method: "POST", body });
export const socialFinish = (token, action) => request("/api/social/finish", {
  method: "POST", body: { token, action, confirm_public: action === "publish" },
});

export function quarkStatus() {
  return request("/api/quark/status");
}

export function quarkLogin() {
  return request("/api/quark/login", { method: "POST" });
}

export function quarkFiles(fid = "0") {
  return request(`/api/quark/files${query({ fid })}`);
}

export function quarkShare(payload) {
  return request("/api/quark/share", {
    method: "POST",
    body: payload,
    allowOkFalse: true,
  });
}
