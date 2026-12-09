const COLORS = ["#3b82f6", "#22c55e", "#f59e0b", "#a855f7", "#06b6d4", "#ec4899", "#eab308", "#64748b"];

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => {
    switch (char) {
      case "&": return "&amp;";
      case "<": return "&lt;";
      case ">": return "&gt;";
      case '"': return "&quot;";
      default: return "&#39;";
    }
  });
}

function number(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function emptyChart(text) {
  const node = document.createElement("div");
  node.className = "chart-empty";
  node.textContent = text;
  return node;
}

function niceStep(raw) {
  const safe = Math.max(raw, 1);
  const exponent = Math.pow(10, Math.floor(Math.log10(safe)));
  const fraction = safe / exponent;
  const nice = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 2.5 ? 2.5 : fraction <= 5 ? 5 : 10;
  return nice * exponent;
}

function legendItem(colorClass, label) {
  return `<span><i class="legend-dot ${colorClass}"></i>${esc(label)}</span>`;
}

export function trendChart(buckets) {
  const wrap = document.createElement("div");
  wrap.className = "trend-chart";

  const data = (Array.isArray(buckets) ? buckets : []).map((bucket) => ({
    label: bucket.label ?? bucket.bucket ?? "",
    generated: number(bucket.generated),
    published: number(bucket.published),
    failed: number(bucket.failed),
  }));
  if (!data.length) return emptyChart("所选时间范围内暂无趋势数据");

  const width = 760;
  const height = 260;
  const pad = { left: 38, right: 26, top: 16, bottom: 30 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const count = data.length;

  const maxValue = Math.max(1, ...data.flatMap((d) => [d.generated, d.published, d.failed]));
  const step = Math.max(1, Math.ceil(niceStep(maxValue / 4)));
  const yMax = step * 4;

  const x = (index) => pad.left + (count === 1 ? innerW / 2 : (index / (count - 1)) * innerW);
  const y = (value) => pad.top + innerH - (Math.min(value, yMax) / yMax) * innerH;

  // 分钟级/小时级计数用阶梯线，避免「最后一小时才出现数据」被画成一条斜线。
  const linePath = (key) => {
    let path = "";
    data.forEach((item, i) => {
      const px = x(i).toFixed(1);
      const py = y(item[key]).toFixed(1);
      if (i === 0) {
        path += `M${px},${py}`;
      } else {
        path += ` L${px},${y(data[i - 1][key]).toFixed(1)} L${px},${py}`;
      }
    });
    return path;
  };

  const gridLines = [];
  for (let tick = 0; tick <= 4; tick += 1) {
    const value = step * tick;
    const ty = y(value);
    gridLines.push(
      `<line class="chart-grid" x1="${pad.left}" y1="${ty.toFixed(1)}" x2="${(pad.left + innerW).toFixed(1)}" y2="${ty.toFixed(1)}"/>`,
      `<text class="chart-axis" x="${pad.left - 8}" y="${(ty + 3.5).toFixed(1)}" text-anchor="end">${value}</text>`,
    );
  }

  const labelEvery = Math.max(1, Math.ceil(count / 8));
  const xLabels = [];
  data.forEach((d, i) => {
    if (i % labelEvery !== 0 && i !== count - 1) return;
    if (i === count - 1 && count > 1 && (count - 1) % labelEvery !== 0) {
      const previous = Math.floor((count - 1) / labelEvery) * labelEvery;
      if (count - 1 - previous < labelEvery / 2) return;
    }
    xLabels.push(
      `<text class="chart-axis" x="${x(i).toFixed(1)}" y="${(pad.top + innerH + 20).toFixed(1)}" text-anchor="middle">${esc(d.label)}</text>`,
    );
  });

  const points = [];
  data.forEach((d, i) => {
    const title = `${esc(d.label)} · 生成 ${d.generated} / 成功 ${d.published} / 失败 ${d.failed}`;
    for (const key of ["generated", "published", "failed"]) {
      const cls = key === "generated" ? "gen" : key === "published" ? "ok" : "fail";
      points.push(
        `<circle class="chart-point ${cls}" cx="${x(i).toFixed(1)}" cy="${y(d[key]).toFixed(1)}" r="2.6"><title>${title}</title></circle>`,
      );
    }
  });

  const area = `${linePath("generated")} L${x(count - 1).toFixed(1)},${y(0).toFixed(1)} L${x(0).toFixed(1)},${y(0).toFixed(1)} Z`;

  wrap.innerHTML = `
    <div class="chart-legend">
      ${legendItem("gen", "AI 生成")}
      ${legendItem("ok", "发布成功")}
      ${legendItem("fail", "发布失败")}
    </div>
    <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="生成、成功、失败趋势折线图">
      <defs>
        <linearGradient id="trend-area" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#3b82f6" stop-opacity="0.22"/>
          <stop offset="100%" stop-color="#3b82f6" stop-opacity="0"/>
        </linearGradient>
      </defs>
      ${gridLines.join("")}
      ${xLabels.join("")}
      <path d="${area}" fill="url(#trend-area)" stroke="none"/>
      <path class="chart-line fail" d="${linePath("failed")}"/>
      <path class="chart-line ok" d="${linePath("published")}"/>
      <path class="chart-line gen" d="${linePath("generated")}"/>
      ${points.join("")}
    </svg>`;
  return wrap;
}

export function donutChart(items) {
  const wrap = document.createElement("div");
  wrap.className = "donut-layout";

  const data = (Array.isArray(items) ? items : []).map((item) => {
    const published = number(item.published);
    const failed = number(item.failed);
    const manual = number(item.manual);
    return {
      key: String(item.key ?? ""),
      label: item.label ?? item.key ?? "",
      generated: number(item.generated),
      published,
      failed,
      manual,
      total: number(item.total) || published + failed + manual,
    };
  }).filter((item) => item.total > 0);

  const attempts = data.reduce((sum, item) => sum + item.total, 0);
  if (!attempts) return emptyChart("所选范围内还没有发布记录");

  const radius = 70;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;
  const segments = data.map((item, index) => {
    const ratio = item.total / attempts;
    const length = circumference * ratio;
    const drawn = data.length > 1 ? Math.max(length - 2.5, 0.5) : circumference;
    const color = COLORS[index % COLORS.length];
    const title = `${item.label}：成功 ${item.published} / 失败 ${item.failed} / 手动 ${item.manual}`;
    const segment = `<circle class="donut-seg" cx="100" cy="100" r="${radius}" stroke="${color}"
      stroke-dasharray="${drawn.toFixed(2)} ${(circumference - drawn).toFixed(2)}"
      stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 100 100)"><title>${esc(title)}</title></circle>`;
    offset += length;
    return segment;
  });

  const legend = data.map((item, index) => {
    const color = COLORS[index % COLORS.length];
    const pct = (value) => (item.total > 0 ? ((value / item.total) * 100).toFixed(2) : 0);
    return `
      <li>
        <i class="legend-dot" style="background:${color}"></i>
        <div class="donut-legend-main">
          <div class="donut-legend-top"><span>${esc(item.label)}</span><b>${item.total}</b></div>
          <div class="donut-legend-sub">成功 ${item.published} · 失败 ${item.failed} · 手动 ${item.manual}</div>
          <div class="legend-bar">
            <span class="seg-ok" style="width:${pct(item.published)}%"></span>
            <span class="seg-fail" style="width:${pct(item.failed)}%"></span>
            <span class="seg-manual" style="width:${pct(item.manual)}%"></span>
          </div>
        </div>
      </li>`;
  });

  wrap.innerHTML = `
    <svg class="donut-svg" viewBox="0 0 200 200" role="img" aria-label="平台发布分布环形图">
      <circle class="donut-ring-bg" cx="100" cy="100" r="${radius}"/>
      ${segments.join("")}
      <text class="donut-total" x="100" y="97">${attempts}</text>
      <text class="donut-sub" x="100" y="116">次发布</text>
    </svg>
    <ul class="donut-legend">${legend.join("")}</ul>`;
  return wrap;
}
