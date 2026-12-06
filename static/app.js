"use strict";

const app = document.querySelector("#app");
const dialog = document.querySelector("#editor");
const toast = document.querySelector("#toast");
const filters = { search: "", stage: "", status: "", capacity: "", mode: "", sort: "entered" };
const state = { clients: [], account: null, session: null, page: "home", tab: "overview", more: false, otherAdmin: false, menuOpen: false };
const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2, minimumFractionDigits: 0 });
const money = paise => currency.format(paise / 100);
const dateLabel = date => date ? date.slice(0, 10).split("-").reverse().join("/") : "—";
const initials = name => name.split(/\s+/).slice(0, 2).map(word => word[0]).join("").toUpperCase();
const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[char]);
const icon = name => '<i data-lucide="' + name + '" aria-hidden="true"></i>';
const brand = '<div class="brand"><div class="logo">' + icon("sun") + '</div><div>DISUN<small>ENERGY</small></div></div>';
const brandIcon = '<div class="brand"><button type="button" class="logo" data-act="home" aria-label="Home" title="Home">' + icon("sun") + '</button></div>';
const repaint = () => window.lucide?.createIcons();
const button = (action, label, glyph, extra = "") => '<button type="button" class="btn ' + extra + '" data-act="' + action + '">' + (glyph ? icon(glyph) : "") + esc(label) + '</button>';
const iconButton = (action, label, glyph, extra = "") => '<button type="button" class="iconbtn ' + extra + '" data-act="' + action + '" aria-label="' + esc(label) + '" title="' + esc(label) + '">' + icon(glyph) + '</button>';
const badge = (label, color, style = "") => '<span class="badge ' + color + '"' + (style ? ' style="' + style + '"' : "") + '><span class="badge-label">' + esc(label) + '</span></span>';
const statuses = ["Paid", "Partially Paid", "Unpaid", "No Contract"];
const stageColors = ["#f04438", "#f65331", "#fa642a", "#fc7623", "#ff891b", "#ffa20f", "#ffbb08", "#ffd329", "#e6dc20", "#bdd52a", "#86ca31", "#32a663"];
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
  return { paid, spent, outstanding: Math.max(0, client.contract - paid), net: paid - spent };
};
const paymentStatus = (client, paid) => client.contract === 0 ? 3 : paid >= client.contract ? 0 : paid > 0 ? 1 : 2;
const stageBadge = stage => {
  const index = stageColorIndex(stage);
  return Number.isInteger(index) && index >= 0 && index < stageColors.length
    ? badge(stage, "neutral current-stage", "--stage-color:" + stageColors[index])
    : badge(stage, "neutral");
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
  const data = await response.json();
  if (response.status === 401 && path !== "/login") {
    state.account = null;
    state.clients = [];
    if (dialog.open) dialog.close();
    render();
  }
  if (!response.ok) throw new Error(data.error || "The request failed.");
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
    '>' + icon(glyph) + '<span>' + label + '</span></button>';
  return '<div class="shell"><aside class="sidebar">' + brandIcon + '</aside><div><header class="topbar"><div class="crumb"><span class="muted">Workspace</span><span>' + icon("chevron-right") +
    '</span><strong>' + esc(title) + '</strong></div><div class="tools"><div class="profile-menu-anchor"><button type="button" class="avatar-trigger" data-act="profile-menu" aria-label="Open account menu" aria-haspopup="menu" aria-expanded="' + state.menuOpen + '" aria-controls="profile-menu">' +
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"></circle><circle cx="12" cy="8" r="3.5" fill="currentColor" stroke="none"></circle><path d="M4.8 19.2a8 8 0 0 1 14.4 0A9.8 9.8 0 0 1 12 22a9.8 9.8 0 0 1-7.2-2.8Z" fill="currentColor" stroke="none"></path></svg></button>' +
    '<div class="profile-menu" id="profile-menu" role="menu" aria-label="Account menu"' + (state.menuOpen ? "" : " hidden") + '>' +
    '<div class="menu-account">MHD SRK<small>Administrator</small></div>' +
    nav("dashboard", "Dashboard", "layout-dashboard") + nav("archive", "Archive", "archive") + menuThemeButton() +
    '<button type="button" class="menu-item" role="menuitem" data-act="logout">' + icon("log-out") + '<span>Sign out</span></button></div></div></div></header><main class="workspace">' + content + '</main></div></div>';
}

function metrics(clients) {
  const summary = clients.reduce((out, client) => {
    const amounts = totals(client);
    out.contract += client.contract;
    for (const key of ["paid", "outstanding", "spent", "net"]) out[key] += amounts[key];
    if (["Finished", "Project Completed"].includes(client.stage)) out.completed++;
    if (!client.archived && !["Finished", "Project Completed", "On Hold", "Cancelled"].includes(client.stage)) out.active++;
    return out;
  }, { contract: 0, paid: 0, outstanding: 0, spent: 0, net: 0, completed: 0, active: 0 });
  const stats = [
    ["Total clients", clients.length, "users", "Includes archived clients"],
    ["Active projects", summary.active, "activity", "Currently underway"],
    ["Completed projects", summary.completed, "circle-check", "Projects closed"],
    ["Total contract value", money(summary.contract), "file-text", "Agreed project value"],
    ["Payments received", money(summary.paid), "wallet", "Collected to date"],
    ["Outstanding payments", money(summary.outstanding), "clock-3", "Remaining to collect"],
    ["Total expenses", money(summary.spent), "receipt", "Recorded project costs"],
    ["Net profit / loss", money(summary.net), "trending-up", "Payments less expenses"]
  ];
  return '<section class="overview" aria-label="Dashboard summary">' + stats.map(([label, value, glyph, note], index) =>
    '<article class="stat ' + (index === 7 ? "hero" : "") + '"><div class="stat-top"><span>' + esc(label) + '</span><span class="stat-icon">' +
    icon(glyph) + '</span></div><div class="stat-value">' + esc(value) + '</div><div class="stat-note">' + esc(note) + '</div></article>').join("") + '</section>';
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
    ' <span class="count">' + clients.length + '</span></h2><p class="sub">' +
    (archive ? "Search previously archived projects." : "Find and manage your solar clients.") + '</p></div>' + actions + '</div>' +
    (state.session.preview ? '<p class="demo">Preview workspace · Fictional client records</p>' : "") +
    '<div class="filters"><label class="search">' + icon("search") +
    '<input type="search" aria-label="Search by name, place, phone or consumer number" data-filter="search" placeholder="Search clients…" value="' + esc(filters.search) + '"></label>' +
    '<div class="filter-menu-wrap">' + '<button type="button" class="iconbtn" aria-label="More filters" title="More filters" aria-expanded="' + state.more +
    '" aria-controls="client-filter-panel" data-act="more">' + icon("sliders-horizontal") + '</button>' + filterPanel + '</div></div>' +
    '<div class="table-scroll mobile-cards"><table><thead><tr>' + listHead.map(label => '<th scope="col">' + label + '</th>').join("") +
    '<th scope="col" aria-label="Open"></th></tr></thead><tbody id="list-rows">' + listRows(rows) +
    '</tbody></table></div><div class="table-foot"><span id="row-count">' + rows.length + ' of ' + clients.length + ' clients</span></div></section>' +
    (archive ? "" : '<button type="button" class="fab" data-act="new-client" aria-label="Add client">' + icon("plus") + '</button>');
}

function dashboardView() {
  return '<div class="heading"><div><h1>Client dashboard</h1><p class="sub">Track solar projects, client payments, and installation progress.</p></div></div>' +
    (state.session.preview ? '<p class="demo">Preview workspace · Fictional client records</p>' : "") + metrics(state.clients);
}

function detailPairs(pairs) {
  return '<dl class="details">' + pairs.map(([key, value]) => '<div><dt>' + esc(key) + '</dt><dd>' + esc(value || "—") + '</dd></div>').join("") + '</dl>';
}
function section(title, content) {
  return '<section class="panel"><div class="panel-head"><h2>' + title + '</h2></div>' + content + '</section>';
}
function entryList(client, type) {
  const label = type === "payments" ? "payments" : "expenses";
  const entries = client[type];
  const content = entries.length ? '<div class="table-scroll"><table><thead><tr><th>Description</th><th>Date</th><th>Amount</th><th>Actions</th></tr></thead><tbody>' +
    entries.map((entry, index) => '<tr><td>' + esc(entry.label) + '</td><td>' + dateLabel(entry.date) + '</td><td class="money">' + money(entry.amount) + '</td><td>' +
      '<button class="iconbtn" aria-label="Edit entry" data-act="edit-entry" data-index="' + index + '">' + icon("pencil") + '</button> ' +
      '<button class="iconbtn" aria-label="Remove entry" data-act="remove-entry" data-index="' + index + '">' + icon("trash-2") + '</button></td></tr>').join("") +
    '</tbody></table></div>' : '<div class="empty">No ' + label + ' recorded.</div>';
  return '<section class="panel"><div class="panel-head"><h2>' + (type === "payments" ? "Payments" : "Expenses") + '</h2>' + button("add-entry", "Add entry", "plus", "primary") + '</div>' + content + '</section>';
}
function documentList() {
  const collected = current().collectedDocuments || [];
  return '<section class="panel"><div class="panel-head"><div><h2>Documents</h2><p class="sub">Tick each document once it has been collected.</p></div></div>' +
    '<div class="document-groups">' + state.session.documents.map(([heading, names]) =>
      '<section class="document-group"><h3>' + esc(heading) + '</h3><ul class="document-checklist">' +
      names.map(name => '<li><label><input type="checkbox" data-document="' + esc(name) + '"' +
        (collected.includes(name) ? " checked" : "") + '><span>' + esc(name) + '</span></label></li>').join("") +
      '</ul></section>').join("") + '</div></section>';
}
function detailView() {
  const client = current();
  if (!client) return '<div class="empty"><p>Client record unavailable.</p><p><a href="#home">Return to client directory</a></p></div>';
  const amounts = totals(client);
  const progressIndex = stageColorIndex(client.stage);
  const paused = !Number.isInteger(progressIndex) || progressIndex < 0;
  const progress = paused ? 0 : Math.round(progressIndex / (state.session.stages.length - 1) * 100);
  const markerPosition = 6 + progress * 0.88;
  const progressColor = stageColors[Number.isInteger(progressIndex) && progressIndex >= 0 ? progressIndex : stageColors.length - 1];
  let content;
  if (state.tab === "overview") {
    content = '<div class="detail-grid">' +
      section("Client information", detailPairs([["Place", client.place], ["Phone", client.phone], ["Consumer number", client.consumer],
        ["Email", client.email], ["Address", client.address], ["Last updated", dateLabel(client.updated)], ["Notes", client.notes]])) +
      section("Plant specifications", detailPairs([["Capacity", client.capacity / 1000 + " kW"], ["Panels", client.panel], ["Inverter", client.inverter]])) +
      section("Financial overview", detailPairs([["Contract value", money(client.contract)], ["Payment mode", client.mode], ["Received", money(amounts.paid)],
        ["Outstanding", money(amounts.outstanding)], ["Expenses", money(amounts.spent)], ["Net profit / loss", money(amounts.net)]])) + '</div>';
  } else if (state.tab === "documents") {
    content = documentList();
  } else {
    content = entryList(client, state.tab);
  }
  return '<a class="detail-link" href="#' + state.origin + '">' + icon("arrow-left") + (state.origin === "archive" ? "Back to archive" : "Back to client directory") +
    '</a><div class="heading"><div><h1>' + esc(client.name) + '</h1><p class="sub">' + esc(client.place) + ' · ' + (client.capacity / 1000) +
    ' kW' + (client.archived ? ' · Archived' : '') + '</p></div><div class="heading-actions">' + button("toggle-archive", client.archived ? "Restore client" : "Archive client", "archive") +
    button("edit-client", "Edit client", "pencil", "primary") + '</div></div><section class="panel detail-summary"><div class="heading-actions">' +
    stageBadge(client.stage) + '</div><div class="progress-label"><span>Project progress</span><span>' + (paused ? esc(client.stage) : progress + "%") +
    '</span></div>' + (paused ? "" : '<div class="progress-indicator" style="--marker-position:' + markerPosition +
    '%;--stage-color:' + progressColor + '"><progress class="progress" aria-label="Project progress" max="100" value="' + progress +
    '"></progress><div class="progress-gradient" aria-hidden="true"></div><span class="progress-thumb" aria-hidden="true"></span></div>') +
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
    state.id = Number(match[1]);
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

function input(label, name, value = "", attrs = "", type = "text") {
  return '<label><span>' + label + '</span><input class="text-input" type="' + type + '" name="' + name + '" value="' + esc(value) + '" ' + attrs + '></label>';
}
function selectField(label, key, choices, value) {
  return '<label><span>' + label + '</span><select class="text-input" name="' + key + '">' + options(choices, value) + '</select></label>';
}
function openModal(title, fields, submit, label) {
  dialog.innerHTML = '<form id="modal-form"><div class="modal-head"><h2 id="modal-title">' + title + '</h2>' + iconButton("close", "Close", "x") +
    '</div><div class="form-grid">' + fields + '</div><p class="error modal-message" role="alert"></p><div class="modal-foot">' +
    button("close", "Cancel") + '<button class="btn primary" type="submit">' + label + '</button></div></form>';
  dialog.setAttribute("aria-labelledby", "modal-title");
  dialog.querySelector("form").addEventListener("submit", event => {
    event.preventDefault();
    runForm(event.currentTarget, async data => {
      await submit(data);
      dialog.close();
      render();
    });
  });
  dialog.showModal();
  repaint();
}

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
  const saved = await api(data.id ? "/clients/" + data.id : "/clients", data.id ? "PUT" : "POST", data);
  storeClient(saved);
  return saved;
}
function editClient(client) {
  const c = client || {};
  const stageOptions = state.session.stages.includes(c.stage) || !c.stage ? state.session.stages : [c.stage, ...state.session.stages];
  const fields = input("Client name", "name", c.name, "required maxlength=180") +
    input("Place", "place", c.place, "required maxlength=180") +
    input("Phone", "phone", c.phone, "maxlength=180", "tel") + input("Consumer number", "consumer", c.consumer, "maxlength=180") +
    input("Email", "email", c.email, "maxlength=180", "email") + input("Address", "address", c.address, "maxlength=4000") +
    input("Plant capacity (kW)", "capacity", c.capacity === undefined ? "" : c.capacity / 1000, 'min="0" max="10000" step="0.001"', "number") +
    input("Contract value (₹)", "contract", c.contract === undefined ? "" : c.contract / 100, 'min="0" max="100000000000" step="0.01"', "number") +
    selectField("Work stage", "stage", stageOptions, c.stage || state.session.stages[0]) +
    selectField("Payment mode", "mode", state.session.modes, c.mode || "Bank Transfer") +
    input("Panel specifications", "panel", c.panel, "maxlength=180") + input("Inverter specifications", "inverter", c.inverter, "maxlength=180") +
    '<label class="wide"><span>Notes</span><textarea class="text-input" name="notes" rows="3" maxlength="4000">' + esc(c.notes) + '</textarea></label>';
  openModal(client ? "Edit client" : "Add client", fields, async data => {
    const change = { ...c, ...Object.fromEntries(data) };
    change.capacity = Math.round(Number(change.capacity) * 1000);
    change.contract = Math.round(Number(change.contract) * 100);
    const saved = await saveClient(change);
    if (!client) location.hash = "client-" + saved.id;
    notify(client ? "Client updated." : "Client added.");
  }, "Save client");
}

const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
function editEntry(client, index) {
  const type = state.tab;
  const entry = client[type][index] || {};
  openModal(index === undefined ? "Add entry" : "Edit entry",
    input("Description", "label", entry.label, "required maxlength=180") +
    input("Amount (₹)", "amount", entry.amount === undefined ? "" : entry.amount / 100,
      'required min="0.01" max="100000000000" step="0.01"', "number") +
    input("Date", "date", entry.date || today(), "required", "date"),
    async data => {
      const list = [...client[type]];
      const item = { label: data.get("label"), amount: Math.round(Number(data.get("amount")) * 100), date: data.get("date") };
      if (index === undefined) list.push(item);
      else list[index] = item;
      await saveClient({ ...client, [type]: list });
      notify("Entry saved.");
    }, "Save entry");
}

function confirmChange(title, explanation, action, label) {
  openModal(title, '<p class="note wide">' + esc(explanation) + '</p>', action, label);
}
document.addEventListener("input", event => {
  const field = event.target.dataset.filter;
  if (!field) return;
  filters[field] = event.target.value;
  updateList();
});
document.addEventListener("submit", event => {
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
  const checkbox = event.target.closest("[data-document]");
  if (!checkbox) return;
  const client = current();
  if (!client) return;
  const collected = new Set(client.collectedDocuments || []);
  if (checkbox.checked) collected.add(checkbox.dataset.document);
  else collected.delete(checkbox.dataset.document);
  document.querySelectorAll("[data-document]").forEach(field => { field.disabled = true; });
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
    else if (action === "close") dialog.close();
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
        render();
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
