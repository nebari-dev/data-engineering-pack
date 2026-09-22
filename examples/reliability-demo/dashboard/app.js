const STATE_URL = "state.json";
const REFRESH_MS = 2000;

const currency = new Intl.NumberFormat("en-US", {
  currency: "USD",
  maximumFractionDigits: 0,
  notation: "compact",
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
    return "Auto refresh on";
  }
  return `Updated ${new Date(value).toLocaleTimeString()}`;
}

function statusLabel(status) {
  if (status === "trusted" || status === "pass") {
    return "Trusted";
  }
  if (status === "blocked" || status === "hold") {
    return "Blocked";
  }
  return "Waiting";
}

function setStatus(status) {
  const element = byId("data-status");
  element.textContent = statusLabel(status);
  element.className = `status-pill status-${status || "waiting"}`;
}

function renderMetrics(metrics) {
  byId("metric-revenue").textContent = currency.format(Number(metrics.revenue || 0));
  byId("metric-orders").textContent = integer.format(Number(metrics.orders || 0));
  byId("metric-lines").textContent = integer.format(Number(metrics.lines || 0));
  byId("metric-published-through").textContent = metrics.publishedThrough || "None";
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
  byId("update-status").textContent = statusLabel(status);
  byId("update-delivery-period").textContent = update.deliveryPeriod || "None";
  byId("update-affected-period").textContent = update.affectedPeriod || "None";
  byId("update-action").textContent = actionLabel(status);
  byId("update-check").textContent = "Monthly revenue consistency";
}

function renderRecent(updates) {
  const body = byId("recent-updates");
  body.replaceChildren();

  for (const update of updates) {
    const row = document.createElement("tr");
    const delivery = document.createElement("td");
    const status = document.createElement("td");
    const month = document.createElement("td");
    const badge = document.createElement("span");

    delivery.textContent = update.deliveryPeriod || update.deliveryDate || "None";
    badge.className = `badge status-${update.status === "hold" ? "blocked" : "trusted"}`;
    badge.textContent = statusLabel(update.status);
    status.append(badge);
    month.textContent = update.affectedPeriod || "None";

    row.append(delivery, status, month);
    body.append(row);
  }
}

async function refresh() {
  const response = await fetch(`${STATE_URL}?t=${Date.now()}`, { cache: "no-store" });
  const state = await response.json();

  byId("title").textContent = state.title || "Revenue Performance";
  byId("status-detail").textContent = state.statusDetail || "Waiting for delivery data";
  byId("updated-at").textContent = formatTime(state.generatedAt);
  byId("filter-date-range").textContent = state.filters?.dateRange || "Jan 1995 to Dec 1995";
  byId("filter-region").textContent = state.filters?.region || "All";
  byId("filter-segment").textContent = state.filters?.segment || "All";

  setStatus(state.dataStatus || "waiting");
  renderMetrics(state.metrics || {});
  renderChart(state.monthlyRevenue || []);
  renderLatest(state.latestUpdate || {});
  renderRecent(state.recentUpdates || []);
}

refresh().catch(console.error);
setInterval(() => refresh().catch(console.error), REFRESH_MS);
