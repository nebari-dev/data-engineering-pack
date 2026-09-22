const STATE_URL = "state.json";
const REFRESH_MS = 2000;
let snapshotGeneratedAt;

const currency = new Intl.NumberFormat("en-US", {
  currency: "USD",
  maximumFractionDigits: 0,
  notation: "compact",
  style: "currency",
});

const detailedCurrency = new Intl.NumberFormat("en-US", {
  currency: "USD",
  maximumFractionDigits: 2,
  minimumFractionDigits: 2,
  style: "currency",
});

const integer = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 0,
});

function byId(id) {
  return document.getElementById(id);
}

function formatTime(value) {
  if (!value) {
    return "Waiting for dashboard data";
  }
  return `Snapshot ${new Date(value).toLocaleTimeString()}`;
}

function statusLabel(status) {
  if (status === "trusted" || status === "pass") {
    return "Published";
  }
  if (status === "blocked" || status === "hold") {
    return "Blocked";
  }
  return status === "waiting" ? "Waiting" : "No published data";
}

function formatMoney(value) {
  return value === null || value === undefined ? "None" : detailedCurrency.format(Number(value));
}

function formatDifference(value) {
  if (value === null || value === undefined) {
    return "None";
  }
  const amount = Number(value);
  return `${amount > 0 ? "+" : ""}${detailedCurrency.format(amount)}`;
}

function setStatus(status) {
  const element = byId("data-status");
  element.textContent = status === "trusted" ? "Published" : "No published data";
  element.className = `status-pill status-${status || "waiting"}`;
}

function formatMetric(value, formatter) {
  return value == null ? "Unavailable" : formatter.format(Number(value));
}

function renderMetrics(metrics) {
  byId("metric-revenue").textContent = formatMetric(metrics.revenue, currency);
  byId("metric-orders").textContent = formatMetric(metrics.orders, integer);
  byId("metric-units").textContent = formatMetric(metrics.units, integer);
  byId("metric-average-order-value").textContent = formatMetric(metrics.averageOrderValue, currency);
}

function renderChart(monthlyRevenue) {
  const chart = byId("monthly-chart");
  chart.replaceChildren();

  const values = monthlyRevenue.map((row) => Number(row.revenue || 0));
  const maxValue = Math.max(...values, 1);

  for (const row of monthlyRevenue) {
    const wrapper = document.createElement("div");
    wrapper.className = `month-bar ${row.status}`;

    const bar = document.createElement("div");
    bar.className = "bar";
    const height = row.revenue ? Math.max((Number(row.revenue) / maxValue) * 210, 12) : 18;
    bar.style.height = `${height}px`;

    const value = document.createElement("div");
    value.className = "month-value";
    value.textContent = row.status === "blocked" ? "Blocked" : currency.format(Number(row.revenue || 0));

    const label = document.createElement("div");
    label.className = "month-label";
    label.textContent = row.month.replace(/ (\d{2})(\d{2})$/, " $2");

    wrapper.append(bar, value, label);
    chart.append(wrapper);
  }
}

function actionLabel(status) {
  if (status === "hold") {
    return "Not published";
  }
  if (status === "pass") {
    return "Published";
  }
  return "Waiting for delivery";
}

function renderLatest(update) {
  const status = update.status || "waiting";
  const showComparison = status === "hold";
  const statusElement = byId("update-status");
  statusElement.textContent = statusLabel(status);
  statusElement.className = `badge status-${status === "hold" ? "blocked" : status === "pass" ? "trusted" : "waiting"}`;
  byId("update-delivery-period").textContent = update.deliveryPeriod || "None";
  byId("update-candidate").textContent = update.candidateId || "None";
  byId("update-affected-period").textContent = update.affectedPeriod || "None";
  byId("update-expected").textContent = formatMoney(update.expectedRevenue);
  byId("update-proposed").textContent = formatMoney(update.proposedRevenue);
  byId("update-difference").textContent = formatDifference(update.revenueDelta);
  byId("update-action").textContent = actionLabel(status);
  byId("update-reason").textContent = update.reason || "Failure details unavailable";
  byId("update-reason").hidden = !showComparison;
  for (const [id, value] of [
    ["update-affected", update.affectedPeriod],
    ["update-expected", update.expectedRevenue],
    ["update-proposed", update.proposedRevenue],
    ["update-difference", update.revenueDelta],
  ]) {
    byId(`${id}-row`).hidden = !showComparison || value == null;
  }
}

function renderRecent(updates) {
  const body = byId("recent-updates");
  body.replaceChildren();

  for (const update of updates) {
    const row = document.createElement("tr");
    const delivery = document.createElement("td");
    const candidate = document.createElement("td");
    const status = document.createElement("td");
    const month = document.createElement("td");
    const result = document.createElement("td");
    const badge = document.createElement("span");

    delivery.textContent = update.deliveryPeriod || update.deliveryDate || "None";
    candidate.textContent = update.candidateId || "None";
    badge.className = `badge status-${update.status === "hold" ? "blocked" : "trusted"}`;
    badge.textContent = statusLabel(update.status);
    status.append(badge);
    month.textContent = update.affectedPeriod || "Not applicable";
    result.textContent = actionLabel(update.status);

    row.append(delivery, candidate, status, month, result);
    body.append(row);
  }
}

async function refresh() {
  const response = await fetch(`${STATE_URL}?t=${Date.now()}`, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`Dashboard state request failed with ${response.status}`);
  }
  const state = await response.json();
  const monthlyRevenue = state.monthlyRevenue || [];
  const metrics = state.metrics || {};
  const publishedThrough = metrics.publishedThrough;
  snapshotGeneratedAt = state.generatedAt;

  byId("title").textContent = state.title || "Revenue Performance";
  byId("status-detail").textContent = publishedThrough
    ? `Published through ${publishedThrough}`
    : "No published data";
  byId("updated-at").classList.remove("refresh-error");
  byId("updated-at").textContent = formatTime(snapshotGeneratedAt);
  setStatus(publishedThrough ? "trusted" : "waiting");
  renderMetrics(metrics);
  renderChart(monthlyRevenue);
  renderLatest(state.latestUpdate || {});
  renderRecent(state.recentUpdates || []);
}

function showRefreshError(error) {
  const updatedAt = byId("updated-at");
  updatedAt.classList.add("refresh-error");
  updatedAt.textContent = snapshotGeneratedAt
    ? `Refresh failed · ${formatTime(snapshotGeneratedAt).toLowerCase()}`
    : "Dashboard data unavailable";
  console.error(error);
}

refresh().catch(showRefreshError);
setInterval(() => refresh().catch(showRefreshError), REFRESH_MS);
