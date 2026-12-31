/** Clean, easy-to-read SVG Map & Trend Charts */

const COLORS = {
  supply: "#0B7A75",
  usage: "#178CCB",
  critical: "#C94433",
  watch: "#C97A10",
  balanced: "#228056",
  ink: "#14242E",
  muted: "#70828C",
  grid: "#ECE8DF",
};

const ttEl = () => document.getElementById("chartTooltip");

export function showTooltip(html, event) {
  const tt = ttEl();
  if (!tt) return;
  tt.innerHTML = html;
  tt.hidden = false;
  moveTooltip(event);
}

export function moveTooltip(event) {
  const tt = ttEl();
  if (!tt || tt.hidden) return;
  const r = tt.getBoundingClientRect();
  let x = event.clientX + 14;
  let y = event.clientY - r.height / 2;
  if (x + r.width > window.innerWidth - 10) x = event.clientX - r.width - 14;
  if (y < 10) y = 10;
  if (y + r.height > window.innerHeight - 10) y = window.innerHeight - r.height - 10;
  tt.style.left = `${x}px`;
  tt.style.top = `${y}px`;
}

export function hideTooltip() {
  const tt = ttEl();
  if (tt) tt.hidden = true;
}

export function fmtDate(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

function statusColor(level) {
  if (level === "critical") return COLORS.critical;
  if (level === "watch") return COLORS.watch;
  return COLORS.balanced;
}

function niceBounds(vals) {
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = Math.max(10, max - min);
  const lo = Math.max(0, Math.floor((min - span * 0.25) / 10) * 10);
  const hi = Math.ceil((max + span * 0.2) / 10) * 10;
  return [lo, hi === lo ? lo + 20 : hi];
}

/** Simple, spacious Live Area Risk Map (Normal / Warning / Shortage) */
export function renderWaterMap(container, zones, onSelect, forecastDay = 0) {
  if (!container) return;
  const W = 820;
  const H = 370;
  const hub = { x: 410, y: 185 };

  // Spread nodes neatly in an airy ring around the Main Reservoir
  const positions = {
    "north-hostel": { x: 185, y: 92 },
    "civil-hospital": { x: 620, y: 92 },
    "shastri-nagar": { x: 120, y: 222 },
    "market-square": { x: 700, y: 222 },
    "green-park": { x: 255, y: 312 },
    "east-colony": { x: 565, y: 312 },
  };

  // Pick snapshot values for Today (0), +3 Days (3), or +5 Days (5)
  const snapshot = (z) => {
    if (forecastDay > 0 && Array.isArray(z.forecast_5d_series) && z.forecast_5d_series.length >= forecastDay) {
      const f = z.forecast_5d_series[forecastDay - 1];
      return {
        supply: f.projected_supply_kl,
        usage: f.projected_usage_kl,
        gap: f.projected_gap_kl,
        ratio: f.usage_ratio_pct,
        level: f.status,
      };
    }
    return {
      supply: z.latest_supply,
      usage: z.latest_usage,
      gap: z.net_balance,
      ratio: z.usage_ratio_pct,
      level: z.risk_level,
    };
  };

  const pipes = zones
    .map((z) => {
      const snap = snapshot(z);
      const pos = positions[z.zone_id] || { x: z.map_x, y: z.map_y };
      const col = statusColor(snap.level);
      const midX = (hub.x + pos.x) / 2;
      const midY = (hub.y + pos.y) / 2;
      const d = `M ${hub.x} ${hub.y} Q ${midX} ${midY - 12} ${pos.x} ${pos.y}`;
      return `
        <path d="${d}" fill="none" stroke="${col}" stroke-opacity="0.2" stroke-width="7" stroke-linecap="round"/>
        <path d="${d}" fill="none" stroke="${col}" stroke-width="2.3" stroke-dasharray="6 9" stroke-linecap="round" class="pipe-flow"/>
      `;
    })
    .join("");

  const nodes = zones
    .map((z) => {
      const snap = snapshot(z);
      const pos = positions[z.zone_id] || { x: z.map_x, y: z.map_y };
      const col = statusColor(snap.level);
      const bg = snap.level === "critical" ? "#FCEAE7" : snap.level === "watch" ? "#FDF3DF" : "#E6F4ED";
      const label = snap.gap < 0 ? `${Math.abs(snap.gap).toFixed(0)} kL short` : `${snap.gap.toFixed(0)} kL spare`;
      const stateWord = snap.level === "critical" ? "Shortage" : snap.level === "watch" ? "Warning" : "Normal";
      return `
        <g class="map-node" data-zid="${z.zone_id}" transform="translate(${pos.x}, ${pos.y})" role="button" tabindex="0">
          ${snap.level === "critical" ? `<circle class="pulse-ring" r="30" fill="${col}"/>` : ""}
          <circle r="30" fill="#FFFFFF" stroke="${col}" stroke-width="3.4"/>
          <circle r="24" fill="${bg}"/>
          <text y="2" text-anchor="middle" fill="${col}" font-size="13.5" font-weight="800">${Math.round(snap.ratio)}%</text>
          <text y="14" text-anchor="middle" fill="${col}" font-size="8.2" font-weight="700">${stateWord.toUpperCase()}</text>
          <g transform="translate(0, 42)">
            <rect x="-66" y="-13" width="132" height="36" rx="9" fill="#FFFFFF" stroke="#E5E1D8"/>
            <text y="1" text-anchor="middle" fill="${COLORS.ink}" font-size="12.5" font-weight="700">${z.name}</text>
            <text y="16" text-anchor="middle" fill="${snap.gap < 0 ? COLORS.critical : COLORS.balanced}" font-size="11" font-weight="700">${label}</text>
          </g>
        </g>
      `;
    })
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" style="background:#FAF8F3;border-radius:14px;border:1px solid #E5E1D8;" role="img" aria-label="Live area risk map">
      ${pipes}
      <g transform="translate(${hub.x}, ${hub.y})">
        <circle r="48" fill="${COLORS.supply}" fill-opacity="0.09"/>
        <circle r="38" fill="${COLORS.supply}" stroke="#FFFFFF" stroke-width="4"/>
        <path d="M 0 -14 C 0 -14 -9 -4.5 -9 2.5 C -9 7.5 -5 11.5 0 11.5 C 5 11.5 9 7.5 9 2.5 C 9 -4.5 0 -14 0 -14 Z" fill="#EAF7F5"/>
        <text y="56" text-anchor="middle" fill="${COLORS.ink}" font-size="13" font-weight="700">Main Reservoir</text>
      </g>
      ${nodes}
    </svg>
  `;

  container.querySelectorAll(".map-node").forEach((node) => {
    const z = zones.find((x) => x.zone_id === node.dataset.zid);
    if (!z) return;
    const snap = snapshot(z);
    node.addEventListener("mouseenter", (e) => {
      const statusText = snap.level === "critical" ? "Shortage" : snap.level === "watch" ? "Warning" : "Normal";
      const when = forecastDay === 0 ? "Today" : `In ${forecastDay} days (predicted)`;
      showTooltip(
        `<strong>${z.name} · ${when}</strong>
         <div class="tt-row"><span>Risk</span><span>${statusText}</span></div>
         <div class="tt-row"><span>Supplied</span><span>${snap.supply.toFixed(0)} kL</span></div>
         <div class="tt-row"><span>Used</span><span>${snap.usage.toFixed(0)} kL</span></div>`,
        e
      );
    });
    node.addEventListener("mousemove", moveTooltip);
    node.addEventListener("mouseleave", hideTooltip);
    node.addEventListener("click", () => {
      hideTooltip();
      onSelect?.(z.zone_id);
    });
  });
}

/** Simple Supply vs Usage Line Chart */
export function renderTrendChart(container, series) {
  if (!container || series.length < 2) {
    if (container) container.innerHTML = `<p class="muted" style="text-align:center;padding:30px;">Add more readings to see the trend.</p>`;
    return;
  }

  const W = 820;
  const H = 250;
  const pad = { top: 20, right: 20, bottom: 34, left: 48 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;

  const vals = series.flatMap((d) => [d.supply_kl, d.consumption_kl]);
  const [yMin, yMax] = niceBounds(vals);
  const xAt = (i) => pad.left + (i / (series.length - 1)) * innerW;
  const yAt = (v) => pad.top + innerH - ((v - yMin) / (yMax - yMin)) * innerH;

  const grid = [0, 0.5, 1]
    .map((t) => {
      const v = yMin + (yMax - yMin) * t;
      const y = yAt(v);
      return `<line x1="${pad.left}" y1="${y}" x2="${W - pad.right}" y2="${y}" stroke="${COLORS.grid}"/>
              <text x="${pad.left - 10}" y="${y + 4}" text-anchor="end" fill="${COLORS.muted}" font-size="11.5">${Math.round(v)}</text>`;
    })
    .join("");

  const supLine = series.map((d, i) => `${xAt(i).toFixed(1)},${yAt(d.supply_kl).toFixed(1)}`).join(" ");
  const useLine = series.map((d, i) => `${xAt(i).toFixed(1)},${yAt(d.consumption_kl).toFixed(1)}`).join(" ");
  const useArea = `M ${xAt(0)},${pad.top + innerH} L ${useLine} L ${xAt(series.length - 1)},${pad.top + innerH} Z`;

  const step = Math.max(1, Math.round(series.length / 6));
  const xLabels = series
    .map((d, i) =>
      i === 0 || i === series.length - 1 || i % step === 0
        ? `<text x="${xAt(i).toFixed(1)}" y="${H - 10}" text-anchor="middle" fill="${COLORS.muted}" font-size="11.5">${fmtDate(d.date)}</text>`
        : ""
    )
    .join("");

  const colW = innerW / series.length;
  const hits = series
    .map((_, i) => `<rect class="t-hit" data-i="${i}" x="${(xAt(i) - colW / 2).toFixed(1)}" y="${pad.top}" width="${colW.toFixed(1)}" height="${innerH}" fill="transparent"/>`)
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Water supply and usage over time">
      <defs>
        <linearGradient id="softBlue" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${COLORS.usage}" stop-opacity="0.16"/>
          <stop offset="100%" stop-color="${COLORS.usage}" stop-opacity="0"/>
        </linearGradient>
      </defs>
      ${grid}
      <path d="${useArea}" fill="url(#softBlue)"/>
      <polyline points="${supLine}" fill="none" stroke="${COLORS.supply}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
      <polyline points="${useLine}" fill="none" stroke="${COLORS.usage}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
      <line id="tCross" y1="${pad.top}" y2="${pad.top + innerH}" stroke="${COLORS.ink}" stroke-opacity="0.2" visibility="hidden"/>
      <circle id="tSup" r="5" fill="${COLORS.supply}" stroke="#fff" stroke-width="2" visibility="hidden"/>
      <circle id="tUse" r="5" fill="${COLORS.usage}" stroke="#fff" stroke-width="2" visibility="hidden"/>
      ${xLabels}
      ${hits}
    </svg>
  `;

  const svg = container.querySelector("svg");
  const cross = svg.querySelector("#tCross");
  const dotS = svg.querySelector("#tSup");
  const dotU = svg.querySelector("#tUse");

  svg.querySelectorAll(".t-hit").forEach((rect) => {
    rect.addEventListener("mouseenter", (e) => {
      const i = Number(rect.dataset.i);
      const d = series[i];
      const x = xAt(i);
      cross.setAttribute("x1", x);
      cross.setAttribute("x2", x);
      cross.setAttribute("visibility", "visible");
      dotS.setAttribute("cx", x);
      dotS.setAttribute("cy", yAt(d.supply_kl));
      dotS.setAttribute("visibility", "visible");
      dotU.setAttribute("cx", x);
      dotU.setAttribute("cy", yAt(d.consumption_kl));
      dotU.setAttribute("visibility", "visible");

      showTooltip(
        `<strong>${fmtDate(d.date)}</strong>
         <div class="tt-row"><span>Supplied</span><span>${d.supply_kl.toFixed(0)} kL</span></div>
         <div class="tt-row"><span>Used</span><span>${d.consumption_kl.toFixed(0)} kL</span></div>`,
        e
      );
    });
    rect.addEventListener("mousemove", moveTooltip);
    rect.addEventListener("mouseleave", () => {
      cross.setAttribute("visibility", "hidden");
      dotS.setAttribute("visibility", "hidden");
      dotU.setAttribute("visibility", "hidden");
      hideTooltip();
    });
  });
}

/** Compact Drawer Sparkline */
export function renderAreaSpark(container, readings) {
  if (!container || readings.length < 2) return;
  const W = 380;
  const H = 140;
  const pad = { top: 12, right: 10, bottom: 24, left: 36 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;

  const vals = readings.flatMap((r) => [r.supply_kl, r.consumption_kl]);
  const [yMin, yMax] = niceBounds(vals);
  const xAt = (i) => pad.left + (i / (readings.length - 1)) * innerW;
  const yAt = (v) => pad.top + innerH - ((v - yMin) / (yMax - yMin)) * innerH;

  const sup = readings.map((r, i) => `${xAt(i).toFixed(1)},${yAt(r.supply_kl).toFixed(1)}`).join(" ");
  const use = readings.map((r, i) => `${xAt(i).toFixed(1)},${yAt(r.consumption_kl).toFixed(1)}`).join(" ");

  container.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}">
      <line x1="${pad.left}" y1="${yAt(yMax)}" x2="${W - pad.right}" y2="${yAt(yMax)}" stroke="${COLORS.grid}"/>
      <line x1="${pad.left}" y1="${yAt(yMin)}" x2="${W - pad.right}" y2="${yAt(yMin)}" stroke="${COLORS.grid}"/>
      <text x="${pad.left - 6}" y="${yAt(yMax) + 4}" text-anchor="end" fill="${COLORS.muted}" font-size="10">${Math.round(yMax)}</text>
      <text x="${pad.left - 6}" y="${yAt(yMin) + 4}" text-anchor="end" fill="${COLORS.muted}" font-size="10">${Math.round(yMin)}</text>
      <polyline points="${sup}" fill="none" stroke="${COLORS.supply}" stroke-width="2.4" stroke-linecap="round"/>
      <polyline points="${use}" fill="none" stroke="${COLORS.usage}" stroke-width="2.4" stroke-linecap="round"/>
      <text x="${pad.left}" y="${H - 6}" fill="${COLORS.muted}" font-size="10">${fmtDate(readings[0].date)}</text>
      <text x="${W - pad.right}" y="${H - 6}" text-anchor="end" fill="${COLORS.muted}" font-size="10">${fmtDate(readings[readings.length - 1].date)}</text>
    </svg>
  `;
}
