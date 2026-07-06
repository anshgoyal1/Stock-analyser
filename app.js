const form = document.querySelector("#search-form");
const statusEl = document.querySelector("#status");
const resultEl = document.querySelector("#result");
const timeframeTabs = [...document.querySelectorAll(".timeframe-tab")];
const watchlistTabs = [...document.querySelectorAll(".watchlist-tab")];
const API_BASE = window.location.protocol === "file:" ? "http://127.0.0.1:8001" : "";

const els = {
  stock: document.querySelector("#stock-input"),
  period: document.querySelector("#period-input"),
  symbol: document.querySelector("#symbol"),
  company: document.querySelector("#company"),
  price: document.querySelector("#price"),
  actionCard: document.querySelector("#action-card"),
  action: document.querySelector("#action"),
  confidence: document.querySelector("#confidence"),
  buyRange: document.querySelector("#buy-range"),
  holdTarget: document.querySelector("#hold-target"),
  takeProfit: document.querySelector("#take-profit"),
  stopLoss: document.querySelector("#stop-loss"),
  chart: document.querySelector("#price-chart"),
  chartSubtitle: document.querySelector("#chart-subtitle"),
  chartTooltip: document.querySelector("#chart-tooltip"),
  ohlcStrip: document.querySelector("#ohlc-strip"),
  zoneGrid: document.querySelector("#zone-grid"),
  zoneSubtitle: document.querySelector("#zone-subtitle"),
  technicalGrid: document.querySelector("#technical-grid"),
  fundamentalGrid: document.querySelector("#fundamental-grid"),
  movementGrid: document.querySelector("#movement-grid"),
  notes: document.querySelector("#notes"),
  news: document.querySelector("#news"),
  warnings: document.querySelector("#warnings"),
  watchlistGrid: document.querySelector("#watchlist-grid"),
  watchlistStatus: document.querySelector("#watchlist-status"),
  refreshWatchlist: document.querySelector("#refresh-watchlist"),
  toggleWatchlist: document.querySelector("#toggle-watchlist"),
  watchlistPanel: document.querySelector("#watchlist-panel"),
};

let activeData = null;
let activeTimeframe = "daily";
let activeWatchlist = "short_term";
let watchlistData = null;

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

function number(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "N/A";
  return Number(value).toFixed(digits);
}

function pct(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "N/A";
  return `${(Number(value) * 100).toFixed(2)}%`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function setStatus(text, kind = "") {
  statusEl.textContent = text;
  statusEl.dataset.kind = kind;
}

function metric(label, value) {
  return `<div class="metric"><span>${escapeHtml(label)}</span><strong>${value}</strong></div>`;
}

function ohlcItem(label, value, currency) {
  return `<div><span>${label}</span><strong>${money(value, currency)}</strong></div>`;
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
  els.chartTooltip.classList.remove("hidden");
  els.chartTooltip.style.left = `${Math.min(panel.width - 226, Math.max(12, event.clientX - panel.left + 14))}px`;
  els.chartTooltip.style.top = `${Math.max(82, event.clientY - panel.top - 28)}px`;
  els.chartTooltip.innerHTML = `
    <strong>${escapeHtml(candle.date)}</strong>
    <p><span>Open</span><b>${money(candle.open, currency)}</b></p>
    <p><span>High</span><b>${money(candle.high, currency)}</b></p>
    <p><span>Low</span><b>${money(candle.low, currency)}</b></p>
    <p><span>Close</span><b>${money(candle.close, currency)}</b></p>
    <p><span>Volume</span><b>${compact(candle.volume)}</b></p>
  `;
}

function hideTooltip() {
  els.chartTooltip.classList.add("hidden");
}

function setOhlcStrip(candle, currency) {
  const change = candle.open ? candle.close / candle.open - 1 : null;
  const direction = change >= 0 ? "up" : "down";
  els.ohlcStrip.innerHTML = [
    `<div><span>Date</span><strong>${escapeHtml(candle.date)}</strong></div>`,
    ohlcItem("Open", candle.open, currency),
    ohlcItem("High", candle.high, currency),
    ohlcItem("Low", candle.low, currency),
    `<div><span>Close</span><strong class="${direction}">${money(candle.close, currency)} (${pct(change)})</strong></div>`,
  ].join("");
}

function drawCandlestickChart(frame, currency = "INR") {
  const rows = frame?.candles || [];
  const demandZones = frame?.demand_zones || [];
  const supplyZones = frame?.supply_zones || [];

  if (rows.length < 2) {
    els.chart.innerHTML = `<div class="empty">Not enough chart data.</div>`;
    els.ohlcStrip.innerHTML = "";
    return;
  }

  const width = 1100;
  const height = 660;
  const pad = { top: 28, right: 88, bottom: 44, left: 62 };
  const plotW = width - pad.left - pad.right;
  const priceH = 438;
  const volumeGap = 26;
  const volumeTop = pad.top + priceH + volumeGap;
  const volumeH = 96;
  const step = plotW / rows.length;
  const bodyWidth = Math.max(2.5, Math.min(12, step * 0.64));
  const xCenter = (index) => pad.left + index * step + step / 2;

  const priceValues = rows
    .flatMap((row) => [row.open, row.high, row.low, row.close, row.sma20, row.sma50, row.sma200])
    .filter((value) => value !== null && value !== undefined && !Number.isNaN(Number(value)))
    .map(Number);
  [...demandZones, ...supplyZones].forEach((zone) => {
    if (zone.low !== null && zone.low !== undefined) priceValues.push(Number(zone.low));
    if (zone.high !== null && zone.high !== undefined) priceValues.push(Number(zone.high));
  });

  const rawMin = Math.min(...priceValues);
  const rawMax = Math.max(...priceValues);
  const spread = rawMax - rawMin || 1;
  const minPrice = rawMin - spread * 0.06;
  const maxPrice = rawMax + spread * 0.07;
  const yPrice = (value) => pad.top + (1 - (Number(value) - minPrice) / (maxPrice - minPrice)) * priceH;
  const maxVolume = Math.max(...rows.map((row) => Number(row.volume) || 0), 1);
  const yVolume = (value) => volumeTop + volumeH - (Number(value) / maxVolume) * volumeH;

  const gridLines = [0, 0.2, 0.4, 0.6, 0.8, 1]
    .map((ratio) => {
      const y = pad.top + ratio * priceH;
      const value = maxPrice - ratio * (maxPrice - minPrice);
      return `
        <line x1="${pad.left}" x2="${width - pad.right}" y1="${y.toFixed(2)}" y2="${y.toFixed(2)}" stroke="#233530" opacity="0.95" />
        <text x="${width - pad.right + 10}" y="${(y + 4).toFixed(2)}" fill="#7f918d" font-size="12">${money(value, currency)}</text>
      `;
    })
    .join("");

  const zoneRects = [
    ...demandZones.map((zone) => ({ ...zone, color: "#00d09c", fill: "rgba(0,208,156,0.12)", label: "Demand" })),
    ...supplyZones.map((zone) => ({ ...zone, color: "#ff5c72", fill: "rgba(255,92,114,0.12)", label: "Supply" })),
  ]
    .map((zone) => {
      const startIndex = rows.findIndex((row) => row.date >= zone.date);
      const x = xCenter(startIndex === -1 ? 0 : startIndex) - step / 2;
      const yTop = yPrice(zone.high);
      const yBottom = yPrice(zone.low);
      return `
        <rect x="${x.toFixed(2)}" y="${yTop.toFixed(2)}" width="${(width - pad.right - x).toFixed(2)}" height="${Math.max(4, yBottom - yTop).toFixed(2)}" fill="${zone.fill}" />
        <line x1="${x.toFixed(2)}" x2="${width - pad.right}" y1="${yTop.toFixed(2)}" y2="${yTop.toFixed(2)}" stroke="${zone.color}" stroke-width="1" stroke-dasharray="6 5" opacity="0.7" />
        <text x="${Math.min(width - pad.right - 132, x + 10).toFixed(2)}" y="${(yTop + 14).toFixed(2)}" fill="${zone.color}" font-size="11">${zone.label}</text>
      `;
    })
    .join("");

  const volumeBars = rows
    .map((row, index) => {
      const volume = Number(row.volume) || 0;
      const isUp = Number(row.close) >= Number(row.open);
      const y = yVolume(volume);
      const x = xCenter(index) - bodyWidth / 2;
      return `<rect x="${x.toFixed(2)}" y="${y.toFixed(2)}" width="${bodyWidth.toFixed(2)}" height="${Math.max(1, volumeTop + volumeH - y).toFixed(2)}" fill="${isUp ? "rgba(0,208,156,0.33)" : "rgba(255,92,114,0.33)"}" />`;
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
      const color = isUp ? "#00d09c" : "#ff5c72";
      const top = yPrice(Math.max(open, close));
      const bottom = yPrice(Math.min(open, close));
      const bodyH = Math.max(2, bottom - top);
      return `
        <line x1="${x.toFixed(2)}" x2="${x.toFixed(2)}" y1="${yPrice(high).toFixed(2)}" y2="${yPrice(low).toFixed(2)}" stroke="${color}" stroke-width="1.35" />
        <rect x="${(x - bodyWidth / 2).toFixed(2)}" y="${top.toFixed(2)}" width="${bodyWidth.toFixed(2)}" height="${bodyH.toFixed(2)}" rx="1.2" fill="${isUp ? "rgba(0,208,156,0.95)" : "rgba(255,92,114,0.95)"}" stroke="${color}" />
      `;
    })
    .join("");

  const sma20 = linePath(rows.map((row) => ({ value: row.sma20 })), xCenter, yPrice);
  const sma50 = linePath(rows.map((row) => ({ value: row.sma50 })), xCenter, yPrice);
  const sma200 = linePath(rows.map((row) => ({ value: row.sma200 })), xCenter, yPrice);
  const trend = regressionLine(rows);
  const trendPath = trend
    ? `<line x1="${xCenter(0).toFixed(2)}" y1="${yPrice(trend.start).toFixed(2)}" x2="${xCenter(rows.length - 1).toFixed(2)}" y2="${yPrice(trend.end).toFixed(2)}" stroke="#27b6ff" stroke-width="2.3" stroke-dasharray="9 6" />`
    : "";
  const trendLabel = trend ? (trend.slope >= 0 ? "Uptrend bias" : "Downtrend bias") : "Trendline unavailable";

  const hits = rows
    .map(
      (row, index) =>
        `<rect class="candle-hit" data-index="${index}" x="${(pad.left + index * step).toFixed(2)}" y="${pad.top}" width="${Math.max(2, step).toFixed(2)}" height="${(volumeTop + volumeH - pad.top).toFixed(2)}" fill="transparent" />`,
    )
    .join("");

  const first = rows[0];
  const last = rows[rows.length - 1];
  const lastClose = Number(last.close);
  const lastColor = last.close >= last.open ? "#00d09c" : "#ff5c72";
  const lastY = yPrice(lastClose);
  setOhlcStrip(last, currency);

  els.chart.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${frame.label} candlestick chart">
      <defs>
        <linearGradient id="chartShade" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#101a18" />
          <stop offset="100%" stop-color="#0b1110" />
        </linearGradient>
      </defs>
      <rect x="0" y="0" width="${width}" height="${height}" fill="url(#chartShade)" />
      <rect x="${pad.left}" y="${pad.top}" width="${plotW}" height="${priceH}" fill="#0d1715" stroke="#1f302d" />
      <rect x="${pad.left}" y="${volumeTop}" width="${plotW}" height="${volumeH}" fill="#0d1715" stroke="#1f302d" />
      ${gridLines}
      ${zoneRects}
      ${trendPath}
      <path d="${sma200}" fill="none" stroke="#7b61ff" stroke-width="1.15" opacity="0.75" stroke-linejoin="round" stroke-linecap="round" />
      <path d="${sma50}" fill="none" stroke="#f4d35e" stroke-width="1.25" opacity="0.92" stroke-linejoin="round" stroke-linecap="round" />
      <path d="${sma20}" fill="none" stroke="#27b6ff" stroke-width="1.45" stroke-linejoin="round" stroke-linecap="round" />
      ${candles}
      ${volumeBars}
      <line x1="${pad.left}" x2="${width - pad.right}" y1="${lastY.toFixed(2)}" y2="${lastY.toFixed(2)}" stroke="${lastColor}" stroke-width="1" stroke-dasharray="5 5" opacity="0.9" />
      <rect x="${width - pad.right + 6}" y="${(lastY - 10).toFixed(2)}" width="76" height="20" rx="3" fill="${lastColor}" />
      <text x="${width - pad.right + 12}" y="${(lastY + 4).toFixed(2)}" fill="#07100f" font-size="11" font-weight="800">${number(lastClose)}</text>
      <line x1="${pad.left}" x2="${width - pad.right}" y1="${volumeTop - 12}" y2="${volumeTop - 12}" stroke="#233530" />
      <text x="${pad.left}" y="${volumeTop - 18}" fill="#7f918d" font-size="12">Volume</text>
      <text x="${pad.left}" y="${height - 17}" fill="#7f918d" font-size="12">${escapeHtml(first.date)}</text>
      <text x="${width - pad.right - 86}" y="${height - 17}" fill="#7f918d" font-size="12">${escapeHtml(last.date)}</text>
      <text x="${pad.left}" y="19" fill="#27b6ff" font-size="12">${trendLabel}</text>
      <g transform="translate(${width - 378}, 19)" font-size="12" fill="#b6c6c2">
        <circle cx="0" cy="0" r="4" fill="#27b6ff" /><text x="10" y="4">SMA20</text>
        <circle cx="78" cy="0" r="4" fill="#f4d35e" /><text x="88" y="4">SMA50</text>
        <circle cx="156" cy="0" r="4" fill="#7b61ff" /><text x="166" y="4">SMA200</text>
        <line x1="252" x2="276" y1="0" y2="0" stroke="#27b6ff" stroke-width="2.3" stroke-dasharray="6 4" /><text x="282" y="4">Trend</text>
      </g>
      <g class="crosshair" style="display:none">
        <line class="crosshair-v" x1="0" x2="0" y1="${pad.top}" y2="${volumeTop + volumeH}" stroke="#7f918d" stroke-width="1" stroke-dasharray="4 4" />
        <line class="crosshair-h" x1="${pad.left}" x2="${width - pad.right}" y1="0" y2="0" stroke="#7f918d" stroke-width="1" stroke-dasharray="4 4" />
        <rect class="crosshair-price-bg" x="${width - pad.right + 6}" y="0" width="76" height="20" rx="3" fill="#d7e0dd" />
        <text class="crosshair-price" x="${width - pad.right + 12}" y="0" fill="#07100f" font-size="11" font-weight="800"></text>
        <rect class="crosshair-date-bg" x="0" y="${height - 36}" width="88" height="20" rx="3" fill="#d7e0dd" />
        <text class="crosshair-date" x="0" y="${height - 22}" fill="#07100f" font-size="11" font-weight="800"></text>
      </g>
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
      const dateX = Math.min(width - pad.right - 86, Math.max(pad.left, x - 42));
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
              <strong>${money(zone.low, currency)} - ${money(zone.high, currency)}</strong>
              <p>${escapeHtml(zone.date)} · strength ${number(zone.strength)} · touches ${zone.touches} · distance ${pct(zone.distance_pct)}</p>
            </div>
          `,
        )
        .join("")
    : `<div class="zone-card"><span>Zone map</span><strong>No clean zones</strong><p>This timeframe does not have enough clustered pivots yet.</p></div>`;
}

function scoreChip(label, value) {
  const numeric = Number(value);
  const mood = numeric >= 2 ? "positive" : numeric < 0 ? "negative" : "";
  return `<span class="score-chip ${mood}">${escapeHtml(label)} ${number(value)}</span>`;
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
    ? `${money(item.entry_buy_range[0], currency)} - ${money(item.entry_buy_range[1], currency)}`
    : "Wait";
  return `
    <article class="watch-card" data-symbol="${escapeHtml(item.symbol)}" tabindex="0" role="button">
      <div class="watch-card-head">
        <div>
          <h4>${escapeHtml(item.symbol.replace(".NS", ""))}</h4>
          <p class="company">${escapeHtml(item.company_name)}</p>
        </div>
        <div class="rank-pill">#${index + 1}</div>
      </div>
      <div class="watch-price">
        <div><span>Price</span><strong>${money(item.current_price, currency)}</strong></div>
        <div><span>Action</span><strong>${escapeHtml(item.action)}</strong></div>
        <div><span>Entry</span><strong>${entry}</strong></div>
        <div><span>Target / SL</span><strong>${money(item.target, currency)} / ${money(item.stop_loss, currency)}</strong></div>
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
      els.stock.value = card.dataset.symbol.replace(".NS", "");
      form.dispatchEvent(new Event("submit"));
      window.scrollTo({ top: document.querySelector("#result").offsetTop - 12, behavior: "smooth" });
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
  if (!els.watchlistPanel || !els.watchlistGrid) return;
  els.watchlistPanel.classList.remove("collapsed");
  els.toggleWatchlist.textContent = "Close Watchlist";
  els.watchlistStatus.textContent = force
    ? "Refreshing live watchlist..."
    : "Loading potential short-term and long-term setups...";
  els.refreshWatchlist.disabled = true;
  try {
    const params = new URLSearchParams({
      ssl: "auto",
      limit: "8",
      refresh: force ? "1" : "0",
    });
    const response = await fetch(`${API_BASE}/api/watchlist?${params.toString()}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Watchlist scan failed.");
    watchlistData = data;
    renderWatchlist();
    els.watchlistStatus.textContent = `${data.cached ? "Cached" : "Live"} scan: ${data.analyzed_count}/${data.universe_count} stocks ranked at ${data.generated_at}`;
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
  els.chartSubtitle.textContent = `${frame.label} candles with demand/supply zones and trendline`;
  drawCandlestickChart(frame, currency);
  renderZones(frame, currency);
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

  resultEl.classList.remove("hidden");
  els.symbol.textContent = data.symbol;
  els.company.textContent = data.company_name;
  els.price.textContent = `${money(data.current_price, currency)} current price`;
  els.action.textContent = rec.action;
  els.confidence.textContent = rec.confidence;
  els.actionCard.className = `action-card ${String(rec.action).toLowerCase()}`;

  els.buyRange.textContent = rec.entry_buy_range
    ? `${money(rec.entry_buy_range[0], currency)} - ${money(rec.entry_buy_range[1], currency)}`
    : "Avoid fresh buy";
  els.holdTarget.textContent = `${money(rec.hold_target_3_6m[0], currency)} - ${money(rec.hold_target_3_6m[1], currency)}`;
  els.takeProfit.textContent = `${money(rec.sell_targets_if_holding.take_profit_1, currency)} / ${money(rec.sell_targets_if_holding.take_profit_2, currency)}`;
  els.stopLoss.textContent = money(rec.sell_targets_if_holding.stop_loss, currency);

  renderChartPane();

  els.technicalGrid.innerHTML = [
    metric("SMA20", money(tech.sma20, currency)),
    metric("SMA50", money(tech.sma50, currency)),
    metric("SMA200", money(tech.sma200, currency)),
    metric("RSI14", number(tech.rsi14)),
    metric("MACD", number(tech.macd)),
    metric("Support / Resistance", `${money(tech.support_60d, currency)} / ${money(tech.resistance_60d, currency)}`),
    metric(
      "Nearest demand",
      tech.nearest_demand_zone
        ? `${money(tech.nearest_demand_zone.low, currency)} - ${money(tech.nearest_demand_zone.high, currency)}`
        : "N/A",
    ),
    metric(
      "Nearest supply",
      tech.nearest_supply_zone
        ? `${money(tech.nearest_supply_zone.low, currency)} - ${money(tech.nearest_supply_zone.high, currency)}`
        : "N/A",
    ),
  ].join("");

  els.fundamentalGrid.innerHTML = [
    metric("Market cap", compact(fund.market_cap)),
    metric("Trailing PE", number(fund.trailing_pe)),
    metric("Forward PE", number(fund.forward_pe)),
    metric("Price to book", number(fund.price_to_book)),
    metric("Debt to equity", number(fund.debt_to_equity)),
    metric("ROE", pct(fund.return_on_equity)),
    metric("Profit margin", pct(fund.profit_margin)),
    metric("Earnings growth", pct(fund.earnings_growth)),
  ].join("");

  els.movementGrid.innerHTML = [
    metric("1W / 1M return", `${pct(returns["1w"])} / ${pct(returns["1m"])}`),
    metric("3M / 6M return", `${pct(returns["3m"])} / ${pct(returns["6m"])}`),
    metric("1Y return", pct(returns["1y"])),
    metric("52W high / low", `${money(week52.high, currency)} / ${money(week52.low, currency)}`),
    metric("Volatility", pct(hist.annualized_volatility)),
    metric("Max drawdown", pct(hist.max_drawdown)),
  ].join("");

  const fNotes = data.scoring.fundamental_notes || [];
  const tNotes = data.scoring.technical_notes || [];
  els.notes.innerHTML = `
    <div class="note-group">
      <h4>Fundamentals: ${data.scoring.fundamental_score}</h4>
      ${fNotes.map((note) => `<p>${escapeHtml(note)}</p>`).join("")}
    </div>
    <div class="note-group">
      <h4>Technicals: ${data.scoring.technical_score}</h4>
      ${tNotes.map((note) => `<p>${escapeHtml(note)}</p>`).join("")}
    </div>
  `;

  const news = data.news || [];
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
    : `<p>No news returned by the data source.</p>`;

  if (data.data_warnings && data.data_warnings.length) {
    els.warnings.classList.remove("hidden");
    els.warnings.innerHTML = data.data_warnings.map((warning) => `<p>${escapeHtml(warning)}</p>`).join("");
  } else {
    els.warnings.classList.add("hidden");
    els.warnings.innerHTML = "";
  }
}

timeframeTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    activeTimeframe = tab.dataset.timeframe;
    hideTooltip();
    renderChartPane();
  });
});

watchlistTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    activeWatchlist = tab.dataset.watchlist;
    renderWatchlist();
  });
});

els.toggleWatchlist.addEventListener("click", () => {
  const isCollapsed = els.watchlistPanel.classList.toggle("collapsed");
  els.toggleWatchlist.textContent = isCollapsed ? "Open Watchlist" : "Close Watchlist";
  if (!isCollapsed && !watchlistData) {
    loadWatchlist(false);
  }
});

els.refreshWatchlist.addEventListener("click", () => {
  loadWatchlist(true);
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const stock = els.stock.value.trim();
  if (!stock) return;

  setStatus(`Analyzing ${stock}...`);
  resultEl.classList.add("hidden");
  hideTooltip();

  try {
    const params = new URLSearchParams({
      stock,
      period: els.period.value,
      interval: "1d",
      ssl: "auto",
    });
    const response = await fetch(`${API_BASE}/api/analyze?${params.toString()}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Analysis failed.");
    activeTimeframe = "daily";
    render(data);
    const dailyCandles = data.timeframe_charts?.daily?.candles?.length || data.chart_data?.length || 0;
    setStatus(`Updated ${data.symbol} with ${dailyCandles} daily candles, ${data.news.length} news items, and multi-timeframe zones.`);
  } catch (error) {
    setStatus(error.message || String(error), "error");
  }
});

form.dispatchEvent(new Event("submit"));
