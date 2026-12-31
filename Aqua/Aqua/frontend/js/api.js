/** AquaFlow REST API Client */

async function request(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const text = await res.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    const err = new Error(data.error || `Request failed (${res.status})`);
    err.details = data.details || data;
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  getConfig() {
    return request("/api/config");
  },
  getDashboard({ days = 21, zoneId = "", demandMult = 1, supplyMult = 1 } = {}) {
    const q = new URLSearchParams({ days: String(days), demand_mult: String(demandMult), supply_mult: String(supplyMult) });
    if (zoneId) q.set("zone_id", zoneId);
    return request(`/api/dashboard?${q.toString()}`);
  },
  getZoneDetail(zoneId, days = 21) {
    return request(`/api/zones/${encodeURIComponent(zoneId)}?days=${days}`);
  },
  updateZone(zoneId, payload) {
    return request(`/api/zones/${encodeURIComponent(zoneId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },
  getReadings({ zoneId = "", days = "" } = {}) {
    const q = new URLSearchParams();
    if (zoneId) q.set("zone_id", zoneId);
    if (days) q.set("days", String(days));
    return request(`/api/readings?${q.toString()}`);
  },
  validateReadings(rows) {
    return request("/api/readings/validate", {
      method: "POST",
      body: JSON.stringify({ rows }),
    });
  },
  saveReading(payload) {
    return request("/api/readings", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  deleteReading(id) {
    return request(`/api/readings/${id}`, { method: "DELETE" });
  },
  importReadings(source, rows) {
    return request("/api/readings/import", {
      method: "POST",
      body: JSON.stringify({ source, rows }),
    });
  },
  updateAlert(id, payload) {
    return request(`/api/alerts/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },
  previewAllocation(payload) {
    return request("/api/allocation/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  approveAllocation(payload) {
    return request("/api/allocation/approve", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  getDataHealth(days = 21) {
    return request(`/api/data-health?days=${days}`);
  },
  resetDemo() {
    return request("/api/reset-demo", { method: "POST", body: "{}" });
  },
  askAqua(question, history = []) {
    return request("/api/assistant", {
      method: "POST",
      body: JSON.stringify({ question, history }),
    });
  },
};
