/** AquaFlow — Simple & Friendly Water Planner */

import { api } from "./api.js";
import { fmtDate, hideTooltip, renderAreaSpark, renderTrendChart, renderWaterMap } from "./charts.js";
import { loadGoogleMaps, onMapsAuthFailure, renderGoogleRiskMap } from "./maps.js";

const state = {
  view: "dashboard",
  days: 14,
  mapForecastDay: 0,
  mapsApiKey: "",
  useGoogleMap: false,
  preset: "normal",
  demandMult: 1.0,
  supplyMult: 1.0,
  dashboard: null,
  plan: null,
  dataHealth: null,
  csvPreview: null,
  csvName: "",
  recordsFilter: "",
  aquaHistory: [],
};

const mainEl = () => document.getElementById("mainContent");

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function toast(msg, kind = "ok") {
  const stack = document.getElementById("toastStack");
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = msg;
  stack.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

function statusBadge(level) {
  if (level === "critical") return `<span class="badge badge-critical">Needs Water</span>`;
  if (level === "watch") return `<span class="badge badge-watch">Watch</span>`;
  return `<span class="badge badge-balanced">Good</span>`;
}

function updateNav() {
  document.querySelectorAll(".nav-tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === state.view);
  });
  const badge = document.getElementById("navAlertBadge");
  const open = state.dashboard?.alerts?.filter((a) => a.status !== "resolved").length || 0;
  badge.textContent = String(open);
  badge.hidden = open === 0;
}

async function refresh() {
  const data = await api.getDashboard({
    days: state.days,
    demandMult: state.preset === "normal" ? 1 : state.demandMult,
    supplyMult: state.preset === "normal" ? 1 : state.supplyMult,
  });
  state.dashboard = data;

  const qZone = document.getElementById("qZone");
  if (qZone && qZone.options.length !== data.zones.length) {
    qZone.innerHTML = data.zones.map((z) => `<option value="${esc(z.zone_id)}">${esc(z.name)}</option>`).join("");
  }
  updateNav();
}

function go(view) {
  state.view = view;
  window.location.hash = view;
  updateNav();
  render();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

async function render() {
  hideTooltip();
  if (!state.dashboard) return;
  const el = mainEl();
  if (state.view === "dashboard") renderDashboard(el);
  else if (state.view === "plan") await renderPlan(el);
  else if (state.view === "data") await renderData(el);
}

/* =========================================================================
   1. DASHBOARD — Understand everything in 3 seconds
   ========================================================================= */
function renderDashboard(el) {
  const d = state.dashboard;
  const k = d.kpis;
  const needZones = d.zones.filter((z) => z.risk_level === "critical");

  let heroTitle = "All areas have enough water today.";
  let heroDesc = "Supply is comfortably covering daily demand across all monitored areas.";
  if (needZones.length > 0) {
    const names = needZones.map((z) => z.name).join(" and ");
    heroTitle = `${needZones.length} ${needZones.length === 1 ? "area needs" : "areas need"} extra water today.`;
    heroDesc = `${names} ${needZones.length === 1 ? "is" : "are"} running short or very close to daily supply.`;
  }

  el.innerHTML = `
    <section class="hero-banner ${needZones.length ? "has-risk" : ""}">
      <div>
        <h1 class="hero-title">${esc(heroTitle)}</h1>
        <p class="hero-desc">${esc(heroDesc)}</p>
      </div>
      <button class="btn btn-white" id="heroPlanBtn">Plan Supply →</button>
    </section>

    <section class="stats-row">
      <div class="stat-card">
        <div class="stat-label">Water Available Today</div>
        <div class="stat-value">${Math.round(k.total_supply_kl)}<span>kL</span></div>
        <div class="stat-note">Sent from main reservoir</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Water Used Today</div>
        <div class="stat-value">${Math.round(k.total_usage_kl)}<span>kL</span></div>
        <div class="stat-note">${k.net_balance_kl >= 0 ? `<span class="text-green">${Math.round(k.net_balance_kl)} kL spare overall</span>` : `<span class="text-red">${Math.abs(Math.round(k.net_balance_kl))} kL short overall</span>`}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Areas Needing Help</div>
        <div class="stat-value ${k.critical_count > 0 ? "text-red" : "text-green"}">${k.critical_count}<span>of ${d.zones.length}</span></div>
        <div class="stat-note">${k.watch_count > 0 ? `${k.watch_count} more to watch closely` : "Everything else looks healthy"}</div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <div>
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
            <h2 class="card-title">Live Area Risk Map</h2>
            <span class="live-pill"><span class="live-dot"></span>Live</span>
          </div>
          <p class="card-sub">Switch between today and predicted risk in 3 or 5 days.</p>
        </div>
        <div style="display:flex;align-items:center;gap:14px;flex-wrap:wrap;">
          <div class="segmented">
            <button class="seg-btn ${state.mapForecastDay === 0 ? "active" : ""}" data-mday="0">Today</button>
            <button class="seg-btn ${state.mapForecastDay === 3 ? "active" : ""}" data-mday="3">+3 Days</button>
            <button class="seg-btn ${state.mapForecastDay === 5 ? "active" : ""}" data-mday="5">+5 Days</button>
          </div>
          <div class="legend">
            <span class="legend-item"><span class="dot" style="background:#228056;"></span>Normal</span>
            <span class="legend-item"><span class="dot" style="background:#C97A10;"></span>Warning</span>
            <span class="legend-item"><span class="dot" style="background:#C94433;"></span>Shortage</span>
          </div>
        </div>
      </div>
      <div class="card-body">
        <div class="map-stage" id="waterMap"></div>
        <div class="map-status-note">
          <span id="mapModeNote">${state.useGoogleMap ? "Google Maps Live — click any pin for details or to ask Aqua." : "Interactive risk map — click any area for details."}</span>
          <span>Shortage zones highlighted in red</span>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <div>
          <h2 class="card-title">Smart Shortage Prediction</h2>
          <p class="card-sub">Forecasts areas that may run short over the next 5 days from past daily readings and trends.</p>
        </div>
        <button class="btn btn-soft btn-sm" id="askPredBtn">Ask Aqua Why →</button>
      </div>
      <div class="card-body">
        <div class="pred-list">
          ${d.zones
            .slice(0, 3)
            .map((z) => {
              const cls = z.days_until_shortage === 0 || z.predicted_status_5d === "critical" ? "critical" : z.predicted_status_5d === "watch" || z.risk_level === "watch" ? "watch" : "";
              const eta =
                z.days_until_shortage === 0
                  ? "Short right now"
                  : z.days_until_shortage !== null
                    ? `Shortage in ~${z.days_until_shortage} day${z.days_until_shortage > 1 ? "s" : ""}`
                    : z.predicted_status_5d === "watch"
                      ? "Tight in 5 days"
                      : "Safe for 5+ days";
              const etaCls = cls === "critical" ? "text-red" : cls === "watch" ? "text-amber" : "text-green";
              const trendTxt = z.trend_pct > 2 ? `↑ ${z.trend_pct.toFixed(0)}% rising` : z.trend_pct < -2 ? `↓ ${Math.abs(z.trend_pct).toFixed(0)}% easing` : "→ Steady";
              return `
                <div class="pred-card ${cls}">
                  <div class="pred-top">
                    <span class="pred-name">${esc(z.name)}</span>
                    <span class="pred-eta ${etaCls}">${eta}</span>
                  </div>
                  <div class="pred-meta">
                    5-day forecast: <strong>${Math.round(z.forecast_5d_usage)} kL/day</strong> vs ${Math.round(z.latest_supply)} kL supplied
                  </div>
                  <div class="pred-meta">Recent trend: <strong>${trendTxt}</strong></div>
                </div>
              `;
            })
            .join("")}
        </div>
      </div>
    </section>

    <div class="section-head">
      <h2 class="section-title">All Areas Today</h2>
      <span class="muted" style="font-size:13.5px;">Updated ${esc(fmtDate(d.reference_date))}</span>
    </div>

    <section class="area-grid">
      ${d.zones
        .map((z) => {
          const pct = Math.min(100, Math.round(z.usage_ratio_pct));
          const color = z.risk_level === "critical" ? "#C94433" : z.risk_level === "watch" ? "#C97A10" : "#228056";
          const summaryText =
            z.net_balance < 0
              ? `<span class="text-red">${Math.abs(z.net_balance).toFixed(1)} kL short today</span>`
              : `<span class="text-green">${z.net_balance.toFixed(1)} kL spare today</span>`;
          return `
            <article class="area-card status-${esc(z.risk_level)}" data-open-area="${esc(z.zone_id)}">
              <div class="area-top">
                <div>
                  <h3 class="area-name">${esc(z.name)}${z.priority === "essential" ? `<span class="star-tag">Priority</span>` : ""}</h3>
                  <div class="area-type">${esc(z.category)}</div>
                </div>
                ${statusBadge(z.risk_level)}
              </div>
              <div class="area-bar-wrap">
                <div class="area-bar-bg">
                  <div class="area-bar-fill" style="width:${pct}%;background:${color};"></div>
                </div>
                <div class="area-bar-nums">
                  <span>Used: <strong>${Math.round(z.latest_usage)} kL</strong></span>
                  <span>Gets: <strong>${Math.round(z.latest_supply)} kL</strong></span>
                </div>
              </div>
              <div class="area-summary">${summaryText}</div>
            </article>
          `;
        })
        .join("")}
    </section>

    <section class="card">
      <div class="card-head">
        <div>
          <h2 class="card-title">Supply vs Usage Trend</h2>
          <p class="card-sub">Compare water sent out with total water used each day.</p>
        </div>
        <div class="segmented">
          ${[7, 14, 21].map((n) => `<button class="seg-btn ${state.days === n ? "active" : ""}" data-days="${n}">${n} Days</button>`).join("")}
        </div>
      </div>
      <div class="card-body">
        <div class="svg-wrap" id="trendChart"></div>
        <div class="legend" style="margin-top:8px;">
          <span class="legend-item"><span class="dot" style="background:#0B7A75;"></span>Water Supplied</span>
          <span class="legend-item"><span class="dot" style="background:#178CCB;"></span>Water Used</span>
        </div>
      </div>
    </section>
  `;

  document.getElementById("heroPlanBtn")?.addEventListener("click", () => go("plan"));
  document.getElementById("askPredBtn")?.addEventListener("click", () => openAquaWithQuestion("Which areas may face a shortage in the next 5 days and why?"));
  el.querySelectorAll("[data-mday]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.mapForecastDay = Number(btn.dataset.mday);
      renderDashboard(el);
    })
  );
  el.querySelectorAll("[data-open-area]").forEach((card) =>
    card.addEventListener("click", () => openAreaDrawer(card.dataset.openArea))
  );
  el.querySelectorAll("[data-days]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      state.days = Number(btn.dataset.days);
      await refresh();
      renderDashboard(el);
    })
  );

  drawDashboardMap();
  renderTrendChart(document.getElementById("trendChart"), d.daily_series);
}

function drawDashboardMap() {
  const mapEl = document.getElementById("waterMap");
  const modeNote = document.getElementById("mapModeNote");
  const d = state.dashboard;
  if (!mapEl || !d) return;

  if (state.useGoogleMap && window.google?.maps?.Map) {
    renderGoogleRiskMap(mapEl, d.zones, openAreaDrawer, openAquaWithQuestion, state.mapForecastDay);
    if (modeNote) modeNote.textContent = "Google Maps Live — click any pin for details or to ask Aqua.";
  } else {
    mapEl.classList.remove("is-google");
    mapEl.classList.add("is-svg");
    renderWaterMap(mapEl, d.zones, openAreaDrawer, state.mapForecastDay);
    if (modeNote) modeNote.textContent = "Interactive risk map (fallback) — click any area for details.";
  }
}

/* =========================================================================
   2. PLAN SUPPLY — Suggest & adjust distribution in 2 clicks
   ========================================================================= */
async function loadPlan() {
  const res = await api.previewAllocation({
    demand_mult: state.demandMult,
    supply_mult: state.supplyMult,
    protect_essential: true,
  });
  state.plan = res.plan;
}

function recalcPlan() {
  let before = 0;
  let after = 0;
  for (const item of state.plan.items) {
    before += Math.max(0, item.current_usage_kl - item.current_supply_kl);
    after += Math.max(0, item.current_usage_kl - item.suggested_supply_kl);
    item.delta_kl = Number((item.suggested_supply_kl - item.current_supply_kl).toFixed(1));
    item.action = item.delta_kl >= 3 ? "Add Water" : item.delta_kl <= -3 ? "Reduce" : "Keep";
  }
  state.plan.before_deficit_kl = Number(before.toFixed(1));
  state.plan.after_deficit_kl = Number(after.toFixed(1));
  state.plan.gap_closed_kl = Number(Math.max(0, before - after).toFixed(1));
}

async function renderPlan(el) {
  if (!state.plan) await loadPlan();
  recalcPlan();
  const plan = state.plan;
  const alerts = state.dashboard.alerts;

  el.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap;">
      <div>
        <h1 class="section-title" style="font-family:var(--serif);font-size:30px;margin:0 0 4px;">Smart Allocation Recommendation</h1>
        <p class="card-sub" style="margin:0;font-size:15px;">Recommended water per area based on daily demand and priority. Change any priority or number below.</p>
      </div>
      <div class="segmented">
        <button class="seg-btn ${state.preset === "normal" ? "active" : ""}" data-preset="normal">Normal Day</button>
        <button class="seg-btn ${state.preset === "hot" ? "active" : ""}" data-preset="hot">Hot Day (+15%)</button>
        <button class="seg-btn ${state.preset === "low" ? "active" : ""}" data-preset="low">Low Supply (−12%)</button>
      </div>
    </div>

    <section class="card">
      <div class="table-wrap">
        <table class="clean-table">
          <thead>
            <tr>
              <th>Area</th>
              <th>Priority</th>
              <th class="text-right">Used Today</th>
              <th class="text-right">Currently Gets</th>
              <th class="text-right">Recommended (kL)</th>
              <th class="text-right">Change</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            ${plan.items
              .map(
                (item, i) => `
                  <tr>
                    <td><strong>${esc(item.name)}</strong></td>
                    <td>
                      <select class="prio-select" data-prio-zid="${esc(item.zone_id)}" aria-label="Priority for ${esc(item.name)}">
                        <option value="essential" ${item.priority === "essential" ? "selected" : ""}>Priority</option>
                        <option value="high" ${item.priority === "high" ? "selected" : ""}>High</option>
                        <option value="standard" ${item.priority === "standard" ? "selected" : ""}>Standard</option>
                        <option value="low" ${item.priority === "low" ? "selected" : ""}>Low</option>
                      </select>
                    </td>
                    <td class="text-right">${Math.round(item.current_usage_kl)} kL</td>
                    <td class="text-right">${Math.round(item.current_supply_kl)} kL</td>
                    <td class="text-right">
                      <input type="number" step="1" min="0" class="alloc-input" data-idx="${i}" value="${item.suggested_supply_kl.toFixed(0)}"/>
                    </td>
                    <td class="text-right ${item.delta_kl >= 3 ? "text-teal" : item.delta_kl <= -3 ? "text-amber" : "muted"}">
                      ${item.delta_kl >= 0 ? "+" : ""}${Math.round(item.delta_kl)} kL
                    </td>
                    <td>
                      <span class="badge ${item.action === "Add Water" ? "badge-info" : item.action === "Reduce" ? "badge-watch" : "badge-neutral"}">${item.action}</span>
                    </td>
                  </tr>
                `
              )
              .join("")}
          </tbody>
        </table>
      </div>

      <div class="save-bar">
        <div class="save-bar-text">
          Shortage drops from <span class="text-red">${plan.before_deficit_kl.toFixed(1)} kL</span>
          to <span class="${plan.after_deficit_kl > 0 ? "text-amber" : "text-green"}">${plan.after_deficit_kl.toFixed(1)} kL</span>.
        </div>
        <div class="save-bar-actions">
          <input type="text" id="planNote" class="note-inline" placeholder="Optional note…" />
          <button class="btn btn-soft" id="autoRecBtn">Auto-Recommend</button>
          <button class="btn btn-primary" id="savePlanBtn">Save Plan</button>
        </div>
      </div>
    </section>

    <div class="section-head">
      <h2 class="section-title">Alerts to Review</h2>
    </div>

    <section class="alert-list">
      ${alerts
        .map(
          (a) => `
            <div class="alert-row ${a.status === "resolved" ? "done" : a.severity === "watch" ? "watch" : ""}">
              <div>
                <div class="alert-row-title">${esc(a.zone_name)} — ${esc(a.title)}</div>
                <p class="alert-row-msg">${esc(a.message)}</p>
              </div>
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                <button class="btn btn-ghost btn-sm" data-explain="${esc(a.zone_name)}: ${esc(a.title)}">Explain</button>
                ${
                  a.status !== "resolved"
                    ? `<button class="btn btn-soft btn-sm" data-resolve="${a.id}">Mark Done</button>`
                    : `<span class="badge badge-balanced">Done</span>`
                }
              </div>
            </div>
          `
        )
        .join("")}
    </section>
  `;

  el.querySelectorAll("[data-preset]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      state.preset = btn.dataset.preset;
      state.demandMult = state.preset === "hot" ? 1.15 : 1.0;
      state.supplyMult = state.preset === "low" ? 0.88 : 1.0;
      await refresh();
      await loadPlan();
      renderPlan(el);
    })
  );

  el.querySelectorAll("[data-idx]").forEach((inp) =>
    inp.addEventListener("change", () => {
      state.plan.items[Number(inp.dataset.idx)].suggested_supply_kl = Math.max(0, Number(inp.value) || 0);
      renderPlan(el);
    })
  );

  el.querySelectorAll("[data-prio-zid]").forEach((sel) =>
    sel.addEventListener("change", async () => {
      const zid = sel.dataset.prioZid;
      const z = state.dashboard.zones.find((x) => x.zone_id === zid);
      await api.updateZone(zid, { priority: sel.value, notes: z?.notes || "" });
      await refresh();
      await loadPlan();
      renderPlan(el);
      toast("Priority updated — recommendation recalculated.");
    })
  );

  document.getElementById("autoRecBtn")?.addEventListener("click", async () => {
    await loadPlan();
    renderPlan(el);
    toast("Smart recommendation updated.");
  });

  el.querySelectorAll("[data-explain]").forEach((btn) =>
    btn.addEventListener("click", () => {
      openAquaWithQuestion(`Explain this shortage alert and suggest water-saving tips: ${btn.dataset.explain}`);
    })
  );

  document.getElementById("savePlanBtn")?.addEventListener("click", async () => {
    const note = document.getElementById("planNote").value.trim();
    await api.approveAllocation({
      reviewer: "Staff",
      plan_date: state.dashboard.reference_date,
      total_pool_kl: state.plan.total_available_kl,
      gap_closed_kl: state.plan.gap_closed_kl,
      protect_essential: true,
      notes: note,
      allocations: state.plan.items,
    });
    toast("Supply plan saved.");
    await refresh();
    renderPlan(el);
  });

  el.querySelectorAll("[data-resolve]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      await api.updateAlert(Number(btn.dataset.resolve), { status: "resolved", field_note: "Checked and resolved." });
      toast("Alert marked done.");
      await refresh();
      renderPlan(el);
    })
  );
}

/* =========================================================================
   3. ADD DATA — Enter readings or upload CSV easily
   ========================================================================= */
function parseCsv(text) {
  const lines = text.split(/\r?\n/).filter((l) => l.trim());
  if (lines.length < 2) return [];
  const headers = lines[0].split(",").map((h) => h.trim().toLowerCase());
  return lines.slice(1).map((line) => {
    const cols = line.split(",").map((c) => c.trim().replace(/^"|"$/g, ""));
    const obj = {};
    headers.forEach((h, i) => (obj[h] = cols[i] ?? ""));
    return obj;
  });
}

async function renderData(el) {
  const [recRes, health] = await Promise.all([
    api.getReadings({ zoneId: state.recordsFilter }),
    api.getDataHealth(21),
  ]);
  state.dataHealth = health;
  const zones = state.dashboard.zones;

  el.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap;">
      <div>
        <h1 class="section-title" style="font-family:var(--serif);font-size:30px;margin:0 0 4px;">Add Water Data</h1>
        <p class="card-sub" style="margin:0;font-size:15px;">Type in a daily reading or upload a spreadsheet. Unusual numbers are flagged automatically.</p>
      </div>
      <a class="btn btn-ghost btn-sm" href="/api/readings/export" download="aquaflow_records.csv">Download CSV</a>
    </div>

    <div class="grid-2">
      <section class="card card-body" style="padding-top:22px;">
        <h2 class="card-title" style="margin-bottom:14px;">Enter One Reading</h2>
        <form id="addForm" novalidate>
          <div class="form-grid-2">
            <div class="field">
              <label for="fDate">Date</label>
              <input type="date" id="fDate" value="${esc(state.dashboard.reference_date)}" required />
            </div>
            <div class="field">
              <label for="fZone">Area</label>
              <select id="fZone">
                ${zones.map((z) => `<option value="${esc(z.zone_id)}">${esc(z.name)}</option>`).join("")}
              </select>
            </div>
          </div>
          <div class="form-grid-2">
            <div class="field">
              <label for="fSup">Water Supplied (kL)</label>
              <input type="number" step="0.1" id="fSup" placeholder="e.g. 102" required />
            </div>
            <div class="field">
              <label for="fUse">Water Used (kL)</label>
              <input type="number" step="0.1" id="fUse" placeholder="e.g. 95" required />
            </div>
          </div>
          <div class="field">
            <label for="fNote">Note <span class="muted">(optional)</span></label>
            <input type="text" id="fNote" placeholder="e.g. Pump serviced today" />
          </div>
          <div id="addMsg" class="msg-box" hidden></div>
          <button type="submit" class="btn btn-primary" style="width:100%;">Save Reading</button>
        </form>
      </section>

      <section class="card card-body" style="padding-top:22px;display:flex;flex-direction:column;">
        <h2 class="card-title" style="margin-bottom:6px;">Upload a CSV File</h2>
        <p class="card-sub" style="margin-bottom:14px;">Format: <code>date, zone_id, supply_kl, consumption_kl</code></p>
        <div class="dropzone" id="dropzone">
          <input type="file" id="csvInput" accept=".csv,text/csv" hidden />
          <div style="font-size:15px;font-weight:700;margin-bottom:4px;">Click to choose a CSV file</div>
          <div class="muted" style="font-size:13px;">or drag and drop it here</div>
        </div>
        <div style="margin-top:12px;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <a class="footer-link" href="/api/sample-csv" download="sample_water_data.csv">Download sample CSV</a>
          ${state.csvPreview ? `<button class="btn btn-primary btn-sm" id="importBtn">Import ${state.csvPreview.valid_count} Valid Rows</button>` : ""}
        </div>
        ${
          state.csvPreview
            ? `<div class="msg-box ${state.csvPreview.error_count ? "msg-warn" : "msg-ok"}" style="margin-top:12px;margin-bottom:0;">
                 <strong>${esc(state.csvName)}:</strong> ${state.csvPreview.valid_count} valid,
                 ${state.csvPreview.warning_count} flagged, ${state.csvPreview.error_count} skipped.
               </div>`
            : ""
        }
      </section>
    </div>

    <details class="quality-strip">
      <summary>
        Data Check: ${health.total_recorded} of ${health.total_expected} readings logged
        (${health.total_missing} missing · ${health.total_flagged} unusual)
      </summary>
      <ul class="quality-list">
        ${health.flagged_records.map((r) => `<li><strong>${esc(fmtDate(r.date))} · ${esc(r.zone_name)}:</strong> Unusual reading (${r.consumption_kl} kL used vs ${r.supply_kl} kL supplied).</li>`).join("")}
        ${health.missing_entries.map((m) => `<li><strong>${esc(fmtDate(m.date))} · ${esc(m.zone_name)}:</strong> Missing daily reading.</li>`).join("")}
      </ul>
    </details>

    <section class="card">
      <div class="card-head">
        <h2 class="card-title">Recent Readings</h2>
        <select id="recFilter" class="note-inline" style="min-width:160px;padding:6px 10px;">
          <option value="">All Areas</option>
          ${zones.map((z) => `<option value="${esc(z.zone_id)}" ${state.recordsFilter === z.zone_id ? "selected" : ""}>${esc(z.name)}</option>`).join("")}
        </select>
      </div>
      <div class="table-wrap" style="max-height:380px;overflow-y:auto;">
        <table class="clean-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Area</th>
              <th class="text-right">Supplied</th>
              <th class="text-right">Used</th>
              <th>Note</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            ${recRes.readings
              .slice(0, 35)
              .map(
                (r) => `
                  <tr>
                    <td>${esc(fmtDate(r.date))}</td>
                    <td><strong>${esc(r.zone_name)}</strong></td>
                    <td class="text-right">${Number(r.supply_kl).toFixed(1)} kL</td>
                    <td class="text-right ${r.consumption_kl > r.supply_kl ? "text-red" : ""}">${Number(r.consumption_kl).toFixed(1)} kL</td>
                    <td class="muted">${esc(r.note || "—")}</td>
                    <td class="text-right"><button class="footer-link" data-del="${r.id}">Delete</button></td>
                  </tr>
                `
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </section>
  `;

  document.getElementById("addForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const box = document.getElementById("addMsg");
    try {
      const out = await api.saveReading({
        date: document.getElementById("fDate").value,
        zone_id: document.getElementById("fZone").value,
        supply_kl: document.getElementById("fSup").value,
        consumption_kl: document.getElementById("fUse").value,
        operator: "Staff",
        note: document.getElementById("fNote").value,
      });
      state.plan = null;
      toast(out.alert_raised ? `Saved! Alert raised for ${out.alert_raised.zone}.` : "Reading saved.", out.alert_raised ? "warn" : "ok");
      await refresh();
      renderData(el);
    } catch (err) {
      box.hidden = false;
      box.className = "msg-box msg-err";
      box.textContent = err.details?.errors?.join(" ") || err.message;
    }
  });

  const dz = document.getElementById("dropzone");
  const inp = document.getElementById("csvInput");
  const handleCsv = async (file) => {
    if (!file) return;
    const rows = parseCsv(await file.text());
    if (!rows.length) return toast("No rows found in CSV.", "err");
    state.csvName = file.name;
    state.csvPreview = await api.validateReadings(rows);
    renderData(el);
  };
  dz?.addEventListener("click", () => inp.click());
  dz?.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
  dz?.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz?.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("dragover"); handleCsv(e.dataTransfer.files[0]); });
  inp?.addEventListener("change", (e) => handleCsv(e.target.files[0]));

  document.getElementById("importBtn")?.addEventListener("click", async () => {
    const out = await api.importReadings(state.csvName, state.csvPreview.results.map((r) => r.raw));
    state.csvPreview = null;
    state.plan = null;
    toast(`Imported ${out.accepted} readings.`);
    await refresh();
    renderData(el);
  });

  document.getElementById("recFilter")?.addEventListener("change", (e) => {
    state.recordsFilter = e.target.value;
    renderData(el);
  });

  el.querySelectorAll("[data-del]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      await api.deleteReading(Number(btn.dataset.del));
      state.plan = null;
      toast("Reading deleted.");
      await refresh();
      renderData(el);
    })
  );
}

/* =========================================================================
   SIMPLE AREA DRAWER
   ========================================================================= */
async function openAreaDrawer(zoneId) {
  const drawer = document.getElementById("zoneDrawer");
  const backdrop = document.getElementById("drawerBackdrop");
  const body = document.getElementById("drawerBody");
  drawer.hidden = false;
  backdrop.hidden = false;
  document.getElementById("drawerTitle").textContent = "Loading…";
  body.innerHTML = `<div class="loading-state" style="min-height:140px;"><div class="spinner"></div></div>`;

  const res = await api.getZoneDetail(zoneId, 21);
  const z = res.zone;
  document.getElementById("drawerCategory").textContent = z.category;
  document.getElementById("drawerTitle").textContent = z.name;

  body.innerHTML = `
    <div style="display:flex;align-items:center;gap:8px;">
      ${statusBadge(z.risk_level)}
      ${z.priority === "essential" ? `<span class="star-tag" style="margin:0;">Priority Area</span>` : ""}
    </div>

    <div class="stats-row" style="grid-template-columns:1fr 1fr;gap:12px;">
      <div class="stat-card" style="padding:14px 16px;">
        <div class="stat-label">Gets Today</div>
        <div class="stat-value" style="font-size:24px;">${Math.round(z.latest_supply)}<span>kL</span></div>
      </div>
      <div class="stat-card" style="padding:14px 16px;">
        <div class="stat-label">Used Today</div>
        <div class="stat-value" style="font-size:24px;">${Math.round(z.latest_usage)}<span>kL</span></div>
      </div>
    </div>

    <div class="msg-box ${z.risk_level === "critical" ? "msg-err" : z.risk_level === "watch" ? "msg-warn" : "msg-ok"}" style="margin:0;">
      ${esc(z.reason)}
    </div>

    <div>
      <strong style="font-size:14px;display:block;margin-bottom:8px;">Last 21 Days</strong>
      <div id="drawerSpark" class="svg-wrap" style="background:var(--surface-soft);border:1px solid var(--border);border-radius:12px;padding:8px;"></div>
    </div>

    <label style="display:flex;align-items:center;gap:10px;font-weight:600;font-size:14px;cursor:pointer;padding:12px 14px;background:var(--surface-soft);border:1px solid var(--border);border-radius:10px;">
      <input type="checkbox" id="prioToggle" ${z.priority === "essential" ? "checked" : ""} />
      Mark as Priority Area (protect supply first)
    </label>
  `;

  renderAreaSpark(document.getElementById("drawerSpark"), res.readings);

  document.getElementById("prioToggle")?.addEventListener("change", async (e) => {
    await api.updateZone(zoneId, { priority: e.target.checked ? "essential" : "standard", notes: z.notes });
    state.plan = null;
    toast(`Updated priority for ${z.name}.`);
    await refresh();
    render();
  });
}

function closeDrawer() {
  document.getElementById("zoneDrawer").hidden = true;
  document.getElementById("drawerBackdrop").hidden = true;
}

function openModal() {
  document.getElementById("qDate").value = state.dashboard?.reference_date || new Date().toISOString().slice(0, 10);
  document.getElementById("qSupply").value = "";
  document.getElementById("qUsage").value = "";
  document.getElementById("qNote").value = "";
  document.getElementById("quickValidationBox").hidden = true;
  document.getElementById("modalBackdrop").hidden = false;
  document.getElementById("qSupply").focus();
}

function closeModal() {
  document.getElementById("modalBackdrop").hidden = true;
}

function appendAquaBubble(role, text, meta = "") {
  const wrap = document.getElementById("aquaMessages");
  if (!wrap) return null;
  const div = document.createElement("div");
  div.className = `aqua-bubble ${role}`;
  // Safe basic markdown bold rendering after HTML escaping
  const formatted = esc(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  div.innerHTML = formatted + (meta ? `<span class="aqua-meta-note">${esc(meta)}</span>` : "");
  wrap.appendChild(div);
  wrap.scrollTop = wrap.scrollHeight;
  return div;
}

function openAqua() {
  document.getElementById("aquaPanel").hidden = false;
  document.getElementById("aquaInput")?.focus();
}

function closeAqua() {
  document.getElementById("aquaPanel").hidden = true;
}

async function sendAquaQuestion(question) {
  const q = question.trim();
  if (!q) return;
  openAqua();
  const priorHistory = state.aquaHistory.slice();
  appendAquaBubble("user", q);
  state.aquaHistory.push({ role: "user", text: q });
  const thinking = appendAquaBubble("bot", "Thinking…");
  const sendBtn = document.getElementById("aquaSendBtn");
  if (sendBtn) sendBtn.disabled = true;

  try {
    const res = await api.askAqua(q, priorHistory);
    thinking?.remove();
    const meta =
      res.source === "gemini"
        ? `Gemini AI (${res.model || "flash"}) · live data`
        : "Offline live-data reply";
    appendAquaBubble("bot", res.reply, meta);
    state.aquaHistory.push({ role: "model", text: res.reply });
    const modeLabel = document.getElementById("aquaModeLabel");
    if (modeLabel) {
      modeLabel.textContent = res.source === "gemini" ? "Powered by Gemini AI · live data" : "Offline live-data mode";
    }
  } catch (err) {
    thinking?.remove();
    appendAquaBubble("bot", `Sorry, I couldn't answer that right now (${err.message}).`);
  } finally {
    if (sendBtn) sendBtn.disabled = false;
  }
}

function openAquaWithQuestion(question) {
  openAqua();
  sendAquaQuestion(question);
}

function bindEvents() {
  document.querySelectorAll(".nav-tab").forEach((b) => b.addEventListener("click", () => go(b.dataset.view)));
  document.getElementById("brandLink")?.addEventListener("click", (e) => { e.preventDefault(); go("dashboard"); });
  document.getElementById("quickLogBtn")?.addEventListener("click", openModal);
  document.getElementById("closeModalBtn")?.addEventListener("click", closeModal);
  document.getElementById("cancelModalBtn")?.addEventListener("click", closeModal);
  document.getElementById("modalBackdrop")?.addEventListener("click", (e) => { if (e.target.id === "modalBackdrop") closeModal(); });
  document.getElementById("closeDrawerBtn")?.addEventListener("click", closeDrawer);
  document.getElementById("drawerBackdrop")?.addEventListener("click", closeDrawer);

  document.getElementById("aquaFab")?.addEventListener("click", () => {
    const panel = document.getElementById("aquaPanel");
    if (panel.hidden) openAqua();
    else closeAqua();
  });
  document.getElementById("closeAquaBtn")?.addEventListener("click", closeAqua);
  document.getElementById("aquaForm")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = document.getElementById("aquaInput");
    const q = inp.value;
    inp.value = "";
    sendAquaQuestion(q);
  });
  document.querySelectorAll(".aqua-chip").forEach((chip) => {
    chip.addEventListener("click", () => sendAquaQuestion(chip.dataset.q));
  });

  document.getElementById("quickReadingForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const box = document.getElementById("quickValidationBox");
    try {
      const out = await api.saveReading({
        date: document.getElementById("qDate").value,
        zone_id: document.getElementById("qZone").value,
        supply_kl: document.getElementById("qSupply").value,
        consumption_kl: document.getElementById("qUsage").value,
        operator: "Staff",
        note: document.getElementById("qNote").value,
      });
      closeModal();
      state.plan = null;
      toast(out.alert_raised ? `Saved! Alert raised for ${out.alert_raised.zone}.` : "Reading saved.", out.alert_raised ? "warn" : "ok");
      await refresh();
      render();
    } catch (err) {
      box.hidden = false;
      box.className = "msg-box msg-err";
      box.textContent = err.details?.errors?.join(" ") || err.message;
    }
  });

  document.getElementById("resetDemoBtn")?.addEventListener("click", async () => {
    if (!window.confirm("Reset all records back to sample data?")) return;
    await api.resetDemo();
    state.preset = "normal";
    state.demandMult = 1;
    state.supplyMult = 1;
    state.plan = null;
    await refresh();
    render();
    toast("Sample data restored.");
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeModal();
      closeDrawer();
      closeAqua();
    }
  });
}

(async function init() {
  bindEvents();
  onMapsAuthFailure(() => {
    state.useGoogleMap = false;
    if (state.view === "dashboard" && state.dashboard) {
      drawDashboardMap();
    }
  });
  const h = window.location.hash.replace("#", "");
  if (["dashboard", "plan", "data"].includes(h)) state.view = h;
  try {
    const cfg = await api.getConfig();
    if (cfg.maps_enabled && cfg.maps_api_key) {
      state.mapsApiKey = cfg.maps_api_key;
      loadGoogleMaps(cfg.maps_api_key)
        .then(() => {
          state.useGoogleMap = true;
          if (state.view === "dashboard" && state.dashboard) {
            drawDashboardMap();
          }
        })
        .catch(() => {
          state.useGoogleMap = false;
          if (state.view === "dashboard" && state.dashboard) {
            drawDashboardMap();
          }
        });
    }
  } catch {
    state.useGoogleMap = false;
  }
  await refresh();
  render();
})();
