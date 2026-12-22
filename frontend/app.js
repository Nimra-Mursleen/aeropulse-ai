/* AeroPulse AI — Interactive PWA Client (Zero external dependencies) */

const STORAGE_KEYS = {
  watchlist: "aeropulse_watchlist_v1",
  theme: "aeropulse_theme_v1",
  groqKey: "aeropulse_groq_key_v1",
};

const state = {
  options: null,
  health: null,
  analytics: null,
  currentPrediction: null,
  chatHistory: [],
  watchlist: [],
  deferredInstallPrompt: null,
};

const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DOW_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

// ==================== UTILITIES ====================
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function formatDuration(mins) {
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return h > 0 ? `${h}h ${m}m` : `${m}m`;
}

function riskClass(prob) {
  if (prob > 60) return "high";
  if (prob > 30) return "mod";
  return "low";
}

function showToast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => { el.hidden = true; }, 2600);
}

function getHeaders() {
  const headers = { "Content-Type": "application/json" };
  const key = localStorage.getItem(STORAGE_KEYS.groqKey);
  if (key) headers["X-Groq-Api-Key"] = key;
  return headers;
}

function renderMarkdownLite(text) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\n/g, "<br>");
}

// ==================== THEME ====================
function initTheme() {
  const saved = localStorage.getItem(STORAGE_KEYS.theme) || "light";
  applyTheme(saved);
  $("#theme-btn").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(next);
    localStorage.setItem(STORAGE_KEYS.theme, next);
  });
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $("#theme-icon-moon").hidden = theme === "dark";
  $("#theme-icon-sun").hidden = theme !== "dark";
}

// ==================== NAVIGATION ====================
function switchView(viewName) {
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${viewName}`));
  $$("[data-view]").forEach((btn) => {
    if (btn.tagName === "BUTTON") {
      btn.classList.toggle("active", btn.dataset.view === viewName);
    }
  });
  if (viewName === "analytics" && !state.analytics) {
    loadAnalytics();
  }
  if (viewName === "watchlist") {
    renderWatchlist();
  }
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function initNav() {
  $$("[data-view]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.preventDefault();
      switchView(el.dataset.view);
    });
  });
  $$("[data-goto]").forEach((el) => {
    el.addEventListener("click", () => switchView(el.dataset.goto));
  });
  $$("[data-plan]").forEach((el) => {
    el.addEventListener("click", () => {
      showToast(`${el.dataset.plan} opens in Phase 2 (JazzCash/Easypaisa/Card) — free during beta!`);
    });
  });
}

// ==================== PWA INSTALL & SW ====================
function initPWA() {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    state.deferredInstallPrompt = e;
    $("#install-btn").hidden = false;
  });
  $("#install-btn").addEventListener("click", async () => {
    if (!state.deferredInstallPrompt) return;
    state.deferredInstallPrompt.prompt();
    const { outcome } = await state.deferredInstallPrompt.userChoice;
    if (outcome === "accepted") {
      $("#install-btn").hidden = true;
      showToast("AeroPulse AI installed!");
    }
    state.deferredInstallPrompt = null;
  });
}

// ==================== API LOADERS ====================
async function loadHealth() {
  const pill = $("#status-pill");
  const txt = $("#status-text");
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    state.health = data;
    if (data.model_loaded) {
      pill.classList.add("ready");
      pill.classList.remove("error");
      txt.textContent = data.groq_configured ? "ML + Groq Ready" : "ML + Local RAG";
    } else {
      pill.classList.add("error");
      txt.textContent = "Model Error";
    }
    if (data.dataset_flights > 0) {
      const heroBadge = $("#hero-flights-badge");
      if (heroBadge) heroBadge.textContent = `${data.dataset_flights.toLocaleString()} Flights`;
    }
  } catch {
    pill.classList.add("error");
    txt.textContent = "Offline";
  }
}

function formatAirportLabel(a, sep = " — ") {
  if (a.city && a.city.trim().toUpperCase() !== a.code.trim().toUpperCase()) {
    return `${a.code}${sep}${escapeHtml(a.city)}`;
  }
  return escapeHtml(a.code);
}

async function loadOptions() {
  const res = await fetch("/api/options");
  const data = await res.json();
  state.options = data;

  const airlineSel = $("#airline-select");
  airlineSel.innerHTML = data.airlines
    .map((a) => `<option value="${a.code}">${escapeHtml(a.name)} (${a.code})</option>`)
    .join("");
  if (data.airlines.some((a) => a.code === "DL")) airlineSel.value = "DL";

  const originSel = $("#origin-select");
  originSel.innerHTML = data.origins
    .map((a) => `<option value="${a.code}">${formatAirportLabel(a)}</option>`)
    .join("");
  if (data.origins.some((a) => a.code === "ATL")) originSel.value = "ATL";

  const destSel = $("#dest-select");
  destSel.innerHTML = data.destinations
    .map((a) => `<option value="${a.code}">${formatAirportLabel(a)}</option>`)
    .join("");
  if (data.destinations.some((a) => a.code === "LAX")) destSel.value = "LAX";

  const dateInput = $("#date-input");
  dateInput.min = data.today;
  dateInput.value = data.today;
  const maxDate = new Date(data.today + "T00:00:00");
  maxDate.setFullYear(maxDate.getFullYear() + 1);
  dateInput.max = maxDate.toISOString().split("T")[0];
}

// ==================== PREDICTION ====================
async function runPrediction(overrideTime = null) {
  const errEl = $("#form-error");
  errEl.hidden = true;

  if (overrideTime) {
    $("#time-input").value = overrideTime;
    syncQuickTimeChips(overrideTime);
  }

  const payload = {
    airline: $("#airline-select").value,
    origin: $("#origin-select").value,
    dest: $("#dest-select").value,
    date: $("#date-input").value,
    time: $("#time-input").value,
  };

  if (payload.origin === payload.dest) {
    errEl.textContent = "Origin and destination airports cannot be the same.";
    errEl.hidden = false;
    return;
  }

  const btn = $("#predict-btn");
  btn.disabled = true;
  btn.querySelector(".btn-label").textContent = "Analyzing...";
  btn.querySelector(".btn-spinner").hidden = false;

  try {
    const res = await fetch("/api/predict", {
      method: "POST",
      headers: getHeaders(),
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Prediction failed");

    state.currentPrediction = data;
    state.chatHistory = [];
    localStorage.setItem("aeropulse_last_query_v1", JSON.stringify(payload));
    renderPrediction(data);
    updateChatContext();
    renderChatWelcome();
  } catch (e) {
    errEl.textContent = e.message;
    errEl.hidden = false;
  } finally {
    btn.disabled = false;
    btn.querySelector(".btn-label").textContent = "Check Delay Risk";
    btn.querySelector(".btn-spinner").hidden = true;
  }
}

function renderPrediction(data) {
  $("#results-section").hidden = false;

  // Risk card & animated circular gauge
  const card = $("#risk-card");
  card.classList.remove("risk-low", "risk-moderate", "risk-high");
  card.classList.add(`risk-${data.risk_code}`);

  const circ = 515.22;
  const offset = circ - (circ * Math.min(Math.max(data.probability, 0), 100)) / 100;
  requestAnimationFrame(() => {
    $("#gauge-fill").style.strokeDashoffset = offset;
  });
  $("#gauge-value").textContent = `${data.probability.toFixed(1)}%`;
  $("#risk-badge").textContent =
    data.risk_code === "high"
      ? "✕ HIGH RISK"
      : data.risk_code === "moderate"
      ? "! MODERATE RISK"
      : "✓ ON TIME EXPECTED";
  $("#risk-meta").textContent = `${data.flight.airline_name} · ${data.flight.date} at ${data.flight.time}`;

  // Route overview
  $("#model-tag").textContent = data.model_type || "ML Model";
  $("#res-origin-code").textContent = data.flight.origin.code;
  $("#res-origin-city").textContent = data.flight.origin.city;
  $("#res-dest-code").textContent = data.flight.dest.code;
  $("#res-dest-city").textContent = data.flight.dest.city;
  $("#res-distance").textContent = `${Math.round(data.flight.distance_miles).toLocaleString()} mi`;
  $("#res-duration").textContent = formatDuration(data.flight.est_duration_min);
  $("#res-route-rate").textContent = data.route_stats ? `${data.route_stats.delay_rate.toFixed(1)}%` : "N/A";
  $("#res-route-count").textContent = data.route_stats ? data.route_stats.flights.toLocaleString() : "N/A";
  $("#res-best-slot").textContent = data.best_time
    ? `${data.best_time.time} (${data.best_time.probability.toFixed(1)}%)`
    : "—";

  // Update save button state
  updateSaveButtonState();

  // Interactive time comparison bar chart
  renderColumnChart(
    "#time-chart",
    data.time_comparison.map((t) => ({
      label: formatHourShort(t.time),
      value: t.probability,
      active: t.is_selected,
      payload: t.time,
    })),
    {
      suffix: "%",
      colorByRisk: true,
      onClick: (timeVal) => runPrediction(timeVal),
    }
  );

  // Historical delay breakdown
  const maxMin = Math.max(...data.delay_breakdown.map((d) => d.avg_minutes), 1);
  renderHorizontalBars(
    "#reasons-chart",
    data.delay_breakdown.map((d) => ({
      label: d.label,
      value: d.avg_minutes,
      display: `${d.avg_minutes.toFixed(1)} min`,
      pct: (d.avg_minutes / maxMin) * 100,
      tone: d.avg_minutes > 30 ? "high" : d.avg_minutes > 15 ? "mod" : "low",
    }))
  );

  // Airline comparison
  const maxAirlineProb = Math.max(...data.airline_comparison.map((a) => a.probability), 1);
  renderHorizontalBars(
    "#airline-compare-chart",
    data.airline_comparison.map((a) => ({
      label: `${a.name} (${a.code})`,
      value: a.probability,
      display: `${a.probability.toFixed(1)}%`,
      pct: (a.probability / Math.max(maxAirlineProb, 70)) * 100,
      tone: riskClass(a.probability),
      selected: a.is_selected,
    }))
  );

  // RAG Advisor
  const adv = data.rag_advice || {};
  $("#advisor-provider").textContent = adv.provider_label || "RAG Advisor";
  $("#advisor-interpretation").textContent = adv.risk_interpretation || "Advice unavailable.";
  $("#advisor-factors").innerHTML = (adv.key_factors || [])
    .map((f) => `<span class="factor-badge">${escapeHtml(f)}</span>`)
    .join("");
  $("#advisor-tips").innerHTML = (adv.tips || [])
    .map((t) => `<li>${escapeHtml(t)}</li>`)
    .join("");
  $("#advisor-sources").innerHTML = (adv.sources || [])
    .map((s) => `<span class="source-chip">Source: ${escapeHtml(s.title)}</span>`)
    .join("");

  $("#results-section").scrollIntoView({ behavior: "smooth", block: "start" });
}

function formatHourShort(hhmm) {
  const h = parseInt(hhmm.split(":")[0], 10);
  if (h === 0) return "12a";
  if (h === 12) return "12p";
  return h > 12 ? `${h - 12}p` : `${h}a`;
}

// ==================== ZERO-CDN SVG CHARTS ====================
function renderColumnChart(selector, items, opts = {}) {
  const el = $(selector);
  if (!el || !items.length) return;
  const W = 520;
  const H = 200;
  const padL = 32;
  const padR = 12;
  const padT = 22;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const maxVal = Math.max(...items.map((d) => d.value), opts.minMax || 10) * 1.15;
  const step = plotW / items.length;
  const barW = Math.min(44, step * 0.62);

  const gridLines = [0, 0.5, 1].map((f) => {
    const y = padT + plotH - f * plotH;
    const val = Math.round(maxVal * f);
    return `
      <line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--border)" stroke-dasharray="3 3"/>
      <text x="${padL - 6}" y="${y + 4}" text-anchor="end" font-size="10" fill="var(--text-soft)">${val}</text>
    `;
  }).join("");

  const bars = items.map((d, i) => {
    const cx = padL + i * step + step / 2;
    const bh = Math.max(4, (d.value / maxVal) * plotH);
    const x = cx - barW / 2;
    const y = padT + plotH - bh;
    let fill = "var(--brand)";
    if (opts.colorByRisk) {
      const rc = riskClass(d.value);
      fill = rc === "high" ? "var(--high)" : rc === "mod" ? "var(--mod)" : "var(--low)";
    }
    const stroke = d.active ? "var(--text)" : "none";
    const labelColor = d.active ? "var(--text)" : "var(--text-soft)";
    const labelWeight = d.active ? "800" : "600";
    return `
      <g class="bar-rect" data-idx="${i}">
        <rect x="${x}" y="${y}" width="${barW}" height="${bh}" rx="6" fill="${fill}" fill-opacity="${d.active ? 1 : 0.78}" stroke="${stroke}" stroke-width="${d.active ? 2 : 0}"/>
        <text x="${cx}" y="${y - 6}" text-anchor="middle" font-size="10" font-weight="700" fill="var(--text)">${d.value.toFixed(opts.decimals ?? 0)}${opts.suffix || ""}</text>
        <text x="${cx}" y="${H - 9}" text-anchor="middle" font-size="10" font-weight="${labelWeight}" fill="${labelColor}">${escapeHtml(d.label)}</text>
      </g>
    `;
  }).join("");

  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="bar-chart-svg">${gridLines}${bars}</svg>`;

  if (opts.onClick) {
    el.querySelectorAll(".bar-rect").forEach((g) => {
      g.addEventListener("click", () => {
        const idx = parseInt(g.dataset.idx, 10);
        opts.onClick(items[idx].payload);
      });
    });
  }
}

function renderHorizontalBars(selector, rows) {
  const el = $(selector);
  if (!el) return;
  el.innerHTML = rows.map((r) => `
    <div class="h-bar-row">
      <span class="h-bar-label ${r.selected ? "selected" : ""}" title="${escapeHtml(r.label)}">${escapeHtml(r.label)}</span>
      <div class="h-bar-track">
        <div class="h-bar-fill ${r.tone || ""}" style="width: ${Math.max(4, Math.min(100, r.pct))}%"></div>
      </div>
      <span class="h-bar-value">${escapeHtml(r.display)}</span>
    </div>
  `).join("");
}

// ==================== ANALYTICS VIEW ====================
async function loadAnalytics() {
  try {
    const res = await fetch("/api/analytics");
    if (!res.ok) throw new Error("Analytics unavailable");
    const data = await res.json();
    state.analytics = data;
    renderAnalytics(data);
  } catch (e) {
    $("#analytics-kpis").innerHTML = `<div class="card">${escapeHtml(e.message)}</div>`;
  }
}

function renderAnalytics(data) {
  const s = data.summary;
  $("#analytics-kpis").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Analyzed Flights</div>
      <div class="kpi-value">${(s.total_flights || 0).toLocaleString()}</div>
      <div class="kpi-sub">${(s.cancelled_flights || 0).toLocaleString()} cancelled excluded</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Overall Delay Rate</div>
      <div class="kpi-value">${s.overall_delay_rate ?? 0}%</div>
      <div class="kpi-sub">Departures delayed &gt; 15 min</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Avg Departure Delay</div>
      <div class="kpi-value">${s.avg_dep_delay ?? 0}m</div>
      <div class="kpi-sub">Across all flights</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Network Coverage</div>
      <div class="kpi-value">${(s.unique_routes || 0).toLocaleString()}</div>
      <div class="kpi-sub">${s.unique_airlines || 0} airlines · ${s.unique_origins || 0} airports</div>
    </div>
  `;

  // Hourly (compact every 2 hours or all non-empty hours 5..23)
  const hourly = (data.hourly || []).filter((h) => h.hour >= 5 && h.hour <= 23 && h.hour % 2 === 1);
  renderColumnChart(
    "#analytics-hourly",
    hourly.map((h) => ({
      label: formatHourShort(`${String(h.hour).padStart(2, "0")}:00`),
      value: h.delay_rate,
    })),
    { suffix: "%", colorByRisk: false }
  );

  // Monthly
  renderColumnChart(
    "#analytics-monthly",
    (data.monthly || []).map((m) => ({
      label: MONTH_NAMES[m.month - 1] || m.month,
      value: m.delay_rate,
    })),
    { suffix: "%" }
  );

  // Day of week
  renderColumnChart(
    "#analytics-dow",
    (data.day_of_week || []).map((d) => ({
      label: DOW_NAMES[d.day - 1] || d.day,
      value: d.delay_rate,
    })),
    { suffix: "%" }
  );

  // Network root causes
  const maxR = Math.max(...(data.overall_delay_reasons || []).map((r) => r.avg_minutes), 1);
  renderHorizontalBars(
    "#analytics-reasons",
    (data.overall_delay_reasons || []).map((r) => ({
      label: r.label,
      value: r.avg_minutes,
      display: `${r.avg_minutes.toFixed(1)} min`,
      pct: (r.avg_minutes / maxR) * 100,
      tone: r.avg_minutes > 20 ? "high" : r.avg_minutes > 10 ? "mod" : "low",
    }))
  );

  // Airlines leaderboard table
  const tbody = $("#airlines-table tbody");
  tbody.innerHTML = (data.airlines || []).map((a, i) => {
    const tone = a.delay_rate > 24 ? "high" : a.delay_rate > 18 ? "mod" : "low";
    return `
      <tr>
        <td>#${i + 1}</td>
        <td><strong>${escapeHtml(a.name)}</strong></td>
        <td><span class="mono-tag">${escapeHtml(a.code)}</span></td>
        <td>${a.flights.toLocaleString()}</td>
        <td><span class="rate-pill ${tone}">${a.delay_rate.toFixed(1)}%</span></td>
        <td>${a.avg_delay.toFixed(1)} min</td>
      </tr>
    `;
  }).join("");

  // Best & worst airports
  renderHorizontalBars(
    "#best-airports-list",
    (data.best_airports || []).map((ap) => ({
      label: ap.city && ap.city !== ap.code ? `${ap.code} · ${ap.city}` : ap.code,
      display: `${ap.delay_rate.toFixed(1)}%`,
      pct: (ap.delay_rate / 40) * 100,
      tone: "low",
    }))
  );
  renderHorizontalBars(
    "#worst-airports-list",
    (data.worst_airports || []).map((ap) => ({
      label: ap.city && ap.city !== ap.code ? `${ap.code} · ${ap.city}` : ap.code,
      display: `${ap.delay_rate.toFixed(1)}%`,
      pct: (ap.delay_rate / 40) * 100,
      tone: "high",
    }))
  );
}

// ==================== WATCHLIST ====================
function loadWatchlist() {
  try {
    state.watchlist = JSON.parse(localStorage.getItem(STORAGE_KEYS.watchlist) || "[]");
  } catch {
    state.watchlist = [];
  }
  updateWatchlistCount();
}

function saveWatchlist() {
  localStorage.setItem(STORAGE_KEYS.watchlist, JSON.stringify(state.watchlist));
  updateWatchlistCount();
}

function updateWatchlistCount() {
  const badge = $("#watchlist-count");
  badge.textContent = state.watchlist.length;
  badge.hidden = state.watchlist.length === 0;
}

function flightKey(pred) {
  const f = pred.flight;
  return `${f.airline}-${f.origin.code}-${f.dest.code}-${f.date}-${f.time}`;
}

function updateSaveButtonState() {
  const btn = $("#save-watchlist-btn");
  const label = $("#save-watchlist-label");
  if (!state.currentPrediction) return;
  const key = flightKey(state.currentPrediction);
  const exists = state.watchlist.some((w) => w.key === key);
  btn.classList.toggle("saved", exists);
  label.textContent = exists ? "Saved" : "Save";
}

function toggleSaveCurrent() {
  if (!state.currentPrediction) return;
  const key = flightKey(state.currentPrediction);
  const idx = state.watchlist.findIndex((w) => w.key === key);
  if (idx >= 0) {
    state.watchlist.splice(idx, 1);
    showToast("Removed from Watchlist");
  } else {
    state.watchlist.unshift({
      key,
      savedAt: new Date().toISOString(),
      ...state.currentPrediction,
    });
    showToast("Saved to Watchlist");
  }
  saveWatchlist();
  updateSaveButtonState();
}

function renderWatchlist() {
  const empty = $("#watchlist-empty");
  const grid = $("#watchlist-grid");
  if (!state.watchlist.length) {
    empty.hidden = false;
    grid.innerHTML = "";
    return;
  }
  empty.hidden = true;
  grid.innerHTML = state.watchlist.map((w, i) => {
    const tone = w.risk_code === "high" ? "high" : w.risk_code === "moderate" ? "mod" : "low";
    return `
      <div class="card watch-card">
        <div class="watch-top">
          <div class="watch-route">${escapeHtml(w.flight.origin.code)} → ${escapeHtml(w.flight.dest.code)}</div>
          <span class="rate-pill ${tone}">${w.probability.toFixed(1)}%</span>
        </div>
        <div class="watch-meta">
          <strong>${escapeHtml(w.flight.airline_name)}</strong> (${escapeHtml(w.flight.airline)})<br>
          ${escapeHtml(w.flight.date)} at ${escapeHtml(w.flight.time)} · ${Math.round(w.flight.distance_miles)} mi
        </div>
        <div class="watch-meta">${escapeHtml(w.prediction)} · Best slot: <strong>${escapeHtml(w.best_time?.time || "—")}</strong></div>
        <div class="watch-actions">
          <button class="secondary-btn" style="margin-top:0;" data-rerun="${i}">Re-analyze</button>
          <button class="pill-btn danger" data-remove="${i}">Delete</button>
        </div>
      </div>
    `;
  }).join("");

  grid.querySelectorAll("[data-rerun]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const item = state.watchlist[parseInt(btn.dataset.rerun, 10)];
      $("#airline-select").value = item.flight.airline;
      $("#origin-select").value = item.flight.origin.code;
      $("#dest-select").value = item.flight.dest.code;
      $("#date-input").value = item.flight.date;
      $("#time-input").value = item.flight.time;
      syncQuickTimeChips(item.flight.time);
      switchView("predict");
      runPrediction();
    });
  });

  grid.querySelectorAll("[data-remove]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.watchlist.splice(parseInt(btn.dataset.remove, 10), 1);
      saveWatchlist();
      renderWatchlist();
      updateSaveButtonState();
    });
  });
}

// ==================== CHAT ====================
function updateChatContext() {
  const bar = $("#chat-context-text");
  if (!state.currentPrediction) {
    bar.textContent = "No flight selected yet — general aviation knowledge active.";
    return;
  }
  const p = state.currentPrediction;
  bar.textContent = `Active flight: ${p.flight.airline_name} ${p.flight.origin.code} → ${p.flight.dest.code} (${p.flight.date} ${p.flight.time}) · ${p.probability.toFixed(1)}% ${p.prediction}`;
}

function renderChatWelcome() {
  const box = $("#chat-messages");
  box.innerHTML = "";
  const msg = state.currentPrediction
    ? `I'm ready to answer questions about **${state.currentPrediction.flight.airline_name} ${state.currentPrediction.flight.origin.code} → ${state.currentPrediction.flight.dest.code}** (${state.currentPrediction.probability.toFixed(1)}% delay probability). Ask about better times, alternative carriers, delay causes, or passenger rights.`
    : "Hi! I'm **AeroPulse AI**. Run a prediction for tailored insights, or ask me any general question about flight delays, airports, seasons, or passenger compensation.";
  appendChatMessage("assistant", msg, "AeroPulse Advisor");
}

function appendChatMessage(role, content, meta = "") {
  const box = $("#chat-messages");
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.innerHTML = role === "assistant" ? renderMarkdownLite(content) : escapeHtml(content);
  if (meta) {
    const m = document.createElement("span");
    m.className = "msg-meta";
    m.textContent = meta;
    div.appendChild(m);
  }
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
}

async function sendChat(text) {
  const trimmed = text.trim();
  if (!trimmed) return;
  appendChatMessage("user", trimmed);
  state.chatHistory.push({ role: "user", content: trimmed });
  $("#chat-input").value = "";

  const btn = $("#chat-send-btn");
  btn.disabled = true;
  btn.textContent = "...";

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: getHeaders(),
      body: JSON.stringify({
        message: trimmed,
        history: state.chatHistory.slice(-8, -1),
        context: state.currentPrediction,
      }),
    });
    const data = await res.json();
    const srcText = (data.sources || []).map((s) => s.title).slice(0, 2).join(" · ");
    const meta = srcText ? `${data.provider_label} · Sources: ${srcText}` : data.provider_label;
    appendChatMessage("assistant", data.reply || "No response received.", meta);
    state.chatHistory.push({ role: "assistant", content: data.reply || "" });
  } catch {
    appendChatMessage("assistant", "Sorry, I couldn't reach the backend server.", "Offline");
  } finally {
    btn.disabled = false;
    btn.textContent = "Send";
  }
}

// ==================== SETTINGS MODAL ====================
function openSettings() {
  const h = state.health || {};
  $("#system-grid").innerHTML = `
    <div class="sys-item"><span>ML Model</span><strong>${h.model_loaded ? escapeHtml(h.model_type) : "Not loaded"}</strong></div>
    <div class="sys-item"><span>Dataset Stats</span><strong>${(h.dataset_flights || 0).toLocaleString()} flights</strong></div>
    <div class="sys-item"><span>RAG Knowledge</span><strong>${h.rag_docs || 0} docs (${escapeHtml(h.retrieval_mode || "tfidf")})</strong></div>
    <div class="sys-item"><span>Server Groq Key</span><strong>${h.groq_configured ? "Configured (.env)" : "Not set (Local RAG)"}</strong></div>
  `;
  $("#groq-key-input").value = localStorage.getItem(STORAGE_KEYS.groqKey) || "";
  $("#settings-modal").hidden = false;
}

function syncQuickTimeChips(timeVal) {
  $$(".quick-times .chip-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.time === timeVal);
  });
}

// ==================== INIT ====================
async function init() {
  initTheme();
  initNav();
  initPWA();
  loadWatchlist();
  renderChatWelcome();

  // Form bindings
  $("#predict-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runPrediction();
  });
  $("#swap-btn").addEventListener("click", () => {
    const o = $("#origin-select");
    const d = $("#dest-select");
    const tmp = o.value;
    o.value = d.value;
    d.value = tmp;
  });
  $$(".quick-times .chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("#time-input").value = btn.dataset.time;
      syncQuickTimeChips(btn.dataset.time);
    });
  });
  $("#time-input").addEventListener("input", (e) => syncQuickTimeChips(e.target.value));

  $("#save-watchlist-btn").addEventListener("click", toggleSaveCurrent);
  $("#print-btn").addEventListener("click", () => window.print());
  $("#open-chat-btn").addEventListener("click", () => switchView("advisor"));

  // Route preset quick chips (HCI: Recognition over recall)
  $$("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const [al, orig, dest] = btn.dataset.preset.split(",");
      $("#airline-select").value = al;
      $("#origin-select").value = orig;
      $("#dest-select").value = dest;
      validateRouteInline();
      showToast(`Route set: ${orig} → ${dest}`);
    });
  });

  // Reset form (HCI: User control & freedom)
  $("#reset-form-btn").addEventListener("click", () => {
    $("#airline-select").value = "DL";
    $("#origin-select").value = "ATL";
    $("#dest-select").value = "LAX";
    if (state.options?.today) $("#date-input").value = state.options.today;
    $("#time-input").value = "12:00";
    syncQuickTimeChips("12:00");
    $("#form-error").hidden = true;
    showToast("Form reset");
  });

  // Live error prevention (HCI: Error prevention)
  function validateRouteInline() {
    const errEl = $("#form-error");
    const same = $("#origin-select").value && $("#origin-select").value === $("#dest-select").value;
    if (same) {
      errEl.textContent = "Origin and destination cannot be the same airport. Please choose different cities.";
      errEl.hidden = false;
      $("#predict-btn").disabled = true;
    } else {
      errEl.hidden = true;
      $("#predict-btn").disabled = false;
    }
  }
  $("#origin-select").addEventListener("change", validateRouteInline);
  $("#dest-select").addEventListener("change", validateRouteInline);

  $("#clear-watchlist-btn").addEventListener("click", () => {
    if (!state.watchlist.length) return;
    if (!window.confirm("Remove all saved flights from your Watchlist?")) return;
    state.watchlist = [];
    saveWatchlist();
    renderWatchlist();
    updateSaveButtonState();
    showToast("Watchlist cleared");
  });

  // Help modal (HCI: Help & documentation)
  $("#help-btn").addEventListener("click", () => { $("#help-modal").hidden = false; });
  $("#close-help-btn").addEventListener("click", () => { $("#help-modal").hidden = true; });
  $("#got-it-help-btn").addEventListener("click", () => { $("#help-modal").hidden = true; });
  $("#help-modal").addEventListener("click", (e) => {
    if (e.target.id === "help-modal") $("#help-modal").hidden = true;
  });

  // Keyboard Escape closes modals
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      $("#settings-modal").hidden = true;
      $("#help-modal").hidden = true;
    }
  });

  // Chat bindings
  $("#chat-form").addEventListener("submit", (e) => {
    e.preventDefault();
    sendChat($("#chat-input").value);
  });
  $$("#chat-suggestions .chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => sendChat(btn.dataset.q));
  });
  $("#clear-chat-btn").addEventListener("click", () => {
    state.chatHistory = [];
    renderChatWelcome();
  });

  // Settings modal bindings
  $("#settings-btn").addEventListener("click", openSettings);
  $("#close-settings-btn").addEventListener("click", () => { $("#settings-modal").hidden = true; });
  $("#settings-modal").addEventListener("click", (e) => {
    if (e.target.id === "settings-modal") $("#settings-modal").hidden = true;
  });
  $("#save-key-btn").addEventListener("click", () => {
    const val = $("#groq-key-input").value.trim();
    if (val) localStorage.setItem(STORAGE_KEYS.groqKey, val);
    else localStorage.removeItem(STORAGE_KEYS.groqKey);
    $("#settings-modal").hidden = true;
    showToast("Settings saved");
  });
  $("#clear-key-btn").addEventListener("click", () => {
    localStorage.removeItem(STORAGE_KEYS.groqKey);
    $("#groq-key-input").value = "";
    showToast("Browser key cleared");
  });

  await Promise.all([loadHealth(), loadOptions()]);

  // Restore last searched route if saved locally (HCI: Efficiency)
  try {
    const last = JSON.parse(localStorage.getItem("aeropulse_last_query_v1") || "null");
    if (last) {
      if (last.airline) $("#airline-select").value = last.airline;
      if (last.origin) $("#origin-select").value = last.origin;
      if (last.dest) $("#dest-select").value = last.dest;
      if (last.time) {
        $("#time-input").value = last.time;
        syncQuickTimeChips(last.time);
      }
    }
  } catch {}
}

document.addEventListener("DOMContentLoaded", init);
