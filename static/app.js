"use strict";

const app = document.querySelector("#app");
const dialog = document.querySelector("#editor");
const toast = document.querySelector("#toast");
const filters = { search: "", stage: "", status: "", capacity: "", mode: "", sort: "entered" };
const state = {
  clients: [], account: null, session: null, page: "home", tab: "overview", more: false,
  otherAdmin: false, menuOpen: false, documents: [], documentsClientId: null,
  documentsLoading: false, documentsRequestId: 0, uploadTarget: null, uploadingDoc: null,
  pendingUploads: [], uploadQueueCounter: 0, exportingClientId: null,
};
const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = paise => {
  const value = BigInt(paise || 0);
  const absolute = value < 0n ? -value : value;
  const rupees = absolute / 100n;
  const fraction = absolute % 100n;
  return (value < 0n ? "-" : "") + currency.format(Number(rupees)) +
    (fraction ? "." + String(fraction).padStart(2, "0") : "");
};
const paiseInput = paise => {
  const value = BigInt(paise || 0);
  return String(value / 100n) + "." + String(value % 100n).padStart(2, "0");
};
function parseCurrencyPaise(raw, label = "Amount") {
  const value = String(raw ?? "").trim();
  if (value.length > 15 || !/^\d+(?:\.\d{1,2})?$/.test(value)) {
    throw new Error(label + " must be a non-negative amount with up to two decimal places.");
  }
  const [whole, fraction = ""] = value.split(".");
  const paise = BigInt(whole) * 100n + BigInt((fraction + "00").slice(0, 2));
  if (paise > 10000000000000n) throw new Error(label + " exceeds the allowed maximum.");
  return Number(paise);
}
const dateLabel = date => date ? date.slice(0, 10).split("-").reverse().join("/") : "—";
const clientDateLabel = value => {
  const raw = String(value || "");
  if (!raw) return "—";
  const parsed = new Date(raw + "T00:00:00Z");
  return /^\d{4}-\d{2}-\d{2}$/.test(raw) && !Number.isNaN(parsed.getTime()) &&
    parsed.toISOString().slice(0, 10) === raw ? dateLabel(raw) : raw;
};
const initials = name => name.split(/\s+/).slice(0, 2).map(word => word[0]).join("").toUpperCase();
const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[char]);
const icon = name => '<i data-lucide="' + name + '" aria-hidden="true"></i>';
const brandLogo = '<img class="brand-mark" src="/favicon-48.png?v=2" alt="">';
const brand = '<div class="brand"><div class="logo">' + brandLogo + '</div><div>DISUN<small>ENERGY</small></div></div>';
const brandIcon = '<div class="brand"><button type="button" class="logo" data-act="home" aria-label="Home" title="Home">' +
  brandLogo + '</button></div>';
const repaint = () => window.lucide?.createIcons();
const button = (action, label, glyph, extra = "") => '<button type="button" class="btn ' + extra + '" data-act="' + action + '">' + (glyph ? icon(glyph) : "") + esc(label) + '</button>';
const iconButton = (action, label, glyph, extra = "") => '<button type="button" class="iconbtn ' + extra + '" data-act="' + action + '" aria-label="' + esc(label) + '" title="' + esc(label) + '">' + icon(glyph) + '</button>';
const badge = (label, color) => '<span class="badge ' + color + '"><span class="badge-label">' + esc(label) + '</span></span>';
const statuses = ["Paid", "Partially Paid", "Unpaid", "No Contract"];
const stageColors = ["#f04438", "#f65331", "#fa642a", "#fc7623", "#ff891b", "#ffbb08", "#ffd329", "#e6dc20", "#bdd52a", "#86ca31", "#58b83c", "#32a663"];
const legacyStageProgress = new Map([
  ["Documents Pending", 0], ["Documentation Completed", 1], ["Loan Processing", 2],
  ["KSEB Application", 3], ["Feasibility Approved", 3], ["Installation Scheduled", 6],
  ["Installation in Progress", 6], ["Installation Completed", 7], ["Completion Documents Submitted", 8],
  ["KSEB Inspection", 9], ["Net Meter Installed", 10], ["Plant Commissioned", 11],
  ["Subsidy Processing", 11], ["Project Completed", 11], ["On Hold", -1], ["Cancelled", -1]
]);
const stageColorIndex = stage => {
  const index = state.session.stages.indexOf(stage);
  return index >= 0 ? index : legacyStageProgress.get(stage);
};
const totals = client => {
  const paid = client.payments.reduce((sum, entry) => sum + entry.amount, 0);
  const spent = client.expenses.reduce((sum, entry) => sum + entry.amount, 0);
  const disunRate = client.disunRate || 0;
  const paidToDisun = client.paidToDisun || 0;
  return {
    paid, spent, outstanding: Math.max(0, client.contract - paid),
    disunRate, paidToDisun, balanceToDisun: disunRate - paidToDisun,
    net: paid - disunRate - spent,
    expectedFinalProfit: client.contract - disunRate - spent,
  };
};
const paymentStatus = (client, paid) => client.contract === 0 ? 3 : paid >= client.contract ? 0 : paid > 0 ? 1 : 2;
const stageBadge = stage => {
  const index = stageColorIndex(stage);
  const label = Number.isInteger(index) && index >= 0 && index < state.session.stages.length
    ? state.session.stages[index]
    : stage;
  return Number.isInteger(index) && index >= 0 && index < stageColors.length
    ? badge(label, "neutral current-stage stage-color-" + index)
    : badge(label, "neutral");
};
const current = () => state.clients.find(client => client.id === state.id);
const selected = (value, match) => String(value) === String(match) ? " selected" : "";
const options = (items, value) => items.map(item => {
  const [key, label] = Array.isArray(item) ? item : [item, item];
  return '<option value="' + esc(key) + '"' + selected(key, value) + '>' + esc(label) + '</option>';
}).join("");
const theme = () => document.documentElement.dataset.theme;
const themeButton = () => iconButton("theme", theme() === "dark" ? "Use light mode" : "Use dark mode", theme() === "dark" ? "sun" : "moon");
const menuThemeButton = () => '<button type="button" class="menu-item" role="menuitem" data-act="theme">' +
  icon(theme() === "dark" ? "sun" : "moon") + '<span>' + (theme() === "dark" ? "Use light mode" : "Use dark mode") + '</span></button>';
let toastTimer;
function notify(message) {
  toast.textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.textContent = ""; }, 4500);
}

async function api(path, method = "GET", payload) {
  const response = await fetch("/api" + path, { method, ...(payload === undefined ? {} : {
    headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
  }) });
  const contentType = response.headers.get("Content-Type") || "";
  const data = contentType.includes("application/json") ? await response.json() : {};
  if (response.status === 401 && path !== "/login") {
    state.account = null;
    state.clients = [];
    if (dialog.open) dialog.close();
    render();
  }
  if (!response.ok) {
    const error = new Error(data.error || "The request failed (HTTP " + response.status + ").");
    error.status = response.status;
    throw error;
  }
  return data;
}

function loginView() {
  const accountInput = state.otherAdmin
    ? '<input class="text-input" name="username" autocomplete="username" required maxlength="64">'
    : '<input class="text-input" name="username" autocomplete="username" value="' + esc(state.session.default) + '" readonly>';
  return '<div class="login"><div class="login-theme">' + themeButton() + '</div><main class="login-card">' + brand +
    '<h1>Sign in</h1><p class="sub">Access the DISUN Energy client workspace.</p>' +
    (state.session.preview ? '<p class="sub">Preview workspace with fictional client records.</p>' : "") +
    '<form id="login-form"><label><span>Username</span>' + accountInput +
    '</label><label><span>Password</span><span class="password"><input class="text-input" id="password" type="password" name="password" required autocomplete="current-password" maxlength="256">' +
    iconButton("password", "Show password", "eye") + '</span></label><p class="error" role="alert"></p><button class="btn primary" type="submit">' + icon("log-in") +
    ' Sign in</button>' + button("other-admin", state.otherAdmin ? "Use default account" : "Use another approved account") + '</form></main></div>';
}

function shell(content, title) {
  const nav = (page, label, glyph) => '<button type="button" class="menu-item" role="menuitem" data-act="' + page + '"' +
    (state.page === page || (state.page === "detail" && page === state.origin) ? ' aria-current="page"' : "") +
    '>' + (page === "dashboard" ? brandLogo : icon(glyph)) + '<span>' + label + '</span></button>';
  const bottomActive = action => state.page === action ||
    (action === "home" && state.page === "detail" && state.origin !== "archive");
  const bottomNav = '<nav class="bottom-nav" aria-label="Mobile navigation">' +
    '<button type="button" data-act="bottom-dashboard"' + (bottomActive("dashboard") ? ' aria-current="page"' : "") +
      '>' + brandLogo + '<span>Dashboard</span></button>' +
    '<button type="button" data-act="bottom-clients"' + (bottomActive("home") ? ' aria-current="page"' : "") +
      '>' + icon("users") + '<span>Clients</span></button>' +
    '<button type="button" data-act="bottom-add" class="bottom-nav-add">' + icon("plus") + '<span>Add Client</span></button>' +
    '<button type="button" data-act="bottom-archive"' + (bottomActive("archive") ? ' aria-current="page"' : "") +
      '>' + icon("archive") + '<span>Archive</span></button></nav>';
  return '<div class="shell"><aside class="sidebar">' + brandIcon + '</aside><div><header class="topbar"><div class="crumb"><strong>' + esc(title) +
    '</strong></div><div class="tools"><div class="profile-menu-anchor"><button type="button" class="avatar-trigger" data-act="profile-menu" aria-label="Open account menu" aria-haspopup="menu" aria-expanded="' + state.menuOpen + '" aria-controls="profile-menu">' +
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"></circle><circle cx="12" cy="8" r="3.5" fill="currentColor" stroke="none"></circle><path d="M4.8 19.2a8 8 0 0 1 14.4 0A9.8 9.8 0 0 1 12 22a9.8 9.8 0 0 1-7.2-2.8Z" fill="currentColor" stroke="none"></path></svg></button>' +
    '<div class="profile-menu" id="profile-menu" role="menu" aria-label="Account menu"' + (state.menuOpen ? "" : " hidden") + '>' +
    '<div class="menu-account">MHD SRK<small>Administrator</small></div>' +
    nav("dashboard", "Dashboard", "layout-dashboard") + nav("archive", "Archive", "archive") + menuThemeButton() +
    '<button type="button" class="menu-item" role="menuitem" data-act="logout">' + icon("log-out") + '<span>Sign out</span></button></div></div></div></header><main class="workspace">' + content + '</main>' +
    bottomNav + '</div></div>';
}

function metrics(clients) {
  const summary = clients.reduce((out, client) => {
    const amounts = totals(client);
    out.contract += client.contract;
    for (const key of ["paid", "outstanding", "spent", "net", "expectedFinalProfit"]) out[key] += amounts[key];
    if (!client.disunRateConfigured) out.unconfiguredRates++;
    if (["Finished", "Project Completed"].includes(client.stage)) out.completed++;
    if (!client.archived && !["Finished", "Project Completed", "On Hold", "Cancelled"].includes(client.stage)) out.active++;
    return out;
  }, { contract: 0, paid: 0, outstanding: 0, spent: 0, net: 0, expectedFinalProfit: 0, unconfiguredRates: 0, completed: 0, active: 0 });
  const missingRateNote = summary.unconfiguredRates + " DiSun rate" +
    (summary.unconfiguredRates === 1 ? "" : "s") + " missing";
  const stats = [
    ["Total clients", clients.length, "users", "Includes archived"],
    ["Active projects", summary.active, "activity", "Currently underway"],
    ["Completed", summary.completed, "circle-check", "Projects closed"],
    ["Contract", money(summary.contract), "file-text", "Agreed project value"],
    ["Received", money(summary.paid), "wallet", "Collected to date"],
    ["Outstanding", money(summary.outstanding), "clock-3", "Remaining to collect"],
    ["Total expenses", money(summary.spent), "receipt", "Recorded project costs"],
    ["Profit / loss", summary.unconfiguredRates ? "-" : money(summary.net), "trending-up",
      summary.unconfiguredRates ? missingRateNote :
        "Customer payments received minus total supplier cost and recorded expenses"],
    ["Expected final profit", summary.unconfiguredRates ? "-" : money(summary.expectedFinalProfit), "trending-up",
      summary.unconfiguredRates ? missingRateNote :
        "Projected profit after full contract payment, based on currently recorded costs"]
  ];
  return '<section class="overview" aria-label="Dashboard summary">' + stats.map(([label, value, glyph, note], index) => {
    const tooltip = label === "Profit / loss"
      ? "Customer payments received minus total supplier cost and recorded expenses."
      : label === "Expected final profit"
        ? "Projected profit after full contract payment, based on currently recorded costs."
        : "";
    const incompleteRates = summary.unconfiguredRates > 0;
    return '<article class="stat' + (index >= 7 ? " hero" : "") +
    (index === 8 ? " expected-final-profit-card" : "") + '"><div class="stat-top"><span>' + esc(label) + '</span><span class="stat-icon">' +
    icon(glyph) + '</span></div><div class="stat-value' + (index === 7 ? " " + (incompleteRates ? "neutral-value" : summary.net > 0 ? "positive" : summary.net < 0 ? "negative" : "neutral-value") :
      index === 8 ? " " + (incompleteRates ? "neutral-value" : summary.expectedFinalProfit > 0 ? "positive" : summary.expectedFinalProfit < 0 ? "negative" : "neutral-value") : "") +
    '" title="' + esc(tooltip) + '">' + esc(value) + '</div><div class="stat-note" title="' + esc(note) + '">' + esc(note) + '</div></article>';
  }).join("") + '</section>';
}

function filteredClients() {
  const query = filters.search.trim().toLocaleLowerCase("en-IN");
  const archive = state.page === "archive";
  const rows = state.clients.filter(client => {
    if (client.archived !== archive || (filters.stage && filters.stage !== client.stage) || (filters.mode && filters.mode !== client.mode)) return false;
    if (filters.capacity && Number(filters.capacity) !== client.capacity) return false;
    if (filters.status && Number(filters.status) !== paymentStatus(client, totals(client).paid)) return false;
    return [client.name, client.place, client.phone, client.consumer].some(field => field.toLocaleLowerCase("en-IN").includes(query));
  });
  return rows.sort((a, b) => {
    if (filters.sort === "name") return a.name.localeCompare(b.name, "en-IN");
    if (filters.sort === "outstanding") return totals(b).outstanding - totals(a).outstanding;
    if (filters.sort === "entered") return a.created.localeCompare(b.created) || a.id - b.id;
    if (filters.sort === "created") return b.created.localeCompare(a.created) || b.id - a.id;
    return b[filters.sort].localeCompare(a[filters.sort]);
  });
}

const listHead = ["Client name", "Place", "Capacity", "Work stage", "Payment status", "Outstanding", "Last updated"];
function listRows(clients) {
  if (!clients.length) return '<tr><td colspan="8"><div class="empty">' + icon("folder-open") + '<strong>No clients found</strong><p>' +
    (state.clients.length && Object.values(filters).some((value, index) => index < 5 && value) ? "Try another search or filter." :
      (state.page === "archive" ? "Archived records will appear here." : "Add a client to get started.")) + '</p></div></td></tr>';
  return clients.map(client => {
    const { paid, outstanding } = totals(client);
    const status = paymentStatus(client, paid);
    const cells = [
      '<a class="client-name" href="#client-' + client.id + '"><span class="avatar client-avatar">' + esc(initials(client.name)) + '</span>' + esc(client.name) + '</a>',
      esc(client.place), esc(client.capacity / 1000) + " kW", stageBadge(client.stage), badge(statuses[status], ["mint", "amber", "rose", "neutral"][status]),
      '<span class="money">' + money(outstanding) + '</span>', dateLabel(client.updated)
    ];
    return '<tr data-client="' + client.id + '">' + cells.map((cell, index) => '<td data-label="' + listHead[index] + '">' + cell + '</td>').join("") +
      '<td aria-hidden="true">' + icon("chevron-right") + '</td></tr>';
  }).join("");
}

function listView() {
  const archive = state.page === "archive";
  const clients = state.clients.filter(client => client.archived === archive);
  const rows = filteredClients();
  const capacities = [...new Set(clients.map(client => client.capacity))].sort((a, b) => a - b);
  const stages = [...new Set([...state.session.stages, ...clients.map(client => client.stage)])];
  const select = (key, label, choices) => '<select class="picker" data-filter="' + key + '" aria-label="' + label + '">' + options(choices, filters[key]) + '</select>';
  const actions = archive ? "" : '<div class="heading-actions">' + button("new-client", "Add client", "plus", "primary") + '</div>';
  const heading = archive ? '<div class="heading"><div><h1>Archived clients</h1><p class="sub">Review and restore archived client records.</p></div>' +
    '<div class="heading-actions"><a href="/api/export" class="btn">' + icon("download") + ' Export CSV</a></div></div>' : "";
  const filterPanel = '<div id="client-filter-panel" class="filter-panel" role="group" aria-label="Client filters"' +
    (state.more ? "" : " hidden") + '>' +
    select("stage", "Work stage", [["", "All stages"], ...stages]) +
    select("status", "Payment status", [["", "All payments"], ...statuses.map((status, index) => [index, status])]) +
    select("sort", "Sort clients", [["entered", "Order entered"], ["updated", "Last updated"], ["created", "Newest created"], ["name", "Name A–Z"], ["outstanding", "Highest outstanding"]]) +
    select("capacity", "Plant capacity", [["", "All capacities"], ...capacities.map(capacity => [capacity, capacity / 1000 + " kW"])]) +
    select("mode", "Payment mode", [["", "All payment modes"], ...state.session.modes]) +
    button("reset", "Clear filters") + '</div>';
  return heading +
    '<section class="panel filterable" aria-label="Client directory"><div class="panel-head"><div><h2>' + (archive ? "Archive" : "Client directory") +
    ' <span class="count">' + clients.length + '</span></h2>' +
    (archive ? '<p class="sub">Search previously archived projects.</p>' : "") + '</div>' + actions + '</div>' +
    '<div class="filters"><label class="search">' + icon("search") +
    '<input type="search" aria-label="Search by name, place, phone or consumer number" data-filter="search" placeholder="Search clients…" value="' + esc(filters.search) + '"></label>' +
    '<div class="filter-menu-wrap">' + '<button type="button" class="iconbtn" aria-label="More filters" title="More filters" aria-expanded="' + state.more +
    '" aria-controls="client-filter-panel" data-act="more">' + icon("sliders-horizontal") + '</button>' + filterPanel + '</div></div>' +
    '<div class="table-scroll mobile-cards"><table><thead><tr>' + listHead.map(label => '<th scope="col">' + label + '</th>').join("") +
    '<th scope="col" aria-label="Open"></th></tr></thead><tbody id="list-rows">' + listRows(rows) +
    '</tbody></table></div><div class="table-foot"><span id="row-count">' + rows.length + ' of ' + clients.length + ' clients</span></div></section>';
}

function dashboardView() {
  return '<div class="heading"><div><h1>Client dashboard</h1><p class="sub">Track solar projects, client payments, and installation progress.</p></div></div>' +
    (state.session.preview ? '<p class="demo">Preview workspace · Fictional client records</p>' : "") + metrics(state.clients);
}

function detailPairs(pairs, className = "") {
  return '<dl class="details' + (className ? " " + esc(className) : "") + '">' + pairs.map(([key, value, options = {}]) =>
    '<div' + (options.wide ? ' class="detail-wide ' + esc(options.className || "") + '"' : "") + '><dt' +
    (options.title ? ' title="' + esc(options.title) + '" aria-label="' + esc(key + ". " + options.title) + '"' : "") +
    '>' + esc(key) + '</dt><dd' +
    (options.tone ? ' class="' + options.tone + '"' : "") + '>' +
    (options.html ? value : esc(value || "—")) +
    '</dd></div>').join("") + '</dl>';
}

function telephoneLink(value) {
  const raw = String(value || "").trim();
  const digits = raw.replace(/[^\d+]/g, "");
  if (!/^\+?\d{7,15}$/.test(digits) || !/^[+\d][\d\s().-]*$/.test(raw)) return esc(raw || "—");
  return '<a class="contact-link" href="tel:' + encodeURIComponent(digits) + '">' + esc(raw) + '</a>';
}

function emailLink(value) {
  const raw = String(value || "").trim();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(raw)) return esc(raw || "—");
  return '<a class="contact-link" href="mailto:' + encodeURIComponent(raw) + '">' + esc(raw) + '</a>';
}
function section(title, content) {
  return '<section class="panel"><div class="panel-head"><h2>' + title + '</h2></div>' + content + '</section>';
}
function entryList(client, type) {
  const label = type === "payments" ? "payments" : "expenses";
  const addLabel = type === "payments" ? "Add payment" : "Add expense";
  const entries = client[type];
  const content = entries.length ? '<div class="table-scroll transaction-scroll"><table class="transaction-table"><thead><tr><th>Description</th><th>Date</th><th>Amount</th><th>Actions</th></tr></thead><tbody>' +
    entries.map((entry, index) => '<tr><td>' + esc(entry.label) + '</td><td>' + dateLabel(entry.date) + '</td><td class="money">' + money(entry.amount) + '</td><td>' +
      '<button class="iconbtn" title="Edit entry" aria-label="Edit entry" data-act="edit-entry" data-index="' + index + '">' + icon("pencil") + '</button> ' +
      '<button class="iconbtn" title="Delete entry" aria-label="Remove entry" data-act="remove-entry" data-index="' + index + '">' + icon("trash-2") + '</button></td></tr>').join("") +
    '</tbody></table></div>' : '<div class="empty">No ' + label + ' recorded.</div>';
  return '<section class="panel transaction-panel"><div class="panel-head"><h2>' + (type === "payments" ? "Payments" : "Expenses") + '</h2>' +
    '<button type="button" class="btn primary add-entry" data-act="add-entry" aria-label="' + addLabel +
    '" title="' + addLabel + '">' + icon("plus") + '</button></div>' + content + '</section>';
}
function supplierBalanceLabel(balance) {
  return balance < 0 ? money(-balance) + " advance" : money(balance);
}
function formatIndianAmount(paise) {
  const amount = BigInt(paise || 0);
  const rupees = String(amount / 100n);
  const grouped = rupees.length > 3
    ? rupees.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",") + "," + rupees.slice(-3)
    : rupees;
  const fraction = amount % 100n;
  return grouped + (fraction ? "." + String(fraction).padStart(2, "0").replace(/0$/, "") : "");
}
function parseSupplierAmount(value) {
  const raw = String(value ?? "").trim();
  if (!/^(?:\d+|\d{1,3}(?:,\d{2})*,\d{3})(?:\.\d{1,2})?$/.test(raw)) {
    throw new Error("Paid to DiSun must be a valid amount with up to two decimal places.");
  }
  return parseCurrencyPaise(raw.replace(/,/g, ""), "Paid to DiSun");
}
function supplierSummary(client) {
  const amounts = totals(client);
  const rateValue = client.disunRateConfigured ? formatIndianAmount(amounts.disunRate) : "Not configured";
  const balanceValue = client.disunRateConfigured ? supplierBalanceLabel(amounts.balanceToDisun) : "Rate not configured";
  return '<section class="panel supplier-panel"><div class="panel-head"><div><h2>DiSun supplier summary</h2></div></div>' +
    '<div class="supplier-grid"><label class="supplier-rate"><span>DiSun Rate (₹)</span><output class="readonly-value">' + rateValue + '</output></label>' +
    '<form id="paid-disun-form" data-rate="' + amounts.disunRate + '"><label><span>Paid to DiSun (₹)</span>' +
    '<input class="text-input" id="paid-to-disun" name="paidToDisun" type="text" inputmode="decimal" autocomplete="off" maxlength="24" required value="' +
    formatIndianAmount(amounts.paidToDisun) + '"></label><button class="btn primary supplier-save" type="submit" aria-label="Save Paid to DiSun" title="Save">' +
    icon("save") + '</button>' +
    '<p class="error" role="alert"></p></form><div class="supplier-balance-row"><span>Balance to DiSun</span>' +
    '<output id="supplier-balance" aria-live="polite">' + balanceValue + '</output></div></div></section>';
}
function documentList() {
  const client = current();
  const collected = client.collectedDocuments || [];
  if (state.documentsLoading || state.documentsClientId !== client.id) {
    return section("Documents", '<p class="note document-loading">Loading attachments…</p>');
  }
  const docs = state.documents || [];
  const uploading = state.uploadingDoc?.clientId === client.id
    ? '<div class="upload-status" role="status"><span>Uploading file ' + state.uploadingDoc.fileIndex +
      ' of ' + state.uploadingDoc.fileCount + ' for ' + esc(documentLabel(state.uploadingDoc.checklistKey)) +
      '…</span><progress max="' + state.uploadingDoc.fileCount + '" value="' +
      state.uploadingDoc.completed + '" aria-label="Upload progress"></progress></div>'
    : "";
  const retryQueues = state.pendingUploads.filter(queue =>
    queue.clientId === client.id && !queue.running &&
    queue.files.some(file => file.status !== "success")
  ).map(queue => {
    const remaining = queue.files.filter(file => file.status !== "success");
    const uploaded = queue.files.length - remaining.length;
    return '<div class="upload-retry" role="group" aria-label="Retry document uploads">' +
      '<p role="status">' + uploaded + ' uploaded; ' + remaining.length + ' need attention.</p>' +
      '<ul>' + remaining.map(file =>
        '<li><span>' + esc(file.file.name) + '</span><small>' +
        (file.status === "failed" ? "Failed: " + esc(file.error) : "Pending — not attempted") +
        '</small></li>'
      ).join("") + '</ul><div class="upload-retry-actions">' +
      '<button type="button" class="btn" data-act="retry-upload" data-upload-queue="' + queue.id + '"' +
      (state.uploadingDoc ? ' disabled aria-disabled="true"' : "") +
      '>Retry failed and pending files</button>' +
      '<button type="button" class="btn" data-act="dismiss-upload" data-upload-queue="' + queue.id + '"' +
      (state.uploadingDoc ? ' disabled aria-disabled="true"' : "") + '>Dismiss</button></div></div>';
  }).join("");
  const checklistKeys = new Set(state.session.documents.flatMap(([, names]) => names));
  const rows = names => names.map(name => {
    const attachments = docs.filter(doc => doc.checklist_key === name);
    const label = documentLabel(name);
    const attachmentList = attachments.length
      ? '<ul class="checklist-attachments" aria-label="Attachments for ' + esc(label) + '">' +
        attachments.map(attachmentRow).join("") + '</ul>'
      : "";
    return '<li class="document-checklist-item"><div class="document-row"><label><input type="checkbox" data-document="' + esc(name) + '"' +
      (collected.includes(name) ? " checked" : "") + '><span>' + esc(label) + '</span></label>' +
      '<button type="button" class="document-upload" data-act="upload-options" data-document="' + esc(name) +
      '" aria-label="Upload ' + esc(label) + '" title="Upload ' + esc(label) + '"' +
      (state.uploadingDoc ? ' disabled aria-disabled="true"' : "") +
      '>' + icon("upload") + '</button></div>' + attachmentList + '</li>';
  }).join("");
  const groups = state.session.documents.map(([heading, names]) =>
    '<section class="document-group"><h3>' + esc(documentLabel(heading)) + '</h3><ul class="document-checklist">' +
      rows(names) + '</ul></section>').join("");
  const legacyGroups = new Map();
  for (const doc of docs) {
    if (checklistKeys.has(doc.checklist_key)) continue;
    const key = doc.checklist_key || "";
    if (!legacyGroups.has(key)) legacyGroups.set(key, []);
    legacyGroups.get(key).push(doc);
  }
  const legacy = legacyGroups.size
    ? '<div class="legacy-attachments"><h3>Historical attachments</h3>' +
      '<p class="note">Attachments from inactive or unclassified checklist items remain available here.</p>' +
      [...legacyGroups].map(([key, attachments]) =>
        '<div class="historical-document"><h4>' +
        esc(key ? documentLabel(key) : "Unclassified legacy attachment") +
        '</h4><ul class="checklist-attachments">' + attachments.map(attachmentRow).join("") +
        '</ul></div>').join("") + '</div>'
    : "";
  return '<section class="panel"><div class="panel-head"><h2>Documents</h2></div>' + uploading + retryQueues +
    '<div class="document-groups">' + groups + legacy + '</div></section>';
}

function documentLabel(key) {
  const labels = {
    "Aadhaar card": "Adhar Card",
    "PAN card": "Pan Card",
    "Latest electricity bill": "KSEB Bill",
    "Geo Location": "Geotag Photo",
    "Signed agreement": "Agreement",
    "Anexure 1": "Annexure 1",
    "Anexure 2": "Annexure 2",
    "Anexure 3": "Annexure 3",
    "Panels Sl.No": "Panel Serial Numbers",
    "Inverter Spec": "Inverter Specifications",
    "Completion Certificate": "Completion",
    "Plant Photos": "Plant",
    photo_solar_panels: "Panels",
    photo_inverter: "Inverter",
    photo_meter_mcb_dbs: "Meter & MCB DBs",
    photo_earthing: "Earthing",
    photo_lightning_protection: "Lightning arrester",
  };
  return labels[key] || key;
}

function attachmentRow(doc) {
  return '<li class="checklist-attachment"><div class="attachment-name"><a class="attachment-open" href="' +
    esc(attachmentUrl(doc.id)) + '" target="_blank" rel="noopener" aria-label="Open ' + esc(doc.name) + '">' +
    esc(doc.name) + '</a><small>' + formatFileSize(doc.size) + '</small></div><div class="attachment-actions">' +
    '<button type="button" class="attachment-action" data-act="download-attachment" data-id="' + doc.id +
    '" aria-label="Download ' + esc(doc.name) + '">' + icon("download") + '<span>Download</span></button>' +
    '<button type="button" class="attachment-action document-delete" data-act="delete-attachment" data-id="' + doc.id +
    '" aria-label="Delete ' + esc(doc.name) + '">' + icon("trash-2") + '<span>Delete</span></button></div></li>';
}

function formatFileSize(size) {
  if (size < 1024) return size + " B";
  if (size < 1024 * 1024) return (size / 1024).toFixed(1) + " KB";
  return (size / (1024 * 1024)).toFixed(1) + " MB";
}

function attachmentUrl(id, download = false) {
  const query = new URLSearchParams({ client_id: String(state.id) });
  if (download) query.set("download", "1");
  return "/api/documents/" + encodeURIComponent(id) + "?" + query.toString();
}

function openAttachment(doc, download = false) {
  const url = attachmentUrl(doc.id, download);
  if (download) {
    const link = document.createElement("a");
    link.href = url;
    link.download = "";
    document.body.append(link);
    link.click();
    link.remove();
  } else {
    window.open(url, "_blank", "noopener");
  }
}

const MAX_UPLOAD_BYTES = window.SolarImageCompression.maxBytes;
const allowedDocumentName = /\.(pdf|jpe?g|png|webp)$/i;

function showUploadOptions(checklistKey) {
  const host = document.querySelector("#upload-options");
  state.uploadTarget = { clientId: current().id, checklistKey };
  host.innerHTML = '<div class="modal-head"><h2 id="upload-title">Add ' + esc(documentLabel(checklistKey)) + ' file</h2>' +
    iconButton("close-upload-options", "Close upload options", "x") + '</div><div class="upload-menu">' +
    '<button type="button" class="btn" data-act="choose-camera" aria-label="Take photo" title="Take photo">' + icon("camera") + '</button>' +
    '<button type="button" class="btn" data-act="choose-upload" aria-label="Choose file" title="Choose file">' + icon("folder-open") + '</button>' +
    '<button type="button" class="btn" data-act="close-upload-options">Cancel</button>' +
    '<input hidden id="upload-file-picker" type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp" aria-label="Select document files">' +
    '<input hidden id="camera-file-picker" type="file" accept="image/*" capture="environment" aria-label="Capture a document photo"></div>';
  host.setAttribute("aria-labelledby", "upload-title");
  host.showModal();
  repaint();
}

async function fileBase64(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
  }
  return btoa(binary);
}

async function refreshClient(clientId) {
  const latest = await api("/clients/" + clientId);
  storeClient(latest);
  return latest;
}

async function prepareCameraImage(file) {
  const format = (file.type || "").toLowerCase();
  const heic = /\.(heic|heif)$/i.test(file.name) || format.includes("heic") || format.includes("heif");
  if (!heic && (format.startsWith("image/") || allowedDocumentName.test(file.name))) return file;
  try {
    return await window.SolarImageCompression.compress(file);
  } catch (error) {
    if (heic) {
      throw new Error("This browser cannot decode HEIC/HEIF. Select a JPEG, PNG or WebP image instead.");
    }
    throw error;
  }
}

async function uploadSelectedFile(queue, item) {
  let upload = item.file;
  if (queue.isCamera) upload = await prepareCameraImage(upload);
  else if (!allowedDocumentName.test(upload.name)) {
    throw new Error("Choose a PDF, JPEG, PNG, or WebP file.");
  } else if (upload.size > MAX_UPLOAD_BYTES && !/\.pdf$/i.test(upload.name)) {
    upload = await window.SolarImageCompression.compress(upload);
  }
  if (!allowedDocumentName.test(upload.name)) {
    throw new Error("Choose a PDF, JPEG, PNG, or WebP file.");
  }
  if (!upload.size) throw new Error("The selected file is empty.");
  if (upload.size > MAX_UPLOAD_BYTES) {
    if (/\.pdf$/i.test(upload.name)) throw new Error("This PDF exceeds the 3 MiB upload limit. PDFs are not compressed.");
    if (queue.isCamera) upload = await window.SolarImageCompression.compress(upload);
    if (upload.size > MAX_UPLOAD_BYTES) {
      throw new Error("This image is too large to compress clearly under the 3 MiB upload limit.");
    }
  }
  const client = state.clients.find(currentClient => currentClient.id === queue.clientId);
  if (!client) throw new Error("The client record is no longer available.");
  const result = await api("/clients/" + queue.clientId + "/documents", "POST", {
    name: upload.name,
    checklist_key: queue.checklistKey,
    rev: client.rev,
    data: await fileBase64(upload),
  });
  storeClient(result.client);
  if (state.documentsClientId === queue.clientId) state.documents = [result.document, ...state.documents];
}

async function runUploadQueue(queue) {
  if (!queue || queue.running || state.uploadingDoc) return;
  queue.running = true;
  state.uploadTarget = null;
  let result;
  try {
    state.uploadingDoc = {
      clientId: queue.clientId, checklistKey: queue.checklistKey,
      fileIndex: 0, fileCount: queue.files.length, completed: 0,
    };
    result = await window.SolarUploadQueue.run(
      queue,
      async item => {
        try {
          await uploadSelectedFile(queue, item);
        } catch (error) {
          if (error.status === 409) {
            try {
              await refreshClient(queue.clientId);
              if (state.documentsClientId === queue.clientId) {
                state.documents = await api("/clients/" + queue.clientId + "/documents");
              }
            } catch (refreshError) {
              error.message = "Upload conflict; the latest client could not be reloaded: " + refreshError.message;
              error.stopQueue = true;
            }
          }
          throw error;
        }
      },
      (item, index) => {
        state.uploadingDoc.fileIndex = index + 1;
        state.uploadingDoc.completed = queue.files.filter(file => file.status === "success").length;
        render();
      },
    );
    if (queue.files.every(file => file.status === "success")) {
      state.pendingUploads = state.pendingUploads.filter(pending => pending !== queue);
      notify(result.uploaded === 1
        ? "Document uploaded and marked as collected."
        : result.uploaded + " documents uploaded and marked as collected.");
    } else {
      notify(result.uploaded
        ? result.uploaded + " uploaded; failed and pending files are available to retry."
        : "Some files failed. Retry only failed and pending files.");
    }
  } finally {
    queue.running = false;
    state.uploadingDoc = null;
    if (state.page === "detail" && state.id === queue.clientId && state.tab === "documents") render();
  }
}

async function uploadDocument(files, isCamera) {
  const selected = Array.from(files || []);
  if (!selected.length || !state.uploadTarget || state.uploadingDoc) return;
  const host = document.querySelector("#upload-options");
  if (host?.open) host.close();
  const queue = {
    id: ++state.uploadQueueCounter,
    ...state.uploadTarget,
    isCamera,
    files: selected.map(file => ({ file, status: "pending", error: "" })),
    running: false,
  };
  state.pendingUploads.push(queue);
  state.uploadTarget = null;
  await runUploadQueue(queue);
}

async function exportClientXlsx(clientId) {
  if (state.exportingClientId !== null) return;
  state.exportingClientId = clientId;
  render();
  try {
    const response = await fetch("/api/clients/" + encodeURIComponent(clientId) + "/export", {
      headers: { Accept: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" },
    });
    if (response.status === 401) {
      state.account = null;
      state.clients = [];
      if (dialog.open) dialog.close();
      render();
      throw new Error("Sign in to continue.");
    }
    if (!response.ok) {
      let message = "Export failed (HTTP " + response.status + ").";
      try {
        const data = await response.json();
        if (data.error) message = data.error;
      } catch (_) {
        // Keep the sanitized status message when an error response is not JSON.
      }
      throw new Error(message);
    }
    if (!(response.headers.get("Content-Type") || "").includes(
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )) {
      throw new Error("The server returned an invalid client export.");
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") || "";
    const encodedFilename = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
    let filename = "client-export.xlsx";
    if (encodedFilename) {
      try {
        filename = decodeURIComponent(encodedFilename[1]);
      } catch (_) {
        filename = "client-export.xlsx";
      }
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    notify("Client workbook downloaded.");
  } catch (error) {
    notify(error.message || "Client workbook export failed.");
  } finally {
    state.exportingClientId = null;
    if (state.page === "detail" && state.id === clientId) render();
  }
}
function detailView() {
  const client = current();
  if (!client) return '<div class="empty"><p>Client record unavailable.</p><p><a href="#home">Return to client directory</a></p></div>';
  const amounts = totals(client);
  const progressIndex = stageColorIndex(client.stage);
  const paused = !Number.isInteger(progressIndex) || progressIndex < 0 || progressIndex >= stageColors.length;
  const progress = paused ? 0 : Math.round(progressIndex / (state.session.stages.length - 1) * 100);
  const exporting = state.exportingClientId === client.id;
  const archiveLabel = client.archived ? "Restore client" : "Archive client";
  const archiveButton = '<button type="button" class="btn detail-action" data-act="toggle-archive" aria-label="' +
    esc(archiveLabel) + '" title="' + esc(archiveLabel) + '">' + icon("archive") + '</button>';
  const exportLabel = exporting ? "Exporting client workbook" : "Export client workbook";
  const exportButton = '<button type="button" class="btn detail-action client-export" data-act="export-client" aria-label="' +
    exportLabel + '" title="' + (exporting ? "Exporting…" : "Export") + '"' +
    (exporting ? ' disabled aria-busy="true"' : "") + '>' + icon("download") + '</button>';
  const editButton = '<button type="button" class="btn primary detail-action" data-act="edit-client" ' +
    'aria-label="Edit Client" title="Edit Client">' + icon("pencil") + '</button>';
  let content;
  if (state.tab === "overview") {
    const rateConfigured = client.disunRateConfigured === true;
    const netTone = !rateConfigured ? "neutral-value" :
      amounts.net > 0 ? "positive" : amounts.net < 0 ? "negative" : "neutral-value";
    const expectedTone = !rateConfigured ? "neutral-value" :
      amounts.expectedFinalProfit > 0 ? "positive" :
        amounts.expectedFinalProfit < 0 ? "negative" : "neutral-value";
    content = '<div class="detail-grid">' +
      section("Information", detailPairs([
        ["Place", client.place], ["Consumer number", client.consumer],
        ["Phone", telephoneLink(client.phone), { html: true }], ["Email", emailLink(client.email), { html: true }],
        ["Address", client.address], ["Local body", client.localBody],
        ["Building No.", client.buildingNo], ["Ward No.", client.wardNo],
        ["Plant capacity (kW)", (client.capacity / 1000) + " kW", { wide: true }],
        ["Panel", client.panel], ["Inverter", client.inverter],
        ["KSEB Section", client.ksebSection],
        ["Start Date", clientDateLabel(client.startDate)],
        ["Completion Date", clientDateLabel(client.completionDate)],
        ["Notes", client.notes, { wide: true }],
      ], "client-information")) +
      section("Financial overview", detailPairs([
        ["Contract value", money(client.contract)], ["Payment mode", client.mode],
        ["Received", money(amounts.paid)], ["Outstanding", money(amounts.outstanding)],
        ["Expenses", money(amounts.spent)],
        ["Profit / loss", rateConfigured ? money(amounts.net) : "-", {
          tone: netTone,
          title: "Customer payments received minus total supplier cost and recorded expenses.",
        }],
        ["Expected final profit", rateConfigured ? money(amounts.expectedFinalProfit) : "-", {
          tone: expectedTone,
          wide: true,
          className: "expected-profit",
          title: "Projected profit after full contract payment, based on currently recorded costs.",
        }],
      ])) + '</div>';
  } else if (state.tab === "documents") {
    content = documentList();
  } else if (state.tab === "expenses") {
    content = supplierSummary(client) + entryList(client, state.tab);
  } else {
    content = entryList(client, state.tab);
  }
  return '<div class="heading"><div><h1>' + esc(client.name) + '</h1><p class="sub">' + esc(client.place) + ' · ' + (client.capacity / 1000) +
    ' kW' + (client.archived ? ' · Archived' : '') + '</p></div><div class="heading-actions detail-heading-actions">' +
    archiveButton + exportButton + editButton + '</div></div><section class="panel detail-summary"><div class="progress-label">' +
    '<span class="progress-title">Project progress</span><div class="progress-state">' + stageBadge(client.stage) +
    '<span class="progress-percentage">' + (paused ? "Paused" : progress + "%") + '</span></div></div>' + (paused ? "" :
    '<div class="progress-indicator progress-stage-' + progressIndex + ' stage-color-' + progressIndex +
    '"><progress class="progress" aria-label="Project progress" max="100" value="' + progress +
    '"></progress><div class="progress-gradient" aria-hidden="true"><span class="progress-thumb" aria-hidden="true"></span></div></div>') +
    '</section><nav class="tabs" aria-label="Client sections">' + ["overview", "documents", "payments", "expenses"].map(tab =>
      '<button data-act="tab" data-tab="' + tab + '"' + (state.tab === tab ? ' aria-current="page" class="selected"' : '') + '>' +
      tab[0].toUpperCase() + tab.slice(1) + '</button>').join("") + '</nav>' + content;
}

function render() {
  app.innerHTML = !state.account ? loginView() :
    state.page === "detail" ? shell(detailView(), "Client details") :
    state.page === "dashboard" ? shell(dashboardView(), "Client dashboard") :
    shell(listView(), state.page === "archive" ? "Archive" : "SOLAR WORK REGISTER");
  repaint();
}
function setMenuOpen(open) {
  state.menuOpen = open;
  const trigger = document.querySelector('[data-act="profile-menu"]');
  const menu = document.querySelector("#profile-menu");
  if (trigger && menu) {
    trigger.setAttribute("aria-expanded", String(open));
    menu.hidden = !open;
  }
}

function setFilterMenuOpen(open) {
  state.more = open;
  const trigger = document.querySelector('[data-act="more"]');
  const panel = document.querySelector("#client-filter-panel");
  if (trigger && panel) {
    trigger.setAttribute("aria-expanded", String(open));
    panel.hidden = !open;
  }
}

async function navigate() {
  if (!state.account) return;
  const hash = location.hash.slice(1);
  const match = /^client-(\d+)$/.exec(hash);
  if (match) {
    const nextId = Number(match[1]);
    if (state.id !== nextId) state.tab = "overview";
    state.id = nextId;
    state.origin = current()?.archived ? "archive" : "home";
    state.page = "detail";
    state.tab = "overview";
  } else {
    state.page = hash === "archive" ? "archive" : hash === "dashboard" ? "dashboard" : "home";
  }
  state.more = false;
  render();
  window.scrollTo(0, 0);
}
function updateList() {
  const rows = filteredClients();
  document.querySelector("#list-rows").innerHTML = listRows(rows);
  const total = state.clients.filter(client => client.archived === (state.page === "archive")).length;
  document.querySelector("#row-count").textContent = rows.length + " of " + total + " clients";
  repaint();
}
function switchTheme() {
  document.documentElement.dataset.theme = theme() === "dark" ? "light" : "dark";
  localStorage.setItem("disun-theme", theme());
  const previous = document.querySelector('[data-act="theme"]');
  if (previous.classList.contains("menu-item")) {
    previous.innerHTML = icon(theme() === "dark" ? "sun" : "moon") + '<span>' +
      (theme() === "dark" ? "Use light mode" : "Use dark mode") + '</span>';
  } else previous.outerHTML = themeButton();
  repaint();
  document.querySelector('[data-act="theme"]').focus();
}

function input(label, name, value = "", attrs = "", type = "text", className = "") {
  const controlClass = "text-input" + (type === "date" && !value ? " date-empty" : "");
  return '<label' + (className ? ' class="' + className + '"' : "") + '><span>' + label +
    '</span><input class="' + controlClass + '" type="' + type + '" name="' + name + '" value="' + esc(value) + '" ' + attrs + '></label>';
}
function selectField(label, key, choices, value) {
  return '<label><span>' + label + '</span><select class="text-input" name="' + key + '">' + options(choices, value) + '</select></label>';
}
function openModal(title, fields, submit, label, formClass = "") {
  const gridClass = formClass === "client-editor-form" ? " client-form-grid" : "";
  dialog.innerHTML = '<form id="modal-form" class="' + formClass + '"><div class="modal-head"><h2 id="modal-title">' + title + '</h2>' + iconButton("close", "Close", "x") +
    '</div><div class="form-grid' + gridClass + '">' + fields + '</div><p class="error modal-message" role="alert"></p><div class="modal-foot">' +
    button("close", "Cancel") + '<button class="btn primary" type="submit">' + label + '</button></div></form>';
  dialog.setAttribute("aria-labelledby", "modal-title");
  const form = dialog.querySelector("form");
  const startDateInput = form.querySelector('input[name="startDate"]');
  const completionDateInput = form.querySelector('input[name="completionDate"]');
  form.querySelectorAll('input[type="date"]').forEach(dateInput => {
    const syncDateEmptyState = () => dateInput.classList.toggle("date-empty", !dateInput.value);
    dateInput.addEventListener("input", syncDateEmptyState);
    dateInput.addEventListener("change", syncDateEmptyState);
    syncDateEmptyState();
  });
  if (startDateInput && completionDateInput) {
    const syncCompletionDateMin = () => {
      if (startDateInput.value) completionDateInput.min = startDateInput.value;
      else completionDateInput.removeAttribute("min");
    };
    startDateInput.addEventListener("input", syncCompletionDateMin);
    startDateInput.addEventListener("change", syncCompletionDateMin);
    syncCompletionDateMin();
  }
  const snapshot = () => JSON.stringify([...new FormData(form).entries()]);
  form.dataset.initial = snapshot();
  form.addEventListener("input", () => { form.dataset.dirty = snapshot() === form.dataset.initial ? "false" : "true"; });
  form.addEventListener("change", () => { form.dataset.dirty = snapshot() === form.dataset.initial ? "false" : "true"; });
  form.addEventListener("submit", event => {
    event.preventDefault();
    runForm(event.currentTarget, async data => {
      await submit(data);
      form.dataset.dirty = "false";
      dialog.close();
      render();
    });
  });
  dialog.oncancel = event => {
    event.preventDefault();
    closeModal();
  };
  dialog.showModal();
  if (gridClass) {
    requestAnimationFrame(() => {
      form.querySelector(".client-form-grid").scrollTop = 0;
    });
  }
  repaint();
}

function closeModal() {
  const form = dialog.querySelector("#modal-form");
  if (form?.dataset.dirty === "true" && !window.confirm("Discard your unsaved changes?")) return;
  dialog.close();
}

window.addEventListener("beforeunload", event => {
  if (dialog.open && dialog.querySelector("#modal-form")?.dataset.dirty === "true") {
    event.preventDefault();
    event.returnValue = "";
  }
});

async function runForm(form, submit) {
  const error = form.querySelector(".error");
  const save = form.querySelector('button[type="submit"]');
  save.disabled = true;
  error.textContent = "";
  try {
    await submit(new FormData(form));
  } catch (issue) {
    error.textContent = issue.message;
  } finally {
    save.disabled = false;
  }
}

function storeClient(client) {
  const index = state.clients.findIndex(item => item.id === client.id);
  if (index >= 0) state.clients[index] = client;
  else state.clients.unshift(client);
}
async function saveClient(data) {
  try {
    const saved = await api(data.id ? "/clients/" + data.id : "/clients", data.id ? "PUT" : "POST", data);
    storeClient(saved);
    return saved;
  } catch (error) {
    if (error.status === 409 && data.id) {
      await refreshClient(data.id);
      throw new Error("This client changed in another session. The latest data was loaded; close and reopen the editor before retrying.");
    }
    throw error;
  }
}
function editClient(client) {
  const c = client || {};
  const stageOptions = state.session.stages.includes(c.stage) || !c.stage ? state.session.stages : [c.stage, ...state.session.stages];
  const rateConfigured = c.disunRateConfigured === true;
  const fields = input("Client name", "name", c.name, "required maxlength=180", "text", "wide") +
    input("Place", "place", c.place, "required maxlength=180") +
    input("Consumer number", "consumer", c.consumer, "maxlength=180") +
    input("Phone", "phone", c.phone, "maxlength=180 inputmode=tel autocomplete=tel", "tel") +
    input("Email ID", "email", c.email, "maxlength=180 inputmode=email autocomplete=email", "email") +
    input("Address", "address", c.address, "maxlength=4000") +
    input("Local body", "localBody", c.localBody, "maxlength=180") +
    input("Building No.", "buildingNo", c.buildingNo, "maxlength=180") +
    input("Ward No.", "wardNo", c.wardNo, "maxlength=180") +
    input("KSEB Section", "ksebSection", c.ksebSection, "maxlength=180") +
    input("Plant Capacity (kW)", "capacity", c.capacity === undefined ? "" : c.capacity / 1000,
      'min="0" max="10000" step="0.001" inputmode=decimal', "number") +
    input("Panel", "panel", c.panel, "maxlength=180") +
    input("Inverter", "inverter", c.inverter, "maxlength=180") +
    input("Start Date", "startDate", c.startDate, "", "date") +
    input("Completion Date", "completionDate", c.completionDate, "", "date") +
    selectField("Work stage", "stage", stageOptions, c.stage || state.session.stages[0]) +
    selectField("Payment mode", "mode", state.session.modes, c.mode || "Bank Transfer") +
    '<label class="wide"><span>Notes</span><textarea class="text-input" name="notes" rows="3" maxlength="4000">' + esc(c.notes) + '</textarea></label>' +
    '<div class="form-divider wide" role="separator" aria-label="Financial details"></div>' +
    input("Contract value (₹)", "contract", c.contract === undefined ? "" : paiseInput(c.contract),
      'min="0" max="100000000000" step="0.01" inputmode=decimal', "number") +
    input("DiSun Rate (₹)", "disunRate", rateConfigured ? paiseInput(c.disunRate) : "",
      'min="0" max="100000000000" step="0.01" inputmode=decimal', "number");
  openModal(client ? "Edit client" : "Add client", fields, async data => {
    const change = { ...c, ...Object.fromEntries(data) };
    change.capacity = Math.round(Number(change.capacity) * 1000);
    change.contract = parseCurrencyPaise(String(change.contract).trim() || "0", "Contract value");
    const disunRate = String(change.disunRate ?? "").trim();
    change.disunRateConfigured = disunRate !== "";
    change.disunRate = disunRate ? parseCurrencyPaise(disunRate, "DiSun Rate") : (c.disunRate || 0);
    const saved = await saveClient(change);
    if (!client) location.hash = "client-" + saved.id;
    notify(client ? "Client updated." : "Client added.");
  }, "Save client", "client-editor-form");
}

const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
function editEntry(client, index) {
  const type = state.tab;
  const entry = client[type][index] || {};
  openModal(index === undefined ? "Add entry" : "Edit entry",
    input("Description", "label", entry.label, "required maxlength=180") +
    input("Amount (₹)", "amount", entry.amount === undefined ? "" : paiseInput(entry.amount),
      'required min="0.01" max="100000000000" step="0.01" inputmode=decimal', "number") +
    input("Date", "date", entry.date || today(), "required", "date"),
    async data => {
      const list = [...client[type]];
      const item = { label: data.get("label"), amount: parseCurrencyPaise(data.get("amount"), "Amount"), date: data.get("date") };
      if (index === undefined) list.push(item);
      else list[index] = item;
      await saveClient({ ...client, [type]: list });
      notify("Entry saved.");
    }, "Save entry");
}

async function loadDocuments(clientId) {
    const requestId = ++state.documentsRequestId;
    state.documentsClientId = clientId;
    state.documentsLoading = true;
    state.documents = [];
    render();
    try {
      const documents = await api("/clients/" + clientId + "/documents");
      if (requestId === state.documentsRequestId && state.page === "detail" &&
          state.id === clientId && state.tab === "documents") state.documents = documents;
    } catch (error) {
      notify(error.message);
    } finally {
      if (requestId === state.documentsRequestId) {
        state.documentsLoading = false;
        if (state.page === "detail" && state.id === clientId && state.tab === "documents") render();
      }
    }
}

function confirmChange(title, explanation, action, label) {
  openModal(title, '<p class="note wide">' + esc(explanation) + '</p>', action, label);
}
document.addEventListener("input", event => {
  if (event.target.id === "paid-to-disun") {
    const client = current();
    const output = document.querySelector("#supplier-balance");
    if (!client || !output) return;
    if (!client.disunRateConfigured) {
      output.textContent = "Rate not configured";
      return;
    }
    try {
      output.textContent = supplierBalanceLabel(client.disunRate - parseSupplierAmount(event.target.value));
    } catch (error) {
      output.textContent = error.message;
    }
    return;
  }
  const field = event.target.dataset.filter;
  if (!field) return;
  filters[field] = event.target.value;
  updateList();
});
document.addEventListener("focusin", event => {
  if (event.target.id === "paid-to-disun") {
    event.target.value = event.target.value.replace(/,/g, "");
  }
});
document.addEventListener("focusout", event => {
  if (event.target.id !== "paid-to-disun") return;
  const raw = event.target.value.trim();
  if (!raw || raw.length > 24 ||
      !/^(?:\d+|\d{1,3}(?:,\d{2})*,\d{3})(?:\.\d{1,2})?$/.test(raw)) return;
  const [whole, fraction = ""] = raw.replace(/,/g, "").split(".");
  const paise = BigInt(whole) * 100n + BigInt((fraction + "00").slice(0, 2));
  if (paise <= 10000000000000n) event.target.value = formatIndianAmount(paise);
});
document.addEventListener("submit", event => {
  if (event.target.id === "paid-disun-form") {
    event.preventDefault();
    const client = current();
    if (!client) return;
    runForm(event.target, async form => {
      const paidToDisun = parseSupplierAmount(form.get("paidToDisun"));
      await saveClient({ ...client, paidToDisun });
      notify("DiSun payment updated.");
      render();
    });
    return;
  }
  if (event.target.id !== "login-form") return;
  event.preventDefault();
  runForm(event.target, async form => {
    const result = await api("/login", "POST", Object.fromEntries(form));
    state.clients = await api("/clients");
    state.account = result.username;
    await navigate();
  });
});
document.addEventListener("change", async event => {
  const filePicker = event.target;
  if (filePicker.id === "upload-file-picker" || filePicker.id === "camera-file-picker") {
    const files = Array.from(filePicker.files || []);
    filePicker.value = "";
    if (files.length) await uploadDocument(files, filePicker.id === "camera-file-picker");
    return;
  }
  const checkbox = event.target.closest('input[type="checkbox"][data-document]');
  if (!checkbox) return;
  const client = current();
  if (!client) return;
  const collected = new Set(client.collectedDocuments || []);
  if (checkbox.checked) collected.add(checkbox.dataset.document);
  else collected.delete(checkbox.dataset.document);
  document.querySelectorAll('input[type="checkbox"][data-document]').forEach(field => { field.disabled = true; });
  try {
    storeClient(await saveClient({...client, collectedDocuments: [...collected]}));
    render();
    notify("Document checklist updated.");
  } catch (error) {
    render();
    notify(error.message);
  }
});
window.addEventListener("hashchange", navigate);
document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  if (state.menuOpen) {
    setMenuOpen(false);
    document.querySelector('[data-act="profile-menu"]').focus();
  } else if (state.more) {
    setFilterMenuOpen(false);
    document.querySelector('[data-act="more"]')?.focus();
  }
});
document.addEventListener("click", async event => {
  if (state.menuOpen && !event.target.closest(".profile-menu-anchor")) setMenuOpen(false);
  if (state.more && !event.target.closest(".filter-menu-wrap")) setFilterMenuOpen(false);
  const control = event.target.closest("[data-act]");
  if (!control) {
    const row = event.target.closest("tr[data-client]");
    if (row && !event.target.closest("a")) location.hash = "client-" + row.dataset.client;
    return;
  }
  const action = control.dataset.act;
  const client = current();
  const index = Number(control.dataset.index);
  try {
    if (action === "profile-menu") {
      setMenuOpen(!state.menuOpen);
      if (state.menuOpen) document.querySelector('#profile-menu [role="menuitem"]').focus();
    } else if (action === "theme") switchTheme();
    else if (action === "upload-options") {
      if (!state.uploadingDoc) showUploadOptions(control.dataset.document);
    } else if (action === "retry-upload") {
      const queue = state.pendingUploads.find(item => String(item.id) === control.dataset.uploadQueue);
      if (queue && !state.uploadingDoc) await runUploadQueue(queue);
    } else if (action === "dismiss-upload") {
      if (!state.uploadingDoc) {
        state.pendingUploads = state.pendingUploads.filter(item => String(item.id) !== control.dataset.uploadQueue);
        render();
      }
    } else if (action === "export-client") {
      if (client) await exportClientXlsx(client.id);
    } else if (action === "choose-upload") document.querySelector("#upload-file-picker").click();
    else if (action === "choose-camera") document.querySelector("#camera-file-picker").click();
    else if (action === "close-upload-options") document.querySelector("#upload-options").close();
    else if (action === "download-attachment") {
      const attachment = state.documents.find(doc => String(doc.id) === control.dataset.id);
      if (attachment) openAttachment(attachment, true);
    } else if (action === "delete-attachment") {
      const attachment = state.documents.find(doc => String(doc.id) === control.dataset.id);
      if (attachment) confirmChange("Delete attachment", "Permanently delete " + attachment.name + "? The document checklist status will not change.",
        async () => {
          await api("/documents/" + attachment.id, "DELETE", { client_id: state.id });
          state.documents = state.documents.filter(doc => doc.id !== attachment.id);
          render();
          notify("Attachment deleted.");
        }, "Delete attachment");
    }
    else if (action === "password") {
      const field = document.querySelector("#password");
      field.type = field.type === "password" ? "text" : "password";
      const label = field.type === "password" ? "Show password" : "Hide password";
      control.setAttribute("aria-label", label);
      control.title = label;
      control.innerHTML = icon(field.type === "password" ? "eye" : "eye-off");
      repaint();
    } else if (action === "other-admin") {
      state.otherAdmin = !state.otherAdmin;
      render();
      document.querySelector(state.otherAdmin ? '[name="username"]' : "#password").focus();
    } else if (action === "logout") {
      setMenuOpen(false);
      await api("/logout", "POST", {});
      state.account = null;
      state.clients = [];
      history.replaceState(null, "", "/");
      render();
    } else if (["home", "dashboard", "archive"].includes(action)) {
      setMenuOpen(false);
      if (state.page !== action || location.hash !== "#" + action) {
        Object.assign(filters, {search:"", stage:"", status:"", capacity:"", mode:"", sort:"entered"});
        state.more = false;
        location.hash = action;
      }
    } else if (action === "more") {
      setFilterMenuOpen(!state.more);
    } else if (action === "reset") {
      Object.assign(filters, {search:"", stage:"", status:"", capacity:"", mode:"", sort:"entered"});
      state.more = false;
      render();
    } else if (action === "new-client") editClient();
    else if (action === "edit-client") editClient(client);
    else if (action === "close") closeModal();
    else if (action === "bottom-dashboard") {
      setMenuOpen(false);
      location.hash = "dashboard";
    } else if (action === "bottom-clients") {
      setMenuOpen(false);
      location.hash = "home";
    } else if (action === "bottom-add") {
      editClient();
    } else if (action === "bottom-archive") {
      setMenuOpen(false);
      location.hash = "archive";
    }
    else if (action === "toggle-archive") {
      const verb = client.archived ? "Restore" : "Archive";
      confirmChange(verb + " client", verb + " " + client.name + "?", async () => {
        await saveClient({...client, archived:!client.archived});
        state.origin = client.archived ? "home" : "archive";
        notify(client.archived ? "Client restored." : "Client archived.");
      }, verb);
    } else if (action === "tab") {
      if (state.page === "detail" && state.id === client.id) {
        state.tab = control.dataset.tab;
        if (state.tab === "documents") await loadDocuments(client.id);
        else render();
        document.querySelector(".tabs .selected")?.focus();
      }
    } else if (action === "add-entry") editEntry(client);
    else if (action === "edit-entry") editEntry(client, index);
    else if (action === "remove-entry") {
      const type = state.tab;
      confirmChange("Remove entry", "Remove this transaction from the client record?", async () => {
        await saveClient({...client, [type]:client[type].filter((_, entryIndex) => entryIndex !== index)});
        notify("Entry removed.");
      }, "Remove entry");
    }
  } catch (error) {
    notify(error.message);
  }
});

async function start() {
  const preference = localStorage.getItem("disun-theme");
  document.documentElement.dataset.theme = preference || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  try {
    state.session = await api("/session");
    state.account = state.session.username;
    if (state.account) {
      state.clients = await api("/clients");
      await navigate();
    } else render();
  } catch (error) {
    app.innerHTML = '<p class="loading" role="alert">' + esc(error.message) + ' Reload the page to try again.</p>';
  }
}
start();
