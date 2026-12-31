/** Real Google Maps Live Area Risk Map with crisp labeled markers & safe fallback */

let mapsLoadPromise = null;
let mapsAuthFailed = false;
let authFailListener = null;

const HUB_COORDS = { lat: 28.6132, lng: 77.2098 };

const COLOR_MAP = {
  critical: "#C94433", // Shortage - Red
  watch: "#C97A10",    // Warning - Amber
  balanced: "#228056", // Normal - Green
};

// Warm, clean street map style so Normal / Warning / Shortage risk zones stand out clearly
const CLEAN_MAP_STYLE = [
  { elementType: "geometry", stylers: [{ color: "#f5f3ee" }] },
  { elementType: "labels.text.fill", stylers: [{ color: "#52636e" }] },
  { elementType: "labels.text.stroke", stylers: [{ color: "#f5f3ee" }] },
  { featureType: "poi", elementType: "labels", stylers: [{ visibility: "off" }] },
  { featureType: "poi.park", elementType: "geometry", stylers: [{ color: "#e3eee3" }] },
  { featureType: "road", elementType: "geometry", stylers: [{ color: "#ffffff" }] },
  { featureType: "road.highway", elementType: "geometry", stylers: [{ color: "#ebe6da" }] },
  { featureType: "transit", stylers: [{ visibility: "off" }] },
  { featureType: "water", elementType: "geometry", stylers: [{ color: "#cce3ee" }] },
];

function snapshot(z, forecastDay) {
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
}

function statusLabel(level) {
  if (level === "critical") return "Shortage";
  if (level === "watch") return "Warning";
  return "Normal";
}

function escapeHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function areaPinIcon(name, ratioPct, color) {
  const shortLabel = escapeHtml(name.length > 15 ? `${name.slice(0, 14)}…` : name);
  const svg = `
    <svg xmlns="http://www.w3.org/2000/svg" width="136" height="66" viewBox="0 0 136 66">
      <filter id="sh" x="-15%" y="-15%" width="130%" height="140%">
        <feDropShadow dx="0" dy="2" stdDeviation="2" flood-color="#14242E" flood-opacity="0.18"/>
      </filter>
      <g filter="url(#sh)">
        <rect x="6" y="4" width="124" height="44" rx="11" fill="#ffffff" stroke="${color}" stroke-width="2.6"/>
        <circle cx="24" cy="26" r="10.5" fill="${color}"/>
        <text x="24" y="29.5" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="8.6" font-weight="800" fill="#ffffff">${ratioPct}%</text>
        <text x="41" y="22" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700" fill="#14242E">${shortLabel}</text>
        <text x="41" y="36" font-family="Segoe UI, Arial, sans-serif" font-size="9.5" font-weight="700" fill="${color}">${ratioPct >= 100 ? "SHORTAGE" : ratioPct >= 90 ? "WARNING" : "NORMAL"}</text>
        <path d="M62 48 L68 58 L74 48 Z" fill="${color}"/>
      </g>
    </svg>
  `.trim();
  return {
    url: `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`,
    scaledSize: new window.google.maps.Size(136, 66),
    anchor: new window.google.maps.Point(68, 58),
  };
}

function hubIcon() {
  const svg = `
    <svg xmlns="http://www.w3.org/2000/svg" width="54" height="54" viewBox="0 0 54 54">
      <circle cx="27" cy="27" r="24" fill="#0B7A75" stroke="#ffffff" stroke-width="4"/>
      <path d="M27 13C27 13 18 22.8 18 29.5C18 34.47 22.03 38.5 27 38.5C31.97 38.5 36 34.47 36 29.5C36 22.8 27 13 27 13Z" fill="#EAF7F5"/>
    </svg>
  `.trim();
  return {
    url: `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`,
    scaledSize: new window.google.maps.Size(46, 46),
    anchor: new window.google.maps.Point(23, 23),
  };
}

export function onMapsAuthFailure(cb) {
  authFailListener = cb;
}

export function hasMapsAuthFailed() {
  return mapsAuthFailed;
}

export function loadGoogleMaps(apiKey) {
  if (!apiKey || mapsAuthFailed) return Promise.reject(new Error("Maps unavailable"));
  if (window.google?.maps?.Map) return Promise.resolve(window.google.maps);
  if (mapsLoadPromise) return mapsLoadPromise;

  mapsLoadPromise = new Promise((resolve, reject) => {
    window.gm_authFailure = () => {
      mapsAuthFailed = true;
      authFailListener?.();
      reject(new Error("Google Maps auth failed"));
    };
    const script = document.createElement("script");
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}`;
    script.async = true;
    script.defer = true;
    script.onload = () => {
      if (window.google?.maps?.Map && !mapsAuthFailed) resolve(window.google.maps);
      else reject(new Error("Google Maps SDK did not initialize"));
    };
    script.onerror = () => reject(new Error("Could not load Google Maps script"));
    document.head.appendChild(script);
  });

  return mapsLoadPromise;
}

export function renderGoogleRiskMap(container, zones, onSelect, onAskAqua, forecastDay = 0) {
  const maps = window.google.maps;
  container.innerHTML = "";
  container.classList.remove("is-svg");
  container.classList.add("is-google");

  const map = new maps.Map(container, {
    center: HUB_COORDS,
    zoom: 13,
    styles: CLEAN_MAP_STYLE,
    streetViewControl: false,
    mapTypeControl: true,
    mapTypeControlOptions: {
      style: maps.MapTypeControlStyle.DROPDOWN_MENU,
      position: maps.ControlPosition.TOP_LEFT,
    },
    zoomControl: true,
    fullscreenControl: true,
    gestureHandling: "cooperative",
  });

  const info = new maps.InfoWindow();

  // Main Reservoir marker
  const hubMarker = new maps.Marker({
    position: HUB_COORDS,
    map,
    title: "Main Reservoir",
    icon: hubIcon(),
    zIndex: 30,
  });

  hubMarker.addListener("click", () => {
    const totalOut = Math.round(zones.reduce((s, z) => s + z.latest_supply, 0));
    info.setContent(
      `<div style="font-family:Segoe UI,Arial,sans-serif;padding:4px 2px;">
         <strong style="font-size:14px;color:#0B7A75;">Main Reservoir</strong>
         <div style="font-size:12.5px;color:#4a5d68;margin-top:3px;">Sending <b>${totalOut} kL/day</b> to ${zones.length} areas</div>
       </div>`
    );
    info.open(map, hubMarker);
  });

  const bounds = new maps.LatLngBounds();
  bounds.extend(HUB_COORDS);

  zones.forEach((z) => {
    const pos = { lat: Number(z.lat) || HUB_COORDS.lat, lng: Number(z.lng) || HUB_COORDS.lng };
    bounds.extend(pos);
    const snap = snapshot(z, forecastDay);
    const color = COLOR_MAP[snap.level] || COLOR_MAP.balanced;
    const radius = Math.max(400, Math.min(780, snap.usage * 6.0));

    // Risk zone circle
    const circle = new maps.Circle({
      map,
      center: pos,
      radius,
      strokeColor: color,
      strokeOpacity: 0.78,
      strokeWeight: 2,
      fillColor: color,
      fillOpacity: snap.level === "critical" ? 0.26 : snap.level === "watch" ? 0.2 : 0.15,
    });

    // Pipeline line from reservoir
    new maps.Polyline({
      map,
      path: [HUB_COORDS, pos],
      geodesic: true,
      strokeColor: color,
      strokeOpacity: 0.65,
      strokeWeight: 3,
      icons: [
        {
          icon: { path: maps.SymbolPath.FORWARD_CLOSED_ARROW, scale: 2.5, strokeColor: color, fillColor: color, fillOpacity: 1 },
          offset: "52%",
        },
      ],
    });

    const marker = new maps.Marker({
      position: pos,
      map,
      title: `${z.name} — ${statusLabel(snap.level)}`,
      icon: areaPinIcon(z.name, Math.round(snap.ratio), color),
      zIndex: snap.level === "critical" ? 25 : snap.level === "watch" ? 20 : 15,
    });

    const whenTxt = forecastDay === 0 ? "Today" : `In ${forecastDay} days`;
    const gapTxt = snap.gap < 0 ? `${Math.abs(snap.gap).toFixed(1)} kL short` : `${snap.gap.toFixed(1)} kL spare`;
    const safeId = escapeHtml(z.zone_id);
    const safeName = escapeHtml(z.name);

    const openPopup = () => {
      info.setContent(`
        <div style="font-family:Segoe UI,Arial,sans-serif;min-width:210px;padding:3px 2px;">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:5px;">
            <strong style="font-size:14.5px;color:#14242E;">${safeName}</strong>
            <span style="font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;background:${color}22;color:${color};">${statusLabel(snap.level)}</span>
          </div>
          <div style="font-size:12.5px;color:#4a5d68;">${whenTxt} · Used <b>${Math.round(snap.usage)} kL</b> of <b>${Math.round(snap.supply)} kL</b></div>
          <div style="font-size:12.5px;font-weight:700;color:${snap.gap < 0 ? "#C94433" : "#228056"};margin:4px 0 9px;">${gapTxt}</div>
          <div style="display:flex;gap:6px;">
            <button data-map-detail="${safeId}" style="border:0;background:#0B7A75;color:#fff;font-size:12px;font-weight:600;padding:5px 10px;border-radius:7px;cursor:pointer;">Details</button>
            <button data-map-ask="${safeName}" style="border:1px solid #d5d0c5;background:#fff;color:#14242E;font-size:12px;font-weight:600;padding:5px 10px;border-radius:7px;cursor:pointer;">Ask Aqua</button>
          </div>
        </div>
      `);
      info.open(map, marker);
      maps.event.addListenerOnce(info, "domready", () => {
        document.querySelector(`[data-map-detail="${z.zone_id}"]`)?.addEventListener("click", () => onSelect?.(z.zone_id));
        document.querySelector(`[data-map-ask="${z.name}"]`)?.addEventListener("click", () =>
          onAskAqua?.(`Tell me about ${z.name}'s water status, 5-day risk, and saving tips.`)
        );
      });
    };

    marker.addListener("click", openPopup);
    circle.addListener("click", openPopup);
  });

  // Trigger resize & fitBounds after layout so tiles fill edge-to-edge cleanly
  requestAnimationFrame(() => {
    maps.event.trigger(map, "resize");
    map.fitBounds(bounds, { top: 68, right: 56, bottom: 40, left: 56 });
  });

  return map;
}
