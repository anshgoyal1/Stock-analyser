const form = document.querySelector("#search-form");
const statusBar = document.querySelector("#status-bar");
const statusBadge = document.querySelector("#status-badge");
const statusText = document.querySelector("#status-text");
const resultEl = document.querySelector("#result");
const skeletonEl = document.querySelector("#loading-skeleton");
const timeframeTabs = [...document.querySelectorAll(".timeframe-tab")];
const watchlistTabs = [...document.querySelectorAll(".watchlist-tab")];
const layerBtns = [...document.querySelectorAll(".layer-btn")];
const quickPickBtns = [...document.querySelectorAll("#quick-picks .chip")];
const productTabs = [...document.querySelectorAll("#product-tabs .ticket-tab")];
const varietyBtns = [...document.querySelectorAll("#variety-tabs .variety-btn")];
const navTabs = [...document.querySelectorAll(".nav-tab[data-tab]")];
const tabViews = [...document.querySelectorAll(".tab-view[data-view]")];
const jumpTabBtns = [...document.querySelectorAll("[data-jump-tab]")];

const API_BASE_STORAGE_KEY = "stock_analyzer_api_base";
const WRITE_TOKEN_STORAGE_KEY = "stock_analyzer_write_token";
// Set your deployed Render / Fly.io / Oracle backend origin here if you want GitHub Pages
// to connect automatically without entering a Backend URL in Cache & History.
const DEFAULT_PUBLIC_API_BASE = "";

function normalizeApiBase(raw) {
  const text = String(raw || "").trim().replace(/\/+$/, "");
  if (!text) return "";
  try {
    const parsed = new URL(text);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "";
    return parsed.origin;
  } catch {
    return "";
  }
}

(function initApiParamsFromUrl() {
  try {
    const params = new URLSearchParams(window.location.search);
    const paramApi = params.get("api");
    if (paramApi !== null) {
      const normalized = normalizeApiBase(paramApi);
      if (normalized) localStorage.setItem(API_BASE_STORAGE_KEY, normalized);
      else localStorage.removeItem(API_BASE_STORAGE_KEY);
    }
    const paramToken = params.get("write_token");
    if (paramToken && window.location.hostname.endsWith(".github.io")) {
      localStorage.setItem(WRITE_TOKEN_STORAGE_KEY, paramToken.trim());
    }
  } catch {
    // Ignore storage/URL errors
  }
})();

function getApiBase() {
  const saved = normalizeApiBase(localStorage.getItem(API_BASE_STORAGE_KEY));
  if (saved) return saved;
  if (window.location.protocol === "file:") return "http://127.0.0.1:8001";
  return normalizeApiBase(DEFAULT_PUBLIC_API_BASE);
}

function getWriteToken() {
  return (localStorage.getItem(WRITE_TOKEN_STORAGE_KEY) || "").trim();
}

function apiUrl(path) {
  return `${getApiBase()}${path}`;
}

function isStaticHostingWithoutBackend() {
  return (
    !getApiBase() &&
    (window.location.hostname.endsWith(".github.io") || window.location.protocol === "file:")
  );
}

async function apiFetch(path, options = {}) {
  const method = String(options.method || "GET").toUpperCase();
  const headers = { ...(options.headers || {}) };
  const token = getWriteToken();
  if (token && (method !== "GET" || path.startsWith("/api/backup"))) {
    headers["X-Write-Token"] = token;
  }
  return fetch(apiUrl(path), { ...options, method, headers });
}

async function parseJsonResponse(response, fallbackError = "Request failed") {
  const contentType = (response.headers.get("content-type") || "").toLowerCase();
  if (!contentType.includes("application/json")) {
    if (isStaticHostingWithoutBackend()) {
      const err = new Error(
        "GitHub Pages only serves the static UI. Connect your Python backend URL (Render, Fly.io, Oracle, or http://127.0.0.1:8001) via 'Connect Backend'.",
      );
      err.needsBackendConnect = true;
      throw err;
    }
    throw new Error(`${fallbackError} (expected JSON, got HTTP ${response.status}).`);
  }
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error(`${fallbackError} (invalid JSON response).`);
  }
  if (!response.ok) {
    throw new Error(data?.error || `${fallbackError} (HTTP ${response.status}).`);
  }
  return data;
}

const els = {
  stock: document.querySelector("#stock-input"),
  searchDropdown: document.querySelector("#search-dropdown"),
  period: document.querySelector("#period-input"),
  analyzeBtn: document.querySelector("#analyze-btn"),
  forceRefreshBtn: document.querySelector("#force-refresh-btn"),
  statusConnectBtn: document.querySelector("#status-connect-btn"),
  themeToggle: document.querySelector("#theme-toggle"),
  themeIcon: document.querySelector("#theme-icon"),
  themeLabel: document.querySelector("#theme-label"),
  cachePill: document.querySelector("#cache-pill"),
  cacheStatsText: document.querySelector("#cache-stats-text"),
  clearCacheBtn: document.querySelector("#clear-cache-btn"),
  refreshStatsBtn: document.querySelector("#refresh-stats-btn"),
  recentGroup: document.querySelector("#recent-group"),
  recentList: document.querySelector("#recent-list"),
  savedWatchCount: document.querySelector("#saved-watch-count"),
  newsCountBadge: document.querySelector("#news-count-badge"),
  stockRibbon: document.querySelector("#stock-ribbon"),
  ribbonExchange: document.querySelector("#ribbon-exchange"),
  ribbonSymbol: document.querySelector("#ribbon-symbol"),
  ribbonCompany: document.querySelector("#ribbon-company"),
  ribbonPrice: document.querySelector("#ribbon-price"),
  ribbonChange: document.querySelector("#ribbon-change"),
  ribbonAction: document.querySelector("#ribbon-action"),
  exchangeBadge: document.querySelector("#exchange-badge"),
  symbol: document.querySelector("#symbol"),
  heroPinBtn: document.querySelector("#hero-pin-btn"),
  returnPills: document.querySelector("#return-pills"),
  company: document.querySelector("#company"),
  price: document.querySelector("#price"),
  dayChange: document.querySelector("#day-change"),
  range52w: document.querySelector("#range-52w"),
  rangeLow: document.querySelector("#range-low"),
  rangeHigh: document.querySelector("#range-high"),
  rangePosLabel: document.querySelector("#range-pos-label"),
  rangeFill: document.querySelector("#range-fill"),
  rangeMarker: document.querySelector("#range-marker"),
  actionCard: document.querySelector("#action-card"),
  action: document.querySelector("#action"),
  confidence: document.querySelector("#confidence"),
  scoreBars: document.querySelector("#score-bars"),
  buyRange: document.querySelector("#buy-range"),
  buyDelta: document.querySelector("#buy-delta"),
  holdTarget: document.querySelector("#hold-target"),
  holdDelta: document.querySelector("#hold-delta"),
  takeProfit: document.querySelector("#take-profit"),
  tpDelta: document.querySelector("#tp-delta"),
  stopLoss: document.querySelector("#stop-loss"),
  slDelta: document.querySelector("#sl-delta"),
  chart: document.querySelector("#price-chart"),
  chartFullscreenBtn: document.querySelector("#chart-fullscreen-btn"),
  chartSubtitle: document.querySelector("#chart-subtitle"),
  chartTooltip: document.querySelector("#chart-tooltip"),
  ohlcStrip: document.querySelector("#ohlc-strip"),
  terminalLevelsMini: document.querySelector("#terminal-levels-mini"),
  zoneGrid: document.querySelector("#zone-grid"),
  zoneSubtitle: document.querySelector("#zone-subtitle"),
  technicalGrid: document.querySelector("#technical-grid"),
  techNotesBox: document.querySelector("#tech-notes-box"),
  fundamentalGrid: document.querySelector("#fundamental-grid"),
  movementGrid: document.querySelector("#movement-grid"),
  fundNotesBox: document.querySelector("#fund-notes-box"),
  notes: document.querySelector("#notes"),
  news: document.querySelector("#news"),
  warnings: document.querySelector("#warnings"),
  savedWatchlistMeta: document.querySelector("#saved-watchlist-meta"),
  savedWatchlistGrid: document.querySelector("#saved-watchlist-grid"),
  watchlistGrid: document.querySelector("#watchlist-grid"),
  watchlistStatus: document.querySelector("#watchlist-status"),
  watchlistCacheBadge: document.querySelector("#watchlist-cache-badge"),
  refreshWatchlist: document.querySelector("#refresh-watchlist"),
  watchlistPanel: document.querySelector("#watchlist-panel"),
  ticketQty: document.querySelector("#ticket-qty"),
  ticketEntry: document.querySelector("#ticket-entry"),
  ticketTp: document.querySelector("#ticket-tp"),
  ticketSl: document.querySelector("#ticket-sl"),
  ticketSummary: document.querySelector("#ticket-summary"),
  dbPathLabel: document.querySelector("#db-path-label"),
  cacheOverviewGrid: document.querySelector("#cache-overview-grid"),
  cacheNamespacesTable: document.querySelector("#cache-namespaces-table"),
  recentHistoryTable: document.querySelector("#recent-history-table"),
  dhanStatusText: document.querySelector("#dhan-status-text"),
  dhanModeBadge: document.querySelector("#dhan-mode-badge"),
  dhanSyncBtn: document.querySelector("#dhan-sync-btn"),
  dhanConfigForm: document.querySelector("#dhan-config-form"),
  backendStatusText: document.querySelector("#backend-status-text"),
  backendModeBadge: document.querySelector("#backend-mode-badge"),
  backendTestBtn: document.querySelector("#backend-test-btn"),
  backendConfigForm: document.querySelector("#backend-config-form"),
  backendUrlInput: document.querySelector("#backend-url-input"),
  backendTokenInput: document.querySelector("#backend-token-input"),
  backendResetBtn: document.querySelector("#backend-reset-btn"),
  backupExportBtn: document.querySelector("#backup-export-btn"),
  backupImportInput: document.querySelector("#backup-import-input"),
  backupImportBtn: document.querySelector("#backup-import-btn"),
  backupStatus: document.querySelector("#backup-status"),
  dhanClientId: document.querySelector("#dhan-client-id"),
  dhanAccessToken: document.querySelector("#dhan-access-token"),
  dhanClearBtn: document.querySelector("#dhan-clear-btn"),
};

let activeData = null;
let activePlatformTab = "terminal";
let activeTimeframe = "daily";
let activeWatchlist = "short_term";
let watchlistData = null;
let savedWatchlistItems = [];
let activeProduct = "CNC";
let activeVariety = "Limit";
let allSearchResults = [];
let searchResults = [];
let activeSearchCategory = "All";
let searchLastQuery = "";
let searchActiveIndex = -1;
let searchDebounceTimer = null;
let searchAbortController = null;
let pinnedWatchlist = new Set();
const SEARCH_CATEGORIES = ["All", "Stocks", "F&O", "ETFs", "Mutual Funds", "Indices"];
const layerState = { sma: true, zones: true, trend: true, targets: true };

function getThemePalette() {
  const isLight = document.documentElement.dataset.theme === "light";
  return {
    isLight,
    bg: isLight ? "#FFFFFF" : "#111319",
    surface: isLight ? "#F8F9FA" : "#16181F",
    grid: isLight ? "rgba(17, 24, 39, 0.08)" : "rgba(156, 163, 175, 0.12)",
    border: isLight ? "rgba(17, 24, 39, 0.14)" : "rgba(156, 163, 175, 0.18)",
    axisText: isLight ? "#6B7280" : "#9CA3AF",
    crosshair: isLight ? "#6B7280" : "#9CA3AF",
    crosshairBadge: isLight ? "#111827" : "#F3F4F6",
    crosshairInk: isLight ? "#FFFFFF" : "#0D0E12",
    bullish: "#00B386",
    bearish: "#EB5757",
    purple: "#6C3CE9",
    warning: "#F2994A",
    cyan: "#38BDF8",
  };
}

function applyTheme(theme) {
  const normalized = theme === "light" ? "light" : "dark";
  document.documentElement.dataset.theme = normalized;
  localStorage.setItem("dhan_theme", normalized);
  if (els.themeIcon && els.themeLabel) {
    els.themeIcon.textContent = normalized === "light" ? "☾" : "☀";
    els.themeLabel.textContent = normalized === "light" ? "Dark" : "Light";
  }
  if (activeData) {
    renderChartPane();
  }
}

function money(value, currency = "INR") {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "N/A";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(Number(value));
}

function compact(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "N/A";
  return new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 2 }).format(Number(value));
}

function formatBytes(bytes) {
  const num = Number(bytes) || 0;
  if (num < 1024) return `${num} B`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
  return `${(num / (1024 * 1024)).toFixed(2)} MB`;
}

function number(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "N/A";
  return Number(value).toFixed(digits);
}

function pct(value, signed = false) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "N/A";
  const pctVal = Number(value) * 100;
  const prefix = signed && pctVal > 0 ? "+" : "";
  return `${prefix}${pctVal.toFixed(2)}%`;
}

function pctDiff(target, base) {
  if (target === null || target === undefined || !base) return null;
  return Number(target) / Number(base) - 1;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function formatAge(seconds) {
  const s = Number(seconds);
  if (Number.isNaN(s) || s < 5) return "just now";
  if (s < 60) return `${s}s ago`;
  const mins = Math.floor(s / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  return `${hrs}h ago`;
}

function setSourceBadge(badgeEl, cacheMeta) {
  if (!badgeEl) return;
  if (!cacheMeta || !cacheMeta.source) {
    badgeEl.classList.add("hidden");
    return;
  }
  badgeEl.classList.remove("hidden", "cached", "live");
  if (cacheMeta.hit) {
    badgeEl.classList.add("cached");
    badgeEl.textContent = `SQLite Cache · ${formatAge(cacheMeta.age_seconds)}`;
  } else {
    badgeEl.classList.add("live");
    badgeEl.textContent = "Live Fetch";
  }
}

function setStatus(text, kind = "", cacheMeta = null, showConnect = false) {
  statusText.textContent = text;
  statusBar.dataset.kind = kind;
  if (els.statusConnectBtn) {
    els.statusConnectBtn.classList.toggle("hidden", !showConnect);
  }
  if (kind === "error") {
    statusBadge.classList.add("hidden");
  } else {
    setSourceBadge(statusBadge, cacheMeta);
  }
}

function metric(label, value, tone = "", note = "") {
  const cls = tone ? `mono ${tone}` : "mono";
  const noteHtml = note ? `<em class="metric-note">${escapeHtml(note)}</em>` : "";
  return `<div class="metric"><span>${escapeHtml(label)}</span><strong class="${cls}">${value}</strong>${noteHtml}</div>`;
}

// Names the fiscal year the forward estimate covers, so the Forward PE and Forward EPS
// tiles never leave the reader guessing which year's consensus they are priced on.
function forwardEstimateNote(fund) {
  // A forecast quoted in another currency is not shown at all (INFY's estimates are in
  // USD), so the blank tiles carry the reason instead of silently reading N/A.
  if (fund.eps_forward_note) return fund.eps_forward_note;
  const period = fund.eps_forward_period;
  if (!period || fund.eps_forward === null || fund.eps_forward === undefined) return "";
  return `${period} estimate`;
}

function ohlcItem(label, value, currency) {
  return `<div><span>${label}</span><strong class="mono">${money(value, currency)}</strong></div>`;
}

function linePath(points, xFor, yFor) {
  let started = false;
  return points
    .map((point, index) => {
      if (point.value === null || point.value === undefined || Number.isNaN(Number(point.value))) {
        started = false;
        return "";
      }
      const cmd = started ? "L" : "M";
      started = true;
      return `${cmd}${xFor(index).toFixed(2)},${yFor(point.value).toFixed(2)}`;
    })
    .filter(Boolean)
    .join(" ");
}

function regressionLine(rows) {
  const points = rows
    .map((row, index) => ({ x: index, y: Number(row.close) }))
    .filter((point) => !Number.isNaN(point.y));
  if (points.length < 2) return null;

  const n = points.length;
  const sumX = points.reduce((sum, point) => sum + point.x, 0);
  const sumY = points.reduce((sum, point) => sum + point.y, 0);
  const sumXY = points.reduce((sum, point) => sum + point.x * point.y, 0);
  const sumXX = points.reduce((sum, point) => sum + point.x * point.x, 0);
  const denominator = n * sumXX - sumX * sumX;
  if (denominator === 0) return null;

  const slope = (n * sumXY - sumX * sumY) / denominator;
  const intercept = (sumY - slope * sumX) / n;
  return {
    start: intercept,
    end: slope * (rows.length - 1) + intercept,
    slope,
  };
}

function showTooltip(event, candle, currency) {
  const panel = document.querySelector(".chart-panel").getBoundingClientRect();
  const change = candle.open ? candle.close / candle.open - 1 : null;
  els.chartTooltip.classList.remove("hidden");
  els.chartTooltip.style.left = `${Math.min(panel.width - 236, Math.max(12, event.clientX - panel.left + 14))}px`;
  els.chartTooltip.style.top = `${Math.max(88, event.clientY - panel.top - 36)}px`;
  els.chartTooltip.innerHTML = `
    <strong class="mono">${escapeHtml(candle.date)}</strong>
    <p><span>Open</span><b class="mono">${money(candle.open, currency)}</b></p>
    <p><span>High</span><b class="mono">${money(candle.high, currency)}</b></p>
    <p><span>Low</span><b class="mono">${money(candle.low, currency)}</b></p>
    <p><span>Close</span><b class="mono">${money(candle.close, currency)} (${pct(change, true)})</b></p>
    <p><span>Volume</span><b class="mono">${compact(candle.volume)}</b></p>
    <p><span>RSI (14)</span><b class="mono">${number(candle.rsi14)}</b></p>
  `;
}

function hideTooltip() {
  els.chartTooltip.classList.add("hidden");
}

function setOhlcStrip(candle, currency) {
  const change = candle.open ? candle.close / candle.open - 1 : null;
  const direction = change >= 0 ? "up" : "down";
  const rsiVal = candle.rsi14 !== null && candle.rsi14 !== undefined ? Number(candle.rsi14) : null;
  const rsiClass = rsiVal !== null ? (rsiVal >= 70 ? "down" : rsiVal <= 30 ? "up" : "") : "";
  els.ohlcStrip.innerHTML = [
    `<div><span>Date</span><strong class="mono">${escapeHtml(candle.date)}</strong></div>`,
    ohlcItem("Open", candle.open, currency),
    ohlcItem("High", candle.high, currency),
    ohlcItem("Low", candle.low, currency),
    `<div><span>Close</span><strong class="mono ${direction}">${money(candle.close, currency)} (${pct(change, true)})</strong></div>`,
    `<div><span>RSI (14)</span><strong class="mono ${rsiClass}">${number(candle.rsi14)}</strong></div>`,
  ].join("");
}

function drawCandlestickChart(frame, currency = "INR", rec = null) {
  const rows = frame?.candles || [];
  const demandZones = frame?.demand_zones || [];
  const supplyZones = frame?.supply_zones || [];
  const p = getThemePalette();

  if (rows.length < 2) {
    els.chart.innerHTML = `<div class="empty">Not enough chart data for this timeframe.</div>`;
    els.ohlcStrip.innerHTML = "";
    return;
  }

  const width = 1100;
  const height = 740;
  const pad = { top: 28, right: 94, bottom: 38, left: 56 };
  const plotW = width - pad.left - pad.right;
  const priceH = 382;
  const volumeGap = 24;
  const volumeTop = pad.top + priceH + volumeGap;
  const volumeH = 74;
  const rsiGap = 24;
  const rsiTop = volumeTop + volumeH + rsiGap;
  const rsiH = 92;

  const step = plotW / rows.length;
  const bodyWidth = Math.max(2.5, Math.min(11, step * 0.64));
  const xCenter = (index) => pad.left + index * step + step / 2;

  const priceValues = rows
    .flatMap((row) => [
      row.open,
      row.high,
      row.low,
      row.close,
      ...(layerState.sma ? [row.sma20, row.sma50, row.sma200] : []),
    ])
    .filter((value) => value !== null && value !== undefined && !Number.isNaN(Number(value)))
    .map(Number);

  if (layerState.zones) {
    [...demandZones, ...supplyZones].forEach((zone) => {
      if (zone.low !== null && zone.low !== undefined) priceValues.push(Number(zone.low));
      if (zone.high !== null && zone.high !== undefined) priceValues.push(Number(zone.high));
    });
  }

  if (layerState.targets && rec) {
    const tp1 = rec.sell_targets_if_holding?.take_profit_1;
    const sl = rec.sell_targets_if_holding?.stop_loss;
    const entryLow = rec.entry_buy_range?.[0];
    [tp1, sl, entryLow].forEach((val) => {
      if (val !== null && val !== undefined && !Number.isNaN(Number(val))) priceValues.push(Number(val));
    });
  }

  const rawMin = Math.min(...priceValues);
  const rawMax = Math.max(...priceValues);
  const spread = rawMax - rawMin || 1;
  const minPrice = rawMin - spread * 0.06;
  const maxPrice = rawMax + spread * 0.07;
  const yPrice = (value) => pad.top + (1 - (Number(value) - minPrice) / (maxPrice - minPrice)) * priceH;
  const maxVolume = Math.max(...rows.map((row) => Number(row.volume) || 0), 1);
  const yVolume = (value) => volumeTop + volumeH - (Number(value) / maxVolume) * volumeH;
  const yRsi = (value) => rsiTop + (1 - Math.max(0, Math.min(100, Number(value))) / 100) * rsiH;
  const axisBottom = rsiTop + rsiH;

  // Time axis: evenly spaced ticks across the frame, each with a vertical gridline
  // through all three panels and a date under the RSI panel.
  const tickCount = rows.length >= 6 ? Math.min(7, rows.length) : Math.max(2, rows.length);
  const tickIndices = [];
  for (let i = 0; i < tickCount; i += 1) {
    const index = Math.round((i * (rows.length - 1)) / Math.max(1, tickCount - 1));
    if (!tickIndices.includes(index)) tickIndices.push(index);
  }
  const timeGrid = tickIndices
    .map(
      (index) =>
        `<line x1="${xCenter(index).toFixed(2)}" x2="${xCenter(index).toFixed(2)}" y1="${pad.top}" y2="${axisBottom}" stroke="${p.grid}" stroke-dasharray="2 7" />`,
    )
    .join("");
  const timeAxis = tickIndices
    .map((index, position) => {
      const x = xCenter(index);
      const isFirst = position === 0;
      const isLast = position === tickIndices.length - 1;
      const anchor = isFirst ? "start" : isLast ? "end" : "middle";
      const labelX = isFirst ? pad.left : isLast ? width - pad.right : x;
      return `
        <line x1="${x.toFixed(2)}" x2="${x.toFixed(2)}" y1="${axisBottom}" y2="${axisBottom + 5}" stroke="${p.axisText}" opacity="0.55" />
        <text x="${labelX.toFixed(2)}" y="${axisBottom + 19}" text-anchor="${anchor}" fill="${p.axisText}" font-family="ui-monospace, monospace" font-size="11">${escapeHtml(rows[index].date)}</text>
      `;
    })
    .join("");

  const gridLines = [0, 0.25, 0.5, 0.75, 1]
    .map((ratio) => {
      const y = pad.top + ratio * priceH;
      const value = maxPrice - ratio * (maxPrice - minPrice);
      return `
        <line x1="${pad.left}" x2="${width - pad.right}" y1="${y.toFixed(2)}" y2="${y.toFixed(2)}" stroke="${p.grid}" />
        <text x="${width - pad.right + 10}" y="${(y + 4).toFixed(2)}" fill="${p.axisText}" font-family="ui-monospace, monospace" font-size="11">${money(value, currency)}</text>
      `;
    })
    .join("");

  const zoneRects = layerState.zones
    ? [
        ...demandZones.map((zone) => ({
          ...zone,
          color: p.bullish,
          fill: "rgba(0, 179, 134, 0.12)",
          label: "Demand",
        })),
        ...supplyZones.map((zone) => ({
          ...zone,
          color: p.bearish,
          fill: "rgba(235, 87, 87, 0.12)",
          label: "Supply",
        })),
      ]
        .map((zone) => {
          const startIndex = rows.findIndex((row) => row.date >= zone.date);
          const x = xCenter(startIndex === -1 ? 0 : startIndex) - step / 2;
          const yTop = yPrice(zone.high);
          const yBottom = yPrice(zone.low);
          return `
            <rect x="${x.toFixed(2)}" y="${yTop.toFixed(2)}" width="${(width - pad.right - x).toFixed(2)}" height="${Math.max(4, yBottom - yTop).toFixed(2)}" fill="${zone.fill}" />
            <line x1="${x.toFixed(2)}" x2="${width - pad.right}" y1="${yTop.toFixed(2)}" y2="${yTop.toFixed(2)}" stroke="${zone.color}" stroke-width="1" stroke-dasharray="5 5" opacity="0.68" />
            <text x="${Math.min(width - pad.right - 98, x + 8).toFixed(2)}" y="${(yTop + 13).toFixed(2)}" fill="${zone.color}" font-size="10.5" font-weight="700">${zone.label}</text>
          `;
        })
        .join("")
    : "";

  let targetLines = "";
  if (layerState.targets && rec) {
    const levels = [];
    const tp1 = rec.sell_targets_if_holding?.take_profit_1;
    const sl = rec.sell_targets_if_holding?.stop_loss;
    const buyMid = rec.entry_buy_range ? (Number(rec.entry_buy_range[0]) + Number(rec.entry_buy_range[1])) / 2 : null;
    if (tp1) levels.push({ label: `TP1 ${number(tp1)}`, val: tp1, color: p.bullish });
    if (buyMid) levels.push({ label: `ENTRY ${number(buyMid)}`, val: buyMid, color: p.purple });
    if (sl) levels.push({ label: `SL ${number(sl)}`, val: sl, color: p.bearish });
    targetLines = levels
      .map((lvl) => {
        const y = yPrice(lvl.val);
        if (y < pad.top || y > pad.top + priceH) return "";
        return `
          <line x1="${pad.left}" x2="${width - pad.right}" y1="${y.toFixed(2)}" y2="${y.toFixed(2)}" stroke="${lvl.color}" stroke-width="1.2" stroke-dasharray="4 4" opacity="0.88" />
          <rect x="${pad.left + 6}" y="${(y - 16).toFixed(2)}" width="86" height="15" rx="4" fill="${lvl.color}" />
          <text x="${pad.left + 11}" y="${(y - 5).toFixed(2)}" fill="#FFFFFF" font-family="ui-monospace, monospace" font-size="9.5" font-weight="800">${lvl.label}</text>
        `;
      })
      .join("");
  }

  const volumeBars = rows
    .map((row, index) => {
      const volume = Number(row.volume) || 0;
      const isUp = Number(row.close) >= Number(row.open);
      const y = yVolume(volume);
      const x = xCenter(index) - bodyWidth / 2;
      return `<rect x="${x.toFixed(2)}" y="${y.toFixed(2)}" width="${bodyWidth.toFixed(2)}" height="${Math.max(1, volumeTop + volumeH - y).toFixed(2)}" fill="${isUp ? "rgba(0, 179, 134, 0.36)" : "rgba(235, 87, 87, 0.36)"}" />`;
    })
    .join("");

  const candles = rows
    .map((row, index) => {
      const open = Number(row.open);
      const close = Number(row.close);
      const high = Number(row.high);
      const low = Number(row.low);
      if ([open, close, high, low].some((value) => Number.isNaN(value))) return "";

      const x = xCenter(index);
      const isUp = close >= open;
      const color = isUp ? p.bullish : p.bearish;
      const top = yPrice(Math.max(open, close));
      const bottom = yPrice(Math.min(open, close));
      const bodyH = Math.max(2, bottom - top);
      return `
        <line x1="${x.toFixed(2)}" x2="${x.toFixed(2)}" y1="${yPrice(high).toFixed(2)}" y2="${yPrice(low).toFixed(2)}" stroke="${color}" stroke-width="1.3" />
        <rect x="${(x - bodyWidth / 2).toFixed(2)}" y="${top.toFixed(2)}" width="${bodyWidth.toFixed(2)}" height="${bodyH.toFixed(2)}" rx="1.2" fill="${color}" />
      `;
    })
    .join("");

  const sma20 = layerState.sma ? linePath(rows.map((row) => ({ value: row.sma20 })), xCenter, yPrice) : "";
  const sma50 = layerState.sma ? linePath(rows.map((row) => ({ value: row.sma50 })), xCenter, yPrice) : "";
  const sma200 = layerState.sma ? linePath(rows.map((row) => ({ value: row.sma200 })), xCenter, yPrice) : "";
  const rsiPath = linePath(rows.map((row) => ({ value: row.rsi14 })), xCenter, yRsi);

  const trend = regressionLine(rows);
  const trendPath =
    layerState.trend && trend
      ? `<line x1="${xCenter(0).toFixed(2)}" y1="${yPrice(trend.start).toFixed(2)}" x2="${xCenter(rows.length - 1).toFixed(2)}" y2="${yPrice(trend.end).toFixed(2)}" stroke="${p.purple}" stroke-width="2" stroke-dasharray="8 5" />`
      : "";
  const trendLabel = trend ? (trend.slope >= 0 ? "Uptrend regression bias" : "Downtrend regression bias") : "Trendline unavailable";

  const hits = rows
    .map(
      (_row, index) =>
        `<rect class="candle-hit" data-index="${index}" x="${(pad.left + index * step).toFixed(2)}" y="${pad.top}" width="${Math.max(2, step).toFixed(2)}" height="${(rsiTop + rsiH - pad.top).toFixed(2)}" fill="transparent" />`,
    )
    .join("");

  const first = rows[0];
  const mid = rows[Math.floor(rows.length / 2)];
  const last = rows[rows.length - 1];
  const lastClose = Number(last.close);
  const lastColor = last.close >= last.open ? p.bullish : p.bearish;
  const lastY = yPrice(lastClose);
  const lastRsi = last.rsi14 !== null && last.rsi14 !== undefined ? Number(last.rsi14) : null;
  setOhlcStrip(last, currency);

  els.chart.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${frame.label} candlestick chart">
      <rect x="0" y="0" width="${width}" height="${height}" fill="${p.bg}" />
      <rect x="${pad.left}" y="${pad.top}" width="${plotW}" height="${priceH}" fill="${p.surface}" stroke="${p.border}" />
      <rect x="${pad.left}" y="${volumeTop}" width="${plotW}" height="${volumeH}" fill="${p.surface}" stroke="${p.border}" />
      <rect x="${pad.left}" y="${rsiTop}" width="${plotW}" height="${rsiH}" fill="${p.surface}" stroke="${p.border}" />
      ${gridLines}
      ${timeGrid}
      ${zoneRects}
      ${targetLines}
      ${trendPath}
      ${sma200 ? `<path d="${sma200}" fill="none" stroke="${p.cyan}" stroke-width="1.2" opacity="0.82" stroke-linejoin="round" stroke-linecap="round" />` : ""}
      ${sma50 ? `<path d="${sma50}" fill="none" stroke="${p.warning}" stroke-width="1.3" opacity="0.92" stroke-linejoin="round" stroke-linecap="round" />` : ""}
      ${sma20 ? `<path d="${sma20}" fill="none" stroke="${p.purple}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round" />` : ""}
      ${candles}
      ${volumeBars}
      <line x1="${pad.left}" x2="${width - pad.right}" y1="${yRsi(70).toFixed(2)}" y2="${yRsi(70).toFixed(2)}" stroke="rgba(235, 87, 87, 0.5)" stroke-dasharray="4 4" />
      <line x1="${pad.left}" x2="${width - pad.right}" y1="${yRsi(50).toFixed(2)}" y2="${yRsi(50).toFixed(2)}" stroke="${p.grid}" stroke-dasharray="3 4" />
      <line x1="${pad.left}" x2="${width - pad.right}" y1="${yRsi(30).toFixed(2)}" y2="${yRsi(30).toFixed(2)}" stroke="rgba(0, 179, 134, 0.5)" stroke-dasharray="4 4" />
      ${rsiPath ? `<path d="${rsiPath}" fill="none" stroke="${p.purple}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round" />` : ""}
      <text x="${width - pad.right + 10}" y="${(yRsi(70) + 4).toFixed(2)}" fill="${p.bearish}" font-family="ui-monospace, monospace" font-size="10.5">70</text>
      <text x="${width - pad.right + 10}" y="${(yRsi(30) + 4).toFixed(2)}" fill="${p.bullish}" font-family="ui-monospace, monospace" font-size="10.5">30</text>
      ${lastRsi !== null ? `<text x="${pad.left + 8}" y="${rsiTop + 14}" fill="${p.purple}" font-family="ui-monospace, monospace" font-size="11" font-weight="700">RSI(14): ${number(lastRsi)}</text>` : ""}
      <line x1="${pad.left}" x2="${width - pad.right}" y1="${lastY.toFixed(2)}" y2="${lastY.toFixed(2)}" stroke="${lastColor}" stroke-width="1" stroke-dasharray="5 5" opacity="0.9" />
      <rect x="${width - pad.right + 6}" y="${(lastY - 10).toFixed(2)}" width="82" height="20" rx="4" fill="${lastColor}" />
      <text x="${width - pad.right + 12}" y="${(lastY + 4).toFixed(2)}" fill="#FFFFFF" font-family="ui-monospace, monospace" font-size="11" font-weight="800">${number(lastClose)}</text>
      <text x="${pad.left}" y="${volumeTop - 7}" fill="${p.axisText}" font-size="10.5" font-weight="700">VOLUME</text>
      <text x="${pad.left}" y="${rsiTop - 7}" fill="${p.axisText}" font-size="10.5" font-weight="700">RSI (14)</text>
      <text x="${pad.left}" y="18" fill="${p.purple}" font-size="11.5" font-weight="700">${trendLabel}</text>
      <g transform="translate(${width - 378}, 18)" font-size="11.5" fill="${p.axisText}">
        <circle cx="0" cy="-3" r="4" fill="${p.purple}" /><text x="9" y="1">SMA20</text>
        <circle cx="76" cy="-3" r="4" fill="${p.warning}" /><text x="85" y="1">SMA50</text>
        <circle cx="152" cy="-3" r="4" fill="${p.cyan}" /><text x="161" y="1">SMA200</text>
        <line x1="244" x2="268" y1="-3" y2="-3" stroke="${p.purple}" stroke-width="2" stroke-dasharray="6 4" /><text x="274" y="1">Trend</text>
      </g>
      <g class="crosshair" style="display:none">
        <line class="crosshair-v" x1="0" x2="0" y1="${pad.top}" y2="${rsiTop + rsiH}" stroke="${p.crosshair}" stroke-width="1" stroke-dasharray="4 4" />
        <line class="crosshair-h" x1="${pad.left}" x2="${width - pad.right}" y1="0" y2="0" stroke="${p.crosshair}" stroke-width="1" stroke-dasharray="4 4" />
        <rect class="crosshair-price-bg" x="${width - pad.right + 6}" y="0" width="82" height="20" rx="4" fill="${p.crosshairBadge}" />
        <text class="crosshair-price" x="${width - pad.right + 12}" y="0" fill="${p.crosshairInk}" font-family="ui-monospace, monospace" font-size="11" font-weight="800"></text>
        <rect class="crosshair-date-bg" x="0" y="${axisBottom + 2}" width="84" height="17" rx="4" fill="${p.crosshairBadge}" />
        <text class="crosshair-date" x="0" y="${axisBottom + 15}" fill="${p.crosshairInk}" font-family="ui-monospace, monospace" font-size="11" font-weight="800"></text>
      </g>
      ${timeAxis}
      ${hits}
    </svg>
  `;

  const svg = els.chart.querySelector("svg");
  const crosshair = svg.querySelector(".crosshair");
  const crosshairV = svg.querySelector(".crosshair-v");
  const crosshairH = svg.querySelector(".crosshair-h");
  const crosshairPriceBg = svg.querySelector(".crosshair-price-bg");
  const crosshairPrice = svg.querySelector(".crosshair-price");
  const crosshairDateBg = svg.querySelector(".crosshair-date-bg");
  const crosshairDate = svg.querySelector(".crosshair-date");

  els.chart.querySelectorAll(".candle-hit").forEach((hit) => {
    hit.addEventListener("mousemove", (event) => {
      const index = Number(hit.dataset.index);
      const candle = rows[index];
      const x = xCenter(index);
      const y = yPrice(candle.close);
      crosshair.style.display = "block";
      crosshairV.setAttribute("x1", x.toFixed(2));
      crosshairV.setAttribute("x2", x.toFixed(2));
      crosshairH.setAttribute("y1", y.toFixed(2));
      crosshairH.setAttribute("y2", y.toFixed(2));
      crosshairPriceBg.setAttribute("y", (y - 10).toFixed(2));
      crosshairPrice.setAttribute("y", (y + 4).toFixed(2));
      crosshairPrice.textContent = number(candle.close);
      const dateX = Math.min(width - pad.right - 84, Math.max(pad.left, x - 42));
      crosshairDateBg.setAttribute("x", dateX.toFixed(2));
      crosshairDate.setAttribute("x", (dateX + 8).toFixed(2));
      crosshairDate.textContent = candle.date.slice(2);
      setOhlcStrip(candle, currency);
      showTooltip(event, candle, currency);
    });
    hit.addEventListener("mouseleave", () => {
      crosshair.style.display = "none";
      setOhlcStrip(last, currency);
      hideTooltip();
    });
  });
}

function renderTicket() {
  if (!activeData) return;
  const currency = activeData.currency || "INR";
  const qty = Math.max(1, parseInt(els.ticketQty.value || "1", 10) || 1);
  const entry = Number(els.ticketEntry.value) || Number(activeData.current_price);
  const tp = Number(els.ticketTp.value) || 0;
  const sl = Number(els.ticketSl.value) || 0;

  const grossValue = qty * entry;
  const leverage = activeProduct === "MIS" ? 5 : activeProduct === "MTF" ? 4 : 1;
  const estMargin = grossValue / leverage;
  const profit = tp > entry ? (tp - entry) * qty : 0;
  const risk = entry > sl && sl > 0 ? (entry - sl) * qty : 0;
  const rr = risk > 0 && profit > 0 ? profit / risk : null;

  els.ticketSummary.innerHTML = `
    <div class="ticket-stat">
      <span>Order Value (${activeProduct})</span>
      <strong class="mono">${money(grossValue, currency)}</strong>
    </div>
    <div class="ticket-stat">
      <span>Est. Margin (~${leverage}x)</span>
      <strong class="mono">${money(estMargin, currency)}</strong>
    </div>
    <div class="ticket-stat">
      <span>Projected Gain (${activeVariety})</span>
      <strong class="mono up-text">+${money(profit, currency)}</strong>
    </div>
    <div class="ticket-stat">
      <span>Max Risk · R:R</span>
      <strong class="mono down-text">-${money(risk, currency)}${rr ? ` · 1:${rr.toFixed(1)}` : ""}</strong>
    </div>
  `;
}

function syncTicketDefaults(data) {
  const rec = data.recommendation || {};
  const current = Number(data.current_price);
  const entryMid = rec.entry_buy_range
    ? (Number(rec.entry_buy_range[0]) + Number(rec.entry_buy_range[1])) / 2
    : current;
  const tp1 = rec.sell_targets_if_holding?.take_profit_1 || current * 1.05;
  const sl = rec.sell_targets_if_holding?.stop_loss || current * 0.95;

  els.ticketQty.value = "1";
  els.ticketEntry.value = entryMid.toFixed(2);
  els.ticketTp.value = Number(tp1).toFixed(2);
  els.ticketSl.value = Number(sl).toFixed(2);
  renderTicket();
}

function renderZones(frame, currency) {
  const zones = [
    ...(frame?.demand_zones || []).map((zone) => ({ ...zone, kind: "demand", title: "Demand zone" })),
    ...(frame?.supply_zones || []).map((zone) => ({ ...zone, kind: "supply", title: "Supply zone" })),
  ].sort((a, b) => Math.abs(a.distance_pct || 0) - Math.abs(b.distance_pct || 0));

  els.zoneSubtitle.textContent = `${frame.label} zone map`;
  els.zoneGrid.innerHTML = zones.length
    ? zones
        .slice(0, 6)
        .map(
          (zone) => `
            <div class="zone-card ${zone.kind}">
              <span>${zone.title}</span>
              <strong class="mono">${money(zone.low, currency)} – ${money(zone.high, currency)}</strong>
              <p class="mono">${escapeHtml(zone.date)} · str ${number(zone.strength)} · ${zone.touches}t · ${pct(zone.distance_pct, true)}</p>
            </div>
          `,
        )
        .join("")
    : `<div class="zone-card"><span>Zone map</span><strong>No clean zones</strong><p>This timeframe does not have enough clustered pivots yet.</p></div>`;
}

function scoreChip(label, value) {
  const numeric = Number(value);
  const mood = numeric >= 2 ? "positive" : numeric < 0 ? "negative" : "";
  return `<span class="score-chip mono ${mood}">${escapeHtml(label)} ${number(value)}</span>`;
}

function watchCard(item, index, mode) {
  const currency = item.currency || "INR";
  const notes = mode === "long_term" ? item.long_notes : item.short_notes;
  const primaryScore =
    mode === "long_term"
      ? item.long_score
      : mode === "balanced"
        ? item.combined_score
        : item.short_score;
  const entry = item.entry_buy_range
    ? `${money(item.entry_buy_range[0], currency)} – ${money(item.entry_buy_range[1], currency)}`
    : "Wait";
  const actionClass = `watch-action-${String(item.action || "hold").toLowerCase()}`;
  return `
    <article class="watch-card" data-symbol="${escapeHtml(item.symbol)}" tabindex="0" role="button">
      <div class="watch-card-head">
        <div>
          <h4>${escapeHtml(item.symbol.replace(/\.(NS|BO)$/, ""))}</h4>
          <p class="company">${escapeHtml(item.company_name)}</p>
        </div>
        <div class="rank-pill mono">#${index + 1}</div>
      </div>
      <div class="watch-price">
        <div><span>Price</span><strong class="mono">${money(item.current_price, currency)}</strong></div>
        <div><span>Action</span><strong class="${actionClass}">${escapeHtml(item.action)}</strong></div>
        <div><span>Entry</span><strong class="mono">${entry}</strong></div>
        <div><span>Target / SL</span><strong class="mono">${money(item.target, currency)} / ${money(item.stop_loss, currency)}</strong></div>
      </div>
      <div class="watch-score-row">
        ${scoreChip("Rank", primaryScore)}
        ${scoreChip("ST", item.short_score)}
        ${scoreChip("LT", item.long_score)}
      </div>
      <div class="watch-notes">
        <span>Why it ranks</span>
        ${(notes || []).slice(0, 2).map((note) => `<p>${escapeHtml(note)}</p>`).join("")}
      </div>
    </article>
  `;
}

function setChartFullscreen(force) {
  const panel = els.chart ? els.chart.closest(".chart-panel") : null;
  if (!panel) return;
  const next = typeof force === "boolean" ? force : !panel.classList.contains("is-fullscreen");
  panel.classList.toggle("is-fullscreen", next);
  document.body.classList.toggle("chart-fullscreen-open", next);
  if (els.chartFullscreenBtn) {
    els.chartFullscreenBtn.textContent = next ? "✕ Exit full screen" : "⤢ Full screen";
    els.chartFullscreenBtn.setAttribute("aria-pressed", next ? "true" : "false");
    els.chartFullscreenBtn.title = next ? "Exit full screen (Esc)" : "Full screen (F)";
  }
}

// ---------------------------------------------------------------- Day Trade tab
let dayTradeLoaded = false;
let dayTradePlan = null;
const dtEls = {
  scanBtn: document.querySelector("#dt-scan-btn"),
  scanGrid: document.querySelector("#dt-scan-grid"),
  scanStatus: document.querySelector("#dt-scan-status"),
  symbol: document.querySelector("#dt-symbol"),
  budget: document.querySelector("#dt-budget"),
  maxLoss: document.querySelector("#dt-maxloss"),
  stop: document.querySelector("#dt-stop"),
  target: document.querySelector("#dt-target"),
  planBtn: document.querySelector("#dt-plan-btn"),
  planStatus: document.querySelector("#dt-plan-status"),
  planGrid: document.querySelector("#dt-plan-grid"),
  odds: document.querySelector("#dt-odds"),
  size: document.querySelector("#dt-size"),
  risk: document.querySelector("#dt-risk"),
  notes: document.querySelector("#dt-notes"),
  paperLogBtn: document.querySelector("#dt-paper-log-btn"),
  paperTable: document.querySelector("#dt-paper-table"),
  paperStatus: document.querySelector("#dt-paper-status"),
};

const dtMoney = (value) =>
  value === null || value === undefined
    ? "—"
    : `₹${Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
const dtNum = (value) => (value === null || value === undefined ? "—" : Number(value).toFixed(2));

async function loadDayTradeScan() {
  if (!dtEls.scanGrid) return;
  dtEls.scanStatus.textContent = "Scanning daily setups…";
  try {
    const response = await apiFetch("/api/daytrade/scan?limit=24");
    const data = await parseJsonResponse(response, "Day trade scan failed");
    dtEls.scanStatus.textContent = `${data.hits} setup${data.hits === 1 ? "" : "s"} in ${data.scanned} symbols · ${data.source || "daily closes"}`;
    if (!(data.results || []).length) {
      dtEls.scanGrid.innerHTML = '<p class="watchlist-hint">No daily setups right now. The scanner reads daily closes, so quiet days come back empty.</p>';
      return;
    }
    dtEls.scanGrid.innerHTML = data.results
      .map((row) => {
        const changeClass = (row.change_pct || 0) >= 0 ? "up" : "down";
        const change = row.change_pct === null || row.change_pct === undefined ? "—" : `${row.change_pct.toFixed(2)}%`;
        const pills = (row.setups || [])
          .map((setup) => `<span class="dt-setup-pill">${escapeHtml(String(setup.setup).replace(/_/g, " "))}</span>`)
          .join("");
        return `<button type="button" class="level-card dt-scan-card" data-dt-symbol="${escapeHtml(row.symbol)}">
            <div class="level-top"><span>${escapeHtml(row.ticker)}</span><em class="mono ${changeClass}">${change}</em></div>
            <strong class="mono">${dtMoney(row.price)} · RSI ${row.rsi ?? "—"}</strong>
            <div class="dt-setup-row">${pills}</div>
          </button>`;
      })
      .join("");
    dtEls.scanGrid.querySelectorAll("[data-dt-symbol]").forEach((card) => {
      card.addEventListener("click", () => {
        dtEls.symbol.value = card.dataset.dtSymbol;
        buildDayTradePlan();
      });
    });
  } catch (error) {
    dtEls.scanStatus.textContent = `Scan failed: ${error.message}`;
  }
}

async function buildDayTradePlan() {
  if (!dtEls.planBtn || !dtEls.symbol) return;
  const symbol = (dtEls.symbol.value || "").trim();
  if (!symbol) {
    dtEls.planStatus.textContent = "Enter an NSE/BSE symbol or name first.";
    return;
  }
  const params = new URLSearchParams({
    symbol,
    budget: dtEls.budget?.value || "100000",
    max_loss: dtEls.maxLoss?.value || "1000",
    stop: dtEls.stop?.value || "or_mid",
    target_r: dtEls.target?.value || "2",
  });
  dtEls.planBtn.disabled = true;
  dtEls.planStatus.textContent = `Building the pre-trade plan for ${symbol}…`;
  try {
    const response = await apiFetch(`/api/daytrade/plan?${params.toString()}`);
    const data = await parseJsonResponse(response, "Could not build plan");
    renderDayTradePlan(data);
  } catch (error) {
    dtEls.planStatus.textContent = `Could not build the plan: ${error.message}`;
  } finally {
    dtEls.planBtn.disabled = false;
  }
}

function renderDayTradePlan(data) {
  dayTradePlan = data;
  const plan = data.plan;
  const entry = data.entry || {};
  const or = data.opening_range || {};
  const session = data.session_date ? `session ${data.session_date}${data.market_open ? " · live" : " · last completed"}` : "";
  dtEls.planStatus.textContent = `${data.symbol} · ${session} · ${data.session_bars} five-minute bars`;

  const cards = [
    { label: "Opening Range", value: `${dtNum(or.low)} – ${dtNum(or.high)}`, delta: `mid ${dtNum(or.mid)}` },
    {
      label: "Entry",
      value: entry.state === "triggered" ? dtNum(entry.price) : String(entry.state || "—").toUpperCase(),
      delta: entry.time ? `${entry.time} IST · ${entry.detail || ""}` : entry.detail || "",
    },
    {
      label: "Stop",
      value: plan ? dtNum(plan.stop) : "—",
      delta: plan ? `${plan.stop_rule} · risk ${dtNum(plan.risk_per_share)}/share` : "no entry yet",
    },
    {
      label: "Target",
      value: plan ? dtNum(plan.target) : "—",
      delta: plan ? `${plan.rr}R · flat by ${plan.flat_by} IST` : "no entry yet",
    },
  ];
  dtEls.planGrid.innerHTML = cards
    .map(
      (card) => `<div class="level-card">
        <div class="level-top"><span>${escapeHtml(card.label)}</span><em class="level-delta mono">${escapeHtml(card.delta)}</em></div>
        <strong class="mono">${escapeHtml(card.value)}</strong>
      </div>`,
    )
    .join("");

  const machine = data.time_machine || {};
  if (machine.available) {
    const rows = [
      ["Target first", machine.target_first_pct],
      ["Stop first", machine.stop_first_pct],
      ["Open at close", machine.open_at_close_pct],
    ];
    const history = machine.history && machine.history.fired
      ? ` · same rule fired ${machine.history.fired}× earlier, ${machine.history.hit_rate_pct ?? "—"}% hit the target`
      : "";
    dtEls.odds.innerHTML = `<div class="panel-head"><div>
        <h3>Time Machine</h3>
        <p>${Number(machine.replays).toLocaleString("en-IN")} replays from ${machine.sessions} past sessions · seed ${machine.seed}</p>
      </div></div>
      <div class="dt-odds-rows">${rows
        .map(
          ([label, value]) => `<div class="dt-odds-row">
            <span>${label}</span>
            <div class="dt-odds-track"><div class="dt-odds-fill" style="width:${Math.max(0, Math.min(100, Number(value) || 0))}%"></div></div>
            <strong class="mono">${Number(value).toFixed(1)}%</strong>
          </div>`,
        )
        .join("")}</div>
      <p class="dt-verdict">${escapeHtml(machine.verdict || "")}${escapeHtml(history)}</p>`;
  } else {
    dtEls.odds.innerHTML = `<p class="watchlist-hint">Time Machine unavailable: ${escapeHtml(machine.reason || "no triggered entry yet")}</p>`;
  }

  const sizing = data.sizing;
  const metrics = [
    ["Shares", sizing ? String(sizing.shares) : "—"],
    ["Capital", sizing ? dtMoney(sizing.capital) : "—"],
    ["Loss at stop", sizing ? dtMoney(sizing.loss_at_stop) : "—"],
    ["Binding limit", sizing ? sizing.binding : "—"],
  ];
  dtEls.size.innerHTML = metrics
    .map(
      ([label, value]) => `<div class="level-card"><div class="level-top"><span>${label}</span></div><strong class="mono">${escapeHtml(value)}</strong></div>`,
    )
    .join("");

  const risk = data.risk || {};
  const verdictClass = risk.verdict === "PASS" ? "pass" : "block";
  dtEls.risk.innerHTML = `<p class="dt-risk-verdict ${verdictClass}">${escapeHtml(risk.verdict || "—")}${risk.reason ? ` · ${escapeHtml(risk.reason)}` : ""}</p>` +
    (risk.checks || [])
      .map(
        (check) => `<div class="dt-check ${check.ok ? "" : "bad"}">${check.ok ? "✓" : "✕"} ${escapeHtml(check.rule)} — ${escapeHtml(check.detail)}</div>`,
      )
      .join("");

  const notes = [...(data.notes || []), ...(data.warnings || [])];
  dtEls.notes.innerHTML = notes.map((note) => `<p class="dt-verdict">${escapeHtml(note)}</p>`).join("");

  if (dtEls.paperLogBtn) dtEls.paperLogBtn.disabled = !(plan && sizing && sizing.shares > 0);
  if (dtEls.paperStatus && data.paper) {
    dtEls.paperStatus.textContent = `${data.paper.trades_today}/${data.paper.max_trades_per_day} trades today · realised ${dtMoney(
      data.paper.realized_pnl_today,
    )} · ${data.paper.open_trades} open`;
  }
}

async function loadPaperTrades() {
  if (!dtEls.paperTable) return;
  try {
    const response = await apiFetch("/api/daytrade/paper?limit=10");
    const data = await parseJsonResponse(response, "Could not load paper log");
    const trades = data.trades || [];
    const stats = data.stats || {};
    if (dtEls.paperStatus && !dayTradePlan) {
      dtEls.paperStatus.textContent = `${stats.trades_today ?? 0} trades today · realised ${dtMoney(
        stats.realized_pnl_today,
      )} · ${stats.open_trades ?? 0} open · ${dtMoney(stats.open_capital)} at risk`;
    }
    if (!trades.length) {
      dtEls.paperTable.innerHTML =
        '<p class="watchlist-hint">No paper trades yet. Build a plan, then log it — the risk checks read this log.</p>';
      return;
    }
    const rows = trades
      .map((trade) => {
        const hasPnl = trade.pnl !== null && trade.pnl !== undefined;
        const pnl = hasPnl ? `${trade.pnl >= 0 ? "+" : ""}${dtMoney(trade.pnl)}` : "—";
        const pnlClass = hasPnl ? (trade.pnl >= 0 ? "good" : "bad") : "";
        const action =
          trade.status === "open"
            ? `<input type="number" class="dt-exit mono" data-dt-exit="${trade.id}" step="0.05" placeholder="exit" />
               <button type="button" class="link-btn" data-dt-close="${trade.id}">Close</button>`
            : `<span class="mono">${dtNum(trade.exit_price)}</span>`;
        return `<tr>
          <td class="mono">${escapeHtml(trade.symbol)}</td>
          <td class="mono">${trade.shares}</td>
          <td class="mono">${dtNum(trade.entry)}</td>
          <td class="mono">${dtNum(trade.stop)}</td>
          <td>${trade.status}</td>
          <td class="mono ${pnlClass}">${pnl}</td>
          <td>${action}</td>
        </tr>`;
      })
      .join("");
    dtEls.paperTable.innerHTML = `<table class="dt-table">
        <thead><tr><th>Symbol</th><th>Qty</th><th>Entry</th><th>Stop</th><th>Status</th><th>P&amp;L</th><th>Exit</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>`;
    dtEls.paperTable.querySelectorAll("[data-dt-close]").forEach((button) => {
      button.addEventListener("click", () => {
        const id = button.dataset.dtClose;
        const input = dtEls.paperTable.querySelector(`[data-dt-exit="${id}"]`);
        closePaperTrade(id, input ? input.value : "");
      });
    });
  } catch (error) {
    if (dtEls.paperTable) {
      dtEls.paperTable.innerHTML = `<p class="watchlist-hint">Paper log unavailable: ${escapeHtml(error.message)}</p>`;
    }
  }
}

async function logPaperTrade() {
  if (!dayTradePlan || !dayTradePlan.plan || !dayTradePlan.sizing) return;
  const body = {
    symbol: dayTradePlan.symbol,
    shares: dayTradePlan.sizing.shares,
    entry: dayTradePlan.plan.entry,
    stop: dayTradePlan.plan.stop,
    target: dayTradePlan.plan.target,
  };
  try {
    const response = await apiFetch("/api/daytrade/paper", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    await parseJsonResponse(response, "Could not log trade");
    await loadPaperTrades();
    await buildDayTradePlan();
  } catch (error) {
    if (dtEls.paperStatus) dtEls.paperStatus.textContent = `Could not log the trade: ${error.message}`;
  }
}

async function closePaperTrade(id, exitPrice) {
  const price = Number(exitPrice);
  if (!price || price <= 0) {
    if (dtEls.paperStatus) dtEls.paperStatus.textContent = "Enter an exit price for that trade first.";
    return;
  }
  try {
    const response = await apiFetch("/api/daytrade/paper/close", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: Number(id), exit_price: price }),
    });
    await parseJsonResponse(response, "Could not close trade");
    await loadPaperTrades();
    await buildDayTradePlan();
  } catch (error) {
    if (dtEls.paperStatus) dtEls.paperStatus.textContent = `Could not close the trade: ${error.message}`;
  }
}

if (dtEls.paperLogBtn) dtEls.paperLogBtn.addEventListener("click", logPaperTrade);
if (dtEls.scanBtn) dtEls.scanBtn.addEventListener("click", loadDayTradeScan);
if (els.chartFullscreenBtn) els.chartFullscreenBtn.addEventListener("click", () => setChartFullscreen());
if (dtEls.planBtn) dtEls.planBtn.addEventListener("click", buildDayTradePlan);
if (dtEls.symbol) {
  dtEls.symbol.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      buildDayTradePlan();
    }
  });
}

function updateRibbonVisibility() {
  if (!els.stockRibbon) return;
  const showOnTab = activePlatformTab === "technicals" || activePlatformTab === "fundamentals" || activePlatformTab === "news";
  els.stockRibbon.classList.toggle("hidden", !(showOnTab && activeData));
}

function switchPlatformTab(tabName) {
  const valid = new Set(["terminal", "watchlist", "daytrade", "technicals", "fundamentals", "news", "system"]);
  const target = valid.has(tabName) ? tabName : "terminal";
  activePlatformTab = target;
  setChartFullscreen(false);
  if (target === "daytrade" && !dayTradeLoaded) {
    dayTradeLoaded = true;
    loadDayTradeScan();
    loadPaperTrades();
  }

  navTabs.forEach((btn) => {
    const isActive = btn.dataset.tab === target;
    btn.classList.toggle("active", isActive);
    btn.setAttribute("aria-selected", isActive ? "true" : "false");
  });

  tabViews.forEach((view) => {
    const isActive = view.dataset.view === target;
    view.classList.toggle("hidden", !isActive);
    view.classList.toggle("active", isActive);
  });

  localStorage.setItem("dhan_active_tab", target);
  if (window.location.hash !== `#${target}`) {
    history.replaceState(null, "", `#${target}`);
  }
  updateRibbonVisibility();

  if (target === "watchlist") {
    loadPinnedWatchlist();
    if (!watchlistData) {
      loadWatchlist(false);
    }
  } else if (target === "system") {
    syncBackendUi();
    refreshCacheStats();
    loadRecentSearches();
    loadDhanStatus();
  }
}

function renderSavedWatchlist() {
  if (els.savedWatchCount) {
    els.savedWatchCount.textContent = String(savedWatchlistItems.length);
    els.savedWatchCount.classList.toggle("hidden", savedWatchlistItems.length === 0);
  }
  if (els.savedWatchlistMeta) {
    els.savedWatchlistMeta.textContent = `${savedWatchlistItems.length} saved`;
  }
  if (!els.savedWatchlistGrid) return;

  if (!savedWatchlistItems.length) {
    els.savedWatchlistGrid.innerHTML = `<p class="empty">No pinned instruments yet. Click <strong>+</strong> in search or <strong>+ Watchlist</strong> on Terminal.</p>`;
    return;
  }

  els.savedWatchlistGrid.innerHTML = savedWatchlistItems
    .map(
      (item) => `
        <div class="saved-card" data-saved-symbol="${escapeHtml(item.symbol)}" tabindex="0" role="button">
          <div class="saved-card-meta">
            <div class="symbol-row">
              <strong class="mono">${escapeHtml(item.ticker || item.symbol)}</strong>
              <span class="search-tag exch">${escapeHtml(item.exchange || "NSE")}</span>
            </div>
            <span>${escapeHtml(item.name || item.symbol)}</span>
          </div>
          <button
            type="button"
            class="saved-remove-btn"
            data-remove-symbol="${escapeHtml(item.symbol)}"
            title="Remove from saved watchlist"
            aria-label="Remove ${escapeHtml(item.ticker || item.symbol)}"
          >×</button>
        </div>
      `,
    )
    .join("");

  els.savedWatchlistGrid.querySelectorAll("[data-remove-symbol]").forEach((btn) => {
    btn.addEventListener("click", (event) => {
      event.stopPropagation();
      const sym = btn.dataset.removeSymbol;
      const found = savedWatchlistItems.find((i) => i.symbol === sym);
      if (found) togglePinnedWatchlistItem(found);
    });
  });

  els.savedWatchlistGrid.querySelectorAll(".saved-card[data-saved-symbol]").forEach((card) => {
    const openItem = () => {
      const sym = card.dataset.savedSymbol;
      els.stock.value = sym.startsWith("^") ? sym : sym.replace(/\.(NS|BO)$/, "");
      switchPlatformTab("terminal");
      runAnalysis(false);
    };
    card.addEventListener("click", openItem);
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openItem();
      }
    });
  });
}

function syncHeroPinButton() {
  if (!els.heroPinBtn || !activeData) return;
  const isPinned = pinnedWatchlist.has(activeData.symbol);
  els.heroPinBtn.classList.toggle("pinned", isPinned);
  els.heroPinBtn.textContent = isPinned ? "✓ In Watchlist" : "+ Watchlist";
}

function renderWatchlist() {
  if (!watchlistData) return;
  watchlistTabs.forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.watchlist === activeWatchlist);
  });

  const list = watchlistData[activeWatchlist] || [];
  els.watchlistGrid.innerHTML = list.length
    ? list.map((item, index) => watchCard(item, index, activeWatchlist)).join("")
    : `<article class="watch-card"><h4>No setups found</h4><p class="company">Try refreshing after market data is available.</p></article>`;

  els.watchlistGrid.querySelectorAll(".watch-card[data-symbol]").forEach((card) => {
    const loadSymbol = () => {
      els.stock.value = card.dataset.symbol.replace(/\.(NS|BO)$/, "");
      switchPlatformTab("terminal");
      runAnalysis(false);
    };
    card.addEventListener("click", loadSymbol);
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        loadSymbol();
      }
    });
  });
}

async function loadWatchlist(force = false) {
  if (!els.watchlistGrid) return;
  els.watchlistStatus.textContent = force
    ? "Refreshing live watchlist across NSE universe..."
    : "Loading ranked short-term and long-term setups...";
  els.refreshWatchlist.disabled = true;
  try {
    const params = new URLSearchParams({
      ssl: "auto",
      limit: "8",
      refresh: force ? "1" : "0",
    });
    const response = await apiFetch(`/api/watchlist?${params.toString()}`);
    const data = await parseJsonResponse(response, "Watchlist scan failed");
    watchlistData = data;
    renderWatchlist();
    setSourceBadge(els.watchlistCacheBadge, data.cache || { hit: Boolean(data.cached), source: data.cached ? "sqlite" : "live" });
    els.watchlistStatus.textContent = `${data.analyzed_count}/${data.universe_count} stocks ranked at ${data.generated_at}`;
    refreshCacheStats();
  } catch (error) {
    els.watchlistStatus.textContent = error.message || String(error);
    els.watchlistGrid.innerHTML = `<article class="watch-card"><h4>Watchlist unavailable</h4><p class="company">${escapeHtml(error.message || String(error))}</p></article>`;
  } finally {
    els.refreshWatchlist.disabled = false;
  }
}

function renderChartPane() {
  if (!activeData) return;
  const currency = activeData.currency || "INR";
  const frame = activeData.timeframe_charts?.[activeTimeframe] || {
    label: "Daily",
    candles: activeData.chart_data || [],
    demand_zones: activeData.technicals?.demand_zones || [],
    supply_zones: activeData.technicals?.supply_zones || [],
  };

  timeframeTabs.forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.timeframe === activeTimeframe);
  });
  els.chartSubtitle.textContent = `${frame.label} candles · ${frame.candles?.length || 0} bars · Demand/Supply & RSI(14)`;
  drawCandlestickChart(frame, currency, activeData.recommendation);
  renderZones(frame, currency);
}

function renderScoreBars(scoring) {
  const rows = [
    { label: "Fundamentals", value: Number(scoring.fundamental_score ?? 0), min: -6, max: 8 },
    { label: "Technicals", value: Number(scoring.technical_score ?? 0), min: -6, max: 8 },
    { label: "Combined Weighted", value: Number(scoring.combined_weighted_score ?? 0), min: -6, max: 8 },
  ];
  els.scoreBars.innerHTML = rows
    .map((row) => {
      const pctWidth = Math.max(6, Math.min(100, ((row.value - row.min) / (row.max - row.min)) * 100));
      const tone = row.value >= 1.5 ? "pos" : row.value <= -1 ? "neg" : "mid";
      return `
        <div class="score-row">
          <div class="score-row-head">
            <span>${escapeHtml(row.label)}</span>
            <b class="mono">${number(row.value)}</b>
          </div>
          <div class="score-track">
            <div class="score-fill ${tone}" style="width:${pctWidth.toFixed(1)}%"></div>
          </div>
        </div>
      `;
    })
    .join("");
}

function render(data) {
  activeData = data;
  const rec = data.recommendation;
  const tech = data.technicals;
  const fund = data.fundamentals;
  const hist = data.historical_movements || {};
  const returns = hist.returns || {};
  const week52 = hist.week_52 || {};
  const currency = data.currency || "INR";
  const current = Number(data.current_price);

  resultEl.classList.remove("hidden");

  const symbolText = String(data.symbol || "");
  const exchange = symbolText.endsWith(".BO") ? "BSE" : "NSE";
  els.exchangeBadge.textContent = exchange;
  els.symbol.textContent = symbolText;
  els.company.textContent = data.company_name;
  els.price.textContent = money(current, currency);

  const dailyCandles = data.timeframe_charts?.daily?.candles || data.chart_data || [];
  if (dailyCandles.length >= 2) {
    const prevClose = Number(dailyCandles[dailyCandles.length - 2].close);
    const diff = current - prevClose;
    const diffPct = prevClose ? diff / prevClose : null;
    els.dayChange.className = `day-change mono ${diff >= 0 ? "up" : "down"}`;
    els.dayChange.textContent = `${diff >= 0 ? "+" : ""}${number(diff)} (${pct(diffPct, true)}) 1D`;
    els.dayChange.classList.remove("hidden");
  } else {
    els.dayChange.classList.add("hidden");
  }

  const returnKeys = [
    ["1W", returns["1w"]],
    ["1M", returns["1m"]],
    ["3M", returns["3m"]],
    ["1Y", returns["1y"]],
  ];
  els.returnPills.innerHTML = returnKeys
    .filter(([, val]) => val !== null && val !== undefined)
    .map(([label, val]) => {
      const cls = Number(val) >= 0 ? "up" : "down";
      return `<span class="ret-pill mono ${cls}">${label} ${pct(val, true)}</span>`;
    })
    .join("");

  if (week52.low && week52.high && week52.high > week52.low) {
    const pos = Math.max(0, Math.min(100, ((current - week52.low) / (week52.high - week52.low)) * 100));
    els.rangeLow.textContent = money(week52.low, currency);
    els.rangeHigh.textContent = money(week52.high, currency);
    els.rangePosLabel.textContent = `${pos.toFixed(0)}% of 52W range (${pct(week52.distance_from_high, true)} from high)`;
    els.rangeFill.style.width = `${pos.toFixed(1)}%`;
    els.rangeMarker.style.left = `${pos.toFixed(1)}%`;
    els.range52w.classList.remove("hidden");
  } else {
    els.range52w.classList.add("hidden");
  }

  els.action.textContent = rec.action;
  els.confidence.textContent = rec.confidence;
  els.actionCard.className = `action-card ${String(rec.action).toLowerCase()}`;
  renderScoreBars(data.scoring || {});

  if (rec.entry_buy_range) {
    els.buyRange.textContent = `${money(rec.entry_buy_range[0], currency)} – ${money(rec.entry_buy_range[1], currency)}`;
    const entryMid = (Number(rec.entry_buy_range[0]) + Number(rec.entry_buy_range[1])) / 2;
    const d = pctDiff(entryMid, current);
    els.buyDelta.textContent = d !== null ? `${pct(d, true)} vs LTP` : "";
    els.buyDelta.className = "level-delta mono neutral";
  } else {
    els.buyRange.textContent = "Avoid fresh buy";
    els.buyDelta.textContent = "Wait for setup";
    els.buyDelta.className = "level-delta mono down";
  }

  const holdHigh = rec.hold_target_3_6m?.[1];
  els.holdTarget.textContent = `${money(rec.hold_target_3_6m[0], currency)} – ${money(holdHigh, currency)}`;
  const holdD = pctDiff(holdHigh, current);
  els.holdDelta.textContent = holdD !== null ? `${pct(holdD, true)} upside` : "";
  els.holdDelta.className = `level-delta mono ${holdD >= 0 ? "up" : "down"}`;

  const tp1 = rec.sell_targets_if_holding.take_profit_1;
  const tp2 = rec.sell_targets_if_holding.take_profit_2;
  els.takeProfit.textContent = `${money(tp1, currency)} / ${money(tp2, currency)}`;
  const tpD = pctDiff(tp2, current);
  els.tpDelta.textContent = tpD !== null ? `${pct(tpD, true)} max` : "";
  els.tpDelta.className = `level-delta mono ${tpD >= 0 ? "up" : "down"}`;

  const sl = rec.sell_targets_if_holding.stop_loss;
  els.stopLoss.textContent = money(sl, currency);
  const slD = pctDiff(sl, current);
  const rr = tp1 && sl && current > sl ? (tp1 - current) / (current - sl) : null;
  els.slDelta.textContent = slD !== null ? `${pct(slD, true)}${rr ? ` · R:R ${rr.toFixed(1)}` : ""}` : "";
  els.slDelta.className = "level-delta mono down";

  syncTicketDefaults(data);
  syncHeroPinButton();
  renderChartPane();

  // Populate compact Active Stock Ribbon for non-Terminal tabs
  els.ribbonExchange.textContent = exchange;
  els.ribbonSymbol.textContent = symbolText;
  els.ribbonCompany.textContent = data.company_name;
  els.ribbonPrice.textContent = money(current, currency);
  if (dailyCandles.length >= 2) {
    const prevClose = Number(dailyCandles[dailyCandles.length - 2].close);
    const diff = current - prevClose;
    const diffPct = prevClose ? diff / prevClose : null;
    els.ribbonChange.className = `day-change mono ${diff >= 0 ? "up" : "down"}`;
    els.ribbonChange.textContent = `${diff >= 0 ? "+" : ""}${number(diff)} (${pct(diffPct, true)})`;
    els.ribbonChange.classList.remove("hidden");
  } else {
    els.ribbonChange.classList.add("hidden");
  }
  els.ribbonAction.textContent = rec.action;
  els.ribbonAction.className = `ribbon-action ${String(rec.action).toLowerCase()}`;
  updateRibbonVisibility();

  // Populate Terminal sidebar mini key levels
  if (els.terminalLevelsMini) {
    els.terminalLevelsMini.innerHTML = [
      metric(
        "Nearest Demand",
        tech.nearest_demand_zone
          ? `${money(tech.nearest_demand_zone.low, currency)} – ${money(tech.nearest_demand_zone.high, currency)}`
          : "N/A",
        "up-text",
      ),
      metric(
        "Nearest Supply",
        tech.nearest_supply_zone
          ? `${money(tech.nearest_supply_zone.low, currency)} – ${money(tech.nearest_supply_zone.high, currency)}`
          : "N/A",
        "down-text",
      ),
      metric("60D Support", money(tech.support_60d, currency)),
      metric("60D Resistance", money(tech.resistance_60d, currency)),
    ].join("");
  }

  const rsiTone = tech.rsi14 >= 70 ? "down-text" : tech.rsi14 <= 30 ? "up-text" : "";
  const macdTone = tech.macd > tech.macd_signal ? "up-text" : "down-text";
  els.technicalGrid.innerHTML = [
    metric("SMA 20", money(tech.sma20, currency)),
    metric("SMA 50", money(tech.sma50, currency)),
    metric("SMA 200", money(tech.sma200, currency)),
    metric("RSI (14)", number(tech.rsi14), rsiTone),
    metric("MACD / Signal", `${number(tech.macd)} / ${number(tech.macd_signal)}`, macdTone),
    metric("ATR (14) / Pivot", `${number(tech.atr14)} / ${money(tech.pivot, currency)}`),
    metric("Support / Resistance", `${money(tech.support_60d, currency)} / ${money(tech.resistance_60d, currency)}`),
    metric("Volume / 20D Avg", `${compact(tech.volume)} / ${compact(tech.volume_20_avg)}`),
    metric(
      "Nearest Demand",
      tech.nearest_demand_zone
        ? `${money(tech.nearest_demand_zone.low, currency)} – ${money(tech.nearest_demand_zone.high, currency)}`
        : "N/A",
    ),
    metric(
      "Nearest Supply",
      tech.nearest_supply_zone
        ? `${money(tech.nearest_supply_zone.low, currency)} – ${money(tech.nearest_supply_zone.high, currency)}`
        : "N/A",
    ),
  ].join("");

  els.fundamentalGrid.innerHTML = [
    metric("Market Cap", compact(fund.market_cap)),
    metric("Trailing PE", number(fund.trailing_pe)),
    metric("Forward PE", number(fund.forward_pe), "", forwardEstimateNote(fund)),
    metric("Price to Book", number(fund.price_to_book)),
    metric("Dividend Yield", fund.dividend_yield !== null && fund.dividend_yield !== undefined ? `${number(fund.dividend_yield)}%` : "N/A"),
    metric("Debt to Equity", number(fund.debt_to_equity)),
    metric("Current Ratio", number(fund.current_ratio)),
    metric("ROE", pct(fund.return_on_equity), fund.return_on_equity >= 0.15 ? "up-text" : ""),
    metric("ROA", pct(fund.return_on_assets)),
    metric("Profit Margin", pct(fund.profit_margin), fund.profit_margin >= 0.1 ? "up-text" : ""),
    metric("Operating Margin", pct(fund.operating_margin)),
    metric("Revenue Growth", pct(fund.revenue_growth, true), fund.revenue_growth > 0 ? "up-text" : fund.revenue_growth < 0 ? "down-text" : ""),
    metric("Earnings Growth", pct(fund.earnings_growth, true), fund.earnings_growth > 0 ? "up-text" : fund.earnings_growth < 0 ? "down-text" : ""),
    metric("Book Value", money(fund.book_value, currency)),
    metric("EPS (TTM)", money(fund.eps_trailing, currency)),
    metric("EPS (Forward)", money(fund.eps_forward, currency), "", forwardEstimateNote(fund)),
  ].join("");

  const bestDay = hist.best_day;
  const worstDay = hist.worst_day;
  els.movementGrid.innerHTML = [
    metric("1W Return", pct(returns["1w"], true), returns["1w"] >= 0 ? "up-text" : "down-text"),
    metric("1M Return", pct(returns["1m"], true), returns["1m"] >= 0 ? "up-text" : "down-text"),
    metric("3M Return", pct(returns["3m"], true), returns["3m"] >= 0 ? "up-text" : "down-text"),
    metric("6M Return", pct(returns["6m"], true), returns["6m"] >= 0 ? "up-text" : "down-text"),
    metric("1Y Return", pct(returns["1y"], true), returns["1y"] >= 0 ? "up-text" : "down-text"),
    metric("52W High / Low", `${money(week52.high, currency)} / ${money(week52.low, currency)}`),
    metric("Annual Volatility", pct(hist.annualized_volatility)),
    metric("Max Drawdown", pct(hist.max_drawdown), "down-text"),
    metric("Best Day", bestDay ? `${pct(bestDay.return, true)} (${bestDay.date})` : "N/A", "up-text"),
    metric("Worst Day", worstDay ? `${pct(worstDay.return, true)} (${worstDay.date})` : "N/A", "down-text"),
  ].join("");

  const fNotes = data.scoring.fundamental_notes || [];
  const tNotes = data.scoring.technical_notes || [];
  const fundGroupHtml = `
    <div class="note-group">
      <h4>Fundamentals Score: <span class="mono">${data.scoring.fundamental_score}</span></h4>
      ${fNotes.map((note) => `<div class="note-item"><span class="note-dot"></span><span>${escapeHtml(note)}</span></div>`).join("")}
    </div>
  `;
  const techGroupHtml = `
    <div class="note-group">
      <h4>Technicals Score: <span class="mono">${data.scoring.technical_score}</span></h4>
      ${tNotes.map((note) => `<div class="note-item"><span class="note-dot"></span><span>${escapeHtml(note)}</span></div>`).join("")}
    </div>
  `;
  els.notes.innerHTML = `${fundGroupHtml}${techGroupHtml}`;
  if (els.techNotesBox) els.techNotesBox.innerHTML = techGroupHtml;
  if (els.fundNotesBox) els.fundNotesBox.innerHTML = fundGroupHtml;

  const news = data.news || [];
  if (els.newsCountBadge) {
    els.newsCountBadge.textContent = String(news.length);
    els.newsCountBadge.classList.toggle("hidden", news.length === 0);
  }
  els.news.innerHTML = news.length
    ? news
        .map(
          (item) => `
            <a href="${escapeHtml(item.link || "#")}" target="_blank" rel="noreferrer">
              <span>${escapeHtml(item.published || "Recent")} · ${escapeHtml(item.publisher || "News")}</span>
              <strong>${escapeHtml(item.title || "Untitled headline")}</strong>
            </a>
          `,
        )
        .join("")
    : `<p class="empty">No news returned by the data source.</p>`;

  if (data.data_warnings && data.data_warnings.length) {
    els.warnings.classList.remove("hidden");
    els.warnings.innerHTML = data.data_warnings.map((warning) => `<p>${escapeHtml(warning)}</p>`).join("");
  } else {
    els.warnings.classList.add("hidden");
    els.warnings.innerHTML = "";
  }

  const cleanSym = symbolText.replace(/\.(NS|BO)$/, "");
  quickPickBtns.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.stock === cleanSym);
  });
}

function renderCacheSystemView(stats) {
  if (!stats) return;
  if (els.dbPathLabel) {
    els.dbPathLabel.textContent = `Database: ${stats.db_path || "data/stock_cache.db"}`;
  }
  if (els.cacheOverviewGrid) {
    els.cacheOverviewGrid.innerHTML = [
      `<div class="level-card"><div class="level-top"><span>Active Entries</span></div><strong class="mono">${stats.active_entries ?? 0}</strong></div>`,
      `<div class="level-card"><div class="level-top"><span>Total Entries</span></div><strong class="mono">${stats.total_entries ?? 0}</strong></div>`,
      `<div class="level-card"><div class="level-top"><span>Cache Hits</span></div><strong class="mono up-text">${stats.total_hits ?? 0}</strong></div>`,
      `<div class="level-card"><div class="level-top"><span>SQLite DB Size</span></div><strong class="mono">${formatBytes(stats.size_bytes)}</strong></div>`,
    ].join("");
  }
  if (els.cacheNamespacesTable) {
    const entries = Object.entries(stats.namespaces || {});
    els.cacheNamespacesTable.innerHTML = entries.length
      ? `
        <table class="cache-table">
          <thead>
            <tr>
              <th>Namespace</th>
              <th>Active</th>
              <th>Total</th>
              <th>Hits</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            ${entries
              .map(
                ([ns, info]) => `
                  <tr>
                    <td><strong class="mono">${escapeHtml(ns)}</strong></td>
                    <td class="mono">${info.active}</td>
                    <td class="mono">${info.total}</td>
                    <td class="mono">${info.hits}</td>
                    <td><button type="button" class="link-btn" data-clear-ns="${escapeHtml(ns)}">Clear ${escapeHtml(ns)}</button></td>
                  </tr>
                `,
              )
              .join("")}
          </tbody>
        </table>
      `
      : `<p class="empty">No cached namespaces stored yet.</p>`;

    els.cacheNamespacesTable.querySelectorAll("[data-clear-ns]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const ns = btn.dataset.clearNs;
        try {
          const res = await apiFetch(`/api/cache/clear?namespace=${encodeURIComponent(ns)}`, { method: "POST" });
          const payload = await parseJsonResponse(res, "Could not clear cache namespace");
          if (ns === "watchlist") watchlistData = null;
          refreshCacheStats();
          setStatus(`Cleared ${payload.cleared} entries from "${ns}" SQLite cache.`);
        } catch (error) {
          setStatus(error.message || "Could not clear SQLite cache.", "error", null, Boolean(error.needsBackendConnect));
        }
      });
    });
  }
}

async function refreshCacheStats() {
  try {
    const response = await apiFetch("/api/cache");
    const stats = await parseJsonResponse(response, "Could not load cache stats");
    els.cacheStatsText.textContent = `SQLite · ${stats.active_entries} cached · ${stats.total_hits} hits · ${formatBytes(stats.size_bytes)}`;
    renderCacheSystemView(stats);
  } catch {
    if (isStaticHostingWithoutBackend() && els.cacheStatsText) {
      els.cacheStatsText.textContent = "Static UI · Connect Backend";
    }
  }
}

function renderRecentHistoryTable(recent) {
  if (!els.recentHistoryTable) return;
  if (!recent.length) {
    els.recentHistoryTable.innerHTML = `<p class="empty">No recent searches recorded yet.</p>`;
    return;
  }
  els.recentHistoryTable.innerHTML = `
    <table class="cache-table">
      <thead>
        <tr>
          <th>Symbol</th>
          <th>Company</th>
          <th>Price</th>
          <th>Signal</th>
          <th>Score</th>
          <th>Searched At</th>
        </tr>
      </thead>
      <tbody>
        ${recent
          .map((item) => {
            const sym = String(item.symbol || "");
            const shortSym = sym.replace(/\.(NS|BO)$/, "");
            const actionCls = String(item.action || "hold").toLowerCase();
            return `
              <tr class="clickable-row" data-history-sym="${escapeHtml(shortSym)}">
                <td><strong class="mono">${escapeHtml(sym)}</strong></td>
                <td>${escapeHtml(item.company_name || shortSym)}</td>
                <td class="mono">${money(item.current_price, item.currency || "INR")}</td>
                <td><span class="chip-badge ${actionCls}">${escapeHtml(item.action || "N/A")}</span></td>
                <td class="mono">${number(item.combined_score)}</td>
                <td class="mono">${escapeHtml(item.searched_at || "")}</td>
              </tr>
            `;
          })
          .join("")}
      </tbody>
    </table>
  `;

  els.recentHistoryTable.querySelectorAll("[data-history-sym]").forEach((row) => {
    row.addEventListener("click", () => {
      els.stock.value = row.dataset.historySym;
      switchPlatformTab("terminal");
      runAnalysis(false);
    });
  });
}

async function loadRecentSearches() {
  try {
    const response = await apiFetch("/api/recent?limit=12");
    const data = await parseJsonResponse(response, "Could not load recent searches");
    const recent = data.recent || [];
    renderRecentHistoryTable(recent);

    if (!recent.length) {
      els.recentGroup.classList.add("hidden");
      return;
    }
    els.recentGroup.classList.remove("hidden");
    els.recentList.innerHTML = recent
      .slice(0, 6)
      .map((item) => {
        const shortSym = String(item.symbol || "").replace(/\.(NS|BO)$/, "");
        const actionCls = String(item.action || "hold").toLowerCase();
        return `
          <button type="button" class="chip" data-recent="${escapeHtml(shortSym)}">
            <span>${escapeHtml(shortSym)}</span>
            ${item.action ? `<span class="chip-badge ${actionCls}">${escapeHtml(item.action)}</span>` : ""}
          </button>
        `;
      })
      .join("");

    els.recentList.querySelectorAll("[data-recent]").forEach((btn) => {
      btn.addEventListener("click", () => {
        els.stock.value = btn.dataset.recent;
        runAnalysis(false);
      });
    });
  } catch {
    // Ignore recent failure
  }
}

async function runAnalysis(forceRefresh = false) {
  const stock = els.stock.value.trim();
  if (!stock) return;

  setStatus(forceRefresh ? `Fetching live market data for ${stock}...` : `Analyzing ${stock}...`);
  resultEl.classList.add("hidden");
  skeletonEl.classList.remove("hidden");
  els.analyzeBtn.disabled = true;
  els.forceRefreshBtn.disabled = true;
  hideTooltip();

  try {
    const params = new URLSearchParams({
      stock,
      period: els.period.value,
      interval: "1d",
      ssl: "auto",
      refresh: forceRefresh ? "1" : "0",
    });
    const response = await apiFetch(`/api/analyze?${params.toString()}`);
    const data = await parseJsonResponse(response, "Analysis failed");
    activeTimeframe = "daily";
    render(data);
    const dailyCandles = data.timeframe_charts?.daily?.candles?.length || data.chart_data?.length || 0;
    setStatus(
      `Loaded ${data.symbol} · ${dailyCandles} daily candles · ${data.news.length} headlines`,
      "",
      data.cache,
    );
    refreshCacheStats();
    loadRecentSearches();
  } catch (error) {
    setStatus(error.message || String(error), "error", null, Boolean(error.needsBackendConnect));
  } finally {
    skeletonEl.classList.add("hidden");
    els.analyzeBtn.disabled = false;
    els.forceRefreshBtn.disabled = false;
  }
}

els.themeToggle.addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  applyTheme(next);
});

timeframeTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    activeTimeframe = tab.dataset.timeframe;
    hideTooltip();
    renderChartPane();
  });
});

layerBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    const layer = btn.dataset.layer;
    layerState[layer] = !layerState[layer];
    btn.classList.toggle("active", layerState[layer]);
    hideTooltip();
    renderChartPane();
  });
});

quickPickBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    els.stock.value = btn.dataset.stock;
    runAnalysis(false);
  });
});

productTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    activeProduct = tab.dataset.product;
    productTabs.forEach((t) => t.classList.toggle("active", t === tab));
    renderTicket();
  });
});

varietyBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    activeVariety = btn.dataset.variety;
    varietyBtns.forEach((b) => b.classList.toggle("active", b === btn));
    renderTicket();
  });
});

[els.ticketQty, els.ticketEntry, els.ticketTp, els.ticketSl].forEach((input) => {
  input.addEventListener("input", renderTicket);
});

navTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    switchPlatformTab(tab.dataset.tab);
  });
});

jumpTabBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    switchPlatformTab(btn.dataset.jumpTab);
  });
});

if (els.cachePill) {
  els.cachePill.addEventListener("click", () => {
    switchPlatformTab("system");
  });
}

if (els.refreshStatsBtn) {
  els.refreshStatsBtn.addEventListener("click", () => {
    refreshCacheStats();
    loadRecentSearches();
  });
}

if (els.heroPinBtn) {
  els.heroPinBtn.addEventListener("click", () => {
    if (!activeData) return;
    togglePinnedWatchlistItem({
      symbol: activeData.symbol,
      ticker: String(activeData.symbol || "").replace(/\.(NS|BO)$/, ""),
      name: activeData.company_name,
      exchange: String(activeData.symbol || "").endsWith(".BO") ? "BSE" : "NSE",
      category: "Stocks",
    });
  });
}

watchlistTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    activeWatchlist = tab.dataset.watchlist;
    renderWatchlist();
  });
});

els.refreshWatchlist.addEventListener("click", () => {
  loadWatchlist(true);
});

els.forceRefreshBtn.addEventListener("click", () => {
  runAnalysis(true);
});

els.clearCacheBtn.addEventListener("click", async () => {
  try {
    const response = await apiFetch("/api/cache/clear", { method: "POST" });
    const payload = await parseJsonResponse(response, "Could not clear SQLite cache");
    watchlistData = null;
    refreshCacheStats();
    setStatus(`Cleared ${payload.cleared} SQLite cache entries.`);
  } catch (error) {
    setStatus(error.message || "Could not clear SQLite cache.", "error", null, Boolean(error.needsBackendConnect));
  }
});

function syncBackendUi() {
  const base = getApiBase();
  const hasSaved = Boolean(normalizeApiBase(localStorage.getItem(API_BASE_STORAGE_KEY)));
  if (els.backendUrlInput) els.backendUrlInput.value = base;
  if (els.backendTokenInput) els.backendTokenInput.value = getWriteToken();
  if (els.backendModeBadge) {
    els.backendModeBadge.classList.remove("cached", "live");
    if (base) {
      els.backendModeBadge.classList.add("live");
      els.backendModeBadge.textContent = hasSaved ? "Custom Backend" : "Configured Backend";
    } else if (window.location.hostname.endsWith(".github.io")) {
      els.backendModeBadge.classList.add("cached");
      els.backendModeBadge.textContent = "Static / No Backend";
    } else {
      els.backendModeBadge.classList.add("live");
      els.backendModeBadge.textContent = "Same-Origin";
    }
  }
  if (els.backendStatusText) {
    if (base) {
      els.backendStatusText.textContent = `Connected API target: ${base}${getWriteToken() ? " (write token saved)" : ""}`;
    } else if (window.location.hostname.endsWith(".github.io")) {
      els.backendStatusText.textContent = "GitHub Pages serves static files only. Enter your deployed backend URL (Render, Fly.io, Oracle) or http://127.0.0.1:8001.";
    } else {
      els.backendStatusText.textContent = "Using same-origin Python server (web_app.py). Set a custom URL here if pointing to another backend.";
    }
  }
}

async function testBackendConnection() {
  if (!els.backendModeBadge) return false;
  try {
    const response = await apiFetch("/healthz");
    const data = await parseJsonResponse(response, "Backend health check failed");
    if (data.status === "ok") {
      els.backendModeBadge.classList.remove("cached");
      els.backendModeBadge.classList.add("live");
      els.backendModeBadge.textContent = getApiBase() ? "Backend Online" : "Same-Origin Online";
      return true;
    }
  } catch (error) {
    els.backendModeBadge.classList.remove("live");
    els.backendModeBadge.classList.add("cached");
    els.backendModeBadge.textContent = "Unreachable";
    if (els.backendStatusText) {
      els.backendStatusText.textContent = error.message || "Could not reach /healthz.";
    }
  }
  return false;
}

if (els.statusConnectBtn) {
  els.statusConnectBtn.addEventListener("click", () => {
    switchPlatformTab("system");
    if (els.backendUrlInput) {
      els.backendUrlInput.focus();
      els.backendUrlInput.select();
    }
  });
}

if (els.backendTestBtn) {
  els.backendTestBtn.addEventListener("click", async () => {
    els.backendTestBtn.disabled = true;
    try {
      const ok = await testBackendConnection();
      setStatus(ok ? `Backend connected (${getApiBase() || window.location.origin}).` : "Backend health check failed.", ok ? "" : "error");
    } finally {
      els.backendTestBtn.disabled = false;
    }
  });
}

if (els.backendConfigForm) {
  els.backendConfigForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const rawUrl = els.backendUrlInput ? els.backendUrlInput.value : "";
    const normalized = normalizeApiBase(rawUrl);
    if (rawUrl.trim() && !normalized) {
      setStatus("Enter a valid http:// or https:// backend URL (e.g. https://your-app.onrender.com).", "error");
      return;
    }
    if (normalized) {
      localStorage.setItem(API_BASE_STORAGE_KEY, normalized);
    } else {
      localStorage.removeItem(API_BASE_STORAGE_KEY);
    }
    const token = els.backendTokenInput ? els.backendTokenInput.value.trim() : "";
    if (token) {
      localStorage.setItem(WRITE_TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(WRITE_TOKEN_STORAGE_KEY);
    }
    syncBackendUi();
    const ok = await testBackendConnection();
    if (ok) {
      refreshCacheStats();
      loadPinnedWatchlist();
      loadRecentSearches();
      loadDhanStatus();
      runAnalysis(false);
    } else {
      setStatus(`Saved backend URL (${normalized || "same-origin"}), but /healthz did not respond with JSON.`, "error");
    }
  });
}

if (els.backendResetBtn) {
  els.backendResetBtn.addEventListener("click", () => {
    localStorage.removeItem(API_BASE_STORAGE_KEY);
    localStorage.removeItem(WRITE_TOKEN_STORAGE_KEY);
    syncBackendUi();
    setStatus("Cleared saved backend URL and write token.");
  });
}

async function loadDhanStatus() {
  try {
    const response = await apiFetch("/api/dhan/config");
    const info = await parseJsonResponse(response, "Could not load DhanHQ status");
    if (els.dhanModeBadge) {
      els.dhanModeBadge.classList.remove("cached", "live");
      if (info.configured) {
        els.dhanModeBadge.classList.add("live");
        els.dhanModeBadge.textContent = `DhanHQ v2 Active (${info.client_id_masked})`;
      } else {
        els.dhanModeBadge.classList.add("cached");
        els.dhanModeBadge.textContent = "Public Scrip Master";
      }
    }
    if (els.dhanStatusText) {
      els.dhanStatusText.textContent = info.configured
        ? `Authenticated DhanHQ v2 Data API active (${info.source}) · Market Quote & Daily Historical enabled.`
        : "Public api-scrip-master.csv active (NSE/BSE Equities, ETFs, Indices, Futures). Add optional Client ID + Access Token for DhanHQ v2 live OHLC/historical feeds.";
    }
  } catch {
    // Ignore status fetch failure
  }
}

if (els.dhanSyncBtn) {
  els.dhanSyncBtn.addEventListener("click", async () => {
    els.dhanSyncBtn.disabled = true;
    els.dhanSyncBtn.textContent = "Syncing…";
    try {
      const response = await apiFetch("/api/dhan/sync", { method: "POST" });
      const data = await parseJsonResponse(response, "Dhan sync failed");
      refreshCacheStats();
      loadDhanStatus();
      setStatus(`Synced ${data.synced} instruments from DhanHQ public scrip master & NSE lists.`);
    } catch (error) {
      setStatus(error.message || "Could not sync DhanHQ scrip master.", "error", null, Boolean(error.needsBackendConnect));
    } finally {
      els.dhanSyncBtn.disabled = false;
      els.dhanSyncBtn.textContent = "↻ Sync Dhan Master CSV";
    }
  });
}

if (els.dhanConfigForm) {
  els.dhanConfigForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const clientId = els.dhanClientId.value.trim();
    const accessToken = els.dhanAccessToken.value.trim();
    if (!clientId || !accessToken) {
      setStatus("Enter both Dhan Client ID and Access Token.", "error");
      return;
    }
    try {
      const response = await apiFetch("/api/dhan/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: clientId, access_token: accessToken }),
      });
      await parseJsonResponse(response, "Could not save DhanHQ credentials");
      els.dhanAccessToken.value = "";
      loadDhanStatus();
      setStatus("Saved DhanHQ API v2 credentials locally in SQLite.");
    } catch (error) {
      setStatus(error.message || "Could not save DhanHQ credentials.", "error", null, Boolean(error.needsBackendConnect));
    }
  });
}

if (els.dhanClearBtn) {
  els.dhanClearBtn.addEventListener("click", async () => {
    try {
      const response = await apiFetch("/api/dhan/config", { method: "DELETE" });
      await parseJsonResponse(response, "Could not clear DhanHQ credentials");
      els.dhanClientId.value = "";
      els.dhanAccessToken.value = "";
      loadDhanStatus();
      setStatus("Cleared DhanHQ credentials; using public scrip master + Yahoo Finance.");
    } catch (error) {
      setStatus(error.message || "Could not clear DhanHQ credentials.", "error", null, Boolean(error.needsBackendConnect));
    }
  });
}

function backupFilename() {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  return `stock-analyser-backup-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(
    now.getHours(),
  )}${pad(now.getMinutes())}.json`;
}

function setBackupStatus(text) {
  if (els.backupStatus) els.backupStatus.textContent = text;
}

if (els.backupExportBtn) {
  els.backupExportBtn.addEventListener("click", async () => {
    els.backupExportBtn.disabled = true;
    try {
      const response = await apiFetch("/api/backup");
      const data = await parseJsonResponse(response, "Could not build the backup");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = backupFilename();
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      const trades = (data.paper_trades || []).length;
      setBackupStatus(
        data.dhan
          ? `Downloaded ${trades} paper trades and the saved Dhan credentials.`
          : `Downloaded ${trades} paper trades without the Dhan credentials — unlock writes (/?write_token=…) or export from the machine running the app to include them.`,
      );
    } catch (error) {
      setBackupStatus(`Export failed: ${error.message}`);
    } finally {
      els.backupExportBtn.disabled = false;
    }
  });
}

if (els.backupImportBtn) {
  els.backupImportBtn.addEventListener("click", async () => {
    const file = els.backupImportInput && els.backupImportInput.files && els.backupImportInput.files[0];
    if (!file) {
      setBackupStatus("Choose a backup .json file first.");
      return;
    }
    els.backupImportBtn.disabled = true;
    try {
      let payload;
      try {
        payload = JSON.parse(await file.text());
      } catch {
        throw new Error("that file is not valid JSON");
      }
      const response = await apiFetch("/api/backup/restore", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await parseJsonResponse(response, "Could not restore that backup");
      const restored = data.restored || {};
      await loadPaperTrades();
      loadDhanStatus();
      setBackupStatus(
        `Restored ${restored.trades_imported || 0} trades (${restored.trades_skipped || 0} already present${
          restored.trades_invalid ? `, ${restored.trades_invalid} unreadable` : ""
        }). ${restored.dhan_restored ? "Dhan credentials restored." : "The file held no Dhan credentials."}`,
      );
      if (els.backupImportInput) els.backupImportInput.value = "";
      setStatus(`Backup restored: ${restored.trades_imported || 0} new paper trades.`);
    } catch (error) {
      setBackupStatus(`Restore failed: ${error.message}`);
    } finally {
      els.backupImportBtn.disabled = false;
    }
  });
}

async function loadPinnedWatchlist() {
  try {
    const response = await apiFetch("/api/watchlist/saved");
    const data = await parseJsonResponse(response, "Could not load saved watchlist");
    savedWatchlistItems = data.items || [];
    pinnedWatchlist = new Set(savedWatchlistItems.map((item) => item.symbol));
    renderSavedWatchlist();
    syncHeroPinButton();
  } catch {
    // Ignore saved watchlist fetch failure
  }
}

async function togglePinnedWatchlistItem(item) {
  try {
    const response = await apiFetch("/api/watchlist/toggle", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        symbol: item.symbol,
        name: item.name,
        exchange: item.exchange || "NSE",
        category: item.category || "Stocks",
      }),
    });
    const data = await parseJsonResponse(response, "Could not update watchlist");
    savedWatchlistItems = data.items || [];
    pinnedWatchlist = new Set(savedWatchlistItems.map((row) => row.symbol));
    renderSavedWatchlist();
    syncHeroPinButton();
    if (allSearchResults.length) {
      renderSearchDropdown(searchLastQuery, allSearchResults);
    }
    setStatus(`${data.pinned ? "Added" : "Removed"} ${item.ticker || item.symbol} ${data.pinned ? "to" : "from"} saved watchlist.`);
  } catch (error) {
    setStatus(error.message || "Could not update saved watchlist.", "error", null, Boolean(error.needsBackendConnect));
  }
}

function closeSearchDropdown() {
  if (!els.searchDropdown) return;
  els.searchDropdown.classList.add("hidden");
  els.stock.setAttribute("aria-expanded", "false");
  searchActiveIndex = -1;
}

function selectSearchResult(item) {
  if (!item) return;
  if (item.category === "F&O" || item.category === "Mutual Funds") {
    setStatus(`${item.ticker} (${item.category}) selected · ${money(item.price)} (${item.exchange})`, "", { hit: true, source: "sqlite", age_seconds: 0 });
    els.stock.value = item.ticker;
    closeSearchDropdown();
    return;
  }
  els.stock.value = item.symbol.startsWith("^") ? item.symbol : (item.ticker || item.symbol.replace(/\.(NS|BO)$/, ""));
  closeSearchDropdown();
  if (activePlatformTab === "watchlist" || activePlatformTab === "system") {
    switchPlatformTab("terminal");
  }
  runAnalysis(false);
}

function renderSearchDropdown(query, results) {
  if (!els.searchDropdown) return;
  searchLastQuery = query;
  allSearchResults = results || [];

  const counts = { All: allSearchResults.length, Stocks: 0, "F&O": 0, ETFs: 0, "Mutual Funds": 0, Indices: 0 };
  allSearchResults.forEach((item) => {
    const cat = item.category || "Stocks";
    if (cat in counts) counts[cat] += 1;
  });

  searchResults =
    activeSearchCategory === "All"
      ? allSearchResults.slice(0, 15)
      : allSearchResults.filter((item) => (item.category || "Stocks") === activeSearchCategory).slice(0, 15);

  searchActiveIndex = searchResults.length ? 0 : -1;

  const tabsHtml = `
    <div class="search-cat-tabs" role="tablist" aria-label="Asset category filter">
      ${SEARCH_CATEGORIES.map((cat) => {
        const isActive = cat === activeSearchCategory;
        return `
          <button type="button" class="search-cat-tab${isActive ? " active" : ""}" data-search-cat="${escapeHtml(cat)}">
            <span>${escapeHtml(cat)}</span>
            <span class="search-cat-count mono">${counts[cat] ?? 0}</span>
          </button>
        `;
      }).join("")}
    </div>
  `;

  const rowsHtml = !searchResults.length
    ? `<div class="search-empty">No matches in ${escapeHtml(activeSearchCategory)} for "${escapeHtml(query)}" — try "Maggi", "RELIANCE", or "NIFTY".</div>`
    : searchResults
        .map((item, idx) => {
          const chg = item.change_pct;
          const hasChg = chg !== null && chg !== undefined && !Number.isNaN(Number(chg));
          const chgNum = hasChg ? Number(chg) : 0;
          const chgCls = !hasChg ? "flat" : chgNum >= 0 ? "up" : "down";
          const chgText = hasChg ? `${chgNum >= 0 ? "+" : ""}${chgNum.toFixed(2)}%` : "--";
          const isPinned = pinnedWatchlist.has(item.symbol);
          return `
            <button
              type="button"
              class="search-option${idx === searchActiveIndex ? " active" : ""}"
              role="option"
              aria-selected="${idx === searchActiveIndex ? "true" : "false"}"
              data-search-index="${idx}"
            >
              <div class="search-opt-left">
                <div class="search-opt-top">
                  <span class="search-opt-ticker mono">${escapeHtml(item.ticker)}</span>
                  <span class="search-tag exch">${escapeHtml(item.exchange || "NSE")}</span>
                  ${item.brand_match ? `<span class="search-tag brand">✦ Brand match · ${escapeHtml(item.brand_match)}</span>` : ""}
                </div>
                <span class="search-opt-name">${escapeHtml(item.name)}</span>
              </div>
              <div class="search-opt-right">
                <div class="search-price-col mono">
                  <span class="search-price-val">${item.price !== null && item.price !== undefined ? money(item.price, "INR") : "--"}</span>
                  <span class="search-price-chg ${chgCls}">${chgText}</span>
                </div>
                <span
                  role="button"
                  tabindex="-1"
                  class="watch-pin-btn${isPinned ? " pinned" : ""}"
                  data-watch-idx="${idx}"
                  title="${isPinned ? "In Watchlist" : "+ Watchlist"}"
                  aria-label="${isPinned ? "Remove from watchlist" : "Add to watchlist"}"
                >${isPinned ? "✓" : "+"}</span>
              </div>
            </button>
          `;
        })
        .join("");

  els.searchDropdown.innerHTML = `
    ${tabsHtml}
    <div class="search-results-list">${rowsHtml}</div>
    <div class="search-dropdown-foot">
      <span>Try brand search: Maggi, Tanishq, Fevicol, Royal Enfield</span>
      <span class="mono">↑↓ Navigate · ↵ Open · Esc Close</span>
    </div>
  `;

  els.searchDropdown.classList.remove("hidden");
  els.stock.setAttribute("aria-expanded", "true");

  els.searchDropdown.querySelectorAll("[data-search-cat]").forEach((tab) => {
    tab.addEventListener("mousedown", (event) => {
      event.preventDefault();
      activeSearchCategory = tab.dataset.searchCat;
      renderSearchDropdown(searchLastQuery, allSearchResults);
    });
  });

  els.searchDropdown.querySelectorAll("[data-watch-idx]").forEach((pinBtn) => {
    pinBtn.addEventListener("mousedown", (event) => {
      event.preventDefault();
      event.stopPropagation();
      const idx = Number(pinBtn.dataset.watchIdx);
      if (searchResults[idx]) {
        togglePinnedWatchlistItem(searchResults[idx]);
      }
    });
  });

  els.searchDropdown.querySelectorAll(".search-option").forEach((btn) => {
    btn.addEventListener("mousedown", (event) => {
      if (event.target.closest("[data-watch-idx]")) return;
      event.preventDefault();
      const idx = Number(btn.dataset.searchIndex);
      selectSearchResult(searchResults[idx]);
    });
  });
}

function updateSearchHighlight() {
  if (!els.searchDropdown) return;
  const options = [...els.searchDropdown.querySelectorAll(".search-option")];
  options.forEach((opt, idx) => {
    const isActive = idx === searchActiveIndex;
    opt.classList.toggle("active", isActive);
    opt.setAttribute("aria-selected", isActive ? "true" : "false");
    if (isActive) {
      opt.scrollIntoView({ block: "nearest" });
    }
  });
}

const CLIENT_FALLBACK_CATALOG = [
  { symbol: "TCS.NS", ticker: "TCS", name: "Tata Consultancy Services Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tata consultancy" },
  { symbol: "TMPV.NS", ticker: "TMPV", name: "Tata Motors Passenger Vehicles Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tata motors,nexon,harrier,safari,jaguar" },
  { symbol: "TMCV.NS", ticker: "TMCV", name: "Tata Motors Commercial Vehicles Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tata motors,tata cv" },
  { symbol: "TATASTEEL.NS", ticker: "TATASTEEL", name: "Tata Steel Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tiscon" },
  { symbol: "TATAPOWER.NS", ticker: "TATAPOWER", name: "Tata Power Company Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tata power" },
  { symbol: "TATACONSUM.NS", ticker: "TATACONSUM", name: "Tata Consumer Products Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tata tea,tetley" },
  { symbol: "TATAELXSI.NS", ticker: "TATAELXSI", name: "Tata Elxsi Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tata elxsi" },
  { symbol: "TATACHEM.NS", ticker: "TATACHEM", name: "Tata Chemicals Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tata chemicals" },
  { symbol: "TATACOMM.NS", ticker: "TATACOMM", name: "Tata Communications Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tata communications" },
  { symbol: "TATAINVEST.NS", ticker: "TATAINVEST", name: "Tata Investment Corporation Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tata investment" },
  { symbol: "TATATECH.NS", ticker: "TATATECH", name: "Tata Technologies Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tata technologies" },
  { symbol: "TITAN.NS", ticker: "TITAN", name: "Titan Company Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "tanishq,fastrack,sonata" },
  { symbol: "TRENT.NS", ticker: "TRENT", name: "Trent Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "zudio,westside" },
  { symbol: "INDHOTEL.NS", ticker: "INDHOTEL", name: "The Indian Hotels Company Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "taj hotels,ginger" },
  { symbol: "RELIANCE.NS", ticker: "RELIANCE", name: "Reliance Industries Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "jio,jiomart,ril" },
  { symbol: "HDFCBANK.NS", ticker: "HDFCBANK", name: "HDFC Bank Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "hdfc bank" },
  { symbol: "ICICIBANK.NS", ticker: "ICICIBANK", name: "ICICI Bank Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "icici bank" },
  { symbol: "INFY.NS", ticker: "INFY", name: "Infosys Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "infosys" },
  { symbol: "SBIN.NS", ticker: "SBIN", name: "State Bank of India", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "sbi,state bank" },
  { symbol: "BHARTIARTL.NS", ticker: "BHARTIARTL", name: "Bharti Airtel Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "airtel" },
  { symbol: "NESTLEIND.NS", ticker: "NESTLEIND", name: "Nestle India Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "maggi,nescafe,kitkat" },
  { symbol: "HINDUNILVR.NS", ticker: "HINDUNILVR", name: "Hindustan Unilever Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "dove,surf excel,lifebuoy" },
  { symbol: "ITC.NS", ticker: "ITC", name: "ITC Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "aashirvaad,sunfeast,classmate" },
  { symbol: "EICHERMOT.NS", ticker: "EICHERMOT", name: "Eicher Motors Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "royal enfield,bullet" },
  { symbol: "PIDILITIND.NS", ticker: "PIDILITIND", name: "Pidilite Industries Limited", exchange: "NSE", category: "Stocks", price: null, change_pct: null, aliases: "fevicol,fevikwik" },
  { symbol: "^NSEI", ticker: "NIFTY 50", name: "NIFTY 50 Index", exchange: "NSE", category: "Indices", price: null, change_pct: null, aliases: "nifty" },
  { symbol: "NIFTYBEES.NS", ticker: "NIFTYBEES", name: "Nippon India ETF Nifty 50 BeES", exchange: "NSE", category: "ETFs", price: null, change_pct: null, aliases: "nifty etf" },
  { symbol: "NIFTY-FUT.NFO", ticker: "NIFTY FUT", name: "NIFTY 50 Current Month Futures", exchange: "NSE", category: "F&O", price: null, change_pct: null, aliases: "nifty futures" },
  { symbol: "PPFAS-FLEXI.MF", ticker: "PPFAS FLEXI", name: "Parag Parikh Flexi Cap Fund", exchange: "NSE", category: "Mutual Funds", price: null, change_pct: null, aliases: "parag parikh" },
];

function clientFallbackSearch(query) {
  const q = query.trim().toLowerCase();
  const qNorm = q.replace(/[^a-z0-9]/g, "");
  if (!qNorm) return CLIENT_FALLBACK_CATALOG.slice(0, 12);

  return CLIENT_FALLBACK_CATALOG
    .map((item) => {
      const tNorm = item.ticker.toLowerCase().replace(/[^a-z0-9]/g, "");
      const nLower = item.name.toLowerCase();
      const aliases = (item.aliases || "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
      let brand = null;
      for (const a of aliases) {
        if (a === q || (q.length >= 3 && a.startsWith(q) && !nLower.includes(a))) {
          brand = a.replace(/\b\w/g, (c) => c.toUpperCase());
          break;
        }
      }
      let score = 0;
      if (tNorm === qNorm) score = 100;
      else if (tNorm.startsWith(qNorm)) score = 95;
      else if (brand) score = 91;
      else if (nLower.includes(q)) score = 86;
      else if (tNorm.includes(qNorm)) score = 80;
      return { ...item, score, brand_match: brand };
    })
    .filter((item) => item.score > 0)
    .sort((a, b) => b.score - a.score);
}

async function fetchSearchSuggestions(query) {
  if (searchAbortController) {
    searchAbortController.abort();
  }
  searchAbortController = new AbortController();
  const signal = searchAbortController.signal;

  try {
    const localParams = new URLSearchParams({
      q: query,
      category: "All",
      limit: "30",
      remote: "0",
    });
    const response = await apiFetch(`/api/search?${localParams.toString()}`, { signal });
    const data = await parseJsonResponse(response, "Search failed");
    const localResults = data.results || [];
    renderSearchDropdown(query, localResults);

    const needsQuotes = localResults.slice(0, 8).some(
      (item) => !item.price_live || item.price === null || item.price === undefined,
    );
    const needsRemote = query.trim().length >= 2 && localResults.length < 4;
    if (needsQuotes || needsRemote) {
      const remoteParams = new URLSearchParams({
        q: query,
        category: "All",
        limit: "30",
        remote: needsRemote ? "1" : "0",
        quotes: "1",
      });
      const remoteRes = await apiFetch(`/api/search?${remoteParams.toString()}`, { signal });
      const remoteData = await parseJsonResponse(remoteRes, "Quote lookup failed");
      if ((remoteData.results || []).length > 0) {
        renderSearchDropdown(query, remoteData.results);
      }
    }
  } catch (error) {
    if (error.name !== "AbortError") {
      renderSearchDropdown(query, clientFallbackSearch(query));
    }
  }
}

els.stock.addEventListener("input", () => {
  clearTimeout(searchDebounceTimer);
  const q = els.stock.value;
  searchDebounceTimer = setTimeout(() => {
    fetchSearchSuggestions(q);
  }, 160);
});

els.stock.addEventListener("focus", () => {
  fetchSearchSuggestions(els.stock.value);
});

els.stock.addEventListener("keydown", (event) => {
  const isOpen = els.searchDropdown && !els.searchDropdown.classList.contains("hidden");
  if (!isOpen) return;

  if (event.key === "ArrowDown") {
    event.preventDefault();
    if (searchResults.length) {
      searchActiveIndex = (searchActiveIndex + 1) % searchResults.length;
      updateSearchHighlight();
    }
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    if (searchResults.length) {
      searchActiveIndex = (searchActiveIndex - 1 + searchResults.length) % searchResults.length;
      updateSearchHighlight();
    }
  } else if (event.key === "Escape") {
    event.preventDefault();
    closeSearchDropdown();
  } else if (event.key === "Enter" && searchActiveIndex >= 0 && searchResults[searchActiveIndex]) {
    event.preventDefault();
    selectSearchResult(searchResults[searchActiveIndex]);
  }
});

document.addEventListener("click", (event) => {
  if (!event.target.closest(".search-stack")) {
    closeSearchDropdown();
  }
});

form.addEventListener("submit", (event) => {
  event.preventDefault();
  closeSearchDropdown();
  if (activePlatformTab === "watchlist" || activePlatformTab === "system") {
    switchPlatformTab("terminal");
  }
  runAnalysis(false);
});

document.addEventListener("keydown", (event) => {
  const tag = (event.target?.tagName || "").toLowerCase();
  const inInput = tag === "input" || tag === "textarea" || tag === "select";
  if (event.key === "/" && !inInput) {
    event.preventDefault();
    els.stock.focus();
    els.stock.select();
    return;
  }
  if (inInput) return;
  if (event.key === "Escape") {
    setChartFullscreen(false);
    return;
  }
  const key = event.key.toLowerCase();
  if (key === "t") {
    applyTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light");
  } else if (key === "r") {
    runAnalysis(true);
  } else if (key === "w") {
    switchPlatformTab(activePlatformTab === "watchlist" ? "terminal" : "watchlist");
  } else if (key === "1") {
    activeTimeframe = "daily";
    renderChartPane();
  } else if (key === "2") {
    activeTimeframe = "weekly";
    renderChartPane();
  } else if (key === "3") {
    activeTimeframe = "monthly";
    renderChartPane();
  } else if (key === "f") {
    if (activePlatformTab !== "terminal") switchPlatformTab("terminal");
    setChartFullscreen();
  }
});

applyTheme(localStorage.getItem("dhan_theme") || "dark");
const initialHashTab = (window.location.hash || "").replace("#", "");
switchPlatformTab(initialHashTab || localStorage.getItem("dhan_active_tab") || "terminal");
syncBackendUi();
refreshCacheStats();
loadPinnedWatchlist();
loadRecentSearches();
runAnalysis(false);
